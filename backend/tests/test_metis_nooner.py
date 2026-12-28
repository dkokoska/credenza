from __future__ import annotations

from datetime import datetime, timezone
import io
import sqlite3
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import metis_agent, metis_nooner, metis_router, metis_telegram
from app.core.metis_db import init_metis_schema, save_metis_config


def _make_wav(duration_sec: float = 0.25, rate: int = 24000) -> bytes:
    nframes = int(duration_sec * rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * nframes)
    return buf.getvalue()


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    init_metis_schema(conn)
    metis_nooner.init_metis_nooner_schema(conn)
    return conn


def _sample_llm_payload(is_weekend: bool = False):
    return {
        "title": "The Nooner · Weekend Lookahead" if is_weekend else "The Nooner · Tech Leads Midday",
        "headline": "Indices edge higher with 2 YouTube briefings and calm theaters.",
        "_model": "gemini-test",
        "chapters": [
            {
                "id": "markets",
                "title": "Weekend Macro & Watchlist" if is_weekend else "Midday Markets & Portfolio",
                "kicker": "WEEKEND" if is_weekend else "MARKETS",
                "spoken_text": "Starting with markets, indices are up half a percent at midday.",
                "bullets": ["S&P 500 +0.5%", "NVDA leads holdings +2.1%"],
                "metrics": [{"label": "Regime", "value": "Constructive", "tone": "pos"}],
                "links": [{"label": "Open Markets", "href": "#/markets"}],
            },
            {
                "id": "youtube",
                "title": "Morning YouTube Highlights",
                "kicker": "VIDEOS",
                "spoken_text": "Two new videos cover macro rates and AI capex.",
                "bullets": ["Rate path preview before CPI", "Cloud margin check"],
                "metrics": [{"label": "Videos", "value": "2", "tone": "info"}],
                "links": [{"label": "Watch Video", "href": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}],
            },
            {
                "id": "briefcase",
                "title": "Briefcase Breaking Intel",
                "kicker": "INTEL",
                "spoken_text": "Monitored theaters remain calm with zero confirmed escalations.",
                "bullets": ["All priority corridors stable"],
                "metrics": [{"label": "Watch Hits", "value": "0", "tone": "info"}],
                "links": [{"label": "Open Briefcase", "href": "#/sitroom/desk"}],
            },
            {
                "id": "desk",
                "title": "Desk & Afternoon Radar",
                "kicker": "DESK",
                "spoken_text": "You have one task due today and mild weather outside.",
                "bullets": ["1 task due today", "42F and overcast"],
                "metrics": [{"label": "Tasks", "value": "1", "tone": "info"}],
                "links": [{"label": "Companion Dock", "href": "#/companion"}],
            },
        ],
    }


