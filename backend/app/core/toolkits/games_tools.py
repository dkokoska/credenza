from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Tuple

from ...apps.games.ai_themes import generate_custom_theme_puzzle
from ...apps.games.db import (
    delete_custom_puzzle,
    get_games_connection,
    get_scoreboard_summary,
    list_active_rooms,
    list_custom_puzzles,
    list_game_history,
    load_room,
    save_custom_puzzle,
)
from ...apps.games.puzzles import (
    get_sudoku_hint,
    list_crossword_themes,
    list_picture_packs,
)
from ...apps.games.rooms import create_room
from ..agent_runtime import SamplePromptSpec, add_action_card

GAMES_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_active_game_rooms",
        "description": "List open/active Parlor Wi-Fi rooms with their 4-letter codes, titles, game types, and joined players.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "launch_game_room",
        "description": (
            "Create and launch a live Parlor Wi-Fi room for any of the 7 games "
            "(connections, crossword, spectrum, sudoku, trivia, wordhunt, wordle) and return a clickable join card."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {
                    "type": "STRING",
                    "description": "One of: connections, crossword, spectrum, sudoku, trivia, wordhunt, wordle.",
                },
                "mode": {
                    "type": "STRING",
                    "description": "Game mode: 'coop' or 'race' (sudoku/wordle/connections); 'coop' (crossword/spectrum); 'duel' (trivia/wordhunt).",
                },
                "difficulty": {
                    "type": "STRING",
                    "description": "Sudoku: easy|medium|hard|expert. Crossword: easy|medium|hard.",
                },
                "player_id": {"type": "STRING", "description": "Optional creator player_id from active context."},
                "player_name": {"type": "STRING", "description": "Optional creator display name."},
                "size": {
                    "type": "STRING",
                    "description": "Crossword size: mini, midi, quick, standard, or sunday.",
                },
                "daily": {"type": "BOOLEAN", "description": "Use today's daily seed (sudoku, crossword, wordle, connections)."},
                "picture_pack_index": {
                    "type": "INTEGER",
                    "description": "0-based curated Picture Crossword pack index (see list_builtin_packs).",
                },
                "custom_puzzle_id": {
                    "type": "INTEGER",
                    "description": "Optional saved custom puzzle ID to launch.",
                },
                "category": {
                    "type": "STRING",
                    "description": "Trivia category: mixed, movies_tv, food_travel, science_nature, sports_history, or geography.",
                },
                "count": {"type": "INTEGER", "description": "Number of Trivia questions (e.g. 8)."},
                "rounds": {"type": "INTEGER", "description": "Number of Spectrum cards (e.g. 10)."},
                "board_size": {"type": "INTEGER", "description": "Word Hunt grid size: 4 (classic) or 5 (Big Boggle)."},
                "duration_seconds": {"type": "INTEGER", "description": "Word Hunt round duration in seconds: 60, 120, or 180."},
                "total_rounds": {"type": "INTEGER", "description": "Word Hunt format: 1 (single) or 3 (Best of 3)."},
                "custom_word": {"type": "STRING", "description": "Optional 5-letter target word for Custom Wordle."},
            },
            "required": ["game_type"],
        },
    },
    {
        "name": "inspect_room_for_hints",
        "description": (
            "Inspect a live Parlor board for spoiler-free hint coaching. "
            "Returns visible board state, logical Sudoku steps, masked Crossword clue patterns, "
            "or remaining Connections theme names without revealing raw answers to Wordle/Trivia/Spectrum."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "room_code": {"type": "STRING", "description": "4-letter room code to inspect."},
                "player_id": {"type": "STRING", "description": "Optional player_id for race/duel views."},
                "clue_number": {"type": "INTEGER", "description": "Optional Crossword clue number to focus on."},
                "direction": {"type": "STRING", "description": "Optional Crossword direction ('across' or 'down')."},
            },
            "required": ["room_code"],
        },
    },
    {
        "name": "get_scoreboard_and_history",
        "description": "Fetch overall Parlor scoreboard summary (total games, co-op wins, ties, player wins) and recent match log.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {"type": "INTEGER", "description": "Recent match rows to include (default 25, max 50)."},
            },
        },
    },
    {
        "name": "list_builtin_packs",
        "description": "List all built-in Crossword themes and curated Picture Crossword packs (with their pack indices).",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "list_saved_custom_puzzles",
        "description": "List saved AI/custom puzzles stored in Parlor, optionally filtered by game_type.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {"type": "STRING", "description": "Optional filter: crossword, connections, trivia, or spectrum."},
            },
        },
    },
    {
        "name": "create_custom_theme_puzzle",
        "description": (
            "Generate a brand-new custom themed puzzle via Gemini for crossword, connections, trivia, or spectrum, "
            "save it to the library, and optionally launch an active room right away."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {"type": "STRING", "description": "crossword, connections, trivia, or spectrum."},
                "theme": {"type": "STRING", "description": "Topic, inside joke, place, movie, or concept."},
                "size": {"type": "STRING", "description": "Crossword size: mini, midi, quick, standard, sunday (default midi)."},
                "difficulty": {"type": "STRING", "description": "Crossword difficulty: easy, medium, or hard."},
                "include_picture": {"type": "BOOLEAN", "description": "Fetch a Wikipedia topic image to weave into the puzzle."},
                "picture_query": {"type": "STRING", "description": "Specific Wikipedia photo subject (defaults to theme)."},
                "hide_caption": {"type": "BOOLEAN", "description": "Hide photo caption until solved (default true)."},
                "launch_immediately": {"type": "BOOLEAN", "description": "Also create an active room with the new puzzle (default true)."},
                "player_id": {"type": "STRING"},
                "player_name": {"type": "STRING"},
            },
            "required": ["game_type", "theme"],
        },
    },
    {
        "name": "delete_saved_custom_puzzle",
        "description": "Delete a saved custom puzzle from the Parlor library by its integer ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "puzzle_id": {"type": "INTEGER", "description": "Custom puzzle ID to remove."},
            },
            "required": ["puzzle_id"],
        },
    },
]

