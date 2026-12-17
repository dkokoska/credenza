from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .llm import (
    call_gemini_tool_turn,
    get_active_gemini_model,
    get_last_llm_model_used,
    require_gemini_key,
    reset_active_llm_app,
    set_active_llm_app,
)

MAX_AGENT_STEPS = 8
MAX_ACTION_CARDS = 12


@dataclass(frozen=True)
class SamplePromptSpec:
    id: str
    tag: str
    level: str
    title: str
    what_you_learn: str
    prompt: str


@dataclass(frozen=True)
class AppAgentSpec:
    app_id: str
    title: str
    subtitle: str
    accent: str
    system_instruction: str
    tools: List[Dict[str, Any]]
    mutating_tools: Set[str]
    sample_prompts: List[SamplePromptSpec]
    execute_tool: Callable[
        [sqlite3.Connection, str, Dict[str, Any], Dict[str, Dict[str, Any]]],
        Tuple[Dict[str, Any], str],
    ]
    tool_names: List[str] = field(default_factory=list)


_AGENT_SPECS: Dict[str, AppAgentSpec] = {}


def register_app_agent(spec: AppAgentSpec) -> None:
    _AGENT_SPECS[spec.app_id] = spec


def get_app_agent_spec(app_id: str) -> Optional[AppAgentSpec]:
    return _AGENT_SPECS.get((app_id or "").strip().lower())


def list_registered_agents() -> List[AppAgentSpec]:
    return list(_AGENT_SPECS.values())


def add_action_card(
    cards: Dict[str, Dict[str, Any]],
    card: Dict[str, Any],
) -> None:
    cid = str(card.get("id") or card.get("title") or "").strip().lower()
    if not cid:
        return
    if cid not in cards:
        item: Dict[str, Any] = {
            "id": str(card.get("id") or cid),
            "title": str(card.get("title") or ""),
            "subtitle": str(card.get("subtitle") or ""),
            "badge": str(card.get("badge") or ""),
            "meta": str(card.get("meta") or ""),
            "url": str(card.get("url") or ""),
            "action_hash": str(card.get("action_hash") or ""),
        }
        if card.get("kind"):
            item["kind"] = str(card.get("kind"))
        if card.get("task_id") is not None:
            item["task_id"] = int(card["task_id"])
        if isinstance(card.get("task"), dict):
            item["task"] = dict(card["task"])
        cards[cid] = item


