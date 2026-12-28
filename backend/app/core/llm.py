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


def _fetch_ollama_metadata(clean_url: str, timeout: int = 3) -> Optional[Dict[str, Dict[str, Any]]]:
    """Fetch capabilities, active loaded state, VRAM, and n_ctx from Ollama /api/tags & /api/ps."""
    try:
        tags_resp = requests.get(f"{clean_url}/api/tags", timeout=timeout)
    except Exception:
        return None
    if tags_resp.status_code != 200:
        return None
    try:
        tags_body = tags_resp.json()
    except Exception:
        return None
    raw_models = tags_body.get("models") if isinstance(tags_body, dict) else None
    if not isinstance(raw_models, list):
        return None

    _LOCAL_SERVER_KIND_CACHE[clean_url] = "ollama"
    meta_by_name: Dict[str, Dict[str, Any]] = {}

    for m in raw_models:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or m.get("model") or "").strip()
        if not name:
            continue
        caps_raw = m.get("capabilities") if isinstance(m.get("capabilities"), list) else []
        caps = [str(c).strip().lower() for c in caps_raw if str(c).strip()]
        modalities: List[str] = ["text"]
        if "vision" in caps and "vision" not in modalities:
            modalities.append("vision")
        if "audio" in caps and "audio" not in modalities:
            modalities.append("audio")

        details = m.get("details") if isinstance(m.get("details"), dict) else {}
        ctx_len: Optional[int] = None
        if details.get("context_length") is not None:
            try:
                val = int(details["context_length"])
                if val > 0:
                    ctx_len = val
            except (TypeError, ValueError):
                pass

        entry = {
            "modalities": modalities,
            "capabilities": caps,
            "context_length": ctx_len,
            "status": "available",
            "vram_gb": None,
        }
        meta_by_name[name] = entry
        alt = str(m.get("model") or "").strip()
        if alt and alt != name:
            meta_by_name[alt] = entry

    try:
        ps_resp = requests.get(f"{clean_url}/api/ps", timeout=timeout)
        if ps_resp.status_code == 200:
            ps_body = ps_resp.json()
            ps_list = ps_body.get("models") if isinstance(ps_body, dict) else None
            if isinstance(ps_list, list):
                for pm in ps_list:
                    if not isinstance(pm, dict):
                        continue
                    pname = str(pm.get("name") or pm.get("model") or "").strip()
                    if not pname:
                        continue
                    target = meta_by_name.get(pname)
                    if target is None:
                        target = {
                            "modalities": ["text"],
                            "capabilities": [],
                            "context_length": None,
                            "status": "loaded",
                            "vram_gb": None,
                        }
                        meta_by_name[pname] = target
                    target["status"] = "loaded"
                    if pm.get("context_length") is not None:
                        try:
                            ps_ctx = int(pm["context_length"])
                            if ps_ctx > 0:
                                target["context_length"] = ps_ctx
                        except (TypeError, ValueError):
                            pass
                    vram_raw = pm.get("size_vram") or pm.get("size")
                    if vram_raw is not None:
                        try:
                            vbytes = int(vram_raw)
                            if vbytes > 0:
                                target["vram_gb"] = round(vbytes / 1e9, 2)
                        except (TypeError, ValueError):
                            pass
    except Exception:
        pass

    return meta_by_name