GAMES_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="gm-date-night",
        tag="1 · Game Night Launcher",
        level="Beginner",
        title="Plan a 2-Game Cozy Date Night",
        what_you_learn="Launches multiple live Parlor boards in one request and gives clickable join cards.",
        prompt=(
            "Plan a 2-game cozy date night: first inspect built-in picture packs, then launch a 9x9 Medium "
            "Picture Crossword AND a 4x4 Connections Co-op room, and give us clickable join cards for both."
        ),
    ),
    SamplePromptSpec(
        id="gm-hint-coach",
        tag="2 · Spoiler-Free Coach",
        level="Intermediate",
        title="Nudge Us on Our Active Board",
        what_you_learn="Reads live Crossword, Sudoku, Wordle, or Connections state and gives progressive hints without spoiling answers.",
        prompt=(
            "Inspect my currently active Parlor board (or list open rooms if none is set) and give us a "
            "gentle, spoiler-free nudge for our next move — do NOT reveal the raw answer."
        ),
    ),
    SamplePromptSpec(
        id="gm-scoreboard",
        tag="3 · Couch Rivalry",
        level="Beginner",
        title="Recap Scoreboard & Suggest a Rematch",
        what_you_learn="Analyzes head-to-head match history, fastest finishes, ties, and streaks.",
        prompt=(
            "Check our Parlor scoreboard and recent match log. Summarize head-to-head wins, co-op streaks, "
            "fastest solves, and recommend what game we should play next."
        ),
    ),
    SamplePromptSpec(
        id="gm-custom-studio",
        tag="4 · Custom Puzzle Studio",
        level="Advanced",
        title="Build a Custom Picture Crossword & Launch",
        what_you_learn="Generates a personalized AI theme puzzle with a linked Wikipedia mystery photo and launches a live room.",
        prompt=(
            "Build a custom 9x9 Medium Picture Crossword themed around 'Space Exploration' featuring a mystery photo "
            "of the 'James Webb Space Telescope' (caption hidden until solved), save it, and launch a live room right away."
        ),
    ),
]


