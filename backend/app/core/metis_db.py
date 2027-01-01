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
    "quiet_hours_start": 3,   # 3 AM ET
    "quiet_hours_end": 7,     # 7 AM ET
    "quiet_hours_flash_mode": "silent",  # "silent" | "audible" | "block"
    "sleep_until": "",        # ISO UTC timestamp for manual sleep override
    "sleep_prev_mood": "",    # Mood restored on wake
    "proactive_morning_brief": True,
    "morning_brief_hour": 9,  # 9 AM ET
    "proactive_nooner": True,
    "nooner_hour": 12,  # 12 PM ET
    "nooner_telegram_voice": True,
    "proactive_nightcap": True,
    "nightcap_hour": 21,  # 9:30 PM ET
    "proactive_weekend_shows": True,
    "proactive_close_wrap": True,
    "closeout_telegram_enabled": False,
    "dreaming_enabled": True,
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

        CREATE TABLE IF NOT EXISTS metis_nudge_feedback (
            nudge_id INTEGER PRIMARY KEY,
            category TEXT NOT NULL,
            rating INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metis_spark_prefs (
            flavor TEXT PRIMARY KEY,
            weight REAL NOT NULL DEFAULT 1.0,
            upvotes INTEGER NOT NULL DEFAULT 0,
            downvotes INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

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

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    has_core_settings = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_settings' LIMIT 1"
        ).fetchone()
        is not None
    )

    def _get_seed_flag(key: str) -> bool:
        if conn.execute("SELECT 1 FROM metis_meta WHERE key = ? LIMIT 1", (key,)).fetchone() is not None:
            return True
        if has_core_settings:
            return conn.execute("SELECT 1 FROM core_settings WHERE key = ? LIMIT 1", (key,)).fetchone() is not None
        return False

    def _set_seed_flag(key: str) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO metis_meta (key, value) VALUES (?, 'true')", (key,)
        )
        if has_core_settings:
            conn.execute(
                "INSERT OR IGNORE INTO core_settings (key, value) VALUES (?, 'true')", (key,)
            )

    if not _get_seed_flag("metis_phrases_seeded"):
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
        _set_seed_flag("metis_phrases_seeded")

    if not _get_seed_flag("metis_seeded"):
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
        _set_seed_flag("metis_seeded")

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
    if "valid_from" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN valid_from TEXT")
        conn.execute("UPDATE metis_memories SET valid_from = created_at WHERE valid_from IS NULL OR valid_from = ''")
    if "valid_to" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN valid_to TEXT")
    if "superseded_by_id" not in mem_cols:
        conn.execute("ALTER TABLE metis_memories ADD COLUMN superseded_by_id INTEGER")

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

        CREATE TABLE IF NOT EXISTS metis_episodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_date TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            narrative TEXT NOT NULL,
            highlights_json TEXT NOT NULL DEFAULT '[]',
            carry_forward_json TEXT NOT NULL DEFAULT '[]',
            pick_summary_json TEXT NOT NULL DEFAULT '{}',
            stats_json TEXT NOT NULL DEFAULT '{}',
            source_model TEXT NOT NULL DEFAULT '',
            delivered_telegram INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_episodes_date
            ON metis_episodes(episode_date DESC);

        CREATE TABLE IF NOT EXISTS metis_handoffs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            prompt TEXT NOT NULL,
            engine TEXT NOT NULL DEFAULT 'local',
            status TEXT NOT NULL DEFAULT 'queued',
            memo_markdown TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            sources_json TEXT NOT NULL DEFAULT '[]',
            suggested_actions_json TEXT NOT NULL DEFAULT '[]',
            model_used TEXT NOT NULL DEFAULT '',
            error_text TEXT NOT NULL DEFAULT '',
            source_channel TEXT NOT NULL DEFAULT 'studio',
            created_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_metis_handoffs_created
            ON metis_handoffs(created_at DESC);

        CREATE TABLE IF NOT EXISTS metis_dreams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dream_date TEXT NOT NULL,
            title TEXT NOT NULL,
            temperature REAL NOT NULL DEFAULT 1.05,
            connections_json TEXT NOT NULL DEFAULT '[]',
            sampled_inputs_json TEXT NOT NULL DEFAULT '[]',
            model_used TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_dreams_date
            ON metis_dreams(dream_date DESC, id DESC);

        CREATE TABLE IF NOT EXISTS metis_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            rationale TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'manual',
            symbol TEXT NOT NULL DEFAULT '',
            entry_price REAL,
            target_price REAL,
            review_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            outcome_note TEXT NOT NULL DEFAULT '',
            action_hash TEXT NOT NULL DEFAULT '',
            dedup_key TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            reviewed_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_metis_decisions_status_review
            ON metis_decisions(status, review_at ASC);

        CREATE INDEX IF NOT EXISTS idx_metis_decisions_dedup
            ON metis_decisions(dedup_key);

        CREATE TABLE IF NOT EXISTS metis_activity_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            symbol TEXT NOT NULL DEFAULT '',
            action_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_metis_activity_created
            ON metis_activity_events(created_at DESC);

        CREATE TABLE IF NOT EXISTS metis_memory_vectors (
            memory_id INTEGER PRIMARY KEY,
            model TEXT NOT NULL,
            dim INTEGER NOT NULL,
            vector_blob BLOB NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metis_memory_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            src_id INTEGER NOT NULL,
            dst_id INTEGER NOT NULL,
            score REAL NOT NULL,
            relation TEXT NOT NULL DEFAULT 'semantic',
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(src_id, dst_id)
        );

        CREATE TABLE IF NOT EXISTS metis_zettel_interviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deck TEXT NOT NULL,
            topic TEXT NOT NULL,
            seed_context_json TEXT NOT NULL DEFAULT '{}',
            turns_json TEXT NOT NULL DEFAULT '[]',
            round_num INTEGER NOT NULL DEFAULT 1,
            max_rounds INTEGER NOT NULL DEFAULT 3,
            status TEXT NOT NULL DEFAULT 'active',
            drafts_json TEXT NOT NULL DEFAULT '[]',
            saved_ids_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metis_hygiene_proposals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            source_ids_json TEXT NOT NULL DEFAULT '[]',
            proposed_title TEXT NOT NULL DEFAULT '',
            proposed_content TEXT NOT NULL DEFAULT '',
            proposed_category TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            resolved_at TEXT
        );

        CREATE TABLE IF NOT EXISTS metis_pocket_briefs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brief_date TEXT NOT NULL,
            target_key TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL,
            symbol TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            brief_markdown TEXT NOT NULL,
            model_used TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metis_nightmares (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_date TEXT NOT NULL,
            title TEXT NOT NULL,
            shock_scenario TEXT NOT NULL,
            vulnerabilities_json TEXT NOT NULL DEFAULT '[]',
            broken_rules_json TEXT NOT NULL DEFAULT '[]',
            mitigations_json TEXT NOT NULL DEFAULT '[]',
            debate_topic TEXT NOT NULL DEFAULT '',
            model_used TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metis_playbooks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            steps_markdown TEXT NOT NULL,
            engine TEXT NOT NULL DEFAULT 'local',
            run_count INTEGER NOT NULL DEFAULT 0,
            last_run_at TEXT,
            upvotes INTEGER NOT NULL DEFAULT 0,
            downvotes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )

    # Additive migration for metis_memory_links.rationale
    link_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memory_links)").fetchall()}
    if link_cols and "rationale" not in link_cols:
        conn.execute("ALTER TABLE metis_memory_links ADD COLUMN rationale TEXT NOT NULL DEFAULT ''")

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

    if has_core_settings:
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
        "closeout_telegram_enabled",
        "dreaming_enabled",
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
        "sleep_until",
        "sleep_prev_mood",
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
        "sleep_until": str(c.get("sleep_until") or ""),
        "sleep_prev_mood": str(c.get("sleep_prev_mood") or ""),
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