def test_nooner_generate_cache_force_and_weekend(tmp_path, monkeypatch):
    monkeypatch.setattr(metis_nooner, "_NOONER_AUDIO_DIR", tmp_path)
    monkeypatch.setattr(metis_nooner, "collect_nooner_context", lambda conn, now_utc=None: {
        "edition_date": "2026-12-28",
        "day_label": "Monday, Dec 28, 2026",
        "is_weekend": False,
        "markets": {},
        "youtube": {"alpha": [], "briefcase": []},
        "briefcase": {"theaters": [], "watches": [], "headlines": []},
        "desk": {"tasks": {"open_count": 1, "due_today_count": 1, "overdue_count": 0}, "weather": None, "sports": {"live": [], "upcoming": []}},
    })
    calls = {"llm": 0, "tts": 0}

    def fake_resolve(_conn):
        return "fake-key"

    def fake_llm(_key, _prompt, **_kw):
        calls["llm"] += 1
        return _sample_llm_payload(is_weekend=False)

    def fake_tts(_text, **_kw):
        calls["tts"] += 1
        return _make_wav(0.2), "kokoro"

    monkeypatch.setattr(metis_nooner, "resolve_gemini_api_key", fake_resolve)
    monkeypatch.setattr(metis_nooner, "call_gemini_json", fake_llm)
    monkeypatch.setattr(metis_nooner, "synthesize_metis_speech_with_meta", fake_tts)
    monkeypatch.setattr(metis_nooner, "_convert_wav_to_ogg_opus", lambda wav_p, ogg_p: (ogg_p.write_bytes(b"OggS" + b"\x00" * 200) or True))

    conn = _make_conn()
    try:
        monday = datetime(2026, 12, 28, 17, 5, tzinfo=timezone.utc)  # 12:05 PM ET
        ed1 = metis_nooner.generate_nooner_edition(conn, force=False, synthesize_audio=True, now_utc=monday)
        assert ed1["edition_date"] == "2026-12-28"
        assert len(ed1["chapters"]) == 4
        assert ed1["audio_engine"] == "kokoro"
        assert ed1["audio_duration_sec"] > 1.0
        assert ed1["has_audio"] is True
        assert ed1["has_ogg"] is True
        assert calls["llm"] == 1
        assert calls["tts"] == 4

        # Second call without force returns cached edition without extra LLM or TTS calls
        ed2 = metis_nooner.generate_nooner_edition(conn, force=False, synthesize_audio=True, now_utc=monday)
        assert ed2["id"] == ed1["id"]
        assert calls["llm"] == 1
        assert calls["tts"] == 4

        # force=True regenerates cleanly
        ed3 = metis_nooner.generate_nooner_edition(conn, force=True, synthesize_audio=True, now_utc=monday)
        assert ed3["edition_date"] == "2026-12-28"
        assert calls["llm"] == 2
        assert calls["tts"] == 8

        # Deterministic fallback works when LLM throws
        def fail_llm(_key, _prompt, **_kw):
            raise RuntimeError("offline")

        monkeypatch.setattr(metis_nooner, "call_gemini_json", fail_llm)
        sunday = datetime(2026, 12, 27, 17, 5, tzinfo=timezone.utc)
        monkeypatch.setattr(metis_nooner, "collect_nooner_context", lambda conn, now_utc=None: {
            "edition_date": "2026-12-27",
            "day_label": "Sunday, Dec 27, 2026",
            "is_weekend": True,
            "markets": {},
            "youtube": {"alpha": [], "briefcase": []},
            "briefcase": {"theaters": [], "watches": [], "headlines": []},
            "desk": {"tasks": {"open_count": 0, "due_today_count": 0, "overdue_count": 0}, "weather": None, "sports": {"live": [], "upcoming": []}},
        })
        ed_wknd = metis_nooner.generate_nooner_edition(conn, force=False, synthesize_audio=False, now_utc=sunday)
        assert ed_wknd["is_weekend"] is True
        assert ed_wknd["model_used"] == "deterministic-fallback"
        assert ed_wknd["chapters"][0]["title"] == "Weekend Macro & Watchlist"
    finally:
        conn.close()


def test_send_telegram_voice_and_delivery(tmp_path, monkeypatch):
    monkeypatch.setattr(metis_nooner, "_NOONER_AUDIO_DIR", tmp_path)
    captured = {}

    class FakeResp:
        status_code = 200
        encoding = "utf-8"
        text = '{"ok": true, "result": {"message_id": 42}}'

        def json(self):
            return {"ok": True, "result": {"message_id": 42}}

    def fake_post(url, data=None, files=None, timeout=None):
        captured["url"] = url
        captured["data"] = data
        captured["files"] = files
        return FakeResp()

    monkeypatch.setattr(metis_telegram.requests, "post", fake_post)
    monkeypatch.setattr(metis_nooner, "send_telegram_push", lambda conn, text, **_kw: {"ok": True, "sent_chunks": 1})
    monkeypatch.setattr(metis_nooner, "resolve_gemini_api_key", lambda _c: "fake")
    monkeypatch.setattr(metis_nooner, "call_gemini_json", lambda _k, _p, **_kw: _sample_llm_payload())
    monkeypatch.setattr(metis_nooner, "synthesize_metis_speech_with_meta", lambda _t, **_kw: (_make_wav(0.15), "kokoro"))
    monkeypatch.setattr(metis_nooner, "_convert_wav_to_ogg_opus", lambda w, o: (o.write_bytes(b"OggS" + b"\x00" * 200) or True))
    monkeypatch.setattr(metis_nooner, "collect_nooner_context", lambda _c, now_utc=None: {
        "edition_date": "2026-12-28",
        "day_label": "Monday, Dec 28, 2026",
        "is_weekend": False,
        "markets": {},
        "youtube": {"alpha": [], "briefcase": []},
        "briefcase": {"theaters": [], "watches": [], "headlines": []},
        "desk": {"tasks": {"open_count": 0}, "weather": None, "sports": {"live": [], "upcoming": []}},
    })

    conn = _make_conn()
    try:
        save_metis_config(conn, {
            "telegram_enabled": True,
            "telegram_bot_token": "tok_test",
            "telegram_allowed_chat_id": "12345",
            "nooner_telegram_voice": True,
        })
        monday = datetime(2026, 12, 28, 17, 10, tzinfo=timezone.utc)
        ed = metis_nooner.generate_nooner_edition(conn, deliver_telegram=True, synthesize_audio=True, now_utc=monday)
        assert ed["telegram_text_sent"] is True
        assert ed["telegram_voice_sent"] is True
        assert captured["url"].endswith("/sendVoice")
        assert captured["data"]["chat_id"] == "12345"
        assert "voice" in captured["files"]
        assert captured["files"]["voice"][2] == "audio/ogg"
    finally:
        conn.close()


