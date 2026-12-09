import base64
import json
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional

import requests

from .database import get_connection, get_core_settings

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_LIVE_MODEL = "gemini-4-live"
CARBON_GEMINI_MODEL = "gemini-4-carbon"
DECISION_GEMINI_MODEL = "gemini-decision-1"
EMBEDDING_GEMINI_MODEL = "gemini-embedding-2"
DEEP_RESEARCH_AGENT = "deep-research-preview-04-2026"
DEEP_RESEARCH_MAX_AGENT = "deep-research-max-preview-04-2026"
INTERACTIONS_API_REVISION = "2026-05-20"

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
        "id": "gemini-4-argon",
        "label": "Gemini 4 Argon",
        "tier": "Paid / Fast Pro",
        "description": "Fast sibling to flagship reasoning ($4.00/$20.00 per 1M tokens)",
    },
    {
        "id": "gemini-4-carbon",
        "label": "Gemini 4 Carbon",
        "tier": "Paid / Deep Science",
        "description": "Deep reasoning for agentic science, chemistry & complex analysis ($4.00/$20.00 per 1M tokens)",
    },
]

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


def get_active_gemini_model() -> str:
    try:
        conn = get_connection()
        try:
            cfg = get_core_settings(conn)
            val = str(cfg.get("gemini_model") or "").strip()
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


def require_gemini_key(conn: sqlite3.Connection) -> str:
    core_cfg = get_core_settings(conn)
    key = str(core_cfg.get("gemini_api_key") or "").strip()
    if key:
        return key

    # Backward compatibility check for legacy settings table
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = 'gemini_api_key'").fetchone()
        if row is not None:
            legacy_val = str(json.loads(row["value"]) or "").strip()
            if legacy_val:
                return legacy_val
    except Exception:
        pass

    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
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
    active_model = (model or get_active_gemini_model()).strip() or DEFAULT_GEMINI_MODEL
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
                    timeout=(20, timeout),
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
            f"Gemini API network error: timed out after {timeout}s (model={active_model})."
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
    return body


def _post_gemini_json(
    api_key: str,
    parts_payload: List[Dict[str, Any]],
    temperature: float = 0.2,
    timeout: int = 45,
    model: Optional[str] = None,
    thinking_level: Optional[str] = None,
    url_context: bool = False,
) -> Dict[str, Any]:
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


def call_gemini_tool_turn(
    api_key: str,
    contents: List[Dict[str, Any]],
    function_declarations: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.25,
    timeout: int = 60,
) -> Dict[str, Any]:
    payload_body: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
        },
    }
    if function_declarations:
        payload_body["tools"] = [{"functionDeclarations": function_declarations}]
    if system_instruction.strip():
        payload_body["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}

    body = _post_gemini_raw(api_key, payload_body, timeout=timeout)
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
