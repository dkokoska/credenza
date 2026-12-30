"""Offline tests for Alpha universe 10-Q/10-K backfill, stocks_maintenance job, and off-hours digest throttling."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

from app.apps.stocks import filings, maintenance
from app.apps.stocks.db import get_alpha_connection, reset_alpha_db_state
from app.core import database, registry, runtime_scope, scheduler


def _setup_alpha_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_alpha.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setenv("ALPHA_DB_PATH", str(db_file))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    reset_alpha_db_state()
    conn = get_alpha_connection()
    return conn


def test_registry_and_digest_offhours_throttling():
    filings_job = registry.get_registered_job("stocks_local_filings")
    assert filings_job is not None
    assert filings_job.default_interval_sec == 900
    assert filings_job.lane == "batch_gpu"

    maint_job = registry.get_registered_job("stocks_maintenance")
    assert maint_job is not None
    assert maint_job.default_enabled is True
    assert maint_job.default_interval_sec == 21600
    assert maint_job.lane == "fast"
    assert "stocks_maintenance" in runtime_scope.ALPHA_ALLOWED_JOB_IDS
    assert "stocks_maintenance" in scheduler._ALPHA_SHARED_JOB_IDS

    # Off-hours throttling for stocks_local_digest (>= 7200s)
    digest_job = registry.get_registered_job("stocks_local_digest")
    assert digest_job is not None
    cfg = {
        "enabled_apps": {"stocks": True},
        "background_jobs": {"stocks_local_digest": True},
        "job_intervals_sec": {"stocks_local_digest": 1800},
        "local_llm_enabled": True,
        "market_refresh_schedule": {
            "mode": "work_hours",
            "timezone": "America/New_York",
            "work_start_hour": 8,
            "work_end_hour": 18,
            "weekdays_only": True,
            "active_interval_sec": 60,
            "offhours_mode": "23x5_crypto",
            "offhours_interval_sec": 900,
            "offhours_full_refresh": "throttled",
        },
    }
    # Saturday 15:00 UTC -> clearly off-hours
    sat_utc = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)
    plan_off = scheduler.compute_job_plan(digest_job, cfg, now_utc=sat_utc)
    assert plan_off["effective_state"] == "off_hours"
    assert plan_off["effective_interval_sec"] >= 7200


def test_filings_sweep_universe_backfill_priority_and_diff_gating(tmp_path, monkeypatch):
    conn = _setup_alpha_db(tmp_path, monkeypatch)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        # Seed 4 equities: HELD (Tier 0), STAG (Tier 1), BUYS (Tier 2), HOLD (Tier 3), plus an ETF (ignored)
        rows = [
            ("HELD", "Held Corp", "Hold", 60.0, "sp500", 0),
            ("STAG", "Staged Corp", "Hold", 55.0, "sp500", 0),
            ("BUYS", "Buy Corp", "Buy", 82.0, "sp500", 0),
            ("HOLD", "Hold Corp", "Hold", 45.0, "sp500", 0),
            ("QQQ", "Invesco QQQ", "Buy", 70.0, "etfs", 0),
        ]
        for sym, nm, tier, score, pack, is_bm in rows:
            conn.execute(
                """
                INSERT INTO stocks (symbol, name, signal_tier, composite_score, universe_pack, is_benchmark, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sym, nm, tier, score, pack, is_bm, now_iso),
            )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, updated_at) VALUES (?, ?, ?, ?)",
            ("HELD", 10, 100.0, now_iso),
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, added_at, updated_at) VALUES (?, ?, ?, ?)",
            ("STAG", "ready", now_iso, now_iso),
        )
        conn.commit()

        summarized_calls = []
        diff_calls = []

        monkeypatch.setattr(filings, "get_quarterly_filings_feed", lambda c, force_refresh=False: {"filings": []})
        monkeypatch.setattr(filings, "is_interactive_local_llm_busy", lambda: False)
        monkeypatch.setattr(
            filings,
            "_get_cik_map",
            lambda: {"HELD": "0000000001", "STAG": "0000000002", "BUYS": "0000000003", "HOLD": "0000000004"},
        )
        monkeypatch.setattr(filings, "_get_submissions_json", lambda cik, force_refresh=False: {"filings": {"recent": {}}})
        monkeypatch.setattr(
            filings,
            "_extract_book_filings_from_submissions",
            lambda sym, cik, nm, sub: [{
                "symbol": sym,
                "accession_number": f"acc-{sym}",
                "form": "10-Q",
                "primary_document": "doc.htm",
                "filing_url": f"https://www.sec.gov/Archives/edgar/{sym}.htm",
                "filing_date": "2026-11-15",
            }],
        )

        def fake_summarize(c, **kwargs):
            sym = kwargs["symbol"]
            summarized_calls.append(sym)
            c.execute(
                "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, ?, ?)",
                (f"filing_brief_latest:{sym}", "{}", "local", datetime.now(timezone.utc).isoformat()),
            )
            c.commit()
            return {"ok": True}

        def fake_diff(c, **kwargs):
            sym = kwargs["symbol"]
            diff_calls.append(sym)
            c.execute(
                "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, ?, ?)",
                (f"filing_diff_latest:{sym}:10-Q", "{}", "local", datetime.now(timezone.utc).isoformat()),
            )
            c.commit()
            return {"risk_drift": "stable"}

        monkeypatch.setattr(filings, "summarize_sec_filing", fake_summarize)
        monkeypatch.setattr(filings, "diff_sec_filings", fake_diff)

        res = filings.run_local_filings_sweep(conn, max_filings=6, force_feed_refresh=False, pause_sec=0.0)
        assert summarized_calls == ["HELD", "STAG", "BUYS", "HOLD"]
        assert diff_calls == ["HELD", "STAG", "BUYS"]  # Tier 3 HOLD skipped for diff
        assert res["universe_total"] == 4
        assert res["universe_covered"] == 4
        assert res["remaining_universe"] == 0
    finally:
        conn.close()


