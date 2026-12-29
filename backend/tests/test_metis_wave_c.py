"""Unit tests for Metis Wave C: Photos 'On This Day' Calm callbacks & Quick Natural Rituals."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import random
import sqlite3

import pytest

from app.core import database, metis_agent, metis_db, metis_mood, metis_rituals


def _init_temp_metis_db(tmp_path: Path) -> sqlite3.Connection:
    db_path = tmp_path / "test_wave_c.db"
    database.init_db(db_path)
    conn = database.get_connection(db_path)
    metis_db.init_metis_schema(conn)
    metis_mood.init_metis_mood_schema(conn)
    return conn


def _create_temp_photos_vault(tmp_path: Path, month_day: str) -> Path:
    vault = tmp_path / "photos_vault"
    meta = vault / ".credenza"
    meta.mkdir(parents=True, exist_ok=True)
    pconn = sqlite3.connect(meta / "photos.db")
    pconn.execute(
        """
        CREATE TABLE photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            captured_at TEXT NOT NULL,
            captured_date TEXT NOT NULL,
            month_day TEXT NOT NULL,
            location_label TEXT NOT NULL DEFAULT '',
            ai_caption TEXT NOT NULL DEFAULT '',
            ai_scene TEXT NOT NULL DEFAULT '',
            favorite INTEGER NOT NULL DEFAULT 0,
            rating INTEGER NOT NULL DEFAULT 0,
            thumb_version INTEGER NOT NULL DEFAULT 1,
            trashed INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    # Prior-year favorite (should be preferred over same-year photo)
    pconn.execute(
        """
        INSERT INTO photos (filename, captured_at, captured_date, month_day, location_label, ai_caption, favorite, rating, thumb_version)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("kyoto_dawn.jpg", f"2023-{month_day}T07:15:00", f"2023-{month_day}", month_day, "Kyoto", "Mist over cedar shrine", 1, 5, 2),
    )
    pconn.execute(
        """
        INSERT INTO photos (filename, captured_at, captured_date, month_day, location_label, ai_caption, favorite, rating, thumb_version)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("today_desk.jpg", f"2026-{month_day}T09:00:00", f"2026-{month_day}", month_day, "Home", "Coffee mug on desk", 0, 1, 1),
    )
    pconn.commit()
    pconn.close()
    return vault


def test_photos_on_this_day_callback_and_migration(tmp_path: Path, monkeypatch):
    conn = _init_temp_metis_db(tmp_path)
    try:
        # Verify thumbnail_url column migrated/created
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(metis_mood_drops)").fetchall()}
        assert "thumbnail_url" in cols

        now_utc = datetime(2026, 12, 29, 17, 0, tzinfo=timezone.utc)
        vault = _create_temp_photos_vault(tmp_path, "12-29")
        monkeypatch.setenv("CREDENZA_PHOTOS_ROOT", str(vault))
        monkeypatch.setattr(metis_mood, "is_alpha_standalone", lambda: False)
        monkeypatch.setattr(metis_mood, "is_briefcase_standalone", lambda: False)

        drop_cand = metis_mood._pick_photo_on_this_day(
            conn,
            recent_keys=set(),
            now_utc=now_utc,
            rng=random.Random(42),
        )
        assert drop_cand is not None
        assert drop_cand["kind"] == "photo_memory"
        assert "2023" in drop_cand["headline"]
        assert "Mist over cedar shrine (Kyoto)" in drop_cand["headline"]
        assert drop_cand["thumbnail_url"] == "/api/photos/items/1/thumb?size=sm&v=2"
        assert drop_cand["action_hash"] == "#/photos/timeline"

        # Persisted via _insert_drop & returned by _row_to_drop
        saved = metis_mood._insert_drop(
            conn,
            mood="calm",
            kind=drop_cand["kind"],
            headline=drop_cand["headline"],
            spoken_text=drop_cand["spoken_text"],
            dedup_key=drop_cand["dedup_key"],
            action_hash=drop_cand["action_hash"],
            thumbnail_url=drop_cand["thumbnail_url"],
            chime_kind="mood_calm",
            now_utc=now_utc,
        )
        assert saved["thumbnail_url"] == "/api/photos/items/1/thumb?size=sm&v=2"

        # Alpha standalone skips photo callbacks
        monkeypatch.setattr(metis_mood, "is_alpha_standalone", lambda: True)
        assert metis_mood._pick_photo_on_this_day(conn, recent_keys=set(), now_utc=now_utc) is None

        # Missing DB fails gracefully (use a file path where mkdir fails -> wait: assert direct missing DB via monkeypatch)
        monkeypatch.setattr(metis_mood, "is_alpha_standalone", lambda: False)
        monkeypatch.setattr(
            "app.apps.photos.db.resolve_photos_root",
            lambda _conn=None: (tmp_path / "missing_vault", False),
        )
        assert metis_mood._pick_photo_on_this_day(conn, recent_keys=set(), now_utc=now_utc) is None
    finally:
        conn.close()


