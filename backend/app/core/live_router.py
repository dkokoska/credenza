import asyncio
from datetime import datetime, timezone
import hmac
import json
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
import websockets

from .agent_runtime import MAX_ACTION_CARDS, get_app_agent_spec
from .agent_toolkits import register_builtin_app_agents
from .alpha_lock import (
    ALPHA_LOCKED_METIS_TOOLS,
    ALPHA_SESSION_COOKIE,
    is_alpha_unlocked_for_cookie,
    reset_alpha_unlocked_context,
    set_alpha_unlocked_context,
)
from .database import get_connection
from .llm import get_active_gemini_live_model, require_gemini_key
from .runtime_scope import (
    is_alpha_standalone,
    is_briefcase_standalone,
    is_metis_tool_allowed_in_scope,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/live", tags=["live"])

LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)
LIVE_VOICES = ("Aoede", "Puck", "Charon", "Kore", "Fenrir")

_TRIP_MUTATING_TOOLS = {
    "add_itinerary_stop",
    "add_expense_or_packing_item",
    "optimize_itinerary_day",
    "create_trip_with_itinerary",
}


def _open_upstream_live_ws(api_key: str):
    return websockets.connect(
        LIVE_WS_URL,
        additional_headers={"x-goog-api-key": api_key},
        open_timeout=15,
        max_size=16 * 1024 * 1024,
    )


def _as_non_blocking_declarations(decls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{**d, "behavior": "NON_BLOCKING"} for d in decls]


