from __future__ import annotations

import base64
from datetime import datetime, timezone
import html
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from .agent_runtime import delete_core_agent_thread, get_core_agent_thread, list_core_agent_threads
from .alpha_lock import (
    ALPHA_LOCKED_ACTION_TYPES,
    ALPHA_LOCKED_NUDGE_CATEGORIES,
    is_alpha_unlocked_in_context,
    reset_alpha_unlocked_context,
    set_alpha_unlocked_context,
)
from .database import get_connection
from .llm import call_local_audio_json
from .metis_agent import (
    check_and_notify_desk_timer_completion,
    resolve_metis_pending_action,
    run_metis_arcade_action,
    run_metis_proactive_pulse,
    run_metis_turn,
    run_metis_turn_stream,
)
from .metis_db import (
    bulk_triage_tasks,
    control_desk_timer,
    create_memory,
    delete_memory,
    dismiss_nudges,
    get_active_game_session,
    get_desk_pad,
    get_desk_timer,
    get_metis_config,
    get_ui_commands_since,
    is_in_quiet_hours,
    link_nudge_thread,
    list_memories,
    list_nudges,
    list_pending_actions,
    manage_desk_pad,
    mark_nudges_read,
    mask_metis_config,
    public_game_view,
    push_ui_command,
    save_metis_config,
    update_memory,
)
from .metis_gmail import (
    build_gmail_auth_url,
    complete_gmail_oauth_callback,
    test_gmail_connection,
)
from .metis_telegram import (
    pair_latest_telegram_chat,
    probe_telegram_bot,
    send_telegram_push,
)
from .scheduler import notify_scheduler_wakeup

router = APIRouter(prefix="/api/metis", tags=["metis"])


class MetisConfigUpdate(BaseModel):
    enabled: Optional[bool] = None
    voice: Optional[str] = None
    wake_word_default_on: Optional[bool] = None
    auto_sleep_silence_sec: Optional[int] = None
    chime_enabled: Optional[bool] = None
    spoken_desk_alerts: Optional[bool] = None
    quiet_hours_enabled: Optional[bool] = None
    quiet_hours_start: Optional[int] = None
    quiet_hours_end: Optional[int] = None
    proactive_morning_brief: Optional[bool] = None
    morning_brief_hour: Optional[int] = None
    proactive_close_wrap: Optional[bool] = None
    close_wrap_hour: Optional[int] = None
    proactive_prebuy_alerts: Optional[bool] = None
    proactive_holding_alerts: Optional[bool] = None
    proactive_sports_alerts: Optional[bool] = None
    proactive_email_morning_digest: Optional[bool] = None
    telegram_nudge_filter: Optional[str] = None
    reply_style: Optional[str] = None
    web_search_enabled: Optional[bool] = None
    gmail_enabled: Optional[bool] = None
    gmail_auth_mode: Optional[str] = None
    gmail_address: Optional[str] = None
    gmail_app_password: Optional[str] = None
    clear_gmail_app_password: bool = False
    gmail_client_id: Optional[str] = None
    gmail_client_secret: Optional[str] = None
    clear_gmail_client_secret: bool = False
    telegram_enabled: Optional[bool] = None
    telegram_bot_token: Optional[str] = None
    clear_telegram_bot_token: bool = False
    telegram_allowed_chat_id: Optional[str] = None


class MetisChatRequest(BaseModel):
    message: str
    thread_id: Optional[int] = None
    channel: str = "web"
    active_context: Optional[Dict[str, Any]] = None
    screen_image_b64: Optional[str] = None
    nudge_id: Optional[int] = None
    speed_mode: str = "fast"
    reply_style: Optional[str] = None


class MetisCaptureRequest(BaseModel):
    target: str  # "memory" | "stock_notes"
    content: str
    title: Optional[str] = None
    category: Optional[str] = None
    symbol: Optional[str] = None


class MetisLocalAudioRequest(BaseModel):
    audio_wav_b64: str
    mode: str = "chat"  # "chat" | "memo"
    thread_id: Optional[int] = None
    channel: str = "web"
    active_context: Optional[Dict[str, Any]] = None
    category: Optional[str] = None
    speed_mode: str = "fast"