@pytest.mark.parametrize(
    "msg,expected_ritual",
    [
        ("Metis, spin a coding DJ set", "dj_set"),
        ("/dj chill", "dj_set"),
        ("60-second catchup since noon", "catchup"),
        ("/catchup", "catchup"),
        ("Metis, debate me on NVDA as realist", "debate"),
        ("/debate tariffs as contrarian", "debate"),
        ("Switch to calm with rain", "mood"),
        ("/mood war_room", "mood"),
        ("Play the nightcap", "show"),
        ("/show roundtable", "show"),
        ("/sleep", "sleep"),
        ("Metis, go to sleep", "sleep"),
        ("goodnight", "sleep"),
        ("/wake", "wake"),
        ("Metis, wake up", "wake"),
    ],
)
def test_parse_ritual_intent_all_five(msg: str, expected_ritual: str):
    parsed = metis_rituals.parse_ritual_intent(msg)
    assert parsed is not None
    assert parsed["ritual"] == expected_ritual


def test_run_metis_turn_fast_path_rituals(tmp_path: Path, monkeypatch):
    conn = _init_temp_metis_db(tmp_path)
    try:
        # Ensure normal LLM path fails loudly if accidentally hit
        monkeypatch.setattr(
            metis_agent,
            "call_gemini_tool_turn",
            lambda *a, **kw: (_ for _ in ()).throw(AssertionError("LLM should not be called for rituals")),
        )

        # 1. DJ set
        res_dj = metis_agent.run_metis_turn(conn, "Metis, spin a coding DJ set")
        assert res_dj["timings"]["fast_path"] is True
        assert res_dj["timings"]["llm_calls"] == 0
        assert res_dj["timings"]["ritual"] == "dj_set"
        assert metis_mood.get_mood_state(conn)["mood"] == "radio_dj"

        # 2. Catchup
        res_cu = metis_agent.run_metis_turn(conn, "60-second catchup since noon")
        assert res_cu["timings"]["fast_path"] is True
        assert res_cu["timings"]["llm_calls"] == 0
        assert "60-Second Catchup" in res_cu["reply"]

        # 3. Debate with Alpha unlocked -> stock mode
        monkeypatch.setattr(metis_rituals, "is_alpha_unlocked_in_context", lambda: True)
        res_deb_open = metis_agent.run_metis_turn(
            conn,
            "Metis, debate me on NVDA as realist",
            active_context={"alpha_unlocked": True},
        )
        assert res_deb_open["timings"]["fast_path"] is True
        nav_cmd = next(c for c in res_deb_open["ui_commands"] if c.get("type") == "navigate_main")
        assert "tab=debate" in nav_cmd["hash"]
        assert "foil=realist" in nav_cmd["hash"]
        assert "mode=stock" in nav_cmd["hash"]
        assert "symbol=NVDA" in nav_cmd["hash"]

        # 4. Debate with Alpha locked -> custom mode (never exposes stock mode)
        monkeypatch.setattr(metis_rituals, "is_alpha_unlocked_in_context", lambda: False)
        res_deb_locked = metis_agent.run_metis_turn(
            conn,
            "/debate NVDA as futurist",
            active_context={"alpha_unlocked": False},
        )
        nav_locked = next(c for c in res_deb_locked["ui_commands"] if c.get("type") == "navigate_main")
        assert "mode=custom" in nav_locked["hash"]
        assert "symbol=" not in nav_locked["hash"]

        # 5. Mood + soundscape
        res_mood = metis_agent.run_metis_turn(conn, "Switch to calm with rain")
        assert res_mood["timings"]["fast_path"] is True
        assert metis_mood.get_mood_state(conn)["mood"] == "calm"
        mood_cmd = next(c for c in res_mood["ui_commands"] if c.get("type") == "mood_changed")
        assert mood_cmd["soundscape"] == "rain"

        # 6. Show
        res_show = metis_agent.run_metis_turn(conn, "Play the nightcap")
        assert res_show["timings"]["fast_path"] is True
        show_cmd = next(c for c in res_show["ui_commands"] if c.get("type") == "navigate_main")
        assert show_cmd["hash"] == "#/metis?tab=nooner&show=nightcap"

        # 7. Sleep & Wake rituals
        metis_mood.select_ambient_mood(conn, "radio_dj")
        res_sleep = metis_agent.run_metis_turn(conn, "Metis, go to sleep")
        assert res_sleep["timings"]["fast_path"] is True
        assert res_sleep["timings"]["llm_calls"] == 0
        cfg_sleeping = metis_db.get_metis_config(conn)
        assert metis_db.is_manual_sleep_active(cfg_sleeping) is True
        assert metis_db.is_in_quiet_hours(cfg_sleeping) is True
        assert cfg_sleeping["ambient_mood"] == "silent"
        assert cfg_sleeping["sleep_prev_mood"] == "radio_dj"

        res_wake = metis_agent.run_metis_turn(conn, "/wake")
        assert res_wake["timings"]["fast_path"] is True
        assert res_wake["timings"]["llm_calls"] == 0
        cfg_awake = metis_db.get_metis_config(conn)
        assert metis_db.is_manual_sleep_active(cfg_awake) is False
        assert cfg_awake["sleep_until"] == ""
        assert cfg_awake["ambient_mood"] == "radio_dj"
    finally:
        conn.close()


