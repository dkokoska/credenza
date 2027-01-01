from __future__ import annotations

import asyncio
import pytest
from fastapi.testclient import TestClient

from app.apps.reel import audio as reel_audio
from app.apps.reel import db as reel_db
from app.apps.reel import router as reel_router
from app.core import database, metis_db, metis_telegram
from app.main import app


@pytest.fixture
def isolated_reel_db(tmp_path, monkeypatch):
    db_path = tmp_path / "reel_v2_test.db"
    monkeypatch.setattr(reel_db, "REEL_DB_PATH", db_path)
    if hasattr(reel_db, "_REEL_INITIALIZED_PATHS"):
        reel_db._REEL_INITIALIZED_PATHS.clear()
    reel_db.init_reel_db(db_path, force=True)
    reel_audio.clear_audio_cache()
    database.init_db()
    return db_path


def test_audio_validate_video_id():
    assert reel_audio.validate_video_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    with pytest.raises(ValueError):
        reel_audio.validate_video_id("bad")
    with pytest.raises(ValueError):
        reel_audio.validate_video_id("dQw4w9WgXcQ/../../etc")


def test_audio_resolve_cache_hit(monkeypatch):
    reel_audio.clear_audio_cache()
    calls = {"count": 0}

    def fake_extract(vid: str):
        calls["count"] += 1
        return {
            "video_id": vid,
            "url": "https://cdn.example.invalid/audio.m4a",
            "content_type": "audio/mp4",
            "content_length": 4096,
            "duration_sec": 120,
            "title": "Cache Test",
            "channel_title": "Test Channel",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "http_headers": {},
            "expires_at": 1e12,
        }

    monkeypatch.setattr(reel_audio, "_extract_with_ytdlp", fake_extract)
    first = reel_audio.resolve_audio_stream("abcdefghijk")
    second = reel_audio.resolve_audio_stream("abcdefghijk")
    assert first["content_type"] == "audio/mp4"
    assert second["title"] == "Cache Test"
    assert calls["count"] == 1


def test_audio_stream_range_206(monkeypatch):
    payload = b"0123456789ABCDEF" * 4

    def fake_resolve(vid: str, force: bool = False):
        return {
            "video_id": vid,
            "url": "https://cdn.example.invalid/stream.m4a",
            "content_type": "audio/mp4",
            "content_length": len(payload),
            "duration_sec": 30,
            "title": "Stream Test",
            "channel_title": "Test Channel",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "http_headers": {},
            "expires_at": 1e12,
        }

    class FakeUpstreamResponse:
        def __init__(self, status_code: int, body: bytes, headers: dict):
            self.status_code = status_code
            self._body = body
            self.headers = headers

        async def aiter_bytes(self, chunk_size: int = 65536):
            yield self._body

        async def aclose(self):
            return None

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        def build_request(self, method: str, url: str, headers: dict | None = None):
            return {"method": method, "url": url, "headers": headers or {}}

        async def send(self, req: dict, stream: bool = True):
            rng = (req.get("headers") or {}).get("Range")
            assert rng == "bytes=0-9"
            return FakeUpstreamResponse(
                206,
                payload[:10],
                {
                    "content-type": "audio/mp4",
                    "content-range": f"bytes 0-9/{len(payload)}",
                    "content-length": "10",
                },
            )

        async def aclose(self):
            return None

    monkeypatch.setattr(reel_audio, "resolve_audio_stream", fake_resolve)
    monkeypatch.setattr(reel_audio.httpx, "AsyncClient", FakeAsyncClient)

    async def _run():
        resp = await reel_audio.build_audio_stream_response("abcdefghijk", range_header="bytes=0-9")
        assert resp.status_code == 206
        assert resp.headers["accept-ranges"] == "bytes"
        assert resp.headers["content-type"] == "audio/mp4"
        assert resp.headers["content-range"] == f"bytes 0-9/{len(payload)}"
        chunks = [c async for c in resp.body_iterator]
        assert b"".join(chunks) == payload[:10]

    asyncio.run(_run())


