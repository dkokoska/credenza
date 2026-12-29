"""Metis Arcade mini-games engine extracted from metis_agent.py."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import random
import re
import sqlite3
from typing import Any, Dict, List, Optional

from .metis_constants import _RIDDLE_BANK, _TRIVIA_BANK, _TWENTY_QUESTIONS_TARGETS
from .metis_db import (
    get_active_game_session,
    public_game_view,
    push_ui_command,
)

def run_metis_arcade_action(
    conn: sqlite3.Connection,
    *,
    action: str,
    mode: Optional[str] = None,
    topic: Optional[str] = None,
    user_input: Optional[str] = None,
) -> Dict[str, Any]:
    act = (action or "status").strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    sess = get_active_game_session(conn)

    if act == "end":
        if not sess:
            return {"status": "no_active_game", "message": "No active arcade game right now.", "game": None}
        conn.execute(
            "UPDATE metis_game_sessions SET status = 'completed', updated_at = ? WHERE id = ?",
            (now, sess["id"]),
        )
        conn.commit()
        return {
            "status": "ended",
            "message": f"Game ended! Final score — You: {sess['score_user']}, Metis: {sess['score_metis']}.",
            "game": None,
        }

    if act == "start":
        chosen_mode = (mode or "trivia_duel").strip().lower()
        if chosen_mode not in {"trivia_duel", "twenty_questions", "tactical_riddle", "parlor_hint"}:
            chosen_mode = "trivia_duel"
        if sess:
            conn.execute(
                "UPDATE metis_game_sessions SET status = 'completed', updated_at = ? WHERE id = ?",
                (now, sess["id"]),
            )

        topic_clean = (topic or "General").strip() or "General"
        sec: Dict[str, Any] = {"hints_used": 0, "last_feedback": ""}

        if chosen_mode == "trivia_duel":
            pool = [q for q in _TRIVIA_BANK if topic_clean.lower() in ("general", q["topic"].lower())] or _TRIVIA_BANK
            q_obj = random.choice(pool)
            sec.update(
                {
                    "prompt_text": f"[{q_obj['topic']}] {q_obj['q']}",
                    "answer": q_obj["a"],
                    "accept": q_obj["accept"],
                    "hint_text": q_obj["hint"],
                    "asked_questions": [q_obj["q"]],
                }
            )
            topic_clean = q_obj["topic"]
        elif chosen_mode == "twenty_questions":
            t_obj = random.choice(_TWENTY_QUESTIONS_TARGETS)
            sec.update(
                {
                    "target": t_obj["target"],
                    "accept": t_obj["accept"],
                    "clues": t_obj["clues"],
                    "clue_idx": 0,
                    "guesses_left": 20,
                    "prompt_text": f"I'm thinking of a {t_obj['category']}. Ask yes/no questions or guess directly! Clue #1: {t_obj['clues'][0]}",
                    "hint_text": t_obj["clues"][1] if len(t_obj["clues"]) > 1 else t_obj["clues"][0],
                }
            )
            topic_clean = t_obj["category"]
        elif chosen_mode == "tactical_riddle":
            r_obj = random.choice(_RIDDLE_BANK)
            sec.update(
                {
                    "prompt_text": r_obj["riddle"],
                    "answer": r_obj["a"],
                    "accept": r_obj["accept"],
                    "hint_text": r_obj["hint"],
                }
            )
            topic_clean = "Riddles"
        else:
            # Parlor hint mode delegates to active Parlor room if available
            try:
                from .agent_toolkits import _exec_games_tool

                cards_tmp: Dict[str, Dict[str, Any]] = {}
                is_room_code = 4 <= len(topic_clean) <= 6 and topic_clean.lower() != "general"
                if is_room_code:
                    g_res, _ = _exec_games_tool(conn, "inspect_room_for_hints", {"room_code": topic_clean.upper()}, cards_tmp)
                else:
                    g_res, _ = _exec_games_tool(conn, "list_active_game_rooms", {}, cards_tmp)
                sec["prompt_text"] = "Parlor Coach active. Tell me what you're stuck on or which Wordle/Connections/Sudoku board we're solving."
                sec["parlor_snapshot"] = g_res
            except Exception:
                sec["prompt_text"] = "Parlor Coach ready! Share your puzzle type or room code and ask for a spoiler-free hint."
            sec["hint_text"] = "Look for narrowing constraints before guessing."

        cur = conn.execute(
            """
            INSERT INTO metis_game_sessions (mode, topic, status, score_user, score_metis, round_num, secret_state_json, created_at, updated_at)
            VALUES (?, ?, 'active', 0, 0, 1, ?, ?, ?)
            """,
            (chosen_mode, topic_clean, json.dumps(sec), now, now),
        )
        conn.commit()
        fresh = get_active_game_session(conn)
        view = public_game_view(fresh)
        return {"status": "started", "message": view["prompt_text"], "game": view}

    if not sess:
        return {
            "status": "no_active_game",
            "message": "No active game session. Pick Trivia Duel, 20 Questions, Tactical Riddles, or Parlor Hint to start!",
            "game": None,
        }

    sec = dict(sess.get("secret_state") or {})
    if act == "status":
        view = public_game_view(sess)
        return {"status": "active", "message": view["prompt_text"], "game": view}

    if act == "hint":
        sec["hints_used"] = int(sec.get("hints_used") or 0) + 1
        hint_msg = str(sec.get("hint_text") or "Think carefully about the core constraint!")
        if sess["mode"] == "twenty_questions":
            clues = list(sec.get("clues") or [])
            next_idx = min(len(clues) - 1, int(sec.get("clue_idx") or 0) + 1)
            sec["clue_idx"] = next_idx
            if clues:
                hint_msg = clues[next_idx]
        sec["last_feedback"] = f"Hint: {hint_msg}"
        conn.execute(
            "UPDATE metis_game_sessions SET secret_state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(sec), now, sess["id"]),
        )
        conn.commit()
        view = public_game_view(get_active_game_session(conn))
        return {"status": "hint", "message": hint_msg, "game": view}

    # act == "respond"
    guess = (user_input or "").strip()
    if not guess:
        view = public_game_view(sess)
        return {"status": "prompt", "message": view["prompt_text"], "game": view}

    guess_l = guess.lower()
    score_u = int(sess["score_user"])
    score_m = int(sess["score_metis"])
    round_n = int(sess["round_num"])
    msg_out = ""

    if sess["mode"] in ("trivia_duel", "tactical_riddle"):
        accepted = [str(x).lower() for x in (sec.get("accept") or [])]
        correct = any(tok in guess_l for tok in accepted if tok)
        prev_ans = str(sec.get("answer") or "")
        if correct:
            score_u += 1
            feedback = f"Nailed it! Answer: {prev_ans}."
        else:
            score_m += 1
            feedback = f"Close, but Metis takes the point — Answer: {prev_ans}."

        round_n += 1
        if sess["mode"] == "trivia_duel":
            asked = set(sec.get("asked_questions") or [])
            remaining = [q for q in _TRIVIA_BANK if q["q"] not in asked] or _TRIVIA_BANK
            nxt = random.choice(remaining)
            asked.add(nxt["q"])
            sec.update(
                {
                    "prompt_text": f"[{nxt['topic']}] {nxt['q']}",
                    "answer": nxt["a"],
                    "accept": nxt["accept"],
                    "hint_text": nxt["hint"],
                    "asked_questions": list(asked),
                    "last_feedback": feedback,
                }
            )
            msg_out = f"{feedback} Next (Round {round_n}): {nxt['q']}"
        else:
            nxt_r = random.choice(_RIDDLE_BANK)
            sec.update(
                {
                    "prompt_text": nxt_r["riddle"],
                    "answer": nxt_r["a"],
                    "accept": nxt_r["accept"],
                    "hint_text": nxt_r["hint"],
                    "last_feedback": feedback,
                }
            )
            msg_out = f"{feedback} Next riddle: {nxt_r['riddle']}"

        conn.execute(
            """
            UPDATE metis_game_sessions
            SET score_user = ?, score_metis = ?, round_num = ?, secret_state_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (score_u, score_m, round_n, json.dumps(sec), now, sess["id"]),
        )
        conn.commit()
        return {"status": "scored", "correct": correct, "message": msg_out, "game": public_game_view(get_active_game_session(conn))}

    if sess["mode"] == "twenty_questions":
        accepted = [str(x).lower() for x in (sec.get("accept") or [])]
        target_name = str(sec.get("target") or "")
        matched = any(tok in guess_l for tok in accepted if tok)
        if matched:
            score_u += 1
            feedback = f"Spot on — it was {target_name}!"
            nxt = random.choice([t for t in _TWENTY_QUESTIONS_TARGETS if t["target"] != target_name] or _TWENTY_QUESTIONS_TARGETS)
            round_n += 1
            sec.update(
                {
                    "target": nxt["target"],
                    "accept": nxt["accept"],
                    "clues": nxt["clues"],
                    "clue_idx": 0,
                    "guesses_left": 20,
                    "prompt_text": f"New round! It's a {nxt['category']}. Clue #1: {nxt['clues'][0]}",
                    "hint_text": nxt["clues"][1] if len(nxt["clues"]) > 1 else nxt["clues"][0],
                    "last_feedback": feedback,
                }
            )
            conn.execute(
                "UPDATE metis_game_sessions SET score_user = ?, round_num = ?, secret_state_json = ?, updated_at = ? WHERE id = ?",
                (score_u, round_n, json.dumps(sec), now, sess["id"]),
            )
            conn.commit()
            return {"status": "scored", "correct": True, "message": f"{feedback} {sec['prompt_text']}", "game": public_game_view(get_active_game_session(conn))}

        rem = max(0, int(sec.get("guesses_left") or 20) - 1)
        sec["guesses_left"] = rem
        if rem == 0:
            score_m += 1
            sec["last_feedback"] = f"Out of questions! It was {target_name}."
            msg_out = sec["last_feedback"]
        else:
            msg_out = f"Not '{guess}' ({rem} questions left). Ask a yes/no question or request a clue!"
            sec["last_feedback"] = msg_out
        conn.execute(
            "UPDATE metis_game_sessions SET score_metis = ?, secret_state_json = ?, updated_at = ? WHERE id = ?",
            (score_m, json.dumps(sec), now, sess["id"]),
        )
        conn.commit()
        return {"status": "turn", "correct": False, "message": msg_out, "game": public_game_view(get_active_game_session(conn))}

    # parlor_hint
    sec["last_feedback"] = f"Coach noted: {guess}"
    conn.execute(
        "UPDATE metis_game_sessions SET round_num = ?, secret_state_json = ?, updated_at = ? WHERE id = ?",
        (round_n + 1, json.dumps(sec), now, sess["id"]),
    )
    conn.commit()
    return {
        "status": "turn",
        "message": "Got it — ask a specific Wordle/Connections/Crossword/Sudoku question for a spoiler-free hint.",
        "game": public_game_view(get_active_game_session(conn)),
    }
