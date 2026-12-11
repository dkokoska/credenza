from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .database import register_schema_initializer

DEFAULT_METIS_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "voice": "Aoede",
    "wake_word_default_on": False,
    "auto_sleep_silence_sec": 45,
    "chime_enabled": True,
    "spoken_desk_alerts": False,
    "quiet_hours_enabled": True,
    "quiet_hours_start": 22,  # 10 PM ET
    "quiet_hours_end": 7,     # 7 AM ET
    "proactive_morning_brief": True,
    "morning_brief_hour": 8,  # 8 AM ET
    "proactive_close_wrap": True,
    "close_wrap_hour": 16,    # 4:10 PM ET
    "proactive_prebuy_alerts": True,
    "proactive_holding_alerts": True,
    "proactive_sports_alerts": True,
    "proactive_email_morning_digest": False,
    "telegram_nudge_filter": "all",  # "all" | "high_and_briefs" | "off"
    # Gmail
    "gmail_enabled": False,
    "gmail_auth_mode": "app_password",  # "app_password" | "oauth2"
    "gmail_address": "",
    "gmail_app_password": "",
    "gmail_client_id": "",
    "gmail_client_secret": "",
    "gmail_oauth_tokens": {},
    # Telegram
    "telegram_enabled": False,
    "telegram_bot_token": "",
    "telegram_bot_username": "",
    "telegram_allowed_chat_id": "",
    "telegram_chat_label": "",
    "telegram_last_update_id": 0,
    "telegram_active_thread_id": 0,
    "telegram_last_message_at": "",
}

_VALID_VOICES = {"Aoede", "Puck", "Charon", "Kore", "Fenrir"}
_VALID_GMAIL_MODES = {"app_password", "oauth2"}
_VALID_TG_NUDGE_FILTERS = {"all", "high_and_briefs", "off"}

_UI_CMD_LOCK = threading.Lock()
_UI_CMD_SEQ = 0
_UI_CMD_BUFFER: List[Dict[str, Any]] = []
_UI_CMD_MAX = 100


def reset_ui_commands() -> None:
    """Clear in-memory UI command ring buffer (used in tests)."""
    global _UI_CMD_SEQ
    with _UI_CMD_LOCK:
        _UI_CMD_SEQ = 0
        _UI_CMD_BUFFER.clear()


def push_ui_command(cmd: Dict[str, Any]) -> Dict[str, Any]:
    """Append a cross-window UI command to the thread-safe ring buffer."""
    global _UI_CMD_SEQ
    with _UI_CMD_LOCK:
        _UI_CMD_SEQ += 1
        entry = {
            "seq": _UI_CMD_SEQ,
            "created_at": datetime.now(timezone.utc).isoformat(),
            **cmd,
        }
        _UI_CMD_BUFFER.append(entry)
        if len(_UI_CMD_BUFFER) > _UI_CMD_MAX:
            del _UI_CMD_BUFFER[:-_UI_CMD_MAX]
        return dict(entry)


def get_ui_commands_since(after_seq: int = 0) -> Tuple[int, List[Dict[str, Any]]]:
    """Return (latest_seq, [commands with seq > after_seq])."""
    with _UI_CMD_LOCK:
        items = [dict(c) for c in _UI_CMD_BUFFER if int(c.get("seq") or 0) > int(after_seq or 0)]
        return _UI_CMD_SEQ, items


def _mask_secret(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) >= 6:
        return f"••••{cleaned[-4:]}"
    return "••••"


def _starter_memories() -> List[Dict[str, Any]]:
    return [
        {
            "category": "investing_rule",
            "title": "Disciplined GARP & Buy-Zone Entry",
            "content": "Challenge chasing extended breakouts above Pre-Buy entry targets or letting a single equity exceed target portfolio weight without a clear thesis.",
            "importance": 5,
            "pinned": 1,
            "source": "seed",
        },
        {
            "category": "retirement",
            "title": "Endgame Dual-Pension & 62 Horizon",
            "content": "Keep retirement recommendations aligned with joint filing, dual fixed pensions at age 62, and sequence-of-returns cash buffer discipline.",
            "importance": 5,
            "pinned": 1,
            "source": "seed",
        },
        {
            "category": "gaming",
            "title": "Spoiler-Light Sidequest Guidance",
            "content": "Default to spoiler-free tactical hints and map pin highlights in Sidequest unless full spoilers are explicitly requested.",
            "importance": 4,
            "pinned": 1,
            "source": "seed",
        },
    ]


