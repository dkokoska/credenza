from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import sqlite3
import threading
from typing import Any, Dict, List

import requests

from ...core.database import get_core_settings
from ...core.llm import require_gemini_key
from ...core.media_feeds import parse_youtube_atom, resolve_youtube_channel
from .theaters import THEATER_BY_ID, classify_theater

CACHE_TTL_SECONDS = 600
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_YT_LOCK = threading.Lock()
_YT_CACHE: Dict[str, Any] = {"sig": None, "ts": None, "data": None}


def invalidate_sitroom_youtube_cache() -> None:
    with _YT_LOCK:
        _YT_CACHE.update({"sig": None, "ts": None, "data": None})


def list_sitroom_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, channel_id, name, handle, focus, enabled, created_at FROM sitroom_youtube_channels ORDER BY id ASC"
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "channel_id": r["channel_id"],
            "name": r["name"],
            "handle": r["handle"],
            "focus": r["focus"],
            "enabled": bool(r["enabled"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def add_sitroom_channel(
    conn: sqlite3.Connection,
    query: str,
    focus: str = "global",
) -> Dict[str, Any]:
    cid, name, handle = resolve_youtube_channel(query)
    clean_focus = focus if focus in THEATER_BY_ID else "global"
    now = datetime.now(timezone.utc).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO sitroom_youtube_channels (channel_id, name, handle, focus, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (cid, name, handle or "", clean_focus, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Channel '{name}' ({cid}) is already in Situation Room.") from exc

    invalidate_sitroom_youtube_cache()
    row = conn.execute("SELECT * FROM sitroom_youtube_channels WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {
        "id": int(row["id"]),
        "channel_id": row["channel_id"],
        "name": row["name"],
        "handle": row["handle"],
        "focus": row["focus"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
    }


def delete_sitroom_channel(conn: sqlite3.Connection, channel_id: str) -> bool:
    cur = conn.execute(
        "DELETE FROM sitroom_youtube_channels WHERE channel_id = ?",
        ((channel_id or "").strip(),),
    )
    conn.commit()
    if cur.rowcount > 0:
        invalidate_sitroom_youtube_cache()
        return True
    return False


def _fetch_channel_atom(ch: Dict[str, Any]) -> List[Dict[str, Any]]:
    cid = ch["channel_id"]
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        if resp.status_code != 200 or not resp.text:
            return []
        raw = parse_youtube_atom(
            resp.text,
            channel_id=cid,
            channel_name=ch["name"],
            category=ch["focus"] or "global",
        )
        out: List[Dict[str, Any]] = []
        for v in raw[:10]:
            text_blob = f"{v['title']} {v.get('description') or ''}"
            th = classify_theater(text_blob, default_theater=ch.get("focus") or "global")
            out.append({
                "video_id": v["video_id"],
                "title": v["title"],
                "channel_id": v["channel_id"],
                "channel_name": v["channel_name"],
                "video_url": v["video_url"],
                "thumbnail_url": v.get("thumbnail_url"),
                "published_at": v.get("published_at"),
                "theater": th,
            })
        return out
    except Exception:
        return []


def get_sitroom_youtube_feed(
    conn: sqlite3.Connection,
    theater: str = "all",
    force: bool = False,
) -> Dict[str, Any]:
    channels = list_sitroom_channels(conn)
    enabled = [c for c in channels if c["enabled"]]
    sig = tuple(c["channel_id"] for c in enabled)
    now = datetime.now(timezone.utc)

    try:
        has_gemini_key = bool(require_gemini_key(conn))
    except Exception:
        has_gemini_key = False
    if not has_gemini_key:
        try:
            has_gemini_key = bool(get_core_settings(conn).get("local_llm_enabled", False))
        except Exception:
            pass

    cached_rows = conn.execute("SELECT * FROM sitroom_video_cache").fetchall()
    analyses_map: Dict[str, Dict[str, Any]] = {}
    for r in cached_rows:
        try:
            payload = json.loads(r["payload_json"])
            analyses_map[r["video_id"]] = {
                "video_id": r["video_id"],
                "title": r["title"],
                "channel_name": r["channel_name"],
                "video_url": r["video_url"],
                "executive_summary": str(payload.get("executive_summary") or ""),
                "theaters_covered": list(payload.get("theaters_covered") or []),
                "key_takeaways": list(payload.get("key_takeaways") or []),
                "escalation_signals": list(payload.get("escalation_signals") or []),
                "market_angles": list(payload.get("market_angles") or []),
                "model": r["model"],
                "analyzed_at": r["analyzed_at"],
                "cached": True,
            }
        except Exception:
            pass

    videos_base: List[Dict[str, Any]] | None = None
    with _YT_LOCK:
        if (
            not force
            and _YT_CACHE["sig"] == sig
            and _YT_CACHE["data"] is not None
            and _YT_CACHE["ts"] is not None
            and (now - _YT_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
        ):
            videos_base = list(_YT_CACHE["data"])

    if videos_base is None:
        raw_videos: List[Dict[str, Any]] = []
        if enabled:
            with ThreadPoolExecutor(max_workers=min(8, len(enabled))) as pool:
                futs = [pool.submit(_fetch_channel_atom, ch) for ch in enabled]
                for fut in as_completed(futs):
                    raw_videos.extend(fut.result())

        raw_videos.sort(key=lambda v: v.get("published_at") or "", reverse=True)
        seen_ids: set[str] = set()
        deduped: List[Dict[str, Any]] = []
        for v in raw_videos:
            if v["video_id"] in seen_ids:
                continue
            seen_ids.add(v["video_id"])
            deduped.append(v)

        videos_base = deduped[:64]
        with _YT_LOCK:
            _YT_CACHE.update({"sig": sig, "ts": now, "data": videos_base})

    enriched: List[Dict[str, Any]] = []
    for v in videos_base:
        if theater and theater not in ("all", "global") and v["theater"] != theater:
            continue
        analysis = analyses_map.get(v["video_id"])
        enriched.append({
            **v,
            "analyzed": analysis is not None,
            "analysis": analysis,
        })

    return {
        "videos": enriched,
        "channels": channels,
        "has_gemini_key": has_gemini_key,
        "updated_at": now.isoformat(),
    }
