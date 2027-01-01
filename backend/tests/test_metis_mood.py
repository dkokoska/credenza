"""Unit tests for Metis Mood Engine v1."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import random
import sqlite3
import pytest

from app.core import metis_db, metis_mood


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT)")
    metis_db.init_metis_schema(conn)
    metis_mood.init_metis_mood_schema(conn)
    conn.execute(
        """
        CREATE TABLE stocks (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            is_benchmark INTEGER DEFAULT 0,
            in_watchlist INTEGER DEFAULT 0,
            price REAL,
            change_pct REAL,
            pe_fwd REAL,
            composite_score REAL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE portfolio_holdings (
            symbol TEXT PRIMARY KEY,
            shares REAL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE prebuy_items (
            symbol TEXT PRIMARY KEY,
            target_entry REAL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE youtube_analyses (
            video_id TEXT PRIMARY KEY,
            title TEXT,
            channel_name TEXT,
            stance TEXT,
            summary TEXT,
            analyzed_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE sitroom_sitrep_cache (
            theater TEXT PRIMARY KEY,
            payload_json TEXT,
            generated_at TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO stocks VALUES ('NVDA', 'NVIDIA', 0, 1, 145.0, 3.4, 34.0, 88.0),"
        " ('SECRET', 'Held Secret Co', 0, 0, 50.0, -5.2, 12.0, 72.0)"
    )
    conn.execute("INSERT INTO portfolio_holdings VALUES ('SECRET', 100)")
    conn.execute("INSERT INTO prebuy_items VALUES ('SECRET', 55.0)")
    conn.execute(
        "INSERT INTO youtube_analyses VALUES ('vid123', 'AI Capex Boom', 'Patrick Boyle', 'Cautious', 'Summary', '2026-12-28T01:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO sitroom_sitrep_cache VALUES ('iran_me', ?, '2026-12-28T01:00:00+00:00')",
        (json.dumps({"theater_name": "Iran & Middle East", "headline": "Shipping risk elevated"}),),
    )
    metis_db.save_metis_config(conn, {"quiet_hours_enabled": False})
    return conn


def test_select_mood_and_validation():
    conn = _make_conn()
    st = metis_mood.select_ambient_mood(conn, "lively")
    assert st["mood"] == "lively"
    assert len(st["catalog"]) == 6
    assert any(m["id"] == "radio_dj" for m in st["catalog"])

    with pytest.raises(ValueError):
        metis_mood.select_ambient_mood(conn, "hyperactive")
    conn.close()


def test_calm_quote_dedup_and_quiet_hours(monkeypatch):
    conn = _make_conn()
    monkeypatch.setattr(metis_mood, "is_alpha_unlocked_in_context", lambda: False)
    now = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)

    first = metis_mood.evaluate_mood_heartbeat(
        conn, force=True, mood_override="calm", now_utc=now, rng=random.Random(1)
    )
    assert first["dropped"] is True
    assert first["drop"]["speak_allowed"] is True

    # Within 35m cooldown without force -> suppressed
    cooled = metis_mood.evaluate_mood_heartbeat(
        conn, force=False, mood_override="calm", now_utc=now + timedelta(minutes=10), rng=random.Random(2)
    )
    assert cooled["dropped"] is False
    assert cooled["reason"] == "cooldown"

    # Past cooldown -> drops again with a different dedup_key
    second = metis_mood.evaluate_mood_heartbeat(
        conn, force=False, mood_override="calm", now_utc=now + timedelta(minutes=40), rng=random.Random(3)
    )
    assert second["dropped"] is True
    assert second["drop"]["dedup_key"] != first["drop"]["dedup_key"]

    # Quiet hours suppresses unforced speech
    metis_db.save_metis_config(conn, {"quiet_hours_enabled": True, "quiet_hours_start": 0, "quiet_hours_end": 23})
    q = metis_mood.evaluate_mood_heartbeat(
        conn, force=False, mood_override="calm", now_utc=now + timedelta(hours=2), rng=random.Random(4)
    )
    assert q["dropped"] is True
    assert q["drop"]["speak_allowed"] is False
    conn.close()


def test_lively_and_war_room_alpha_lock(monkeypatch):
    conn = _make_conn()
    monkeypatch.setattr(metis_mood, "is_alpha_unlocked_in_context", lambda: False)

    # First Lively drop picks fresh YouTube video
    d1 = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="lively")
    assert d1["dropped"] is True
    assert d1["drop"]["kind"] == "youtube"
    assert "Patrick Boyle" in d1["drop"]["headline"]

    # Second Lively drop picks public watchlist mover (NVDA), NEVER SECRET holding
    d2 = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="lively")
    assert d2["dropped"] is True
    assert "NVDA" in d2["drop"]["headline"]
    assert "SECRET" not in d2["drop"]["headline"]
    assert d2["drop"]["debate_hash"].startswith("#/metis?tab=debate")

    # War Room with Alpha locked and no critical SitRoom alert -> stays silent!
    wr_locked = metis_mood.evaluate_mood_heartbeat(conn, force=False, mood_override="war_room")
    assert wr_locked["dropped"] is False
    assert wr_locked["reason"] == "all_clear"

    # War Room with Alpha unlocked -> catches SECRET Pre-Buy zone hit!
    monkeypatch.setattr(metis_mood, "is_alpha_unlocked_in_context", lambda: True)
    wr_unlocked = metis_mood.evaluate_mood_heartbeat(conn, force=False, mood_override="war_room")
    assert wr_unlocked["dropped"] is True
    assert wr_unlocked["drop"]["kind"] == "prebuy_hit"
    assert "SECRET" in wr_unlocked["drop"]["headline"]
    conn.close()


def test_socratic_and_silent(monkeypatch):
    conn = _make_conn()
    monkeypatch.setattr(metis_mood, "is_alpha_unlocked_in_context", lambda: False)
    monkeypatch.setattr(metis_mood, "resolve_gemini_api_key", lambda _c: "fake")
    monkeypatch.setattr(
        metis_mood,
        "call_gemini_json",
        lambda *_a, **_kw: {"question": "What breaks NVIDIA's software moat over five years?"},
    )

    soc = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="socratic")
    assert soc["dropped"] is True
    assert soc["drop"]["kind"] == "socratic_question"
    assert "?" in soc["drop"]["headline"]
    assert "mode=stock&symbol=NVDA" in soc["drop"]["debate_hash"]
    assert "topic=" in soc["drop"]["debate_hash"]

    sil = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="silent")
    assert sil["dropped"] is True
    assert sil["drop"]["speak_allowed"] is False
    assert sil["drop"]["chime_kind"] == "none"
    conn.close()


