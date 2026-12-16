from datetime import datetime, timezone
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.stocks import endgame as stocks_endgame
from app.apps.stocks import lean_guardrails, portfolio as stocks_portfolio
from app.apps.stocks.endgame_models import EndgameAccount, EndgamePlan
from app.core import database, metis_agent


@pytest.fixture
def guardrails_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_lean_guardrails_core.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    database.init_db(core_db)
    return core_db, TestClient(main.app)


@pytest.mark.parametrize(
    "kwargs,expected_passed,expected_rules",
    [
        (
            {
                "symbol": "AAPL",
                "cash_usd": 25000.0,
                "portfolio_total_usd": 100000.0,
                "existing_position_usd": 5000.0,
                "trade_amount_usd": 8000.0,
                "max_position_bps": 1500,
                "min_cash_buffer_usd": 10000.0,
                "plan": {
                    "entry_usd": 180.0,
                    "stop_usd": 165.0,
                    "target_usd": 215.0,
                    "min_rr_bps": 20000,
                },
                "endgame": {
                    "cash_reserve_usd": 250000.0,
                    "annual_spend_usd": 110000.0,
                    "min_cash_months": 24,
                    "projected_magi_usd": 150000.0,
                    "roth_conversion_usd": 50000.0,
                    "irmaa_cliff_usd": 212000.0,
                },
            },
            True,
            [],
        ),
        (
            {
                "symbol": "NVDA",
                "cash_usd": 12000.0,
                "portfolio_total_usd": 100000.0,
                "existing_position_usd": 10000.0,
                "trade_amount_usd": 8000.0,
                "max_position_bps": 1500,
                "min_cash_buffer_usd": 6000.0,
            },
            False,
            ["cash_buffer", "max_position_weight"],
        ),
        (
            {
                "symbol": "MSFT",
                "cash_usd": 50000.0,
                "portfolio_total_usd": 100000.0,
                "existing_position_usd": 0.0,
                "trade_amount_usd": 5000.0,
                "max_position_bps": 1500,
                "min_cash_buffer_usd": 5000.0,
                "plan": {
                    "entry_usd": 400.0,
                    "stop_usd": 410.0,
                    "target_usd": 430.0,
                    "min_rr_bps": 20000,
                },
            },
            False,
            ["plan_geometry", "min_reward_risk"],
        ),
        (
            {
                "symbol": "SPY",
                "cash_usd": 50000.0,
                "portfolio_total_usd": 200000.0,
                "existing_position_usd": 0.0,
                "trade_amount_usd": 10000.0,
                "max_position_bps": 1500,
                "min_cash_buffer_usd": 10000.0,
                "plan": {
                    "entry_usd": 500.0,
                    "stop_usd": 480.0,
                    "target_usd": 525.0,
                    "min_rr_bps": 20000,
                },
            },
            False,
            ["min_reward_risk"],
        ),
        (
            {
                "endgame": {
                    "cash_reserve_usd": 180000.0,
                    "annual_spend_usd": 110000.0,
                    "min_cash_months": 24,
                    "projected_magi_usd": 195000.0,
                    "roth_conversion_usd": 30000.0,
                    "irmaa_cliff_usd": 212000.0,
                },
            },
            False,
            ["endgame_cash_buffer", "irmaa_cliff"],
        ),
    ],
)
def test_lean_binary_and_python_fallback_parity(kwargs, expected_passed, expected_rules):
    lean_res = lean_guardrails.verify_guardrails(**kwargs, force_fallback=False)
    py_res = lean_guardrails.verify_guardrails(**kwargs, force_fallback=True)

    assert py_res["engine"] == "python_fallback"
    if lean_guardrails.get_guardrail_binary_path() is not None:
        assert lean_res["engine"] == "lean4_verified"

    assert lean_res["passed"] is expected_passed
    assert py_res["passed"] is expected_passed
    assert [v["rule"] for v in lean_res["violations"]] == expected_rules
    assert [v["rule"] for v in py_res["violations"]] == expected_rules
    assert [v["theorem_ref"] for v in lean_res["violations"]] == [
        v["theorem_ref"] for v in py_res["violations"]
    ]