def is_manual_sleep_active(cfg: Dict[str, Any], now_utc: Optional[datetime] = None) -> bool:
    """Return True if a manual sleep override timestamp is set and still in the future."""
    raw = str((cfg or {}).get("sleep_until") or "").strip()
    if not raw:
        return False
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = now_utc or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        return now.astimezone(timezone.utc) < dt.astimezone(timezone.utc)
    except Exception:
        return False


def set_metis_manual_sleep(
    conn: sqlite3.Connection,
    *,
    sleeping: bool,
    until_hour_et: int = 7,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Activate or cancel manual Sleep mode (mutes ambient drops & switches to Silent until morning)."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    cfg = get_metis_config(conn)

    if sleeping:
        try:
            tz_et = ZoneInfo("America/New_York")
        except Exception:
            tz_et = timezone(timedelta(hours=-5))  # type: ignore[assignment]
        et_now = now.astimezone(tz_et)
        hr = max(0, min(23, int(until_hour_et)))
        target_et = et_now.replace(hour=hr, minute=0, second=0, microsecond=0)
        if target_et <= et_now:
            target_et = target_et + timedelta(days=1)
        sleep_until_iso = target_et.astimezone(timezone.utc).isoformat()
        cur_mood = str(cfg.get("ambient_mood") or "calm").strip().lower()
        prev_mood = str(cfg.get("sleep_prev_mood") or "").strip().lower()
        if cur_mood and cur_mood != "silent":
            prev_mood = cur_mood
        updates = {
            "sleep_until": sleep_until_iso,
            "sleep_prev_mood": prev_mood,
            "ambient_mood": "silent",
        }
        new_cfg = save_metis_config(conn, updates)
        push_ui_command(
            {
                "type": "mood_changed",
                "mood": "silent",
                "soundscape": "off",
                "sleeping": True,
                "sleep_until": sleep_until_iso,
            }
        )
        return {
            "sleeping": True,
            "sleep_until": sleep_until_iso,
            "ambient_mood": "silent",
            "in_quiet_hours": is_in_quiet_hours(new_cfg, now_utc=now),
            "config": mask_metis_config(new_cfg),
        }

    # Wake up: restore prior mood if currently silent
    cur_mood = str(cfg.get("ambient_mood") or "calm").strip().lower()
    saved_prev = str(cfg.get("sleep_prev_mood") or "").strip().lower()
    valid_non_silent = {"lively", "calm", "war_room", "socratic", "radio_dj"}
    restored = saved_prev if (cur_mood == "silent" and saved_prev in valid_non_silent) else (
        cur_mood if cur_mood in valid_non_silent else "calm"
    )
    new_cfg = save_metis_config(
        conn,
        {
            "sleep_until": "",
            "sleep_prev_mood": "",
            "ambient_mood": restored,
        },
    )
    push_ui_command(
        {
            "type": "mood_changed",
            "mood": restored,
            "sleeping": False,
            "sleep_until": "",
        }
    )
    return {
        "sleeping": False,
        "sleep_until": "",
        "ambient_mood": restored,
        "in_quiet_hours": is_in_quiet_hours(new_cfg, now_utc=now),
        "config": mask_metis_config(new_cfg),
    }


def is_in_quiet_hours(cfg: Dict[str, Any], now_utc: Optional[datetime] = None) -> bool:
    """Return True if manual sleep is active or Quiet Hours are enabled and current ET hour falls inside [start, end)."""
    c = normalize_metis_config(cfg)
    if is_manual_sleep_active(c, now_utc=now_utc):
        return True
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
        "valid_from": str(r["valid_from"]) if ("valid_from" in keys and r["valid_from"]) else str(r["created_at"]),
        "valid_to": str(r["valid_to"]) if ("valid_to" in keys and r["valid_to"]) else None,
        "superseded_by_id": int(r["superseded_by_id"]) if ("superseded_by_id" in keys and r["superseded_by_id"] is not None) else None,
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


def _sync_memory_embedding_safe(conn: sqlite3.Connection, memory_id: int) -> None:
    try:
        from .metis_semantic import index_memory_embedding

        index_memory_embedding(conn, int(memory_id))
    except Exception:
        pass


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
    if clean_status not in ("active", "pending", "dismissed", "superseded"):
        clean_status = "active"
    imp = max(1, min(5, int(importance)))
    tags_str = _normalize_entity_tags(entity_tags)
    clean_review = (str(review_at).strip()[:32] if review_at else None) or None
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_memories (
            category, title, content, importance, pinned, source,
            status, entity_tags, review_at, contradicts_id, valid_from, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            now,
        ),
    )
    mid = int(cur.lastrowid)
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (mid,)).fetchone()
    _sync_memory_fts(conn, row, mid)
    conn.commit()
    if clean_status == "active":
        _sync_memory_embedding_safe(conn, mid)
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
    if next_status not in ("active", "pending", "dismissed", "superseded"):
        next_status = str(existing["status"] or "active")
    next_tags = _normalize_entity_tags(entity_tags) if entity_tags is not None else str(existing["entity_tags"] or "")
    next_review = (str(review_at).strip()[:32] or None) if review_at is not None else existing["review_at"]
    next_reviewed = (str(reviewed_at).strip()[:40] or None) if reviewed_at is not None else existing["reviewed_at"]
    now = datetime.now(timezone.utc).isoformat()

    # Bi-temporal snapshot: archive prior active version whenever title or content changes
    existing_keys = set(existing.keys())
    existing_status = str(existing["status"] or "active") if "status" in existing_keys else "active"
    content_changed = (next_title != existing["title"]) or (next_content != existing["content"])
    next_valid_from = (str(existing["valid_from"] or existing["created_at"]) if "valid_from" in existing_keys else str(existing["created_at"]))
    next_valid_to = (str(existing["valid_to"]) if ("valid_to" in existing_keys and existing["valid_to"]) else None)

    if existing_status == "active" and content_changed and next_status == "active":
        try:
            conn.execute(
                """
                INSERT INTO metis_memories (
                    category, title, content, importance, pinned, source,
                    status, entity_tags, review_at, reviewed_at, contradicts_id,
                    valid_from, valid_to, superseded_by_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 0, ?, 'superseded', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    existing["category"],
                    existing["title"],
                    existing["content"],
                    int(existing["importance"] or 3),
                    str(existing["source"] or "user"),
                    str(existing["entity_tags"] or "") if "entity_tags" in existing_keys else "",
                    existing["review_at"] if "review_at" in existing_keys else None,
                    existing["reviewed_at"] if "reviewed_at" in existing_keys else None,
                    existing["contradicts_id"] if "contradicts_id" in existing_keys else None,
                    next_valid_from,
                    now,
                    memory_id,
                    str(existing["created_at"]),
                    now,
                ),
            )
            next_valid_from = now
        except Exception:
            pass
    elif next_status == "superseded" and not next_valid_to:
        next_valid_to = now

    conn.execute(
        """
        UPDATE metis_memories
        SET category = ?, title = ?, content = ?, importance = ?, pinned = ?,
            status = ?, entity_tags = ?, review_at = ?, reviewed_at = ?,
            valid_from = ?, valid_to = ?, updated_at = ?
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
            next_valid_from,
            next_valid_to,
            now,
            memory_id,
        ),
    )
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ?", (memory_id,)).fetchone()
    _sync_memory_fts(conn, row, memory_id)
    conn.commit()
    if content_changed or next_status != existing_status:
        _sync_memory_embedding_safe(conn, memory_id)
    return _row_to_memory(row)