def fetch_local_llm_models(
    base_url: str,
    *,
    force_refresh: bool = False,
    timeout: int = 5,
) -> List[Dict[str, Any]]:
    clean_url = validate_local_llm_url(base_url)
    now = time.time()
    if not force_refresh:
        cached = _LOCAL_MODELS_CACHE.get(clean_url)
        if cached and (now - cached[0]) < _LOCAL_MODELS_CACHE_TTL:
            return [dict(m) for m in cached[1]]

    try:
        resp = requests.get(f"{clean_url}/v1/models", timeout=timeout)
    except requests.RequestException as exc:
        raise ValueError(f"Local LLM server unreachable at {clean_url}: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(f"Local LLM /v1/models returned HTTP {resp.status_code}: {resp.text[:200]}")

    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Local LLM /v1/models returned invalid JSON: {exc}") from exc

    raw_list = body.get("data") if isinstance(body, dict) else None
    if not isinstance(raw_list, list):
        raw_list = []

    needs_ollama_probe = bool(raw_list) and any(
        isinstance(item, dict) and not isinstance(item.get("architecture"), dict)
        for item in raw_list
    )
    ollama_meta = _fetch_ollama_metadata(clean_url, timeout=min(timeout, 3)) if needs_ollama_probe else None

    models: List[Dict[str, Any]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid:
            continue
        raw_status = item.get("status")
        if isinstance(raw_status, dict):
            status = str(raw_status.get("value") or "available").strip().lower()
        elif isinstance(raw_status, str) and raw_status.strip():
            status = raw_status.strip().lower()
        else:
            status = "available"
        arch = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
        mods_raw = arch.get("input_modalities") if isinstance(arch.get("input_modalities"), list) else ["text"]
        modalities = [str(m).strip().lower() for m in mods_raw if str(m).strip()] or ["text"]
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        ctx_raw = meta.get("n_ctx") or item.get("context_length")
        try:
            context_length = int(ctx_raw) if ctx_raw is not None else None
        except (TypeError, ValueError):
            context_length = None
        vram_gb = _parse_vram_gb(item.get("memory"))

        if ollama_meta:
            om = ollama_meta.get(mid) or ollama_meta.get(f"{mid}:latest")
            if om:
                if om.get("modalities"):
                    modalities = list(om["modalities"])
                if om.get("status"):
                    status = str(om["status"])
                if context_length is None and om.get("context_length") is not None:
                    context_length = om["context_length"]
                elif om.get("status") == "loaded" and om.get("context_length") is not None:
                    context_length = om["context_length"]
                if vram_gb is None and om.get("vram_gb") is not None:
                    vram_gb = om["vram_gb"]

        models.append(
            {
                "id": mid,
                "status": status,
                "modalities": modalities,
                "context_length": context_length,
                "vram_gb": vram_gb,
            }
        )

    _LOCAL_MODELS_CACHE[clean_url] = (now, [dict(m) for m in models])
    return models


_EMBEDDING_MODEL_RE = re.compile(
    r"(?:^|[:/_\-.])(?:embedding[a-z0-9-]*|embed[a-z0-9-]*|bge|all-minilm|snowflake-arctic-embed|text-embedding|e5|gte)(?:$|[:/_\-.])",
    re.IGNORECASE,
)


def _is_embedding_only_model(model: Dict[str, Any]) -> bool:
    """Return True when a local model appears to be embedding-only (no chat/completion support)."""
    caps_raw = model.get("capabilities")
    if isinstance(caps_raw, list) and caps_raw:
        caps = {str(c).strip().lower() for c in caps_raw if str(c).strip()}
        has_embed = bool(caps & {"embedding", "embeddings"})
        has_chat = bool(caps & {"completion", "chat", "tools", "vision"})
        if has_embed and not has_chat:
            return True
    mid = str(model.get("id") or model.get("name") or "").strip()
    if mid and _EMBEDDING_MODEL_RE.search(mid):
        return True
    return False


def _resolve_local_model_and_modalities(
    base_url: str,
    configured_model: str,
    need_modalities: bool = False,
) -> Tuple[str, List[str]]:
    clean_cfg = (configured_model or "").strip()
    if clean_cfg and not need_modalities:
        return clean_cfg, ["text"]

    models = fetch_local_llm_models(base_url)
    if clean_cfg:
        for m in models:
            if m["id"] == clean_cfg:
                return clean_cfg, list(m.get("modalities") or ["text"])
        return clean_cfg, ["text"]

    chat_models = [m for m in models if not _is_embedding_only_model(m)]
    pool = chat_models if chat_models else models
    for m in pool:
        if m.get("status") == "loaded":
            return m["id"], list(m.get("modalities") or ["text"])
    if pool:
        return pool[0]["id"], list(pool[0].get("modalities") or ["text"])
    raise ValueError("No models are available on the local LLM server.")


def get_loaded_local_model(
    base_url: str,
    *,
    force_refresh: bool = True,
) -> Tuple[str, List[str]]:
    """Return the currently loaded local chat model (skips embedding-only models & avoids VRAM swaps)."""
    models = fetch_local_llm_models(base_url, force_refresh=force_refresh)
    chat_models = [m for m in models if not _is_embedding_only_model(m)]
    for m in chat_models:
        if m.get("status") == "loaded":
            return m["id"], list(m.get("modalities") or ["text"])
    if chat_models and all(m.get("status") == "available" for m in models):
        return chat_models[0]["id"], list(chat_models[0].get("modalities") or ["text"])
    raise ValueError(
        "No chat model is currently loaded on your local LLM server (skipping to avoid automatic VRAM swap)."
    )


def _strip_think_tags(raw_text: str) -> str:
    cleaned = raw_text or ""
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<thought>.*?</thought>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<\|thought\|>.*?<\|thought\|>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    # Strip unclosed trailing thought channel if output truncated mid-thought
    cleaned = re.sub(r"<\|thought\|>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.strip()


def _extract_local_message_text(msg: Any) -> str:
    """Extract clean output text from an OpenAI/llama-server message dict (handling thought tags & reasoning_content)."""
    if not isinstance(msg, dict):
        return ""
    primary = _strip_think_tags(str(msg.get("content") or ""))
    if primary:
        return primary
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    if isinstance(reasoning, str) and reasoning.strip():
        return _strip_think_tags(reasoning)
    return ""


def probe_local_llm(url: str, model: str = "", run_test: bool = False) -> Dict[str, Any]:
    clean_url = validate_local_llm_url(url)
    try:
        models = fetch_local_llm_models(clean_url, force_refresh=True, timeout=5)
    except ValueError as exc:
        return {
            "reachable": False,
            "url": clean_url,
            "models": [],
            "loaded_model": "",
            "selected_model": (model or "").strip(),
            "test_ok": False if run_test else None,
            "test_latency_ms": None,
            "tokens_per_sec": None,
            "test_reply": "",
            "error": str(exc),
        }

    chat_models = [m for m in models if not _is_embedding_only_model(m)]
    probe_pool = chat_models if chat_models else models
    loaded_model = ""
    for m in probe_pool:
        if m.get("status") == "loaded":
            loaded_model = m["id"]
            break
    if not loaded_model and probe_pool:
        loaded_model = probe_pool[0]["id"]

    selected_model = (model or "").strip() or loaded_model
    res: Dict[str, Any] = {
        "reachable": True,
        "url": clean_url,
        "models": models,
        "loaded_model": loaded_model,
        "selected_model": selected_model,
        "test_ok": None,
        "test_latency_ms": None,
        "tokens_per_sec": None,
        "test_reply": "",
        "error": "",
    }

    if run_test:
        if not selected_model:
            res["test_ok"] = False
            res["error"] = "Server is reachable, but no model was returned by /v1/models."
            return res
        t0 = time.perf_counter()
        try:
            payload: Dict[str, Any] = {
                "model": selected_model,
                "temperature": 0.1,
                "max_tokens": 256,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "user",
                        "content": 'Return a JSON object with key "status" equal to "ok".',
                    }
                ],
            }
            if _LOCAL_SERVER_KIND_CACHE.get(clean_url) == "ollama":
                payload["think"] = False
            with _track_local_llm_call():
                resp = requests.post(
                    f"{clean_url}/v1/chat/completions",
                    json=payload,
                    timeout=(10, 60),
                )
            raw_elapsed = max(0.0005, time.perf_counter() - t0)
            elapsed_ms = round(raw_elapsed * 1000.0, 1)
            res["test_latency_ms"] = elapsed_ms
            if resp.status_code != 200:
                res["test_ok"] = False
                res["error"] = f"Local LLM chat test returned HTTP {resp.status_code}: {resp.text[:200]}"
                return res
            body = resp.json()
            choices = body.get("choices") if isinstance(body, dict) else None
            msg = (choices[0].get("message") if isinstance(choices, list) and choices else {}) or {}
            raw_text = _extract_local_message_text(msg)
            parsed = _parse_gemini_json_text(raw_text)
            timings = body.get("timings") if isinstance(body.get("timings"), dict) else {}
            tps_raw = timings.get("predicted_per_second")
            if tps_raw is not None:
                try:
                    res["tokens_per_sec"] = round(float(tps_raw), 1)
                except (TypeError, ValueError):
                    pass
            elif isinstance(body.get("usage"), dict) and body["usage"].get("completion_tokens") is not None:
                try:
                    comp_toks = float(body["usage"]["completion_tokens"])
                    if comp_toks > 0:
                        res["tokens_per_sec"] = round(comp_toks / raw_elapsed, 1)
                except (TypeError, ValueError):
                    pass
            res["test_ok"] = True
            res["test_reply"] = json.dumps(parsed)
        except Exception as exc:
            res["test_latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
            res["test_ok"] = False
            res["error"] = str(exc)

    return res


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


def _call_local_llm_json(
    base_url: str,
    configured_model: str,
    parts_payload: List[Dict[str, Any]],
    temperature: float = 0.2,
    timeout: int = 45,
    disable_thinking: bool = False,
) -> Dict[str, Any]:
    clean_url = validate_local_llm_url(base_url)
    has_inline = any(isinstance(p, dict) and isinstance(p.get("inlineData"), dict) for p in parts_payload)
    model_id, modalities = _resolve_local_model_and_modalities(
        clean_url, configured_model, need_modalities=has_inline
    )

    if has_inline:
        content_blocks: List[Dict[str, Any]] = []
        for p in parts_payload:
            if not isinstance(p, dict):
                continue
            if p.get("text"):
                content_blocks.append({"type": "text", "text": str(p["text"])})
            elif isinstance(p.get("inlineData"), dict):
                inl = p["inlineData"]
                mime = str(inl.get("mimeType") or "").strip().lower()
                b64 = str(inl.get("data") or "").strip()
                mod_set = {str(m).strip().lower() for m in (modalities or [])}
                if not mime.startswith("image/") or not (mod_set & LOCAL_VISION_MODALITIES):
                    raise _LocalMultimodalUnsupportedError(
                        f"Local model '{model_id}' does not support '{mime or 'binary'}' uploads."
                    )
                content_blocks.append(
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                )
        msg_content: Any = content_blocks
    else:
        msg_content = "\n".join(
            str(p.get("text") or "") for p in parts_payload if isinstance(p, dict) and p.get("text")
        ).strip()

    is_bg = bool(_BACKGROUND_LOCAL_SCOPE.get())
    req_body: Dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "max_tokens": 6144 if is_bg else 8192,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": msg_content}],
    }
    if is_bg or disable_thinking:
        req_body["reasoning_effort"] = "none"
    try:
        with _track_local_llm_call():
            resp = requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(timeout, 90)),
            )
    except requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except requests.RequestException as exc:
        raise ValueError(f"Local LLM network error: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(f"Local LLM error ({resp.status_code}): {resp.text[:300]}")

    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Local LLM returned invalid JSON envelope: {exc}") from exc

    choices = body.get("choices") if isinstance(body, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ValueError("Local LLM returned no response choices.")
    raw_text = _extract_local_message_text((choices[0] or {}).get("message") or {})
    parsed = _parse_gemini_json_text(raw_text)
    _LAST_LLM_MODEL_USED.set(f"local:{model_id}")
    return parsed


def _gemini_schema_to_openai(schema: Any) -> Any:
    if isinstance(schema, list):
        return [_gemini_schema_to_openai(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out: Dict[str, Any] = {}
    for k, v in schema.items():
        if k == "type" and isinstance(v, str):
            out[k] = v.lower()
        else:
            out[k] = _gemini_schema_to_openai(v)
    return out


def _contents_to_openai_messages(
    contents: List[Dict[str, Any]],
    system_instruction: str = "",
) -> List[Dict[str, Any]]:
    messages: List[Dict[str, Any]] = []
    if system_instruction.strip():
        messages.append({"role": "system", "content": system_instruction.strip()})

    pending_calls: List[Tuple[str, str]] = []
    call_seq = 0

    for item in contents:
        if not isinstance(item, dict):
            continue
        role_raw = str(item.get("role") or "user").strip().lower()
        role = "assistant" if role_raw == "model" else "user"
        parts = item.get("parts") or []
        if not isinstance(parts, list):
            parts = []

        if role == "assistant":
            text_parts: List[str] = []
            tool_calls_out: List[Dict[str, Any]] = []
            for p in parts:
                if not isinstance(p, dict):
                    continue
                if isinstance(p.get("functionCall"), dict):
                    fc = p["functionCall"]
                    cid = str(fc.get("id") or f"call_{call_seq}")
                    call_seq += 1
                    fname = str(fc.get("name") or "")
                    fargs = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                    pending_calls.append((cid, fname))
                    tool_calls_out.append(
                        {
                            "id": cid,
                            "type": "function",
                            "function": {
                                "name": fname,
                                "arguments": json.dumps(fargs),
                            },
                        }
                    )
                elif p.get("text"):
                    text_parts.append(str(p["text"]))
            asst_msg: Dict[str, Any] = {
                "role": "assistant",
                "content": "\n".join(text_parts).strip() or None,
            }
            if tool_calls_out:
                asst_msg["tool_calls"] = tool_calls_out
            messages.append(asst_msg)
        else:
            user_texts: List[str] = []
            for p in parts:
                if not isinstance(p, dict):
                    continue
                if isinstance(p.get("functionResponse"), dict):
                    fr = p["functionResponse"]
                    fname = str(fr.get("name") or "")
                    cid = ""
                    for idx, (pcid, pfname) in enumerate(pending_calls):
                        if pfname == fname:
                            cid = pcid
                            pending_calls.pop(idx)
                            break
                    if not cid:
                        if pending_calls:
                            cid = pending_calls.pop(0)[0]
                        else:
                            cid = f"call_{call_seq}"
                            call_seq += 1
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": cid,
                            "content": json.dumps(fr.get("response") or {}),
                        }
                    )
                elif p.get("text"):
                    user_texts.append(str(p["text"]))
            if user_texts:
                messages.append({"role": "user", "content": "\n".join(user_texts).strip()})
    return messages


def _local_reasoning_effort(thinking_level: Optional[str]) -> Optional[str]:
    """Map fast thinking levels to OpenAI/Ollama reasoning_effort='none' to skip hidden think traces."""
    if not thinking_level:
        return None
    lvl = str(thinking_level).strip().upper()
    if lvl in ("NONE", "MINIMAL", "LOW"):
        return "none"
    return None


class _ThinkTagStreamFilter:
    """Incrementally strip <think>...</think> blocks from streamed local LLM content deltas."""

    def __init__(self) -> None:
        self._in_think = False
        self._pending = ""

    def feed(self, txt: str) -> Optional[str]:
        if not txt:
            return None
        self._pending += txt
        return self._drain(force=False)

    def flush(self) -> Optional[str]:
        if not self._pending:
            return None
        return self._drain(force=True)

    def _drain(self, force: bool = False) -> Optional[str]:
        emitted: List[str] = []
        while self._pending:
            if self._in_think:
                end_idx = self._pending.find("</think>")
                if end_idx != -1:
                    self._pending = self._pending[end_idx + 8 :]
                    self._in_think = False
                    continue
                if force:
                    self._pending = ""
                elif len(self._pending) > 8:
                    self._pending = self._pending[-8:]
                break
            start_idx = self._pending.find("<think>")
            if start_idx != -1:
                before = self._pending[:start_idx]
                if before:
                    emitted.append(before)
                self._pending = self._pending[start_idx + 7 :]
                self._in_think = True
                continue
            if not force:
                lt = self._pending.rfind("<")
                if lt != -1 and "<think>".startswith(self._pending[lt:]):
                    head = self._pending[:lt]
                    if head:
                        emitted.append(head)
                    self._pending = self._pending[lt:]
                    break
            emitted.append(self._pending)
            self._pending = ""
        out_str = "".join(emitted)
        return out_str or None


def _call_local_llm_tool_turn(
    base_url: str,
    configured_model: str,
    contents: List[Dict[str, Any]],
    function_declarations: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.25,
    timeout: int = 60,
    thinking_level: Optional[str] = None,
) -> Dict[str, Any]:
    clean_url = validate_local_llm_url(base_url)
    model_id, _ = _resolve_local_model_and_modalities(clean_url, configured_model, need_modalities=False)
    messages = _contents_to_openai_messages(contents, system_instruction)

    req_body: Dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "messages": messages,
    }
    eff_reason = _local_reasoning_effort(thinking_level)
    if eff_reason:
        req_body["reasoning_effort"] = eff_reason
    if function_declarations:
        req_body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": str(fd.get("name") or ""),
                    "description": str(fd.get("description") or ""),
                    "parameters": _gemini_schema_to_openai(
                        fd.get("parameters") or {"type": "object", "properties": {}}
                    ),
                },
            }
            for fd in function_declarations
            if isinstance(fd, dict) and fd.get("name")
        ]

    try:
        with _track_local_llm_call():
            resp = requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(timeout, 90)),
            )
            if resp.status_code == 400 and "reasoning_effort" in req_body:
                req_body.pop("reasoning_effort", None)
                resp = requests.post(
                    f"{clean_url}/v1/chat/completions",
                    json=req_body,
                    timeout=(10, max(timeout, 90)),
                )
    except requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except requests.RequestException as exc:
        raise ValueError(f"Local LLM network error: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(f"Local LLM error ({resp.status_code}): {resp.text[:300]}")

    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Local LLM returned invalid JSON envelope: {exc}") from exc

    choices = body.get("choices") if isinstance(body, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ValueError("Local LLM returned no response choices.")
    msg = (choices[0] or {}).get("message") or {}

    raw_text = _extract_local_message_text(msg)
    gemini_parts: List[Dict[str, Any]] = []
    function_calls: List[Dict[str, Any]] = []

    raw_tcs = msg.get("tool_calls")
    if isinstance(raw_tcs, list):
        for tc in raw_tcs:
            if not isinstance(tc, dict):
                continue
            fn_obj = tc.get("function") if isinstance(tc.get("function"), dict) else {}
            fname = str(fn_obj.get("name") or "").strip()
            if not fname:
                continue
            raw_args = fn_obj.get("arguments")
            if isinstance(raw_args, dict):
                parsed_args = raw_args
            elif isinstance(raw_args, str) and raw_args.strip():
                try:
                    loaded = json.loads(raw_args)
                    parsed_args = loaded if isinstance(loaded, dict) else {}
                except Exception:
                    parsed_args = {}
            else:
                parsed_args = {}
            tc_id = str(tc.get("id") or "").strip()
            fc_entry: Dict[str, Any] = {"name": fname, "args": parsed_args}
            gemini_fc: Dict[str, Any] = {"name": fname, "args": parsed_args}
            if tc_id:
                gemini_fc["id"] = tc_id
            function_calls.append(fc_entry)
            gemini_parts.append({"functionCall": gemini_fc})

    if raw_text:
        gemini_parts.append({"text": raw_text})

    model_label = f"local:{model_id}"
    _LAST_LLM_MODEL_USED.set(model_label)
    return {
        "content": {"role": "model", "parts": gemini_parts},
        "function_calls": function_calls,
        "text": raw_text,
        "model": model_label,
    }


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


def call_local_loaded_json(
    conn: sqlite3.Connection,
    prompt: str,
    *,
    temperature: float = 0.2,
    timeout: int = 60,
    disable_thinking: bool = False,
) -> Tuple[Dict[str, Any], str]:
    """Run a JSON prompt strictly against the currently loaded local model (no VRAM swaps)."""
    cfg = get_core_settings(conn)
    if not cfg.get("local_llm_enabled"):
        raise ValueError("Local LLM is disabled. Enable it in System Settings -> Local LLM.")
    raw_url = str(cfg.get("local_llm_url") or "").strip()
    if not raw_url:
        raise ValueError("Local LLM URL is not configured in System Settings.")
    clean_url = validate_local_llm_url(raw_url)
    model_id, _ = get_loaded_local_model(clean_url)
    parsed = _call_local_llm_json(
        clean_url,
        model_id,
        [{"text": prompt}],
        temperature=temperature,
        timeout=timeout,
        disable_thinking=disable_thinking,
    )
    return parsed, f"local:{model_id}"


def _fetch_local_props_n_ctx(clean_url: str, timeout: int = 3) -> Optional[int]:
    """Query llama-server /props for active default_generation_settings.n_ctx."""
    now = time.time()
    cached = _LOCAL_PROPS_CTX_CACHE.get(clean_url)
    if cached and (now - cached[0]) < _LOCAL_PROPS_CTX_CACHE_TTL:
        return cached[1]
    n_ctx: Optional[int] = None
    try:
        resp = requests.get(f"{clean_url}/props", timeout=timeout)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict):
                dgs = data.get("default_generation_settings") if isinstance(data.get("default_generation_settings"), dict) else {}
                raw_ctx = dgs.get("n_ctx") or data.get("n_ctx")
                if raw_ctx is not None:
                    val = int(raw_ctx)
                    if val > 0:
                        n_ctx = val
    except Exception:
        n_ctx = None
    _LOCAL_PROPS_CTX_CACHE[clean_url] = (now, n_ctx)
    return n_ctx


def get_local_llm_context_length(
    conn: Optional[sqlite3.Connection] = None,
    app_id: Optional[str] = None,
) -> Optional[int]:
    """Return active local llama-server n_ctx if the route uses a local LLM, else None for Gemini Cloud."""
    route = _resolve_llm_route(conn, app_id)
    if route["mode"] not in ("hybrid", "local_only") or not route["url"]:
        return None
    try:
        clean_url = validate_local_llm_url(route["url"])
    except Exception:
        return 16384

    cfg_model = route.get("model") or ""
    try:
        models = fetch_local_llm_models(clean_url)
        for m in models:
            if cfg_model and m.get("id") == cfg_model and m.get("context_length"):
                return int(m["context_length"])
        chat_models = [m for m in models if not _is_embedding_only_model(m)]
        ctx_pool = chat_models if chat_models else models
        for m in ctx_pool:
            if m.get("status") == "loaded" and m.get("context_length"):
                return int(m["context_length"])
        for m in ctx_pool:
            if m.get("context_length"):
                return int(m["context_length"])
    except Exception:
        pass

    props_ctx = _fetch_local_props_n_ctx(clean_url)
    if props_ctx and props_ctx > 0:
        return props_ctx
    return 16384


def get_effective_input_char_budget(
    conn: Optional[sqlite3.Connection] = None,
    app_id: Optional[str] = None,
    *,
    cloud_chars: int = 28000,
    local_min_chars: int = 12000,
    local_max_chars: int = 120000,
) -> int:
    """Return a safe input-character budget scaled to active llama-server n_ctx or Gemini cloud capacity."""
    n_ctx = get_local_llm_context_length(conn, app_id)
    if n_ctx is None:
        return cloud_chars
    # Reserve ~3,500 tokens for instructions, thinking channel, and JSON output; ~2.8 chars/token.
    usable_tokens = max(2000, int(n_ctx) - 3500)
    budget = int(usable_tokens * 2.8)
    return max(local_min_chars, min(local_max_chars, budget))


def _require_loaded_local_server(
    conn: sqlite3.Connection,
    *,
    get_loaded_fn: Any = None,
) -> Tuple[str, str, List[str]]:
    cfg = get_core_settings(conn)
    if not cfg.get("local_llm_enabled"):
        raise ValueError("Local LLM is disabled. Enable it in System Settings -> Local LLM.")
    raw_url = str(cfg.get("local_llm_url") or "").strip()
    if not raw_url:
        raise ValueError("Local LLM URL is not configured in System Settings.")
    clean_url = validate_local_llm_url(raw_url)
    loader = get_loaded_fn or get_loaded_local_model
    model_id, modalities = loader(clean_url)
    return clean_url, model_id, list(modalities or [])


def _post_local_multimodal_json(
    clean_url: str,
    model_id: str,
    content_blocks: List[Dict[str, Any]],
    *,
    temperature: float = 0.15,
    timeout: int = 90,
    post_fn: Any = None,
    error_prefix: str = "Local LLM",
) -> Tuple[Dict[str, Any], str]:
    req_body = {
        "model": model_id,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": content_blocks}],
    }
    sender = post_fn or requests.post
    try:
        with _track_local_llm_call():
            resp = sender(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(int(timeout), 75)) if sender is requests.post else timeout,
            )
    except requests.exceptions.Timeout as exc:
        raise ValueError(f"{error_prefix} timed out (model={model_id}).") from exc
    except requests.RequestException as exc:
        raise ValueError(f"{error_prefix} network error: {exc}") from exc

    if resp.status_code != 200:
        raise ValueError(f"{error_prefix} error ({resp.status_code}): {resp.text[:240]}")

    try:
        body = resp.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"{error_prefix} returned invalid JSON envelope: {exc}") from exc

    choices = body.get("choices") or []
    if not isinstance(choices, list) or not choices:
        raise ValueError(f"{error_prefix} returned no response choices.")
    raw_text = _extract_local_message_text((choices[0] or {}).get("message") or {})
    parsed = _parse_gemini_json_text(raw_text)
    model_label = f"local:{model_id}"
    _LAST_LLM_MODEL_USED.set(model_label)
    return parsed, model_label


