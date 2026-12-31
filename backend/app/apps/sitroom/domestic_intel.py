from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import html
import io
import json
import logging
import math
import os
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

import defusedxml.ElementTree as DET
import requests

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _LAST_LLM_MODEL_USED,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_core_settings,
    get_last_llm_model_used,
    require_gemini_key,
)
from ...core.media_feeds import parse_feed_xml
from .polymarket import get_polymarket_payload

logger = logging.getLogger(__name__)

DOMESTIC_FRESH_TTL_SECONDS = 1800
DOMESTIC_DEGRADED_TTL_SECONDS = 300
CHATTER_FRESH_TTL_SECONDS = 1200
CCC_CSV_TTL_SECONDS = 21600
LOCAL_WATCH_TTL_SECONDS = 300

NWS_ACTIVE_ALERTS_URL = "https://api.weather.gov/alerts/active"
GOOGLE_NEWS_RSS_SEARCH_URL = "https://news.google.com/rss/search"

_REQUEST_HEADERS = {
    "User-Agent": "Credenza-Briefcase/1.0 (local-first domestic ground-truth monitor)"
}
_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

OPENFEMA_DISASTERS_URL = (
    "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
    "?$orderby=declarationDate%20desc&$top=100"
)
DHS_NTAS_XML_URL = "https://www.dhs.gov/ntas/1.1/feed.xml"
DHS_PRESS_RSS_URL = "https://news.google.com/rss/search?q=site:dhs.gov+when:14d&hl=en-US&gl=US&ceid=US:en"
CISA_ICS_XML_URL = "https://www.cisa.gov/cybersecurity-advisories/ics-advisories.xml"
CISA_ALL_XML_URL = "https://www.cisa.gov/cybersecurity-advisories/all.xml"
CCC_CSV_URL = (
    "https://raw.githubusercontent.com/nonviolent-action-lab/"
    "crowd-counting-consortium/master/ccc_compiled_2025-present.csv"
)
ACLED_API_URL = "https://api.acleddata.com/acled/read"
GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_GEO_URL = "https://api.gdeltproject.org/api/v2/geo/geo"

PRIMARY_DIRECTIVES_NEWS_RSS = (
    "https://news.google.com/rss/search?"
    "q=(site:fema.gov+OR+site:ready.gov+OR+site:dhs.gov+OR+site:ec.europa.eu+OR+site:gov.uk+OR+site:msb.se+OR+site:bbk.bund.de)"
    "+(preparedness+OR+%2272+hours%22+OR+%223+days%22+OR+emergency+OR+stockpile+OR+resilience+OR+civil+protection)"
    "+when:30d&hl=en-US&gl=US&ceid=US:en"
)
MEDIA_ECHO_DIRECTIVES_RSS = (
    "https://news.google.com/rss/search?"
    "q=(%223+day+supply%22+OR+%2272+hours%22+OR+%22emergency+supply%22+OR+%22stockpile+food%22)"
    "+(government+OR+citizens+OR+officials+OR+preparedness)"
    "+when:14d&hl=en-US&gl=US&ceid=US:en"
)

REDDIT_SEARCH_SUBS = ("news", "PrepperIntel", "usanews")
BLUESKY_SEARCH_URL = (
    "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts"
    "?q=US+protest+OR+curfew+OR+%22national+guard%22+OR+%22civil+unrest%22+OR+%223-day+supply%22&limit=25"
)
LEMMY_POST_LIST_URL = "https://lemmy.world/api/v3/post/list"
LEMMY_SEARCH_URL = "https://lemmy.world/api/v3/search"
MASTODON_TAG_URL_TMPL = "https://mastodon.social/api/v1/timelines/tag/{tag}"
HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"

_DOMESTIC_LOCK = threading.Lock()
_GROUND_TRUTH_CACHE: Dict[str, Any] = {"ts": None, "data": None, "degraded": False}
_DIRECTIVES_CACHE: Dict[str, Any] = {"ts": None, "data": None, "degraded": False}
_CHATTER_CACHE: Dict[str, Any] = {"ts": None, "data": None, "degraded": False}
_CCC_CSV_CACHE: Dict[str, Any] = {"ts": None, "data": None, "degraded": False}
_LOCAL_WATCH_CACHE: Dict[str, Any] = {"ts": None, "data": None, "sig": ""}
_BG_REFRESH_STATE: Dict[str, bool] = {"domestic": False, "local_watch": False}

_LINK_HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_US_STATE_CENTROIDS: Dict[str, Tuple[str, float, float]] = {
    "AL": ("Alabama", 32.806671, -86.791130),
    "AK": ("Alaska", 61.370716, -152.404419),
    "AZ": ("Arizona", 33.729759, -111.431221),
    "AR": ("Arkansas", 34.969704, -92.373123),
    "CA": ("California", 36.116203, -119.681564),
    "CO": ("Colorado", 39.059811, -105.311104),
    "CT": ("Connecticut", 41.597782, -72.755371),
    "DE": ("Delaware", 39.318523, -75.507141),
    "DC": ("District of Columbia", 38.9072, -77.0369),
    "FL": ("Florida", 27.766279, -81.686783),
    "GA": ("Georgia", 33.040619, -83.643074),
    "HI": ("Hawaii", 21.094318, -157.498337),
    "ID": ("Idaho", 44.240459, -114.478828),
    "IL": ("Illinois", 40.349457, -88.986137),
    "IN": ("Indiana", 39.849426, -86.258278),
    "IA": ("Iowa", 42.011539, -93.210526),
    "KS": ("Kansas", 38.526600, -96.726486),
    "KY": ("Kentucky", 37.668140, -84.670067),
    "LA": ("Louisiana", 31.169546, -91.867805),
    "ME": ("Maine", 44.693947, -69.381927),
    "MD": ("Maryland", 39.063946, -76.802101),
    "MA": ("Massachusetts", 42.230171, -71.530106),
    "MI": ("Michigan", 43.326618, -84.536095),
    "MN": ("Minnesota", 45.694454, -93.900192),
    "MS": ("Mississippi", 32.741646, -89.678696),
    "MO": ("Missouri", 38.456085, -92.288368),
    "MT": ("Montana", 46.921925, -110.454353),
    "NE": ("Nebraska", 41.125370, -98.268082),
    "NV": ("Nevada", 38.313515, -117.055374),
    "NH": ("New Hampshire", 43.452492, -71.563896),
    "NJ": ("New Jersey", 40.298904, -74.521011),
    "NM": ("New Mexico", 34.840515, -106.248482),
    "NY": ("New York", 42.165726, -74.948051),
    "NC": ("North Carolina", 35.630066, -79.806419),
    "ND": ("North Dakota", 47.528912, -99.784012),
    "OH": ("Ohio", 40.388783, -82.764915),
    "OK": ("Oklahoma", 35.565342, -96.928917),
    "OR": ("Oregon", 44.572021, -122.070938),
    "PA": ("Pennsylvania", 40.590752, -77.209755),
    "PR": ("Puerto Rico", 18.220833, -66.590149),
    "RI": ("Rhode Island", 41.680893, -71.511780),
    "SC": ("South Carolina", 33.856892, -80.945007),
    "SD": ("South Dakota", 44.299782, -99.438828),
    "TN": ("Tennessee", 35.747845, -86.692345),
    "TX": ("Texas", 31.054487, -97.563461),
    "UT": ("Utah", 40.150032, -111.862434),
    "VT": ("Vermont", 44.045876, -72.710686),
    "VA": ("Virginia", 37.769337, -78.169968),
    "WA": ("Washington", 47.400902, -121.490494),
    "WV": ("West Virginia", 38.491226, -80.954453),
    "WI": ("Wisconsin", 44.268543, -89.616508),
    "WY": ("Wyoming", 42.755966, -107.302490),
}
_STATE_NAME_TO_CODE: Dict[str, str] = {v[0].lower(): k for k, v in _US_STATE_CENTROIDS.items()}

_MAJOR_US_CITIES: Dict[str, Tuple[str, str, float, float]] = {
    "new york": ("New York", "NY", 40.7128, -74.0060),
    "nyc": ("New York", "NY", 40.7128, -74.0060),
    "los angeles": ("Los Angeles", "CA", 34.0522, -118.2437),
    "chicago": ("Chicago", "IL", 41.8781, -87.6298),
    "washington": ("Washington", "DC", 38.9072, -77.0369),
    "seattle": ("Seattle", "WA", 47.6062, -122.3321),
    "portland": ("Portland", "OR", 45.5152, -122.6784),
    "minneapolis": ("Minneapolis", "MN", 44.9778, -93.2650),
    "atlanta": ("Atlanta", "GA", 33.7490, -84.3880),
    "austin": ("Austin", "TX", 30.2672, -97.7431),
    "houston": ("Houston", "TX", 29.7604, -95.3698),
    "dallas": ("Dallas", "TX", 32.7767, -96.7970),
    "philadelphia": ("Philadelphia", "PA", 39.9526, -75.1652),
    "boston": ("Boston", "MA", 42.3601, -71.0589),
    "miami": ("Miami", "FL", 25.7617, -80.1918),
    "denver": ("Denver", "CO", 39.7392, -104.9903),
    "phoenix": ("Phoenix", "AZ", 33.4484, -112.0740),
    "detroit": ("Detroit", "MI", 42.3314, -83.0458),
    "san francisco": ("San Francisco", "CA", 37.7749, -122.4194),
    "oakland": ("Oakland", "CA", 37.8044, -122.2712),
    "new orleans": ("New Orleans", "LA", 29.9511, -90.0715),
    "charlotte": ("Charlotte", "NC", 35.2271, -80.8431),
    "nashville": ("Nashville", "TN", 36.1627, -86.7816),
}

_PRIMARY_DOMAINS = (
    ".gov",
    ".mil",
    ".gov.uk",
    "europa.eu",
    "msb.se",
    "bbk.bund.de",
    "72tuntia.fi",
    "ready.gov",
    "fema.gov",
    "dhs.gov",
    "cisa.gov",
    "energy.gov",
)

_CHATTER_TOPICS: List[Tuple[str, str, Tuple[str, ...]]] = [
    ("3_day_supply", "3-Day / 72-Hour Supply", ("3-day", "3 day", "72 hour", "72-hour", "stockpile", "emergency kit")),
    ("national_guard", "National Guard Deployments", ("national guard", "title 32", "guard troops")),
    ("power_grid", "Power Grid / Substation Disruption", ("power grid", "blackout", "substation", "grid attack", "outage")),
    ("curfew_riot", "Curfews & Violent Clashes", ("curfew", "riot", "looting", "violent", "clashes", "tear gas")),
    ("protest_march", "Protests & Demonstrations", ("protest", "march", "demonstration", "rally", "strike", "picket")),
    ("port_supply", "Ports & Supply Chain", ("port strike", "dockworker", "supply chain", "freight")),
    ("cyber_infra", "CISA / Critical Cyber Threat", ("cisa", "ransomware", "critical infrastructure", "cyberattack")),
    ("border_ops", "Border & Federal Operations", ("border", "dhs", "fema", "evacuation")),
]


def invalidate_domestic_intel_caches() -> None:
    with _DOMESTIC_LOCK:
        _GROUND_TRUTH_CACHE.update({"ts": None, "data": None, "degraded": False})
        _DIRECTIVES_CACHE.update({"ts": None, "data": None, "degraded": False})
        _CHATTER_CACHE.update({"ts": None, "data": None, "degraded": False})
        _CCC_CSV_CACHE.update({"ts": None, "data": None, "degraded": False})
        _LOCAL_WATCH_CACHE.update({"ts": None, "data": None, "sig": ""})


