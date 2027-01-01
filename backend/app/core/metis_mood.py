"""Metis Mood Engine — 6 ambient moods, interrupt-budgeted heartbeat & Inner Monologue drops."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import random
import re
import sqlite3
import urllib.parse
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from .alpha_lock import ALPHA_LOCKED_MEMORY_CATEGORIES, is_alpha_unlocked_in_context
from .database import register_schema_initializer
from .llm import call_gemini_json, call_local_loaded_json, resolve_gemini_api_key
from .metis_db import get_metis_config, is_in_quiet_hours, list_memories, save_metis_config
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

VALID_AMBIENT_MOODS = ("lively", "calm", "war_room", "socratic", "radio_dj", "silent")
_MD_CLEAN_RE = re.compile(r"[`*_#>~]+")
_MULTI_SPACE_RE = re.compile(r"\s+")

MOOD_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "lively",
        "label": "Lively",
        "tagline": "YouTube drops, stock moves & live alerts",
        "accent": "cyan",
        "cooldown_minutes": 15,
        "tts_speed_mult": 1.04,
        "auto_speak": True,
    },
    {
        "id": "calm",
        "label": "Calm",
        "tagline": "Context-aware Stoic quotes & memory callbacks",
        "accent": "gold",
        "cooldown_minutes": 35,
        "tts_speed_mult": 0.94,
        "auto_speak": True,
    },
    {
        "id": "war_room",
        "label": "War Room",
        "tagline": "Strict high-signal alerts only",
        "accent": "rose",
        "cooldown_minutes": 5,
        "tts_speed_mult": 1.06,
        "auto_speak": True,
    },
    {
        "id": "socratic",
        "label": "Socratic",
        "tagline": "Devil's-advocate thesis questions",
        "accent": "violet",
        "cooldown_minutes": 35,
        "tts_speed_mult": 0.97,
        "auto_speak": True,
    },
    {
        "id": "radio_dj",
        "label": "Radio DJ",
        "tagline": "Spotify FM host · ducks music every 3 songs",
        "accent": "emerald",
        "cooldown_minutes": 8,
        "tts_speed_mult": 1.03,
        "auto_speak": True,
    },
    {
        "id": "silent",
        "label": "Silent",
        "tagline": "Zero voice — quiet thought ribbon only",
        "accent": "slate",
        "cooldown_minutes": 20,
        "tts_speed_mult": 1.0,
        "auto_speak": False,
    },
]
_MOOD_MAP = {m["id"]: m for m in MOOD_CATALOG}

CALM_QUOTES: List[Dict[str, Any]] = [
    {"id": "q_ma_1", "text": "You have power over your mind, not outside events. Realize this, and you will find strength.", "author": "Marcus Aurelius", "tags": ["red_market", "general"]},
    {"id": "q_ma_2", "text": "The impediment to action advances action. What stands in the way becomes the way.", "author": "Marcus Aurelius", "tags": ["red_market", "afternoon"]},
    {"id": "q_ma_3", "text": "When you arise in the morning, think of what a precious privilege it is to be alive and to think.", "author": "Marcus Aurelius", "tags": ["morning"]},
    {"id": "q_ma_4", "text": "Look back over the past, with its changing empires that rose and fell, and you can foresee the future too.", "author": "Marcus Aurelius", "tags": ["evening", "general"]},
    {"id": "q_ma_5", "text": "Very little is needed to make a happy life; it is all within yourself, in your way of thinking.", "author": "Marcus Aurelius", "tags": ["evening", "green_market"]},
    {"id": "q_ma_6", "text": "Waste no more time arguing about what a good man should be. Be one.", "author": "Marcus Aurelius", "tags": ["morning", "general"]},
    {"id": "q_ma_7", "text": "Dwell on the beauty of life. Watch the stars, and see yourself running with them.", "author": "Marcus Aurelius", "tags": ["evening"]},
    {"id": "q_ma_8", "text": "If it is not right do not do it; if it is not true do not say it.", "author": "Marcus Aurelius", "tags": ["general"]},
    {"id": "q_sen_1", "text": "We suffer more often in imagination than in reality.", "author": "Seneca", "tags": ["red_market", "general"]},
    {"id": "q_sen_2", "text": "Luck is what happens when preparation meets opportunity.", "author": "Seneca", "tags": ["green_market", "morning"]},
    {"id": "q_sen_3", "text": "It is not that we have a short time to live, but that we waste a lot of it.", "author": "Seneca", "tags": ["morning", "afternoon"]},
    {"id": "q_sen_4", "text": "Difficulties strengthen the mind, as labor does the body.", "author": "Seneca", "tags": ["red_market", "afternoon"]},
    {"id": "q_sen_5", "text": "Begin at once to live, and count each separate day as a separate life.", "author": "Seneca", "tags": ["morning"]},
    {"id": "q_sen_6", "text": "True happiness is to enjoy the present, without anxious dependence upon the future.", "author": "Seneca", "tags": ["evening", "green_market"]},
    {"id": "q_sen_7", "text": "If a man knows not to which port he sails, no wind is favorable.", "author": "Seneca", "tags": ["general", "afternoon"]},
    {"id": "q_sen_8", "text": "Silence is a lesson learned through life's many sufferings.", "author": "Seneca", "tags": ["evening"]},
    {"id": "q_ep_1", "text": "Wealth consists not in having great possessions, but in having few wants.", "author": "Epictetus", "tags": ["green_market", "evening"]},
    {"id": "q_ep_2", "text": "It is not things that upset us, but our judgments about things.", "author": "Epictetus", "tags": ["red_market", "general"]},
    {"id": "q_ep_3", "text": "First say to yourself what you would be; and then do what you have to do.", "author": "Epictetus", "tags": ["morning"]},
    {"id": "q_ep_4", "text": "No man is free who is not master of himself.", "author": "Epictetus", "tags": ["general", "red_market"]},
    {"id": "q_ep_5", "text": "Don't explain your philosophy. Embody it.", "author": "Epictetus", "tags": ["afternoon", "general"]},
    {"id": "q_ep_6", "text": "Any person capable of angering you becomes your master.", "author": "Epictetus", "tags": ["red_market"]},
    {"id": "q_her_1", "text": "Character is destiny.", "author": "Heraclitus", "tags": ["general", "evening"]},
    {"id": "q_her_2", "text": "No man ever steps in the same river twice, for it is not the same river and he is not the same man.", "author": "Heraclitus", "tags": ["afternoon", "general"]},
    {"id": "q_her_3", "text": "There is nothing permanent except change.", "author": "Heraclitus", "tags": ["red_market", "green_market"]},
    {"id": "q_her_4", "text": "Day by day, what you choose, what you think, and what you do is who you become.", "author": "Heraclitus", "tags": ["morning", "evening"]},
    {"id": "q_ar_1", "text": "We are what we repeatedly do. Excellence, then, is not an act, but a habit.", "author": "Aristotle", "tags": ["morning", "afternoon"]},
    {"id": "q_ar_2", "text": "Knowing yourself is the beginning of all wisdom.", "author": "Aristotle", "tags": ["evening", "general"]},
    {"id": "q_ar_3", "text": "Patience is bitter, but its fruit is sweet.", "author": "Aristotle", "tags": ["red_market", "afternoon"]},
    {"id": "q_pl_1", "text": "The mind is not a vessel to be filled, but a fire to be kindled.", "author": "Plutarch", "tags": ["morning", "general"]},
    {"id": "q_pl_2", "text": "What we achieve inwardly will change outer reality.", "author": "Plutarch", "tags": ["evening"]},
    {"id": "q_fey_1", "text": "The first principle is that you must not fool yourself, and you are the easiest person to fool.", "author": "Richard Feynman", "tags": ["green_market", "afternoon", "general"]},
    {"id": "q_fey_2", "text": "Study hard what interests you the most in the most undisciplined, irreverent and original manner possible.", "author": "Richard Feynman", "tags": ["morning", "general"]},
    {"id": "q_fey_3", "text": "I would rather have questions that can't be answered than answers that can't be questioned.", "author": "Richard Feynman", "tags": ["evening", "general"]},
    {"id": "q_mun_1", "text": "The big money is not in the buying and the selling, but in the waiting.", "author": "Charlie Munger", "tags": ["red_market", "green_market", "afternoon"]},
    {"id": "q_mun_2", "text": "Invert, always invert.", "author": "Charlie Munger", "tags": ["afternoon", "general"]},
    {"id": "q_mun_3", "text": "It is remarkable how much long-term advantage people like us have gotten by trying to be consistently not stupid.", "author": "Charlie Munger", "tags": ["red_market", "general"]},
    {"id": "q_mun_4", "text": "Spend each day trying to be a little wiser than you were when you woke up.", "author": "Charlie Munger", "tags": ["morning", "evening"]},
    {"id": "q_mus_1", "text": "Do nothing which is of no use.", "author": "Miyamoto Musashi", "tags": ["afternoon", "general"]},
    {"id": "q_mus_2", "text": "Perception is strong and sight weak. In strategy it is important to see distant things as if they were close.", "author": "Miyamoto Musashi", "tags": ["morning", "afternoon"]},
    {"id": "q_mus_3", "text": "Think lightly of yourself and deeply of the world.", "author": "Miyamoto Musashi", "tags": ["evening", "general"]},
    {"id": "q_mus_4", "text": "You can only fight the way you practice.", "author": "Miyamoto Musashi", "tags": ["red_market", "morning"]},
    {"id": "q_buf_1", "text": "The stock market is a device for transferring money from the impatient to the patient.", "author": "Warren Buffett", "tags": ["red_market", "green_market"]},
    {"id": "q_nav_1", "text": "A calm mind, a fit body, and a house full of love. These things cannot be bought.", "author": "Naval Ravikant", "tags": ["evening", "green_market"]},
]


def init_metis_mood_schema(conn: sqlite3.Connection) -> None:
    """Idempotently initialize the Metis ambient mood drops table."""
    from .database import table_exists

    if table_exists(conn, "metis_mood_drops"):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_mood_drops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mood TEXT NOT NULL,
            kind TEXT NOT NULL,
            headline TEXT NOT NULL,
            spoken_text TEXT NOT NULL,
            dedup_key TEXT NOT NULL DEFAULT '',
            action_hash TEXT NOT NULL DEFAULT '',
            debate_hash TEXT NOT NULL DEFAULT '',
            chime_kind TEXT NOT NULL DEFAULT 'calm',
            speak_allowed INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_metis_mood_drops_created ON metis_mood_drops(created_at DESC, id DESC)"
    )
    cols = {
        str(r[1])
        for r in conn.execute("PRAGMA table_info(metis_mood_drops)").fetchall()
    }
    if "thumbnail_url" not in cols:
        conn.execute(
            "ALTER TABLE metis_mood_drops ADD COLUMN thumbnail_url TEXT NOT NULL DEFAULT ''"
        )


register_schema_initializer(init_metis_mood_schema)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _eastern_hour(now_utc: Optional[datetime] = None) -> int:
    eff = now_utc or _now_utc()
    if eff.tzinfo is None:
        eff = eff.replace(tzinfo=timezone.utc)
    try:
        return eff.astimezone(ZoneInfo("America/New_York")).hour
    except Exception:
        return eff.astimezone(timezone(timedelta(hours=-5))).hour


def _clean_text(val: Any, max_chars: int = 240) -> str:
    s = _MD_CLEAN_RE.sub("", str(val or "").strip())
    s = _MULTI_SPACE_RE.sub(" ", s).strip()
    if len(s) > max_chars:
        cut = s.rfind(".", 0, max_chars)
        s = s[: cut + 1] if cut > 40 else s[:max_chars].rstrip() + "..."
    return s


def _safe_table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    from .database import table_exists

    return table_exists(conn, table_name)


def _row_to_drop(row: sqlite3.Row) -> Dict[str, Any]:
    keys = row.keys()
    return {
        "id": int(row["id"]),
        "mood": str(row["mood"] or "calm"),
        "kind": str(row["kind"] or "quote"),
        "headline": str(row["headline"] or ""),
        "spoken_text": str(row["spoken_text"] or ""),
        "dedup_key": str(row["dedup_key"] or ""),
        "action_hash": str(row["action_hash"] or ""),
        "debate_hash": str(row["debate_hash"] or ""),
        "thumbnail_url": str(row["thumbnail_url"] or "") if "thumbnail_url" in keys else "",
        "chime_kind": str(row["chime_kind"] or "calm"),
        "speak_allowed": bool(row["speak_allowed"]),
        "created_at": str(row["created_at"] or ""),
    }


def _parse_iso(iso_str: str) -> Optional[datetime]:
    raw = (iso_str or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _filter_dismissed_nudge_drops(
    conn: sqlite3.Connection,
    drops: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Exclude mood drops referencing dismissed or deleted metis_nudges rows."""
    if not drops:
        return []
    drop_nudge_ids: Dict[int, int] = {}
    for idx, d in enumerate(drops):
        dk = str(d.get("dedup_key") or "")
        raw_id = ""
        if dk.startswith("nudge:"):
            raw_id = dk[6:]
        elif dk.startswith("wr_nudge:"):
            raw_id = dk[9:]
        if raw_id.isdigit():
            drop_nudge_ids[idx] = int(raw_id)
    if not drop_nudge_ids or not _safe_table_exists(conn, "metis_nudges"):
        return drops
    ids = sorted(set(drop_nudge_ids.values()))
    ph = ",".join("?" for _ in ids)
    active_ids = {
        int(r["id"])
        for r in conn.execute(
            f"SELECT id FROM metis_nudges WHERE id IN ({ph}) AND dismissed = 0",
            ids,
        ).fetchall()
    }
    return [
        d
        for idx, d in enumerate(drops)
        if idx not in drop_nudge_ids or drop_nudge_ids[idx] in active_ids
    ]


