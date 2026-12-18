from datetime import datetime, timezone

from fastapi.testclient import TestClient
import pytest

from app import main
from app.apps.stocks.playbook import match_no_fly_exclusions
from app.apps.stocks.schema import save_settings
from app.core import database


@pytest.fixture
def swap_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_playbook_swap.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.init_db(db_path)

    conn = database.get_connection(db_path)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        save_settings(
            conn,
            {
                "portfolio_cash": 60_000.0,
                "investor_profile": {
                    "permanent_cash_buffer_usd": 50_000.0,
                    "max_sector_weight_pct": 35.0,
                    "target_beta_min": 0.85,
                    "target_beta_max": 1.15,
                    "min_upside_to_base_pct": 18.0,
                    "min_asymmetry_rr": 1.75,
                    "max_holdings": 3,
                    "max_core_weight_pct": 25.0,
                    "max_swing_weight_pct": 10.0,
                    "min_position_weight_pct": 2.0,
                    "cash_buffer_flexible": True,
                    "entry_pacing_style": "opportunistic_conviction",
                    "no_fly_exclusions": [
                        "No Chinese ADRs / high-geopolitical-delisting-risk foreign stocks",
                        "Avoid TSLA",
                        "No Tobacco",
                    ],
                    "playbook_rules": [],
                },
            },
            commit=False,
        )

        rows = [
            ("COREA", "Core Alpha Corp", "Technology", "Software", 100.0, 1.10, 86.0, 85.0, 130.0),
            ("WEAKB", "Weak Beta Co", "Industrials", "Machinery", 50.0, 0.95, 48.0, 42.0, 51.0),
            ("TSLA", "Tesla Inc", "Consumer Cyclical", "Auto Manufacturers", 250.0, 1.80, 62.0, 190.0, 270.0),
            ("BUYC", "Candidate Prime Inc", "Healthcare", "Medical Devices", 80.0, 0.90, 88.0, 68.0, 108.0),
            ("BABA", "Alibaba Group ADR", "Consumer Cyclical", "Chinese E-Commerce ADR", 90.0, 1.30, 74.0, 75.0, 115.0),
        ]
        for sym, name, sec, ind, px, beta, score, bear, base in rows:
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                    price, beta_24m, composite_score, signal_tier, model_bear_target, model_base_target, last_updated
                ) VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?, ?, 'Buy', ?, ?, ?)
                """,
                (sym, sym, name, sec, ind, px, beta, score, bear, base, now_iso),
            )

        # Hold 3 stocks (at max_holdings=3):
        # COREA: 350sh @ $100 = $35,000 (~32.6% > 25% Core cap -> Overweight trim candidate)
        # WEAKB: 200sh @ $50 = $10,000
        # TSLA: 10sh @ $250 = $2,500 (triggers No-Fly 'Avoid TSLA')
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, sleeve, notes, created_at, updated_at) VALUES ('COREA', 350, 75.0, 'core', '', ?, ?)",
            (now_iso, now_iso),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, sleeve, notes, created_at, updated_at) VALUES ('WEAKB', 200, 48.0, 'swing', '', ?, ?)",
            (now_iso, now_iso),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, sleeve, notes, created_at, updated_at) VALUES ('TSLA', 10, 220.0, 'swing', '', ?, ?)",
            (now_iso, now_iso),
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, sleeve, target_entry, planned_amount, notes, added_at, updated_at) VALUES ('BUYC', 'ready', 'core', 82.0, 12000.0, '', ?, ?)",
            (now_iso, now_iso),
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, sleeve, target_entry, planned_amount, notes, added_at, updated_at) VALUES ('BABA', 'pullback', 'core', 88.0, 10000.0, '', ?, ?)",
            (now_iso, now_iso),
        )
        conn.commit()
        yield conn
    finally:
        conn.close()


def test_no_fly_word_boundary_matching():
    rules = [
        "No Chinese ADRs / high-geopolitical-delisting-risk foreign stocks",
        "Avoid TSLA",
        "No Tobacco",
    ]
    assert match_no_fly_exclusions(rules, symbol="TSLA", name="Tesla Inc") == ["Avoid TSLA"]
    # 'tobacco' / 'chinese adr' checks word boundaries cleanly without false positives
    assert match_no_fly_exclusions(rules, symbol="MO", name="Altria Group", industry="Tobacco") == ["No Tobacco"]
    assert match_no_fly_exclusions(rules, symbol="BABA", name="Alibaba ADR", industry="Chinese Retail") == [
        "No Chinese ADRs / high-geopolitical-delisting-risk foreign stocks"
    ]
    assert match_no_fly_exclusions(rules, symbol="MSFT", name="Microsoft Corp", sector="Technology", industry="Software") == []


def test_portfolio_prebuy_no_fly_and_swap_simulate_execute(swap_db):
    client = TestClient(main.app)

    # 1. Verify No-Fly surfaces on portfolio & prebuy summaries
    p_resp = client.get("/api/portfolio")
    assert p_resp.status_code == 200, p_resp.text
    p_data = p_resp.json()
    assert p_data["holdings_cap_status"] == "at_or_over_cap"
    assert "TSLA" in p_data["no_fly_breaches"]
    assert "COREA" in p_data["position_cap_breaches"]

    pb_resp = client.get("/api/prebuy")
    assert pb_resp.status_code == 200, pb_resp.text
    pb_data = pb_resp.json()
    assert pb_data["no_fly_count"] == 1
    assert pb_data["holdings_count"] == 3
    assert pb_data["max_holdings"] == 3
    baba_item = next(i for i in pb_data["items"] if i["symbol"] == "BABA")
    assert baba_item["no_fly_matches"]

    # 2. Simulate buying BUYC with Cash Only -> warns holdings_cap (4/3) & cash_buffer (< $50k)
    sim1 = client.post(
        "/api/portfolio/swap/simulate",
        json={"buy_symbol": "BUYC", "buy_amount_usd": 12_000.0, "buy_sleeve": "core", "funding_legs": []},
    )
    assert sim1.status_code == 200, sim1.text
    s1 = sim1.json()
    assert s1["holdings_count_before"] == 3
    assert s1["holdings_count_after"] == 4
    warn_codes = {w["code"] for w in s1["warnings"]}
    assert "holdings_cap" in warn_codes
    assert "cash_buffer" in warn_codes
    # TSLA (No-Fly) should top full_exits, COREA should top trims
    assert s1["suggested_full_exits"][0]["symbol"] == "TSLA"
    assert s1["suggested_trims"][0]["symbol"] == "COREA"
    assert (s1["suggested_trims"][0]["recommended_trim_shares"] or 0) > 0

    # 3. Simulate One-In / One-Out (Exit TSLA + Trim COREA 80sh + Buy 150sh BUYC @ $80 = $12,000)
    sim2 = client.post(
        "/api/portfolio/swap/simulate",
        json={
            "buy_symbol": "BUYC",
            "buy_shares": 150.0,
            "buy_price": 80.0,
            "buy_sleeve": "core",
            "funding_legs": [
                {"symbol": "TSLA", "mode": "full_exit"},
                {"symbol": "COREA", "mode": "trim", "shares": 80.0},
            ],
        },
    )
    assert sim2.status_code == 200, sim2.text
    s2 = sim2.json()
    assert s2["holdings_count_after"] == 3
    assert s2["total_proceeds_usd"] == pytest.approx(2500.0 + 8000.0)
    assert s2["net_cash_delta_usd"] == pytest.approx(10500.0 - 12000.0)
    assert s2["cash_after"] == pytest.approx(58500.0)  # Above $50k buffer!
    assert "holdings_cap" not in {w["code"] for w in s2["warnings"]}
    assert "cash_buffer" not in {w["code"] for w in s2["warnings"]}

    # 4. Atomic rollback check: invalid funding leg (NOPE) leaves portfolio & cash untouched
    bad_exec = client.post(
        "/api/portfolio/swap/execute",
        json={
            "buy_symbol": "BUYC",
            "buy_shares": 100.0,
            "buy_price": 80.0,
            "funding_legs": [
                {"symbol": "TSLA", "mode": "full_exit"},
                {"symbol": "NOTREAL", "mode": "full_exit"},
            ],
        },
    )
    assert bad_exec.status_code == 400
    after_fail = client.get("/api/portfolio").json()
    assert after_fail["cash"] == pytest.approx(60_000.0)
    assert any(h["symbol"] == "TSLA" for h in after_fail["holdings"])
    assert not any(h["symbol"] == "BUYC" for h in after_fail["holdings"])

    # 5. Execute valid atomic swap cleanly
    ok_exec = client.post(
        "/api/portfolio/swap/execute",
        json={
            "buy_symbol": "BUYC",
            "buy_shares": 150.0,
            "buy_price": 80.0,
            "buy_sleeve": "core",
            "remove_from_prebuy": True,
            "funding_legs": [
                {"symbol": "TSLA", "mode": "full_exit"},
                {"symbol": "COREA", "mode": "trim", "shares": 80.0},
            ],
        },
    )
    assert ok_exec.status_code == 200, ok_exec.text
    res = ok_exec.json()
    assert res["sold_symbols"] == ["TSLA"]
    assert res["trimmed_symbols"] == ["COREA"]
    assert res["buy_symbol"] == "BUYC"
    assert res["portfolio"]["cash"] == pytest.approx(58500.0)
    held_syms = {h["symbol"] for h in res["portfolio"]["holdings"]}
    assert held_syms == {"COREA", "WEAKB", "BUYC"}
    # BUYC removed from prebuy_items cleanly
    assert all(i["symbol"] != "BUYC" for i in res["prebuy"]["items"])