def _load_snapshot(conn: Optional[sqlite3.Connection], cache_key: str) -> Optional[Tuple[datetime, Any]]:
    if conn is None:
        return None
    try:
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
        conn.execute(
            """
            INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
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


def _mask_email(email: str) -> str:
    clean = str(email or "").strip()
    if "@" not in clean:
        return (clean[:2] + "***") if len(clean) >= 2 else ""
    local, dom = clean.split("@", 1)
    masked_local = (local[:2] + "***") if len(local) > 2 else "***"
    return f"{masked_local}@{dom}"


def get_acled_config(conn: sqlite3.Connection, include_secret: bool = False) -> Dict[str, Any]:
    from .acled import get_acled_config as _acled_get_config

    return _acled_get_config(conn, include_secret=include_secret)


def save_acled_config(
    conn: sqlite3.Connection,
    email: str = "",
    api_key: str = "",
    password: str = "",
    regions: Optional[List[str]] = None,
    auto_sync_enabled: Optional[bool] = None,
) -> Dict[str, Any]:
    from .acled import save_acled_config as _acled_save_config

    res = _acled_save_config(
        conn,
        email=email,
        api_key=api_key,
        password=password,
        regions=regions,
        auto_sync_enabled=auto_sync_enabled,
    )
    invalidate_domestic_intel_caches()
    return res


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else str(tag).lower()


def _child_text(node: Any, name: str) -> str:
    target = name.lower()
    for ch in node:
        if _local_tag(ch.tag) == target:
            return str(ch.text or "").strip()
    return ""


def _parse_dt(raw: Any) -> Optional[datetime]:
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        if re.match(r"^\d{8}T\d{6}Z?$", s):
            dt = datetime.strptime(s[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            return dt
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[:31], fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None


def _clean_html(raw: str) -> str:
    txt = html.unescape(str(raw or ""))
    txt = _TAG_STRIP_RE.sub(" ", txt)
    return _WS_RE.sub(" ", txt).strip()


def _stable_id(prefix: str, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:12]
    return f"{prefix}:{digest}"


def _extract_us_city_state(text: str, state_hint: str = "", city_hint: str = "") -> Tuple[str, str, float, float]:
    low = f" {text.lower()} "
    if city_hint:
        clow = city_hint.strip().lower()
        if clow in _MAJOR_US_CITIES:
            cname, st, lat, lng = _MAJOR_US_CITIES[clow]
            return cname, state_hint or st, lat, lng
    for key, (cname, st, lat, lng) in _MAJOR_US_CITIES.items():
        if f" {key} " in low or f"{key}," in low:
            return cname, state_hint or st, lat, lng

    st_code = str(state_hint or "").strip().upper()
    if st_code in _US_STATE_CENTROIDS:
        st_name, lat, lng = _US_STATE_CENTROIDS[st_code]
        return city_hint or st_name, st_code, lat, lng
    if state_hint and state_hint.strip().lower() in _STATE_NAME_TO_CODE:
        st_code = _STATE_NAME_TO_CODE[state_hint.strip().lower()]
        st_name, lat, lng = _US_STATE_CENTROIDS[st_code]
        return city_hint or st_name, st_code, lat, lng

    for st_name_low, code in _STATE_NAME_TO_CODE.items():
        if f" {st_name_low} " in low:
            st_name, lat, lng = _US_STATE_CENTROIDS[code]
            return city_hint or st_name, code, lat, lng

    return city_hint or "United States", st_code or "US", 38.9072, -97.0


def _classify_unrest_category(text: str, arrests: int = 0, injuries: int = 0, damage: bool = False) -> Tuple[str, str, int]:
    low = text.lower()
    if (
        injuries > 0
        or damage
        or any(
            k in low
            for k in ("riot", "looting", "arson", "molotov", "shooting", "mob violence", "armed clash", "vandalism")
        )
    ):
        return "violent_unrest", "high", 76
    if (
        arrests > 0
        or any(
            k in low
            for k in (
                "curfew",
                "national guard",
                "arrest",
                "tear gas",
                "rubber bullet",
                "dispersed",
                "intervention",
                "clashes",
                "standoff",
            )
        )
    ):
        return "protest_intervention", "elevated", 56
    return "peaceful_protest", "moderate", 32


def _fetch_openfema_declarations(now: datetime) -> Tuple[Dict[str, Any], List[Dict[str, Any]], bool]:
    cutoff_90d = now - timedelta(days=90)
    cutoff_30d = now - timedelta(days=30)
    empty_summary = {
        "count_30d": 0,
        "count_90d": 0,
        "monthly_avg_90d": 0.0,
        "recent": [],
    }
    try:
        resp = requests.get(OPENFEMA_DISASTERS_URL, headers=_REQUEST_HEADERS, timeout=8)
        if resp.status_code != 200:
            return empty_summary, [], True
        payload = resp.json() if hasattr(resp, "json") else {}
        rows = payload.get("DisasterDeclarationsSummaries") or []
        seen_disasters: set[str] = set()
        decls_90d: List[Dict[str, Any]] = []
        decls_30d: List[Dict[str, Any]] = []
        events: List[Dict[str, Any]] = []

        for r in rows:
            if not isinstance(r, dict):
                continue
            dnum = str(r.get("disasterNumber") or "").strip()
            st = str(r.get("state") or "").strip().upper()
            dedup_key = f"{dnum}:{st}"
            if dedup_key in seen_disasters:
                continue
            dt = _parse_dt(r.get("declarationDate"))
            if dt is None or dt < cutoff_90d:
                continue
            seen_disasters.add(dedup_key)

            dtype = str(r.get("declarationType") or "DR").strip().upper()
            inc_type = str(r.get("incidentType") or "Emergency").strip()
            title = str(r.get("declarationTitle") or f"FEMA {dtype}: {inc_type}").strip()
            area = str(r.get("designatedArea") or "").strip()
            url = f"https://www.fema.gov/disaster/{dnum}" if dnum else "https://www.fema.gov/disaster/declarations"

            item = {
                "disaster_number": dnum,
                "state": st,
                "declaration_type": dtype,
                "incident_type": inc_type,
                "title": title,
                "designated_area": area,
                "declared_at": dt.isoformat(),
                "url": url,
            }
            decls_90d.append(item)
            if dt >= cutoff_30d:
                decls_30d.append(item)
                st_name, lat, lng = _US_STATE_CENTROIDS.get(st, ("United States", 38.9, -97.0))
                sev = "high" if dtype in ("EM", "DR") else "elevated"
                sev_score = 72 if dtype == "EM" else (58 if dtype == "DR" else 46)
                events.append(
                    {
                        "id": _stable_id("fema", dedup_key),
                        "title": f"FEMA {dtype}-{dnum}: {title} ({st})",
                        "category": "fema_declaration",
                        "severity": sev,
                        "severity_score": sev_score,
                        "lat": lat,
                        "lng": lng,
                        "city": area or st_name,
                        "state": st,
                        "actors": ["FEMA", f"{st} Emergency Management"],
                        "source": "OpenFEMA",
                        "url": url,
                        "published_at": dt.isoformat(),
                        "summary": f"{inc_type} ({dtype}) · {area or st_name}",
                        "peaceful": None,
                    }
                )

        summary = {
            "count_30d": len(decls_30d),
            "count_90d": len(decls_90d),
            "monthly_avg_90d": round(len(decls_90d) / 3.0, 1),
            "recent": decls_30d[:12],
        }
        return summary, events[:30], False
    except Exception as exc:
        logger.debug("OpenFEMA fetch failed: %s", exc)
        return empty_summary, [], True


def _fetch_dhs_ntas(now: datetime) -> Tuple[Dict[str, Any], List[Dict[str, Any]], bool]:
    default_status = {
        "status": "quiet",
        "active_count": 0,
        "level": "No Active Alert",
        "headline": "No active DHS NTAS alert or bulletin",
        "alerts": [],
        "url": "https://www.dhs.gov/national-terrorism-advisory-system",
    }
    try:
        resp = requests.get(DHS_NTAS_XML_URL, headers=_REQUEST_HEADERS, timeout=8)
        if resp.status_code != 200 or not resp.text:
            return default_status, [], True
        root = DET.fromstring(resp.text)
        active_alerts: List[Dict[str, Any]] = []
        raw_items: List[Dict[str, Any]] = []
        for elem in root.iter():
            tag = _local_tag(elem.tag)
            if tag not in ("alert", "bulletin", "item", "entry"):
                continue
            atype = str(elem.attrib.get("type") or _child_text(elem, "type") or tag).strip()
            title = _child_text(elem, "title") or _child_text(elem, "summary") or f"DHS NTAS {atype.title()}"
            summary = _clean_html(_child_text(elem, "summary") or _child_text(elem, "description") or title)
            link = _child_text(elem, "link") or "https://www.dhs.gov/national-terrorism-advisory-system"
            start_raw = elem.attrib.get("start") or _child_text(elem, "start") or _child_text(elem, "pubdate")
            end_raw = elem.attrib.get("end") or _child_text(elem, "end") or _child_text(elem, "expires")
            end_dt = _parse_dt(end_raw)
            is_active = True if (end_dt is None or end_dt >= now) else False
            rec = {
                "type": atype,
                "title": title[:160],
                "summary": summary[:360],
                "start": start_raw or "",
                "end": end_raw or "",
                "active": is_active,
                "url": link,
            }
            if is_active:
                active_alerts.append(rec)
            raw_items.append(rec)

        if active_alerts:
            top = active_alerts[0]
            top_type = top["type"].lower()
            is_imminent = "imminent" in top_type or "imminent" in top["title"].lower()
            status_obj = {
                "status": "imminent" if is_imminent else "elevated",
                "active_count": len(active_alerts),
                "level": "Imminent Alert" if is_imminent else f"NTAS {top['type'].title()}",
                "headline": top["title"],
                "alerts": active_alerts[:6],
                "url": top["url"],
            }
            return status_obj, active_alerts[:6], False
        return default_status, raw_items[:4], False
    except Exception as exc:
        logger.debug("DHS NTAS fetch failed: %s", exc)
        return default_status, [], True


def _fetch_cisa_ics(now: datetime) -> Tuple[Dict[str, Any], List[Dict[str, Any]], bool]:
    cutoff_14d = now - timedelta(days=14)
    empty = {"count_14d": 0, "grid_energy_14d": 0, "recent": []}
    try:
        resp = requests.get(CISA_ICS_XML_URL, headers=_BROWSER_HEADERS, timeout=12)
        resp.encoding = "utf-8"
        if resp.status_code != 200 or not resp.text:
            return empty, [], True
        items = parse_feed_xml(resp.text, publisher="CISA ICS", category="cyber_infra")
        recent_14d: List[Dict[str, Any]] = []
        grid_cnt = 0
        events: List[Dict[str, Any]] = []
        for it in items:
            pub_dt = _parse_dt(it.get("published_at"))
            if pub_dt and pub_dt < cutoff_14d:
                continue
            title = str(it.get("title") or "").strip()
            summary = _clean_html(it.get("summary") or "")
            combo = f"{title} {summary}".lower()
            is_grid = any(k in combo for k in ("energy", "power", "grid", "electric", "water", "pipeline", "scada", "siemens", "schneider"))
            if is_grid:
                grid_cnt += 1
            rec = {
                "title": title,
                "url": str(it.get("link") or "https://www.cisa.gov/news-events/ics-advisories"),
                "published_at": pub_dt.isoformat() if pub_dt else "",
                "is_infra": is_grid,
                "summary": summary[:220],
            }
            recent_14d.append(rec)
            if len(events) < 8:
                events.append(
                    {
                        "id": _stable_id("cisa_ics", rec["url"] or title),
                        "title": f"CISA ICS: {title}",
                        "category": "cyber_infra",
                        "severity": "high" if is_grid else "elevated",
                        "severity_score": 68 if is_grid else 52,
                        "lat": 38.9072,
                        "lng": -77.0369,
                        "city": "Washington",
                        "state": "DC",
                        "actors": ["CISA ICS"],
                        "source": "CISA ICS",
                        "url": rec["url"],
                        "published_at": rec["published_at"],
                        "summary": rec["summary"],
                        "peaceful": None,
                    }
                )
        return (
            {
                "count_14d": len(recent_14d),
                "grid_energy_14d": grid_cnt,
                "recent": recent_14d[:10],
            },
            events,
            False,
        )
    except Exception as exc:
        logger.debug("CISA ICS fetch failed: %s", exc)
        return empty, [], True


def _fetch_acled_us_events(conn: sqlite3.Connection, now: datetime) -> Tuple[List[Dict[str, Any]], str]:
    from .acled import get_acled_us_domestic_events

    agg_events = get_acled_us_domestic_events(conn, now)
    if agg_events:
        return agg_events, "ok"

    cfg = get_acled_config(conn, include_secret=True)
    if not cfg.get("configured"):
        return [], "not_configured"
    if cfg.get("auth_mode") != "legacy_api" or not cfg.get("api_key"):
        return [], "ready_to_sync"
    since_date = (now - timedelta(days=90)).strftime("%Y-%m-%d")
    try:
        resp = requests.get(
            ACLED_API_URL,
            params={
                "key": cfg["api_key"],
                "email": cfg["email"],
                "country": "United States",
                "event_date": since_date,
                "event_date_where": ">=",
                "limit": 500,
            },
            headers=_REQUEST_HEADERS,
            timeout=10,
        )
        if resp.status_code != 200:
            return [], "error"
        payload = resp.json() if hasattr(resp, "json") else {}
        rows = payload.get("data") or []
        out: List[Dict[str, Any]] = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            sub = str(r.get("sub_event_type") or r.get("event_type") or "").strip()
            sub_low = sub.lower()
            fatalities = int(float(r.get("fatalities") or 0))
            if "peaceful protest" in sub_low:
                cat, sev, sev_score, peaceful = "peaceful_protest", "moderate", 34, True
            elif "intervention" in sub_low:
                cat, sev, sev_score, peaceful = "protest_intervention", "elevated", 58, False
            elif any(k in sub_low for k in ("violent", "excessive force", "mob", "armed", "attack", "explosion")) or fatalities > 0:
                cat, sev, sev_score, peaceful = "violent_unrest", "high", 80 if fatalities == 0 else 92, False
            else:
                cat, sev, sev_score, peaceful = "peaceful_protest", "moderate", 35, True

            city = str(r.get("location") or "").strip()
            state = str(r.get("admin1") or "").strip()
            try:
                lat = float(r.get("latitude"))
                lng = float(r.get("longitude"))
            except Exception:
                _, _, lat, lng = _extract_us_city_state(f"{city} {state}", state_hint=state, city_hint=city)
            st_code = _STATE_NAME_TO_CODE.get(state.lower(), state[:2].upper() if len(state) == 2 else state)

            actors: List[str] = []
            for ak in ("actor1", "assoc_actor_1", "actor2"):
                av = str(r.get(ak) or "").strip()
                if av and "protesters (united states)" not in av.lower() and av not in actors:
                    actors.append(av)
            if not actors and r.get("actor1"):
                actors.append(str(r["actor1"]).strip())

            ev_date = str(r.get("event_date") or "")[:10]
            notes = str(r.get("notes") or "")[:240]
            title = f"{sub or 'US Incident'}: {city or state} ({actors[0] if actors else 'Demonstrators'})"
            out.append(
                {
                    "id": _stable_id("acled", str(r.get("event_id_cnty") or f"{ev_date}:{city}:{notes[:40]}")),
                    "title": title,
                    "category": cat,
                    "severity": sev,
                    "severity_score": sev_score,
                    "lat": lat,
                    "lng": lng,
                    "city": city or state or "United States",
                    "state": st_code,
                    "actors": actors[:4],
                    "source": "ACLED",
                    "url": "https://acleddata.com/dashboard/",
                    "published_at": f"{ev_date}T12:00:00+00:00" if ev_date else now.isoformat(),
                    "summary": notes,
                    "peaceful": peaceful,
                }
            )
        return out, "ok"
    except Exception as exc:
        logger.debug("ACLED fetch failed: %s", exc)
        return [], "error"


def _fetch_ccc_csv_events(now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    # Crowd Counting Consortium's GitHub CSV feed was retired upstream (404).
    # Keep helper signature intact for callers while returning cleanly without degraded warnings.
    return [], False


def _fetch_gdelt_us_unrest(now: datetime) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], bool]:
    query = 'sourcelang:english sourcecountry:US (protest OR demonstration OR riot OR curfew OR "National Guard" OR blockade OR clashes OR "civil unrest")'

    def _pull_tl() -> Tuple[List[Dict[str, Any]], bool]:
        pts: List[Dict[str, Any]] = []
        try:
            r_tl = requests.get(
                GDELT_DOC_URL,
                params={"query": query, "mode": "timelinevolraw", "timespan": "90d", "format": "json"},
                headers=_REQUEST_HEADERS,
                timeout=5,
            )
            if r_tl.status_code == 200:
                pl = r_tl.json() if hasattr(r_tl, "json") else {}
                series = (pl.get("timeline") or [{}])[0].get("data") or []
                for pt in series:
                    dt = _parse_dt(pt.get("date"))
                    val = int(round(float(pt.get("value") or 0)))
                    if dt:
                        pts.append({"date": dt.strftime("%Y-%m-%d"), "value": val})
                return pts, False
        except Exception as exc:
            logger.debug("GDELT US timeline fetch failed: %s", exc)
        return pts, True

    def _pull_geo() -> Tuple[List[Dict[str, Any]], bool]:
        evs: List[Dict[str, Any]] = []
        try:
            r_geo = requests.get(
                GDELT_GEO_URL,
                params={"query": query, "mode": "PointData", "timespan": "72h", "format": "GeoJSON", "maxpoints": 60},
                headers=_REQUEST_HEADERS,
                timeout=5,
            )
            if r_geo.status_code == 200:
                gj = r_geo.json() if hasattr(r_geo, "json") else {}
                for feat in gj.get("features") or []:
                    coords = (feat.get("geometry") or {}).get("coordinates") or []
                    if len(coords) < 2:
                        continue
                    lng, lat = float(coords[0]), float(coords[1])
                    if not (18.0 <= lat <= 72.0 and -170.0 <= lng <= -64.0):
                        continue
                    props = feat.get("properties") or {}
                    loc_name = str(props.get("name") or "United States").strip()
                    raw_html = str(props.get("html") or "")
                    links = _LINK_HREF_RE.findall(raw_html)
                    title = _clean_html(links[0][1]) if links else f"US Unrest Reports near {loc_name}"
                    url = links[0][0] if links else "https://api.gdeltproject.org/"
                    city, state, _, _ = _extract_us_city_state(f"{loc_name} {title}")
                    cat, sev, sev_score = _classify_unrest_category(title)
                    evs.append(
                        {
                            "id": _stable_id("gdelt_us", f"{loc_name}:{title[:48]}"),
                            "title": title[:160],
                            "category": cat,
                            "severity": sev,
                            "severity_score": sev_score,
                            "lat": lat,
                            "lng": lng,
                            "city": city if city != "United States" else loc_name.split(",")[0].strip(),
                            "state": state,
                            "actors": [],
                            "source": "GDELT US",
                            "url": url,
                            "published_at": now.isoformat(),
                            "summary": f"{loc_name} · {int(props.get('count') or 1)} media reports (geolocated).",
                            "peaceful": cat == "peaceful_protest",
                        }
                    )
                return evs, False
        except Exception as exc:
            logger.debug("GDELT US geo fetch failed: %s", exc)
        return evs, True

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_tl = pool.submit(_pull_tl)
        f_geo = pool.submit(_pull_geo)
        timeline_pts, deg_tl = f_tl.result()
        geo_events, deg_geo = f_geo.result()

    return timeline_pts, geo_events, (deg_tl or deg_geo)


def fetch_us_domestic_ground_truth(
    conn: sqlite3.Connection,
    window: str = "90d",
    force: bool = False,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if not force:
        with _DOMESTIC_LOCK:
            ts = _GROUND_TRUTH_CACHE.get("ts")
            cached = _GROUND_TRUTH_CACHE.get("data")
            deg = bool(_GROUND_TRUTH_CACHE.get("degraded", False))
            ttl = DOMESTIC_DEGRADED_TTL_SECONDS if deg else DOMESTIC_FRESH_TTL_SECONDS
            if cached is not None and ts is not None and (now - ts).total_seconds() < ttl:
                return dict(cached)

        snap = _load_snapshot(conn, "domestic_ground_truth_v1")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, dict) and (now - snap_ts).total_seconds() < DOMESTIC_FRESH_TTL_SECONDS:
                any_snap_deg = any(
                    v == "degraded" for v in (snap_data.get("sources_status") or {}).values()
                )
                with _DOMESTIC_LOCK:
                    _GROUND_TRUTH_CACHE.update(
                        {"ts": snap_ts, "data": snap_data, "degraded": any_snap_deg}
                    )
                return dict(snap_data)

    acled_events: List[Dict[str, Any]] = []
    acled_status = "not_configured"
    with ThreadPoolExecutor(max_workers=6) as pool:
        f_fema = pool.submit(_fetch_openfema_declarations, now)
        f_ntas = pool.submit(_fetch_dhs_ntas, now)
        f_ics = pool.submit(_fetch_cisa_ics, now)
        f_ccc = pool.submit(_fetch_ccc_csv_events, now)
        f_gdelt = pool.submit(_fetch_gdelt_us_unrest, now)

        fema_summary, fema_events, fema_deg = f_fema.result()
        ntas_status, _, ntas_deg = f_ntas.result()
        ics_summary, ics_events, ics_deg = f_ics.result()
        ccc_events, ccc_deg = f_ccc.result()
        gdelt_tl, gdelt_events, gdelt_deg = f_gdelt.result()

    acled_events, acled_status = _fetch_acled_us_events(conn, now)

    unrest_events: List[Dict[str, Any]] = []
    seen_ev: set[str] = set()
    # Priority order: ACLED -> CCC -> GDELT US geo
    for ev in acled_events + ccc_events + gdelt_events:
        dk = f"{ev['city'].lower()}:{ev['category']}:{str(ev.get('published_at') or '')[:10]}:{ev['title'][:32].lower()}"
        if dk in seen_ev:
            continue
        seen_ev.add(dk)
        unrest_events.append(ev)

    cutoff_7d = now - timedelta(days=7)
    cutoff_30d = now - timedelta(days=30)

    def _is_recent(ev: Dict[str, Any], cutoff: datetime) -> bool:
        dt = _parse_dt(ev.get("published_at"))
        return dt is None or dt >= cutoff

    unrest_7d = [e for e in unrest_events if _is_recent(e, cutoff_7d)]
    unrest_30d = [e for e in unrest_events if _is_recent(e, cutoff_30d)]

    peaceful_cnt = sum(1 for e in unrest_events if e.get("category") == "peaceful_protest")
    interv_cnt = sum(1 for e in unrest_events if e.get("category") == "protest_intervention")
    violent_cnt = sum(1 for e in unrest_events if e.get("category") == "violent_unrest")
    total_unrest = len(unrest_events)
    peaceful_pct = round((peaceful_cnt / total_unrest) * 100.0, 1) if total_unrest else 100.0

    # Daily series & 90-day baseline
    win_days = 7 if window == "7d" else (30 if window == "30d" else 90)
    by_date: Dict[str, Dict[str, int]] = {}
    for ev in unrest_events:
        dt = _parse_dt(ev.get("published_at"))
        dstr = dt.strftime("%Y-%m-%d") if dt else now.strftime("%Y-%m-%d")
        rec = by_date.setdefault(dstr, {"verified": 0, "violent": 0, "gdelt": 0})
        rec["verified"] += 1
        if ev.get("category") in ("violent_unrest", "protest_intervention"):
            rec["violent"] += 1

    for pt in gdelt_tl:
        dstr = pt["date"]
        rec = by_date.setdefault(dstr, {"verified": 0, "violent": 0, "gdelt": 0})
        rec["gdelt"] = max(rec["gdelt"], int(pt["value"]))

    if not by_date:
        by_date[now.strftime("%Y-%m-%d")] = {"verified": 0, "violent": 0, "gdelt": 0}

    sorted_dates = sorted(by_date.keys())[-win_days:]
    daily_vals: List[int] = []
    for d in sorted_dates:
        row = by_date[d]
        val = row["verified"] if row["verified"] > 0 else row["gdelt"]
        daily_vals.append(val)

    # Weekly baseline average (scaled per day and per 7d)
    avg_daily = (sum(daily_vals) / len(daily_vals)) if daily_vals else 0.0
    baseline_weekly_avg_90d = round(avg_daily * 7.0, 1)
    events_7d_val = len(unrest_7d) if unrest_7d else sum(daily_vals[-7:])
    if baseline_weekly_avg_90d > 0:
        vs_baseline_pct = round(((events_7d_val - baseline_weekly_avg_90d) / baseline_weekly_avg_90d) * 100.0, 1)
    else:
        vs_baseline_pct = 0.0

    daily_series = [
        {
            "date": d,
            "verified_events": by_date[d]["verified"] if by_date[d]["verified"] > 0 else by_date[d]["gdelt"],
            "violent_events": by_date[d]["violent"],
            "baseline_avg": round(avg_daily, 1),
            "chatter_volume": 0,
        }
        for d in sorted_dates
    ]

    # Top cities aggregation
    city_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for ev in unrest_events:
        cname = str(ev.get("city") or "United States").strip()
        st = str(ev.get("state") or "US").strip()
        key = (cname, st)
        slot = city_map.setdefault(
            key,
            {
                "city": cname,
                "state": st,
                "total": 0,
                "peaceful": 0,
                "intervention": 0,
                "violent": 0,
                "lat": ev["lat"],
                "lng": ev["lng"],
            },
        )
        slot["total"] += 1
        cat = ev.get("category")
        if cat == "violent_unrest":
            slot["violent"] += 1
        elif cat == "protest_intervention":
            slot["intervention"] += 1
        else:
            slot["peaceful"] += 1
    top_cities = sorted(
        city_map.values(),
        key=lambda c: (c["violent"] * 3 + c["intervention"] * 2 + c["total"]),
        reverse=True,
    )[:12]

    # Top attributed actors aggregation
    actor_map: Dict[str, Dict[str, Any]] = {}
    for ev in unrest_events:
        for actor in ev.get("actors") or []:
            clean_a = str(actor).strip()
            if not clean_a:
                continue
            slot = actor_map.setdefault(
                clean_a,
                {"actor": clean_a, "count": 0, "violent_count": 0, "sources": []},
            )
            slot["count"] += 1
            if ev.get("category") in ("violent_unrest", "protest_intervention"):
                slot["violent_count"] += 1
            if ev["source"] not in slot["sources"]:
                slot["sources"].append(ev["source"])
    top_actors = sorted(actor_map.values(), key=lambda a: (a["violent_count"], a["count"]), reverse=True)[:12]

    # Strict hard-data Ground Truth Index (0..100) — zero chatter input
    ntas_comp = 80 if ntas_status["status"] == "imminent" else (55 if ntas_status["status"] == "elevated" else 14)
    fema_cnt = fema_summary["count_30d"]
    fema_comp = min(78, 16 + fema_cnt * 4)
    ics_cnt = ics_summary["count_14d"]
    ics_comp = min(72, 18 + ics_cnt * 4 + ics_summary["grid_energy_14d"] * 3)
    violent_share = ((violent_cnt * 2 + interv_cnt) / max(1, total_unrest)) * 100.0
    surge_bonus = max(0.0, min(28.0, vs_baseline_pct * 0.28))
    unrest_comp = min(88.0, 14.0 + violent_share * 0.65 + surge_bonus)

    ground_truth_index = int(
        round(max(8, min(100, ntas_comp * 0.25 + fema_comp * 0.25 + ics_comp * 0.20 + unrest_comp * 0.30)))
    )

    all_map_events = (unrest_events + fema_events + ics_events)[:120]
    space_weather = None
    try:
        from .telemetry import get_physical_hazards

        haz = get_physical_hazards(conn, theater="us_domestic", force=False, http_get=requests.get)
        sw = haz.get("space_weather")
        if isinstance(sw, dict) and sw.get("kp_index") is not None:
            space_weather = sw
    except Exception:
        space_weather = None

    sources_status = {
        "openfema": "degraded" if fema_deg else "ok",
        "dhs_ntas": "degraded" if ntas_deg else "ok",
        "cisa_ics": "degraded" if ics_deg else "ok",
        "ccc": "retired",
        "gdelt_us": "degraded" if gdelt_deg else "ok",
        "acled": acled_status,
        "space_weather": "ok" if space_weather else "degraded",
    }

    result = {
        "ground_truth_index": ground_truth_index,
        "events_7d": events_7d_val,
        "events_30d": len(unrest_30d),
        "baseline_weekly_avg_90d": baseline_weekly_avg_90d,
        "vs_baseline_pct": vs_baseline_pct,
        "peaceful_count": peaceful_cnt,
        "intervention_count": interv_cnt,
        "violent_count": violent_cnt,
        "peaceful_pct": peaceful_pct,
        "top_cities": top_cities,
        "top_actors": top_actors,
        "daily_series": daily_series,
        "fema_summary": fema_summary,
        "ntas_status": ntas_status,
        "cisa_ics_summary": ics_summary,
        "acled_configured": bool(acled_status == "ok"),
        "sources_status": sources_status,
        "space_weather": space_weather,
        "events": all_map_events,
        "updated_at": now.isoformat(),
    }

    any_deg = fema_deg or ntas_deg or gdelt_deg
    _save_snapshot(conn, "domestic_ground_truth_v1", result, now)
    with _DOMESTIC_LOCK:
        _GROUND_TRUTH_CACHE.update({"ts": now, "data": result, "degraded": any_deg})
    return dict(result)


def get_domestic_crosscheck_benchmarks(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Read cached domestic hard-data benchmarks without triggering external network calls."""
    gt: Optional[Dict[str, Any]] = None
    with _DOMESTIC_LOCK:
        cached = _GROUND_TRUTH_CACHE.get("data")
        if isinstance(cached, dict):
            gt = cached
    if gt is None:
        snap = _load_snapshot(conn, "domestic_ground_truth_v1")
        if snap is not None and isinstance(snap[1], dict):
            gt = snap[1]
    if gt is None:
        return []

    out: List[Dict[str, Any]] = []
    fema = gt.get("fema_summary") or {}
    cnt30 = int(fema.get("count_30d") or 0)
    fema_score = min(80, 16 + cnt30 * 4)
    out.append(
        {
            "id": "openfema",
            "name": "OpenFEMA",
            "available": True,
            "score": int(fema_score),
            "badge": f"{cnt30} in 30d",
            "summary": f"{cnt30} FEMA declarations in 30d ({fema.get('monthly_avg_90d', 0)}/mo 90d avg).",
            "url": "https://www.fema.gov/disaster/declarations",
        }
    )

    ntas = gt.get("ntas_status") or {}
    nstatus = str(ntas.get("status") or "quiet")
    ntas_score = 82 if nstatus == "imminent" else (55 if nstatus == "elevated" else 14)
    out.append(
        {
            "id": "dhs_ntas",
            "name": "DHS NTAS",
            "available": True,
            "score": int(ntas_score),
            "badge": str(ntas.get("level") or "Quiet"),
            "summary": str(ntas.get("headline") or "No active DHS NTAS alert or bulletin."),
            "url": str(ntas.get("url") or "https://www.dhs.gov/national-terrorism-advisory-system"),
        }
    )

    peaceful_pct = float(gt.get("peaceful_pct") or 100.0)
    gt_idx = int(gt.get("ground_truth_index") or 20)
    out.append(
        {
            "id": "us_unrest_gt",
            "name": "US Unrest Ground Truth",
            "available": True,
            "score": gt_idx,
            "badge": f"{peaceful_pct:.0f}% Peaceful",
            "summary": f"{gt.get('events_7d', 0)} events 7d vs {gt.get('baseline_weekly_avg_90d', 0)}/wk 90d avg ({gt.get('violent_count', 0)} violent).",
            "url": "https://acleddata.com/",
        }
    )
    return out


# ---------------------------------------------------------------------------
# Pipeline 2: Civil Preparedness & Government Directives Tracker
# ---------------------------------------------------------------------------

def classify_civil_directive(
    title: str,
    summary: str = "",
    url: str = "",
    publisher: str = "",
    published_at: Optional[str] = None,
    default_source_tier: Optional[str] = None,
) -> Dict[str, Any]:
    host = urlparse(str(url or "")).netloc.lower()
    pub_low = str(publisher or "").lower()
    is_primary_host = any(host.endswith(d) or d in host for d in _PRIMARY_DOMAINS)
    is_primary_pub = any(
        p in pub_low for p in ("fema", "ready.gov", "dhs", "cisa", "european commission", "gov.uk", "msb", "bbk", "department of homeland")
    )
    if default_source_tier in ("primary_agency", "media_echo"):
        source_tier = default_source_tier if not (default_source_tier == "media_echo" and is_primary_host) else "primary_agency"
    else:
        source_tier = "primary_agency" if (is_primary_host or is_primary_pub) else "media_echo"

    combo = f"{title} {summary}".lower()

    if any(
        k in combo
        for k in (
            "mandatory evacuation",
            "evacuation order",
            "shelter-in-place",
            "shelter in place",
            "boil water",
            "imminent threat",
            "curfew imposed",
            "emergency declaration",
            "fema em-",
            "fema dr-",
            "national guard deployed",
        )
    ):
        tier = "acute_order"
    elif any(
        k in combo
        for k in (
            "ntas",
            "terrorism advisory",
            "ics advisory",
            "grid disturbance",
            "exploited vulnerability",
            "active exploitation",
            "pipeline disruption",
            "critical infrastructure alert",
            "emergency bulletin",
        )
    ):
        tier = "elevated_advisory"
    else:
        tier = "standing_policy"

    if any(k in combo for k in ("cyber", "ics", "scada", "substation", "power grid", "ransomware", "cve-", "cisa")):
        threat_vector = "cyber_grid"
    elif any(k in combo for k in ("terrorism", "ntas", "extremis", "bomb", "shooting")):
        threat_vector = "terrorism_security"
    elif any(k in combo for k in ("war", "russia", "hybrid", "sabotage", "conflict", "nato", "defense", "crisis or war")):
        threat_vector = "hybrid_geopolitical"
    elif any(k in combo for k in ("hurricane", "flood", "wildfire", "earthquake", "storm", "tornado", "fema", "heat")):
        threat_vector = "weather_natural"
    elif any(k in combo for k in ("port strike", "shortage", "supply chain", "food", "water")):
        threat_vector = "supply_chain"
    else:
        threat_vector = "all_hazards"

    is_recycled = bool(
        source_tier == "media_echo"
        and tier == "standing_policy"
        and any(k in combo for k in ("72 hour", "72-hour", "3 day", "3-day", "stockpile", "survival kit", "war brochure", "preparedness"))
    )

    if tier == "acute_order":
        note = "Active operational declaration or immediate public-safety directive from an authority."
    elif tier == "elevated_advisory":
        note = "Official elevated security or infrastructure advisory targeting a named threat vector."
    elif is_recycled:
        note = "Media coverage summarizing standing multi-year 72-hour civil-preparedness guidance, not a new acute warning."
    elif source_tier == "primary_agency":
        note = "Standing civil-defense / all-hazards preparedness policy from a primary agency."
    else:
        note = "Secondary press commentary on preparedness topics; verify against primary agency links."

    return {
        "tier": tier,
        "source_tier": source_tier,
        "threat_vector": threat_vector,
        "is_recycled_guidance": is_recycled,
        "provenance_note": note,
        "published_at": published_at or "",
    }


def _fetch_rss_directives(url: str, default_pub: str, default_source_tier: Optional[str], limit: int = 12) -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = requests.get(url, headers=_REQUEST_HEADERS, timeout=8)
        if resp.status_code != 200 or not resp.text:
            return [], True
        parsed = parse_feed_xml(resp.text, publisher=default_pub, category="civil_directive")[:limit]
        out: List[Dict[str, Any]] = []
        for it in parsed:
            title = str(it.get("title") or "").strip()
            link = str(it.get("link") or url).strip()
            if not title:
                continue
            summary = _clean_html(it.get("summary") or "")[:320]
            pub_dt = _parse_dt(it.get("published_at"))
            pub_iso = pub_dt.isoformat() if pub_dt else ""
            meta = classify_civil_directive(
                title=title,
                summary=summary,
                url=link,
                publisher=default_pub,
                published_at=pub_iso,
                default_source_tier=default_source_tier,
            )
            out.append(
                {
                    "id": _stable_id("dir", link or title),
                    "title": title,
                    "agency_or_source": default_pub,
                    "source_tier": meta["source_tier"],
                    "tier": meta["tier"],
                    "threat_vector": meta["threat_vector"],
                    "published_at": pub_iso,
                    "url": link,
                    "summary": summary or title,
                    "is_recycled_guidance": meta["is_recycled_guidance"],
                    "provenance_note": meta["provenance_note"],
                }
            )
        return out, False
    except Exception as exc:
        logger.debug("Directive RSS fetch failed (%s): %s", url, exc)
        return [], True


def fetch_civil_directives(
    conn: sqlite3.Connection,
    ground_truth: Optional[Dict[str, Any]] = None,
    force: bool = False,
) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    if not force:
        with _DOMESTIC_LOCK:
            ts = _DIRECTIVES_CACHE.get("ts")
            cached = _DIRECTIVES_CACHE.get("data")
            ttl = DOMESTIC_DEGRADED_TTL_SECONDS if _DIRECTIVES_CACHE.get("degraded") else DOMESTIC_FRESH_TTL_SECONDS
            if cached is not None and ts is not None and (now - ts).total_seconds() < ttl:
                return [dict(d) for d in cached]

        snap = _load_snapshot(conn, "domestic_directives_v1")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, list) and (now - snap_ts).total_seconds() < DOMESTIC_FRESH_TTL_SECONDS:
                with _DOMESTIC_LOCK:
                    _DIRECTIVES_CACHE.update({"ts": snap_ts, "data": snap_data, "degraded": False})
                return [dict(d) for d in snap_data]

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_dhs = pool.submit(_fetch_rss_directives, DHS_PRESS_RSS_URL, "DHS Press", "primary_agency", 10)
        f_cisa = pool.submit(_fetch_rss_directives, CISA_ALL_XML_URL, "CISA", "primary_agency", 8)
        f_pri = pool.submit(_fetch_rss_directives, PRIMARY_DIRECTIVES_NEWS_RSS, "Primary Govt / EU Prepare", "primary_agency", 12)
        f_echo = pool.submit(_fetch_rss_directives, MEDIA_ECHO_DIRECTIVES_RSS, "News Media Echo", "media_echo", 12)

        dhs_items, deg1 = f_dhs.result()
        cisa_items, deg2 = f_cisa.result()
        pri_items, deg3 = f_pri.result()
        echo_items, deg4 = f_echo.result()

    directives: List[Dict[str, Any]] = []
    if ground_truth:
        ntas = ground_truth.get("ntas_status") or {}
        for al in ntas.get("alerts") or []:
            meta = classify_civil_directive(
                title=al.get("title") or "DHS NTAS Bulletin",
                summary=al.get("summary") or "",
                url=al.get("url") or "https://www.dhs.gov/national-terrorism-advisory-system",
                publisher="DHS NTAS",
                published_at=al.get("start") or "",
                default_source_tier="primary_agency",
            )
            directives.append(
                {
                    "id": _stable_id("dir_ntas", str(al.get("title") or "ntas")),
                    "title": str(al.get("title") or "DHS NTAS Advisory"),
                    "agency_or_source": "DHS NTAS",
                    "source_tier": "primary_agency",
                    "tier": meta["tier"],
                    "threat_vector": "terrorism_security",
                    "published_at": str(al.get("start") or ""),
                    "url": str(al.get("url") or "https://www.dhs.gov/national-terrorism-advisory-system"),
                    "summary": str(al.get("summary") or "")[:320],
                    "is_recycled_guidance": False,
                    "provenance_note": meta["provenance_note"],
                }
            )
        fema = ground_truth.get("fema_summary") or {}
        for dec in (fema.get("recent") or [])[:5]:
            title = f"FEMA {dec['declaration_type']}-{dec['disaster_number']}: {dec['title']} ({dec['state']})"
            directives.append(
                {
                    "id": _stable_id("dir_fema", f"{dec['disaster_number']}:{dec['state']}"),
                    "title": title,
                    "agency_or_source": "FEMA",
                    "source_tier": "primary_agency",
                    "tier": "acute_order" if dec.get("declaration_type") in ("EM", "DR") else "elevated_advisory",
                    "threat_vector": "weather_natural",
                    "published_at": str(dec.get("declared_at") or ""),
                    "url": str(dec.get("url") or "https://www.fema.gov/disaster/declarations"),
                    "summary": f"{dec.get('incident_type', 'Disaster')} declaration for {dec.get('designated_area') or dec['state']}.",
                    "is_recycled_guidance": False,
                    "provenance_note": "Active federal disaster or emergency declaration from OpenFEMA.",
                }
            )

    seen_keys: set[str] = {d["title"][:48].lower() for d in directives}
    try:
        from .telemetry import get_federal_register_documents

        fr_res = get_federal_register_documents(conn, force=force, http_get=requests.get)
        for doc in (fr_res.get("documents") or [])[:12]:
            dtitle = str(doc.get("title") or "").strip()
            if not dtitle or dtitle[:48].lower() in seen_keys:
                continue
            seen_keys.add(dtitle[:48].lower())
            cat = str(doc.get("category") or "executive_order")
            agency_lbl = (
                "OFAC (Treasury)"
                if cat == "ofac_sanctions"
                else ("BIS (Commerce)" if cat == "bis_export_control" else "White House (Federal Register)")
            )
            vec = "sanctions_export" if cat in ("ofac_sanctions", "bis_export_control") else "national_policy"
            is_acute = any(w in dtitle.lower() for w in ("national emergency", "immediate", "prohibition", "blocking property"))
            directives.append(
                {
                    "id": _stable_id("dir_fedreg", str(doc.get("document_number") or dtitle)),
                    "title": dtitle,
                    "agency_or_source": agency_lbl,
                    "source_tier": "primary_agency",
                    "tier": "acute_order" if is_acute else "elevated_advisory",
                    "threat_vector": vec,
                    "published_at": str(doc.get("publication_date") or ""),
                    "url": str(doc.get("url") or "https://www.federalregister.gov/"),
                    "summary": str(doc.get("abstract") or dtitle)[:320],
                    "is_recycled_guidance": False,
                    "provenance_note": f"Official Federal Register {doc.get('doc_type') or 'Notice'} ({doc.get('document_number')}).",
                }
            )
    except Exception:
        pass

    for item in dhs_items + cisa_items + pri_items + echo_items:
        tkey = item["title"][:48].lower()
        if tkey in seen_keys:
            continue
        seen_keys.add(tkey)
        directives.append(item)

    tier_rank = {"acute_order": 0, "elevated_advisory": 1, "standing_policy": 2}
    directives.sort(
        key=lambda d: (
            tier_rank.get(d["tier"], 3),
            0 if d["source_tier"] == "primary_agency" else 1,
            d.get("published_at") or "",
        )
    )
    capped = directives[:36]
    _save_snapshot(conn, "domestic_directives_v1", capped, now)
    with _DOMESTIC_LOCK:
        _DIRECTIVES_CACHE.update({"ts": now, "data": capped, "degraded": (deg1 and deg2 and deg3 and deg4)})
    return [dict(d) for d in capped]


