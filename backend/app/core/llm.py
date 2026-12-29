import base64
from contextlib import contextmanager
import contextvars
import inspect
import json
import logging
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

from .database import get_connection, get_core_settings
from .url_safety import validate_local_llm_url

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_LIVE_MODEL = "gemini-4-live"
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
CARBON_GEMINI_MODEL = "gemini-4-carbon"
DECISION_GEMINI_MODEL = "gemini-decision-1"
EMBEDDING_GEMINI_MODEL = "gemini-embedding-2"
DEEP_RESEARCH_AGENT = "deep-research-preview-04-2026"
DEEP_RESEARCH_MAX_AGENT = "deep-research-max-preview-04-2026"
INTERACTIONS_API_REVISION = "2026-05-20"

LOCAL_LLM_SENTINEL = "__local_llm__"
DEFAULT_LOCAL_LLM_URL = "http://127.0.0.1:8081"
VALID_LOCAL_LLM_ROUTING = {"cloud", "hybrid", "local_only"}
VALID_LOCAL_APP_ROUTES = {"inherit", "local", "local_only", "cloud"}
LOCAL_VISION_MODALITIES = {"image", "vision"}
LOCAL_AUDIO_MODALITIES = {"audio"}

_ACTIVE_LLM_APP_ID: contextvars.ContextVar[str] = contextvars.ContextVar("active_llm_app_id", default="")
_LAST_LLM_MODEL_USED: contextvars.ContextVar[str] = contextvars.ContextVar("last_llm_model_used", default="")
_LOCAL_MODELS_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_LOCAL_MODELS_CACHE_TTL = 30.0
_LOCAL_PROPS_CTX_CACHE: Dict[str, Tuple[float, Optional[int]]] = {}
_LOCAL_PROPS_CTX_CACHE_TTL = 60.0
_LOCAL_SERVER_KIND_CACHE: Dict[str, str] = {}

_LOCAL_CONTENTION_LOCK = threading.Lock()
_INTERACTIVE_LOCAL_INFLIGHT = 0
_LAST_INTERACTIVE_LOCAL_MONO = 0.0
_BACKGROUND_LOCAL_SCOPE: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "background_local_scope", default=False
)


@contextmanager
def background_local_llm_scope():
    """Mark execution as a background scheduled job so it won't trigger interactive contention."""
    token = _BACKGROUND_LOCAL_SCOPE.set(True)
    try:
        yield
    finally:
        _BACKGROUND_LOCAL_SCOPE.reset(token)


@contextmanager
def _track_local_llm_call():
    """Track interactive calls against llama-server so background jobs can defer cleanly."""
    global _INTERACTIVE_LOCAL_INFLIGHT, _LAST_INTERACTIVE_LOCAL_MONO
    if _BACKGROUND_LOCAL_SCOPE.get():
        yield
        return
    with _LOCAL_CONTENTION_LOCK:
        _INTERACTIVE_LOCAL_INFLIGHT += 1
    try:
        yield
    finally:
        with _LOCAL_CONTENTION_LOCK:
            _INTERACTIVE_LOCAL_INFLIGHT = max(0, _INTERACTIVE_LOCAL_INFLIGHT - 1)
            _LAST_INTERACTIVE_LOCAL_MONO = time.monotonic()


def is_interactive_local_llm_busy(cooldown_sec: float = 3.0) -> bool:
    """Return True if an interactive local LLM request is active or finished within cooldown_sec."""
    with _LOCAL_CONTENTION_LOCK:
        if _INTERACTIVE_LOCAL_INFLIGHT > 0:
            return True
        if _LAST_INTERACTIVE_LOCAL_MONO > 0.0 and (time.monotonic() - _LAST_INTERACTIVE_LOCAL_MONO) < cooldown_sec:
            return True
        return False


def reset_local_llm_contention_state() -> None:
    """Reset interactive local LLM contention counters (for tests)."""
    global _INTERACTIVE_LOCAL_INFLIGHT, _LAST_INTERACTIVE_LOCAL_MONO
    with _LOCAL_CONTENTION_LOCK:
        _INTERACTIVE_LOCAL_INFLIGHT = 0
        _LAST_INTERACTIVE_LOCAL_MONO = 0.0

AVAILABLE_GEMINI_MODELS: List[Dict[str, str]] = [
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite",
        "tier": "Free / Budget",
        "description": "Fastest & cheapest ($0.30/$2.50 per 1M tokens) — great default for batch jobs & quick chats",
    },
    {
        "id": "gemini-3.8-flash",
        "label": "Gemini 3.8 Flash",
        "tier": "Balanced",
        "description": "Fast general-purpose Flash with strong tool calling",
    },
    {
        "id": "gemini-helium",
        "label": "Gemini Helium",
        "tier": "Free / Fast G4",
        "description": "Latest fast Gemini 4 (Dec 2026) — 1M context, 40%+ fewer output tokens, 5 thinking levels ($1.50/$7.50 per 1M)",
    },
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen",
        "tier": "Free / Fast G4",
        "description": "Fast everyday Gemini 4 upgrade ($1.50/$7.50 per 1M tokens)",
    },
    {
        "id": "gemini-4-neon",
        "label": "Gemini 4 Neon",
        "tier": "Paid / Frontier",
        "description": "Frontier-level Gemini 4 intelligence ($3.00/$15.00 per 1M tokens)",
    },
    {
        "id": "gemini-4-carbon",
        "label": "Gemini 4 Carbon",
        "tier": "Paid / Deep Science",
        "description": "Deep reasoning for agentic science, chemistry & complex analysis ($4.00/$20.00 per 1M tokens)",
    },
]