class MetisMemoryRequest(BaseModel):
    category: str = "preference"
    title: str
    content: str
    importance: int = Field(default=3, ge=1, le=5)
    pinned: bool = True


class MetisMemoryUpdate(BaseModel):
    category: Optional[str] = None
    title: Optional[str] = None
    content: Optional[str] = None
    importance: Optional[int] = Field(default=None, ge=1, le=5)
    pinned: Optional[bool] = None


class MetisActionResolveRequest(BaseModel):
    approve: bool


class MetisNudgesReadRequest(BaseModel):
    nudge_ids: Optional[List[int]] = None


class MetisNudgesDismissRequest(BaseModel):
    nudge_ids: Optional[List[int]] = None
    read_only: bool = False


class MetisBriefingRunRequest(BaseModel):
    brief_type: Optional[str] = None


class MetisArcadeRequest(BaseModel):
    action: str = "status"
    mode: Optional[str] = None
    topic: Optional[str] = None
    user_input: Optional[str] = None


class MetisTaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    notes: str = Field(default="", max_length=2000)
    due_at: Optional[str] = Field(default=None, max_length=120)
    priority: int = Field(default=2, ge=1, le=3)
    app_tag: str = Field(default="", max_length=24)
    recurrence: str = Field(default="", max_length=16)
    pinned_today: bool = False
    source: str = Field(default="user", max_length=32)


class MetisTaskUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=2000)
    status: Optional[str] = None
    due_at: Optional[str] = Field(default=None, max_length=120)
    clear_due_at: bool = False
    priority: Optional[int] = Field(default=None, ge=1, le=3)
    app_tag: Optional[str] = Field(default=None, max_length=24)
    recurrence: Optional[str] = Field(default=None, max_length=16)
    pinned_today: Optional[bool] = None


class MetisTaskSnoozeRequest(BaseModel):
    preset_or_due: str = Field(default="1h", max_length=120)


class MetisTaskBulkRequest(BaseModel):
    action: str = Field(..., min_length=1, max_length=32)


class MetisNudgeSnoozeRequest(BaseModel):
    preset_or_due: str = Field(default="1h", max_length=120)


class MetisPhraseCreateRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=60)
    prompt: str = Field(..., min_length=1, max_length=500)
    app_scope: str = Field(default="all", max_length=24)
    sort_order: int = Field(default=100, ge=0, le=9999)


class MetisPhraseUpdateRequest(BaseModel):
    label: Optional[str] = Field(default=None, max_length=60)
    prompt: Optional[str] = Field(default=None, max_length=500)
    app_scope: Optional[str] = Field(default=None, max_length=24)
    sort_order: Optional[int] = Field(default=None, ge=0, le=9999)


from .metis_db import (
    _UNSET as _TASK_UNSET,
    create_phrase,
    create_task,
    delete_phrase,
    delete_task,
    get_task_rollup_summary,
    list_phrases,
    list_tasks,
    push_ui_command,
    snooze_nudge,
    snooze_task,
    update_phrase,
    update_task,
)
from .metis_agent import check_and_notify_due_tasks


class MetisTelegramProbeRequest(BaseModel):
    bot_token: Optional[str] = None


class MetisTelegramTestRequest(BaseModel):
    message: str = "Metis test ping from Credenza!"


class MetisTimerControlRequest(BaseModel):
    action: str = "status"
    minutes: Optional[float] = None
    seconds: Optional[int] = None
    label: Optional[str] = None
    muted: Optional[bool] = None
    emit_ui_command: bool = True


class MetisDeskPadRequest(BaseModel):
    action: str = "read"
    content: Optional[str] = None
    updated_by: str = "user"
    emit_ui_command: bool = True


def _build_gmail_redirect_uri(request: Request) -> str:
    return str(request.url_for("metis_gmail_oauth_callback"))