def test_proactive_pulse_triggers_nooner_once_at_noon(tmp_path, monkeypatch):
    monkeypatch.setattr(metis_nooner, "_NOONER_AUDIO_DIR", tmp_path)
    monkeypatch.setattr(metis_nooner, "resolve_gemini_api_key", lambda _c: "fake")
    monkeypatch.setattr(metis_nooner, "call_gemini_json", lambda _k, _p, **_kw: _sample_llm_payload())
    monkeypatch.setattr(metis_nooner, "synthesize_metis_speech_with_meta", lambda _t, **_kw: (_make_wav(0.1), "kokoro"))
    monkeypatch.setattr(metis_nooner, "_convert_wav_to_ogg_opus", lambda w, o: False)
    monkeypatch.setattr(metis_nooner, "collect_nooner_context", lambda _c, now_utc=None: {
        "edition_date": "2026-12-28",
        "day_label": "Monday, Dec 28, 2026",
        "is_weekend": False,
        "markets": {},
        "youtube": {"alpha": [], "briefcase": []},
        "briefcase": {"theaters": [], "watches": [], "headlines": []},
        "desk": {"tasks": {"open_count": 0}, "weather": None, "sports": {"live": [], "upcoming": []}},
    })

    conn = _make_conn()
    try:
        save_metis_config(conn, {
            "proactive_morning_brief": False,
            "proactive_close_wrap": False,
            "proactive_holding_alerts": False,
            "proactive_prebuy_alerts": False,
            "proactive_sports_alerts": False,
            "proactive_nooner": True,
            "nooner_hour": 12,
            "telegram_enabled": False,
        })
        # 11:30 AM ET -> before noon, should not trigger
        before = datetime(2026, 12, 28, 16, 30, tzinfo=timezone.utc)
        metis_agent.run_metis_proactive_pulse(conn, force_brief=False, now_utc=before)
        assert metis_nooner.get_nooner_edition(conn, "2026-12-28") is None

        # 12:05 PM ET -> triggers once
        noon = datetime(2026, 12, 28, 17, 5, tzinfo=timezone.utc)
        res1 = metis_agent.run_metis_proactive_pulse(conn, force_brief=False, now_utc=noon)
        assert metis_nooner.get_nooner_edition(conn, "2026-12-28") is not None
        assert any(n.get("category") == "nooner" for n in res1.get("nudges") or [])

        # 12:45 PM ET -> deduplicated, does not re-create nudge
        later = datetime(2026, 12, 28, 17, 45, tzinfo=timezone.utc)
        res2 = metis_agent.run_metis_proactive_pulse(conn, force_brief=False, now_utc=later)
        assert not any(n.get("category") == "nooner" for n in res2.get("nudges") or [])
    finally:
        conn.close()