def test_radio_dj_track_hint_fallback_and_idle(monkeypatch):
    import app.core.spotify_client as sc
    import app.core.desk_weather as dw

    conn = _make_conn()
    monkeypatch.setattr(metis_mood, "is_alpha_unlocked_in_context", lambda: False)
    monkeypatch.setattr(sc, "fetch_player_state", lambda force=False: {"active": False, "is_playing": False, "item": None})
    monkeypatch.setattr(
        dw,
        "get_desk_weather",
        lambda **_kw: {"temp_f": 64.2, "condition": "Clear Sky", "location_label": "Austin, TX"},
    )

    # Idle Spotify with force=False -> stays silent (dropped=False)
    idle = metis_mood.evaluate_mood_heartbeat(conn, force=False, mood_override="radio_dj")
    assert idle["dropped"] is False
    assert idle["reason"] == "all_clear"

    # Mocked LLM with track_hint -> returns crisp FM break & respects Alpha lock
    monkeypatch.setattr(metis_mood, "resolve_gemini_api_key", lambda _c: "fake")
    monkeypatch.setattr(
        metis_mood,
        "call_gemini_json",
        lambda *_a, **_kw: {
            "headline": "On air · Midnight City — M83",
            "spoken_text": "You're listening to Midnight City by M83 on Observatory FM. Clear skies and sixty-four degrees out, NVDA moving higher on the tape. Back to the music.",
        },
    )
    dj_llm = metis_mood.evaluate_mood_heartbeat(
        conn,
        force=True,
        mood_override="radio_dj",
        track_hint={"name": "Midnight City", "artists": "M83", "album": "Hurry Up, We're Dreaming"},
    )
    assert dj_llm["dropped"] is True
    assert dj_llm["drop"]["kind"] == "radio_dj"
    assert dj_llm["drop"]["chime_kind"] == "mood_radio_dj"
    assert "SECRET" not in dj_llm["drop"]["spoken_text"]
    assert "Midnight City" in dj_llm["drop"]["spoken_text"]

    # Both LLM calls fail -> deterministic FM DJ fallback still succeeds
    def _boom(*_a, **_kw):
        raise RuntimeError("llm down")

    monkeypatch.setattr(metis_mood, "call_gemini_json", _boom)
    monkeypatch.setattr(metis_mood, "call_local_loaded_json", _boom)
    dj_fb = metis_mood.evaluate_mood_heartbeat(
        conn,
        force=True,
        mood_override="radio_dj",
        track_hint={"name": "Starlight", "artists": "Muse"},
    )
    assert dj_fb["dropped"] is True
    assert dj_fb["drop"]["kind"] == "radio_dj"
    assert "Observatory FM" in dj_fb["drop"]["spoken_text"]
    assert "Starlight" in dj_fb["drop"]["spoken_text"]
    assert "SECRET" not in dj_fb["drop"]["spoken_text"]
    conn.close()