def test_alpha_maintenance_sweep_protects_custom_pts_and_warms_caches(tmp_path, monkeypatch):
    conn = _setup_alpha_db(tmp_path, monkeypatch)
    try:
        old_iso = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        fresh_iso = datetime.now(timezone.utc).isoformat()
        rows = [
            ("BOOK", "Book Held", 0, old_iso, "sp500"),
            ("CUST", "Custom Override", 1, old_iso, "sp500"),
            ("UNIV", "Universe Stale", 0, old_iso, "sp500"),
            ("FRSH", "Fresh Stock", 0, fresh_iso, "sp500"),
            ("SPY", "ETF", 0, old_iso, "etfs"),
        ]
        for sym, nm, is_cust, upd, pack in rows:
            conn.execute(
                """
                INSERT INTO stocks (symbol, name, model_pt_is_custom, model_updated_at, universe_pack, is_benchmark, last_updated)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (sym, nm, is_cust, upd, pack, fresh_iso),
            )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, updated_at) VALUES (?, ?, ?, ?)",
            ("BOOK", 5, 50.0, fresh_iso),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, updated_at) VALUES (?, ?, ?, ?)",
            ("CUST", 5, 50.0, fresh_iso),
        )
        conn.commit()

        pt_called = []
        xbrl_called = []

        monkeypatch.setattr(
            maintenance,
            "refresh_valuations_batch",
            lambda syms, force_refresh=True: (pt_called.extend(syms) or {"refreshed": len(syms), "failed": 0}),
        )
        monkeypatch.setattr(
            maintenance,
            "get_ipo_radar_data",
            lambda c, force_refresh=False: {"summary": {"upcoming_lockups_count": 7}},
        )
        monkeypatch.setattr(
            maintenance,
            "_fetch_symbol_fundamentals",
            lambda c, sym, force_refresh=False: (xbrl_called.append(sym) or {"source": "sec_xbrl"}),
        )

        res = maintenance.run_alpha_maintenance_sweep(conn, max_universe_pts=20, stale_days=7)
        assert pt_called == ["BOOK", "UNIV"]  # CUST (custom), FRSH (fresh), SPY (etf) excluded
        assert res["pts_refreshed"] == 2
        assert res["ipo_lockups"] == 7
        assert set(xbrl_called) == {"BOOK", "CUST"}
        assert "2 Model PT(s)" in res["summary"]
    finally:
        conn.close()
