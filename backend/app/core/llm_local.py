from __future__ import annotations

import base64
import json
import re
import sqlite3
import sys
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple


def _lm():
    mod = sys.modules.get("app.core.llm")
    if mod is None:
        from . import llm as mod  # type: ignore[no-redef]
    return mod


def _fetch_ollama_metadata(clean_url: str, timeout: int = 3) -> Optional[Dict[str, Dict[str, Any]]]:
    """Fetch capabilities, active loaded state, VRAM, and n_ctx from Ollama /api/tags & /api/ps."""
    try:
        tags_resp = _lm().requests.get(f"{clean_url}/api/tags", timeout=timeout)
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

    _lm()._LOCAL_SERVER_KIND_CACHE[clean_url] = "ollama"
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
        ps_resp = _lm().requests.get(f"{clean_url}/api/ps", timeout=timeout)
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
    clean_url = _lm().validate_local_llm_url(base_url)
    now = time.time()
    if not force_refresh:
        cached = _lm()._LOCAL_MODELS_CACHE.get(clean_url)
        if cached and (now - cached[0]) < _lm()._LOCAL_MODELS_CACHE_TTL:
            return [dict(m) for m in cached[1]]

    try:
        resp = _lm().requests.get(f"{clean_url}/v1/models", timeout=timeout)
    except _lm().requests.RequestException as exc:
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
        vram_gb = _lm()._parse_vram_gb(item.get("memory"))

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

    _lm()._LOCAL_MODELS_CACHE[clean_url] = (now, [dict(m) for m in models])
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

    models = _lm().fetch_local_llm_models(base_url)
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
    models = _lm().fetch_local_llm_models(base_url, force_refresh=force_refresh)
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
    clean_url = _lm().validate_local_llm_url(url)
    try:
        models = _lm().fetch_local_llm_models(clean_url, force_refresh=True, timeout=5)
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
            if _lm()._LOCAL_SERVER_KIND_CACHE.get(clean_url) == "ollama":
                payload["think"] = False
            with _lm()._track_local_llm_call():
                resp = _lm().requests.post(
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
            parsed = _lm()._parse_gemini_json_text(raw_text)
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


def _call_local_llm_json(
    base_url: str,
    configured_model: str,
    parts_payload: List[Dict[str, Any]],
    temperature: float = 0.2,
    timeout: int = 45,
    disable_thinking: bool = False,
) -> Dict[str, Any]:
    clean_url = _lm().validate_local_llm_url(base_url)
    has_inline = any(isinstance(p, dict) and isinstance(p.get("inlineData"), dict) for p in parts_payload)
    model_id, modalities = _lm()._resolve_local_model_and_modalities(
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
                if not mime.startswith("image/") or not (mod_set & _lm().LOCAL_VISION_MODALITIES):
                    raise _lm()._LocalMultimodalUnsupportedError(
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

    is_bg = bool(_lm()._BACKGROUND_LOCAL_SCOPE.get())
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
        with _lm()._track_local_llm_call():
            resp = _lm().requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(timeout, 90)),
            )
    except _lm().requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except _lm().requests.RequestException as exc:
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
    parsed = _lm()._parse_gemini_json_text(raw_text)
    _lm()._LAST_LLM_MODEL_USED.set(f"local:{model_id}")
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
    clean_url = _lm().validate_local_llm_url(base_url)
    model_id, _ = _lm()._resolve_local_model_and_modalities(clean_url, configured_model, need_modalities=False)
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
        with _lm()._track_local_llm_call():
            resp = _lm().requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(timeout, 90)),
            )
            if resp.status_code == 400 and "reasoning_effort" in req_body:
                req_body.pop("reasoning_effort", None)
                resp = _lm().requests.post(
                    f"{clean_url}/v1/chat/completions",
                    json=req_body,
                    timeout=(10, max(timeout, 90)),
                )
    except _lm().requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except _lm().requests.RequestException as exc:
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
    _lm()._LAST_LLM_MODEL_USED.set(model_label)
    return {
        "content": {"role": "model", "parts": gemini_parts},
        "function_calls": function_calls,
        "text": raw_text,
        "model": model_label,
    }


