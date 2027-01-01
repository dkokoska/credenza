"""Local CPU int8 faster-whisper live tab audio transcription & Nooner transcript pins."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import logging
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional
import wave
from zoneinfo import ZoneInfo

import numpy as np

from .database import register_schema_initializer

logger = logging.getLogger(__name__)

try:
    from faster_whisper import WhisperModel  # type: ignore[import-untyped]
except Exception:  # pragma: no cover
    WhisperModel = None  # type: ignore[assignment]

_DEFAULT_MODEL_SIZE = "small.en"
_MODEL_LOCK = threading.Lock()
_MODEL_CACHE: Dict[str, Any] = {}

_HALLUCINATION_EXACT = {
    "thank you.",
    "thank you",
    "thanks for watching.",
    "thanks for watching!",
    "thanks for watching",
    "please subscribe.",
    "please subscribe",
    "subscribe.",
    "you",
    "[blank_audio]",
    "(blank audio)",
    "[silence]",
    "(silence)",
    "[music]",
    "(music)",
}


def init_metis_listen_schema(conn: sqlite3.Connection) -> None:
    from .database import table_exists

    if table_exists(conn, "metis_live_transcript_pins"):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_live_transcript_pins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            edition_date TEXT NOT NULL,
            title TEXT NOT NULL,
            source_label TEXT NOT NULL DEFAULT '',
            transcript TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_metis_listen_pins_date ON metis_live_transcript_pins(edition_date DESC, id DESC)"
    )


register_schema_initializer(init_metis_listen_schema)


def _eastern_today() -> str:
    now = datetime.now(timezone.utc)
    try:
        return now.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        return now.astimezone(timezone(timedelta(hours=-5))).strftime("%Y-%m-%d")


def get_listen_status() -> Dict[str, Any]:
    return {
        "available": WhisperModel is not None,
        "model": _DEFAULT_MODEL_SIZE,
        "device": "cpu",
        "compute_type": "int8",
    }


def _get_whisper_model(model_size: str = _DEFAULT_MODEL_SIZE) -> Any:
    if WhisperModel is None:
        raise RuntimeError(
            "faster-whisper is not installed in the backend environment."
        )
    key = (model_size or _DEFAULT_MODEL_SIZE).strip()
    with _MODEL_LOCK:
        inst = _MODEL_CACHE.get(key)
        if inst is None:
            logger.info("Loading faster-whisper model '%s' on CPU (int8)...", key)
            inst = WhisperModel(key, device="cpu", compute_type="int8", cpu_threads=4)
            _MODEL_CACHE[key] = inst
        return inst


def _clean_whisper_text(raw: str) -> str:
    txt = " ".join((raw or "").split()).strip()
    if not txt:
        return ""
    if txt.lower() in _HALLUCINATION_EXACT:
        return ""
    return txt


def _decode_pcm16_wav_to_float32(wav_bytes: bytes, target_rate: int = 16000) -> np.ndarray:
    """Decode RIFF/WAVE PCM16 mono/stereo bytes directly into 16 kHz float32 numpy array (bypasses PyAV)."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if not raw or sampwidth != 2:
        return np.zeros(0, dtype=np.float32)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_channels > 1:
        pcm = pcm.reshape(-1, n_channels).mean(axis=1)
    if rate != target_rate and rate > 0 and pcm.size > 0:
        out_len = max(1, int(round(pcm.size * (float(target_rate) / float(rate)))))
        x_old = np.linspace(0.0, 1.0, num=pcm.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
    return pcm


def transcribe_audio_chunk_wav(
    wav_bytes: bytes,
    *,
    model_size: str = _DEFAULT_MODEL_SIZE,
) -> Dict[str, Any]:
    """Transcribe a short 16kHz PCM WAV chunk locally on CPU int8 (0 GPU VRAM)."""
    if not wav_bytes or len(wav_bytes) < 64:
        return {"text": "", "duration_ms": 0, "model": f"faster-whisper/{model_size}"}
    t0 = time.perf_counter()
    audio = _decode_pcm16_wav_to_float32(wav_bytes, target_rate=16000)
    if audio.size == 0:
        return {"text": "", "duration_ms": 0, "model": f"faster-whisper/{model_size}"}
    model = _get_whisper_model(model_size)
    segments, _info = model.transcribe(
        audio,
        language="en",
        beam_size=1,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        condition_on_previous_text=False,
    )
    parts: List[str] = []
    for seg in segments:
        s_txt = _clean_whisper_text(getattr(seg, "text", ""))
        if s_txt:
            parts.append(s_txt)
    cleaned = _clean_whisper_text(" ".join(parts))
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "text": cleaned,
        "duration_ms": elapsed_ms,
        "model": f"faster-whisper/{model_size}",
    }


def _row_to_pin(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "edition_date": str(row["edition_date"]),
        "title": str(row["title"]),
        "source_label": str(row["source_label"] or ""),
        "transcript": str(row["transcript"]),
        "created_at": str(row["created_at"]),
    }


def pin_live_transcript(
    conn: sqlite3.Connection,
    *,
    title: str,
    source_label: str = "",
    transcript: str,
    edition_date: Optional[str] = None,
) -> Dict[str, Any]:
    init_metis_listen_schema(conn)
    clean_text = (transcript or "").strip()
    if not clean_text:
        raise ValueError("Transcript cannot be empty.")
    clean_title = (title or "").strip()[:120] or f"Live Stream ({source_label or 'Tab Audio'})"[:120]
    clean_source = (source_label or "").strip()[:120]
    ed_date = (edition_date or "").strip() or _eastern_today()
    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_live_transcript_pins (edition_date, title, source_label, transcript, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (ed_date, clean_title, clean_source, clean_text[:12000], now_iso),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM metis_live_transcript_pins WHERE id = ?",
        (int(cur.lastrowid),),
    ).fetchone()
    return _row_to_pin(row)


def list_live_transcript_pins(
    conn: sqlite3.Connection,
    *,
    edition_date: Optional[str] = None,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    init_metis_listen_schema(conn)
    lim = max(1, min(50, int(limit)))
    if edition_date and str(edition_date).strip():
        rows = conn.execute(
            "SELECT * FROM metis_live_transcript_pins WHERE edition_date = ? ORDER BY id DESC LIMIT ?",
            (str(edition_date).strip(), lim),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metis_live_transcript_pins ORDER BY edition_date DESC, id DESC LIMIT ?",
            (lim,),
        ).fetchall()
    return [_row_to_pin(r) for r in rows]


def delete_live_transcript_pin(conn: sqlite3.Connection, pin_id: int) -> bool:
    init_metis_listen_schema(conn)
    cur = conn.execute("DELETE FROM metis_live_transcript_pins WHERE id = ?", (int(pin_id),))
    conn.commit()
    return cur.rowcount > 0
