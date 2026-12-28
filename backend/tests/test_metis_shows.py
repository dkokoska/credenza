"""Unit tests for Wave B: Metis Broadcast Shows & Live Co-Watch footnote analyzer."""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import sqlite3
import wave
import pytest

from app.core import metis_cowatch, metis_db, metis_shows


def _make_dummy_wav(freq_hz: int = 440, duration_ms: int = 120, rate: int = 24000) -> bytes:
    """Create a valid minimal mono PCM16 WAV byte payload."""
    frames = int(rate * duration_ms / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x01\x00" * frames)
    return buf.getvalue()


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT)")
    metis_db.init_metis_schema(conn)
    metis_shows.init_metis_shows_schema(conn)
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
    conn.execute("CREATE TABLE portfolio_holdings (symbol TEXT PRIMARY KEY, shares REAL)")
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
        "INSERT INTO stocks VALUES ('NVDA', 'NVIDIA Corp', 0, 1, 145.5, 3.2, 34.0, 88.0),"
        " ('SECRET', 'Private Holding Inc', 0, 0, 62.0, -4.1, 15.0, 74.0)"
    )
    conn.execute("INSERT INTO portfolio_holdings VALUES ('SECRET', 50)")
    conn.execute(
        "INSERT INTO youtube_analyses VALUES ('vid1', 'Semiconductor Demand', 'Tech Desk', 'Bullish', 'Good', '2026-12-28T01:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO sitroom_sitrep_cache VALUES ('iran_me', ?, '2026-12-28T01:00:00+00:00')",
        (json.dumps({"theater_name": "Iran & Middle East", "headline": "Tanker insurance ticks higher"}),),
    )
    return conn


def test_show_catalog():
    ids = [s["id"] for s in metis_shows.SHOW_CATALOG]
    assert ids == ["nightcap", "roundtable", "collector"]


def test_nightcap_generation_and_alpha_lock(monkeypatch, tmp_path):
    conn = _make_conn()
    monkeypatch.setattr(metis_shows, "_SHOWS_AUDIO_DIR", tmp_path / "shows")
    monkeypatch.setattr(metis_shows, "is_alpha_unlocked_in_context", lambda: False)
    monkeypatch.setattr(metis_shows, "_weather_snapshot", lambda: {"location": "Fishers, IN", "temp_f": 34.0, "condition": "Clear", "daily": []})
    monkeypatch.setattr(metis_shows, "_open_readonly_db", lambda _fn: None)

    def _boom(*_a, **_kw):
        raise RuntimeError("offline")

    monkeypatch.setattr(metis_shows, "call_gemini_json", _boom)
    monkeypatch.setattr(metis_shows, "call_local_loaded_json", _boom)

    now = datetime(2026, 12, 28, 22, 0, tzinfo=timezone.utc)
    ed = metis_shows.generate_show_edition(
        conn, "nightcap", force=True, synthesize_audio=False, now_utc=now
    )
    assert ed["show_id"] == "nightcap"
    assert len(ed["chapters"]) == 3
    blob = json.dumps(ed)
    assert "NVDA" in blob
    assert "SECRET" not in blob
    conn.close()