def _build_live_session_spec(
    app_id: str,
    trip_id: Optional[int],
    smiles: str,
    compound_name: str,
    *,
    alpha_unlocked: bool = True,
) -> Tuple[str, List[Dict[str, Any]], Callable[[str, Dict[str, Any]], Tuple[Dict[str, Any], str, bool, Dict[str, Any]]]]:
    clean_app = (
        app_id or ("metis" if (is_alpha_standalone() or is_briefcase_standalone()) else "trips")
    ).strip().lower()

    if is_alpha_standalone() and clean_app not in ("metis", "stocks"):
        raise ValueError(f"Live voice for app '{clean_app}' is not available in Standalone Alpha.")
    if is_briefcase_standalone() and clean_app not in ("metis", "sitroom"):
        raise ValueError(f"Live voice for app '{clean_app}' is not available in Standalone Briefcase.")

    if clean_app == "trips":
        from ..apps.trips.agent import (
            MAX_SUGGESTED_STOPS,
            TRIP_AGENT_TOOLS,
            _execute_trip_tool,
        )
        from ..apps.trips.db import get_trips_connection
        trip_ctx = ""
        if trip_id is not None:
            tconn = get_trips_connection()
            try:
                tr = tconn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
                if tr:
                    trip_ctx = (
                        f"\nActive Trip Context: Trip #{tr['id']} '{tr['name']}' to {tr['destination_city']}, "
                        f"{tr['destination_state']} from {tr['start_date']} to {tr['end_date']} "
                        f"(Home: {tr['home_city'] or 'Not set'}, Budget: ${tr['budget_usd']:.0f})."
                    )
            finally:
                tconn.close()

        sys_inst = (
            "You are Wayfinder Live Voice Concierge, a friendly, concise U.S. travel, sports, and attractions planner.\n"
            "Speak naturally in crisp conversational turns suitable for voice playback (avoid dumping raw markdown tables).\n"
            "Use your non-blocking tools to check real MLB/MiLB/ESPN schedules, concerts/shows, Google Places/OSM museums and restaurants, "
            "Open-Meteo weather, OSRM drive times, and the user's trip itinerary. Always give a quick spoken filler before long searches."
            + trip_ctx
        )
        decls = _as_non_blocking_declarations(TRIP_AGENT_TOOLS)

        def run_trip_tool(fn: str, args: Dict[str, Any]) -> Tuple[Dict[str, Any], str, bool, Dict[str, Any]]:
            suggestions: Dict[str, Dict[str, Any]] = {}
            tconn = get_trips_connection()
            try:
                fargs = dict(args or {})
                if trip_id is not None and "trip_id" not in fargs and fn in (
                    "get_active_trip",
                    "add_itinerary_stop",
                    "add_expense_or_packing_item",
                    "optimize_itinerary_day",
                ):
                    fargs["trip_id"] = trip_id
                out_obj, sum_txt = _execute_trip_tool(tconn, fn, fargs, suggestions)
                mutated = fn in _TRIP_MUTATING_TOOLS
                extras = {"suggested_stops": list(suggestions.values())[:MAX_SUGGESTED_STOPS]}
                return out_obj, sum_txt, mutated, extras
            finally:
                tconn.close()

        return sys_inst, decls, run_trip_tool

    register_builtin_app_agents()

    if clean_app == "metis":
        from .metis_agent import (
            METIS_TOOLS,
            _prune_tool_output_for_llm,
            build_metis_system_instruction,
            execute_metis_tool,
        )
        from .metis_db import get_metis_config

        mconn = get_connection()
        alpha_tok = set_alpha_unlocked_context(alpha_unlocked)
        try:
            mcfg = get_metis_config(mconn)
            sys_inst = build_metis_system_instruction(mconn, voice_mode=True)
        finally:
            reset_alpha_unlocked_context(alpha_tok)
            mconn.close()
        live_tools = (
            list(METIS_TOOLS)
            if bool(mcfg.get("web_search_enabled", True))
            else [t for t in METIS_TOOLS if t.get("name") != "search_web"]
        )
        if not alpha_unlocked:
            live_tools = [t for t in live_tools if t.get("name") not in ALPHA_LOCKED_METIS_TOOLS]
        if is_alpha_standalone() or is_briefcase_standalone():
            live_tools = [t for t in live_tools if is_metis_tool_allowed_in_scope(str(t.get("name") or ""))]
        decls = _as_non_blocking_declarations(live_tools)

        def run_metis_live_tool(fn: str, args: Dict[str, Any]) -> Tuple[Dict[str, Any], str, bool, Dict[str, Any]]:
            cards: Dict[str, Dict[str, Any]] = {}
            ui_cmds: List[Dict[str, Any]] = []
            pending_items: List[Dict[str, Any]] = []
            cconn = get_connection()
            run_tok = set_alpha_unlocked_context(alpha_unlocked)
            try:
                out_obj, sum_txt = execute_metis_tool(
                    cconn,
                    fn,
                    dict(args or {}),
                    cards,
                    source_channel="voice",
                    pending_out=pending_items,
                    ui_cmds_out=ui_cmds,
                )
                spec_m = get_app_agent_spec("metis")
                mutated = bool(spec_m and fn in spec_m.mutating_tools)
                extras: Dict[str, Any] = {
                    "cards": list(cards.values())[:MAX_ACTION_CARDS],
                    "ui_commands": ui_cmds,
                    "pending_actions": pending_items,
                }
                pruned_out = _prune_tool_output_for_llm(fn, out_obj)
                return pruned_out, sum_txt, mutated, extras
            finally:
                reset_alpha_unlocked_context(run_tok)
                cconn.close()

        return sys_inst, decls, run_metis_live_tool

    spec = get_app_agent_spec(clean_app)
    if spec is not None:
        sys_inst = (
            spec.system_instruction
            + "\nSpeak naturally in crisp conversational turns suitable for live voice playback; give a brief spoken filler while running tools."
        )
        decls = _as_non_blocking_declarations(spec.tools)

        def run_core_tool(fn: str, args: Dict[str, Any]) -> Tuple[Dict[str, Any], str, bool, Dict[str, Any]]:
            cards: Dict[str, Dict[str, Any]] = {}
            cconn = get_connection()
            try:
                out_obj, sum_txt = spec.execute_tool(cconn, fn, dict(args or {}), cards)
                mutated = fn in spec.mutating_tools
                extras = {"cards": list(cards.values())[:MAX_ACTION_CARDS]}
                return out_obj, sum_txt, mutated, extras
            finally:
                cconn.close()

        return sys_inst, decls, run_core_tool

    sys_inst = "You are Credenza's helpful voice assistant. Keep spoken answers concise and accurate."
    return sys_inst, [], lambda fn, args: ({"error": f"No tools for app '{clean_app}'"}, "No tools", False, {})


