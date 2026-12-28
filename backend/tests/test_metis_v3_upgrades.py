"""Tests for Metis v3 upgrades: Auto-Memory v2, Recall, Decision Journal, Suite Tools & Kokoro TTS."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest

from app.core import metis_db, metis_memory, metis_suite_tools, metis_tts


@pytest.fixture()
def mem_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS core_settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS core_agent_threads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id TEXT NOT NULL,
            title TEXT NOT NULL,
            context_json TEXT DEFAULT '{}',
            created_at TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS core_agent_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            thread_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            tool_steps_json TEXT DEFAULT '[]',
            cards_json TEXT DEFAULT '[]',
            model TEXT DEFAULT '',
            created_at TEXT
        );
        """
    )
    metis_db.init_metis_schema(conn)
    # Re-run to verify idempotent migration
    metis_db.init_metis_schema(conn)
    yield conn
    conn.close()


def test_tiered_semantic_recall_and_decision_journal(mem_conn):
    metis_db.create_memory(
        mem_conn,
        category="cooking",
        title="Cast Iron Searing",
        content="Prefers smoking-hot cast iron pan for chicken thighs with garlic.",
        importance=3,
        pinned=False,
        entity_tags="app:chef,chicken",
    )
    metis_db.create_memory(
        mem_conn,
        category="gaming",
        title="Board Game Night",
        content="Friday nights are for Euro board games like Brass Birmingham.",
        importance=3,
        pinned=False,
        entity_tags="app:dude,bgg",
    )
    dec = metis_db.create_memory(
        mem_conn,
        category="decision",
        title="Hold PFE Through Earnings",
        content="Held PFE expecting dividend stability and pipeline catalyst.",
        importance=5,
        pinned=False,
        entity_tags="ticker:pfe",
        review_at="2020-01-01",
    )

    recall = metis_memory.retrieve_relevant_memories(
        mem_conn,
        query_text="How should I sear chicken tonight?",
        active_context={"active_app": "chef"},
    )
    recalled_titles = [m["title"] for m in recall["recalled"]]
    assert recalled_titles[0] == "Cast Iron Searing"
    assert len(recall["due_decisions"]) == 1
    assert recall["due_decisions"][0]["id"] == dec["id"]

    # Mark reviewed removes it from due decisions
    metis_db.mark_decision_reviewed(mem_conn, dec["id"])
    assert metis_db.list_due_decision_memories(mem_conn) == []


