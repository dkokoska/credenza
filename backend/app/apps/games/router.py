import json
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ...core.database import get_connection, get_core_settings
from .ai_themes import (
    generate_custom_theme_puzzle,
    judge_freeform_round,
    pick_local_bot_trivia_move,
    pick_local_bot_wordhunt_moves,
)
from .puzzles import list_crossword_themes, list_picture_packs
from .db import (
    delete_custom_puzzle,
    delete_game_history_entry,
    delete_room,
    detect_lan_ip,
    get_games_connection,
    get_scoreboard_summary,
    list_active_rooms,
    list_custom_puzzles,
    list_game_history,
    load_room,
    save_custom_puzzle,
    save_room,
)
from .rooms import (
    ROOM_HUB,
    apply_room_action,
    create_room,
    join_room,
    leave_room_player,
    project_room_for_player,
)

router = APIRouter(prefix="/api/games", tags=["games"])


class CreateRoomRequest(BaseModel):
    game_type: str
    mode: str = "coop"
    difficulty: str = "medium"
    player_id: str = "p1"
    player_name: str = "Player 1"
    options: Dict[str, Any] = Field(default_factory=dict)


class JoinRoomRequest(BaseModel):
    player_id: str
    player_name: str = ""


class LeaveRoomRequest(BaseModel):
    player_id: str


class RoomActionRequest(BaseModel):
    player_id: str
    player_name: str = ""
    action: str
    payload: Dict[str, Any] = Field(default_factory=dict)


class GenerateThemeRequest(BaseModel):
    game_type: str
    theme: str
    size: str = "quick"
    difficulty: str = "medium"
    include_picture: bool = False
    picture_query: str = ""
    hide_caption: bool = True
    image_base64: Optional[str] = None


class BotPlayRequest(BaseModel):
    player_id: str = "p1"
    difficulty: str = "sharp"


class JudgeEntryInput(BaseModel):
    player: str
    answer: str


class JudgeRoundRequest(BaseModel):
    prompt: str
    entries: List[JudgeEntryInput] = Field(..., min_length=2)