def test_guardrails_http_status_and_live_endpoints(guardrails_client):
    core_db, client = guardrails_client

    st_res = client.get("/api/stocks/guardrails/status")
    assert st_res.status_code == 200
    st_body = st_res.json()
    assert len(st_body["proved_theorems"]) == 8
    theorem_names = {t["name"] for t in st_body["proved_theorems"]}
    assert {
        "checkTrade_sound",
        "checkTradePlan_passed_implies_stop_lt_target",
        "endgameCashBufferOk_24m_implies_two_years",
        "checkEndgame_sound",
    }.issubset(theorem_names)

    # Explicit failing combined payload
    fail_res = client.post(
        "/api/stocks/guardrails/verify",
        json={
            "symbol": "AAPL",
            "cash_usd": 5000.0,
            "portfolio_total_usd": 50000.0,
            "existing_position_usd": 5000.0,
            "trade_amount_usd": 4500.0,
            "max_position_bps": 1500,
            "min_cash_buffer_usd": 2000.0,
            "plan": {
                "entry_usd": 200.0,
                "stop_usd": 205.0,
                "target_usd": 220.0,
                "min_rr_bps": 20000,
            },
            "endgame": {
                "cash_reserve_usd": 100000.0,
                "annual_spend_usd": 90000.0,
                "min_cash_months": 24,
                "projected_magi_usd": 190000.0,
                "roth_conversion_usd": 35000.0,
                "irmaa_cliff_usd": 212000.0,
            },
        },
    )
    assert fail_res.status_code == 200
    fail_body = fail_res.json()
    assert fail_body["passed"] is False
    assert fail_body["checked_sections"] == ["trade", "plan", "endgame"]
    assert {v["rule"] for v in fail_body["violations"]} == {
        "cash_buffer",
        "max_position_weight",
        "plan_geometry",
        "min_reward_risk",
        "endgame_cash_buffer",
        "irmaa_cliff",
    }
    by_rule = {v["rule"]: v["message"] for v in fail_body["violations"]}
    assert "$500" in by_rule["cash_buffer"]
    assert "$2,000" in by_rule["cash_buffer"]
    assert "200000c" not in by_rule["cash_buffer"]
    assert "$9,500" in by_rule["max_position_weight"]
    assert "15%" in by_rule["max_position_weight"]
    assert "$100,000" in by_rule["endgame_cash_buffer"]
    assert "$180,000" in by_rule["endgame_cash_buffer"]
    assert "$90,000/yr" in by_rule["endgame_cash_buffer"]
    assert "$225,000" in by_rule["irmaa_cliff"]
    assert "$212,000" in by_rule["irmaa_cliff"]

    # Live portfolio verification against SQLite holdings & cash
    conn = database.get_connection(core_db)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO stocks (symbol, name, price) VALUES ('NVDA', 'NVIDIA', 100.0)"
        )
        stocks_portfolio.update_portfolio_cash(conn, 20000.0)
        stocks_portfolio.upsert_holding(
            conn,
            symbol="NVDA",
            shares=100,
            avg_cost=100.0,
            adjust_cash=False,
        )
        conn.commit()
    finally:
        conn.close()

    live_trade_res = client.post(
        "/api/stocks/guardrails/verify",
        json={
            "symbol": "NVDA",
            "use_live_portfolio": True,
            "trade_amount_usd": 5000.0,
            "min_cash_buffer_usd": 10000.0,
        },
    )
    assert live_trade_res.status_code == 200
    live_trade_body = live_trade_res.json()
    # Live portfolio: NVDA=10k + Cash=20k -> total=30k; 10k+5k = 15k (50% > 15% cap)
    assert live_trade_body["passed"] is False
    rules = {v["rule"] for v in live_trade_body["violations"]}
    assert "max_position_weight" in rules
    assert "cash_buffer" not in rules

    # Live Endgame verification avoids double-counting Roth inside MAGI
    conn = database.get_connection(core_db)
    try:
        plan = EndgamePlan(
            primary_age=63,
            primary_retire_age=63,
            spouse_age=62,
            spouse_retire_age=62,
            base_annual_spending=90000.0,
            roth_conversion_bracket_pct=22.0,
            roth_conversion_end_age=72,
            accounts=[
                EndgameAccount(
                    id="cash1",
                    name="Cash Reserve",
                    account_type="cash",
                    owner="joint",
                    balance=250000.0,
                ),
                EndgameAccount(
                    id="trad1",
                    name="Traditional IRA",
                    account_type="traditional",
                    owner="joint",
                    balance=800000.0,
                ),
            ],
        )
        stocks_endgame.save_plan(conn, plan)
    finally:
        conn.close()

    eg_res = client.post(
        "/api/stocks/guardrails/verify",
        json={
            "use_live_endgame": True,
            "min_cash_months": 24,
            "irmaa_cliff_usd": 212000.0,
        },
    )
    assert eg_res.status_code == 200
    eg_body = eg_res.json()
    assert eg_body["checked_sections"] == ["endgame"]
    assert eg_body["audited_primary_age"] is not None
    # Cash 250k >= 2 * 90k -> no cash buffer violation, and projected_magi + roth == full MAGI (not double-counted)
    eg_inputs = eg_body["inputs_cents"]["endgame"]
    conn = database.get_connection(core_db)
    try:
        proj = stocks_endgame.run_endgame_projection(conn, plan)
    finally:
        conn.close()
    audited_row = next(y for y in proj.yearly if y.year == eg_body["audited_year"])
    combined_cents = eg_inputs["projected_magi_cents"] + eg_inputs["roth_conversion_cents"]
    assert abs(combined_cents - lean_guardrails.dollars_to_nat_cents(audited_row.magi_real)) <= 2