def test_hybrid_auto_memory_consolidation(mem_conn, monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    cur = mem_conn.execute(
        "INSERT INTO core_agent_threads (app_id, title, created_at, updated_at) VALUES ('metis', 'Test', ?, ?)",
        (now, now),
    )
    tid = cur.lastrowid
    mem_conn.execute(
        "INSERT INTO core_agent_messages (thread_id, role, content, created_at) VALUES (?, 'user', 'I love espresso after lunch and plan to review NVDA cap in February.', ?)",
        (tid, now),
    )
    mem_conn.commit()

    def fake_llm(_prompt, model="gemma4:26b"):
        return {
            "memories": [
                {
                    "category": "preference",
                    "title": "Afternoon Espresso",
                    "content": "Enjoys espresso after lunch.",
                    "importance": 2,
                    "entity_tags": "coffee",
                },
                {
                    "category": "investing_rule",
                    "title": "NVDA Position Cap Review",
                    "content": "Review NVDA max portfolio weight in February.",
                    "importance": 5,
                    "entity_tags": "ticker:nvda",
                    "review_at": "2027-02-01",
                },
            ],
            "summary": "Captured espresso preference and NVDA cap rule.",
        }

    monkeypatch.setattr(metis_memory, "_call_local_consolidator_llm", fake_llm)
    res = metis_memory.consolidate_metis_memories(mem_conn, force=True)
    assert res["ok"] is True
    assert res["auto_saved"] == 1
    assert res["staged"] == 1

    active_titles = {m["title"] for m in metis_db.list_memories(mem_conn, status="active")}
    pending = metis_db.list_pending_memories(mem_conn)
    assert "Afternoon Espresso" in active_titles
    assert len(pending) == 1
    assert pending[0]["title"] == "NVDA Position Cap Review"

    # Approve promotes pending -> active
    metis_db.approve_pending_memory(mem_conn, pending[0]["id"])
    assert len(metis_db.list_pending_memories(mem_conn)) == 0
    assert "NVDA Position Cap Review" in {m["title"] for m in metis_db.list_memories(mem_conn, status="active")}


def test_suite_tools_xml_and_mocked_endpoints(monkeypatch):
    xml_sample = (
        "<rss><channel><title>HN</title>"
        "<item><title>Lightpanda 1.0</title><link>https://lightpanda.io</link><pubDate>Sat, 26 Dec 2026</pubDate></item>"
        "</channel></rss>"
    )
    items = metis_suite_tools._parse_feed_xml(xml_sample, limit=5)
    assert len(items) == 1
    assert items[0]["title"] == "Lightpanda 1.0"

    monkeypatch.setattr(
        metis_suite_tools,
        "_get_json",
        lambda url, timeout=5.0, params=None: ({"gpu": {"temperature_c": 42}}, None) if "gpu" in url else ({"services": []}, None),
    )
    out, summary = metis_suite_tools.exec_query_atlas_homelab({"section": "gpu"})
    assert out["gpu"]["gpu"]["temperature_c"] == 42
    assert "atlas" in summary.lower()

    monkeypatch.setattr(
        metis_suite_tools,
        "_post_json",
        lambda url, payload, timeout=120.0: ({"summary": "Cited brief [1]", "sources": [{"url": "https://example.com"}]}, None),
    )
    r_out, r_sum = metis_suite_tools.exec_deep_research_web({"query": "test query", "depth": "quick"})
    assert r_out["summary"] == "Cited brief [1]"
    assert "1 source" in r_sum


def test_kokoro_tts_clean_and_synthesize():
    cleaned = metis_tts.clean_text_for_speech(
        "**Hello** [Metis](https://example.com)!\n```python\nx=1\n```\n[[REPLIES: A | B]]"
    )
    assert "REPLIES" not in cleaned
    assert "https://" not in cleaned
    assert "Hello Metis" in cleaned

    status = metis_tts.get_tts_status()
    assert status["device"] == "cpu"
    assert status["default_voice"] == "blend_transatlantic"
    assert len(status["voices"]) >= 10
    assert len(status["orpheus_voices"]) == 8
    assert status["default_orpheus_url"] == "http://100.83.194.0:5005"

    if status["available"]:
        assert status["model"] == "kokoro-v1.0.onnx"
        assert status["precision"] == "fp32"

        wav_blend = metis_tts.synthesize_metis_speech(
            "Ready across your suite.", voice="blend_transatlantic", speed=1.0
        )
        assert wav_blend[:4] == b"RIFF"
        assert wav_blend[8:12] == b"WAVE"
        assert len(wav_blend) > 10_000

        wav_single = metis_tts.synthesize_metis_speech(
            "Ready across your suite.", voice="af_heart", speed=1.0
        )
        assert wav_single[:4] == b"RIFF"
        assert wav_single[8:12] == b"WAVE"
        assert len(wav_single) > 10_000


def test_orpheus_auto_fallback_and_mocked_success(monkeypatch):
    if not metis_tts.get_tts_status()["available"]:
        class _DummyKokoro:
            def create(self, text, voice, speed, lang):
                return [0.0] * 160, 24000

        class _DummySoundFile:
            @staticmethod
            def write(buf, samples, sr, format="WAV", subtype="PCM_16"):
                buf.write(b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 64)

        monkeypatch.setattr(metis_tts, "_get_kokoro", lambda: _DummyKokoro())
        monkeypatch.setattr(metis_tts, "_resolve_voice_input", lambda kokoro, voice_id: "af_heart")
        if metis_tts.sf is None:
            monkeypatch.setattr(metis_tts, "sf", _DummySoundFile())

    # Unreachable endpoint should fall back seamlessly to local Kokoro
    wav, used = metis_tts.synthesize_metis_speech_with_meta(
        "Fallback check.",
        voice="blend_transatlantic",
        engine="auto",
        orpheus_url="http://127.0.0.1:1",
    )
    assert used == "kokoro"
    assert wav[:4] == b"RIFF"

    fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 64
    monkeypatch.setattr(
        metis_tts,
        "_synthesize_orpheus_wav",
        lambda cleaned, *, base_url, voice, speed, timeout=25.0: fake_wav,
    )
    wav2, used2 = metis_tts.synthesize_metis_speech_with_meta(
        "Hello from 5090.",
        engine="auto",
        orpheus_url="http://100.83.194.0:5005",
        orpheus_voice="tara",
    )
    assert used2 == "orpheus"
    assert wav2 == fake_wav


def test_vrm_avatar_upload_status_and_delete(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.core import metis_router

    monkeypatch.setattr(metis_router, "_VRM_DIR", tmp_path)
    monkeypatch.setattr(metis_router, "_VRM_PATH", tmp_path / "custom.vrm")

    app = FastAPI()
    app.include_router(metis_router.router)
    client = TestClient(app)

    assert client.get("/api/metis/avatar/vrm/status").json()["has_custom_vrm"] is False
    assert client.get("/api/metis/avatar/vrm").status_code == 404

    # Reject bad extension and bad magic bytes
    bad_ext = client.post(
        "/api/metis/avatar/vrm",
        files={"file": ("avatar.txt", b"glTF\x02\x00\x00\x00" + b"\x00" * 32, "text/plain")},
    )
    assert bad_ext.status_code == 400

    bad_hdr = client.post(
        "/api/metis/avatar/vrm",
        files={"file": ("avatar.vrm", b"NOT_GLTF_DATA_1234", "application/octet-stream")},
    )
    assert bad_hdr.status_code == 400

    valid_bytes = b"glTF\x02\x00\x00\x00" + b"\x00" * 64
    ok_up = client.post(
        "/api/metis/avatar/vrm",
        files={"file": ("metis.vrm", valid_bytes, "application/octet-stream")},
    )
    assert ok_up.status_code == 200
    st = ok_up.json()
    assert st["has_custom_vrm"] is True
    assert st["size_bytes"] == len(valid_bytes)

    dl = client.get("/api/metis/avatar/vrm")
    assert dl.status_code == 200
    assert dl.content == valid_bytes

    del_res = client.delete("/api/metis/avatar/vrm")
    assert del_res.status_code == 200
    assert del_res.json()["has_custom_vrm"] is False


def test_telegram_streamlined_formatter_filter_and_cooldowns(mem_conn):
    from datetime import timedelta
    from app.core import metis_agent, metis_telegram

    # 1. Clean formatting without [snake_case] prefixes
    mb_txt = metis_telegram.format_nudge_for_telegram(
        {
            "category": "morning_brief",
            "title": "Morning Brief · Soft Open · 2-5D +12",
            "body": "**Tape & Portfolio**\n- Tape: **Soft Open**",
        }
    )
    assert "[morning_brief]" not in mb_txt
    assert "☀️ **Morning Brief** — Soft Open · 2-5D +12" in mb_txt

    bundle = metis_telegram.format_nudge_bundle_for_telegram(
        [
            {"category": "holding_guard", "title": "NVDA Stop Breach", "body": "Down 4%."},
            {"category": "prebuy", "title": "Pre-Buy Zone Trigger: ORCL", "body": "In zone."},
        ]
    )
    assert "Metis Pulse (2 updates)" in bundle
    assert "[holding_guard]" not in bundle
    assert "[prebuy]" not in bundle

    # 2. Streamlined filter policy + strict Quiet Hours suppression
    sample = [
        {"category": "morning_brief", "severity": "info", "title": "MB", "body": "b"},
        {"category": "day_wrap", "severity": "info", "title": "DW", "body": "b"},
        {"category": "holding_guard", "severity": "info", "title": "HG", "body": "b"},
        {"category": "sitroom_flashpoint", "severity": "high", "title": "FP", "body": "b"},
        {"category": "prebuy", "severity": "high", "title": "PBZ", "body": "b"},
        {"category": "prebuy", "severity": "medium", "title": "PBN", "body": "b"},
        {"category": "sitroom_watch", "severity": "high", "title": "SW", "body": "b"},
        {"category": "news_pulse", "severity": "high", "title": "NP", "body": "b"},
        {"category": "sports_live", "severity": "info", "title": "SL", "body": "b"},
        {"category": "holding_video", "severity": "high", "title": "HV", "body": "b"},
        {"category": "bargain_radar", "severity": "info", "title": "BR", "body": "b"},
        {"category": "chef_prep", "severity": "normal", "title": "CP", "body": "b"},
    ]
    cfg = {"telegram_enabled": True, "telegram_nudge_filter": "streamlined"}
    assert metis_telegram.select_telegram_nudges(sample, cfg, quiet=True) == []
    kept = {n["title"] for n in metis_telegram.select_telegram_nudges(sample, cfg, quiet=False)}
    assert kept == {"MB", "DW", "HG", "FP", "PBZ", "SW", "NP"}

    # 3. Filler title filter
    assert metis_agent._is_watch_filler_title("Middle East Eye — Morning recap") is True
    assert metis_agent._is_watch_filler_title("Daily digest: energy markets") is True
    assert metis_agent._is_watch_filler_title("Iran says oil tanker ablaze in Hormuz") is False

    # 4. Cooldown helper (has_recent_nudge_matching)
    now = datetime.now(timezone.utc)
    metis_db.add_nudge_if_new(
        mem_conn,
        dedup_key="sitroom_watch:2026-12-27:rule9:art1",
        category="sitroom_watch",
        severity="high",
        title="Watch",
        body="Body",
    )
    assert metis_db.has_recent_nudge_matching(mem_conn, "sitroom_watch:%:rule9:%", hours=12, now_utc=now) is True
    assert metis_db.has_recent_nudge_matching(mem_conn, "sitroom_watch:%:rule9:%", hours=12, now_utc=now + timedelta(hours=13)) is False
    assert metis_db.has_recent_nudge_matching(mem_conn, "sitroom_watch:%:other:%", hours=12, now_utc=now) is False

    metis_db.add_nudge_if_new(
        mem_conn,
        dedup_key="news_pulse_flip:2026-12-27:Mixed->Bearish",
        category="news_pulse",
        severity="high",
        title="Flip",
        body="Body",
    )
    assert metis_db.has_recent_nudge_matching(mem_conn, "news_pulse_flip:%", hours=6, now_utc=now + timedelta(minutes=30)) is True
    assert metis_db.has_recent_nudge_matching(mem_conn, "news_pulse_flip:%", hours=6, now_utc=now + timedelta(hours=7)) is False
