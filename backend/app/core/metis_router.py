from __future__ import annotations

import base64
from datetime import datetime, timezone
import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .agent_runtime import delete_core_agent_thread, get_core_agent_thread, list_core_agent_threads
from .alpha_lock import (
    ALPHA_LOCKED_ACTION_TYPES,
    ALPHA_LOCKED_MEMORY_CATEGORIES,
    ALPHA_LOCKED_NUDGE_CATEGORIES,
    is_alpha_unlocked_for_cookie,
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
    is_manual_sleep_active,
    link_nudge_thread,
    list_memories,
    list_memory_history,
    list_nudges,
    list_pending_actions,
    manage_desk_pad,
    mark_nudges_read,
    mask_metis_config,
    public_game_view,
    set_metis_manual_sleep,
    push_ui_command,
    save_metis_config,
    update_memory,
)
from .metis_gmail import (
    build_gmail_auth_url,
    complete_gmail_oauth_callback,
    test_gmail_connection,
)
from .metis_listen import (
    delete_live_transcript_pin,
    get_listen_status,
    list_live_transcript_pins,
    pin_live_transcript,
    transcribe_audio_chunk_wav,
)
from .metis_nooner import (
    deliver_nooner_to_telegram,
    ensure_nooner_audio,
    generate_nooner_edition,
    get_latest_nooner_payload,
    get_nooner_edition,
    mark_nooner_played,
)
from .metis_debate import (
    continue_debate,
    delete_saved_debate,
    get_debate_launchers,
    get_saved_debate,
    list_saved_debates,
    save_debate,
    save_verdict_to_memory,
    send_verdict_to_telegram,
    start_debate,
    verdict_debate,
)
from .metis_mood import (
    evaluate_mood_heartbeat,
    get_mood_state,
    select_ambient_mood,
)
from .metis_mnemosyne import (
    build_morning_huddle,
    build_resume_digest,
    create_decision,
    create_handoff,
    delete_decision,
    delete_dream,
    delete_handoff,
    evaluate_playbook_pushback,
    get_mnemosyne_overview,
    record_activity,
    resolve_decision,
    run_evening_closeout,
    run_metis_dream,
)
from .metis_shows import (
    SHOW_CATALOG,
    deliver_show_to_telegram,
    ensure_show_audio,
    generate_show_edition,
    get_latest_show_payload,
    get_show_edition,
    mark_show_played,
)
from .metis_cowatch import analyze_cowatch_chunk
from .metis_telegram import (
    pair_latest_telegram_chat,
    probe_telegram_bot,
    send_telegram_push,
)
from .scheduler import notify_scheduler_wakeup

router = APIRouter(prefix="/api/metis", tags=["metis"])


class MetisSleepRequest(BaseModel):
    sleeping: bool = True
    until_hour_et: int = 7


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
    quiet_hours_flash_mode: Optional[str] = None
    proactive_morning_brief: Optional[bool] = None
    morning_brief_hour: Optional[int] = None
    proactive_nooner: Optional[bool] = None
    nooner_hour: Optional[int] = None
    nooner_telegram_voice: Optional[bool] = None
    proactive_nightcap: Optional[bool] = None
    nightcap_hour: Optional[int] = None
    proactive_weekend_shows: Optional[bool] = None
    proactive_close_wrap: Optional[bool] = None
    close_wrap_hour: Optional[int] = None
    proactive_prebuy_alerts: Optional[bool] = None
    proactive_holding_alerts: Optional[bool] = None
    proactive_sports_alerts: Optional[bool] = None
    proactive_email_morning_digest: Optional[bool] = None
    telegram_nudge_filter: Optional[str] = None
    reply_style: Optional[str] = None
    web_search_enabled: Optional[bool] = None
    tts_engine: Optional[str] = None
    orpheus_url: Optional[str] = None
    orpheus_voice: Optional[str] = None
    tts_voice: Optional[str] = None
    tts_speed: Optional[float] = None
    tts_auto_speak: Optional[bool] = None
    auto_memory_enabled: Optional[bool] = None
    avatar_mode: Optional[str] = None
    ambient_mood: Optional[str] = None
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
    entity_tags: Optional[str] = ""
    review_at: Optional[str] = None


class MetisMemoryUpdate(BaseModel):
    category: Optional[str] = None
    title: Optional[str] = None
    content: Optional[str] = None
    importance: Optional[int] = Field(default=None, ge=1, le=5)
    pinned: Optional[bool] = None
    entity_tags: Optional[str] = None
    review_at: Optional[str] = None


class MetisTtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    voice: Optional[str] = None
    speed: Optional[float] = Field(default=None, ge=0.75, le=1.35)
    engine: Optional[str] = None
    orpheus_url: Optional[str] = None
    orpheus_voice: Optional[str] = None


class MetisOrpheusProbeRequest(BaseModel):
    url: Optional[str] = None


class MetisMemoryConsolidateRequest(BaseModel):
    force: bool = False
    max_messages: int = Field(default=40, ge=5, le=80)


class MetisDecisionReviewRequest(BaseModel):
    next_review_at: Optional[str] = None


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
    approve_pending_memory,
    create_phrase,
    create_task,
    delete_phrase,
    delete_task,
    dismiss_pending_memory,
    get_task_rollup_summary,
    list_due_decision_memories,
    list_pending_memories,
    list_phrases,
    list_tasks,
    mark_decision_reviewed,
    push_ui_command,
    snooze_nudge,
    snooze_task,
    update_phrase,
    update_task,
)
from .metis_memory import consolidate_metis_memories
from .metis_tts import (
    DEFAULT_ORPHEUS_URL,
    DEFAULT_ORPHEUS_VOICE,
    DEFAULT_TTS_VOICE,
    get_tts_status,
    probe_orpheus_endpoint,
    synthesize_metis_speech_with_meta,
)