def test_metis_stress_test_and_stage_trade_include_lean_guardrails(guardrails_client):
    core_db, _ = guardrails_client
    now = datetime.now(timezone.utc).isoformat()
    conn = database.get_connection(core_db)
    try:
        stocks_portfolio.update_portfolio_cash(conn, 5000.0)
        stocks_portfolio.upsert_holding(
            conn,
            symbol="AAPL",
            shares=50,
            avg_cost=200.0,
            adjust_cash=False,
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, name, price, pe_fwd, peg_fwd, rsi_14, signal_tier, composite_score, last_updated)
            VALUES ('AAPL', 'Apple', 200.0, 28.0, 1.8, 52.0, 'Buy', 75.0, ?)
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, notes, added_at, updated_at)
            VALUES ('AAPL', 'ready', 195.0, 185.0, 215.0, 'Add on dip', ?, ?)
            """,
            (now, now),
        )
        conn.commit()

        cards: Dict[str, Dict[str, Any]] = {}
        soc_out, _ = metis_agent.execute_metis_tool(
            conn,
            "socratic_stress_test",
            {
                "topic_type": "stock_buy",
                "symbol": "AAPL",
                "proposed_action": "Buy 50 shares of AAPL",
                "shares_or_amount": 50,
            },
            cards,
        )
        assert "lean_guardrails" in soc_out["facts"]
        assert soc_out["facts"]["lean_guardrails"]["passed"] is False
        assert any(f.startswith("Lean Guardrail (") for f in soc_out["red_flags"])

        # Retirement stress test populates lean_endgame_guardrails
        ret_out, _ = metis_agent.execute_metis_tool(
            conn,
            "socratic_stress_test",
            {
                "topic_type": "retirement",
                "proposed_action": "Check my retirement readiness and cash buffer",
            },
            {},
        )
        assert "lean_endgame_guardrails" in ret_out["facts"]

        # Staging a trade exceeding cash attaches lean_guardrails and flags card badge
        stage_cards: Dict[str, Dict[str, Any]] = {}
        staged, _ = metis_agent.execute_metis_tool(
            conn,
            "stage_guarded_financial_action",
            {
                "action_type": "portfolio_trade",
                "symbol": "AAPL",
                "trade_side": "buy",
                "shares": 50,
                "price": 200.0,
                "notes": "Over-budget buy",
            },
            stage_cards,
        )
        assert staged["lean_guardrails"]["passed"] is False
        assert staged["pending_action"]["payload"]["lean_guardrails"]["passed"] is False
        assert "Guardrail warning:" in staged["pending_action"]["summary"]
        card = stage_cards[f"metis-pending-{staged['pending_action']['id']}"]
        assert card["badge"] == "Guardrail Alert"
    finally:
        conn.close()


def test_guardrail_defaults_persist_in_sqlite_and_feed_metis(guardrails_client):
    core_db, client = guardrails_client

    # Initial defaults come from SQLite settings schema
    d0 = client.get("/api/stocks/guardrails/defaults")
    assert d0.status_code == 200
    assert d0.json() == {
        "max_position_pct": 15.0,
        "min_cash_buffer_usd": 0.0,
        "min_rr": 1.5,
        "endgame_cash_months": 24,
        "endgame_irmaa_cliff_usd": 212000.0,
    }

    # Update via dedicated endpoint
    upd = client.put(
        "/api/stocks/guardrails/defaults",
        json={
            "max_position_pct": 10.0,
            "min_cash_buffer_usd": 15000.0,
            "min_rr": 2.0,
            "endgame_cash_months": 6,
            "endgame_irmaa_cliff_usd": 266000.0,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["endgame_cash_months"] == 6
    assert upd.json()["min_cash_buffer_usd"] == 15000.0

    # Reflected in GET /api/settings, and calling PUT /api/settings without guardrails keeps them intact
    cfg = client.get("/api/settings").json()
    assert cfg["guardrails"]["max_position_pct"] == 10.0
    assert cfg["guardrails"]["min_cash_buffer_usd"] == 15000.0

    keep_res = client.put(
        "/api/settings",
        json={
            "weights": cfg["weights"],
            "thresholds": cfg["thresholds"],
            "refresh_interval_minutes": cfg["refresh_interval_minutes"],
        },
    )
    assert keep_res.status_code == 200
    assert keep_res.json()["guardrails"]["endgame_cash_months"] == 6

    # Seed Endgame with $60k cash & $110k/yr spend -> passes 6m buffer ($55k) saved in SQLite
    conn = database.get_connection(core_db)
    try:
        plan = EndgamePlan(
            primary_age=55,
            primary_retire_age=65,
            spouse_age=54,
            spouse_retire_age=65,
            base_annual_spending=110000.0,
            accounts=[
                EndgameAccount(
                    id="cash_only",
                    name="Cash Reserve",
                    account_type="cash",
                    owner="joint",
                    balance=60000.0,
                ),
            ],
        )
        stocks_endgame.save_plan(conn, plan)

        # Also seed cash $20k + NVDA $0 -> buying $8k violates saved $15k cash buffer in Metis!
        stocks_portfolio.update_portfolio_cash(conn, 20000.0)
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, name, price, pe_fwd, peg_fwd, rsi_14, signal_tier, composite_score, last_updated)
            VALUES ('NVDA', 'NVIDIA', 100.0, 25.0, 1.4, 50.0, 'Buy', 80.0, ?)
            """,
            (now,),
        )
        conn.commit()
    finally:
        conn.close()

    eg_verify = client.post(
        "/api/stocks/guardrails/verify",
        json={"use_live_endgame": True},
    )
    assert eg_verify.status_code == 200
    assert eg_verify.json()["passed"] is True
    assert eg_verify.json()["inputs_cents"]["endgame"]["min_cash_months"] == 6

    # Metis socratic_stress_test inherits saved $15k cash buffer & 10% cap from SQLite
    conn = database.get_connection(core_db)
    try:
        soc_out, _ = metis_agent.execute_metis_tool(
            conn,
            "socratic_stress_test",
            {
                "topic_type": "stock_buy",
                "symbol": "NVDA",
                "proposed_action": "Buy 80 shares of NVDA ($8,000)",
                "shares_or_amount": 80,
            },
            {},
        )
        lg = soc_out["facts"]["lean_guardrails"]
        assert lg["passed"] is False
        assert {v["rule"] for v in lg["violations"]} == {"cash_buffer", "max_position_weight"}
        assert any("$15,000" in f for f in soc_out["red_flags"])
    finally:
        conn.close()
