from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import requests

from ..stocks.youtube import parse_youtube_atom, resolve_youtube_channel
from . import steam_hub

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

VALID_VIDEO_CATEGORIES = (
    "Reviews",
    "News & Trailers",
    "Guides & RPG",
    "Tech",
    "Creators",
)

STARTER_VIDEO_CHANNELS: List[Dict[str, str]] = [
    {"channel_id": "UCZ7AeeVbyslLM_8-nVy2B8Q", "name": "Skill Up", "handle": "@SkillUp", "category": "Reviews"},
    {"channel_id": "UCNvzD7Z-g64bPXxGzaQaa4g", "name": "Gameranx", "handle": "@gameranxTV", "category": "Reviews"},
    {"channel_id": "UCK9_x1DImhU-eolIay5rb2Q", "name": "ACG", "handle": "@ACGreviews", "category": "Reviews"},
    {"channel_id": "UCgaPRP68bbyHnfkPhWWBrNw", "name": "PC Gamer", "handle": "@pcgamer", "category": "News & Trailers"},
    {"channel_id": "UCKy1dAqELo0zrOtPkf0eTMw", "name": "IGN", "handle": "@IGN", "category": "News & Trailers"},
    {"channel_id": "UClkUHCETNUph8vM-4gQpwUA", "name": "Fextralife", "handle": "@Fextralife", "category": "Guides & RPG"},
    {"channel_id": "UCEQ7KR9enYdQsB6kcMnw0NA", "name": "Mortismal Gaming", "handle": "@MortismalGaming", "category": "Guides & RPG"},
    {"channel_id": "UCGhs9S33RAeT5DEuKTO4Oew", "name": "Force Gaming", "handle": "@ForceGamingYT", "category": "Guides & RPG"},
    {"channel_id": "UC9PBzalIcEQCsiIkq36PyUA", "name": "Digital Foundry", "handle": "@DigitalFoundry", "category": "Tech"},
]

_GENERIC_SHORT_TITLES = {
    "home",
    "life",
    "play",
    "game",
    "time",
    "fire",
    "dark",
    "star",
    "core",
    "edge",
    "void",
    "echo",
    "rush",
    "peak",
    "rift",
    "soul",
    "dawn",
    "dusk",
    "fall",
    "rise",
    "lost",
    "last",
    "next",
    "free",
    "open",
    "real",
    "full",
    "hard",
    "fast",
    "best",
    "ever",
    "more",
    "into",
    "from",
    "with",
    "that",
    "this",
    "what",
    "when",
    "news",
    "live",
    "wait",
    "save",
    "solo",
    "team",
    "test",
}

_STATUS_PRIORITY = {
    "playing": 5,
    "next_up": 4,
    "atlas": 3,
    "owned": 2,
    "wishlist": 1,
    "": 0,
}

_FEED_LOCK = threading.Lock()
_YT_CACHE: Dict[str, Any] = {"sig": None, "ts": 0.0, "items": []}
_TWITCH_GAMES_CACHE: Dict[str, Tuple[str, float]] = {}
_TWITCH_FEED_CACHE: Dict[str, Any] = {"sig": None, "ts": 0.0, "streams": [], "clips": []}
_YT_TTL_SEC = 900.0
_TWITCH_GAMES_TTL_SEC = 86400.0
_MAX_TWITCH_GAMES_ENTRIES = 512
_TWITCH_STREAM_TTL_SEC = 300.0


def invalidate_sidequest_video_cache() -> None:
    with _FEED_LOCK:
        _YT_CACHE.update({"sig": None, "ts": 0.0, "items": []})
        _TWITCH_FEED_CACHE.update({"sig": None, "ts": 0.0, "streams": [], "clips": []})