def _deterministic_directive_dossier(
    title: str,
    summary: str,
    url: str,
    source_tier_hint: str,
    ground_truth: Dict[str, Any],
    directives: List[Dict[str, Any]],
) -> Dict[str, Any]:
    meta = classify_civil_directive(
        title=title,
        summary=summary,
        url=url,
        default_source_tier=source_tier_hint if source_tier_hint in ("primary_agency", "media_echo") else None,
    )
    combo = f"{title} {summary}".lower()
    is_3day = any(k in combo for k in ("3 day", "3-day", "72 hour", "72-hour", "stockpile", "food and water", "food/water"))
    ntas = ground_truth.get("ntas_status") or {}
    fema = ground_truth.get("fema_summary") or {}
    ics = ground_truth.get("cisa_ics_summary") or {}

    if is_3day:
        origin = (
            "72-hour (3-day) household readiness recommendations originate in standing civil-defense doctrine — notably FEMA Ready.gov in the U.S., "
            "the European Commission's Preparedness Union Strategy (COM(2025) 140), Sweden's MSB brochure, Finland's 72 Hours concept, and Germany's BBK. "
            "Viral headlines frequently surface old or multi-year resilience updates without noting they are standing policy."
        )
        why_now = (
            "Governments maintain a 72-hour standard because first responders, utility crews, and municipal logistics typically need 48–72 hours after "
            "severe storms, regional power/telecom outages, cyber incidents, or supply shocks to clear roads and restore essential services."
        )
        threat = (
            "Primary agencies classify 3-day kits as all-hazards resilience rather than response to a single imminent military attack: extreme weather "
            "(hurricanes, winter freezes, floods), electric-grid or water-system disruptions (tracked by CISA ICS / DOE OE-417), and state-backed hybrid/cyber pressure in Europe."
        )
        severity = (
            f"Routine Standing Policy vs. live baseline: DHS NTAS currently shows '{ntas.get('headline', 'No active alert')}', "
            f"OpenFEMA logs {fema.get('count_30d', 0)} federal declarations (30d), and CISA logged {ics.get('count_14d', 0)} ICS advisories (14d). "
            "A 72-hour recommendation by itself is not an acute evacuation or shortage alarm."
        )
        expect = (
            "No emergency restrictions or panic buying are warranted. Standard best practice is simply keeping ~1 gallon of water per person per day, "
            "3 days of shelf-stable food, prescription refills, a flashlight/power bank, and copies of key documents as routine household insurance."
        )
    else:
        origin = (
            f"Evaluated source classification: {meta['source_tier'].replace('_', ' ').title()}"
            + (f" ({url})" if url else " (Primary U.S. / allied civil-protection feeds checked).")
            + f" {meta['provenance_note']}"
        )
        why_now = (
            "Triggered by "
            + ("active operational emergency/disaster conditions." if meta["tier"] == "acute_order" else
               "recent infrastructure or threat-environment advisories." if meta["tier"] == "elevated_advisory" else
               "scheduled civil-preparedness communication or media re-circulation of standing guidelines.")
        )
        threat = (
            f"Primary threat vector: {meta['threat_vector'].replace('_', ' ').title()}. "
            f"Current U.S. domestic hard-data baseline sits at {ground_truth.get('ground_truth_index', 20)}/100 "
            f"({fema.get('count_30d', 0)} FEMA 30d declarations, {ics.get('count_14d', 0)} CISA ICS advisories in 14d)."
        )
        severity = (
            f"Classified as {meta['tier'].replace('_', ' ').upper()}. "
            f"DHS NTAS status: {ntas.get('headline', 'No active alert')}. "
            f"Unrest ground truth is {ground_truth.get('peaceful_pct', 100):.0f}% peaceful across {ground_truth.get('events_7d', 0)} tracked 7d events."
        )
        expect = (
            "Follow specific local emergency management orders if located inside an active FEMA/evacuation zone; otherwise verify primary .gov/.eu bulletins before acting on secondary social or news headlines."
        )

    pri_links: List[Dict[str, str]] = [
        {"title": "FEMA Ready.gov 72-Hour Basic Kit", "url": "https://www.ready.gov/kit", "agency": "FEMA Ready.gov"},
        {"title": "DHS National Terrorism Advisory System (NTAS)", "url": "https://www.dhs.gov/national-terrorism-advisory-system", "agency": "DHS NTAS"},
        {"title": "CISA ICS Infrastructure Advisories", "url": "https://www.cisa.gov/news-events/ics-advisories", "agency": "CISA"},
    ]
    for d in directives:
        if d.get("source_tier") == "primary_agency" and d.get("url") and len(pri_links) < 6:
            pri_links.append({"title": d["title"][:80], "url": d["url"], "agency": d["agency_or_source"]})

    return {
        "tier": meta["tier"],
        "source_tier": source_tier_hint or meta["source_tier"],
        "origin_and_provenance": origin,
        "why_now": why_now,
        "threat_vector_and_actors": threat,
        "severity_vs_baseline": severity,
        "what_to_expect": expect,
        "primary_links": pri_links,
        "confidence_note": "Synthesized deterministically from OpenFEMA, DHS NTAS, CISA ICS, and official civil-defense baselines (no hype weighting).",
    }


