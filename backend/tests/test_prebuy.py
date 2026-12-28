from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import prebuy as prebuy_service
from app.core import database


@pytest.fixture
def prebuy_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_prebuy.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    return TestClient(main.app)


def _seed_sample_stocks():
    soon_date = (datetime.now(timezone.utc).date() + timedelta(days=3)).isoformat()
    later_date = (datetime.now(timezone.utc).date() + timedelta(days=45)).isoformat()
    now_iso = datetime.now(timezone.utc).isoformat()

    rows = [
        ("AAPL", "Apple Inc.", "Technology", 190.0, 2.5, 0.0133, 82.0, "Strong Buy", 44.5, 28.0, 1.8, soon_date),
        ("MSFT", "Microsoft Corp.", "Technology", 420.0, -1.2, -0.0028, 78.0, "Buy", 55.0, 31.0, 2.1, later_date),
        ("NVDA", "NVIDIA Corp.", "Technology", 135.0, 4.1, 0.0313, 88.0, "Strong Buy", 51.0, 33.0, 1.1, later_date),
        ("UNH", "UnitedHealth Group", "Healthcare", 510.0, 1.0, 0.002, 74.0, "Buy", 41.0, 18.0, 1.4, later_date),
    ]
    with database.get_connection() as conn:
        for sym, name, sec, px, chg, pct, score, tier, rsi, pe, peg, ern in rows:
            conn.execute(
                """
                INSERT OR REPLACE INTO stocks (
                    symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                    price, change, change_pct, composite_score, signal_tier,
                    rsi_14, pe_fwd, peg_fwd, next_earnings_date, data_source, last_updated
                ) VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'test_seed', ?)
                """,
                (sym, sym, name, sec, px, chg, pct, score, tier, rsi, pe, peg, ern, now_iso),
            )
        conn.commit()


def test_prebuy_crud_buy_zone_rr_and_cash_reconciliation(prebuy_client):
    _seed_sample_stocks()
    assert prebuy_client.put("/api/portfolio/cash", json={"cash": 10000.0}).status_code == 200

    # Stage AAPL in buy zone (price 190 <= target_entry 195), R:R = (235 - 195)/(195 - 175) = 2.0
    r1 = prebuy_client.post(
        "/api/prebuy",
        json={
            "symbol": "AAPL",
            "stage": "ready",
            "target_entry": 195.0,
            "stop_loss": 175.0,
            "price_target": 235.0,
            "planned_amount": 6000.0,
            "notes": "Pullback above 200SMA",
        },
    )
    assert r1.status_code == 200, r1.text

    # Stage MSFT above entry (420 vs 400 -> +5% above target_entry)
    r2 = prebuy_client.post(
        "/api/prebuy",
        json={
            "symbol": "MSFT",
            "stage": "pullback",
            "target_entry": 400.0,
            "planned_amount": 5000.0,
            "notes": "Wait for 400 support",
        },
    )
    assert r2.status_code == 200, r2.text

    pb = prebuy_client.get("/api/prebuy").json()
    assert pb["total_count"] == 2
    assert pb["ready_count"] == 1
    assert pb["pullback_count"] == 1
    assert pb["in_buy_zone_count"] == 1
    assert pb["earnings_warning_count"] == 1
    assert pb["portfolio_cash"] == pytest.approx(10000.0)
    assert pb["total_planned_amount"] == pytest.approx(11000.0)
    assert pb["cash_remaining_after_plan"] == pytest.approx(-1000.0)

    aapl = next(i for i in pb["items"] if i["symbol"] == "AAPL")
    assert aapl["in_buy_zone"] is True
    assert aapl["pct_to_entry"] < 0
    assert aapl["reward_risk"] == pytest.approx(2.0)
    assert aapl["est_shares"] == pytest.approx(6000.0 / 195.0, rel=1e-3)
    assert aapl["earnings_soon"] is True
    assert aapl["earnings_days"] in (2, 3)

    msft = next(i for i in pb["items"] if i["symbol"] == "MSFT")
    assert msft["in_buy_zone"] is False
    assert msft["pct_to_entry"] == pytest.approx(5.0)

    # PATCH clearing target_entry to null while preserving planned_amount
    r_patch = prebuy_client.patch(
        "/api/prebuy/MSFT",
        json={"stage": "researching", "target_entry": None},
    )
    assert r_patch.status_code == 200, r_patch.text
    pb2 = r_patch.json()
    assert pb2["researching_count"] == 1
    msft2 = next(i for i in pb2["items"] if i["symbol"] == "MSFT")
    assert msft2["target_entry"] is None
    assert msft2["planned_amount"] == pytest.approx(5000.0)

    # DELETE item + verify 404 on duplicate delete
    r_del = prebuy_client.delete("/api/prebuy/MSFT")
    assert r_del.status_code == 200
    assert r_del.json()["total_count"] == 1
    assert prebuy_client.delete("/api/prebuy/MSFT").status_code == 404