def seed_starter_video_channels(conn: sqlite3.Connection) -> None:
    seeded = conn.execute(
        "SELECT value FROM sq_steam_settings WHERE key = 'video_channels_seeded'"
    ).fetchone()
    if seeded is not None:
        return
    now = datetime.now(timezone.utc).isoformat()
    for ch in STARTER_VIDEO_CHANNELS:
        conn.execute(
            """
            INSERT OR IGNORE INTO sq_video_channels (channel_id, name, handle, category, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (ch["channel_id"], ch["name"], ch["handle"], ch["category"], now),
        )
    conn.execute(
        """
        INSERT INTO sq_steam_settings (key, value) VALUES ('video_channels_seeded', '1')
        ON CONFLICT(key) DO UPDATE SET value = '1'
        """
    )


def list_video_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, channel_id, name, handle, category, enabled, created_at "
        "FROM sq_video_channels ORDER BY enabled DESC, LOWER(name) ASC"
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "channel_id": str(r["channel_id"]),
            "name": str(r["name"]),
            "handle": str(r["handle"] or ""),
            "category": str(r["category"] or "Reviews"),
            "enabled": bool(r["enabled"]),
            "created_at": str(r["created_at"] or ""),
        }
        for r in rows
    ]


def add_video_channel(
    conn: sqlite3.Connection,
    query: str,
    category: str = "Creators",
) -> Dict[str, Any]:
    cid, name, handle = resolve_youtube_channel(query)
    clean_cat = category.strip() if category and category.strip() in VALID_VIDEO_CATEGORIES else "Creators"
    now = datetime.now(timezone.utc).isoformat()
    try:
        conn.execute(
            """
            INSERT INTO sq_video_channels (channel_id, name, handle, category, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (cid, name, handle or "", clean_cat, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Channel '{name}' ({cid}) is already in Video Zone.") from exc

    invalidate_sidequest_video_cache()
    row = conn.execute("SELECT * FROM sq_video_channels WHERE channel_id = ?", (cid,)).fetchone()
    return {
        "id": int(row["id"]),
        "channel_id": str(row["channel_id"]),
        "name": str(row["name"]),
        "handle": str(row["handle"] or ""),
        "category": str(row["category"] or "Creators"),
        "enabled": bool(row["enabled"]),
        "created_at": str(row["created_at"] or ""),
    }


def update_video_channel(
    conn: sqlite3.Connection,
    channel_id: str,
    *,
    enabled: Optional[bool] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM sq_video_channels WHERE channel_id = ?", (channel_id.strip(),)).fetchone()
    if row is None:
        raise LookupError("Channel not found.")
    next_enabled = int(enabled) if enabled is not None else int(row["enabled"])
    next_cat = (
        category.strip()
        if (category is not None and category.strip() in VALID_VIDEO_CATEGORIES)
        else str(row["category"] or "Reviews")
    )
    conn.execute(
        "UPDATE sq_video_channels SET enabled = ?, category = ? WHERE channel_id = ?",
        (next_enabled, next_cat, channel_id.strip()),
    )
    conn.commit()
    invalidate_sidequest_video_cache()
    refreshed = conn.execute("SELECT * FROM sq_video_channels WHERE channel_id = ?", (channel_id.strip(),)).fetchone()
    return {
        "id": int(refreshed["id"]),
        "channel_id": str(refreshed["channel_id"]),
        "name": str(refreshed["name"]),
        "handle": str(refreshed["handle"] or ""),
        "category": str(refreshed["category"] or "Reviews"),
        "enabled": bool(refreshed["enabled"]),
        "created_at": str(refreshed["created_at"] or ""),
    }


def delete_video_channel(conn: sqlite3.Connection, channel_id: str) -> bool:
    cur = conn.execute("DELETE FROM sq_video_channels WHERE channel_id = ?", (channel_id.strip(),))
    conn.commit()
    if cur.rowcount > 0:
        invalidate_sidequest_video_cache()
        return True
    return False


def _row_to_watch_later_item(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "video_key": str(r["video_key"]),
        "source": str(r["source"] or "youtube"),
        "title": str(r["title"]),
        "channel_name": str(r["channel_name"] or ""),
        "thumbnail_url": str(r["thumbnail_url"] or ""),
        "watch_url": str(r["watch_url"] or ""),
        "embed_kind": str(r["embed_kind"] or ""),
        "embed_target": str(r["embed_target"] or ""),
        "fallback_mp4_url": str(r["fallback_mp4_url"] or ""),
        "published_at": str(r["published_at"] or ""),
        "matched_game_title": str(r["matched_game_title"] or ""),
        "matched_library_id": int(r["matched_library_id"]) if r["matched_library_id"] is not None else None,
        "matched_steam_appid": int(r["matched_steam_appid"]) if r["matched_steam_appid"] is not None else None,
        "matched_companion_game_id": str(r["matched_companion_game_id"] or ""),
        "matched_status": str(r["matched_status"] or ""),
        "notes": str(r["notes"] or ""),
        "added_at": str(r["added_at"] or ""),
        "in_watch_later": True,
        "is_live": False,
        "viewer_count": None,
        "duration_sec": None,
    }


def list_watch_later(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM sq_video_watch_later ORDER BY added_at DESC").fetchall()
    return [_row_to_watch_later_item(r) for r in rows]


def add_watch_later(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    video_key = str(payload.get("video_key") or "").strip()
    if not video_key:
        raise ValueError("video_key is required.")
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sq_video_watch_later (
            video_key, source, title, channel_name, thumbnail_url, watch_url,
            embed_kind, embed_target, fallback_mp4_url, published_at,
            matched_game_title, matched_library_id, matched_steam_appid,
            matched_companion_game_id, matched_status, notes, added_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_key) DO UPDATE SET
            title = excluded.title,
            thumbnail_url = excluded.thumbnail_url,
            notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE sq_video_watch_later.notes END
        """,
        (
            video_key,
            str(payload.get("source") or "youtube"),
            str(payload.get("title") or "Untitled Video")[:240],
            str(payload.get("channel_name") or "")[:120],
            str(payload.get("thumbnail_url") or "")[:600],
            str(payload.get("watch_url") or "")[:600],
            str(payload.get("embed_kind") or "")[:32],
            str(payload.get("embed_target") or "")[:600],
            str(payload.get("fallback_mp4_url") or "")[:600],
            str(payload.get("published_at") or "")[:64],
            str(payload.get("matched_game_title") or "")[:160],
            payload.get("matched_library_id"),
            payload.get("matched_steam_appid"),
            str(payload.get("matched_companion_game_id") or "")[:80],
            str(payload.get("matched_status") or "")[:32],
            str(payload.get("notes") or "")[:400],
            now,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM sq_video_watch_later WHERE video_key = ?", (video_key,)).fetchone()
    return _row_to_watch_later_item(row)


def remove_watch_later(conn: sqlite3.Connection, video_key: str) -> bool:
    cur = conn.execute("DELETE FROM sq_video_watch_later WHERE video_key = ?", (video_key.strip(),))
    conn.commit()
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Catalog Matcher (Owned + Companion + Wishlist)
# ---------------------------------------------------------------------------


def _derive_catalog_status(
    *,
    lib_status: str = "",
    companion_id: str = "",
    is_wishlist: bool = False,
) -> str:
    st = (lib_status or "").strip().lower()
    if st == "playing":
        return "playing"
    if st == "next_up":
        return "next_up"
    if companion_id:
        return "atlas"
    if lib_status:
        return "owned"
    if is_wishlist:
        return "wishlist"
    return ""


def _build_catalog_matcher(conn: sqlite3.Connection) -> List[Tuple[re.Pattern[str], Dict[str, Any]]]:
    by_norm: Dict[str, Dict[str, Any]] = {}

    def _upsert(entry: Dict[str, Any]) -> None:
        tn = entry["norm"]
        if not tn or len(tn) < 4:
            return
        if len(tn) <= 4 and tn in _GENERIC_SHORT_TITLES:
            return
        if " " not in tn and len(tn) < 5 and tn in _GENERIC_SHORT_TITLES:
            return
        prev = by_norm.get(tn)
        if prev is None or _STATUS_PRIORITY.get(entry["matched_status"], 0) > _STATUS_PRIORITY.get(prev["matched_status"], 0):
            by_norm[tn] = entry

    for r in conn.execute(
        "SELECT id, steam_appid, title, title_norm, status, companion_game_id FROM sq_library_games WHERE hidden = 0"
    ).fetchall():
        title = str(r["title"] or "").strip()
        tn = steam_hub.norm_title(title) or str(r["title_norm"] or "")
        comp = str(r["companion_game_id"] or "")
        st = _derive_catalog_status(lib_status=str(r["status"] or "backlog"), companion_id=comp)
        _upsert(
            {
                "norm": tn,
                "matched_game_title": title,
                "matched_library_id": int(r["id"]),
                "matched_steam_appid": int(r["steam_appid"]) if r["steam_appid"] is not None else None,
                "matched_companion_game_id": comp,
                "matched_status": st,
            }
        )

    for g in conn.execute("SELECT id, name FROM sq_games").fetchall():
        title = str(g["name"] or "").strip()
        tn = steam_hub.norm_title(title)
        _upsert(
            {
                "norm": tn,
                "matched_game_title": title,
                "matched_library_id": None,
                "matched_steam_appid": None,
                "matched_companion_game_id": str(g["id"]),
                "matched_status": "atlas",
            }
        )

    for w in conn.execute("SELECT steam_appid, title, title_norm FROM sq_wishlist_items").fetchall():
        title = str(w["title"] or "").strip()
        tn = steam_hub.norm_title(title) or str(w["title_norm"] or "")
        _upsert(
            {
                "norm": tn,
                "matched_game_title": title,
                "matched_library_id": None,
                "matched_steam_appid": int(w["steam_appid"]) if w["steam_appid"] is not None else None,
                "matched_companion_game_id": "",
                "matched_status": "wishlist",
            }
        )

    ordered = sorted(by_norm.values(), key=lambda x: (-len(x["norm"]), -_STATUS_PRIORITY.get(x["matched_status"], 0)))
    compiled: List[Tuple[re.Pattern[str], Dict[str, Any]]] = []
    for item in ordered:
        compiled.append((re.compile(rf"\b{re.escape(item['norm'])}\b"), item))
    return compiled


def match_text_to_catalog(text: str, matcher: List[Tuple[re.Pattern[str], Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    norm_hay = steam_hub.norm_title(text)
    if not norm_hay:
        return None
    for rx, meta in matcher:
        if rx.search(norm_hay):
            return meta
    return None


def _apply_match_and_watch_later(
    items: List[Dict[str, Any]],
    matcher: List[Tuple[re.Pattern[str], Dict[str, Any]]],
    watch_keys: set[str],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for raw in items:
        item = dict(raw)
        if not item.get("matched_status"):
            hay = f"{item.get('title') or ''} {item.get('matched_game_title') or ''}"
            m = match_text_to_catalog(hay, matcher)
            if m:
                item["matched_game_title"] = m["matched_game_title"]
                item["matched_library_id"] = m["matched_library_id"]
                item["matched_steam_appid"] = m["matched_steam_appid"]
                item["matched_companion_game_id"] = m["matched_companion_game_id"]
                item["matched_status"] = m["matched_status"]
        item["in_watch_later"] = item["video_key"] in watch_keys
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Source 1: YouTube Gaming Creators
# ---------------------------------------------------------------------------


def _fetch_channel_atom_items(ch: Dict[str, Any]) -> List[Dict[str, Any]]:
    cid = ch["channel_id"]
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        resp.encoding = "utf-8"
        if resp.status_code != 200 or not resp.text:
            return []
        parsed = parse_youtube_atom(
            resp.text,
            channel_id=cid,
            channel_name=ch["name"],
            category=ch.get("category") or "Reviews",
        )
        out: List[Dict[str, Any]] = []
        for v in parsed[:8]:
            vid = str(v["video_id"])
            out.append(
                {
                    "video_key": f"yt:{vid}",
                    "source": "youtube",
                    "title": str(v["title"]),
                    "channel_id": cid,
                    "channel_name": str(v["channel_name"] or ch["name"]),
                    "category": str(ch.get("category") or "Reviews"),
                    "thumbnail_url": str(v.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"),
                    "watch_url": str(v.get("video_url") or f"https://www.youtube.com/watch?v={vid}"),
                    "embed_kind": "youtube",
                    "embed_target": vid,
                    "fallback_mp4_url": "",
                    "published_at": str(v.get("published_at") or ""),
                    "viewer_count": None,
                    "duration_sec": None,
                    "is_live": False,
                    "matched_game_title": "",
                    "matched_library_id": None,
                    "matched_steam_appid": None,
                    "matched_companion_game_id": "",
                    "matched_status": "",
                    "meta": {},
                }
            )
        return out
    except Exception:
        return []


def get_youtube_video_items(conn: sqlite3.Connection, *, force: bool = False) -> List[Dict[str, Any]]:
    channels = [c for c in list_video_channels(conn) if c["enabled"]]
    if not channels:
        return []
    sig = tuple(c["channel_id"] for c in channels)
    now_mono = time.monotonic()

    with _FEED_LOCK:
        if (
            not force
            and _YT_CACHE["sig"] == sig
            and (now_mono - float(_YT_CACHE["ts"])) < _YT_TTL_SEC
            and isinstance(_YT_CACHE["items"], list)
        ):
            return [dict(x) for x in _YT_CACHE["items"]]

    items: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(6, len(channels))) as pool:
        futs = [pool.submit(_fetch_channel_atom_items, ch) for ch in channels]
        for fut in as_completed(futs):
            items.extend(fut.result() or [])

    items.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
    with _FEED_LOCK:
        _YT_CACHE.update({"sig": sig, "ts": now_mono, "items": [dict(x) for x in items]})
    return items


# ---------------------------------------------------------------------------
# Source 2: Official Steam Store Trailers (1080p HLS + MP4 fallback)
# ---------------------------------------------------------------------------


def _format_trailer_cdn_url(rel_or_url: str, *, is_image: bool = False) -> str:
    clean = str(rel_or_url or "").strip()
    if not clean:
        return ""
    if clean.startswith("http"):
        return clean
    rel = clean.lstrip("/")
    if is_image:
        if not rel.startswith("steam/apps/"):
            rel = f"steam/apps/{rel}"
        return f"https://shared.fastly.steamstatic.com/store_item_assets/{rel}"
    if rel.startswith("store_trailers/"):
        return f"https://video.fastly.steamstatic.com/{rel}"
    return f"https://video.fastly.steamstatic.com/store_trailers/{rel}"


def fetch_steam_trailers_batch(api_key: str, appids: List[int]) -> Dict[int, List[Dict[str, Any]]]:
    clean_ids = sorted({int(a) for a in appids if int(a) > 0})
    out: Dict[int, List[Dict[str, Any]]] = {}
    if not clean_ids:
        return out

    for idx in range(0, len(clean_ids), 25):
        chunk = clean_ids[idx : idx + 25]
        payload = {
            "ids": [{"appid": aid} for aid in chunk],
            "context": {"language": "english", "country_code": "US", "steam_realm": 1},
            "data_request": {"include_trailers": True, "include_assets": True},
        }
        params: Dict[str, str] = {"input_json": json.dumps(payload, separators=(",", ":"))}
        if api_key.strip():
            params["key"] = api_key.strip()
        try:
            resp = requests.get(
                "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/",
                params=params,
                timeout=(6.0, 20.0),
            )
            resp.encoding = "utf-8"
            if resp.status_code >= 400:
                continue
            store_items = (resp.json().get("response") or {}).get("store_items") or []
        except Exception:
            continue

        for it in store_items:
            if not isinstance(it, dict):
                continue
            try:
                aid = int(it.get("appid") or it.get("id") or 0)
            except (TypeError, ValueError):
                continue
            if aid <= 0:
                continue
            tr_blk = it.get("trailers") or {}
            highlights = list(tr_blk.get("highlights") or []) + list(tr_blk.get("other_trailers") or [])
            parsed_trailers: List[Dict[str, Any]] = []
            for h in highlights[:6]:
                if not isinstance(h, dict):
                    continue
                tid = str(h.get("trailer_id") or h.get("trailer_base_id") or len(parsed_trailers) + 1)
                tname = str(h.get("trailer_name") or "Official Trailer").strip()
                hls_url = ""
                for ad in (h.get("adaptive_trailers") or []):
                    if isinstance(ad, dict) and ad.get("encoding") == "hls_h264" and ad.get("cdn_path"):
                        hls_url = _format_trailer_cdn_url(str(ad["cdn_path"]), is_image=False)
                        break
                mp4_url = ""
                for mc in (h.get("microtrailer") or []):
                    if isinstance(mc, dict) and mc.get("type") == "video/mp4" and mc.get("filename"):
                        mp4_url = _format_trailer_cdn_url(str(mc["filename"]), is_image=False)
                        break
                if not hls_url and not mp4_url:
                    continue
                thumb = _format_trailer_cdn_url(
                    str(h.get("screenshot_medium") or h.get("screenshot_full") or ""),
                    is_image=True,
                )
                parsed_trailers.append(
                    {
                        "trailer_id": tid,
                        "trailer_name": tname,
                        "hls_url": hls_url,
                        "mp4_url": mp4_url,
                        "thumbnail_url": thumb,
                    }
                )
            out[aid] = parsed_trailers
        if idx + 25 < len(clean_ids):
            steam_hub._rate_pause(0.25)
    return out


def _get_cached_trailers_for_appids(
    conn: sqlite3.Connection,
    appids: List[int],
    *,
    force: bool = False,
) -> Dict[int, List[Dict[str, Any]]]:
    clean_ids = sorted({int(a) for a in appids if int(a) > 0})
    result: Dict[int, List[Dict[str, Any]]] = {}
    missing: List[int] = []
    for aid in clean_ids:
        cached = None if force else steam_hub._get_cached_intel(conn, aid, "trailers", 7 * 86400)
        if isinstance(cached, list):
            result[aid] = cached
        else:
            missing.append(aid)

    if missing:
        cfg = steam_hub.get_steam_hub_settings(conn, include_secret=True)
        fetched = fetch_steam_trailers_batch(cfg.get("steam_api_key", ""), missing)
        for aid in missing:
            trs = fetched.get(aid) or []
            result[aid] = trs
            steam_hub._set_cached_intel(conn, aid, "trailers", trs)
        conn.commit()
    return result


def get_steam_trailer_items(
    conn: sqlite3.Connection,
    *,
    scope: str = "mixed",
    force: bool = False,
) -> List[Dict[str, Any]]:
    clean_scope = (scope or "mixed").strip().lower()
    targets: List[Dict[str, Any]] = []

    def _lib_rows(sql: str, lim: int) -> List[Dict[str, Any]]:
        out_rows: List[Dict[str, Any]] = []
        for r in conn.execute(sql, (lim,)).fetchall():
            out_rows.append(
                {
                    "appid": int(r["steam_appid"]),
                    "title": str(r["title"]),
                    "library_id": int(r["id"]),
                    "companion_game_id": str(r["companion_game_id"] or ""),
                    "status": _derive_catalog_status(
                        lib_status=str(r["status"] or ""),
                        companion_id=str(r["companion_game_id"] or ""),
                    ),
                    "header_image_url": str(r["header_image_url"] or ""),
                    "meta": {
                        "critic_score": r["critic_score"],
                        "review_pct": r["review_pct"],
                    },
                }
            )
        return out_rows

    def _wish_rows(lim: int) -> List[Dict[str, Any]]:
        out_rows: List[Dict[str, Any]] = []
        for w in conn.execute(
            """
            SELECT steam_appid, title, header_image_url, discount_pct, price_formatted, is_coming_soon, review_pct
            FROM sq_wishlist_items
            WHERE steam_appid > 0
            ORDER BY discount_pct DESC, is_coming_soon DESC, priority DESC, LOWER(title) ASC
            LIMIT ?
            """,
            (lim,),
        ).fetchall():
            out_rows.append(
                {
                    "appid": int(w["steam_appid"]),
                    "title": str(w["title"]),
                    "library_id": None,
                    "companion_game_id": "",
                    "status": "wishlist",
                    "header_image_url": str(w["header_image_url"] or ""),
                    "meta": {
                        "discount_pct": int(w["discount_pct"] or 0),
                        "price_formatted": str(w["price_formatted"] or ""),
                        "is_coming_soon": bool(w["is_coming_soon"]),
                        "review_pct": w["review_pct"],
                    },
                }
            )
        return out_rows

    if clean_scope == "wishlist":
        targets = _wish_rows(24)
    elif clean_scope == "playing":
        targets = _lib_rows(
            """
            SELECT id, steam_appid, title, status, companion_game_id, header_image_url, critic_score, review_pct
            FROM sq_library_games
            WHERE hidden = 0 AND steam_appid IS NOT NULL AND steam_appid > 0
              AND (status IN ('playing', 'next_up') OR companion_game_id != '' OR playtime_2weeks_min > 0)
            ORDER BY CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END, playtime_2weeks_min DESC, playtime_forever_min DESC
            LIMIT ?
            """,
            24,
        )
    elif clean_scope == "backlog":
        targets = _lib_rows(
            """
            SELECT id, steam_appid, title, status, companion_game_id, header_image_url, critic_score, review_pct
            FROM sq_library_games
            WHERE hidden = 0 AND steam_appid IS NOT NULL AND steam_appid > 0
              AND playtime_forever_min = 0 AND status IN ('backlog', 'next_up')
            ORDER BY COALESCE(critic_score, review_pct, 0) DESC, LOWER(title) ASC
            LIMIT ?
            """,
            24,
        )
    else:
        seen_ids: set[int] = set()
        for part in (
            _lib_rows(
                """
                SELECT id, steam_appid, title, status, companion_game_id, header_image_url, critic_score, review_pct
                FROM sq_library_games
                WHERE hidden = 0 AND steam_appid IS NOT NULL AND steam_appid > 0
                  AND (status IN ('playing', 'next_up') OR companion_game_id != '')
                ORDER BY CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END, playtime_forever_min DESC
                LIMIT ?
                """,
                8,
            ),
            _wish_rows(8),
            _lib_rows(
                """
                SELECT id, steam_appid, title, status, companion_game_id, header_image_url, critic_score, review_pct
                FROM sq_library_games
                WHERE hidden = 0 AND steam_appid IS NOT NULL AND steam_appid > 0
                  AND playtime_forever_min = 0 AND status = 'backlog'
                ORDER BY COALESCE(critic_score, review_pct, 0) DESC, LOWER(title) ASC
                LIMIT ?
                """,
                8,
            ),
        ):
            for row in part:
                if row["appid"] not in seen_ids:
                    seen_ids.add(row["appid"])
                    targets.append(row)

    if not targets:
        return []

    trailers_by_aid = _get_cached_trailers_for_appids(conn, [t["appid"] for t in targets], force=force)
    items: List[Dict[str, Any]] = []
    for t in targets:
        trs = trailers_by_aid.get(t["appid"]) or []
        if not trs:
            continue
        tr = trs[0]
        hls = tr.get("hls_url") or ""
        mp4 = tr.get("mp4_url") or ""
        items.append(
            {
                "video_key": f"steam:{t['appid']}:{tr['trailer_id']}",
                "source": "steam_trailer",
                "title": f"{t['title']} — {tr['trailer_name']}",
                "channel_id": "",
                "channel_name": "Official Steam Trailer",
                "category": "Trailer",
                "thumbnail_url": tr.get("thumbnail_url") or t["header_image_url"],
                "watch_url": f"https://store.steampowered.com/app/{t['appid']}/",
                "embed_kind": "hls" if hls else "mp4",
                "embed_target": hls or mp4,
                "fallback_mp4_url": mp4,
                "published_at": "",
                "viewer_count": None,
                "duration_sec": None,
                "is_live": False,
                "matched_game_title": t["title"],
                "matched_library_id": t["library_id"],
                "matched_steam_appid": t["appid"],
                "matched_companion_game_id": t["companion_game_id"],
                "matched_status": t["status"],
                "meta": t.get("meta") or {},
            }
        )
    return items


# ---------------------------------------------------------------------------
# Source 3: Twitch Live Streams & Clips (Helix API via Twitch OAuth)
# ---------------------------------------------------------------------------


def _twitch_helix_get(
    conn: Optional[sqlite3.Connection],
    client_id: str,
    access_token: str,
    path: str,
    params: Dict[str, Any],
) -> Tuple[Optional[requests.Response], str, str]:
    url = f"https://api.twitch.tv/helix/{path.lstrip('/')}"
    resp = requests.get(
        url,
        headers={"Client-ID": client_id, "Authorization": f"Bearer {access_token}"},
        params=params,
        timeout=(5.0, 10.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code == 401 and conn is not None:
        try:
            client_id, access_token = steam_hub.get_igdb_access_token(conn, force_refresh=True)
            resp = requests.get(
                url,
                headers={"Client-ID": client_id, "Authorization": f"Bearer {access_token}"},
                params=params,
                timeout=(5.0, 10.0),
            )
            resp.encoding = "utf-8"
        except Exception:
            return None, client_id, access_token
    return resp, client_id, access_token


def _resolve_twitch_game_ids(
    client_id: str,
    access_token: str,
    titles: List[str],
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Dict[str, Tuple[str, str]], str, str]:
    clean_titles = [t.strip() for t in titles if t and t.strip()][:12]
    if not clean_titles:
        return {}, client_id, access_token
    now_mono = time.monotonic()
    resolved: Dict[str, Tuple[str, str]] = {}
    missing: List[str] = []

    with _FEED_LOCK:
        for t in clean_titles:
            cached = _TWITCH_GAMES_CACHE.get(t.lower())
            if cached and (now_mono - cached[1]) < _TWITCH_GAMES_TTL_SEC:
                if cached[0]:
                    resolved[t.lower()] = (cached[0], t)
            else:
                missing.append(t)

    if missing:
        try:
            resp, client_id, access_token = _twitch_helix_get(
                conn,
                client_id,
                access_token,
                "games",
                {"name": missing[:10]},
            )
            if resp is not None and resp.status_code == 200:
                rows = (resp.json() or {}).get("data") or []
                found_map = {str(g.get("name") or "").lower(): (str(g.get("id") or ""), str(g.get("name") or "")) for g in rows if g.get("id")}
                with _FEED_LOCK:
                    expired = [
                        k for k, (_, ts) in _TWITCH_GAMES_CACHE.items()
                        if (now_mono - ts) >= _TWITCH_GAMES_TTL_SEC
                    ]
                    for k in expired:
                        _TWITCH_GAMES_CACHE.pop(k, None)
                    for t in missing:
                        hit = found_map.get(t.lower())
                        _TWITCH_GAMES_CACHE[t.lower()] = (hit[0] if hit else "", now_mono)
                        if hit:
                            resolved[t.lower()] = hit
                    if len(_TWITCH_GAMES_CACHE) > _MAX_TWITCH_GAMES_ENTRIES:
                        overflow = len(_TWITCH_GAMES_CACHE) - _MAX_TWITCH_GAMES_ENTRIES
                        for oldest_key in sorted(
                            _TWITCH_GAMES_CACHE, key=lambda k: _TWITCH_GAMES_CACHE[k][1]
                        )[:overflow]:
                            _TWITCH_GAMES_CACHE.pop(oldest_key, None)
        except Exception:
            pass
    return resolved, client_id, access_token


def _format_twitch_thumb(url: str, width: int = 640, height: int = 360) -> str:
    return (url or "").replace("{width}", str(width)).replace("{height}", str(height))


def _fetch_twitch_for_games(
    client_id: str,
    access_token: str,
    game_map: Dict[str, Tuple[str, str]],
    *,
    conn: Optional[sqlite3.Connection] = None,
    streams_limit: int = 16,
    clips_per_game: int = 3,
    max_clip_games: int = 4,
) -> List[Dict[str, Any]]:
    game_ids = [v[0] for v in game_map.values() if v[0]][:10]
    if not game_ids:
        return []
    out: List[Dict[str, Any]] = []

    try:
        rs, client_id, access_token = _twitch_helix_get(
            conn,
            client_id,
            access_token,
            "streams",
            {"game_id": game_ids, "first": min(25, streams_limit)},
        )
        if rs is not None and rs.status_code == 200:
            for s in (rs.json() or {}).get("data") or []:
                login = str(s.get("user_login") or "").strip()
                if not login:
                    continue
                gname = str(s.get("game_name") or "").strip()
                out.append(
                    {
                        "video_key": f"tw_live:{login}:{s.get('id') or ''}",
                        "source": "twitch_stream",
                        "title": str(s.get("title") or f"{s.get('user_name')} playing {gname}").strip(),
                        "channel_id": str(s.get("user_id") or login),
                        "channel_name": str(s.get("user_name") or login),
                        "category": gname or "Twitch Live",
                        "thumbnail_url": _format_twitch_thumb(str(s.get("thumbnail_url") or "")),
                        "watch_url": f"https://www.twitch.tv/{login}",
                        "embed_kind": "twitch_stream",
                        "embed_target": login,
                        "fallback_mp4_url": "",
                        "published_at": str(s.get("started_at") or ""),
                        "viewer_count": int(s.get("viewer_count") or 0),
                        "duration_sec": None,
                        "is_live": True,
                        "matched_game_title": gname,
                        "matched_library_id": None,
                        "matched_steam_appid": None,
                        "matched_companion_game_id": "",
                        "matched_status": "",
                        "meta": {"language": str(s.get("language") or "")},
                    }
                )
    except Exception:
        pass

    for gid in game_ids[:max_clip_games]:
        try:
            rc, client_id, access_token = _twitch_helix_get(
                conn,
                client_id,
                access_token,
                "clips",
                {"game_id": gid, "first": clips_per_game},
            )
            if rc is None or rc.status_code != 200:
                continue
            gname = next((nm for (_gid, nm) in game_map.values() if _gid == gid), "Twitch Clip")
            for c in (rc.json() or {}).get("data") or []:
                cid_str = str(c.get("id") or "").strip()
                if not cid_str:
                    continue
                dur = c.get("duration")
                out.append(
                    {
                        "video_key": f"tw_clip:{cid_str}",
                        "source": "twitch_clip",
                        "title": str(c.get("title") or f"{gname} Clip").strip(),
                        "channel_id": str(c.get("broadcaster_id") or ""),
                        "channel_name": str(c.get("broadcaster_name") or "").strip(),
                        "category": gname,
                        "thumbnail_url": str(c.get("thumbnail_url") or ""),
                        "watch_url": str(c.get("url") or f"https://clips.twitch.tv/{cid_str}"),
                        "embed_kind": "twitch_clip",
                        "embed_target": cid_str,
                        "fallback_mp4_url": "",
                        "published_at": str(c.get("created_at") or ""),
                        "viewer_count": int(c.get("view_count") or 0),
                        "duration_sec": int(round(float(dur))) if dur is not None else None,
                        "is_live": False,
                        "matched_game_title": gname,
                        "matched_library_id": None,
                        "matched_steam_appid": None,
                        "matched_companion_game_id": "",
                        "matched_status": "",
                        "meta": {},
                    }
                )
        except Exception:
            continue
    return out


def get_twitch_video_items(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    game_titles: Optional[List[str]] = None,
) -> Dict[str, Any]:
    try:
        client_id, access_token = steam_hub.get_igdb_access_token(conn)
    except ValueError:
        return {"configured": False, "items": []}

    if game_titles is None:
        titles: List[str] = []
        seen: set[str] = set()
        for r in conn.execute(
            """
            SELECT title FROM sq_library_games
            WHERE hidden = 0 AND (status IN ('playing', 'next_up') OR companion_game_id != '')
            ORDER BY CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END, playtime_2weeks_min DESC, playtime_forever_min DESC
            LIMIT 8
            """
        ).fetchall():
            t = str(r["title"] or "").strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                titles.append(t)
        for w in conn.execute(
            "SELECT title FROM sq_wishlist_items ORDER BY discount_pct DESC, priority DESC LIMIT 4"
        ).fetchall():
            t = str(w["title"] or "").strip()
            if t and t.lower() not in seen and len(titles) < 10:
                seen.add(t.lower())
                titles.append(t)
    else:
        titles = [t.strip() for t in game_titles if t and t.strip()][:10]

    if not titles:
        return {"configured": True, "items": []}

    sig = tuple(t.lower() for t in titles)
    now_mono = time.monotonic()
    with _FEED_LOCK:
        if (
            not force
            and _TWITCH_FEED_CACHE["sig"] == sig
            and (now_mono - float(_TWITCH_FEED_CACHE["ts"])) < _TWITCH_STREAM_TTL_SEC
            and isinstance(_TWITCH_FEED_CACHE["streams"], list)
        ):
            return {"configured": True, "items": [dict(x) for x in _TWITCH_FEED_CACHE["streams"]]}

    gmap, client_id, access_token = _resolve_twitch_game_ids(client_id, access_token, titles, conn=conn)
    items = _fetch_twitch_for_games(client_id, access_token, gmap, conn=conn)
    with _FEED_LOCK:
        _TWITCH_FEED_CACHE.update({"sig": sig, "ts": now_mono, "streams": [dict(x) for x in items]})
    return {"configured": True, "items": items}


# ---------------------------------------------------------------------------
# Unified Aggregators
# ---------------------------------------------------------------------------


def get_video_zone_feed(
    conn: sqlite3.Connection,
    *,
    tab: str = "all",
    my_games_only: bool = False,
    trailer_scope: str = "mixed",
    channel_id: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    clean_tab = (tab or "all").strip().lower()
    channels = list_video_channels(conn)
    watch_later_items = list_watch_later(conn)
    watch_keys = {w["video_key"] for w in watch_later_items}
    matcher = _build_catalog_matcher(conn)

    yt_items: List[Dict[str, Any]] = []
    trailer_items: List[Dict[str, Any]] = []
    twitch_items: List[Dict[str, Any]] = []

    cfg = steam_hub.get_steam_hub_settings(conn, include_secret=False)
    twitch_configured = bool(cfg.get("has_igdb_credentials"))

    if clean_tab == "watch_later":
        raw_feed = watch_later_items
    else:
        if clean_tab in ("all", "youtube"):
            yt_items = get_youtube_video_items(conn, force=force)
        if clean_tab in ("all", "trailers"):
            trailer_items = get_steam_trailer_items(conn, scope=trailer_scope, force=force)
        if clean_tab in ("all", "twitch"):
            tw_res = get_twitch_video_items(conn, force=force)
            twitch_configured = bool(tw_res["configured"])
            twitch_items = list(tw_res["items"])

        if clean_tab == "youtube":
            raw_feed = yt_items
        elif clean_tab == "trailers":
            raw_feed = trailer_items
        elif clean_tab == "twitch":
            raw_feed = twitch_items
        else:
            # Interleave smoothly across sources so 'All' doesn't bury trailers/Twitch beneath YouTube
            yt_bucket = yt_items[:36]
            tr_bucket = trailer_items[:16]
            tw_bucket = twitch_items[:16]
            mixed: List[Dict[str, Any]] = []
            max_len = max(len(yt_bucket), len(tr_bucket), len(tw_bucket), 0)
            for i in range(max_len):
                if i < len(yt_bucket):
                    mixed.append(yt_bucket[i])
                if i < len(tr_bucket):
                    mixed.append(tr_bucket[i])
                if i < len(tw_bucket):
                    mixed.append(tw_bucket[i])
            raw_feed = mixed

    items = _apply_match_and_watch_later(raw_feed, matcher, watch_keys)

    if channel_id.strip():
        cid = channel_id.strip()
        items = [it for it in items if it.get("channel_id") == cid]
    if my_games_only:
        items = [it for it in items if bool(it.get("matched_status"))]

    return {
        "tab": clean_tab,
        "twitch_configured": twitch_configured,
        "channels": channels,
        "watch_later_count": len(watch_later_items),
        "counts": {
            "youtube": len(yt_items),
            "trailers": len(trailer_items),
            "twitch": len(twitch_items),
            "watch_later": len(watch_later_items),
        },
        "items": items,
    }


def get_game_videos(
    conn: sqlite3.Connection,
    *,
    steam_appid: Optional[int] = None,
    title: str = "",
    library_id: Optional[int] = None,
    force: bool = False,
) -> Dict[str, Any]:
    game_title = title.strip()
    comp_id = ""
    lib_status = ""
    header_img = ""

    if library_id:
        r = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(library_id),)).fetchone()
        if r:
            game_title = game_title or str(r["title"])
            steam_appid = steam_appid or (int(r["steam_appid"]) if r["steam_appid"] is not None else None)
            comp_id = str(r["companion_game_id"] or "")
            lib_status = str(r["status"] or "")
            header_img = str(r["header_image_url"] or "")
    elif steam_appid:
        r = conn.execute("SELECT * FROM sq_library_games WHERE steam_appid = ?", (int(steam_appid),)).fetchone()
        if r:
            library_id = int(r["id"])
            game_title = game_title or str(r["title"])
            comp_id = str(r["companion_game_id"] or "")
            lib_status = str(r["status"] or "")
            header_img = str(r["header_image_url"] or "")

    status_badge = _derive_catalog_status(lib_status=lib_status, companion_id=comp_id) or "owned"
    watch_later = list_watch_later(conn)
    watch_keys = {w["video_key"] for w in watch_later}
    norm_g = steam_hub.norm_title(game_title)
    title_rx = re.compile(rf"\b{re.escape(norm_g)}\b") if norm_g and len(norm_g) >= 3 else None

    trailers: List[Dict[str, Any]] = []
    if steam_appid and int(steam_appid) > 0:
        tr_map = _get_cached_trailers_for_appids(conn, [int(steam_appid)], force=force)
        for tr in (tr_map.get(int(steam_appid)) or [])[:4]:
            hls = tr.get("hls_url") or ""
            mp4 = tr.get("mp4_url") or ""
            vkey = f"steam:{int(steam_appid)}:{tr['trailer_id']}"
            trailers.append(
                {
                    "video_key": vkey,
                    "source": "steam_trailer",
                    "title": tr["trailer_name"] or f"{game_title} Trailer",
                    "channel_id": "",
                    "channel_name": "Official Steam Trailer",
                    "category": "Trailer",
                    "thumbnail_url": tr.get("thumbnail_url") or header_img,
                    "watch_url": f"https://store.steampowered.com/app/{int(steam_appid)}/",
                    "embed_kind": "hls" if hls else "mp4",
                    "embed_target": hls or mp4,
                    "fallback_mp4_url": mp4,
                    "published_at": "",
                    "viewer_count": None,
                    "duration_sec": None,
                    "is_live": False,
                    "matched_game_title": game_title,
                    "matched_library_id": library_id,
                    "matched_steam_appid": int(steam_appid),
                    "matched_companion_game_id": comp_id,
                    "matched_status": status_badge,
                    "in_watch_later": vkey in watch_keys,
                    "meta": {},
                }
            )

    youtube_matches: List[Dict[str, Any]] = []
    if title_rx:
        for yv in get_youtube_video_items(conn, force=False):
            if title_rx.search(steam_hub.norm_title(yv.get("title") or "")):
                item = dict(yv)
                item["matched_game_title"] = game_title
                item["matched_library_id"] = library_id
                item["matched_steam_appid"] = steam_appid
                item["matched_companion_game_id"] = comp_id
                item["matched_status"] = status_badge
                item["in_watch_later"] = item["video_key"] in watch_keys
                youtube_matches.append(item)

    twitch_matches: List[Dict[str, Any]] = []
    cfg = steam_hub.get_steam_hub_settings(conn, include_secret=False)
    twitch_configured = bool(cfg.get("has_igdb_credentials"))
    if game_title and twitch_configured:
        cache_aid = int(steam_appid) if steam_appid and int(steam_appid) > 0 else 0
        cached_tw = None if (force or cache_aid <= 0) else steam_hub._get_cached_intel(conn, cache_aid, "twitch_videos", 600)
        if isinstance(cached_tw, list):
            twitch_matches = [dict(x) for x in cached_tw]
        else:
            tw_res = get_twitch_video_items(conn, force=True, game_titles=[game_title])
            twitch_configured = bool(tw_res["configured"])
            twitch_matches = list(tw_res["items"])[:6]
            if cache_aid > 0:
                steam_hub._set_cached_intel(conn, cache_aid, "twitch_videos", twitch_matches)
                conn.commit()
        for tm in twitch_matches:
            tm["matched_game_title"] = game_title
            tm["matched_library_id"] = library_id
            tm["matched_steam_appid"] = steam_appid
            tm["matched_companion_game_id"] = comp_id
            tm["matched_status"] = status_badge
            tm["in_watch_later"] = tm["video_key"] in watch_keys

    saved_matches = [
        w
        for w in watch_later
        if (steam_appid and w.get("matched_steam_appid") == int(steam_appid))
        or (title_rx and title_rx.search(steam_hub.norm_title(f"{w.get('title') or ''} {w.get('matched_game_title') or ''}")))
    ]

    return {
        "title": game_title,
        "steam_appid": steam_appid,
        "twitch_configured": twitch_configured,
        "trailers": trailers,
        "youtube": youtube_matches,
        "twitch": twitch_matches,
        "saved": saved_matches,
    }


# ---------------------------------------------------------------------------
# Quest-to-YouTube Walkthrough Guides (Per-Game Toggle + 7-Day Cache)
# ---------------------------------------------------------------------------

_QUEST_VIDEO_CACHE_TTL_SEC = 7 * 86400
_YT_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_INITIAL_DATA_RE = re.compile(r"var\s+ytInitialData\s*=\s*(\{.+?\})\s*;\s*</script>", re.DOTALL)
_YT_INITIAL_DATA_ALT_RE = re.compile(r"window\[\"ytInitialData\"\]\s*=\s*(\{.+?\})\s*;\s*", re.DOTALL)
_QUEST_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "that", "this", "what", "when",
    "where", "quest", "main", "side", "story", "part", "act", "chapter", "find",
    "talk", "meet", "kill", "defeat", "clear", "explore", "help", "save", "take",
}


def _extract_yt_text(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    simple = node.get("simpleText")
    if isinstance(simple, str) and simple.strip():
        return simple.strip()
    runs = node.get("runs")
    if isinstance(runs, list):
        text = "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict)).strip()
        if text:
            return text
    return ""


def _iter_video_renderers(obj: Any):
    if isinstance(obj, dict):
        vr = obj.get("videoRenderer")
        if isinstance(vr, dict):
            yield vr
        for val in obj.values():
            if isinstance(val, (dict, list)):
                yield from _iter_video_renderers(val)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                yield from _iter_video_renderers(item)


def parse_youtube_search_html(html_text: str, limit: int = 4) -> List[Dict[str, Any]]:
    if not html_text:
        return []
    payload: Any = None
    for rx in (_YT_INITIAL_DATA_RE, _YT_INITIAL_DATA_ALT_RE):
        m = rx.search(html_text)
        if m:
            try:
                payload = json.loads(m.group(1))
                break
            except Exception:
                continue

    results: List[Dict[str, Any]] = []
    seen: set[str] = set()
    max_items = max(1, min(20, int(limit or 4)))

    if isinstance(payload, dict):
        for vr in _iter_video_renderers(payload):
            vid = str(vr.get("videoId") or "").strip()
            if not _YT_VIDEO_ID_RE.match(vid) or vid in seen:
                continue
            title = _extract_yt_text(vr.get("title"))
            if not title:
                continue
            channel_name = (
                _extract_yt_text(vr.get("ownerText"))
                or _extract_yt_text(vr.get("longBylineText"))
                or _extract_yt_text(vr.get("shortBylineText"))
                or "YouTube"
            )
            duration_text = _extract_yt_text(vr.get("lengthText"))
            view_count_text = (
                _extract_yt_text(vr.get("shortViewCountText"))
                or _extract_yt_text(vr.get("viewCountText"))
            )
            published_text = _extract_yt_text(vr.get("publishedTimeText"))
            seen.add(vid)
            results.append(
                {
                    "video_key": f"yt:{vid}",
                    "video_id": vid,
                    "source": "youtube",
                    "title": title[:220],
                    "channel_name": channel_name[:120],
                    "duration_text": duration_text[:40],
                    "view_count_text": view_count_text[:60],
                    "published_text": published_text[:60],
                    "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "watch_url": f"https://www.youtube.com/watch?v={vid}",
                    "embed_kind": "youtube",
                    "embed_target": vid,
                    "from_subscribed": False,
                }
            )
            if len(results) >= max_items:
                break

    return results


def _read_game_data_dict(conn: sqlite3.Connection, game_id: str, data_key: str) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT payload_json FROM sq_game_data WHERE game_id = ? AND data_key = ?",
        (game_id, data_key),
    ).fetchone()
    if not row:
        return {}
    try:
        parsed = json.loads(row["payload_json"] or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _write_game_data_dict(conn: sqlite3.Connection, game_id: str, data_key: str, payload: Dict[str, Any]) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sq_game_data (game_id, data_key, payload_json, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(game_id, data_key) DO UPDATE SET payload_json = excluded.payload_json, updated_at = excluded.updated_at
        """,
        (game_id, data_key, json.dumps(payload), now_iso),
    )
    conn.commit()


def get_quest_videos_enabled(conn: sqlite3.Connection, game_id: str) -> bool:
    gid = (game_id or "").strip()
    data = _read_game_data_dict(conn, gid, "quest_videos_settings")
    if "enabled" in data:
        return bool(data["enabled"])
    return gid == "crimson-desert"


def set_quest_videos_enabled(conn: sqlite3.Connection, game_id: str, enabled: bool) -> bool:
    gid = (game_id or "").strip()
    game_row = conn.execute("SELECT id FROM sq_games WHERE id = ?", (gid,)).fetchone()
    if game_row is None:
        raise LookupError(f"Companion game '{gid}' not found.")
    flag = bool(enabled)
    _write_game_data_dict(
        conn,
        gid,
        "quest_videos_settings",
        {"enabled": flag, "updated_at": datetime.now(timezone.utc).isoformat()},
    )
    return flag


def _fetch_youtube_search_html(query: str) -> str:
    if os.environ.get("CREDENZA_TESTING") == "1":
        return ""
    url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
    headers = {
        **_HEADERS,
        "Accept-Language": "en-US,en;q=0.9",
    }
    resp = requests.get(url, headers=headers, timeout=10)
    resp.encoding = "utf-8"
    if resp.status_code != 200:
        raise RuntimeError(f"YouTube search returned HTTP {resp.status_code}")
    return resp.text or ""


def find_quest_walkthrough_videos(
    conn: sqlite3.Connection,
    game_id: str,
    quest_id: str,
    *,
    force: bool = False,
    limit: int = 4,
) -> Dict[str, Any]:
    gid = (game_id or "").strip()
    qid = (quest_id or "").strip()
    game_row = conn.execute("SELECT id, name FROM sq_games WHERE id = ?", (gid,)).fetchone()
    if game_row is None:
        raise LookupError(f"Companion game '{gid}' not found.")
    quest_row = conn.execute(
        "SELECT id, title, video_id, video_url, video_title FROM sq_quests WHERE game_id = ? AND id = ?",
        (gid, qid),
    ).fetchone()
    if quest_row is None:
        raise LookupError(f"Quest '{qid}' not found in '{gid}'.")

    game_name = str(game_row["name"] or gid).strip()
    quest_title = str(quest_row["title"] or "").strip()
    query = f"{game_name} {quest_title} walkthrough guide".strip()
    pinned_vid = str(quest_row["video_id"] or "").strip()
    pinned = (
        {
            "video_id": pinned_vid,
            "video_url": str(quest_row["video_url"] or f"https://www.youtube.com/watch?v={pinned_vid}"),
            "video_title": str(quest_row["video_title"] or ""),
        }
        if pinned_vid
        else None
    )

    max_items = max(1, min(10, int(limit or 4)))
    cache = _read_game_data_dict(conn, gid, "quest_videos_cache")
    now_epoch = time.time()
    entry = cache.get(qid)
    if (
        not force
        and isinstance(entry, dict)
        and isinstance(entry.get("videos"), list)
        and (now_epoch - float(entry.get("ts") or 0)) < _QUEST_VIDEO_CACHE_TTL_SEC
    ):
        return {
            "quest_id": qid,
            "game_id": gid,
            "query": str(entry.get("query") or query),
            "cached": True,
            "pinned": pinned,
            "videos": entry["videos"][:max_items],
            "error": "",
        }

    # Check subscribed Video Zone items first for instant matches
    sub_matches: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    game_norm = steam_hub.norm_title(game_name)
    quest_tokens = [
        tok for tok in re.findall(r"[a-z0-9]+", steam_hub.norm_title(quest_title))
        if len(tok) >= 4 and tok not in _QUEST_STOPWORDS
    ]
    if game_norm and quest_tokens:
        try:
            yt_feed = get_youtube_video_items(conn, force=False)
        except Exception:
            yt_feed = []
        for yv in yt_feed:
            yt_norm = steam_hub.norm_title(yv.get("title") or "")
            if game_norm not in yt_norm:
                continue
            token_hits = sum(1 for tok in quest_tokens if tok in yt_norm)
            if token_hits >= 1 and (len(quest_tokens) == 1 or token_hits >= 2):
                vid = str(yv.get("embed_target") or "").strip()
                if _YT_VIDEO_ID_RE.match(vid) and vid not in seen_ids:
                    seen_ids.add(vid)
                    sub_matches.append(
                        {
                            "video_key": f"yt:{vid}",
                            "video_id": vid,
                            "source": "youtube",
                            "title": str(yv.get("title") or ""),
                            "channel_name": str(yv.get("channel_name") or "Subscribed Creator"),
                            "duration_text": "",
                            "view_count_text": "",
                            "published_text": str(yv.get("published_at") or "")[:10],
                            "thumbnail_url": str(yv.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"),
                            "watch_url": str(yv.get("watch_url") or f"https://www.youtube.com/watch?v={vid}"),
                            "embed_kind": "youtube",
                            "embed_target": vid,
                            "from_subscribed": True,
                        }
                    )

    error_msg = ""
    search_matches: List[Dict[str, Any]] = []
    if len(sub_matches) < max_items:
        try:
            html_text = _fetch_youtube_search_html(query)
            parsed = parse_youtube_search_html(html_text, limit=max_items * 2)
            for item in parsed:
                vid = item["video_id"]
                if vid in seen_ids:
                    continue
                seen_ids.add(vid)
                search_matches.append(item)
        except Exception as exc:
            error_msg = str(exc)[:200]

    combined = (sub_matches + search_matches)[:max_items]
    if combined or not error_msg:
        cache[qid] = {
            "ts": now_epoch,
            "query": query,
            "videos": combined,
        }
        _write_game_data_dict(conn, gid, "quest_videos_cache", cache)

    return {
        "quest_id": qid,
        "game_id": gid,
        "query": query,
        "cached": False,
        "pinned": pinned,
        "videos": combined,
        "error": error_msg,
    }