def test_audio_open_ended_range_clamped_to_2mib(monkeypatch):
    total_size = 19 * 1024 * 1024
    expected_end = (2 * 1024 * 1024) - 1
    assert reel_audio._normalize_range_header("bytes=0-", total_size) == f"bytes=0-{expected_end}"
    assert reel_audio._normalize_range_header("bytes=1024-", total_size) == f"bytes=1024-{1024 + expected_end}"
    assert reel_audio._normalize_range_header("bytes=0-1023", total_size) == "bytes=0-1023"
    assert reel_audio._normalize_range_header(f"bytes={total_size - 500}-", total_size) == f"bytes={total_size - 500}-{total_size - 1}"
    assert reel_audio._normalize_range_header("bytes=0-", None) == f"bytes=0-{expected_end}"

    captured_ranges = []

    def fake_resolve(vid: str, force: bool = False):
        return {
            "video_id": vid,
            "url": "https://cdn.example.invalid/stream.m4a",
            "content_type": "audio/mp4",
            "content_length": total_size,
            "duration_sec": 600,
            "title": "Big Stream",
            "channel_title": "Test Channel",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "http_headers": {},
            "expires_at": 1e12,
        }

    class FakeUpstreamResponse:
        def __init__(self, status_code: int, body: bytes, headers: dict):
            self.status_code = status_code
            self._body = body
            self.headers = headers

        async def aiter_bytes(self, chunk_size: int = 65536):
            yield self._body

        async def aclose(self):
            return None

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        def build_request(self, method: str, url: str, headers: dict | None = None):
            return {"method": method, "url": url, "headers": headers or {}}

        async def send(self, req: dict, stream: bool = True):
            rng = (req.get("headers") or {}).get("Range")
            captured_ranges.append(rng)
            return FakeUpstreamResponse(
                206,
                b"ok",
                {
                    "content-type": "audio/mp4",
                    "content-range": f"bytes 0-{expected_end}/{total_size}",
                    "content-length": str(expected_end + 1),
                },
            )

        async def aclose(self):
            return None

    monkeypatch.setattr(reel_audio, "resolve_audio_stream", fake_resolve)
    monkeypatch.setattr(reel_audio.httpx, "AsyncClient", FakeAsyncClient)

    async def _run():
        resp = await reel_audio.build_audio_stream_response("abcdefghijk", range_header="bytes=0-")
        assert resp.status_code == 206
        assert captured_ranges == [f"bytes=0-{expected_end}"]
        assert resp.headers["content-range"] == f"bytes 0-{expected_end}/{total_size}"
        assert resp.headers["content-length"] == str(expected_end + 1)

    asyncio.run(_run())


def test_continue_watching_and_suite_pulse(isolated_reel_db):
    conn = reel_db.get_reel_connection(isolated_reel_db)
    try:
        reel_db.upsert_video(
            conn,
            {
                "video_id": "vid11111111",
                "channel_id": "UCtest",
                "channel_title": "Test Ch",
                "title": "Halfway Video",
                "duration_sec": 600,
                "published_at": "2026-12-30T10:00:00Z",
            },
            commit=True,
        )
        reel_db.update_video_state(conn, "vid11111111", position_sec=180, duration_sec=600, touch_played=True)
        reel_db.add_to_queue(
            conn,
            video_id="vid22222222",
            title="Queued Video",
            channel_id="UCtest",
            channel_title="Test Ch",
            duration_sec=300,
        )
    finally:
        conn.close()

    client = TestClient(app)
    cw_res = client.get("/api/reel/continue-watching?limit=5")
    assert cw_res.status_code == 200
    cw_items = cw_res.json()["items"]
    assert len(cw_items) == 1
    assert cw_items[0]["video_id"] == "vid11111111"
    assert cw_items[0]["position_sec"] == 180.0

    pulse_res = client.get("/api/reel/suite-pulse")
    assert pulse_res.status_code == 200
    pulse = pulse_res.json()
    assert pulse["queue_count"] == 1
    assert pulse["queue_head"]["video_id"] == "vid22222222"
    assert len(pulse["continue_watching"]) == 1