def call_local_loaded_json(
    conn: sqlite3.Connection,
    prompt: str,
    *,
    temperature: float = 0.2,
    timeout: int = 60,
    disable_thinking: bool = False,
) -> Tuple[Dict[str, Any], str]:
    """Run a JSON prompt strictly against the currently loaded local model (no VRAM swaps)."""
    cfg = _lm().get_core_settings(conn)
    if not cfg.get("local_llm_enabled"):
        raise ValueError("Local LLM is disabled. Enable it in System Settings -> Local LLM.")
    raw_url = str(cfg.get("local_llm_url") or "").strip()
    if not raw_url:
        raise ValueError("Local LLM URL is not configured in System Settings.")
    clean_url = _lm().validate_local_llm_url(raw_url)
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
    cached = _lm()._LOCAL_PROPS_CTX_CACHE.get(clean_url)
    if cached and (now - cached[0]) < _lm()._LOCAL_PROPS_CTX_CACHE_TTL:
        return cached[1]
    n_ctx: Optional[int] = None
    try:
        resp = _lm().requests.get(f"{clean_url}/props", timeout=timeout)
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
    _lm()._LOCAL_PROPS_CTX_CACHE[clean_url] = (now, n_ctx)
    return n_ctx


def get_local_llm_context_length(
    conn: Optional[sqlite3.Connection] = None,
    app_id: Optional[str] = None,
) -> Optional[int]:
    """Return active local llama-server n_ctx if the route uses a local LLM, else None for Gemini Cloud."""
    route = _lm()._resolve_llm_route(conn, app_id)
    if route["mode"] not in ("hybrid", "local_only") or not route["url"]:
        return None
    try:
        clean_url = _lm().validate_local_llm_url(route["url"])
    except Exception:
        return 16384

    cfg_model = route.get("model") or ""
    try:
        models = _lm().fetch_local_llm_models(clean_url)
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
    n_ctx = _lm().get_local_llm_context_length(conn, app_id)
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
    cfg = _lm().get_core_settings(conn)
    if not cfg.get("local_llm_enabled"):
        raise ValueError("Local LLM is disabled. Enable it in System Settings -> Local LLM.")
    raw_url = str(cfg.get("local_llm_url") or "").strip()
    if not raw_url:
        raise ValueError("Local LLM URL is not configured in System Settings.")
    clean_url = _lm().validate_local_llm_url(raw_url)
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
    sender = post_fn or _lm().requests.post
    try:
        with _lm()._track_local_llm_call():
            resp = sender(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(int(timeout), 75)) if sender is _lm().requests.post else timeout,
            )
    except _lm().requests.exceptions.Timeout as exc:
        raise ValueError(f"{error_prefix} timed out (model={model_id}).") from exc
    except _lm().requests.RequestException as exc:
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
    parsed = _lm()._parse_gemini_json_text(raw_text)
    model_label = f"local:{model_id}"
    _lm()._LAST_LLM_MODEL_USED.set(model_label)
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
    if mod_set and not (mod_set & _lm().LOCAL_VISION_MODALITIES):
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
    if mod_set and not (mod_set & _lm().LOCAL_AUDIO_MODALITIES):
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


def _stream_local_llm_text_turn(
    base_url: str,
    configured_model: str,
    contents: List[Dict[str, Any]],
    system_instruction: str = "",
    temperature: float = 0.3,
    timeout: int = 65,
    thinking_level: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    clean_url = _lm().validate_local_llm_url(base_url)
    model_id, _ = _lm()._resolve_local_model_and_modalities(clean_url, configured_model, need_modalities=False)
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
        with _lm()._track_local_llm_call():
            resp = _lm().requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(int(timeout), 90)),
                stream=True,
            )
            if resp.status_code == 400 and "reasoning_effort" in req_body:
                req_body.pop("reasoning_effort", None)
                resp = _lm().requests.post(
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
    except _lm().requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except _lm().requests.RequestException as exc:
        raise ValueError(f"Local LLM network error: {exc}") from exc

    model_label = f"local:{model_id}"
    _lm()._LAST_LLM_MODEL_USED.set(model_label)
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
    clean_url = _lm().validate_local_llm_url(base_url)
    model_id, _ = _lm()._resolve_local_model_and_modalities(clean_url, configured_model, need_modalities=False)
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
        with _lm()._track_local_llm_call():
            resp = _lm().requests.post(
                f"{clean_url}/v1/chat/completions",
                json=req_body,
                timeout=(10, max(int(timeout), 90)),
                stream=True,
            )
            if resp.status_code == 400 and "reasoning_effort" in req_body:
                req_body.pop("reasoning_effort", None)
                resp = _lm().requests.post(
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
    except _lm().requests.exceptions.Timeout as exc:
        raise ValueError(f"Local LLM network error: timed out (model={model_id}).") from exc
    except _lm().requests.RequestException as exc:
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
    _lm()._LAST_LLM_MODEL_USED.set(model_label)
    yield {
        "type": "turn",
        "content": {"role": "model", "parts": gemini_parts},
        "function_calls": function_calls,
        "text": raw_text,
        "model": model_label,
    }
