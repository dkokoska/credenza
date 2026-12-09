import asyncio
import copy
from datetime import datetime, timedelta, timezone
import random
import sqlite3
from typing import Any, Dict, List, Optional, Set

from fastapi import WebSocket

from .db import (
    get_custom_puzzle,
    load_room,
    record_game_history,
    save_room,
)
from .puzzles import (
    CURATED_PICTURE_PACKS,
    compute_wordhunt_missed_summary,
    evaluate_connections_guess,
    evaluate_wordle_guess,
    find_word_on_board,
    generate_connections,
    generate_crossword,
    generate_picture_crossword,
    generate_spectrum_deck,
    generate_sudoku,
    generate_trivia_pack,
    generate_wordhunt,
    generate_wordle,
    get_sudoku_hint,
    is_valid_boggle_word,
    is_valid_wordle_guess,
    score_boggle_word,
    score_spectrum,
    reconcile_wordhunt_scores,
)

PLAYER_COLORS = ["emerald", "violet", "amber", "sky"]
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # unambiguous letters

GAME_TYPES = {
    "sudoku",
    "crossword",
    "wordle",
    "connections",
    "spectrum",
    "trivia",
    "wordhunt",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _elapsed_seconds(room: Dict[str, Any]) -> int:
    start_raw = (room.get("state") or {}).get("round_started_at") or room.get("created_at")
    try:
        t0 = datetime.fromisoformat(str(start_raw).replace("Z", "+00:00"))
        return max(0, int((datetime.now(timezone.utc) - t0).total_seconds()))
    except Exception:
        return 0


def _generate_room_code(conn: sqlite3.Connection) -> str:
    for _ in range(30):
        code = "".join(random.choice(_CODE_ALPHABET) for _ in range(4))
        if load_room(conn, code) is None:
            return code
    return "".join(random.choice(_CODE_ALPHABET) for _ in range(5))


def _find_player(room: Dict[str, Any], player_id: str) -> Optional[Dict[str, Any]]:
    for p in room.get("players") or []:
        if p.get("id") == player_id:
            return p
    return None


def _ensure_player_in_room(
    room: Dict[str, Any],
    player_id: str,
    player_name: str = "",
    mark_connected: bool = False,
) -> Dict[str, Any]:
    players: List[Dict[str, Any]] = list(room.get("players") or [])
    existing = None
    for p in players:
        if p.get("id") == player_id:
            existing = p
            break

    clean_name = (player_name or "").strip()[:28]
    if existing is not None:
        if clean_name:
            existing["name"] = clean_name
        if mark_connected:
            existing["connected"] = True
        room["players"] = players
    else:
        color = PLAYER_COLORS[len(players) % len(PLAYER_COLORS)]
        fallback_name = clean_name or f"Player {len(players) + 1}"
        existing = {
            "id": player_id,
            "name": fallback_name,
            "color": color,
            "connected": bool(mark_connected),
        }
        players.append(existing)
        room["players"] = players

    # Lazily provision per-player slots for multi-device race/duel states
    _init_player_slot_if_needed(room, existing["id"])
    return existing


def _init_player_slot_if_needed(room: Dict[str, Any], player_id: str) -> None:
    gt = room["game_type"]
    mode = room.get("mode", "coop")
    puzzle = room.get("puzzle") or {}
    state = room.get("state") or {}

    if gt == "sudoku" and mode == "race":
        boards = state.setdefault("boards", {})
        notes = state.setdefault("notes", {})
        mistakes = state.setdefault("mistakes", {})
        hints_used = state.setdefault("hints_used", {})
        undo_stacks = state.setdefault("undo_stacks", {})
        last_hints = state.setdefault("last_hints", {})
        finished = state.setdefault("finished", {})
        if player_id not in boards:
            boards[player_id] = [row[:] for row in puzzle["givens"]]
            notes[player_id] = [[[] for _ in range(9)] for _ in range(9)]
            mistakes[player_id] = 0
            hints_used[player_id] = 0
            undo_stacks[player_id] = []
            last_hints[player_id] = None
            finished[player_id] = False

    elif gt == "wordle" and mode == "race":
        pstates = state.setdefault("player_states", {})
        if player_id not in pstates:
            pstates[player_id] = {"guesses": [], "won": False, "lost": False}

    elif gt == "connections" and mode == "race":
        pstates = state.setdefault("player_states", {})
        if player_id not in pstates:
            pstates[player_id] = {
                "solved_groups": [],
                "mistakes_left": 4,
                "selections": [],
                "guess_history": [],
                "last_feedback": "",
                "finished": False,
            }

    elif gt == "spectrum":
        if not state.get("clue_giver_id"):
            state["clue_giver_id"] = player_id

    elif gt == "trivia":
        scores = state.setdefault("scores", {})
        streak = state.setdefault("streak", {})
        scores.setdefault(player_id, 0)
        streak.setdefault(player_id, 0)

    elif gt == "wordhunt":
        wbp = state.setdefault("words_by_player", {})
        wbp.setdefault(player_id, [])
        rf = state.setdefault("ready_finish", {})
        rf.setdefault(player_id, False)
        ms = state.setdefault("match_scores", {})
        ms.setdefault(player_id, 0)


def _build_initial_puzzle_and_state(
    conn: sqlite3.Connection,
    game_type: str,
    mode: str,
    difficulty: str,
    options: Dict[str, Any],
    creator_id: str,
) -> tuple[str, Dict[str, Any], Dict[str, Any]]:
    now = _now_iso()
    custom_id = options.get("custom_puzzle_id")
    custom_rec = get_custom_puzzle(conn, int(custom_id)) if custom_id else None

    if game_type == "sudoku":
        puzzle = generate_sudoku(
            difficulty=difficulty or "medium",
            daily=bool(options.get("daily", False)),
        )
        title = puzzle["title"]
        if mode == "race":
            state: Dict[str, Any] = {
                "round_started_at": now,
                "boards": {},
                "notes": {},
                "mistakes": {},
                "hints_used": {},
                "undo_stacks": {},
                "last_hints": {},
                "finished": {},
                "cursors": {},
                "recorded_history": False,
            }
        else:
            state = {
                "round_started_at": now,
                "board": [row[:] for row in puzzle["givens"]],
                "notes": [[[] for _ in range(9)] for _ in range(9)],
                "mistakes": 0,
                "hints_used": 0,
                "undo_stack": [],
                "last_hint": None,
                "cursors": {},
                "recorded_history": False,
            }
        return title, puzzle, state

    if game_type == "crossword":
        raw_size = str(options.get("size") or (difficulty if difficulty in ("mini", "midi", "quick", "standard", "sunday") else "mini"))
        raw_diff = str(options.get("difficulty") or (difficulty if difficulty in ("easy", "medium", "hard") else "medium"))
        if custom_rec and custom_rec.get("game_type") == "crossword":
            puzzle = custom_rec["puzzle"]
        elif options.get("picture_pack_index") is not None:
            puzzle = generate_picture_crossword(
                pack_index=int(options["picture_pack_index"]),
                size=raw_size,
                difficulty=raw_diff,
            )
        else:
            puzzle = generate_crossword(
                size=raw_size,
                pack_index=options.get("pack_index"),
                daily=bool(options.get("daily", False)),
                difficulty=raw_diff,
            )
        rows = puzzle["rows"]
        cols = puzzle["cols"]
        grid = [
            ["#" if puzzle["solution"][r][c] == "#" else "" for c in range(cols)]
            for r in range(rows)
        ]
        starter_cells = [list(pair) for pair in (puzzle.get("starter_cells") or [])]
        for sr, sc in starter_cells:
            if 0 <= sr < rows and 0 <= sc < cols and puzzle["solution"][sr][sc] != "#":
                grid[sr][sc] = puzzle["solution"][sr][sc]

        state = {
            "round_started_at": now,
            "grid": grid,
            "starter_cells": starter_cells,
            "checked_wrong": [],
            "revealed_cells": [],
            "pencil_cells": [],
            "cell_authors": {},
            "last_ping": None,
            "hints_used": 0,
            "cursors": {},
            "status_msg": "",
            "recorded_history": False,
        }
        return puzzle["title"], puzzle, state

    if game_type == "wordle":
        puzzle = generate_wordle(
            daily=bool(options.get("daily", False)),
            custom_word=options.get("custom_word"),
        )
        if mode == "race":
            state = {
                "round_started_at": now,
                "player_states": {},
                "recorded_history": False,
            }
        else:
            state = {
                "round_started_at": now,
                "guesses": [],
                "won": False,
                "lost": False,
                "recorded_history": False,
            }
        return puzzle["title"], puzzle, state

    if game_type == "connections":
        if custom_rec and custom_rec.get("game_type") == "connections":
            puzzle = custom_rec["puzzle"]
        else:
            puzzle = generate_connections(
                pack_index=options.get("pack_index"),
                daily=bool(options.get("daily", False)),
            )
        if mode == "race":
            state = {
                "round_started_at": now,
                "player_states": {},
                "recorded_history": False,
            }
        else:
            state = {
                "round_started_at": now,
                "solved_groups": [],
                "mistakes_left": 4,
                "selections": {},
                "guess_history": [],
                "last_feedback": "",
                "recorded_history": False,
            }
        return puzzle["title"], puzzle, state

    if game_type == "spectrum":
        if custom_rec and custom_rec.get("game_type") == "spectrum":
            puzzle = copy.deepcopy(custom_rec["puzzle"])
            for rnd in puzzle.get("rounds") or []:
                rnd["target"] = random.randint(8, 92)
        else:
            puzzle = generate_spectrum_deck(count=int(options.get("rounds", 10) or 10))
        state = {
            "round_started_at": now,
            "round_index": 0,
            "clue_giver_id": creator_id,
            "clue_text": "",
            "dial_position": 50,
            "phase": "guessing",
            "team_score": 0,
            "round_points": 0,
            "round_label": "",
            "round_history": [],
            "recorded_history": False,
        }
        return puzzle["title"], puzzle, state

    if game_type == "trivia":
        if custom_rec and custom_rec.get("game_type") == "trivia":
            puzzle = custom_rec["puzzle"]
        else:
            puzzle = generate_trivia_pack(
                category=str(options.get("category") or "mixed"),
                count=int(options.get("count", 8) or 8),
            )
        state = {
            "round_started_at": now,
            "q_index": 0,
            "phase": "answering",
            "answers": {},
            "scores": {},
            "streak": {},
            "last_awards": {},
            "recorded_history": False,
        }
        return puzzle["title"], puzzle, state

    if game_type == "wordhunt":
        puzzle = generate_wordhunt(
            board_size=int(options.get("board_size", 4) or 4),
            duration_seconds=int(options.get("duration_seconds", 120) or 120),
            total_rounds=int(options.get("total_rounds", 1) or 1),
        )
        state = {
            "round_started_at": now,
            "match_started_at": now,
            "phase": "playing",
            "paused": False,
            "remaining_seconds_paused": None,
            "paused_by": "",
            "winner_name": "",
            "board_size": int(puzzle["board_size"]),
            "min_word_len": int(puzzle["min_word_len"]),
            "duration_seconds": int(puzzle["duration_seconds"]),
            "round_index": 0,
            "total_rounds": int(puzzle["total_rounds"]),
            "match_scores": {},
            "round_history": [],
            "words_by_player": {},
            "ready_finish": {},
            "last_word_feedback": {},
            "reconciled": {},
            "missed_words": [],
            "board_stats": {},
            "recorded_history": False,
        }
        return puzzle["title"], puzzle, state

    raise ValueError(f"Unsupported game_type: {game_type}")


def create_room(
    conn: sqlite3.Connection,
    game_type: str,
    mode: str = "coop",
    difficulty: str = "medium",
    player_id: str = "p1",
    player_name: str = "Player 1",
    options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    gt = (game_type or "").strip().lower()
    if gt not in GAME_TYPES:
        raise ValueError(f"Unknown game type '{game_type}'.")

    clean_mode = (mode or "").strip().lower()
    if gt in ("crossword", "spectrum"):
        clean_mode = "coop"
    elif gt in ("trivia", "wordhunt"):
        clean_mode = "duel"
    elif clean_mode not in ("coop", "race"):
        clean_mode = "coop"

    opts = dict(options or {})
    code = _generate_room_code(conn)
    clean_pid = (player_id or "p1").strip()[:48]
    clean_pname = (player_name or "Player 1").strip()[:28]

    title, puzzle, state = _build_initial_puzzle_and_state(
        conn, gt, clean_mode, difficulty, opts, clean_pid
    )
    saved_opts = {k: v for k, v in opts.items() if k != "custom_word"}
    state["launch_options"] = saved_opts
    now = _now_iso()
    room: Dict[str, Any] = {
        "room_code": code,
        "game_type": gt,
        "mode": clean_mode,
        "title": title,
        "difficulty": (difficulty or "medium").strip().lower(),
        "status": "active",
        "players": [],
        "puzzle": puzzle,
        "state": state,
        "created_at": now,
        "updated_at": now,
    }
    _ensure_player_in_room(room, clean_pid, clean_pname, mark_connected=False)
    save_room(conn, room)
    return room


def join_room(
    conn: sqlite3.Connection,
    room_code: str,
    player_id: str,
    player_name: str = "",
    mark_connected: bool = False,
) -> Dict[str, Any]:
    room = load_room(conn, room_code)
    if room is None:
        raise ValueError(f"Room '{room_code}' was not found.")
    _ensure_player_in_room(room, player_id, player_name, mark_connected=mark_connected)
    room["updated_at"] = _now_iso()
    save_room(conn, room)
    return room


def leave_room_player(
    conn: sqlite3.Connection,
    room_code: str,
    player_id: str,
) -> Optional[Dict[str, Any]]:
    room = load_room(conn, room_code)
    if room is None:
        return None
    players = [p for p in (room.get("players") or []) if p.get("id") != player_id]
    room["players"] = players
    if room.get("game_type") == "spectrum":
        state = room.get("state") or {}
        if state.get("clue_giver_id") == player_id and players:
            state["clue_giver_id"] = players[0]["id"]
    room["updated_at"] = _now_iso()
    save_room(conn, room)
    return room


def _elapsed_from(iso_ts: Optional[str]) -> int:
    if not iso_ts:
        return 0
    try:
        t0 = datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
        return max(0, int((datetime.now(timezone.utc) - t0).total_seconds()))
    except Exception:
        return 0


def _unique_named_scores(room: Dict[str, Any], raw_scores: Dict[str, Any]) -> Dict[str, Any]:
    players_by_id = {p["id"]: str(p.get("name") or p["id"]) for p in (room.get("players") or [])}
    out: Dict[str, Any] = {}
    for pid, sc in raw_scores.items():
        base = players_by_id.get(pid, pid) or "Player"
        label = base
        idx = 2
        while label in out:
            label = f"{base} ({idx})"
            idx += 1
        out[label] = sc
    return out


def _record_completion_once(
    conn: sqlite3.Connection,
    room: Dict[str, Any],
    outcome: str,
    winner_name: str,
    scores: Dict[str, Any],
    duration_seconds: Optional[int] = None,
) -> None:
    state = room["state"]
    if state.get("recorded_history"):
        return
    state["recorded_history"] = True
    dur = duration_seconds if duration_seconds is not None else _elapsed_seconds(room)
    record_game_history(
        conn,
        room_code=room["room_code"],
        game_type=room["game_type"],
        mode=room["mode"],
        title=room["title"],
        difficulty=room["difficulty"],
        outcome=outcome,
        winner_name=winner_name,
        scores=scores,
        duration_seconds=dur,
    )


def apply_room_action(
    conn: sqlite3.Connection,
    room_code: str,
    player_id: str,
    action: str,
    payload: Optional[Dict[str, Any]] = None,
    player_name: str = "",
) -> Dict[str, Any]:
    room = load_room(conn, room_code)
    if room is None:
        raise ValueError(f"Room '{room_code}' not found.")

    player = _ensure_player_in_room(room, player_id, player_name, mark_connected=False)
    act = (action or "").strip().lower()
    data = dict(payload or {})
    gt = room["game_type"]
    mode = room["mode"]
    puzzle = room["puzzle"]
    state = room["state"]

    # Shared new_round / rematch across all games
    if act == "new_round":
        saved_opts = {
            k: v for k, v in (state.get("launch_options") or {}).items() if k != "custom_word"
        }
        new_opts = {**saved_opts, **data}
        if gt == "crossword":
            if "size" not in new_opts and puzzle.get("size"):
                new_opts["size"] = puzzle["size"]
            if "difficulty" not in new_opts and puzzle.get("difficulty"):
                new_opts["difficulty"] = puzzle["difficulty"]
            if "picture_pack_index" not in data and puzzle.get("picture_pack_index") is not None:
                pack_count = max(1, len(CURATED_PICTURE_PACKS))
                new_opts["picture_pack_index"] = (int(puzzle["picture_pack_index"]) + 1) % pack_count
        elif gt == "wordhunt":
            if "board_size" not in new_opts and puzzle.get("board_size"):
                new_opts["board_size"] = puzzle["board_size"]
            if "duration_seconds" not in new_opts and puzzle.get("duration_seconds"):
                new_opts["duration_seconds"] = puzzle["duration_seconds"]
            if "total_rounds" not in new_opts and puzzle.get("total_rounds"):
                new_opts["total_rounds"] = puzzle["total_rounds"]
        next_diff = str(new_opts.get("difficulty") or room["difficulty"] or "medium").strip().lower()
        next_mode = str(new_opts.get("mode") or mode or "coop").strip().lower()
        if gt in ("crossword", "spectrum"):
            next_mode = "coop"
        elif gt in ("trivia", "wordhunt"):
            next_mode = "duel"
        elif next_mode not in ("coop", "race"):
            next_mode = "coop"
        title, new_puzzle, new_state = _build_initial_puzzle_and_state(
            conn, gt, next_mode, next_diff, new_opts, player_id
        )
        new_state["launch_options"] = {k: v for k, v in new_opts.items() if k != "custom_word"}
        room["mode"] = next_mode
        room["difficulty"] = next_diff
        room["title"] = title
        room["status"] = "active"
        room["puzzle"] = new_puzzle
        room["state"] = new_state
        for p in room["players"]:
            _init_player_slot_if_needed(room, p["id"])
        room["updated_at"] = _now_iso()
        save_room(conn, room)
        return room

    # Shared live cursor update
    if act == "cursor":
        cursors = state.setdefault("cursors", {})
        cursors[player_id] = {
            "row": data.get("row"),
            "col": data.get("col"),
            "dir": data.get("dir", "across"),
            "name": player["name"],
            "color": player["color"],
        }
        room["updated_at"] = _now_iso()
        save_room(conn, room)
        return room

    # ------------------------------------------------------------------ SUDOKU
    if gt == "sudoku":
        if room["status"] == "completed" or (
            mode == "race" and (state.get("finished") or {}).get(player_id)
        ):
            return room
        givens = puzzle["givens"]
        solution = puzzle["solution"]
        if mode == "race":
            board = state["boards"][player_id]
            notes = state["notes"][player_id]
            undo_stack = state["undo_stacks"][player_id]
        else:
            board = state["board"]
            notes = state["notes"]
            undo_stack = state["undo_stack"]

        if act == "set_cell":
            r = int(data["row"])
            c = int(data["col"])
            val = int(data.get("value") or 0)
            if not (0 <= r < 9 and 0 <= c < 9) or not (0 <= val <= 9):
                raise ValueError("Invalid Sudoku cell or value.")
            if givens[r][c] != 0:
                raise ValueError("Given cells cannot be modified.")

            prev_val = board[r][c]
            prev_notes = list(notes[r][c])
            if prev_val == val and (val != 0 or not prev_notes):
                return room

            undo_stack.append({"r": r, "c": c, "val": prev_val, "notes": prev_notes})
            if len(undo_stack) > 40:
                del undo_stack[0]

            board[r][c] = val
            notes[r][c] = []
            if val != 0 and val != solution[r][c]:
                if mode == "race":
                    state["mistakes"][player_id] = state["mistakes"].get(player_id, 0) + 1
                else:
                    state["mistakes"] = state.get("mistakes", 0) + 1
            if mode == "race":
                state["last_hints"][player_id] = None
            else:
                state["last_hint"] = None

            if board == solution:
                if mode == "race":
                    state["finished"][player_id] = True
                    if room["status"] != "completed":
                        room["status"] = "completed"
                        state["winner_name"] = player["name"]
                        _record_completion_once(
                            conn,
                            room,
                            outcome="won",
                            winner_name=player["name"],
                            scores={
                                "winner": player["name"],
                                "mistakes": _unique_named_scores(room, state["mistakes"]),
                            },
                        )
                else:
                    room["status"] = "completed"
                    state["winner_name"] = "Couch Co-op"
                    _record_completion_once(
                        conn,
                        room,
                        outcome="coop_win",
                        winner_name="Couch Co-op",
                        scores={"mistakes": state["mistakes"], "hints_used": state["hints_used"]},
                    )

        elif act == "toggle_note":
            r = int(data["row"])
            c = int(data["col"])
            val = int(data["value"])
            if not (0 <= r < 9 and 0 <= c < 9) or not (1 <= val <= 9):
                raise ValueError("Invalid note coordinates or digit.")
            if givens[r][c] != 0 or board[r][c] != 0:
                return room
            cell_notes = list(notes[r][c])
            if val in cell_notes:
                cell_notes.remove(val)
            else:
                cell_notes.append(val)
                cell_notes.sort()
            notes[r][c] = cell_notes

        elif act == "undo":
            if undo_stack:
                last = undo_stack.pop()
                rr, cc = int(last["r"]), int(last["c"])
                if givens[rr][cc] == 0:
                    board[rr][cc] = int(last["val"])
                    notes[rr][cc] = list(last["notes"])

        elif act == "hint":
            hint = get_sudoku_hint(board, solution)
            if hint is not None:
                rr, cc, hval = hint["row"], hint["col"], hint["value"]
                board[rr][cc] = hval
                notes[rr][cc] = []
                if mode == "race":
                    state["hints_used"][player_id] = state["hints_used"].get(player_id, 0) + 1
                    state["last_hints"][player_id] = hint
                else:
                    state["hints_used"] = state.get("hints_used", 0) + 1
                    state["last_hint"] = hint

                if board == solution:
                    if mode == "race":
                        state["finished"][player_id] = True
                        if room["status"] != "completed":
                            room["status"] = "completed"
                            state["winner_name"] = player["name"]
                            _record_completion_once(
                                conn,
                                room,
                                "won",
                                player["name"],
                                {
                                    "winner": player["name"],
                                    "mistakes": _unique_named_scores(room, state["mistakes"]),
                                },
                            )
                    else:
                        room["status"] = "completed"
                        state["winner_name"] = "Couch Co-op"
                        _record_completion_once(
                            conn,
                            room,
                            "coop_win",
                            "Couch Co-op",
                            {"mistakes": state["mistakes"], "hints_used": state["hints_used"]},
                        )

        elif act == "check":
            # Wrong cells are already computed dynamically in projection
            pass

    # --------------------------------------------------------------- CROSSWORD
    elif gt == "crossword":
        solution = puzzle["solution"]
        grid = state["grid"]
        rows = puzzle["rows"]
        cols = puzzle["cols"]

        if act == "set_cell":
            if room["status"] == "completed":
                return room
            r = int(data["row"])
            c = int(data["col"])
            if not (0 <= r < rows and 0 <= c < cols) or solution[r][c] == "#":
                raise ValueError("Invalid crossword square.")
            if [r, c] in (state.get("starter_cells") or []) or [r, c] in (
                state.get("revealed_cells") or []
            ):
                return room
            raw_v = str(data.get("value") or "").strip().upper()
            letter = raw_v[0] if (raw_v and "A" <= raw_v[0] <= "Z") else ""
            is_pencil = bool(data.get("pencil", False))
            grid[r][c] = letter
            pencil_cells = state.setdefault("pencil_cells", [])
            cell_authors = state.setdefault("cell_authors", {})
            key_rc = f"{r},{c}"
            if letter:
                cell_authors[key_rc] = player_id
                if is_pencil:
                    if [r, c] not in pencil_cells:
                        pencil_cells.append([r, c])
                else:
                    if [r, c] in pencil_cells:
                        pencil_cells.remove([r, c])
            else:
                cell_authors.pop(key_rc, None)
                if [r, c] in pencil_cells:
                    pencil_cells.remove([r, c])

            state["checked_wrong"] = [
                pair for pair in (state.get("checked_wrong") or []) if pair != [r, c]
            ]
            state["status_msg"] = ""
            if grid == solution:
                state["pencil_cells"] = []
                room["status"] = "completed"
                state["completed_duration_seconds"] = _elapsed_seconds(room)
                state["status_msg"] = "Puzzle solved!"
                _record_completion_once(
                    conn,
                    room,
                    outcome="coop_win",
                    winner_name="Couch Co-op",
                    scores={"hints_used": state.get("hints_used", 0)},
                    duration_seconds=state["completed_duration_seconds"],
                )

        elif act == "ping_clue":
            state["last_ping"] = {
                "id": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
                "from_player_id": player_id,
                "from_name": player["name"],
                "from_color": player["color"],
                "emoji": str(data.get("emoji") or "🙋")[:8],
                "text": str(data.get("text") or "Look at this clue!")[:60],
                "clue_number": data.get("clue_number"),
                "direction": str(data.get("direction") or "across"),
                "row": data.get("row"),
                "col": data.get("col"),
                "created_at": _now_iso(),
            }

        elif act == "check":
            if room["status"] == "completed":
                return room
            wrong: List[List[int]] = []
            for r in range(rows):
                for c in range(cols):
                    if solution[r][c] == "#":
                        continue
                    if grid[r][c] and grid[r][c] != solution[r][c]:
                        wrong.append([r, c])
            state["checked_wrong"] = wrong
            if grid == solution:
                room["status"] = "completed"
                state["completed_duration_seconds"] = _elapsed_seconds(room)
                state["status_msg"] = "Everything looks right — puzzle solved!"
                _record_completion_once(
                    conn,
                    room,
                    "coop_win",
                    "Couch Co-op",
                    {"hints_used": state.get("hints_used", 0)},
                    duration_seconds=state["completed_duration_seconds"],
                )
            elif wrong:
                state["status_msg"] = f"Found {len(wrong)} letter(s) to double-check."
            else:
                state["status_msg"] = "All filled letters so far are correct!"

        elif act == "hint":
            if room["status"] == "completed":
                return room
            kind = str(data.get("kind") or "letter").lower()
            revealed = state.setdefault("revealed_cells", [])
            pencil_cells = state.setdefault("pencil_cells", [])
            revealed_targets: List[List[int]] = []
            if kind == "word" and data.get("cells"):
                requested = tuple(sorted((int(pair[0]), int(pair[1])) for pair in data["cells"]))
                valid_clue_coords = set()
                for dir_key in ("across", "down"):
                    dr, dc = (0, 1) if dir_key == "across" else (1, 0)
                    for item in (puzzle.get("clues") or {}).get(dir_key) or []:
                        rr0, cc0, L = int(item["row"]), int(item["col"]), int(item["length"])
                        coords = tuple(sorted((rr0 + step * dr, cc0 + step * dc) for step in range(L)))
                        valid_clue_coords.add(coords)
                if requested in valid_clue_coords:
                    revealed_changed = False
                    for rr, cc in requested:
                        if 0 <= rr < rows and 0 <= cc < cols and solution[rr][cc] != "#":
                            if grid[rr][cc] != solution[rr][cc] or [rr, cc] not in revealed:
                                revealed_changed = True
                            grid[rr][cc] = solution[rr][cc]
                            if [rr, cc] not in revealed:
                                revealed.append([rr, cc])
                            if [rr, cc] in pencil_cells:
                                pencil_cells.remove([rr, cc])
                            revealed_targets.append([rr, cc])
                    if revealed_changed:
                        state["hints_used"] = state.get("hints_used", 0) + 1
            else:
                tr = data.get("row")
                tc = data.get("col")
                target_cell = None
                if tr is not None and tc is not None:
                    rr, cc = int(tr), int(tc)
                    if (
                        0 <= rr < rows
                        and 0 <= cc < cols
                        and solution[rr][cc] != "#"
                        and [rr, cc] not in revealed
                        and [rr, cc] not in (state.get("starter_cells") or [])
                        and grid[rr][cc] != solution[rr][cc]
                    ):
                        target_cell = (rr, cc)
                if target_cell is None:
                    for rr in range(rows):
                        for cc in range(cols):
                            if solution[rr][cc] != "#" and grid[rr][cc] != solution[rr][cc]:
                                target_cell = (rr, cc)
                                break
                        if target_cell is not None:
                            break
                if target_cell is not None:
                    rr, cc = target_cell
                    grid[rr][cc] = solution[rr][cc]
                    if [rr, cc] not in revealed:
                        revealed.append([rr, cc])
                    if [rr, cc] in pencil_cells:
                        pencil_cells.remove([rr, cc])
                    revealed_targets.append([rr, cc])
                    state["hints_used"] = state.get("hints_used", 0) + 1

            if revealed_targets:
                state["checked_wrong"] = [
                    pair for pair in (state.get("checked_wrong") or []) if pair not in revealed_targets
                ]
            if grid == solution:
                state["pencil_cells"] = []
                room["status"] = "completed"
                state["completed_duration_seconds"] = _elapsed_seconds(room)
                state["status_msg"] = "Puzzle solved!"
                _record_completion_once(
                    conn,
                    room,
                    "coop_win",
                    "Couch Co-op",
                    {"hints_used": state.get("hints_used", 0)},
                    duration_seconds=state["completed_duration_seconds"],
                )

    # ------------------------------------------------------------------ WORDLE
    elif gt == "wordle":
        if act == "submit_guess":
            guess = str(data.get("word") or "").strip().upper()
            target = puzzle["target"]
            if len(guess) != 5 or not guess.isascii() or not guess.isalpha():
                raise ValueError("Guess must be 5 English letters.")
            if guess != target and not is_valid_wordle_guess(guess):
                raise ValueError("Not in the English dictionary.")
            statuses = evaluate_wordle_guess(guess, target)

            if mode == "race":
                pstate = state["player_states"][player_id]
                if pstate["won"] or pstate["lost"]:
                    raise ValueError("You have already finished this Wordle round.")
                if any(g.get("word") == guess for g in (pstate.get("guesses") or [])):
                    raise ValueError("Already guessed that word.")
                pstate["guesses"].append({"word": guess, "statuses": statuses})
                if guess == target:
                    pstate["won"] = True
                    if room["status"] != "completed":
                        room["status"] = "completed"
                        state["winner_name"] = player["name"]
                        _record_completion_once(
                            conn,
                            room,
                            outcome="won",
                            winner_name=player["name"],
                            scores={"guesses": len(pstate["guesses"]), "target": target},
                        )
                elif len(pstate["guesses"]) >= 6:
                    pstate["lost"] = True
                    all_done = all(
                        ps["won"] or ps["lost"] for ps in state["player_states"].values()
                    )
                    if all_done and room["status"] != "completed":
                        room["status"] = "completed"
                        _record_completion_once(
                            conn, room, outcome="lost", winner_name="", scores={"target": target}
                        )
            else:
                if state["won"] or state["lost"]:
                    raise ValueError("This Wordle round is already complete.")
                if any(g.get("word") == guess for g in (state.get("guesses") or [])):
                    raise ValueError("Already guessed that word.")
                state["guesses"].append(
                    {
                        "word": guess,
                        "statuses": statuses,
                        "by_player_id": player_id,
                        "by_name": player["name"],
                    }
                )
                if guess == target:
                    state["won"] = True
                    state["winner_name"] = "Couch Co-op"
                    room["status"] = "completed"
                    _record_completion_once(
                        conn,
                        room,
                        outcome="coop_win",
                        winner_name="Couch Co-op",
                        scores={"guesses": len(state["guesses"]), "target": target},
                    )
                elif len(state["guesses"]) >= 6:
                    state["lost"] = True
                    room["status"] = "completed"
                    _record_completion_once(
                        conn, room, outcome="lost", winner_name="", scores={"target": target}
                    )

    # ------------------------------------------------------------- CONNECTIONS
    elif gt == "connections":
        groups = puzzle["groups"]
        if mode == "race":
            pstate = state["player_states"][player_id]
            solved_cats = {g["category"] for g in (pstate.get("solved_groups") or [])}
            unsolved_tiles = {
                t for g in groups if g["category"] not in solved_cats for t in g["items"]
            }
            if act == "select_tiles":
                sel = [
                    str(x).strip().upper()
                    for x in (data.get("tiles") or [])
                    if str(x).strip().upper() in unsolved_tiles
                ]
                pstate["selections"] = sel[:4]
            elif act == "submit_group":
                if pstate["finished"]:
                    raise ValueError("Your Connections board is already finished.")
                sel = data.get("tiles") or pstate.get("selections") or []
                picked = sorted({str(x).strip().upper() for x in sel if str(x).strip()})
                if len(picked) != 4 or not set(picked).issubset(unsolved_tiles):
                    raise ValueError("Select 4 unsolved tiles before submitting.")
                if picked in pstate["guess_history"]:
                    pstate["last_feedback"] = "Already guessed that combination!"
                    save_room(conn, room)
                    return room
                pstate["guess_history"].append(picked)
                res = evaluate_connections_guess(picked, groups)
                pstate["selections"] = []
                if res["matched"]:
                    pstate["solved_groups"].append(res["group"])
                    pstate["last_feedback"] = f"Solved: {res['group']['category']}"
                    if len(pstate["solved_groups"]) == 4:
                        pstate["finished"] = True
                        if room["status"] != "completed":
                            room["status"] = "completed"
                            state["winner_name"] = player["name"]
                            _record_completion_once(
                                conn,
                                room,
                                outcome="won",
                                winner_name=player["name"],
                                scores={"mistakes_left": pstate["mistakes_left"]},
                            )
                else:
                    pstate["mistakes_left"] = max(0, int(pstate["mistakes_left"]) - 1)
                    pstate["last_feedback"] = (
                        "One away!" if res["one_away"] else "Not a matching group."
                    )
                    if pstate["mistakes_left"] == 0:
                        pstate["finished"] = True
                        if all(ps["finished"] for ps in state["player_states"].values()):
                            room["status"] = "completed"
                            _record_completion_once(
                                conn, room, outcome="lost", winner_name="", scores={}
                            )
        else:
            solved_cats = {g["category"] for g in (state.get("solved_groups") or [])}
            unsolved_tiles = {
                t for g in groups if g["category"] not in solved_cats for t in g["items"]
            }
            if act == "select_tiles":
                sel = [
                    str(x).strip().upper()
                    for x in (data.get("tiles") or [])
                    if str(x).strip().upper() in unsolved_tiles
                ]
                state.setdefault("selections", {})[player_id] = sel[:4]
            elif act == "submit_group":
                if room["status"] == "completed":
                    raise ValueError("This Connections board is already finished.")
                sel = data.get("tiles") or (state.get("selections") or {}).get(player_id) or []
                picked = sorted({str(x).strip().upper() for x in sel if str(x).strip()})
                if len(picked) != 4 or not set(picked).issubset(unsolved_tiles):
                    raise ValueError("Select 4 unsolved tiles before submitting.")
                if picked in (state.get("guess_history") or []):
                    state["last_feedback"] = "Already guessed that combination!"
                    save_room(conn, room)
                    return room
                state.setdefault("guess_history", []).append(picked)
                res = evaluate_connections_guess(picked, groups)
                # Remove picked tiles from everyone's live selection
                for pid_k, cur_sel in (state.get("selections") or {}).items():
                    state["selections"][pid_k] = [t for t in cur_sel if t not in picked]
                if res["matched"]:
                    state["solved_groups"].append(res["group"])
                    state["last_feedback"] = f"{player['name']} solved: {res['group']['category']}!"
                    if len(state["solved_groups"]) == 4:
                        room["status"] = "completed"
                        state["winner_name"] = "Couch Co-op"
                        _record_completion_once(
                            conn,
                            room,
                            outcome="coop_win",
                            winner_name="Couch Co-op",
                            scores={"mistakes_left": state["mistakes_left"]},
                        )
                else:
                    state["mistakes_left"] = max(0, int(state["mistakes_left"]) - 1)
                    state["last_feedback"] = (
                        "One away!" if res["one_away"] else "Not quite — try another combo."
                    )
                    if state["mistakes_left"] == 0:
                        room["status"] = "completed"
                        _record_completion_once(
                            conn, room, outcome="lost", winner_name="", scores={}
                        )

    # ---------------------------------------------------------------- SPECTRUM
    elif gt == "spectrum":
        rounds = puzzle["rounds"]
        r_idx = int(state.get("round_index") or 0)
        cur_round = rounds[r_idx]
        clue_giver_id = str(state.get("clue_giver_id") or "")
        players = room.get("players") or []

        if act == "set_clue":
            if player_id != clue_giver_id:
                raise ValueError("Only the current Clue Giver can enter the clue.")
            state["clue_text"] = str(data.get("clue") or "").strip()[:80]

        elif act == "set_dial":
            if len(players) >= 2 and player_id == clue_giver_id:
                return room
            if state.get("phase") == "guessing":
                pos = max(0, min(100, int(data.get("position", 50))))
                state["dial_position"] = pos

        elif act == "lock_guess":
            if len(players) >= 2 and player_id == clue_giver_id:
                return room
            if state.get("phase") != "guessing":
                return room
            pos = max(0, min(100, int(data.get("position", state.get("dial_position", 50)))))
            state["dial_position"] = pos
            pts, label = score_spectrum(cur_round["target"], pos)
            state["phase"] = "revealed"
            state["round_points"] = pts
            state["round_label"] = label
            state["team_score"] = int(state.get("team_score") or 0) + pts
            state.setdefault("round_history", []).append(
                {
                    "round_num": cur_round["round_num"],
                    "left": cur_round["left"],
                    "right": cur_round["right"],
                    "clue": state.get("clue_text") or "",
                    "target": cur_round["target"],
                    "guess": pos,
                    "points": pts,
                    "label": label,
                }
            )
            if r_idx + 1 >= len(rounds):
                room["status"] = "completed"
                _record_completion_once(
                    conn,
                    room,
                    outcome="coop_win",
                    winner_name="Couch Co-op",
                    scores={"team_score": state["team_score"], "rounds": len(rounds)},
                )

        elif act == "next_round":
            if state.get("phase") != "revealed":
                return room
            if r_idx + 1 < len(rounds):
                state["round_index"] = r_idx + 1
                state["phase"] = "guessing"
                state["clue_text"] = ""
                state["dial_position"] = 50
                state["round_points"] = 0
                state["round_label"] = ""
                if len(players) >= 2:
                    ids = [p["id"] for p in players]
                    if clue_giver_id in ids:
                        next_i = (ids.index(clue_giver_id) + 1) % len(ids)
                        state["clue_giver_id"] = ids[next_i]
                    else:
                        state["clue_giver_id"] = ids[0]

    # ------------------------------------------------------------------ TRIVIA
    elif gt == "trivia":
        questions = puzzle["questions"]
        q_idx = int(state.get("q_index") or 0)
        cur_q = questions[q_idx]

        def _finalize_question_reveal() -> None:
            correct_idx = int(cur_q["correct_index"])
            answers = state.setdefault("answers", {})
            scores = state.setdefault("scores", {})
            streak = state.setdefault("streak", {})
            awards: Dict[str, int] = {}
            for p in room.get("players") or []:
                pid = p["id"]
                picked = answers.get(pid)
                if picked is not None and int(picked) == correct_idx:
                    cur_s = int(streak.get(pid, 0)) + 1
                    streak[pid] = cur_s
                    pts = 10 + (2 if cur_s >= 2 else 0)
                    scores[pid] = int(scores.get(pid, 0)) + pts
                    awards[pid] = pts
                else:
                    streak[pid] = 0
                    awards[pid] = 0
            state["last_awards"] = awards
            state["phase"] = "revealed"

            if q_idx + 1 >= len(questions):
                room["status"] = "completed"
                named_scores = _unique_named_scores(room, scores)
                top_name = ""
                outcome = "won"
                history_winner = ""
                if named_scores:
                    sorted_s = sorted(named_scores.items(), key=lambda kv: -kv[1])
                    if len(sorted_s) >= 2 and sorted_s[0][1] == sorted_s[1][1]:
                        top_name = "Tie"
                        outcome = "tie"
                        history_winner = ""
                    else:
                        top_name = sorted_s[0][0]
                        history_winner = top_name
                state["winner_name"] = top_name
                _record_completion_once(
                    conn,
                    room,
                    outcome=outcome,
                    winner_name=history_winner,
                    scores=named_scores,
                )

        if act == "lock_answer":
            if state.get("phase") != "answering":
                return room
            opt = int(data["option_index"])
            if not (0 <= opt <= 3):
                raise ValueError("Invalid option index.")
            state.setdefault("answers", {})[player_id] = opt
            required_ids = [p["id"] for p in (room.get("players") or [])]
            if required_ids and all(pid in state["answers"] for pid in required_ids):
                _finalize_question_reveal()

        elif act == "reveal_question":
            if state.get("phase") == "answering":
                _finalize_question_reveal()

        elif act == "next_question":
            if state.get("phase") != "revealed" or room["status"] == "completed":
                return room
            if q_idx + 1 < len(questions):
                state["q_index"] = q_idx + 1
                state["phase"] = "answering"
                state["answers"] = {}
                state["last_awards"] = {}

    # --------------------------------------------------------------- WORD HUNT
    elif gt == "wordhunt":
        board = puzzle["board"]
        min_word_len = int(state.get("min_word_len") or puzzle.get("min_word_len") or 3)
        wbp = state.setdefault("words_by_player", {})
        feedback_map = state.setdefault("last_word_feedback", {})

        def _finalize_wordhunt_round() -> None:
            if state.get("phase") != "playing":
                return
            reconciled = reconcile_wordhunt_scores(wbp, board=board, min_len=min_word_len)
            missed_summary = compute_wordhunt_missed_summary(
                board, wbp, min_len=min_word_len, limit=20
            )
            state["reconciled"] = reconciled
            state["missed_words"] = missed_summary["missed_words"]
            state["board_stats"] = {
                "total_possible_words": missed_summary["total_possible_words"],
                "total_possible_points": missed_summary["total_possible_points"],
                "found_unique_total": missed_summary["found_unique_total"],
            }
            match_scores = state.setdefault("match_scores", {})
            for p in room.get("players") or []:
                pid = p["id"]
                pts = int((reconciled.get(pid) or {}).get("score", 0))
                match_scores[pid] = int(match_scores.get(pid, 0)) + pts
            r_idx = int(state.get("round_index") or 0)
            total_r = int(state.get("total_rounds") or 1)
            state.setdefault("round_history", []).append(
                {
                    "round_num": r_idx + 1,
                    "scores": {pid: (reconciled.get(pid) or {}).get("score", 0) for pid in match_scores},
                }
            )
            state["phase"] = "results"
            state["paused"] = False
            state["remaining_seconds_paused"] = None
            state["paused_by"] = ""

            if r_idx + 1 >= total_r:
                room["status"] = "completed"
                named_scores = _unique_named_scores(room, match_scores)
                top_name = ""
                outcome = "won"
                history_winner = ""
                if named_scores:
                    sorted_s = sorted(named_scores.items(), key=lambda kv: -kv[1])
                    if len(sorted_s) >= 2 and sorted_s[0][1] == sorted_s[1][1]:
                        top_name = "Tie"
                        outcome = "tie"
                        history_winner = ""
                    else:
                        top_name = sorted_s[0][0]
                        history_winner = top_name
                state["winner_name"] = top_name
                total_dur = _elapsed_from(state.get("match_started_at") or room.get("created_at"))
                _record_completion_once(
                    conn,
                    room,
                    outcome=outcome,
                    winner_name=history_winner,
                    scores=named_scores,
                    duration_seconds=total_dur,
                )

        if act == "submit_word":
            if state.get("phase") != "playing":
                raise ValueError("Word Hunt round has already ended.")
            # Auto-finalize if timer already expired
            if state.get("paused"):
                feedback_map[player_id] = {
                    "word": str(data.get("word") or "").strip().upper(),
                    "accepted": False,
                    "reason": "Game is paused — resume first.",
                }
                room["updated_at"] = _now_iso()
                save_room(conn, room)
                return room

            dur = int(state.get("duration_seconds") or 120)
            if _elapsed_seconds(room) > dur + 2:
                _finalize_wordhunt_round()
                room["updated_at"] = _now_iso()
                save_room(conn, room)
                return room

            raw_w = str(data.get("word") or "").strip().upper()
            clean_w = "".join(ch for ch in raw_w if "A" <= ch <= "Z")
            if len(clean_w) < min_word_len:
                feedback_map[player_id] = {
                    "word": clean_w,
                    "accepted": False,
                    "reason": f"Must be at least {min_word_len} letters.",
                }
            else:
                player_words = list(wbp.get(player_id) or [])
                if clean_w in player_words:
                    feedback_map[player_id] = {
                        "word": clean_w,
                        "accepted": False,
                        "reason": "Already found!",
                    }
                elif not is_valid_boggle_word(clean_w):
                    feedback_map[player_id] = {
                        "word": clean_w,
                        "accepted": False,
                        "reason": "Not in the English dictionary.",
                    }
                else:
                    path = find_word_on_board(board, clean_w, min_len=min_word_len)
                    if path is None:
                        feedback_map[player_id] = {
                            "word": clean_w,
                            "accepted": False,
                            "reason": "Not traceable on this board.",
                        }
                    else:
                        player_words.append(clean_w)
                        wbp[player_id] = player_words
                        pts = score_boggle_word(clean_w)
                        feedback_map[player_id] = {
                            "word": clean_w,
                            "accepted": True,
                            "reason": f"+{pts} pt(s) queued",
                        }

        elif act == "toggle_pause":
            if state.get("phase") == "playing":
                if state.get("paused"):
                    dur = int(state.get("duration_seconds") or 120)
                    rem = int(state.get("remaining_seconds_paused") if state.get("remaining_seconds_paused") is not None else dur)
                    elapsed_target = max(0, dur - rem)
                    state["round_started_at"] = (
                        datetime.now(timezone.utc) - timedelta(seconds=elapsed_target)
                    ).isoformat()
                    state["paused"] = False
                    state["remaining_seconds_paused"] = None
                    state["paused_by"] = ""
                else:
                    dur = int(state.get("duration_seconds") or 120)
                    raw_rem = dur - _elapsed_seconds(room)
                    if raw_rem <= 0:
                        _finalize_wordhunt_round()
                    else:
                        state["paused"] = True
                        state["remaining_seconds_paused"] = raw_rem
                        state["paused_by"] = player["name"]

        elif act == "finish_round":
            if state.get("phase") == "playing":
                force_end = bool(data.get("force", True))
                rf = state.setdefault("ready_finish", {})
                rf[player_id] = True
                all_ready = all(rf.get(p["id"], False) for p in (room.get("players") or []))
                if force_end or all_ready:
                    _finalize_wordhunt_round()

        elif act == "next_round":
            r_idx = int(state.get("round_index") or 0)
            total_r = int(state.get("total_rounds") or 1)
            if state.get("phase") == "results" and r_idx + 1 < total_r:
                next_puzzle = generate_wordhunt(
                    board_size=int(state.get("board_size") or puzzle.get("board_size") or 4),
                    duration_seconds=int(state.get("duration_seconds") or 120),
                    min_word_len=min_word_len,
                    total_rounds=total_r,
                )
                room["puzzle"] = next_puzzle
                state["round_index"] = r_idx + 1
                state["phase"] = "playing"
                state["paused"] = False
                state["remaining_seconds_paused"] = None
                state["paused_by"] = ""
                state["round_started_at"] = _now_iso()
                state["words_by_player"] = {p["id"]: [] for p in (room.get("players") or [])}
                state["ready_finish"] = {p["id"]: False for p in (room.get("players") or [])}
                state["last_word_feedback"] = {}
                state["reconciled"] = {}
                state["missed_words"] = []
                state["board_stats"] = {}

    room["updated_at"] = _now_iso()
    save_room(conn, room)
    return room


def _project_puzzle_image(puzzle: Dict[str, Any], is_completed: bool) -> Dict[str, Any]:
    img = puzzle.get("image_data_url")
    if not img:
        return {}
    hide_cap = bool(puzzle.get("hide_caption_until_solved", True))
    caption = puzzle.get("image_caption") if (is_completed or not hide_cap) else None
    return {
        "image_data_url": img,
        "image_caption": caption,
        "image_subject": puzzle.get("image_subject") or puzzle.get("theme") or "",
    }


def project_room_for_player(room: Dict[str, Any], player_id: str) -> Dict[str, Any]:
    """Filter room state so hidden answers or opponent secrets are NEVER sent prematurely."""
    gt = room["game_type"]
    mode = room["mode"]
    puzzle = room.get("puzzle") or {}
    state = room.get("state") or {}
    players = room.get("players") or []
    is_completed = room.get("status") == "completed"

    base: Dict[str, Any] = {
        "room_code": room["room_code"],
        "game_type": gt,
        "mode": mode,
        "title": room["title"],
        "difficulty": room["difficulty"],
        "status": room["status"],
        "players": players,
        "created_at": room["created_at"],
        "updated_at": room["updated_at"],
    }

    if gt == "sudoku":
        givens = puzzle["givens"]
        solution = puzzle["solution"]
        if mode == "race":
            boards = state.get("boards") or {}
            my_board = boards.get(player_id) or [row[:] for row in givens]
            my_notes = (state.get("notes") or {}).get(player_id) or [[[] for _ in range(9)] for _ in range(9)]
            my_mistakes = int((state.get("mistakes") or {}).get(player_id, 0))
            my_hints = int((state.get("hints_used") or {}).get(player_id, 0))
            my_hint_obj = (state.get("last_hints") or {}).get(player_id)

            total_blanks = sum(1 for r in range(9) for c in range(9) if givens[r][c] == 0)
            progress = []
            for p in players:
                pid = p["id"]
                pb = boards.get(pid) or givens
                filled = sum(1 for r in range(9) for c in range(9) if givens[r][c] == 0 and pb[r][c] != 0)
                pct = int(round((filled / total_blanks) * 100)) if total_blanks else 100
                progress.append(
                    {
                        "id": pid,
                        "name": p["name"],
                        "color": p["color"],
                        "pct": pct,
                        "mistakes": int((state.get("mistakes") or {}).get(pid, 0)),
                        "finished": bool((state.get("finished") or {}).get(pid, False)),
                    }
                )
            board_for_errors = my_board
            proj_state: Dict[str, Any] = {
                "board": my_board,
                "notes": my_notes,
                "mistakes": my_mistakes,
                "hints_used": my_hints,
                "last_hint": my_hint_obj,
                "partner_progress": progress,
                "cursors": {},
            }
        else:
            board_for_errors = state.get("board") or [row[:] for row in givens]
            proj_state = {
                "board": board_for_errors,
                "notes": state.get("notes") or [[[] for _ in range(9)] for _ in range(9)],
                "mistakes": int(state.get("mistakes") or 0),
                "hints_used": int(state.get("hints_used") or 0),
                "last_hint": state.get("last_hint"),
                "cursors": state.get("cursors") or {},
            }

        wrong_cells = [
            [r, c]
            for r in range(9)
            for c in range(9)
            if givens[r][c] == 0
            and board_for_errors[r][c] != 0
            and board_for_errors[r][c] != solution[r][c]
        ]
        proj_state["wrong_cells"] = wrong_cells
        proj_state["winner_name"] = state.get("winner_name") or ""

        base["puzzle"] = {
            "difficulty": puzzle.get("difficulty"),
            "daily": puzzle.get("daily"),
            "title": puzzle.get("title"),
            "clues_count": puzzle.get("clues_count"),
            "givens": givens,
        }
        base["state"] = proj_state
        return base

    if gt == "crossword":
        rows = puzzle["rows"]
        cols = puzzle["cols"]
        sol = puzzle["solution"]
        grid = state.get("grid") or [
            ["#" if sol[r][c] == "#" else "" for c in range(cols)] for r in range(rows)
        ]
        blanks_mask = [["#" if sol[r][c] == "#" else "." for c in range(cols)] for r in range(rows)]
        raw_clues = puzzle.get("clues") or {}

        # Track filled / exact-solved clues + overall progress + player contributions
        solved_clue_keys: List[str] = []
        filled_clue_keys: List[str] = []
        for dir_key in ("across", "down"):
            for item in raw_clues.get(dir_key) or []:
                num = item["number"]
                rr0, cc0, L = int(item["row"]), int(item["col"]), int(item["length"])
                dr, dc = (0, 1) if dir_key == "across" else (1, 0)
                all_filled = True
                all_exact = True
                for step in range(L):
                    rr = rr0 + step * dr
                    cc = cc0 + step * dc
                    ch = str(grid[rr][cc] or "")
                    if not ch:
                        all_filled = False
                        all_exact = False
                    elif ch != sol[rr][cc]:
                        all_exact = False
                ckey = f"{num}-{dir_key}"
                if all_filled:
                    filled_clue_keys.append(ckey)
                if all_exact:
                    solved_clue_keys.append(ckey)

        total_play_cells = sum(
            1 for r in range(rows) for c in range(cols) if sol[r][c] != "#"
        )
        filled_count = sum(
            1 for r in range(rows) for c in range(cols) if sol[r][c] != "#" and bool(grid[r][c])
        )
        cell_authors = state.get("cell_authors") or {}
        author_counts: Dict[str, int] = {}
        for _, pid in cell_authors.items():
            author_counts[pid] = author_counts.get(pid, 0) + 1
        contributions = [
            {
                "id": p["id"],
                "name": p["name"],
                "color": p["color"],
                "cells_filled": author_counts.get(p["id"], 0),
            }
            for p in players
        ]

        def _sanitize_clue_list(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            out = []
            for item in items:
                copy_item = {
                    "number": item["number"],
                    "direction": item["direction"],
                    "row": item["row"],
                    "col": item["col"],
                    "length": item["length"],
                    "clue": item["clue"],
                }
                if is_completed:
                    copy_item["answer"] = item.get("answer")
                out.append(copy_item)
            return out

        base["puzzle"] = {
            "title": puzzle["title"],
            "theme": puzzle["theme"],
            "size": puzzle["size"],
            "difficulty": puzzle.get("difficulty") or "medium",
            "rows": rows,
            "cols": cols,
            "mask": blanks_mask,
            "numbers": puzzle["numbers"],
            "clues": {
                "across": _sanitize_clue_list(raw_clues.get("across") or []),
                "down": _sanitize_clue_list(raw_clues.get("down") or []),
            },
            **_project_puzzle_image(puzzle, is_completed),
        }
        base["state"] = {
            "round_started_at": state.get("round_started_at") or room["created_at"],
            "completed_duration_seconds": state.get("completed_duration_seconds"),
            "grid": grid,
            "starter_cells": state.get("starter_cells") or [],
            "checked_wrong": state.get("checked_wrong") or [],
            "revealed_cells": state.get("revealed_cells") or [],
            "pencil_cells": state.get("pencil_cells") or [],
            "last_ping": state.get("last_ping"),
            "solved_clue_keys": solved_clue_keys,
            "filled_clue_keys": filled_clue_keys,
            "filled_count": filled_count,
            "total_play_cells": total_play_cells,
            "contributions": contributions,
            "hints_used": int(state.get("hints_used") or 0),
            "cursors": state.get("cursors") or {},
            "status_msg": state.get("status_msg") or "",
        }
        return base

    if gt == "wordle":
        target = puzzle.get("target")
        if mode == "race":
            pstates = state.get("player_states") or {}
            mine = pstates.get(player_id) or {"guesses": [], "won": False, "lost": False}
            reveal_target = bool(mine["won"] or mine["lost"])
            partner_grids = []
            for p in players:
                pid = p["id"]
                if pid == player_id:
                    continue
                ps = pstates.get(pid) or {"guesses": [], "won": False, "lost": False}
                partner_grids.append(
                    {
                        "id": pid,
                        "name": p["name"],
                        "color": p["color"],
                        "won": bool(ps["won"]),
                        "lost": bool(ps["lost"]),
                        "color_grid": [g["statuses"] for g in (ps.get("guesses") or [])],
                    }
                )
            base["puzzle"] = {
                "title": puzzle["title"],
                "daily": puzzle.get("daily"),
                "target": target if reveal_target else None,
            }
            base["state"] = {
                "guesses": mine["guesses"],
                "won": bool(mine["won"]),
                "lost": bool(mine["lost"]),
                "winner_name": state.get("winner_name") or "",
                "partner_grids": partner_grids,
            }
        else:
            reveal_target = bool(state.get("won") or state.get("lost") or is_completed)
            base["puzzle"] = {
                "title": puzzle["title"],
                "daily": puzzle.get("daily"),
                "target": target if reveal_target else None,
            }
            base["state"] = {
                "guesses": state.get("guesses") or [],
                "won": bool(state.get("won")),
                "lost": bool(state.get("lost")),
                "winner_name": state.get("winner_name") or "",
            }
        return base

    if gt == "connections":
        all_groups = puzzle.get("groups") or []
        if mode == "race":
            pstates = state.get("player_states") or {}
            mine = pstates.get(player_id) or {
                "solved_groups": [],
                "mistakes_left": 4,
                "selections": [],
                "last_feedback": "",
                "finished": False,
            }
            reveal_all = bool(mine.get("finished"))
            solved_cats = {g["category"] for g in (mine.get("solved_groups") or [])}
            visible_groups = all_groups if reveal_all else [g for g in all_groups if g["category"] in solved_cats]
            partner_progress = [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "color": p["color"],
                    "solved_count": len((pstates.get(p["id"]) or {}).get("solved_groups") or []),
                    "mistakes_left": int((pstates.get(p["id"]) or {}).get("mistakes_left", 4)),
                    "finished": bool((pstates.get(p["id"]) or {}).get("finished", False)),
                }
                for p in players
                if p["id"] != player_id
            ]
            solved_items = {it for g in (mine.get("solved_groups") or []) for it in g["items"]}
            base["puzzle"] = {
                "title": puzzle["title"],
                "tiles": [t for t in puzzle["tiles"] if t not in solved_items],
                "groups": visible_groups,
                **_project_puzzle_image(puzzle, bool(mine.get("finished"))),
            }
            base["state"] = {
                "solved_groups": mine["solved_groups"],
                "mistakes_left": int(mine["mistakes_left"]),
                "my_selection": mine.get("selections") or [],
                "partner_selections": {},
                "last_feedback": mine.get("last_feedback") or "",
                "finished": bool(mine.get("finished")),
                "winner_name": state.get("winner_name") or "",
                "partner_progress": partner_progress,
            }
        else:
            solved_groups = state.get("solved_groups") or []
            mistakes_left = int(state.get("mistakes_left", 4))
            reveal_all = bool(mistakes_left == 0 or is_completed)
            solved_cats = {g["category"] for g in solved_groups}
            visible_groups = all_groups if reveal_all else [g for g in all_groups if g["category"] in solved_cats]
            solved_items = {it for g in solved_groups for it in g["items"]}
            selections = state.get("selections") or {}
            base["puzzle"] = {
                "title": puzzle["title"],
                "tiles": [t for t in puzzle["tiles"] if t not in solved_items],
                "groups": visible_groups,
                **_project_puzzle_image(puzzle, is_completed),
            }
            base["state"] = {
                "solved_groups": solved_groups,
                "mistakes_left": mistakes_left,
                "my_selection": selections.get(player_id) or [],
                "partner_selections": {k: v for k, v in selections.items() if k != player_id},
                "last_feedback": state.get("last_feedback") or "",
                "finished": bool(len(solved_groups) == 4 or mistakes_left == 0),
                "winner_name": state.get("winner_name") or "",
            }
        return base

    if gt == "spectrum":
        rounds = puzzle["rounds"]
        r_idx = int(state.get("round_index") or 0)
        cur_round = rounds[r_idx]
        phase = str(state.get("phase") or "guessing")
        clue_giver_id = str(state.get("clue_giver_id") or "")
        can_see_target = (player_id == clue_giver_id) or (phase == "revealed")
        base["puzzle"] = {
            "title": puzzle["title"],
            "total_rounds": len(rounds),
            **_project_puzzle_image(puzzle, is_completed),
        }
        base["state"] = {
            "round_index": r_idx,
            "round_num": cur_round["round_num"],
            "left": cur_round["left"],
            "right": cur_round["right"],
            "target": cur_round["target"] if can_see_target else None,
            "clue_giver_id": clue_giver_id,
            "clue_text": state.get("clue_text") or "",
            "dial_position": int(state["dial_position"]) if state.get("dial_position") is not None else 50,
            "phase": phase,
            "team_score": int(state.get("team_score") or 0),
            "round_points": int(state.get("round_points") or 0),
            "round_label": state.get("round_label") or "",
            "round_history": state.get("round_history") or [],
        }
        return base

    if gt == "trivia":
        questions = puzzle["questions"]
        q_idx = int(state.get("q_index") or 0)
        cur_q = questions[q_idx]
        phase = str(state.get("phase") or "answering")
        answers = state.get("answers") or {}
        base["puzzle"] = {
            "title": puzzle["title"],
            "category": puzzle.get("category"),
            "total_questions": len(questions),
            **_project_puzzle_image(puzzle, is_completed),
        }
        base["state"] = {
            "q_index": q_idx,
            "phase": phase,
            "question": cur_q["question"],
            "options": cur_q["options"],
            "correct_index": cur_q["correct_index"] if phase == "revealed" else None,
            "fun_fact": cur_q.get("fun_fact", "") if phase == "revealed" else "",
            "my_answer": answers.get(player_id),
            "locked_players": {p["id"]: (p["id"] in answers) for p in players},
            "all_answers": answers if phase == "revealed" else {},
            "scores": state.get("scores") or {},
            "streak": state.get("streak") or {},
            "last_awards": state.get("last_awards") or {},
            "winner_name": state.get("winner_name") or "",
        }
        return base

    if gt == "wordhunt":
        phase = str(state.get("phase") or "playing")
        wbp = state.get("words_by_player") or {}
        my_words = [
            {"word": w, "points": score_boggle_word(w)}
            for w in (wbp.get(player_id) or [])
        ]
        counts = {p["id"]: len(wbp.get(p["id"]) or []) for p in players}
        base["puzzle"] = {
            "title": puzzle["title"],
            "board": puzzle["board"],
            "board_size": int(puzzle.get("board_size") or len(puzzle["board"])),
            "min_word_len": int(puzzle.get("min_word_len") or 3),
            "duration_seconds": int(puzzle.get("duration_seconds") or 120),
            "total_rounds": int(puzzle.get("total_rounds") or state.get("total_rounds") or 1),
        }
        base["state"] = {
            "phase": phase,
            "paused": bool(state.get("paused", False)),
            "remaining_seconds_paused": state.get("remaining_seconds_paused"),
            "paused_by": state.get("paused_by") or "",
            "winner_name": state.get("winner_name") or "",
            "round_started_at": state.get("round_started_at"),
            "duration_seconds": int(state.get("duration_seconds") or 120),
            "min_word_len": int(state.get("min_word_len") or puzzle.get("min_word_len") or 3),
            "round_index": int(state.get("round_index") or 0),
            "total_rounds": int(state.get("total_rounds") or puzzle.get("total_rounds") or 1),
            "match_scores": state.get("match_scores") or {},
            "round_history": state.get("round_history") or [],
            "my_words": my_words,
            "player_word_counts": counts,
            "last_feedback": (state.get("last_word_feedback") or {}).get(player_id),
            "ready_finish": state.get("ready_finish") or {},
            "reconciled": (state.get("reconciled") or {}) if phase == "results" else {},
            "missed_words": (state.get("missed_words") or []) if phase == "results" else [],
            "board_stats": (state.get("board_stats") or {}) if phase == "results" else {},
        }
        return base

    return base


class RoomHub:
    """Thread-safe / asyncio-loop WebSocket fanout manager projecting per-player views."""

    def __init__(self) -> None:
        self._rooms: Dict[str, Dict[str, Set[WebSocket]]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, room_code: str, player_id: str, ws: WebSocket) -> None:
        await ws.accept()
        code = room_code.upper()
        async with self._lock:
            by_player = self._rooms.setdefault(code, {})
            by_player.setdefault(player_id, set()).add(ws)

    async def disconnect(self, room_code: str, player_id: str, ws: WebSocket) -> bool:
        code = room_code.upper()
        async with self._lock:
            by_player = self._rooms.get(code)
            if not by_player:
                return False
            sockets = by_player.get(player_id)
            if sockets:
                sockets.discard(ws)
                if not sockets:
                    del by_player[player_id]
            still_connected = bool(by_player.get(player_id))
            if not by_player:
                del self._rooms[code]
            return still_connected

    async def close_room(self, room_code: str) -> None:
        code = room_code.upper()
        async with self._lock:
            by_player = self._rooms.pop(code, None)
        if not by_player:
            return
        for sockets in by_player.values():
            for ws in list(sockets):
                try:
                    await ws.close(code=4404)
                except Exception:
                    pass

    async def send_personal_state(self, ws: WebSocket, room: Dict[str, Any], player_id: str) -> None:
        projected = project_room_for_player(room, player_id)
        await ws.send_json({"type": "state", "room": projected})

    async def broadcast_room(self, room: Dict[str, Any]) -> None:
        code = str(room["room_code"]).upper()
        async with self._lock:
            by_player = self._rooms.get(code)
            if not by_player:
                return
            targets = [(pid, list(sockets)) for pid, sockets in by_player.items()]

        stale: List[tuple[str, WebSocket]] = []
        for pid, sockets in targets:
            projected = project_room_for_player(room, pid)
            envelope = {"type": "state", "room": projected}
            for ws in sockets:
                try:
                    await ws.send_json(envelope)
                except Exception:
                    stale.append((pid, ws))

        if stale:
            async with self._lock:
                by_player = self._rooms.get(code)
                if by_player is not None:
                    for pid, ws in stale:
                        if pid in by_player:
                            by_player[pid].discard(ws)
                            if not by_player[pid]:
                                del by_player[pid]
                    if not by_player:
                        self._rooms.pop(code, None)


ROOM_HUB = RoomHub()