def call_local_vision_json(
    conn: sqlite3.Connection,
    prompt: str,
    images_jpeg: List[bytes],
    *,
    image_labels: Optional[List[str]] = None,
    temperature: float = 0.15,
    timeout: int = 90,
    _get_loaded_fn: Any = None,
    _post_fn: Any = None,
) -> Tuple[Dict[str, Any], str]:
    """Run a strict local Vision JSON prompt (supports 1..N JPEG frames for Gemma 4 / Qwen-VL)."""
    if not images_jpeg:
        raise ValueError("At least one image frame is required for Local Vision.")
    clean_url, model_id, modalities = _require_loaded_local_server(conn, get_loaded_fn=_get_loaded_fn)
    mod_set = {str(m).strip().lower() for m in modalities if str(m).strip()}
    if mod_set and not (mod_set & LOCAL_VISION_MODALITIES):
        raise ValueError(
            f"Loaded local model '{model_id}' does not report vision/image support (modalities={modalities}). "
            "Ensure llama-server is launched with the Gemma 4 --mmproj file."
        )

    content_blocks: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
    for idx, jpeg_bytes in enumerate(images_jpeg):
        if image_labels and idx < len(image_labels) and image_labels[idx]:
            content_blocks.append({"type": "text", "text": str(image_labels[idx])})
        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        content_blocks.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

    return _post_local_multimodal_json(
        clean_url,
        model_id,
        content_blocks,
        temperature=temperature,
        timeout=timeout,
        post_fn=_post_fn,
        error_prefix="Local Vision",
    )


