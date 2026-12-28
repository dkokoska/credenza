from __future__ import annotations

import base64
import io
import sqlite3
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import metis_listen, metis_router


def _make_wav_b64(duration_sec: float = 0.25, rate: int = 16000) -> str:
    nframes = int(duration_sec * rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * nframes)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    metis_listen.init_metis_listen_schema(conn)
    return conn


def test_transcribe_hallucination_filter_and_mock_model(monkeypatch):
    class FakeSeg:
        def __init__(self, text: str):
            self.text = text

    class FakeModel:
        def transcribe(self, _path, **_kwargs):
            return [FakeSeg("Nvidia beat estimates."), FakeSeg("Thanks for watching.")], None

    monkeypatch.setattr(metis_listen, "_get_whisper_model", lambda _sz="small.en": FakeModel())
    wav_bytes = base64.b64decode(_make_wav_b64())
    res = metis_listen.transcribe_audio_chunk_wav(wav_bytes)
    assert res["text"] == "Nvidia beat estimates."
    assert res["model"] == "faster-whisper/small.en"

    assert metis_listen._clean_whisper_text("Thank you.") == ""
    assert metis_listen._clean_whisper_text("[BLANK_AUDIO]") == ""


def test_listen_pin_crud():
    conn = _make_conn()
    try:
        pin = metis_listen.pin_live_transcript(
            conn,
            title="CNBC Midday Call",
            source_label="Chrome Tab: CNBC",
            transcript="Fed speakers signaled patience on rate cuts.",
            edition_date="2026-12-28",
        )
        assert pin["id"] > 0
        assert pin["edition_date"] == "2026-12-28"
        assert pin["source_label"] == "Chrome Tab: CNBC"

        pins = metis_listen.list_live_transcript_pins(conn, edition_date="2026-12-28")
        assert len(pins) == 1
        assert pins[0]["title"] == "CNBC Midday Call"

        assert metis_listen.list_live_transcript_pins(conn, edition_date="2026-12-29") == []
        assert metis_listen.delete_live_transcript_pin(conn, pin["id"]) is True
        assert metis_listen.delete_live_transcript_pin(conn, pin["id"]) is False
    finally:
        conn.close()


def test_listen_api_endpoints(tmp_path, monkeypatch):
    db_file = tmp_path / "listen_test.db"

    def _get_test_conn():
        c = sqlite3.connect(str(db_file))
        c.row_factory = sqlite3.Row
        metis_listen.init_metis_listen_schema(c)
        return c

    monkeypatch.setattr(metis_router, "get_connection", _get_test_conn)
    monkeypatch.setattr(
        metis_router,
        "transcribe_audio_chunk_wav",
        lambda _b: {"text": "Yields dipped four basis points.", "duration_ms": 142, "model": "faster-whisper/small.en"},
    )

    app = FastAPI()
    app.include_router(metis_router.router)
    client = TestClient(app)

    r_st = client.get("/api/metis/listen/status")
    assert r_st.status_code == 200
    assert r_st.json()["device"] == "cpu"

    r_tr = client.post("/api/metis/listen/transcribe", json={"audio_wav_b64": _make_wav_b64()})
    assert r_tr.status_code == 200
    assert r_tr.json()["text"] == "Yields dipped four basis points."

    r_pin = client.post(
        "/api/metis/listen/pins",
        json={
            "title": "Bond Desk Stream",
            "source_label": "Tab Audio",
            "transcript": "Yields dipped four basis points.",
            "edition_date": "2026-12-28",
        },
    )
    assert r_pin.status_code == 200
    pid = r_pin.json()["id"]

    r_list = client.get("/api/metis/listen/pins?edition_date=2026-12-28")
    assert r_list.status_code == 200
    assert len(r_list.json()["pins"]) == 1

    r_del = client.delete(f"/api/metis/listen/pins/{pid}")
    assert r_del.status_code == 200
    assert r_del.json()["ok"] is True
