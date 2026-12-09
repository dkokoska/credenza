import asyncio
import json
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.trips import db as trips_db
from app.core import database, live_router


class _FakeUpstreamWS:
    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []
        self._incoming: asyncio.Queue = asyncio.Queue()

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if "setup" in msg:
            await self._incoming.put(json.dumps({"setupComplete": {}}))
        elif "realtimeInput" in msg and "text" in msg["realtimeInput"]:
            await self._incoming.put(
                json.dumps(
                    {
                        "toolCall": {
                            "functionCalls": [
                                {
                                    "id": "tc-1",
                                    "name": "lookup_city_and_travel_time",
                                    "args": {"destination_query": "Chicago"},
                                }
                            ]
                        }
                    }
                )
            )
            await self._incoming.put(
                json.dumps(
                    {
                        "serverContent": {
                            "modelTurn": {
                                "parts": [
                                    {
                                        "inlineData": {
                                            "mimeType": "audio/pcm;rate=24000",
                                            "data": "AAAA",
                                        }
                                    }
                                ]
                            },
                            "outputTranscription": {"text": "Checking Chicago."},
                            "interrupted": True,
                        }
                    }
                )
            )
        elif "toolResponse" in msg:
            await self._incoming.put(
                json.dumps(
                    {
                        "serverContent": {
                            "outputTranscription": {"text": "Chicago ORD ready."},
                            "turnComplete": True,
                        }
                    }
                )
            )

    async def recv(self) -> str:
        return await self._incoming.get()

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        item = await self._incoming.get()
        if item is None:
            raise StopAsyncIteration
        return item

    async def close_stream(self) -> None:
        await self._incoming.put(None)


class _FakeUpstreamCtx:
    def __init__(self, ws: _FakeUpstreamWS) -> None:
        self._ws = ws

    async def __aenter__(self) -> _FakeUpstreamWS:
        return self._ws

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        self._ws._incoming.put_nowait(None)
        return False


@pytest.fixture
def live_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_live_core.db"
    tdb_file = tmp_path / "test_live_trips.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", tdb_file)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    database.init_db(core_db)
    trips_db.init_trips_db(tdb_file)
    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": "fake-live-key"})
    conn.close()
    return core_db, tdb_file, TestClient(main.app)


def test_gemini_live_websocket_bridge_and_save_transcript(live_client, monkeypatch):
    _, _, client = live_client
    fake_ws = _FakeUpstreamWS()
    monkeypatch.setattr(live_router, "_open_upstream_live_ws", lambda api_key: _FakeUpstreamCtx(fake_ws))

    trip_id = client.get("/api/trips").json()[0]["id"]

    with client.websocket_connect(f"/api/live/ws?app=trips&trip_id={trip_id}&voice=Puck") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["model"] == "gemini-4-live"
        assert ready["voice"] == "Puck"

        # Send text + audio + audio_end frames
        ws.send_json({"type": "text", "text": "Look up Chicago for our weekend"})
        ws.send_json({"type": "audio", "data": "BBBB"})
        ws.send_json({"type": "audio_end"})

        seen_types = []
        audio_payload = None
        tool_done = None
        for _ in range(12):
            ev = ws.receive_json()
            seen_types.append(ev["type"])
            if ev["type"] == "audio":
                audio_payload = ev["data"]
            elif ev["type"] == "tool_done":
                tool_done = ev
            if "turn_complete" in seen_types and tool_done is not None:
                break

        assert "audio" in seen_types
        assert audio_payload == "AAAA"
        assert "interrupted" in seen_types
        assert "output_transcript" in seen_types
        assert "tool_start" in seen_types
        assert tool_done is not None
        assert tool_done["tool"] == "lookup_city_and_travel_time"
        assert tool_done["status"] == "ok"

    setup_frame = fake_ws.sent[0]["setup"]
    assert setup_frame["model"] == "models/gemini-4-live"
    assert setup_frame["generationConfig"]["responseModalities"] == ["AUDIO"]
    decls = setup_frame["tools"][0]["functionDeclarations"]
    assert all(d.get("behavior") == "NON_BLOCKING" for d in decls)
    assert any(
        "toolResponse" in f
        and f["toolResponse"]["functionResponses"][0]["id"] == "tc-1"
        and f["toolResponse"]["functionResponses"][0]["name"] == "lookup_city_and_travel_time"
        for f in fake_ws.sent
    )

    # Verify save-transcript persists thread & assistant message in trips.db
    save_res = client.post(
        "/api/live/save-transcript",
        json={
            "app": "trips",
            "trip_id": trip_id,
            "model": "gemini-4-live",
            "turns": [
                {"role": "user", "text": "Plan a Chicago museum"},
                {"role": "user", "text": "and Cubs weekend."},
                {"role": "assistant", "text": "Friday Wrigley Field, Saturday Art Institute."},
            ],
            "tool_steps": [
                {"tool": "lookup_city_and_travel_time", "status": "ok", "summary": "Located Chicago, IL", "duration_ms": 12.4}
            ],
        },
    )
    assert save_res.status_code == 200
    saved = save_res.json()
    assert saved["thread_id"] > 0
    assert saved["message_id"] > 0

    thread = client.get(f"/api/trips/agent/threads/{saved['thread_id']}").json()
    assert len(thread["messages"]) == 2
    assert thread["messages"][0]["content"] == "Plan a Chicago museum and Cubs weekend."
    assert thread["messages"][1]["model"] == "gemini-4-live"
    assert len(thread["messages"][1]["tool_steps"]) == 1