def get_mood_state(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Return active ambient mood, catalog, latest drop, and recent drops."""
    init_metis_mood_schema(conn)
    cfg = get_metis_config(conn)
    mood = str(cfg.get("ambient_mood") or "calm").strip().lower()
    if mood not in _MOOD_MAP:
        mood = "calm"
    rows = conn.execute(
        "SELECT * FROM metis_mood_drops ORDER BY id DESC LIMIT 24"
    ).fetchall()
    recent = _filter_dismissed_nudge_drops(conn, [_row_to_drop(r) for r in rows])[:8]
    return {
        "mood": mood,
        "catalog": list(MOOD_CATALOG),
        "latest": recent[0] if recent else None,
        "recent": recent,
    }


def select_ambient_mood(conn: sqlite3.Connection, mood: str) -> Dict[str, Any]:
    """Validate and persist Metis's ambient mood."""
    clean = (mood or "").strip().lower()
    if clean not in _MOOD_MAP:
        raise ValueError(
            f"Invalid ambient mood '{mood}'. Expected one of: {', '.join(VALID_AMBIENT_MOODS)}."
        )
    save_metis_config(conn, {"ambient_mood": clean})
    return get_mood_state(conn)


def _insert_drop(
    conn: sqlite3.Connection,
    *,
    mood: str,
    kind: str,
    headline: str,
    spoken_text: str,
    dedup_key: str,
    action_hash: str = "",
    debate_hash: str = "",
    thumbnail_url: str = "",
    chime_kind: str = "calm",
    speak_allowed: bool = True,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    init_metis_mood_schema(conn)
    now_iso = (now_utc or _now_utc()).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_mood_drops (
            mood, kind, headline, spoken_text, dedup_key,
            action_hash, debate_hash, thumbnail_url, chime_kind, speak_allowed, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            mood,
            kind,
            _clean_text(headline, 180),
            _clean_text(spoken_text, 340),
            str(dedup_key or "")[:160],
            str(action_hash or "")[:240],
            str(debate_hash or "")[:600],
            str(thumbnail_url or "")[:300],
            str(chime_kind or "calm")[:40],
            1 if speak_allowed else 0,
            now_iso,
        ),
    )
    # Keep table lean (latest 40 drops)
    conn.execute(
        """
        DELETE FROM metis_mood_drops
        WHERE id NOT IN (
            SELECT id FROM metis_mood_drops ORDER BY id DESC LIMIT 40
        )
        """
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_mood_drops WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return _row_to_drop(row)


def _recent_dedup_keys(conn: sqlite3.Connection, limit: int = 20) -> set[str]:
    rows = conn.execute(
        "SELECT dedup_key FROM metis_mood_drops WHERE dedup_key != '' ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return {str(r[0]) for r in rows if r[0]}


def _pct_pts(raw: Any) -> float:
    """Normalize stocks.change_pct (decimal fraction in live alpha.db vs percentage pts in legacy tests)."""
    val = float(raw)
    return val * 100.0 if abs(val) <= 0.50 else val


def _market_tone(conn: sqlite3.Connection) -> str:
    if is_briefcase_standalone():
        return "general"
    try:
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            if not _safe_table_exists(aconn, "stocks"):
                return "general"
            row = aconn.execute(
                "SELECT AVG(change_pct) FROM stocks WHERE COALESCE(in_watchlist, 0) = 1 AND change_pct IS NOT NULL"
            ).fetchone()
        avg_chg = row[0] if row and row[0] is not None else None
        if avg_chg is None:
            return "general"
        avg_pts = _pct_pts(avg_chg)
        if avg_pts <= -0.45:
            return "red_market"
        if avg_pts >= 0.45:
            return "green_market"
    except Exception:
        pass
    return "general"


def _pick_photo_on_this_day(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    now_utc: datetime,
    rng: Optional[random.Random] = None,
) -> Optional[Dict[str, Any]]:
    """Read-only Photos 'On This Day' callback for Calm mode."""
    if is_alpha_standalone() or is_briefcase_standalone():
        return None
    rand = rng or random
    try:
        from ..apps.photos.db import photos_db_path, resolve_photos_root

        root, _ = resolve_photos_root(conn)
        db_path = photos_db_path(root)
        if not db_path.is_file():
            return None

        eff = now_utc if now_utc.tzinfo is not None else now_utc.replace(tzinfo=timezone.utc)
        try:
            et_now = eff.astimezone(ZoneInfo("America/New_York"))
        except Exception:
            et_now = eff.astimezone(timezone(timedelta(hours=-5)))
        month_day = et_now.strftime("%m-%d")
        cur_year = et_now.year

        pconn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        pconn.row_factory = sqlite3.Row
        try:
            rows = pconn.execute(
                """
                SELECT id, filename, captured_at, captured_date, location_label,
                       ai_caption, ai_scene, favorite, rating, thumb_version
                FROM photos
                WHERE trashed = 0 AND month_day = ?
                ORDER BY favorite DESC, rating DESC, captured_at ASC
                LIMIT 30
                """,
                (month_day,),
            ).fetchall()
        finally:
            pconn.close()

        if not rows:
            return None

        def _row_year(r: sqlite3.Row) -> int:
            raw_d = str(r["captured_date"] or r["captured_at"] or "")
            try:
                return int(raw_d[:4])
            except Exception:
                return cur_year

        prior_rows = [r for r in rows if _row_year(r) < cur_year]
        pool = prior_rows if prior_rows else list(rows)
        unseen = [r for r in pool if f"photo_otd:{int(r['id'])}" not in recent_keys]
        if not unseen:
            return None

        pick = rand.choice(unseen[:8])
        pid = int(pick["id"])
        yr = _row_year(pick)
        thumb_ver = int(pick["thumb_version"] or 1)
        caption = _clean_text(pick["ai_caption"] or "", 110)
        loc = _clean_text(pick["location_label"] or "", 60)
        scene = _clean_text(pick["ai_scene"] or "", 60)
        fname = _clean_text(re.sub(r"[_-]+", " ", str(pick["filename"] or "")).rsplit(".", 1)[0], 60)
        desc = caption or loc or scene or fname or "a favorite photo"
        if loc and caption and loc.lower() not in caption.lower():
            desc = f"{caption} ({loc})"

        return {
            "kind": "photo_memory",
            "headline": f"On This Day ({yr}): {desc}",
            "spoken_text": f"A quiet memory from this day in {yr}: {desc}.",
            "dedup_key": f"photo_otd:{pid}",
            "action_hash": "#/photos/timeline",
            "debate_hash": "",
            "thumbnail_url": f"/api/photos/items/{pid}/thumb?size=sm&v={thumb_ver}",
            "chime_kind": "mood_calm",
        }
    except Exception:
        return None


def _pick_calm_drop(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    alpha_unlocked: bool,
    now_utc: datetime,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    rand = rng or random
    # ~25% chance for a Photos "On This Day" callback in Calm mode
    if rand.random() < 0.25:
        otd = _pick_photo_on_this_day(conn, recent_keys=recent_keys, now_utc=now_utc, rng=rand)
        if otd:
            return otd
    # ~25% chance for a subtle memory callback when memories exist
    try:
        mems = list_memories(conn, status="active", limit=20)
        if not alpha_unlocked:
            mems = [m for m in mems if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]
        unused_mems = [m for m in mems if f"mem:{m.get('id')}" not in recent_keys]
        if unused_mems and rand.random() < 0.25:
            mem = rand.choice(unused_mems)
            m_title = _clean_text(mem.get("title") or "your note", 90)
            m_body = _clean_text(mem.get("content") or "", 150)
            return {
                "kind": "memory",
                "headline": f"Remembering: {m_title}",
                "spoken_text": f"A quiet note from your memory: {m_title}. {m_body}",
                "dedup_key": f"mem:{mem.get('id')}",
                "action_hash": "#/metis?tab=memory",
                "debate_hash": "",
                "chime_kind": "mood_calm",
            }
    except Exception:
        pass

    tone = _market_tone(conn)
    et_h = _eastern_hour(now_utc)
    tod = "morning" if et_h < 12 else ("afternoon" if et_h < 17 else "evening")

    preferred = [
        q for q in CALM_QUOTES
        if f"quote:{q['id']}" not in recent_keys and (tone in q["tags"] or tod in q["tags"])
    ]
    if not preferred:
        preferred = [q for q in CALM_QUOTES if f"quote:{q['id']}" not in recent_keys]
    if not preferred:
        preferred = list(CALM_QUOTES)

    q = rand.choice(preferred)
    return {
        "kind": "quote",
        "headline": f'"{q["text"]}" — {q["author"]}',
        "spoken_text": f'{q["author"]} once said: {q["text"]}',
        "dedup_key": f"quote:{q['id']}",
        "action_hash": "",
        "debate_hash": "",
        "chime_kind": "mood_calm",
    }


def _find_latest_youtube(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    allow_seen: bool = False,
) -> Optional[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _safe_table_exists(aconn, "youtube_analyses"):
                    yt_rows = aconn.execute(
                        """
                        SELECT video_id, title, channel_name, stance, summary, analyzed_at
                        FROM youtube_analyses
                        ORDER BY analyzed_at DESC
                        LIMIT 6
                        """
                    ).fetchall()
                else:
                    yt_rows = []
            for r in yt_rows:
                vid = str(r["video_id"] or "")
                dk = f"yt:{vid}"
                if not vid or (not allow_seen and dk in recent_keys):
                    continue
                candidates.append(
                    {
                        "source": "youtube_alpha",
                        "video_id": vid,
                        "title": str(r["title"] or "").strip(),
                        "channel": str(r["channel_name"] or "YouTube").strip(),
                        "stance": str(r["stance"] or "").strip(),
                        "summary": str(r["summary"] or "").strip(),
                        "ts": str(r["analyzed_at"] or ""),
                        "action_hash": f"#/reel/watch/{vid}" if (not is_alpha_standalone() and not is_briefcase_standalone()) else "#/youtube",
                        "dedup_key": dk,
                    }
                )
        except Exception:
            pass
    if not is_alpha_standalone() and _safe_table_exists(conn, "sitroom_video_cache"):
        try:
            for r in conn.execute(
                """
                SELECT video_id, title, channel_name, analyzed_at
                FROM sitroom_video_cache
                ORDER BY analyzed_at DESC
                LIMIT 6
                """
            ).fetchall():
                vid = str(r["video_id"] or "")
                dk = f"yt:{vid}"
                if not vid or (not allow_seen and dk in recent_keys):
                    continue
                candidates.append(
                    {
                        "source": "youtube_briefcase",
                        "video_id": vid,
                        "title": str(r["title"] or "").strip(),
                        "channel": str(r["channel_name"] or "Intel Video").strip(),
                        "stance": "",
                        "summary": "",
                        "ts": str(r["analyzed_at"] or ""),
                        "action_hash": f"#/reel/watch/{vid}" if (not is_alpha_standalone() and not is_briefcase_standalone()) else "#/sitroom/video",
                        "dedup_key": dk,
                    }
                )
        except Exception:
            pass
    if not candidates:
        return None
    candidates.sort(key=lambda x: x["ts"], reverse=True)
    return candidates[0]


def _find_stock_mover(
    conn: sqlite3.Connection,
    *,
    min_abs_pct: float,
    alpha_unlocked: bool,
    recent_keys: set[str],
    allow_seen: bool = False,
) -> Optional[Dict[str, Any]]:
    if is_briefcase_standalone():
        return None
    try:
        from ..apps.stocks.db import alpha_conn_for

        rows: List[Dict[str, Any]] = []
        with alpha_conn_for(conn) as aconn:
            if not _safe_table_exists(aconn, "stocks"):
                return None
            if alpha_unlocked and _safe_table_exists(aconn, "portfolio_holdings"):
                for r in aconn.execute(
                    """
                    SELECT s.symbol, s.name, s.price, s.change_pct, 1 AS is_holding
                    FROM portfolio_holdings h
                    JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
                    WHERE h.shares > 0 AND s.change_pct IS NOT NULL
                    ORDER BY ABS(s.change_pct) DESC
                    LIMIT 12
                    """
                ).fetchall():
                    d = dict(r)
                    if abs(_pct_pts(d["change_pct"])) >= min_abs_pct:
                        d["change_pct"] = _pct_pts(d["change_pct"])
                        rows.append(d)
            for r in aconn.execute(
                """
                SELECT symbol, name, price, change_pct, 0 AS is_holding
                FROM stocks
                WHERE COALESCE(is_benchmark, 0) = 0 AND COALESCE(in_watchlist, 0) = 1
                  AND change_pct IS NOT NULL
                ORDER BY ABS(change_pct) DESC
                LIMIT 16
                """
            ).fetchall():
                d = dict(r)
                if abs(_pct_pts(d["change_pct"])) >= min_abs_pct:
                    d["change_pct"] = _pct_pts(d["change_pct"])
                    rows.append(d)

        for d in rows:
            sym = str(d.get("symbol") or "").upper()
            dk = f"stk:{sym}"
            if not sym or (not allow_seen and dk in recent_keys):
                continue
            return d
    except Exception:
        pass
    return None


def _last_mood_drop_kinds(conn: sqlite3.Connection, mood: str, limit: int = 2) -> List[str]:
    if not _safe_table_exists(conn, "metis_mood_drops"):
        return []
    try:
        rows = conn.execute(
            "SELECT kind FROM metis_mood_drops WHERE mood = ? ORDER BY id DESC LIMIT ?",
            (mood, int(limit)),
        ).fetchall()
        return [str(r["kind"] or "") for r in rows]
    except Exception:
        return []


def _build_lively_youtube_drop(yt: Dict[str, Any]) -> Dict[str, Any]:
    ch = _clean_text(yt["channel"], 45)
    ti = _clean_text(yt["title"], 90)
    stance_bit = f" ({yt['stance']})" if yt.get("stance") else ""
    return {
        "kind": "youtube",
        "headline": f"New from {ch}: {ti}",
        "spoken_text": f"New upload just landed from {ch}{stance_bit}: {ti}.",
        "dedup_key": yt["dedup_key"],
        "action_hash": yt["action_hash"],
        "debate_hash": "",
        "chime_kind": "mood_lively",
    }


def _build_lively_mover_drop(mv: Dict[str, Any]) -> Dict[str, Any]:
    sym = str(mv["symbol"]).upper()
    chg = float(mv["change_pct"])
    direction = "up" if chg >= 0 else "down"
    label = "holding" if mv.get("is_holding") else "watchlist name"
    headline = f"{sym} is {direction} {abs(chg):.1f}% (${float(mv['price']):.2f})"
    debate_hash = (
        f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(sym)}"
        f"&name={urllib.parse.quote(str(mv.get('name') or sym))}"
        f"&topic={urllib.parse.quote(headline)}"
    )
    return {
        "kind": "stock_move",
        "headline": headline,
        "spoken_text": f"Heads up — {label} {sym} is moving {direction} {abs(chg):.1f} percent at {float(mv['price']):.2f}.",
        "dedup_key": f"stk:{sym}",
        "action_hash": f"#/stock/{sym}",
        "debate_hash": debate_hash,
        "chime_kind": "mood_lively",
    }


def _pick_lively_drop(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    alpha_unlocked: bool,
    force: bool,
) -> Optional[Dict[str, Any]]:
    # 1. Fresh high-signal unread nudges (Briefcase / Sports / Alpha) take top priority
    if _safe_table_exists(conn, "metis_nudges"):
        allowed_cats = ("sitroom_homeland", "sitroom_odds_shock", "sitroom_watch", "sitroom_flashpoint", "sports_live")
        if alpha_unlocked:
            allowed_cats = (*allowed_cats, "prebuy", "news_pulse", "holding_guard", "holding_video", "bargain_radar")
        ph = ",".join("?" for _ in allowed_cats)
        try:
            rows = conn.execute(
                f"""
                SELECT id, category, title, body, action_hash
                FROM metis_nudges
                WHERE dismissed = 0 AND read = 0 AND category IN ({ph})
                ORDER BY id DESC LIMIT 10
                """,
                allowed_cats,
            ).fetchall()
            for r in rows:
                dk = f"nudge:{r['id']}"
                if dk in recent_keys:
                    continue
                ti = _clean_text(r["title"], 90)
                return {
                    "kind": str(r["category"]),
                    "headline": ti,
                    "spoken_text": f"Quick pulse update: {ti}.",
                    "dedup_key": dk,
                    "action_hash": str(r["action_hash"] or ""),
                    "debate_hash": "",
                    "chime_kind": "mood_lively",
                }
        except Exception:
            pass

    # 2. Rotate between active stock movers and YouTube uploads so YouTube never starves the tape
    recent_kinds = _last_mood_drop_kinds(conn, "lively", limit=2)
    last_was_youtube = bool(recent_kinds and recent_kinds[0] == "youtube")

    if last_was_youtube:
        mv = _find_stock_mover(
            conn,
            min_abs_pct=2.0,
            alpha_unlocked=alpha_unlocked,
            recent_keys=recent_keys,
            allow_seen=False,
        )
        if mv:
            return _build_lively_mover_drop(mv)
        if (
            not force
            and len(recent_kinds) >= 2
            and recent_kinds[0] == "youtube"
            and recent_kinds[1] == "youtube"
        ):
            return None
        yt = _find_latest_youtube(conn, recent_keys=recent_keys, allow_seen=False)
        if yt:
            return _build_lively_youtube_drop(yt)
    else:
        yt = _find_latest_youtube(conn, recent_keys=recent_keys, allow_seen=False)
        if yt:
            return _build_lively_youtube_drop(yt)
        mv = _find_stock_mover(
            conn,
            min_abs_pct=2.5,
            alpha_unlocked=alpha_unlocked,
            recent_keys=recent_keys,
            allow_seen=False,
        )
        if mv:
            return _build_lively_mover_drop(mv)

    if not force:
        return None

    # Force fallback: show freshest YouTube or top active mover (even if seen earlier)
    yt_any = _find_latest_youtube(conn, recent_keys=recent_keys, allow_seen=True)
    if yt_any:
        ch = _clean_text(yt_any["channel"], 45)
        ti = _clean_text(yt_any["title"], 90)
        return {
            "kind": "youtube",
            "headline": f"Latest from {ch}: {ti}",
            "spoken_text": f"Fresh on your radar from {ch}: {ti}.",
            "dedup_key": yt_any["dedup_key"],
            "action_hash": yt_any["action_hash"],
            "debate_hash": "",
            "chime_kind": "mood_lively",
        }
    mv_any = _find_stock_mover(conn, min_abs_pct=0.0, alpha_unlocked=alpha_unlocked, recent_keys=recent_keys, allow_seen=True)
    if mv_any:
        sym = str(mv_any["symbol"]).upper()
        chg = float(mv_any["change_pct"])
        direction = "up" if chg >= 0 else "down"
        headline = f"{sym} {direction} {abs(chg):.1f}% (${float(mv_any['price']):.2f})"
        return {
            "kind": "stock_move",
            "headline": headline,
            "spoken_text": f"Tape check: {sym} is {direction} {abs(chg):.1f} percent right now.",
            "dedup_key": f"stk:{sym}",
            "action_hash": f"#/stock/{sym}",
            "debate_hash": (
                f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(sym)}"
                f"&topic={urllib.parse.quote(headline)}"
            ),
            "chime_kind": "mood_lively",
        }
    return {
        "kind": "pulse",
        "headline": "Feeds quiet — standing by on YouTube, tape & SitRoom.",
        "spoken_text": "All quiet across YouTube and the tape right now. I'll ping you as soon as something drops.",
        "dedup_key": "lively:quiet",
        "action_hash": "",
        "debate_hash": "",
        "chime_kind": "mood_lively",
    }


def _pick_war_room_drop(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    alpha_unlocked: bool,
    force: bool,
) -> Optional[Dict[str, Any]]:
    # 1. Critical / high unread SitRoom alert
    if _safe_table_exists(conn, "metis_nudges"):
        try:
            rows = conn.execute(
                """
                SELECT id, category, severity, title, action_hash
                FROM metis_nudges
                WHERE dismissed = 0 AND read = 0 AND severity IN ('critical', 'high')
                  AND category IN ('sitroom_homeland', 'sitroom_watch', 'sitroom_flashpoint', 'sitroom_odds_shock')
                ORDER BY id DESC LIMIT 5
                """
            ).fetchall()
            for r in rows:
                dk = f"wr_nudge:{r['id']}"
                if dk in recent_keys:
                    continue
                ti = _clean_text(r["title"], 96)
                headline = f"ALERT: {ti}"
                return {
                    "kind": "critical_alert",
                    "headline": headline,
                    "spoken_text": f"War Room alert: {ti}.",
                    "dedup_key": dk,
                    "action_hash": str(r["action_hash"] or "#/sitroom/desk"),
                    "debate_hash": f"#/metis?tab=debate&mode=briefcase&topic={urllib.parse.quote(ti)}",
                    "chime_kind": "mood_war_room",
                }
        except Exception:
            pass

    # 2. Pre-Buy target hit (only when Alpha unlocked)
    if alpha_unlocked and not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _safe_table_exists(aconn, "prebuy_items") and _safe_table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT p.symbol, p.target_entry, s.price, s.name
                        FROM prebuy_items p
                        JOIN stocks s ON UPPER(s.symbol) = UPPER(p.symbol)
                        WHERE p.target_entry IS NOT NULL AND s.price IS NOT NULL AND s.price <= p.target_entry
                        ORDER BY (p.target_entry - s.price) DESC
                        LIMIT 5
                        """
                    ).fetchall()
                else:
                    rows = []
            for r in rows:
                sym = str(r["symbol"]).upper()
                dk = f"wr_pb:{sym}"
                if dk in recent_keys:
                    continue
                headline = f"PRE-BUY ZONE: {sym} at ${float(r['price']):.2f} (target ${float(r['target_entry']):.2f})"
                return {
                    "kind": "prebuy_hit",
                    "headline": headline,
                    "spoken_text": f"War Room alert. {sym} entered your Pre-Buy zone at {float(r['price']):.2f}, below your target of {float(r['target_entry']):.2f}.",
                    "dedup_key": dk,
                    "action_hash": f"#/stock/{sym}",
                    "debate_hash": (
                        f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(sym)}"
                        f"&topic={urllib.parse.quote(headline)}"
                    ),
                    "chime_kind": "mood_war_room",
                }
        except Exception:
            pass

    # 3. Sharp mover (>= 4.5%)
    mv = _find_stock_mover(conn, min_abs_pct=4.5, alpha_unlocked=alpha_unlocked, recent_keys=recent_keys, allow_seen=False)
    if mv:
        sym = str(mv["symbol"]).upper()
        chg = float(mv["change_pct"])
        direction = "up" if chg >= 0 else "down"
        headline = f"SHARP MOVE: {sym} {direction} {abs(chg):.1f}%"
        return {
            "kind": "sharp_move",
            "headline": headline,
            "spoken_text": f"War Room tape alert. {sym} is {direction} {abs(chg):.1f} percent.",
            "dedup_key": f"wr_stk:{sym}",
            "action_hash": f"#/stock/{sym}",
            "debate_hash": (
                f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(sym)}"
                f"&topic={urllib.parse.quote(headline)}"
            ),
            "chime_kind": "mood_war_room",
        }

    if not force:
        return None
    return {
        "kind": "all_clear",
        "headline": "War Room all clear — no critical thresholds breached.",
        "spoken_text": "War Room status: all clear. No critical alerts or sharp threshold breaches right now.",
        "dedup_key": "wr:clear",
        "action_hash": "",
        "debate_hash": "",
        "chime_kind": "mood_war_room",
    }


def _pick_socratic_drop(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    alpha_unlocked: bool,
) -> Dict[str, Any]:
    target: Optional[Dict[str, Any]] = None

    # Gather stock candidates (holdings first if Alpha unlocked)
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            stock_rows: List[Dict[str, Any]] = []
            with alpha_conn_for(conn) as aconn:
                if _safe_table_exists(aconn, "stocks"):
                    if alpha_unlocked and _safe_table_exists(aconn, "portfolio_holdings"):
                        for r in aconn.execute(
                            """
                            SELECT s.symbol, s.name, s.price, s.pe_fwd, s.change_pct, s.composite_score, 1 AS is_holding
                            FROM portfolio_holdings h
                            JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
                            WHERE h.shares > 0
                            LIMIT 6
                            """
                        ).fetchall():
                            stock_rows.append(dict(r))
                    for r in aconn.execute(
                        """
                        SELECT symbol, name, price, pe_fwd, change_pct, composite_score, 0 AS is_holding
                        FROM stocks
                        WHERE COALESCE(is_benchmark, 0) = 0 AND COALESCE(in_watchlist, 0) = 1
                        ORDER BY COALESCE(composite_score, 0) DESC
                        LIMIT 6
                        """
                    ).fetchall():
                        stock_rows.append(dict(r))
            for d in stock_rows:
                sym = str(d.get("symbol") or "").upper()
                if sym and f"soc_stk:{sym}" not in recent_keys:
                    target = {"type": "stock", **d}
                    break
        except Exception:
            pass

    # Fallback or alternate with Briefcase theater
    if not target and not is_alpha_standalone() and _safe_table_exists(conn, "sitroom_sitrep_cache"):
        try:
            for r in conn.execute(
                """
                SELECT theater, payload_json FROM sitroom_sitrep_cache
                WHERE theater NOT IN ('global', 'pdb_global')
                ORDER BY generated_at DESC LIMIT 6
                """
            ).fetchall():
                th = str(r["theater"] or "")
                if th and f"soc_th:{th}" not in recent_keys:
                    try:
                        p = json.loads(r["payload_json"] or "{}")
                    except Exception:
                        p = {}
                    target = {
                        "type": "briefcase",
                        "theater": th,
                        "name": str(p.get("theater_name") or th.replace("_", " ").title()),
                        "headline": str(p.get("headline") or ""),
                    }
                    break
        except Exception:
            pass

    if not target:
        return {
            "kind": "socratic_question",
            "headline": "What belief in your portfolio or worldview are you least willing to stress-test today?",
            "spoken_text": "Quick Socratic check: what belief are you least willing to stress-test today?",
            "dedup_key": "soc:general",
            "action_hash": "#/metis?tab=debate",
            "debate_hash": "#/metis?tab=debate&mode=open&topic=" + urllib.parse.quote("Stress-test my highest-conviction thesis today"),
            "chime_kind": "mood_socratic",
        }

    if target["type"] == "stock":
        sym = str(target["symbol"]).upper()
        name = str(target.get("name") or sym)
        fallback_q = f"What single risk in {sym}'s next earnings report would actually make you change your mind?"
        prompt_ctx = f"Stock: {sym} ({name}), price={target.get('price')}, fwd P/E={target.get('pe_fwd')}, score={target.get('composite_score')}"
        dk = f"soc_stk:{sym}"
        action_hash = f"#/stock/{sym}"
        debate_base = f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(sym)}&name={urllib.parse.quote(name)}"
    else:
        th = str(target["theater"])
        name = str(target["name"])
        fallback_q = f"In {name}, what is the consensus assumption everyone might have backward right now?"
        prompt_ctx = f"Geopolitical Theater: {name} — headline: {target.get('headline')}"
        dk = f"soc_th:{th}"
        action_hash = "#/sitroom/theaters"
        debate_base = f"#/metis?tab=debate&mode=briefcase&theater={urllib.parse.quote(th)}&name={urllib.parse.quote(name)}"

    question = fallback_q
    try:
        llm_prompt = (
            "You are Metis in Socratic mood. Write ONE sharp, intriguing devil's-advocate question (<= 26 words, "
            "plain spoken English, zero markdown) to gently challenge David's thinking on this item:\n"
            f"{prompt_ctx}\n\n"
            'Return STRICT JSON: {"question": "<single crisp question>"}'
        )
        api_key = resolve_gemini_api_key(conn)
        try:
            parsed = call_gemini_json(api_key, llm_prompt, temperature=0.65, timeout=25)
        except Exception:
            parsed, _ = call_local_loaded_json(conn, llm_prompt, temperature=0.65, timeout=25)
        cand = _clean_text(parsed.get("question") or "", 180)
        if cand and "?" in cand:
            question = cand
    except Exception as exc:
        logger.debug("Socratic LLM fallback used: %s", exc)

    debate_hash = f"{debate_base}&topic={urllib.parse.quote(question)}"

    return {
        "kind": "socratic_question",
        "headline": question,
        "spoken_text": question,
        "dedup_key": dk,
        "action_hash": action_hash,
        "debate_hash": debate_hash,
        "chime_kind": "mood_socratic",
    }


def _eastern_time_label(now_utc: Optional[datetime] = None) -> str:
    eff = now_utc or _now_utc()
    if eff.tzinfo is None:
        eff = eff.replace(tzinfo=timezone.utc)
    try:
        local = eff.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        local = eff.astimezone(timezone(timedelta(hours=-5)))
    return local.strftime("%I:%M %p ET").lstrip("0")


def _pick_radio_dj_drop(
    conn: sqlite3.Connection,
    *,
    recent_keys: set[str],
    alpha_unlocked: bool,
    now_utc: datetime,
    track_hint: Optional[Dict[str, Any]] = None,
    force: bool = False,
) -> Optional[Dict[str, Any]]:
    """Build a crisp ~12s FM radio DJ break between Spotify songs."""
    track_name = ""
    artists = ""
    album_name = ""

    if isinstance(track_hint, dict):
        track_name = _clean_text(track_hint.get("name") or "", 100)
        artists = _clean_text(track_hint.get("artists") or "", 100)
        album_name = _clean_text(track_hint.get("album") or track_hint.get("album_name") or "", 100)

    if not track_name:
        try:
            from .spotify_client import fetch_player_state

            player = fetch_player_state(force=False)
            item = player.get("item") if isinstance(player, dict) else None
            is_playing = bool(player.get("is_playing")) if isinstance(player, dict) else False
            if isinstance(item, dict) and (is_playing or force):
                track_name = _clean_text(item.get("name") or "", 100)
                artists = _clean_text(item.get("artists") or "", 100)
                album_name = _clean_text(item.get("album_name") or "", 100)
        except Exception as exc:
            logger.debug("Radio DJ Spotify lookup failed: %s", exc)

    if not track_name and not force:
        return None

    time_label = _eastern_time_label(now_utc)
    weather_bit = ""
    try:
        from .desk_weather import get_desk_weather

        w = get_desk_weather(auto_location=True, force=False)
        if w is not None:
            temp_f = getattr(w, "temp_f", None)
            cond = getattr(w, "condition", "")
            loc = getattr(w, "location_label", "")
            if isinstance(w, dict):
                temp_f = w.get("temp_f")
                cond = w.get("condition") or ""
                loc = w.get("location_label") or ""
            if temp_f is not None:
                loc_clean = _clean_text(loc.split(",")[0] if loc else "", 32)
                cond_clean = _clean_text(cond, 32)
                where = f" in {loc_clean}" if loc_clean else ""
                weather_bit = f"{round(float(temp_f))}°F and {cond_clean.lower()}{where}" if cond_clean else f"{round(float(temp_f))}°F{where}"
    except Exception as exc:
        logger.debug("Radio DJ weather lookup failed: %s", exc)

    # Optional single highlight: YouTube or stock mover (>= 2.0%), respecting Alpha lock
    highlight_text = ""
    action_hash = ""
    debate_hash = ""
    mv = _find_stock_mover(
        conn,
        min_abs_pct=2.0,
        alpha_unlocked=alpha_unlocked,
        recent_keys=recent_keys,
        allow_seen=True,
    )
    yt = _find_latest_youtube(conn, recent_keys=recent_keys, allow_seen=True)
    if yt and (not mv or (f"dj_yt:{yt['video_id']}" not in recent_keys)):
        ch = _clean_text(yt["channel"], 40)
        ti = _clean_text(yt["title"], 75)
        highlight_text = f"Fresh YouTube drop from {ch}: {ti}."
        action_hash = str(yt.get("action_hash") or "")
    elif mv:
        sym = str(mv["symbol"]).upper()
        chg = float(mv["change_pct"])
        direction = "up" if chg >= 0 else "down"
        highlight_text = f"On the tape, {sym} is {direction} {abs(chg):.1f} percent."
        action_hash = f"#/stock/{sym}"
        debate_headline = f"{sym} {direction} {abs(chg):.1f}% (${float(mv['price']):.2f})"
        debate_hash = (
            f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(sym)}"
            f"&name={urllib.parse.quote(str(mv.get('name') or sym))}"
            f"&topic={urllib.parse.quote(debate_headline)}"
        )

    track_desc = f"{track_name} by {artists}" if artists else (track_name or "your Observatory playlist")
    if album_name and track_name:
        track_desc = f"{track_desc} (album: {album_name})"

    fallback_headline = f"On air · {track_name} — {artists}" if (track_name and artists) else (
        f"On air · {track_name}" if track_name else f"Observatory FM · {time_label}"
    )
    weather_spoken = f", currently {weather_bit}" if weather_bit else ""
    hl_spoken = f" {highlight_text}" if highlight_text else ""
    fallback_spoken = (
        f"You're tuned to Observatory FM. That's {track_name}"
        + (f" from {artists}" if artists else "")
        + f". It's {time_label}{weather_spoken}.{hl_spoken} Back to the music."
    ) if track_name else (
        f"You're tuned to Observatory FM. It's {time_label}{weather_spoken}.{hl_spoken} Spinning on when you hit play."
    )

    headline = fallback_headline
    spoken_text = fallback_spoken
    try:
        ctx_lines = [
            f"Now playing: {track_desc}",
            f"Local time: {time_label}",
        ]
        if weather_bit:
            ctx_lines.append(f"Weather: {weather_bit}")
        if highlight_text:
            ctx_lines.append(f"Highlight: {highlight_text}")
        llm_prompt = (
            "You are Metis hosting a warm, ultra-crisp late-night FM radio station called Observatory FM.\n"
            "Write a ~12-second between-song radio break mentioning the song (with one light music detail or vibe if known), "
            "the time/weather if provided, and optionally the highlight. End by smoothly tossing back to the music.\n"
            "Context:\n" + "\n".join(ctx_lines) + "\n\n"
            "Rules: 28 to 48 natural spoken words, zero markdown, zero emojis, zero hashtags.\n"
            'Return STRICT JSON: {"headline": "<=100 chars>", "spoken_text": "<28-48 words>"}'
        )
        api_key = resolve_gemini_api_key(conn)
        try:
            parsed = call_gemini_json(api_key, llm_prompt, temperature=0.72, timeout=20)
        except Exception:
            parsed, _ = call_local_loaded_json(conn, llm_prompt, temperature=0.72, timeout=20)
        cand_h = _clean_text(parsed.get("headline") or "", 100)
        cand_s = _clean_text(parsed.get("spoken_text") or "", 320)
        if cand_s and len(cand_s.split()) >= 10:
            spoken_text = cand_s
            headline = cand_h or fallback_headline
    except Exception as exc:
        logger.debug("Radio DJ LLM fallback used: %s", exc)

    dedup_slug = re.sub(r"[^a-z0-9]+", "-", f"{track_name}-{artists}".lower()).strip("-")[:60] or time_label.replace(" ", "")
    return {
        "kind": "radio_dj",
        "headline": headline,
        "spoken_text": spoken_text,
        "dedup_key": f"dj:{dedup_slug}",
        "action_hash": action_hash,
        "debate_hash": debate_hash,
        "chime_kind": "mood_radio_dj",
    }


def evaluate_mood_heartbeat(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    mood_override: Optional[str] = None,
    track_hint: Optional[Dict[str, Any]] = None,
    now_utc: Optional[datetime] = None,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    """Evaluate one ambient heartbeat tick respecting interrupt budget, Quiet Hours & Alpha lock."""
    init_metis_mood_schema(conn)
    eff_now = now_utc or _now_utc()
    cfg = get_metis_config(conn)
    mood = (mood_override or cfg.get("ambient_mood") or "calm").strip().lower()
    if mood not in _MOOD_MAP:
        mood = "calm"
    meta = _MOOD_MAP[mood]
    cooldown_sec = int(meta["cooldown_minutes"]) * 60
    alpha_unlocked = bool(is_alpha_unlocked_in_context())
    quiet = is_in_quiet_hours(cfg, eff_now)

    if not force:
        last_row = conn.execute(
            "SELECT created_at FROM metis_mood_drops WHERE mood = ? ORDER BY id DESC LIMIT 1",
            (mood,),
        ).fetchone()
        if last_row and last_row[0]:
            last_dt = _parse_iso(str(last_row[0]))
            if last_dt is not None:
                elapsed = (eff_now - last_dt).total_seconds()
                if elapsed < cooldown_sec:
                    return {
                        "dropped": False,
                        "reason": "cooldown",
                        "next_eligible_sec": int(max(1, cooldown_sec - elapsed)),
                        **get_mood_state(conn),
                    }

    recent_keys = _recent_dedup_keys(conn, limit=20)
    candidate: Optional[Dict[str, Any]] = None

    if mood == "calm":
        candidate = _pick_calm_drop(conn, recent_keys=recent_keys, alpha_unlocked=alpha_unlocked, now_utc=eff_now, rng=rng)
    elif mood == "lively":
        candidate = _pick_lively_drop(conn, recent_keys=recent_keys, alpha_unlocked=alpha_unlocked, force=force)
    elif mood == "war_room":
        candidate = _pick_war_room_drop(conn, recent_keys=recent_keys, alpha_unlocked=alpha_unlocked, force=force)
    elif mood == "socratic":
        candidate = _pick_socratic_drop(conn, recent_keys=recent_keys, alpha_unlocked=alpha_unlocked)
    elif mood == "radio_dj":
        candidate = _pick_radio_dj_drop(
            conn,
            recent_keys=recent_keys,
            alpha_unlocked=alpha_unlocked,
            now_utc=eff_now,
            track_hint=track_hint,
            force=force,
        )
    else:  # silent
        candidate = _pick_lively_drop(conn, recent_keys=recent_keys, alpha_unlocked=alpha_unlocked, force=False)
        if not candidate:
            candidate = _pick_calm_drop(conn, recent_keys=recent_keys, alpha_unlocked=alpha_unlocked, now_utc=eff_now, rng=rng)
        candidate["chime_kind"] = "none"

    if not candidate:
        return {
            "dropped": False,
            "reason": "all_clear",
            "next_eligible_sec": 0,
            **get_mood_state(conn),
        }

    speak_allowed = bool(meta["auto_speak"]) and (not quiet or force)
    if mood == "silent":
        speak_allowed = False

    drop = _insert_drop(
        conn,
        mood=mood,
        kind=candidate["kind"],
        headline=candidate["headline"],
        spoken_text=candidate["spoken_text"],
        dedup_key=candidate["dedup_key"],
        action_hash=candidate.get("action_hash") or "",
        debate_hash=candidate.get("debate_hash") or "",
        thumbnail_url=str(candidate.get("thumbnail_url") or ""),
        chime_kind=candidate.get("chime_kind") or "calm",
        speak_allowed=speak_allowed,
        now_utc=eff_now,
    )
    return {
        "dropped": True,
        "drop": drop,
        "reason": "ok",
        **get_mood_state(conn),
    }