def analyze_directive_dossier(
    conn: sqlite3.Connection,
    *,
    title: str,
    directive_id: str = "",
    url: str = "",
    source_tier: str = "",
    summary: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("A directive title or preparedness question is required.")

    dkey = directive_id.strip() or _stable_id("dossier", f"{clean_title.lower()}|{url.lower()}")
    if not force:
        row = conn.execute(
            "SELECT title, payload_json, model, generated_at FROM sitroom_directive_dossiers WHERE directive_key = ?",
            (dkey,),
        ).fetchone()
        if row:
            try:
                pl = json.loads(row["payload_json"])
                pl["cached"] = True
                pl["model"] = row["model"]
                pl["generated_at"] = row["generated_at"]
                return pl
            except Exception:
                pass

    gt = fetch_us_domestic_ground_truth(conn, force=False)
    directives = fetch_civil_directives(conn, ground_truth=gt, force=False)
    det = _deterministic_directive_dossier(clean_title, summary, url, source_tier, gt, directives)

    model_used = "deterministic-rubric"
    llm_parsed: Optional[Dict[str, Any]] = None

    pri_lines = "\n".join(
        f"- [{d['tier'].upper()} | {d['agency_or_source']}] {d['title']} ({d['url']})"
        for d in directives[:8]
        if d.get("source_tier") == "primary_agency"
    )
    prompt = (
        "You are an objective civil-defense and domestic intelligence analyst (zero paranoia, strictly primary-evidence grounded).\n"
        f"Topic / Directive to evaluate: {clean_title}\n"
        f"URL: {url or 'None provided'}\n"
        f"Summary / Context: {summary or 'User inquiry'}\n\n"
        "Current Verified U.S. Baseline:\n"
        f"- DHS NTAS: {(gt.get('ntas_status') or {}).get('headline')}\n"
        f"- OpenFEMA 30d declarations: {(gt.get('fema_summary') or {}).get('count_30d', 0)}\n"
        f"- CISA ICS 14d advisories: {(gt.get('cisa_ics_summary') or {}).get('count_14d', 0)}\n"
        f"- Live Ground Truth Index: {gt.get('ground_truth_index')}/100\n\n"
        "Recent Primary Agency Directives:\n"
        + (pri_lines or "- Ready.gov 72h baseline / FEMA Open Declarations")
        + "\n\nReturn strict JSON with exact keys:\n"
        '- "tier": "standing_policy" | "elevated_advisory" | "acute_order"\n'
        '- "source_tier": "primary_agency" | "media_echo" | "user_query"\n'
        '- "origin_and_provenance": 2-3 factual sentences naming the real agency/doctrine origin and distinguishing original date vs press echo.\n'
        '- "why_now": 2 sentences explaining why civil-defense agencies publish or update this guidance.\n'
        '- "threat_vector_and_actors": 2 sentences on the actual hazards/actors (weather, grid/cyber, supply chain, hybrid pressure).\n'
        '- "severity_vs_baseline": 2 sentences comparing severity against live DHS/FEMA/CISA baselines (state clearly if routine).\n'
        '- "what_to_expect": 2 practical sentences on what a citizen should concretely expect or do.\n'
        '- "confidence_note": 1 concise sentence on evidentiary confidence.\n'
    )

    api_key = ""
    try:
        api_key = require_gemini_key(conn)
    except Exception:
        api_key = ""

    if api_key:
        tok = _LAST_LLM_MODEL_USED.set("")
        try:
            llm_parsed = call_gemini_json(api_key, prompt, temperature=0.15, timeout=35)
            model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
        except Exception as exc:
            logger.debug("Gemini dossier call failed, falling back: %s", exc)
            llm_parsed = None
        finally:
            _LAST_LLM_MODEL_USED.reset(tok)
    else:
        settings = get_core_settings(conn)
        if settings.get("local_llm_enabled"):
            try:
                llm_parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.15, timeout=45)
            except Exception as exc:
                logger.debug("Local LLM dossier failed, using deterministic rubric: %s", exc)
                llm_parsed = None

    now_iso = datetime.now(timezone.utc).isoformat()
    tier_val = str((llm_parsed or {}).get("tier") or det["tier"]).strip().lower()
    if tier_val not in ("standing_policy", "elevated_advisory", "acute_order"):
        tier_val = det["tier"]

    stier_val = str((llm_parsed or {}).get("source_tier") or det["source_tier"]).strip().lower()
    if stier_val not in ("primary_agency", "media_echo", "user_query"):
        stier_val = det["source_tier"]

    result = {
        "directive_key": dkey,
        "title": clean_title,
        "tier": tier_val,
        "source_tier": stier_val,
        "origin_and_provenance": str((llm_parsed or {}).get("origin_and_provenance") or det["origin_and_provenance"]).strip(),
        "why_now": str((llm_parsed or {}).get("why_now") or det["why_now"]).strip(),
        "threat_vector_and_actors": str((llm_parsed or {}).get("threat_vector_and_actors") or det["threat_vector_and_actors"]).strip(),
        "severity_vs_baseline": str((llm_parsed or {}).get("severity_vs_baseline") or det["severity_vs_baseline"]).strip(),
        "what_to_expect": str((llm_parsed or {}).get("what_to_expect") or det["what_to_expect"]).strip(),
        "primary_links": det["primary_links"],
        "confidence_note": str((llm_parsed or {}).get("confidence_note") or det["confidence_note"]).strip(),
        "model": model_used,
        "generated_at": now_iso,
        "cached": False,
    }

    try:
        conn.execute(
            """
            INSERT INTO sitroom_directive_dossiers (directive_key, title, payload_json, model, generated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(directive_key) DO UPDATE SET
                title = excluded.title,
                payload_json = excluded.payload_json,
                model = excluded.model,
                generated_at = excluded.generated_at
            """,
            (dkey, clean_title, json.dumps(result), model_used, now_iso),
        )
        conn.commit()
    except Exception:
        pass
    return result