@router.websocket("/ws")
async def gemini_live_websocket(
    websocket: WebSocket,
    app: str = Query("trips"),
    trip_id: Optional[int] = Query(None),
    smiles: str = Query(""),
    name: str = Query(""),
    voice: str = Query("Aoede"),
):
    await websocket.accept()

    expected_briefcase_tok = (os.environ.get("BRIEFCASE_ACCESS_TOKEN") or "").strip()
    if expected_briefcase_tok:
        provided_tok = (
            websocket.cookies.get("briefcase_token")
            or websocket.headers.get("x-briefcase-token")
            or websocket.query_params.get("token")
            or ""
        ).strip()
        if not provided_tok or not hmac.compare_digest(provided_tok, expected_briefcase_tok):
            await websocket.send_json({"type": "error", "message": "Briefcase access token required."})
            await websocket.close(code=1008)
            return

    core_conn = get_connection()
    alpha_unlocked = True
    try:
        try:
            api_key = require_gemini_key(core_conn)
        except ValueError as exc:
            await websocket.send_json({"type": "error", "message": str(exc)})
            await websocket.close(code=1008)
            return
        alpha_unlocked = is_alpha_unlocked_for_cookie(
            core_conn,
            websocket.cookies.get(ALPHA_SESSION_COOKIE),
            client_host=websocket.client.host if websocket.client else None,
            headers=websocket.headers,
        )
    finally:
        core_conn.close()

    if (app or "").strip().lower() in ("stocks", "alpha") and not alpha_unlocked:
        await websocket.send_json({"type": "error", "message": "Alpha is PIN-locked."})
        await websocket.close(code=1008)
        return

    live_model = get_active_gemini_live_model()
    clean_voice = voice if voice in LIVE_VOICES else "Aoede"
    sys_inst, decls, tool_runner = _build_live_session_spec(
        app,
        trip_id,
        smiles.strip(),
        name.strip(),
        alpha_unlocked=alpha_unlocked,
    )

    gen_cfg: Dict[str, Any] = {
        "responseModalities": ["AUDIO"],
        "speechConfig": {
            "voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": clean_voice},
            }
        },
    }
    if live_model == "gemini-3.8-live-extended-thinking":
        gen_cfg["thinkingConfig"] = {"thinkingLevel": "low"}

    setup_block: Dict[str, Any] = {
        "model": f"models/{live_model}",
        "generationConfig": gen_cfg,
        "systemInstruction": {"parts": [{"text": sys_inst}]},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},
    }
    if decls:
        setup_block["tools"] = [{"functionDeclarations": decls}]

    browser_lock = asyncio.Lock()
    upstream_lock = asyncio.Lock()
    bg_tasks: set[asyncio.Task[Any]] = set()

    async def send_browser(payload: Dict[str, Any]) -> None:
        async with browser_lock:
            await websocket.send_json(payload)

    try:
        async with _open_upstream_live_ws(api_key) as upstream:
            async with upstream_lock:
                await upstream.send(json.dumps({"setup": setup_block}))

            raw_first = await asyncio.wait_for(upstream.recv(), timeout=15)
            first_obj = json.loads(raw_first.decode("utf-8") if isinstance(raw_first, bytes) else raw_first)
            if "error" in first_obj:
                await send_browser({"type": "error", "message": str(first_obj["error"])})
                await websocket.close(code=1011)
                return

            await send_browser(
                {
                    "type": "ready",
                    "model": live_model,
                    "voice": clean_voice,
                    "app": app,
                }
            )

            async def _run_and_reply_tool(call_id: str, fn: str, fargs: Dict[str, Any]) -> None:
                try:
                    await send_browser({"type": "tool_start", "call_id": call_id, "tool": fn})
                except Exception:
                    return
                t0 = time.perf_counter()
                try:
                    out_obj, sum_txt, mutated, extras = await asyncio.to_thread(tool_runner, fn, fargs)
                    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                    resp_payload = {
                        "toolResponse": {
                            "functionResponses": [
                                {"id": call_id, "name": fn, "response": out_obj}
                            ]
                        }
                    }
                    async with upstream_lock:
                        await upstream.send(json.dumps(resp_payload))
                    await send_browser(
                        {
                            "type": "tool_done",
                            "call_id": call_id,
                            "tool": fn,
                            "status": "ok",
                            "summary": sum_txt,
                            "duration_ms": elapsed,
                            "mutated": mutated,
                            **extras,
                        }
                    )
                except Exception as exc:
                    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                    err_resp = {
                        "toolResponse": {
                            "functionResponses": [
                                {"id": call_id, "name": fn, "response": {"error": str(exc)}}
                            ]
                        }
                    }
                    try:
                        async with upstream_lock:
                            await upstream.send(json.dumps(err_resp))
                        await send_browser(
                            {
                                "type": "tool_done",
                                "call_id": call_id,
                                "tool": fn,
                                "status": "error",
                                "summary": f"Error: {exc}",
                                "duration_ms": elapsed,
                                "mutated": False,
                            }
                        )
                    except Exception:
                        pass

            async def browser_to_upstream() -> None:
                try:
                    while True:
                        msg_text = await websocket.receive_text()
                        msg = json.loads(msg_text)
                        mtype = str(msg.get("type") or "")
                        if mtype == "audio" and msg.get("data"):
                            frame = {
                                "realtimeInput": {
                                    "audio": {
                                        "data": str(msg["data"]),
                                        "mimeType": "audio/pcm;rate=16000",
                                    }
                                }
                            }
                            async with upstream_lock:
                                await upstream.send(json.dumps(frame))
                        elif mtype == "audio_end":
                            async with upstream_lock:
                                await upstream.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
                        elif mtype == "video" and msg.get("data"):
                            frame = {
                                "realtimeInput": {
                                    "video": {
                                        "data": str(msg["data"]),
                                        "mimeType": str(msg.get("mimeType") or "image/jpeg"),
                                    }
                                }
                            }
                            async with upstream_lock:
                                await upstream.send(json.dumps(frame))
                        elif mtype == "text" and str(msg.get("text") or "").strip():
                            frame = {"realtimeInput": {"text": str(msg["text"]).strip()}}
                            async with upstream_lock:
                                await upstream.send(json.dumps(frame))
                        elif mtype == "ping":
                            await send_browser({"type": "pong"})
                except WebSocketDisconnect:
                    return
                except Exception:
                    return

            async def upstream_to_browser() -> None:
                try:
                    async for raw in upstream:
                        text_frame = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                        data = json.loads(text_frame)

                        if data.get("interactionStatus"):
                            await send_browser({"type": "interaction_status", "status": str(data["interactionStatus"])})

                        sc = data.get("serverContent")
                        if isinstance(sc, dict):
                            mt = sc.get("modelTurn") or {}
                            for part in mt.get("parts") or []:
                                if not isinstance(part, dict):
                                    continue
                                inline = part.get("inlineData")
                                if isinstance(inline, dict) and inline.get("data"):
                                    await send_browser(
                                        {
                                            "type": "audio",
                                            "data": inline["data"],
                                            "mimeType": str(inline.get("mimeType") or "audio/pcm;rate=24000"),
                                        }
                                    )
                                elif part.get("text") and not part.get("thought"):
                                    await send_browser({"type": "output_transcript", "text": str(part["text"])})

                            in_tr = sc.get("inputTranscription")
                            if isinstance(in_tr, dict) and in_tr.get("text"):
                                await send_browser({"type": "input_transcript", "text": str(in_tr["text"])})

                            out_tr = sc.get("outputTranscription")
                            if isinstance(out_tr, dict) and out_tr.get("text"):
                                await send_browser({"type": "output_transcript", "text": str(out_tr["text"])})

                            if sc.get("interrupted") is True:
                                await send_browser({"type": "interrupted"})
                            if sc.get("turnComplete") is True:
                                await send_browser({"type": "turn_complete"})

                        tc = data.get("toolCall")
                        if isinstance(tc, dict):
                            for fc in tc.get("functionCalls") or []:
                                if not isinstance(fc, dict):
                                    continue
                                call_id = str(fc.get("id") or f"call-{int(time.time() * 1000)}")
                                fn = str(fc.get("name") or "")
                                fargs = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                                task = asyncio.create_task(_run_and_reply_tool(call_id, fn, fargs))
                                bg_tasks.add(task)
                                task.add_done_callback(bg_tasks.discard)
                except WebSocketDisconnect:
                    return
                except Exception as exc:
                    try:
                        await send_browser({"type": "error", "message": f"Live stream ended: {exc}"})
                    except Exception:
                        pass

            t_in = asyncio.create_task(browser_to_upstream())
            t_out = asyncio.create_task(upstream_to_browser())
            try:
                done, _ = await asyncio.wait({t_in, t_out}, return_when=asyncio.FIRST_COMPLETED)
                for d in done:
                    if not d.cancelled():
                        d.exception()
            finally:
                for task_item in (t_in, t_out):
                    if not task_item.done():
                        task_item.cancel()
                try:
                    await asyncio.gather(t_in, t_out, return_exceptions=True)
                except asyncio.CancelledError:
                    pass
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception as exc:
        logger.warning("Gemini Live WS session error: %s", exc)
        try:
            await send_browser({"type": "error", "message": f"Could not connect to Gemini Live: {exc}"})
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        for t in list(bg_tasks):
            t.cancel()


