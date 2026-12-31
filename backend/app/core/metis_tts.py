"""Local CPU-only Kokoro v1.0 ONNX + Remote Windows 5090 Orpheus 3B TTS for Metis."""

from __future__ import annotations

import io
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Tuple

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

try:
    import soundfile as sf
except Exception:  # pragma: no cover
    sf = None  # type: ignore[assignment]

try:
    from kokoro_onnx import Kokoro
except Exception:  # pragma: no cover
    Kokoro = None  # type: ignore[assignment]

_KOKORO_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "kokoro"
_FP32_MODEL_PATH = _KOKORO_DIR / "kokoro-v1.0.onnx"
_INT8_MODEL_PATH = _KOKORO_DIR / "kokoro-v1.0.int8.onnx"
_VOICES_PATH = _KOKORO_DIR / "voices-v1.0.bin"

_VOICE_BLENDS: Dict[str, List[Tuple[str, float]]] = {
    "blend_poised_bright": [("af_aoede", 0.5), ("af_bella", 0.5)],
    "blend_transatlantic": [("af_heart", 0.6), ("bf_emma", 0.4)],
    "blend_soft_observatory": [("af_sarah", 0.65), ("af_nicole", 0.35)],
}

KOKORO_VOICES: List[Dict[str, str]] = [
    {"id": "blend_transatlantic", "label": "Transatlantic Scholar · Heart + Emma (Blend)", "accent": "US/UK Female", "lang": "en-us"},
    {"id": "blend_poised_bright", "label": "Poised & Bright · Aoede + Bella (Blend)", "accent": "US Female", "lang": "en-us"},
    {"id": "blend_soft_observatory", "label": "Soft Observatory · Sarah + Nicole (Blend)", "accent": "US Female", "lang": "en-us"},
    {"id": "af_heart", "label": "Heart · Warm & Natural", "accent": "US Female", "lang": "en-us"},
    {"id": "af_aoede", "label": "Aoede · Smooth & Poised", "accent": "US Female", "lang": "en-us"},
    {"id": "af_bella", "label": "Bella · Bright Conversational", "accent": "US Female", "lang": "en-us"},
    {"id": "af_sarah", "label": "Sarah · Calm & Clear", "accent": "US Female", "lang": "en-us"},
    {"id": "af_kore", "label": "Kore · Crisp & Focused", "accent": "US Female", "lang": "en-us"},
    {"id": "af_nova", "label": "Nova · Calm Analytical", "accent": "US Female", "lang": "en-us"},
    {"id": "af_sky", "label": "Sky · Light & Airy", "accent": "US Female", "lang": "en-us"},
    {"id": "af_nicole", "label": "Nicole · Soft & Intimate", "accent": "US Female", "lang": "en-us"},
    {"id": "af_river", "label": "River · Easygoing", "accent": "US Female", "lang": "en-us"},
    {"id": "bf_emma", "label": "Emma · Crisp British Scholar", "accent": "UK Female", "lang": "en-gb"},
    {"id": "bf_isabella", "label": "Isabella · Warm British", "accent": "UK Female", "lang": "en-gb"},
    {"id": "bf_alice", "label": "Alice · Clear British", "accent": "UK Female", "lang": "en-gb"},
    {"id": "bf_lily", "label": "Lily · Bright British", "accent": "UK Female", "lang": "en-gb"},
    {"id": "bm_george", "label": "George · Classic British", "accent": "UK Male", "lang": "en-gb"},
    {"id": "bm_fable", "label": "Fable · Expressive British", "accent": "UK Male", "lang": "en-gb"},
    {"id": "am_michael", "label": "Michael · Steady American", "accent": "US Male", "lang": "en-us"},
    {"id": "am_fenrir", "label": "Fenrir · Deep American", "accent": "US Male", "lang": "en-us"},
    {"id": "am_puck", "label": "Puck · Lively American", "accent": "US Male", "lang": "en-us"},
]
_VOICE_MAP = {v["id"]: v for v in KOKORO_VOICES}
VALID_TTS_VOICE_IDS = set(_VOICE_MAP.keys())
DEFAULT_TTS_VOICE = "blend_transatlantic"