def _row_to_thread(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "app_id": str(r["app_id"]),
        "title": str(r["title"]),
        "message_count": int(r["message_count"]) if "message_count" in r.keys() else 0,
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def _row_to_message(r: sqlite3.Row) -> Dict[str, Any]:
    keys = r.keys()
    try:
        qr = json.loads(r["quick_replies_json"] or "[]") if "quick_replies_json" in keys else []
    except Exception:
        qr = []
    return {
        "id": int(r["id"]),
        "thread_id": int(r["thread_id"]),
        "role": str(r["role"]),
        "content": str(r["content"]),
        "tool_steps": json.loads(r["tool_steps_json"] or "[]"),
        "cards": json.loads(r["cards_json"] or "[]"),
        "quick_replies": qr if isinstance(qr, list) else [],
        "model": str(r["model"] or ""),
        "created_at": str(r["created_at"]),
    }


def list_core_agent_threads(conn: sqlite3.Connection, app_id: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT t.*, COUNT(m.id) AS message_count
        FROM core_agent_threads t
        LEFT JOIN core_agent_messages m ON m.thread_id = t.id
        WHERE t.app_id = ?
        GROUP BY t.id
        ORDER BY t.updated_at DESC, t.id DESC
        LIMIT 40
        """,
        (app_id,),
    ).fetchall()
    return [_row_to_thread(r) for r in rows]


def get_core_agent_thread(conn: sqlite3.Connection, app_id: str, thread_id: int) -> Dict[str, Any]:
    row = conn.execute(
        """
        SELECT t.*, COUNT(m.id) AS message_count
        FROM core_agent_threads t
        LEFT JOIN core_agent_messages m ON m.thread_id = t.id
        WHERE t.id = ? AND t.app_id = ?
        GROUP BY t.id
        """,
        (thread_id, app_id),
    ).fetchone()
    if not row:
        raise ValueError("Agent thread not found.")
    msgs = conn.execute(
        "SELECT * FROM core_agent_messages WHERE thread_id = ? ORDER BY id ASC",
        (thread_id,),
    ).fetchall()
    return {"thread": _row_to_thread(row), "messages": [_row_to_message(m) for m in msgs]}


def delete_core_agent_thread(conn: sqlite3.Connection, app_id: str, thread_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM core_agent_threads WHERE id = ? AND app_id = ?",
        (thread_id, app_id),
    )
    conn.commit()
    return cur.rowcount > 0


def run_core_agent_chat(
    conn: sqlite3.Connection,
    app_id: str,
    message: str,
    thread_id: Optional[int] = None,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    spec = get_app_agent_spec(app_id)
    if not spec:
        raise ValueError(f"Agent '{app_id}' is not registered.")
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    app_token = set_active_llm_app(spec.app_id)
    try:
        api_key = require_gemini_key(conn)
        now = datetime.now(timezone.utc).isoformat()
        ctx_clean = context if isinstance(context, dict) else {}

        if thread_id is None:
            title = clean_msg[:64] + ("..." if len(clean_msg) > 64 else "")
            cur = conn.execute(
                "INSERT INTO core_agent_threads (app_id, title, context_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (spec.app_id, title, json.dumps(ctx_clean), now, now),
            )
            conn.commit()
            tid = int(cur.lastrowid)
            history_rows: List[sqlite3.Row] = []
        else:
            row = conn.execute(
                "SELECT id FROM core_agent_threads WHERE id = ? AND app_id = ?",
                (thread_id, spec.app_id),
            ).fetchone()
            if not row:
                raise ValueError("Agent thread not found.")
            tid = int(thread_id)
            history_rows = conn.execute(
                "SELECT * FROM core_agent_messages WHERE thread_id = ? ORDER BY id DESC LIMIT 10",
                (tid,),
            ).fetchall()
            history_rows.reverse()

        ctx_prefix = ""
        if ctx_clean:
            pairs = [f"{k}={v}" for k, v in ctx_clean.items() if v is not None and str(v).strip()]
            if pairs:
                ctx_prefix = f"[Active Context: {', '.join(pairs)}]\n\n"

        contents: List[Dict[str, Any]] = []
        for hr in history_rows:
            contents.append(
                {
                    "role": "user" if hr["role"] == "user" else "model",
                    "parts": [{"text": str(hr["content"] or "")}],
                }
            )
        contents.append({"role": "user", "parts": [{"text": ctx_prefix + clean_msg}]})

        tool_steps: List[Dict[str, Any]] = []
        cards: Dict[str, Dict[str, Any]] = {}
        mutated = False
        final_text = ""
        used_model = ""

        for _ in range(MAX_AGENT_STEPS):
            turn = call_gemini_tool_turn(
                api_key,
                contents=contents,
                function_declarations=spec.tools,
                system_instruction=spec.system_instruction,
                temperature=0.25,
                timeout=65,
            )
            if turn.get("model"):
                used_model = str(turn["model"])
            fcalls = turn["function_calls"]
            if not fcalls:
                final_text = turn["text"] or "Completed analysis."
                break

            contents.append(turn["content"])
            resp_parts: List[Dict[str, Any]] = []
            for fc in fcalls:
                fn = fc["name"]
                fargs = fc.get("args") or {}
                t0 = time.perf_counter()
                try:
                    out_obj, sum_txt = spec.execute_tool(conn, fn, fargs, cards)
                    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                    tool_steps.append({"tool": fn, "status": "ok", "summary": sum_txt, "duration_ms": elapsed})
                    if fn in spec.mutating_tools:
                        mutated = True
                    resp_parts.append({"functionResponse": {"name": fn, "response": out_obj}})
                except Exception as exc:
                    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                    tool_steps.append({"tool": fn, "status": "error", "summary": f"Error: {exc}", "duration_ms": elapsed})
                    resp_parts.append({"functionResponse": {"name": fn, "response": {"error": str(exc)}}})
            contents.append({"role": "user", "parts": resp_parts})

        if not final_text:
            synth = call_gemini_tool_turn(
                api_key,
                contents=contents
                + [{"role": "user", "parts": [{"text": "Summarize your findings clearly and concisely using the tool outputs above."}]}],
                function_declarations=[],
                system_instruction=spec.system_instruction,
                temperature=0.2,
                timeout=45,
            )
            if synth.get("model"):
                used_model = str(synth["model"])
            final_text = synth["text"] or "Completed tool workflow."

        if not used_model:
            used_model = get_last_llm_model_used() or get_active_gemini_model()
        card_list = list(cards.values())[:MAX_ACTION_CARDS]
        ts = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO core_agent_messages (thread_id, role, content, tool_steps_json, cards_json, model, created_at) "
            "VALUES (?, 'user', ?, '[]', '[]', '', ?)",
            (tid, clean_msg, ts),
        )
        cur_asst = conn.execute(
            "INSERT INTO core_agent_messages (thread_id, role, content, tool_steps_json, cards_json, model, created_at) "
            "VALUES (?, 'assistant', ?, ?, ?, ?, ?)",
            (tid, final_text, json.dumps(tool_steps), json.dumps(card_list), used_model, ts),
        )
        asst_id = int(cur_asst.lastrowid)
        conn.execute("UPDATE core_agent_threads SET updated_at = ? WHERE id = ?", (ts, tid))
        conn.commit()

        detail = get_core_agent_thread(conn, spec.app_id, tid)
        asst_msg = next((m for m in detail["messages"] if m["id"] == asst_id), detail["messages"][-1])
        return {"thread": detail["thread"], "message": asst_msg, "mutated": mutated}
    finally:
        reset_active_llm_app(app_token)
