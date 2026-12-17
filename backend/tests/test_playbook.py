from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks.alerts import get_stock_alerts
from app.apps.stocks.playbook import (
    format_investor_profile_prompt_block,
    get_investor_profile,
    save_investor_profile,
)
from app.apps.stocks.prebuy import promote_prebuy_to_portfolio
from app.core import database
from app.core.metis_agent import _exec_socratic_stress_test


@pytest.fixture
def pb_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    db_file = tmp_path / "test_playbook.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    now = "2026-12-16T12:00:00+00:00"
    conn = database.get_connection(db_file)
    try:
        conn.execute(
            """
            INSERT INTO metis_memories (category, title, content, importance, pinned, source, created_at, updated_at)
            VALUES ('investing_rule', 'Do Not Chase', 'Challenge chasing extended breakouts above Pre-Buy entry.', 5, 1, 'user', ?, ?)
            """,
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, beta_24m, rsi_14, composite_score, signal_tier,
                model_bear_target, model_base_target, model_bull_target, model_asymmetry_rr,
                cycle_risk_level, durability_score
            ) VALUES
                ('CORE1', 'CORE1', 'Core Compounder Co', 'Technology', 'Software', 0, 1, 100.0, 1.05, 78.0, 84.0, 'Strong Buy', 80.0, 95.0, 130.0, 0.0, 'Low', 85),
                ('SWNG1', 'SWNG1', 'Swing Trade Co', 'Technology', 'Semiconductors', 0, 1, 100.0, 1.35, 79.0, 76.0, 'Buy', 80.0, 95.0, 125.0, 0.0, 'Moderate', 72),
                ('HURD1', 'HURD1', 'Hurdle Pass Co', 'Healthcare', 'Biotechnology', 0, 1, 100.0, 0.80, 45.0, 82.0, 'Strong Buy', 85.0, 130.0, 160.0, 2.0, 'Low', 80),
                ('LOWPT', 'LOWPT', 'Low Upside Co', 'Healthcare', 'Medical Devices', 0, 1, 100.0, 0.75, 52.0, 70.0, 'Buy', 75.0, 108.0, 120.0, 0.32, 'Low', 75)
            """
        )
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('portfolio_cash', '300000') "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
        )
        conn.commit()
    finally:
        conn.close()
    return db_file


def test_playbook_seeding_persistence_and_metis_import(pb_env):
    conn = database.get_connection(pb_env)
    try:
        prof = get_investor_profile(conn)
        assert prof["permanent_cash_buffer_usd"] == 250000.0
        assert prof["max_sector_weight_pct"] == 35.0
        assert prof["target_beta_min"] == 0.85
        assert prof["target_beta_max"] == 1.15
        assert prof["min_upside_to_base_pct"] == 18.0
        assert prof["min_asymmetry_rr"] == 1.75
        assert "Challenge chasing extended breakouts above Pre-Buy entry." in prof["playbook_rules"]

        # User deletes all rules -> deletion must persist (never re-seed)
        save_investor_profile(conn, {**prof, "playbook_rules": []})
        prof_after_del = get_investor_profile(conn)
        assert prof_after_del["playbook_rules"] == []
    finally:
        conn.close()

    with TestClient(main.app) as client:
        imp_resp = client.post("/api/settings/playbook/import-metis")
        assert imp_resp.status_code == 200
        rules = imp_resp.json()["playbook_rules"]
        assert "Challenge chasing extended breakouts above Pre-Buy entry." in rules

        # Re-importing same rules deduplicates cleanly
        imp_again = client.post("/api/settings/playbook/import-metis").json()
        assert len(imp_again["playbook_rules"]) == len(rules)

        # PUT custom playbook values
        upd = client.put(
            "/api/settings/playbook",
            json={
                "permanent_cash_buffer_usd": 200000.0,
                "max_sector_weight_pct": 30.0,
                "target_beta_min": 0.90,
                "target_beta_max": 1.10,
                "min_upside_to_base_pct": 20.0,
                "min_asymmetry_rr": 2.0,
                "playbook_rules": ["Custom rule one", "custom rule one"],
            },
        )
        assert upd.status_code == 200
        body = upd.json()
        assert body["permanent_cash_buffer_usd"] == 200000.0
        assert body["playbook_rules"] == ["Custom rule one"]


def test_barbell_cash_sector_cap_sleeves_and_alerts(pb_env):
    now = "2026-12-16T12:05:00+00:00"
    with TestClient(main.app) as client:
        # Hold CORE1 ($200k Tech) + SWNG1 ($150k Tech) -> Tech = 350 / (350 + 300 cash) = 53.8% (> 35% cap)
        r1 = client.post(
            "/api/portfolio/holdings",
            json={
                "symbol": "CORE1",
                "shares": 2000,
                "avg_cost": 95.0,
                "stop_loss": 98.0,  # within 3% of spot 100 -> near stop
                "sleeve": "core",
                "notes": "",
            },
        )
        assert r1.status_code == 200
        r2 = client.post(
            "/api/portfolio/holdings",
            json={
                "symbol": "SWNG1",
                "shares": 1500,
                "avg_cost": 95.0,
                "stop_loss": 98.0,
                "sleeve": "swing",
                "notes": "",
            },
        )
        assert r2.status_code == 200
        port = r2.json()

        assert port["permanent_cash_buffer_usd"] == pytest.approx(250000.0)
        assert port["deployable_cash_usd"] == pytest.approx(50000.0)
        assert "Technology" in port["sector_cap_breaches"]
        # weighted beta ~= (200*1.05 + 150*1.35)/350 = 1.178 -> above 1.15 band
        assert port["beta_band_status"] == "above"

        by_sym = {h["symbol"]: h for h in port["holdings"]}
        assert by_sym["CORE1"]["sleeve"] == "core"
        assert "Core Pullback (Near Stop)" in by_sym["CORE1"]["risk_flags"]
        assert "Sector Cap" in by_sym["CORE1"]["risk_flags"]
        assert by_sym["SWNG1"]["sleeve"] == "swing"
        assert "Near Stop" in by_sym["SWNG1"]["risk_flags"]

        # Quick PATCH sleeve switch
        p_resp = client.patch("/api/portfolio/holdings/SWNG1/sleeve", json={"sleeve": "turnaround"})
        assert p_resp.status_code == 200
        p_by = {h["symbol"]: h for h in p_resp.json()["holdings"]}
        assert p_by["SWNG1"]["sleeve"] == "turnaround"
        # Switch back to swing for alerts test
        client.patch("/api/portfolio/holdings/SWNG1/sleeve", json={"sleeve": "swing"})

    conn = database.get_connection(pb_env)
    try:
        alerts = get_stock_alerts(conn)["alerts"]
        alert_ids = {a["id"] for a in alerts}
        # Core suppresses MODEL_BASE_HIT & OVERBOUGHT; Swing keeps them
        assert "MODEL_BASE_HIT:CORE1" not in alert_ids
        assert "OVERBOUGHT:CORE1" not in alert_ids
        assert "MODEL_BASE_HIT:SWNG1" in alert_ids
        assert "OVERBOUGHT:SWNG1" in alert_ids
        assert "SECTOR_CAP_BREACH:Technology" in alert_ids

        core_near = next(a for a in alerts if a["id"] == "NEAR_STOP:CORE1")
        assert "(Core)" in core_near["title"]

        # Prompt block contains all key investor constraints
        block = format_investor_profile_prompt_block(conn, cash=300000.0)
        assert "250,000" in block
        assert "50,000" in block
        assert "35%" in block
        assert "18%" in block

        # Socratic stress test checks cash reserve, sector cap, and buy hurdles
        res, _ = _exec_socratic_stress_test(
            conn,
            {
                "topic_type": "stock_buy",
                "symbol": "LOWPT",
                "proposed_action": "Buy 1000 shares of LOWPT",
                "shares_or_amount": 1000,  # $100k > $50k deployable cash
            },
        )
        rf_text = " | ".join(res["red_flags"])
        assert "Buy Hurdle" in rf_text
        assert "Cash Barbell Reserve" in rf_text
    finally:
        conn.close()


def test_prebuy_buy_hurdles_and_sleeve_promote(pb_env):
    with TestClient(main.app) as client:
        client.post(
            "/api/prebuy",
            json={
                "symbol": "HURD1",
                "stage": "ready",
                "sleeve": "swing",
                "target_entry": 100.0,
                "stop_loss": 85.0,
                "price_target": 130.0,
                "planned_amount": 10000.0,
            },
        )
        pb_resp = client.post(
            "/api/prebuy",
            json={
                "symbol": "LOWPT",
                "stage": "pullback",
                "sleeve": "core",
                "target_entry": 95.0,
                "stop_loss": 75.0,
                "price_target": 108.0,
                "planned_amount": 8000.0,
            },
        )
        assert pb_resp.status_code == 200
        pb = pb_resp.json()
        assert pb["permanent_cash_buffer_usd"] == pytest.approx(250000.0)
        assert pb["deployable_cash_usd"] == pytest.approx(50000.0)

        items = {it["symbol"]: it for it in pb["items"]}
        assert items["HURD1"]["meets_buy_hurdle"] is True
        assert items["HURD1"]["sleeve"] == "swing"
        assert items["LOWPT"]["meets_buy_hurdle"] is False

    # Promote HURD1 and verify sleeve='swing' transfers into portfolio_holdings
    conn = database.get_connection(pb_env)
    try:
        res = promote_prebuy_to_portfolio(
            conn,
            symbol="HURD1",
            shares=50,
            avg_cost=100.0,
            deduct_cash=False,
        )
        port_by = {h["symbol"]: h for h in res["portfolio"]["holdings"]}
        assert port_by["HURD1"]["sleeve"] == "swing"
    finally:
        conn.close()


def test_extended_playbook_constraints_caps_and_exclusions(pb_env):
    with TestClient(main.app) as client:
        cur = client.get("/api/settings/playbook").json()
        assert cur["max_holdings"] == 19
        assert cur["max_core_weight_pct"] == 15.0
        assert cur["max_swing_weight_pct"] == 6.0
        assert cur["min_position_weight_pct"] == 2.0
        assert cur["cash_buffer_flexible"] is True
        assert cur["entry_pacing_style"] == "opportunistic_conviction"
        assert any("Chinese ADRs" in ex for ex in cur["no_fly_exclusions"])

        upd = client.put(
            "/api/settings/playbook",
            json={
                **cur,
                "max_holdings": 4,
                "max_core_weight_pct": 15.0,
                "max_swing_weight_pct": 6.0,
                "min_position_weight_pct": 2.0,
                "cash_buffer_flexible": True,
                "entry_pacing_style": "opportunistic_conviction",
                "no_fly_exclusions": ["No Chinese ADRs", "No leveraged ETFs"],
            },
        )
        assert upd.status_code == 200
        saved = upd.json()
        assert saved["max_holdings"] == 4
        assert saved["no_fly_exclusions"] == ["No Chinese ADRs", "No leveraged ETFs"]

        # CORE1 = $100k (24.7% > 15% core cap), SWNG1 = $30k (7.4% > 6% swing cap), HURD1 = $4k (0.99% < 2% floor)
        # Cash = $300k -> total ~$434k; holdings=3/4 -> "near_cap"
        client.post("/api/portfolio/holdings", json={"symbol": "CORE1", "shares": 1000, "avg_cost": 95.0, "sleeve": "core"})
        client.post("/api/portfolio/holdings", json={"symbol": "SWNG1", "shares": 300, "avg_cost": 95.0, "sleeve": "swing"})
        p3 = client.post("/api/portfolio/holdings", json={"symbol": "HURD1", "shares": 40, "avg_cost": 95.0, "sleeve": "core"})
        assert p3.status_code == 200
        port = p3.json()
        assert port["max_holdings"] == 4
        assert port["holdings_cap_status"] == "near_cap"
        assert "CORE1" in port["position_cap_breaches"]
        assert "SWNG1" in port["position_cap_breaches"]
        assert "HURD1" in port["sub_floor_positions"]

        by_sym = {h["symbol"]: h for h in port["holdings"]}
        assert any("Position Cap" in f for f in by_sym["CORE1"]["risk_flags"])
        assert any("Position Cap" in f for f in by_sym["SWNG1"]["risk_flags"])

    conn = database.get_connection(pb_env)
    try:
        block = format_investor_profile_prompt_block(conn, cash=300000.0)
        assert "Soft Reserve" in block
        assert "at most 4 stocks (currently 3/4)" in block
        assert "One-In / One-Out" in block
        assert "max 15% per Core winner" in block
        assert "max 6% per Swing/Turnaround" in block
        assert "2.0% minimum meaningful position floor" in block
        assert "No Chinese ADRs; No leveraged ETFs" in block
    finally:
        conn.close()