def call_local_audio_json(
    conn: sqlite3.Connection,
    prompt: str,
    audio_bytes: bytes,
    *,
    audio_format: str = "wav",
    temperature: float = 0.15,
    timeout: int = 90,
    _get_loaded_fn: Any = None,
    _post_fn: Any = None,
) -> Tuple[Dict[str, Any], str]:
    """Run a strict local native-audio JSON prompt (Gemma 4 E4B input_audio)."""
    if not audio_bytes:
        raise ValueError("Audio clip cannot be empty.")
    clean_url, model_id, modalities = _require_loaded_local_server(conn, get_loaded_fn=_get_loaded_fn)
    mod_set = {str(m).strip().lower() for m in modalities if str(m).strip()}
    if mod_set and not (mod_set & LOCAL_AUDIO_MODALITIES):
        raise ValueError(
            f"Loaded local model '{model_id}' does not report native audio support (modalities={modalities}). "
            "Ensure llama-server is launched with the Gemma 4 E4B --mmproj file."
        )

    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    content_blocks: List[Dict[str, Any]] = [
        {"type": "text", "text": prompt},
        {"type": "input_audio", "input_audio": {"data": b64_audio, "format": audio_format}},
    ]
    return _post_local_multimodal_json(
        clean_url,
        model_id,
        content_blocks,
        temperature=temperature,
        timeout=timeout,
        post_fn=_post_fn,
        error_prefix="Local Audio",
    )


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