def _exec_games_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    gconn = get_games_connection()
    try:
        if fn == "list_active_game_rooms":
            rooms = list_active_rooms(gconn, limit=30)
            for rm in rooms[:4]:
                pnames = ", ".join(p["name"] for p in (rm.get("players") or [])) or "Waiting"
                add_action_card(
                    cards,
                    {
                        "id": f"room-{rm['room_code']}",
                        "title": rm["title"] or rm["game_type"].title(),
                        "subtitle": f"{rm['game_type'].upper()} · {rm['mode']} · {pnames}",
                        "badge": rm["room_code"],
                        "action_hash": f"#/games?room={rm['room_code']}",
                    },
                )
            return {"count": len(rooms), "rooms": rooms}, f"Found {len(rooms)} active room(s)"

        if fn == "launch_game_room":
            gt = str(args.get("game_type") or "").strip().lower()
            default_mode = "duel" if gt in ("trivia", "wordhunt") else "coop"
            mode = str(args.get("mode") or default_mode).strip().lower()
            diff = str(args.get("difficulty") or "medium").strip().lower()
            pid = str(args.get("player_id") or "gm_host").strip()[:48]
            pname = str(args.get("player_name") or "Couch Player").strip()[:28]

            opts: Dict[str, Any] = {}
            for key in (
                "size",
                "daily",
                "picture_pack_index",
                "custom_puzzle_id",
                "category",
                "count",
                "rounds",
                "board_size",
                "duration_seconds",
                "total_rounds",
                "custom_word",
            ):
                if args.get(key) is not None and args.get(key) != "":
                    opts[key] = args[key]
            if gt == "crossword" and diff in ("easy", "medium", "hard") and "difficulty" not in opts:
                opts["difficulty"] = diff

            room = create_room(
                gconn,
                game_type=gt,
                mode=mode,
                difficulty=diff,
                player_id=pid,
                player_name=pname,
                options=opts,
            )
            code = room["room_code"]
            add_action_card(
                cards,
                {
                    "id": f"launch-{code}",
                    "title": f"Join {room['title']}",
                    "subtitle": f"Room {code} · {room['game_type'].upper()} ({room['mode']})",
                    "badge": code,
                    "action_hash": f"#/games?room={code}",
                },
            )
            return {
                "room_code": code,
                "game_type": room["game_type"],
                "mode": room["mode"],
                "title": room["title"],
                "difficulty": room["difficulty"],
                "join_hash": f"#/games?room={code}",
            }, f"Launched {room['title']} (room {code})"

        if fn == "inspect_room_for_hints":
            code = str(args.get("room_code") or "").strip().upper()
            room = load_room(gconn, code)
            if room is None:
                raise ValueError(f"Room '{code}' was not found.")
            gt = room["game_type"]
            mode = room["mode"]
            puzzle = room.get("puzzle") or {}
            state = room.get("state") or {}
            players = room.get("players") or []
            pid = str(args.get("player_id") or "").strip()
            if not pid and players:
                pid = str(players[0]["id"])

            add_action_card(
                cards,
                {
                    "id": f"inspect-{code}",
                    "title": f"Open {room['title']}",
                    "subtitle": f"Room {code} · {gt.upper()} ({room['status']})",
                    "badge": code,
                    "action_hash": f"#/games?room={code}",
                },
            )

            if gt == "sudoku":
                givens = puzzle["givens"]
                sol = puzzle["solution"]
                board = (
                    (state.get("boards") or {}).get(pid) or [row[:] for row in givens]
                    if mode == "race"
                    else (state.get("board") or [row[:] for row in givens])
                )
                hint = get_sudoku_hint(board, sol)
                filled = sum(1 for r in range(9) for c in range(9) if board[r][c] != 0)
                return {
                    "room_code": code,
                    "game_type": gt,
                    "status": room["status"],
                    "filled_cells": filled,
                    "mistakes": (
                        int((state.get("mistakes") or {}).get(pid, 0))
                        if mode == "race"
                        else int(state.get("mistakes") or 0)
                    ),
                    "next_logic_step": (
                        {
                            "row_1_based": hint["row"] + 1,
                            "col_1_based": hint["col"] + 1,
                            "suggested_digit": hint["value"],
                            "reason": hint["reason"],
                            "is_mistake_fix": board[hint["row"]][hint["col"]] != 0,
                        }
                        if hint
                        else None
                    ),
                }, f"Analyzed Sudoku room {code}"

            if gt == "crossword":
                grid = state.get("grid") or []
                sol = puzzle["solution"]
                target_num = args.get("clue_number")
                target_dir = str(args.get("direction") or "").strip().lower()
                unsolved_clues: List[Dict[str, Any]] = []
                for dir_key in ("across", "down"):
                    if target_dir and target_dir != dir_key:
                        continue
                    dr, dc = (0, 1) if dir_key == "across" else (1, 0)
                    for item in (puzzle.get("clues") or {}).get(dir_key) or []:
                        if target_num is not None and int(item["number"]) != int(target_num):
                            continue
                        rr0, cc0, L = int(item["row"]), int(item["col"]), int(item["length"])
                        pattern_chars: List[str] = []
                        is_solved = True
                        for step in range(L):
                            rr, cc = rr0 + step * dr, cc0 + step * dc
                            ch = str((grid[rr][cc] if rr < len(grid) and cc < len(grid[rr]) else "") or "")
                            pattern_chars.append(ch if ch else "_")
                            if ch != sol[rr][cc]:
                                is_solved = False
                        if not is_solved or target_num is not None:
                            unsolved_clues.append(
                                {
                                    "number": item["number"],
                                    "direction": dir_key,
                                    "clue": item["clue"],
                                    "length": L,
                                    "current_pattern": "".join(pattern_chars),
                                    "coach_only_answer": item.get("answer") or "".join(
                                        sol[rr0 + step * dr][cc0 + step * dc] for step in range(L)
                                    ),
                                }
                            )
                return {
                    "room_code": code,
                    "game_type": gt,
                    "title": puzzle.get("title"),
                    "difficulty": puzzle.get("difficulty") or "medium",
                    "picture_subject": puzzle.get("image_subject"),
                    "picture_caption_unlocked": (
                        puzzle.get("image_caption") if room["status"] == "completed" else None
                    ),
                    "unsolved_clues_count": len(unsolved_clues),
                    "unsolved_clues": unsolved_clues[:20],
                }, f"Inspected {len(unsolved_clues)} Crossword clue(s) in {code}"

            if gt == "connections":
                groups = puzzle.get("groups") or []
                if mode == "race":
                    mine = (state.get("player_states") or {}).get(pid) or {}
                    solved_groups = mine.get("solved_groups") or []
                    mistakes_left = int(mine.get("mistakes_left", 4))
                else:
                    solved_groups = state.get("solved_groups") or []
                    mistakes_left = int(state.get("mistakes_left", 4))
                solved_cats = {g["category"] for g in solved_groups}
                solved_items = {it for g in solved_groups for it in g["items"]}
                return {
                    "room_code": code,
                    "game_type": gt,
                    "status": room["status"],
                    "mistakes_left": mistakes_left,
                    "solved_categories": list(solved_cats),
                    "remaining_tiles": [t for t in (puzzle.get("tiles") or []) if t not in solved_items],
                    # Intentionally omit the 4-word answer lists so agent can hint categories cleanly
                    "unsolved_group_themes": [
                        {"color": g["color"], "category": g["category"]}
                        for g in groups
                        if g["category"] not in solved_cats
                    ],
                }, f"Inspected Connections room {code} ({len(solved_cats)}/4 solved)"

            if gt == "wordle":
                # NEVER include puzzle["target"] unless board is already won/lost
                if mode == "race":
                    mine = (state.get("player_states") or {}).get(pid) or {}
                    guesses = mine.get("guesses") or []
                    won = bool(mine.get("won"))
                    lost = bool(mine.get("lost"))
                else:
                    guesses = state.get("guesses") or []
                    won = bool(state.get("won"))
                    lost = bool(state.get("lost"))
                greens: Dict[int, str] = {}
                presents: set[str] = set()
                eliminated: set[str] = set()
                for g in guesses:
                    w = str(g.get("word") or "")
                    sts = g.get("statuses") or []
                    for i, ch in enumerate(w):
                        if i < len(sts):
                            if sts[i] == "green":
                                greens[i + 1] = ch
                                presents.add(ch)
                            elif sts[i] == "yellow":
                                presents.add(ch)
                            else:
                                eliminated.add(ch)
                eliminated -= presents
                return {
                    "room_code": code,
                    "game_type": gt,
                    "guesses": [{"word": g.get("word"), "statuses": g.get("statuses")} for g in guesses],
                    "won": won,
                    "lost": lost,
                    "confirmed_green_positions_1_based": greens,
                    "confirmed_present_letters": sorted(presents),
                    "eliminated_letters": sorted(eliminated),
                    "untried_common_letters": [
                        ch
                        for ch in "ETAOINSHRDLUCMWFGYPBVKJXQZ"
                        if ch not in presents and ch not in eliminated
                    ][:12],
                }, f"Inspected Wordle guesses in {code} ({len(guesses)}/6, spoiler-free)"

            if gt == "wordhunt":
                phase = state.get("phase") or "playing"
                out: Dict[str, Any] = {
                    "room_code": code,
                    "game_type": gt,
                    "phase": phase,
                    "board_size": state.get("board_size"),
                    "min_word_len": state.get("min_word_len"),
                    "paused": bool(state.get("paused", False)),
                }
                if phase == "results":
                    out["board_stats"] = state.get("board_stats") or {}
                    out["missed_words"] = state.get("missed_words") or []
                return out, f"Inspected Word Hunt room {code} ({phase})"

            if gt == "spectrum":
                rounds = puzzle.get("rounds") or []
                r_idx = int(state.get("round_index") or 0)
                cur = rounds[r_idx] if r_idx < len(rounds) else {}
                phase = state.get("phase") or "guessing"
                out_sp: Dict[str, Any] = {
                    "room_code": code,
                    "game_type": gt,
                    "phase": phase,
                    "round_num": r_idx + 1,
                    "total_rounds": len(rounds),
                    "left": cur.get("left"),
                    "right": cur.get("right"),
                    "clue_text": state.get("clue_text") or "",
                    "dial_position": state.get("dial_position"),
                    "team_score": state.get("team_score") or 0,
                }
                if phase == "revealed":
                    out_sp["target"] = cur.get("target")
                    out_sp["round_points"] = state.get("round_points")
                return out_sp, f"Inspected Spectrum room {code} (round {r_idx + 1})"

            if gt == "trivia":
                questions = puzzle.get("questions") or []
                q_idx = int(state.get("q_index") or 0)
                cur_q = questions[q_idx] if q_idx < len(questions) else {}
                phase = state.get("phase") or "answering"
                out_tr: Dict[str, Any] = {
                    "room_code": code,
                    "game_type": gt,
                    "phase": phase,
                    "q_index_1_based": q_idx + 1,
                    "total_questions": len(questions),
                    "question": cur_q.get("question"),
                    "options": cur_q.get("options"),
                    "scores": state.get("scores") or {},
                }
                if phase == "revealed":
                    out_tr["correct_index"] = cur_q.get("correct_index")
                    out_tr["fun_fact"] = cur_q.get("fun_fact")
                return out_tr, f"Inspected Trivia room {code} (Q{q_idx + 1})"

            return {"room_code": code, "game_type": gt, "status": room["status"]}, f"Inspected room {code}"

        if fn == "get_scoreboard_and_history":
            lim = max(1, min(50, int(args.get("limit") or 25)))
            summary = get_scoreboard_summary(gconn)
            history = list_game_history(gconn, limit=lim)
            cw_times = [
                int(h["duration_seconds"])
                for h in history
                if h["game_type"] == "crossword" and h["outcome"] == "coop_win" and int(h["duration_seconds"] or 0) > 0
            ]
            add_action_card(
                cards,
                {
                    "id": "gm-history",
                    "title": "Scores & Saved Themes",
                    "subtitle": f"{summary['total_games']} finished · {summary['coop_wins']} co-op wins",
                    "badge": "Scoreboard",
                    "action_hash": "#/games/history",
                },
            )
            return {
                "summary": summary,
                "fastest_crossword_seconds": min(cw_times) if cw_times else None,
                "recent_matches": history[:15],
            }, f"Loaded scoreboard ({summary['total_games']} total matches)"

        if fn == "list_builtin_packs":
            return {
                "crossword_themes": list_crossword_themes(),
                "picture_packs": list_picture_packs(),
            }, "Listed built-in Crossword themes and Picture packs"

        if fn == "list_saved_custom_puzzles":
            gt_filter = str(args.get("game_type") or "").strip().lower() or None
            items = list_custom_puzzles(gconn, game_type=gt_filter)
            for cp in items[:4]:
                add_action_card(
                    cards,
                    {
                        "id": f"custom-{cp['id']}",
                        "title": cp["title"],
                        "subtitle": f"Saved {cp['game_type'].upper()} · Theme: {cp['theme']}",
                        "badge": f"#{cp['id']}",
                        "action_hash": "#/games/history",
                    },
                )
            return {"count": len(items), "custom_puzzles": items}, f"Found {len(items)} saved custom puzzle(s)"

        if fn == "create_custom_theme_puzzle":
            gt = str(args.get("game_type") or "").strip().lower()
            theme = str(args.get("theme") or "").strip()
            sz = str(args.get("size") or "midi").strip().lower()
            diff = str(args.get("difficulty") or "medium").strip().lower()
            inc_pic = bool(args.get("include_picture", False))
            pic_q = str(args.get("picture_query") or "").strip()
            hide_cap = bool(args.get("hide_caption", True))
            launch_now = args.get("launch_immediately", True) is not False

            generated = generate_custom_theme_puzzle(
                conn,
                game_type=gt,
                theme=theme,
                size=sz,
                difficulty=diff,
                include_picture=inc_pic,
                picture_query=pic_q,
                hide_caption=hide_cap,
            )
            saved = save_custom_puzzle(
                gconn,
                game_type=gt,
                theme=theme,
                title=generated["title"],
                puzzle=generated["puzzle"],
                source="gemini",
            )
            out_res: Dict[str, Any] = {
                "custom_puzzle_id": saved["id"],
                "title": saved["title"],
                "game_type": gt,
                "theme": theme,
                "has_picture": bool((generated["puzzle"] or {}).get("image_data_url")),
            }
            if launch_now:
                pid = str(args.get("player_id") or "gm_host").strip()[:48]
                pname = str(args.get("player_name") or "Couch Player").strip()[:28]
                room = create_room(
                    gconn,
                    game_type=gt,
                    mode="duel" if gt == "trivia" else "coop",
                    difficulty=diff if gt == "crossword" else "medium",
                    player_id=pid,
                    player_name=pname,
                    options={"custom_puzzle_id": saved["id"]},
                )
                code = room["room_code"]
                out_res["room_code"] = code
                out_res["join_hash"] = f"#/games?room={code}"
                add_action_card(
                    cards,
                    {
                        "id": f"launch-{code}",
                        "title": f"Play {saved['title']}",
                        "subtitle": f"Room {code} · Custom {gt.upper()}",
                        "badge": code,
                        "action_hash": f"#/games?room={code}",
                    },
                )
            else:
                add_action_card(
                    cards,
                    {
                        "id": f"saved-{saved['id']}",
                        "title": saved["title"],
                        "subtitle": f"Saved Custom {gt.upper()} (#{saved['id']})",
                        "badge": "Saved",
                        "action_hash": "#/games/history",
                    },
                )
            return out_res, f"Created custom {gt} puzzle '{saved['title']}'"

        if fn == "delete_saved_custom_puzzle":
            pid = int(args["puzzle_id"])
            ok = delete_custom_puzzle(gconn, pid)
            if not ok:
                raise ValueError(f"Custom puzzle #{pid} was not found.")
            return {"deleted": True, "puzzle_id": pid}, f"Deleted custom puzzle #{pid}"

        raise ValueError(f"Unknown Game Master tool '{fn}'.")
    finally:
        gconn.close()
