#!/usr/bin/env python3
"""Zero-dependency local stdio MCP server for Credenza.

Read-only by default. Pass --allow-writes to expose safe write tools
(reminders, groceries, clips, dossier notes — never trades or deletes).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core import backup_vault, clips as clips_mod, database as core_db, metis_db, omnisearch

PROTOCOL_VERSION = "2024-11-05"

READ_ONLY_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "credenza_search",
        "description": "Search across Credenza apps (Alpha stocks, Chef recipes, Darkroom people/albums, Briefcase dossiers, Sidequest games, Tube queue, Wayfinder trips, clips, reminders).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query text."},
                "limit": {"type": "integer", "description": "Maximum results (default 20)."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "alpha_portfolio_summary",
        "description": "Read current Alpha portfolio summary, holdings, weights, and P&L.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "alpha_screen_stocks",
        "description": "List top-scoring stocks in Alpha's local SQLite universe.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional symbol/name filter."},
                "signal_tier": {"type": "string", "description": "Optional tier e.g. 'Strong Buy', 'Buy'."},
                "limit": {"type": "integer", "description": "Max rows (default 15)."},
            },
        },
    },
    {
        "name": "chef_pantry_and_expiring",
        "description": "Read Chef fridge/pantry items, optionally filtering to items expiring within N days.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "expiring_within_days": {"type": "integer", "description": "Optional cutoff in days."},
            },
        },
    },
    {
        "name": "chef_search_recipes",
        "description": "Search recipes in Chef's local Recipe Vault.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Recipe title or cuisine keyword."},
                "limit": {"type": "integer", "description": "Max results (default 12)."},
            },
        },
    },
    {
        "name": "briefcase_status",
        "description": "Read active Briefcase investigation dossiers and recent watch rules.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "darkroom_summary",
        "description": "Read Darkroom photo vault counts, named people, and albums.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "metis_reminders_and_memories",
        "description": "Read open Metis reminders/tasks and saved persistent memories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_completed": {"type": "boolean", "description": "Include completed tasks."},
            },
        },
    },
    {
        "name": "clips_list",
        "description": "List saved URLs and notes from Credenza's Clip Stash inbox.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional search filter."},
                "app": {"type": "string", "description": "Optional suggested_app filter."},
                "archived": {"type": "boolean", "description": "List archived clips instead."},
                "limit": {"type": "integer", "description": "Max rows (default 25)."},
            },
        },
    },
    {
        "name": "system_backup_status",
        "description": "Inspect Credenza's SQLite Backup Vault configuration, discovered DBs, and snapshots.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

WRITE_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "metis_add_reminder",
        "description": "Create a new open reminder/task in Metis.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Reminder title."},
                "due_at": {"type": "string", "description": "Optional natural due date or ISO timestamp."},
                "notes": {"type": "string", "description": "Optional extra notes."},
            },
            "required": ["title"],
        },
    },
    {
        "name": "chef_add_grocery_item",
        "description": "Add or merge an item onto Chef's grocery list.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string", "description": "Ingredient or grocery item name."},
                "amount": {"type": "number", "description": "Optional quantity."},
                "unit": {"type": "string", "description": "Optional unit e.g. 'lb', 'cup'."},
                "notes": {"type": "string", "description": "Optional note."},
            },
            "required": ["item_name"],
        },
    },
    {
        "name": "clips_save_clip",
        "description": "Save a URL or note into Credenza's Clip Stash inbox.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Optional URL to clip."},
                "note": {"type": "string", "description": "Optional note text."},
                "title": {"type": "string", "description": "Optional explicit title."},
            },
        },
    },
    {
        "name": "briefcase_add_dossier_note",
        "description": "Append a note or URL evidence item to a Briefcase dossier (creates one if dossier_id omitted).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Evidence/note title."},
                "analyst_note": {"type": "string", "description": "Analyst note body."},
                "url": {"type": "string", "description": "Optional source URL."},
                "dossier_id": {"type": "integer", "description": "Optional existing dossier ID."},
            },
            "required": ["title"],
        },
    },
]

_WRITE_TOOL_NAMES = frozenset(t["name"] for t in WRITE_TOOLS)


def get_mcp_client_config() -> Dict[str, Any]:
    python_path = str(Path(sys.executable).resolve())
    script_path = str(Path(__file__).resolve())
    ro_cfg = {
        "mcpServers": {
            "credenza": {
                "command": python_path,
                "args": [script_path],
            }
        }
    }
    rw_cfg = {
        "mcpServers": {
            "credenza": {
                "command": python_path,
                "args": [script_path, "--allow-writes"],
            }
        }
    }
    return {
        "python_path": python_path,
        "script_path": script_path,
        "read_only_config": ro_cfg,
        "read_write_config": rw_cfg,
        "read_only_tools": [t["name"] for t in READ_ONLY_TOOLS],
        "write_tools": [t["name"] for t in WRITE_TOOLS],
    }


class CredenzaMcpServer:
    def __init__(self, *, allow_writes: bool = False, respect_alpha_lock: bool = False):
        self.allow_writes = bool(allow_writes)
        self.respect_alpha_lock = bool(respect_alpha_lock)

    def _alpha_unlocked(self, core_conn) -> bool:
        if not self.respect_alpha_lock:
            return True
        from app.core import alpha_lock

        cfg = alpha_lock.get_alpha_lock_config(core_conn)
        return not bool(cfg.get("enabled", False))

    def list_tools(self) -> List[Dict[str, Any]]:
        return list(READ_ONLY_TOOLS) + (list(WRITE_TOOLS) if self.allow_writes else [])

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        if name in _WRITE_TOOL_NAMES and not self.allow_writes:
            raise PermissionError(
                f"Tool '{name}' requires write mode. Start credenza_mcp.py with --allow-writes."
            )

        conn = core_db.get_connection()
        try:
            alpha_ok = self._alpha_unlocked(conn)

            if name == "credenza_search":
                return omnisearch.search_suite(
                    conn,
                    str(args.get("query") or ""),
                    alpha_unlocked=alpha_ok,
                    limit=int(args.get("limit") or 20),
                )

            if name == "alpha_portfolio_summary":
                if not alpha_ok:
                    raise PermissionError("Alpha is locked.")
                from app.apps.stocks import db as stocks_db, portfolio

                sconn = stocks_db.get_alpha_connection()
                try:
                    return portfolio.get_portfolio_summary(sconn)
                finally:
                    sconn.close()

            if name == "alpha_screen_stocks":
                from app.apps.stocks import db as stocks_db

                sconn = stocks_db.get_alpha_connection()
                try:
                    clauses = ["1=1"]
                    params: List[Any] = []
                    q = str(args.get("query") or "").strip().lower()
                    if q:
                        clauses.append("(LOWER(symbol) LIKE ? OR LOWER(name) LIKE ?)")
                        params.extend([f"%{q}%", f"%{q}%"])
                    tier = str(args.get("signal_tier") or "").strip()
                    if tier:
                        clauses.append("LOWER(signal_tier) = LOWER(?)")
                        params.append(tier)
                    lim = max(1, min(50, int(args.get("limit") or 15)))
                    params.append(lim)
                    rows = sconn.execute(
                        f"""
                        SELECT symbol, name, sector, price, composite_score, signal_tier, model_base_target
                        FROM stocks
                        WHERE {' AND '.join(clauses)}
                        ORDER BY composite_score DESC
                        LIMIT ?
                        """,
                        params,
                    ).fetchall()
                    return {"stocks": [dict(r) for r in rows]}
                finally:
                    sconn.close()

            if name == "chef_pantry_and_expiring":
                from app.apps.chef import db as chef_db

                cconn = chef_db.get_chef_connection()
                try:
                    days = args.get("expiring_within_days")
                    items = chef_db.list_pantry_items(
                        cconn,
                        expiring_within_days=int(days) if days is not None else None,
                    )
                    return {"items": items, "count": len(items)}
                finally:
                    cconn.close()

            if name == "chef_search_recipes":
                from app.apps.chef import db as chef_db

                cconn = chef_db.get_chef_connection()
                try:
                    q = str(args.get("query") or "").strip().lower()
                    lim = max(1, min(50, int(args.get("limit") or 12)))
                    if q:
                        rows = cconn.execute(
                            """
                            SELECT id, title, cuisine, category, prep_minutes, cook_minutes, favorite
                            FROM chef_recipes
                            WHERE LOWER(title) LIKE ? OR LOWER(cuisine) LIKE ?
                            ORDER BY favorite DESC, cook_count DESC, id DESC
                            LIMIT ?
                            """,
                            (f"%{q}%", f"%{q}%", lim),
                        ).fetchall()
                    else:
                        rows = cconn.execute(
                            """
                            SELECT id, title, cuisine, category, prep_minutes, cook_minutes, favorite
                            FROM chef_recipes
                            ORDER BY favorite DESC, cook_count DESC, id DESC
                            LIMIT ?
                            """,
                            (lim,),
                        ).fetchall()
                    return {"recipes": [dict(r) for r in rows]}
                finally:
                    cconn.close()

            if name == "briefcase_status":
                from app.apps.sitroom import dossiers as sitroom_dossiers

                cases = sitroom_dossiers.list_cases(conn)
                return {"dossiers": cases, "count": len(cases)}

            if name == "darkroom_summary":
                from app.apps.photos import db as photos_db

                pconn = photos_db.get_photos_connection()
                try:
                    total = int(pconn.execute("SELECT COUNT(*) FROM photos").fetchone()[0])
                    people = [
                        dict(r)
                        for r in pconn.execute(
                            "SELECT id, name FROM photo_people WHERE hidden = 0 AND name != '' ORDER BY name ASC LIMIT 50"
                        ).fetchall()
                    ]
                    albums = [
                        dict(r)
                        for r in pconn.execute(
                            "SELECT id, name, description FROM photo_albums ORDER BY updated_at DESC LIMIT 30"
                        ).fetchall()
                    ]
                    return {"total_photos": total, "people": people, "albums": albums}
                finally:
                    pconn.close()

            if name == "metis_reminders_and_memories":
                inc_done = bool(args.get("include_completed", False))
                tasks = metis_db.list_tasks(conn, status="all" if inc_done else "open", limit=40)
                memories = metis_db.list_memories(conn, limit=30)
                return {"tasks": tasks, "memories": memories}

            if name == "clips_list":
                rows = clips_mod.list_clips(
                    conn,
                    query=str(args.get("query") or ""),
                    app=str(args.get("app") or ""),
                    archived=bool(args.get("archived", False)),
                    limit=int(args.get("limit") or 25),
                )
                return {"clips": rows, "count": len(rows)}

            if name == "system_backup_status":
                return backup_vault.get_backup_status_payload(conn)

            # Safe write tools (only reachable when allow_writes=True)
            if name == "metis_add_reminder":
                task = metis_db.create_task(
                    conn,
                    title=str(args.get("title") or ""),
                    due_at=str(args["due_at"]) if args.get("due_at") else None,
                    notes=str(args.get("notes") or ""),
                    source="mcp",
                )
                return {"ok": True, "task": task}

            if name == "chef_add_grocery_item":
                from app.apps.chef import db as chef_db

                cconn = chef_db.get_chef_connection()
                try:
                    item = chef_db.add_or_merge_grocery_item(
                        cconn,
                        item_name=str(args.get("item_name") or ""),
                        amount=float(args["amount"]) if args.get("amount") is not None else None,
                        unit=str(args.get("unit") or ""),
                        notes=str(args.get("notes") or ""),
                    )
                    return {"ok": True, "item": item}
                finally:
                    cconn.close()

            if name == "clips_save_clip":
                clip = clips_mod.create_clip(
                    conn,
                    url=str(args.get("url") or ""),
                    note=str(args.get("note") or ""),
                    title=str(args.get("title") or ""),
                )
                return {"ok": True, "clip": clip}

            if name == "briefcase_add_dossier_note":
                from app.apps.sitroom import dossiers as sitroom_dossiers

                did = int(args["dossier_id"]) if args.get("dossier_id") else 0
                if did <= 0:
                    case_obj = sitroom_dossiers.create_case(
                        conn,
                        title=str(args.get("title") or "MCP Note")[:120],
                        theater="global",
                    )
                    did = int(case_obj["id"])
                item = sitroom_dossiers.add_case_item(
                    conn,
                    did,
                    {
                        "item_type": "article" if args.get("url") else "note",
                        "title": str(args.get("title") or ""),
                        "url": str(args.get("url") or ""),
                        "source": "mcp",
                        "analyst_note": str(args.get("analyst_note") or ""),
                    },
                )
                return {"ok": True, "dossier_id": did, "item": item}

            raise ValueError(f"Unknown tool '{name}'.")
        finally:
            conn.close()

    def handle_message(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = str(msg.get("method") or "")
        msg_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        if msg_id is None:
            # JSON-RPC notification (e.g., notifications/initialized)
            return None

        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {}, "resources": {}},
                        "serverInfo": {
                            "name": "credenza-mcp",
                            "version": "1.0.0",
                        },
                    },
                }

            if method == "ping":
                return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

            if method == "tools/list":
                return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": self.list_tools()}}

            if method == "tools/call":
                t_name = str(params.get("name") or "")
                t_args = params.get("arguments")
                try:
                    data = self.call_tool(t_name, t_args if isinstance(t_args, dict) else {})
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}],
                            "isError": False,
                        },
                    }
                except Exception as exc:
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "result": {
                            "content": [{"type": "text", "text": f"Error: {exc}"}],
                            "isError": True,
                        },
                    }

            if method == "resources/list":
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "resources": [
                            {
                                "uri": "credenza://briefing/today",
                                "name": "Today's Credenza Chronicle Briefing",
                                "mimeType": "application/json",
                            },
                            {
                                "uri": "credenza://backups/status",
                                "name": "Credenza SQLite Backup Vault Status",
                                "mimeType": "application/json",
                            },
                        ]
                    },
                }

            if method == "resources/read":
                uri = str(params.get("uri") or "")
                conn = core_db.get_connection()
                try:
                    if uri == "credenza://backups/status":
                        payload = backup_vault.get_backup_status_payload(conn)
                    elif uri == "credenza://briefing/today":
                        from app.core import daily_briefing

                        payload = daily_briefing.build_daily_briefing(
                            conn,
                            alpha_unlocked=self._alpha_unlocked(conn),
                            include_live_sports=False,
                        )
                    else:
                        raise ValueError(f"Unknown resource URI '{uri}'.")
                finally:
                    conn.close()
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "contents": [
                            {
                                "uri": uri,
                                "mimeType": "application/json",
                                "text": json.dumps(payload, indent=2, default=str),
                            }
                        ]
                    },
                }

            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32603, "message": str(exc)},
            }


def _run_stdio_loop(server: CredenzaMcpServer) -> None:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        first_line = stdin.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        content_length_mode = False
        if stripped.lower().startswith(b"content-length:"):
            content_length_mode = True
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            raw_body = stdin.read(length)
        else:
            raw_body = stripped

        try:
            msg = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            sys.stderr.write(f"credenza-mcp parse error: {exc}\n")
            sys.stderr.flush()
            continue

        if not isinstance(msg, dict):
            continue
        reply = server.handle_message(msg)
        if reply is None:
            continue
        encoded = json.dumps(reply, ensure_ascii=False, default=str).encode("utf-8")
        if content_length_mode:
            stdout.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded)
        else:
            stdout.write(encoded + b"\n")
        stdout.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="Credenza local stdio MCP server")
    parser.add_argument(
        "--allow-writes",
        action="store_true",
        help="Expose safe write tools (reminders, groceries, clips, dossier notes).",
    )
    parser.add_argument(
        "--respect-alpha-lock",
        action="store_true",
        help="Hide private Alpha portfolio data when Alpha Lock is enabled.",
    )
    args = parser.parse_args()
    server = CredenzaMcpServer(
        allow_writes=args.allow_writes,
        respect_alpha_lock=args.respect_alpha_lock,
    )
    _run_stdio_loop(server)


if __name__ == "__main__":
    main()
