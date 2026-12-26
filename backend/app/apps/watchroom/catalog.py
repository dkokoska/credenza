from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
import html
import json
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

import requests

from ...core.database import get_core_settings
from .services import (
    SERVICE_BY_ID,
    STREAMING_SERVICES,
    match_service_by_tmdb_provider,
    match_service_from_network,
)

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_W500 = "https://image.tmdb.org/t/p/w500"
TMDB_IMG_W1280 = "https://image.tmdb.org/t/p/w1280"
TVMAZE_API_BASE = "https://api.tvmaze.com"
HTTP_TIMEOUT_SECONDS = 8
CACHE_TTL_SECONDS = 900
_MAX_CACHE_ENTRIES = 128
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_CATALOG_LOCK = threading.Lock()
_DISCOVER_CACHE: Dict[Tuple[str, str, str, str, int, str], Tuple[datetime, Dict[str, Any]]] = {}
_AIRING_CACHE: Dict[Tuple[int, str, str], Tuple[datetime, Dict[str, Any]]] = {}
_COMING_SOON_CACHE: Dict[Tuple[str, int, str, str, str], Tuple[datetime, Dict[str, Any]]] = {}
_THEATERS_CACHE: Dict[str, Tuple[datetime, Dict[str, Any]]] = {}

_SERVICE_DOMAINS: Dict[str, Tuple[str, ...]] = {
    "netflix": ("netflix.com",),
    "disney": ("disneyplus.com",),
    "hulu": ("hulu.com",),
    "paramount": ("paramountplus.com",),
    "peacock": ("peacocktv.com",),
    "prime": ("amazon.com", "primevideo.com"),
    "max": ("max.com", "hbomax.com"),
    "appletv": ("tv.apple.com", "apple.com"),
    "espn": ("espn.com",),
    "foxone": ("fox.com", "foxsports.com"),
    "youtube": ("youtube.com", "youtu.be"),
    "discovery": ("discoveryplus.com", "discovery.com"),
}


def _match_direct_watch_urls(candidate_urls: List[Optional[str]]) -> Dict[str, str]:
    matched: Dict[str, str] = {}
    for raw in candidate_urls:
        url = str(raw or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        netloc = urlparse(url).netloc.lower()
        if not netloc:
            continue
        for sid, domains in _SERVICE_DOMAINS.items():
            if sid in matched:
                continue
            if any(netloc == dom or netloc.endswith(f".{dom}") for dom in domains):
                matched[sid] = url
    return matched

TMDB_GENRES: Dict[int, str] = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Sci-Fi",
    10759: "Action & Adventure",
    10762: "Kids",
    10764: "Reality",
    10765: "Sci-Fi & Fantasy",
    10768: "War & Politics",
    53: "Thriller",
    37: "Western",
}


def invalidate_watchroom_catalog_caches() -> None:
    with _CATALOG_LOCK:
        _DISCOVER_CACHE.clear()
        _AIRING_CACHE.clear()
        _COMING_SOON_CACHE.clear()
        _THEATERS_CACHE.clear()


def _cache_put(cache: Dict[Any, Tuple[datetime, Any]], key: Any, value: Tuple[datetime, Any]) -> None:
    if key not in cache and len(cache) >= _MAX_CACHE_ENTRIES:
        oldest_key = min(cache, key=lambda k: cache[k][0])
        cache.pop(oldest_key, None)
    cache[key] = value


_TMDB_SPLIT_GENRES: Dict[str, Tuple[str, str]] = {
    "sci-fi & fantasy": ("10765", "878|14"),
    "action & adventure": ("10759", "28|12"),
    "war & politics": ("10768", "10752"),
    "sci-fi": ("10765", "878"),
    "fantasy": ("10765", "14"),
    "action": ("10759", "28"),
    "adventure": ("10759", "12"),
}


def _resolve_tmdb_genre_param(genre_name: str, media_type: str) -> Optional[str]:
    g = (genre_name or "").strip().lower()
    if not g:
        return None
    if g in _TMDB_SPLIT_GENRES:
        tv_val, movie_val = _TMDB_SPLIT_GENRES[g]
        return tv_val if media_type == "tv" else movie_val
    for gid, label in TMDB_GENRES.items():
        if label.lower() == g:
            return str(gid)
    return None