def _oauth_callback_html(ok: bool, message: str, email_addr: str = "") -> HTMLResponse:
    title = "Gmail Connected to Metis" if ok else "Gmail Connection Issue"
    accent = "#34d399" if ok else "#fb7185"
    safe_msg = html.escape(message)
    safe_addr = html.escape(email_addr)
    body = f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>{html.escape(title)}</title></head>
<body style="margin:0;background:#090f1d;color:#e2e8f0;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;">
  <div style="max-width:440px;padding:28px;border-radius:14px;background:#0d1424;border:1px solid #1e293b;text-align:center;">
    <h2 style="margin:0 0 10px;color:{accent};font-size:18px;">{html.escape(title)}</h2>
    <p style="margin:0 0 12px;font-size:14px;color:#cbd5e1;">{safe_msg}</p>
    {f'<p style="margin:0 0 14px;font-size:12px;color:#94a3b8;">Account: {safe_addr}</p>' if safe_addr else ''}
    <button onclick="window.close()" style="padding:8px 16px;border-radius:8px;border:0;background:#06b6d4;color:#020617;font-weight:700;cursor:pointer;">Close Window</button>
  </div>
  <script>
    try {{
      if (window.opener) {{
        window.opener.postMessage({{ type: "metis-gmail-oauth", ok: {"true" if ok else "false"} }}, window.location.origin);
      }}
      if ({"true" if ok else "false"}) {{
        setTimeout(() => window.close(), 1400);
      }}
    }} catch (e) {{}}
  </script>