DEPRECATED_GEMINI_MODEL_ALIASES: Dict[str, str] = {
    "gemini-4-argon": "gemini-4-carbon",
}

AVAILABLE_GEMINI_LIVE_MODELS: List[Dict[str, str]] = [
    {
        "id": "gemini-4-live",
        "label": "Gemini 4 Live",
        "tier": "Default Voice",
        "description": "Latest real-time voice + async non-blocking tools (~0.3s TTFA)",
    },
    {
        "id": "gemini-3.8-live",
        "label": "Gemini 3.8 Live",
        "tier": "Low-Latency Voice",
        "description": "Fast bidirectional voice dialogue with async tools",
    },
    {
        "id": "gemini-3.8-live-extended-thinking",
        "label": "Gemini 3.8 Live Extended Thinking",
        "tier": "Deep Reasoning Voice",
        "description": "Background extended thinking with spoken fillers while running tools",
    },
]

VALID_GEMINI_MODEL_IDS = {m["id"] for m in AVAILABLE_GEMINI_MODELS}
VALID_GEMINI_LIVE_MODEL_IDS = {m["id"] for m in AVAILABLE_GEMINI_LIVE_MODELS}
REASONING_GEMINI_MODELS = {"gemini-4-carbon", "gemini-4-neon"}


def set_active_llm_app(app_id: str) -> contextvars.Token:
    return _ACTIVE_LLM_APP_ID.set((app_id or "").strip().lower())


def reset_active_llm_app(token: contextvars.Token) -> None:
    _ACTIVE_LLM_APP_ID.reset(token)


def get_last_llm_model_used() -> str:
    return _LAST_LLM_MODEL_USED.get()


def get_active_llm_app() -> str:
    ctx_val = _ACTIVE_LLM_APP_ID.get().strip().lower()
    if ctx_val:
        return ctx_val
    frame = inspect.currentframe()
    try:
        cur = frame.f_back if frame else None
        while cur is not None:
            mod_name = str(cur.f_globals.get("__name__") or "")
            m = re.match(r"^(?:backend\.)?app\.apps\.([a-z0-9_]+)\.", mod_name)
            if m:
                return m.group(1)
            cur = cur.f_back
    finally:
        del frame
    return ""


def _parse_vram_gb(mem_obj: Any) -> Optional[float]:
    if not isinstance(mem_obj, dict):
        return None
    bucket = mem_obj.get("effective") or mem_obj.get("min") or mem_obj.get("max")
    if not isinstance(bucket, dict):
        return None
    devices = bucket.get("devices")
    if not isinstance(devices, list):
        return None
    total_bytes = 0
    for dev in devices:
        if not isinstance(dev, dict):
            continue
        if str(dev.get("kind") or "").lower() != "device":
            continue
        total_bytes += (
            int(dev.get("model") or 0)
            + int(dev.get("context") or 0)
            + int(dev.get("compute") or 0)
        )
    if total_bytes <= 0:
        return None
    return round(total_bytes / 1e9, 2)




def _resolve_llm_route(
    conn: Optional[sqlite3.Connection] = None,
    app_id: Optional[str] = None,
) -> Dict[str, Any]:
    eff_app = (app_id or get_active_llm_app() or "").strip().lower()
    own_conn = False
    cfg: Dict[str, Any] = {}
    try:
        if conn is None:
            conn = get_connection()
            own_conn = True
        cfg = get_core_settings(conn)
    except Exception:
        cfg = {}
    finally:
        if own_conn and conn is not None:
            conn.close()

    if not cfg.get("local_llm_enabled"):
        return {"mode": "cloud", "url": "", "model": "", "app_id": eff_app}

    raw_url = str(cfg.get("local_llm_url") or "").strip()
    if not raw_url:
        return {"mode": "cloud", "url": "", "model": "", "app_id": eff_app}

    global_mode = str(cfg.get("local_llm_routing") or "hybrid").strip().lower()
    if global_mode not in VALID_LOCAL_LLM_ROUTING:
        global_mode = "hybrid"

    app_routes = cfg.get("local_llm_app_routes") if isinstance(cfg.get("local_llm_app_routes"), dict) else {}
    override = str(app_routes.get(eff_app) or "inherit").strip().lower() if eff_app else "inherit"
    if override == "cloud":
        mode = "cloud"
    elif override == "local":
        mode = "hybrid"
    elif override == "local_only":
        mode = "local_only"
    else:
        mode = global_mode

    return {
        "mode": mode,
        "url": raw_url.rstrip("/"),
        "model": str(cfg.get("local_llm_model") or "").strip(),
        "app_id": eff_app,
    }


def get_active_gemini_model() -> str:
    try:
        conn = get_connection()
        try:
            cfg = get_core_settings(conn)
            val = str(cfg.get("gemini_model") or "").strip()
            val = DEPRECATED_GEMINI_MODEL_ALIASES.get(val, val)
            if val in VALID_GEMINI_MODEL_IDS:
                return val
        finally:
            conn.close()
    except Exception:
        pass
    return DEFAULT_GEMINI_MODEL


def get_active_gemini_live_model() -> str:
    try:
        conn = get_connection()
        try:
            cfg = get_core_settings(conn)
            val = str(cfg.get("gemini_live_model") or "").strip()
            if val in VALID_GEMINI_LIVE_MODEL_IDS:
                return val
        finally:
            conn.close()
    except Exception:
        pass
    return DEFAULT_GEMINI_LIVE_MODEL


