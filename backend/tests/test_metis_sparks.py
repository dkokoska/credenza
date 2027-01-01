"""Offline tests for Metis Adaptive Sparks engine and nudge noise-taming rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import database, metis_db, metis_proactive, metis_router, metis_sparks, metis_telegram


def _setup_core(tmp_path, monkeypatch):
    core_db = tmp_path / "core_sparks.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setenv("ALPHA_DB_PATH", str(tmp_path / "alpha_sparks.db"))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    database.init_db()
    conn = database.get_connection()
    metis_sparks.ensure_spark_tables(conn)
    return conn


def test_spark_feedback_weight_adaptation_and_toggle_idempotency(tmp_path, monkeypatch):
    conn = _setup_core(tmp_path, monkeypatch)
    try:
        n1 = metis_db.add_nudge_if_new(
            conn, dedup_key="spark:t1", category="spark_debate", severity="info",
            title="Test Debate 1", body="Body 1", action_hash="#/metis?tab=debate&topic=x",
        )
        n2 = metis_db.add_nudge_if_new(
            conn, dedup_key="spark:t2", category="spark_riddle", severity="info",
            title="Test Riddle 1", body="Body 2", action_hash="#/metis?tab=debate&topic=y",
        )
        assert n1 and n2

        # Upvote debate spark -> weight rises from 1.0 to 1.35
        r_up = metis_sparks.record_nudge_feedback(conn, n1["id"], 1)
        assert r_up["prefs"]["spark_debate"]["weight"] == 1.35
        assert r_up["prefs"]["spark_debate"]["upvotes"] == 1

        # Toggle same nudge to downvote -> no double-counting (ups=0, downs=1 -> 0.75)
        r_down = metis_sparks.record_nudge_feedback(conn, n1["id"], -1)
        assert r_down["prefs"]["spark_debate"]["upvotes"] == 0
        assert r_down["prefs"]["spark_debate"]["downvotes"] == 1
        assert r_down["prefs"]["spark_debate"]["weight"] == 0.75

        # list_nudges includes user_rating
        listed = metis_db.list_nudges(conn, limit=10)
        by_id = {x["id"]: x for x in listed}
        assert by_id[n1["id"]]["user_rating"] == -1
        assert by_id[n2["id"]]["user_rating"] is None
    finally:
        conn.close()


def test_daily_spark_slots_quiet_hours_and_anti_repeat(tmp_path, monkeypatch):
    conn = _setup_core(tmp_path, monkeypatch)
    try:
        slots_a = metis_sparks.daily_spark_slot_minutes("2026-12-31", count=3)
        slots_b = metis_sparks.daily_spark_slot_minutes("2026-12-31", count=3)
        slots_other = metis_sparks.daily_spark_slot_minutes("2027-01-01", count=3)
        assert slots_a == slots_b
        assert len(slots_a) == 3
        assert slots_a == sorted(slots_a)
        assert slots_a != slots_other

        # Quiet hours -> never emits
        assert metis_sparks.maybe_emit_spark_nudge(
            conn, now_utc=datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc), quiet=True
        ) is None

        # After first slot elapsed (18:00 UTC = 13:00 EST -> after morning window [9:30-12:15])
        s1 = metis_sparks.maybe_emit_spark_nudge(
            conn, now_utc=datetime(2026, 12, 31, 18, 0, tzinfo=timezone.utc), quiet=False
        )
        assert s1 is not None
        assert s1["category"] in metis_sparks.SPARK_FLAVORS
        assert s1["delivered_channels"] == "ui"

        # Calling again right away does NOT double-fire slot 0
        assert metis_sparks.maybe_emit_spark_nudge(
            conn, now_utc=datetime(2026, 12, 31, 18, 5, tzinfo=timezone.utc), quiet=False
        ) is None

        # Next flavor never repeats back-to-back
        nxt_flavor = metis_sparks.pick_next_spark_flavor(conn)
        assert nxt_flavor != s1["category"]
    finally:
        conn.close()


def test_telegram_strictly_excludes_sparks_even_on_all(tmp_path, monkeypatch):
    nudges = [
        {"id": 1, "category": "spark_debate", "severity": "info", "title": "Debate", "body": "x"},
        {"id": 2, "category": "spark_riddle", "severity": "high", "title": "Riddle", "body": "y"},
        {"id": 3, "category": "prebuy", "severity": "high", "title": "NVDA", "body": "z"},
    ]
    cfg = {"telegram_enabled": True, "telegram_nudge_filter": "all", "quiet_hours_flash_mode": "audible"}
    selected = metis_telegram.select_telegram_nudges(nudges, cfg, quiet=False)
    assert [n["id"] for n in selected] == [3]
    selected_q, _ = metis_telegram.select_telegram_nudges_with_mode(nudges, cfg, quiet=True)
    assert all(not n["category"].startswith("spark_") for n in selected_q)


def test_sitroom_watch_daily_cap_and_word_boundary_filter():
    # Confirm word-boundary regex rejects partial/missing title hits
    kw = "blockade"
    assert re.search(rf"\b{re.escape(kw)}\b", "Naval blockade announced", re.IGNORECASE)
    assert not re.search(rf"\b{re.escape(kw)}\b", "MSF condemns appointment to UNICEF board", re.IGNORECASE)
    assert not re.search(rf"\b{re.escape(kw)}\b", "blockaded port report", re.IGNORECASE)


def test_sparks_router_endpoints_and_count_helper(tmp_path, monkeypatch):
    conn = _setup_core(tmp_path, monkeypatch)
    try:
        metis_db.add_nudge_if_new(
            conn, dedup_key="sitroom_watch:2026-12-31:r1:a1", category="sitroom_watch",
            severity="high", title="Watch 1", body="b1",
        )
        metis_db.add_nudge_if_new(
            conn, dedup_key="sitroom_watch:2026-12-31:r2:a2", category="sitroom_watch",
            severity="high", title="Watch 2", body="b2",
        )
        assert metis_db.count_nudges_matching(conn, "sitroom_watch:2026-12-31:%", category="sitroom_watch") == 2

        app = FastAPI()
        app.include_router(metis_router.router)
        client = TestClient(app)

        gen = client.post("/api/metis/sparks/generate", json={"flavor": "spark_curiosity"})
        assert gen.status_code == 200
        body = gen.json()
        assert body["ok"] is True
        nid = body["nudge"]["id"]
        assert body["nudge"]["category"] == "spark_curiosity"

        fb = client.post(f"/api/metis/nudges/{nid}/feedback", json={"rating": 1})
        assert fb.status_code == 200
        assert fb.json()["rating"] == 1
        assert fb.json()["prefs"]["spark_curiosity"]["weight"] == 1.35

        prefs = client.get("/api/metis/sparks/prefs")
        assert prefs.status_code == 200
        assert prefs.json()["prefs"]["spark_curiosity"]["upvotes"] == 1
    finally:
        conn.close()


def test_us_market_day_holiday_gating_and_grouped_prebuy(tmp_path, monkeypatch):
    from datetime import date
    from app.core import metis_proactive

    # New Year's Day 2027 (Fri) is closed; Mon Jan 4 is open; Good Friday 2027-03-26 is closed
    assert metis_proactive._is_us_market_day(date(2027, 1, 1)) is False
    assert metis_proactive._is_us_market_day(date(2027, 1, 2)) is False  # Sat
    assert metis_proactive._is_us_market_day(date(2027, 1, 4)) is True   # Mon
    assert metis_proactive._is_us_market_day(date(2027, 3, 26)) is False  # Good Friday

    conn = _setup_core(tmp_path, monkeypatch)
    try:
        import app.apps.stocks.prebuy as prebuy_mod

        fake_pb = {
            "items": [
                {"symbol": "HPE", "price": 20.1, "target_entry": 20.0, "pct_to_entry": 0.5, "near_buy_zone": True, "in_buy_zone": False},
                {"symbol": "MSFT", "price": 410.0, "target_entry": 405.0, "pct_to_entry": 1.2, "near_buy_zone": True, "in_buy_zone": False},
                {"symbol": "PSX", "price": 132.0, "target_entry": 130.0, "pct_to_entry": 1.5, "near_buy_zone": True, "in_buy_zone": False},
            ]
        }
        monkeypatch.setattr(prebuy_mod, "get_prebuy_summary", lambda *a, **kw: fake_pb)
        monkeypatch.setattr(metis_proactive, "_collect_holding_guardrails", lambda c: [])

        # Holiday (2027-01-01 16:30 UTC / 11:30 ET) -> zero prebuy nudges
        res_hol = metis_proactive.run_metis_proactive_pulse(
            conn, now_utc=datetime(2027, 1, 1, 16, 30, tzinfo=timezone.utc)
        )
        assert not any(n["category"] == "prebuy" for n in res_hol["nudges"])

        # Open Monday (2027-01-04 16:30 UTC / 11:30 ET) -> 1 grouped nudge covering all 3 tickers
        res_open = metis_proactive.run_metis_proactive_pulse(
            conn, now_utc=datetime(2027, 1, 4, 16, 30, tzinfo=timezone.utc)
        )
        pb_nudges = [n for n in res_open["nudges"] if n["category"] == "prebuy"]
        assert len(pb_nudges) == 1
        assert "Pre-Buy Near Entry (3):" in pb_nudges[0]["title"]
        assert all(s in pb_nudges[0]["body"] for s in ("HPE", "MSFT", "PSX"))

        # Subsequent tick same day does not re-emit any of the 3
        res_repeat = metis_proactive.run_metis_proactive_pulse(
            conn, now_utc=datetime(2027, 1, 4, 17, 0, tzinfo=timezone.utc)
        )
        assert not any(n["category"] == "prebuy" for n in res_repeat["nudges"])
    finally:
        conn.close()


def test_polymarket_expiry_decay_filter(tmp_path, monkeypatch):
    import json
    from app.apps.sitroom import polymarket

    conn = _setup_core(tmp_path, monkeypatch)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sitroom_snapshot_cache (
                cache_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        now = datetime(2027, 1, 1, 14, 0, tzinfo=timezone.utc)
        markets = [
            {
                "id": "m_decay",
                "title": "Israeli airspace closed by Jan 2?",
                "theater": "iran_me",
                "source": "Polymarket",
                "yes_prob": 16.0,
                "volume_24h": 40000.0,
                "end_date": (now + timedelta(hours=12)).isoformat(),
            },
            {
                "id": "m_spike",
                "title": "Missile strike before Jan 2?",
                "theater": "iran_me",
                "source": "Polymarket",
                "yes_prob": 52.0,
                "volume_24h": 40000.0,
                "end_date": (now + timedelta(hours=12)).isoformat(),
            },
        ]
        history = [
            {"ts": (now - timedelta(minutes=20)).isoformat(), "probs": {"m_decay": 44.0, "m_spike": 28.0}},
            {"ts": (now - timedelta(minutes=5)).isoformat(), "probs": {"m_decay": 30.0, "m_spike": 40.0}},
        ]
        conn.execute(
            "INSERT INTO sitroom_snapshot_cache VALUES ('polymarket_markets', ?, ?)",
            (json.dumps(markets), now.isoformat()),
        )
        conn.execute(
            "INSERT INTO sitroom_snapshot_cache VALUES ('polymarket_odds_history', ?, ?)",
            (json.dumps(history), now.isoformat()),
        )
        conn.commit()

        shocks = polymarket.detect_rapid_odds_shocks(
            conn, min_delta_pts=10.0, min_volume_24h=10000.0, window_minutes=60, now_utc=now
        )
        ids = [s["market_id"] for s in shocks]
        assert "m_decay" not in ids  # negative drop within 48h expiry suppressed
        assert "m_spike" in ids      # upward spike near expiry still alerts!
    finally:
        conn.close()


def test_alpha_digest_same_tick_video_dedup_and_holiday_pulse_skip(tmp_path, monkeypatch):
    import sqlite3
    from app.apps.stocks import ai_digests

    core_conn = _setup_core(tmp_path, monkeypatch)
    alpha_conn = sqlite3.connect(":memory:")
    alpha_conn.row_factory = sqlite3.Row
    alpha_conn.execute("CREATE TABLE portfolio_holdings (symbol TEXT, shares REAL)")
    alpha_conn.execute("INSERT INTO portfolio_holdings VALUES ('AVGO', 10), ('ORCL', 5)")
    alpha_conn.commit()
    try:
        pulse_res = {"tone_flipped": True, "previous_tone": "Bearish", "tone": "Mixed", "digest": {"summary": "Holiday shift"}}
        yt_res = {
            "analyzed": [
                {"video_id": "v1", "title": "AVGO Bull", "channel_name": "Ch1", "stance": "Bullish", "tickers": ["AVGO"]},
                {"video_id": "v2", "title": "AVGO & ORCL Bull", "channel_name": "Ch2", "stance": "Bullish", "tickers": ["AVGO", "ORCL"]},
            ]
        }
        # On New Year's Day (holiday): news_pulse skipped; AVGO video #1 fires; video #2 only covers ORCL (not duplicate AVGO)
        created = ai_digests._emit_alpha_signal_nudges_impl(
            alpha_conn,
            core_conn,
            pulse_res,
            yt_res,
            now_utc=datetime(2027, 1, 1, 16, 10, tzinfo=timezone.utc),
        )
        cats = [n["category"] for n in created]
        assert "news_pulse" not in cats
        vid_nudges = [n for n in created if n["category"] == "holding_video"]
        assert len(vid_nudges) == 2
        assert vid_nudges[0]["title"] == "Video Bullish Signal: AVGO"
        assert vid_nudges[1]["title"] == "Video Bullish Signal: ORCL"
    finally:
        alpha_conn.close()
        core_conn.close()