@register_schema_initializer
def init_metis_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS metis_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL DEFAULT 'preference',
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            importance INTEGER NOT NULL DEFAULT 3,
            pinned INTEGER NOT NULL DEFAULT 1,
            source TEXT NOT NULL DEFAULT 'user',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_memories_cat ON metis_memories(category, pinned DESC, importance DESC);

        CREATE TABLE IF NOT EXISTS metis_pending_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_type TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            source_channel TEXT NOT NULL DEFAULT 'web',
            result_text TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            resolved_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_metis_pending_status ON metis_pending_actions(status, id DESC);

        CREATE TABLE IF NOT EXISTS metis_nudges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dedup_key TEXT UNIQUE,
            category TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'info',
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            action_hash TEXT NOT NULL DEFAULT '',
            read INTEGER NOT NULL DEFAULT 0,
            spoken INTEGER NOT NULL DEFAULT 0,
            delivered_channels TEXT NOT NULL DEFAULT 'ui',
            dismissed INTEGER NOT NULL DEFAULT 0,
            thread_id INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_nudges_unread ON metis_nudges(read, id DESC);

        CREATE TABLE IF NOT EXISTS metis_game_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mode TEXT NOT NULL,
            topic TEXT NOT NULL DEFAULT 'General',
            status TEXT NOT NULL DEFAULT 'active',
            score_user INTEGER NOT NULL DEFAULT 0,
            score_metis INTEGER NOT NULL DEFAULT 0,
            round_num INTEGER NOT NULL DEFAULT 1,
            secret_state_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )

    seeded_row = conn.execute(
        "SELECT value FROM core_settings WHERE key = 'metis_seeded'"
    ).fetchone()
    if seeded_row is None:
        existing_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM metis_memories").fetchone()["cnt"]
        now = datetime.now(timezone.utc).isoformat()
        if existing_cnt == 0:
            for m in _starter_memories():
                conn.execute(
                    """
                    INSERT INTO metis_memories (category, title, content, importance, pinned, source, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        m["category"],
                        m["title"],
                        m["content"],
                        m["importance"],
                        m["pinned"],
                        m["source"],
                        now,
                        now,
                    ),
                )
        conn.execute(
            "INSERT OR IGNORE INTO core_settings (key, value) VALUES ('metis_seeded', 'true')"
        )

    nudge_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_nudges)").fetchall()}
    if "dismissed" not in nudge_cols:
        conn.execute("ALTER TABLE metis_nudges ADD COLUMN dismissed INTEGER NOT NULL DEFAULT 0")
    if "thread_id" not in nudge_cols:
        conn.execute("ALTER TABLE metis_nudges ADD COLUMN thread_id INTEGER")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    conn.execute("DELETE FROM metis_nudges WHERE dismissed = 1 AND created_at < ?", (cutoff,))

    conn.execute(
        "INSERT OR IGNORE INTO core_settings (key, value) VALUES ('metis_config', ?)",
        (json.dumps(DEFAULT_METIS_CONFIG),),
    )
    conn.commit()


def normalize_metis_config(raw: Any) -> Dict[str, Any]:
    merged = dict(DEFAULT_METIS_CONFIG)
    if not isinstance(raw, dict):
        return merged

    for bool_key in (
        "enabled",
        "wake_word_default_on",
        "chime_enabled",
        "spoken_desk_alerts",
        "quiet_hours_enabled",
        "proactive_morning_brief",
        "proactive_close_wrap",
        "proactive_prebuy_alerts",
        "proactive_holding_alerts",
        "proactive_sports_alerts",
        "proactive_email_morning_digest",
        "gmail_enabled",
        "telegram_enabled",
    ):
        if raw.get(bool_key) is not None:
            merged[bool_key] = bool(raw[bool_key])

    voice = str(raw.get("voice") or merged["voice"]).strip()
    if voice in _VALID_VOICES:
        merged["voice"] = voice

    g_mode = str(raw.get("gmail_auth_mode") or merged["gmail_auth_mode"]).strip().lower()
    if g_mode in _VALID_GMAIL_MODES:
        merged["gmail_auth_mode"] = g_mode

    tg_filt = str(raw.get("telegram_nudge_filter") or merged["telegram_nudge_filter"]).strip().lower()
    if tg_filt in _VALID_TG_NUDGE_FILTERS:
        merged["telegram_nudge_filter"] = tg_filt

    for int_key, lo, hi in (
        ("auto_sleep_silence_sec", 15, 300),
        ("quiet_hours_start", 0, 23),
        ("quiet_hours_end", 0, 23),
        ("morning_brief_hour", 0, 23),
        ("close_wrap_hour", 0, 23),
        ("telegram_last_update_id", 0, 10_000_000_000),
        ("telegram_active_thread_id", 0, 10_000_000_000),
    ):
        try:
            if raw.get(int_key) is not None:
                merged[int_key] = max(lo, min(hi, int(raw[int_key])))
        except (TypeError, ValueError):
            pass

    for str_key in (
        "gmail_address",
        "gmail_app_password",
        "gmail_client_id",
        "gmail_client_secret",
        "telegram_bot_token",
        "telegram_bot_username",
        "telegram_allowed_chat_id",
        "telegram_chat_label",
        "telegram_last_message_at",
    ):
        if raw.get(str_key) is not None:
            merged[str_key] = str(raw[str_key]).strip()

    if isinstance(raw.get("gmail_oauth_tokens"), dict):
        merged["gmail_oauth_tokens"] = dict(raw["gmail_oauth_tokens"])

    return merged


def get_metis_config(conn: sqlite3.Connection) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT value FROM core_settings WHERE key = 'metis_config'"
    ).fetchone()
    if row is None:
        return dict(DEFAULT_METIS_CONFIG)
    try:
        parsed = json.loads(row["value"])
    except Exception:
        parsed = {}
    return normalize_metis_config(parsed)


def save_metis_config(conn: sqlite3.Connection, patch: Dict[str, Any]) -> Dict[str, Any]:
    current = get_metis_config(conn)
    merged_raw = dict(current)
    for k, v in (patch or {}).items():
        if v is not None:
            merged_raw[k] = v
    normalized = normalize_metis_config(merged_raw)
    conn.execute(
        "INSERT INTO core_settings (key, value) VALUES ('metis_config', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (json.dumps(normalized),),
    )
    conn.commit()
    return normalized


def mask_metis_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Return UI-safe Metis config with all secrets masked or omitted."""
    c = normalize_metis_config(cfg)
    app_pw = str(c.get("gmail_app_password") or "")
    client_sec = str(c.get("gmail_client_secret") or "")
    tg_tok = str(c.get("telegram_bot_token") or "")
    tokens = c.get("gmail_oauth_tokens") if isinstance(c.get("gmail_oauth_tokens"), dict) else {}
    oauth_connected = bool(tokens.get("refresh_token") or tokens.get("access_token"))
    return {
        "enabled": c["enabled"],
        "voice": c["voice"],
        "wake_word_default_on": c["wake_word_default_on"],
        "auto_sleep_silence_sec": c["auto_sleep_silence_sec"],
        "chime_enabled": c["chime_enabled"],
        "spoken_desk_alerts": c["spoken_desk_alerts"],
        "quiet_hours_enabled": c["quiet_hours_enabled"],
        "quiet_hours_start": c["quiet_hours_start"],
        "quiet_hours_end": c["quiet_hours_end"],
        "proactive_morning_brief": c["proactive_morning_brief"],
        "morning_brief_hour": c["morning_brief_hour"],
        "proactive_close_wrap": c["proactive_close_wrap"],
        "close_wrap_hour": c["close_wrap_hour"],
        "proactive_prebuy_alerts": c["proactive_prebuy_alerts"],
        "proactive_holding_alerts": c["proactive_holding_alerts"],
        "proactive_sports_alerts": c["proactive_sports_alerts"],
        "proactive_email_morning_digest": c["proactive_email_morning_digest"],
        "telegram_nudge_filter": c["telegram_nudge_filter"],
        "gmail_enabled": c["gmail_enabled"],
        "gmail_auth_mode": c["gmail_auth_mode"],
        "gmail_address": c["gmail_address"],
        "gmail_app_password_configured": bool(app_pw),
        "gmail_app_password_masked": _mask_secret(app_pw),
        "gmail_client_id": c["gmail_client_id"],
        "gmail_client_secret_configured": bool(client_sec),
        "gmail_client_secret_masked": _mask_secret(client_sec),
        "gmail_oauth_connected": oauth_connected,
        "telegram_enabled": c["telegram_enabled"],
        "telegram_bot_token_configured": bool(tg_tok),
        "telegram_bot_token_masked": _mask_secret(tg_tok),
        "telegram_bot_username": c["telegram_bot_username"],
        "telegram_allowed_chat_id": c["telegram_allowed_chat_id"],
        "telegram_chat_label": c["telegram_chat_label"],
    }


def is_in_quiet_hours(cfg: Dict[str, Any], now_utc: Optional[datetime] = None) -> bool:
    """Return True if Quiet Hours are enabled and current ET hour falls inside [start, end)."""
    c = normalize_metis_config(cfg)
    if not c.get("quiet_hours_enabled", True):
        return False
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        et = now.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        et = now.astimezone(timezone(timedelta(hours=-5)))
    hour = et.hour
    start_h = int(c["quiet_hours_start"])
    end_h = int(c["quiet_hours_end"])
    if start_h == end_h:
        return False
    if start_h < end_h:
        return start_h <= hour < end_h
    return hour >= start_h or hour < end_h


# ── Memory CRUD ───────────────────────────────────────────────────────────────

def _row_to_memory(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "category": str(r["category"]),
        "title": str(r["title"]),
        "content": str(r["content"]),
        "importance": int(r["importance"]),
        "pinned": bool(r["pinned"]),
        "source": str(r["source"]),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_memories(
    conn: sqlite3.Connection,
    *,
    category: Optional[str] = None,
    query: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM metis_memories WHERE 1=1"
    params: List[Any] = []
    if category and category.strip():
        sql += " AND LOWER(category) = LOWER(?)"
        params.append(category.strip())
    if query and query.strip():
        like = f"%{query.strip()}%"
        sql += " AND (title LIKE ? OR content LIKE ? OR category LIKE ?)"
        params.extend([like, like, like])
    sql += " ORDER BY pinned DESC, importance DESC, id DESC LIMIT ?"
    params.append(max(1, min(200, int(limit))))
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_memory(r) for r in rows]


def create_memory(
    conn: sqlite3.Connection,
    *,
    category: str,
    title: str,
    content: str,
    importance: int = 3,
    pinned: bool = True,
    source: str = "user",
) -> Dict[str, Any]:
    clean_title = (title or "").strip()[:120]
    clean_content = (content or "").strip()[:2000]
    if not clean_title or not clean_content:
        raise ValueError("Memory title and content are required.")
    clean_cat = (category or "preference").strip().lower()[:40] or "preference"
    imp = max(1, min(5, int(importance)))
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_memories (category, title, content, importance, pinned, source, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (clean_cat, clean_title, clean_content, imp, 1 if pinned else 0, (source or "user")[:32], now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_memory(row)


def update_memory(
    conn: sqlite3.Connection,
    memory_id: int,
    *,
    category: Optional[str] = None,
    title: Optional[str] = None,
    content: Optional[str] = None,
    importance: Optional[int] = None,
    pinned: Optional[bool] = None,
) -> Dict[str, Any]:
    existing = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (memory_id,)).fetchone()
    if not existing:
        raise KeyError("Memory not found.")
    next_cat = (category.strip().lower()[:40] if category is not None else existing["category"]) or existing["category"]
    next_title = (title.strip()[:120] if title is not None else existing["title"]) or existing["title"]
    next_content = (content.strip()[:2000] if content is not None else existing["content"]) or existing["content"]
    next_imp = max(1, min(5, int(importance))) if importance is not None else int(existing["importance"])
    next_pin = (1 if pinned else 0) if pinned is not None else int(existing["pinned"])
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE metis_memories
        SET category = ?, title = ?, content = ?, importance = ?, pinned = ?, updated_at = ?
        WHERE id = ?
        """,
        (next_cat, next_title, next_content, next_imp, next_pin, now, memory_id),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (memory_id,)).fetchone()
    return _row_to_memory(row)


def delete_memory(conn: sqlite3.Connection, memory_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_memories WHERE id = ?", (memory_id,))
    conn.commit()
    return cur.rowcount > 0


def _find_target_memory(
    conn: sqlite3.Connection,
    *,
    memory_id: Optional[int] = None,
    match_query: Optional[str] = None,
    title: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if memory_id is not None:
        row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (int(memory_id),)).fetchone()
        if row:
            return _row_to_memory(row)

    for q_raw in (match_query, title):
        q = (q_raw or "").strip()
        if not q:
            continue
        exact = conn.execute(
            "SELECT * FROM metis_memories WHERE LOWER(title) = LOWER(?) LIMIT 1",
            (q,),
        ).fetchone()
        if exact:
            return _row_to_memory(exact)

    mq = (match_query or "").strip()
    if mq:
        like = f"%{mq}%"
        fuzzy = conn.execute(
            """
            SELECT * FROM metis_memories
            WHERE LOWER(title) LIKE LOWER(?) OR LOWER(content) LIKE LOWER(?)
            ORDER BY pinned DESC, importance DESC, id DESC
            LIMIT 1
            """,
            (like, like),
        ).fetchone()
        if fuzzy:
            return _row_to_memory(fuzzy)
    return None


def resolve_and_manage_memory(
    conn: sqlite3.Connection,
    *,
    action: str = "upsert",
    memory_id: Optional[int] = None,
    match_query: Optional[str] = None,
    category: Optional[str] = None,
    title: Optional[str] = None,
    content: Optional[str] = None,
    importance: Optional[int] = None,
    pinned: Optional[bool] = None,
    source: str = "metis",
) -> Dict[str, Any]:
    """Create, upsert, update, pin/unpin, or delete a mentor memory via ID or title/keyword match."""
    act = (action or "upsert").strip().lower()
    target = _find_target_memory(conn, memory_id=memory_id, match_query=match_query, title=title)

    if act in ("upsert", "create"):
        if target is not None:
            updated = update_memory(
                conn,
                target["id"],
                category=category,
                title=title,
                content=content,
                importance=importance,
                pinned=pinned,
            )
            return {"status": "updated", "memory": updated}
        created = create_memory(
            conn,
            category=category or "preference",
            title=title or (match_query or "Mentor Note"),
            content=content or "",
            importance=int(importance) if importance is not None else 4,
            pinned=True if pinned is None else bool(pinned),
            source=source,
        )
        return {"status": "created", "memory": created}

    if target is None:
        raise ValueError("No matching mentor memory found.")

    if act == "update":
        updated = update_memory(
            conn,
            target["id"],
            category=category,
            title=title,
            content=content,
            importance=importance,
            pinned=pinned,
        )
        return {"status": "updated", "memory": updated}

    if act in ("pin", "unpin"):
        updated = update_memory(conn, target["id"], pinned=(act == "pin"))
        return {"status": act, "memory": updated}

    if act == "delete":
        delete_memory(conn, target["id"])
        return {"status": "deleted", "deleted_id": target["id"], "title": target["title"]}

    raise ValueError(f"Unsupported memory action '{action}'.")


# ── Pending Actions CRUD ──────────────────────────────────────────────────────

def _row_to_pending_action(r: sqlite3.Row) -> Dict[str, Any]:
    try:
        payload = json.loads(r["payload_json"] or "{}")
    except Exception:
        payload = {}
    return {
        "id": int(r["id"]),
        "action_type": str(r["action_type"]),
        "title": str(r["title"]),
        "summary": str(r["summary"]),
        "payload": payload if isinstance(payload, dict) else {},
        "status": str(r["status"]),
        "source_channel": str(r["source_channel"]),
        "result_text": str(r["result_text"] or ""),
        "created_at": str(r["created_at"]),
        "resolved_at": r["resolved_at"],
    }


def create_pending_action(
    conn: sqlite3.Connection,
    *,
    action_type: str,
    title: str,
    summary: str,
    payload: Dict[str, Any],
    source_channel: str = "web",
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_pending_actions (action_type, title, summary, payload_json, status, source_channel, created_at)
        VALUES (?, ?, ?, ?, 'pending', ?, ?)
        """,
        (action_type, title[:160], summary[:400], json.dumps(payload or {}), (source_channel or "web")[:32], now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_pending_actions WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_pending_action(row)


def list_pending_actions(
    conn: sqlite3.Connection,
    *,
    status: Optional[str] = "pending",
    limit: int = 30,
) -> List[Dict[str, Any]]:
    if status:
        rows = conn.execute(
            "SELECT * FROM metis_pending_actions WHERE status = ? ORDER BY id DESC LIMIT ?",
            (status, max(1, min(100, int(limit)))),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metis_pending_actions ORDER BY id DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        ).fetchall()
    return [_row_to_pending_action(r) for r in rows]


def get_pending_action(conn: sqlite3.Connection, action_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM metis_pending_actions WHERE id = ?", (action_id,)).fetchone()
    return _row_to_pending_action(row) if row else None


def mark_pending_action(
    conn: sqlite3.Connection,
    action_id: int,
    *,
    status: str,
    result_text: str = "",
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE metis_pending_actions
        SET status = ?, result_text = ?, resolved_at = ?
        WHERE id = ?
        """,
        (status, (result_text or "")[:400], now, action_id),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_pending_actions WHERE id = ?", (action_id,)).fetchone()
    return _row_to_pending_action(row)


# ── Nudges CRUD ───────────────────────────────────────────────────────────────

def _row_to_nudge(r: sqlite3.Row) -> Dict[str, Any]:
    keys = r.keys()
    return {
        "id": int(r["id"]),
        "dedup_key": r["dedup_key"],
        "category": str(r["category"]),
        "severity": str(r["severity"]),
        "title": str(r["title"]),
        "body": str(r["body"]),
        "action_hash": str(r["action_hash"] or ""),
        "read": bool(r["read"]),
        "spoken": bool(r["spoken"]),
        "dismissed": bool(r["dismissed"]) if "dismissed" in keys else False,
        "thread_id": int(r["thread_id"]) if ("thread_id" in keys and r["thread_id"] is not None) else None,
        "delivered_channels": str(r["delivered_channels"] or "ui"),
        "created_at": str(r["created_at"]),
    }


def add_nudge_if_new(
    conn: sqlite3.Connection,
    *,
    dedup_key: str,
    category: str,
    severity: str,
    title: str,
    body: str,
    action_hash: str = "",
    delivered_channels: str = "ui",
) -> Optional[Dict[str, Any]]:
    existing = conn.execute(
        "SELECT 1 FROM metis_nudges WHERE dedup_key = ?", (dedup_key,)
    ).fetchone()
    if existing is not None:
        return None
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_nudges (dedup_key, category, severity, title, body, action_hash, delivered_channels, dismissed, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (dedup_key, category, severity, title[:160], body[:1000], action_hash, delivered_channels, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_nudges WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_nudge(row)


def upsert_nudge(
    conn: sqlite3.Connection,
    *,
    dedup_key: str,
    category: str,
    severity: str,
    title: str,
    body: str,
    action_hash: str = "",
    delivered_channels: str = "ui",
) -> Dict[str, Any]:
    """Insert or refresh an explicit user-triggered briefing nudge so it surfaces unread cleanly."""
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO metis_nudges (dedup_key, category, severity, title, body, action_hash, delivered_channels, read, dismissed, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
        ON CONFLICT(dedup_key) DO UPDATE SET
            category = excluded.category,
            severity = excluded.severity,
            title = excluded.title,
            body = excluded.body,
            action_hash = excluded.action_hash,
            read = 0,
            dismissed = 0,
            created_at = excluded.created_at
        """,
        (dedup_key, category, severity, title[:160], body[:1000], action_hash, delivered_channels, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_nudges WHERE dedup_key = ?", (dedup_key,)).fetchone()
    return _row_to_nudge(row)


def list_nudges(
    conn: sqlite3.Connection,
    *,
    unread_only: bool = False,
    include_dismissed: bool = False,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    if not include_dismissed:
        clauses.append("dismissed = 0")
    if unread_only:
        clauses.append("read = 0")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM metis_nudges{where} ORDER BY id DESC LIMIT ?",
        (max(1, min(100, int(limit))),),
    ).fetchall()
    return [_row_to_nudge(r) for r in rows]


def mark_nudges_read(conn: sqlite3.Connection, nudge_ids: Optional[List[int]] = None) -> int:
    if nudge_ids:
        placeholders = ",".join("?" for _ in nudge_ids)
        cur = conn.execute(
            f"UPDATE metis_nudges SET read = 1 WHERE id IN ({placeholders}) AND dismissed = 0",
            [int(nid) for nid in nudge_ids],
        )
    else:
        cur = conn.execute("UPDATE metis_nudges SET read = 1 WHERE read = 0 AND dismissed = 0")
    conn.commit()
    return cur.rowcount


def dismiss_nudges(
    conn: sqlite3.Connection,
    *,
    nudge_ids: Optional[List[int]] = None,
    read_only: bool = False,
) -> int:
    """Soft-dismiss nudges so dedup_keys stay intact while clearing UI clutter."""
    if nudge_ids:
        placeholders = ",".join("?" for _ in nudge_ids)
        cur = conn.execute(
            f"UPDATE metis_nudges SET dismissed = 1, read = 1 WHERE id IN ({placeholders}) AND dismissed = 0",
            [int(nid) for nid in nudge_ids],
        )
    elif read_only:
        cur = conn.execute("UPDATE metis_nudges SET dismissed = 1 WHERE read = 1 AND dismissed = 0")
    else:
        cur = conn.execute("UPDATE metis_nudges SET dismissed = 1, read = 1 WHERE dismissed = 0")
    conn.commit()
    return cur.rowcount


def link_nudge_thread(
    conn: sqlite3.Connection,
    nudge_id: int,
    thread_id: int,
    *,
    mark_read: bool = True,
) -> bool:
    """Associate a nudge with the Metis thread where it was analyzed."""
    cur = conn.execute(
        """
        UPDATE metis_nudges
        SET thread_id = ?, read = CASE WHEN ? THEN 1 ELSE read END
        WHERE id = ?
        """,
        (int(thread_id), 1 if mark_read else 0, int(nudge_id)),
    )
    conn.commit()
    return cur.rowcount > 0


# ── Game Sessions CRUD ────────────────────────────────────────────────────────

def _row_to_game_session(r: sqlite3.Row) -> Dict[str, Any]:
    try:
        secret_state = json.loads(r["secret_state_json"] or "{}")
    except Exception:
        secret_state = {}
    return {
        "id": int(r["id"]),
        "mode": str(r["mode"]),
        "topic": str(r["topic"]),
        "status": str(r["status"]),
        "score_user": int(r["score_user"]),
        "score_metis": int(r["score_metis"]),
        "round_num": int(r["round_num"]),
        "secret_state": secret_state if isinstance(secret_state, dict) else {},
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def get_active_game_session(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM metis_game_sessions WHERE status = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return _row_to_game_session(row) if row else None


def public_game_view(session: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Return UI-safe view of a game session without leaking hidden answers."""
    if not session:
        return None
    sec = session.get("secret_state") or {}
    return {
        "id": session["id"],
        "mode": session["mode"],
        "topic": session["topic"],
        "status": session["status"],
        "score_user": session["score_user"],
        "score_metis": session["score_metis"],
        "round_num": session["round_num"],
        "prompt_text": str(sec.get("prompt_text") or ""),
        "choices": list(sec.get("choices") or []),
        "last_feedback": str(sec.get("last_feedback") or ""),
        "hints_used": int(sec.get("hints_used") or 0),
        "updated_at": session["updated_at"],
    }


# ── Credenza Desk Timer Persistence & Control ─────────────────────────────────

DEFAULT_DESK_TIMER: Dict[str, Any] = {
    "status": "idle",  # "idle" | "running" | "paused" | "done"
    "duration_sec": 1500,
    "remaining_ms": 1500 * 1000,
    "ends_at_epoch_ms": None,
    "label": "",
    "muted": False,
    "run_id": 0,
    "notified_done": False,
    "version": 0,
    "updated_at": "",
}


def format_timer_ms(ms: int) -> str:
    """Format remaining milliseconds as HH:MM:SS or MM:SS."""
    total_sec = max(0, int(math.ceil(max(0, ms) / 1000.0)))
    hrs = total_sec // 3600
    mins = (total_sec % 3600) // 60
    secs = total_sec % 60
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _load_raw_desk_timer(conn: sqlite3.Connection) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT value FROM core_settings WHERE key = 'metis_desk_timer'"
    ).fetchone()
    raw: Any = {}
    if row and row["value"]:
        try:
            raw = json.loads(row["value"])
        except Exception:
            raw = {}
    state = dict(DEFAULT_DESK_TIMER)
    if isinstance(raw, dict):
        for k in DEFAULT_DESK_TIMER:
            if k in raw:
                state[k] = raw[k]
    return state


def _save_raw_desk_timer(conn: sqlite3.Connection, state: Dict[str, Any]) -> None:
    clean = {k: state.get(k, DEFAULT_DESK_TIMER[k]) for k in DEFAULT_DESK_TIMER}
    conn.execute(
        "INSERT INTO core_settings (key, value) VALUES ('metis_desk_timer', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (json.dumps(clean),),
    )
    conn.commit()


def get_desk_timer(
    conn: sqlite3.Connection,
    *,
    now_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """Read current wall-clock Desk Timer state, advancing running -> done if expired."""
    state = _load_raw_desk_timer(conn)
    cur_ms = int(now_ms if now_ms is not None else time.time() * 1000)

    if state.get("status") == "running" and state.get("ends_at_epoch_ms") is not None:
        left = max(0, int(state["ends_at_epoch_ms"]) - cur_ms)
        state["remaining_ms"] = left
        if left == 0:
            state["status"] = "done"
            state["ends_at_epoch_ms"] = None
            state["version"] = int(state.get("version") or 0) + 1
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            _save_raw_desk_timer(conn, state)

    return {
        **state,
        "remaining_formatted": format_timer_ms(int(state.get("remaining_ms") or 0)),
    }


def mark_desk_timer_notified(conn: sqlite3.Connection, run_id: int) -> bool:
    """Atomically claim notification dispatch for a completed timer run_id."""
    state = _load_raw_desk_timer(conn)
    if int(state.get("run_id") or 0) == int(run_id) and not state.get("notified_done"):
        state["notified_done"] = True
        _save_raw_desk_timer(conn, state)
        return True
    return False


def control_desk_timer(
    conn: sqlite3.Connection,
    *,
    action: str,
    minutes: Optional[float] = None,
    seconds: Optional[int] = None,
    label: Optional[str] = None,
    muted: Optional[bool] = None,
    emit_ui_command: bool = True,
    now_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """Mutate Desk Timer state synchronously and optionally emit a cross-window UI command."""
    cur_ms = int(now_ms if now_ms is not None else time.time() * 1000)
    state = get_desk_timer(conn, now_ms=cur_ms)
    state.pop("remaining_formatted", None)
    act = (action or "status").strip().lower()

    if act == "status":
        return {
            **state,
            "remaining_formatted": format_timer_ms(int(state.get("remaining_ms") or 0)),
        }

    if act == "complete":
        transitioned = state.get("status") == "running"
        if transitioned:
            state["status"] = "done"
            state["remaining_ms"] = 0
            state["ends_at_epoch_ms"] = None
            state["version"] = int(state.get("version") or 0) + 1
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            _save_raw_desk_timer(conn, state)
        out = {
            **state,
            "remaining_formatted": format_timer_ms(int(state.get("remaining_ms") or 0)),
        }
        if transitioned and emit_ui_command:
            push_ui_command({"type": "desk_timer", "timer": out})
        return out

    has_time_arg = minutes is not None or seconds is not None
    req_sec = int(round(float(minutes or 0.0) * 60.0 + float(seconds or 0))) if has_time_arg else None

    if act == "start":
        if req_sec is not None:
            clamped_sec = max(1, min(999 * 60, req_sec))
            state["duration_sec"] = clamped_sec
            state["remaining_ms"] = clamped_sec * 1000
            state["ends_at_epoch_ms"] = cur_ms + clamped_sec * 1000
            state["status"] = "running"
            state["run_id"] = int(state.get("run_id") or 0) + 1
            state["notified_done"] = False
        else:
            rem = int(state.get("remaining_ms") or 0)
            if rem <= 0 or state.get("status") == "done":
                rem = max(1000, int(state.get("duration_sec") or 1500) * 1000)
                state["run_id"] = int(state.get("run_id") or 0) + 1
                state["notified_done"] = False
            elif state.get("status") == "idle":
                state["run_id"] = int(state.get("run_id") or 0) + 1
                state["notified_done"] = False
            state["remaining_ms"] = rem
            state["ends_at_epoch_ms"] = cur_ms + rem
            state["status"] = "running"
        if label is not None:
            state["label"] = str(label).strip()[:60]
    elif act == "resume":
        rem = int(state.get("remaining_ms") or 0)
        if rem <= 0 or state.get("status") == "done":
            rem = max(1000, int(state.get("duration_sec") or 1500) * 1000)
            state["run_id"] = int(state.get("run_id") or 0) + 1
            state["notified_done"] = False
        state["remaining_ms"] = rem
        state["ends_at_epoch_ms"] = cur_ms + rem
        state["status"] = "running"
        if label is not None:
            state["label"] = str(label).strip()[:60]
    elif act == "set":
        clamped_sec = (
            max(0, min(999 * 60, req_sec))
            if req_sec is not None
            else int(state.get("duration_sec") or 1500)
        )
        state["duration_sec"] = clamped_sec
        state["remaining_ms"] = clamped_sec * 1000
        state["ends_at_epoch_ms"] = None
        state["status"] = "idle"
        state["notified_done"] = False
        if label is not None:
            state["label"] = str(label).strip()[:60]
    elif act == "pause":
        if state.get("status") == "running":
            left = max(0, int(state.get("ends_at_epoch_ms") or cur_ms) - cur_ms)
            state["remaining_ms"] = left
            state["ends_at_epoch_ms"] = None
            state["status"] = "paused" if left > 0 else "done"
    elif act == "add_time":
        delta_sec = req_sec if req_sec is not None else 300
        base_rem = 0 if state.get("status") == "done" else int(state.get("remaining_ms") or 0)
        new_rem = max(1000, min(999 * 60 * 1000, base_rem + delta_sec * 1000))
        state["remaining_ms"] = new_rem
        if new_rem > int(state.get("duration_sec") or 0) * 1000:
            state["duration_sec"] = int(round(new_rem / 1000.0))
        if state.get("status") in ("running", "done"):
            state["status"] = "running"
            state["ends_at_epoch_ms"] = cur_ms + new_rem
            if state.get("notified_done"):
                state["run_id"] = int(state.get("run_id") or 0) + 1
                state["notified_done"] = False
        if label is not None:
            state["label"] = str(label).strip()[:60]
    elif act in ("reset", "stop", "cancel", "clear"):
        state["ends_at_epoch_ms"] = None
        state["status"] = "idle"
        state["remaining_ms"] = int(state.get("duration_sec") or 1500) * 1000
        state["notified_done"] = True
        if act in ("cancel", "clear"):
            state["label"] = ""
        elif label is not None:
            state["label"] = str(label).strip()[:60]
    elif act in ("mute", "unmute"):
        state["muted"] = act == "mute"
    else:
        raise ValueError(f"Unsupported timer action '{action}'.")

    if muted is not None:
        state["muted"] = bool(muted)

    state["version"] = int(state.get("version") or 0) + 1
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_raw_desk_timer(conn, state)

    out = {
        **state,
        "remaining_formatted": format_timer_ms(int(state.get("remaining_ms") or 0)),
    }
    if emit_ui_command:
        push_ui_command({"type": "desk_timer", "timer": out})
    return out