def list_memory_history(conn: sqlite3.Connection, memory_id: int) -> List[Dict[str, Any]]:
    """Return the active memory row plus all bi-temporally superseded versions."""
    rows = conn.execute(
        """
        SELECT * FROM metis_memories
        WHERE id = ? OR superseded_by_id = ?
        ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END, valid_from DESC, id DESC
        """,
        (int(memory_id), int(memory_id)),
    ).fetchall()
    return [_row_to_memory(r) for r in rows]


def delete_memory(conn: sqlite3.Connection, memory_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_memories WHERE id = ?", (memory_id,))
    _sync_memory_fts(conn, None, memory_id)
    try:
        conn.execute("DELETE FROM metis_memory_vectors WHERE memory_id = ?", (int(memory_id),))
        conn.execute("DELETE FROM metis_memory_links WHERE src_id = ? OR dst_id = ?", (int(memory_id), int(memory_id)))
    except Exception:
        pass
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
        "user_rating": int(r["user_rating"]) if ("user_rating" in keys and r["user_rating"] is not None) else None,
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


def count_nudges_matching(
    conn: sqlite3.Connection,
    dedup_like: str,
    *,
    category: Optional[str] = None,
) -> int:
    if category:
        row = conn.execute(
            "SELECT COUNT(*) FROM metis_nudges WHERE category = ? AND dedup_key LIKE ?",
            (category, dedup_like),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) FROM metis_nudges WHERE dedup_key LIKE ?",
            (dedup_like,),
        ).fetchone()
    return int(row[0] or 0) if row else 0