_VRM_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "metis_avatar"
_VRM_PATH = _VRM_DIR / "custom.vrm"
_VRM_MAX_BYTES = 60 * 1024 * 1024


def _vrm_status_payload() -> Dict[str, Any]:
    if _VRM_PATH.is_file():
        return {
            "has_custom_vrm": True,
            "size_bytes": _VRM_PATH.stat().st_size,
            "url": "/api/metis/avatar/vrm",
        }
    return {"has_custom_vrm": False, "size_bytes": 0, "url": None}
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
        memories = list_memories(conn, status="active", limit=60)
        pending_memories = list_pending_memories(conn, limit=30)
        due_decisions = list_due_decision_memories(conn, limit=10)
        if not is_alpha_unlocked_in_context():
            memories = [m for m in memories if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
            pending_memories = [m for m in pending_memories if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
            due_decisions = [d for d in due_decisions if d.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
        tasks = list_tasks(conn, status="all", limit=80)
        phrases = list_phrases(conn)
        active_game = public_game_view(get_active_game_session(conn))
        mood_state = get_mood_state(conn)
        return {
            "config": mask_metis_config(cfg),
            "ambient_mood": mood_state["mood"],
            "latest_mood_drop": mood_state["latest"],
            "in_quiet_hours": is_in_quiet_hours(cfg),
            "manual_sleeping": is_manual_sleep_active(cfg),
            "sleep_until": str(cfg.get("sleep_until") or ""),
            "timer": timer,
            "desk_pad": get_desk_pad(conn),
            "pending_actions": pending,
            "pending_count": len(pending),
            "nudges": nudges,
            "unread_nudge_count": sum(1 for n in nudges if not n["read"]),
            "memories": memories,
            "pending_memories": pending_memories,
            "pending_memory_count": len(pending_memories),
            "due_decisions": due_decisions,
            "tts_status": get_tts_status(),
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


@router.post("/sleep")
def toggle_metis_sleep(payload: MetisSleepRequest):
    conn = get_connection()
    try:
        return set_metis_manual_sleep(
            conn,
            sleeping=bool(payload.sleeping),
            until_hour_et=max(0, min(23, int(payload.until_hour_et))),
        )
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
        if "ambient_mood" in patch:
            mood_st = get_mood_state(conn)
            push_ui_command(
                {
                    "type": "mood_changed",
                    "mood": mood_st["mood"],
                    "latest": mood_st.get("latest"),
                }
            )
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


@router.get("/tts/voices")
def metis_tts_voices():
    return get_tts_status()


@router.post("/tts/orpheus/probe")
def metis_orpheus_probe(payload: MetisOrpheusProbeRequest):
    conn = get_connection()
    try:
        cfg = get_metis_config(conn)
        url = (payload.url if payload.url is not None else str(cfg.get("orpheus_url") or DEFAULT_ORPHEUS_URL)).strip()
    finally:
        conn.close()
    try:
        return probe_orpheus_endpoint(url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/tts")
def metis_tts_synthesize(payload: MetisTtsRequest):
    conn = get_connection()
    try:
        cfg = get_metis_config(conn)
        voice = payload.voice or str(cfg.get("tts_voice") or DEFAULT_TTS_VOICE)
        speed = payload.speed if payload.speed is not None else float(cfg.get("tts_speed") or 1.0)
        engine = payload.engine or str(cfg.get("tts_engine") or "auto")
        orpheus_url = (
            payload.orpheus_url
            if payload.orpheus_url is not None
            else str(cfg.get("orpheus_url") or "")
        )
        orpheus_voice = payload.orpheus_voice or str(cfg.get("orpheus_voice") or DEFAULT_ORPHEUS_VOICE)
    finally:
        conn.close()
    try:
        wav_bytes, used_engine = synthesize_metis_speech_with_meta(
            payload.text,
            voice=voice,
            speed=speed,
            engine=engine,
            orpheus_url=orpheus_url,
            orpheus_voice=orpheus_voice,
        )
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"X-Metis-TTS-Engine": used_engine},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/avatar/vrm/status")
def metis_avatar_vrm_status():
    return _vrm_status_payload()


@router.get("/avatar/vrm")
def metis_avatar_vrm_get():
    if not _VRM_PATH.is_file():
        raise HTTPException(status_code=404, detail="No custom VRM avatar uploaded.")
    return FileResponse(path=str(_VRM_PATH), media_type="model/gltf-binary", filename="custom.vrm")


@router.post("/avatar/vrm")
async def metis_avatar_vrm_upload(file: UploadFile = File(...)):
    name = (file.filename or "").lower()
    if not name.endswith((".vrm", ".glb")):
        raise HTTPException(status_code=400, detail="Only .vrm or .glb files are supported.")
    data = await file.read(_VRM_MAX_BYTES + 1)
    if len(data) > _VRM_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Avatar file exceeds 60 MB limit.")
    if len(data) < 12 or data[:4] != b"glTF":
        raise HTTPException(status_code=400, detail="Invalid file header (expected binary glTF/VRM).")
    _VRM_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = _VRM_DIR / "custom.vrm.tmp"
    tmp_path.write_bytes(data)
    tmp_path.replace(_VRM_PATH)
    return _vrm_status_payload()


@router.delete("/avatar/vrm")
def metis_avatar_vrm_delete():
    if _VRM_PATH.is_file():
        _VRM_PATH.unlink()
    return _vrm_status_payload()


@router.get("/memories")
def metis_list_memories(category: Optional[str] = Query(default=None), query: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        memories = list_memories(conn, category=category, query=query, status="active", limit=100)
        pending_memories = list_pending_memories(conn, limit=30)
        due_decisions = list_due_decision_memories(conn, limit=10)
        if not is_alpha_unlocked_in_context():
            memories = [m for m in memories if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
            pending_memories = [m for m in pending_memories if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
            due_decisions = [d for d in due_decisions if d.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
        return {
            "memories": memories,
            "pending_memories": pending_memories,
            "due_decisions": due_decisions,
        }
    finally:
        conn.close()


@router.post("/memories/consolidate")
def metis_consolidate_memories(payload: MetisMemoryConsolidateRequest):
    conn = get_connection()
    try:
        return consolidate_metis_memories(
            conn,
            force=payload.force,
            max_messages=payload.max_messages,
        )
    finally:
        conn.close()


@router.post("/memories/{memory_id}/approve")
def metis_approve_memory(memory_id: int, payload: Optional[MetisMemoryUpdate] = None):
    conn = get_connection()
    try:
        p = payload or MetisMemoryUpdate()
        return approve_pending_memory(
            conn,
            memory_id,
            title=p.title,
            content=p.content,
            category=p.category,
            importance=p.importance,
            pinned=p.pinned,
            entity_tags=p.entity_tags,
            review_at=p.review_at,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/memories/{memory_id}/dismiss")
def metis_dismiss_memory(memory_id: int):
    conn = get_connection()
    try:
        return dismiss_pending_memory(conn, memory_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/memories/{memory_id}/reviewed")
def metis_mark_decision_reviewed(memory_id: int, payload: Optional[MetisDecisionReviewRequest] = None):
    conn = get_connection()
    try:
        next_rev = payload.next_review_at if payload else None
        return mark_decision_reviewed(conn, memory_id, next_review_at=next_rev)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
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
            entity_tags=payload.entity_tags or "",
            review_at=payload.review_at,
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
            entity_tags=payload.entity_tags,
            review_at=payload.review_at,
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


class _NudgeFeedbackBody(BaseModel):
    rating: int


class _SparkGenerateBody(BaseModel):
    flavor: Optional[str] = None


@router.post("/nudges/{nudge_id}/feedback")
def metis_nudge_feedback(nudge_id: int, payload: _NudgeFeedbackBody):
    from .metis_sparks import record_nudge_feedback

    conn = get_connection()
    try:
        res = record_nudge_feedback(conn, nudge_id, int(payload.rating))
        return {"ok": True, **res}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/sparks/prefs")
def metis_get_spark_prefs():
    from .metis_sparks import get_spark_prefs

    conn = get_connection()
    try:
        return {"prefs": get_spark_prefs(conn)}
    finally:
        conn.close()


@router.post("/sparks/generate")
def metis_generate_spark(payload: Optional[_SparkGenerateBody] = None):
    from datetime import datetime, timezone
    import time as _t
    from .metis_sparks import _et_now, generate_spark_nudge, get_spark_prefs

    conn = get_connection()
    try:
        et = _et_now(datetime.now(timezone.utc))
        dedup = f"spark:{et.date().isoformat()}:manual:{int(_t.time() * 1000)}"
        nudge = generate_spark_nudge(
            conn,
            dedup_key=dedup,
            flavor=(payload.flavor if payload else None),
        )
        return {"ok": bool(nudge), "nudge": nudge, "prefs": get_spark_prefs(conn)}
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


class MetisDeskPadNoteSaveRequest(BaseModel):
    title: str = ""
    content: str = ""
    note_id: Optional[int] = None
    clear_pad: bool = False


@router.get("/desk-pad/notes")
def metis_list_desk_pad_notes(q: str = "", limit: int = 40):
    from .metis_desk_pad_notes import list_desk_pad_notes

    conn = get_connection()
    try:
        return {"notes": list_desk_pad_notes(conn, query=q, limit=limit)}
    finally:
        conn.close()


@router.post("/desk-pad/notes")
def metis_save_desk_pad_note(payload: MetisDeskPadNoteSaveRequest):
    from .metis_desk_pad_notes import save_desk_pad_note

    conn = get_connection()
    try:
        content = payload.content if (payload.content or "").strip() else str(get_desk_pad(conn).get("content") or "")
        note = save_desk_pad_note(
            conn,
            title=payload.title,
            content=content,
            note_id=payload.note_id,
        )
        cleared_pad = None
        if payload.clear_pad:
            cleared_pad = manage_desk_pad(
                conn,
                action="clear",
                updated_by="user",
                emit_ui_command=False,
            )
            push_ui_command({"type": "desk_pad", "pad": cleared_pad})
        return {"ok": True, "note": note, "pad": cleared_pad}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/desk-pad/notes/{note_id}")
def metis_delete_desk_pad_note(note_id: int):
    from .metis_desk_pad_notes import delete_desk_pad_note

    conn = get_connection()
    try:
        deleted = delete_desk_pad_note(conn, note_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Saved note not found.")
        return {"ok": True, "deleted": True}
    finally:
        conn.close()


class MetisListenTranscribeRequest(BaseModel):
    audio_wav_b64: str


class MetisListenPinRequest(BaseModel):
    title: str = ""
    source_label: str = ""
    transcript: str
    edition_date: Optional[str] = None


@router.get("/listen/status")
def metis_listen_status():
    return get_listen_status()


@router.post("/listen/transcribe")
def metis_listen_transcribe(payload: MetisListenTranscribeRequest):
    raw_b64 = (payload.audio_wav_b64 or "").strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1].strip()
    if not raw_b64:
        raise HTTPException(status_code=400, detail="audio_wav_b64 is required.")
    try:
        wav_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 WAV audio: {exc}") from exc
    if len(wav_bytes) > 4_000_000:
        raise HTTPException(status_code=413, detail="Audio chunk exceeds 4 MB limit.")
    try:
        return transcribe_audio_chunk_wav(wav_bytes)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/listen/pins")
def metis_listen_list_pins(edition_date: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        return {"pins": list_live_transcript_pins(conn, edition_date=edition_date)}
    finally:
        conn.close()


@router.post("/listen/pins")
def metis_listen_create_pin(payload: MetisListenPinRequest):
    conn = get_connection()
    try:
        return pin_live_transcript(
            conn,
            title=payload.title,
            source_label=payload.source_label,
            transcript=payload.transcript,
            edition_date=payload.edition_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/listen/pins/{pin_id}")
def metis_listen_delete_pin(pin_id: int):
    conn = get_connection()
    try:
        ok = delete_live_transcript_pin(conn, pin_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Transcript pin not found.")
        return {"ok": True}
    finally:
        conn.close()


class MetisNoonerGenerateRequest(BaseModel):
    force: bool = False
    deliver_telegram: bool = False
    synthesize_audio: bool = True


@router.get("/nooner/latest")
def metis_nooner_latest():
    conn = get_connection()
    try:
        return get_latest_nooner_payload(conn)
    finally:
        conn.close()


@router.post("/nooner/generate")
def metis_nooner_generate(payload: Optional[MetisNoonerGenerateRequest] = None):
    body = payload or MetisNoonerGenerateRequest()
    conn = get_connection()
    try:
        edition = generate_nooner_edition(
            conn,
            force=bool(body.force),
            deliver_telegram=bool(body.deliver_telegram),
            synthesize_audio=bool(body.synthesize_audio),
        )
        return {"edition": edition, **get_latest_nooner_payload(conn)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/nooner/{edition_date}")
def metis_nooner_get(edition_date: str):
    conn = get_connection()
    try:
        edition = get_nooner_edition(conn, edition_date)
        if not edition:
            raise HTTPException(status_code=404, detail=f"No Nooner edition found for {edition_date}.")
        return edition
    finally:
        conn.close()


@router.get("/nooner/{edition_date}/audio/{chapter_index}")
def metis_nooner_audio(edition_date: str, chapter_index: str):
    conn = get_connection()
    try:
        idx_arg: Optional[int] = None
        if str(chapter_index).strip().lower() != "full":
            try:
                idx_arg = int(chapter_index)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="chapter_index must be an integer or 'full'.") from exc
        wav_bytes, used_engine, dur = ensure_nooner_audio(conn, edition_date, chapter_index=idx_arg)
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={
                "X-Metis-TTS-Engine": used_engine,
                "X-Metis-Audio-Duration": str(dur),
                "Cache-Control": "no-store",
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    finally:
        conn.close()


@router.post("/nooner/{edition_date}/played")
def metis_nooner_mark_played(edition_date: str):
    conn = get_connection()
    try:
        edition = mark_nooner_played(conn, edition_date)
        if not edition:
            raise HTTPException(status_code=404, detail=f"No Nooner edition found for {edition_date}.")
        return {"edition": edition, **get_latest_nooner_payload(conn)}
    finally:
        conn.close()


@router.post("/nooner/{edition_date}/send-telegram")
def metis_nooner_send_telegram(edition_date: str):
    conn = get_connection()
    try:
        edition = get_nooner_edition(conn, edition_date)
        if not edition:
            raise HTTPException(status_code=404, detail=f"No Nooner edition found for {edition_date}.")
        res = deliver_nooner_to_telegram(conn, edition, silent=False)
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=str(res.get("skipped") or "Could not deliver to Telegram."))
        return {**res, "edition": get_nooner_edition(conn, edition_date)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


class MetisDebateStartRequest(BaseModel):
    mode: str = "open"
    topic: str = ""
    symbol: Optional[str] = None
    theater: Optional[str] = None
    foil_id: Optional[str] = None
    use_web_search: bool = False


class MetisDebateContinueRequest(BaseModel):
    topic: str
    mode: str = "open"
    foil_id: Optional[str] = None
    metis_stance: str = "Constructive Case"
    opponent_stance: str = ""
    context_summary: str = ""
    history: List[Dict[str, Any]] = Field(default_factory=list)
    user_steer: str = ""


class MetisDebateVerdictRequest(BaseModel):
    topic: str
    mode: str = "open"
    foil_id: Optional[str] = None
    metis_stance: str = "Constructive Case"
    opponent_stance: str = ""
    context_summary: str = ""
    history: List[Dict[str, Any]] = Field(default_factory=list)


@router.get("/debate/launchers")
def metis_debate_launchers():
    conn = get_connection()
    try:
        return get_debate_launchers(conn)
    finally:
        conn.close()


@router.post("/debate/start")
def metis_debate_start(payload: MetisDebateStartRequest):
    conn = get_connection()
    try:
        return start_debate(
            conn,
            mode=payload.mode,
            topic=payload.topic,
            symbol=payload.symbol,
            theater=payload.theater,
            foil_id=payload.foil_id,
            use_web_search=payload.use_web_search,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Debate generation failed: {exc}")
    finally:
        conn.close()


@router.post("/debate/continue")
def metis_debate_continue(payload: MetisDebateContinueRequest):
    conn = get_connection()
    try:
        return continue_debate(
            conn,
            topic=payload.topic,
            mode=payload.mode,
            foil_id=payload.foil_id,
            metis_stance=payload.metis_stance,
            opponent_stance=payload.opponent_stance,
            context_summary=payload.context_summary,
            history=payload.history,
            user_steer=payload.user_steer,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Debate continuation failed: {exc}")
    finally:
        conn.close()


@router.post("/debate/verdict")
def metis_debate_verdict(payload: MetisDebateVerdictRequest):
    conn = get_connection()
    try:
        return verdict_debate(
            conn,
            topic=payload.topic,
            mode=payload.mode,
            foil_id=payload.foil_id,
            metis_stance=payload.metis_stance,
            opponent_stance=payload.opponent_stance,
            context_summary=payload.context_summary,
            history=payload.history,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Debate verdict failed: {exc}")
    finally:
        conn.close()


class MetisDebateSaveRequest(BaseModel):
    debate_id: Optional[int] = None
    title: str
    mode: str = "open"
    topic: str
    symbol: str = ""
    theater: str = ""
    foil_id: str = "contrarian"
    metis_stance: str = "Constructive Case"
    opponent_stance: str = ""
    turns: List[Dict[str, Any]] = Field(default_factory=list)
    verdict: Optional[Dict[str, Any]] = None
    context_summary: str = ""
    sources: List[str] = Field(default_factory=list)
    model_used: str = ""


class MetisDebateVerdictMemoryRequest(BaseModel):
    debate_id: Optional[int] = None
    title: str
    topic: str
    mode: str = "open"
    foil_name: str = "Opponent"
    verdict: Dict[str, Any]


class MetisDebateVerdictTelegramRequest(BaseModel):
    debate_id: Optional[int] = None
    title: str
    topic: str
    foil_name: str = "Opponent"
    metis_stance: str = "Constructive Case"
    opponent_stance: str = "Counterpoint"
    verdict: Dict[str, Any]


@router.get("/debate/saved")
def metis_debate_saved_list(limit: int = Query(default=30, ge=1, le=100)):
    conn = get_connection()
    try:
        return {"debates": list_saved_debates(conn, limit=limit)}
    finally:
        conn.close()


@router.get("/debate/saved/{debate_id}")
def metis_debate_saved_get(debate_id: int):
    conn = get_connection()
    try:
        item = get_saved_debate(conn, debate_id)
        if not item:
            raise HTTPException(status_code=404, detail="Saved debate not found.")
        return item
    finally:
        conn.close()


@router.post("/debate/saved")
def metis_debate_saved_upsert(payload: MetisDebateSaveRequest):
    conn = get_connection()
    try:
        item = save_debate(
            conn,
            debate_id=payload.debate_id,
            title=payload.title,
            mode=payload.mode,
            topic=payload.topic,
            symbol=payload.symbol,
            theater=payload.theater,
            foil_id=payload.foil_id,
            metis_stance=payload.metis_stance,
            opponent_stance=payload.opponent_stance,
            turns=payload.turns,
            verdict=payload.verdict,
            context_summary=payload.context_summary,
            sources=payload.sources,
            model_used=payload.model_used,
        )
        return {"debate": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/debate/saved/{debate_id}")
def metis_debate_saved_delete(debate_id: int):
    conn = get_connection()
    try:
        ok = delete_saved_debate(conn, debate_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Saved debate not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/debate/verdict/save-memory")
def metis_debate_verdict_save_memory(payload: MetisDebateVerdictMemoryRequest):
    conn = get_connection()
    try:
        return save_verdict_to_memory(
            conn,
            debate_id=payload.debate_id,
            title=payload.title,
            topic=payload.topic,
            mode=payload.mode,
            foil_name=payload.foil_name,
            verdict=payload.verdict,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/debate/verdict/send-telegram")
def metis_debate_verdict_send_telegram(payload: MetisDebateVerdictTelegramRequest):
    conn = get_connection()
    try:
        res = send_verdict_to_telegram(
            conn,
            debate_id=payload.debate_id,
            title=payload.title,
            topic=payload.topic,
            foil_name=payload.foil_name,
            metis_stance=payload.metis_stance,
            opponent_stance=payload.opponent_stance,
            verdict=payload.verdict,
        )
        if not res.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=str(res.get("skipped") or "Could not send verdict to Telegram."),
            )
        return res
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


class MetisMoodSelectRequest(BaseModel):
    mood: str


class MetisMoodHeartbeatRequest(BaseModel):
    force: bool = False
    track_hint: Optional[Dict[str, Any]] = None


@router.get("/mood/state")
def metis_mood_state():
    conn = get_connection()
    try:
        return get_mood_state(conn)
    finally:
        conn.close()


@router.post("/mood/select")
def metis_mood_select(payload: MetisMoodSelectRequest):
    conn = get_connection()
    try:
        res = select_ambient_mood(conn, payload.mood)
        push_ui_command(
            {
                "type": "mood_changed",
                "mood": res["mood"],
                "latest": res.get("latest"),
            }
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/mood/heartbeat")
def metis_mood_heartbeat(payload: Optional[MetisMoodHeartbeatRequest] = None):
    conn = get_connection()
    try:
        res = evaluate_mood_heartbeat(
            conn,
            force=bool(payload.force) if payload else False,
            track_hint=(payload.track_hint if payload else None),
        )
        if res.get("dropped") and res.get("drop"):
            push_ui_command(
                {
                    "type": "mood_drop",
                    "mood": res.get("mood"),
                    "drop": res.get("drop"),
                }
            )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


class MetisShowGenerateRequest(BaseModel):
    foil_id: Optional[str] = None
    force: bool = False
    synthesize_audio: bool = True
    deliver_telegram: bool = False


class MetisCoWatchAnalyzeRequest(BaseModel):
    chunk_text: str
    recent_transcript: str = ""
    source_label: str = ""
    seen_keys: Optional[List[str]] = None


@router.get("/shows/catalog")
def metis_shows_catalog():
    return {"shows": list(SHOW_CATALOG)}


@router.get("/shows/{show_id}/latest")
def metis_shows_latest(show_id: str):
    conn = get_connection()
    try:
        return get_latest_show_payload(conn, show_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/shows/{show_id}/generate")
def metis_shows_generate(show_id: str, payload: Optional[MetisShowGenerateRequest] = None):
    conn = get_connection()
    try:
        req = payload or MetisShowGenerateRequest()
        edition = generate_show_edition(
            conn,
            show_id,
            foil_id=req.foil_id,
            force=bool(req.force),
            synthesize_audio=bool(req.synthesize_audio),
            deliver_telegram=bool(req.deliver_telegram),
        )
        return {"edition": edition, **get_latest_show_payload(conn, show_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/shows/{show_id}/{edition_date}")
def metis_shows_get(show_id: str, edition_date: str):
    conn = get_connection()
    try:
        edition = get_show_edition(conn, show_id, edition_date)
        if not edition:
            raise HTTPException(status_code=404, detail="Show edition not found.")
        return edition
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/shows/{show_id}/{edition_date}/audio/{chapter_index}")
def metis_shows_audio(show_id: str, edition_date: str, chapter_index: str):
    conn = get_connection()
    try:
        idx_clean = str(chapter_index or "").strip().lower()
        idx_arg: Optional[int] = None if idx_clean == "full" else int(idx_clean)
        wav_bytes, used_engine, _dur = ensure_show_audio(
            conn, show_id, edition_date, chapter_index=idx_arg
        )
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"X-Metis-TTS-Engine": used_engine or "kokoro"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Show audio synthesis failed: {exc}")
    finally:
        conn.close()


@router.post("/shows/{show_id}/{edition_date}/played")
def metis_shows_mark_played(show_id: str, edition_date: str):
    conn = get_connection()
    try:
        edition = mark_show_played(conn, show_id, edition_date)
        if not edition:
            raise HTTPException(status_code=404, detail="Show edition not found.")
        return {"edition": edition, **get_latest_show_payload(conn, show_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/shows/{show_id}/{edition_date}/send-telegram")
def metis_shows_send_telegram(show_id: str, edition_date: str):
    conn = get_connection()
    try:
        edition = get_show_edition(conn, show_id, edition_date)
        if not edition:
            raise HTTPException(status_code=404, detail="Show edition not found.")
        res = deliver_show_to_telegram(conn, edition, silent=False)
        return {**res, "edition": get_show_edition(conn, show_id, edition_date)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/listen/cowatch-analyze")
def metis_listen_cowatch_analyze(payload: MetisCoWatchAnalyzeRequest):
    conn = get_connection()
    try:
        return analyze_cowatch_chunk(
            conn,
            chunk_text=payload.chunk_text,
            recent_transcript=payload.recent_transcript,
            source_label=payload.source_label,
            seen_keys=payload.seen_keys,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Mnemosyne Engine (Episodic Closeout, Async Handoffs & Grounded Dreaming)
# ---------------------------------------------------------------------------

class MnemosyneCloseoutRequest(BaseModel):
    force: bool = True


class MnemosyneHandoffCreateRequest(BaseModel):
    prompt: str
    title: str = ""
    engine: str = "local"
    source_channel: str = "studio"


class MnemosyneDreamRunRequest(BaseModel):
    force: bool = True
    temperature: float = 1.05


@router.get("/mnemosyne/overview")
def metis_mnemosyne_overview():
    conn = get_connection()
    try:
        return get_mnemosyne_overview(conn)
    finally:
        conn.close()


@router.post("/mnemosyne/closeout")
def metis_mnemosyne_closeout(payload: MnemosyneCloseoutRequest):
    conn = get_connection()
    try:
        return run_evening_closeout(conn, force=payload.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/mnemosyne/handoffs")
def metis_mnemosyne_create_handoff(payload: MnemosyneHandoffCreateRequest):
    conn = get_connection()
    try:
        handoff = create_handoff(
            conn,
            prompt=payload.prompt,
            title=payload.title,
            engine=payload.engine,
            source_channel=payload.source_channel,
            auto_start=True,
        )
        return {"ok": True, "handoff": handoff}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/mnemosyne/handoffs/{handoff_id}")
def metis_mnemosyne_delete_handoff(handoff_id: int):
    conn = get_connection()
    try:
        deleted = delete_handoff(conn, handoff_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Handoff not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/mnemosyne/dreams/run")
def metis_mnemosyne_run_dream(payload: MnemosyneDreamRunRequest):
    conn = get_connection()
    try:
        return run_metis_dream(conn, force=payload.force, temperature=payload.temperature)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/mnemosyne/dreams/{dream_id}")
def metis_mnemosyne_delete_dream(dream_id: int):
    conn = get_connection()
    try:
        deleted = delete_dream(conn, dream_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Dream not found.")
        return {"ok": True}
    finally:
        conn.close()


class MnemosyneDecisionCreateRequest(BaseModel):
    title: str
    rationale: str = ""
    source: str = "manual"
    symbol: str = ""
    target_price: Optional[float] = None
    review_days: int = 14
    review_at: Optional[str] = None
    action_hash: str = ""


class MnemosyneDecisionUpdateRequest(BaseModel):
    status: Optional[str] = None
    outcome_note: Optional[str] = None
    snooze_days: Optional[int] = None


class MnemosyneActivityRequest(BaseModel):
    app_id: str
    kind: str = "view"
    title: str
    detail: str = ""
    symbol: str = ""
    action_hash: str = ""


@router.post("/mnemosyne/decisions")
def metis_mnemosyne_create_decision(payload: MnemosyneDecisionCreateRequest):
    conn = get_connection()
    try:
        decision = create_decision(
            conn,
            title=payload.title,
            rationale=payload.rationale,
            source=payload.source,
            symbol=payload.symbol,
            target_price=payload.target_price,
            review_days=payload.review_days,
            review_at=payload.review_at,
            action_hash=payload.action_hash,
        )
        return {"ok": True, "decision": decision}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/mnemosyne/decisions/{decision_id}")
def metis_mnemosyne_update_decision(decision_id: int, payload: MnemosyneDecisionUpdateRequest):
    conn = get_connection()
    try:
        updated = resolve_decision(
            conn,
            decision_id,
            status=payload.status,
            outcome_note=payload.outcome_note,
            snooze_days=payload.snooze_days,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Decision not found.")
        return {"ok": True, "decision": updated}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/mnemosyne/decisions/{decision_id}")
def metis_mnemosyne_delete_decision(decision_id: int):
    conn = get_connection()
    try:
        deleted = delete_decision(conn, decision_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Decision not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/mnemosyne/activity")
def metis_mnemosyne_record_activity(payload: MnemosyneActivityRequest):
    conn = get_connection()
    try:
        event = record_activity(
            conn,
            app_id=payload.app_id,
            kind=payload.kind,
            title=payload.title,
            detail=payload.detail,
            symbol=payload.symbol,
            action_hash=payload.action_hash,
        )
        return {"ok": True, "recorded": event is not None, "event": event}
    finally:
        conn.close()


@router.get("/mnemosyne/resume")
def metis_mnemosyne_resume():
    conn = get_connection()
    try:
        return build_resume_digest(conn)
    finally:
        conn.close()


class MnemosynePushbackRequest(BaseModel):
    text: str
    symbol: str = ""


@router.get("/mnemosyne/huddle")
def metis_mnemosyne_huddle():
    conn = get_connection()
    try:
        return build_morning_huddle(conn)
    finally:
        conn.close()


@router.post("/mnemosyne/pushback")
def metis_mnemosyne_pushback(payload: MnemosynePushbackRequest):
    conn = get_connection()
    try:
        ctx = {"symbol": payload.symbol.strip().upper()} if payload.symbol.strip() else None
        return evaluate_playbook_pushback(conn, payload.text, active_context=ctx)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Mnemosyne v2: Sleep Stages, Bi-Temporal History, Semantic Index, Playbooks & Vault
# ---------------------------------------------------------------------------

class MnemosynePlaybookCreateRequest(BaseModel):
    name: str
    steps_markdown: str
    description: str = ""
    slug: str = ""
    engine: str = "local"


class MnemosynePlaybookUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    steps_markdown: Optional[str] = None
    engine: Optional[str] = None


class MnemosynePlaybookRunRequest(BaseModel):
    target: str = ""
    engine: Optional[str] = None


class MnemosyneVoteRequest(BaseModel):
    direction: str = "up"


@router.post("/mnemosyne/briefs/run")
def metis_mnemosyne_briefs_run(force: bool = True):
    from .metis_sleep_v2 import run_sleep_pocket_briefs

    conn = get_connection()
    try:
        return run_sleep_pocket_briefs(conn, force=force)
    finally:
        conn.close()


@router.post("/mnemosyne/nightmares/run")
def metis_mnemosyne_nightmares_run(force: bool = True):
    from .metis_sleep_v2 import run_adversarial_nightmare

    conn = get_connection()
    try:
        return run_adversarial_nightmare(conn, force=force)
    finally:
        conn.close()


@router.delete("/mnemosyne/nightmares/{nightmare_id}")
def metis_mnemosyne_nightmares_delete(nightmare_id: int):
    from .metis_sleep_v2 import delete_nightmare

    conn = get_connection()
    try:
        if not delete_nightmare(conn, nightmare_id):
            raise HTTPException(status_code=404, detail="Nightmare not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/mnemosyne/hygiene/run")
def metis_mnemosyne_hygiene_run(force: bool = True):
    from .metis_sleep_v2 import run_memory_hygiene_pass

    conn = get_connection()
    try:
        return run_memory_hygiene_pass(conn, force=force)
    finally:
        conn.close()


@router.post("/mnemosyne/hygiene/{proposal_id}/approve")
def metis_mnemosyne_hygiene_approve(proposal_id: int):
    from .metis_sleep_v2 import approve_hygiene_proposal

    conn = get_connection()
    try:
        res = approve_hygiene_proposal(conn, proposal_id)
        if not res:
            raise HTTPException(status_code=404, detail="Hygiene proposal not found.")
        return {"ok": True, "proposal": res}
    finally:
        conn.close()


@router.post("/mnemosyne/hygiene/{proposal_id}/dismiss")
def metis_mnemosyne_hygiene_dismiss(proposal_id: int):
    from .metis_sleep_v2 import dismiss_hygiene_proposal

    conn = get_connection()
    try:
        res = dismiss_hygiene_proposal(conn, proposal_id)
        if not res:
            raise HTTPException(status_code=404, detail="Hygiene proposal not found.")
        return {"ok": True, "proposal": res}
    finally:
        conn.close()


@router.get("/mnemosyne/memories/{memory_id}/history")
def metis_mnemosyne_memory_history(memory_id: int):
    conn = get_connection()
    try:
        return {"history": list_memory_history(conn, memory_id)}
    finally:
        conn.close()


@router.post("/mnemosyne/semantic/reindex")
def metis_mnemosyne_semantic_reindex():
    from .metis_semantic import reindex_all_memories

    conn = get_connection()
    try:
        return reindex_all_memories(conn)
    finally:
        conn.close()


@router.get("/mnemosyne/playbooks")
def metis_mnemosyne_playbooks_list():
    from .metis_sleep_v2 import list_playbooks

    conn = get_connection()
    try:
        return {"playbooks": list_playbooks(conn)}
    finally:
        conn.close()


@router.post("/mnemosyne/playbooks")
def metis_mnemosyne_playbooks_create(payload: MnemosynePlaybookCreateRequest):
    from .metis_sleep_v2 import create_playbook

    conn = get_connection()
    try:
        return {"ok": True, "playbook": create_playbook(conn, **payload.model_dump())}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/mnemosyne/playbooks/{playbook_id}")
def metis_mnemosyne_playbooks_update(playbook_id: int, payload: MnemosynePlaybookUpdateRequest):
    from .metis_sleep_v2 import update_playbook

    conn = get_connection()
    try:
        res = update_playbook(conn, playbook_id, **payload.model_dump())
        if not res:
            raise HTTPException(status_code=404, detail="Playbook not found.")
        return {"ok": True, "playbook": res}
    finally:
        conn.close()


@router.delete("/mnemosyne/playbooks/{playbook_id}")
def metis_mnemosyne_playbooks_delete(playbook_id: int):
    from .metis_sleep_v2 import delete_playbook

    conn = get_connection()
    try:
        if not delete_playbook(conn, playbook_id):
            raise HTTPException(status_code=404, detail="Playbook not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/mnemosyne/playbooks/{slug}/run")
def metis_mnemosyne_playbooks_run(slug: str, payload: MnemosynePlaybookRunRequest):
    from .metis_sleep_v2 import run_playbook

    conn = get_connection()
    try:
        return run_playbook(
            conn,
            slug,
            target=payload.target,
            engine=payload.engine,
            source_channel="studio",
            auto_start=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/mnemosyne/playbooks/{playbook_id}/vote")
def metis_mnemosyne_playbooks_vote(playbook_id: int, payload: MnemosyneVoteRequest):
    from .metis_sleep_v2 import vote_playbook

    conn = get_connection()
    try:
        res = vote_playbook(conn, playbook_id, payload.direction)
        if not res:
            raise HTTPException(status_code=404, detail="Playbook not found.")
        return {"ok": True, "playbook": res}
    finally:
        conn.close()


@router.post("/mnemosyne/vault/sync")
def metis_mnemosyne_vault_sync():
    from .metis_sleep_v2 import sync_mnemosyne_vault

    conn = get_connection()
    try:
        return sync_mnemosyne_vault(conn)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Mnemosyne v2.5: Zettelkasten Graph, Typed Links, Seeder & Interview Stage
# ---------------------------------------------------------------------------

class ZettelSeedRequest(BaseModel):
    source: str = Field(..., min_length=1, max_length=32)


class ZettelInterviewStartRequest(BaseModel):
    deck: str = Field(default="mental_models", max_length=32)
    topic: str = Field(default="", max_length=140)
    bridge_ids: Optional[List[int]] = None


class ZettelInterviewReplyRequest(BaseModel):
    answer: str = Field(default="", max_length=1500)
    add_round: bool = False


class ZettelInterviewCommitRequest(BaseModel):
    drafts: List[Dict[str, Any]] = Field(default_factory=list)


@router.get("/mnemosyne/zettel/graph")
def metis_mnemosyne_zettel_graph():
    from .metis_zettel import build_zettel_graph

    conn = get_connection()
    try:
        return build_zettel_graph(conn)
    finally:
        conn.close()


@router.post("/mnemosyne/zettel/links/classify")
def metis_mnemosyne_zettel_links_classify(limit: int = 15):
    from .metis_zettel import classify_memory_links

    conn = get_connection()
    try:
        return classify_memory_links(conn, limit=limit)
    finally:
        conn.close()


@router.post("/mnemosyne/zettel/seed")
def metis_mnemosyne_zettel_seed(payload: ZettelSeedRequest):
    from .metis_zettel import seed_zettels_from_source

    conn = get_connection()
    try:
        return seed_zettels_from_source(conn, payload.source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/mnemosyne/zettel/interview/decks")
def metis_mnemosyne_zettel_interview_decks():
    from .metis_zettel import get_interview_decks

    conn = get_connection()
    try:
        return {"decks": get_interview_decks(conn)}
    finally:
        conn.close()


@router.get("/mnemosyne/zettel/interview/recent")
def metis_mnemosyne_zettel_interview_recent(limit: int = 10):
    from .metis_zettel import list_recent_interviews

    conn = get_connection()
    try:
        return {"interviews": list_recent_interviews(conn, limit=limit)}
    finally:
        conn.close()


@router.post("/mnemosyne/zettel/interview/start")
def metis_mnemosyne_zettel_interview_start(payload: ZettelInterviewStartRequest):
    from .metis_zettel import start_zettel_interview

    conn = get_connection()
    try:
        return {"ok": True, "interview": start_zettel_interview(conn, deck=payload.deck, topic=payload.topic, bridge_ids=payload.bridge_ids)}
    finally:
        conn.close()


@router.post("/mnemosyne/zettel/interview/{interview_id}/reply")
def metis_mnemosyne_zettel_interview_reply(interview_id: int, payload: ZettelInterviewReplyRequest):
    from .metis_zettel import reply_zettel_interview

    conn = get_connection()
    try:
        return {"ok": True, "interview": reply_zettel_interview(conn, interview_id, answer=payload.answer, add_round=payload.add_round)}
    except KeyError:
        raise HTTPException(status_code=404, detail="Interview not found.")
    finally:
        conn.close()


@router.post("/mnemosyne/zettel/interview/{interview_id}/extract")
def metis_mnemosyne_zettel_interview_extract(interview_id: int):
    from .metis_zettel import extract_zettel_interview

    conn = get_connection()
    try:
        return {"ok": True, "interview": extract_zettel_interview(conn, interview_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="Interview not found.")
    finally:
        conn.close()


@router.post("/mnemosyne/zettel/interview/{interview_id}/commit")
def metis_mnemosyne_zettel_interview_commit(interview_id: int, payload: ZettelInterviewCommitRequest):
    from .metis_zettel import commit_zettel_drafts

    conn = get_connection()
    try:
        return commit_zettel_drafts(conn, interview_id, payload.drafts)
    except KeyError:
        raise HTTPException(status_code=404, detail="Interview not found.")
    finally:
        conn.close()