def _stream_local_llm_text_turn(
    base_url: str,
    configured_model: str,
    contents: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.3,
    timeout: int = 65,
    thinking_level: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    clean_url = validate_local_llm_url(base_url)
    model_id, _ = _resolve_local_model_and_modalities(clean_url, configured_model, need_modalities=False)
    messages = _contents_to_openai_messages(contents, system_instruction)
    req_body: Dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "messages": messages,
        "stream": True,
    }
    eff_reason = _local_reasoning_effort(thinking_level)
    if eff_reason:
        req_body["reasoning_effort"] = eff_reason
    try:
        with _track_local_llm_call():
            resp = requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(int(timeout), 90)),
                stream=True,
            )
            if resp.status_code == 400 and "reasoning_effort" in req_body:
                req_body.pop("reasoning_effort", None)
                resp = requests.post(
                    f"{clean_url}/v1/chat/completions",
                    json=req_body,
                    timeout=(10, max(int(timeout), 90)),
                    stream=True,
                )
            if resp.status_code != 200:
                raise ValueError(f"Local LLM error ({resp.status_code}): {resp.text[:300]}")

            think_filter = _ThinkTagStreamFilter()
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
                if payload_str == "[DONE]":
                    break
                try:
                    ev = json.loads(payload_str)
                except Exception:
                    continue
                choices = ev.get("choices") if isinstance(ev, dict) else None
                if not isinstance(choices, list) or not choices:
                    continue
                delta = (choices[0] or {}).get("delta") or {}
                txt = delta.get("content")
                if not txt:
                    continue
                chunk = think_filter.feed(str(txt))
                if chunk:
                    full_parts.append(chunk)
                    yield {"type": "delta", "text": chunk}

            tail = think_filter.flush()
            if tail:
                full_parts.append(tail)
                yield {"type": "delta", "text": tail}
    except requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except requests.RequestException as exc:
        raise ValueError(f"Local LLM network error: {exc}") from exc

    model_label = f"local:{model_id}"
    _LAST_LLM_MODEL_USED.set(model_label)
    yield {
        "type": "done",
        "text": "".join(full_parts).strip(),
        "model": model_label,
    }