def list_nudges(
    conn: sqlite3.Connection,
    *,
    unread_only: bool = False,
    include_dismissed: bool = False,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    if not include_dismissed:
        clauses.append("n.dismissed = 0")
    if unread_only:
        clauses.append("n.read = 0")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    try:
        rows = conn.execute(
            f"""
            SELECT n.*, f.rating AS user_rating
            FROM metis_nudges n
            LEFT JOIN metis_nudge_feedback f ON f.nudge_id = n.id
            {where}
            ORDER BY n.id DESC LIMIT ?
            """,
            (max(1, min(100, int(limit))),),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = conn.execute(
            f"SELECT * FROM metis_nudges n{where} ORDER BY n.id DESC LIMIT ?",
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


# Re-export task & phrase helpers for backwards compatibility
from .metis_tasks import (  # noqa: E402,F401
    _UNSET,
    _VALID_RECURRENCES,
    _compute_next_recurrence_due,
    _enforce_top3_pin_limit,
    _find_target_task,
    _normalize_app_tag,
    _normalize_priority,
    _normalize_recurrence,
    _parse_clock_fragment,
    _resolve_snooze_due_iso,
    _row_to_phrase,
    _row_to_task,
    _try_parse_due_at,
    bulk_triage_tasks,
    complete_task_by_ref,
    create_phrase,
    create_task,
    delete_phrase,
    delete_task,
    format_due_label_et,
    get_task,
    get_task_rollup_summary,
    list_due_unnotified_tasks,
    list_phrases,
    list_tasks,
    mark_task_notified,
    parse_natural_due_at,
    parse_quick_task_command,
    resolve_and_manage_task,
    snooze_nudge,
    snooze_task,
    update_phrase,
    update_task,
)