def test_youtube_mood_drop_routes_to_reel(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE youtube_analyses (
            video_id TEXT PRIMARY KEY,
            title TEXT,
            channel_name TEXT,
            stance TEXT,
            summary TEXT,
            analyzed_at TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO youtube_analyses VALUES ('vidABC123', 'Market Wrap', 'TestCh', 'Neutral', 'Summary', '2026-12-28T19:00:00+00:00')"
    )
    conn.commit()
    monkeypatch.setattr(metis_mood, "is_alpha_standalone", lambda: False)
    monkeypatch.setattr(metis_mood, "is_briefcase_standalone", lambda: False)
    hit = metis_mood._find_latest_youtube(conn, recent_keys=set(), allow_seen=True)
    assert hit is not None
    assert hit["action_hash"] == "#/reel/watch/vidABC123"
    conn.close()


def test_mood_select_pushes_ui_command(monkeypatch):
    from app.core import metis_router

    conn = _make_conn()

    class _NoCloseConn:
        def __getattr__(self, name):
            return getattr(conn, name)

        def close(self):
            pass

    monkeypatch.setattr(metis_router, "get_connection", lambda: _NoCloseConn())
    seq_before, _ = metis_router.get_ui_commands_since(0)
    res = metis_router.metis_mood_select(metis_router.MetisMoodSelectRequest(mood="war_room"))
    assert res["mood"] == "war_room"
    assert metis_mood.get_mood_state(conn)["mood"] == "war_room"
    _, cmds = metis_router.get_ui_commands_since(seq_before)
    assert any(c.get("type") == "mood_changed" and c.get("mood") == "war_room" for c in cmds)
    conn.close()


def test_lively_prioritizes_nudges_and_rotates_youtube_with_movers(monkeypatch):
    conn = _make_conn()
    monkeypatch.setattr(metis_mood, "is_alpha_unlocked_in_context", lambda: False)

    # Add a 2nd fresh YouTube video and a fresh sitroom_odds_shock nudge
    conn.execute(
        "INSERT INTO youtube_analyses VALUES ('vid2', 'Second Video', 'Chan Two', 'Bullish', 'Summary 2', '2026-12-28T20:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO youtube_analyses VALUES ('vid3', 'Third Video', 'Chan Three', 'Neutral', 'Summary 3', '2026-12-28T21:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO metis_nudges (category, severity, title, body, action_hash, read, dismissed, dedup_key, created_at) "
        "VALUES ('sitroom_odds_shock', 'high', 'Odds Shock (+20 pts): Test Market', 'Details', '#/sitroom/desk', 0, 0, 'shock:1', '2026-12-28T21:05:00+00:00')"
    )
    conn.commit()

    # 1. High-signal unread nudge takes priority over YouTube
    d1 = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="lively")
    assert d1["dropped"] is True
    assert d1["drop"]["kind"] == "sitroom_odds_shock"

    # 2. Next drop picks YouTube, then rotates to NVDA stock mover instead of back-to-back YouTube
    d2 = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="lively")
    assert d2["dropped"] is True
    assert d2["drop"]["kind"] == "youtube"

    d3 = metis_mood.evaluate_mood_heartbeat(conn, force=True, mood_override="lively")
    assert d3["dropped"] is True
    assert d3["drop"]["kind"] == "stock_move"
    assert "NVDA" in d3["drop"]["headline"]

    # 3. After 2 consecutive YouTube drops with no movers/nudges left, force=False skips a 3rd YouTube spam
    conn.execute("DELETE FROM stocks WHERE symbol = 'NVDA'")
    conn.execute("DELETE FROM metis_mood_drops")
    conn.execute(
        "INSERT INTO metis_mood_drops (mood, kind, headline, spoken_text, dedup_key, action_hash, debate_hash, chime_kind, speak_allowed, created_at) "
        "VALUES ('lively', 'youtube', 'YT 1', 'YT 1', 'yt:old1', '', '', 'mood_lively', 1, '2026-12-28T10:00:00+00:00'), "
        "       ('lively', 'youtube', 'YT 2', 'YT 2', 'yt:old2', '', '', 'mood_lively', 1, '2026-12-28T10:20:00+00:00')"
    )
    conn.execute("UPDATE metis_nudges SET dismissed = 1")
    conn.commit()
    d_skip = metis_mood.evaluate_mood_heartbeat(conn, force=False, mood_override="lively")
    assert d_skip["dropped"] is False
    conn.close()