def require_gemini_key(conn: sqlite3.Connection, app_id: Optional[str] = None) -> str:
    core_cfg = get_core_settings(conn)
    key = str(core_cfg.get("gemini_api_key") or "").strip()
    if key:
        return key

    # Backward compatibility check for legacy settings table
    try:
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            row = aconn.execute("SELECT value FROM settings WHERE key = 'gemini_api_key'").fetchone()
            if row is not None:
                legacy_val = str(json.loads(row["value"]) or "").strip()
                if legacy_val:
                    return legacy_val
    except Exception:
        pass

    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key

    route = _resolve_llm_route(conn, app_id=app_id)
    if route["mode"] in ("hybrid", "local_only"):
        return LOCAL_LLM_SENTINEL

    raise ValueError("Gemini API key not configured. Add it in System Settings -> AI Credentials (Gemini API).")


_require_gemini_key = require_gemini_key


def _parse_gemini_json_text(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()

    parsed: Any = None
    last_exc: Optional[Exception] = None
    candidates: List[str] = [
        text,
        re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", text),
    ]
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and start < end:
        sub = text[start : end + 1]
        candidates.append(sub)
        candidates.append(re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", sub))

    for cand in candidates:
        try:
            parsed = json.loads(cand)
            last_exc = None
            break
        except (ValueError, json.JSONDecodeError) as exc:
            last_exc = exc

    if last_exc is not None:
        raise ValueError(f"Gemini API returned invalid JSON: {last_exc}") from last_exc

    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, list):
        return {"proposals": parsed, "items": parsed}
    raise ValueError("Gemini API returned unexpected JSON structure.")


def _post_gemini_raw(
    api_key: str,
    payload_body: Dict[str, Any],
    timeout: int = 45,
    model: Optional[str] = None,
    prefer_ai_studio: bool = False,
) -> Dict[str, Any]:
    if not (api_key or "").strip() or api_key == LOCAL_LLM_SENTINEL:
        raise ValueError("Gemini API key not configured. Add it in System Settings -> AI Credentials (Gemini API).")

    active_model = (model or get_active_gemini_model()).strip() or DEFAULT_GEMINI_MODEL
    effective_timeout = (
        max(int(timeout), 150)
        if (active_model in REASONING_GEMINI_MODELS or prefer_ai_studio)
        else int(timeout)
    )
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    ai_studio_url = f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:generateContent"
    vertex_url = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{active_model}:generateContent"
    if prefer_ai_studio:
        endpoints = [ai_studio_url]
    else:
        endpoints = [vertex_url, ai_studio_url] if api_key.startswith("AQ.") else [ai_studio_url]

    resp = None
    try:
        for idx, endpoint in enumerate(endpoints):
            for attempt in range(2):
                resp = requests.post(
                    endpoint,
                    headers=headers,
                    json=payload_body,
                    timeout=(20, effective_timeout),
                )
                if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(1.5)
                    continue
                break
            if resp.status_code == 200:
                break
            if resp.status_code not in (400, 401, 403) or idx == len(endpoints) - 1:
                break
    except requests.exceptions.Timeout as exc:
        raise ValueError(
            f"Gemini API network error: timed out after {effective_timeout}s (model={active_model})."
        ) from exc
    except requests.RequestException as exc:
        raise ValueError(f"Gemini API network error: {exc}") from exc

    assert resp is not None
    if resp.status_code != 200:
        err_msg = ""
        try:
            err_json = resp.json()
            if isinstance(err_json, dict):
                err_msg = str((err_json.get("error") or {}).get("message") or "")
        except Exception:
            pass
        detail = err_msg or resp.text[:300]
        raise ValueError(f"Gemini API error ({resp.status_code}): {detail}")

    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Gemini API returned invalid JSON: {exc}") from exc
    if not isinstance(body, dict):
        raise ValueError("Gemini API returned unexpected response format.")
    candidates = body.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini API returned no response candidates.")
    _LAST_LLM_MODEL_USED.set(active_model)
    return body


class _LocalMultimodalUnsupportedError(ValueError):
    pass




def _post_gemini_json(
    api_key: str,
    parts_payload: List[Dict[str, Any]],
    temperature: float = 0.2,
    timeout: int = 45,
    model: Optional[str] = None,
    thinking_level: Optional[str] = None,
    url_context: bool = False,
) -> Dict[str, Any]:
    explicit_gemini_only = bool(url_context) or bool(thinking_level) or (
        bool(model) and str(model).strip() in VALID_GEMINI_MODEL_IDS
    )
    if not explicit_gemini_only:
        route = _resolve_llm_route()
        if route["mode"] in ("hybrid", "local_only"):
            try:
                return _call_local_llm_json(
                    route["url"],
                    route["model"],
                    parts_payload,
                    temperature=temperature,
                    timeout=timeout,
                )
            except Exception as exc:
                if (
                    route["mode"] == "local_only"
                    or not (api_key or "").strip()
                    or api_key == LOCAL_LLM_SENTINEL
                ):
                    raise ValueError(f"Local LLM error: {exc}") from exc
                logger.warning("Local LLM failed for app=%s (%s); falling back to Gemini.", route["app_id"], exc)
    gen_cfg: Dict[str, Any] = {
        "temperature": temperature,
    }
    if not url_context:
        gen_cfg["responseMimeType"] = "application/json"

    prefer_ai_studio = False
    if thinking_level:
        lvl = str(thinking_level).strip().upper()
        if lvl in ("LOW", "MEDIUM", "HIGH"):
            gen_cfg["thinkingConfig"] = {"thinkingLevel": lvl}
            prefer_ai_studio = True

    payload_body: Dict[str, Any] = {
        "contents": [{"parts": parts_payload}],
        "generationConfig": gen_cfg,
    }
    if url_context:
        payload_body["tools"] = [{"url_context": {}}]
        prefer_ai_studio = True

    body = _post_gemini_raw(
        api_key,
        payload_body,
        timeout=timeout,
        model=model,
        prefer_ai_studio=prefer_ai_studio,
    )
    candidates = body.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or []
    raw_text = "".join(
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought")
    ).strip()
    return _parse_gemini_json_text(raw_text)




def resolve_gemini_api_key(conn: sqlite3.Connection) -> str:
    """Resolve the configured Gemini API key from core_settings, legacy settings, or environment."""
    core_cfg = get_core_settings(conn)
    api_key = str(core_cfg.get("gemini_api_key") or "").strip()
    if not api_key:
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                row = aconn.execute("SELECT value FROM settings WHERE key = 'gemini_api_key'").fetchone()
                if row is not None:
                    api_key = str(json.loads(row["value"]) or "").strip()
        except Exception:
            pass
    if not api_key:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "Gemini API key not configured. Add it in System Settings -> AI Credentials (Gemini API)."
        )
    return api_key


