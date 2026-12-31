from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import math
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests
import yfinance as yf

from ...core.alpha_lock import is_alpha_unlocked_in_context
from ...core.url_safety import validate_outbound_url
from ...core.media_feeds import parse_feed_xml
from .polymarket import fetch_polymarket_markets, get_polymarket_updated_at, invalidate_polymarket_cache
from .theaters import (
    STRATEGIC_SITES,
    TACTICAL_OVERLAYS,
    THEATER_BY_ID,
    THEATERS,
    classify_and_geocode_article,
    classify_category,
    classify_theater,
    geocode_text,
    get_all_theaters,
    get_regional_theater_ids,
    get_theater_map,
    is_conflict_relevant,
    list_custom_theaters,
    score_severity,
)
from .watches import get_local_daily_timeline, record_daily_theater_metrics

CACHE_TTL_SECONDS = 600
DEGRADED_TTL_SECONDS = 60
GDELT_429_COOLDOWN_SECONDS = 60
RSS_FETCH_TIMEOUT_SECONDS = 5
MAX_ITEMS_PER_FEED = 20
MAX_ARTICLE_AGE_DAYS = 14
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

from ...core.cache_utils import BoundedTTLCache

_INTEL_LOCK = threading.Lock()
_REFRESH_LOCK = threading.Lock()
_SNAPSHOT_DB_LOCK = threading.Lock()
_GDELT_GEO_CACHE: BoundedTTLCache[Tuple[str, str], Tuple[datetime, List[Dict[str, Any]], bool]] = BoundedTTLCache(maxsize=256)
_GDELT_TIMELINE_CACHE: BoundedTTLCache[Tuple[str, str], Tuple[datetime, List[Dict[str, Any]], bool]] = BoundedTTLCache(maxsize=256)
_GDELT_COOLDOWN_UNTIL: Optional[datetime] = None
_RSS_CACHE: Dict[str, Any] = {
    "sig": None,
    "ts": None,
    "data": None,
    "degraded": False,
    "feeds_total": 0,
    "feeds_ok": 0,
    "feeds_failed": 0,
}
_MARKET_PROXY_CACHE: Dict[str, Any] = {"ts": None, "data": None}
_FEED_HEALTH: Dict[int, Dict[str, Any]] = {}


def _default_refresh_state() -> Dict[str, Any]:
    return {
        "running": False,
        "stage": "idle",
        "mode": "fast",
        "started_at": None,
        "finished_at": None,
        "last_rss_at": None,
        "last_market_at": None,
        "last_polymarket_at": None,
        "last_gdelt_at": None,
        "feeds_total": 0,
        "feeds_ok": 0,
        "feeds_failed": 0,
        "articles_count": 0,
        "polymarket_count": 0,
        "gdelt_timelines_warmed": 0,
        "gdelt_geo_count": 0,
        "error": None,
        "revision": 0,
    }


_REFRESH_STATE: Dict[str, Any] = _default_refresh_state()

_LINK_HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

MARKET_PROXIES: List[Dict[str, Any]] = [
    {"symbol": "CL=F", "name": "WTI Crude Oil", "group": "Energy", "theaters": ["iran_me", "africa_other", "americas_latam"]},
    {"symbol": "BZ=F", "name": "Brent Crude Oil", "group": "Energy", "theaters": ["iran_me", "ukraine", "africa_other", "americas_latam"]},
    {"symbol": "XLE", "name": "Energy Select SPDR", "group": "Energy", "theaters": ["iran_me", "africa_other", "americas_latam", "us_domestic"]},
    {"symbol": "GLD", "name": "SPDR Gold Shares", "group": "Safe Haven", "theaters": ["global", "iran_me", "korea", "americas_latam", "us_domestic"]},
    {"symbol": "^VIX", "name": "CBOE Volatility Index", "group": "Safe Haven", "theaters": ["global", "iran_me", "indo_pacific", "us_domestic"]},
    {"symbol": "TLT", "name": "20+ Yr Treasury ETF", "group": "Safe Haven", "theaters": ["global", "us_domestic"]},
    {"symbol": "ITA", "name": "US Aerospace & Defense", "group": "Defense", "theaters": ["ukraine", "iran_me", "korea", "indo_pacific", "us_domestic"]},
    {"symbol": "LMT", "name": "Lockheed Martin", "group": "Defense", "theaters": ["ukraine", "iran_me", "indo_pacific"]},
    {"symbol": "RTX", "name": "RTX Corp", "group": "Defense", "theaters": ["ukraine", "iran_me"]},
    {"symbol": "NOC", "name": "Northrop Grumman", "group": "Defense", "theaters": ["korea", "indo_pacific", "ukraine"]},
    {"symbol": "SMH", "name": "VanEck Semiconductor", "group": "Semis / Indo-Pacific", "theaters": ["indo_pacific", "korea"]},
    {"symbol": "TSM", "name": "TSMC ADR", "group": "Semis / Indo-Pacific", "theaters": ["indo_pacific"]},
    {"symbol": "WEAT", "name": "Teucrium Wheat ETF", "group": "Agriculture", "theaters": ["ukraine", "americas_latam"]},
    {"symbol": "BDRY", "name": "Breakwave Dry Bulk Shipping ETF", "group": "Shipping / Freight", "theaters": ["iran_me", "africa_other", "indo_pacific", "ukraine"]},
    {"symbol": "ZIM", "name": "ZIM Integrated Shipping", "group": "Shipping / Freight", "theaters": ["iran_me", "africa_other", "indo_pacific"]},
    {"symbol": "NG=F", "name": "Henry Hub Natural Gas", "group": "Energy", "theaters": ["ukraine", "iran_me", "us_domestic"]},
]


def invalidate_sitroom_intel_caches() -> None:
    global _GDELT_COOLDOWN_UNTIL
    with _INTEL_LOCK:
        _GDELT_GEO_CACHE.clear()
        _GDELT_TIMELINE_CACHE.clear()
        _GDELT_COOLDOWN_UNTIL = None
        _RSS_CACHE.update({
            "sig": None,
            "ts": None,
            "data": None,
            "degraded": False,
            "feeds_total": 0,
            "feeds_ok": 0,
            "feeds_failed": 0,
        })
        _MARKET_PROXY_CACHE.update({"ts": None, "data": None})
        _FEED_HEALTH.clear()
    invalidate_polymarket_cache()
    try:
        from .crosscheck import invalidate_crosscheck_caches

        invalidate_crosscheck_caches()
    except Exception:
        pass
    try:
        from .domestic_intel import invalidate_domestic_intel_caches

        invalidate_domestic_intel_caches()
    except Exception:
        pass
    with _REFRESH_LOCK:
        if not _REFRESH_STATE["running"]:
            _REFRESH_STATE.clear()
            _REFRESH_STATE.update(_default_refresh_state())


def _is_gdelt_in_cooldown(now: datetime) -> bool:
    with _INTEL_LOCK:
        return _GDELT_COOLDOWN_UNTIL is not None and now < _GDELT_COOLDOWN_UNTIL


def _trigger_gdelt_cooldown(now: datetime) -> None:
    global _GDELT_COOLDOWN_UNTIL
    with _INTEL_LOCK:
        _GDELT_COOLDOWN_UNTIL = now + timedelta(seconds=GDELT_429_COOLDOWN_SECONDS)


def _load_snapshot(conn: Optional[sqlite3.Connection], cache_key: str) -> Optional[Tuple[datetime, Any]]:
    if conn is None:
        return None
    try:
        with _SNAPSHOT_DB_LOCK:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM sitroom_snapshot_cache WHERE cache_key = ?",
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


