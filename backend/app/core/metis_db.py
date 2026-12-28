from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .database import register_schema_initializer
from .metis_tts import (
    DEFAULT_ORPHEUS_URL,
    DEFAULT_ORPHEUS_VOICE,
    DEFAULT_TTS_VOICE,
    VALID_ORPHEUS_VOICE_IDS,
    VALID_TTS_ENGINES,
    VALID_TTS_VOICE_IDS,
)
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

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
    "quiet_hours_flash_mode": "silent",  # "silent" | "audible" | "block"
    "proactive_morning_brief": True,
    "morning_brief_hour": 9,  # 9 AM ET
    "proactive_nooner": True,
    "nooner_hour": 12,  # 12 PM ET
    "nooner_telegram_voice": True,
    "proactive_nightcap": True,
    "nightcap_hour": 21,  # 9:30 PM ET
    "proactive_weekend_shows": True,
    "proactive_close_wrap": True,
    "close_wrap_hour": 17,    # 5 PM ET
    "proactive_prebuy_alerts": True,
    "proactive_holding_alerts": True,
    "proactive_sports_alerts": True,
    "proactive_email_morning_digest": False,
    "telegram_nudge_filter": "streamlined",  # "streamlined" | "high_and_briefs" | "all" | "off"
    "web_search_enabled": True,
    "reply_style": "crisp",
    # Presence & Local/Remote Neural TTS (Orpheus 5090 + Kokoro CPU fallback)
    "tts_engine": "auto",  # "auto" | "orpheus" | "kokoro"
    "orpheus_url": DEFAULT_ORPHEUS_URL,
    "orpheus_voice": DEFAULT_ORPHEUS_VOICE,
    "tts_voice": DEFAULT_TTS_VOICE,
    "tts_speed": 1.0,
    "tts_auto_speak": False,
    "auto_memory_enabled": True,
    "avatar_mode": "3d",  # "3d" | "hybrid" | "orb" | "portrait"
    "ambient_mood": "calm",  # "lively" | "calm" | "war_room" | "socratic" | "radio_dj" | "silent"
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
_VALID_TG_NUDGE_FILTERS = {"streamlined", "high_and_briefs", "all", "off"}
_VALID_QUIET_FLASH_MODES = {"silent", "audible", "block"}
_VALID_REPLY_STYLES = {"crisp", "detailed"}
_VALID_AVATAR_MODES = {"3d", "hybrid", "orb", "portrait"}
_VALID_TTS_VOICES = VALID_TTS_VOICE_IDS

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
    if is_briefcase_standalone():
        return [
            {
                "category": "analysis_rule",
                "title": "Corroborate Before Escalating",
                "content": "Cross-check single-source OSINT claims against GDELT, ADS-B telemetry, physical hazards, or prediction odds before upgrading threat posture.",
                "importance": 5,
                "pinned": 1,
                "source": "seed",
            },
            {
                "category": "watch_focus",
                "title": "Track Chokepoints & Physical Telemetry",
                "content": "Prioritize maritime chokepoints, GNSS jamming clusters, subsea/grid alerts, and active investigation dossiers.",
                "importance": 4,
                "pinned": 1,
                "source": "seed",
            },
        ]
    if is_alpha_standalone():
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
                "title": "Cash Buffer & Sequence-of-Returns Discipline",
                "content": "Keep retirement withdrawal plans grounded in a durable cash reserve and sequence-of-returns risk management.",
                "importance": 5,
                "pinned": 1,
                "source": "seed",
            },
        ]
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

        CREATE TABLE IF NOT EXISTS metis_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            due_at TEXT,
            notified_at TEXT,
            completed_at TEXT,
            source TEXT NOT NULL DEFAULT 'user',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_tasks_status_due ON metis_tasks(status, due_at);

        CREATE TABLE IF NOT EXISTS metis_phrases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT NOT NULL,
            prompt TEXT NOT NULL,
            app_scope TEXT NOT NULL DEFAULT 'all',
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_phrases_scope ON metis_phrases(app_scope, sort_order ASC, id ASC);
        """
    )

    task_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_tasks)").fetchall()}
    if "priority" not in task_cols:
        conn.execute("ALTER TABLE metis_tasks ADD COLUMN priority INTEGER NOT NULL DEFAULT 2")
    if "app_tag" not in task_cols:
        conn.execute("ALTER TABLE metis_tasks ADD COLUMN app_tag TEXT NOT NULL DEFAULT ''")
    if "recurrence" not in task_cols:
        conn.execute("ALTER TABLE metis_tasks ADD COLUMN recurrence TEXT NOT NULL DEFAULT ''")
    if "pinned_today" not in task_cols:
        conn.execute("ALTER TABLE metis_tasks ADD COLUMN pinned_today INTEGER NOT NULL DEFAULT 0")

    msg_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_agent_messages'"
    ).fetchone()
    if msg_table is not None:
        msg_cols = {r["name"] for r in conn.execute("PRAGMA table_info(core_agent_messages)").fetchall()}
        if "quick_replies_json" not in msg_cols:
            conn.execute(
                "ALTER TABLE core_agent_messages ADD COLUMN quick_replies_json TEXT NOT NULL DEFAULT '[]'"
            )

    phrases_seeded_row = conn.execute(
        "SELECT value FROM core_settings WHERE key = 'metis_phrases_seeded'"
    ).fetchone()
    if phrases_seeded_row is None:
        now_p = datetime.now(timezone.utc).isoformat()
        if is_briefcase_standalone():
            starter_phrases = [
                ("Morning Brief", "Good morning, Metis", "all", 10),
                ("Day Wrap", "How was our day, Metis?", "all", 20),
                ("My Tasks Today", "List my overdue, due today, and Top 3 tasks.", "all", 30),
                ("Briefcase Pulse", "Give me a crisp Briefcase theater and homeland pulse.", "briefcase", 40),
                ("Watch Alerts", "Summarize active Briefcase keyword watch alerts and top escalations.", "briefcase", 50),
                ("Open Dossiers", "Review my active investigation dossiers and corroboration gaps.", "briefcase", 60),
            ]
        elif is_alpha_standalone():
            starter_phrases = [
                ("Morning Brief", "Good morning, Metis", "all", 10),
                ("Day Wrap", "How was our day, Metis?", "all", 20),
                ("My Tasks Today", "List my overdue, due today, and Top 3 tasks.", "all", 30),
                ("Stress-Test Trade", "Stress-test buying ", "alpha", 40),
                ("Antechamber Check", "Which Antechamber setups are closest to strike price right now?", "alpha", 50),
                ("Playbook Audit", "/playbook", "alpha", 60),
            ]
        else:
            starter_phrases = [
                ("Morning Brief", "Good morning, Metis", "all", 10),
                ("Day Wrap", "How was our day, Metis?", "all", 20),
                ("My Tasks Today", "List my overdue, due today, and Top 3 tasks.", "all", 30),
                ("Stress-Test Trade", "Stress-test buying ", "alpha", 40),
                ("Antechamber Check", "Which Antechamber setups are closest to strike price right now?", "alpha", 50),
                ("Briefcase Pulse", "Give me a crisp Briefcase theater and homeland pulse.", "briefcase", 60),
                ("Tonight's Dinner", "What's on the Chef plan for dinner tonight and do I need to thaw anything?", "chef", 70),
            ]
        for lbl, prm, sc, ord_val in starter_phrases:
            conn.execute(
                """
                INSERT INTO metis_phrases (label, prompt, app_scope, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (lbl, prm, sc, ord_val, now_p, now_p),
            )
        conn.execute(
            "INSERT OR IGNORE INTO core_settings (key, value) VALUES ('metis_phrases_seeded', 'true')"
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

    # Additive Memory v2 columns (status, entity tags, Decision Journal review dates, recall stats)
    mem_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memories)").fetchall()}
    if "status" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
    if "entity_tags" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN entity_tags TEXT NOT NULL DEFAULT ''")
    if "review_at" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN review_at TEXT")
    if "reviewed_at" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN reviewed_at TEXT")
    if "recall_count" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN recall_count INTEGER NOT NULL DEFAULT 0")
    if "last_recalled_at" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN last_recalled_at TEXT")
    if "contradicts_id" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN contradicts_id INTEGER")

    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_metis_memories_status ON metis_memories(status, pinned DESC, importance DESC);
        CREATE INDEX IF NOT EXISTS idx_metis_memories_review ON metis_memories(review_at, reviewed_at);

        CREATE VIRTUAL TABLE IF NOT EXISTS metis_memories_fts USING fts5(
            title,
            content,
            category,
            entity_tags,
            content='',
            tokenize='porter unicode61'
        );

        CREATE TABLE IF NOT EXISTS metis_memory_consolidation_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            last_message_id INTEGER NOT NULL DEFAULT 0,
            examined_messages INTEGER NOT NULL DEFAULT 0,
            auto_saved_count INTEGER NOT NULL DEFAULT 0,
            staged_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ok',
            summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )

    # Backfill FTS5 index for pre-existing active memories on first migration
    try:
        fts_cnt = conn.execute("SELECT COUNT(*) FROM metis_memories_fts").fetchone()[0]
        mem_cnt = conn.execute("SELECT COUNT(*) FROM metis_memories WHERE status = 'active'").fetchone()[0]
        if mem_cnt > 0 and fts_cnt == 0:
            rows = conn.execute(
                "SELECT id, title, content, category, entity_tags FROM metis_memories WHERE status = 'active'"
            ).fetchall()
            for r in rows:
                conn.execute(
                    "INSERT INTO metis_memories_fts (rowid, title, content, category, entity_tags) VALUES (?, ?, ?, ?, ?)",
                    (int(r["id"]), r["title"], r["content"], r["category"], r["entity_tags"] or ""),
                )
    except Exception:
        pass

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
        "proactive_nooner",
        "nooner_telegram_voice",
        "proactive_nightcap",
        "proactive_weekend_shows",
        "proactive_close_wrap",
        "proactive_prebuy_alerts",
        "proactive_holding_alerts",
        "proactive_sports_alerts",
        "proactive_email_morning_digest",
        "web_search_enabled",
        "tts_auto_speak",
        "auto_memory_enabled",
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

    qh_flash = str(raw.get("quiet_hours_flash_mode") or merged.get("quiet_hours_flash_mode") or "silent").strip().lower()
    if qh_flash in _VALID_QUIET_FLASH_MODES:
        merged["quiet_hours_flash_mode"] = qh_flash

    r_style = str(raw.get("reply_style") or merged.get("reply_style") or "crisp").strip().lower()
    if r_style in _VALID_REPLY_STYLES:
        merged["reply_style"] = r_style

    a_mode = str(raw.get("avatar_mode") or merged.get("avatar_mode") or "3d").strip().lower()
    if a_mode in _VALID_AVATAR_MODES:
        merged["avatar_mode"] = a_mode

    amb_mood = str(raw.get("ambient_mood") or merged.get("ambient_mood") or "calm").strip().lower()
    if amb_mood in {"lively", "calm", "war_room", "socratic", "radio_dj", "silent"}:
        merged["ambient_mood"] = amb_mood

    tts_engine = str(raw.get("tts_engine") or merged.get("tts_engine") or "auto").strip().lower()
    if tts_engine in VALID_TTS_ENGINES:
        merged["tts_engine"] = tts_engine

    if raw.get("orpheus_url") is not None:
        merged["orpheus_url"] = str(raw.get("orpheus_url") or "").strip()[:240]

    orpheus_voice = str(raw.get("orpheus_voice") or merged.get("orpheus_voice") or DEFAULT_ORPHEUS_VOICE).strip().lower()
    if orpheus_voice in VALID_ORPHEUS_VOICE_IDS:
        merged["orpheus_voice"] = orpheus_voice

    tts_voice = str(raw.get("tts_voice") or merged.get("tts_voice") or DEFAULT_TTS_VOICE).strip()
    if tts_voice in _VALID_TTS_VOICES:
        merged["tts_voice"] = tts_voice

    if raw.get("tts_speed") is not None:
        try:
            merged["tts_speed"] = max(0.75, min(1.35, float(raw["tts_speed"])))
        except (TypeError, ValueError):
            pass

    for int_key, lo, hi in (
        ("auto_sleep_silence_sec", 15, 300),
        ("quiet_hours_start", 0, 23),
        ("quiet_hours_end", 0, 23),
        ("morning_brief_hour", 0, 23),
        ("nooner_hour", 0, 23),
        ("nightcap_hour", 18, 23),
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
        "quiet_hours_flash_mode": c.get("quiet_hours_flash_mode", "silent"),
        "proactive_morning_brief": c["proactive_morning_brief"],
        "morning_brief_hour": c["morning_brief_hour"],
        "proactive_nooner": c["proactive_nooner"],
        "nooner_hour": c["nooner_hour"],
        "nooner_telegram_voice": c["nooner_telegram_voice"],
        "proactive_nightcap": c["proactive_nightcap"],
        "nightcap_hour": c["nightcap_hour"],
        "proactive_weekend_shows": c["proactive_weekend_shows"],
        "proactive_close_wrap": c["proactive_close_wrap"],
        "close_wrap_hour": c["close_wrap_hour"],
        "proactive_prebuy_alerts": c["proactive_prebuy_alerts"],
        "proactive_holding_alerts": c["proactive_holding_alerts"],
        "proactive_sports_alerts": c["proactive_sports_alerts"],
        "proactive_email_morning_digest": c["proactive_email_morning_digest"],
        "telegram_nudge_filter": c["telegram_nudge_filter"],
        "reply_style": c["reply_style"],
        "web_search_enabled": c["web_search_enabled"],
        "tts_engine": c["tts_engine"],
        "orpheus_url": c["orpheus_url"],
        "orpheus_voice": c["orpheus_voice"],
        "tts_voice": c["tts_voice"],
        "tts_speed": c["tts_speed"],
        "tts_auto_speak": c["tts_auto_speak"],
        "auto_memory_enabled": c["auto_memory_enabled"],
        "avatar_mode": c["avatar_mode"],
        "ambient_mood": c["ambient_mood"],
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

def _sync_memory_fts(conn: sqlite3.Connection, row: sqlite3.Row | None, memory_id: int) -> None:
    """Keep contentless FTS5 index synchronized with metis_memories."""
    try:
        conn.execute("DELETE FROM metis_memories_fts WHERE rowid = ?", (int(memory_id),))
    except Exception:
        # Contentless FTS5 tables ignore plain DELETE on older builds; use safe try/except
        pass
    if row is not None and str(row["status"] if "status" in row.keys() else "active") == "active":
        try:
            conn.execute(
                "INSERT INTO metis_memories_fts (rowid, title, content, category, entity_tags) VALUES (?, ?, ?, ?, ?)",
                (
                    int(memory_id),
                    str(row["title"] or ""),
                    str(row["content"] or ""),
                    str(row["category"] or ""),
                    str(row["entity_tags"] if "entity_tags" in row.keys() else "") or "",
                ),
            )
        except Exception:
            pass


def _normalize_entity_tags(raw: Any) -> str:
    if isinstance(raw, list):
        parts = [str(x).strip().lower() for x in raw if str(x).strip()]
    else:
        parts = [p.strip().lower() for p in str(raw or "").split(",") if p.strip()]
    return ",".join(dict.fromkeys(parts))[:240]


def _row_to_memory(r: sqlite3.Row) -> Dict[str, Any]:
    keys = set(r.keys())
    raw_tags = str(r["entity_tags"] or "") if "entity_tags" in keys else ""
    return {
        "id": int(r["id"]),
        "category": str(r["category"]),
        "title": str(r["title"]),
        "content": str(r["content"]),
        "importance": int(r["importance"]),
        "pinned": bool(r["pinned"]),
        "source": str(r["source"]),
        "status": str(r["status"] or "active") if "status" in keys else "active",
        "entity_tags": raw_tags,
        "review_at": str(r["review_at"]) if ("review_at" in keys and r["review_at"]) else None,
        "reviewed_at": str(r["reviewed_at"]) if ("reviewed_at" in keys and r["reviewed_at"]) else None,
        "recall_count": int(r["recall_count"] or 0) if "recall_count" in keys else 0,
        "last_recalled_at": str(r["last_recalled_at"]) if ("last_recalled_at" in keys and r["last_recalled_at"]) else None,
        "contradicts_id": int(r["contradicts_id"]) if ("contradicts_id" in keys and r["contradicts_id"] is not None) else None,
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_memories(
    conn: sqlite3.Connection,
    *,
    category: Optional[str] = None,
    query: Optional[str] = None,
    status: str = "active",
    include_pending: bool = False,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM metis_memories WHERE 1=1"
    params: List[Any] = []
    if include_pending:
        sql += " AND status IN ('active', 'pending')"
    elif status and status != "all":
        sql += " AND status = ?"
        params.append(status.strip().lower())
    if category and category.strip():
        sql += " AND LOWER(category) = LOWER(?)"
        params.append(category.strip())
    if query and query.strip():
        like = f"%{query.strip()}%"
        sql += " AND (title LIKE ? OR content LIKE ? OR category LIKE ? OR entity_tags LIKE ?)"
        params.extend([like, like, like, like])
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
    status: str = "active",
    entity_tags: Any = "",
    review_at: Optional[str] = None,
    contradicts_id: Optional[int] = None,
) -> Dict[str, Any]:
    clean_title = (title or "").strip()[:120]
    clean_content = (content or "").strip()[:2000]
    if not clean_title or not clean_content:
        raise ValueError("Memory title and content are required.")
    clean_cat = (category or "preference").strip().lower()[:40] or "preference"
    clean_status = (status or "active").strip().lower()
    if clean_status not in ("active", "pending", "dismissed"):
        clean_status = "active"
    imp = max(1, min(5, int(importance)))
    tags_str = _normalize_entity_tags(entity_tags)
    clean_review = (str(review_at).strip()[:32] if review_at else None) or None
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_memories (
            category, title, content, importance, pinned, source,
            status, entity_tags, review_at, contradicts_id, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            clean_cat,
            clean_title,
            clean_content,
            imp,
            1 if pinned else 0,
            (source or "user")[:32],
            clean_status,
            tags_str,
            clean_review,
            int(contradicts_id) if contradicts_id is not None else None,
            now,
            now,
        ),
    )
    mid = int(cur.lastrowid)
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (mid,)).fetchone()
    _sync_memory_fts(conn, row, mid)
    conn.commit()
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
    status: Optional[str] = None,
    entity_tags: Any = None,
    review_at: Optional[str] = None,
    reviewed_at: Optional[str] = None,
) -> Dict[str, Any]:
    existing = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (memory_id,)).fetchone()
    if not existing:
        raise KeyError("Memory not found.")
    next_cat = (category.strip().lower()[:40] if category is not None else existing["category"]) or existing["category"]
    next_title = (title.strip()[:120] if title is not None else existing["title"]) or existing["title"]
    next_content = (content.strip()[:2000] if content is not None else existing["content"]) or existing["content"]
    next_imp = max(1, min(5, int(importance))) if importance is not None else int(existing["importance"])
    next_pin = (1 if pinned else 0) if pinned is not None else int(existing["pinned"])
    next_status = (status.strip().lower() if status is not None else str(existing["status"] or "active"))
    if next_status not in ("active", "pending", "dismissed"):
        next_status = str(existing["status"] or "active")
    next_tags = _normalize_entity_tags(entity_tags) if entity_tags is not None else str(existing["entity_tags"] or "")
    next_review = (str(review_at).strip()[:32] or None) if review_at is not None else existing["review_at"]
    next_reviewed = (str(reviewed_at).strip()[:40] or None) if reviewed_at is not None else existing["reviewed_at"]
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE metis_memories
        SET category = ?, title = ?, content = ?, importance = ?, pinned = ?,
            status = ?, entity_tags = ?, review_at = ?, reviewed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            next_cat,
            next_title,
            next_content,
            next_imp,
            next_pin,
            next_status,
            next_tags,
            next_review,
            next_reviewed,
            now,
            memory_id,
        ),
    )
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (memory_id,)).fetchone()
    _sync_memory_fts(conn, row, memory_id)
    conn.commit()
    return _row_to_memory(row)


