"""Offline tests for Metis Portfolio (6:00 PM ET Long/Short paper game)."""

from __future__ import annotations

from datetime import date, datetime, timezone
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.apps.stocks import metis_portfolio as mp
from app.apps.stocks.db import get_alpha_connection, reset_alpha_db_state
from app.apps.stocks.routers import metis_portfolio as mp_router
from app.core import database


def _setup_dbs(tmp_path, monkeypatch):
    alpha_db = tmp_path / "alpha_mp.db"
    core_db = tmp_path / "core_mp.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setenv("ALPHA_DB_PATH", str(alpha_db))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    reset_alpha_db_state()
    database.init_db()
    core_conn = database.get_connection()
    alpha_conn = get_alpha_connection()
    mp.ensure_metis_portfolio_tables(alpha_conn)
    return core_conn, alpha_conn


def _seed_universe(conn: sqlite3.Connection):
    now_iso = datetime.now(timezone.utc).isoformat()
    stocks = [
        # Benchmarks / ETFs (must be excluded from picks)
        ("SPY", "SPDR S&P 500", "Index", 500.0, 0.005, 500.0, 504.0, 498.0, 1.0, 0.04, 0.01, 55.0, 495.0, 485.0, 460.0, 0.8, 60.0, 60.0, 60.0, 60.0, "Hold", 520.0, 1, "sp500", None),
        ("QQQ", "Invesco QQQ", "ETF", 440.0, 0.01, 438.0, 442.0, 437.0, 1.1, 0.08, 0.01, 62.0, 430.0, 415.0, 390.0, 1.2, 80.0, 75.0, 70.0, 82.0, "Buy", 490.0, 0, "etfs", None),
        # Rising Stars (strong momentum, healthy RSI, >SMA50, MACD+, PT upside)
        ("NVDA", "NVIDIA", "Tech", 140.0, 0.025, 137.0, 142.0, 136.0, 1.6, 0.22, 0.01, 60.0, 134.0, 125.0, 110.0, 2.5, 88.0, 90.0, 85.0, 89.0, "Strong Buy", 180.0, 0, "sp500", None),
        ("MSFT", "Microsoft", "Tech", 430.0, 0.015, 425.0, 432.0, 424.0, 0.9, 0.14, 0.01, 56.0, 420.0, 408.0, 390.0, 1.4, 82.0, 78.0, 88.0, 80.0, "Buy", 510.0, 0, "sp500", None),
        ("AVGO", "Broadcom", "Tech", 210.0, 0.020, 206.0, 212.0, 205.0, 1.3, 0.18, 0.01, 61.0, 202.0, 190.0, 170.0, 1.9, 84.0, 82.0, 80.0, 85.0, "Strong Buy", 260.0, 0, "sp500", None),
        # Floundering Shorts (weak momentum, <SMA50, MACD-, overvalued vs PT, high SI)
        ("WEAK", "WeakCorp", "Consumer", 50.0, -0.03, 52.0, 52.5, 49.5, 1.4, -0.25, 0.12, 34.0, 55.0, 62.0, 70.0, -2.1, 25.0, 22.0, 30.0, 20.0, "Sell", 35.0, 0, "sp500", None),
        ("FLOP", "FlopInc", "Retail", 80.0, -0.02, 82.0, 83.0, 79.0, 1.3, -0.18, 0.09, 38.0, 86.0, 94.0, 102.0, -1.5, 30.0, 28.0, 35.0, 26.0, "Sell", 60.0, 0, "sp500", None),
        ("DRAG", "DragCo", "Industrial", 40.0, -0.015, 41.0, 41.2, 39.5, 1.1, -0.14, 0.08, 40.0, 43.0, 47.0, 52.0, -0.9, 33.0, 30.0, 38.0, 32.0, "Hold", 30.0, 0, "sp500", None),
    ]
    conn.executemany(
        """
        INSERT INTO stocks (
            symbol, name, sector, price, change_pct, open_price, day_high, day_low,
            beta_24m, perf_3m, short_interest, rsi_14, sma_20, sma_50, sma_200, macd_hist,
            composite_score, growth_score, health_score, technical_score, signal_tier,
            model_base_target, is_benchmark, universe_pack, next_earnings_date, last_updated
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [(*s, now_iso) for s in stocks],
    )
    conn.commit()


def test_us_market_day_and_schedule_gating(tmp_path, monkeypatch):
    core_conn, alpha_conn = _setup_dbs(tmp_path, monkeypatch)
    try:
        assert mp.is_us_market_day(date(2026, 12, 30)) is True   # Wed
        assert mp.is_us_market_day(date(2026, 12, 26)) is False  # Sat
        assert mp.is_us_market_day(date(2026, 12, 25)) is False  # Christmas
        assert mp.is_us_market_day(date(2026, 7, 3)) is False    # Observed July 4
        assert mp.is_us_market_day(date(2026, 4, 3)) is False    # Good Friday 2026
        assert mp.is_us_market_day(date(2026, 11, 26)) is False  # Thanksgiving 2026

        # Before 6 PM ET (21:00 UTC = 16:00 EST) -> not due
        due, reason = mp.should_run_scheduled_session(
            alpha_conn, now_utc=datetime(2026, 12, 30, 21, 0, tzinfo=timezone.utc)
        )
        assert due is False
        assert "6:00 PM ET" in reason

        # At/after 6 PM ET (23:05 UTC = 18:05 EST) -> due
        due, _ = mp.should_run_scheduled_session(
            alpha_conn, now_utc=datetime(2026, 12, 30, 23, 5, tzinfo=timezone.utc)
        )
        assert due is True

        _seed_universe(alpha_conn)
        res = mp.run_metis_portfolio_session(
            alpha_conn,
            force=False,
            now_utc=datetime(2026, 12, 30, 23, 5, tzinfo=timezone.utc),
            core_conn=core_conn,
        )
        assert res["status"] == "completed"

        # Already ran -> scheduler skips cleanly
        due_after, reason_after = mp.should_run_scheduled_session(
            alpha_conn, now_utc=datetime(2026, 12, 30, 23, 30, tzinfo=timezone.utc)
        )
        assert due_after is False
        assert "Already ran" in reason_after
    finally:
        alpha_conn.close()
        core_conn.close()


def test_collateral_accounting_invariant_and_intraday_fills(tmp_path, monkeypatch):
    core_conn, alpha_conn = _setup_dbs(tmp_path, monkeypatch)
    try:
        _seed_universe(alpha_conn)
        season = mp.ensure_active_season(alpha_conn)
        now_iso = datetime.now(timezone.utc).isoformat()

        # Open Long NVDA $10k @ $100 (100 shares)
        long_res = mp._open_position(
            alpha_conn, season, symbol="NVDA", company_name="NVIDIA", sector="Tech",
            side="long", price=100.0, notional=10_000.0, stop_loss=92.0, take_profit=115.0,
            conviction="high", entry_score=88.0, thesis="Breakout", catalysts=["MACD+"],
            trade_date="2026-12-29", now_iso=now_iso,
        )
        assert long_res is not None
        # Open Short WEAK $10k @ $50 (200 shares)
        short_res = mp._open_position(
            alpha_conn, season, symbol="WEAK", company_name="WeakCorp", sector="Consumer",
            side="short", price=50.0, notional=10_000.0, stop_loss=55.0, take_profit=42.0,
            conviction="high", entry_score=82.0, thesis="Breakdown", catalysts=["MACD-"],
            trade_date="2026-12-29", now_iso=now_iso,
        )
        assert short_res is not None
        assert season["cash"] == 80_000.0

        # Scale into NVDA (+$5k @ $105)
        nvda_row = alpha_conn.execute("SELECT * FROM metis_portfolio_positions WHERE symbol='NVDA'").fetchone()
        mp._add_tranche(alpha_conn, season, nvda_row, price=105.0, notional=5_000.0, trade_date="2026-12-30", now_iso=now_iso)
        assert season["cash"] == 75_000.0

        live_map = {"NVDA": (110.0, 0.02), "WEAK": (46.0, -0.03)}
        totals = mp._compute_book_totals(alpha_conn, season, live_map)
        expected_eq = 100_000.0 + totals["realized_pnl"] + totals["unrealized_pnl"]
        assert abs(totals["equity"] - expected_eq) < 0.05

        # Gap-open Take-Profit on Long NVDA (open 118 >= TP 115) & Stop-Loss on Short WEAK (high 56 >= SL 55)
        fills = mp.check_and_execute_stops_targets(
            alpha_conn, season, trade_date="2026-12-30",
            ohlc_map={
                "NVDA": {"open": 118.0, "high": 120.0, "low": 114.0, "close": 117.0},
                "WEAK": {"open": 51.0, "high": 56.0, "low": 49.0, "close": 52.0},
            },
            now_iso=now_iso,
        )
        assert len(fills) == 2
        nvda_fill = next(f for f in fills if f["symbol"] == "NVDA")
        weak_fill = next(f for f in fills if f["symbol"] == "WEAK")
        assert nvda_fill["action"] == "take_profit"
        assert nvda_fill["price"] == 118.0  # gap-up open fill
        assert weak_fill["action"] == "stop_loss"
        assert weak_fill["price"] == 55.0   # intraday stop fill
        assert weak_fill["pnl"] == -1_000.0
        # Final cash equals starting capital + realized P&L
        assert abs(season["cash"] - (100_000.0 + season["realized_pnl"])) < 0.05
    finally:
        alpha_conn.close()
        core_conn.close()


def test_shortlist_cloud_llm_and_fallback(tmp_path, monkeypatch):
    core_conn, alpha_conn = _setup_dbs(tmp_path, monkeypatch)
    try:
        _seed_universe(alpha_conn)
        sl = mp.build_quant_shortlists(alpha_conn, limit=5)
        rs_syms = [c["symbol"] for c in sl["rising_stars"]]
        fl_syms = [c["symbol"] for c in sl["floundering"]]
        assert "SPY" not in rs_syms and "QQQ" not in rs_syms
        assert "NVDA" in rs_syms
        assert "WEAK" in fl_syms

        # Mock Cloud LLM PM success
        monkeypatch.setattr(
            mp,
            "call_gemini_cloud_only_json",
            lambda conn, prompt, **kwargs: (
                {
                    "rising_star": {
                        "symbol": "MSFT",
                        "conviction": "high",
                        "stop_loss": 405.0,
                        "take_profit": 475.0,
                        "thesis": "Cloud momentum accelerating cleanly above SMA50.",
                        "catalysts": ["MACD+", "PT upside"],
                    },
                    "floundering": {
                        "symbol": "FLOP",
                        "conviction": "medium",
                        "stop_loss": 88.0,
                        "take_profit": 66.0,
                        "thesis": "Margin compression below key moving averages.",
                        "catalysts": ["< SMA50", "High SI"],
                    },
                    "manage_actions": [],
                    "journal_entry": "Rotating into MSFT strength and shorting FLOP breakdown.",
                    "market_note": "Constructive breadth.",
                },
                "gemini-test-model",
            ),
        )
        res = mp.run_metis_portfolio_session(
            alpha_conn,
            force=True,
            now_utc=datetime(2026, 12, 30, 23, 5, tzinfo=timezone.utc),
            core_conn=core_conn,
        )
        assert res["engine_mode"] == "cloud_llm"
        assert res["session"]["rising_star_symbol"] == "MSFT"
        assert res["session"]["floundering_symbol"] == "FLOP"

        # Verify in-app nudge created
        nudge = core_conn.execute(
            "SELECT category, title FROM metis_nudges WHERE category = 'metis_portfolio'"
        ).fetchone()
        assert nudge is not None
        assert "MSFT" in nudge["title"]

        # Force fallback on LLM error
        def _boom(*args, **kwargs):
            raise RuntimeError("offline")

        monkeypatch.setattr(mp, "call_gemini_cloud_only_json", _boom)
        res_fb = mp.run_metis_portfolio_session(
            alpha_conn,
            force=True,
            now_utc=datetime(2026, 12, 31, 23, 5, tzinfo=timezone.utc),
            core_conn=core_conn,
        )
        assert res_fb["engine_mode"] == "quant_fallback"
        assert res_fb["session"]["rising_star_symbol"] != "MSFT"  # already open
    finally:
        alpha_conn.close()
        core_conn.close()


def test_metis_portfolio_router_and_season_reset(tmp_path, monkeypatch):
    core_conn, alpha_conn = _setup_dbs(tmp_path, monkeypatch)
    try:
        _seed_universe(alpha_conn)
        app = FastAPI()
        app.include_router(mp_router.router)
        client = TestClient(app)

        r = client.get("/api/stocks/metis-portfolio")
        assert r.status_code == 200
        assert r.json()["season"]["name"] == "Season 1"

        run_r = client.post("/api/stocks/metis-portfolio/run", json={"force": True})
        assert run_r.status_code == 200
        assert run_r.json()["workspace"]["stats"]["open_longs"] == 1
        assert run_r.json()["workspace"]["stats"]["open_shorts"] == 1

        sum_r = client.get("/api/stocks/metis-portfolio/summary")
        assert sum_r.status_code == 200
        assert sum_r.json()["open_longs"] == 1

        set_r = client.put("/api/stocks/metis-portfolio/settings", json={"telegram_enabled": True})
        assert set_r.status_code == 200
        assert set_r.json()["schedule"]["telegram_enabled"] is True

        rst_r = client.post("/api/stocks/metis-portfolio/seasons/reset", json={"name": "Season 2", "starting_capital": 100000})
        assert rst_r.status_code == 200
        assert rst_r.json()["season"]["name"] == "Season 2"
        assert len(rst_r.json()["seasons"]) == 2
    finally:
        alpha_conn.close()
        core_conn.close()


def test_metis_portfolio_route_precedes_stocks_symbol_catchall(tmp_path, monkeypatch):
    from app import alpha_main, main

    alpha_db = tmp_path / "alpha_route.db"
    core_db = tmp_path / "core_route.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setenv("ALPHA_DB_PATH", str(alpha_db))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    reset_alpha_db_state()
    database.init_db()

    for label, app_obj in (("main", main.app), ("alpha_main", alpha_main.app)):
        client = TestClient(app_obj)
        resp = client.get("/api/stocks/metis-portfolio")
        assert resp.status_code == 200, f"{label}: got {resp.status_code} {resp.text}"
        assert resp.json()["season"]["name"] == "Season 1"