def test_prebuy_promote_new_and_existing_holding(prebuy_client):
    _seed_sample_stocks()
    prebuy_client.put("/api/portfolio/cash", json={"cash": 5000.0})
    prebuy_client.post(
        "/api/portfolio/holdings",
        json={"symbol": "AAPL", "shares": 10.0, "avg_cost": 150.0, "notes": "Starter lot"},
    )

    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "NVDA", "stage": "ready", "planned_amount": 1350.0, "notes": "Breakout entry"},
    )
    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "AAPL", "stage": "ready", "planned_amount": 1900.0, "notes": "Add-on lot"},
    )

    pb0 = prebuy_client.get("/api/prebuy").json()
    aapl_staged = next(i for i in pb0["items"] if i["symbol"] == "AAPL")
    assert aapl_staged["in_portfolio"] is True

    # Promote brand-new holding NVDA
    r_p1 = prebuy_client.post(
        "/api/prebuy/NVDA/promote",
        json={"shares": 10.0, "avg_cost": 135.0, "notes": "Executed at 135", "deduct_cash": True},
    )
    assert r_p1.status_code == 200, r_p1.text
    res1 = r_p1.json()
    assert res1["prebuy"]["total_count"] == 1
    assert res1["portfolio"]["cash"] == pytest.approx(3650.0)
    nvda_h = next(h for h in res1["portfolio"]["holdings"] if h["symbol"] == "NVDA")
    assert nvda_h["shares"] == pytest.approx(10.0)
    assert nvda_h["avg_cost"] == pytest.approx(135.0)

    # Promote existing holding AAPL -> weighted avg cost (10*150 + 10*190)/20 = 170.0
    r_p2 = prebuy_client.post(
        "/api/prebuy/AAPL/promote",
        json={"shares": 10.0, "avg_cost": 190.0, "notes": "Added at 190", "deduct_cash": True},
    )
    assert r_p2.status_code == 200, r_p2.text
    res2 = r_p2.json()
    assert res2["prebuy"]["total_count"] == 0
    assert res2["portfolio"]["cash"] == pytest.approx(1750.0)
    aapl_h = next(h for h in res2["portfolio"]["holdings"] if h["symbol"] == "AAPL")
    assert aapl_h["shares"] == pytest.approx(20.0)
    assert aapl_h["avg_cost"] == pytest.approx(170.0)


def test_prebuy_ai_ranker_mocked_and_cache_invalidation(prebuy_client, monkeypatch):
    _seed_sample_stocks()
    prebuy_client.put("/api/portfolio/cash", json={"cash": 8000.0})
    prebuy_client.post(
        "/api/portfolio/holdings",
        json={"symbol": "MSFT", "shares": 5.0, "avg_cost": 400.0, "notes": ""},
    )
    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "NVDA", "stage": "ready", "target_entry": 140.0, "planned_amount": 4000.0},
    )
    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "UNH", "stage": "pullback", "target_entry": 495.0, "planned_amount": 3000.0},
    )

    monkeypatch.setattr(prebuy_service, "_require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(
        prebuy_service,
        "get_markets_overview",
        lambda force_refresh=False: {"sentiment": {"score": 58, "sentiment": "Neutral"}},
    )

    calls = {"n": 0}

    def fake_gemini_rank(api_key, prompt, temperature=0.25, **kwargs):
        calls["n"] += 1
        assert kwargs.get("thinking_level") == "MEDIUM"
        return {
            "headline": "Deploy first into NVDA inside buy zone while awaiting UNH pullback",
            "summary": "NVDA triggers in-zone with an 88 score, while UNH adds healthcare diversification if it dips to $495.",
            "ranked_picks": [
                {
                    "rank": 1,
                    "symbol": "NVDA",
                    "action": "Buy Now",
                    "suggested_allocation": 3500,
                    "rationale": "Strong Buy (88) currently below $140 target entry with 1.1 PEG.",
                    "risk_flag": "Adds to Technology weight alongside MSFT",
                },
                {
                    "rank": 2,
                    "symbol": "UNH",
                    "action": "Wait for Pullback",
                    "suggested_allocation": 3000,
                    "rationale": "Strong healthcare diversifier once price reaches $495 entry.",
                    "risk_flag": "",
                },
            ],
            "portfolio_fit_notes": [
                "Adding UNH reduces Technology concentration from MSFT/NVDA overlap.",
                "$1,500 cash buffer remains after executing both allocations.",
            ],
            "cash_plan": "Stage $3,500 into NVDA now and leave $3,000 GTC limit order on UNH at $495.",
        }

    monkeypatch.setattr(prebuy_service, "call_gemini_json", fake_gemini_rank)

    # Generate + verify cache hit
    r_ai = prebuy_client.post("/api/prebuy/ai-rank", json={"force_refresh": False})
    assert r_ai.status_code == 200, r_ai.text
    rank1 = r_ai.json()
    assert calls["n"] == 1
    assert rank1["ranked_picks"][0]["symbol"] == "NVDA"
    assert rank1["ranked_picks"][0]["action"] == "Buy Now"

    cached = prebuy_client.get("/api/prebuy/ai-rank").json()
    assert cached is not None and cached["headline"] == rank1["headline"]
    assert calls["n"] == 1

    # Mutating Pre-Buy invalidates AI Ranker cache
    assert prebuy_client.patch("/api/prebuy/UNH", json={"stage": "ready"}).status_code == 200
    assert prebuy_client.get("/api/prebuy/ai-rank").json() is None

    # Regenerate, then mutate Portfolio cash -> invalidates AI Ranker cache too
    assert prebuy_client.post("/api/prebuy/ai-rank", json={"force_refresh": False}).status_code == 200
    assert calls["n"] == 2
    assert prebuy_client.put("/api/portfolio/cash", json={"cash": 9500.0}).status_code == 200
    assert prebuy_client.get("/api/prebuy/ai-rank").json() is None