def test_roundtable_two_voice_audio_and_html_escape(monkeypatch, tmp_path):
    conn = _make_conn()
    monkeypatch.setattr(metis_shows, "_SHOWS_AUDIO_DIR", tmp_path / "shows")
    monkeypatch.setattr(metis_shows, "is_alpha_unlocked_in_context", lambda: False)

    def _boom(*_a, **_kw):
        raise RuntimeError("offline")

    monkeypatch.setattr(metis_shows, "call_gemini_json", _boom)
    monkeypatch.setattr(metis_shows, "call_local_loaded_json", _boom)

    used_voices = []

    def _fake_synth(text, **kw):
        used_voices.append(kw.get("voice"))
        return _make_dummy_wav(), "kokoro"

    monkeypatch.setattr(metis_shows, "synthesize_metis_speech_with_meta", _fake_synth)
    monkeypatch.setattr(metis_shows, "_convert_wav_to_ogg_opus", lambda _w, _o: False)

    now = datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc)
    ed = metis_shows.generate_show_edition(
        conn,
        "roundtable",
        foil_id="contrarian",
        force=True,
        synthesize_audio=True,
        now_utc=now,
    )
    assert ed["show_id"] == "roundtable"
    assert ed["foil_id"] == "contrarian"
    assert ed["foil"]["name"] == "The Contrarian"
    assert len(ed["chapters"][0]["dialogue"]) >= 2
    assert ed["has_audio"] is True
    assert ed["audio_duration_sec"] > 0
    # Must synthesize BOTH Metis voice AND Contrarian's bm_george voice
    assert "bm_george" in used_voices
    assert any(v != "bm_george" for v in used_voices)

    # Verify Telegram HTML escaping preserves '>' as '&gt;' without stripping it
    captured = {}
    metis_db.save_metis_config(conn, {"telegram_enabled": True})
    monkeypatch.setattr(
        metis_shows,
        "send_telegram_push",
        lambda _c, html_text, **_kw: (captured.setdefault("html", html_text), {"ok": True})[1],
    )
    ed_special = dict(ed)
    ed_special["headline"] = "Margins > 30% & growth < peak"
    res = metis_shows.deliver_show_to_telegram(conn, ed_special)
    assert res["text_sent"] is True
    assert "&gt;" in captured["html"]
    assert "&lt;" in captured["html"]
    assert "&amp;" in captured["html"]
    conn.close()


def test_collector_missing_dbs_graceful(monkeypatch, tmp_path):
    conn = _make_conn()
    monkeypatch.setattr(metis_shows, "_SHOWS_AUDIO_DIR", tmp_path / "shows")
    monkeypatch.setattr(metis_shows, "_open_readonly_db", lambda _fn: None)

    def _boom(*_a, **_kw):
        raise RuntimeError("offline")

    monkeypatch.setattr(metis_shows, "call_gemini_json", _boom)
    monkeypatch.setattr(metis_shows, "call_local_loaded_json", _boom)

    ed = metis_shows.generate_show_edition(conn, "collector", force=True, synthesize_audio=False)
    assert ed["show_id"] == "collector"
    assert len(ed["chapters"]) == 3
    conn.close()


def test_cowatch_short_chunk_grounding_alpha_lock_and_dedup(monkeypatch):
    conn = _make_conn()
    called = {"llm": 0}

    def _llm(*_a, **_kw):
        called["llm"] += 1
        raise RuntimeError("offline")

    monkeypatch.setattr(metis_cowatch, "call_gemini_json", _llm)
    monkeypatch.setattr(metis_cowatch, "call_local_loaded_json", _llm)

    # Short filler -> zero LLM calls, zero footnotes
    short = metis_cowatch.analyze_cowatch_chunk(conn, chunk_text="yeah okay right")
    assert short["footnotes"] == []
    assert called["llm"] == 0

    # Alpha locked -> matches NVDA & Iran, NEVER exposes SECRET holding
    monkeypatch.setattr(metis_cowatch, "is_alpha_unlocked_in_context", lambda: False)
    res = metis_cowatch.analyze_cowatch_chunk(
        conn,
        chunk_text="Analysts just said NVDA and SECRET could move sharply if Iran escalates in the Strait of Hormuz.",
    )
    assert "NVDA" in res["matched_tickers"]
    assert "SECRET" not in res["matched_tickers"]
    assert "iran_me" in res["matched_theaters"]
    assert len(res["footnotes"]) == 2
    for fn in res["footnotes"]:
        assert "SECRET" not in fn["title"]
        assert "SECRET" not in fn["body"]
        assert "topic=" in fn["debate_hash"]

    # Dedup via seen_keys skips already-shown cards
    seen = [f["dedup_key"] for f in res["footnotes"]]
    res2 = metis_cowatch.analyze_cowatch_chunk(
        conn,
        chunk_text="Analysts keep talking about NVDA and Iran escalation risks right now.",
        seen_keys=seen,
    )
    assert res2["footnotes"] == []
    conn.close()