ORPHEUS_VOICES: List[Dict[str, str]] = [
    {"id": "tara", "label": "Tara · Warm & Conversational", "accent": "US Female", "lang": "en-us"},
    {"id": "leah", "label": "Leah · Calm & Smooth", "accent": "US Female", "lang": "en-us"},
    {"id": "jess", "label": "Jess · Expressive & Bright", "accent": "US Female", "lang": "en-us"},
    {"id": "mia", "label": "Mia · Clear & Friendly", "accent": "US Female", "lang": "en-us"},
    {"id": "zoe", "label": "Zoe · Crisp & Direct", "accent": "US Female", "lang": "en-us"},
    {"id": "leo", "label": "Leo · Steady & Warm (Male)", "accent": "US Male", "lang": "en-us"},
    {"id": "dan", "label": "Dan · Calm & Grounded (Male)", "accent": "US Male", "lang": "en-us"},
    {"id": "zac", "label": "Zac · Casual & Upbeat (Male)", "accent": "US Male", "lang": "en-us"},
]
VALID_ORPHEUS_VOICE_IDS = {v["id"] for v in ORPHEUS_VOICES}
DEFAULT_ORPHEUS_VOICE = "tara"
DEFAULT_ORPHEUS_URL = "http://100.83.194.0:5005"
VALID_TTS_ENGINES = {"auto", "orpheus", "kokoro"}

_LOCK = threading.Lock()
_KOKORO_INSTANCE: Any = None
_KOKORO_LOADED_PATH: Path | None = None
_BLEND_CACHE: Dict[str, Any] = {}

_COOLDOWN_LOCK = threading.Lock()
_ORPHEUS_COOLDOWN_UNTIL: Dict[str, float] = {}
_ORPHEUS_COOLDOWN_SEC = 30.0

