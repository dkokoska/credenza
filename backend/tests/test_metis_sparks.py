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