def delete_memory(conn: sqlite3.Connection, memory_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_memories WHERE id = ?", (memory_id,))
    _sync_memory_fts(conn, None, memory_id)
    conn.commit()
    return cur.rowcount > 0


def list_pending_memories(conn: sqlite3.Connection, limit: int = 30) -> List[Dict[str, Any]]:
    return list_memories(conn, status="pending", limit=limit)


def approve_pending_memory(
    conn: sqlite3.Connection,
    memory_id: int,
    *,
    title: Optional[str] = None,
    content: Optional[str] = None,
    category: Optional[str] = None,
    importance: Optional[int] = None,
    pinned: Optional[bool] = None,
    entity_tags: Any = None,
    review_at: Optional[str] = None,
) -> Dict[str, Any]:
    return update_memory(
        conn,
        memory_id,
        status="active",
        title=title,
        content=content,
        category=category,
        importance=importance,
        pinned=pinned,
        entity_tags=entity_tags,
        review_at=review_at,
    )


def dismiss_pending_memory(conn: sqlite3.Connection, memory_id: int) -> Dict[str, Any]:
    return update_memory(conn, memory_id, status="dismissed", pinned=False)


def list_due_decision_memories(
    conn: sqlite3.Connection,
    *,
    now_iso: Optional[str] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    today = (now_iso or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
    rows = conn.execute(
        """
        SELECT * FROM metis_memories
        WHERE status = 'active'
          AND review_at IS NOT NULL AND TRIM(review_at) != ''
          AND SUBSTR(review_at, 1, 10) <= ?
          AND (reviewed_at IS NULL OR TRIM(reviewed_at) = '')
        ORDER BY review_at ASC, importance DESC
        LIMIT ?
        """,
        (today, max(1, min(50, int(limit)))),
    ).fetchall()
    return [_row_to_memory(r) for r in rows]


def mark_decision_reviewed(
    conn: sqlite3.Connection,
    memory_id: int,
    *,
    next_review_at: Optional[str] = None,
) -> Dict[str, Any]:
    if next_review_at and next_review_at.strip():
        return update_memory(
            conn,
            memory_id,
            review_at=next_review_at.strip()[:32],
            reviewed_at="",
        )
    return update_memory(
        conn,
        memory_id,
        reviewed_at=datetime.now(timezone.utc).isoformat(),
    )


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
    entity_tags: Any = None,
    review_at: Optional[str] = None,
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
                entity_tags=entity_tags,
                review_at=review_at,
            )
            return {"status": "updated", "memory": updated}
        created = create_memory(
            conn,
            category=category or "preference",
            title=title or (match_query or "Mentor Note"),
            content=content or "",
            importance=int(importance) if importance is not None else 4,
            pinned=True if pinned is None else bool(pinned),
            entity_tags=entity_tags or "",
            review_at=review_at,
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
            entity_tags=entity_tags,
            review_at=review_at,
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
        (dedup_key, category, severity, title[:160], body[:2400], action_hash, delivered_channels, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_nudges WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_nudge(row)


def has_recent_nudge_matching(
    conn: sqlite3.Connection,
    dedup_like: str,
    *,
    hours: float,
    now_utc: Optional[datetime] = None,
) -> bool:
    """Return True if any nudge matching ``dedup_like`` was created within the last ``hours``."""
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    cutoff = (base - timedelta(hours=max(0.0, float(hours)))).isoformat()
    row = conn.execute(
        "SELECT 1 FROM metis_nudges WHERE dedup_key LIKE ? AND created_at >= ? LIMIT 1",
        (dedup_like, cutoff),
    ).fetchone()
    return row is not None


def list_recent_nudges_by_category(
    conn: sqlite3.Connection,
    category: str,
    *,
    hours: float = 16.0,
    limit: int = 5,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Return recent non-dismissed nudges for a single category within the lookback window."""
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    cutoff = (base - timedelta(hours=max(0.0, float(hours)))).isoformat()
    rows = conn.execute(
        """
        SELECT * FROM metis_nudges
        WHERE category = ? AND dismissed = 0 AND created_at >= ?
        ORDER BY id DESC LIMIT ?
        """,
        (category, cutoff, max(1, min(50, int(limit)))),
    ).fetchall()
    return [_row_to_nudge(r) for r in rows]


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
        (dedup_key, category, severity, title[:160], body[:2400], action_hash, delivered_channels, now),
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
            prev_status = state.get("status")
            if rem <= 0 or prev_status == "done":
                rem = max(1000, int(state.get("duration_sec") or 1500) * 1000)
                state["run_id"] = int(state.get("run_id") or 0) + 1
                state["notified_done"] = False
            elif prev_status == "idle":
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


# ── Credenza Desk Pad Persistence & Control ───────────────────────────────────

DESK_PAD_MAX_CHARS = 20000

DEFAULT_DESK_PAD: Dict[str, Any] = {
    "content": "",
    "version": 0,
    "updated_at": "",
    "updated_by": "user",
}


def _load_raw_desk_pad(conn: sqlite3.Connection) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT value FROM core_settings WHERE key = 'metis_desk_pad'"
    ).fetchone()
    raw: Any = {}
    if row and row["value"]:
        try:
            raw = json.loads(row["value"])
        except Exception:
            raw = {}
    state = dict(DEFAULT_DESK_PAD)
    if isinstance(raw, dict):
        for k in DEFAULT_DESK_PAD:
            if k in raw:
                state[k] = raw[k]
    state["content"] = str(state.get("content") or "")[:DESK_PAD_MAX_CHARS]
    state["version"] = int(state.get("version") or 0)
    state["updated_at"] = str(state.get("updated_at") or "")
    state["updated_by"] = str(state.get("updated_by") or "user")
    return state


def _save_raw_desk_pad(conn: sqlite3.Connection, state: Dict[str, Any]) -> None:
    clean = {k: state.get(k, DEFAULT_DESK_PAD[k]) for k in DEFAULT_DESK_PAD}
    conn.execute(
        "INSERT INTO core_settings (key, value) VALUES ('metis_desk_pad', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (json.dumps(clean),),
    )
    conn.commit()


def get_desk_pad(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Read current shared Credenza Desk Pad state from SQLite."""
    state = _load_raw_desk_pad(conn)
    text = state["content"]
    return {
        **state,
        "char_count": len(text),
        "line_count": len(text.splitlines()) if text else 0,
    }


def manage_desk_pad(
    conn: sqlite3.Connection,
    *,
    action: str = "read",
    content: Optional[str] = None,
    updated_by: str = "user",
    emit_ui_command: bool = True,
) -> Dict[str, Any]:
    """Read or mutate shared Desk Pad state and optionally emit a cross-window UI command."""
    act = (action or "read").strip().lower()
    if act in ("read", "get", "status"):
        return get_desk_pad(conn)

    state = _load_raw_desk_pad(conn)
    existing = state["content"]

    if act in ("append", "add"):
        addition = str(content or "")
        if not addition.strip():
            raise ValueError("content is required for append")
        if existing:
            sep = "" if existing.endswith("\n") else "\n"
            next_content = (existing + sep + addition)[:DESK_PAD_MAX_CHARS]
        else:
            next_content = addition[:DESK_PAD_MAX_CHARS]
    elif act == "prepend":
        addition = str(content or "")
        if not addition.strip():
            raise ValueError("content is required for prepend")
        if existing:
            sep = "" if addition.endswith("\n") else "\n"
            next_content = (addition + sep + existing)[:DESK_PAD_MAX_CHARS]
        else:
            next_content = addition[:DESK_PAD_MAX_CHARS]
    elif act in ("replace", "set", "write"):
        next_content = str(content or "")[:DESK_PAD_MAX_CHARS]
    elif act == "clear":
        next_content = ""
    else:
        raise ValueError(f"Unsupported desk pad action: {action}")

    state["content"] = next_content
    state["version"] = int(state.get("version") or 0) + 1
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    state["updated_by"] = (updated_by or "user").strip() or "user"
    _save_raw_desk_pad(conn, state)

    out = get_desk_pad(conn)
    if emit_ui_command:
        push_ui_command({"type": "desk_pad", "pad": out})
    return out


# ── Reminders & To-Dos (metis_tasks) ──────────────────────────────────────────

import re as _re

TASK_STATUSES = ("open", "done")
TASK_SNOOZE_PRESETS = ("15m", "1h", "3h", "tomorrow")
_WEEKDAY_MAP = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}
_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def _et_zone():
    try:
        return ZoneInfo("America/New_York")
    except Exception:
        return timezone(timedelta(hours=-5))


def _ensure_utc(now_utc: Optional[datetime] = None) -> datetime:
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_utc_iso(dt: datetime) -> str:
    return _ensure_utc(dt).replace(microsecond=0).isoformat()


def _parse_iso_dt(raw: Optional[str]) -> Optional[datetime]:
    s = str(raw or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_et_zone())
    return dt.astimezone(timezone.utc)


def _parse_clock_fragment(text: Optional[str], default_hour: int = 9, default_min: int = 0) -> tuple[int, int]:
    """Parse time-of-day fragments like '5pm', '9:30 am', '14:00', 'noon', 'evening'."""
    t = (text or "").strip().lower()
    if not t:
        return default_hour, default_min
    t = _re.sub(r"^(?:at|around|by)\s+", "", t).strip()
    if t in ("noon", "12pm", "12:00pm"):
        return 12, 0
    if t in ("midnight", "12am", "12:00am"):
        return 0, 0
    if t in ("morning", "this morning"):
        return 9, 0
    if t in ("afternoon", "this afternoon"):
        return 14, 0
    if t in ("evening", "tonight", "this evening"):
        return 19, 0
    m = _re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", t)
    if not m:
        raise ValueError(f"Unrecognized time expression: {text}")
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = (m.group(3) or "").lower()
    if minute < 0 or minute > 59:
        raise ValueError(f"Invalid minute in time expression: {text}")
    if ampm:
        if hour < 1 or hour > 12:
            raise ValueError(f"Invalid 12h hour in time expression: {text}")
        if ampm == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    elif hour < 0 or hour > 23:
        raise ValueError(f"Invalid 24h hour in time expression: {text}")
    return hour, minute


def parse_natural_due_at(
    raw: Optional[str],
    now_utc: Optional[datetime] = None,
) -> Optional[str]:
    """Parse ISO or natural-language due date/time into a canonical UTC ISO string.

    Naive dates/times default to America/New_York (ET) so reminders match
    Metis quiet hours and market-hours expectations.
    """
    text = str(raw or "").strip()
    if not text or text.lower() in ("none", "null", "clear", "no due date"):
        return None

    now = _ensure_utc(now_utc)
    et_tz = _et_zone()
    now_et = now.astimezone(et_tz)

    # 1. Exact ISO date or datetime
    if _re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        y, mo, d = map(int, text.split("-"))
        target_et = datetime(y, mo, d, 9, 0, tzinfo=et_tz)
        return _to_utc_iso(target_et)
    if _re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", text):
        dt = _parse_iso_dt(text)
        if dt is not None:
            return _to_utc_iso(dt)

    norm = _re.sub(r"\s+", " ", text.lower().strip()).rstrip(".!?")
    norm = _re.sub(r"\b(?:et|est|edt)\b$", "", norm).strip()

    # 2. Relative offsets: "in 2 hours", "15m", "in 3 days", "in half an hour"
    if norm in ("in half an hour", "half an hour", "in 30 mins"):
        return _to_utc_iso(now + timedelta(minutes=30))
    if norm in ("in an hour", "an hour", "in 1 hour"):
        return _to_utc_iso(now + timedelta(hours=1))
    m_rel = _re.match(
        r"^(?:in\s+)?(\d+)\s*(m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks)$",
        norm,
    )
    if m_rel:
        val = int(m_rel.group(1))
        unit = m_rel.group(2)[0]
        if unit == "m":
            return _to_utc_iso(now + timedelta(minutes=val))
        if unit == "h":
            return _to_utc_iso(now + timedelta(hours=val))
        if unit == "d":
            return _to_utc_iso(now + timedelta(days=val))
        return _to_utc_iso(now + timedelta(weeks=val))

    # 3. Tonight / this morning / this afternoon / this evening
    if norm in ("tonight", "this evening"):
        target_et = now_et.replace(hour=19, minute=0, second=0, microsecond=0)
        if target_et <= now_et:
            target_et += timedelta(days=1)
        return _to_utc_iso(target_et)
    if norm == "this morning":
        target_et = now_et.replace(hour=9, minute=0, second=0, microsecond=0)
        if target_et <= now_et:
            target_et += timedelta(days=1)
        return _to_utc_iso(target_et)
    if norm == "this afternoon":
        target_et = now_et.replace(hour=14, minute=0, second=0, microsecond=0)
        if target_et <= now_et:
            target_et += timedelta(days=1)
        return _to_utc_iso(target_et)

    # 4. Today / Tomorrow / Tmrw / Weekend (+ optional time)
    if norm in ("weekend", "this weekend"):
        days_to_sat = (5 - now_et.weekday()) % 7
        target_date = now_et.date() + timedelta(days=days_to_sat)
        target_et = datetime(target_date.year, target_date.month, target_date.day, 10, 0, tzinfo=et_tz)
        if target_et <= now_et:
            target_et += timedelta(days=7)
        return _to_utc_iso(target_et)

    m_day = _re.match(r"^(today|tomorrow|tmrw)(?:\s+(.+))?$", norm)
    if m_day:
        day_kw = m_day.group(1)
        time_part = m_day.group(2)
        base_date = now_et.date() if day_kw == "today" else (now_et.date() + timedelta(days=1))
        hour, minute = _parse_clock_fragment(time_part, default_hour=9, default_min=0)
        target_et = datetime(base_date.year, base_date.month, base_date.day, hour, minute, tzinfo=et_tz)
        if day_kw == "today" and not time_part and target_et <= now_et:
            target_et = now_et.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return _to_utc_iso(target_et)

    # 5. Weekday (+ optional 'next' and optional time): "Fri 3pm", "next monday at 9am"
    m_wk = _re.match(r"^(?:(next|this)\s+)?([a-z]+)(?:\s+(.+))?$", norm)
    if m_wk and m_wk.group(2) in _WEEKDAY_MAP:
        prefix = m_wk.group(1) or ""
        target_wd = _WEEKDAY_MAP[m_wk.group(2)]
        hour, minute = _parse_clock_fragment(m_wk.group(3), default_hour=9, default_min=0)
        days_ahead = (target_wd - now_et.weekday()) % 7
        if prefix == "next":
            days_ahead = days_ahead + 7 if days_ahead == 0 else days_ahead
        elif days_ahead == 0:
            candidate_today = datetime(
                now_et.year, now_et.month, now_et.day, hour, minute, tzinfo=et_tz
            )
            if candidate_today <= now_et:
                days_ahead = 7
        target_date = now_et.date() + timedelta(days=days_ahead)
        target_et = datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=et_tz)
        return _to_utc_iso(target_et)

    # 6. Month Day or M/D (+ optional time): "Dec 20 at 3pm", "12/20 5pm"
    m_md = _re.match(r"^([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s+(.+))?$", norm)
    if m_md and m_md.group(1) in _MONTH_MAP:
        mo = _MONTH_MAP[m_md.group(1)]
        d = int(m_md.group(2))
        hour, minute = _parse_clock_fragment(m_md.group(3), default_hour=9, default_min=0)
        year = now_et.year
        target_et = datetime(year, mo, d, hour, minute, tzinfo=et_tz)
        if target_et <= now_et - timedelta(hours=12):
            target_et = datetime(year + 1, mo, d, hour, minute, tzinfo=et_tz)
        return _to_utc_iso(target_et)

    m_slash = _re.match(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?:\s+(.+))?$", norm)
    if m_slash:
        mo = int(m_slash.group(1))
        d = int(m_slash.group(2))
        yr_raw = m_slash.group(3)
        year = int(yr_raw) if yr_raw else now_et.year
        if year < 100:
            year += 2000
        hour, minute = _parse_clock_fragment(m_slash.group(4), default_hour=9, default_min=0)
        target_et = datetime(year, mo, d, hour, minute, tzinfo=et_tz)
        if not yr_raw and target_et <= now_et - timedelta(hours=12):
            target_et = datetime(year + 1, mo, d, hour, minute, tzinfo=et_tz)
        return _to_utc_iso(target_et)

    # 7. Standalone clock time: "at 5pm", "5pm", "17:30", "noon"
    hour, minute = _parse_clock_fragment(norm, default_hour=9, default_min=0)
    target_et = datetime(now_et.year, now_et.month, now_et.day, hour, minute, tzinfo=et_tz)
    if target_et <= now_et:
        target_et += timedelta(days=1)
    return _to_utc_iso(target_et)


def _try_parse_due_at(raw: Optional[str], now_utc: Optional[datetime] = None) -> Optional[str]:
    if not raw or not str(raw).strip():
        return None
    try:
        return parse_natural_due_at(raw, now_utc=now_utc)
    except ValueError:
        return None


def parse_quick_task_command(
    text: str,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Detect zero-LLM reminder/to-do quick-capture prefixes.

    Examples:
      new reminder - "add reminders to metis"
      reminder: check NVDA earnings tomorrow 9am
      todo: review portfolio concentration
      remind me to check SNDK in 2 hours
    """
    raw = str(text or "").strip()
    if not raw:
        return None

    m = _re.match(
        r"^(?:new\s+reminder|reminder|new\s+to-?do|to-?do|new\s+task|task)\s*(?::|-+|—)\s*(.+)$",
        raw,
        flags=_re.IGNORECASE | _re.DOTALL,
    )
    if not m:
        m = _re.match(
            r"^remind\s+me\s*(?:[:\-—]\s*|\s+to\s+)(.+)$",
            raw,
            flags=_re.IGNORECASE | _re.DOTALL,
        )
    if not m:
        return None

    body = m.group(1).strip()
    if not body:
        return None

    title = body
    due_at: Optional[str] = None
    due_raw = ""

    # Quoted title with optional trailing schedule phrase: "task title" tomorrow 9am
    q_match = _re.match(r'^([\"\u201c\'])(.+?)\1(?:\s*[-—,@]?\s*(.+))?$', body)
    if q_match and len(q_match.group(2).strip()) >= 1:
        title = q_match.group(2).strip()
        tail = (q_match.group(3) or "").strip()
        tail = _re.sub(r"^(?:due|by|on)\s+", "", tail, flags=_re.IGNORECASE).strip()
        if tail:
            parsed = _try_parse_due_at(tail, now_utc=now_utc)
            if parsed:
                due_at = parsed
                due_raw = tail
    else:
        # Unquoted body: inspect trailing explicit separators or natural time suffix
        split_patterns = (
            r"^(.+?)\s+(?:due|@)\s+(.+)$",
            r"^(.+?)\s+((?:in\s+\d+\s*(?:m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks))|(?:in\s+(?:an\s+hour|half\s+an\s+hour))|(?:(?:today|tomorrow|tmrw|tonight|this\s+(?:morning|afternoon|evening)|(?:next\s+)?(?:mon|monday|tue|tues|tuesday|wed|wednesday|thu|thur|thurs|thursday|fri|friday|sat|saturday|sun|sunday))(?:\s+(?:at\s+)?(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)?|noon|midnight|morning|afternoon|evening))?)|(?:at\s+(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)|noon|midnight)))$",
        )
        for pat in split_patterns:
            sm = _re.match(pat, body, flags=_re.IGNORECASE)
            if sm:
                cand_title = sm.group(1).strip().strip("\"\u201c\u201d'").strip()
                cand_due = sm.group(2).strip()
                parsed = _try_parse_due_at(cand_due, now_utc=now_utc)
                if cand_title and parsed:
                    title = cand_title
                    due_at = parsed
                    due_raw = cand_due
                    break
        title = title.strip().strip("\"\u201c\u201d'").strip()

    if not title:
        return None
    return {
        "title": title[:200],
        "due_at": due_at,
        "due_raw": due_raw,
        "kind": "reminder" if due_at else "todo",
    }


_VALID_RECURRENCES = {"", "daily", "weekdays", "weekly"}


def _normalize_app_tag(raw: Optional[str]) -> str:
    cleaned = _re.sub(r"[^a-z0-9_-]", "", str(raw or "").strip().lower())
    return cleaned[:24]


def _normalize_priority(raw: Any, default: int = 2) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return max(1, min(3, val))


def _normalize_recurrence(raw: Optional[str]) -> str:
    val = str(raw or "").strip().lower()
    if val in ("none", "once", "off"):
        val = ""
    if val not in _VALID_RECURRENCES:
        raise ValueError("Recurrence must be '', 'daily', 'weekdays', or 'weekly'.")
    return val


def _compute_next_recurrence_due(
    due_at: Optional[str],
    recurrence: str,
    now_utc: datetime,
) -> str:
    et_tz = _et_zone()
    now_et = _ensure_utc(now_utc).astimezone(et_tz)
    base_dt = _parse_iso_dt(due_at) if due_at else None
    if base_dt is not None:
        base_et = base_dt.astimezone(et_tz)
        hour, minute = base_et.hour, base_et.minute
        anchor_date = max(base_et.date(), now_et.date())
    else:
        hour, minute = 9, 0
        anchor_date = now_et.date()

    if recurrence == "weekly":
        next_date = anchor_date + timedelta(days=7)
    elif recurrence == "weekdays":
        next_date = anchor_date + timedelta(days=1)
        while next_date.weekday() >= 5:
            next_date += timedelta(days=1)
    else:  # daily
        next_date = anchor_date + timedelta(days=1)

    target_et = datetime(next_date.year, next_date.month, next_date.day, hour, minute, tzinfo=et_tz)
    if target_et <= now_et:
        target_et += timedelta(days=1)
    return _to_utc_iso(target_et)


def _enforce_top3_pin_limit(conn: sqlite3.Connection, *, keep_id: Optional[int] = None) -> None:
    """Ensure at most 3 open tasks are pinned to Today's Top 3 by unpinning the oldest extra pin."""
    rows = conn.execute(
        "SELECT id FROM metis_tasks WHERE status = 'open' AND pinned_today = 1 ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    kept: List[int] = []
    if keep_id is not None:
        kept.append(int(keep_id))
    for r in rows:
        rid = int(r["id"])
        if rid not in kept:
            kept.append(rid)
    if len(kept) > 3:
        drop_ids = kept[3:]
        placeholders = ",".join("?" for _ in drop_ids)
        conn.execute(f"UPDATE metis_tasks SET pinned_today = 0 WHERE id IN ({placeholders})", drop_ids)


def _resolve_snooze_due_iso(preset_or_due: str = "1h", *, now_utc: Optional[datetime] = None) -> str:
    now = _ensure_utc(now_utc)
    p = (preset_or_due or "1h").strip().lower()
    if p in ("15m", "15min", "15"):
        return _to_utc_iso(now + timedelta(minutes=15))
    if p in ("1h", "1hr", "60m"):
        return _to_utc_iso(now + timedelta(hours=1))
    if p in ("3h", "3hr"):
        return _to_utc_iso(now + timedelta(hours=3))
    if p in ("tomorrow", "1d", "tmrw"):
        res = parse_natural_due_at("tomorrow 9am", now_utc=now)
        if res:
            return res
    new_due = parse_natural_due_at(preset_or_due, now_utc=now)
    if not new_due:
        raise ValueError("Snooze target time cannot be empty.")
    return new_due


def _row_to_task(r: sqlite3.Row, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
    now = _ensure_utc(now_utc)
    keys = r.keys()
    due_at = str(r["due_at"]) if r["due_at"] else None
    status = str(r["status"] or "open")
    due_dt = _parse_iso_dt(due_at) if due_at else None
    is_overdue = bool(status == "open" and due_dt is not None and due_dt <= now)
    return {
        "id": int(r["id"]),
        "title": str(r["title"]),
        "notes": str(r["notes"] or ""),
        "status": status,
        "kind": "reminder" if due_at else "todo",
        "due_at": due_at,
        "is_overdue": is_overdue,
        "priority": int(r["priority"]) if "priority" in keys and r["priority"] is not None else 2,
        "app_tag": str(r["app_tag"] or "") if "app_tag" in keys else "",
        "recurrence": str(r["recurrence"] or "") if "recurrence" in keys else "",
        "pinned_today": bool(r["pinned_today"]) if "pinned_today" in keys else False,
        "notified_at": str(r["notified_at"]) if r["notified_at"] else None,
        "completed_at": str(r["completed_at"]) if r["completed_at"] else None,
        "source": str(r["source"] or "user"),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_tasks(
    conn: sqlite3.Connection,
    *,
    status: Optional[str] = "open",
    app_tag: Optional[str] = None,
    pinned_only: bool = False,
    limit: int = 80,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    st = (status or "all").strip().lower()
    sql = "SELECT * FROM metis_tasks WHERE 1=1"
    params: List[Any] = []
    if st in ("open", "done"):
        sql += " AND status = ?"
        params.append(st)
    if app_tag and app_tag.strip():
        sql += " AND LOWER(app_tag) = LOWER(?)"
        params.append(_normalize_app_tag(app_tag))
    if pinned_only:
        sql += " AND pinned_today = 1"
    sql += (
        " ORDER BY CASE WHEN status = 'open' THEN 0 ELSE 1 END ASC, "
        "pinned_today DESC, "
        "priority ASC, "
        "CASE WHEN due_at IS NULL THEN 1 ELSE 0 END ASC, "
        "due_at ASC, id DESC LIMIT ?"
    )
    params.append(max(1, min(200, int(limit))))
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_task(r, now_utc=now_utc) for r in rows]


def get_task(
    conn: sqlite3.Connection,
    task_id: int,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM metis_tasks WHERE id = ?", (int(task_id),)).fetchone()
    return _row_to_task(row, now_utc=now_utc) if row else None


def create_task(
    conn: sqlite3.Connection,
    *,
    title: str,
    notes: str = "",
    due_at: Optional[str] = None,
    source: str = "user",
    priority: int = 2,
    app_tag: str = "",
    recurrence: str = "",
    pinned_today: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    clean_title = (title or "").strip()[:200]
    if not clean_title:
        raise ValueError("Task title is required.")
    clean_notes = (notes or "").strip()[:2000]
    normalized_due = parse_natural_due_at(due_at, now_utc=now_utc) if due_at else None
    prio = _normalize_priority(priority, default=2)
    tag = _normalize_app_tag(app_tag)
    rec = _normalize_recurrence(recurrence)
    pin_int = 1 if pinned_today else 0
    now_iso = _to_utc_iso(_ensure_utc(now_utc))
    cur = conn.execute(
        """
        INSERT INTO metis_tasks (title, notes, status, due_at, priority, app_tag, recurrence, pinned_today, notified_at, completed_at, source, created_at, updated_at)
        VALUES (?, ?, 'open', ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)
        """,
        (clean_title, clean_notes, normalized_due, prio, tag, rec, pin_int, (source or "user").strip()[:32], now_iso, now_iso),
    )
    new_id = int(cur.lastrowid)
    if pin_int:
        _enforce_top3_pin_limit(conn, keep_id=new_id)
    conn.commit()
    return get_task(conn, new_id, now_utc=now_utc)  # type: ignore[return-value]


_UNSET = object()


def update_task(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    title: Optional[str] = None,
    notes: Optional[str] = None,
    status: Optional[str] = None,
    due_at: Any = _UNSET,
    priority: Optional[int] = None,
    app_tag: Optional[str] = None,
    recurrence: Optional[str] = None,
    pinned_today: Optional[bool] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    existing = get_task(conn, task_id, now_utc=now_utc)
    if existing is None:
        raise ValueError(f"Task #{task_id} not found.")

    next_title = existing["title"] if title is None else (title.strip()[:200] or existing["title"])
    next_notes = existing["notes"] if notes is None else notes.strip()[:2000]

    next_status = existing["status"]
    if status is not None:
        st = status.strip().lower()
        if st not in TASK_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Use 'open' or 'done'.")
        next_status = st

    next_due = existing["due_at"]
    due_changed = False
    if due_at is not _UNSET:
        normalized_due = parse_natural_due_at(due_at, now_utc=now_utc) if due_at else None
        due_changed = normalized_due != existing["due_at"]
        next_due = normalized_due

    next_prio = existing["priority"] if priority is None else _normalize_priority(priority, default=existing["priority"])
    next_tag = existing["app_tag"] if app_tag is None else _normalize_app_tag(app_tag)
    next_rec = existing["recurrence"] if recurrence is None else _normalize_recurrence(recurrence)
    next_pin = 1 if (existing["pinned_today"] if pinned_today is None else bool(pinned_today)) else 0

    now = _ensure_utc(now_utc)
    now_iso = _to_utc_iso(now)
    next_completed_at = existing["completed_at"]
    next_notified_at = existing["notified_at"]

    completing_now = next_status == "done" and existing["status"] != "done"
    if completing_now:
        next_completed_at = now_iso
        next_pin = 0
    elif next_status == "open" and existing["status"] == "done":
        next_completed_at = None
        next_notified_at = None

    if due_changed:
        next_notified_at = None

    conn.execute(
        """
        UPDATE metis_tasks
        SET title = ?, notes = ?, status = ?, due_at = ?, priority = ?, app_tag = ?, recurrence = ?, pinned_today = ?, notified_at = ?, completed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            next_title,
            next_notes,
            next_status,
            next_due,
            next_prio,
            next_tag,
            next_rec,
            next_pin,
            next_notified_at,
            next_completed_at,
            now_iso,
            int(task_id),
        ),
    )
    if next_pin and next_status == "open":
        _enforce_top3_pin_limit(conn, keep_id=int(task_id))
    conn.commit()

    updated = get_task(conn, int(task_id), now_utc=now)  # type: ignore[return-value]
    if completing_now and next_rec:
        next_due_iso = _compute_next_recurrence_due(next_due, next_rec, now)
        next_occ = create_task(
            conn,
            title=next_title,
            notes=next_notes,
            due_at=next_due_iso,
            source="recurrence",
            priority=next_prio,
            app_tag=next_tag,
            recurrence=next_rec,
            pinned_today=False,
            now_utc=now,
        )
        updated["next_task"] = next_occ
    return updated


def snooze_task(
    conn: sqlite3.Connection,
    task_id: int,
    preset_or_due: str = "1h",
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    existing = get_task(conn, task_id, now_utc=now_utc)
    if existing is None:
        raise ValueError(f"Task #{task_id} not found.")
    now = _ensure_utc(now_utc)
    new_due = _resolve_snooze_due_iso(preset_or_due, now_utc=now)
    now_iso = _to_utc_iso(now)
    conn.execute(
        """
        UPDATE metis_tasks
        SET status = 'open', due_at = ?, notified_at = NULL, completed_at = NULL, updated_at = ?
        WHERE id = ?
        """,
        (new_due, now_iso, int(task_id)),
    )
    conn.commit()
    return get_task(conn, int(task_id), now_utc=now)  # type: ignore[return-value]


def delete_task(conn: sqlite3.Connection, task_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_tasks WHERE id = ?", (int(task_id),))
    conn.commit()
    return cur.rowcount > 0


def snooze_nudge(
    conn: sqlite3.Connection,
    nudge_id: int,
    preset_or_due: str = "1h",
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Dismiss a nudge and convert or reschedule it as a timed reminder."""
    row = conn.execute("SELECT * FROM metis_nudges WHERE id = ?", (int(nudge_id),)).fetchone()
    if row is None:
        raise KeyError(f"Nudge #{nudge_id} not found.")
    nudge = _row_to_nudge(row)
    dismiss_nudges(conn, nudge_ids=[int(nudge_id)])

    ah = str(nudge.get("action_hash") or "").strip()
    if ah.startswith("task:"):
        try:
            tid = int(ah.split(":", 1)[1])
            task = snooze_task(conn, tid, preset_or_due, now_utc=now_utc)
            return {"nudge_id": int(nudge_id), "task": task}
        except (ValueError, IndexError):
            pass

    due_iso = _resolve_snooze_due_iso(preset_or_due, now_utc=now_utc)
    cat = str(nudge.get("category") or "").lower()
    inferred_tag = ""
    if cat in ("prebuy", "holding", "morning_brief", "day_wrap"):
        inferred_tag = "alpha"
    elif cat == "sports":
        inferred_tag = "bullpen"
    elif cat == "chef":
        inferred_tag = "chef"
    task = create_task(
        conn,
        title=nudge["title"],
        notes=str(nudge.get("body") or "")[:300],
        due_at=due_iso,
        source="nudge_snooze",
        app_tag=inferred_tag,
        now_utc=now_utc,
    )
    return {"nudge_id": int(nudge_id), "task": task}


# ── Saved Phrases CRUD ────────────────────────────────────────────────────────


def _row_to_phrase(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "label": str(r["label"]),
        "prompt": str(r["prompt"]),
        "app_scope": str(r["app_scope"] or "all"),
        "sort_order": int(r["sort_order"] or 0),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_phrases(
    conn: sqlite3.Connection,
    *,
    app_scope: Optional[str] = None,
) -> List[Dict[str, Any]]:
    sc = (app_scope or "").strip().lower()
    if sc and sc != "all":
        rows = conn.execute(
            """
            SELECT * FROM metis_phrases
            WHERE LOWER(app_scope) IN ('all', ?)
            ORDER BY CASE WHEN LOWER(app_scope) = ? THEN 0 ELSE 1 END ASC, sort_order ASC, id ASC
            """,
            (sc, sc),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metis_phrases ORDER BY CASE WHEN app_scope = 'all' THEN 0 ELSE 1 END ASC, sort_order ASC, id ASC"
        ).fetchall()
    return [_row_to_phrase(r) for r in rows]


def create_phrase(
    conn: sqlite3.Connection,
    *,
    label: str,
    prompt: str,
    app_scope: str = "all",
    sort_order: int = 100,
) -> Dict[str, Any]:
    clean_lbl = (label or "").strip()[:60]
    clean_prm = (prompt or "")[:500]
    if not clean_lbl or not clean_prm.strip():
        raise ValueError("Phrase label and prompt are required.")
    sc = _normalize_app_tag(app_scope) or "all"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_phrases (label, prompt, app_scope, sort_order, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (clean_lbl, clean_prm, sc, int(sort_order), now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_phrases WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_phrase(row)


def update_phrase(
    conn: sqlite3.Connection,
    phrase_id: int,
    *,
    label: Optional[str] = None,
    prompt: Optional[str] = None,
    app_scope: Optional[str] = None,
    sort_order: Optional[int] = None,
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM metis_phrases WHERE id = ?", (int(phrase_id),)).fetchone()
    if row is None:
        raise KeyError("Phrase not found.")
    next_lbl = row["label"] if label is None else (label.strip()[:60] or row["label"])
    next_prm = row["prompt"] if prompt is None else (prompt[:500] if prompt.strip() else row["prompt"])
    next_sc = row["app_scope"] if app_scope is None else (_normalize_app_tag(app_scope) or "all")
    next_ord = int(row["sort_order"]) if sort_order is None else int(sort_order)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE metis_phrases
        SET label = ?, prompt = ?, app_scope = ?, sort_order = ?, updated_at = ?
        WHERE id = ?
        """,
        (next_lbl, next_prm, next_sc, next_ord, now, int(phrase_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM metis_phrases WHERE id = ?", (int(phrase_id),)).fetchone()
    return _row_to_phrase(updated)


def delete_phrase(conn: sqlite3.Connection, phrase_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_phrases WHERE id = ?", (int(phrase_id),))
    conn.commit()
    return cur.rowcount > 0


def list_due_unnotified_tasks(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    now = _ensure_utc(now_utc)
    rows = conn.execute(
        """
        SELECT * FROM metis_tasks
        WHERE status = 'open' AND due_at IS NOT NULL AND notified_at IS NULL
        ORDER BY due_at ASC, id ASC
        LIMIT ?
        """,
        (max(1, min(50, int(limit) * 3)),),
    ).fetchall()
    due: List[Dict[str, Any]] = []
    for r in rows:
        task = _row_to_task(r, now_utc=now)
        due_dt = _parse_iso_dt(task["due_at"])
        if due_dt is not None and due_dt <= now:
            due.append(task)
            if len(due) >= limit:
                break
    return due


def mark_task_notified(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    now_utc: Optional[datetime] = None,
) -> None:
    now_iso = _to_utc_iso(_ensure_utc(now_utc))
    conn.execute(
        "UPDATE metis_tasks SET notified_at = ?, updated_at = ? WHERE id = ?",
        (now_iso, now_iso, int(task_id)),
    )
    conn.commit()


def format_due_label_et(due_at: Optional[str]) -> str:
    dt = _parse_iso_dt(due_at)
    if dt is None:
        return ""
    et = dt.astimezone(_et_zone())
    hour12 = et.strftime("%I").lstrip("0") or "12"
    ampm = et.strftime("%p").lower()
    return f"{et.strftime('%b %d')} {hour12}:{et.strftime('%M')}{ampm} ET"


def get_task_rollup_summary(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = _ensure_utc(now_utc)
    et_today = now.astimezone(_et_zone()).date()
    open_tasks = list_tasks(conn, status="open", limit=100, now_utc=now)
    overdue: List[Dict[str, Any]] = []
    due_today: List[Dict[str, Any]] = []
    upcoming_reminders: List[Dict[str, Any]] = []
    todos: List[Dict[str, Any]] = []
    pinned_today_items: List[Dict[str, Any]] = [t for t in open_tasks if t.get("pinned_today")]
    for t in open_tasks:
        if t["due_at"]:
            due_dt = _parse_iso_dt(t["due_at"])
            if due_dt is not None:
                due_et = due_dt.astimezone(_et_zone())
                if due_dt <= now:
                    overdue.append(t)
                elif due_et.date() == et_today:
                    due_today.append(t)
                else:
                    upcoming_reminders.append(t)
        else:
            todos.append(t)

    top_three: List[Dict[str, Any]] = []
    seen_ids: set[int] = set()
    for bucket in (
        pinned_today_items,
        overdue,
        due_today,
        [t for t in open_tasks if int(t.get("priority") or 2) == 1],
        open_tasks,
    ):
        for item in bucket:
            if item["id"] in seen_ids:
                continue
            seen_ids.add(item["id"])
            top_three.append(item)
            if len(top_three) >= 3:
                break
        if len(top_three) >= 3:
            break

    return {
        "open_count": len(open_tasks),
        "overdue_count": len(overdue),
        "due_today_count": len(due_today),
        "upcoming_count": len(upcoming_reminders),
        "todo_count": len(todos),
        "pinned_today_count": len(pinned_today_items),
        "pinned_today_items": pinned_today_items[:3],
        "top_three_items": top_three,
        "overdue_items": overdue[:8],
        "due_today_items": due_today[:8],
        "upcoming_items": upcoming_reminders[:5],
        "todos": todos[:8],
    }


def _find_target_task(
    conn: sqlite3.Connection,
    *,
    task_id: Optional[int] = None,
    match_query: Optional[str] = None,
    title: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if task_id is not None:
        hit = get_task(conn, int(task_id))
        if hit is not None:
            return hit
    for q_raw in (match_query, title):
        q = (q_raw or "").strip()
        if not q:
            continue
        row = conn.execute(
            "SELECT * FROM metis_tasks WHERE LOWER(title) = LOWER(?) ORDER BY CASE WHEN status='open' THEN 0 ELSE 1 END, id DESC LIMIT 1",
            (q,),
        ).fetchone()
        if row:
            return _row_to_task(row)
    mq = (match_query or title or "").strip()
    if mq:
        like = f"%{mq}%"
        row = conn.execute(
            "SELECT * FROM metis_tasks WHERE LOWER(title) LIKE LOWER(?) OR LOWER(notes) LIKE LOWER(?) ORDER BY CASE WHEN status='open' THEN 0 ELSE 1 END, id DESC LIMIT 1",
            (like, like),
        ).fetchone()
        if row:
            return _row_to_task(row)
    return None


def resolve_and_manage_task(
    conn: sqlite3.Connection,
    *,
    action: str = "list",
    task_id: Optional[int] = None,
    match_query: Optional[str] = None,
    title: Optional[str] = None,
    notes: Optional[str] = None,
    due_at: Optional[str] = None,
    snooze: Optional[str] = None,
    status_filter: Optional[str] = "open",
    priority: Optional[int] = None,
    app_tag: Optional[str] = None,
    recurrence: Optional[str] = None,
    pinned_today: Optional[bool] = None,
    source: str = "metis",
) -> Dict[str, Any]:
    """Create, list, update, complete, reopen, snooze, or delete Metis tasks/reminders."""
    act = (action or "list").strip().lower()
    if act in ("list", "read", "status"):
        tasks = list_tasks(conn, status=status_filter or "open", app_tag=app_tag, limit=40)
        return {"status": "ok", "count": len(tasks), "tasks": tasks}

    if act in ("create", "add", "remind"):
        task = create_task(
            conn,
            title=title or (match_query or ""),
            notes=notes or "",
            due_at=due_at,
            priority=2 if priority is None else int(priority),
            app_tag=app_tag or "",
            recurrence=recurrence or "",
            pinned_today=bool(pinned_today) if pinned_today is not None else False,
            source=source,
        )
        return {"status": "created", "task": task}

    target = _find_target_task(conn, task_id=task_id, match_query=match_query, title=title)
    if target is None:
        raise ValueError("No matching reminder or to-do found.")

    if act in ("complete", "done", "finish", "check"):
        updated = update_task(conn, target["id"], status="done")
        return {"status": "completed", "task": updated}

    if act in ("reopen", "open", "uncheck"):
        updated = update_task(conn, target["id"], status="open")
        return {"status": "reopened", "task": updated}

    if act == "snooze":
        updated = snooze_task(conn, target["id"], snooze or due_at or "1h")
        return {"status": "snoozed", "task": updated}

    if act in ("pin", "unpin"):
        updated = update_task(conn, target["id"], pinned_today=(act == "pin"))
        return {"status": act, "task": updated}

    if act == "update":
        updated = update_task(
            conn,
            target["id"],
            title=title,
            notes=notes,
            due_at=due_at if due_at is not None else _UNSET,
            priority=priority,
            app_tag=app_tag,
            recurrence=recurrence,
            pinned_today=pinned_today,
        )
        return {"status": "updated", "task": updated}

    if act == "delete":
        delete_task(conn, target["id"])
        return {"status": "deleted", "deleted_id": target["id"], "title": target["title"]}

    raise ValueError(f"Unsupported task action '{action}'.")


def complete_task_by_ref(conn: sqlite3.Connection, ref: str) -> Optional[Dict[str, Any]]:
    """Find an open task by numeric ID (or `#id`) or title substring and mark it done."""
    raw = (ref or "").strip()
    if not raw:
        return None
    m_id = re.match(r"^#?(\d+)$", raw)
    target: Optional[Dict[str, Any]] = None
    if m_id:
        target = get_task(conn, int(m_id.group(1)))
    if target is None:
        row = conn.execute(
            "SELECT * FROM metis_tasks WHERE status = 'open' AND (LOWER(title) = LOWER(?) OR LOWER(title) LIKE LOWER(?)) ORDER BY id DESC LIMIT 1",
            (raw, f"%{raw}%"),
        ).fetchone()
        if row:
            target = _row_to_task(row)
    if target is None:
        target = _find_target_task(conn, match_query=raw)
    if target is None:
        return None
    return update_task(conn, target["id"], status="done")


def bulk_triage_tasks(conn: sqlite3.Connection, action: str) -> Dict[str, Any]:
    """Perform one-click bulk triage actions (`clear_done` or `defer_overdue`)."""
    act = (action or "").strip().lower()
    affected = 0
    if act == "clear_done":
        cur = conn.execute("DELETE FROM metis_tasks WHERE status = 'done'")
        affected = int(cur.rowcount or 0)
        conn.commit()
    elif act == "defer_overdue":
        overdue_open = [t for t in list_tasks(conn, status="open", limit=200) if t.get("is_overdue")]
        for t in overdue_open:
            snooze_task(conn, int(t["id"]), "tomorrow")
            affected += 1
    else:
        raise ValueError(f"Unsupported bulk task action '{action}'.")
    return {
        "action": act,
        "affected": affected,
        "tasks": list_tasks(conn, status="all", limit=100),
    }