@router.get("/status")
def games_status() -> Dict[str, Any]:
    lan_ip = detect_lan_ip()
    core_conn = get_connection()
    try:
        core_cfg = get_core_settings(core_conn)
        gemini_ok = bool(str(core_cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip())
    finally:
        core_conn.close()

    gconn = get_games_connection()
    try:
        rooms = list_active_rooms(gconn, limit=30)
        summary = get_scoreboard_summary(gconn)
        custom = list_custom_puzzles(gconn)
    finally:
        gconn.close()

    return {
        "status": "ok",
        "lan_ip": lan_ip,
        "join_host_hint": f"http://{lan_ip}:8080/#/games",
        "gemini_configured": gemini_ok,
        "active_rooms_count": len(rooms),
        "games_played": summary["total_games"],
        "custom_puzzles_count": len(custom),
        "crossword_themes": list_crossword_themes(),
        "picture_packs": list_picture_packs(),
    }


@router.get("/rooms")
def api_list_rooms() -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        return {"rooms": list_active_rooms(gconn, limit=30)}
    finally:
        gconn.close()


@router.post("/rooms")
def api_create_room(req: CreateRoomRequest) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        try:
            room = create_room(
                gconn,
                game_type=req.game_type,
                mode=req.mode,
                difficulty=req.difficulty,
                player_id=req.player_id,
                player_name=req.player_name,
                options=req.options,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"room": project_room_for_player(room, req.player_id)}
    finally:
        gconn.close()


@router.get("/rooms/{room_code}")
def api_get_room(room_code: str, player_id: str = Query("p1")) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        room = load_room(gconn, room_code)
        if room is None:
            raise HTTPException(status_code=404, detail=f"Room '{room_code}' not found.")
        return {"room": project_room_for_player(room, player_id)}
    finally:
        gconn.close()


@router.post("/rooms/{room_code}/join")
async def api_join_room(room_code: str, req: JoinRoomRequest) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        try:
            room = join_room(gconn, room_code, req.player_id, req.player_name)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        gconn.close()

    await ROOM_HUB.broadcast_room(room)
    return {"room": project_room_for_player(room, req.player_id)}


@router.post("/rooms/{room_code}/action")
async def api_room_action(room_code: str, req: RoomActionRequest) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        try:
            room = apply_room_action(
                gconn,
                room_code=room_code,
                player_id=req.player_id,
                action=req.action,
                payload=req.payload,
                player_name=req.player_name,
            )
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            msg = str(exc)
            code = 404 if "not found" in msg.lower() else 400
            raise HTTPException(status_code=code, detail=msg) from exc
    finally:
        gconn.close()

    await ROOM_HUB.broadcast_room(room)
    return {"room": project_room_for_player(room, req.player_id)}


@router.post("/rooms/{room_code}/leave")
async def api_leave_room(room_code: str, req: LeaveRoomRequest) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        room = leave_room_player(gconn, room_code, req.player_id)
    finally:
        gconn.close()
    if room is not None:
        await ROOM_HUB.broadcast_room(room)
    return {"left": True}


@router.delete("/rooms/{room_code}")
async def api_delete_room(room_code: str) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        deleted = delete_room(gconn, room_code)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Room '{room_code}' not found.")
    finally:
        gconn.close()
    await ROOM_HUB.close_room(room_code)
    return {"deleted": True, "room_code": room_code.upper()}


@router.post("/ai/theme")
def api_generate_theme(req: GenerateThemeRequest) -> Dict[str, Any]:
    core_conn = get_connection()
    try:
        try:
            generated = generate_custom_theme_puzzle(
                core_conn,
                game_type=req.game_type,
                theme=req.theme,
                size=req.size,
                difficulty=req.difficulty,
                include_picture=req.include_picture,
                picture_query=req.picture_query,
                hide_caption=req.hide_caption,
                image_base64=req.image_base64,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        core_conn.close()

    gconn = get_games_connection()
    try:
        saved = save_custom_puzzle(
            gconn,
            game_type=req.game_type.strip().lower(),
            theme=req.theme.strip(),
            title=generated["title"],
            puzzle=generated["puzzle"],
            source="gemini",
        )
        return {"custom_puzzle": saved}
    finally:
        gconn.close()


@router.post("/rooms/{room_code}/bot-play")
async def api_room_bot_play(room_code: str, req: BotPlayRequest) -> Dict[str, Any]:
    """Have the loaded local LLM take a rival turn as 'Local Bot' in Trivia or Word Hunt."""
    gconn = get_games_connection()
    core_conn = get_connection()
    bot_id = "bot_local"
    bot_name = "Local Bot"
    try:
        room = load_room(gconn, room_code)
        if room is None:
            raise HTTPException(status_code=404, detail=f"Room '{room_code}' not found.")

        gt = str(room.get("game_type") or "")
        puzzle = room.get("puzzle") or {}
        state = room.get("state") or {}
        difficulty = str(req.difficulty or "sharp").strip().lower()
        if difficulty not in ("casual", "sharp"):
            difficulty = "sharp"

        if not any(p.get("id") == bot_id for p in (room.get("players") or [])):
            room = join_room(gconn, room_code, bot_id, bot_name)
            state = room.get("state") or {}

        model_used = ""
        quip = ""
        extra: Dict[str, Any] = {}

        if gt == "trivia":
            if state.get("phase") != "answering":
                raise HTTPException(
                    status_code=400,
                    detail="Trivia is not in answering phase right now.",
                )
            questions = puzzle.get("questions") or []
            q_idx = int(state.get("q_index") or 0)
            if not (0 <= q_idx < len(questions)):
                raise HTTPException(status_code=400, detail="No active trivia question.")
            cur_q = questions[q_idx]
            try:
                choice_idx, quip, model_used = pick_local_bot_trivia_move(
                    core_conn,
                    question=str(cur_q.get("question") or ""),
                    options=list(cur_q.get("options") or []),
                    difficulty=difficulty,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            room = apply_room_action(
                gconn,
                room_code=room_code,
                player_id=bot_id,
                action="lock_answer",
                payload={"option_index": choice_idx},
                player_name=bot_name,
            )
            extra["choice_index"] = choice_idx

        elif gt == "wordhunt":
            if state.get("phase") != "playing":
                raise HTTPException(
                    status_code=400,
                    detail="Word Hunt round is not currently active.",
                )
            if state.get("paused"):
                raise HTTPException(
                    status_code=400,
                    detail="Resume the Word Hunt timer before asking the bot to play.",
                )
            board = puzzle.get("board") or []
            words_by_player = state.get("words_by_player") or {}
            try:
                picked_words, quip, model_used = pick_local_bot_wordhunt_moves(
                    core_conn,
                    board=board,
                    words_by_player=words_by_player,
                    difficulty=difficulty,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            submitted: List[str] = []
            for word in picked_words:
                try:
                    room = apply_room_action(
                        gconn,
                        room_code=room_code,
                        player_id=bot_id,
                        action="submit_word",
                        payload={"word": word},
                        player_name=bot_name,
                    )
                    submitted.append(word)
                except ValueError:
                    continue
            extra["submitted_words"] = submitted

        else:
            raise HTTPException(
                status_code=400,
                detail=f"Local Couch Bot currently supports Trivia and Word Hunt (got '{gt}').",
            )
    finally:
        core_conn.close()
        gconn.close()

    await ROOM_HUB.broadcast_room(room)
    return {
        "room": project_room_for_player(room, req.player_id),
        "bot_player_id": bot_id,
        "bot_name": bot_name,
        "model_used": model_used,
        "quip": quip,
        **extra,
    }


@router.post("/ai/judge")
def api_judge_round(req: JudgeRoundRequest) -> Dict[str, Any]:
    """Score free-form couch party answers with the currently loaded local LLM."""
    conn = get_connection()
    try:
        entries = [{"player": e.player, "answer": e.answer} for e in req.entries]
        verdict, model_used = judge_freeform_round(conn, req.prompt, entries)
        return {
            **verdict,
            "model_used": model_used,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/custom-puzzles")
def api_list_custom_puzzles(game_type: Optional[str] = Query(None)) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        return {"custom_puzzles": list_custom_puzzles(gconn, game_type=game_type)}
    finally:
        gconn.close()


@router.delete("/custom-puzzles/{puzzle_id}")
def api_delete_custom_puzzle(puzzle_id: int) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        ok = delete_custom_puzzle(gconn, puzzle_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Custom puzzle not found.")
        return {"deleted": True, "id": puzzle_id}
    finally:
        gconn.close()


@router.get("/history")
def api_history() -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        return {
            "summary": get_scoreboard_summary(gconn),
            "history": list_game_history(gconn, limit=40),
        }
    finally:
        gconn.close()


@router.delete("/history/{history_id}")
def api_delete_history_entry(history_id: int) -> Dict[str, Any]:
    gconn = get_games_connection()
    try:
        ok = delete_game_history_entry(gconn, history_id)
        if not ok:
            raise HTTPException(status_code=404, detail="History entry not found.")
        return {"deleted": True, "id": history_id}
    finally:
        gconn.close()


@router.websocket("/ws/{room_code}")
async def ws_room(
    websocket: WebSocket,
    room_code: str,
    player_id: str = Query("p1"),
    name: str = Query(""),
) -> None:
    clean_code = (room_code or "").strip().upper()
    clean_pid = (player_id or "p1").strip()[:48]
    clean_name = (name or "").strip()[:28]

    await ROOM_HUB.connect(clean_code, clean_pid, websocket)
    try:
        gconn = get_games_connection()
        try:
            room = join_room(gconn, clean_code, clean_pid, clean_name, mark_connected=True)
        except ValueError as exc:
            await websocket.send_json({"type": "error", "detail": str(exc)})
            await websocket.close(code=4404)
            return
        finally:
            gconn.close()

        await ROOM_HUB.broadcast_room(room)

        while True:
            raw_text = await websocket.receive_text()
            try:
                msg = json.loads(raw_text)
            except Exception:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON frame."})
                continue

            msg_type = str(msg.get("type") or "").strip().lower()
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type == "cursor":
                gconn = get_games_connection()
                try:
                    room = apply_room_action(
                        gconn,
                        clean_code,
                        clean_pid,
                        "cursor",
                        payload=msg.get("payload") or msg,
                        player_name=clean_name,
                    )
                except (ValueError, KeyError, TypeError, IndexError) as exc:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                    continue
                finally:
                    gconn.close()
                await ROOM_HUB.broadcast_room(room)
                continue

            if msg_type == "action":
                act = str(msg.get("action") or "").strip()
                payload = msg.get("payload") or {}
                gconn = get_games_connection()
                try:
                    room = apply_room_action(
                        gconn,
                        clean_code,
                        clean_pid,
                        act,
                        payload=payload,
                        player_name=clean_name,
                    )
                except (ValueError, KeyError, TypeError, IndexError) as exc:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                    continue
                finally:
                    gconn.close()
                await ROOM_HUB.broadcast_room(room)

    except WebSocketDisconnect:
        pass
    finally:
        still_connected = await ROOM_HUB.disconnect(clean_code, clean_pid, websocket)
        if not still_connected:
            gconn = get_games_connection()
            try:
                room = load_room(gconn, clean_code)
                if room is not None:
                    changed = False
                    for p in room.get("players") or []:
                        if p.get("id") == clean_pid and p.get("connected"):
                            p["connected"] = False
                            changed = True
                    if changed:
                        save_room(gconn, room)
                        await ROOM_HUB.broadcast_room(room)
            except Exception:
                pass
            finally:
                gconn.close()