def test_prebuy_multitranche_autoplan_impact_scorecard_and_local_ranker(prebuy_client, monkeypatch):
    _seed_sample_stocks()
    old_added_iso = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
    with database.get_connection() as conn:
        # Enrich AAPL / MSFT / NVDA / UNH with SMA / model / beta data
        conn.execute(
            "UPDATE stocks SET sma_20 = 192.0, sma_50 = 186.0, sma_200 = 180.0, beta_24m = 1.25, model_bear_target = 178.0, model_base_target = 232.0, valuation_score = 72.0, health_score = 78.0 WHERE symbol = 'AAPL'"
        )
        conn.execute(
            "UPDATE stocks SET sma_20 = 425.0, sma_50 = 408.0, sma_200 = 395.0, beta_24m = 1.10, model_bear_target = 390.0, model_base_target = 480.0 WHERE symbol = 'MSFT'"
        )
        conn.execute(
            "UPDATE stocks SET sma_20 = 136.0, sma_50 = 128.0, sma_200 = 120.0, beta_24m = 1.65, model_bear_target = 125.0, model_base_target = 165.0 WHERE symbol = 'NVDA'"
        )
        conn.execute(
            "UPDATE stocks SET sma_20 = 512.0, sma_50 = 505.0, sma_200 = 490.0, beta_24m = 0.72, model_bear_target = 485.0, model_base_target = 580.0 WHERE symbol = 'UNH'"
        )
        # Seed a legacy PROMOTE transaction to confirm scorecard backfills historical promotes
        conn.execute(
            """
            INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, created_at)
            VALUES ('UNH', 'PROMOTE', 2.0, 500.0, -1000.0, NULL, 'Legacy promote', ?)
            """,
            ((datetime.now(timezone.utc) - timedelta(days=5)).isoformat(),),
        )
        conn.commit()

    assert prebuy_client.put("/api/portfolio/cash", json={"cash": 50000.0}).status_code == 200
    assert prebuy_client.post(
        "/api/portfolio/holdings",
        json={"symbol": "MSFT", "shares": 25.0, "avg_cost": 400.0},
    ).status_code == 200

    # 1. Stage NVDA with blank plan & old added_at -> stale + discovery candidates populated (UNH/AAPL not owned/staged)
    assert prebuy_client.post("/api/prebuy", json={"symbol": "NVDA", "stage": "researching"}).status_code == 200
    # Stage AAPL 2% above target_entry (190 vs 186.5 -> +1.88% => near_buy_zone)
    assert prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "AAPL", "stage": "pullback", "target_entry": 186.5, "planned_amount": 9000.0},
    ).status_code == 200
    with database.get_connection() as conn:
        conn.execute("UPDATE prebuy_items SET added_at = ? WHERE symbol = 'NVDA'", (old_added_iso,))
        conn.commit()

    pb1 = prebuy_client.get("/api/prebuy").json()
    by_sym1 = {it["symbol"]: it for it in pb1["items"]}
    assert by_sym1["NVDA"]["days_staged"] >= 19
    assert by_sym1["NVDA"]["is_stale"] is True
    assert by_sym1["NVDA"]["knife_label"] is not None
    assert by_sym1["AAPL"]["near_buy_zone"] is True
    assert by_sym1["AAPL"]["in_buy_zone"] is False
    assert pb1["near_buy_zone_count"] == 1
    assert pb1["stale_count"] >= 1
    disc_syms = [d["symbol"] for d in pb1["discovery_candidates"]]
    assert "UNH" in disc_syms

    # 2. Auto-Plan Missing fills NVDA blank plan and AAPL missing stop/target while preserving AAPL's target_entry=186.5
    ap = prebuy_client.post("/api/prebuy/auto-plan", json={"sizing_mode": "fixed_usd", "fixed_usd": 12000.0}).json()
    by_ap = {it["symbol"]: it for it in ap["items"]}
    assert by_ap["NVDA"]["target_entry"] is not None and by_ap["NVDA"]["stop_loss"] is not None
    assert by_ap["NVDA"]["price_target"] == pytest.approx(165.0)
    assert by_ap["NVDA"]["planned_amount"] == pytest.approx(12000.0)
    assert by_ap["NVDA"]["stage"] in ("ready", "pullback")
    assert by_ap["AAPL"]["target_entry"] == pytest.approx(186.5)
    assert by_ap["AAPL"]["planned_amount"] == pytest.approx(9000.0)
    assert by_ap["AAPL"]["stop_loss"] is not None and by_ap["AAPL"]["price_target"] == pytest.approx(232.0)

    # 3. Pre-trade impact preview reports cash %, sector concentration vs MSFT, and beta shift
    r_imp = prebuy_client.get("/api/prebuy/impact?symbol=AAPL&amount=15000&include_correlation=false")
    assert r_imp.status_code == 200, r_imp.text
    imp = r_imp.json()
    assert imp["sector"] == "Technology"
    assert "MSFT" in imp["same_sector_holdings"]
    assert imp["projected_sector_weight_pct"] > imp["current_sector_weight_pct"]
    assert imp["projected_cash_pct"] < 100.0
    assert imp["projected_beta"] is not None
    assert any("Technology" in w for w in imp["warnings"])

    # 4. Multi-tranche Promote keeps AAPL in Pre-Buy, steps down entry by 3%, decrements planned $, and increments tranches_filled
    r_prom = prebuy_client.post(
        "/api/prebuy/AAPL/promote",
        json={
            "shares": 15.0,
            "avg_cost": 188.0,
            "deduct_cash": True,
            "keep_in_prebuy": True,
            "next_entry_step_pct": 3.0,
        },
    )
    assert r_prom.status_code == 200, r_prom.text
    prom_body = r_prom.json()
    aapl_after = next((it for it in prom_body["prebuy"]["items"] if it["symbol"] == "AAPL"), None)
    assert aapl_after is not None
    assert aapl_after["tranches_filled"] == 1
    assert aapl_after["stage"] == "pullback"
    assert aapl_after["planned_amount"] == pytest.approx(9000.0 - 2820.0)
    assert aapl_after["target_entry"] == pytest.approx(round(186.5 * 0.97, 2))
    assert any(h["symbol"] == "AAPL" and h["shares"] == pytest.approx(15.0) for h in prom_body["portfolio"]["holdings"])

    # 5. Execution scorecard reflects AAPL promote (+ slippage & return) and legacy UNH promote
    sc = prebuy_client.get("/api/prebuy/scorecard").json()
    assert sc["total_promotions"] == 2
    assert sc["avg_slippage_pct"] is not None
    assert sc["avg_return_pct"] is not None
    assert sc["win_rate_pct"] == pytest.approx(100.0)
    aapl_out = next(o for o in sc["outcomes"] if o["symbol"] == "AAPL")
    assert aapl_out["tranche_num"] == 1
    assert aapl_out["kept_in_prebuy"] is True
    assert aapl_out["slippage_pct"] == pytest.approx(round(((188.0 - 186.5) / 186.5) * 100.0, 2))

    # 6. Fast Local Rank routes via call_local_loaded_json without needing cloud Gemini key
    monkeypatch.setattr(
        prebuy_service,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.25, timeout=90: (
            {
                "headline": "Local rank prefers AAPL Tranche #2 setup",
                "summary": "AAPL pullback limit sits below live price.",
                "ranked_picks": [
                    {
                        "rank": 1,
                        "symbol": "AAPL",
                        "action": "Starter Position",
                        "suggested_allocation": 3000,
                        "rationale": "Remaining tranche ready on dip.",
                        "risk_flag": "Tech weight",
                    }
                ],
                "portfolio_fit_notes": ["Keep cash buffer above 15%."],
                "cash_plan": "Deploy tranche #2 on 3% dip.",
            },
            "gemma4:e4b",
        ),
    )
    r_local = prebuy_client.post("/api/prebuy/ai-rank", json={"force_refresh": True, "local_only": True})
    assert r_local.status_code == 200, r_local.text
    assert r_local.json()["model_used"] == "gemma4:e4b"