def test_default_quiet_hours_3am_to_7am_and_manual_sleep_override(tmp_path: Path):
    conn = _init_temp_metis_db(tmp_path)
    try:
        cfg = metis_db.get_metis_config(conn)
        assert cfg["quiet_hours_start"] == 3
        assert cfg["quiet_hours_end"] == 7

        # 2026-12-29 is EST (UTC-5)
        # 11 PM ET = 04:00 UTC next day -> awake
        dt_11pm = datetime(2026, 12, 30, 4, 0, tzinfo=timezone.utc)
        assert metis_db.is_in_quiet_hours(cfg, now_utc=dt_11pm) is False

        # 4 AM ET = 09:00 UTC -> quiet
        dt_4am = datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc)
        assert metis_db.is_in_quiet_hours(cfg, now_utc=dt_4am) is True

        # 7 AM ET = 12:00 UTC -> awake
        dt_7am = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
        assert metis_db.is_in_quiet_hours(cfg, now_utc=dt_7am) is False

        # Manual sleep at 11 PM ET overrides quiet hours until 7 AM ET next morning
        metis_mood.select_ambient_mood(conn, "lively")
        res = metis_db.set_metis_manual_sleep(conn, sleeping=True, until_hour_et=7, now_utc=dt_11pm)
        assert res["sleeping"] is True
        assert res["ambient_mood"] == "silent"
        assert res["in_quiet_hours"] is True
        cfg2 = metis_db.get_metis_config(conn)
        assert metis_db.is_in_quiet_hours(cfg2, now_utc=dt_11pm + metis_db.timedelta(hours=1)) is True
        assert metis_db.is_manual_sleep_active(cfg2, now_utc=dt_7am) is False

        # Manual wake restores lively
        res_w = metis_db.set_metis_manual_sleep(conn, sleeping=False, now_utc=dt_11pm)
        assert res_w["sleeping"] is False
        assert res_w["ambient_mood"] == "lively"
    finally:
        conn.close()