def _save_snapshot(conn: Optional[sqlite3.Connection], cache_key: str, data: Any, ts: datetime) -> None:
    if conn is None:
        return
    try:
        payload = json.dumps(data)
        updated_at = ts.isoformat()
        with _SNAPSHOT_DB_LOCK:
            conn.execute(
                """
                INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (cache_key, payload, updated_at),
            )
            conn.commit()
    except Exception:
        pass


def _clear_snapshot(conn: Optional[sqlite3.Connection], cache_key: str) -> None:
    if conn is None:
        return
    try:
        with _SNAPSHOT_DB_LOCK:
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = ?", (cache_key,))
            conn.commit()
    except Exception:
        pass


def _make_id(prefix: str, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _parse_gdelt_links(html_snippet: str) -> Tuple[List[Dict[str, str]], str]:
    links: List[Dict[str, str]] = []
    if not html_snippet:
        return links, ""
    for href, label in _LINK_HREF_RE.findall(html_snippet):
        clean_title = html.unescape(_WS_RE.sub(" ", _TAG_STRIP_RE.sub(" ", label))).strip()
        clean_url = html.unescape(href).strip()
        if clean_title and clean_url.startswith(("http://", "https://")):
            links.append({"title": clean_title, "url": clean_url})
    if links:
        return links[:5], links[0]["title"]
    fallback = html.unescape(_WS_RE.sub(" ", _TAG_STRIP_RE.sub(" ", html_snippet))).strip()
    return [], fallback[:180]


def fetch_gdelt_geo_events(
    theater_id: str = "global",
    timespan: str = "72h",
    force: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    theater_map = get_theater_map(conn)
    custom_theaters = list_custom_theaters(conn)
    th_id = theater_id if theater_id in theater_map else "global"
    win = timespan if timespan in ("24h", "72h", "7d", "30d") else "72h"
    now = datetime.now(timezone.utc)
    snap_key = f"gdelt_geo:{th_id}:{win}"

    stale_events: Optional[List[Dict[str, Any]]] = None
    with _INTEL_LOCK:
        cached = _GDELT_GEO_CACHE.get((th_id, win))
        if cached is not None:
            ts, data, cached_degraded = cached
            stale_events = data if data else None
            ttl = DEGRADED_TTL_SECONDS if cached_degraded else CACHE_TTL_SECONDS
            if not force and (now - ts).total_seconds() < ttl:
                return [dict(x) for x in data], cached_degraded

    snap = _load_snapshot(conn, snap_key)
    if snap is not None:
        snap_ts, snap_data = snap
        if isinstance(snap_data, list) and snap_data:
            if not force and (now - snap_ts).total_seconds() < CACHE_TTL_SECONDS:
                with _INTEL_LOCK:
                    _GDELT_GEO_CACHE[(th_id, win)] = (snap_ts, snap_data, False)
                return [dict(x) for x in snap_data], False
            if stale_events is None:
                stale_events = snap_data

    th = theater_map[th_id]
    events: List[Dict[str, Any]] = []
    degraded = False
    if _is_gdelt_in_cooldown(now):
        degraded = True
    else:
        try:
            resp = requests.get(
                "https://api.gdeltproject.org/api/v2/geo/geo",
                params={
                    "query": th["gdelt_query"],
                    "mode": "pointdata",
                    "format": "geojson",
                    "timespan": win,
                },
                headers=_HEADERS,
                timeout=12,
            )
            if resp.status_code == 429:
                _trigger_gdelt_cooldown(now)
                degraded = True
            elif resp.status_code != 200:
                degraded = True
            else:
                payload = resp.json()
                features = payload.get("features") if isinstance(payload, dict) else []
                for feat in (features or [])[:150]:
                    if not isinstance(feat, dict):
                        continue
                    geom = feat.get("geometry") or {}
                    coords = geom.get("coordinates") or []
                    if not isinstance(coords, list) or len(coords) < 2:
                        continue
                    try:
                        lng = float(coords[0])
                        lat = float(coords[1])
                    except (TypeError, ValueError):
                        continue
                    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
                        continue

                    props = feat.get("properties") or {}
                    loc_name = html.unescape(str(props.get("name") or "").strip()) or "Conflict Cluster"
                    try:
                        count_val = int(float(props.get("count") or 1))
                    except (TypeError, ValueError):
                        count_val = 1

                    links, parsed_headline = _parse_gdelt_links(str(props.get("html") or ""))
                    headline = parsed_headline or f"Activity cluster in {loc_name}"
                    url = links[0]["url"] if links else ""

                    combined_text = f"{headline} {loc_name}"
                    ev_theater = (
                        th_id
                        if th_id != "global"
                        else classify_theater(
                            combined_text,
                            default_theater="global",
                            custom_theaters=custom_theaters,
                        )
                    )
                    ev_cat = classify_category(combined_text)
                    sev_score, sev_label = score_severity(combined_text, mention_count=count_val)

                    events.append({
                        "id": _make_id("gdelt", f"{th_id}:{lat:.3f}:{lng:.3f}:{headline}"),
                        "title": headline,
                        "summary": f"{count_val} matched reports around {loc_name}" if count_val > 1 else loc_name,
                        "theater": ev_theater,
                        "category": ev_cat,
                        "severity": sev_label,
                        "severity_score": sev_score,
                        "lat": round(lat, 4),
                        "lng": round(lng, 4),
                        "location_name": loc_name,
                        "location_precision": "exact",
                        "source": "GDELT GEO 2.0",
                        "source_type": "gdelt",
                        "url": url,
                        "published_at": now.isoformat(),
                        "mention_count": count_val,
                        "related_links": links,
                    })
        except Exception:
            degraded = True

    events.sort(key=lambda e: (e["severity_score"], e["mention_count"]), reverse=True)
    if events and not degraded:
        _save_snapshot(conn, snap_key, events, now)
    elif (degraded or not events) and stale_events:
        events = list(stale_events)
        degraded = True
    elif not events:
        degraded = True

    with _INTEL_LOCK:
        _GDELT_GEO_CACHE[(th_id, win)] = (now, events, degraded)
    return [dict(x) for x in events], degraded


def fetch_gdelt_timeline(
    theater_id: str = "global",
    timespan: str = "7d",
    force: bool = False,
    conn: Optional[sqlite3.Connection] = None,
    pace_seconds: float = 0.0,
) -> Tuple[List[Dict[str, Any]], bool]:
    theater_map = get_theater_map(conn)
    th_id = theater_id if theater_id in theater_map else "global"
    win = timespan if timespan in ("24h", "72h", "7d", "14d") else "7d"
    now = datetime.now(timezone.utc)
    snap_key = f"gdelt_tl:{th_id}:{win}"

    stale_series: Optional[List[Dict[str, Any]]] = None
    with _INTEL_LOCK:
        cached = _GDELT_TIMELINE_CACHE.get((th_id, win))
        if cached is not None:
            ts, data, cached_degraded = cached
            stale_series = data if data else None
            ttl = DEGRADED_TTL_SECONDS if cached_degraded else CACHE_TTL_SECONDS
            if not force and (now - ts).total_seconds() < ttl:
                return [dict(x) for x in data], cached_degraded

    snap = _load_snapshot(conn, snap_key)
    if snap is not None:
        snap_ts, snap_data = snap
        if isinstance(snap_data, list) and snap_data:
            if not force and (now - snap_ts).total_seconds() < CACHE_TTL_SECONDS:
                with _INTEL_LOCK:
                    _GDELT_TIMELINE_CACHE[(th_id, win)] = (snap_ts, snap_data, False)
                return [dict(x) for x in snap_data], False
            if stale_series is None:
                stale_series = snap_data

    th = theater_map[th_id]
    by_day: Dict[str, Dict[str, Any]] = {}
    degraded = False
    rate_limited = False

    def _parse_series(mode: str) -> Tuple[List[Dict[str, Any]], int]:
        r = requests.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={
                "query": th["gdelt_query"],
                "mode": mode,
                "timespan": win,
                "format": "json",
            },
            headers=_HEADERS,
            timeout=12,
        )
        if r.status_code != 200:
            return [], int(r.status_code)
        payload = r.json()
        tl = payload.get("timeline") if isinstance(payload, dict) else None
        if not isinstance(tl, list) or not tl:
            return [], 200
        first_series = tl[0] if isinstance(tl[0], dict) else {}
        return (first_series.get("data") or []), 200

    try:
        if _is_gdelt_in_cooldown(now):
            rate_limited = True
            degraded = True
        else:
            vol_pts, vol_status = _parse_series("timelinevolraw")
            if vol_status == 429:
                _trigger_gdelt_cooldown(now)
                rate_limited = True
                degraded = True
            elif vol_status != 200:
                degraded = True

            for pt in vol_pts:
                raw_date = str(pt.get("date") or "")
                if len(raw_date) < 8:
                    continue
                day = f"{raw_date[0:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                val = int(round(float(pt.get("value") or 0)))
                bucket = by_day.setdefault(day, {"date": day, "volume": 0, "tone_sum": 0.0, "tone_cnt": 0})
                bucket["volume"] += max(0, val)

            if not rate_limited:
                if pace_seconds > 0 and vol_status == 200:
                    time.sleep(pace_seconds)
                tone_pts, tone_status = _parse_series("timelinetone")
                if tone_status == 429:
                    _trigger_gdelt_cooldown(now)
                    degraded = True
                for pt in tone_pts:
                    raw_date = str(pt.get("date") or "")
                    if len(raw_date) < 8:
                        continue
                    day = f"{raw_date[0:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                    val = pt.get("value")
                    if val is None:
                        continue
                    bucket = by_day.setdefault(day, {"date": day, "volume": 0, "tone_sum": 0.0, "tone_cnt": 0})
                    bucket["tone_sum"] += float(val)
                    bucket["tone_cnt"] += 1
    except Exception:
        degraded = True

    series: List[Dict[str, Any]] = []
    for day in sorted(by_day.keys()):
        b = by_day[day]
        avg_tone = round(b["tone_sum"] / b["tone_cnt"], 2) if b["tone_cnt"] > 0 else None
        series.append({"date": day, "volume": int(b["volume"]), "avg_tone": avg_tone})

    if series and not degraded:
        _save_snapshot(conn, snap_key, series, now)
    elif (degraded or not series) and stale_series:
        series = list(stale_series)
        degraded = True
    elif not series:
        degraded = True

    with _INTEL_LOCK:
        _GDELT_TIMELINE_CACHE[(th_id, win)] = (now, series, degraded)
    return [dict(x) for x in series], degraded


def list_rss_feeds(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, name, url, theater, category, enabled, created_at FROM sitroom_rss_feeds ORDER BY id ASC"
    ).fetchall()
    with _INTEL_LOCK:
        health_map = {fid: dict(info) for fid, info in _FEED_HEALTH.items()}
    items: List[Dict[str, Any]] = []
    for r in rows:
        fid = int(r["id"])
        h = health_map.get(fid) or {}
        items.append({
            "id": fid,
            "name": r["name"],
            "url": r["url"],
            "theater": r["theater"],
            "category": r["category"],
            "enabled": bool(r["enabled"]),
            "created_at": r["created_at"],
            "last_status": h.get("status"),
            "last_item_count": h.get("item_count"),
            "last_error": h.get("error"),
            "last_checked_at": h.get("checked_at"),
        })
    return items


def add_rss_feed(
    conn: sqlite3.Connection,
    name: str,
    url: str,
    theater: str = "global",
    category: str = "wire",
) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Feed name is required.")
    clean_url = validate_outbound_url(url)
    theater_map = get_theater_map(conn)
    clean_theater = theater if theater in theater_map else "global"
    clean_cat = (category or "wire").strip().lower() or "wire"
    now = datetime.now(timezone.utc).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (clean_name, clean_url, clean_theater, clean_cat, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("This RSS feed URL is already configured.") from exc

    invalidate_sitroom_intel_caches()
    _clear_snapshot(conn, "rss_articles")
    row = conn.execute("SELECT * FROM sitroom_rss_feeds WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "url": row["url"],
        "theater": row["theater"],
        "category": row["category"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
    }


def toggle_rss_feed(conn: sqlite3.Connection, feed_id: int, enabled: bool) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM sitroom_rss_feeds WHERE id = ?", (feed_id,)).fetchone()
    if not row:
        return None
    conn.execute("UPDATE sitroom_rss_feeds SET enabled = ? WHERE id = ?", (1 if enabled else 0, feed_id))
    conn.commit()
    invalidate_sitroom_intel_caches()
    _clear_snapshot(conn, "rss_articles")
    updated = conn.execute("SELECT * FROM sitroom_rss_feeds WHERE id = ?", (feed_id,)).fetchone()
    return {
        "id": int(updated["id"]),
        "name": updated["name"],
        "url": updated["url"],
        "theater": updated["theater"],
        "category": updated["category"],
        "enabled": bool(updated["enabled"]),
        "created_at": updated["created_at"],
    }


def delete_rss_feed(conn: sqlite3.Connection, feed_id: int) -> bool:
    cur = conn.execute("DELETE FROM sitroom_rss_feeds WHERE id = ?", (feed_id,))
    conn.commit()
    if cur.rowcount > 0:
        invalidate_sitroom_intel_caches()
        _clear_snapshot(conn, "rss_articles")
        return True
    return False


def _record_feed_health(feed_id: Optional[int], status: str, item_count: int, error: Optional[str]) -> None:
    if feed_id is None:
        return
    now_iso = datetime.now(timezone.utc).isoformat()
    with _INTEL_LOCK:
        _FEED_HEALTH[int(feed_id)] = {
            "status": status,
            "item_count": int(item_count),
            "error": error,
            "checked_at": now_iso,
        }


def _fetch_single_rss_feed(
    feed: Dict[str, Any],
    *,
    custom_theaters: Optional[List[Dict[str, Any]]] = None,
    theater_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    feed_id = feed.get("id")
    feed_url = str(feed.get("url") or "").strip()
    xml_text = ""
    fetch_err = ""

    if feed_url.startswith("rsshub://"):
        from ...core.atlas_scraper import get_atlas_scraper_url

        atlas_base = get_atlas_scraper_url()
        if not atlas_base or os.environ.get("CREDENZA_TESTING") == "1":
            _record_feed_health(feed_id, "skipped", 0, "Requires Atlas RSSHub")
            return [], False
        route = feed_url[len("rsshub://") :].lstrip("/")
        try:
            resp = requests.get(f"{atlas_base}/v1/feeds/{route}", headers=_HEADERS, timeout=8)
            resp.encoding = "utf-8"
            if resp.status_code == 200 and resp.text:
                xml_text = resp.text
            else:
                fetch_err = f"RSSHub HTTP {resp.status_code}" if resp.status_code != 200 else "Empty RSSHub response"
        except Exception as exc:
            fetch_err = str(exc)
    else:
        try:
            resp = requests.get(feed_url, headers=_HEADERS, timeout=RSS_FETCH_TIMEOUT_SECONDS)
            resp.encoding = "utf-8"
            if resp.status_code == 200 and resp.text:
                xml_text = resp.text
            else:
                fetch_err = f"HTTP {resp.status_code}" if resp.status_code != 200 else "Empty response"
        except Exception as exc:
            fetch_err = str(exc)

        if not xml_text:
            try:
                from ...core.atlas_scraper import fetch_via_atlas_scraper

                as_res = fetch_via_atlas_scraper(feed_url, include_html=True, only_main_content=False, timeout=15)
                if as_res:
                    xml_text = str(as_res.get("html") or as_res.get("markdown") or "").strip()
            except Exception:
                pass

    if not xml_text:
        _record_feed_health(feed_id, "error", 0, fetch_err or "Empty response")
        return [], True

    try:
        raw_items = parse_feed_xml(xml_text, feed["name"], feed["category"])
        cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_ARTICLE_AGE_DAYS)
        out: List[Dict[str, Any]] = []
        for item in raw_items:
            pub_raw = item.get("published_at")
            if pub_raw:
                try:
                    pub_dt = datetime.fromisoformat(str(pub_raw).replace("Z", "+00:00"))
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    if pub_dt < cutoff:
                        continue
                except Exception:
                    pass
            text_blob = f"{item['title']} {item.get('summary') or ''}".strip()
            if not is_conflict_relevant(text_blob, feed.get("theater") or "global"):
                continue
            default_th = feed.get("theater") or "global"
            theater, geo = classify_and_geocode_article(
                item["title"],
                item.get("summary") or "",
                default_theater=default_th,
                custom_theaters=custom_theaters,
                theater_map=theater_map,
            )
            category = classify_category(text_blob)
            sev_score, sev_label = score_severity(text_blob)
            out.append({
                "id": _make_id("rss", f"{item['link']}:{item['title']}"),
                "title": item["title"],
                "link": item["link"],
                "summary": item.get("summary"),
                "published_at": pub_raw,
                "publisher": feed["name"],
                "feed_id": feed["id"],
                "theater": theater,
                "category": category,
                "severity": sev_label,
                "severity_score": sev_score,
                "location_name": geo[2] if geo else None,
                "location_precision": geo[3] if geo else None,
                "lat": round(geo[0], 4) if geo else None,
                "lng": round(geo[1], 4) if geo else None,
            })
        out.sort(key=lambda a: (a.get("published_at") or "", a["severity_score"]), reverse=True)
        capped = out[:MAX_ITEMS_PER_FEED]
        _record_feed_health(feed_id, "ok", len(capped), None)
        return capped, False
    except Exception as exc:
        _record_feed_health(feed_id, "error", 0, str(exc)[:120] or "Fetch error")
        return [], True


def fetch_osint_news(
    conn: sqlite3.Connection,
    theater: str = "all",
    category: str = "all",
    q: str = "",
    force: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], bool]:
    all_feeds = list_rss_feeds(conn)
    enabled_feeds = [f for f in all_feeds if f["enabled"]]
    custom_theaters = list_custom_theaters(conn)
    theater_map = get_theater_map(conn)
    custom_sig = tuple((ct["id"], tuple(ct["keywords"])) for ct in custom_theaters)
    sig = (tuple((f["id"], f["url"], f["theater"]) for f in enabled_feeds), custom_sig)
    sig_list = [[list(x) for x in sig[0]], [list(x) for x in sig[1]]]
    now = datetime.now(timezone.utc)

    base_articles: Optional[List[Dict[str, Any]]] = None
    stale_articles: Optional[List[Dict[str, Any]]] = None
    degraded = False

    with _INTEL_LOCK:
        if _RSS_CACHE["sig"] == sig and _RSS_CACHE["data"] is not None and _RSS_CACHE["ts"] is not None:
            stale_articles = list(_RSS_CACHE["data"]) or None
            cached_degraded = bool(_RSS_CACHE["degraded"])
            has_articles = bool(_RSS_CACHE["data"])
            if not force and (has_articles or (now - _RSS_CACHE["ts"]).total_seconds() < DEGRADED_TTL_SECONDS):
                base_articles = list(_RSS_CACHE["data"])
                degraded = cached_degraded

    if base_articles is None:
        snap = _load_snapshot(conn, "rss_articles")
        if snap is not None:
            snap_ts, snap_payload = snap
            if isinstance(snap_payload, dict) and snap_payload.get("sig") == sig_list:
                snap_arts = snap_payload.get("articles") or []
                if snap_arts:
                    if not force:
                        base_articles = snap_arts
                        with _INTEL_LOCK:
                            _RSS_CACHE.update({"sig": sig, "ts": snap_ts, "data": snap_arts, "degraded": False})
                    elif stale_articles is None:
                        stale_articles = snap_arts

    if base_articles is None:
        collected: List[Dict[str, Any]] = []
        failed_feeds = 0
        skipped_feeds = 0
        if enabled_feeds:
            with ThreadPoolExecutor(max_workers=min(10, len(enabled_feeds))) as pool:
                fut_map = {
                    pool.submit(
                        _fetch_single_rss_feed,
                        f,
                        custom_theaters=custom_theaters,
                        theater_map=theater_map,
                    ): f.get("id")
                    for f in enabled_feeds
                }
                for fut in as_completed(fut_map):
                    fid = fut_map[fut]
                    items, err = fut.result()
                    if err:
                        failed_feeds += 1
                    elif not items and fid is not None:
                        with _INTEL_LOCK:
                            h = _FEED_HEALTH.get(int(fid))
                            if h and h.get("status") == "skipped":
                                skipped_feeds += 1
                    collected.extend(items)
        active_feeds = max(0, len(enabled_feeds) - skipped_feeds)
        degraded = bool(active_feeds and failed_feeds == active_feeds)

        seen_keys: set[str] = set()
        deduped: List[Dict[str, Any]] = []
        collected.sort(key=lambda a: (a.get("published_at") or "", a["severity_score"]), reverse=True)
        for art in collected:
            key = f"{art['title'].lower()[:60]}::{art['link']}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            deduped.append(art)

        if deduped and not degraded:
            _save_snapshot(conn, "rss_articles", {"sig": sig_list, "articles": deduped}, now)
            try:
                record_daily_theater_metrics(conn, deduped)
            except Exception:
                pass
        elif degraded and stale_articles:
            deduped = list(stale_articles)

        feeds_total = len(enabled_feeds)
        feeds_ok = max(0, feeds_total - failed_feeds)
        base_articles = deduped
        with _INTEL_LOCK:
            _RSS_CACHE.update({
                "sig": sig,
                "ts": now,
                "data": deduped,
                "degraded": degraded,
                "feeds_total": feeds_total,
                "feeds_ok": feeds_ok,
                "feeds_failed": failed_feeds,
            })

    filtered = base_articles
    if theater and theater not in ("all", "global"):
        filtered = [a for a in filtered if a["theater"] == theater]
    if category and category != "all":
        filtered = [a for a in filtered if a["category"] == category]
    query_clean = (q or "").strip().lower()
    if query_clean:
        filtered = [
            a
            for a in filtered
            if query_clean in f"{a['title']} {a.get('summary') or ''} {a['publisher']} {a.get('location_name') or ''}".lower()
        ]

    return filtered, all_feeds, degraded


def _events_from_rss(articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for art in articles:
        if art.get("lat") is None or art.get("lng") is None:
            continue
        events.append({
            "id": art["id"],
            "title": art["title"],
            "summary": art.get("summary") or art["title"],
            "theater": art["theater"],
            "category": art["category"],
            "severity": art["severity"],
            "severity_score": art["severity_score"],
            "lat": float(art["lat"]),
            "lng": float(art["lng"]),
            "location_name": art.get("location_name") or art["theater"],
            "location_precision": art.get("location_precision"),
            "source": art["publisher"],
            "source_type": "osint_rss",
            "url": art["link"],
            "published_at": art.get("published_at"),
            "mention_count": 1,
            "related_links": [{"title": art["title"], "url": art["link"]}],
        })
    return events


def _rss_timeline_fallback(articles: List[Dict[str, Any]], theater_id: str) -> List[Dict[str, Any]]:
    by_day: Dict[str, int] = {}
    for art in articles:
        if theater_id != "global" and art["theater"] != theater_id:
            continue
        pub = art.get("published_at") or datetime.now(timezone.utc).isoformat()
        day = str(pub)[:10]
        by_day[day] = by_day.get(day, 0) + 1

    today = datetime.now(timezone.utc).date()
    series: List[Dict[str, Any]] = []
    for i in range(6, -1, -1):
        d_str = (today - timedelta(days=i)).isoformat()
        series.append({"date": d_str, "volume": by_day.get(d_str, 0), "avg_tone": None})
    return series


def _score_to_alert_level(esc_score: int) -> str:
    if esc_score >= 78:
        return "CRITICAL"
    if esc_score >= 58:
        return "HIGH"
    if esc_score >= 38:
        return "ELEVATED"
    return "WATCH"


def _load_alert_signal_context(conn: Optional[sqlite3.Connection]) -> Dict[str, Any]:
    """Read cached triage, wire syntheses, polymarket, convergence & local watch state (zero HTTP)."""
    ctx: Dict[str, Any] = {
        "triage_clusters": {},
        "wire_syntheses": {},
        "polymarket": {},
        "convergence_anomalies": {},
        "local_state_code": "",
    }
    if conn is None:
        return ctx

    try:
        from .ai_brief import get_cached_wire_syntheses

        for ws in get_cached_wire_syntheses(conn, theater=None, max_age_hours=72, limit=40):
            th = str(ws.get("theater") or "global").lower()
            ctx["wire_syntheses"].setdefault(th, []).append(ws)
    except Exception:
        pass

    try:
        row = conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = 'local_osint_triage'"
        ).fetchone()
        if row and row["payload_json"]:
            tdata = json.loads(row["payload_json"])
            for cl in (tdata.get("clusters") or []) if isinstance(tdata, dict) else []:
                if not isinstance(cl, dict):
                    continue
                th = str(cl.get("theater") or "global").lower()
                ctx["triage_clusters"].setdefault(th, []).append(cl)
    except Exception:
        pass

    try:
        row = conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = 'polymarket_markets'"
        ).fetchone()
        if row and row["payload_json"]:
            pdata = json.loads(row["payload_json"])
            mlist = pdata.get("markets") if isinstance(pdata, dict) else pdata
            for m in mlist or []:
                if not isinstance(m, dict):
                    continue
                th = str(m.get("theater") or "global").lower()
                ctx["polymarket"].setdefault(th, []).append(m)
    except Exception:
        pass

    try:
        from .domestic_intel import get_local_safety_watch_config

        cfg = get_local_safety_watch_config(conn)
        ctx["local_state_code"] = str(cfg.get("state_code") or "").strip().upper()
    except Exception:
        pass

    try:
        from .convergence import compute_convergence_alerts

        conv = compute_convergence_alerts(conn, persist_baselines=False)
        for al in conv.get("alerts") or []:
            th = str(al.get("theater") or "").lower()
            if th:
                ctx["convergence_anomalies"][th] = int(al.get("stream_count") or 0)
    except Exception:
        pass

    return ctx


def compute_theater_alert_v2(
    *,
    theater_id: str,
    events_24h: int,
    prior_daily_avg: float,
    high_cnt: int,
    total_articles: int,
    avg_tone: Optional[float],
    triage_clusters: Optional[List[Dict[str, Any]]] = None,
    wire_syntheses: Optional[List[Dict[str, Any]]] = None,
    polymarket_items: Optional[List[Dict[str, Any]]] = None,
    convergence_streams: int = 0,
    local_state_code: str = "",
) -> Tuple[int, str, float, List[Dict[str, Any]]]:
    """Alert Level Algorithm v2: log-scaled activity + velocity + damped severity + synthesis + telemetry + floor."""
    surge_pct = 0.0
    if prior_daily_avg > 0:
        surge_pct = round(((events_24h - prior_daily_avg) / prior_daily_avg) * 100.0, 1)
    elif events_24h > 0:
        surge_pct = 100.0

    # 1. Log-scaled Activity (0..28)
    activity_pts = round(min(28.0, 6.5 * math.log1p(max(0, events_24h))), 1)

    # 2. Velocity / Surge (0..18) — damped when volume is tiny
    surge_pts = round(min(18.0, max(0.0, surge_pct * 0.14)), 1) if events_24h >= 4 else 0.0

    # 3. Bayesian-damped Dispatch Severity & Tone (0..20)
    sev_share = (high_cnt / (max(0, total_articles) + 4.0)) * 22.0 + min(6.0, high_cnt * 0.9)
    tone_part = min(6.0, max(0.0, (-avg_tone) * 1.0)) if avg_tone is not None and avg_tone < 0 else 0.0
    severity_pts = round(min(20.0, sev_share + tone_part), 1)

    # 4. Corroborated Synthesis & Triage Signal (0..22)
    triage_list = list(triage_clusters or [])
    synth_list = list(wire_syntheses or [])
    best_synth = 0.0
    has_corrob_critical_kinetic = False
    max_kinetic_sources = 0
    has_corrob_infra = False
    has_local_state_infra = False
    sev_to_esc = {"critical": 86.0, "high": 68.0, "elevated": 48.0, "moderate": 32.0}

    for cl in triage_list:
        try:
            esc = float(cl.get("escalation_score") or 40.0)
        except (TypeError, ValueError):
            esc = 40.0
        try:
            sc = max(1, int(cl.get("source_count") or 1))
        except (TypeError, ValueError):
            sc = 1
        weight = 1.0 if sc >= 2 else 0.65
        best_synth = max(best_synth, (esc / 100.0) * 22.0 * weight)
        if str(cl.get("severity") or "").lower() == "critical" and esc >= 80 and sc >= 3:
            has_corrob_critical_kinetic = True
            max_kinetic_sources = max(max_kinetic_sources, sc)

    for ws in synth_list:
        sev = str(ws.get("severity") or "moderate").lower()
        sc = max(1, int(ws.get("source_count") or 1))
        esc = sev_to_esc.get(sev, 36.0)
        weight = 1.0 if sc >= 2 else 0.65
        best_synth = max(best_synth, (esc / 100.0) * 22.0 * weight)
        if ws.get("infra_emergency"):
            if sc >= 2:
                has_corrob_infra = True
                best_synth = max(best_synth, 14.0)
            states = [str(s).upper() for s in (ws.get("affected_states") or [])]
            if local_state_code and local_state_code.upper() in states:
                has_local_state_infra = True
                best_synth = max(best_synth, 17.0)
        if sev == "critical" and sc >= 3 and str(ws.get("category") or "") in ("airstrike_missile", "nuclear_wmd", "ground_combat", "naval_maritime"):
            has_corrob_critical_kinetic = True
            max_kinetic_sources = max(max_kinetic_sources, sc)

    synth_pts = round(min(22.0, best_synth), 1)

    # 5. Telemetry, Odds & Convergence (0..16)
    odds_pts = 0.0
    for m in polymarket_items or []:
        try:
            yp = float(m.get("yes_prob") or 0.0)
            chg = abs(float(m.get("change_24h_pts") or 0.0))
        except (TypeError, ValueError):
            continue
        if yp >= 55.0:
            odds_pts = max(odds_pts, min(8.0, (yp - 35.0) * 0.16))
        if chg >= 10.0:
            odds_pts = max(odds_pts, min(8.0, chg * 0.45))
    conv_pts = min(8.0, float(max(0, convergence_streams)) * 3.0)
    telemetry_pts = round(min(16.0, odds_pts + conv_pts), 1)

    raw_total = activity_pts + surge_pts + severity_pts + synth_pts + telemetry_pts
    floor_val = 0.0
    floor_reason = ""
    if has_corrob_critical_kinetic:
        if max_kinetic_sources >= 8:
            floor_val = 78.0
            floor_reason = f"Corroborated critical kinetic cluster ({max_kinetic_sources} src)"
        else:
            floor_val = 62.0
            floor_reason = f"Corroborated critical cluster ({max_kinetic_sources} src)"
    if theater_id == "us_domestic" and (has_local_state_infra or has_corrob_infra):
        infra_floor = 52.0 if has_local_state_infra else 46.0
        if infra_floor > floor_val:
            floor_val = infra_floor
            floor_reason = (
                f"Infrastructure emergency hitting {local_state_code}"
                if has_local_state_infra
                else "Corroborated domestic infrastructure emergency"
            )

    final_score = int(round(max(10.0, min(100.0, max(raw_total, floor_val)))))
    level = _score_to_alert_level(final_score)

    breakdown: List[Dict[str, Any]] = [
        {"label": "Activity", "points": activity_pts, "detail": f"{events_24h} events/24h (log-scaled)"},
        {"label": "Velocity", "points": surge_pts, "detail": f"{surge_pct:+.1f}% vs baseline" if events_24h >= 4 else "Damped (<4 events)"},
        {"label": "Severity & Tone", "points": severity_pts, "detail": f"{high_cnt}/{total_articles} high/crit" + (f", tone {avg_tone:.1f}" if avg_tone is not None else "")},
        {"label": "Wire Synthesis", "points": synth_pts, "detail": f"{len(synth_list)} brief(s), {len(triage_list)} triage cluster(s)"},
        {"label": "Telemetry & Odds", "points": telemetry_pts, "detail": f"odds {odds_pts:.1f} + conv {conv_pts:.1f}"},
    ]
    if floor_val > raw_total and floor_reason:
        breakdown.append(
            {"label": "Acute Floor", "points": round(floor_val - raw_total, 1), "detail": floor_reason}
        )
    return final_score, level, surge_pct, breakdown


def _compute_alert_from_metrics(
    events_24h: int,
    prior_daily_avg: float,
    high_ratio: float,
    avg_tone: Optional[float],
) -> Tuple[int, str, float]:
    surge_pct = 0.0
    if prior_daily_avg > 0:
        surge_pct = round(((events_24h - prior_daily_avg) / prior_daily_avg) * 100.0, 1)
    elif events_24h > 0:
        surge_pct = 100.0

    base_vol_score = min(42.0, events_24h * 2.2)
    surge_score = min(28.0, max(0.0, surge_pct * 0.25))
    sev_bonus = min(22.0, high_ratio * 28.0)
    tone_bonus = min(10.0, max(0.0, (-avg_tone) * 1.2)) if avg_tone is not None and avg_tone < 0 else 0.0

    esc_score = int(round(max(12.0, min(100.0, base_vol_score + surge_score + sev_bonus + tone_bonus))))
    return esc_score, _score_to_alert_level(esc_score), surge_pct


def _peek_timeline_cache(
    conn: Optional[sqlite3.Connection],
    th_id: str,
    win: str,
    now: datetime,
    allow_stale: bool = True,
) -> Optional[List[Dict[str, Any]]]:
    """Return cached/snapshot timeline without initiating any live network request."""
    with _INTEL_LOCK:
        cached = _GDELT_TIMELINE_CACHE.get((th_id, win))
        if cached is not None:
            ts, data, cached_degraded = cached
            if data and (allow_stale or (now - ts).total_seconds() < (DEGRADED_TTL_SECONDS if cached_degraded else CACHE_TTL_SECONDS)):
                return [dict(x) for x in data]

    snap = _load_snapshot(conn, f"gdelt_tl:{th_id}:{win}")
    if snap is not None:
        snap_ts, snap_data = snap
        if isinstance(snap_data, list) and snap_data:
            if allow_stale or (now - snap_ts).total_seconds() < CACHE_TTL_SECONDS:
                with _INTEL_LOCK:
                    _GDELT_TIMELINE_CACHE[(th_id, win)] = (snap_ts, snap_data, False)
                return [dict(x) for x in snap_data]
    return None


def _peek_gdelt_geo_cache(
    conn: Optional[sqlite3.Connection],
    th_id: str,
    win: str,
    now: datetime,
    allow_stale: bool = True,
) -> Tuple[List[Dict[str, Any]], bool, Optional[datetime]]:
    """Return cached/snapshot GDELT geo events without making any HTTP call."""
    ram_degraded = False
    ram_ts: Optional[datetime] = None
    with _INTEL_LOCK:
        cached = _GDELT_GEO_CACHE.get((th_id, win))
        if cached is not None:
            ts, data, cached_degraded = cached
            ram_degraded = bool(cached_degraded)
            ram_ts = ts
            if data and (allow_stale or (now - ts).total_seconds() < (DEGRADED_TTL_SECONDS if cached_degraded else CACHE_TTL_SECONDS)):
                return [dict(x) for x in data], ram_degraded, ts

    snap = _load_snapshot(conn, f"gdelt_geo:{th_id}:{win}")
    if snap is not None:
        snap_ts, snap_data = snap
        if isinstance(snap_data, list) and snap_data:
            if allow_stale or (now - snap_ts).total_seconds() < CACHE_TTL_SECONDS:
                with _INTEL_LOCK:
                    _GDELT_GEO_CACHE.setdefault((th_id, win), (snap_ts, snap_data, ram_degraded))
                return [dict(x) for x in snap_data], ram_degraded, snap_ts

    # Fall back to filtering the global GDELT geo cache/snapshot for regional theaters
    if th_id != "global":
        global_events, global_deg, global_ts = _peek_gdelt_geo_cache(
            conn, "global", win, now, allow_stale=allow_stale
        )
        if global_events:
            scoped = [dict(ev) for ev in global_events if ev.get("theater") == th_id]
            return scoped, (ram_degraded or global_deg), global_ts

    return [], ram_degraded, ram_ts


def _get_snapshot_updated_at(conn: Optional[sqlite3.Connection], cache_key: str) -> Optional[str]:
    if conn is None:
        return None
    try:
        row = conn.execute(
            "SELECT updated_at FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        return str(row["updated_at"]) if row and row["updated_at"] else None
    except Exception:
        return None


def _get_rss_updated_at(conn: Optional[sqlite3.Connection]) -> Optional[str]:
    with _INTEL_LOCK:
        ts = _RSS_CACHE.get("ts")
    if ts is not None:
        return ts.isoformat()
    return _get_snapshot_updated_at(conn, "rss_articles")


def _get_latest_gdelt_updated_at(conn: Optional[sqlite3.Connection]) -> Optional[str]:
    if conn is None:
        return None
    try:
        row = conn.execute(
            "SELECT MAX(updated_at) AS latest FROM sitroom_snapshot_cache WHERE cache_key LIKE 'gdelt_%'"
        ).fetchone()
        return str(row["latest"]) if row and row["latest"] else None
    except Exception:
        return None


def _parse_tl_date(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    s = str(raw).strip()[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _build_theater_summary(
    th: Dict[str, Any],
    th_articles: List[Dict[str, Any]],
    tl: List[Dict[str, Any]],
    cutoff_24h: datetime,
    signal_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    tid = str(th["id"])
    now = cutoff_24h + timedelta(hours=24)
    rss_24h = 0
    for art in th_articles:
        pub = art.get("published_at")
        if pub:
            try:
                dt = datetime.fromisoformat(str(pub).replace("Z", "+00:00"))
                if dt >= cutoff_24h:
                    rss_24h += 1
            except Exception:
                pass
        else:
            rss_24h += 1

    # Guard against stale (>72h) or partial-day UTC GDELT timelines distorting surge to -92%
    tl_usable: List[Dict[str, Any]] = []
    if tl:
        latest_dt = _parse_tl_date(tl[-1].get("date"))
        if latest_dt is not None and (now - latest_dt).total_seconds() <= 3 * 86400:
            tl_usable = list(tl)

    tones = [p["avg_tone"] for p in tl_usable if p.get("avg_tone") is not None]
    avg_tone = round(sum(tones) / len(tones), 2) if tones else None

    if tl_usable:
        today_str = now.strftime("%Y-%m-%d")
        last_pt = tl_usable[-1]
        last_vol = int(last_pt.get("volume") or 0)
        is_partial_today = (
            str(last_pt.get("date") or "")[:10] == today_str
            and len(tl_usable) >= 2
            and last_vol < 0.45 * max(1, int(tl_usable[-2].get("volume") or 0))
        )
        if is_partial_today:
            # Compare latest completed day vs prior days so partial UTC day doesn't zero out surge
            prev_complete = int(tl_usable[-2].get("volume") or 0)
            prior_pts = [int(p.get("volume") or 0) for p in tl_usable[:-2]] or [prev_complete]
            prior_avg = sum(prior_pts) / len(prior_pts) if prior_pts else 1.0
            elapsed_hrs = max(6.0, now.hour + (now.minute / 60.0))
            prorated_today = int(round(min(last_vol * 2.5, last_vol * (24.0 / elapsed_hrs)))) if now.hour < 20 else last_vol
            events_24h = max(rss_24h, last_vol, min(prev_complete, prorated_today))
            surge_base_events = prev_complete
        else:
            prior_pts = [int(p.get("volume") or 0) for p in tl_usable[:-1]] if len(tl_usable) > 1 else []
            prior_avg = (sum(prior_pts) / len(prior_pts)) if prior_pts else max(1.0, len(th_articles) / 4.0)
            events_24h = max(last_vol, rss_24h) if last_vol > 0 else rss_24h
            surge_base_events = events_24h
    else:
        prior_avg = max(1.0, len(th_articles) / 4.0)
        events_24h = rss_24h
        surge_base_events = rss_24h

    high_cnt = sum(1 for a in th_articles if a["severity"] in ("critical", "high"))
    ctx = signal_ctx or {}
    if tid == "global":
        th_triage = [c for lst in (ctx.get("triage_clusters") or {}).values() for c in lst]
        th_synth = [w for lst in (ctx.get("wire_syntheses") or {}).values() for w in lst]
        th_pm = [m for lst in (ctx.get("polymarket") or {}).values() for m in lst]
        conv_streams = max((int(v) for v in (ctx.get("convergence_anomalies") or {}).values()), default=0)
    else:
        th_triage = list((ctx.get("triage_clusters") or {}).get(tid) or [])
        th_synth = list((ctx.get("wire_syntheses") or {}).get(tid) or [])
        th_pm = list((ctx.get("polymarket") or {}).get(tid) or [])
        conv_streams = int((ctx.get("convergence_anomalies") or {}).get(tid) or 0)

    esc_score, alert_level, surge_pct, score_breakdown = compute_theater_alert_v2(
        theater_id=tid,
        events_24h=events_24h,
        prior_daily_avg=prior_avg,
        high_cnt=high_cnt,
        total_articles=len(th_articles),
        avg_tone=avg_tone,
        triage_clusters=th_triage,
        wire_syntheses=th_synth,
        polymarket_items=th_pm,
        convergence_streams=conv_streams,
        local_state_code=str(ctx.get("local_state_code") or ""),
    )
    # Keep displayed surge_pct aligned with latest completed day if partial UTC day was guarded
    if tl_usable and surge_base_events != events_24h and prior_avg > 0:
        surge_pct = round(((surge_base_events - prior_avg) / prior_avg) * 100.0, 1)

    return {
        "id": tid,
        "name": th["name"],
        "short_name": th["short_name"],
        "description": th["description"],
        "center_lat": th["center_lat"],
        "center_lng": th["center_lng"],
        "zoom": th["zoom"],
        "escalation_score": esc_score,
        "alert_level": alert_level,
        "events_24h": events_24h,
        "events_total": len(th_articles) + sum(p["volume"] for p in tl),
        "surge_pct_24h": surge_pct,
        "avg_tone": avg_tone,
        "market_channels": th["market_channels"],
        "is_custom": bool(th.get("is_custom", False)),
        "score_breakdown": score_breakdown,
    }


def get_theater_summaries(
    conn: sqlite3.Connection,
    force: bool = False,
    target_theater: Optional[str] = None,
) -> List[Dict[str, Any]]:
    articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=force)
    now = datetime.now(timezone.utc)
    cutoff_24h = now - timedelta(hours=24)
    signal_ctx = _load_alert_signal_context(conn)

    summaries: List[Dict[str, Any]] = []
    for th in get_all_theaters(conn):
        tid = th["id"]
        th_articles = articles if tid == "global" else [a for a in articles if a["theater"] == tid]
        tl = _peek_timeline_cache(conn, tid, "7d", now, allow_stale=True) or []
        if not tl:
            tl = get_local_daily_timeline(conn, tid, days=7)
        summaries.append(_build_theater_summary(th, th_articles, tl, cutoff_24h, signal_ctx=signal_ctx))
    return summaries


def get_map_payload(
    conn: sqlite3.Connection,
    theater: str = "global",
    window: str = "72h",
    force: bool = False,
) -> Dict[str, Any]:
    theater_map = get_theater_map(conn)
    th_id = theater if theater in theater_map else "global"
    win = window if window in ("24h", "72h", "7d", "30d") else "72h"
    th = theater_map[th_id]
    now = datetime.now(timezone.utc)

    articles, _, rss_degraded = fetch_osint_news(
        conn,
        theater="all" if th_id == "global" else th_id,
        category="all",
        q="",
        force=force,
    )
    gdelt_events, gdelt_degraded, _ = _peek_gdelt_geo_cache(conn, th_id, win, now, allow_stale=True)
    if win == "30d" and not gdelt_events:
        gdelt_events, gdelt_degraded, _ = _peek_gdelt_geo_cache(conn, th_id, "7d", now, allow_stale=True)
        if not gdelt_events:
            gdelt_events, gdelt_degraded, _ = _peek_gdelt_geo_cache(conn, th_id, "72h", now, allow_stale=True)

    osint_events = _events_from_rss(articles)

    domestic_events: List[Dict[str, Any]] = []
    if th_id == "us_domestic":
        try:
            snap = _load_snapshot(conn, "domestic_ground_truth_v1")
            if snap is not None and isinstance(snap[1], dict):
                for dev in (snap[1].get("events") or [])[:40]:
                    domestic_events.append(
                        {
                            "id": str(dev.get("id") or ""),
                            "title": str(dev.get("title") or ""),
                            "summary": dev.get("summary") or "",
                            "theater": "us_domestic",
                            "category": str(dev.get("category") or "general"),
                            "severity": str(dev.get("severity") or "moderate"),
                            "severity_score": int(dev.get("severity_score") or 35),
                            "lat": float(dev.get("lat") or 38.9),
                            "lng": float(dev.get("lng") or -97.0),
                            "location_name": f"{dev.get('city', 'US')}, {dev.get('state', 'US')}".strip(", "),
                            "source": str(dev.get("source") or "Domestic Intel"),
                            "source_type": "domestic_gt",
                            "url": str(dev.get("url") or ""),
                            "published_at": dev.get("published_at"),
                            "mention_count": 1,
                            "related_links": [],
                        }
                    )
        except Exception:
            domestic_events = []

    merged: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for ev in gdelt_events + osint_events + domestic_events:
        dedupe_key = f"{round(ev['lat'], 1)}:{round(ev['lng'], 1)}:{ev['title'][:36].lower()}"
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        merged.append(ev)

    merged.sort(key=lambda e: (e["severity_score"], e["mention_count"]), reverse=True)
    capped = merged[:120]

    sites = STRATEGIC_SITES if th_id == "global" else [s for s in STRATEGIC_SITES if s["theater"] == th_id]
    overlays = TACTICAL_OVERLAYS if th_id == "global" else [o for o in TACTICAL_OVERLAYS if o["theater"] == th_id]
    degraded_sources: List[str] = []
    if gdelt_degraded:
        degraded_sources.append("gdelt_geo")
    if rss_degraded:
        degraded_sources.append("osint_rss")

    updated_at = _get_rss_updated_at(conn) or now.isoformat()
    return {
        "theater": th_id,
        "window": win,
        "center_lat": th["center_lat"],
        "center_lng": th["center_lng"],
        "zoom": th["zoom"],
        "events": capped,
        "sites": sites,
        "overlays": overlays,
        "theaters": get_theater_summaries(conn, force=False),
        "gdelt_count": sum(1 for e in capped if e["source_type"] == "gdelt"),
        "osint_count": sum(1 for e in capped if e["source_type"] == "osint_rss"),
        "degraded_sources": degraded_sources,
        "updated_at": updated_at,
    }


def get_theater_detail(
    conn: sqlite3.Connection,
    theater_id: str,
    force: bool = False,
) -> Dict[str, Any]:
    theater_map = get_theater_map(conn)
    if theater_id not in theater_map:
        raise ValueError(f"Unknown theater '{theater_id}'")
    th_obj = theater_map[theater_id]

    now = datetime.now(timezone.utc)
    cutoff_24h = now - timedelta(hours=24)

    articles, _, _ = fetch_osint_news(
        conn,
        theater="all" if theater_id == "global" else theater_id,
        category="all",
        q="",
        force=force,
    )
    timeline = _peek_timeline_cache(conn, theater_id, "7d", now, allow_stale=True) or []
    gdelt_events, _, _ = _peek_gdelt_geo_cache(conn, theater_id, "72h", now, allow_stale=True)

    if timeline:
        timeline_source = "gdelt"
    else:
        local_tl = get_local_daily_timeline(conn, theater_id, days=14)
        if local_tl:
            timeline = local_tl
            timeline_source = "local_history"
        else:
            timeline = _rss_timeline_fallback(articles, theater_id)
            timeline_source = "rss_fallback"

    summary = _build_theater_summary(th_obj, articles, timeline, cutoff_24h, signal_ctx=_load_alert_signal_context(conn))

    osint_events = _events_from_rss(articles)
    combined_events = (gdelt_events + osint_events)[:60]

    cat_counts: Dict[str, int] = {}
    for item in articles + gdelt_events:
        c = item.get("category") or "general"
        cat_counts[c] = cat_counts.get(c, 0) + 1
    breakdown = [{"category": k, "count": v} for k, v in sorted(cat_counts.items(), key=lambda kv: kv[1], reverse=True)]

    sites = STRATEGIC_SITES if theater_id == "global" else [s for s in STRATEGIC_SITES if s["theater"] == theater_id]
    updated_at = _get_rss_updated_at(conn) or now.isoformat()

    return {
        "summary": summary,
        "timeline": timeline,
        "timeline_source": timeline_source,
        "category_breakdown": breakdown,
        "sites": sites,
        "events": combined_events,
        "articles": articles[:40],
        "updated_at": updated_at,
    }


def get_flashpoints_radar(conn: sqlite3.Connection, force: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    summaries = get_theater_summaries(conn, force=force)
    regional_ids = set(get_regional_theater_ids(conn))
    articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=False)

    alerts: List[Dict[str, Any]] = []
    for s in summaries:
        tid = s["id"]
        if tid not in regional_ids:
            continue
        tl = _peek_timeline_cache(conn, tid, "7d", now, allow_stale=True) or get_local_daily_timeline(conn, tid, days=7)
        prior_pts = [p["volume"] for p in tl[:-1]] if len(tl) > 1 else []
        prior_avg = round(sum(prior_pts) / len(prior_pts), 1) if prior_pts else round(max(1.0, len([a for a in articles if a["theater"] == tid]) / 4.0), 1)
        th_headlines = [a["title"] for a in articles if a["theater"] == tid][:3]

        alerts.append({
            "theater": tid,
            "name": s["name"],
            "short_name": s["short_name"],
            "escalation_score": s["escalation_score"],
            "alert_level": s["alert_level"],
            "surge_pct_24h": s["surge_pct_24h"],
            "events_24h": s["events_24h"],
            "prior_daily_avg": prior_avg,
            "avg_tone": s["avg_tone"],
            "center_lat": s["center_lat"],
            "center_lng": s["center_lng"],
            "zoom": s["zoom"],
            "market_channels": s["market_channels"],
            "top_headlines": th_headlines,
            "is_custom": bool(s.get("is_custom", False)),
            "score_breakdown": list(s.get("score_breakdown") or []),
        })

    alerts.sort(key=lambda a: (a["escalation_score"], a["surge_pct_24h"]), reverse=True)
    updated_at = _get_rss_updated_at(conn) or now.isoformat()
    return {
        "alerts": alerts,
        "updated_at": updated_at,
    }


def _classify_holding_exposure(symbol: str, sector: str, industry: str) -> Optional[Tuple[str, str, List[str]]]:
    sym = (symbol or "").upper()
    sec = (sector or "").lower()
    ind = (industry or "").lower()

    if sym in ("XLE", "XOM", "CVX", "COP", "OXY", "SLB", "HAL", "BP", "CCJ", "UEC") or "oil" in ind or "energy" in sec:
        return ("Energy & Hormuz Transit", "Tailwind / Volatility", ["iran_me", "africa_other"])
    if sym in ("ITA", "LMT", "RTX", "NOC", "GD", "BA", "LHX", "KTOS", "RKLB") or "aerospace & defense" in ind:
        return ("Defense Rearmament", "Tailwind", ["ukraine", "iran_me", "korea", "indo_pacific"])
    if sym in ("SMH", "TSM", "NVDA", "AMD", "ASML", "AVGO", "INTC", "MU", "QCOM", "KLAC", "LRCX", "AMAT") or "semiconductor" in ind:
        return ("Taiwan / Korea Chip Supply", "Supply-Chain Risk", ["indo_pacific", "korea"])
    if sym in ("GLD", "SLV", "GDX", "NEM", "WPM", "FNV", "AEM", "RGLD") or "gold" in ind or "precious" in ind or "silver" in ind:
        return ("Safe-Haven / Crisis Hedge", "Hedge", ["global", "iran_me", "korea"])
    if any(k in ind for k in ("airline", "marine", "shipping", "freight", "logistics", "cruise")):
        return ("Red Sea / Fuel Cost Exposure", "Margin Risk", ["iran_me", "africa_other", "indo_pacific"])
    if sym in ("WEAT", "ADM", "BG", "MOS", "NTR", "CF") or "fertilizer" in ind or "agricultural" in ind:
        return ("Black Sea Grain & Ag", "Supply Volatility", ["ukraine"])
    return None


def _extract_last_price_and_chg(df: Any, sym: str, multi: bool) -> Tuple[Optional[float], Optional[float]]:
    try:
        sub = df[sym] if multi else df
        if sub is None or sub.empty or "Close" not in sub:
            return None, None
        closes = sub["Close"].dropna()
        if len(closes) == 0:
            return None, None
        last_px = float(closes.iloc[-1])
        chg_pct: Optional[float] = None
        if len(closes) >= 2 and float(closes.iloc[-2]) > 0:
            chg_pct = round((last_px / float(closes.iloc[-2])) - 1.0, 4)
        return round(last_px, 2), chg_pct
    except Exception:
        return None, None


def get_market_impact(conn: sqlite3.Connection, force: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    proxies: Optional[List[Dict[str, Any]]] = None
    stale_proxies: Optional[List[Dict[str, Any]]] = None
    market_ts: Optional[datetime] = None

    with _INTEL_LOCK:
        if _MARKET_PROXY_CACHE["data"] is not None and _MARKET_PROXY_CACHE["ts"] is not None:
            stale_proxies = [dict(p) for p in _MARKET_PROXY_CACHE["data"]]
            if not force:
                proxies = [dict(p) for p in _MARKET_PROXY_CACHE["data"]]
                market_ts = _MARKET_PROXY_CACHE["ts"]

    if proxies is None and not force:
        snap = _load_snapshot(conn, "market_proxies")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, list) and snap_data:
                proxies = snap_data
                market_ts = snap_ts
                with _INTEL_LOCK:
                    _MARKET_PROXY_CACHE.update({"ts": snap_ts, "data": snap_data})

    if proxies is None:
        syms = [p["symbol"] for p in MARKET_PROXIES]
        live_map: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
        try:
            try:
                from ..stocks.market_data import safe_yf_download
            except ImportError:
                import yfinance as yf

                safe_yf_download = yf.download

            df = safe_yf_download(
                syms,
                period="5d",
                interval="1d",
                group_by="ticker",
                progress=False,
                auto_adjust=False,
            )
            multi = len(syms) > 1
            for s in syms:
                live_map[s] = _extract_last_price_and_chg(df, s, multi)
        except Exception:
            pass

        # Fallback to local stocks table for any missing symbols
        try:
            from ..stocks.db import alpha_conn_for

            placeholders = ",".join("?" for _ in syms)
            with alpha_conn_for(conn) as aconn:
                rows = aconn.execute(
                    f"SELECT symbol, price, change_pct FROM stocks WHERE symbol IN ({placeholders})",
                    syms,
                ).fetchall()
            db_map = {r["symbol"]: (r["price"], r["change_pct"]) for r in rows}
        except Exception:
            db_map = {}

        stale_by_sym = {p["symbol"]: (p.get("price"), p.get("change_pct")) for p in (stale_proxies or [])}

        proxies = []
        any_live = False
        for p in MARKET_PROXIES:
            sym = p["symbol"]
            px, chg = live_map.get(sym, (None, None))
            if px is not None:
                any_live = True
            elif sym in db_map and db_map[sym][0] is not None:
                px, chg = db_map[sym]
            elif sym in stale_by_sym:
                px, chg = stale_by_sym[sym]
            proxies.append({
                "symbol": sym,
                "name": p["name"],
                "group": p["group"],
                "theaters": p["theaters"],
                "price": round(float(px), 2) if px is not None else None,
                "change_pct": round(float(chg), 4) if chg is not None else None,
            })

        if any_live:
            _save_snapshot(conn, "market_proxies", proxies, now)

        with _INTEL_LOCK:
            _MARKET_PROXY_CACHE.update({"ts": now, "data": proxies})

    alpha_unlocked = is_alpha_unlocked_in_context()
    exposures: List[Dict[str, Any]] = []
    total_exposed = 0.0
    if alpha_unlocked:
        try:
            from ..stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                holdings = aconn.execute(
                    """
                    SELECT h.symbol, h.shares, h.avg_cost, s.name, s.price, s.sector, s.industry
                    FROM portfolio_holdings h
                    LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
                    WHERE h.shares > 0
                    ORDER BY h.symbol ASC
                    """
                ).fetchall()
            for h in holdings:
                sym = str(h["symbol"]).upper()
                match = _classify_holding_exposure(sym, h["sector"] or "", h["industry"] or "")
                if not match:
                    continue
                channel, sensitivity, theaters = match
                shares = float(h["shares"])
                avg_cost = float(h["avg_cost"] or 0.0)
                px = float(h["price"]) if h["price"] is not None else (avg_cost if avg_cost > 0 else None)
                mkt_val = round(shares * px, 2) if px is not None else None
                if mkt_val:
                    total_exposed += mkt_val
                pnl_pct = round((px / avg_cost) - 1.0, 4) if (px is not None and avg_cost > 0) else None
                exposures.append({
                    "symbol": sym,
                    "name": h["name"] or sym,
                    "shares": shares,
                    "price": round(px, 2) if px is not None else None,
                    "market_value": mkt_val,
                    "unrealized_pnl_pct": pnl_pct,
                    "channel": channel,
                    "sensitivity": sensitivity,
                    "theaters": theaters,
                })
            exposures.sort(key=lambda e: e.get("market_value") or 0.0, reverse=True)
        except Exception:
            pass

    return {
        "proxies": proxies,
        "portfolio_exposures": exposures,
        "portfolio_total_exposed_value": round(total_exposed, 2),
        "alpha_locked": not alpha_unlocked,
        "updated_at": (market_ts or now).isoformat(),
    }


def _hydrate_refresh_timestamps_locked(conn: Optional[sqlite3.Connection]) -> None:
    if conn is None:
        return
    if _REFRESH_STATE["last_rss_at"] is None:
        _REFRESH_STATE["last_rss_at"] = _get_rss_updated_at(conn)
    if _REFRESH_STATE["last_market_at"] is None:
        _REFRESH_STATE["last_market_at"] = _get_snapshot_updated_at(conn, "market_proxies")
    if _REFRESH_STATE["last_gdelt_at"] is None:
        _REFRESH_STATE["last_gdelt_at"] = _get_latest_gdelt_updated_at(conn)


def get_sitroom_refresh_status(conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    rss_at = _get_rss_updated_at(conn)
    mkt_at = _get_snapshot_updated_at(conn, "market_proxies")
    pm_at = get_polymarket_updated_at(conn)
    gdelt_at = _get_latest_gdelt_updated_at(conn)
    with _REFRESH_LOCK:
        state = dict(_REFRESH_STATE)
    if state["last_rss_at"] is None and rss_at is not None:
        state["last_rss_at"] = rss_at
    if state["last_market_at"] is None and mkt_at is not None:
        state["last_market_at"] = mkt_at
    if state["last_polymarket_at"] is None and pm_at is not None:
        state["last_polymarket_at"] = pm_at
    if state["last_gdelt_at"] is None and gdelt_at is not None:
        state["last_gdelt_at"] = gdelt_at
    return state


def _run_refresh_pipeline(
    conn: sqlite3.Connection,
    include_market: bool = True,
    include_gdelt: bool = False,
    gdelt_pace_seconds: float = 5.5,
    gdelt_budget_seconds: float = 180.0,
) -> Dict[str, Any]:
    """Execute the shared RSS -> Market -> (optional GDELT) refresh pipeline."""
    all_theaters = get_all_theaters(conn)
    summary: Dict[str, Any] = {"ok": True, "theaters_count": len(all_theaters)}
    warmed_tl = 0
    geo_count = 0
    geo_deg = False
    try:
        with _REFRESH_LOCK:
            _REFRESH_STATE.update({"stage": "rss", "error": None})

        articles, _, rss_deg = fetch_osint_news(conn, theater="all", category="all", q="", force=True)
        now_rss = datetime.now(timezone.utc).isoformat()
        with _INTEL_LOCK:
            f_total = int(_RSS_CACHE.get("feeds_total") or 0)
            f_ok = int(_RSS_CACHE.get("feeds_ok") or 0)
            f_failed = int(_RSS_CACHE.get("feeds_failed") or 0)
        with _REFRESH_LOCK:
            _REFRESH_STATE.update({
                "feeds_total": f_total,
                "feeds_ok": f_ok,
                "feeds_failed": f_failed,
                "articles_count": len(articles),
                "last_rss_at": now_rss,
                "revision": int(_REFRESH_STATE.get("revision") or 0) + 1,
            })
        summary["rss_count"] = len(articles)
        summary["rss_degraded"] = rss_deg

        if include_market:
            with _REFRESH_LOCK:
                _REFRESH_STATE["stage"] = "market"
            try:
                mkt = get_market_impact(conn, force=True)
                now_mkt = datetime.now(timezone.utc).isoformat()
                with _REFRESH_LOCK:
                    _REFRESH_STATE.update({
                        "last_market_at": now_mkt,
                        "revision": int(_REFRESH_STATE.get("revision") or 0) + 1,
                    })
                summary["proxies_count"] = len(mkt.get("proxies") or [])
            except Exception:
                summary["market_degraded"] = True

        with _REFRESH_LOCK:
            _REFRESH_STATE["stage"] = "polymarket"
        try:
            pm_items, pm_ts, pm_deg = fetch_polymarket_markets(conn, theater="all", force=True)
            with _REFRESH_LOCK:
                _REFRESH_STATE["polymarket_count"] = len(pm_items)
                if not pm_deg or pm_items:
                    _REFRESH_STATE["last_polymarket_at"] = pm_ts
                _REFRESH_STATE["revision"] = int(_REFRESH_STATE.get("revision") or 0) + 1
            summary["polymarket_count"] = len(pm_items)
            summary["polymarket_degraded"] = pm_deg
        except Exception:
            summary["polymarket_degraded"] = True

        try:
            from .crosscheck import warm_crosscheck_feeds

            warm_crosscheck_feeds(conn, force=False)
        except Exception:
            pass

        if os.environ.get("CREDENZA_TESTING") != "1":
            from .telemetry import get_internet_outages, get_mil_air, get_physical_hazards

            for _fn in (
                lambda: get_mil_air(conn, "global", force=False),
                lambda: get_internet_outages(conn, "global", force=False),
                lambda: get_physical_hazards(conn, "global", force=False),
            ):
                try:
                    _fn()
                except Exception:
                    pass
            try:
                from .convergence import compute_convergence_alerts

                compute_convergence_alerts(conn, "global", update_baselines=True)
            except Exception:
                pass

        if include_gdelt:
            with _REFRESH_LOCK:
                _REFRESH_STATE["stage"] = "gdelt"

            try:
                geo, geo_deg = fetch_gdelt_geo_events("global", timespan="72h", force=True, conn=conn)
                geo_count = len(geo)
            except Exception:
                geo_deg = True

            t_gdelt_start = time.monotonic()
            for th in all_theaters:
                if gdelt_budget_seconds > 0 and (time.monotonic() - t_gdelt_start) >= gdelt_budget_seconds:
                    summary["gdelt_budget_exhausted"] = True
                    break
                if _is_gdelt_in_cooldown(datetime.now(timezone.utc)):
                    break
                if gdelt_pace_seconds > 0:
                    time.sleep(gdelt_pace_seconds)
                try:
                    tl, tl_deg = fetch_gdelt_timeline(
                        th["id"],
                        timespan="7d",
                        force=True,
                        conn=conn,
                        pace_seconds=gdelt_pace_seconds,
                    )
                    if tl and not tl_deg:
                        warmed_tl += 1
                except Exception:
                    pass

            now_gdelt = datetime.now(timezone.utc).isoformat()
            with _REFRESH_LOCK:
                _REFRESH_STATE["gdelt_timelines_warmed"] = warmed_tl
                _REFRESH_STATE["gdelt_geo_count"] = geo_count
                if warmed_tl > 0 or geo_count > 0:
                    _REFRESH_STATE["last_gdelt_at"] = now_gdelt
                    _REFRESH_STATE["revision"] = int(_REFRESH_STATE.get("revision") or 0) + 1

        summary["gdelt_geo_count"] = geo_count
        summary["gdelt_geo_degraded"] = geo_deg
        summary["theaters_warmed_timelines"] = warmed_tl

        now_done = datetime.now(timezone.utc).isoformat()
        with _REFRESH_LOCK:
            _REFRESH_STATE.update({
                "running": False,
                "stage": "done",
                "finished_at": now_done,
            })
    except Exception as exc:
        now_err = datetime.now(timezone.utc).isoformat()
        with _REFRESH_LOCK:
            _REFRESH_STATE.update({
                "running": False,
                "stage": "error",
                "error": str(exc)[:200] or "Refresh failed",
                "finished_at": now_err,
            })
        summary["ok"] = False
    finally:
        with _REFRESH_LOCK:
            if _REFRESH_STATE.get("running"):
                _REFRESH_STATE["running"] = False
                if _REFRESH_STATE.get("stage") not in ("done", "error"):
                    _REFRESH_STATE["stage"] = "done"
                _REFRESH_STATE["finished_at"] = _REFRESH_STATE.get("finished_at") or datetime.now(timezone.utc).isoformat()

    return summary


def start_sitroom_refresh(
    include_gdelt: bool = False,
    include_market: bool = True,
    gdelt_pace_seconds: float = 5.5,
) -> Dict[str, Any]:
    """Kick off a non-blocking background intel refresh if one is not already running."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _REFRESH_LOCK:
        if _REFRESH_STATE["running"]:
            return dict(_REFRESH_STATE)
        _REFRESH_STATE.update({
            "running": True,
            "stage": "rss",
            "mode": "full" if include_gdelt else "fast",
            "started_at": now_iso,
            "finished_at": None,
            "error": None,
        })
        snapshot = dict(_REFRESH_STATE)

    def _worker() -> None:
        from ...core.database import get_connection

        conn = get_connection()
        try:
            _run_refresh_pipeline(
                conn,
                include_market=include_market,
                include_gdelt=include_gdelt,
                gdelt_pace_seconds=gdelt_pace_seconds,
            )
        finally:
            conn.close()

    thread = threading.Thread(target=_worker, name="sitroom-refresh-worker", daemon=True)
    thread.start()
    return snapshot


def warm_sitroom_caches(
    conn: sqlite3.Connection,
    gdelt_pace_seconds: float = 5.5,
) -> Dict[str, Any]:
    """Silently warm Situation Room RSS, market proxies, and paced GDELT timelines/pins."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _REFRESH_LOCK:
        if _REFRESH_STATE["running"]:
            return {"ok": True, "skipped": True, "reason": "refresh_already_running"}
        _REFRESH_STATE.update({
            "running": True,
            "stage": "rss",
            "mode": "full",
            "started_at": now_iso,
            "finished_at": None,
            "error": None,
        })

    return _run_refresh_pipeline(
        conn,
        include_market=True,
        include_gdelt=True,
        gdelt_pace_seconds=gdelt_pace_seconds,
    )