def test_prebuy_and_portfolio_model_pt_summary_propagation_and_alerts(prebuy_client):
    _seed_sample_stocks()
    with database.get_connection() as conn:
        conn.execute(
            """
            UPDATE stocks
            SET price = 12.50,
                cycle_risk_level = 'Moderate',
                model_bear_target = 10.64,
                model_base_target = 13.30,
                model_bull_target = 16.11
            WHERE symbol = 'UNH'
            """
        )
        conn.execute(
            """
            UPDATE stocks
            SET cycle_risk_level = 'Low',
                model_bear_target = 120.00,
                model_base_target = 160.00,
                model_bull_target = 195.00
            WHERE symbol = 'NVDA'
            """
        )
        conn.commit()

    assert prebuy_client.put("/api/portfolio/cash", json={"cash": 10000.0}).status_code == 200

    # 1. Stage UNH with blank notes -> auto-populates canonical Model PT (Balanced) note & live model_pt_summary
    r_unh = prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "UNH", "stage": "ready", "target_entry": 12.80, "planned_amount": 1250.0, "notes": ""},
    )
    assert r_unh.status_code == 200, r_unh.text
    unh_item = next(i for i in r_unh.json()["items"] if i["symbol"] == "UNH")
    expected_unh = "Model PT (Balanced): Bear $10.64 / Base $13.30 / Bull $16.11"
    assert unh_item["in_buy_zone"] is True
    assert unh_item["notes"] == expected_unh
    assert unh_item["model_pt_summary"] == expected_unh

    # 2. Custom user note is preserved while live model_pt_summary stays populated
    r_nvda = prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "NVDA", "stage": "pullback", "target_entry": 125.0, "notes": "Wait for 125 support"},
    )
    assert r_nvda.status_code == 200, r_nvda.text
    nvda_item = next(i for i in r_nvda.json()["items"] if i["symbol"] == "NVDA")
    assert nvda_item["notes"] == "Wait for 125 support"
    assert nvda_item["model_pt_summary"] == "Model PT (Growth-Led): Bear $120.00 / Base $160.00 / Bull $195.00"

    # 3. BUY_ZONE_HIT alert detail carries the Model PT band
    alerts_resp = prebuy_client.get("/api/stocks/alerts")
    assert alerts_resp.status_code == 200, alerts_resp.text
    unh_alerts = [a for a in alerts_resp.json()["alerts"] if a["id"] == "BUY_ZONE_HIT:UNH"]
    assert len(unh_alerts) == 1
    assert expected_unh in unh_alerts[0]["detail"]

    # 4. Promote UNH to Portfolio -> carries note & exposes model_pt_summary on holding
    r_prom = prebuy_client.post(
        "/api/prebuy/UNH/promote",
        json={"shares": 100.0, "avg_cost": 12.50, "deduct_cash": True},
    )
    assert r_prom.status_code == 200, r_prom.text
    unh_hold = next(h for h in r_prom.json()["portfolio"]["holdings"] if h["symbol"] == "UNH")
    assert unh_hold["notes"] == expected_unh
    assert unh_hold["model_pt_summary"] == expected_unh