def _stream_local_llm_tool_turn(
    base_url: str,
    configured_model: str,
    contents: List[Dict[str, Any]],
    function_declarations: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.25,
    timeout: int = 60,
    thinking_level: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """Stream an OpenAI-compatible local LLM turn that may emit text deltas OR tool_calls."""
    clean_url = validate_local_llm_url(base_url)
    model_id, _ = _resolve_local_model_and_modalities(clean_url, configured_model, need_modalities=False)
    messages = _contents_to_openai_messages(contents, system_instruction)
    req_body: Dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "messages": messages,
        "stream": True,
    }
    eff_reason = _local_reasoning_effort(thinking_level)
    if eff_reason:
        req_body["reasoning_effort"] = eff_reason
    if function_declarations:
        req_body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": str(fd.get("name") or ""),
                    "description": str(fd.get("description") or ""),
                    "parameters": _gemini_schema_to_openai(
                        fd.get("parameters") or {"type": "object", "properties": {}}
                    ),
                },
            }
            for fd in function_declarations
            if isinstance(fd, dict) and fd.get("name")
        ]

    think_filter = _ThinkTagStreamFilter()
    full_parts: List[str] = []
    tc_slots: Dict[int, Dict[str, str]] = {}

    try:
        with _track_local_llm_call():
            resp = requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(int(timeout), 90)),
                stream=True,
            )
            if resp.status_code == 400 and "reasoning_effort" in req_body:
                req_body.pop("reasoning_effort", None)
                resp = requests.post(
                    f"{clean_url}/v1/chat/completions",
                    json=req_body,
                    timeout=(10, max(int(timeout), 90)),
                    stream=True,
                )
            if resp.status_code != 200:
                raise ValueError(f"Local LLM error ({resp.status_code}): {resp.text[:300]}")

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
                if payload_str == "[DONE]":
                    break
                try:
                    ev = json.loads(payload_str)
                except Exception:
                    continue
                choices = ev.get("choices") if isinstance(ev, dict) else None
                if not isinstance(choices, list) or not choices:
                    continue
                delta = (choices[0] or {}).get("delta") or {}

                raw_tcs = delta.get("tool_calls")
                if isinstance(raw_tcs, list):
                    for tc in raw_tcs:
                        if not isinstance(tc, dict):
                            continue
                        idx = int(tc.get("index") or 0)
                        slot = tc_slots.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc.get("id"):
                            slot["id"] = str(tc["id"])
                        fn_obj = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                        if fn_obj.get("name"):
                            slot["name"] += str(fn_obj["name"])
                        if fn_obj.get("arguments"):
                            slot["arguments"] += str(fn_obj["arguments"])

                txt = delta.get("content")
                if txt:
                    chunk = think_filter.feed(str(txt))
                    if chunk:
                        full_parts.append(chunk)
                        if not tc_slots:
                            yield {"type": "delta", "text": chunk}

            tail = think_filter.flush()
            if tail:
                full_parts.append(tail)
                if not tc_slots:
                    yield {"type": "delta", "text": tail}
    except requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except requests.RequestException as exc:
        raise ValueError(f"Local LLM network error: {exc}") from exc

    gemini_parts: List[Dict[str, Any]] = []
    function_calls: List[Dict[str, Any]] = []
    for idx in sorted(tc_slots.keys()):
        slot = tc_slots[idx]
        fname = slot["name"].strip()
        if not fname:
            continue
        raw_args = slot["arguments"].strip()
        parsed_args: Dict[str, Any] = {}
        if raw_args:
            try:
                loaded = json.loads(raw_args)
                parsed_args = loaded if isinstance(loaded, dict) else {}
            except Exception:
                parsed_args = {}
        fc_entry: Dict[str, Any] = {"name": fname, "args": parsed_args}
        gemini_fc: Dict[str, Any] = {"name": fname, "args": parsed_args}
        if slot["id"].strip():
            gemini_fc["id"] = slot["id"].strip()
        function_calls.append(fc_entry)
        gemini_parts.append({"functionCall": gemini_fc})

    raw_text = "".join(full_parts).strip()
    if raw_text:
        gemini_parts.append({"text": raw_text})

    model_label = f"local:{model_id}"
    _LAST_LLM_MODEL_USED.set(model_label)
    yield {
        "type": "turn",
        "content": {"role": "model", "parts": gemini_parts},
        "function_calls": function_calls,
        "text": raw_text,
        "model": model_label,
    }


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