</body>
</html>"""
    return HTMLResponse(content=body, status_code=200 if ok else 400)


@router.get("/state")
def get_metis_state(after_cmd_seq: int = Query(default=0, ge=0)):
    conn = get_connection()
    try:
        cfg = get_metis_config(conn)
        timer, _ = check_and_notify_desk_timer_completion(conn)
        try:
            check_and_notify_due_tasks(conn)
        except Exception:
            pass
        latest_seq, commands = get_ui_commands_since(after_cmd_seq)
        pending = list_pending_actions(conn, status="pending", limit=20)
        nudges = list_nudges(conn, unread_only=False, limit=25)
        if not is_alpha_unlocked_in_context():
            pending = [p for p in pending if p.get("action_type") not in ALPHA_LOCKED_ACTION_TYPES]
            nudges = [n for n in nudges if n.get("category") not in ALPHA_LOCKED_NUDGE_CATEGORIES]
        memories = list_memories(conn, limit=30)
        tasks = list_tasks(conn, status="all", limit=80)
        phrases = list_phrases(conn)
        active_game = public_game_view(get_active_game_session(conn))
        return {
            "config": mask_metis_config(cfg),
            "in_quiet_hours": is_in_quiet_hours(cfg),
            "timer": timer,
            "desk_pad": get_desk_pad(conn),
            "pending_actions": pending,
            "pending_count": len(pending),
            "nudges": nudges,
            "unread_nudge_count": sum(1 for n in nudges if not n["read"]),
            "memories": memories,
            "tasks": tasks,
            "task_summary": get_task_rollup_summary(conn),
            "open_task_count": sum(1 for t in tasks if t.get("status") == "open"),
            "phrases": phrases,
            "active_game": active_game,
            "cmd_seq": latest_seq,
            "commands": commands,
        }
    finally:
        conn.close()


@router.get("/config")
def read_metis_config():
    conn = get_connection()
    try:
        return mask_metis_config(get_metis_config(conn))
    finally:
        conn.close()


@router.put("/config")
def update_metis_config(payload: MetisConfigUpdate):
    conn = get_connection()
    try:
        patch: Dict[str, Any] = {}
        raw = payload.model_dump(exclude_none=True)

        if raw.pop("clear_gmail_app_password", False):
            patch["gmail_app_password"] = ""
        elif "gmail_app_password" in raw and not str(raw["gmail_app_password"]).strip():
            raw.pop("gmail_app_password", None)

        if raw.pop("clear_gmail_client_secret", False):
            patch["gmail_client_secret"] = ""
        elif "gmail_client_secret" in raw and not str(raw["gmail_client_secret"]).strip():
            raw.pop("gmail_client_secret", None)

        if raw.pop("clear_telegram_bot_token", False):
            patch["telegram_bot_token"] = ""
            patch["telegram_bot_username"] = ""
        elif "telegram_bot_token" in raw and not str(raw["telegram_bot_token"]).strip():
            raw.pop("telegram_bot_token", None)

        if "telegram_allowed_chat_id" in raw and not str(raw["telegram_allowed_chat_id"]).strip():
            patch["telegram_chat_label"] = ""

        patch.update(raw)
        saved = save_metis_config(conn, patch)
        notify_scheduler_wakeup()
        return mask_metis_config(saved)
    finally:
        conn.close()


@router.post("/chat")
def metis_chat(payload: MetisChatRequest):
    conn = get_connection()
    try:
        result = run_metis_turn(
            conn,
            payload.message,
            thread_id=payload.thread_id,
            channel=payload.channel,
            active_context=payload.active_context,
            screen_image_b64=payload.screen_image_b64,
            speed_mode=payload.speed_mode,
            reply_style=payload.reply_style,
        )
        if payload.nudge_id is not None and isinstance(result, dict) and result.get("thread_id"):
            link_nudge_thread(conn, int(payload.nudge_id), int(result["thread_id"]), mark_read=True)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/chat/stream")
def metis_chat_stream(payload: MetisChatRequest):
    req_alpha_unlocked = is_alpha_unlocked_in_context()

    def _sse_gen():
        alpha_tok = set_alpha_unlocked_context(req_alpha_unlocked)
        conn = get_connection()
        try:
            for ev in run_metis_turn_stream(
                conn,
                payload.message,
                thread_id=payload.thread_id,
                channel=payload.channel,
                active_context=payload.active_context,
                screen_image_b64=payload.screen_image_b64,
                speed_mode=payload.speed_mode,
                reply_style=payload.reply_style,
            ):
                if ev.get("event") == "done":
                    data = ev.get("data")
                    if payload.nudge_id is not None and isinstance(data, dict) and data.get("thread_id"):
                        link_nudge_thread(conn, int(payload.nudge_id), int(data["thread_id"]), mark_read=True)
                yield f"event: {ev['event']}\ndata: {json.dumps(ev.get('data') or {})}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
        finally:
            conn.close()
            reset_alpha_unlocked_context(alpha_tok)

    return StreamingResponse(
        _sse_gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/capture")
def metis_capture_response(payload: MetisCaptureRequest):
    """Capture a Metis response into Long-Term Mentor Memory or append it to an Alpha stock's Notes."""
    target = (payload.target or "").strip().lower()
    if target not in ("memory", "stock_notes"):
        raise HTTPException(status_code=400, detail="target must be 'memory' or 'stock_notes'.")

    content = (payload.content or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="content is required.")

    conn = get_connection()
    try:
        if target == "memory":
            title = (payload.title or "Metis Captured Note").strip()[:120] or "Metis Captured Note"
            cat = (payload.category or "note").strip().lower()[:40] or "note"
            mem = create_memory(
                conn,
                category=cat,
                title=title,
                content=content[:2000],
                importance=4,
                pinned=True,
                source="captured",
            )
            return {"ok": True, "target": "memory", "memory": mem}

        sym = (payload.symbol or "").strip().upper()
        if not is_alpha_unlocked_in_context():
            raise HTTPException(status_code=423, detail="Alpha is locked. Unlock Alpha with your PIN first.")
        if not sym:
            raise HTTPException(status_code=400, detail="symbol is required when saving to stock_notes.")
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            row = aconn.execute(
                "SELECT symbol, COALESCE(notes, '') AS notes FROM stocks WHERE UPPER(symbol) = ?",
                (sym,),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail=f"Stock ticker '{sym}' not found in Alpha database.")

            existing_notes = str(row["notes"] or "").strip()
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            heading = (payload.title or f"Metis Note ({sym})").strip()
            entry = f"[Metis · {stamp}] {heading}\n{content}"
            combined = f"{existing_notes}\n\n{entry}".strip() if existing_notes else entry
            if len(combined) > 16000:
                combined = combined[-16000:]

            aconn.execute("UPDATE stocks SET notes = ? WHERE UPPER(symbol) = ?", (combined, sym))
            aconn.commit()
            return {"ok": True, "target": "stock_notes", "symbol": str(row["symbol"]), "notes": combined}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/local-audio")