# ---------------------------------------------------------------------------
# Pipeline 3: Quarantined Chatter vs. Ground Truth
# ---------------------------------------------------------------------------

def classify_chatter_reality_verdict(chatter_index: int, ground_truth_index: int) -> Tuple[str, str, str]:
    spread = chatter_index - ground_truth_index
    if chatter_index >= 55 and spread >= 22:
        return (
            "ONLINE_HYPE",
            "Online Amplification / Unconfirmed",
            f"Online chatter velocity ({chatter_index}/100) sits {spread:+d} pts above verified ground-truth data ({ground_truth_index}/100). Chatter is quarantined and does not raise the Threat Score.",
        )
    if ground_truth_index >= 50 and spread <= -20:
        return (
            "UNDER_REPORTED_LOCAL",
            "Under-Reported Local Activity",
            f"Verified ground-truth signals ({ground_truth_index}/100) exceed online board chatter ({chatter_index}/100) by {-spread} pts — check FEMA/CISA/unrest tables for concrete developments.",
        )
    if ground_truth_index >= 60 and chatter_index >= 50:
        return (
            "VERIFIED_ESCALATION",
            "Verified Escalation",
            f"Both hard datasets ({ground_truth_index}/100) and public chatter boards ({chatter_index}/100) show elevated corroborated U.S. domestic activity.",
        )
    return (
        "CALM_BASELINE",
        "Normal Baseline — Aligned",
        f"Verified ground-truth signals ({ground_truth_index}/100) and chatter velocity ({chatter_index}/100) both remain within historical baseline bounds.",
    )


def _fetch_reddit_chatter(sub: str, now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    url = (
        f"https://www.reddit.com/r/{sub}/search.json"
        "?q=(protest+OR+riot+OR+unrest+OR+curfew+OR+grid+OR+preparedness+OR+%22national+guard%22)"
        "&restrict_sr=1&sort=new&t=week&limit=12"
    )
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Credenza-Briefcase/1.0 (local-first dashboard; contact local)"},
            timeout=6,
        )
        if resp.status_code != 200:
            return [], True
        payload = resp.json() if hasattr(resp, "json") else {}
        children = ((payload.get("data") or {}).get("children")) or []
        posts: List[Dict[str, Any]] = []
        for ch in children:
            d = ch.get("data") or {}
            title = str(d.get("title") or "").strip()
            if not title:
                continue
            perma = str(d.get("permalink") or "")
            link = f"https://www.reddit.com{perma}" if perma.startswith("/") else str(d.get("url") or url)
            created_utc = d.get("created_utc")
            pub_iso = (
                datetime.fromtimestamp(float(created_utc), tz=timezone.utc).isoformat()
                if created_utc
                else now.isoformat()
            )
            engagement = int(d.get("score") or 0) + int(d.get("num_comments") or 0) * 2
            posts.append(
                {
                    "id": _stable_id("reddit", link or title),
                    "platform": "Reddit",
                    "board_or_handle": f"r/{sub}",
                    "title_or_text": title[:220],
                    "url": link,
                    "published_at": pub_iso,
                    "engagement": max(0, engagement),
                    "topic_key": "",
                }
            )
        return posts, False
    except Exception as exc:
        logger.debug("Reddit chatter fetch failed (%s): %s", sub, exc)
        return [], True


