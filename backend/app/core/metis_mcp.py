"""Local MCP server (mcp 2.x MCPServer) exposing Metis Mnemosyne Engine tools.

Exposes Read + Safe-Write tools across Atlas, CogWorks, Dude Page, and coding agents.
Strictly zero trade executions, zero portfolio mutations, zero external emails.
"""

from __future__ import annotations

import json
from typing import Optional

from mcp.server.mcpserver import MCPServer

from .database import get_connection
from .metis_db import create_memory, create_task, list_memory_history
from .metis_memory import retrieve_relevant_memories
from .metis_mnemosyne import (
    build_morning_huddle,
    build_resume_digest,
    create_decision,
    create_handoff,
    evaluate_playbook_pushback,
    list_decisions,
    list_episodes,
)
from .metis_sleep_v2 import list_pocket_briefs, run_playbook as _run_playbook

mcp = MCPServer(
    name="mnemosyne",
    title="Metis Mnemosyne Engine",
    instructions=(
        "Shared cognitive layer for Metis: hybrid semantic+FTS5 memory search, "
        "bi-temporal memory history, 6 PM daily episodes, decision cards, sleep-time "
        "pocket briefs, morning huddle, playbook pushback checks, async handoffs, "
        "and procedural playbooks. Strictly read + safe-write (no trades or emails)."
    ),
)


@mcp.tool()
def search_memories(query: str, limit: int = 8) -> str:
    """Search Metis memories using hybrid CPU semantic vectors + FTS5 keyword recall."""
    conn = get_connection()
    try:
        res = retrieve_relevant_memories(
            conn, query_text=query, alpha_unlocked=True, pinned_limit=6, dynamic_limit=max(1, min(20, int(limit))), bump_stats=False
        )
        return json.dumps(res, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def get_memory_history(memory_id: int) -> str:
    """Return a memory and all its bi-temporally superseded historical versions."""
    conn = get_connection()
    try:
        return json.dumps({"history": list_memory_history(conn, memory_id)}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def get_morning_huddle() -> str:
    """Return Metis's crisp 60-second Morning Huddle (movers, decisions, todos, dream & suite pulse)."""
    conn = get_connection()
    try:
        return json.dumps(build_morning_huddle(conn), ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def get_resume_digest() -> str:
    """Return where you left off across the last 48h activity trail, due decisions & live suite pulse."""
    conn = get_connection()
    try:
        return json.dumps(build_resume_digest(conn), ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def get_episodes(limit: int = 7) -> str:
    """List recent 6 PM Closeout Daily Episodes."""
    conn = get_connection()
    try:
        return json.dumps({"episodes": list_episodes(conn, limit=max(1, min(30, int(limit))))}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def get_decisions(status: str = "open", limit: int = 20) -> str:
    """List tracked Decision Cards with live price deltas (status: open|resolved|all)."""
    conn = get_connection()
    try:
        return json.dumps({"decisions": list_decisions(conn, status=status, limit=max(1, min(50, int(limit))))}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def get_pocket_briefs(limit: int = 8) -> str:
    """List overnight Sleep-Time pre-computed Pocket Briefs."""
    conn = get_connection()
    try:
        return json.dumps({"pocket_briefs": list_pocket_briefs(conn, limit=max(1, min(20, int(limit))))}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def check_playbook_pushback(text: str, symbol: str = "") -> str:
    """Check a proposed action or ticker against saved investing rules, Playbook caps & open decisions."""
    conn = get_connection()
    try:
        ctx = {"symbol": symbol.strip().upper()} if symbol.strip() else None
        return json.dumps(evaluate_playbook_pushback(conn, text, active_context=ctx), ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def save_memory(title: str, content: str, category: str = "note", importance: int = 3) -> str:
    """Save a durable memory note into Metis's notebook (safe-write)."""
    conn = get_connection()
    try:
        mem = create_memory(
            conn,
            category=category,
            title=title,
            content=content,
            importance=max(1, min(5, int(importance))),
            pinned=False,
            source="mcp",
        )
        return json.dumps({"ok": True, "memory": mem}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def log_decision(
    title: str,
    symbol: str = "",
    target_price: Optional[float] = None,
    rationale: str = "",
    review_days: int = 14,
) -> str:
    """Log a tracked Decision Card with live price snapshot and review date (safe-write)."""
    conn = get_connection()
    try:
        dec = create_decision(
            conn,
            title=title,
            rationale=rationale,
            source="manual",
            symbol=symbol,
            target_price=target_price,
            review_days=review_days,
        )
        return json.dumps({"ok": True, "decision": dec}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def add_todo(title: str, priority: int = 2) -> str:
    """Add an open Todo item to Metis's task list (safe-write)."""
    conn = get_connection()
    try:
        task = create_task(conn, title=title, priority=max(1, min(3, int(priority))), source="mcp")
        return json.dumps({"ok": True, "task": task}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def queue_handoff(prompt: str, engine: str = "local") -> str:
    """Queue an async Desk Memo background job on Local 4090 (default) or Gemini Cloud."""
    conn = get_connection()
    try:
        ho = create_handoff(conn, prompt=prompt, engine=engine, source_channel="mcp", auto_start=True)
        return json.dumps({"ok": True, "handoff": ho}, ensure_ascii=False, indent=2)
    finally:
        conn.close()


@mcp.tool()
def run_playbook(slug: str, target: str = "") -> str:
    """Run a procedural Metis Playbook (e.g., earnings-prep, antechamber-audit, weekly-review) as an async handoff."""
    conn = get_connection()
    try:
        res = _run_playbook(conn, slug, target=target, source_channel="mcp", auto_start=True)
        return json.dumps(res, ensure_ascii=False, indent=2)
    finally:
        conn.close()


def create_mnemosyne_mcp_http_app():
    """Return a stateless Streamable HTTP Starlette app ready to mount at /mcp/mnemosyne."""
    return mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
    )