def test_prebuy_ai_ranker_include_portfolio_toggle_and_invalidation(prebuy_client, monkeypatch):
    from app.apps.stocks import portfolio as portfolio_service

    _seed_sample_stocks()
    prebuy_client.put("/api/portfolio/cash", json={"cash": 8000.0})
    prebuy_client.post(
        "/api/portfolio/holdings",
        json={"symbol": "MSFT", "shares": 5.0, "avg_cost": 400.0, "notes": "Core cloud compounder"},
    )
    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "NVDA", "stage": "ready", "target_entry": 140.0, "planned_amount": 3500.0},
    )

    monkeypatch.setattr(prebuy_service, "_require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(prebuy_service, "fetch_extended_quotes", lambda syms, force_refresh=False: {})
    monkeypatch.setattr(portfolio_service, "fetch_extended_quotes", lambda syms, force_refresh=False: {})
    monkeypatch.setattr(
        prebuy_service,
        "get_markets_overview",
        lambda force_refresh=False: {"sentiment": {"score": 58, "sentiment": "Neutral"}},
    )

    captured_prompts = []

    def fake_gemini_rank(api_key, prompt, temperature=0.25, **kwargs):
        captured_prompts.append(prompt)
        assert kwargs.get("thinking_level") == "MEDIUM"
        return {
            "headline": "Add to MSFT alongside new NVDA entry",
            "summary": "Ranks both held MSFT and staged NVDA.",
            "ranked_picks": [
                {
                    "rank": 1,
                    "symbol": "NVDA",
                    "action": "Buy Now",
                    "suggested_allocation": 3500,
                    "rationale": "Staged ready in buy zone.",
                    "risk_flag": "",
                },
                {
                    "rank": 2,
                    "symbol": "MSFT",
                    "action": "Add to Position",
                    "suggested_allocation": 2000,
                    "rationale": "Strong compounder pulling back below high.",
                    "risk_flag": "Tech overlap",
                },
            ],
            "portfolio_fit_notes": ["Monitors single-name weight across NVDA + MSFT."],
            "cash_plan": "Deploy $3,500 into NVDA and $2,000 add-on to MSFT.",
        }

    monkeypatch.setattr(prebuy_service, "call_gemini_json", fake_gemini_rank)

    # 1. Default include_portfolio=True includes unstaged MSFT holding
    r_with = prebuy_client.post("/api/prebuy/ai-rank", json={"force_refresh": True})
    assert r_with.status_code == 200, r_with.text
    body_with = r_with.json()
    assert body_with["include_portfolio"] is True
    assert '"candidate_source": "portfolio"' in captured_prompts[-1]
    assert len(body_with["ranked_picks"]) == 2
    msft_pick = next(p for p in body_with["ranked_picks"] if p["symbol"] == "MSFT")
    assert msft_pick["action"] == "Add to Position"
    assert msft_pick["source"] == "portfolio"
    assert msft_pick["in_portfolio"] is True
    assert msft_pick["in_prebuy"] is False
    assert msft_pick["current_weight_pct"] is not None and msft_pick["current_weight_pct"] > 0

    nvda_pick = next(p for p in body_with["ranked_picks"] if p["symbol"] == "NVDA")
    assert nvda_pick["source"] == "prebuy"
    assert nvda_pick["in_portfolio"] is False
    assert nvda_pick["in_prebuy"] is True

    # 2. include_portfolio=False excludes unstaged MSFT and caches separately
    r_without = prebuy_client.post(
        "/api/prebuy/ai-rank",
        json={"force_refresh": True, "include_portfolio": False},
    )
    assert r_without.status_code == 200, r_without.text
    body_without = r_without.json()
    assert body_without["include_portfolio"] is False
    assert [p["symbol"] for p in body_without["ranked_picks"]] == ["NVDA"]

    # Both caches exist independently
    c_with = prebuy_client.get("/api/prebuy/ai-rank?include_portfolio=true").json()
    c_without = prebuy_client.get("/api/prebuy/ai-rank?include_portfolio=false").json()
    assert len(c_with["ranked_picks"]) == 2
    assert len(c_without["ranked_picks"]) == 1

    # 3. Mutating Pre-Buy or Portfolio invalidates BOTH caches
    assert prebuy_client.patch("/api/prebuy/NVDA", json={"planned_amount": 4000.0}).status_code == 200
    assert prebuy_client.get("/api/prebuy/ai-rank?include_portfolio=true").json() is None
    assert prebuy_client.get("/api/prebuy/ai-rank?include_portfolio=false").json() is None


def test_ranker_cross_context_prior_deltas_and_sweep_cloud_guard(prebuy_client, monkeypatch):
    from app.apps.stocks import ai as ai_mod
    from app.apps.stocks import portfolio as portfolio_service
    from app.apps.stocks import youtube as yt_mod

    _seed_sample_stocks()
    prebuy_client.put("/api/portfolio/cash", json={"cash": 25000.0})
    prebuy_client.post("/api/portfolio/holdings", json={"symbol": "MSFT", "shares": 10.0, "avg_cost": 400.0})
    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "NVDA", "stage": "ready", "target_entry": 140.0, "planned_amount": 5000.0},
    )
    prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "AAPL", "stage": "pullback", "target_entry": 185.0, "planned_amount": 4000.0},
    )

    with database.get_connection() as conn:
        ai_mod._save_cached_ai(
            conn,
            ai_mod._today_brief_key(),
            {
                "headline": "Morning Risk-On Open",
                "regime": "Risk-On",
                "current_regime": "Risk-Off",
                "current_headline": "Midday Breadth Rollover; Trim Risk",
                "session_label": "Midday",
                "macro_summary": "Tech breadth weakened midday.",
                "action_calls": [{"action": "Hold / Wait", "symbol": None, "rationale": "Stay patient."}],
                "updates": [
                    {
                        "id": "upd-1",
                        "session_label": "Midday",
                        "generated_at": datetime.now(timezone.utc).isoformat(),
                        "headline": "Midday Breadth Rollover; Trim Risk",
                        "regime": "Risk-Off",
                        "what_changed": ["VIX spiked above 22."],
                        "action_calls": [{"action": "Hold / Wait", "symbol": None, "rationale": "Wait for stabilization."}],
                        "featured_tickers": ["NVDA"],
                    }
                ],
            },
            "gemini-2.5-flash",
        )

    monkeypatch.setattr(prebuy_service, "_require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(prebuy_service, "fetch_extended_quotes", lambda syms, force_refresh=False: {})
    monkeypatch.setattr(portfolio_service, "fetch_extended_quotes", lambda syms, force_refresh=False: {})
    monkeypatch.setattr(
        prebuy_service,
        "get_markets_overview",
        lambda force_refresh=False: {"sentiment": {"score": 38, "sentiment": "Fear"}, "indices": []},
    )
    monkeypatch.setattr(prebuy_service, "get_cached_markets_state", lambda: (None, None))
    monkeypatch.setattr(
        prebuy_service,
        "compute_tactical_horizon",
        lambda conn, frames=None, overview=None: {
            "composite_score": -24,
            "regime": "Bearish Drift / Caution",
            "horizon_bias": "Defensive",
            "probability_up_pct": 40,
            "tranche_label": "1/3 Starter Only",
            "action_posture": "Use small starters on dips.",
        },
    )

    prompts = []
    run_idx = {"n": 0}

    def fake_gemini_rank(api_key, prompt, temperature=0.25, **kwargs):
        prompts.append(prompt)
        run_idx["n"] += 1
        if run_idx["n"] == 1:
            return {
                "headline": "Stage cautiously under Risk-Off Desk Brief",
                "summary": "First pass ranks NVDA #1 Wait, MSFT #2 Add, AAPL #3 Wait.",
                "ranked_picks": [
                    {"rank": 1, "symbol": "NVDA", "action": "Wait for Pullback", "suggested_allocation": 3000, "rationale": "Wait for base.", "risk_flag": ""},
                    {"rank": 2, "symbol": "MSFT", "action": "Add to Position", "suggested_allocation": 2000, "rationale": "Scale core.", "risk_flag": ""},
                    {"rank": 3, "symbol": "AAPL", "action": "Wait for Pullback", "suggested_allocation": 2500, "rationale": "Pullback entry.", "risk_flag": ""},
                ],
                "portfolio_fit_notes": ["Respect 1/3 tranche cap."],
                "cash_plan": "Hold cash until close.",
            }
        return {
            "headline": "AAPL promoted to #1 Buy Now; UNH added",
            "summary": "Second pass upgrades AAPL from #3 Wait to #1 Buy Now and includes newly staged UNH.",
            "ranked_picks": [
                {"rank": 1, "symbol": "AAPL", "action": "Buy Now", "suggested_allocation": 4000, "rationale": "Reached entry.", "risk_flag": ""},
                {"rank": 2, "symbol": "NVDA", "action": "Starter Position", "suggested_allocation": 2500, "rationale": "Starter size.", "risk_flag": ""},
                {"rank": 3, "symbol": "UNH", "action": "Starter Position", "suggested_allocation": 2500, "rationale": "New healthcare add.", "risk_flag": ""},
            ],
            "portfolio_fit_notes": ["Healthcare adds balance."],
            "cash_plan": "Deploy $4k into AAPL first.",
        }

    monkeypatch.setattr(prebuy_service, "call_gemini_json", fake_gemini_rank)
    monkeypatch.setattr(prebuy_service, "get_last_llm_model_used", lambda: "gemini-2.5-flash")

    # 1. Run 1 embeds desk_brief + tactical_outlook into prompt and response metadata
    r1 = prebuy_client.post("/api/prebuy/ai-rank", json={"force_refresh": True, "include_portfolio": True})
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    assert '"desk_brief":' in prompts[0]
    assert '"tactical_outlook":' in prompts[0]
    assert b1["brief_regime"] == "Risk-Off"
    assert b1["tactical_regime"] == "Bearish Drift / Caution"
    assert b1["tactical_score"] == -24
    assert b1["previous_generated_at"] is None

    # 2. Mutating Pre-Buy invalidates live cache (GET -> None) yet preserves :prev baseline for deltas
    assert prebuy_client.post(
        "/api/prebuy",
        json={"symbol": "UNH", "stage": "ready", "target_entry": 500.0, "planned_amount": 2500.0},
    ).status_code == 200
    assert prebuy_client.get("/api/prebuy/ai-rank?include_portfolio=true").json() is None

    # 3. Run 2 computes accurate deltas vs Run 1
    r2 = prebuy_client.post("/api/prebuy/ai-rank", json={"force_refresh": True, "include_portfolio": True})
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    assert b2["previous_generated_at"] == b1["generated_at"]
    by_sym2 = {p["symbol"]: p for p in b2["ranked_picks"]}
    assert by_sym2["AAPL"]["prev_rank"] == 3
    assert by_sym2["AAPL"]["rank_delta"] == 2
    assert by_sym2["AAPL"]["prev_action"] == "Wait for Pullback"
    assert by_sym2["AAPL"]["action_changed"] is True
    assert by_sym2["AAPL"]["is_new_pick"] is False
    assert by_sym2["NVDA"]["rank_delta"] == -1
    assert by_sym2["NVDA"]["action_changed"] is True
    assert by_sym2["UNH"]["is_new_pick"] is True

    # 4. Local Intelligence Sweep skips overwriting same-day Cloud Ranker
    monkeypatch.setattr(ai_mod, "refresh_local_news_pulse", lambda conn, force=False: {"refreshed": True, "tone": "Neutral", "tone_flipped": False})
    monkeypatch.setattr(yt_mod, "auto_analyze_new_youtube_videos", lambda *a, **kw: {"analyzed": [], "skipped_no_transcript": 0, "errors": []})
    monkeypatch.setattr(ai_mod, "generate_local_watchlist_digest", lambda conn, force_refresh=True: {"headline": "ok"})
    local_called = {"n": 0}
    monkeypatch.setattr(
        prebuy_service,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.25, timeout=120: (
            local_called.__setitem__("n", local_called["n"] + 1) or {
                "headline": "Local Overwrite",
                "summary": "Local rank.",
                "ranked_picks": [{"rank": 1, "symbol": "NVDA", "action": "Buy Now", "suggested_allocation": 2000, "rationale": "Local.", "risk_flag": ""}],
                "portfolio_fit_notes": [],
                "cash_plan": "Local plan.",
            },
            "local:gemma-4",
        ),
    )

    with database.get_connection() as conn:
        sweep1 = ai_mod.run_stocks_local_intelligence_sweep(conn)
    assert sweep1["prebuy_ranker_skipped_cloud"] is True
    assert sweep1["prebuy_ranker_refreshed"] is False
    assert local_called["n"] == 0

    # When cached ranker is from Local model (or absent), sweep DOES refresh it
    with database.get_connection() as conn:
        cached_now = prebuy_service.get_cached_prebuy_ranker(conn, include_portfolio=True)
        cached_now["model_used"] = "local:gemma-4"
        ai_mod._save_cached_ai(conn, prebuy_service._ranker_cache_key(True), cached_now, "local:gemma-4")
        sweep2 = ai_mod.run_stocks_local_intelligence_sweep(conn)
    assert sweep2["prebuy_ranker_skipped_cloud"] is False
    assert sweep2["prebuy_ranker_refreshed"] is True
    assert local_called["n"] == 1


def test_prebuy_1w_price_trajectories_dedup_live_and_summary(prebuy_client):
    _seed_sample_stocks()
    today = datetime.now(timezone.utc).date()
    history_rows = [
        # 8 distinct days plus duplicate holiday close (day-2 and day-3 both 185.0)
        ("AAPL", (today - timedelta(days=9)).isoformat(), 170.0),
        ("AAPL", (today - timedelta(days=8)).isoformat(), 172.0),
        ("AAPL", (today - timedelta(days=7)).isoformat(), 175.0),
        ("AAPL", (today - timedelta(days=6)).isoformat(), 178.0),
        ("AAPL", (today - timedelta(days=5)).isoformat(), 180.0),
        ("AAPL", (today - timedelta(days=4)).isoformat(), 182.0),
        ("AAPL", (today - timedelta(days=3)).isoformat(), 185.0),
        ("AAPL", (today - timedelta(days=2)).isoformat(), 185.0),
        ("AAPL", (today - timedelta(days=1)).isoformat(), 188.0),
        # Today's snapshot is stale (189.0) and should be replaced by live price (190.0)
        ("AAPL", today.isoformat(), 189.0),
        # MSFT has no row for today; live price (420.0) should be appended
        ("MSFT", (today - timedelta(days=3)).isoformat(), 400.0),
        ("MSFT", (today - timedelta(days=2)).isoformat(), 400.0),
        ("MSFT", (today - timedelta(days=1)).isoformat(), 410.0),
    ]
    with database.get_connection() as conn:
        for sym, dt_s, px in history_rows:
            conn.execute(
                """
                INSERT INTO score_history (symbol, date, composite_score, price, signal_tier)
                VALUES (?, ?, 75.0, ?, 'Buy')
                """,
                (sym, dt_s, px),
            )
        conn.commit()

    assert prebuy_client.post("/api/prebuy", json={"symbol": "AAPL", "stage": "ready"}).status_code == 200
    assert prebuy_client.post("/api/prebuy", json={"symbol": "MSFT", "stage": "pullback"}).status_code == 200
    assert prebuy_client.post("/api/prebuy", json={"symbol": "NVDA", "stage": "researching"}).status_code == 200

    pb = prebuy_client.get("/api/prebuy").json()
    by_sym = {it["symbol"]: it for it in pb["items"]}

    aapl = by_sym["AAPL"]
    # Dedup collapses 185/185 and replaces today's 189 with live 190 -> last 6 points
    assert aapl["sparkline_1w"] == [178.0, 180.0, 182.0, 185.0, 188.0, 190.0]
    assert len(aapl["sparkline_1w"]) == 6
    assert aapl["change_1w_pct"] == pytest.approx((190.0 - 178.0) / 178.0, abs=1e-6)

    msft = by_sym["MSFT"]
    # Dedup collapses 400/400 and appends live 420.0
    assert msft["sparkline_1w"] == [400.0, 410.0, 420.0]
    assert msft["change_1w_pct"] == pytest.approx(0.05, abs=1e-6)

    nvda = by_sym["NVDA"]
    # No score_history rows -> only live price, no 1W % change
    assert nvda["sparkline_1w"] == [135.0]
    assert nvda["change_1w_pct"] is None

    # Verify Portfolio shares the same trajectory helper and deduplication
    assert (
        prebuy_client.post(
            "/api/portfolio/holdings",
            json={"symbol": "AAPL", "shares": 5.0, "avg_cost": 170.0, "notes": ""},
        ).status_code
        == 200
    )
    assert (
        prebuy_client.post(
            "/api/portfolio/holdings",
            json={"symbol": "MSFT", "shares": 3.0, "avg_cost": 395.0, "notes": ""},
        ).status_code
        == 200
    )
    pf = prebuy_client.get("/api/portfolio").json()
    pf_by_sym = {h["symbol"]: h for h in pf["holdings"]}

    assert pf_by_sym["AAPL"]["sparkline_1w"] == [178.0, 180.0, 182.0, 185.0, 188.0, 190.0]
    assert pf_by_sym["AAPL"]["change_1w_pct"] == pytest.approx((190.0 - 178.0) / 178.0, abs=1e-6)
    assert pf_by_sym["MSFT"]["sparkline_1w"] == [400.0, 410.0, 420.0]
    assert pf_by_sym["MSFT"]["change_1w_pct"] == pytest.approx(0.05, abs=1e-6)