def test_save_video_to_zettelkasten(isolated_reel_db, monkeypatch):
    def fake_detail(conn, vid, refresh=False):
        return {
            "video_id": vid,
            "title": "Deep Systems Talk",
            "channel_id": "UCsys",
            "channel_title": "Systems Weekly",
            "description": "Exploring local-first memory architectures.",
            "has_brief": False,
        }

    def fake_brief(conn, vid, force=False):
        return {
            "video_id": vid,
            "title": "Deep Systems Talk",
            "summary": "Local-first storage cuts latency and preserves ownership.",
            "takeaways": ["SQLite WAL handles concurrent reads cleanly.", "Separate hot and cold databases."],
        }

    monkeypatch.setattr(reel_router, "get_video_detail", fake_detail)
    monkeypatch.setattr(reel_router, "generate_video_ai_brief", fake_brief)

    client = TestClient(app)
    res = client.post("/api/reel/videos/vid33333333/save-zettel", json={"generate_brief": True})
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["used_brief"] is True
    assert data["target_hash"] == "#/metis?tab=zettel"

    conn = database.get_connection()
    try:
        mems = metis_db.list_memories(conn, status="active")
        matched = [m for m in mems if m["id"] == data["memory_id"]]
        assert len(matched) == 1
        assert "reel" in matched[0]["entity_tags"]
        assert "Systems Weekly" in matched[0]["content"]
        assert "SQLite WAL" in matched[0]["content"]
    finally:
        conn.close()


def test_telegram_youtube_auto_queue_and_brief_callback(isolated_reel_db, monkeypatch):
    conn = database.get_connection()
    try:
        metis_db.save_metis_config(
            conn,
            {
                "telegram_enabled": True,
                "telegram_bot_token": "dummy-token",
                "telegram_allowed_chat_id": "12345",
                "telegram_last_update_id": 0,
            },
        )
        sent_messages = []

        def fake_send(c, text, **kwargs):
            sent_messages.append({"text": text, "kwargs": kwargs})
            return {"ok": True, "sent_chunks": 1}

        from app.apps.reel import telegram_bridge as reel_tg

        monkeypatch.setattr(metis_telegram, "send_telegram_push", fake_send)
        monkeypatch.setattr(reel_tg, "resolve_credenza_https_url", lambda: "https://example.ts.net:8440")
        monkeypatch.setattr(metis_telegram, "_tg_call", lambda *a, **kw: {"ok": True})

        from app.apps.reel import extras as reel_extras
        from app.apps.reel import youtube_client as reel_yt

        monkeypatch.setattr(
            reel_yt,
            "resolve_any_youtube_url",
            lambda c, u: {
                "kind": "video",
                "id": "vid44444444",
                "title": "Test Shared Video",
                "channel_id": "UCshare",
                "channel_title": "Share Channel",
                "duration_sec": 305,
            },
        )
        monkeypatch.setattr(
            reel_extras,
            "generate_video_ai_brief",
            lambda c, v, force=False: {
                "title": "Test Shared Video",
                "summary": "Short summary here.",
                "takeaways": ["Point A", "Point B"],
            },
        )

        # 1) Incoming shared YouTube link
        upd = {
            "update_id": 101,
            "message": {
                "chat": {"id": 12345},
                "text": "https://youtu.be/vid44444444",
            },
        }
        res = metis_telegram.process_telegram_update(conn, upd)
        assert res["status"] == "reel_queued"
        assert res["video_id"] == "vid44444444"
        assert len(sent_messages) == 1
        kb = sent_messages[0]["kwargs"]["reply_markup"]["inline_keyboard"]
        assert kb[0][0]["url"] == "https://example.ts.net:8440/#/reel/watch/vid44444444"
        assert kb[0][1]["url"] == "https://example.ts.net:8440/#/reel/watch/vid44444444?audio=1"
        assert kb[1][0]["callback_data"] == "reel_brief:vid44444444"
        assert kb[1][1]["callback_data"] == "reel_cast:vid44444444"

        # 2) Verify added to queue
        rconn = reel_db.get_reel_connection(isolated_reel_db)
        try:
            q = reel_db.list_queue(rconn)
            assert [x["video_id"] for x in q] == ["vid44444444"]
        finally:
            rconn.close()

        # 3) Callback query for AI Brief
        cb_upd = {
            "update_id": 102,
            "callback_query": {
                "id": "cb1",
                "data": "reel_brief:vid44444444",
                "message": {"chat": {"id": 12345}},
            },
        }
        cb_res = metis_telegram.process_telegram_update(conn, cb_upd)
        assert cb_res["status"] == "callback_resolved"
        assert "Short summary here." in sent_messages[-1]["text"]
        assert "Point A" in sent_messages[-1]["text"]
    finally:
        conn.close()
