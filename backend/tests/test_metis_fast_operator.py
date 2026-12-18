from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import alpha_lock, database
from app.core.metis_agent import _exec_socratic_stress_test, run_metis_turn
from app.core.metis_db import create_task, update_task


@pytest.fixture
def fast_op_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    db_file = tmp_path / "test_metis_fast_operator.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    now = "2026-12-17T12:00:00+00:00"
    conn = database.get_connection(db_file)
    try:
        stocks = [
            (
                "NVDA",
                "NVDA",
                "NVIDIA Corp",
                "Technology",
                "Semiconductors",
                0,
                1,
                140.0,
                3_400_000_000_000.0,
                30.0,
                32.0,
                0.35,
                0.30,
                0.34,
                4.6,
                4.2,
                0.2,
                30_000_000_000.0,
                1.4,
                110.0,
                175.0,
                215.0,
                2.1,
                "Moderate",
                85,
                84.0,
                "Strong Buy",
                now,
            ),
            (
                "COST",
                "COST",
                "Costco Wholesale",
                "Consumer Defensive",
                "Discount Stores",
                0,
                1,
                910.0,
                400_000_000_000.0,
                45.0,
                38.0,
                0.11,
                0.08,
                0.09,
                20.0,
                19.5,
                0.5,
                12_000_000_000.0,
                0.78,
                790.0,
                1080.0,
                1240.0,
                1.9,
                "Low",
                94,
                77.0,
                "Buy",
                now,
            ),
            (
                "BABA",
                "BABA",
                "Alibaba Group ADR",
                "Consumer Cyclical",
                "Internet Retail",
                0,
                1,
                88.0,
                210_000_000_000.0,
                9.5,
                8.0,
                0.10,
                0.06,
                0.08,
                9.2,
                8.9,
                0.3,
                40_000_000_000.0,
                1.1,
                72.0,
                105.0,
                130.0,
                1.1,
                "Moderate",
                60,
                68.0,
                "Buy",
                now,
            ),
            (
                "AAPL",
                "AAPL",
                "Apple Inc",
                "Technology",
                "Consumer Electronics",
                0,
                1,
                220.0,
                3_300_000_000_000.0,
                29.0,
                27.0,
                0.10,
                0.07,
                0.09,
                7.6,
                7.4,
                0.4,
                50_000_000_000.0,
                1.1,
                185.0,
                250.0,
                285.0,
                1.2,
                "Low",
                88,
                79.0,
                "Buy",
                now,
            ),
            (
                "GOOG",
                "GOOG",
                "Alphabet Inc",
                "Communication Services",
                "Internet Content",
                0,
                1,
                195.0,
                2_400_000_000_000.0,
                22.0,
                19.0,
                0.16,
                0.12,
                0.15,
                8.9,
                8.5,
                0.2,
                95_000_000_000.0,
                1.05,
                165.0,
                235.0,
                275.0,
                1.8,
                "Low",
                87,
                82.0,
                "Strong Buy",
                now,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, market_cap, pe_fwd, price_to_cf, eps_growth_fwd, revenue_fwd, ebitda_fwd,
                eps_estimate, eps_actual, debt_to_fcf, total_cash, beta_24m,
                model_bear_target, model_base_target, model_bull_target, model_asymmetry_rr,
                cycle_risk_level, durability_score, composite_score, signal_tier, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            stocks,
        )
        conn.executemany(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, updated_at) VALUES (?, ?, ?, ?)",
            [
                ("NVDA", 50, 120.0, now),
                ("AAPL", 20, 200.0, now),
                ("GOOG", 15, 175.0, now),
            ],
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, added_at, updated_at)
            VALUES ('COST', 'ready', 915.0, 840.0, 1080.0, 12000.0, ?, ?)
            """,
            (now, now),
        )
        # Set tight max_holdings = 3 (schema minimum) so 3 held positions triggers the cap
        from app.apps.stocks.playbook import save_investor_profile

        save_investor_profile(
            conn,
            {
                "max_holdings": 3,
                "no_fly_exclusions": ["Chinese ADR"],
            },
        )
        conn.commit()
    finally:
        conn.close()
    return db_file


def test_alpha_slash_commands_and_alpha_lock(fast_op_env):
    conn = database.get_connection(fast_op_env)
    try:
        t1 = create_task(conn, title="Check COST strike entry", app_tag="alpha")
        tok = alpha_lock.set_alpha_unlocked_context(True)
        try:
            chk = run_metis_turn(conn, "/check COST")
            assert chk["timings"]["fast_path"] is True
            assert chk["timings"]["llm_calls"] == 0
            assert "Playbook Max Buy" in chk["reply"]
            assert any(c.get("action_hash") == "#/portfolio?swap_buy=COST" for c in chk["cards"])

            pb = run_metis_turn(conn, "/playbook")
            assert pb["timings"]["fast_path"] is True
            assert "3/3 holdings" in pb["reply"]

            st = run_metis_turn(conn, "/strikes")
            assert st["timings"]["fast_path"] is True
            assert "COST" in st["reply"]
            assert "IN ZONE" in st["reply"]

            sw = run_metis_turn(conn, "/swap COST from NVDA $12000")
            assert sw["timings"]["fast_path"] is True
            assert "NVDA" in sw["reply"]
            assert any(
                "swap_buy=COST" in str(c.get("action_hash") or "") and "swap_sell=NVDA" in str(c.get("action_hash") or "")
                for c in sw["cards"]
            )

            dn = run_metis_turn(conn, f"/done {t1['id']}")
            assert dn["timings"]["fast_path"] is True
            assert f"#{t1['id']}" in dn["reply"]
        finally:
            alpha_lock.reset_alpha_unlocked_context(tok)

        # Alpha Lock security: financial slash commands must block & not leak data when locked
        locked_tok = alpha_lock.set_alpha_unlocked_context(False)
        try:
            for cmd in ("/check COST", "/playbook", "/strikes", "/swap COST from NVDA"):
                res = run_metis_turn(conn, cmd)
                assert res["timings"]["fast_path"] is True
                assert "PIN-locked" in res["reply"]
                assert "COST" not in res["reply"] or cmd.startswith("/check") is False
                assert "910" not in res["reply"]
                assert res["cards"] == []
        finally:
            alpha_lock.reset_alpha_unlocked_context(locked_tok)
    finally:
        conn.close()


def test_bulk_task_triage_and_stress_test_playbook_rules(fast_op_env):
    conn = database.get_connection(fast_op_env)
    try:
        t_over = create_task(conn, title="Overdue task", due_at="2020-01-01T10:00:00+00:00")
        t_done = create_task(conn, title="Completed task")
        update_task(conn, t_done["id"], status="done")

        # Verify socratic_stress_test flags both No-Fly (BABA) and Holdings Cap + Swap suggestion (COST)
        res_baba, _ = _exec_socratic_stress_test(
            conn,
            {"topic_type": "stock_buy", "symbol": "BABA", "proposed_action": "Buy BABA"},
        )
        assert any("No-Fly" in f for f in res_baba["red_flags"])

        res_cost, _ = _exec_socratic_stress_test(
            conn,
            {"topic_type": "stock_buy", "symbol": "COST", "proposed_action": "Buy COST"},
        )
        assert any("Holdings Cap" in f for f in res_cost["red_flags"])
        assert "AAPL" in " ".join(res_cost["facts"].get("swap_suggestions") or [])
    finally:
        conn.close()

    with TestClient(main.app) as client:
        defer_resp = client.post("/api/metis/tasks/bulk", json={"action": "defer_overdue"})
        assert defer_resp.status_code == 200
        ddata = defer_resp.json()
        assert ddata["affected"] == 1
        assert all(t["is_overdue"] is False for t in ddata["tasks"] if t["id"] == t_over["id"])

        clear_resp = client.post("/api/metis/tasks/bulk", json={"action": "clear_done"})
        assert clear_resp.status_code == 200
        cdata = clear_resp.json()
        assert cdata["affected"] == 1
        assert all(t["id"] != t_done["id"] for t in cdata["tasks"])