def _strip_html(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    clean = html.unescape(_WS_RE.sub(" ", _TAG_RE.sub(" ", str(text)))).strip()
    return clean or None


def get_tmdb_key(conn: sqlite3.Connection) -> str:
    cfg = get_core_settings(conn)
    return str(cfg.get("tmdb_api_key") or "").strip()


def _tmdb_get(api_key: str, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    query = dict(params or {})
    headers = dict(_HEADERS)
    if api_key.startswith("eyJ") or len(api_key) > 45:
        headers["Authorization"] = f"Bearer {api_key}"
    else:
        query["api_key"] = api_key
    resp = requests.get(
        f"{TMDB_API_BASE}{path}",
        params=query,
        headers=headers,
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    if resp.status_code != 200:
        raise ValueError(f"TMDB returned HTTP {resp.status_code}")
    return resp.json()


def _load_snapshot(conn: sqlite3.Connection, key: str) -> Optional[Tuple[datetime, Any]]:
    try:
        row = conn.execute(
            "SELECT payload_json, updated_at FROM watchroom_snapshot_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
        if not row:
            return None
        ts = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts, json.loads(row["payload_json"])
    except Exception:
        return None


def _save_snapshot(conn: sqlite3.Connection, key: str, data: Any, ts: datetime) -> None:
    try:
        conn.execute(
            """
            INSERT INTO watchroom_snapshot_cache (cache_key, payload_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (key, json.dumps(data), ts.isoformat()),
        )
        conn.commit()
    except Exception:
        pass


def list_subscriptions(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT service_id, enabled, monthly_cost FROM watchroom_subscriptions").fetchall()
    enabled_map = {str(r["service_id"]): bool(r["enabled"]) for r in rows}
    cost_map = {str(r["service_id"]): round(float(r["monthly_cost"] or 0.0), 2) for r in rows}
    return [
        {
            "service_id": s["id"],
            "name": s["name"],
            "short_name": s["short_name"],
            "enabled": enabled_map.get(s["id"], True),
            "monthly_cost": cost_map.get(s["id"], 0.0),
            "accent": s["accent"],
            "web_url": s["web_url"],
            "firetv_package": s["firetv_package"],
        }
        for s in STREAMING_SERVICES
    ]


def toggle_subscription(
    conn: sqlite3.Connection,
    service_id: str,
    enabled: Optional[bool] = None,
    monthly_cost: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    if service_id not in SERVICE_BY_ID:
        return None
    existing = conn.execute(
        "SELECT enabled, monthly_cost FROM watchroom_subscriptions WHERE service_id = ?",
        (service_id,),
    ).fetchone()
    next_enabled = (1 if enabled else 0) if enabled is not None else (int(existing["enabled"]) if existing else 1)
    next_cost = (
        max(0.0, min(500.0, round(float(monthly_cost), 2)))
        if monthly_cost is not None
        else (round(float(existing["monthly_cost"] or 0.0), 2) if existing else 0.0)
    )
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO watchroom_subscriptions (service_id, name, enabled, monthly_cost, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(service_id) DO UPDATE SET
            enabled = excluded.enabled,
            monthly_cost = excluded.monthly_cost,
            updated_at = excluded.updated_at
        """,
        (service_id, SERVICE_BY_ID[service_id]["name"], next_enabled, next_cost, now),
    )
    conn.commit()
    invalidate_watchroom_catalog_caches()
    return next((s for s in list_subscriptions(conn) if s["service_id"] == service_id), None)


def compute_watch_wrapped(conn: sqlite3.Connection) -> Dict[str, Any]:
    subs = list_subscriptions(conn)
    qrows = conn.execute(
        "SELECT id, title, media_type, status, user_rating, services_json, watched_episodes_json, year FROM watchroom_queue"
    ).fetchall()

    watched_count = 0
    watching_count = 0
    want_count = 0
    movies_count = 0
    series_count = 0
    total_episodes = 0
    ratings: List[float] = []
    service_stats: Dict[str, Dict[str, Any]] = {
        s["service_id"]: {
            "service_id": s["service_id"],
            "name": s["name"],
            "enabled": s["enabled"],
            "monthly_cost": s["monthly_cost"],
            "watched_count": 0,
            "active_count": 0,
            "want_count": 0,
        }
        for s in subs
    }
    top_rated: List[Dict[str, Any]] = []
    sub_name_to_id = {s["name"].lower(): s["service_id"] for s in subs}
    sub_short_to_id = {s["short_name"].lower(): s["service_id"] for s in subs}

    for r in qrows:
        st = str(r["status"] or "want").lower()
        mt = str(r["media_type"] or "tv").lower()
        if st == "watched":
            watched_count += 1
        elif st == "watching":
            watching_count += 1
        else:
            want_count += 1
        if mt == "movie":
            movies_count += 1
        else:
            series_count += 1
        try:
            eps = json.loads(r["watched_episodes_json"] or "[]")
            if isinstance(eps, list):
                total_episodes += len(eps)
        except Exception:
            pass
        if r["user_rating"] is not None:
            rt = float(r["user_rating"])
            ratings.append(rt)
            top_rated.append(
                {
                    "id": int(r["id"]),
                    "title": str(r["title"] or ""),
                    "media_type": mt,
                    "rating": rt,
                    "year": r["year"],
                }
            )
        try:
            svcs = json.loads(r["services_json"] or "[]")
            if isinstance(svcs, list):
                for sv in svcs:
                    key = str(sv or "").strip().lower()
                    sid = key if key in service_stats else (sub_name_to_id.get(key) or sub_short_to_id.get(key))
                    if sid and sid in service_stats:
                        if st == "watched":
                            service_stats[sid]["watched_count"] += 1
                        elif st == "watching":
                            service_stats[sid]["active_count"] += 1
                        else:
                            service_stats[sid]["want_count"] += 1
        except Exception:
            pass

    by_service = []
    total_spend = 0.0
    for s in service_stats.values():
        cost = float(s["monthly_cost"] or 0.0)
        if s["enabled"]:
            total_spend += cost
        w_cnt = int(s["watched_count"])
        cpw = round(cost / w_cnt, 2) if (cost > 0 and w_cnt > 0) else None
        underused = bool(s["enabled"] and cost > 0 and w_cnt == 0 and int(s["active_count"]) == 0)
        by_service.append({**s, "cost_per_watched": cpw, "underused": underused})

    by_service.sort(key=lambda x: (-x["monthly_cost"], -x["watched_count"], x["name"]))
    top_rated.sort(key=lambda x: (-x["rating"], x["title"]))
    return {
        "total_titles": len(qrows),
        "watched_count": watched_count,
        "watching_count": watching_count,
        "want_count": want_count,
        "movies_count": movies_count,
        "series_count": series_count,
        "total_episodes_watched": total_episodes,
        "avg_user_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "total_monthly_spend": round(total_spend, 2),
        "by_service": by_service,
        "top_rated": top_rated[:8],
    }


def _enabled_service_ids(conn: sqlite3.Connection) -> List[str]:
    return [s["service_id"] for s in list_subscriptions(conn) if s["enabled"]]


def _queue_lookup_map(conn: sqlite3.Connection) -> Dict[Tuple[str, str, str], str]:
    rows = conn.execute("SELECT source, media_type, external_id, status FROM watchroom_queue").fetchall()
    return {(r["source"], r["media_type"], str(r["external_id"])): str(r["status"]) for r in rows}


def _annotate_queue(items: List[Dict[str, Any]], qmap: Dict[Tuple[str, str, str], str]) -> List[Dict[str, Any]]:
    for item in items:
        st = qmap.get((item["source"], item["media_type"], str(item["external_id"])))
        item["in_queue"] = st is not None
        item["queue_status"] = st
    return items


def _tmdb_img(path: Optional[str], base: str = TMDB_IMG_W500) -> Optional[str]:
    if not path:
        return None
    return f"{base}{path}"


def _extract_us_providers(providers_payload: Dict[str, Any], enabled_ids: set[str]) -> Tuple[List[str], List[str]]:
    us = (providers_payload.get("results") or {}).get("US") or {}
    included: List[str] = []
    other: List[str] = []

    for bucket in ("flatrate", "free", "ads"):
        for p in us.get(bucket) or []:
            pid = p.get("provider_id")
            sid = match_service_by_tmdb_provider(pid) if pid is not None else None
            if sid and sid in enabled_ids:
                if sid not in included:
                    included.append(sid)
            else:
                pname = str(p.get("provider_name") or "").strip()
                if pname and pname not in other:
                    other.append(pname)

    for bucket, label in (("rent", "Rent"), ("buy", "Buy")):
        for p in (us.get(bucket) or [])[:3]:
            pname = str(p.get("provider_name") or "").strip()
            tag = f"{pname} ({label})"
            if pname and tag not in other:
                other.append(tag)
    return included, other[:8]


def _tvmaze_show_to_summary(show: Dict[str, Any]) -> Dict[str, Any]:
    web_ch = (show.get("webChannel") or {}).get("name")
    net_ch = (show.get("network") or {}).get("name")
    net_label = web_ch or net_ch
    svc = match_service_from_network(web_ch) or match_service_from_network(net_ch)
    img = show.get("image") or {}
    rating = (show.get("rating") or {}).get("average")
    premiered = str(show.get("premiered") or "")
    return {
        "source": "tvmaze",
        "media_type": "tv",
        "external_id": str(show.get("id") or ""),
        "title": str(show.get("name") or "Untitled"),
        "overview": _strip_html(show.get("summary")),
        "poster_url": img.get("medium") or img.get("original"),
        "backdrop_url": img.get("original") or img.get("medium"),
        "year": premiered[:4] if len(premiered) >= 4 else None,
        "rating": round(float(rating), 1) if rating is not None else None,
        "genres": list(show.get("genres") or [])[:4],
        "services": [svc] if svc else [],
        "network_name": net_label,
        "in_queue": False,
        "queue_status": None,
    }


def _discover_tvmaze(
    target_services: List[str],
    media_type: str,
    genre: str,
    sort_by: str,
) -> Dict[str, Any]:
    if media_type == "movie":
        return {"items": [], "total_results": 0}

    seen_ids: set[str] = set()
    items: List[Dict[str, Any]] = []
    target_set = set(target_services)

    today = datetime.now(timezone.utc).date()
    dates = [(today + timedelta(days=d)).isoformat() for d in range(3)]

    def _fetch_day(d_str: str) -> List[Dict[str, Any]]:
        r = requests.get(
            f"{TVMAZE_API_BASE}/schedule/web",
            params={"country": "US", "date": d_str},
            headers=_HEADERS,
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        return r.json() if r.status_code == 200 and isinstance(r.json(), list) else []

    with ThreadPoolExecutor(max_workers=4) as pool:
        day_futs = [pool.submit(_fetch_day, d) for d in dates]
        shows_fut = pool.submit(
            requests.get,
            f"{TVMAZE_API_BASE}/shows",
            params={"page": 0},
            headers=_HEADERS,
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        for fut in day_futs:
            for ep in fut.result() or []:
                emb = ep.get("_embedded") or {}
                show = emb.get("show") or ep.get("show") or {}
                sid = str(show.get("id") or "")
                if not sid or sid in seen_ids:
                    continue
                summary = _tvmaze_show_to_summary(show)
                if not summary["services"] or not any(s in target_set for s in summary["services"]):
                    continue
                seen_ids.add(sid)
                items.append(summary)

        try:
            sresp = shows_fut.result()
            if sresp.status_code == 200 and isinstance(sresp.json(), list):
                for show in sresp.json():
                    sid = str(show.get("id") or "")
                    if not sid or sid in seen_ids:
                        continue
                    summary = _tvmaze_show_to_summary(show)
                    if not summary["services"] or not any(s in target_set for s in summary["services"]):
                        continue
                    seen_ids.add(sid)
                    items.append(summary)
        except Exception:
            pass

    if genre.strip():
        g_low = genre.strip().lower()
        items = [it for it in items if any(g_low in g.lower() for g in it.get("genres") or [])]

    if sort_by == "rating":
        items.sort(key=lambda x: (x.get("rating") or 0.0), reverse=True)
    elif sort_by == "newest":
        items.sort(key=lambda x: (x.get("year") or "0000"), reverse=True)
    else:
        items.sort(key=lambda x: ((1 if x.get("rating") else 0), x.get("rating") or 0.0), reverse=True)

    return {"items": items[:36], "total_results": len(items)}


def _tmdb_item_to_summary(raw: Dict[str, Any], mtype: str, default_services: List[str]) -> Dict[str, Any]:
    title = raw.get("name") if mtype == "tv" else raw.get("title")
    date_str = str(raw.get("first_air_date") if mtype == "tv" else raw.get("release_date") or "")
    rating = raw.get("vote_average")
    genres = [TMDB_GENRES[gid] for gid in (raw.get("genre_ids") or []) if gid in TMDB_GENRES][:4]
    return {
        "source": "tmdb",
        "media_type": mtype,
        "external_id": str(raw.get("id") or ""),
        "title": str(title or "Untitled"),
        "overview": _strip_html(raw.get("overview")),
        "poster_url": _tmdb_img(raw.get("poster_path"), TMDB_IMG_W500),
        "backdrop_url": _tmdb_img(raw.get("backdrop_path"), TMDB_IMG_W1280),
        "year": date_str[:4] if len(date_str) >= 4 else None,
        "rating": round(float(rating), 1) if rating is not None else None,
        "genres": genres,
        "services": list(default_services),
        "network_name": None,
        "in_queue": False,
        "queue_status": None,
    }


def _discover_tmdb(
    api_key: str,
    enabled_ids: List[str],
    target_services: List[str],
    media_type: str,
    genre: str,
    sort_by: str,
    page: int,
) -> Dict[str, Any]:
    provider_ids: List[int] = []
    network_ids: List[int] = []
    for sid in target_services:
        svc = SERVICE_BY_ID.get(sid)
        if svc:
            provider_ids.extend(svc["tmdb_provider_ids"])
            network_ids.extend(svc.get("tmdb_network_ids") or [])
    provider_pipe = "|".join(str(p) for p in provider_ids)
    network_pipe = "|".join(str(n) for n in network_ids) if (len(target_services) == 1 and not provider_ids) else ""

    sort_param = {
        "rating": "vote_average.desc",
        "newest": "first_air_date.desc" if media_type == "tv" else "primary_release_date.desc",
    }.get(sort_by, "popularity.desc")

    types_to_fetch = ["tv"] if network_pipe else (["tv", "movie"] if media_type == "all" else [media_type])
    if network_pipe and media_type == "movie":
        return {"items": [], "total_results": 0}
    default_tags = [target_services[0]] if len(target_services) == 1 else []
    collected: List[Dict[str, Any]] = []
    total_results = 0

    for mt in types_to_fetch:
        params: Dict[str, Any] = {
            "sort_by": sort_param,
            "page": page,
            "language": "en-US",
        }
        if network_pipe:
            params["with_networks"] = network_pipe
        elif provider_pipe:
            params["watch_region"] = "US"
            params["with_watch_monetization_types"] = "flatrate"
            params["with_watch_providers"] = provider_pipe
        else:
            params["watch_region"] = "US"
            params["with_watch_monetization_types"] = "flatrate"
        if sort_by == "rating":
            params["vote_count.gte"] = 100
        genre_param = _resolve_tmdb_genre_param(genre, mt)
        if genre_param is not None:
            params["with_genres"] = genre_param
        data = _tmdb_get(api_key, f"/discover/{mt}", params)
        total_results += int(data.get("total_results") or 0)
        for row in data.get("results") or []:
            if not row.get("id"):
                continue
            collected.append(_tmdb_item_to_summary(row, mt, default_tags))

    if sort_by == "rating":
        collected.sort(key=lambda x: (x.get("rating") or 0.0), reverse=True)
    elif sort_by == "newest":
        collected.sort(key=lambda x: (x.get("year") or "0000"), reverse=True)

    capped = collected[:24]

    # Enrich US provider badges on top 12 discover cards when viewing multiple services
    enabled_set = set(enabled_ids)
    if len(target_services) != 1 and capped:
        def _enrich(it: Dict[str, Any]) -> None:
            try:
                prov = _tmdb_get(api_key, f"/{it['media_type']}/{it['external_id']}/watch/providers")
                inc, _ = _extract_us_providers(prov, enabled_set)
                if inc:
                    it["services"] = inc
            except Exception:
                pass

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_enrich, it) for it in capped[:12]]
            for fut in as_completed(futs):
                fut.result()

    return {"items": capped, "total_results": total_results or len(capped)}


def discover_catalog(
    conn: sqlite3.Connection,
    media_type: str = "all",
    service: str = "all",
    genre: str = "",
    sort_by: str = "popularity",
    page: int = 1,
    force: bool = False,
) -> Dict[str, Any]:
    api_key = get_tmdb_key(conn)
    has_tmdb = bool(api_key)
    mode = "tmdb" if has_tmdb else "tvmaze"
    mt = media_type if media_type in ("all", "tv", "movie") else "all"
    sb = sort_by if sort_by in ("popularity", "rating", "newest") else "popularity"
    pg = max(1, int(page))

    enabled_ids = _enabled_service_ids(conn)
    if service != "all" and service in SERVICE_BY_ID:
        target_services = [service]
    else:
        target_services = enabled_ids or [s["id"] for s in STREAMING_SERVICES]

    sub_sig = ",".join(sorted(enabled_ids))
    cache_key_tuple = (mode, mt, service, genre.strip().lower(), sb, pg, sub_sig)
    snap_key = f"discover:{mode}:{mt}:{service}:{genre.strip().lower()}:{sb}:{pg}:{sub_sig}"
    now = datetime.now(timezone.utc)
    qmap = _queue_lookup_map(conn)

    if not force:
        with _CATALOG_LOCK:
            cached = _DISCOVER_CACHE.get(cache_key_tuple)
            if cached is not None and (now - cached[0]).total_seconds() < CACHE_TTL_SECONDS:
                res = dict(cached[1])
                res["items"] = _annotate_queue([dict(x) for x in res["items"]], qmap)
                return res
        snap = _load_snapshot(conn, snap_key)
        if snap is not None and (now - snap[0]).total_seconds() < CACHE_TTL_SECONDS:
            res = dict(snap[1])
            with _CATALOG_LOCK:
                _cache_put(_DISCOVER_CACHE, cache_key_tuple, (snap[0], res))
            res["items"] = _annotate_queue([dict(x) for x in res["items"]], qmap)
            return res

    if has_tmdb:
        raw = _discover_tmdb(api_key, enabled_ids, target_services, mt, genre, sb, pg)
    else:
        raw = _discover_tvmaze(target_services, mt, genre, sb)

    payload = {
        "catalog_mode": mode,
        "has_tmdb_key": has_tmdb,
        "items": raw["items"],
        "page": pg,
        "total_results": raw["total_results"],
        "updated_at": now.isoformat(),
    }
    _save_snapshot(conn, snap_key, payload, now)
    with _CATALOG_LOCK:
        _cache_put(_DISCOVER_CACHE, cache_key_tuple, (now, payload))

    out = dict(payload)
    out["items"] = _annotate_queue([dict(x) for x in payload["items"]], qmap)
    return out


def get_airing_schedule(
    conn: sqlite3.Connection,
    days: int = 7,
    service: str = "all",
    force: bool = False,
) -> Dict[str, Any]:
    span = max(1, min(7, int(days)))
    enabled_ids = _enabled_service_ids(conn)
    target_set = (
        {service}
        if service != "all" and service in SERVICE_BY_ID
        else set(enabled_ids or [s["id"] for s in STREAMING_SERVICES])
    )
    sub_sig = ",".join(sorted(target_set))
    cache_key_tuple = (span, service, sub_sig)
    snap_key = f"airing:{span}:{service}:{sub_sig}"
    now = datetime.now(timezone.utc)

    if not force:
        with _CATALOG_LOCK:
            cached = _AIRING_CACHE.get(cache_key_tuple)
            if cached is not None and (now - cached[0]).total_seconds() < CACHE_TTL_SECONDS:
                return dict(cached[1])
        snap = _load_snapshot(conn, snap_key)
        if snap is not None and (now - snap[0]).total_seconds() < CACHE_TTL_SECONDS:
            with _CATALOG_LOCK:
                _cache_put(_AIRING_CACHE, cache_key_tuple, (snap[0], snap[1]))
            return dict(snap[1])

    today = now.date()
    dates = [(today + timedelta(days=d)).isoformat() for d in range(span)]

    def _fetch_date(d_str: str) -> List[Dict[str, Any]]:
        try:
            r = requests.get(
                f"{TVMAZE_API_BASE}/schedule/web",
                params={"country": "US", "date": d_str},
                headers=_HEADERS,
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            return r.json() if r.status_code == 200 and isinstance(r.json(), list) else []
        except Exception:
            return []

    episodes: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(5, span)) as pool:
        for batch in pool.map(_fetch_date, dates):
            for ep in batch:
                emb = ep.get("_embedded") or {}
                show = emb.get("show") or ep.get("show") or {}
                web_ch = (show.get("webChannel") or {}).get("name")
                net_ch = (show.get("network") or {}).get("name")
                svc = match_service_from_network(web_ch) or match_service_from_network(net_ch)
                if not svc or svc not in target_set:
                    continue
                img = show.get("image") or {}
                episodes.append({
                    "id": str(ep.get("id") or f"{show.get('id')}_{ep.get('season')}_{ep.get('number')}"),
                    "show_id": str(show.get("id") or ""),
                    "show_title": str(show.get("name") or "Untitled"),
                    "episode_name": str(ep.get("name") or "Episode"),
                    "season": int(ep.get("season") or 1),
                    "number": int(ep.get("number") or 0),
                    "airdate": str(ep.get("airdate") or ""),
                    "airstamp": ep.get("airstamp"),
                    "runtime": ep.get("runtime"),
                    "service": svc,
                    "network_name": web_ch or net_ch,
                    "poster_url": img.get("medium") or img.get("original"),
                    "summary": _strip_html(ep.get("summary") or show.get("summary")),
                })

    episodes.sort(key=lambda e: (e["airdate"], e["show_title"], e["season"], e["number"]))
    payload = {"episodes": episodes[:60], "total": len(episodes), "updated_at": now.isoformat()}
    _save_snapshot(conn, snap_key, payload, now)
    with _CATALOG_LOCK:
        _cache_put(_AIRING_CACHE, cache_key_tuple, (now, payload))
    return payload


_COMING_GUIDE_CUES = (
    "coming to",
    "new on",
    "new to",
    "what's coming",
    "streaming in",
    "premiere date",
    "release date",
    "what to watch",
    "premieres",
)


def _coming_bucket(release_date_str: str, today: date) -> str:
    try:
        d = date.fromisoformat((release_date_str or "")[:10])
    except ValueError:
        return "coming_soon"
    delta = (d - today).days
    if delta <= 7:
        return "this_week"
    if delta <= 14:
        return "next_week"
    if delta <= 31:
        return "later_this_month"
    return "coming_soon"


def _extract_coming_guides(conn: sqlite3.Connection, service: str) -> List[Dict[str, Any]]:
    try:
        from .media import get_entertainment_news

        res = get_entertainment_news(conn, service=service, force=False)
        articles = res.get("articles") or []
    except Exception:
        return []

    guides: List[Dict[str, Any]] = []
    for art in articles:
        title = str(art.get("title") or "").strip()
        low = title.lower()
        if not title or not any(cue in low for cue in _COMING_GUIDE_CUES):
            continue
        svcs = list(art.get("services") or [])
        if service != "all" and service in SERVICE_BY_ID and service not in svcs:
            continue
        guides.append(
            {
                "title": title,
                "link": str(art.get("link") or ""),
                "publisher": str(art.get("publisher") or ""),
                "published_at": art.get("published_at"),
                "services": svcs,
            }
        )
        if len(guides) >= 8:
            break
    return guides


def get_coming_soon(
    conn: sqlite3.Connection,
    days: int = 45,
    service: str = "all",
    media_type: str = "all",
    force: bool = False,
) -> Dict[str, Any]:
    span = max(7, min(90, int(days)))
    mt = media_type if media_type in ("all", "tv", "movie") else "all"
    api_key = get_tmdb_key(conn)
    has_tmdb = bool(api_key)
    mode = "tmdb" if has_tmdb else "tvmaze"

    enabled_ids = _enabled_service_ids(conn)
    if service != "all" and service in SERVICE_BY_ID:
        target_services = [service]
    else:
        target_services = enabled_ids or [s["id"] for s in STREAMING_SERVICES]
    target_set = set(target_services)
    sub_sig = ",".join(sorted(enabled_ids))

    cache_key_tuple = (mode, span, service, mt, sub_sig)
    snap_key = f"coming_soon:{mode}:{span}:{service}:{mt}:{sub_sig}"
    now = datetime.now(timezone.utc)
    today = now.date()
    qmap = _queue_lookup_map(conn)

    if not force:
        with _CATALOG_LOCK:
            cached = _COMING_SOON_CACHE.get(cache_key_tuple)
            if cached is not None and (now - cached[0]).total_seconds() < CACHE_TTL_SECONDS:
                res = dict(cached[1])
                res["items"] = _annotate_queue([dict(x) for x in res["items"]], qmap)
                return res
        snap = _load_snapshot(conn, snap_key)
        if snap is not None and (now - snap[0]).total_seconds() < CACHE_TTL_SECONDS:
            res = dict(snap[1])
            with _CATALOG_LOCK:
                _cache_put(_COMING_SOON_CACHE, cache_key_tuple, (snap[0], res))
            res["items"] = _annotate_queue([dict(x) for x in res["items"]], qmap)
            return res

    collected: List[Dict[str, Any]] = []
    if has_tmdb:
        end_date = today + timedelta(days=span)
        yesterday = today - timedelta(days=1)
        provider_ids: List[int] = []
        network_ids: List[int] = []
        for sid in target_services:
            svc = SERVICE_BY_ID.get(sid)
            if svc:
                provider_ids.extend(svc["tmdb_provider_ids"])
                network_ids.extend(svc.get("tmdb_network_ids") or [])
        provider_pipe = "|".join(str(p) for p in provider_ids)
        network_pipe = (
            "|".join(str(n) for n in network_ids)
            if (len(target_services) == 1 and not provider_ids)
            else ""
        )
        default_tags = [target_services[0]] if len(target_services) == 1 else []

        def _base_params() -> Dict[str, Any]:
            p: Dict[str, Any] = {"sort_by": "popularity.desc", "page": 1, "language": "en-US"}
            if network_pipe:
                p["with_networks"] = network_pipe
            elif provider_pipe:
                p["watch_region"] = "US"
                p["with_watch_monetization_types"] = "flatrate"
                p["with_watch_providers"] = provider_pipe
            else:
                p["watch_region"] = "US"
                p["with_watch_monetization_types"] = "flatrate"
            return p

        seen_keys: set[Tuple[str, str]] = set()
        if mt in ("all", "tv"):
            prem_params = _base_params()
            prem_params["first_air_date.gte"] = today.isoformat()
            prem_params["first_air_date.lte"] = end_date.isoformat()
            prem_data = _tmdb_get(api_key, "/discover/tv", prem_params)
            for row in prem_data.get("results") or []:
                ext_id = str(row.get("id") or "")
                rel_date = str(row.get("first_air_date") or "").strip()
                if not ext_id or not rel_date:
                    continue
                seen_keys.add(("tv", ext_id))
                base = _tmdb_item_to_summary(row, "tv", default_tags)
                base.pop("year", None)
                base["release_date"] = rel_date
                base["release_kind"] = "series_premiere"
                base["episode_label"] = None
                base["bucket"] = _coming_bucket(rel_date, today)
                collected.append(base)

            ret_params = _base_params()
            ret_params["air_date.gte"] = today.isoformat()
            ret_params["air_date.lte"] = min(today + timedelta(days=30), end_date).isoformat()
            ret_params["first_air_date.lte"] = yesterday.isoformat()
            ret_data = _tmdb_get(api_key, "/discover/tv", ret_params)
            for row in ret_data.get("results") or []:
                ext_id = str(row.get("id") or "")
                if not ext_id or ("tv", ext_id) in seen_keys:
                    continue
                seen_keys.add(("tv", ext_id))
                rel_date = str(row.get("next_air_date") or today.isoformat()).strip()
                base = _tmdb_item_to_summary(row, "tv", default_tags)
                base.pop("year", None)
                base["release_date"] = rel_date
                base["release_kind"] = "returning_episode"
                base["episode_label"] = None
                base["bucket"] = _coming_bucket(rel_date, today)
                collected.append(base)

        if mt in ("all", "movie") and not network_pipe:
            mov_params = _base_params()
            mov_params["primary_release_date.gte"] = today.isoformat()
            mov_params["primary_release_date.lte"] = end_date.isoformat()
            mov_data = _tmdb_get(api_key, "/discover/movie", mov_params)
            for row in mov_data.get("results") or []:
                ext_id = str(row.get("id") or "")
                rel_date = str(row.get("release_date") or "").strip()
                if not ext_id or not rel_date or ("movie", ext_id) in seen_keys:
                    continue
                seen_keys.add(("movie", ext_id))
                base = _tmdb_item_to_summary(row, "movie", default_tags)
                base.pop("year", None)
                base["release_date"] = rel_date
                base["release_kind"] = "movie_release"
                base["episode_label"] = None
                base["bucket"] = _coming_bucket(rel_date, today)
                collected.append(base)

        enabled_set = set(enabled_ids)
        if len(target_services) != 1 and collected:
            def _enrich_coming(it: Dict[str, Any]) -> None:
                try:
                    prov = _tmdb_get(api_key, f"/{it['media_type']}/{it['external_id']}/watch/providers")
                    inc, _ = _extract_us_providers(prov, enabled_set)
                    if inc:
                        it["services"] = inc
                except Exception:
                    pass

            with ThreadPoolExecutor(max_workers=6) as pool:
                futs = [pool.submit(_enrich_coming, it) for it in collected[:14]]
                for fut in as_completed(futs):
                    fut.result()
    else:
        if mt != "movie":
            tvmaze_span = min(span, 21)
            dates = [(today + timedelta(days=d)).isoformat() for d in range(tvmaze_span)]

            def _fetch_web_day(d_str: str) -> List[Dict[str, Any]]:
                try:
                    r = requests.get(
                        f"{TVMAZE_API_BASE}/schedule/web",
                        params={"country": "US", "date": d_str},
                        headers=_HEADERS,
                        timeout=HTTP_TIMEOUT_SECONDS,
                    )
                    return r.json() if r.status_code == 200 and isinstance(r.json(), list) else []
                except Exception:
                    return []

            best_by_show: Dict[str, Dict[str, Any]] = {}
            with ThreadPoolExecutor(max_workers=6) as pool:
                for batch in pool.map(_fetch_web_day, dates):
                    for ep in batch:
                        emb = ep.get("_embedded") or {}
                        show = emb.get("show") or ep.get("show") or {}
                        sid = str(show.get("id") or "")
                        if not sid:
                            continue
                        web_ch = (show.get("webChannel") or {}).get("name")
                        net_ch = (show.get("network") or {}).get("name")
                        svc = match_service_from_network(web_ch) or match_service_from_network(net_ch)
                        if not svc or svc not in target_set:
                            continue

                        airdate = str(ep.get("airdate") or today.isoformat()).strip()
                        season = int(ep.get("season") or 1)
                        number = int(ep.get("number") or 0)
                        if season == 1 and number == 1:
                            rel_kind = "series_premiere"
                        elif number == 1:
                            rel_kind = "season_premiere"
                        else:
                            rel_kind = "returning_episode"

                        ep_name = str(ep.get("name") or "Episode")
                        ep_label = f"S{season:02d}E{number:02d} · {ep_name}" if number > 0 else ep_name
                        prio = (
                            airdate,
                            0 if rel_kind in ("series_premiere", "season_premiere") else 1,
                        )
                        existing = best_by_show.get(sid)
                        if existing is not None and existing["_prio"] <= prio:
                            continue

                        summary = _tvmaze_show_to_summary(show)
                        summary.pop("year", None)
                        summary["release_date"] = airdate
                        summary["release_kind"] = rel_kind
                        summary["episode_label"] = ep_label
                        summary["bucket"] = _coming_bucket(airdate, today)
                        summary["_prio"] = prio
                        best_by_show[sid] = summary

            for item in best_by_show.values():
                item.pop("_prio", None)
                collected.append(item)

    kind_rank = {
        "series_premiere": 0,
        "season_premiere": 1,
        "movie_release": 2,
        "returning_episode": 3,
    }
    collected.sort(
        key=lambda x: (
            x.get("release_date") or "9999-99-99",
            kind_rank.get(x.get("release_kind") or "", 4),
            -(float(x["rating"]) if x.get("rating") is not None else 0.0),
        )
    )
    capped = collected[:48]
    guides = _extract_coming_guides(conn, service)
    payload = {
        "catalog_mode": mode,
        "has_tmdb_key": has_tmdb,
        "days": span,
        "items": capped,
        "guides": guides,
        "updated_at": now.isoformat(),
    }
    _save_snapshot(conn, snap_key, payload, now)
    with _CATALOG_LOCK:
        _cache_put(_COMING_SOON_CACHE, cache_key_tuple, (now, payload))

    out = dict(payload)
    out["items"] = _annotate_queue([dict(x) for x in payload["items"]], qmap)
    return out


def _format_theater_movie(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ext_id = str(raw.get("id") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not ext_id or not title:
        return None
    base = _tmdb_item_to_summary(raw, "movie", [])
    base["release_date"] = str(raw.get("release_date") or "").strip() or None
    base["showtimes_url"] = f"https://www.google.com/search?q={quote_plus(title + ' showtimes near me')}"
    base["fandango_url"] = f"https://www.fandango.com/search?q={quote_plus(title)}"
    return base


def get_in_theaters(
    conn: sqlite3.Connection,
    region: str = "US",
    force: bool = False,
) -> Dict[str, Any]:
    reg = (region or "US").strip().upper()[:2] or "US"
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()

    api_key = get_tmdb_key(conn)
    if not api_key:
        return {
            "has_tmdb_key": False,
            "region": reg,
            "now_playing": [],
            "opening_soon": [],
            "updated_at": now.isoformat(),
        }

    qmap = _queue_lookup_map(conn)
    snap_key = f"theaters:{reg.lower()}"

    def _with_queue(src: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(src)
        out["now_playing"] = _annotate_queue([dict(x) for x in (src.get("now_playing") or [])], qmap)
        out["opening_soon"] = _annotate_queue([dict(x) for x in (src.get("opening_soon") or [])], qmap)
        return out

    if not force:
        with _CATALOG_LOCK:
            cached = _THEATERS_CACHE.get(reg)
            if cached is not None and (now - cached[0]).total_seconds() < CACHE_TTL_SECONDS:
                return _with_queue(cached[1])
        snap = _load_snapshot(conn, snap_key)
        if snap is not None and (now - snap[0]).total_seconds() < CACHE_TTL_SECONDS:
            snap_payload = dict(snap[1])
            with _CATALOG_LOCK:
                _cache_put(_THEATERS_CACHE, reg, (snap[0], snap_payload))
            return _with_queue(snap_payload)

    params = {"region": reg, "language": "en-US", "page": 1}
    with ThreadPoolExecutor(max_workers=2) as pool:
        np_fut = pool.submit(_tmdb_get, api_key, "/movie/now_playing", params)
        up_fut = pool.submit(_tmdb_get, api_key, "/movie/upcoming", params)
        np_data = np_fut.result() or {}
        up_data = up_fut.result() or {}

    now_playing: List[Dict[str, Any]] = []
    now_ids: set[str] = set()
    for row in np_data.get("results") or []:
        formatted = _format_theater_movie(row)
        if not formatted or formatted["external_id"] in now_ids:
            continue
        now_ids.add(formatted["external_id"])
        now_playing.append(formatted)
        if len(now_playing) >= 24:
            break

    opening_soon: List[Dict[str, Any]] = []
    soon_ids: set[str] = set()
    for row in up_data.get("results") or []:
        formatted = _format_theater_movie(row)
        if not formatted:
            continue
        ext_id = formatted["external_id"]
        if ext_id in now_ids or ext_id in soon_ids:
            continue
        rel_date = formatted.get("release_date") or ""
        if rel_date and rel_date < today_iso:
            continue
        soon_ids.add(ext_id)
        opening_soon.append(formatted)

    opening_soon.sort(
        key=lambda m: (
            m.get("release_date") or "9999-99-99",
            -(float(m["rating"]) if m.get("rating") is not None else 0.0),
        )
    )
    opening_soon = opening_soon[:24]

    payload = {
        "has_tmdb_key": True,
        "region": reg,
        "now_playing": now_playing,
        "opening_soon": opening_soon,
        "updated_at": now.isoformat(),
    }
    _save_snapshot(conn, snap_key, payload, now)
    with _CATALOG_LOCK:
        _cache_put(_THEATERS_CACHE, reg, (now, payload))

    return _with_queue(payload)


def search_catalog(
    conn: sqlite3.Connection,
    q: str,
    media_type: str = "all",
) -> Dict[str, Any]:
    clean_q = (q or "").strip()
    if not clean_q:
        return {"catalog_mode": "tmdb" if get_tmdb_key(conn) else "tvmaze", "query": "", "items": []}

    api_key = get_tmdb_key(conn)
    enabled_set = set(_enabled_service_ids(conn))
    qmap = _queue_lookup_map(conn)

    if api_key:
        data = _tmdb_get(
            api_key,
            "/search/multi",
            {"query": clean_q, "include_adult": "false", "language": "en-US", "page": 1},
        )
        items: List[Dict[str, Any]] = []
        for row in data.get("results") or []:
            mt = row.get("media_type")
            if mt not in ("tv", "movie"):
                continue
            if media_type in ("tv", "movie") and mt != media_type:
                continue
            items.append(_tmdb_item_to_summary(row, mt, []))
            if len(items) >= 12:
                break

        def _enrich(it: Dict[str, Any]) -> None:
            try:
                prov = _tmdb_get(api_key, f"/{it['media_type']}/{it['external_id']}/watch/providers")
                inc, _ = _extract_us_providers(prov, enabled_set)
                it["services"] = inc
            except Exception:
                pass

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_enrich, it) for it in items[:8]]
            for fut in as_completed(futs):
                fut.result()

        return {"catalog_mode": "tmdb", "query": clean_q, "items": _annotate_queue(items, qmap)}

    resp = requests.get(
        f"{TVMAZE_API_BASE}/search/shows",
        params={"q": clean_q},
        headers=_HEADERS,
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    if resp.status_code != 200:
        raise ValueError(f"TVMaze returned HTTP {resp.status_code}")
    items = []
    for row in (resp.json() or [])[:20]:
        show = row.get("show") or {}
        if not show.get("id"):
            continue
        items.append(_tvmaze_show_to_summary(show))
    return {"catalog_mode": "tvmaze", "query": clean_q, "items": _annotate_queue(items, qmap)}


def _pick_trailers(videos_payload: Dict[str, Any]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    yt = [
        v
        for v in (videos_payload.get("results") or [])
        if str(v.get("site") or "").lower() == "youtube" and v.get("key")
    ]
    yt.sort(
        key=lambda v: (
            1 if str(v.get("type") or "").lower() == "trailer" else 0,
            1 if v.get("official") else 0,
        ),
        reverse=True,
    )
    trailers = [
        {
            "key": str(v["key"]),
            "name": str(v.get("name") or "Trailer"),
            "site": "YouTube",
            "trailer_type": str(v.get("type") or "Trailer"),
            "official": bool(v.get("official")),
        }
        for v in yt[:6]
    ]
    return (trailers[0]["key"] if trailers else None), trailers


def get_tmdb_season_episodes(conn: sqlite3.Connection, tv_id: str, season_number: int) -> List[Dict[str, Any]]:
    api_key = get_tmdb_key(conn)
    if not api_key:
        raise ValueError("TMDB API key is required to load TMDB season episodes.")
    data = _tmdb_get(api_key, f"/tv/{tv_id}/season/{season_number}", {"language": "en-US"})
    episodes: List[Dict[str, Any]] = []
    for ep in data.get("episodes") or []:
        s_num = int(ep.get("season_number") or season_number)
        e_num = int(ep.get("episode_number") or 0)
        episodes.append({
            "id": f"S{s_num:02d}E{e_num:02d}",
            "season": s_num,
            "number": e_num,
            "name": str(ep.get("name") or f"Episode {e_num}"),
            "airdate": ep.get("air_date"),
            "runtime": ep.get("runtime"),
            "summary": _strip_html(ep.get("overview")),
            "still_url": _tmdb_img(ep.get("still_path"), TMDB_IMG_W500),
        })
    return episodes


def get_title_detail(
    conn: sqlite3.Connection,
    source: str,
    media_type: str,
    item_id: str,
) -> Dict[str, Any]:
    enabled_set = set(_enabled_service_ids(conn))
    q_row = conn.execute(
        "SELECT * FROM watchroom_queue WHERE source = ? AND media_type = ? AND external_id = ?",
        (source, media_type, str(item_id)),
    ).fetchone()
    queue_entry = _row_to_queue(q_row) if q_row else None

    if source == "tmdb":
        api_key = get_tmdb_key(conn)
        if not api_key:
            raise ValueError("TMDB API key is required for TMDB title details.")
        mt = "tv" if media_type == "tv" else "movie"
        data = _tmdb_get(
            api_key,
            f"/{mt}/{item_id}",
            {"append_to_response": "videos,credits,recommendations,watch/providers", "language": "en-US"},
        )
        title = str(data.get("name") if mt == "tv" else data.get("title") or "Untitled")
        date_str = str(data.get("first_air_date") if mt == "tv" else data.get("release_date") or "")
        runtime = (
            (data.get("episode_run_time") or [None])[0]
            if mt == "tv"
            else data.get("runtime")
        )
        included, other_prov = _extract_us_providers(data.get("watch/providers") or {}, enabled_set)
        trailer_key, trailers = _pick_trailers(data.get("videos") or {})

        cast = [
            {
                "name": str(c.get("name") or ""),
                "character": c.get("character"),
                "profile_url": _tmdb_img(c.get("profile_path"), TMDB_IMG_W500),
            }
            for c in ((data.get("credits") or {}).get("cast") or [])[:10]
            if c.get("name")
        ]
        seasons = [
            {
                "season_number": int(s.get("season_number") or 0),
                "name": str(s.get("name") or f"Season {s.get('season_number')}"),
                "episode_count": int(s.get("episode_count") or 0),
                "air_date": s.get("air_date"),
            }
            for s in (data.get("seasons") or [])
            if int(s.get("season_number") or 0) > 0
        ]

        episodes: List[Dict[str, Any]] = []
        if mt == "tv" and seasons:
            try:
                episodes = get_tmdb_season_episodes(conn, str(item_id), seasons[0]["season_number"])
            except Exception:
                episodes = []

        recs = [
            _tmdb_item_to_summary(r, mt, [])
            for r in ((data.get("recommendations") or {}).get("results") or [])[:8]
            if r.get("id")
        ]
        official_url = str(data.get("homepage") or "").strip() or None
        direct_watch_urls = _match_direct_watch_urls([official_url])

        return {
            "source": "tmdb",
            "media_type": mt,
            "external_id": str(data.get("id") or item_id),
            "title": title,
            "tagline": str(data.get("tagline") or "") or None,
            "overview": _strip_html(data.get("overview")),
            "poster_url": _tmdb_img(data.get("poster_path"), TMDB_IMG_W500),
            "backdrop_url": _tmdb_img(data.get("backdrop_path"), TMDB_IMG_W1280),
            "year": date_str[:4] if len(date_str) >= 4 else None,
            "status_label": data.get("status"),
            "runtime": int(runtime) if runtime else None,
            "rating": round(float(data["vote_average"]), 1) if data.get("vote_average") is not None else None,
            "genres": [str(g.get("name")) for g in (data.get("genres") or []) if g.get("name")],
            "included_services": included,
            "other_providers": other_prov,
            "trailer_key": trailer_key,
            "trailers": trailers,
            "cast": cast,
            "seasons": seasons,
            "episodes": episodes,
            "recommendations": recs,
            "queue_entry": queue_entry,
            "official_url": official_url,
            "direct_watch_urls": direct_watch_urls,
        }

    # TVMaze deep detail
    resp = requests.get(
        f"{TVMAZE_API_BASE}/shows/{item_id}",
        params={"embed[]": ["episodes", "cast"]},
        headers=_HEADERS,
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    if resp.status_code == 404:
        raise LookupError(f"TVMaze show {item_id} not found.")
    if resp.status_code != 200:
        raise ValueError(f"TVMaze returned HTTP {resp.status_code}")
    show = resp.json()
    web_ch = (show.get("webChannel") or {}).get("name")
    net_ch = (show.get("network") or {}).get("name")
    svc = match_service_from_network(web_ch) or match_service_from_network(net_ch)
    included = [svc] if (svc and svc in enabled_set) else []
    other_prov = [p for p in (web_ch, net_ch) if p and not included]

    emb = show.get("_embedded") or {}
    episodes_raw = emb.get("episodes") or []
    season_counts: Dict[int, Dict[str, Any]] = {}
    episodes: List[Dict[str, Any]] = []
    for ep in episodes_raw:
        s_num = int(ep.get("season") or 1)
        e_num = int(ep.get("number") or 0)
        sc = season_counts.setdefault(s_num, {"season_number": s_num, "name": f"Season {s_num}", "episode_count": 0, "air_date": ep.get("airdate")})
        sc["episode_count"] += 1
        img_ep = ep.get("image") or {}
        episodes.append({
            "id": f"S{s_num:02d}E{e_num:02d}",
            "season": s_num,
            "number": e_num,
            "name": str(ep.get("name") or f"Episode {e_num}"),
            "airdate": ep.get("airdate"),
            "runtime": ep.get("runtime"),
            "summary": _strip_html(ep.get("summary")),
            "still_url": img_ep.get("medium") or img_ep.get("original"),
        })

    cast = []
    for c in (emb.get("cast") or [])[:10]:
        person = c.get("person") or {}
        char = c.get("character") or {}
        pimg = person.get("image") or {}
        if person.get("name"):
            cast.append({
                "name": str(person["name"]),
                "character": char.get("name"),
                "profile_url": pimg.get("medium") or pimg.get("original"),
            })

    img = show.get("image") or {}
    premiered = str(show.get("premiered") or "")
    rating = (show.get("rating") or {}).get("average")
    official_url = str(show.get("officialSite") or "").strip() or None
    direct_watch_urls = _match_direct_watch_urls([official_url])
    return {
        "source": "tvmaze",
        "media_type": "tv",
        "external_id": str(show.get("id") or item_id),
        "title": str(show.get("name") or "Untitled"),
        "tagline": None,
        "overview": _strip_html(show.get("summary")),
        "poster_url": img.get("medium") or img.get("original"),
        "backdrop_url": img.get("original") or img.get("medium"),
        "year": premiered[:4] if len(premiered) >= 4 else None,
        "status_label": show.get("status"),
        "runtime": show.get("averageRuntime") or show.get("runtime"),
        "rating": round(float(rating), 1) if rating is not None else None,
        "genres": list(show.get("genres") or []),
        "included_services": included,
        "other_providers": other_prov,
        "trailer_key": None,
        "trailers": [],
        "cast": cast,
        "seasons": [season_counts[k] for k in sorted(season_counts.keys())],
        "episodes": episodes,
        "recommendations": [],
        "queue_entry": queue_entry,
        "official_url": official_url,
        "direct_watch_urls": direct_watch_urls,
    }


def _row_to_queue(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        services = json.loads(row["services_json"] or "[]")
    except Exception:
        services = []
    try:
        watched = json.loads(row["watched_episodes_json"] or "[]")
    except Exception:
        watched = []
    return {
        "id": int(row["id"]),
        "source": row["source"],
        "media_type": row["media_type"],
        "external_id": row["external_id"],
        "title": row["title"],
        "poster_url": row["poster_url"],
        "backdrop_url": row["backdrop_url"],
        "overview": row["overview"],
        "year": row["year"],
        "rating": row["rating"],
        "services": services if isinstance(services, list) else [],
        "status": row["status"],
        "user_rating": row["user_rating"],
        "watched_episodes": watched if isinstance(watched, list) else [],
        "total_episodes": int(row["total_episodes"] or 0),
        "notes": row["notes"] or "",
        "updated_at": row["updated_at"],
    }


def list_queue(conn: sqlite3.Connection, status: Optional[str] = None) -> List[Dict[str, Any]]:
    if status and status in ("want", "watching", "completed"):
        rows = conn.execute(
            "SELECT * FROM watchroom_queue WHERE status = ? ORDER BY updated_at DESC, id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM watchroom_queue ORDER BY updated_at DESC, id DESC").fetchall()
    return [_row_to_queue(r) for r in rows]


def upsert_queue_item(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    st = str(payload.get("status") or "want").strip().lower()
    if st not in ("want", "watching", "completed"):
        st = "want"
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO watchroom_queue (
            source, media_type, external_id, title, poster_url, backdrop_url,
            overview, year, rating, services_json, status, total_episodes, notes, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source, media_type, external_id) DO UPDATE SET
            title = excluded.title,
            poster_url = COALESCE(excluded.poster_url, watchroom_queue.poster_url),
            backdrop_url = COALESCE(excluded.backdrop_url, watchroom_queue.backdrop_url),
            overview = COALESCE(excluded.overview, watchroom_queue.overview),
            year = COALESCE(excluded.year, watchroom_queue.year),
            rating = COALESCE(excluded.rating, watchroom_queue.rating),
            services_json = CASE
                WHEN excluded.services_json != '[]' THEN excluded.services_json
                ELSE watchroom_queue.services_json
            END,
            status = excluded.status,
            total_episodes = CASE
                WHEN excluded.total_episodes > 0 THEN excluded.total_episodes
                ELSE watchroom_queue.total_episodes
            END,
            notes = CASE
                WHEN excluded.notes != '' THEN excluded.notes
                ELSE watchroom_queue.notes
            END,
            updated_at = excluded.updated_at
        """,
        (
            payload["source"],
            payload["media_type"],
            str(payload["external_id"]),
            payload["title"].strip(),
            payload.get("poster_url"),
            payload.get("backdrop_url"),
            payload.get("overview"),
            payload.get("year"),
            payload.get("rating"),
            json.dumps(payload.get("services") or []),
            st,
            int(payload.get("total_episodes") or 0),
            str(payload.get("notes") or ""),
            now,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM watchroom_queue WHERE source = ? AND media_type = ? AND external_id = ?",
        (payload["source"], payload["media_type"], str(payload["external_id"])),
    ).fetchone()
    return _row_to_queue(row)


def update_queue_item(conn: sqlite3.Connection, item_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM watchroom_queue WHERE id = ?", (item_id,)).fetchone()
    if not row:
        return None
    fields: List[str] = []
    vals: List[Any] = []
    if updates.get("status") is not None:
        st = str(updates["status"]).strip().lower()
        if st in ("want", "watching", "completed"):
            fields.append("status = ?")
            vals.append(st)
    if "user_rating" in updates and updates["user_rating"] is not None:
        r_val = max(1, min(5, int(updates["user_rating"])))
        fields.append("user_rating = ?")
        vals.append(r_val)
    if updates.get("watched_episodes") is not None:
        clean_eps = sorted({str(e) for e in updates["watched_episodes"]})
        fields.append("watched_episodes_json = ?")
        vals.append(json.dumps(clean_eps))
    if updates.get("total_episodes") is not None:
        fields.append("total_episodes = ?")
        vals.append(max(0, int(updates["total_episodes"])))
    if updates.get("notes") is not None:
        fields.append("notes = ?")
        vals.append(str(updates["notes"]))

    if fields:
        fields.append("updated_at = ?")
        vals.append(datetime.now(timezone.utc).isoformat())
        vals.append(item_id)
        conn.execute(f"UPDATE watchroom_queue SET {', '.join(fields)} WHERE id = ?", vals)
        conn.commit()

    updated = conn.execute("SELECT * FROM watchroom_queue WHERE id = ?", (item_id,)).fetchone()
    return _row_to_queue(updated)


def delete_queue_item(conn: sqlite3.Connection, item_id: int) -> bool:
    cur = conn.execute("DELETE FROM watchroom_queue WHERE id = ?", (item_id,))
    conn.commit()
    return cur.rowcount > 0
