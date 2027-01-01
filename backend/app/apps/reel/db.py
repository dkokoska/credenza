from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

REEL_DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "reel.db"

_SCHEMA_LOCK = threading.Lock()
_INITIALIZED_PATHS: set[str] = set()

DEFAULT_SPONSORBLOCK_CATEGORIES: List[str] = [
    "sponsor",
    "selfpromo",
    "interaction",
    "intro",
    "outro",
    "preview",
    "filler",
]

DEFAULT_QUOTA_LIMIT = 10000
DEFAULT_REDIRECT_URI = "http://localhost:8000/api/reel/oauth/callback"

_SETTING_DEFAULTS: Dict[str, str] = {
    "api_key": "",
    "oauth_client_id": "",
    "oauth_client_secret": "",
    "oauth_redirect_uri": DEFAULT_REDIRECT_URI,
    "oauth_access_token": "",
    "oauth_refresh_token": "",
    "oauth_token_expires_at": "",
    "oauth_state": "",
    "oauth_account_title": "",
    "oauth_account_handle": "",
    "oauth_account_id": "",
    "sponsorblock_enabled": "1",
    "sponsorblock_categories_json": json.dumps(DEFAULT_SPONSORBLOCK_CATEGORIES),
    "hide_shorts_default": "1",
    "include_credenza_channels": "0",
    "quota_date": "",
    "quota_used_today": "0",
    "quota_daily_limit": str(DEFAULT_QUOTA_LIMIT),
    "last_feed_sync_at": "",
    "last_oauth_sync_at": "",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_reel_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path is not None else REEL_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_reel_db(db_path: Optional[Path] = None, force: bool = False) -> None:
    target = Path(db_path) if db_path is not None else REEL_DB_PATH
    key = str(target.resolve())
    if not force and key in _INITIALIZED_PATHS and target.exists():
        return
    with _SCHEMA_LOCK:
        if not force and key in _INITIALIZED_PATHS and target.exists():
            return
        conn = get_reel_connection(target)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reel_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    color TEXT NOT NULL DEFAULT 'rose',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_channels (
                    channel_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    handle TEXT,
                    thumbnail_url TEXT,
                    description TEXT,
                    folder_id INTEGER REFERENCES reel_folders(id) ON DELETE SET NULL,
                    source TEXT NOT NULL DEFAULT 'manual',
                    oauth_subscription_id TEXT,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    added_at TEXT NOT NULL,
                    last_fetched_at TEXT
                );

                CREATE TABLE IF NOT EXISTS reel_videos (
                    video_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    channel_title TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT,
                    thumbnail_url TEXT,
                    published_at TEXT,
                    duration_sec INTEGER,
                    is_short INTEGER NOT NULL DEFAULT 0,
                    live_status TEXT NOT NULL DEFAULT 'none',
                    view_count INTEGER,
                    like_count INTEGER,
                    enriched_at TEXT,
                    fetched_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_reel_videos_channel ON reel_videos(channel_id);
                CREATE INDEX IF NOT EXISTS idx_reel_videos_published ON reel_videos(published_at DESC);

                CREATE TABLE IF NOT EXISTS reel_video_state (
                    video_id TEXT PRIMARY KEY,
                    position_sec REAL NOT NULL DEFAULT 0,
                    duration_sec INTEGER,
                    watched INTEGER NOT NULL DEFAULT 0,
                    watched_at TEXT,
                    last_played_at TEXT,
                    rating TEXT NOT NULL DEFAULT 'none'
                );

                CREATE INDEX IF NOT EXISTS idx_reel_state_last_played ON reel_video_state(last_played_at DESC);

                CREATE TABLE IF NOT EXISTS reel_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    channel_id TEXT,
                    channel_title TEXT NOT NULL,
                    thumbnail_url TEXT,
                    duration_sec INTEGER,
                    position INTEGER NOT NULL,
                    added_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_reel_queue_pos ON reel_queue(position ASC);

                CREATE TABLE IF NOT EXISTS reel_transcript_cache (
                    video_id TEXT PRIMARY KEY,
                    segments_json TEXT NOT NULL,
                    language TEXT,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_sponsorblock_cache (
                    video_id TEXT PRIMARY KEY,
                    segments_json TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_ai_briefs (
                    video_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    channel_title TEXT,
                    summary TEXT NOT NULL,
                    takeaways_json TEXT NOT NULL,
                    chapters_json TEXT NOT NULL,
                    model_used TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_playlists_cache (
                    playlist_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT,
                    thumbnail_url TEXT,
                    item_count INTEGER NOT NULL DEFAULT 0,
                    privacy_status TEXT,
                    channel_title TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_comments_cache (
                    video_id TEXT PRIMARY KEY,
                    comments_json TEXT NOT NULL,
                    order_mode TEXT NOT NULL DEFAULT 'relevance',
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_saved_queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL,
                    query TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reel_credenza_folders (
                    channel_id TEXT PRIMARY KEY,
                    folder_id INTEGER NOT NULL REFERENCES reel_folders(id) ON DELETE CASCADE,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.commit()
            _INITIALIZED_PATHS.add(key)
        finally:
            conn.close()


# ── Settings Helpers ──────────────────────────────────────────────────────────


def get_setting(conn: sqlite3.Connection, key: str, default: Optional[str] = None) -> str:
    row = conn.execute("SELECT value FROM reel_settings WHERE key = ?", (key,)).fetchone()
    if row is not None:
        return str(row["value"])
    if default is not None:
        return default
    return _SETTING_DEFAULTS.get(key, "")


def set_setting(conn: sqlite3.Connection, key: str, value: str, commit: bool = True) -> None:
    conn.execute(
        """
        INSERT INTO reel_settings (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = excluded.updated_at
        """,
        (key, str(value), utc_now_iso()),
    )
    if commit:
        conn.commit()


def set_settings_bulk(conn: sqlite3.Connection, pairs: Dict[str, str]) -> None:
    now = utc_now_iso()
    conn.executemany(
        """
        INSERT INTO reel_settings (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = excluded.updated_at
        """,
        [(k, str(v), now) for k, v in pairs.items()],
    )
    conn.commit()


def get_effective_api_key(conn: sqlite3.Connection) -> str:
    stored = get_setting(conn, "api_key").strip()
    if stored:
        return stored
    return (os.environ.get("YOUTUBE_API_KEY") or "").strip()


def get_effective_oauth_client(conn: sqlite3.Connection) -> Tuple[str, str, str]:
    cid = get_setting(conn, "oauth_client_id").strip() or (
        os.environ.get("YOUTUBE_OAUTH_CLIENT_ID") or ""
    ).strip()
    csec = get_setting(conn, "oauth_client_secret").strip() or (
        os.environ.get("YOUTUBE_OAUTH_CLIENT_SECRET") or ""
    ).strip()
    redirect = get_setting(conn, "oauth_redirect_uri").strip() or DEFAULT_REDIRECT_URI
    return cid, csec, redirect


def get_sponsorblock_categories(conn: sqlite3.Connection) -> List[str]:
    raw = get_setting(conn, "sponsorblock_categories_json")
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            clean = [str(c).strip().lower() for c in parsed if str(c).strip()]
            return clean or list(DEFAULT_SPONSORBLOCK_CATEGORIES)
    except Exception:
        pass
    return list(DEFAULT_SPONSORBLOCK_CATEGORIES)


def _today_quota_date() -> str:
    # YouTube Data API quota resets at midnight Pacific Time; UTC-8 fixed offset is clean & dependency-free
    from datetime import timedelta

    pt_now = datetime.now(timezone.utc) - timedelta(hours=8)
    return pt_now.strftime("%Y-%m-%d")


def get_quota_status(conn: sqlite3.Connection) -> Dict[str, Any]:
    today = _today_quota_date()
    stored_date = get_setting(conn, "quota_date")
    try:
        limit = max(1, int(get_setting(conn, "quota_daily_limit") or DEFAULT_QUOTA_LIMIT))
    except ValueError:
        limit = DEFAULT_QUOTA_LIMIT
    if stored_date != today:
        used = 0
    else:
        try:
            used = max(0, int(get_setting(conn, "quota_used_today") or "0"))
        except ValueError:
            used = 0
    return {
        "quota_date": today,
        "quota_used_today": used,
        "quota_daily_limit": limit,
        "quota_remaining": max(0, limit - used),
    }


def record_quota_usage(conn: sqlite3.Connection, units: int) -> None:
    if units <= 0:
        return
    today = _today_quota_date()
    status = get_quota_status(conn)
    new_used = status["quota_used_today"] + int(units)
    set_settings_bulk(
        conn,
        {
            "quota_date": today,
            "quota_used_today": str(new_used),
        },
    )


def _mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "•" * len(s)
    return f"{s[:4]}…{s[-4:]}"


def get_public_status(conn: sqlite3.Connection) -> Dict[str, Any]:
    api_key = get_effective_api_key(conn)
    cid, csec, redirect_uri = get_effective_oauth_client(conn)
    refresh_tok = get_setting(conn, "oauth_refresh_token").strip()
    access_tok = get_setting(conn, "oauth_access_token").strip()
    oauth_connected = bool(refresh_tok or access_tok)

    folder_count = int(conn.execute("SELECT COUNT(*) FROM reel_folders").fetchone()[0])
    channel_count = int(conn.execute("SELECT COUNT(*) FROM reel_channels").fetchone()[0])
    video_count = int(conn.execute("SELECT COUNT(*) FROM reel_videos").fetchone()[0])
    unwatched_count = int(
        conn.execute(
            """
            SELECT COUNT(*)
            FROM reel_videos v
            LEFT JOIN reel_video_state s ON s.video_id = v.video_id
            WHERE COALESCE(s.watched, 0) = 0
            """
        ).fetchone()[0]
    )
    queue_count = int(conn.execute("SELECT COUNT(*) FROM reel_queue").fetchone()[0])
    brief_count = int(conn.execute("SELECT COUNT(*) FROM reel_ai_briefs").fetchone()[0])

    quota = get_quota_status(conn)
    return {
        "has_api_key": bool(api_key),
        "api_key_masked": _mask_secret(api_key),
        "api_key_source": (
            "settings"
            if get_setting(conn, "api_key").strip()
            else ("env" if api_key else "none")
        ),
        "has_oauth_client": bool(cid and csec),
        "oauth_client_id_masked": _mask_secret(cid),
        "oauth_redirect_uri": redirect_uri,
        "oauth_connected": oauth_connected,
        "oauth_account_title": get_setting(conn, "oauth_account_title") or None,
        "oauth_account_handle": get_setting(conn, "oauth_account_handle") or None,
        "oauth_account_id": get_setting(conn, "oauth_account_id") or None,
        "sponsorblock_enabled": get_setting(conn, "sponsorblock_enabled", "1") == "1",
        "sponsorblock_categories": get_sponsorblock_categories(conn),
        "hide_shorts_default": get_setting(conn, "hide_shorts_default", "1") == "1",
        "include_credenza_channels": get_setting(conn, "include_credenza_channels", "0") == "1",
        "last_feed_sync_at": get_setting(conn, "last_feed_sync_at") or None,
        "last_oauth_sync_at": get_setting(conn, "last_oauth_sync_at") or None,
        **quota,
        "folder_count": folder_count,
        "channel_count": channel_count,
        "video_count": video_count,
        "unwatched_count": unwatched_count,
        "queue_count": queue_count,
        "brief_count": brief_count,
    }


# ── Folder CRUD ───────────────────────────────────────────────────────────────


def get_credenza_folder_map(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT cf.channel_id, cf.folder_id, f.name AS folder_name, f.color AS folder_color
        FROM reel_credenza_folders cf
        JOIN reel_folders f ON f.id = cf.folder_id
        """
    ).fetchall()
    return {
        r["channel_id"]: {
            "folder_id": int(r["folder_id"]),
            "folder_name": r["folder_name"],
            "folder_color": r["folder_color"],
        }
        for r in rows
    }


def set_credenza_channel_folder(
    conn: sqlite3.Connection,
    channel_id: str,
    folder_id: Optional[int],
    clear_folder: bool = False,
    commit: bool = True,
) -> None:
    if clear_folder or folder_id is None:
        conn.execute("DELETE FROM reel_credenza_folders WHERE channel_id = ?", (channel_id,))
    else:
        conn.execute(
            """
            INSERT INTO reel_credenza_folders (channel_id, folder_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(channel_id) DO UPDATE SET
                folder_id = excluded.folder_id,
                updated_at = excluded.updated_at
            """,
            (channel_id, int(folder_id), utc_now_iso()),
        )
    if commit:
        conn.commit()


def list_folders(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT f.id, f.name, f.color, f.sort_order, f.created_at,
               COUNT(DISTINCT c.channel_id) AS channel_count,
               (
                   SELECT COUNT(*)
                   FROM reel_videos v
                   JOIN reel_channels vc ON vc.channel_id = v.channel_id
                   LEFT JOIN reel_video_state vs ON vs.video_id = v.video_id
                   WHERE vc.folder_id = f.id
                     AND vc.enabled = 1
                     AND COALESCE(vc.channel_id, '') != ''
                     AND COALESCE(v.is_short, 0) = 0
                     AND COALESCE(vs.watched, 0) = 0
               ) AS unwatched_count
        FROM reel_folders f
        LEFT JOIN reel_channels c ON c.folder_id = f.id
        GROUP BY f.id
        ORDER BY f.sort_order ASC, LOWER(f.name) ASC
        """
    ).fetchall()
    out = [dict(r) for r in rows]

    if get_setting(conn, "include_credenza_channels", "0") == "1":
        credenza_cids = {c["channel_id"] for c in load_credenza_suite_channels()}
        if credenza_cids:
            placeholders = ",".join("?" for _ in credenza_cids)
            c_list = list(credenza_cids)
            ch_counts = conn.execute(
                f"""
                SELECT cf.folder_id, COUNT(*) AS cnt
                FROM reel_credenza_folders cf
                LEFT JOIN reel_channels rc ON rc.channel_id = cf.channel_id
                WHERE rc.channel_id IS NULL AND cf.channel_id IN ({placeholders})
                GROUP BY cf.folder_id
                """,
                c_list,
            ).fetchall()
            ch_map = {int(r["folder_id"]): int(r["cnt"]) for r in ch_counts}

            vid_counts = conn.execute(
                f"""
                SELECT cf.folder_id, COUNT(*) AS cnt
                FROM reel_videos v
                JOIN reel_credenza_folders cf ON cf.channel_id = v.channel_id
                LEFT JOIN reel_channels rc ON rc.channel_id = v.channel_id
                LEFT JOIN reel_video_state vs ON vs.video_id = v.video_id
                WHERE rc.channel_id IS NULL
                  AND v.channel_id IN ({placeholders})
                  AND COALESCE(v.is_short, 0) = 0
                  AND COALESCE(vs.watched, 0) = 0
                GROUP BY cf.folder_id
                """,
                c_list,
            ).fetchall()
            vid_map = {int(r["folder_id"]): int(r["cnt"]) for r in vid_counts}

            for item in out:
                fid = int(item["id"])
                item["channel_count"] = int(item["channel_count"] or 0) + ch_map.get(fid, 0)
                item["unwatched_count"] = int(item["unwatched_count"] or 0) + vid_map.get(fid, 0)

    return out


def create_folder(conn: sqlite3.Connection, name: str, color: str = "rose") -> Dict[str, Any]:
    clean = (name or "").strip()
    if not clean:
        raise ValueError("Folder name is required.")
    now = utc_now_iso()
    max_order = conn.execute("SELECT COALESCE(MAX(sort_order), -1) FROM reel_folders").fetchone()[0]
    try:
        cur = conn.execute(
            "INSERT INTO reel_folders (name, color, sort_order, created_at) VALUES (?, ?, ?, ?)",
            (clean, (color or "rose").strip().lower(), int(max_order) + 1, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Folder '{clean}' already exists.") from exc
    row = conn.execute(
        "SELECT id, name, color, sort_order, created_at, 0 AS channel_count FROM reel_folders WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return dict(row)


def update_folder(
    conn: sqlite3.Connection,
    folder_id: int,
    name: Optional[str] = None,
    color: Optional[str] = None,
    sort_order: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM reel_folders WHERE id = ?", (folder_id,)).fetchone()
    if not row:
        return None
    new_name = name.strip() if name is not None else row["name"]
    if not new_name:
        raise ValueError("Folder name cannot be empty.")
    new_color = color.strip().lower() if color is not None else row["color"]
    new_order = int(sort_order) if sort_order is not None else int(row["sort_order"])
    try:
        conn.execute(
            "UPDATE reel_folders SET name = ?, color = ?, sort_order = ? WHERE id = ?",
            (new_name, new_color, new_order, folder_id),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Folder '{new_name}' already exists.") from exc
    updated = conn.execute(
        """
        SELECT f.id, f.name, f.color, f.sort_order, f.created_at,
               COUNT(c.channel_id) AS channel_count
        FROM reel_folders f
        LEFT JOIN reel_channels c ON c.folder_id = f.id
        WHERE f.id = ?
        GROUP BY f.id
        """,
        (folder_id,),
    ).fetchone()
    return dict(updated) if updated else None


def delete_folder(conn: sqlite3.Connection, folder_id: int) -> bool:
    conn.execute("DELETE FROM reel_credenza_folders WHERE folder_id = ?", (folder_id,))
    cur = conn.execute("DELETE FROM reel_folders WHERE id = ?", (folder_id,))
    conn.commit()
    return cur.rowcount > 0


# ── Channel CRUD ──────────────────────────────────────────────────────────────


def list_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT c.channel_id, c.title, c.handle, c.thumbnail_url, c.description,
               c.folder_id, f.name AS folder_name, f.color AS folder_color,
               c.source, c.oauth_subscription_id, c.enabled, c.added_at, c.last_fetched_at,
               (SELECT COUNT(*) FROM reel_videos v WHERE v.channel_id = c.channel_id) AS video_count
        FROM reel_channels c
        LEFT JOIN reel_folders f ON f.id = c.folder_id
        ORDER BY LOWER(c.title) ASC
        """
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["enabled"] = bool(item["enabled"])
        item["is_credenza_virtual"] = False
        out.append(item)
    return out


def upsert_channel(
    conn: sqlite3.Connection,
    channel_id: str,
    title: str,
    handle: Optional[str] = None,
    thumbnail_url: Optional[str] = None,
    description: Optional[str] = None,
    folder_id: Optional[int] = None,
    source: str = "manual",
    oauth_subscription_id: Optional[str] = None,
    preserve_folder: bool = True,
) -> Dict[str, Any]:
    now = utc_now_iso()
    existing_row = conn.execute(
        "SELECT 1 FROM reel_channels WHERE channel_id = ?",
        (channel_id,),
    ).fetchone()
    eff_folder_id = folder_id
    if existing_row is None and eff_folder_id is None:
        cf_row = conn.execute(
            "SELECT folder_id FROM reel_credenza_folders WHERE channel_id = ?",
            (channel_id,),
        ).fetchone()
        if cf_row is not None:
            eff_folder_id = int(cf_row["folder_id"])
    if preserve_folder:
        conn.execute(
            """
            INSERT INTO reel_channels (
                channel_id, title, handle, thumbnail_url, description,
                folder_id, source, oauth_subscription_id, enabled, added_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(channel_id) DO UPDATE SET
                title = excluded.title,
                handle = COALESCE(excluded.handle, reel_channels.handle),
                thumbnail_url = COALESCE(excluded.thumbnail_url, reel_channels.thumbnail_url),
                description = COALESCE(excluded.description, reel_channels.description),
                oauth_subscription_id = COALESCE(excluded.oauth_subscription_id, reel_channels.oauth_subscription_id),
                source = CASE WHEN reel_channels.source = 'oauth' THEN 'oauth' ELSE excluded.source END
            """,
            (channel_id, title, handle, thumbnail_url, description, eff_folder_id, source, oauth_subscription_id, now),
        )
    else:
        conn.execute(
            """
            INSERT INTO reel_channels (
                channel_id, title, handle, thumbnail_url, description,
                folder_id, source, oauth_subscription_id, enabled, added_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(channel_id) DO UPDATE SET
                title = excluded.title,
                handle = COALESCE(excluded.handle, reel_channels.handle),
                thumbnail_url = COALESCE(excluded.thumbnail_url, reel_channels.thumbnail_url),
                description = COALESCE(excluded.description, reel_channels.description),
                folder_id = excluded.folder_id,
                oauth_subscription_id = COALESCE(excluded.oauth_subscription_id, reel_channels.oauth_subscription_id)
            """,
            (channel_id, title, handle, thumbnail_url, description, eff_folder_id, source, oauth_subscription_id, now),
        )
    conn.execute("DELETE FROM reel_credenza_folders WHERE channel_id = ?", (channel_id,))
    conn.commit()
    row = conn.execute(
        """
        SELECT c.channel_id, c.title, c.handle, c.thumbnail_url, c.description,
               c.folder_id, f.name AS folder_name, f.color AS folder_color,
               c.source, c.oauth_subscription_id, c.enabled, c.added_at, c.last_fetched_at,
               (SELECT COUNT(*) FROM reel_videos v WHERE v.channel_id = c.channel_id) AS video_count
        FROM reel_channels c
        LEFT JOIN reel_folders f ON f.id = c.folder_id
        WHERE c.channel_id = ?
        """,
        (channel_id,),
    ).fetchone()
    d = dict(row)
    d["enabled"] = bool(d["enabled"])
    d["is_credenza_virtual"] = False
    return d


def update_channel(
    conn: sqlite3.Connection,
    channel_id: str,
    folder_id: Optional[int] = None,
    clear_folder: bool = False,
    enabled: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM reel_channels WHERE channel_id = ?", (channel_id,)).fetchone()
    if not row:
        return None
    new_folder = None if clear_folder else (folder_id if folder_id is not None else row["folder_id"])
    new_enabled = (1 if enabled else 0) if enabled is not None else int(row["enabled"])
    conn.execute(
        "UPDATE reel_channels SET folder_id = ?, enabled = ? WHERE channel_id = ?",
        (new_folder, new_enabled, channel_id),
    )
    conn.commit()
    updated = conn.execute(
        """
        SELECT c.channel_id, c.title, c.handle, c.thumbnail_url, c.description,
               c.folder_id, f.name AS folder_name, f.color AS folder_color,
               c.source, c.oauth_subscription_id, c.enabled, c.added_at, c.last_fetched_at,
               (SELECT COUNT(*) FROM reel_videos v WHERE v.channel_id = c.channel_id) AS video_count
        FROM reel_channels c
        LEFT JOIN reel_folders f ON f.id = c.folder_id
        WHERE c.channel_id = ?
        """,
        (channel_id,),
    ).fetchone()
    if not updated:
        return None
    d = dict(updated)
    d["enabled"] = bool(d["enabled"])
    d["is_credenza_virtual"] = False
    return d


def delete_channel(conn: sqlite3.Connection, channel_id: str) -> Optional[str]:
    row = conn.execute(
        "SELECT oauth_subscription_id FROM reel_channels WHERE channel_id = ?",
        (channel_id,),
    ).fetchone()
    if not row:
        return None
    sub_id = row["oauth_subscription_id"]
    conn.execute("DELETE FROM reel_channels WHERE channel_id = ?", (channel_id,))
    conn.commit()
    return sub_id


# ── Credenza Channels Aggregator (Read-Only) ──────────────────────────────────


def load_credenza_suite_channels(backend_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    base = Path(backend_dir) if backend_dir is not None else REEL_DB_PATH.parent
    specs = [
        ("alpha.db", "youtube_channels", "Alpha", "channel_id", "name", "handle", None),
        ("stockpicker.db", "watchroom_trailer_channels", "Tube", "channel_id", "name", "handle", "enabled"),
        ("sidequest.db", "sq_video_channels", "Sidequest", "channel_id", "name", "handle", "enabled"),
    ]
    seen: Dict[str, Dict[str, Any]] = {}
    for db_name, table, suite_label, cid_col, name_col, handle_col, enabled_col in specs:
        db_file = base / db_name
        if not db_file.exists():
            continue
        try:
            ro_conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=5.0)
            ro_conn.row_factory = sqlite3.Row
            try:
                cols = {r[1] for r in ro_conn.execute(f"PRAGMA table_info({table})").fetchall()}
                if cid_col not in cols or name_col not in cols:
                    continue
                sel_handle = handle_col if handle_col in cols else "NULL AS handle"
                where = f"WHERE COALESCE({enabled_col}, 1) = 1" if enabled_col and enabled_col in cols else ""
                rows = ro_conn.execute(
                    f"SELECT {cid_col} AS cid, {name_col} AS title, {sel_handle} FROM {table} {where}"
                ).fetchall()
                for r in rows:
                    cid = str(r["cid"] or "").strip()
                    if not cid or not cid.startswith("UC"):
                        continue
                    if cid not in seen:
                        seen[cid] = {
                            "channel_id": cid,
                            "title": str(r["title"] or cid).strip(),
                            "handle": str(r["handle"]).strip() if r["handle"] else None,
                            "thumbnail_url": None,
                            "description": f"Tracked in Credenza ({suite_label})",
                            "folder_id": None,
                            "folder_name": "Credenza",
                            "folder_color": "cyan",
                            "source": f"credenza:{suite_label.lower()}",
                            "oauth_subscription_id": None,
                            "enabled": True,
                            "added_at": "",
                            "last_fetched_at": None,
                            "video_count": 0,
                            "is_credenza_virtual": True,
                            "credenza_apps": [suite_label],
                        }
                    else:
                        if suite_label not in seen[cid]["credenza_apps"]:
                            seen[cid]["credenza_apps"].append(suite_label)
            finally:
                ro_conn.close()
        except Exception:
            continue
    return sorted(seen.values(), key=lambda x: x["title"].lower())


# ── Video & State Helpers ─────────────────────────────────────────────────────


def upsert_video(conn: sqlite3.Connection, video: Dict[str, Any], commit: bool = False) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO reel_videos (
            video_id, channel_id, channel_title, title, description,
            thumbnail_url, published_at, duration_sec, is_short, live_status,
            view_count, like_count, enriched_at, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            channel_id = COALESCE(NULLIF(excluded.channel_id, ''), reel_videos.channel_id),
            channel_title = COALESCE(NULLIF(excluded.channel_title, ''), reel_videos.channel_title),
            title = excluded.title,
            description = COALESCE(NULLIF(excluded.description, ''), reel_videos.description),
            thumbnail_url = COALESCE(NULLIF(excluded.thumbnail_url, ''), reel_videos.thumbnail_url),
            published_at = COALESCE(excluded.published_at, reel_videos.published_at),
            duration_sec = COALESCE(excluded.duration_sec, reel_videos.duration_sec),
            is_short = CASE
                WHEN excluded.enriched_at IS NOT NULL AND excluded.duration_sec IS NOT NULL AND excluded.duration_sec > 185 THEN 0
                ELSE MAX(COALESCE(reel_videos.is_short, 0), COALESCE(excluded.is_short, 0))
            END,
            live_status = CASE WHEN excluded.enriched_at IS NOT NULL THEN excluded.live_status ELSE reel_videos.live_status END,
            view_count = COALESCE(excluded.view_count, reel_videos.view_count),
            like_count = COALESCE(excluded.like_count, reel_videos.like_count),
            enriched_at = COALESCE(excluded.enriched_at, reel_videos.enriched_at),
            fetched_at = excluded.fetched_at
        """,
        (
            video["video_id"],
            video.get("channel_id") or "",
            video.get("channel_title") or "YouTube",
            video.get("title") or video["video_id"],
            video.get("description") or "",
            video.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video['video_id']}/hqdefault.jpg",
            video.get("published_at"),
            video.get("duration_sec"),
            1 if video.get("is_short") else 0,
            video.get("live_status") or "none",
            video.get("view_count"),
            video.get("like_count"),
            video.get("enriched_at"),
            now,
        ),
    )
    if commit:
        conn.commit()


def update_video_state(
    conn: sqlite3.Connection,
    video_id: str,
    *,
    position_sec: Optional[float] = None,
    duration_sec: Optional[int] = None,
    watched: Optional[bool] = None,
    rating: Optional[str] = None,
    touch_played: bool = False,
) -> Dict[str, Any]:
    now = utc_now_iso()
    row = conn.execute("SELECT * FROM reel_video_state WHERE video_id = ?", (video_id,)).fetchone()
    prev_pos = float(row["position_sec"]) if row else 0.0
    prev_dur = int(row["duration_sec"]) if row and row["duration_sec"] is not None else None
    prev_watched = bool(row["watched"]) if row else False
    prev_watched_at = row["watched_at"] if row else None
    prev_last_played = row["last_played_at"] if row else None
    prev_rating = row["rating"] if row else "none"

    new_pos = max(0.0, float(position_sec)) if position_sec is not None else prev_pos
    new_dur = int(duration_sec) if duration_sec is not None and duration_sec > 0 else prev_dur
    if new_dur is None:
        vrow = conn.execute("SELECT duration_sec FROM reel_videos WHERE video_id = ?", (video_id,)).fetchone()
        if vrow and vrow["duration_sec"]:
            new_dur = int(vrow["duration_sec"])

    auto_watched = False
    if watched is None and new_dur and new_dur > 0 and new_pos >= new_dur * 0.85:
        auto_watched = True

    new_watched = bool(watched) if watched is not None else (prev_watched or auto_watched)
    if new_watched and not prev_watched:
        new_watched_at = now
    elif not new_watched:
        new_watched_at = None
    else:
        new_watched_at = prev_watched_at

    new_last_played = now if (touch_played or position_sec is not None) else prev_last_played
    new_rating = rating if rating in ("like", "dislike", "none") else prev_rating

    conn.execute(
        """
        INSERT INTO reel_video_state (
            video_id, position_sec, duration_sec, watched, watched_at, last_played_at, rating
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            position_sec = excluded.position_sec,
            duration_sec = excluded.duration_sec,
            watched = excluded.watched,
            watched_at = excluded.watched_at,
            last_played_at = excluded.last_played_at,
            rating = excluded.rating
        """,
        (video_id, new_pos, new_dur, 1 if new_watched else 0, new_watched_at, new_last_played, new_rating),
    )
    conn.commit()
    return {
        "video_id": video_id,
        "position_sec": new_pos,
        "duration_sec": new_dur,
        "watched": new_watched,
        "watched_at": new_watched_at,
        "last_played_at": new_last_played,
        "rating": new_rating,
    }


_FEED_SORT_SQL: Dict[str, str] = {
    "newest": "COALESCE(v.published_at, v.fetched_at) DESC",
    "views": "COALESCE(v.view_count, 0) DESC, COALESCE(v.published_at, v.fetched_at) DESC",
    "shortest": "CASE WHEN v.duration_sec IS NULL THEN 1 ELSE 0 END ASC, v.duration_sec ASC, COALESCE(v.published_at, v.fetched_at) DESC",
    "longest": "CASE WHEN v.duration_sec IS NULL THEN 1 ELSE 0 END ASC, v.duration_sec DESC, COALESCE(v.published_at, v.fetched_at) DESC",
}


def query_feed_videos(
    conn: sqlite3.Connection,
    *,
    folder_id: Optional[str] = None,
    channel_id: Optional[str] = None,
    unwatched_only: bool = False,
    hide_shorts: bool = True,
    include_credenza: bool = False,
    exclude_subscribed: bool = False,
    search_q: str = "",
    duration_bucket: str = "all",
    recency_days: Optional[int] = None,
    sort_by: str = "newest",
    limit: int = 60,
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
    where: List[str] = []
    params: List[Any] = []

    credenza_cids: List[str] = []
    credenza_map: Dict[str, Dict[str, Any]] = {}
    if include_credenza or folder_id == "credenza":
        for ch in load_credenza_suite_channels():
            credenza_cids.append(ch["channel_id"])
            credenza_map[ch["channel_id"]] = ch

    if channel_id:
        where.append("v.channel_id = ?")
        params.append(channel_id)
    elif folder_id == "credenza":
        if not credenza_cids:
            return [], 0
        placeholders = ",".join("?" for _ in credenza_cids)
        where.append(f"v.channel_id IN ({placeholders})")
        params.extend(credenza_cids)
        if exclude_subscribed:
            where.append("c.channel_id IS NULL AND cf.folder_id IS NULL")
    elif folder_id == "unfiled":
        if include_credenza and credenza_cids:
            placeholders = ",".join("?" for _ in credenza_cids)
            where.append(
                f"((c.channel_id IS NOT NULL AND c.enabled = 1 AND c.folder_id IS NULL) "
                f"OR (c.channel_id IS NULL AND cf.folder_id IS NULL AND v.channel_id IN ({placeholders})))"
            )
            params.extend(credenza_cids)
        else:
            where.append("c.channel_id IS NOT NULL AND c.enabled = 1 AND c.folder_id IS NULL")
    elif folder_id and folder_id.isdigit():
        fid_int = int(folder_id)
        if include_credenza and credenza_cids:
            placeholders = ",".join("?" for _ in credenza_cids)
            where.append(
                f"((c.enabled = 1 AND c.folder_id = ?) "
                f"OR (c.channel_id IS NULL AND cf.folder_id = ? AND v.channel_id IN ({placeholders})))"
            )
            params.extend([fid_int, fid_int, *credenza_cids])
        else:
            where.append("c.enabled = 1 AND c.folder_id = ?")
            params.append(fid_int)
    else:
        if include_credenza and credenza_cids:
            placeholders = ",".join("?" for _ in credenza_cids)
            where.append(f"(c.enabled = 1 OR (c.channel_id IS NULL AND v.channel_id IN ({placeholders})))")
            params.extend(credenza_cids)
        else:
            where.append("c.enabled = 1")

    if unwatched_only:
        where.append("COALESCE(s.watched, 0) = 0")
    if hide_shorts:
        where.append("COALESCE(v.is_short, 0) = 0")

    bucket = (duration_bucket or "all").strip().lower()
    if bucket == "short":
        where.append("v.duration_sec IS NOT NULL AND v.duration_sec > 0 AND v.duration_sec < 900")
    elif bucket == "medium":
        where.append("v.duration_sec IS NOT NULL AND v.duration_sec >= 900 AND v.duration_sec <= 2700")
    elif bucket == "long":
        where.append("v.duration_sec IS NOT NULL AND v.duration_sec > 2700")

    if recency_days is not None and recency_days > 0:
        from datetime import timedelta

        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(recency_days))).isoformat()
        where.append("COALESCE(v.published_at, v.fetched_at) >= ?")
        params.append(cutoff)

    q_clean = (search_q or "").strip()
    if q_clean:
        like = f"%{q_clean}%"
        where.append("(v.title LIKE ? OR v.channel_title LIKE ? OR COALESCE(v.description, '') LIKE ?)")
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    order_sql = _FEED_SORT_SQL.get((sort_by or "newest").strip().lower(), _FEED_SORT_SQL["newest"])

    total = int(
        conn.execute(
            f"""
            SELECT COUNT(*)
            FROM reel_videos v
            LEFT JOIN reel_channels c ON c.channel_id = v.channel_id
            LEFT JOIN reel_credenza_folders cf ON cf.channel_id = v.channel_id AND c.channel_id IS NULL
            LEFT JOIN reel_video_state s ON s.video_id = v.video_id
            {where_sql}
            """,
            params,
        ).fetchone()[0]
    )

    rows = conn.execute(
        f"""
        SELECT v.video_id, v.channel_id, v.channel_title, v.title, v.description,
               v.thumbnail_url, v.published_at, v.duration_sec, v.is_short, v.live_status,
               v.view_count, v.like_count, v.enriched_at,
               COALESCE(c.folder_id, cf.folder_id) AS folder_id,
               f.name AS folder_name, f.color AS folder_color,
               COALESCE(s.position_sec, 0) AS position_sec,
               COALESCE(s.watched, 0) AS watched,
               s.watched_at, s.last_played_at,
               COALESCE(s.rating, 'none') AS rating,
               CASE WHEN q.video_id IS NOT NULL THEN 1 ELSE 0 END AS in_queue,
               CASE WHEN b.video_id IS NOT NULL THEN 1 ELSE 0 END AS has_brief
        FROM reel_videos v
        LEFT JOIN reel_channels c ON c.channel_id = v.channel_id
        LEFT JOIN reel_credenza_folders cf ON cf.channel_id = v.channel_id AND c.channel_id IS NULL
        LEFT JOIN reel_folders f ON f.id = COALESCE(c.folder_id, cf.folder_id)
        LEFT JOIN reel_video_state s ON s.video_id = v.video_id
        LEFT JOIN reel_queue q ON q.video_id = v.video_id
        LEFT JOIN reel_ai_briefs b ON b.video_id = v.video_id
        {where_sql}
        ORDER BY {order_sql}
        LIMIT ? OFFSET ?
        """,
        [*params, max(1, min(limit, 200)), max(0, offset)],
    ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["is_short"] = bool(d["is_short"])
        d["watched"] = bool(d["watched"])
        d["in_queue"] = bool(d["in_queue"])
        d["has_brief"] = bool(d["has_brief"])
        d["position_sec"] = float(d["position_sec"] or 0.0)
        if d["channel_id"] in credenza_map:
            d["credenza_apps"] = credenza_map[d["channel_id"]]["credenza_apps"]
            if not d.get("folder_name"):
                d["folder_name"] = "Credenza"
                d["folder_color"] = "cyan"
        items.append(d)
    return items, total


# ── Queue CRUD ────────────────────────────────────────────────────────────────


def list_queue(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT q.id, q.video_id, q.title, q.channel_id, q.channel_title,
               q.thumbnail_url, q.duration_sec, q.position, q.added_at,
               COALESCE(s.position_sec, 0) AS position_sec,
               COALESCE(s.watched, 0) AS watched
        FROM reel_queue q
        LEFT JOIN reel_video_state s ON s.video_id = q.video_id
        ORDER BY q.position ASC, q.id ASC
        """
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["watched"] = bool(d["watched"])
        d["position_sec"] = float(d["position_sec"] or 0.0)
        out.append(d)
    return out


def add_to_queue(
    conn: sqlite3.Connection,
    *,
    video_id: str,
    title: str,
    channel_id: Optional[str] = None,
    channel_title: str = "YouTube",
    thumbnail_url: Optional[str] = None,
    duration_sec: Optional[int] = None,
) -> Dict[str, Any]:
    existing = conn.execute("SELECT * FROM reel_queue WHERE video_id = ?", (video_id,)).fetchone()
    if existing:
        return dict(existing)
    max_pos = conn.execute("SELECT COALESCE(MAX(position), -1) FROM reel_queue").fetchone()[0]
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO reel_queue (
            video_id, title, channel_id, channel_title, thumbnail_url, duration_sec, position, added_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            video_id,
            title or video_id,
            channel_id or "",
            channel_title or "YouTube",
            thumbnail_url or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            duration_sec,
            int(max_pos) + 1,
            now,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM reel_queue WHERE video_id = ?", (video_id,)).fetchone()
    return dict(row)


def remove_from_queue(conn: sqlite3.Connection, video_id: str) -> bool:
    cur = conn.execute("DELETE FROM reel_queue WHERE video_id = ?", (video_id,))
    conn.commit()
    return cur.rowcount > 0


def reorder_queue(conn: sqlite3.Connection, video_ids: List[str]) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT video_id FROM reel_queue ORDER BY position ASC, id ASC").fetchall()
    existing_ids = [r["video_id"] for r in rows]
    seen = set()
    ordered: List[str] = []
    for vid in video_ids:
        if vid in existing_ids and vid not in seen:
            ordered.append(vid)
            seen.add(vid)
    for vid in existing_ids:
        if vid not in seen:
            ordered.append(vid)
            seen.add(vid)
    conn.executemany(
        "UPDATE reel_queue SET position = ? WHERE video_id = ?",
        [(idx, vid) for idx, vid in enumerate(ordered)],
    )
    conn.commit()
    return list_queue(conn)


def clear_queue(conn: sqlite3.Connection) -> int:
    cur = conn.execute("DELETE FROM reel_queue")
    conn.commit()
    return int(cur.rowcount or 0)


def list_continue_watching(conn: sqlite3.Connection, limit: int = 12) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT s.video_id, s.position_sec, s.duration_sec AS state_duration_sec,
               s.watched, s.watched_at, s.last_played_at, s.rating,
               v.channel_id, v.channel_title, v.title, v.thumbnail_url,
               v.published_at, v.duration_sec, v.is_short, v.live_status,
               v.view_count, v.like_count,
               c.folder_id, f.name AS folder_name,
               CASE WHEN q.video_id IS NOT NULL THEN 1 ELSE 0 END AS in_queue,
               CASE WHEN b.video_id IS NOT NULL THEN 1 ELSE 0 END AS has_brief
        FROM reel_video_state s
        LEFT JOIN reel_videos v ON v.video_id = s.video_id
        LEFT JOIN reel_channels c ON c.channel_id = v.channel_id
        LEFT JOIN reel_folders f ON f.id = c.folder_id
        LEFT JOIN reel_queue q ON q.video_id = s.video_id
        LEFT JOIN reel_ai_briefs b ON b.video_id = s.video_id
        WHERE s.watched = 0
          AND s.position_sec >= 5
          AND (
            COALESCE(v.duration_sec, s.duration_sec, 0) = 0
            OR s.position_sec < COALESCE(v.duration_sec, s.duration_sec) * 0.95
          )
        ORDER BY COALESCE(s.last_played_at, v.published_at) DESC
        LIMIT ?
        """,
        (max(1, min(limit, 50)),),
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["channel_id"] = d.get("channel_id") or ""
        d["title"] = d.get("title") or d["video_id"]
        d["channel_title"] = d.get("channel_title") or "YouTube"
        d["thumbnail_url"] = d.get("thumbnail_url") or f"https://i.ytimg.com/vi/{d['video_id']}/hqdefault.jpg"
        d["duration_sec"] = d.get("duration_sec") or d.get("state_duration_sec")
        d["watched"] = bool(d["watched"])
        d["is_short"] = bool(d.get("is_short"))
        d["in_queue"] = bool(d["in_queue"])
        d["has_brief"] = bool(d["has_brief"])
        d["position_sec"] = float(d["position_sec"] or 0.0)
        items.append(d)
    return items


def get_suite_pulse(conn: sqlite3.Connection) -> Dict[str, Any]:
    queue = list_queue(conn)
    continue_watching = list_continue_watching(conn, limit=3)
    return {
        "queue_count": len(queue),
        "queue_head": queue[0] if queue else None,
        "continue_watching": continue_watching,
    }


# ── Library Helpers (History & Briefs) ────────────────────────────────────────


def list_watch_history(conn: sqlite3.Connection, limit: int = 80) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT s.video_id, s.position_sec, s.duration_sec AS state_duration_sec,
               s.watched, s.watched_at, s.last_played_at, s.rating,
               v.channel_id, v.channel_title, v.title, v.thumbnail_url,
               v.published_at, v.duration_sec, v.is_short, v.live_status,
               v.view_count, v.like_count,
               CASE WHEN q.video_id IS NOT NULL THEN 1 ELSE 0 END AS in_queue,
               CASE WHEN b.video_id IS NOT NULL THEN 1 ELSE 0 END AS has_brief
        FROM reel_video_state s
        LEFT JOIN reel_videos v ON v.video_id = s.video_id
        LEFT JOIN reel_queue q ON q.video_id = s.video_id
        LEFT JOIN reel_ai_briefs b ON b.video_id = s.video_id
        WHERE s.last_played_at IS NOT NULL OR s.watched = 1
        ORDER BY COALESCE(s.last_played_at, s.watched_at) DESC
        LIMIT ?
        """,
        (max(1, min(limit, 200)),),
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["title"] = d.get("title") or d["video_id"]
        d["channel_title"] = d.get("channel_title") or "YouTube"
        d["thumbnail_url"] = d.get("thumbnail_url") or f"https://i.ytimg.com/vi/{d['video_id']}/hqdefault.jpg"
        d["duration_sec"] = d.get("duration_sec") or d.get("state_duration_sec")
        d["watched"] = bool(d["watched"])
        d["is_short"] = bool(d.get("is_short"))
        d["in_queue"] = bool(d["in_queue"])
        d["has_brief"] = bool(d["has_brief"])
        d["position_sec"] = float(d["position_sec"] or 0.0)
        items.append(d)
    return items


def list_saved_briefs(conn: sqlite3.Connection, limit: int = 80) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT b.video_id, b.title, b.channel_title, b.summary,
               b.takeaways_json, b.chapters_json, b.model_used, b.created_at,
               v.thumbnail_url, v.duration_sec
        FROM reel_ai_briefs b
        LEFT JOIN reel_videos v ON v.video_id = b.video_id
        ORDER BY b.created_at DESC
        LIMIT ?
        """,
        (max(1, min(limit, 200)),),
    ).fetchall()
    out = []
    for r in rows:
        try:
            takeaways = json.loads(r["takeaways_json"])
        except Exception:
            takeaways = []
        try:
            chapters = json.loads(r["chapters_json"])
        except Exception:
            chapters = []
        out.append(
            {
                "video_id": r["video_id"],
                "title": r["title"],
                "channel_title": r["channel_title"] or "YouTube",
                "thumbnail_url": r["thumbnail_url"] or f"https://i.ytimg.com/vi/{r['video_id']}/hqdefault.jpg",
                "duration_sec": r["duration_sec"],
                "summary": r["summary"],
                "takeaways": takeaways if isinstance(takeaways, list) else [],
                "chapters": chapters if isinstance(chapters, list) else [],
                "model_used": r["model_used"] or "",
                "created_at": r["created_at"],
                "cached": True,
            }
        )
    return out


# ── Saved Topic Queries ───────────────────────────────────────────────────────


def list_saved_queries(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, label, query, created_at FROM reel_saved_queries ORDER BY id ASC"
    ).fetchall()
    return [dict(r) for r in rows]


def create_saved_query(conn: sqlite3.Connection, label: str, query: str) -> Dict[str, Any]:
    clean_q = (query or "").strip()
    if not clean_q:
        raise ValueError("Query text is required.")
    clean_label = (label or clean_q).strip()[:40]
    now = utc_now_iso()
    try:
        cur = conn.execute(
            "INSERT INTO reel_saved_queries (label, query, created_at) VALUES (?, ?, ?)",
            (clean_label, clean_q, now),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        row = conn.execute(
            "SELECT id, label, query, created_at FROM reel_saved_queries WHERE query = ?",
            (clean_q,),
        ).fetchone()
        return dict(row)
    row = conn.execute(
        "SELECT id, label, query, created_at FROM reel_saved_queries WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return dict(row)


def delete_saved_query(conn: sqlite3.Connection, query_id: int) -> bool:
    cur = conn.execute("DELETE FROM reel_saved_queries WHERE id = ?", (query_id,))
    conn.commit()
    return cur.rowcount > 0


# ── Topic Hubs & 0-Quota Local Search ─────────────────────────────────────────


def get_topic_hubs(
    conn: sqlite3.Connection,
    *,
    unwatched_only: bool = True,
    hide_shorts: bool = True,
    per_folder: int = 4,
    include_credenza: bool = False,
) -> List[Dict[str, Any]]:
    shelves: List[Dict[str, Any]] = []
    per = max(1, min(int(per_folder), 12))

    for f in list_folders(conn):
        vids, total = query_feed_videos(
            conn,
            folder_id=str(f["id"]),
            unwatched_only=unwatched_only,
            hide_shorts=hide_shorts,
            include_credenza=include_credenza,
            limit=per,
        )
        if vids:
            shelves.append(
                {
                    "folder_id": str(f["id"]),
                    "name": f["name"],
                    "color": f.get("color") or "rose",
                    "unwatched_count": int(f.get("unwatched_count") or 0),
                    "total": total,
                    "videos": vids,
                }
            )

    unfiled_vids, unfiled_total = query_feed_videos(
        conn,
        folder_id="unfiled",
        unwatched_only=unwatched_only,
        hide_shorts=hide_shorts,
        limit=per,
    )
    if unfiled_vids:
        shelves.append(
            {
                "folder_id": "unfiled",
                "name": "Unfiled Subscriptions",
                "color": "slate",
                "unwatched_count": unfiled_total if unwatched_only else 0,
                "total": unfiled_total,
                "videos": unfiled_vids,
            }
        )

    if include_credenza:
        cred_vids, cred_total = query_feed_videos(
            conn,
            folder_id="credenza",
            unwatched_only=unwatched_only,
            hide_shorts=hide_shorts,
            include_credenza=True,
            exclude_subscribed=True,
            limit=per,
        )
        if cred_vids:
            shelves.append(
                {
                    "folder_id": "credenza",
                    "name": "Credenza Channels",
                    "color": "cyan",
                    "unwatched_count": cred_total if unwatched_only else 0,
                    "total": cred_total,
                    "videos": cred_vids,
                }
            )

    return shelves


def _fmt_sec_label(total_sec: float) -> str:
    sec = max(0, int(total_sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def local_search(conn: sqlite3.Connection, q: str, limit: int = 30) -> Dict[str, Any]:
    clean = (q or "").strip()
    if not clean:
        return {"query": "", "videos": [], "channels": [], "briefs": [], "transcript_hits": []}
    low = clean.lower()
    like = f"%{clean}%"
    lim = max(1, min(int(limit), 100))

    # Videos
    videos, _ = query_feed_videos(
        conn,
        unwatched_only=False,
        hide_shorts=False,
        include_credenza=True,
        search_q=clean,
        limit=lim,
    )

    # Channels (subscribed + matching virtual Credenza channels)
    ch_rows = conn.execute(
        """
        SELECT c.channel_id, c.title, c.handle, c.thumbnail_url, c.description,
               c.folder_id, f.name AS folder_name, f.color AS folder_color,
               c.source, c.oauth_subscription_id, c.enabled, c.added_at, c.last_fetched_at,
               (SELECT COUNT(*) FROM reel_videos v WHERE v.channel_id = c.channel_id) AS video_count
        FROM reel_channels c
        LEFT JOIN reel_folders f ON f.id = c.folder_id
        WHERE c.title LIKE ? OR COALESCE(c.handle, '') LIKE ? OR COALESCE(c.description, '') LIKE ?
        ORDER BY LOWER(c.title) ASC
        LIMIT 20
        """,
        (like, like, like),
    ).fetchall()
    channels = []
    seen_cids = set()
    for r in ch_rows:
        d = dict(r)
        d["enabled"] = bool(d["enabled"])
        d["is_credenza_virtual"] = False
        channels.append(d)
        seen_cids.add(d["channel_id"])
    for cch in load_credenza_suite_channels():
        if cch["channel_id"] in seen_cids:
            continue
        blob = f"{cch['title']} {cch.get('handle') or ''}".lower()
        if low in blob:
            channels.append(cch)

    # AI Briefs
    br_rows = conn.execute(
        """
        SELECT b.video_id, b.title, b.channel_title, b.summary,
               b.takeaways_json, b.chapters_json, b.model_used, b.created_at,
               v.thumbnail_url, v.duration_sec
        FROM reel_ai_briefs b
        LEFT JOIN reel_videos v ON v.video_id = b.video_id
        WHERE b.title LIKE ? OR b.summary LIKE ? OR b.takeaways_json LIKE ?
        ORDER BY b.created_at DESC
        LIMIT 15
        """,
        (like, like, like),
    ).fetchall()
    briefs = []
    for r in br_rows:
        try:
            takeaways = json.loads(r["takeaways_json"])
        except Exception:
            takeaways = []
        try:
            chapters = json.loads(r["chapters_json"])
        except Exception:
            chapters = []
        briefs.append(
            {
                "video_id": r["video_id"],
                "title": r["title"],
                "channel_title": r["channel_title"] or "YouTube",
                "thumbnail_url": r["thumbnail_url"] or f"https://i.ytimg.com/vi/{r['video_id']}/hqdefault.jpg",
                "duration_sec": r["duration_sec"],
                "summary": r["summary"],
                "takeaways": takeaways if isinstance(takeaways, list) else [],
                "chapters": chapters if isinstance(chapters, list) else [],
                "model_used": r["model_used"] or "",
                "created_at": r["created_at"],
                "cached": True,
            }
        )

    # Cached Transcript Hits (timestamped!)
    tr_rows = conn.execute(
        """
        SELECT t.video_id, t.segments_json,
               v.title, v.channel_title, v.thumbnail_url
        FROM reel_transcript_cache t
        LEFT JOIN reel_videos v ON v.video_id = t.video_id
        WHERE t.segments_json LIKE ?
        LIMIT 20
        """,
        (like,),
    ).fetchall()
    transcript_hits: List[Dict[str, Any]] = []
    for tr in tr_rows:
        try:
            segs = json.loads(tr["segments_json"])
        except Exception:
            continue
        if not isinstance(segs, list):
            continue
        per_vid = 0
        for s in segs:
            txt = str(s.get("text") or "")
            if low in txt.lower():
                start_sec = float(s.get("start") or 0.0)
                transcript_hits.append(
                    {
                        "video_id": tr["video_id"],
                        "title": tr["title"] or tr["video_id"],
                        "channel_title": tr["channel_title"] or "YouTube",
                        "thumbnail_url": tr["thumbnail_url"] or f"https://i.ytimg.com/vi/{tr['video_id']}/hqdefault.jpg",
                        "start_sec": start_sec,
                        "time_label": _fmt_sec_label(start_sec),
                        "snippet": txt[:200],
                    }
                )
                per_vid += 1
                if per_vid >= 3 or len(transcript_hits) >= 24:
                    break
        if len(transcript_hits) >= 24:
            break

    return {
        "query": clean,
        "videos": videos,
        "channels": channels[:20],
        "briefs": briefs,
        "transcript_hits": transcript_hits,
    }