def test_get_mood_state_filters_dismissed_nudge_drops():
    conn = _make_conn()
    metis_mood.init_metis_mood_schema(conn)

    # Seed two nudges (one lively, one war_room) and three drops
    conn.execute(
        "INSERT INTO metis_nudges (id, category, severity, title, body, action_hash, read, dismissed, dedup_key, created_at) "
        "VALUES (101, 'prebuy', 'medium', 'Pre-Buy Near Entry: HPE', 'Body', '#/stock/HPE', 0, 0, 'pb:hpe', '2027-01-01T15:00:00+00:00'), "
        "       (102, 'sitroom_homeland', 'critical', 'Grid Alert', 'Body', '#/sitroom/domestic', 0, 0, 'hl:grid', '2027-01-01T16:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO metis_mood_drops (mood, kind, headline, spoken_text, dedup_key, action_hash, debate_hash, chime_kind, speak_allowed, created_at) "
        "VALUES ('lively', 'stock_move', 'FCX is up 13.0%', 'FCX up', 'stk:FCX', '#/stock/FCX', '', 'mood_lively', 1, '2027-01-01T14:00:00+00:00'), "
        "       ('lively', 'prebuy', 'Pre-Buy Near Entry: HPE', 'HPE', 'nudge:101', '#/stock/HPE', '', 'mood_lively', 1, '2027-01-01T15:05:00+00:00'), "
        "       ('war_room', 'critical_alert', 'ALERT: Grid Alert', 'Grid', 'wr_nudge:102', '#/sitroom/domestic', '', 'mood_war_room', 1, '2027-01-01T16:05:00+00:00')"
    )
    conn.commit()

    # While both nudges are active, wr_nudge:102 is latest
    st = metis_mood.get_mood_state(conn)
    assert st["latest"]["dedup_key"] == "wr_nudge:102"
    assert [d["dedup_key"] for d in st["recent"]] == ["wr_nudge:102", "nudge:101", "stk:FCX"]

    # Dismissing wr_nudge:102 promotes nudge:101
    conn.execute("UPDATE metis_nudges SET dismissed = 1 WHERE id = 102")
    conn.commit()
    st2 = metis_mood.get_mood_state(conn)
    assert st2["latest"]["dedup_key"] == "nudge:101"
    assert [d["dedup_key"] for d in st2["recent"]] == ["nudge:101", "stk:FCX"]

    # Dismissing nudge:101 falls back to the non-nudge drop stk:FCX
    conn.execute("UPDATE metis_nudges SET dismissed = 1 WHERE id = 101")
    conn.commit()
    st3 = metis_mood.get_mood_state(conn)
    assert st3["latest"]["dedup_key"] == "stk:FCX"
    assert [d["dedup_key"] for d in st3["recent"]] == ["stk:FCX"]
    conn.close()