def _fetch_bluesky_chatter(now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = requests.get(BLUESKY_SEARCH_URL, headers=_REQUEST_HEADERS, timeout=6)
        if resp.status_code != 200:
            return [], True
        payload = resp.json() if hasattr(resp, "json") else {}
        raw_posts = payload.get("posts") or []
        posts: List[Dict[str, Any]] = []
        for p in raw_posts[:25]:
            if not isinstance(p, dict):
                continue
            rec = p.get("record") or {}
            text = _WS_RE.sub(" ", str(rec.get("text") or "")).strip()
            if not text:
                continue
            author = p.get("author") or {}
            handle = str(author.get("handle") or "bsky.social").strip()
            uri = str(p.get("uri") or "")
            rkey = uri.rsplit("/", 1)[-1] if "/" in uri else ""
            post_url = f"https://bsky.app/profile/{handle}/post/{rkey}" if rkey else f"https://bsky.app/profile/{handle}"
            engagement = int(p.get("likeCount") or 0) + int(p.get("repostCount") or 0) * 2 + int(p.get("replyCount") or 0) * 2
            posts.append(
                {
                    "id": _stable_id("bsky", uri or text[:60]),
                    "platform": "Bluesky",
                    "board_or_handle": f"@{handle}",
                    "title_or_text": text[:220],
                    "url": post_url,
                    "published_at": str(rec.get("createdAt") or now.isoformat()),
                    "engagement": max(0, engagement),
                    "topic_key": "",
                }
            )
        return posts, False
    except Exception as exc:
        logger.debug("Bluesky chatter fetch failed: %s", exc)
        return [], True


def _fetch_lemmy_chatter(now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    queries: List[Tuple[str, Dict[str, Any]]] = [
        (LEMMY_POST_LIST_URL, {"community_name": "news", "sort": "New", "limit": 15}),
        (LEMMY_POST_LIST_URL, {"community_name": "usa", "sort": "Hot", "limit": 12}),
        (LEMMY_SEARCH_URL, {"q": "protest", "type_": "Posts", "sort": "New", "limit": 12}),
    ]
    posts_by_id: Dict[str, Dict[str, Any]] = {}
    any_ok = False
    for url, params in queries:
        try:
            resp = requests.get(url, params=params, headers=_REQUEST_HEADERS, timeout=7)
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                continue
            payload = resp.json() if hasattr(resp, "json") else {}
            if not isinstance(payload, dict):
                continue
            raw_items = payload.get("posts")
            if isinstance(raw_items, list):
                any_ok = True
            for item in raw_items or []:
                if not isinstance(item, dict):
                    continue
                post = item.get("post") or {}
                counts = item.get("counts") or {}
                comm = item.get("community") or {}
                pid = str(post.get("id") or "").strip()
                title = _WS_RE.sub(" ", str(post.get("name") or "")).strip()
                if not pid or not title:
                    continue
                comm_name = str(comm.get("name") or "news").strip()
                link = str(post.get("ap_id") or post.get("url") or LEMMY_POST_LIST_URL).strip()
                eng = max(0, int(counts.get("score") or 0) + int(counts.get("comments") or 0) * 2)
                posts_by_id[pid] = {
                    "id": _stable_id("lemmy", pid),
                    "platform": "Lemmy",
                    "board_or_handle": f"c/{comm_name}",
                    "title_or_text": title[:220],
                    "url": link,
                    "published_at": str(post.get("published") or now.isoformat()),
                    "engagement": eng,
                    "topic_key": "",
                }
        except Exception as exc:
            logger.debug("Lemmy chatter fetch failed: %s", exc)
    return list(posts_by_id.values()), (not any_ok)


def _fetch_mastodon_chatter(now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    tags = ("uspol", "protest", "cybersecurity")
    posts_by_id: Dict[str, Dict[str, Any]] = {}
    any_ok = False
    for tag in tags:
        try:
            resp = requests.get(
                MASTODON_TAG_URL_TMPL.format(tag=tag),
                params={"limit": 12},
                headers=_REQUEST_HEADERS,
                timeout=7,
            )
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                continue
            raw_items = resp.json() if hasattr(resp, "json") else []
            if not isinstance(raw_items, list):
                continue
            any_ok = True
            for p in raw_items:
                if not isinstance(p, dict):
                    continue
                lang = str(p.get("language") or "").strip().lower()
                if lang and lang != "en":
                    continue
                pid = str(p.get("id") or "").strip()
                raw_html = str(p.get("content") or "")
                clean_text = _WS_RE.sub(" ", html.unescape(_TAG_STRIP_RE.sub(" ", raw_html))).strip()
                if not pid or len(clean_text) < 20:
                    continue
                acct = str((p.get("account") or {}).get("acct") or "mastodon.social").strip()
                eng = (
                    int(p.get("favourites_count") or 0)
                    + int(p.get("reblogs_count") or 0) * 2
                    + int(p.get("replies_count") or 0) * 2
                )
                posts_by_id[pid] = {
                    "id": _stable_id("mastodon", pid),
                    "platform": "Mastodon",
                    "board_or_handle": f"@{acct}",
                    "title_or_text": clean_text[:220],
                    "url": str(p.get("url") or "https://mastodon.social").strip(),
                    "published_at": str(p.get("created_at") or now.isoformat()),
                    "engagement": max(0, eng),
                    "topic_key": "",
                }
        except Exception as exc:
            logger.debug("Mastodon chatter fetch failed (#%s): %s", tag, exc)
    return list(posts_by_id.values()), (not any_ok)


def _fetch_hn_chatter(now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    posts_by_id: Dict[str, Dict[str, Any]] = {}
    any_ok = False
    for query in ("cyberattack", "tariff"):
        try:
            resp = requests.get(
                HN_ALGOLIA_URL,
                params={"query": query, "tags": "story", "hitsPerPage": 8},
                headers=_REQUEST_HEADERS,
                timeout=6,
            )
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                continue
            payload = resp.json() if hasattr(resp, "json") else {}
            hits = payload.get("hits") if isinstance(payload, dict) else None
            if not isinstance(hits, list):
                continue
            any_ok = True
            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                oid = str(hit.get("objectID") or "").strip()
                title = _WS_RE.sub(" ", str(hit.get("title") or "")).strip()
                if not oid or not title:
                    continue
                eng = max(0, int(hit.get("points") or 0) + int(hit.get("num_comments") or 0) * 2)
                posts_by_id[oid] = {
                    "id": _stable_id("hn", oid),
                    "platform": "Hacker News",
                    "board_or_handle": f"hn/{str(hit.get('author') or 'story').strip()}",
                    "title_or_text": title[:220],
                    "url": str(hit.get("url") or f"https://news.ycombinator.com/item?id={oid}").strip(),
                    "published_at": str(hit.get("created_at") or now.isoformat()),
                    "engagement": eng,
                    "topic_key": "",
                }
        except Exception as exc:
            logger.debug("HN Algolia chatter fetch failed (%s): %s", query, exc)
    return list(posts_by_id.values()), (not any_ok)


def fetch_us_chatter_vs_reality(
    conn: sqlite3.Connection,
    *,
    ground_truth: Optional[Dict[str, Any]] = None,
    directives: Optional[List[Dict[str, Any]]] = None,
    force: bool = False,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if ground_truth is None:
        ground_truth = fetch_us_domestic_ground_truth(conn, force=False)
    if directives is None:
        directives = fetch_civil_directives(conn, ground_truth=ground_truth, force=False)

    cached_bundle: Optional[Dict[str, Any]] = None
    if not force:
        with _DOMESTIC_LOCK:
            ts = _CHATTER_CACHE.get("ts")
            cached = _CHATTER_CACHE.get("data")
            ttl = DOMESTIC_DEGRADED_TTL_SECONDS if _CHATTER_CACHE.get("degraded") else CHATTER_FRESH_TTL_SECONDS
            if cached is not None and ts is not None and (now - ts).total_seconds() < ttl:
                cached_bundle = dict(cached)
        if cached_bundle is None:
            snap = _load_snapshot(conn, "domestic_chatter_v2")
            if snap is not None and isinstance(snap[1], dict) and (now - snap[0]).total_seconds() < CHATTER_FRESH_TTL_SECONDS:
                cached_bundle = dict(snap[1])

    if cached_bundle is not None:
        posts = cached_bundle.get("posts") or []
        pm_markets = cached_bundle.get("polymarket_markets") or []
        chatter_index = int(cached_bundle.get("chatter_index") or 18)
        verdict, v_label, v_summary = classify_chatter_reality_verdict(
            chatter_index, int(ground_truth.get("ground_truth_index") or 20)
        )
        return {
            **cached_bundle,
            "verdict": verdict,
            "verdict_label": v_label,
            "verdict_summary": v_summary,
        }

    with ThreadPoolExecutor(max_workers=7) as pool:
        f_r0 = pool.submit(_fetch_reddit_chatter, REDDIT_SEARCH_SUBS[0], now)
        f_r1 = pool.submit(_fetch_reddit_chatter, REDDIT_SEARCH_SUBS[1], now)
        f_r2 = pool.submit(_fetch_reddit_chatter, REDDIT_SEARCH_SUBS[2], now)
        f_bs = pool.submit(_fetch_bluesky_chatter, now)
        f_lem = pool.submit(_fetch_lemmy_chatter, now)
        f_masto = pool.submit(_fetch_mastodon_chatter, now)
        f_hn = pool.submit(_fetch_hn_chatter, now)

        r0, d0 = f_r0.result()
        r1, d1 = f_r1.result()
        r2, d2 = f_r2.result()
        bs_posts, d_bs = f_bs.result()
        lem_posts, d_lem = f_lem.result()
        masto_posts, d_masto = f_masto.result()
        hn_posts, d_hn = f_hn.result()

    all_posts: List[Dict[str, Any]] = []
    seen_posts: set[str] = set()
    for p in lem_posts + masto_posts + hn_posts + r0 + r1 + r2 + bs_posts:
        title_k = p["title_or_text"].strip().lower()
        if p["id"] in seen_posts or title_k in seen_posts:
            continue
        seen_posts.add(p["id"])
        seen_posts.add(title_k)
        all_posts.append(p)
    all_posts.sort(key=lambda p: (p["engagement"], p["published_at"]), reverse=True)
    all_posts = all_posts[:45]

    try:
        pm_markets = get_polymarket_payload(conn, theater="us_domestic", limit=8, force=False).get("markets") or []
    except Exception:
        pm_markets = []

    gt_events = ground_truth.get("events") or []
    gt_text_pool = " | ".join(
        f"{e.get('city', '')} {e.get('state', '')} {e.get('title', '')} {e.get('category', '')}".lower()
        for e in gt_events
    )
    dir_text_pool = " | ".join(
        f"{d.get('title', '')} {d.get('tier', '')}".lower()
        for d in directives
        if d.get("source_tier") == "primary_agency"
    )

    topic_buckets: Dict[str, Dict[str, Any]] = {}
    for post in all_posts:
        txt = post["title_or_text"].lower()
        matched_key = "general_us_chatter"
        matched_label = "General US Domestic Chatter"
        for tkey, tlabel, kws in _CHATTER_TOPICS:
            if any(kw in txt for kw in kws):
                matched_key = tkey
                matched_label = tlabel
                break
        post["topic_key"] = matched_key
        b = topic_buckets.setdefault(
            matched_key,
            {"key": matched_key, "label": matched_label, "post_count": 0, "total_engagement": 0},
        )
        b["post_count"] += 1
        b["total_engagement"] += int(post["engagement"])

    top_topics: List[Dict[str, Any]] = []
    for tkey, b in sorted(topic_buckets.items(), key=lambda kv: (kv[1]["post_count"], kv[1]["total_engagement"]), reverse=True)[:8]:
        corroborated = False
        corr_note = "No matching verified ground event or acute primary directive found."
        if tkey == "3_day_supply":
            acute_3d = any(
                d.get("tier") == "acute_order" and any(k in d.get("title", "").lower() for k in ("supply", "water", "evac"))
                for d in directives
            )
            corroborated = acute_3d
            corr_note = (
                "Corroborated by active acute primary directive."
                if acute_3d
                else "Standing 72h preparedness baseline — NOT an acute emergency order."
            )
        elif tkey == "national_guard":
            corroborated = ("national guard" in gt_text_pool) or ("protest_intervention" in gt_text_pool)
            corr_note = (
                "Corroborated by verified intervention/emergency records."
                if corroborated
                else "No matching active Guard deployment in verified FEMA/ACLED/GDELT ground feeds."
            )
        elif tkey == "power_grid":
            ics_hit = int((ground_truth.get("cisa_ics_summary") or {}).get("grid_energy_14d") or 0) > 0
            corroborated = ics_hit or ("power grid" in gt_text_pool or "blackout" in gt_text_pool)
            corr_note = (
                "Matched against CISA ICS / infrastructure advisories."
                if corroborated
                else "Unconfirmed online chatter — no recent CISA energy/ICS surge."
            )
        elif tkey == "curfew_riot":
            vc = int(ground_truth.get("violent_count") or 0) + int(ground_truth.get("intervention_count") or 0)
            corroborated = vc > 0
            corr_note = (
                f"Matched against {vc} verified violent/intervention incidents in hard datasets."
                if corroborated
                else "No verified violent/curfew incidents matched in CCC/ACLED/GDELT ground truth."
            )
        elif tkey == "protest_march":
            pc = int(ground_truth.get("peaceful_count") or 0)
            corroborated = pc > 0
            corr_note = (
                f"Corroborated by {pc} peaceful demonstration records in ground-truth datasets."
                if corroborated
                else "No recent verified demonstration surge in datasets."
            )
        elif tkey == "cyber_infra":
            ics_c = int((ground_truth.get("cisa_ics_summary") or {}).get("count_14d") or 0)
            corroborated = ics_c > 0 or ("cisa" in dir_text_pool)
            corr_note = (
                f"Corroborated by {ics_c} CISA ICS advisories (14d)."
                if corroborated
                else "No recent CISA advisory match."
            )
        else:
            corroborated = any(c["city"].lower() in gt_text_pool for c in (ground_truth.get("top_cities") or [])[:3])
            corr_note = "Cross-checked against US verified incident table."

        top_topics.append(
            {
                "topic": b["label"],
                "post_count": b["post_count"],
                "corroborated": corroborated,
                "corroboration_note": corr_note,
            }
        )

    post_cnt = len(all_posts)
    avg_eng = (sum(p["engagement"] for p in all_posts) / post_cnt) if post_cnt else 0.0
    gdelt_spike = max(0.0, float(ground_truth.get("vs_baseline_pct") or 0.0))
    chatter_raw = 12.0 + min(42.0, post_cnt * 1.15) + min(26.0, math.log1p(avg_eng) * 4.6) + min(20.0, gdelt_spike * 0.25)
    chatter_index = int(round(max(8, min(100, chatter_raw))))

    gt_idx = int(ground_truth.get("ground_truth_index") or 20)
    verdict, v_label, v_summary = classify_chatter_reality_verdict(chatter_index, gt_idx)

    result = {
        "chatter_index": chatter_index,
        "verdict": verdict,
        "verdict_label": v_label,
        "verdict_summary": v_summary,
        "quarantined": True,
        "top_chatter_topics": top_topics,
        "posts": all_posts[:30],
        "polymarket_markets": pm_markets[:6],
        "sources_status": {
            "lemmy": "degraded" if d_lem else "ok",
            "mastodon": "degraded" if d_masto else "ok",
            "hacker_news": "degraded" if d_hn else "ok",
            "reddit": "degraded" if (d0 and d1 and d2) else "ok",
            "bluesky": "degraded" if d_bs else "ok",
            "polymarket": "ok" if pm_markets else "quiet",
        },
        "updated_at": now.isoformat(),
    }

    _save_snapshot(conn, "domestic_chatter_v2", result, now)
    with _DOMESTIC_LOCK:
        _CHATTER_CACHE.update({"ts": now, "data": result, "degraded": (d_lem and d_masto and d_hn and d0 and d1 and d2 and d_bs)})
    return dict(result)


def collect_domestic_wire_alerts(
    conn: sqlite3.Connection,
    *,
    state_code: str = "",
    locations: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Collect cached US domestic wire syntheses + unsynthesized infra-emergency clusters.

    Flags any alert touching the user's Local Safety Watch state/locations (`local_state_match`).
    Strictly offline/cache-only (zero HTTP or LLM calls).
    """
    from .ai_brief import cluster_osint_articles, get_cached_wire_syntheses
    from .theaters import US_STATE_NAME_TO_CODE, extract_us_states, is_infra_emergency_text

    st_code = str(state_code or "").strip().upper()
    st_name = next((k for k, v in US_STATE_NAME_TO_CODE.items() if v == st_code), "")
    loc_terms = [str(loc or "").split(",")[0].strip().lower() for loc in (locations or []) if str(loc or "").strip()]

    def _matches_local(states: List[str], blob: str) -> bool:
        if not st_code and not loc_terms:
            return False
        if st_code and st_code in states:
            return True
        low = blob.lower()
        has_state_name = bool(st_name and re.search(rf"\b{re.escape(st_name)}\b", low))
        if has_state_name:
            return True
        has_state_postal = bool(st_code and re.search(rf",\s+{re.escape(st_code)}\b", blob))
        for lt in loc_terms:
            if len(lt) >= 4 and re.search(rf"\b{re.escape(lt)}\b", low):
                # Require state corroboration when matching a city/location token from a "City, ST" watch
                if not st_code or has_state_postal or has_state_name:
                    return True
        return False

    items: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()

    # 1. Cached synthesized briefs for us_domestic (or any brief with matching state/infra emergency)
    try:
        for ws in get_cached_wire_syntheses(conn, theater="us_domestic", max_age_hours=72, limit=16):
            ck = str(ws.get("cluster_key") or "").strip()
            if not ck or ck in seen_keys:
                continue
            seen_keys.add(ck)
            states = [str(s).upper() for s in (ws.get("affected_states") or [])]
            blob = " ".join(
                [
                    str(ws.get("headline") or ""),
                    str(ws.get("what_happened") or ""),
                    " ".join(str(p) for p in (ws.get("confirmed_points") or [])),
                ]
            )
            matched = _matches_local(states, blob)
            entry = dict(ws)
            entry["local_state_match"] = matched
            items.append(entry)
    except Exception:
        pass

    # 2. Scan cached us_domestic RSS articles so fresh corroborated infra emergencies appear immediately
    try:
        rss_snap = _load_snapshot(conn, "rss_articles")
        arts: List[Dict[str, Any]] = []
        if rss_snap is not None:
            raw = rss_snap[1]
            if isinstance(raw, dict):
                arts = list(raw.get("articles") or [])
            elif isinstance(raw, list):
                arts = list(raw)
        us_arts = [a for a in arts if isinstance(a, dict) and str(a.get("theater") or "") == "us_domestic"]
        if us_arts:
            for cl in cluster_osint_articles(us_arts):
                ck = str(cl.get("cluster_key") or "")
                if not ck or ck in seen_keys:
                    continue
                if not cl.get("is_infra_emergency") and not (
                    int(cl.get("source_count") or 1) >= 2 and int(cl.get("max_severity_score") or 0) >= 60
                ):
                    continue
                lead = cl["lead"]
                blob = " ".join(
                    f"{a.get('title') or ''} {a.get('summary') or ''}" for a in cl["articles"][:6]
                )
                states = list(cl.get("affected_states") or extract_us_states(blob))
                matched = _matches_local(states, blob)
                infra = bool(cl.get("is_infra_emergency") or is_infra_emergency_text(blob))
                pubs = list(cl.get("publishers") or [])
                sc = max(1, int(cl.get("source_count") or 1))
                seen_keys.add(ck)
                items.append(
                    {
                        "cluster_key": ck,
                        "headline": str(lead.get("title") or "").strip(),
                        "theater": "us_domestic",
                        "category": "energy_infra" if infra else str(lead.get("category") or "general"),
                        "severity": "high" if (infra and sc >= 2) else str(lead.get("severity") or "elevated"),
                        "corroboration_grade": "HIGH" if sc >= 4 else ("MODERATE" if sc >= 2 else "LOW"),
                        "source_count": sc,
                        "what_happened": f"{sc} outlet(s) reporting: {str(lead.get('title') or '').strip()}.",
                        "confirmed_points": [
                            f"{a.get('publisher') or 'Wire'}: {a.get('title') or ''}"
                            for a in cl["articles"][:3]
                        ],
                        "disputed_or_unclear": ["Pending local auto-synthesis cycle for full cross-source breakdown."],
                        "market_angle": "",
                        "affected_states": states,
                        "infra_emergency": infra,
                        "local_state_match": matched,
                        "auto_synthesized": False,
                        "lead_url": str(lead.get("link") or lead.get("url") or "").strip(),
                        "lead_published_at": str(lead.get("published_at") or "").strip(),
                        "publishers": pubs,
                        "model_used": "cluster-preview",
                        "cached": True,
                        "generated_at": str(lead.get("published_at") or datetime.now(timezone.utc).isoformat()),
                    }
                )
    except Exception:
        pass

    sev_rank = {"critical": 4, "high": 3, "elevated": 2, "moderate": 1}
    items.sort(
        key=lambda x: (
            1 if x.get("local_state_match") else 0,
            1 if x.get("infra_emergency") else 0,
            sev_rank.get(str(x.get("severity") or "moderate").lower(), 1),
            int(x.get("source_count") or 1),
            str(x.get("generated_at") or ""),
        ),
        reverse=True,
    )
    items = items[:10]
    return {
        "items": items,
        "infra_emergency_count": sum(1 for i in items if i.get("infra_emergency")),
        "local_state_match_count": sum(1 for i in items if i.get("local_state_match")),
        "state_code": st_code,
    }


def _score_to_homeland_level(score: int) -> str:
    if score >= 78:
        return "CRITICAL"
    if score >= 58:
        return "HIGH"
    if score >= 38:
        return "ELEVATED"
    return "WATCH"


def _apply_wire_alerts_to_ground_truth(
    gt_out: Dict[str, Any],
    wire_bundle: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Fold domestic wire syntheses & infra emergencies into Ground Truth Index v2 & Directives."""
    items = list(wire_bundle.get("items") or [])
    st_code = str(wire_bundle.get("state_code") or "")

    ntas = gt_out.get("ntas_status") or {}
    ntas_comp = 80 if ntas.get("status") == "imminent" else (55 if ntas.get("status") == "elevated" else 14)
    fema_cnt = int((gt_out.get("fema_summary") or {}).get("count_30d") or 0)
    fema_comp = min(78, 16 + fema_cnt * 4)
    ics_sum = gt_out.get("cisa_ics_summary") or {}
    ics_cnt = int(ics_sum.get("count_14d") or 0)
    ics_grid = int(ics_sum.get("grid_energy_14d") or 0)
    ics_comp = min(72, 18 + ics_cnt * 4 + ics_grid * 3)

    total_unrest = int(gt_out.get("peaceful_count") or 0) + int(gt_out.get("intervention_count") or 0) + int(gt_out.get("violent_count") or 0)
    violent_share = ((int(gt_out.get("violent_count") or 0) * 2 + int(gt_out.get("intervention_count") or 0)) / max(1, total_unrest)) * 100.0
    surge_bonus = max(0.0, min(28.0, float(gt_out.get("vs_baseline_pct") or 0.0) * 0.28))
    unrest_comp = min(88.0, 14.0 + violent_share * 0.65 + surge_bonus)

    # 5th pillar: Infrastructure / Domestic Wire Emergencies
    infra_wire_comp = 14.0
    has_corrob_infra = False
    has_local_infra = False
    extra_hi_cnt = 0
    for it in items:
        sc = max(1, int(it.get("source_count") or 1))
        if it.get("infra_emergency"):
            if sc >= 2:
                has_corrob_infra = True
                infra_wire_comp = max(infra_wire_comp, 40.0)
            else:
                infra_wire_comp = max(infra_wire_comp, 30.0)
            if it.get("local_state_match"):
                has_local_infra = True
                infra_wire_comp += 16.0
        elif str(it.get("severity") or "").lower() in ("high", "critical") and sc >= 2:
            extra_hi_cnt += 1
    infra_wire_comp = min(88.0, infra_wire_comp + min(20.0, extra_hi_cnt * 10.0))

    weighted = (
        ntas_comp * 0.20
        + fema_comp * 0.20
        + ics_comp * 0.15
        + unrest_comp * 0.25
        + infra_wire_comp * 0.20
    )
    max_pillar = max(ntas_comp, fema_comp, ics_comp, unrest_comp, infra_wire_comp)
    floor_val = 0.0
    floor_reason = ""
    if max_pillar >= 55:
        floor_val = max_pillar * 0.72
        floor_reason = "Single-domain high-water floor"
    if has_local_infra or has_corrob_infra:
        infra_floor = 52.0 if has_local_infra else 46.0
        if infra_floor > floor_val:
            floor_val = infra_floor
            floor_reason = (
                f"Active infrastructure emergency matching {st_code}"
                if has_local_infra and st_code
                else "Corroborated multi-state infrastructure emergency"
            )

    final_idx = int(round(max(8.0, min(100.0, max(weighted, floor_val)))))
    if not items and gt_out.get("ground_truth_index") is not None:
        final_idx = int(gt_out["ground_truth_index"])
    breakdown: List[Dict[str, Any]] = [
        {"label": "DHS NTAS (20%)", "points": round(ntas_comp * 0.20, 1), "detail": f"Status: {ntas.get('status', 'quiet')} ({ntas_comp}/100)"},
        {"label": "OpenFEMA (20%)", "points": round(fema_comp * 0.20, 1), "detail": f"{fema_cnt} declarations / 30d ({fema_comp}/100)"},
        {"label": "CISA ICS (15%)", "points": round(ics_comp * 0.15, 1), "detail": f"{ics_cnt} advisories / 14d ({ics_comp}/100)"},
        {"label": "Unrest GT (25%)", "points": round(unrest_comp * 0.25, 1), "detail": f"Index {unrest_comp:.0f}/100"},
        {"label": "Infra / Wire (20%)", "points": round(infra_wire_comp * 0.20, 1), "detail": f"{len(items)} brief(s), {int(wire_bundle.get('infra_emergency_count') or 0)} infra ({infra_wire_comp:.0f}/100)"},
    ]
    if floor_val > weighted and floor_reason:
        breakdown.append({"label": "Acute Floor", "points": round(floor_val - weighted, 1), "detail": floor_reason})

    gt_out["ground_truth_index"] = final_idx
    gt_out["alert_level"] = _score_to_homeland_level(final_idx)
    gt_out["score_breakdown"] = breakdown
    gt_out["wire_syntheses"] = items
    gt_out["infra_emergency_count"] = int(wire_bundle.get("infra_emergency_count") or 0)

    extra_directives: List[Dict[str, Any]] = []
    for it in items:
        if not it.get("infra_emergency"):
            continue
        sc = max(1, int(it.get("source_count") or 1))
        st_lbl = f" [States: {', '.join(it['affected_states'])}]" if it.get("affected_states") else ""
        extra_directives.append(
            {
                "id": f"dir_wire_{it.get('cluster_key', 'infra')}",
                "title": f"{it.get('headline', 'Infrastructure Emergency')}{st_lbl}",
                "agency_or_source": f"Wire Synthesis ({sc} src)",
                "source_tier": "wire_synthesis",
                "tier": "acute_order" if sc >= 2 else "elevated_advisory",
                "threat_vector": "grid_energy",
                "published_at": str(it.get("generated_at") or ""),
                "url": str(it.get("lead_url") or ""),
                "summary": str(it.get("what_happened") or ""),
                "is_recycled_guidance": False,
                "provenance_note": (
                    f"Corroborated across {sc} source(s)"
                    + (f" — affects your Local Watch state ({st_code})." if it.get("local_state_match") and st_code else ".")
                ),
            }
        )
    return gt_out, extra_directives


def _assemble_domestic_overview(
    gt: Dict[str, Any],
    directives: List[Dict[str, Any]],
    chatter: Dict[str, Any],
    *,
    conn: Optional[sqlite3.Connection] = None,
    window: str = "90d",
    stale_refreshing: bool = False,
) -> Dict[str, Any]:
    chatter_by_date: Dict[str, int] = {}
    for p in chatter.get("posts") or []:
        dt = _parse_dt(p.get("published_at"))
        if dt:
            dstr = dt.strftime("%Y-%m-%d")
            chatter_by_date[dstr] = chatter_by_date.get(dstr, 0) + 1

    series = []
    win_days = 7 if window == "7d" else (30 if window == "30d" else 90)
    for pt in (gt.get("daily_series") or [])[-win_days:]:
        copy_pt = dict(pt)
        copy_pt["chatter_volume"] = chatter_by_date.get(copy_pt["date"], copy_pt.get("chatter_volume", 0))
        series.append(copy_pt)
    gt_out = dict(gt)
    gt_out["daily_series"] = series

    directives_out = list(directives)
    if conn is not None:
        try:
            cfg = get_local_safety_watch_config(conn)
            wire_bundle = collect_domestic_wire_alerts(
                conn,
                state_code=str(cfg.get("state_code") or ""),
                locations=list(cfg.get("locations") or []),
            )
            gt_out, extra_dirs = _apply_wire_alerts_to_ground_truth(gt_out, wire_bundle)
            existing_ids = {str(d.get("id") or "") for d in directives_out}
            directives_out = [d for d in extra_dirs if d["id"] not in existing_ids] + directives_out
        except Exception as exc:
            logger.debug("Domestic wire alert enrichment skipped: %s", exc)
    else:
        gt_out.setdefault("alert_level", _score_to_homeland_level(int(gt_out.get("ground_truth_index") or 19)))
        gt_out.setdefault("score_breakdown", [])
        gt_out.setdefault("wire_syntheses", [])
        gt_out.setdefault("infra_emergency_count", 0)

    return {
        "ground_truth": gt_out,
        "directives": directives_out,
        "chatter": chatter,
        "updated_at": str(gt.get("updated_at") or datetime.now(timezone.utc).isoformat()),
        "stale_refreshing": bool(stale_refreshing),
    }


def _trigger_background_domestic_refresh(window: str = "90d") -> None:
    if os.environ.get("CREDENZA_TESTING") == "1":
        return
    with _DOMESTIC_LOCK:
        if _BG_REFRESH_STATE.get("domestic"):
            return
        _BG_REFRESH_STATE["domestic"] = True

    def _worker() -> None:
        bg_conn = None
        try:
            from ...core.database import get_connection

            bg_conn = get_connection()
            get_domestic_intel_overview(bg_conn, window=window, force=True)
        except Exception as exc:
            logger.debug("Background domestic refresh failed: %s", exc)
        finally:
            if bg_conn is not None:
                bg_conn.close()
            with _DOMESTIC_LOCK:
                _BG_REFRESH_STATE["domestic"] = False

    threading.Thread(target=_worker, name="sitroom-domestic-refresh", daemon=True).start()


def get_domestic_intel_overview(
    conn: sqlite3.Connection,
    window: str = "90d",
    force: bool = False,
) -> Dict[str, Any]:
    win = window if window in ("7d", "30d", "90d") else "90d"
    now = datetime.now(timezone.utc)

    if not force:
        with _DOMESTIC_LOCK:
            gt_ram = (_GROUND_TRUTH_CACHE.get("ts"), _GROUND_TRUTH_CACHE.get("data"))
            dir_ram = (_DIRECTIVES_CACHE.get("ts"), _DIRECTIVES_CACHE.get("data"))
            ch_ram = (_CHATTER_CACHE.get("ts"), _CHATTER_CACHE.get("data"))

        gt_snap = gt_ram if isinstance(gt_ram[1], dict) and gt_ram[0] is not None else _load_snapshot(conn, "domestic_ground_truth_v1")
        dir_snap = dir_ram if isinstance(dir_ram[1], list) and dir_ram[0] is not None else _load_snapshot(conn, "domestic_directives_v1")
        ch_snap = ch_ram if isinstance(ch_ram[1], dict) and ch_ram[0] is not None else _load_snapshot(conn, "domestic_chatter_v2")

        if (
            gt_snap is not None
            and dir_snap is not None
            and ch_snap is not None
            and isinstance(gt_snap[1], dict)
            and isinstance(dir_snap[1], list)
            and isinstance(ch_snap[1], dict)
        ):
            gt_age = (now - gt_snap[0]).total_seconds()
            dir_age = (now - dir_snap[0]).total_seconds()
            ch_age = (now - ch_snap[0]).total_seconds()
            is_stale = (
                gt_age >= DOMESTIC_FRESH_TTL_SECONDS
                or dir_age >= DOMESTIC_FRESH_TTL_SECONDS
                or ch_age >= CHATTER_FRESH_TTL_SECONDS
            )
            if is_stale:
                _trigger_background_domestic_refresh(win)
            return _assemble_domestic_overview(
                dict(gt_snap[1]),
                [dict(d) for d in dir_snap[1]],
                dict(ch_snap[1]),
                conn=conn,
                window=win,
                stale_refreshing=is_stale,
            )

    gt = fetch_us_domestic_ground_truth(conn, window=win, force=force)
    directives = fetch_civil_directives(conn, ground_truth=gt, force=force)
    chatter = fetch_us_chatter_vs_reality(conn, ground_truth=gt, directives=directives, force=force)
    return _assemble_domestic_overview(gt, directives, chatter, conn=conn, window=win, stale_refreshing=False)


# ---------------------------------------------------------------------------
# Pipeline 4: Local & Campus Breaking Safety Watch (NWS CAP + 24h Wire)
# ---------------------------------------------------------------------------

_LOCAL_SPORTS_FALSE_POSITIVE_RE = re.compile(
    r"\b(shooting percentage|shooting guard|field[- ]goal shooting|free[- ]throw shooting|three[- ]point shooting|3[- ]point shooting|box score|halftime|ncaa tournament|tipoff|hoosiers win|football|basketball)\b",
    re.IGNORECASE,
)
_LOCAL_CRITICAL_TERMS = (
    "active shooter",
    "shots fired",
    "gunman",
    "shelter in place",
    "shelter-in-place",
    "lockdown",
    "evacuation order",
    "mandatory evacuation",
    "campus alert",
    "iu notify",
    "civil emergency",
    "law enforcement warning",
    "mass casualty",
)
_LOCAL_HIGH_TERMS = (
    "shooting",
    "evacuation",
    "evacuate",
    "hazmat",
    "bomb threat",
    "gas leak",
    "boil water",
    "tornado warning",
    "flash flood warning",
    "police emergency",
    "power grid emergency",
    "grid emergency",
    "rolling blackout",
    "blackout warning",
    "mass power outage",
    "energy emergency",
    "doe 202",
    "miso emergency",
    "pjm emergency",
    "emergency alert",
)
_NWS_CIVIL_EMERGENCY_EVENTS = {
    "law enforcement warning",
    "shelter in place warning",
    "civil danger warning",
    "civil emergency message",
    "evacuation immediate",
    "local area emergency",
    "amber alert",
    "911 telephone outage",
    "administrative message",
}


def _safe_http_url(url: str) -> str:
    clean = str(url or "").strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return clean
    return ""


def _parse_state_from_city(home_city: str) -> str:
    m = re.search(r",\s*([A-Za-z]{2})\b", str(home_city or ""))
    if m:
        code = m.group(1).upper()
        if code in _US_STATE_CENTROIDS:
            return code
    return ""


def _nws_state_alerts_url(state_code: str) -> str:
    st = str(state_code or "").strip().upper()
    if st in _US_STATE_CENTROIDS:
        _, lat, lng = _US_STATE_CENTROIDS[st]
        return f"https://forecast.weather.gov/MapClick.php?lat={lat:.4f}&lon={lng:.4f}"
    return "https://www.weather.gov/"


def _enrich_authority_links(
    state_code: str,
    locations: List[str],
    raw_links: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen_urls: set[str] = set()

    def _add(title: str, url: str) -> None:
        safe_u = _safe_http_url(url)
        clean_t = str(title or "").strip()[:80]
        if not safe_u or not clean_t:
            return
        norm_u = safe_u.rstrip("/").lower()
        if norm_u in seen_urls:
            return
        seen_urls.add(norm_u)
        out.append({"title": clean_t, "url": safe_u})

    for item in raw_links:
        if isinstance(item, dict):
            raw_url = str(item.get("url") or "").strip()
            if raw_url.lower().startswith(("https://alerts.weather.gov", "http://alerts.weather.gov")):
                raw_url = _nws_state_alerts_url(state_code)
            _add(str(item.get("title") or ""), raw_url)

    loc_blob = " ".join(locations).lower()
    if any(k in loc_blob for k in ("indiana university", "bloomington")) or re.search(r"\biu\b", loc_blob):
        _add("Emergency IU (Official Portal)", "https://emergency.iu.edu")

    if state_code and state_code in _US_STATE_CENTROIDS:
        _add(f"NWS {state_code} Active Alerts", _nws_state_alerts_url(state_code))

    return out[:10]


def get_local_safety_watch_config(conn: sqlite3.Connection) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT config_json, updated_at FROM sitroom_provider_config WHERE provider = 'local_safety_watch'"
    ).fetchone()
    if row and row["config_json"]:
        try:
            parsed = json.loads(row["config_json"])
            if isinstance(parsed, dict):
                st = str(parsed.get("state_code") or "").strip().upper()
                if st not in _US_STATE_CENTROIDS:
                    st = ""
                locs = [str(x).strip()[:80] for x in (parsed.get("locations") or []) if str(x).strip()][:6]
                links = _enrich_authority_links(st, locs, parsed.get("authority_links") or [])
                return {
                    "state_code": st,
                    "locations": locs,
                    "authority_links": links,
                    "updated_at": str(row["updated_at"] or ""),
                }
        except Exception:
            pass

    cfg = get_core_settings(conn)
    home_city = str(cfg.get("home_city") or "").strip()
    st_default = _parse_state_from_city(home_city)
    locs_default = [home_city] if home_city else []
    return {
        "state_code": st_default,
        "locations": locs_default,
        "authority_links": _enrich_authority_links(st_default, locs_default, []),
        "updated_at": None,
    }


def save_local_safety_watch_config(
    conn: sqlite3.Connection,
    *,
    state_code: str = "",
    locations: Optional[List[str]] = None,
    authority_links: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    clean_state = str(state_code or "").strip().upper()
    if clean_state and clean_state not in _US_STATE_CENTROIDS:
        raise ValueError(f"Unsupported US state code '{state_code}'. Use a valid 2-letter abbreviation like IN or OH.")

    clean_locs: List[str] = []
    seen_locs: set[str] = set()
    for raw_loc in locations or []:
        loc = str(raw_loc or "").strip()[:80]
        if loc and loc.lower() not in seen_locs:
            seen_locs.add(loc.lower())
            clean_locs.append(loc)
        if len(clean_locs) >= 6:
            break

    raw_links = list(authority_links or [])
    enriched_links = _enrich_authority_links(clean_state, clean_locs, raw_links)
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "state_code": clean_state,
        "locations": clean_locs,
        "authority_links": enriched_links,
    }
    conn.execute(
        """
        INSERT INTO sitroom_provider_config (provider, config_json, updated_at)
        VALUES ('local_safety_watch', ?, ?)
        ON CONFLICT(provider) DO UPDATE SET
            config_json = excluded.config_json,
            updated_at = excluded.updated_at
        """,
        (json.dumps(payload), now_iso),
    )
    conn.commit()
    with _DOMESTIC_LOCK:
        _LOCAL_WATCH_CACHE.update({"ts": None, "data": None, "sig": ""})
    return {**payload, "updated_at": now_iso}


def _fetch_nws_cap_alerts(state_code: str, now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    if not state_code or state_code not in _US_STATE_CENTROIDS:
        return [], False
    try:
        resp = requests.get(
            NWS_ACTIVE_ALERTS_URL,
            params={"area": state_code},
            headers={
                "User-Agent": "Credenza-Briefcase/1.0 (local-first civil monitor)",
                "Accept": "application/geo+json",
            },
            timeout=6,
        )
        if resp.status_code != 200:
            return [], True
        gj = resp.json() if hasattr(resp, "json") else {}
        out: List[Dict[str, Any]] = []
        for feat in (gj.get("features") or [])[:40]:
            props = (feat or {}).get("properties") or {}
            event_name = str(props.get("event") or "NWS Alert").strip()
            headline = str(props.get("headline") or event_name).strip()
            area_desc = str(props.get("areaDesc") or state_code).strip()
            sev = str(props.get("severity") or "Moderate").strip()
            urg = str(props.get("urgency") or "Expected").strip()
            cat = "civil_emergency" if event_name.lower() in _NWS_CIVIL_EMERGENCY_EVENTS else "weather"
            alert_id = str(props.get("id") or feat.get("id") or _stable_id("nws", f"{event_name}:{headline[:40]}"))
            alert_url = (
                _safe_http_url(str(props.get("web") or ""))
                or _safe_http_url(str(props.get("@id") or ""))
                or _nws_state_alerts_url(state_code)
            )
            out.append(
                {
                    "id": alert_id,
                    "event": event_name,
                    "category": cat,
                    "severity": sev,
                    "urgency": urg,
                    "headline": headline[:220],
                    "area_desc": area_desc[:180],
                    "sent_at": str(props.get("sent") or props.get("effective") or now.isoformat()),
                    "expires_at": str(props.get("expires") or ""),
                    "url": alert_url,
                }
            )

        sev_rank = {"extreme": 0, "severe": 1, "moderate": 2, "minor": 3, "unknown": 4}
        out.sort(
            key=lambda a: (
                0 if a["category"] == "civil_emergency" else 1,
                sev_rank.get(a["severity"].lower(), 4),
                a["sent_at"],
            )
        )
        return out[:12], False
    except Exception as exc:
        logger.debug("NWS active alerts fetch failed (%s): %s", state_code, exc)
        return [], True


_LOCAL_NON_EMERGENCY_FALSE_POSITIVE_RE = re.compile(
    r"\b(fisherfolk|fishermen|fisheries|fishing community|fishing harbour|fishing harbor|covid-?19 lockdown|coronavirus lockdown|pandemic lockdown|sustaining livelihood)\b",
    re.IGNORECASE,
)
LOCAL_WIRE_MAX_AGE_SECONDS = 48 * 3600


def _parse_location_city_state(location_query: str, fallback_state: str = "") -> Tuple[str, str, str]:
    """Return (city_or_place, state_code, state_name) for a Local Safety Watch location."""
    from .theaters import US_STATE_NAME_TO_CODE

    code_to_name = {v: k.title() for k, v in US_STATE_NAME_TO_CODE.items()}
    clean = str(location_query or "").strip()
    if not clean:
        st_fb = str(fallback_state or "").strip().upper()
        return "", st_fb, code_to_name.get(st_fb, "")

    m = re.match(r"^([^,]+),\s*([A-Za-z]{2})$", clean)
    if m:
        city = m.group(1).strip()
        st = m.group(2).strip().upper()
        if st in code_to_name:
            return city, st, code_to_name[st]
    st_fb = str(fallback_state or "").strip().upper()
    return clean, st_fb, code_to_name.get(st_fb, "")


def _matches_local_watch_location(
    title: str,
    summary: str,
    *,
    city: str,
    state_code: str,
    state_name: str,
) -> bool:
    """Strictly verify a Local Wire item actually refers to the watched city/state."""
    combo = f"{title} {summary}"
    low = combo.lower()
    if _LOCAL_NON_EMERGENCY_FALSE_POSITIVE_RE.search(combo):
        return False
    # Guard against Google matching "IN" as "India" instead of "Indiana"
    if state_code == "IN" and re.search(r"\bindia\b", low) and not re.search(r"\bindiana\b", low):
        return False
    if city and not re.search(rf"\b{re.escape(city.lower())}\b", low):
        return False
    if state_name or state_code:
        has_state_name = bool(state_name and re.search(rf"\b{re.escape(state_name.lower())}\b", low))
        has_state_postal = bool(state_code and re.search(rf",\s+{re.escape(state_code)}\b", combo))
        if not (has_state_name or has_state_postal):
            return False
    return True


def _classify_local_breaking_item(title: str, summary: str) -> Optional[Tuple[str, str]]:
    combo = f"{title} {summary}".lower()
    if _LOCAL_NON_EMERGENCY_FALSE_POSITIVE_RE.search(combo):
        return None
    if any(k in combo for k in _LOCAL_CRITICAL_TERMS):
        return "public_safety", "critical"
    if _LOCAL_SPORTS_FALSE_POSITIVE_RE.search(combo):
        return None
    for kw in _LOCAL_HIGH_TERMS:
        if kw in combo:
            if kw in ("tornado warning", "flash flood warning"):
                return "weather", "high"
            if kw in (
                "gas leak",
                "boil water",
                "power grid emergency",
                "grid emergency",
                "rolling blackout",
                "blackout warning",
                "mass power outage",
                "energy emergency",
                "doe 202",
                "miso emergency",
                "pjm emergency",
            ):
                return "infrastructure", "high"
            return "public_safety", "high"
    return None


def _fetch_local_location_rss(
    location_query: str,
    now: datetime,
    fallback_state: str = "",
) -> Tuple[List[Dict[str, Any]], bool]:
    clean_loc = str(location_query or "").strip()
    if not clean_loc:
        return [], False
    city, st_code, st_name = _parse_location_city_state(clean_loc, fallback_state=fallback_state)
    if city and st_name and st_name.lower() not in city.lower():
        loc_clause = f'"{city}" "{st_name}"'
    elif city:
        loc_clause = f'"{city}"'
    else:
        loc_clause = f'"{clean_loc}"'
    q = (
        f'{loc_clause} ("active shooter" OR "shooting" OR "shots fired" OR "shelter in place" '
        f'OR "lockdown" OR "evacuation" OR "campus alert" OR "emergency alert" OR "hazmat" '
        f'OR "boil water" OR "power grid emergency" OR "grid emergency" OR "rolling blackout") '
        f'-fisherfolk -fisheries -"covid-19 lockdown" when:2d'
    )
    url = f"{GOOGLE_NEWS_RSS_SEARCH_URL}?q={quote_plus(q)}&hl=en-US&gl=US&ceid=US:en"
    try:
        resp = requests.get(url, headers=_REQUEST_HEADERS, timeout=6)
        if resp.status_code != 200 or not resp.text:
            return [], True
        parsed = parse_feed_xml(resp.text, publisher="Local Wire", category="local_safety")[:20]
        items: List[Dict[str, Any]] = []
        for it in parsed:
            title = str(it.get("title") or "").strip()
            link = _safe_http_url(str(it.get("link") or ""))
            summary = _clean_html(it.get("summary") or "")[:260]
            if not title or not link:
                continue
            # Hard 48h freshness guard so Google News archives (2020/2025/early-2026) never leak into live watch
            pub_dt = _parse_dt(it.get("published_at"))
            if pub_dt is None:
                continue
            age_sec = (now - pub_dt).total_seconds()
            if age_sec > LOCAL_WIRE_MAX_AGE_SECONDS or pub_dt > now + timedelta(hours=6):
                continue
            if not _matches_local_watch_location(
                title,
                summary,
                city=city,
                state_code=st_code,
                state_name=st_name,
            ):
                continue
            cls = _classify_local_breaking_item(title, summary)
            if cls is None:
                continue
            cat, sev = cls
            items.append(
                {
                    "id": _stable_id("lsw", link or title),
                    "title": title[:220],
                    "source": str(it.get("publisher") or it.get("source") or "Local News Wire").strip() or "Local News Wire",
                    "matched_location": clean_loc,
                    "category": cat,
                    "severity": sev,
                    "published_at": pub_dt.isoformat(),
                    "url": link,
                    "summary": summary or title,
                }
            )
        return items, False
    except Exception as exc:
        logger.debug("Local safety RSS fetch failed (%s): %s", clean_loc, exc)
        return [], True


def _local_watch_sig(cfg: Dict[str, Any]) -> str:
    return json.dumps(
        {
            "state_code": cfg.get("state_code") or "",
            "locations": cfg.get("locations") or [],
            "authority_links": cfg.get("authority_links") or [],
        },
        sort_keys=True,
    )


def _trigger_background_local_watch_refresh() -> None:
    if os.environ.get("CREDENZA_TESTING") == "1":
        return
    with _DOMESTIC_LOCK:
        if _BG_REFRESH_STATE.get("local_watch"):
            return
        _BG_REFRESH_STATE["local_watch"] = True

    def _worker() -> None:
        bg_conn = None
        try:
            from ...core.database import get_connection

            bg_conn = get_connection()
            fetch_local_safety_watch(bg_conn, force=True)
        except Exception as exc:
            logger.debug("Background local safety watch refresh failed: %s", exc)
        finally:
            if bg_conn is not None:
                bg_conn.close()
            with _DOMESTIC_LOCK:
                _BG_REFRESH_STATE["local_watch"] = False

    threading.Thread(target=_worker, name="sitroom-local-watch-refresh", daemon=True).start()


def _merge_wire_items_into_local_watch(
    conn: sqlite3.Connection,
    payload: Dict[str, Any],
    cfg: Dict[str, Any],
) -> Dict[str, Any]:
    """Attach state-matched domestic wire / infra emergency alerts into Local Safety Watch."""
    state_code = str(cfg.get("state_code") or "").strip().upper()
    locs = list(cfg.get("locations") or [])
    wire_items_out: List[Dict[str, Any]] = []
    try:
        wb = collect_domestic_wire_alerts(conn, state_code=state_code, locations=locs)
        for it in wb.get("items") or []:
            if not it.get("local_state_match"):
                continue
            if not it.get("infra_emergency") and str(it.get("severity") or "").lower() not in ("high", "critical"):
                continue
            wire_items_out.append(
                {
                    "id": f"lsw_wire_{it.get('cluster_key', 'alert')}",
                    "title": str(it.get("headline") or "").strip()[:220],
                    "source": f"Wire Synthesis ({int(it.get('source_count') or 1)} src)",
                    "matched_location": f"{state_code} (State Match)" if state_code else "Local Watch",
                    "category": "infrastructure" if it.get("infra_emergency") else "public_safety",
                    "severity": str(it.get("severity") or "high").lower(),
                    "published_at": str(it.get("generated_at") or datetime.now(timezone.utc).isoformat()),
                    "url": _safe_http_url(str(it.get("lead_url") or "")),
                    "summary": str(it.get("what_happened") or "")[:320],
                }
            )
    except Exception:
        wire_items_out = []

    if not wire_items_out:
        return payload

    existing = list(payload.get("breaking_items") or [])
    seen = {str(x.get("id") or "") for x in existing}
    merged = [w for w in wire_items_out if w["id"] not in seen] + existing
    sev_order = {"critical": 0, "high": 1, "elevated": 2}
    merged.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
    merged.sort(key=lambda x: sev_order.get(str(x.get("severity") or "high"), 3))
    out = dict(payload)
    out["breaking_items"] = merged[:24]
    out["active_critical_count"] = sum(
        1 for a in (out.get("nws_alerts") or []) if a.get("category") == "civil_emergency"
    ) + sum(1 for b in out["breaking_items"] if b.get("severity") == "critical")
    return out


def fetch_local_safety_watch(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    cfg = get_local_safety_watch_config(conn)
    sig = _local_watch_sig(cfg)

    if not force:
        with _DOMESTIC_LOCK:
            ts = _LOCAL_WATCH_CACHE.get("ts")
            cached = _LOCAL_WATCH_CACHE.get("data")
            cached_sig = str(_LOCAL_WATCH_CACHE.get("sig") or "")
            if (
                cached is not None
                and ts is not None
                and cached_sig == sig
                and (now - ts).total_seconds() < LOCAL_WATCH_TTL_SECONDS
            ):
                clean_cached = {k: v for k, v in cached.items() if k != "_sig"}
                return _merge_wire_items_into_local_watch(conn, {**clean_cached, "stale_refreshing": False}, cfg)

        snap = _load_snapshot(conn, "domestic_local_watch_v1")
        if snap is not None and isinstance(snap[1], dict):
            snap_ts, snap_data = snap
            if str(snap_data.get("_sig") or "") == sig:
                age = (now - snap_ts).total_seconds()
                is_stale = age >= LOCAL_WATCH_TTL_SECONDS
                if is_stale:
                    _trigger_background_local_watch_refresh()
                clean_snap = {k: v for k, v in snap_data.items() if k != "_sig"}
                return _merge_wire_items_into_local_watch(
                    conn,
                    {
                        **clean_snap,
                        "config": cfg,
                        "authority_links": cfg["authority_links"],
                        "stale_refreshing": is_stale,
                    },
                    cfg,
                )

    state_code = str(cfg.get("state_code") or "")
    locs = list(cfg.get("locations") or [])[:4]

    nws_alerts: List[Dict[str, Any]] = []
    nws_deg = False
    breaking_raw: List[Dict[str, Any]] = []
    rss_deg = False

    with ThreadPoolExecutor(max_workers=5) as pool:
        f_nws = pool.submit(_fetch_nws_cap_alerts, state_code, now) if state_code else None
        f_locs = [pool.submit(_fetch_local_location_rss, loc, now, state_code) for loc in locs]

        if f_nws is not None:
            nws_alerts, nws_deg = f_nws.result()
        for f_l in f_locs:
            loc_items, ldeg = f_l.result()
            breaking_raw.extend(loc_items)
            if ldeg:
                rss_deg = True

    seen_titles: set[str] = set()
    breaking_items: List[Dict[str, Any]] = []
    sev_order = {"critical": 0, "high": 1, "elevated": 2}
    breaking_raw.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
    breaking_raw.sort(key=lambda x: sev_order.get(x["severity"], 3))
    for item in breaking_raw:
        tkey = re.sub(r"\W+", "", item["title"].lower())[:56]
        if tkey in seen_titles:
            continue
        seen_titles.add(tkey)
        breaking_items.append(item)
        if len(breaking_items) >= 20:
            break

    active_critical = sum(1 for a in nws_alerts if a["category"] == "civil_emergency") + sum(
        1 for b in breaking_items if b["severity"] == "critical"
    )
    sources_status = {
        "nws_cap": "unconfigured" if not state_code else ("degraded" if nws_deg else "ok"),
        "local_wire": "unconfigured" if not locs else ("degraded" if (rss_deg and not breaking_items) else "ok"),
    }

    result = {
        "config": cfg,
        "nws_alerts": nws_alerts,
        "breaking_items": breaking_items,
        "authority_links": cfg["authority_links"],
        "active_critical_count": active_critical,
        "sources_status": sources_status,
        "updated_at": now.isoformat(),
        "stale_refreshing": False,
        "_sig": sig,
    }
    _save_snapshot(conn, "domestic_local_watch_v1", result, now)
    with _DOMESTIC_LOCK:
        _LOCAL_WATCH_CACHE.update({"ts": now, "data": result, "sig": sig})
    return _merge_wire_items_into_local_watch(conn, {k: v for k, v in result.items() if k != "_sig"}, cfg)