def metis_local_audio(payload: MetisLocalAudioRequest):
    """Process private microphone WAV audio 100% locally via Gemma 4 E4B (chat or offline voice memo)."""
    mode = (payload.mode or "chat").strip().lower()
    if mode not in ("chat", "memo"):
        raise HTTPException(status_code=400, detail="mode must be 'chat' or 'memo'.")

    raw_b64 = (payload.audio_wav_b64 or "").strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1].strip()
    if not raw_b64:
        raise HTTPException(status_code=400, detail="audio_wav_b64 is required.")

    try:
        wav_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 WAV audio: {exc}") from exc

    if len(wav_bytes) < 64:
        raise HTTPException(status_code=400, detail="Audio clip is too short.")
    if len(wav_bytes) > 12_000_000:
        raise HTTPException(status_code=400, detail="Audio clip exceeds 12 MB limit.")

    conn = get_connection()
    try:
        if mode == "memo":
            prompt = (
                "Listen carefully to this private voice memo and organize it into an offline Metis memory.\n"
                "Return strict JSON with exact keys:\n"
                '{\n'
                '  "transcript": "<verbatim transcript of what was spoken>",\n'
                '  "title": "<concise 3-7 word memo title>",\n'
                '  "summary": "<clear, self-contained note capturing every key detail>",\n'
                '  "category": "preference|investing_rule|retirement|goal|gaming|project|note"\n'
                '}'
            )
            parsed, audio_model = call_local_audio_json(
                conn, prompt, wav_bytes, audio_format="wav", temperature=0.15, timeout=90
            )
            transcript = str(parsed.get("transcript") or parsed.get("summary") or "").strip()
            if not transcript:
                raise ValueError("Could not transcribe speech from audio clip.")
            memo_title = str(parsed.get("title") or "").strip()[:120] or "Offline Voice Memo"
            memo_body = str(parsed.get("summary") or transcript).strip()[:2000]
            parsed_cat = str(parsed.get("category") or "note").strip().lower()
            valid_cats = {"preference", "investing_rule", "retirement", "goal", "gaming", "project", "note"}
            if parsed_cat not in valid_cats:
                parsed_cat = "note"
            eff_cat = (payload.category or "").strip().lower() or parsed_cat
            memory = create_memory(
                conn,
                category=eff_cat,
                title=memo_title,
                content=memo_body,
                importance=3,
                pinned=True,
                source="local_audio",
            )
            return {
                "mode": "memo",
                "transcript": transcript,
                "audio_model": audio_model,
                "memory": memory,
            }

        prompt = (
            "Listen carefully to this voice message and transcribe what the speaker said verbatim.\n"
            'Return strict JSON with exact shape: {"transcript": "<verbatim transcript>"}'
        )
        parsed, audio_model = call_local_audio_json(
            conn, prompt, wav_bytes, audio_format="wav", temperature=0.1, timeout=90
        )
        transcript = str(parsed.get("transcript") or parsed.get("text") or "").strip()
        if not transcript:
            raise ValueError("Could not transcribe speech from audio clip.")
        turn_result = run_metis_turn(
            conn,
            transcript,
            thread_id=payload.thread_id,
            channel=payload.channel,
            active_context=payload.active_context,
            speed_mode=payload.speed_mode,
        )
        return {
            "mode": "chat",
            "transcript": transcript,
            "audio_model": audio_model,
            "chat": turn_result,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/threads")
def metis_list_threads():
    conn = get_connection()
    try:
        return {"threads": list_core_agent_threads(conn, "metis")}
    finally:
        conn.close()


@router.get("/threads/{thread_id}")
def metis_get_thread(thread_id: int):
    conn = get_connection()
    try:
        return get_core_agent_thread(conn, "metis", thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/threads/{thread_id}")
def metis_delete_thread(thread_id: int):
    conn = get_connection()
    try:
        ok = delete_core_agent_thread(conn, "metis", thread_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Thread not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.get("/memories")
def metis_list_memories(category: Optional[str] = Query(default=None), query: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        return {"memories": list_memories(conn, category=category, query=query, limit=100)}
    finally:
        conn.close()


@router.post("/memories")
def metis_create_memory(payload: MetisMemoryRequest):
    conn = get_connection()
    try:
        return create_memory(
            conn,
            category=payload.category,
            title=payload.title,
            content=payload.content,
            importance=payload.importance,
            pinned=payload.pinned,
            source="user",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/memories/{memory_id}")
def metis_update_memory(memory_id: int, payload: MetisMemoryUpdate):
    conn = get_connection()
    try:
        return update_memory(
            conn,
            memory_id,
            category=payload.category,
            title=payload.title,
            content=payload.content,
            importance=payload.importance,
            pinned=payload.pinned,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/memories/{memory_id}")
def metis_delete_memory(memory_id: int):
    conn = get_connection()
    try:
        ok = delete_memory(conn, memory_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Memory not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.get("/tasks")
def metis_list_tasks(
    status: str = Query(default="all"),
    app_tag: Optional[str] = Query(default=None),
    limit: int = Query(default=80, ge=1, le=200),
):
    conn = get_connection()
    try:
        items = list_tasks(conn, status=status, app_tag=app_tag, limit=limit)
        return {"tasks": items, "summary": get_task_rollup_summary(conn)}
    finally:
        conn.close()


@router.post("/tasks")
def metis_create_task(payload: MetisTaskCreateRequest):
    conn = get_connection()
    try:
        task = create_task(
            conn,
            title=payload.title,
            notes=payload.notes,
            due_at=payload.due_at,
            priority=payload.priority,
            app_tag=payload.app_tag,
            recurrence=payload.recurrence,
            pinned_today=payload.pinned_today,
            source=payload.source or "user",
        )
        push_ui_command({"type": "tasks_changed", "action": "created", "task": task})
        return {"task": task}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/tasks/{task_id}")
def metis_update_task(task_id: int, payload: MetisTaskUpdateRequest):
    conn = get_connection()
    try:
        due_arg: Any = _TASK_UNSET
        if payload.clear_due_at:
            due_arg = None
        elif payload.due_at is not None:
            due_arg = payload.due_at
        task = update_task(
            conn,
            task_id,
            title=payload.title,
            notes=payload.notes,
            status=payload.status,
            due_at=due_arg,
            priority=payload.priority,
            app_tag=payload.app_tag,
            recurrence=payload.recurrence,
            pinned_today=payload.pinned_today,
        )
        push_ui_command({"type": "tasks_changed", "action": "updated", "task": task})
        return {"task": task}
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg)
    finally:
        conn.close()


@router.get("/phrases")
def metis_list_phrases(app_scope: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        return {"phrases": list_phrases(conn, app_scope=app_scope)}
    finally:
        conn.close()


@router.post("/phrases")
def metis_create_phrase(payload: MetisPhraseCreateRequest):
    conn = get_connection()
    try:
        phrase = create_phrase(
            conn,
            label=payload.label,
            prompt=payload.prompt,
            app_scope=payload.app_scope,
            sort_order=payload.sort_order,
        )
        return {"phrase": phrase}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/phrases/{phrase_id}")
def metis_update_phrase(phrase_id: int, payload: MetisPhraseUpdateRequest):
    conn = get_connection()
    try:
        phrase = update_phrase(
            conn,
            phrase_id,
            label=payload.label,
            prompt=payload.prompt,
            app_scope=payload.app_scope,
            sort_order=payload.sort_order,
        )
        return {"phrase": phrase}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/phrases/{phrase_id}")
def metis_delete_phrase(phrase_id: int):
    conn = get_connection()
    try:
        ok = delete_phrase(conn, phrase_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Phrase not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/tasks/{task_id}/snooze")
def metis_snooze_task(task_id: int, payload: Optional[MetisTaskSnoozeRequest] = None):
    conn = get_connection()
    try:
        preset = payload.preset_or_due if payload else "1h"
        task = snooze_task(conn, task_id, preset)
        push_ui_command({"type": "tasks_changed", "action": "snoozed", "task": task})
        return {"task": task}
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg)
    finally:
        conn.close()


@router.post("/tasks/bulk")
def metis_bulk_triage_tasks(payload: MetisTaskBulkRequest):
    conn = get_connection()
    try:
        res = bulk_triage_tasks(conn, payload.action)
        push_ui_command({"type": "tasks_changed", "action": payload.action})
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/tasks/{task_id}")
def metis_delete_task(task_id: int):
    conn = get_connection()
    try:
        ok = delete_task(conn, task_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Task not found.")
        push_ui_command({"type": "tasks_changed", "action": "deleted", "deleted_id": task_id})
        return {"ok": True}
    finally:
        conn.close()


@router.post("/actions/{action_id}/resolve")
def metis_resolve_action(action_id: int, payload: MetisActionResolveRequest):
    conn = get_connection()
    try:
        if not is_alpha_unlocked_in_context():
            row = conn.execute(
                "SELECT action_type FROM metis_pending_actions WHERE id = ?",
                (action_id,),
            ).fetchone()
            if row and row["action_type"] in ALPHA_LOCKED_ACTION_TYPES:
                raise HTTPException(status_code=423, detail="Alpha is locked. Unlock Alpha with your PIN first.")
        return resolve_metis_pending_action(
            conn,
            action_id,
            approve=payload.approve,
            via_ui_or_telegram=True,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/nudges/read")
def metis_mark_nudges_read(payload: Optional[MetisNudgesReadRequest] = None):
    conn = get_connection()
    try:
        cnt = mark_nudges_read(conn, payload.nudge_ids if payload else None)
        return {"ok": True, "marked": cnt}
    finally:
        conn.close()


@router.post("/nudges/dismiss")
def metis_dismiss_nudges(payload: Optional[MetisNudgesDismissRequest] = None):
    conn = get_connection()
    try:
        cnt = dismiss_nudges(
            conn,
            nudge_ids=payload.nudge_ids if payload else None,
            read_only=bool(payload.read_only) if payload else False,
        )
        return {"ok": True, "dismissed": cnt}
    finally:
        conn.close()


@router.delete("/nudges/{nudge_id}")
def metis_dismiss_single_nudge(nudge_id: int):
    conn = get_connection()
    try:
        cnt = dismiss_nudges(conn, nudge_ids=[nudge_id])
        return {"ok": True, "dismissed": cnt}
    finally:
        conn.close()


@router.post("/nudges/{nudge_id}/snooze")
def metis_snooze_single_nudge(nudge_id: int, payload: Optional[MetisNudgeSnoozeRequest] = None):
    conn = get_connection()
    try:
        preset = payload.preset_or_due if payload else "1h"
        res = snooze_nudge(conn, nudge_id, preset)
        push_ui_command({"type": "tasks_changed", "action": "snoozed", "task": res.get("task")})
        return {"ok": True, **res}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/timer")
def metis_get_timer():
    conn = get_connection()
    try:
        timer, _ = check_and_notify_desk_timer_completion(conn)
        return timer
    finally:
        conn.close()


@router.post("/timer")
def metis_control_timer(payload: MetisTimerControlRequest):
    conn = get_connection()
    try:
        act = (payload.action or "status").strip().lower()
        timer = control_desk_timer(
            conn,
            action=act,
            minutes=payload.minutes,
            seconds=payload.seconds,
            label=payload.label,
            muted=payload.muted,
            emit_ui_command=False,
        )
        if act == "complete":
            timer, _ = check_and_notify_desk_timer_completion(conn)
        if payload.emit_ui_command and act not in ("status",):
            push_ui_command({"type": "desk_timer", "timer": timer})
        return {"ok": True, "timer": timer}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/desk-pad")
def metis_get_desk_pad():
    conn = get_connection()
    try:
        return get_desk_pad(conn)
    finally:
        conn.close()


@router.post("/desk-pad")
def metis_manage_desk_pad(payload: MetisDeskPadRequest):
    conn = get_connection()
    try:
        act = (payload.action or "read").strip().lower()
        pad = manage_desk_pad(
            conn,
            action=act,
            content=payload.content,
            updated_by=payload.updated_by,
            emit_ui_command=False,
        )
        if payload.emit_ui_command and act not in ("read", "get", "status"):
            push_ui_command({"type": "desk_pad", "pad": pad})
        return {"ok": True, "pad": pad}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/briefing/run")
def metis_run_briefing(
    brief_type: Optional[str] = Query(default=None),
    payload: Optional[MetisBriefingRunRequest] = None,
):
    if not is_alpha_unlocked_in_context():
        raise HTTPException(status_code=423, detail="Alpha is locked. Unlock Alpha with your PIN first.")
    conn = get_connection()
    try:
        chosen_type = brief_type or (payload.brief_type if payload else None)
        return run_metis_proactive_pulse(conn, force_brief=True, brief_type=chosen_type)
    finally:
        conn.close()


@router.post("/arcade/action")
def metis_arcade_action(payload: MetisArcadeRequest):
    conn = get_connection()
    try:
        return run_metis_arcade_action(
            conn,
            action=payload.action,
            mode=payload.mode,
            topic=payload.topic,
            user_input=payload.user_input,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/gmail/auth-url")
def metis_gmail_auth_url(request: Request):
    conn = get_connection()
    try:
        redirect_uri = _build_gmail_redirect_uri(request)
        return build_gmail_auth_url(conn, redirect_uri)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/gmail/callback", name="metis_gmail_oauth_callback")
def metis_gmail_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
    if error:
        return _oauth_callback_html(False, f"Google authorization declined: {error}")
    if not code or not state:
        return _oauth_callback_html(False, "Missing authorization code or state parameter.")
    conn = get_connection()
    try:
        res = complete_gmail_oauth_callback(
            conn,
            code=code,
            state=state,
            redirect_uri=_build_gmail_redirect_uri(request),
        )
        return _oauth_callback_html(
            True,
            "Your Gmail account is now connected to Metis.",
            res.get("gmail_address") or "",
        )
    except Exception as exc:
        return _oauth_callback_html(False, str(exc))
    finally:
        conn.close()


@router.post("/gmail/test")
def metis_gmail_test():
    conn = get_connection()
    try:
        return test_gmail_connection(conn)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gmail test failed: {exc}")
    finally:
        conn.close()


@router.post("/gmail/disconnect")
def metis_gmail_disconnect():
    conn = get_connection()
    try:
        saved = save_metis_config(
            conn,
            {
                "gmail_enabled": False,
                "gmail_oauth_tokens": {},
                "gmail_app_password": "",
            },
        )
        return mask_metis_config(saved)
    finally:
        conn.close()


@router.post("/telegram/probe")
def metis_telegram_probe(payload: Optional[MetisTelegramProbeRequest] = None):
    conn = get_connection()
    try:
        cfg = get_metis_config(conn)
        tok = (payload.bot_token if payload and payload.bot_token else cfg.get("telegram_bot_token") or "").strip()
        if payload and payload.bot_token and payload.bot_token.strip():
            save_metis_config(conn, {"telegram_bot_token": payload.bot_token.strip()})
        return probe_telegram_bot(tok, conn=conn)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/telegram/pair")
def metis_telegram_pair():
    conn = get_connection()
    try:
        return pair_latest_telegram_chat(conn)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/telegram/test")
def metis_telegram_test(payload: Optional[MetisTelegramTestRequest] = None):
    conn = get_connection()
    try:
        msg = (payload.message if payload and payload.message else "Metis test ping from Credenza!").strip()
        res = send_telegram_push(conn, msg, silent=False)
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=str(res.get("skipped") or "Could not send Telegram test"))
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
