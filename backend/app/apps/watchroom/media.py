from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

import requests

from ...core.url_safety import validate_outbound_url
from ..stocks.news import parse_feed_xml
from ..stocks.youtube import parse_youtube_atom, resolve_youtube_channel
from .services import SERVICE_BY_ID, match_services_from_text

CACHE_TTL_SECONDS = 600
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

_MEDIA_LOCK = threading.Lock()
_TRAILER_CACHE: Dict[str, Any] = {"sig": None, "ts": None, "data": None}
_NEWS_CACHE: Dict[str, Any] = {"sig": None, "ts": None, "data": None}


def invalidate_watchroom_media_caches() -> None:
    with _MEDIA_LOCK:
        _TRAILER_CACHE.update({"sig": None, "ts": None, "data": None})
        _NEWS_CACHE.update({"sig": None, "ts": None, "data": None})


def _load_snapshot(conn: sqlite3.Connection, cache_key: str) -> Optional[Tuple[datetime, Any]]:
    try:
        row = conn.execute(
            "SELECT payload_json, updated_at FROM watchroom_snapshot_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None
        ts = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts, json.loads(row["payload_json"])
    except Exception:
        return None


def _save_snapshot(conn: sqlite3.Connection, cache_key: str, data: Any, ts: datetime) -> None:
    try:
        conn.execute(
            """
            INSERT INTO watchroom_snapshot_cache (cache_key, payload_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (cache_key, json.dumps(data), ts.isoformat()),
        )
        conn.commit()
    except Exception:
        pass


def _sig_hash(sig: Any) -> str:
    return hashlib.sha1(repr(sig).encode("utf-8", errors="ignore")).hexdigest()[:12]


def _clear_snapshot_prefix(conn: sqlite3.Connection, prefix: str) -> None:
    try:
        conn.execute("DELETE FROM watchroom_snapshot_cache WHERE cache_key LIKE ?", (f"{prefix}%",))
        conn.commit()
    except Exception:
        pass


def list_trailer_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, channel_id, name, handle, service, enabled, created_at FROM watchroom_trailer_channels ORDER BY id ASC"
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "channel_id": r["channel_id"],
            "name": r["name"],
            "handle": r["handle"],
            "service": r["service"],
            "enabled": bool(r["enabled"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def add_trailer_channel(
    conn: sqlite3.Connection,
    query: str,
    service: str = "all",
) -> Dict[str, Any]:
    cid, name, handle = resolve_youtube_channel(query)
    clean_svc = service if service in SERVICE_BY_ID else "all"
    now = datetime.now(timezone.utc).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO watchroom_trailer_channels (channel_id, name, handle, service, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (cid, name, handle or cid, clean_svc, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Channel '{name}' is already configured in WatchRoom.") from exc

    invalidate_watchroom_media_caches()
    _clear_snapshot_prefix(conn, "watchroom_trailers")
    row = conn.execute("SELECT * FROM watchroom_trailer_channels WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {
        "id": int(row["id"]),
        "channel_id": row["channel_id"],
        "name": row["name"],
        "handle": row["handle"],
        "service": row["service"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
    }


def delete_trailer_channel(conn: sqlite3.Connection, channel_db_id: int) -> bool:
    cur = conn.execute("DELETE FROM watchroom_trailer_channels WHERE id = ?", (channel_db_id,))
    conn.commit()
    if cur.rowcount > 0:
        invalidate_watchroom_media_caches()
        _clear_snapshot_prefix(conn, "watchroom_trailers")
        return True
    return False


def _resolve_and_fetch_channel(ch: Dict[str, Any]) -> Tuple[int, Optional[str], List[Dict[str, Any]]]:
    cid = (ch.get("channel_id") or "").strip()
    resolved_cid: Optional[str] = None
    if not cid and ch.get("handle"):
        try:
            cid, _, _ = resolve_youtube_channel(ch["handle"])
            resolved_cid = cid
        except Exception:
            return int(ch["id"]), None, []
    if not cid:
        return int(ch["id"]), None, []

    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=6)
        if resp.status_code != 200 or not resp.text:
            return int(ch["id"]), resolved_cid, []
        entries = parse_youtube_atom(
            resp.text,
            channel_id=cid,
            channel_name=ch["name"],
            category=ch.get("service") or "trailer",
        )
        out: List[Dict[str, Any]] = []
        for entry in entries[:6]:
            vid = entry["video_id"]
            out.append({
                "video_id": vid,
                "title": entry["title"],
                "channel_id": cid,
                "channel_name": ch["name"],
                "service": ch["service"],
                "video_url": entry.get("video_url") or f"https://www.youtube.com/watch?v={vid}",
                "thumbnail_url": entry.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "published_at": entry.get("published_at"),
            })
        return int(ch["id"]), resolved_cid, out
    except Exception:
        return int(ch["id"]), resolved_cid, []


def get_trailers_feed(
    conn: sqlite3.Connection,
    service: str = "all",
    force: bool = False,
) -> Dict[str, Any]:
    channels = list_trailer_channels(conn)
    enabled = [c for c in channels if c["enabled"]]
    sig = tuple((c["id"], c["handle"], c["service"]) for c in enabled)
    snap_key = f"watchroom_trailers:{_sig_hash(sig)}"
    now = datetime.now(timezone.utc)
    trailers: Optional[List[Dict[str, Any]]] = None

    with _MEDIA_LOCK:
        if (
            not force
            and _TRAILER_CACHE["sig"] == sig
            and _TRAILER_CACHE["data"] is not None
            and _TRAILER_CACHE["ts"] is not None
            and (now - _TRAILER_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
        ):
            trailers = list(_TRAILER_CACHE["data"])

    if trailers is None and not force:
        snap = _load_snapshot(conn, snap_key)
        if snap is not None and isinstance(snap[1], list) and snap[1] and (now - snap[0]).total_seconds() < CACHE_TTL_SECONDS:
            trailers = list(snap[1])
            with _MEDIA_LOCK:
                _TRAILER_CACHE.update({"sig": sig, "ts": snap[0], "data": trailers})

    if trailers is None:
        collected: List[Dict[str, Any]] = []
        resolved_updates: List[Tuple[str, int]] = []
        if enabled:
            with ThreadPoolExecutor(max_workers=min(6, len(enabled))) as pool:
                futs = [pool.submit(_resolve_and_fetch_channel, ch) for ch in enabled]
                for fut in as_completed(futs):
                    db_id, new_cid, items = fut.result()
                    if new_cid:
                        resolved_updates.append((new_cid, db_id))
                    collected.extend(items)
        if resolved_updates:
            for new_cid, db_id in resolved_updates:
                conn.execute(
                    "UPDATE watchroom_trailer_channels SET channel_id = ? WHERE id = ?",
                    (new_cid, db_id),
                )
            conn.commit()
            channels = list_trailer_channels(conn)

        collected.sort(key=lambda t: t.get("published_at") or "", reverse=True)
        trailers = collected
        if trailers:
            _save_snapshot(conn, snap_key, trailers, now)
        with _MEDIA_LOCK:
            _TRAILER_CACHE.update({"sig": sig, "ts": now, "data": trailers})

    filtered = trailers if service in ("all", "") else [t for t in trailers if t["service"] == service]
    return {
        "trailers": filtered[:60],
        "channels": channels,
        "updated_at": now.isoformat(),
    }


def list_news_feeds(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, name, url, category, enabled, created_at FROM watchroom_news_feeds ORDER BY id ASC"
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "name": r["name"],
            "url": r["url"],
            "category": r["category"],
            "enabled": bool(r["enabled"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def add_news_feed(
    conn: sqlite3.Connection,
    name: str,
    url: str,
    category: str = "entertainment",
) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Feed name is required.")
    clean_url = validate_outbound_url(url)
    clean_cat = (category or "entertainment").strip().lower() or "entertainment"
    now = datetime.now(timezone.utc).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO watchroom_news_feeds (name, url, category, enabled, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (clean_name, clean_url, clean_cat, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("This RSS feed URL is already configured.") from exc

    invalidate_watchroom_media_caches()
    _clear_snapshot_prefix(conn, "watchroom_news")
    row = conn.execute("SELECT * FROM watchroom_news_feeds WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "url": row["url"],
        "category": row["category"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
    }


def toggle_news_feed(conn: sqlite3.Connection, feed_id: int, enabled: bool) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM watchroom_news_feeds WHERE id = ?", (feed_id,)).fetchone()
    if not row:
        return None
    conn.execute("UPDATE watchroom_news_feeds SET enabled = ? WHERE id = ?", (1 if enabled else 0, feed_id))
    conn.commit()
    invalidate_watchroom_media_caches()
    _clear_snapshot_prefix(conn, "watchroom_news")
    updated = conn.execute("SELECT * FROM watchroom_news_feeds WHERE id = ?", (feed_id,)).fetchone()
    return {
        "id": int(updated["id"]),
        "name": updated["name"],
        "url": updated["url"],
        "category": updated["category"],
        "enabled": bool(updated["enabled"]),
        "created_at": updated["created_at"],
    }


def delete_news_feed(conn: sqlite3.Connection, feed_id: int) -> bool:
    cur = conn.execute("DELETE FROM watchroom_news_feeds WHERE id = ?", (feed_id,))
    conn.commit()
    if cur.rowcount > 0:
        invalidate_watchroom_media_caches()
        _clear_snapshot_prefix(conn, "watchroom_news")
        return True
    return False


def _fetch_single_news_feed(feed: Dict[str, Any]) -> List[Dict[str, Any]]:
    try:
        resp = requests.get(feed["url"], headers=_HEADERS, timeout=5)
        if resp.status_code != 200 or not resp.text:
            return []
        raw_items = parse_feed_xml(resp.text, feed["name"], feed["category"])
        out: List[Dict[str, Any]] = []
        for item in raw_items[:18]:
            text_blob = f"{item['title']} {item.get('summary') or ''}".strip()
            digest = hashlib.sha1(f"{item['link']}:{item['title']}".encode("utf-8", errors="ignore")).hexdigest()[:12]
            out.append({
                "id": f"wr_{digest}",
                "title": item["title"],
                "link": item["link"],
                "summary": item.get("summary"),
                "published_at": item.get("published_at"),
                "publisher": feed["name"],
                "category": feed["category"],
                "services": match_services_from_text(text_blob),
                "watchlist_matches": [],
            })
        return out
    except Exception:
        return []


def get_entertainment_news(
    conn: sqlite3.Connection,
    service: str = "all",
    q: str = "",
    queue_only: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    feeds = list_news_feeds(conn)
    enabled = [f for f in feeds if f["enabled"]]
    sig = tuple((f["id"], f["url"]) for f in enabled)
    snap_key = f"watchroom_news:{_sig_hash(sig)}"
    now = datetime.now(timezone.utc)
    base_articles: Optional[List[Dict[str, Any]]] = None

    with _MEDIA_LOCK:
        if (
            not force
            and _NEWS_CACHE["sig"] == sig
            and _NEWS_CACHE["data"] is not None
            and _NEWS_CACHE["ts"] is not None
            and (now - _NEWS_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
        ):
            base_articles = [dict(a) for a in _NEWS_CACHE["data"]]

    if base_articles is None and not force:
        snap = _load_snapshot(conn, snap_key)
        if snap is not None and isinstance(snap[1], list) and snap[1] and (now - snap[0]).total_seconds() < CACHE_TTL_SECONDS:
            base_articles = [dict(a) for a in snap[1]]
            with _MEDIA_LOCK:
                _NEWS_CACHE.update({"sig": sig, "ts": snap[0], "data": base_articles})

    if base_articles is None:
        collected: List[Dict[str, Any]] = []
        if enabled:
            with ThreadPoolExecutor(max_workers=min(8, len(enabled))) as pool:
                for batch in pool.map(_fetch_single_news_feed, enabled):
                    collected.extend(batch)
        collected.sort(key=lambda a: a.get("published_at") or "", reverse=True)
        seen: set[str] = set()
        deduped: List[Dict[str, Any]] = []
        for art in collected:
            key = f"{art['title'].lower()[:60]}::{art['link']}"
            if key in seen:
                continue
            seen.add(key)
            deduped.append(art)
        base_articles = deduped
        if base_articles:
            _save_snapshot(conn, snap_key, base_articles, now)
        with _MEDIA_LOCK:
            _NEWS_CACHE.update({"sig": sig, "ts": now, "data": base_articles})

    q_titles = [
        str(r["title"]).strip()
        for r in conn.execute("SELECT title FROM watchroom_queue").fetchall()
        if len(str(r["title"]).strip()) >= 3
    ]
    q_patterns = [
        (t, re.compile(rf"(?<!\w){re.escape(t.lower())}(?!\w)"))
        for t in q_titles
    ]

    annotated: List[Dict[str, Any]] = []
    for art in base_articles:
        copy_art = dict(art)
        blob = f"{copy_art['title']} {copy_art.get('summary') or ''}".lower()
        copy_art["watchlist_matches"] = [t for t, pat in q_patterns if pat.search(blob)]
        annotated.append(copy_art)

    filtered = annotated
    if service and service != "all":
        filtered = [a for a in filtered if service in (a.get("services") or [])]
    if queue_only:
        filtered = [a for a in filtered if a.get("watchlist_matches")]
    q_clean = (q or "").strip().lower()
    if q_clean:
        filtered = [
            a
            for a in filtered
            if q_clean in f"{a['title']} {a.get('summary') or ''} {a['publisher']}".lower()
        ]

    return {
        "articles": filtered[:80],
        "feeds": feeds,
        "total": len(filtered),
        "updated_at": now.isoformat(),
    }