def test_nooner_api_endpoints(tmp_path, monkeypatch):
    db_file = tmp_path / "test_nooner.db"

    def _get_test_conn():
        c = sqlite3.connect(str(db_file))
        c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE IF NOT EXISTS core_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        init_metis_schema(c)
        metis_nooner.init_metis_nooner_schema(c)
        return c

    monkeypatch.setattr(metis_router, "get_connection", _get_test_conn)
    monkeypatch.setattr(metis_nooner, "_NOONER_AUDIO_DIR", tmp_path / "audio")
    monkeypatch.setattr(metis_nooner, "resolve_gemini_api_key", lambda _c: "fake")
    monkeypatch.setattr(metis_nooner, "call_gemini_json", lambda _k, _p, **_kw: _sample_llm_payload())
    monkeypatch.setattr(metis_nooner, "synthesize_metis_speech_with_meta", lambda _t, **_kw: (_make_wav(0.1), "kokoro"))
    monkeypatch.setattr(metis_nooner, "_convert_wav_to_ogg_opus", lambda w, o: False)
    monkeypatch.setattr(metis_nooner, "collect_nooner_context", lambda _c, now_utc=None: {
        "edition_date": "2026-12-28",
        "day_label": "Monday, Dec 28, 2026",
        "is_weekend": False,
        "markets": {},
        "youtube": {"alpha": [], "briefcase": []},
        "briefcase": {"theaters": [], "watches": [], "headlines": []},
        "desk": {"tasks": {"open_count": 0}, "weather": None, "sports": {"live": [], "upcoming": []}},
    })

    app = FastAPI()
    app.include_router(metis_router.router)
    client = TestClient(app)

    r_latest0 = client.get("/api/metis/nooner/latest")
    assert r_latest0.status_code == 200
    assert r_latest0.json()["edition"] is None

    r_gen = client.post("/api/metis/nooner/generate", json={"force": False, "deliver_telegram": False, "synthesize_audio": True})
    assert r_gen.status_code == 200
    ed = r_gen.json()["edition"]
    ed_date = ed["edition_date"]

    r_aud = client.get(f"/api/metis/nooner/{ed_date}/audio/0")
    assert r_aud.status_code == 200
    assert r_aud.headers["content-type"] == "audio/wav"
    assert r_aud.headers["x-metis-tts-engine"] == "kokoro"
    assert r_aud.content[:4] == b"RIFF"

    r_played = client.post(f"/api/metis/nooner/{ed_date}/played")
    assert r_played.status_code == 200
    assert r_played.json()["edition"]["played_at"] is not None


def test_nooner_sources_live_pins_and_slash_command(tmp_path, monkeypatch):
    from app.core import database, metis_listen

    monkeypatch.setattr(metis_nooner, "_NOONER_AUDIO_DIR", tmp_path)
    monkeypatch.setattr(metis_nooner, "resolve_gemini_api_key", lambda _c: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(metis_nooner, "synthesize_metis_speech_with_meta", lambda _t, **_kw: (_make_wav(0.1), "kokoro"))
    monkeypatch.setattr(metis_nooner, "_convert_wav_to_ogg_opus", lambda w, o: False)

    database.init_db()
    conn = database.get_connection()
    try:
        metis_listen.init_metis_listen_schema(conn)
        today_str = metis_nooner._eastern_now().strftime("%Y-%m-%d")
        metis_listen.pin_live_transcript(
            conn,
            title="Morning Squawk Segment",
            source_label="Chrome Tab: CNBC",
            transcript="Semiconductors leading early strength after guidance raise.",
            edition_date=today_str,
        )
        ctx = metis_nooner.collect_nooner_context(conn)
        assert len(ctx["youtube"]["live_pins"]) == 1
        assert ctx["youtube"]["live_pins"][0]["title"] == "Morning Squawk Segment"

        fb = metis_nooner._build_fallback_nooner(ctx)
        yt_ch = [c for c in fb["chapters"] if c["id"] == "youtube"][0]
        assert "Chrome Tab: CNBC" in yt_ch["sources"]
        assert any("Morning Squawk Segment" in b for b in yt_ch["bullets"])

        # /nooner slash command recalls & refreshes cleanly
        turn = metis_agent._try_fast_path_slash_command(conn, "/nooner refresh")
        assert turn is not None
        assert any(s["tool"] == "the_nooner" for s in turn["tool_steps"])
        assert "The Nooner" in turn["reply"]
    finally:
        conn.close()