def call_gemini_cloud_only_json(
    conn: sqlite3.Connection,
    prompt: str,
    *,
    temperature: float = 0.2,
    timeout: int = 45,
) -> Tuple[Dict[str, Any], str]:
    """Force a JSON prompt directly to Gemini Cloud, bypassing local routing."""
    api_key = resolve_gemini_api_key(conn)

    active_model = get_active_gemini_model()
    payload_body: Dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
        },
    }
    body = _post_gemini_raw(api_key, payload_body, timeout=timeout, model=active_model)
    candidates = body.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or []
    raw_text = "".join(
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought")
    ).strip()
    return _parse_gemini_json_text(raw_text), active_model


def _resolve_gemini_thinking_level(active_model: str, thinking_level: Optional[str]) -> Optional[str]:
    if not thinking_level:
        return None
    lvl = str(thinking_level).strip().upper()
    if lvl not in ("MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"):
        return None
    if lvl == "MINIMAL" and active_model in REASONING_GEMINI_MODELS:
        return "LOW"
    return lvl




def call_gemini_tool_turn(
    api_key: str,
    contents: List[Dict[str, Any]],
    function_declarations: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.25,
    timeout: int = 60,
    thinking_level: Optional[str] = None,
) -> Dict[str, Any]:
    route = _resolve_llm_route()
    if route["mode"] in ("hybrid", "local_only"):
        try:
            return _call_local_llm_tool_turn(
                route["url"],
                route["model"],
                contents=contents,
                function_declarations=function_declarations,
                system_instruction=system_instruction,
                temperature=temperature,
                timeout=timeout,
                thinking_level=thinking_level,
            )
        except Exception as exc:
            if (
                route["mode"] == "local_only"
                or not (api_key or "").strip()
                or api_key == LOCAL_LLM_SENTINEL
            ):
                raise ValueError(f"Local LLM error: {exc}") from exc
            logger.warning(
                "Local LLM tool turn failed for app=%s (%s); falling back to Gemini.",
                route["app_id"],
                exc,
            )

    active_model = get_active_gemini_model()
    gen_cfg: Dict[str, Any] = {"temperature": temperature}
    eff_think = _resolve_gemini_thinking_level(active_model, thinking_level)
    if eff_think:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": eff_think}

    payload_body: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": gen_cfg,
    }
    if function_declarations:
        payload_body["tools"] = [{"functionDeclarations": function_declarations}]
    if system_instruction.strip():
        payload_body["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}

    try:
        body = _post_gemini_raw(api_key, payload_body, timeout=timeout, model=active_model)
    except ValueError as exc:
        if "thinkingConfig" in gen_cfg and "(400)" in str(exc) and "thinking" in str(exc).lower():
            gen_cfg.pop("thinkingConfig", None)
            body = _post_gemini_raw(api_key, payload_body, timeout=timeout, model=active_model)
        else:
            raise

    cand = (body.get("candidates") or [{}])[0]
    content = cand.get("content") or {"role": "model", "parts": []}
    parts = content.get("parts") or []
    if not isinstance(parts, list):
        parts = []

    function_calls: List[Dict[str, Any]] = []
    text_chunks: List[str] = []
    for p in parts:
        if not isinstance(p, dict):
            continue
        if isinstance(p.get("functionCall"), dict):
            fc = p["functionCall"]
            function_calls.append(
                {
                    "name": str(fc.get("name") or ""),
                    "args": fc.get("args") if isinstance(fc.get("args"), dict) else {},
                }
            )
        elif p.get("text") and not p.get("thought"):
            text_chunks.append(str(p["text"]))

    return {
        "content": {"role": str(content.get("role") or "model"), "parts": parts},
        "function_calls": function_calls,
        "text": "".join(text_chunks).strip(),
        "model": get_last_llm_model_used() or active_model,
    }


def stream_gemini_text_turn(
    api_key: str,
    contents: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.3,
    timeout: int = 65,
    thinking_level: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    route = _resolve_llm_route()
    if route["mode"] in ("hybrid", "local_only"):
        emitted_any = False
        try:
            for ev in _stream_local_llm_text_turn(
                route["url"],
                route["model"],
                contents=contents,
                system_instruction=system_instruction,
                temperature=temperature,
                timeout=timeout,
                thinking_level=thinking_level,
            ):
                if ev.get("type") == "delta":
                    emitted_any = True
                yield ev
            return
        except Exception as exc:
            if (
                emitted_any
                or route["mode"] == "local_only"
                or not (api_key or "").strip()
                or api_key == LOCAL_LLM_SENTINEL
            ):
                raise ValueError(f"Local LLM error: {exc}") from exc
            logger.warning(
                "Local LLM streaming failed for app=%s (%s); falling back to Gemini.",
                route["app_id"],
                exc,
            )

    if not (api_key or "").strip() or api_key == LOCAL_LLM_SENTINEL:
        raise ValueError("Gemini API key not configured. Add it in System Settings -> AI Credentials (Gemini API).")

    active_model = get_active_gemini_model()
    effective_timeout = max(int(timeout), 150) if active_model in REASONING_GEMINI_MODELS else int(timeout)
    gen_cfg: Dict[str, Any] = {"temperature": temperature}
    eff_think = _resolve_gemini_thinking_level(active_model, thinking_level)
    if eff_think:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": eff_think}

    payload_body: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": gen_cfg,
    }
    if system_instruction.strip():
        payload_body["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    ai_studio_url = f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:streamGenerateContent?alt=sse"
    vertex_url = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{active_model}:streamGenerateContent?alt=sse"
    endpoints = [vertex_url, ai_studio_url] if api_key.startswith("AQ.") else [ai_studio_url]

    def _open_stream(body_payload: Dict[str, Any]) -> requests.Response:
        last_resp: Optional[requests.Response] = None
        for idx, endpoint in enumerate(endpoints):
            for attempt in range(2):
                r = requests.post(
                    endpoint,
                    headers=headers,
                    json=body_payload,
                    timeout=(20, effective_timeout),
                    stream=True,
                )
                last_resp = r
                if r.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(1.5)
                    continue
                break
            if last_resp.status_code == 200:
                return last_resp
            if last_resp.status_code not in (400, 401, 403) or idx == len(endpoints) - 1:
                return last_resp
        assert last_resp is not None
        return last_resp

    try:
        resp = _open_stream(payload_body)
        if resp.status_code == 400 and "thinkingConfig" in gen_cfg and "thinking" in resp.text.lower():
            gen_cfg.pop("thinkingConfig", None)
            resp = _open_stream(payload_body)
    except requests.exceptions.Timeout as exc:
        raise ValueError(
            f"Gemini API network error: timed out after {effective_timeout}s (model={active_model})."
        ) from exc
    except requests.RequestException as exc:
        raise ValueError(f"Gemini API network error: {exc}") from exc

    if resp.status_code != 200:
        err_msg = ""
        try:
            err_json = resp.json()
            if isinstance(err_json, dict):
                err_msg = str((err_json.get("error") or {}).get("message") or "")
        except Exception:
            pass
        detail = err_msg or resp.text[:300]
        raise ValueError(f"Gemini API error ({resp.status_code}): {detail}")

    full_parts: List[str] = []
    resp.encoding = "utf-8"
    for raw_line in resp.iter_lines(decode_unicode=False):
        if not raw_line:
            continue
        line = (
            raw_line.decode("utf-8", errors="replace")
            if isinstance(raw_line, (bytes, bytearray))
            else str(raw_line)
        ).strip()
        if not line.startswith("data:"):
            continue
        payload_str = line[5:].strip()
        if not payload_str or payload_str == "[DONE]":
            continue
        try:
            chunk_obj = json.loads(payload_str)
        except Exception:
            continue
        cand = ((chunk_obj.get("candidates") or [{}])[0]) if isinstance(chunk_obj, dict) else {}
        parts = ((cand.get("content") or {}).get("parts") or []) if isinstance(cand, dict) else []
        for p in parts:
            if not isinstance(p, dict):
                continue
            if p.get("thought"):
                continue
            txt = p.get("text")
            if txt:
                txt_str = str(txt)
                full_parts.append(txt_str)
                yield {"type": "delta", "text": txt_str}

    _LAST_LLM_MODEL_USED.set(active_model)
    yield {
        "type": "done",
        "text": "".join(full_parts).strip(),
        "model": active_model,
    }


def stream_gemini_tool_turn(
    api_key: str,
    contents: List[Dict[str, Any]],
    function_declarations: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.25,
    timeout: int = 60,
    thinking_level: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """Stream a tool-capable LLM turn yielding live 'delta' text chunks and a final 'turn' event."""
    route = _resolve_llm_route()
    if route["mode"] in ("hybrid", "local_only"):
        emitted_any = False
        try:
            for ev in _stream_local_llm_tool_turn(
                route["url"],
                route["model"],
                contents=contents,
                function_declarations=function_declarations,
                system_instruction=system_instruction,
                temperature=temperature,
                timeout=timeout,
                thinking_level=thinking_level,
            ):
                if ev.get("type") == "delta":
                    emitted_any = True
                yield ev
            return
        except Exception as exc:
            if (
                emitted_any
                or route["mode"] == "local_only"
                or not (api_key or "").strip()
                or api_key == LOCAL_LLM_SENTINEL
            ):
                raise ValueError(f"Local LLM error: {exc}") from exc
            logger.warning(
                "Local LLM streaming tool turn failed for app=%s (%s); falling back to Gemini.",
                route["app_id"],
                exc,
            )

    active_model = get_active_gemini_model()
    effective_timeout = max(int(timeout), 150) if active_model in REASONING_GEMINI_MODELS else int(timeout)
    gen_cfg: Dict[str, Any] = {"temperature": temperature}
    eff_think = _resolve_gemini_thinking_level(active_model, thinking_level)
    if eff_think:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": eff_think}

    payload_body: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": gen_cfg,
    }
    if function_declarations:
        payload_body["tools"] = [{"functionDeclarations": function_declarations}]
    if system_instruction.strip():
        payload_body["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    ai_studio_url = f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:streamGenerateContent?alt=sse"
    vertex_url = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{active_model}:streamGenerateContent?alt=sse"
    endpoints = [vertex_url, ai_studio_url] if api_key.startswith("AQ.") else [ai_studio_url]

    def _open_stream(body_payload: Dict[str, Any]) -> requests.Response:
        last_resp: Optional[requests.Response] = None
        for idx, endpoint in enumerate(endpoints):
            for attempt in range(2):
                r = requests.post(
                    endpoint,
                    headers=headers,
                    json=body_payload,
                    timeout=(20, effective_timeout),
                    stream=True,
                )
                last_resp = r
                if r.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(1.5)
                    continue
                break
            if last_resp.status_code == 200:
                return last_resp
            if last_resp.status_code not in (400, 401, 403) or idx == len(endpoints) - 1:
                return last_resp
        assert last_resp is not None
        return last_resp

    try:
        resp = _open_stream(payload_body)
        if resp.status_code == 400 and "thinkingConfig" in gen_cfg and "thinking" in resp.text.lower():
            gen_cfg.pop("thinkingConfig", None)
            resp = _open_stream(payload_body)
    except requests.exceptions.Timeout as exc:
        raise ValueError(
            f"Gemini API network error: timed out after {effective_timeout}s (model={active_model})."
        ) from exc
    except requests.RequestException as exc:
        raise ValueError(f"Gemini API network error: {exc}") from exc

    if resp.status_code != 200:
        err_msg = ""
        try:
            err_json = resp.json()
            if isinstance(err_json, dict):
                err_msg = str((err_json.get("error") or {}).get("message") or "")
        except Exception:
            pass
        detail = err_msg or resp.text[:300]
        raise ValueError(f"Gemini API error ({resp.status_code}): {detail}")

    all_parts: List[Dict[str, Any]] = []
    function_calls: List[Dict[str, Any]] = []
    text_chunks: List[str] = []
    resp.encoding = "utf-8"
    for raw_line in resp.iter_lines(decode_unicode=False):
        if not raw_line:
            continue
        line = (
            raw_line.decode("utf-8", errors="replace")
            if isinstance(raw_line, (bytes, bytearray))
            else str(raw_line)
        ).strip()
        if not line.startswith("data:"):
            continue
        payload_str = line[5:].strip()
        if not payload_str or payload_str == "[DONE]":
            continue
        try:
            chunk_obj = json.loads(payload_str)
        except Exception:
            continue
        cand = ((chunk_obj.get("candidates") or [{}])[0]) if isinstance(chunk_obj, dict) else {}
        parts = ((cand.get("content") or {}).get("parts") or []) if isinstance(cand, dict) else []
        for p in parts:
            if not isinstance(p, dict):
                continue
            all_parts.append(p)
            if isinstance(p.get("functionCall"), dict):
                fc = p["functionCall"]
                function_calls.append(
                    {
                        "name": str(fc.get("name") or ""),
                        "args": fc.get("args") if isinstance(fc.get("args"), dict) else {},
                    }
                )
            elif p.get("text") and not p.get("thought"):
                txt = str(p["text"])
                text_chunks.append(txt)
                if not function_calls:
                    yield {"type": "delta", "text": txt}

    _LAST_LLM_MODEL_USED.set(active_model)
    yield {
        "type": "turn",
        "content": {"role": "model", "parts": all_parts},
        "function_calls": function_calls,
        "text": "".join(text_chunks).strip(),
        "model": get_last_llm_model_used() or active_model,
    }


def call_gemini_json(
    api_key: str,
    prompt: str,
    temperature: float = 0.2,
    timeout: int = 45,
    model: Optional[str] = None,
    thinking_level: Optional[str] = None,
    url_context: bool = False,
) -> Dict[str, Any]:
    return _post_gemini_json(
        api_key,
        [{"text": prompt}],
        temperature=temperature,
        timeout=timeout,
        model=model,
        thinking_level=thinking_level,
        url_context=url_context,
    )


def call_gemini_multimodal_json(
    api_key: str,
    prompt: str,
    mime_type: str,
    file_bytes: bytes,
    temperature: float = 0.1,
    timeout: int = 60,
    model: Optional[str] = None,
    thinking_level: Optional[str] = None,
) -> Dict[str, Any]:
    b64 = base64.b64encode(file_bytes).decode("ascii")
    return _post_gemini_json(
        api_key,
        [
            {"text": prompt},
            {"inlineData": {"mimeType": mime_type, "data": b64}},
        ],
        temperature=temperature,
        timeout=timeout,
        model=model,
        thinking_level=thinking_level,
    )


def call_gemini_grounded_json(
    api_key: str,
    prompt: str,
    temperature: float = 0.15,
    timeout: int = 45,
) -> Dict[str, Any]:
    payload_body: Dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {
            "temperature": temperature,
        },
    }
    body = _post_gemini_raw(api_key, payload_body, timeout=timeout)
    cand = (body.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    raw_text = "".join(
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought")
    ).strip()
    parsed = _parse_gemini_json_text(raw_text)

    grounding_urls: List[Dict[str, str]] = []
    chunks = (cand.get("groundingMetadata") or {}).get("groundingChunks") or []
    for ch in chunks:
        if not isinstance(ch, dict):
            continue
        web = ch.get("web")
        if isinstance(web, dict) and web.get("uri"):
            grounding_urls.append(
                {
                    "uri": str(web["uri"]),
                    "title": str(web.get("title") or ""),
                }
            )
    parsed["_grounding_urls"] = grounding_urls
    return parsed


def _str_list(val: Any, limit: Optional[int] = None) -> List[str]:
    if not isinstance(val, list):
        return []
    out = [str(x).strip() for x in val if str(x).strip()]
    return out[:limit] if limit is not None else out


def _extract_http_error(resp: requests.Response, prefix: str = "Gemini API error") -> str:
    err_msg = ""
    try:
        err_json = resp.json()
        if isinstance(err_json, dict):
            err_msg = str((err_json.get("error") or {}).get("message") or "")
    except Exception:
        pass
    detail = err_msg or resp.text[:300]
    return f"{prefix} ({resp.status_code}): {detail}"


def call_gemini_decisions(
    api_key: str,
    input_content: Any,
    questions: Dict[str, Any],
    model: str = DECISION_GEMINI_MODEL,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Call Gemini Decisions API (v1beta/decisions) for calibrated noul/choice/score evaluation."""
    url = "https://generativelanguage.googleapis.com/v1beta/decisions"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    payload = {
        "model": model,
        "input": input_content,
        "questions": questions,
    }
    resp = None
    try:
        for attempt in range(2):
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(1.2)
                continue
            break
    except requests.RequestException as exc:
        raise ValueError(f"Gemini Decisions API network error: {exc}") from exc

    assert resp is not None
    if resp.status_code != 200:
        raise ValueError(_extract_http_error(resp, "Gemini Decisions API error"))
    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Gemini Decisions API returned invalid JSON: {exc}") from exc
    if not isinstance(body, dict) or not isinstance(body.get("answers"), dict):
        raise ValueError("Gemini Decisions API returned unexpected response format.")
    return body


def call_gemini_embed(
    api_key: str,
    parts: List[Dict[str, Any]],
    model: str = EMBEDDING_GEMINI_MODEL,
    output_dimensionality: int = 768,
    timeout: int = 30,
) -> List[float]:
    """Generate multimodal or text embeddings using gemini-embedding-2."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    payload = {
        "model": f"models/{model}",
        "content": {"parts": parts},
        "outputDimensionality": int(output_dimensionality),
    }
    resp = None
    try:
        for attempt in range(2):
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(1.0)
                continue
            break
    except requests.RequestException as exc:
        raise ValueError(f"Gemini Embedding API network error: {exc}") from exc

    assert resp is not None
    if resp.status_code != 200:
        raise ValueError(_extract_http_error(resp, "Gemini Embedding API error"))
    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Gemini Embedding API returned invalid JSON: {exc}") from exc
    values = (body.get("embedding") or {}).get("values") if isinstance(body, dict) else None
    if not isinstance(values, list) or not values:
        raise ValueError("Gemini Embedding API returned no embedding vector.")
    return [float(x) for x in values]


def start_deep_research(
    api_key: str,
    prompt: str,
    agent: str = DEEP_RESEARCH_AGENT,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Launch a background Deep Research interaction via Interactions API."""
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "Api-Revision": INTERACTIONS_API_REVISION,
    }
    payload = {
        "input": prompt,
        "agent": agent,
        "agent_config": {
            "type": "deep-research",
            "thinking_summaries": "auto",
            "visualization": "auto",
            "collaborative_planning": False,
        },
        "background": True,
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as exc:
        raise ValueError(f"Deep Research API network error: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(_extract_http_error(resp, "Deep Research API error"))
    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Deep Research API returned invalid JSON: {exc}") from exc
    if not isinstance(body, dict) or not body.get("id"):
        raise ValueError("Deep Research API did not return an interaction id.")
    return body


def get_deep_research_status(
    api_key: str,
    interaction_id: str,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Poll a background Deep Research interaction by interaction_id."""
    clean_id = (interaction_id or "").strip()
    if not clean_id:
        raise ValueError("interaction_id is required.")
    url = f"https://generativelanguage.googleapis.com/v1beta/interactions/{clean_id}"
    headers = {
        "x-goog-api-key": api_key,
        "Api-Revision": INTERACTIONS_API_REVISION,
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise ValueError(f"Deep Research polling network error: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(_extract_http_error(resp, "Deep Research polling error"))
    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Deep Research polling returned invalid JSON: {exc}") from exc
    if not isinstance(body, dict):
        raise ValueError("Deep Research polling returned unexpected response format.")
    return body


def extract_interaction_report(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize Deep Research interaction JSON into status, markdown, thoughts, and citations."""
    status = str(raw.get("status") or "in_progress").strip().lower()
    text_chunks: List[str] = []
    thinking_summaries: List[str] = []
    citations: List[Dict[str, str]] = []
    seen_urls: set[str] = set()

    if isinstance(raw.get("output_text"), str) and raw["output_text"].strip():
        text_chunks.append(raw["output_text"].strip())

    def _walk_content(items: Any, is_thought: bool = False) -> None:
        if not isinstance(items, list):
            return
        for c in items:
            if not isinstance(c, dict):
                continue
            ctype = str(c.get("type") or "").lower()
            txt = str(c.get("text") or c.get("summary") or "").strip()
            if ctype in ("thought", "thinking") or is_thought:
                if txt and txt not in thinking_summaries:
                    thinking_summaries.append(txt[:400])
            elif txt and not text_chunks:
                # collect model output text
                pass
            if txt and ctype == "text" and not is_thought:
                text_chunks.append(txt)
            # Extract URL annotations if provided
            for ann in c.get("annotations") or []:
                if isinstance(ann, dict):
                    uri = str(ann.get("url") or ann.get("uri") or "").strip()
                    if uri and uri not in seen_urls:
                        seen_urls.add(uri)
                        citations.append({"uri": uri, "title": str(ann.get("title") or uri)})

    # Walk outputs array (Interactions API) or steps array
    outputs = raw.get("outputs")
    if isinstance(outputs, list):
        _walk_content(outputs, is_thought=False)

    steps = raw.get("steps")
    if isinstance(steps, list):
        for st in steps:
            if not isinstance(st, dict):
                continue
            stype = str(st.get("type") or "").lower()
            if stype in ("thought", "thinking", "reasoning"):
                _walk_content(st.get("content") or [], is_thought=True)
            elif stype == "model_output":
                _walk_content(st.get("content") or [], is_thought=False)

    # Extract URLs from markdown links if none extracted from structured annotations
    report_md = "\n\n".join(dict.fromkeys(ch for ch in text_chunks if ch)).strip()
    if report_md and not citations:
        for m in re.finditer(r"\[([^\]]{2,140})\]\((https?://[^)\s]+)\)", report_md):
            title, uri = m.group(1).strip(), m.group(2).strip()
            if uri not in seen_urls:
                seen_urls.add(uri)
                citations.append({"uri": uri, "title": title})

    err_val = raw.get("error") or raw.get("errors")
    err_str = ""
    if isinstance(err_val, dict):
        err_str = str(err_val.get("message") or json.dumps(err_val))
    elif isinstance(err_val, list) and err_val:
        err_str = "; ".join(str(x) for x in err_val)
    elif err_val:
        err_str = str(err_val)

    return {
        "status": status,
        "report_markdown": report_md,
        "thinking_summaries": thinking_summaries[:12],
        "citations": citations[:30],
        "error": err_str,
    }


def call_gemini_tts_wav(
    conn: sqlite3.Connection,
    text: str,
    *,
    voice: str = "Charon",
    style: str = "measured, authoritative morning news anchor tone",
    model: str = DEFAULT_GEMINI_TTS_MODEL,
    timeout: int = 60,
) -> Tuple[bytes, str]:
    """Synthesize single-speaker WAV audio via Gemini Interactions TTS API."""
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("TTS transcript text cannot be empty.")
    if len(clean_text) > 3200:
        clean_text = clean_text[:3200].rsplit(" ", 1)[0].strip()

    api_key = resolve_gemini_api_key(conn)
    active_model = (model or DEFAULT_GEMINI_TTS_MODEL).strip() or DEFAULT_GEMINI_TTS_MODEL
    active_voice = (voice or "Charon").strip() or "Charon"

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "Api-Revision": INTERACTIONS_API_REVISION,
    }
    payload: Dict[str, Any] = {
        "model": active_model,
        "input": [
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": clean_text,
                        "annotations": [{"type": "speech_metadata", "style": style}],
                    }
                ],
            }
        ],
        "response_format": {"type": "audio"},
        "generation_config": {
            "speech_config": [{"voice": active_voice}],
        },
    }

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as exc:
        raise ValueError(f"Gemini TTS API network error: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(_extract_http_error(resp, "Gemini TTS API error"))

    try:
        raw = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Gemini TTS API returned invalid JSON: {exc}") from exc

    audio_b64 = ""
    outputs = raw.get("outputs") if isinstance(raw, dict) else None
    if isinstance(outputs, list):
        for item in outputs:
            if isinstance(item, dict) and item.get("type") == "audio" and item.get("data"):
                audio_b64 = str(item["data"])

    if not audio_b64 and isinstance(raw, dict):
        steps = raw.get("steps")
        if isinstance(steps, list):
            for st in steps:
                if not isinstance(st, dict) or st.get("type") != "model_output":
                    continue
                for c in st.get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "audio" and c.get("data"):
                        audio_b64 = str(c["data"])

    if not audio_b64:
        raise ValueError("Gemini TTS response did not include audio data.")

    try:
        wav_bytes = base64.b64decode(audio_b64)
    except Exception as exc:
        raise ValueError(f"Failed to decode Gemini TTS audio: {exc}") from exc

    if not wav_bytes:
        raise ValueError("Gemini TTS returned empty audio payload.")

    return wav_bytes, active_model


# Re-export local Ollama / LM Studio helpers for backwards compatibility
from .llm_local import (  # noqa: E402,F401
    _EMBEDDING_MODEL_RE,
    _ThinkTagStreamFilter,
    _call_local_llm_json,
    _call_local_llm_tool_turn,
    _contents_to_openai_messages,
    _extract_local_message_text,
    _fetch_local_props_n_ctx,
    _fetch_ollama_metadata,
    _gemini_schema_to_openai,
    _is_embedding_only_model,
    _local_reasoning_effort,
    _post_local_multimodal_json,
    _require_loaded_local_server,
    _resolve_local_model_and_modalities,
    _stream_local_llm_text_turn,
    _stream_local_llm_tool_turn,
    _strip_think_tags,
    call_local_audio_json,
    call_local_loaded_json,
    call_local_vision_json,
    fetch_local_llm_models,
    get_effective_input_char_budget,
    get_loaded_local_model,
    get_local_llm_context_length,
    probe_local_llm,
)
