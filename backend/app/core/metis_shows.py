"""Metis Broadcast Shows — The Nightcap, Sunday Roundtable (two-voice) & Weekend Collector's Spin."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import json
import logging
from pathlib import Path
import random
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

from .alpha_lock import ALPHA_LOCKED_MEMORY_CATEGORIES, is_alpha_unlocked_in_context
from .database import register_schema_initializer
from .llm import call_gemini_json, call_local_loaded_json, resolve_gemini_api_key
from .metis_db import get_metis_config, get_task_rollup_summary, list_memories
from .metis_debate import DEBATE_FOILS
from .metis_mood import CALM_QUOTES
from .metis_nooner import (
    _concat_wav_segments,
    _convert_wav_to_ogg_opus,
    _eastern_now,
    _wav_duration_sec,
)
from .metis_telegram import send_telegram_push, send_telegram_voice
from .metis_tts import (
    DEFAULT_ORPHEUS_VOICE,
    DEFAULT_TTS_VOICE,
    synthesize_metis_speech_with_meta,
)
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
_SHOWS_AUDIO_DIR = _BACKEND_DIR / "data" / "metis_shows"

VALID_SHOW_IDS = ("nightcap", "roundtable", "collector")
DEFAULT_ROUNDTABLE_FOIL = "realist"

SHOW_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "nightcap",
        "label": "The Nightcap",
        "schedule": "Daily · 9:30 PM ET",
        "accent": "indigo",
        "tts_speed_mult": 0.94,
        "two_voice": False,
        "description": "Calm fireside day recap, tomorrow's desk & Stoic closer",
    },
    {
        "id": "roundtable",
        "label": "Sunday Roundtable",
        "schedule": "Sundays · 11:00 AM ET",
        "accent": "violet",
        "tts_speed_mult": 1.0,
        "two_voice": True,
        "description": "Two-voice Sunday talk show with Metis & a Debate Foil",
    },
    {
        "id": "collector",
        "label": "Weekend Collector's Spin",
        "schedule": "Saturdays · 10:00 AM ET",
        "accent": "emerald",
        "tts_speed_mult": 1.02,
        "two_voice": False,
        "description": "Saturday suite magazine — Chef, Sidequest, Wayfinder & Reel",
    },
]
_SHOW_MAP: Dict[str, Dict[str, Any]] = {s["id"]: s for s in SHOW_CATALOG}


def init_metis_shows_schema(conn: sqlite3.Connection) -> None:
    """Idempotently initialize the metis_show_editions table."""
    from .database import table_exists

    if table_exists(conn, "metis_show_editions"):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_show_editions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            show_id TEXT NOT NULL,
            edition_date TEXT NOT NULL,
            foil_id TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            headline TEXT NOT NULL,
            summary_md TEXT NOT NULL,
            spoken_script TEXT NOT NULL,
            chapters_json TEXT NOT NULL,
            sources_json TEXT NOT NULL DEFAULT '{}',
            model_used TEXT NOT NULL DEFAULT '',
            audio_duration_sec REAL NOT NULL DEFAULT 0,
            audio_engine TEXT NOT NULL DEFAULT '',
            telegram_text_sent INTEGER NOT NULL DEFAULT 0,
            telegram_voice_sent INTEGER NOT NULL DEFAULT 0,
            played_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(show_id, edition_date)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_metis_shows_lookup ON metis_show_editions(show_id, edition_date DESC)"
    )


register_schema_initializer(init_metis_shows_schema)


def _validate_show_id(show_id: str) -> str:
    clean = (show_id or "").strip().lower()
    if clean not in _SHOW_MAP:
        raise ValueError(
            f"Unknown show_id '{show_id}'. Expected one of: {', '.join(VALID_SHOW_IDS)}."
        )
    return clean


def _safe_date(edition_date: str) -> str:
    return re.sub(r"[^0-9-]", "", str(edition_date or ""))


def _chapter_wav_path(show_id: str, edition_date: str, chapter_idx: int) -> Path:
    return _SHOWS_AUDIO_DIR / f"{show_id}_{_safe_date(edition_date)}_ch_{chapter_idx}.wav"


def _full_wav_path(show_id: str, edition_date: str) -> Path:
    return _SHOWS_AUDIO_DIR / f"{show_id}_{_safe_date(edition_date)}_full.wav"


def _full_ogg_path(show_id: str, edition_date: str) -> Path:
    return _SHOWS_AUDIO_DIR / f"{show_id}_{_safe_date(edition_date)}_full.ogg"


def _prune_old_audio(keep_days: int = 14) -> None:
    if not _SHOWS_AUDIO_DIR.is_dir():
        return
    cutoff = time.time() - max(1, keep_days) * 86400
    for f in _SHOWS_AUDIO_DIR.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)
        except Exception:
            pass


def _open_readonly_db(filename: str) -> Optional[sqlite3.Connection]:
    """Open an auxiliary Credenza SQLite DB strictly read-only; return None if absent."""
    db_path = _BACKEND_DIR / filename
    if not db_path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception as exc:
        logger.debug("Could not open read-only DB %s: %s", filename, exc)
        return None


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    from .database import table_exists

    return table_exists(conn, table_name)


def _resolve_foil(foil_id: Optional[str]) -> Dict[str, Any]:
    clean = (foil_id or DEFAULT_ROUNDTABLE_FOIL).strip().lower()
    return dict(DEBATE_FOILS.get(clean) or DEBATE_FOILS[DEFAULT_ROUNDTABLE_FOIL])


def _row_to_edition(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        chapters = json.loads(row["chapters_json"] or "[]")
        if not isinstance(chapters, list):
            chapters = []
    except Exception:
        chapters = []
    try:
        sources = json.loads(row["sources_json"] or "{}")
        if not isinstance(sources, dict):
            sources = {}
    except Exception:
        sources = {}
    show_id = str(row["show_id"])
    ed_date = str(row["edition_date"])
    foil_id = str(row["foil_id"] or "")
    full_ogg = _full_ogg_path(show_id, ed_date)
    full_wav = _full_wav_path(show_id, ed_date)
    has_audio = full_wav.is_file() or any(
        _chapter_wav_path(show_id, ed_date, idx).is_file() for idx in range(len(chapters))
    )
    out: Dict[str, Any] = {
        "id": int(row["id"]),
        "show_id": show_id,
        "edition_date": ed_date,
        "foil_id": foil_id,
        "title": str(row["title"]),
        "headline": str(row["headline"]),
        "summary_md": str(row["summary_md"]),
        "spoken_script": str(row["spoken_script"]),
        "chapters": chapters,
        "sources": sources,
        "model_used": str(row["model_used"] or ""),
        "audio_duration_sec": float(row["audio_duration_sec"] or 0.0),
        "audio_engine": str(row["audio_engine"] or ""),
        "has_audio": has_audio,
        "has_ogg": full_ogg.is_file(),
        "telegram_text_sent": bool(row["telegram_text_sent"]),
        "telegram_voice_sent": bool(row["telegram_voice_sent"]),
        "played_at": row["played_at"],
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }
    if show_id == "roundtable":
        foil = _resolve_foil(foil_id)
        out["foil"] = {
            "id": foil["id"],
            "name": foil["name"],
            "subtitle": foil["subtitle"],
            "accent": foil["accent"],
            "avatar_url": foil["avatar_url"],
            "kokoro_voice": foil["kokoro_voice"],
            "orpheus_voice": foil["orpheus_voice"],
        }
    return out


def get_show_edition(
    conn: sqlite3.Connection, show_id: str, edition_date: str
) -> Optional[Dict[str, Any]]:
    init_metis_shows_schema(conn)
    sid = _validate_show_id(show_id)
    row = conn.execute(
        "SELECT * FROM metis_show_editions WHERE show_id = ? AND edition_date = ?",
        (sid, str(edition_date or "").strip()),
    ).fetchone()
    return _row_to_edition(row) if row else None


def list_recent_show_editions(
    conn: sqlite3.Connection, show_id: str, limit: int = 7
) -> List[Dict[str, Any]]:
    init_metis_shows_schema(conn)
    sid = _validate_show_id(show_id)
    rows = conn.execute(
        "SELECT edition_date, foil_id, title, headline, audio_duration_sec, played_at, created_at "
        "FROM metis_show_editions WHERE show_id = ? ORDER BY edition_date DESC LIMIT ?",
        (sid, max(1, min(30, int(limit)))),
    ).fetchall()
    return [
        {
            "edition_date": str(r["edition_date"]),
            "is_weekend": sid in ("roundtable", "collector"),
            "foil_id": str(r["foil_id"] or ""),
            "title": str(r["title"]),
            "headline": str(r["headline"]),
            "audio_duration_sec": float(r["audio_duration_sec"] or 0.0),
            "played_at": r["played_at"],
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def get_latest_show_payload(
    conn: sqlite3.Connection,
    show_id: str,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    init_metis_shows_schema(conn)
    sid = _validate_show_id(show_id)
    et_now = _eastern_now(now_utc)
    today_et = et_now.strftime("%Y-%m-%d")
    row = conn.execute(
        "SELECT * FROM metis_show_editions WHERE show_id = ? ORDER BY edition_date DESC LIMIT 1",
        (sid,),
    ).fetchone()
    edition = _row_to_edition(row) if row else None
    today_row = conn.execute(
        "SELECT id, played_at FROM metis_show_editions WHERE show_id = ? AND edition_date = ?",
        (sid, today_et),
    ).fetchone()
    return {
        "show": dict(_SHOW_MAP[sid]),
        "edition": edition,
        "today_date": today_et,
        "has_today": today_row is not None,
        "ready_unplayed": bool(today_row is not None and not today_row["played_at"]),
        "recent": list_recent_show_editions(conn, sid, limit=7),
    }


def mark_show_played(
    conn: sqlite3.Connection, show_id: str, edition_date: str
) -> Optional[Dict[str, Any]]:
    init_metis_shows_schema(conn)
    sid = _validate_show_id(show_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE metis_show_editions SET played_at = ?, updated_at = ? "
        "WHERE show_id = ? AND edition_date = ?",
        (now_iso, now_iso, sid, str(edition_date or "").strip()),
    )
    conn.commit()
    return get_show_edition(conn, sid, edition_date)


def _weather_snapshot() -> Optional[Dict[str, Any]]:
    try:
        from .desk_weather import get_desk_weather

        w = get_desk_weather(auto_location=True, force=False)
        if w is None:
            return None
        if isinstance(w, dict):
            return {
                "location": str(w.get("location_label") or ""),
                "temp_f": w.get("temp_f"),
                "condition": str(w.get("condition") or ""),
                "daily": list(w.get("daily") or [])[:2],
            }
        daily_raw = getattr(w, "daily", None) or []
        daily_out = []
        for d in daily_raw[:2]:
            if hasattr(d, "model_dump"):
                daily_out.append(d.model_dump())
            elif isinstance(d, dict):
                daily_out.append(d)
        return {
            "location": str(getattr(w, "location_label", "") or ""),
            "temp_f": getattr(w, "temp_f", None),
            "condition": str(getattr(w, "condition", "") or ""),
            "daily": daily_out,
        }
    except Exception as exc:
        logger.debug("Weather lookup skipped for show: %s", exc)
        return None


def _collect_nightcap_context(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    et_now = _eastern_now(now_utc)
    today_et = et_now.strftime("%Y-%m-%d")
    tomorrow_et = (et_now + timedelta(days=1)).strftime("%Y-%m-%d")
    alpha_unlocked = bool(is_alpha_unlocked_in_context())

    markets: Dict[str, Any] = {"alpha_unlocked": alpha_unlocked, "movers": [], "day_pnl_pct": None}
    if not is_briefcase_standalone():
        if alpha_unlocked:
            try:
                from ..apps.stocks.db import alpha_conn_for
                from ..apps.stocks.portfolio import get_portfolio_summary

                with alpha_conn_for(conn) as aconn:
                    port = get_portfolio_summary(aconn, include_extended=False) or {}
                markets["day_pnl_pct"] = port.get("day_pnl_pct")
                markets["day_pnl"] = port.get("day_pnl")
                holdings = list(port.get("holdings") or [])

                def _sh_chg_pts(raw: Any) -> Optional[float]:
                    if raw is None:
                        return None
                    v = float(raw)
                    return round(v * 100.0 if abs(v) <= 0.50 else v, 2)

                movers = sorted(
                    [h for h in holdings if (h.get("day_change_pct") is not None or h.get("day_pnl_pct") is not None or h.get("change_pct") is not None)],
                    key=lambda h: abs(
                        _sh_chg_pts(
                            h.get("day_change_pct")
                            if h.get("day_change_pct") is not None
                            else (h.get("day_pnl_pct") if h.get("day_pnl_pct") is not None else h.get("change_pct"))
                        )
                        or 0.0
                    ),
                    reverse=True,
                )[:4]
                markets["movers"] = [
                    {
                        "symbol": str(h.get("symbol") or "").upper(),
                        "change_pct": _sh_chg_pts(
                            h.get("day_change_pct")
                            if h.get("day_change_pct") is not None
                            else (h.get("day_pnl_pct") if h.get("day_pnl_pct") is not None else h.get("change_pct"))
                        )
                        or 0.0,
                        "price": h.get("price"),
                        "is_holding": True,
                    }
                    for h in movers
                ]
            except Exception:
                pass
        if not markets["movers"]:
            try:
                from ..apps.stocks.db import alpha_conn_for

                with alpha_conn_for(conn) as aconn:
                    if _table_exists(aconn, "stocks"):
                        rows = aconn.execute(
                            """
                            SELECT symbol, name, price, change_pct
                            FROM stocks
                            WHERE COALESCE(is_benchmark, 0) = 0 AND COALESCE(in_watchlist, 0) = 1
                              AND change_pct IS NOT NULL
                            ORDER BY ABS(change_pct) DESC
                            LIMIT 4
                            """
                        ).fetchall()
                    else:
                        rows = []
                markets["movers"] = [
                    {
                        "symbol": str(r["symbol"]).upper(),
                        "name": str(r["name"] or ""),
                        "change_pct": round(
                            (float(r["change_pct"]) * 100.0 if abs(float(r["change_pct"])) <= 0.50 else float(r["change_pct"])),
                            2,
                        ),
                        "price": r["price"],
                        "is_holding": False,
                    }
                    for r in rows
                ]
            except Exception:
                pass

    tasks: Dict[str, Any] = {}
    try:
        tasks = get_task_rollup_summary(conn) or {}
    except Exception:
        pass

    meals: List[Dict[str, Any]] = []
    chef_conn = _open_readonly_db("chef.db")
    if chef_conn is not None:
        try:
            if _table_exists(chef_conn, "chef_meal_plan"):
                rows = chef_conn.execute(
                    """
                    SELECT p.plan_date, p.meal_slot, COALESCE(r.title, p.custom_title) AS dish
                    FROM chef_meal_plan p
                    LEFT JOIN chef_recipes r ON r.id = p.recipe_id
                    WHERE p.plan_date IN (?, ?)
                    ORDER BY p.plan_date ASC, p.id ASC
                    LIMIT 4
                    """,
                    (today_et, tomorrow_et),
                ).fetchall()
                meals = [
                    {
                        "plan_date": str(r["plan_date"] or ""),
                        "slot": str(r["meal_slot"] or "dinner"),
                        "dish": str(r["dish"] or "").strip(),
                    }
                    for r in rows
                    if str(r["dish"] or "").strip()
                ]
        except Exception:
            pass
        finally:
            chef_conn.close()

    # Evening quote + 1 active non-locked memory
    evening_quotes = [q for q in CALM_QUOTES if "evening" in q["tags"] or "general" in q["tags"]]
    quote = random.choice(evening_quotes or CALM_QUOTES)
    memory_note: Optional[Dict[str, str]] = None
    try:
        mems = list_memories(conn, status="active", limit=15)
        if not alpha_unlocked:
            mems = [m for m in mems if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
        if mems:
            chosen = mems[0]
            memory_note = {
                "title": str(chosen.get("title") or ""),
                "content": str(chosen.get("content") or "")[:180],
            }
    except Exception:
        pass

    return {
        "edition_date": today_et,
        "day_label": et_now.strftime("%A, %b %d, %Y"),
        "markets": markets,
        "tasks": {
            "open_count": int(tasks.get("open_count") or 0),
            "overdue_count": int(tasks.get("overdue_count") or 0),
            "due_today_count": int(tasks.get("due_today_count") or 0),
            "top_items": [str(t.get("title") or "") for t in (tasks.get("top_three_items") or tasks.get("due_today_items") or [])[:3]],
        },
        "weather": _weather_snapshot(),
        "meals": meals,
        "quote": quote,
        "memory": memory_note,
    }


def _collect_roundtable_context(
    conn: sqlite3.Connection,
    foil_id: Optional[str],
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    et_now = _eastern_now(now_utc)
    alpha_unlocked = bool(is_alpha_unlocked_in_context())
    foil = _resolve_foil(foil_id)

    movers: List[Dict[str, Any]] = []
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "stocks"):
                    if alpha_unlocked and _table_exists(aconn, "portfolio_holdings"):
                        for r in aconn.execute(
                            """
                            SELECT s.symbol, s.name, s.price, s.change_pct, 1 AS is_holding
                            FROM portfolio_holdings h
                            JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
                            WHERE h.shares > 0 AND s.change_pct IS NOT NULL
                            ORDER BY ABS(s.change_pct) DESC
                            LIMIT 4
                            """
                        ).fetchall():
                            d = dict(r)
                            cv = float(d["change_pct"])
                            d["change_pct"] = round(cv * 100.0 if abs(cv) <= 0.50 else cv, 2)
                            movers.append(d)
                    for r in aconn.execute(
                        """
                        SELECT symbol, name, price, change_pct, 0 AS is_holding
                        FROM stocks
                        WHERE COALESCE(is_benchmark, 0) = 0 AND COALESCE(in_watchlist, 0) = 1
                          AND change_pct IS NOT NULL
                        ORDER BY ABS(change_pct) DESC
                        LIMIT 5
                        """
                    ).fetchall():
                        d = dict(r)
                        if not any(m["symbol"] == d["symbol"] for m in movers):
                            cv = float(d["change_pct"])
                            d["change_pct"] = round(cv * 100.0 if abs(cv) <= 0.50 else cv, 2)
                            movers.append(d)
        except Exception:
            pass
    movers = movers[:5]

    theaters: List[Dict[str, str]] = []
    if not is_alpha_standalone() and _table_exists(conn, "sitroom_sitrep_cache"):
        try:
            for r in conn.execute(
                """
                SELECT theater, payload_json
                FROM sitroom_sitrep_cache
                WHERE theater NOT IN ('global', 'pdb_global')
                ORDER BY generated_at DESC
                LIMIT 4
                """
            ).fetchall():
                try:
                    p = json.loads(r["payload_json"] or "{}")
                except Exception:
                    p = {}
                theaters.append(
                    {
                        "theater": str(r["theater"] or ""),
                        "name": str(p.get("theater_name") or str(r["theater"]).replace("_", " ").title()),
                        "headline": str(p.get("headline") or p.get("summary") or "")[:160],
                    }
                )
        except Exception:
            pass

    videos: List[Dict[str, str]] = []
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "youtube_analyses"):
                    for r in aconn.execute(
                        """
                        SELECT title, channel_name, stance
                        FROM youtube_analyses
                        ORDER BY analyzed_at DESC
                        LIMIT 4
                        """
                    ).fetchall():
                        videos.append(
                            {
                                "title": str(r["title"] or "")[:100],
                                "channel": str(r["channel_name"] or "YouTube")[:50],
                                "stance": str(r["stance"] or "")[:32],
                            }
                        )
        except Exception:
            pass
    if not is_alpha_standalone() and _table_exists(conn, "sitroom_video_cache"):
        try:
            for r in conn.execute(
                """
                SELECT title, channel_name
                FROM sitroom_video_cache
                ORDER BY analyzed_at DESC
                LIMIT 3
                """
            ).fetchall():
                videos.append(
                    {
                        "title": str(r["title"] or "")[:100],
                        "channel": str(r["channel_name"] or "Intel Video")[:50],
                        "stance": "",
                    }
                )
        except Exception:
            pass

    return {
        "edition_date": et_now.strftime("%Y-%m-%d"),
        "day_label": et_now.strftime("%A, %b %d, %Y"),
        "foil": {
            "id": foil["id"],
            "name": foil["name"],
            "subtitle": foil["subtitle"],
            "persona_prompt": foil["persona_prompt"],
        },
        "alpha_unlocked": alpha_unlocked,
        "movers": movers,
        "theaters": theaters,
        "videos": videos[:5],
    }


def _collect_collector_context(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    et_now = _eastern_now(now_utc)
    vault_info: Dict[str, Any] = {"item_count": 0, "total_value": None, "highlights": []}

    chef_info: Dict[str, Any] = {"planned": [], "favorites": []}
    cconn = _open_readonly_db("chef.db")
    if cconn is not None:
        try:
            if _table_exists(cconn, "chef_meal_plan"):
                rows = cconn.execute(
                    """
                    SELECT p.plan_date, p.meal_slot, COALESCE(r.title, p.custom_title) AS dish
                    FROM chef_meal_plan p
                    LEFT JOIN chef_recipes r ON r.id = p.recipe_id
                    ORDER BY p.plan_date DESC LIMIT 3
                    """
                ).fetchall()
                chef_info["planned"] = [
                    {"date": str(r["plan_date"] or ""), "dish": str(r["dish"] or "")}
                    for r in rows
                    if str(r["dish"] or "").strip()
                ]
            if _table_exists(cconn, "chef_recipes"):
                rows = cconn.execute(
                    """
                    SELECT title, cuisine, prep_minutes, cook_minutes
                    FROM chef_recipes
                    ORDER BY COALESCE(favorite, 0) DESC, COALESCE(rating, 0) DESC, COALESCE(cook_count, 0) DESC
                    LIMIT 3
                    """
                ).fetchall()
                chef_info["favorites"] = [
                    {
                        "title": str(r["title"] or ""),
                        "cuisine": str(r["cuisine"] or ""),
                        "prep_minutes": r["prep_minutes"],
                        "cook_minutes": r["cook_minutes"],
                    }
                    for r in rows
                ]
        except Exception:
            pass
        finally:
            cconn.close()

    sidequest_info: Dict[str, Any] = {"recent_games": [], "deals": []}
    sqconn = _open_readonly_db("sidequest.db")
    if sqconn is not None:
        try:
            if _table_exists(sqconn, "sq_library_games"):
                rows = sqconn.execute(
                    """
                    SELECT title, playtime_2weeks_min, playtime_forever_min, status
                    FROM sq_library_games
                    ORDER BY COALESCE(playtime_2weeks_min, 0) DESC, COALESCE(last_played_at, '') DESC
                    LIMIT 3
                    """
                ).fetchall()
                sidequest_info["recent_games"] = [
                    {
                        "title": str(r["title"] or ""),
                        "recent_hrs": round(float(r["playtime_2weeks_min"] or 0) / 60.0, 1),
                        "total_hrs": round(float(r["playtime_forever_min"] or 0) / 60.0, 1),
                        "status": str(r["status"] or ""),
                    }
                    for r in rows
                ]
            if _table_exists(sqconn, "sq_wishlist_items"):
                rows = sqconn.execute(
                    """
                    SELECT title, price_formatted, discount_pct
                    FROM sq_wishlist_items
                    WHERE COALESCE(discount_pct, 0) > 0
                    ORDER BY discount_pct DESC
                    LIMIT 3
                    """
                ).fetchall()
                sidequest_info["deals"] = [
                    {
                        "title": str(r["title"] or ""),
                        "price": str(r["price_formatted"] or ""),
                        "discount_pct": int(r["discount_pct"] or 0),
                    }
                    for r in rows
                ]
        except Exception:
            pass
        finally:
            sqconn.close()

    trips_info: Dict[str, Any] = {"trips": [], "ideas": []}
    trconn = _open_readonly_db("trips.db")
    if trconn is not None:
        try:
            if _table_exists(trconn, "trips"):
                rows = trconn.execute(
                    """
                    SELECT name, destination_city, destination_state, start_date, status
                    FROM trips
                    ORDER BY COALESCE(start_date, '') DESC
                    LIMIT 3
                    """
                ).fetchall()
                trips_info["trips"] = [
                    {
                        "name": str(r["name"] or ""),
                        "destination": ", ".join(p for p in [str(r["destination_city"] or ""), str(r["destination_state"] or "")] if p),
                        "start_date": str(r["start_date"] or ""),
                        "status": str(r["status"] or ""),
                    }
                    for r in rows
                ]
            if _table_exists(trconn, "trip_ideas"):
                rows = trconn.execute(
                    """
                    SELECT title, destination_city, hook
                    FROM trip_ideas
                    ORDER BY id DESC
                    LIMIT 3
                    """
                ).fetchall()
                trips_info["ideas"] = [
                    {
                        "title": str(r["title"] or ""),
                        "city": str(r["destination_city"] or ""),
                        "hook": str(r["hook"] or "")[:120],
                    }
                    for r in rows
                ]
        except Exception:
            pass
        finally:
            trconn.close()

    reel_info: List[Dict[str, str]] = []
    rconn = _open_readonly_db("reel.db")
    if rconn is not None:
        try:
            if _table_exists(rconn, "reel_videos"):
                rows = rconn.execute(
                    """
                    SELECT title, channel_title, published_at
                    FROM reel_videos
                    ORDER BY COALESCE(published_at, fetched_at) DESC
                    LIMIT 4
                    """
                ).fetchall()
                reel_info = [
                    {
                        "title": str(r["title"] or "")[:90],
                        "channel": str(r["channel_title"] or "")[:40],
                    }
                    for r in rows
                ]
        except Exception:
            pass
        finally:
            rconn.close()

    return {
        "edition_date": et_now.strftime("%Y-%m-%d"),
        "day_label": et_now.strftime("%A, %b %d, %Y"),
        "vault": vault_info,
        "chef": chef_info,
        "sidequest": sidequest_info,
        "trips": trips_info,
        "reel": reel_info,
    }


def _normalize_metrics(raw: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    for m in raw[:4]:
        if not isinstance(m, dict):
            continue
        lbl = str(m.get("label") or "").strip()[:36]
        val = str(m.get("value") or "").strip()[:36]
        tone = str(m.get("tone") or "neutral").strip().lower()
        if tone not in ("pos", "neg", "warn", "info", "neutral"):
            tone = "neutral"
        if lbl and val:
            out.append({"label": lbl, "value": val, "tone": tone})
    return out


def _normalize_links(raw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for lk in raw[:4]:
        if not isinstance(lk, dict):
            continue
        label = str(lk.get("label") or "").strip()[:60]
        href = str(lk.get("href") or "").strip()[:320]
        if not label or not href:
            continue
        out.append({"label": label, "href": href, "external": href.startswith("http")})
    return out


def _normalize_dialogue(raw: Any, foil_name: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    for t in raw[:6]:
        if not isinstance(t, dict):
            continue
        spk = str(t.get("speaker") or "metis").strip().lower()
        if spk not in ("metis", "opponent"):
            spk = "opponent" if "foil" in spk or foil_name.lower() in spk else "metis"
        text = str(t.get("text") or "").strip()[:520]
        if not text:
            continue
        name = "Metis" if spk == "metis" else (str(t.get("name") or foil_name).strip()[:40] or foil_name)
        out.append({"speaker": spk, "name": name, "text": text})
    return out


def _build_fallback_nightcap(ctx: Dict[str, Any]) -> Dict[str, Any]:
    movers = (ctx.get("markets") or {}).get("movers") or []
    mover_bullets = [
        f"{m['symbol']} {'+' if float(m['change_pct']) >= 0 else ''}{m['change_pct']}% (${m['price']})"
        for m in movers[:3]
        if m.get("symbol")
    ] or ["Markets quiet — no major moves logged today."]
    pnl_pct = (ctx.get("markets") or {}).get("day_pnl_pct")
    m_metrics = []
    if pnl_pct is not None:
        m_metrics.append(
            {
                "label": "Portfolio Day",
                "value": f"{'+' if float(pnl_pct) >= 0 else ''}{float(pnl_pct):.2f}%",
                "tone": "pos" if float(pnl_pct) >= 0 else "neg",
            }
        )
    if movers:
        top = movers[0]
        m_metrics.append(
            {
                "label": str(top["symbol"]),
                "value": f"{'+' if float(top['change_pct']) >= 0 else ''}{top['change_pct']}%",
                "tone": "pos" if float(top["change_pct"]) >= 0 else "neg",
            }
        )

    tasks = ctx.get("tasks") or {}
    weather = ctx.get("weather") or {}
    meals = ctx.get("meals") or []
    desk_bullets: List[str] = [
        f"{tasks.get('open_count', 0)} open tasks ({tasks.get('overdue_count', 0)} overdue, {tasks.get('due_today_count', 0)} due today)."
    ]
    for title in (tasks.get("top_items") or [])[:2]:
        if title:
            desk_bullets.append(f"On deck: {title}")
    if meals:
        desk_bullets.append(f"Kitchen plan: {meals[0]['dish']} ({meals[0]['plan_date']}).")
    weather_spoken = ""
    d_metrics = [{"label": "Open Tasks", "value": str(tasks.get("open_count", 0)), "tone": "info"}]
    if weather.get("temp_f") is not None:
        w_val = f"{round(float(weather['temp_f']))}°F"
        d_metrics.append({"label": "Weather", "value": w_val, "tone": "neutral"})
        weather_spoken = f" Outside it's {w_val} and {str(weather.get('condition') or '').lower()}."

    quote = ctx.get("quote") or CALM_QUOTES[0]
    mem = ctx.get("memory")
    ref_bullets = [f'"{quote["text"]}" — {quote["author"]}']
    if mem and mem.get("title"):
        ref_bullets.append(f"Active note: {mem['title']} — {mem.get('content', '')[:120]}")

    chapters = [
        {
            "id": "day_close",
            "kicker": "Day Close",
            "title": "Evening Tape Recap",
            "accent": "indigo",
            "spoken_text": f"Good evening. Welcome to The Nightcap for {ctx['day_label']}. "
            + (
                f"On the tape today, {', '.join(mover_bullets[:2])}."
                if movers
                else "The tape was calm today with no big swings demanding attention."
            ),
            "bullets": mover_bullets,
            "metrics": m_metrics,
            "links": [{"label": "Market Pulse", "href": "#/markets", "external": False}],
            "sources": ["Alpha Tape"],
        },
        {
            "id": "tomorrow",
            "kicker": "Tomorrow",
            "title": "Desk & Tomorrow's Horizon",
            "accent": "cyan",
            "spoken_text": f"Looking ahead to tomorrow, you have {tasks.get('open_count', 0)} open items on the desk."
            + weather_spoken
            + (f" In the kitchen, {meals[0]['dish']} is lined up." if meals else " Rest well and start clear."),
            "bullets": desk_bullets,
            "metrics": d_metrics,
            "links": [{"label": "Open Tasks", "href": "#/metis?tab=tasks", "external": False}],
            "sources": ["Desk Tasks", "Weather"],
        },
        {
            "id": "stoic_closer",
            "kicker": "Night Thought",
            "title": "Fireside Closer",
            "accent": "amber",
            "spoken_text": f"Before we dim the Observatory lights, a thought from {quote['author']}: {quote['text']} Sleep well.",
            "bullets": ref_bullets,
            "metrics": [{"label": "Author", "value": str(quote["author"]), "tone": "neutral"}],
            "links": [{"label": "Open Memory", "href": "#/metis?tab=memory", "external": False}],
            "sources": ["Stoic Canon"],
        },
    ]
    return {
        "title": f"The Nightcap — {ctx['day_label']}",
        "headline": "Fireside recap, tomorrow's desk & a quiet evening thought.",
        "chapters": chapters,
        "model_used": "fallback",
    }


def _build_fallback_roundtable(ctx: Dict[str, Any]) -> Dict[str, Any]:
    foil = ctx["foil"]
    foil_name = foil["name"]
    movers = ctx.get("movers") or []
    theaters = ctx.get("theaters") or []
    videos = ctx.get("videos") or []

    top_stk = movers[0] if movers else None
    ch1_topic = (
        f"{top_stk['symbol']} ({'+' if float(top_stk['change_pct']) >= 0 else ''}{top_stk['change_pct']}%)"
        if top_stk
        else "the week's market setup"
    )
    ch1_dlg = [
        {"speaker": "metis", "name": "Metis", "text": f"Welcome to Sunday Roundtable. Joining me is {foil_name}. First up: {ch1_topic}. The tape keeps rewarding conviction, though pricing leaves less room for error."},
        {"speaker": "opponent", "name": foil_name, "text": f"That's the exact risk I'm watching. When consensus expects smooth sailing on {ch1_topic}, even a modest miss reprices the whole multiple."},
        {"speaker": "metis", "name": "Metis", "text": "Fair pushback. We'll keep position sizing honest and watch the fundamentals next week."},
    ]

    top_th = theaters[0] if theaters else None
    ch2_name = top_th["name"] if top_th else "global chokepoints"
    ch2_dlg = [
        {"speaker": "opponent", "name": foil_name, "text": f"Turning to geopolitics — {ch2_name} feels underpriced by markets right now. Incentives haven't eased even if headlines rotated away."},
        {"speaker": "metis", "name": "Metis", "text": f"Agreed on watching second-order effects out of {ch2_name}. Energy, shipping, and insurance spreads usually speak before diplomats do."},
    ]

    vid = videos[0] if videos else None
    vid_bit = f"{vid['title']} from {vid['channel']}" if vid else "this week's analyst feeds"
    ch3_dlg = [
        {"speaker": "metis", "name": "Metis", "text": f"For our final segment, one takeaway from {vid_bit} — signal was high, noise even higher."},
        {"speaker": "opponent", "name": foil_name, "text": "Filter ruthlessly, test the strongest counter-argument, and enjoy the rest of Sunday."},
    ]

    chapters = [
        {
            "id": "markets_roundtable",
            "kicker": "Markets",
            "title": "Tape & Conviction Check",
            "accent": "violet",
            "spoken_text": " ".join(t["text"] for t in ch1_dlg),
            "dialogue": ch1_dlg,
            "bullets": [f"{m['symbol']} {'+' if float(m['change_pct']) >= 0 else ''}{m['change_pct']}%" for m in movers[:3]] or ["Reviewing weekly tape positioning."],
            "metrics": [{"label": "Co-Host", "value": foil_name, "tone": "info"}],
            "links": [{"label": "Open Debate Desk", "href": f"#/metis?tab=debate&foil={foil['id']}", "external": False}],
            "sources": ["Alpha Tape"],
        },
        {
            "id": "world_roundtable",
            "kicker": "Briefcase",
            "title": "Geopolitics & Risk Desk",
            "accent": "rose",
            "spoken_text": " ".join(t["text"] for t in ch2_dlg),
            "dialogue": ch2_dlg,
            "bullets": [f"{t['name']}: {t['headline']}" for t in theaters[:3]] or ["Monitoring key global theaters and shipping lanes."],
            "metrics": [{"label": "Theaters", "value": str(len(theaters)), "tone": "warn"}],
            "links": [{"label": "Active Theaters", "href": "#/sitroom/theaters", "external": False}],
            "sources": ["Briefcase SitReps"],
        },
        {
            "id": "radar_roundtable",
            "kicker": "Takeaways",
            "title": "Signals for the Week Ahead",
            "accent": "amber",
            "spoken_text": " ".join(t["text"] for t in ch3_dlg),
            "dialogue": ch3_dlg,
            "bullets": [f"{v['channel']}: {v['title']}" for v in videos[:3]] or ["Filter noise and stress-test top convictions."],
            "metrics": [{"label": "Analyses", "value": str(len(videos)), "tone": "neutral"}],
            "links": [{"label": "Media Coverage", "href": "#/youtube", "external": False}],
            "sources": ["YouTube Analyses"],
        },
    ]
    return {
        "title": f"Sunday Roundtable w/ {foil_name}",
        "headline": f"Two-voice week-in-review with Metis and {foil_name}.",
        "chapters": chapters,
        "model_used": "fallback",
    }


def _build_fallback_collector(ctx: Dict[str, Any]) -> Dict[str, Any]:
    tr = ctx.get("vault") or {}
    ch = ctx.get("chef") or {}
    sq = ctx.get("sidequest") or {}
    tp = ctx.get("trips") or {}
    rl = ctx.get("reel") or []

    tr_bullets = [
        f"{h['title']}" + (f" ({h['grade']})" if h.get("grade") else "") + (f" — ${h['estimated_value']:,.0f}" if h.get("estimated_value") else "")
        for h in (tr.get("highlights") or [])[:3]
    ] or ["Your Chef, Sidequest, Wayfinder, and Reel highlights are synced and ready."]
    tr_val = tr.get("total_value")
    tr_metrics = [{"label": "Vault Items", "value": str(tr.get("item_count", 0)), "tone": "info"}]
    if tr_val:
        tr_metrics.append({"label": "Est. Value", "value": f"${float(tr_val):,.0f}", "tone": "pos"})

    play_bullets = [
        f"Playing: {g['title']} ({g['recent_hrs']}h recent)" for g in (sq.get("recent_games") or [])[:2]
    ] + [
        f"Deal: {d['title']} (-{d['discount_pct']}% · {d['price']})" for d in (sq.get("deals") or [])[:2]
    ] or ["Sidequest library synced and standing by."]
    for fav in (ch.get("favorites") or [])[:2]:
        play_bullets.append(f"Kitchen pick: {fav['title']}")

    trip_bullets = [
        f"Trip: {t['name']}" + (f" — {t['destination']}" if t.get("destination") else "")
        for t in (tp.get("trips") or [])[:2]
    ] + [
        f"Idea: {i['title']} ({i['city']})" for i in (tp.get("ideas") or [])[:2]
    ] + [
        f"Watch: {v['title']} ({v['channel']})" for v in rl[:2]
    ] or ["No active trips or Reel videos queued yet."]

    chapters = [
        {
            "id": "vault_spotlight",
            "kicker": "Highlights",
            "title": "Weekend Suite Spotlight",
            "accent": "emerald",
            "spoken_text": f"Happy Saturday. Welcome to Weekend Collector's Spin. Across your Credenza suite, everything is lined up for a relaxed weekend"
            + (f" anchored by {tr['highlights'][0]['title']}." if tr.get("highlights") else "."),
            "bullets": tr_bullets,
            "metrics": tr_metrics,
            "links": [{"label": "Open Reel", "href": "#/reel/inbox", "external": False}],
            "sources": ["Credenza Suite"],
        },
        {
            "id": "kitchen_and_play",
            "kicker": "Play & Table",
            "title": "Chef & Sidequest Highlights",
            "accent": "amber",
            "spoken_text": "In the kitchen and game room: "
            + (f"{ch['favorites'][0]['title']} is top of your recipe picks. " if ch.get("favorites") else "")
            + (f"On Steam, {sq['recent_games'][0]['title']} leads your recent rotation." if sq.get("recent_games") else "Your game backlog is waiting whenever you want a break."),
            "bullets": play_bullets[:5],
            "metrics": [{"label": "Wishlist Deals", "value": str(len(sq.get("deals") or [])), "tone": "warn"}],
            "links": [
                {"label": "Chef Vault", "href": "#/chef/vault", "external": False},
                {"label": "Sidequest", "href": "#/sidequest/home", "external": False},
            ],
            "sources": ["Chef", "Sidequest"],
        },
        {
            "id": "horizon_and_reel",
            "kicker": "Travel & Reel",
            "title": "Wayfinder & Weekend Watchlist",
            "accent": "cyan",
            "spoken_text": "Rounding out the magazine: "
            + (f"{tp['ideas'][0]['title']} in {tp['ideas'][0]['city']} sits on your trip radar. " if tp.get("ideas") else "")
            + (f"And on Reel, check out {rl[0]['title']} from {rl[0]['channel']}." if rl else "Enjoy a relaxed Saturday."),
            "bullets": trip_bullets[:5],
            "metrics": [{"label": "Reel Queue", "value": str(len(rl)), "tone": "info"}],
            "links": [
                {"label": "Wayfinder", "href": "#/trips/discover", "external": False},
                {"label": "Reel Inbox", "href": "#/reel/inbox", "external": False},
            ],
            "sources": ["Wayfinder", "Reel"],
        },
    ]
    return {
        "title": f"Weekend Collector's Spin — {ctx['day_label']}",
        "headline": "Chef, Sidequest, Wayfinder & Reel magazine.",
        "chapters": chapters,
        "model_used": "fallback",
    }


def _build_show_prompt(show_id: str, ctx: Dict[str, Any]) -> str:
    ctx_json = json.dumps(ctx, ensure_ascii=False)[:6500]
    if show_id == "nightcap":
        return (
            "You are Metis hosting 'The Nightcap' — a warm, calm, fireside late-evening audio brief.\n"
            "Create EXACTLY 3 chapters with ids: day_close, tomorrow, stoic_closer.\n"
            "Each spoken_text should be 35-65 natural spoken words, soothing, crisp, zero markdown.\n"
            f"Context:\n{ctx_json}\n\n"
            "Return STRICT JSON:\n"
            '{"title": "...", "headline": "...", "chapters": [{"id": "day_close|tomorrow|stoic_closer", '
            '"kicker": "short label", "title": "...", "accent": "indigo|cyan|amber", '
            '"spoken_text": "...", "bullets": ["..."], "metrics": [{"label":"...","value":"...","tone":"pos|neg|warn|info|neutral"}], '
            '"links": [{"label":"...","href":"#/..."}], "sources": ["..."]}]}'
        )
    if show_id == "roundtable":
        foil_name = ctx["foil"]["name"]
        foil_persona = ctx["foil"]["persona_prompt"]
        return (
            f"You are producing 'Sunday Roundtable', a sharp, lively TWO-VOICE talk show hosted by Metis and {foil_name}.\n"
            f"Co-host persona: {foil_persona}\n"
            "Create EXACTLY 3 chapters with ids: markets_roundtable, world_roundtable, radar_roundtable.\n"
            "In EACH chapter include a 'dialogue' array of 2-3 natural alternating turns between 'metis' and 'opponent'. "
            "Each turn 18-38 crisp spoken words, zero markdown.\n"
            f"Context:\n{ctx_json}\n\n"
            "Return STRICT JSON:\n"
            '{"title": "...", "headline": "...", "chapters": [{"id": "markets_roundtable|world_roundtable|radar_roundtable", '
            '"kicker": "short label", "title": "...", "accent": "violet|rose|amber", '
            '"dialogue": [{"speaker": "metis|opponent", "name": "Metis|' + foil_name + '", "text": "..."}], '
            '"bullets": ["..."], "metrics": [{"label":"...","value":"...","tone":"pos|neg|warn|info|neutral"}], '
            '"links": [{"label":"...","href":"#/..."}], "sources": ["..."]}]}'
        )
    return (
        "You are Metis hosting 'Weekend Collector's Spin' — an upbeat Saturday lifestyle & vault magazine covering "
        "Chef cooking, Sidequest gaming, Wayfinder travel, and Reel videos.\n"
        "Create EXACTLY 3 chapters with ids: vault_spotlight, kitchen_and_play, horizon_and_reel.\n"
        "Each spoken_text should be 35-65 natural spoken words, zero markdown.\n"
        f"Context:\n{ctx_json}\n\n"
        "Return STRICT JSON:\n"
        '{"title": "...", "headline": "...", "chapters": [{"id": "vault_spotlight|kitchen_and_play|horizon_and_reel", '
        '"kicker": "short label", "title": "...", "accent": "emerald|amber|cyan", '
        '"spoken_text": "...", "bullets": ["..."], "metrics": [{"label":"...","value":"...","tone":"pos|neg|warn|info|neutral"}], '
        '"links": [{"label":"...","href":"#/..."}], "sources": ["..."]}]}'
    )


def _normalize_generated(
    show_id: str,
    parsed: Dict[str, Any],
    fallback: Dict[str, Any],
    foil_name: str,
    model_used: str,
) -> Dict[str, Any]:
    raw_chapters = parsed.get("chapters") if isinstance(parsed, dict) else None
    if not isinstance(raw_chapters, list) or len(raw_chapters) == 0:
        return fallback

    fb_chapters = fallback["chapters"]
    out_chapters: List[Dict[str, Any]] = []
    for idx in range(min(3, len(fb_chapters))):
        fb = fb_chapters[idx]
        raw_c = raw_chapters[idx] if idx < len(raw_chapters) and isinstance(raw_chapters[idx], dict) else {}
        ch_id = str(raw_c.get("id") or fb["id"]).strip()[:40]
        title = str(raw_c.get("title") or fb["title"]).strip()[:90]
        kicker = str(raw_c.get("kicker") or fb["kicker"]).strip()[:28]
        accent = str(raw_c.get("accent") or fb["accent"]).strip().lower()
        if accent not in ("indigo", "violet", "emerald", "amber", "rose", "cyan"):
            accent = fb["accent"]

        bullets = [str(b).strip()[:220] for b in (raw_c.get("bullets") or [])[:5] if str(b or "").strip()] or fb["bullets"]
        metrics = _normalize_metrics(raw_c.get("metrics")) or fb["metrics"]
        links = _normalize_links(raw_c.get("links")) or fb["links"]
        sources = [str(s).strip()[:40] for s in (raw_c.get("sources") or [])[:5] if isinstance(s, str) and s.strip()] or fb["sources"]

        ch_obj: Dict[str, Any] = {
            "id": ch_id,
            "kicker": kicker,
            "title": title,
            "accent": accent,
            "bullets": bullets,
            "metrics": metrics,
            "links": links,
            "sources": sources,
        }
        if show_id == "roundtable":
            dlg = _normalize_dialogue(raw_c.get("dialogue"), foil_name)
            if not dlg:
                dlg = fb.get("dialogue") or []
            ch_obj["dialogue"] = dlg
            ch_obj["spoken_text"] = " ".join(t["text"] for t in dlg) or str(raw_c.get("spoken_text") or fb["spoken_text"])
        else:
            spoken = str(raw_c.get("spoken_text") or "").strip()[:1400]
            ch_obj["spoken_text"] = spoken or fb["spoken_text"]
        out_chapters.append(ch_obj)

    return {
        "title": str(parsed.get("title") or fallback["title"]).strip()[:100],
        "headline": str(parsed.get("headline") or fallback["headline"]).strip()[:180],
        "chapters": out_chapters,
        "model_used": model_used,
    }


def _build_summary_md(show_label: str, title: str, headline: str, chapters: List[Dict[str, Any]]) -> str:
    lines = [
        f"<b>{html.escape(show_label)}: {html.escape(title)}</b>",
        f"<i>{html.escape(headline)}</i>",
        "",
    ]
    for ch in chapters:
        lines.append(f"<b>{html.escape(str(ch.get('title') or ''))}</b>")
        for b in (ch.get("bullets") or [])[:3]:
            lines.append(f"• {html.escape(str(b))}")
        lines.append("")
    return "\n".join(lines).strip()


def ensure_show_audio(
    conn: sqlite3.Connection,
    show_id: str,
    edition_date: str,
    *,
    chapter_index: Optional[int] = None,
    force: bool = False,
) -> Tuple[bytes, str, float]:
    """Ensure WAV (and full OGG) audio exists for a broadcast show edition."""
    sid = _validate_show_id(show_id)
    edition = get_show_edition(conn, sid, edition_date)
    if not edition:
        raise ValueError(f"No {sid} edition found for {edition_date}.")
    chapters = edition.get("chapters") or []
    if not chapters:
        raise ValueError(f"{sid} edition has no chapters.")

    _SHOWS_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    cfg = get_metis_config(conn)
    meta = _SHOW_MAP[sid]
    engine = str(cfg.get("tts_engine") or "auto")
    metis_voice = str(cfg.get("tts_voice") or DEFAULT_TTS_VOICE)
    metis_orpheus = str(cfg.get("orpheus_voice") or DEFAULT_ORPHEUS_VOICE)
    orpheus_url = str(cfg.get("orpheus_url") or "")
    base_speed = float(cfg.get("tts_speed") or 1.0)
    speed = max(0.82, min(1.2, base_speed * float(meta.get("tts_speed_mult") or 1.0)))

    foil = _resolve_foil(edition.get("foil_id")) if sid == "roundtable" else None
    used_engine = str(edition.get("audio_engine") or "")

    def _synth_chapter(idx: int) -> bytes:
        nonlocal used_engine
        p = _chapter_wav_path(sid, edition_date, idx)
        if p.is_file() and not force:
            return p.read_bytes()
        ch = chapters[idx]
        dialogue = ch.get("dialogue") if sid == "roundtable" else None
        if isinstance(dialogue, list) and dialogue and foil is not None:
            turn_wavs: List[bytes] = []
            for turn in dialogue:
                txt = str(turn.get("text") or "").strip()
                if not txt:
                    continue
                is_opp = str(turn.get("speaker") or "").lower() == "opponent"
                v_id = foil["kokoro_voice"] if is_opp else metis_voice
                o_id = foil["orpheus_voice"] if is_opp else metis_orpheus
                wav_b, eng = synthesize_metis_speech_with_meta(
                    txt,
                    voice=v_id,
                    speed=speed,
                    engine=engine,
                    orpheus_url=orpheus_url,
                    orpheus_voice=o_id,
                )
                turn_wavs.append(wav_b)
                used_engine = eng
            wav_bytes, _ = _concat_wav_segments(turn_wavs, pause_sec=0.28)
        else:
            text = str(ch.get("spoken_text") or "").strip()
            if not text:
                text = " ".join(ch.get("bullets") or []) or str(ch.get("title") or "")
            wav_bytes, eng = synthesize_metis_speech_with_meta(
                text,
                voice=metis_voice,
                speed=speed,
                engine=engine,
                orpheus_url=orpheus_url,
                orpheus_voice=metis_orpheus,
            )
            used_engine = eng
        p.write_bytes(wav_bytes)
        return wav_bytes

    if chapter_index is not None:
        if chapter_index < 0 or chapter_index >= len(chapters):
            raise ValueError(f"Invalid chapter index {chapter_index}.")
        wav_bytes = _synth_chapter(chapter_index)
        dur = _wav_duration_sec(wav_bytes)
        if used_engine and used_engine != edition.get("audio_engine"):
            conn.execute(
                "UPDATE metis_show_editions SET audio_engine = ?, updated_at = ? "
                "WHERE show_id = ? AND edition_date = ?",
                (used_engine, datetime.now(timezone.utc).isoformat(), sid, edition_date),
            )
            conn.commit()
        return wav_bytes, used_engine or "kokoro", dur

    full_wav_p = _full_wav_path(sid, edition_date)
    full_ogg_p = _full_ogg_path(sid, edition_date)
    if full_wav_p.is_file() and not force:
        wav_bytes = full_wav_p.read_bytes()
        if not full_ogg_p.is_file():
            _convert_wav_to_ogg_opus(full_wav_p, full_ogg_p)
        return wav_bytes, used_engine or "kokoro", float(edition.get("audio_duration_sec") or _wav_duration_sec(wav_bytes))

    wav_parts = [_synth_chapter(i) for i in range(len(chapters))]
    full_bytes, total_dur = _concat_wav_segments(wav_parts, pause_sec=0.45)
    full_wav_p.write_bytes(full_bytes)
    _convert_wav_to_ogg_opus(full_wav_p, full_ogg_p)
    _prune_old_audio(keep_days=14)
    conn.execute(
        "UPDATE metis_show_editions SET audio_duration_sec = ?, audio_engine = ?, updated_at = ? "
        "WHERE show_id = ? AND edition_date = ?",
        (total_dur, used_engine or "kokoro", datetime.now(timezone.utc).isoformat(), sid, edition_date),
    )
    conn.commit()
    return full_bytes, used_engine or "kokoro", total_dur


def deliver_show_to_telegram(
    conn: sqlite3.Connection,
    edition: Dict[str, Any],
    *,
    silent: bool = False,
) -> Dict[str, Any]:
    """Push HTML-escaped broadcast summary and optional OGG voice note to Telegram."""
    cfg = get_metis_config(conn)
    if not cfg.get("telegram_enabled"):
        return {"ok": False, "skipped": "Telegram disabled", "text_sent": False, "voice_sent": False}

    sid = _validate_show_id(str(edition.get("show_id") or ""))
    ed_date = str(edition["edition_date"])
    show_label = _SHOW_MAP[sid]["label"]

    safe_html = _build_summary_md(
        show_label,
        str(edition.get("title") or ""),
        str(edition.get("headline") or ""),
        edition.get("chapters") or [],
    )
    res_txt = send_telegram_push(conn, safe_html, silent=silent, parse_mode="HTML", preformatted_html=True)
    text_sent = bool(res_txt.get("ok"))

    ogg_p = _full_ogg_path(sid, ed_date)
    if not ogg_p.is_file():
        try:
            ensure_show_audio(conn, sid, ed_date, chapter_index=None, force=False)
        except Exception as exc:
            logger.warning("Could not synthesize %s audio for Telegram: %s", sid, exc)

    voice_sent = False
    if ogg_p.is_file():
        caption = f"<b>{html.escape(str(edition.get('title') or show_label))}</b>\n{html.escape(str(edition.get('headline') or ''))}"
        try:
            res_v = send_telegram_voice(
                conn,
                ogg_p.read_bytes(),
                caption=caption,
                duration_sec=int(round(float(edition.get("audio_duration_sec") or 0))),
                silent=True,
                filename=f"metis-{sid}-{ed_date}.ogg",
                preformatted_html=True,
            )
            voice_sent = bool(res_v.get("ok"))
        except Exception as exc:
            logger.warning("Telegram voice note failed for %s: %s", sid, exc)

    conn.execute(
        "UPDATE metis_show_editions SET telegram_text_sent = ?, telegram_voice_sent = ?, updated_at = ? "
        "WHERE show_id = ? AND edition_date = ?",
        (1 if text_sent else 0, 1 if voice_sent else 0, datetime.now(timezone.utc).isoformat(), sid, ed_date),
    )
    conn.commit()
    return {"ok": text_sent or voice_sent, "text_sent": text_sent, "voice_sent": voice_sent}


def generate_show_edition(
    conn: sqlite3.Connection,
    show_id: str,
    *,
    foil_id: Optional[str] = None,
    force: bool = False,
    synthesize_audio: bool = True,
    deliver_telegram: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate (or return cached) edition of Nightcap, Sunday Roundtable, or Weekend Collector's Spin."""
    init_metis_shows_schema(conn)
    sid = _validate_show_id(show_id)
    et_now = _eastern_now(now_utc)
    edition_date = et_now.strftime("%Y-%m-%d")
    resolved_foil_id = _resolve_foil(foil_id)["id"] if sid == "roundtable" else ""

    existing = get_show_edition(conn, sid, edition_date)
    if existing and not force and (sid != "roundtable" or not foil_id or existing.get("foil_id") == resolved_foil_id):
        if synthesize_audio and not existing.get("has_audio"):
            try:
                ensure_show_audio(conn, sid, edition_date, chapter_index=None, force=False)
                existing = get_show_edition(conn, sid, edition_date) or existing
            except Exception as exc:
                logger.warning("%s cached audio build skipped: %s", sid, exc)
        if deliver_telegram and not existing.get("telegram_text_sent"):
            try:
                deliver_show_to_telegram(conn, existing)
                existing = get_show_edition(conn, sid, edition_date) or existing
            except Exception as exc:
                logger.warning("%s Telegram delivery failed: %s", sid, exc)
        return existing

    if sid == "nightcap":
        ctx = _collect_nightcap_context(conn, now_utc=now_utc)
        fallback = _build_fallback_nightcap(ctx)
    elif sid == "roundtable":
        ctx = _collect_roundtable_context(conn, resolved_foil_id, now_utc=now_utc)
        fallback = _build_fallback_roundtable(ctx)
    else:
        ctx = _collect_collector_context(conn, now_utc=now_utc)
        fallback = _build_fallback_collector(ctx)

    gen = fallback
    foil_name = ctx["foil"]["name"] if sid == "roundtable" else ""
    try:
        prompt = _build_show_prompt(sid, ctx)
        api_key = resolve_gemini_api_key(conn)
        try:
            parsed = call_gemini_json(api_key, prompt, temperature=0.65, timeout=30)
            model_used = "gemini"
        except Exception:
            parsed, local_model = call_local_loaded_json(conn, prompt, temperature=0.65, timeout=35)
            model_used = str(local_model or "local")
        gen = _normalize_generated(sid, parsed, fallback, foil_name, model_used)
    except Exception as exc:
        logger.debug("%s LLM synthesis fell back to deterministic builder: %s", sid, exc)

    chapters = gen["chapters"]
    spoken_script = "\n\n".join(str(c.get("spoken_text") or "").strip() for c in chapters if c.get("spoken_text"))
    summary_md = _build_summary_md(_SHOW_MAP[sid]["label"], gen["title"], gen["headline"], chapters)
    sources_meta = {
        "show_id": sid,
        "chapter_count": len(chapters),
        "foil_id": resolved_foil_id,
    }
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO metis_show_editions (
            show_id, edition_date, foil_id, title, headline, summary_md, spoken_script,
            chapters_json, sources_json, model_used, audio_duration_sec, audio_engine,
            telegram_text_sent, telegram_voice_sent, played_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', 0, 0, NULL, ?, ?)
        ON CONFLICT(show_id, edition_date) DO UPDATE SET
            foil_id = excluded.foil_id,
            title = excluded.title,
            headline = excluded.headline,
            summary_md = excluded.summary_md,
            spoken_script = excluded.spoken_script,
            chapters_json = excluded.chapters_json,
            sources_json = excluded.sources_json,
            model_used = excluded.model_used,
            audio_duration_sec = 0,
            audio_engine = '',
            telegram_text_sent = 0,
            telegram_voice_sent = 0,
            played_at = NULL,
            updated_at = excluded.updated_at
        """,
        (
            sid,
            edition_date,
            resolved_foil_id,
            gen["title"],
            gen["headline"],
            summary_md,
            spoken_script,
            json.dumps(chapters, ensure_ascii=False),
            json.dumps(sources_meta, ensure_ascii=False),
            gen["model_used"],
            now_iso,
            now_iso,
        ),
    )
    conn.commit()

    if synthesize_audio:
        try:
            ensure_show_audio(conn, sid, edition_date, chapter_index=None, force=force)
        except Exception as exc:
            logger.warning("%s audio synthesis skipped: %s", sid, exc)

    edition = get_show_edition(conn, sid, edition_date)
    if edition and deliver_telegram:
        try:
            deliver_show_to_telegram(conn, edition)
            edition = get_show_edition(conn, sid, edition_date) or edition
        except Exception as exc:
            logger.warning("%s Telegram delivery failed: %s", sid, exc)

    return edition or {}