class LiveTranscriptTurn(BaseModel):
    role: str
    text: str


class SaveLiveTranscriptRequest(BaseModel):
    app: str = "trips"
    trip_id: Optional[int] = None
    thread_id: Optional[int] = None
    title: str = ""
    model: str = ""
    smiles: str = ""
    compound_name: str = ""
    turns: List[LiveTranscriptTurn] = Field(default_factory=list)
    tool_steps: List[Dict[str, Any]] = Field(default_factory=list)
    suggested_stops: List[Dict[str, Any]] = Field(default_factory=list)
    molecule_cards: List[Dict[str, Any]] = Field(default_factory=list)
    cards: List[Dict[str, Any]] = Field(default_factory=list)


@router.post("/save-transcript")
def save_live_transcript(payload: SaveLiveTranscriptRequest):
    clean_app = (payload.app or "trips").strip().lower()
    merged: List[Dict[str, str]] = []
    for t in payload.turns:
        txt = (t.text or "").strip()
        if not txt:
            continue
        role = "assistant" if t.role == "assistant" else "user"
        if merged and merged[-1]["role"] == role:
            merged[-1]["text"] = f"{merged[-1]['text']} {txt}".strip()
        else:
            merged.append({"role": role, "text": txt})

    if not merged:
        raise HTTPException(status_code=400, detail="No transcript content to save.")

    used_model = (payload.model or "").strip() or get_active_gemini_live_model()
    now = datetime.now(timezone.utc).isoformat()
    first_user = next((m["text"] for m in merged if m["role"] == "user"), "Voice session")
    thread_title = (payload.title or "").strip() or f"Voice: {first_user[:52]}"

    # Consolidate user/assistant sections clearly while preserving conversation turns,
    # attaching tool_steps & structured cards onto the final assistant message.
    asst_indices = [i for i, m in enumerate(merged) if m["role"] == "assistant"]
    if not asst_indices:
        merged.append({"role": "assistant", "text": "(Live voice session completed.)"})
        last_asst_idx = len(merged) - 1
    else:
        last_asst_idx = asst_indices[-1]

    if clean_app == "trips":
        if is_alpha_standalone() or is_briefcase_standalone():
            raise HTTPException(status_code=404, detail="Wayfinder is not available in standalone mode.")
        from ..apps.trips.agent import MAX_SUGGESTED_STOPS
        from ..apps.trips.db import get_trips_connection

        conn = get_trips_connection()
        try:
            if payload.thread_id is not None:
                row = conn.execute("SELECT id FROM trip_agent_threads WHERE id = ?", (payload.thread_id,)).fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Trip agent thread not found.")
                tid = int(payload.thread_id)
            else:
                cur = conn.execute(
                    "INSERT INTO trip_agent_threads (trip_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (payload.trip_id, thread_title[:72], now, now),
                )
                tid = int(cur.lastrowid)

            last_asst_id = 0
            for idx, m in enumerate(merged):
                is_last_asst = idx == last_asst_idx
                steps_json = json.dumps(payload.tool_steps if is_last_asst else [])
                stops_json = json.dumps(payload.suggested_stops[:MAX_SUGGESTED_STOPS] if is_last_asst else [])
                cur_m = conn.execute(
                    "INSERT INTO trip_agent_messages (thread_id, role, content, tool_steps_json, suggested_stops_json, model, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (tid, m["role"], m["text"], steps_json, stops_json, used_model if m["role"] == "assistant" else "", now),
                )
                if is_last_asst:
                    last_asst_id = int(cur_m.lastrowid)

            conn.execute("UPDATE trip_agent_threads SET updated_at = ? WHERE id = ?", (now, tid))
            conn.commit()
            return {"thread_id": tid, "message_id": last_asst_id}
        finally:
            conn.close()

    register_builtin_app_agents()

    spec = get_app_agent_spec(clean_app)
    if spec is not None:
        conn = get_connection()
        try:
            if payload.thread_id is not None:
                row = conn.execute(
                    "SELECT id FROM core_agent_threads WHERE id = ? AND app_id = ?",
                    (payload.thread_id, spec.app_id),
                ).fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Agent thread not found.")
                tid = int(payload.thread_id)
            else:
                cur = conn.execute(
                    "INSERT INTO core_agent_threads (app_id, title, context_json, created_at, updated_at) VALUES (?, ?, '{}', ?, ?)",
                    (spec.app_id, thread_title[:72], now, now),
                )
                tid = int(cur.lastrowid)

            last_asst_id = 0
            for idx, m in enumerate(merged):
                is_last_asst = idx == last_asst_idx
                steps_json = json.dumps(payload.tool_steps if is_last_asst else [])
                cards_json = json.dumps(payload.cards[:MAX_ACTION_CARDS] if is_last_asst else [])
                cur_m = conn.execute(
                    "INSERT INTO core_agent_messages (thread_id, role, content, tool_steps_json, cards_json, model, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (tid, m["role"], m["text"], steps_json, cards_json, used_model if m["role"] == "assistant" else "", now),
                )
                if is_last_asst:
                    last_asst_id = int(cur_m.lastrowid)

            conn.execute("UPDATE core_agent_threads SET updated_at = ? WHERE id = ?", (now, tid))
            conn.commit()
            return {"thread_id": tid, "message_id": last_asst_id}
        finally:
            conn.close()

    raise HTTPException(status_code=400, detail=f"Transcript saving is not supported for app '{clean_app}'.")