_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_REPLY_CHIPS_RE = re.compile(r"\[\[REPLIES:[^\]]*\]\]", re.IGNORECASE)
_MD_CHARS_RE = re.compile(r"[#*_~>|]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_MAX_TTS_CHARS = 2400


def _resolve_model_path() -> Path | None:
    if _FP32_MODEL_PATH.is_file():
        return _FP32_MODEL_PATH
    if _INT8_MODEL_PATH.is_file():
        return _INT8_MODEL_PATH
    return None


def _normalize_orpheus_url(url: str) -> str:
    from .url_safety import validate_local_llm_url

    raw = (url or "").strip().rstrip("/")
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = f"http://{raw}"
    return validate_local_llm_url(raw)


def _tcp_preflight(base_url: str, timeout: float = 0.8) -> None:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname
    if not host:
        raise RuntimeError(f"Invalid Orpheus URL: {base_url}")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return
    except OSError as exc:
        raise RuntimeError(f"Orpheus host {host}:{port} unreachable ({exc})") from exc


def _is_in_cooldown(normalized_url: str) -> bool:
    with _COOLDOWN_LOCK:
        until = _ORPHEUS_COOLDOWN_UNTIL.get(normalized_url, 0.0)
        return time.monotonic() < until


def _set_cooldown(normalized_url: str, seconds: float = _ORPHEUS_COOLDOWN_SEC) -> None:
    with _COOLDOWN_LOCK:
        _ORPHEUS_COOLDOWN_UNTIL[normalized_url] = time.monotonic() + seconds


def _clear_cooldown(normalized_url: str) -> None:
    with _COOLDOWN_LOCK:
        _ORPHEUS_COOLDOWN_UNTIL.pop(normalized_url, None)


def probe_orpheus_endpoint(base_url: str, timeout: float = 2.0) -> Dict[str, Any]:
    """Actively probe a remote Orpheus-FastAPI worker and clear its negative cooldown."""
    normalized = _normalize_orpheus_url(base_url)
    if not normalized:
        return {"reachable": False, "url": "", "latency_ms": 0, "detail": "No Orpheus URL configured."}
    _clear_cooldown(normalized)
    t0 = time.perf_counter()
    try:
        _tcp_preflight(normalized, timeout=min(1.5, timeout))
        last_err = ""
        for path in ("/v1/models", "/"):
            try:
                req = urllib.request.Request(f"{normalized}{path}", method="GET")
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status < 500:
                        ms = int((time.perf_counter() - t0) * 1000)
                        return {
                            "reachable": True,
                            "url": normalized,
                            "latency_ms": ms,
                            "detail": f"Connected (HTTP {resp.status} at {path})",
                        }
            except urllib.error.HTTPError as exc:
                # 404/405 still proves the HTTP server is up and listening
                if exc.code in (401, 403, 404, 405):
                    ms = int((time.perf_counter() - t0) * 1000)
                    return {
                        "reachable": True,
                        "url": normalized,
                        "latency_ms": ms,
                        "detail": f"Listening (HTTP {exc.code} at {path})",
                    }
                last_err = f"HTTP {exc.code}"
            except Exception as exc:
                last_err = str(exc)
        ms = int((time.perf_counter() - t0) * 1000)
        return {"reachable": False, "url": normalized, "latency_ms": ms, "detail": last_err or "No valid HTTP response"}
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        return {"reachable": False, "url": normalized, "latency_ms": ms, "detail": str(exc)}


def _synthesize_orpheus_wav(
    cleaned: str,
    *,
    base_url: str,
    voice: str,
    speed: float,
    timeout: float = 25.0,
) -> bytes:
    normalized = _normalize_orpheus_url(base_url)
    if not normalized:
        raise RuntimeError("No Orpheus 5090 URL configured.")
    _tcp_preflight(normalized, timeout=0.8)

    voice_id = (voice or DEFAULT_ORPHEUS_VOICE).strip().lower()
    if voice_id not in VALID_ORPHEUS_VOICE_IDS:
        voice_id = DEFAULT_ORPHEUS_VOICE

    payload = json.dumps(
        {
            "model": "orpheus",
            "input": cleaned,
            "voice": voice_id,
            "response_format": "wav",
            "speed": speed,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{normalized}/v1/audio/speech",
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "audio/wav, application/octet-stream"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="ignore")[:240]
        except Exception:
            pass
        raise RuntimeError(f"Orpheus returned HTTP {exc.code}: {body or exc.reason}") from exc
    except Exception as exc:
        raise RuntimeError(f"Orpheus request failed: {exc}") from exc

    if not data or len(data) < 44 or data[:4] != b"RIFF":
        raise RuntimeError("Orpheus response was not a valid RIFF/WAVE audio payload.")
    return data


def is_tts_available() -> bool:
    return (
        Kokoro is not None
        and sf is not None
        and _resolve_model_path() is not None
        and _VOICES_PATH.is_file()
    )


def get_tts_status() -> Dict[str, Any]:
    model_path = _resolve_model_path()
    precision = None
    if model_path is not None:
        precision = "fp32" if model_path.name == _FP32_MODEL_PATH.name else "int8"
    return {
        "available": is_tts_available(),
        "engine": "kokoro-onnx",
        "engines": ["auto", "orpheus", "kokoro"],
        "model": model_path.name if model_path is not None else None,
        "precision": precision,
        "default_voice": DEFAULT_TTS_VOICE,
        "voices": list(KOKORO_VOICES),
        "orpheus_voices": list(ORPHEUS_VOICES),
        "default_orpheus_voice": DEFAULT_ORPHEUS_VOICE,
        "default_orpheus_url": DEFAULT_ORPHEUS_URL,
        "device": "cpu",
    }


def _get_kokoro() -> Any:
    global _KOKORO_INSTANCE, _KOKORO_LOADED_PATH
    model_path = _resolve_model_path()
    if not is_tts_available() or model_path is None:
        raise RuntimeError(
            "Local Kokoro TTS model files are not installed in backend/data/kokoro/."
        )
    if _KOKORO_INSTANCE is None or _KOKORO_LOADED_PATH != model_path:
        with _LOCK:
            if _KOKORO_INSTANCE is None or _KOKORO_LOADED_PATH != model_path:
                from .mem_guard import build_ort_cpu_session

                _BLEND_CACHE.clear()
                inst = None
                if Kokoro is not None and hasattr(Kokoro, "from_session"):
                    sess = build_ort_cpu_session(str(model_path))
                    if sess is not None:
                        try:
                            inst = Kokoro.from_session(sess, str(_VOICES_PATH))
                        except Exception:
                            inst = None
                _KOKORO_INSTANCE = inst if inst is not None else Kokoro(str(model_path), str(_VOICES_PATH))
                _KOKORO_LOADED_PATH = model_path
    return _KOKORO_INSTANCE


def _resolve_voice_input(kokoro: Any, voice_id: str) -> Any:
    recipe = _VOICE_BLENDS.get(voice_id)
    if not recipe:
        return voice_id
    if np is None:
        raise RuntimeError("numpy is required for blended Kokoro voices.")
    cached = _BLEND_CACHE.get(voice_id)
    if cached is not None:
        return cached
    blended = None
    total_weight = 0.0
    for name, weight in recipe:
        vec = np.asarray(kokoro.get_voice_style(name), dtype=np.float32) * np.float32(weight)
        blended = vec if blended is None else (blended + vec)
        total_weight += weight
    if blended is None or total_weight <= 0:
        raise ValueError(f"Invalid voice blend recipe for {voice_id}.")
    if abs(total_weight - 1.0) > 1e-6:
        blended = blended / np.float32(total_weight)
    blended = np.asarray(blended, dtype=np.float32)
    _BLEND_CACHE[voice_id] = blended
    return blended


def clean_text_for_speech(text: str) -> str:
    """Strip markdown artifacts and chip blocks so neural TTS reads naturally."""
    txt = str(text or "")
    txt = _REPLY_CHIPS_RE.sub("", txt)
    txt = _CODE_BLOCK_RE.sub(" code snippet omitted. ", txt)
    txt = _MD_LINK_RE.sub(r"\1", txt)
    txt = _INLINE_CODE_RE.sub(r"\1", txt)
    txt = re.sub(r"\[\d+\]", "", txt)
    txt = re.sub(r"^\s*[-*•]\s+", "", txt, flags=re.MULTILINE)
    txt = _MD_CHARS_RE.sub(" ", txt)
    txt = _MULTI_SPACE_RE.sub(" ", txt).strip()
    if len(txt) > _MAX_TTS_CHARS:
        cutoff = txt.rfind(".", 0, _MAX_TTS_CHARS)
        txt = txt[: cutoff + 1] if cutoff > 400 else txt[:_MAX_TTS_CHARS]
    return txt


def synthesize_metis_speech_with_meta(
    text: str,
    *,
    voice: str = DEFAULT_TTS_VOICE,
    speed: float = 1.0,
    engine: str = "kokoro",
    orpheus_url: str = "",
    orpheus_voice: str = DEFAULT_ORPHEUS_VOICE,
) -> Tuple[bytes, str]:
    """Synthesize WAV audio bytes via remote Orpheus 5090 and/or local Kokoro CPU.

    Returns ``(wav_bytes, engine_used)`` where ``engine_used`` is ``"orpheus"`` or ``"kokoro"``.
    """
    cleaned = clean_text_for_speech(text)
    if not cleaned:
        raise ValueError("No speakable text provided.")

    clamped_speed = max(0.75, min(1.35, float(speed or 1.0)))
    req_engine = (engine or "kokoro").strip().lower()
    if req_engine not in VALID_TTS_ENGINES:
        req_engine = "auto"

    normalized_orpheus = _normalize_orpheus_url(orpheus_url)

    if req_engine == "orpheus":
        if not normalized_orpheus:
            raise RuntimeError("Orpheus 5090 URL is not configured.")
        wav = _synthesize_orpheus_wav(
            cleaned,
            base_url=normalized_orpheus,
            voice=orpheus_voice,
            speed=clamped_speed,
        )
        _clear_cooldown(normalized_orpheus)
        return wav, "orpheus"

    if req_engine == "auto" and normalized_orpheus and not _is_in_cooldown(normalized_orpheus):
        try:
            wav = _synthesize_orpheus_wav(
                cleaned,
                base_url=normalized_orpheus,
                voice=orpheus_voice,
                speed=clamped_speed,
            )
            _clear_cooldown(normalized_orpheus)
            return wav, "orpheus"
        except Exception:
            _set_cooldown(normalized_orpheus)

    # Local fp32 Kokoro fallback / direct synthesis
    voice_id = (voice or DEFAULT_TTS_VOICE).strip()
    if voice_id not in _VOICE_MAP:
        voice_id = DEFAULT_TTS_VOICE
    lang = _VOICE_MAP[voice_id]["lang"]

    kokoro = _get_kokoro()
    with _LOCK:
        voice_input = _resolve_voice_input(kokoro, voice_id)
        samples, sample_rate = kokoro.create(
            cleaned,
            voice=voice_input,
            speed=clamped_speed,
            lang=lang,
        )

    buf = io.BytesIO()
    sf.write(buf, samples, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue(), "kokoro"


def synthesize_metis_speech(
    text: str,
    *,
    voice: str = DEFAULT_TTS_VOICE,
    speed: float = 1.0,
) -> bytes:
    """Synthesize clean 24kHz WAV audio bytes on CPU using Kokoro v1.0 (fp32 preferred)."""
    wav, _ = synthesize_metis_speech_with_meta(text, voice=voice, speed=speed, engine="kokoro")
    return wav
