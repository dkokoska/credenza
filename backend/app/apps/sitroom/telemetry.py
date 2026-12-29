from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from ...core.database import _get_conn_db_file, get_connection
from .intel import _load_snapshot, _save_snapshot

logger = logging.getLogger(__name__)

_HEADERS = {"User-Agent": "Credenza-Briefcase/1.0 (local-first OSINT dashboard)"}
_TELEMETRY_LOCK = threading.Lock()

ADSB_MIL_URL = "https://api.adsb.lol/v2/mil"
USGS_M45_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"
EONET_EVENTS_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"
NOAA_KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
NOAA_ALERTS_URL = "https://services.swpc.noaa.gov/products/alerts.json"
IODA_ALERTS_URL = "https://api.ioda.inetintel.cc.gatech.edu/v2/outages/alerts"
FEDERAL_REGISTER_URL = "https://www.federalregister.gov/api/v1/documents.json"

MIL_AIR_TTL_SECONDS = 900
HAZARDS_TTL_SECONDS = 900
EONET_TTL_SECONDS = 1800
SPACE_WEATHER_TTL_SECONDS = 900
IODA_TTL_SECONDS = 1800
FEDREG_TTL_SECONDS = 3600
DEGRADED_TTL_SECONDS = 180

from ...core.cache_utils import BoundedTTLCache

_MEM_CACHE: BoundedTTLCache[str, Tuple[datetime, Any, bool]] = BoundedTTLCache(maxsize=256)

_ISO2_TO_THEATER: Dict[str, str] = {
    # iran_me
    "IR": "iran_me",
    "IL": "iran_me",
    "LB": "iran_me",
    "SY": "iran_me",
    "IQ": "iran_me",
    "YE": "iran_me",
    "JO": "iran_me",
    "OM": "iran_me",
    "SA": "iran_me",
    "PS": "iran_me",
    "AE": "iran_me",
    "BH": "iran_me",
    "QA": "iran_me",
    "KW": "iran_me",
    # ukraine
    "UA": "ukraine",
    "RU": "ukraine",
    "BY": "ukraine",
    "MD": "ukraine",
    "GE": "ukraine",
    "RO": "ukraine",
    "PL": "ukraine",
    # korea
    "KP": "korea",
    "KR": "korea",
    # indo_pacific
    "TW": "indo_pacific",
    "CN": "indo_pacific",
    "PH": "indo_pacific",
    "JP": "indo_pacific",
    "VN": "indo_pacific",
    "MM": "indo_pacific",
    # africa_other
    "SD": "africa_other",
    "SS": "africa_other",
    "SO": "africa_other",
    "ET": "africa_other",
    "ER": "africa_other",
    "DJ": "africa_other",
    "ML": "africa_other",
    "NE": "africa_other",
    "BF": "africa_other",
    "CD": "africa_other",
    "TD": "africa_other",
    # americas_latam
    "VE": "americas_latam",
    "GY": "americas_latam",
    "CO": "americas_latam",
    "EC": "americas_latam",
    "HT": "americas_latam",
    "MX": "americas_latam",
    "PE": "americas_latam",
    "BO": "americas_latam",
    "PA": "americas_latam",
    "BR": "americas_latam",
    "CU": "americas_latam",
    # us_domestic
    "US": "us_domestic",
}

# Approximate bounding boxes for semi/fab supply-chain earthquake alerts
_FAB_ZONE_BOXES: List[Tuple[str, float, float, float, float]] = [
    ("Taiwan Fab Corridor", 21.5, 25.5, 119.5, 122.5),
    ("Japan Semiconductor Belt", 30.0, 42.0, 129.0, 145.0),
    ("Korea Chip Corridor", 34.5, 38.0, 126.0, 129.5),
    ("Arizona Phoenix Corridor", 32.5, 34.2, -113.0, -111.0),
]


def invalidate_telemetry_caches() -> None:
    with _TELEMETRY_LOCK:
        _MEM_CACHE.clear()


def _run_with_worker_conn(
    db_file: Optional[Path],
    fallback_conn: Optional[sqlite3.Connection],
    fn: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> Any:
    if db_file is not None:
        wconn = get_connection(db_file)
        try:
            return fn(wconn, *args, **kwargs)
        finally:
            wconn.close()
    return fn(fallback_conn, *args, **kwargs)


def _safe_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any) -> Optional[int]:
    if val is None or val == "" or val == "ground":
        return 0 if val == "ground" else None
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return None


def classify_coords_theater(lat: Optional[float], lon: Optional[float]) -> str:
    """Assign a geographic coordinate pair to the closest Briefcase operational theater."""
    if lat is None or lon is None:
        return "global"
    if 12.0 <= lat <= 42.0 and 32.0 <= lon <= 64.0:
        if lat < 21.0 and lon < 45.0:
            return "africa_other"
        return "iran_me"
    if 43.0 <= lat <= 60.0 and 20.0 <= lon <= 50.0:
        return "ukraine"
    if 33.0 <= lat <= 43.5 and 123.5 <= lon <= 132.0:
        return "korea"
    if 5.0 <= lat <= 46.0 and 100.0 <= lon <= 148.0:
        return "indo_pacific"
    if -35.0 <= lat <= 35.0 and -18.0 <= lon <= 52.0:
        return "africa_other"
    if 24.0 <= lat <= 72.0 and -170.0 <= lon <= -65.0:
        return "us_domestic"
    if -56.0 <= lat <= 24.0 and -120.0 <= lon <= -34.0:
        return "americas_latam"
    return "global"


def _fab_zone_name(lat: float, lon: float, magnitude: Optional[float]) -> Optional[str]:
    if magnitude is None or magnitude < 5.0:
        return None
    for label, lat_min, lat_max, lon_min, lon_max in _FAB_ZONE_BOXES:
        if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
            return label
    return None


def _get_cooldown_until(conn: Optional[sqlite3.Connection], provider: str) -> Optional[datetime]:
    snap = _load_snapshot(conn, f"ratelimit:{provider}")
    if not snap:
        return None
    _, payload = snap
    if isinstance(payload, dict) and payload.get("until"):
        try:
            dt = datetime.fromisoformat(str(payload["until"]).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            return None
    return None


def _set_cooldown_until(conn: Optional[sqlite3.Connection], provider: str, seconds: float) -> None:
    if conn is None or seconds <= 0:
        return
    now = datetime.now(timezone.utc)
    until = now + timedelta(seconds=min(86400.0, max(30.0, float(seconds))))
    _save_snapshot(
        conn,
        f"ratelimit:{provider}",
        {"until": until.isoformat(), "provider": provider},
        now,
    )


def _apply_ratelimit_headers(
    conn: Optional[sqlite3.Connection],
    provider: str,
    headers: Dict[str, Any],
    status_code: int,
    *,
    min_remaining: int = 8,
) -> bool:
    """Persist cooldown when provider rate limit is nearly exhausted or 429 returned."""
    if status_code == 429:
        ra = _safe_float(headers.get("Retry-After") or headers.get("retry-after")) or 300.0
        _set_cooldown_until(conn, provider, ra)
        return True
    rem = _safe_float(
        headers.get("X-RateLimit-Remaining")
        or headers.get("x-ratelimit-remaining")
    )
    if rem is not None and rem < min_remaining:
        reset_s = (
            _safe_float(headers.get("X-RateLimit-Reset") or headers.get("x-ratelimit-reset"))
            or 300.0
        )
        # If reset looks like an epoch timestamp rather than relative seconds, convert to delta
        if reset_s > 1_000_000_000:
            reset_s = max(60.0, reset_s - time.time())
        _set_cooldown_until(conn, provider, max(60.0, reset_s))
        return True
    return False


def _mem_get(key: str, ttl_fresh: int) -> Optional[Tuple[datetime, Any, bool]]:
    now = datetime.now(timezone.utc)
    with _TELEMETRY_LOCK:
        entry = _MEM_CACHE.get(key)
        if not entry:
            return None
        ts, data, degraded = entry
        ttl = DEGRADED_TTL_SECONDS if degraded else ttl_fresh
        if (now - ts).total_seconds() < ttl:
            return ts, data, degraded
    return None


def _mem_set(key: str, data: Any, ts: datetime, degraded: bool) -> None:
    with _TELEMETRY_LOCK:
        _MEM_CACHE[key] = (ts, data, degraded)


# ---------------------------------------------------------------------------
# 1. Live Military Aviation (ADSB.lol /v2/mil)
# ---------------------------------------------------------------------------


def _classify_mil_role(aircraft_type: str, callsign: str) -> str:
    t = aircraft_type.upper()
    cs = callsign.upper()
    if any(k in t for k in ("K35", "KC", "A330", "MRTT", "K46")) or any(
        cs.startswith(p) for p in ("LAGR", "NCHO", "PEARL", "TEAL", "HOBO", "GOLD")
    ):
        return "tanker"
    if any(k in t for k in ("E3", "E8", "RC135", "R135", "U2", "P8", "P3", "RQ4", "MQ9", "EP3", "C30", "GLEX")):
        return "recon"
    if any(k in t for k in ("C17", "C5", "C130", "C30J", "A400", "IL76", "AN12", "C40", "C32")) or cs.startswith("RCH"):
        return "airlift"
    if any(k in t for k in ("F16", "F15", "F18", "F22", "F35", "EUFI", "RAFA", "T38", "HAWK", "L159")):
        return "fighter"
    if any(k in t for k in ("H60", "UH60", "CH47", "H47", "V22", "EC35", "EC45", "AS32", "S70", "NH90")):
        return "heli"
    if any(k in t for k in ("B737", "P8", "C295", "CN35", "ATR", "DASH")):
        return "patrol"
    return "other"


def _parse_mil_air_payload(raw_list: List[Dict[str, Any]], now_iso: str) -> Dict[str, Any]:
    aircraft: List[Dict[str, Any]] = []
    by_theater: Dict[str, int] = {}
    by_role: Dict[str, int] = {}
    role_priority = {"recon": 0, "tanker": 1, "patrol": 2, "airlift": 3, "fighter": 4, "heli": 5, "other": 6}
    non_adsb_types = {"mlat", "tisb_icao", "tisb_other", "mode_s", "adsr_icao"}
    jam_cells: Dict[Tuple[float, float], Dict[str, Any]] = {}
    gps_degraded_count = 0

    for ac in raw_list:
        if not isinstance(ac, dict):
            continue
        lat = _safe_float(ac.get("lat"))
        lon = _safe_float(ac.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        cs = str(ac.get("flight") or "").strip()
        reg = str(ac.get("r") or "").strip()
        ac_type = str(ac.get("t") or "").strip()
        hex_id = str(ac.get("hex") or "").strip().lower()
        if not hex_id:
            continue
        raw_alt = ac.get("alt_baro")
        on_ground = raw_alt == "ground"
        alt_ft = _safe_int(raw_alt)
        speed_kt = _safe_float(ac.get("gs"))
        heading = _safe_float(ac.get("true_heading") if ac.get("true_heading") is not None else ac.get("track"))
        nac_p = _safe_int(ac.get("nac_p"))
        nic = _safe_int(ac.get("nic"))
        sil = _safe_int(ac.get("sil"))
        adsb_type = str(ac.get("type") or "").strip().lower()
        role = _classify_mil_role(ac_type, cs)
        th = classify_coords_theater(lat, lon)
        by_theater[th] = by_theater.get(th, 0) + 1
        by_role[role] = by_role.get(role, 0) + 1

        eligible_ew = (
            not on_ground
            and ac_type.upper() not in ("TWR", "GND")
            and adsb_type not in non_adsb_types
            and nac_p is not None
        )
        gps_degraded = False
        if eligible_ew and nac_p is not None:
            if nac_p <= 4 or (nac_p <= 6 and nic is not None and nic <= 4):
                gps_degraded = True
                gps_degraded_count += 1
            cell_key = (round(lat / 2.0) * 2.0, round(lon / 2.0) * 2.0)
            cell = jam_cells.get(cell_key)
            if cell is None:
                cell = {
                    "lat_sum": 0.0,
                    "lon_sum": 0.0,
                    "total": 0,
                    "degraded": 0,
                    "severe_zero": 0,
                    "callsigns": [],
                    "theaters": {},
                }
                jam_cells[cell_key] = cell
            cell["lat_sum"] += lat
            cell["lon_sum"] += lon
            cell["total"] += 1
            cell["theaters"][th] = cell["theaters"].get(th, 0) + 1
            if gps_degraded:
                cell["degraded"] += 1
                if nac_p == 0 and sil == 0:
                    cell["severe_zero"] += 1
                label = cs or reg or hex_id.upper()
                if label and label not in cell["callsigns"] and len(cell["callsigns"]) < 5:
                    cell["callsigns"].append(label)

        aircraft.append(
            {
                "hex": hex_id,
                "callsign": cs or reg or hex_id.upper(),
                "reg": reg,
                "aircraft_type": ac_type,
                "role": role,
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "alt_ft": alt_ft,
                "speed_kt": round(speed_kt, 1) if speed_kt is not None else None,
                "heading": round(heading, 1) if heading is not None else None,
                "squawk": str(ac.get("squawk") or "").strip(),
                "on_ground": bool(on_ground),
                "theater": th,
                "nac_p": nac_p,
                "nic": nic,
                "sil": sil,
                "adsb_type": adsb_type,
                "gps_degraded": gps_degraded,
            }
        )

    gps_jamming_zones: List[Dict[str, Any]] = []
    for (clat, clon), cell in jam_cells.items():
        deg = int(cell["degraded"])
        tot = int(cell["total"])
        if deg >= 2 or (deg >= 1 and int(cell["severe_zero"]) >= 1):
            pct = round((deg / max(1, tot)) * 100.0, 1)
            sev = "high" if (deg >= 3 or (deg >= 2 and pct >= 50.0)) else "elevated"
            z_theater = max(cell["theaters"].items(), key=lambda kv: kv[1])[0]
            gps_jamming_zones.append(
                {
                    "zone_id": f"gpsjam_{clat:.1f}_{clon:.1f}",
                    "lat": round(cell["lat_sum"] / max(1, tot), 3),
                    "lon": round(cell["lon_sum"] / max(1, tot), 3),
                    "radius_km": min(260, 95 + deg * 25),
                    "degraded_count": deg,
                    "total_count": tot,
                    "degraded_pct": pct,
                    "severity": sev,
                    "theater": z_theater,
                    "sample_callsigns": list(cell["callsigns"]),
                }
            )
    gps_jamming_zones.sort(key=lambda z: (0 if z["severity"] == "high" else 1, -z["degraded_count"], -z["degraded_pct"]))

    aircraft.sort(key=lambda a: (1 if a["on_ground"] else 0, 0 if a["gps_degraded"] else 1, role_priority.get(a["role"], 9), -(a["alt_ft"] or 0)))
    return {
        "aircraft": aircraft[:250],
        "total": len(aircraft),
        "by_theater": by_theater,
        "by_role": by_role,
        "gps_jamming_zones": gps_jamming_zones,
        "gps_degraded_count": gps_degraded_count,
        "updated_at": now_iso,
    }


def _filter_mil_air_response(base: Dict[str, Any], theater: str, *, degraded: bool, rate_limited: bool) -> Dict[str, Any]:
    ac_list = list(base.get("aircraft") or [])
    jam_zones = list(base.get("gps_jamming_zones") or [])
    if theater and theater not in ("global", "all"):
        ac_list = [a for a in ac_list if a.get("theater") == theater]
        jam_zones = [z for z in jam_zones if z.get("theater") == theater]
        gps_deg_cnt = sum(1 for a in ac_list if a.get("gps_degraded"))
    else:
        gps_deg_cnt = int(base.get("gps_degraded_count") or sum(1 for a in ac_list if a.get("gps_degraded")))
    return {
        "aircraft": ac_list,
        "total": len(ac_list) if theater not in ("global", "all") else int(base.get("total") or len(ac_list)),
        "by_theater": dict(base.get("by_theater") or {}),
        "by_role": dict(base.get("by_role") or {}),
        "gps_jamming_zones": jam_zones,
        "gps_degraded_count": gps_deg_cnt,
        "degraded": degraded,
        "rate_limited": rate_limited,
        "updated_at": str(base.get("updated_at") or datetime.now(timezone.utc).isoformat()),
    }


def get_cached_mil_air(conn: Optional[sqlite3.Connection], theater: str = "global") -> Optional[Dict[str, Any]]:
    cached = _mem_get("mil_air", MIL_AIR_TTL_SECONDS)
    if cached is not None:
        _, payload, degraded = cached
        return _filter_mil_air_response(payload, theater, degraded=degraded, rate_limited=False)
    snap = _load_snapshot(conn, "telemetry:mil_air")
    if snap is not None:
        _, payload = snap
        if isinstance(payload, dict):
            return _filter_mil_air_response(payload, theater, degraded=False, rate_limited=False)
    return None


def get_mil_air(
    conn: Optional[sqlite3.Connection],
    theater: str = "global",
    force: bool = False,
    *,
    http_get: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if not force:
        mem = _mem_get("mil_air", MIL_AIR_TTL_SECONDS)
        if mem is not None:
            _, payload, degraded = mem
            return _filter_mil_air_response(payload, theater, degraded=degraded, rate_limited=False)
        snap = _load_snapshot(conn, "telemetry:mil_air")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, dict) and (now - snap_ts).total_seconds() < MIL_AIR_TTL_SECONDS:
                _mem_set("mil_air", snap_data, snap_ts, False)
                return _filter_mil_air_response(snap_data, theater, degraded=False, rate_limited=False)

    cooldown_until = _get_cooldown_until(conn, "adsb_lol")
    if cooldown_until is not None and cooldown_until > now:
        snap = _load_snapshot(conn, "telemetry:mil_air")
        if snap and isinstance(snap[1], dict):
            return _filter_mil_air_response(snap[1], theater, degraded=True, rate_limited=True)
        return _filter_mil_air_response({"updated_at": now.isoformat()}, theater, degraded=True, rate_limited=True)

    getter = http_get or requests.get
    rate_limited = False
    try:
        resp = getter(ADSB_MIL_URL, headers=_HEADERS, timeout=10)
        rate_limited = _apply_ratelimit_headers(conn, "adsb_lol", getattr(resp, "headers", {}) or {}, resp.status_code)
        if resp.status_code == 200:
            raw = resp.json()
            if isinstance(raw, dict) and isinstance(raw.get("ac"), list):
                parsed = _parse_mil_air_payload(raw["ac"], now.isoformat())
                _save_snapshot(conn, "telemetry:mil_air", parsed, now)
                _mem_set("mil_air", parsed, now, False)
                return _filter_mil_air_response(parsed, theater, degraded=False, rate_limited=rate_limited)
    except Exception as exc:
        logger.debug("ADSB.lol fetch failed: %s", exc)

    snap = _load_snapshot(conn, "telemetry:mil_air")
    if snap and isinstance(snap[1], dict):
        _mem_set("mil_air", snap[1], now, True)
        return _filter_mil_air_response(snap[1], theater, degraded=True, rate_limited=rate_limited)
    return _filter_mil_air_response({"updated_at": now.isoformat()}, theater, degraded=True, rate_limited=rate_limited)


# ---------------------------------------------------------------------------
# 2. Physical Hazards & Space Weather (USGS M4.5+ / NASA EONET / NOAA SWPC)
# ---------------------------------------------------------------------------


def _fetch_usgs_quakes(getter: Callable[..., Any], now: datetime) -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = getter(USGS_M45_URL, headers=_HEADERS, timeout=9)
        if resp.status_code != 200:
            return [], True
        raw = resp.json()
        features = raw.get("features") if isinstance(raw, dict) else None
        if not isinstance(features, list):
            return [], True
        items: List[Dict[str, Any]] = []
        for feat in features[:60]:
            if not isinstance(feat, dict):
                continue
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates") or []
            if not isinstance(coords, list) or len(coords) < 2:
                continue
            lon = _safe_float(coords[0])
            lat = _safe_float(coords[1])
            mag = _safe_float(props.get("mag"))
            if lat is None or lon is None or mag is None:
                continue
            depth = _safe_float(coords[2]) if len(coords) > 2 else None
            place = str(props.get("place") or "Unknown location").strip()
            tsunami = bool(props.get("tsunami"))
            fab_zone = _fab_zone_name(lat, lon, mag)
            sev = "critical" if (mag >= 6.5 or tsunami or fab_zone) else ("high" if mag >= 5.5 else "elevated")
            t_ms = _safe_float(props.get("time"))
            occ_iso = (
                datetime.fromtimestamp(t_ms / 1000.0, tz=timezone.utc).isoformat()
                if t_ms
                else now.isoformat()
            )
            items.append(
                {
                    "id": str(feat.get("id") or f"usgs_{lat}_{lon}_{mag}"),
                    "kind": "earthquake",
                    "title": f"M{mag:.1f} — {place}",
                    "category": "Earthquake",
                    "severity": sev,
                    "magnitude": round(mag, 1),
                    "depth_km": round(depth, 1) if depth is not None else None,
                    "lat": round(lat, 4),
                    "lon": round(lon, 4),
                    "tsunami": tsunami,
                    "fab_zone_risk": bool(fab_zone),
                    "fab_zone_name": fab_zone,
                    "theater": classify_coords_theater(lat, lon),
                    "occurred_at": occ_iso,
                    "url": str(props.get("url") or "https://earthquake.usgs.gov/").strip(),
                }
            )
        return items, False
    except Exception as exc:
        logger.debug("USGS fetch failed: %s", exc)
        return [], True


def _extract_eonet_coords(geom_list: List[Dict[str, Any]]) -> Tuple[Optional[float], Optional[float], str]:
    if not geom_list:
        return None, None, ""
    g = geom_list[-1] if isinstance(geom_list[-1], dict) else {}
    gtype = str(g.get("type") or "")
    coords = g.get("coordinates")
    date_str = str(g.get("date") or "")
    if gtype == "Point" and isinstance(coords, list) and len(coords) >= 2:
        return _safe_float(coords[1]), _safe_float(coords[0]), date_str
    if gtype == "Polygon" and isinstance(coords, list) and coords and isinstance(coords[0], list) and coords[0]:
        pt = coords[0][0]
        if isinstance(pt, list) and len(pt) >= 2:
            return _safe_float(pt[1]), _safe_float(pt[0]), date_str
    return None, None, date_str


def _fetch_eonet_events(
    conn: Optional[sqlite3.Connection],
    getter: Callable[..., Any],
    now: datetime,
) -> Tuple[List[Dict[str, Any]], bool]:
    cd = _get_cooldown_until(conn, "eonet")
    if cd is not None and cd > now:
        return [], True
    try:
        resp = getter(
            EONET_EVENTS_URL,
            params={"status": "open", "limit": 35},
            headers=_HEADERS,
            timeout=10,
        )
        _apply_ratelimit_headers(conn, "eonet", getattr(resp, "headers", {}) or {}, resp.status_code, min_remaining=5)
        if resp.status_code != 200:
            return [], True
        raw = resp.json()
        events = raw.get("events") if isinstance(raw, dict) else None
        if not isinstance(events, list):
            return [], True
        items: List[Dict[str, Any]] = []
        for ev in events:
            if not isinstance(ev, dict):
                continue
            lat, lon, occ = _extract_eonet_coords(ev.get("geometry") or [])
            if lat is None or lon is None:
                continue
            cats = ev.get("categories") or []
            cat_id = str(cats[0].get("id") or "") if cats and isinstance(cats[0], dict) else ""
            cat_title = str(cats[0].get("title") or "Natural Hazard") if cats and isinstance(cats[0], dict) else "Natural Hazard"
            kind = (
                "wildfire"
                if cat_id == "wildfires"
                else ("volcano" if cat_id == "volcanoes" else ("storm" if cat_id == "severeStorms" else "hazard"))
            )
            sev = "high" if kind in ("volcano", "storm") else "elevated"
            sources = ev.get("sources") or []
            src_url = str(sources[0].get("url") or ev.get("link") or "https://eonet.gsfc.nasa.gov/") if sources and isinstance(sources[0], dict) else str(ev.get("link") or "https://eonet.gsfc.nasa.gov/")
            items.append(
                {
                    "id": str(ev.get("id") or f"eonet_{lat}_{lon}"),
                    "kind": kind,
                    "title": str(ev.get("title") or "NASA EONET Hazard").strip(),
                    "category": cat_title,
                    "severity": sev,
                    "magnitude": None,
                    "depth_km": None,
                    "lat": round(lat, 4),
                    "lon": round(lon, 4),
                    "tsunami": False,
                    "fab_zone_risk": False,
                    "fab_zone_name": None,
                    "theater": classify_coords_theater(lat, lon),
                    "occurred_at": occ or now.isoformat(),
                    "url": src_url,
                }
            )
        return items, False
    except Exception as exc:
        logger.debug("EONET fetch failed: %s", exc)
        return [], True


def _kp_storm_scale(kp: Optional[float]) -> Tuple[str, str]:
    if kp is None:
        return "G0", "Unavailable"
    if kp >= 9.0:
        return "G5", "G5 Extreme"
    if kp >= 8.0:
        return "G4", "G4 Severe"
    if kp >= 7.0:
        return "G3", "G3 Strong"
    if kp >= 6.0:
        return "G2", "G2 Moderate"
    if kp >= 5.0:
        return "G1", "G1 Minor"
    if kp >= 4.0:
        return "G0", "Active"
    return "G0", "Quiet"


def _fetch_noaa_space_weather(getter: Callable[..., Any], now: datetime) -> Tuple[Dict[str, Any], bool]:
    kp_val: Optional[float] = None
    kp_max_24h: Optional[float] = None
    kp_time: Optional[str] = None
    alerts_out: List[Dict[str, str]] = []
    degraded = False

    try:
        r_kp = getter(NOAA_KP_URL, headers=_HEADERS, timeout=8)
        if r_kp.status_code == 200:
            raw_kp = r_kp.json()
            if isinstance(raw_kp, list) and raw_kp:
                vals: List[Tuple[str, float]] = []
                for row in raw_kp:
                    if isinstance(row, dict):
                        v = _safe_float(row.get("Kp") if row.get("Kp") is not None else row.get("kp_index"))
                        t = str(row.get("time_tag") or "")
                        if v is not None:
                            vals.append((t, v))
                    elif isinstance(row, list) and len(row) >= 2:
                        v = _safe_float(row[1])
                        if v is not None:
                            vals.append((str(row[0]), v))
                if vals:
                    kp_time, kp_val = vals[-1]
                    kp_max_24h = round(max(v for _, v in vals[-8:]), 2)
        else:
            degraded = True
    except Exception as exc:
        logger.debug("NOAA Kp fetch failed: %s", exc)
        degraded = True

    try:
        r_al = getter(NOAA_ALERTS_URL, headers=_HEADERS, timeout=8)
        if r_al.status_code == 200:
            raw_al = r_al.json()
            if isinstance(raw_al, list):
                for item in raw_al[:25]:
                    if not isinstance(item, dict):
                        continue
                    pid = str(item.get("product_id") or "").strip().upper()
                    msg = str(item.get("message") or "").strip()
                    if not msg:
                        continue
                    lines = [ln.strip() for ln in msg.splitlines() if ln.strip()]
                    headline = next(
                        (ln for ln in lines if ln.startswith(("ALERT:", "WARNING:", "WATCH:", "SUMMARY:"))),
                        lines[0] if lines else pid,
                    )
                    alerts_out.append(
                        {
                            "product_id": pid,
                            "issued_at": str(item.get("issue_datetime") or "").strip(),
                            "headline": headline[:140],
                            "summary": " ".join(lines[:4])[:260],
                        }
                    )
                    if len(alerts_out) >= 5:
                        break
        else:
            degraded = True
    except Exception as exc:
        logger.debug("NOAA alerts fetch failed: %s", exc)
        degraded = True

    scale, label = _kp_storm_scale(kp_max_24h if kp_max_24h is not None else kp_val)
    return (
        {
            "kp_index": round(kp_val, 2) if kp_val is not None else None,
            "kp_max_24h": kp_max_24h,
            "kp_time": kp_time,
            "storm_scale": scale,
            "storm_label": label,
            "alerts": alerts_out,
            "updated_at": now.isoformat(),
        },
        degraded,
    )


def _filter_hazards_response(base: Dict[str, Any], theater: str, *, degraded: bool) -> Dict[str, Any]:
    all_h = list(base.get("hazards") or [])
    filtered = (
        [h for h in all_h if h.get("theater") == theater]
        if theater and theater not in ("global", "all")
        else all_h
    )
    eq_cnt = sum(1 for h in filtered if h.get("kind") == "earthquake")
    eo_cnt = sum(1 for h in filtered if h.get("kind") != "earthquake")
    fab_alerts = [h for h in all_h if h.get("fab_zone_risk")]
    return {
        "hazards": filtered,
        "total": len(filtered),
        "earthquake_count": eq_cnt,
        "eonet_count": eo_cnt,
        "fab_zone_alerts": fab_alerts,
        "space_weather": base.get("space_weather"),
        "degraded": degraded,
        "updated_at": str(base.get("updated_at") or datetime.now(timezone.utc).isoformat()),
    }


def get_physical_hazards(
    conn: Optional[sqlite3.Connection],
    theater: str = "global",
    force: bool = False,
    *,
    http_get: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if not force:
        mem = _mem_get("hazards", HAZARDS_TTL_SECONDS)
        if mem is not None:
            _, payload, degraded = mem
            return _filter_hazards_response(payload, theater, degraded=degraded)
        snap = _load_snapshot(conn, "telemetry:hazards")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, dict) and (now - snap_ts).total_seconds() < HAZARDS_TTL_SECONDS:
                _mem_set("hazards", snap_data, snap_ts, False)
                return _filter_hazards_response(snap_data, theater, degraded=False)

    getter = http_get or requests.get
    db_file = _get_conn_db_file(conn) if conn is not None else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_eq = pool.submit(_fetch_usgs_quakes, getter, now)
        f_eo = pool.submit(_run_with_worker_conn, db_file, conn, _fetch_eonet_events, getter, now)
        f_sw = pool.submit(_fetch_noaa_space_weather, getter, now)
        quakes, deg_eq = f_eq.result()
        eonet, deg_eo = f_eo.result()
        sw, deg_sw = f_sw.result()

    # Preserve previous earthquakes / EONET / space weather pieces on partial upstream failure
    prev_snap = _load_snapshot(conn, "telemetry:hazards")
    prev_data = prev_snap[1] if prev_snap and isinstance(prev_snap[1], dict) else {}
    if deg_eq and prev_data:
        quakes = [h for h in (prev_data.get("hazards") or []) if h.get("kind") == "earthquake"]
    if deg_eo and prev_data:
        eonet = [h for h in (prev_data.get("hazards") or []) if h.get("kind") != "earthquake"]
    if deg_sw and prev_data.get("space_weather"):
        sw = prev_data["space_weather"]

    sev_rank = {"critical": 0, "high": 1, "elevated": 2, "low": 3}
    combined = quakes + eonet
    combined.sort(key=lambda h: (0 if h.get("fab_zone_risk") else 1, sev_rank.get(h.get("severity", "elevated"), 3), -(h.get("magnitude") or 0)))

    payload = {
        "hazards": combined[:100],
        "space_weather": sw,
        "updated_at": now.isoformat(),
    }
    degraded = deg_eq or deg_eo or deg_sw
    if combined or not prev_data:
        _save_snapshot(conn, "telemetry:hazards", payload, now)
        _mem_set("hazards", payload, now, degraded)
        return _filter_hazards_response(payload, theater, degraded=degraded)
    return _filter_hazards_response(prev_data, theater, degraded=True)


# ---------------------------------------------------------------------------
# 3. Global Internet Blackouts — Georgia Tech IODA
# ---------------------------------------------------------------------------


def _filter_outages_response(base: Dict[str, Any], theater: str, *, degraded: bool) -> Dict[str, Any]:
    all_alerts = list(base.get("alerts") or [])
    filtered = (
        [a for a in all_alerts if a.get("theater") == theater]
        if theater and theater not in ("global", "all")
        else all_alerts
    )
    by_theater: Dict[str, int] = {}
    for a in all_alerts:
        th = str(a.get("theater") or "global")
        by_theater[th] = by_theater.get(th, 0) + 1
    return {
        "alerts": filtered,
        "total_active": len(filtered),
        "by_theater": by_theater,
        "degraded": degraded,
        "updated_at": str(base.get("updated_at") or datetime.now(timezone.utc).isoformat()),
    }


def get_internet_outages(
    conn: Optional[sqlite3.Connection],
    theater: str = "global",
    force: bool = False,
    *,
    http_get: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if not force:
        mem = _mem_get("ioda_outages", IODA_TTL_SECONDS)
        if mem is not None:
            _, payload, degraded = mem
            return _filter_outages_response(payload, theater, degraded=degraded)
        snap = _load_snapshot(conn, "telemetry:ioda_outages")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, dict) and (now - snap_ts).total_seconds() < IODA_TTL_SECONDS:
                _mem_set("ioda_outages", snap_data, snap_ts, False)
                return _filter_outages_response(snap_data, theater, degraded=False)

    getter = http_get or requests.get
    now_ts = int(now.timestamp())
    try:
        resp = getter(
            IODA_ALERTS_URL,
            params={"from": now_ts - 86400 * 2, "until": now_ts, "entityType": "country", "limit": 80},
            headers=_HEADERS,
            timeout=14,
        )
        if resp.status_code == 200:
            raw = resp.json()
            rows = raw.get("data") if isinstance(raw, dict) else None
            if isinstance(rows, list):
                best_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    level = str(row.get("level") or "").strip().lower()
                    if level not in ("critical", "warning"):
                        continue
                    ent = row.get("entity") or {}
                    code = str(ent.get("code") or "").strip().upper()
                    name = str(ent.get("name") or code).strip()
                    ds = str(row.get("datasource") or "ioda").strip()
                    if not code:
                        continue
                    ts_epoch = _safe_int(row.get("time")) or now_ts
                    item = {
                        "id": f"ioda_{code}_{ds}",
                        "country_code": code,
                        "country_name": name,
                        "theater": _ISO2_TO_THEATER.get(code, "global"),
                        "datasource": ds,
                        "level": level,
                        "condition": str(row.get("condition") or "").strip(),
                        "value": _safe_float(row.get("value")),
                        "history_value": _safe_float(row.get("historyValue")),
                        "detected_at": datetime.fromtimestamp(ts_epoch, tz=timezone.utc).isoformat(),
                        "url": f"https://ioda.inetintel.cc.gatech.edu/country/{code}",
                    }
                    k = (code, ds)
                    prev = best_by_key.get(k)
                    if prev is None or (level == "critical" and prev["level"] != "critical") or item["detected_at"] > prev["detected_at"]:
                        best_by_key[k] = item
                alerts = list(best_by_key.values())
                alerts.sort(key=lambda a: (0 if a["level"] == "critical" else 1, a["detected_at"]), reverse=False)
                # Newest critical first
                alerts.sort(key=lambda a: (0 if a["level"] == "critical" else 1, -datetime.fromisoformat(a["detected_at"].replace("Z", "+00:00")).timestamp()))
                payload = {"alerts": alerts[:40], "updated_at": now.isoformat()}
                _save_snapshot(conn, "telemetry:ioda_outages", payload, now)
                _mem_set("ioda_outages", payload, now, False)
                return _filter_outages_response(payload, theater, degraded=False)
    except Exception as exc:
        logger.debug("IODA fetch failed: %s", exc)

    snap = _load_snapshot(conn, "telemetry:ioda_outages")
    if snap and isinstance(snap[1], dict):
        _mem_set("ioda_outages", snap[1], now, True)
        return _filter_outages_response(snap[1], theater, degraded=True)
    return _filter_outages_response({"alerts": [], "updated_at": now.isoformat()}, theater, degraded=True)


# ---------------------------------------------------------------------------
# 4. US Federal Register Official Directives (EOs / OFAC Sanctions / BIS Controls)
# ---------------------------------------------------------------------------


def get_federal_register_documents(
    conn: Optional[sqlite3.Connection],
    force: bool = False,
    *,
    http_get: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if not force:
        mem = _mem_get("federal_register", FEDREG_TTL_SECONDS)
        if mem is not None:
            _, payload, degraded = mem
            return {**payload, "degraded": degraded}
        snap = _load_snapshot(conn, "telemetry:federal_register")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, dict) and (now - snap_ts).total_seconds() < FEDREG_TTL_SECONDS:
                _mem_set("federal_register", snap_data, snap_ts, False)
                return {**snap_data, "degraded": False}

    getter = http_get or requests.get
    docs_by_num: Dict[str, Dict[str, Any]] = {}
    degraded = False

    def _fetch_query(params: Dict[str, Any], default_cat: str) -> List[Dict[str, Any]]:
        nonlocal degraded
        try:
            resp = getter(FEDERAL_REGISTER_URL, params=params, headers=_HEADERS, timeout=10)
            if resp.status_code != 200:
                degraded = True
                return []
            raw = resp.json()
            if isinstance(raw, dict) and isinstance(raw.get("results"), list):
                out: List[Dict[str, Any]] = []
                for r in raw["results"]:
                    if not isinstance(r, dict):
                        continue
                    doc_num = str(r.get("document_number") or "").strip()
                    title = str(r.get("title") or "").strip()
                    if not doc_num or not title:
                        continue
                    agencies = [str(a.get("name") or "") for a in (r.get("agencies") or []) if isinstance(a, dict)]
                    agencies_l = " ".join(agencies).lower()
                    cat = default_cat
                    if "foreign assets control" in agencies_l:
                        cat = "ofac_sanctions"
                    elif "industry and security" in agencies_l:
                        cat = "bis_export_control"
                    out.append(
                        {
                            "document_number": doc_num,
                            "title": title,
                            "doc_type": str(r.get("type") or "Notice").strip(),
                            "category": cat,
                            "agencies": [a for a in agencies if a][:4],
                            "abstract": str(r.get("abstract") or "").strip()[:360],
                            "publication_date": str(r.get("publication_date") or "").strip(),
                            "url": str(r.get("html_url") or f"https://www.federalregister.gov/d/{doc_num}").strip(),
                        }
                    )
                return out
        except Exception as exc:
            logger.debug("Federal Register fetch failed: %s", exc)
            degraded = True
        return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_eo = pool.submit(
            _fetch_query,
            {"per_page": 8, "conditions[presidential_document_type][]": "executive_order"},
            "executive_order",
        )
        f_reg = pool.submit(
            _fetch_query,
            {"per_page": 12, "conditions[agencies][]": ["foreign-assets-control-office", "industry-and-security-bureau"]},
            "ofac_sanctions",
        )
        for doc in f_eo.result() + f_reg.result():
            docs_by_num[doc["document_number"]] = doc

    docs = list(docs_by_num.values())
    docs.sort(key=lambda d: (d.get("publication_date") or "", d["document_number"]), reverse=True)
    docs = docs[:20]

    if docs or not _load_snapshot(conn, "telemetry:federal_register"):
        payload = {"documents": docs, "total": len(docs), "updated_at": now.isoformat()}
        _save_snapshot(conn, "telemetry:federal_register", payload, now)
        _mem_set("federal_register", payload, now, degraded)
        return {**payload, "degraded": degraded}

    prev = _load_snapshot(conn, "telemetry:federal_register")
    assert prev is not None
    _mem_set("federal_register", prev[1], now, True)
    return {**prev[1], "degraded": True}


# ---------------------------------------------------------------------------
# 5. Unified Situation Desk Pulse (Cache-only for Mil Air)
# ---------------------------------------------------------------------------


def get_telemetry_pulse(
    conn: Optional[sqlite3.Connection],
    theater: str = "global",
    force: bool = False,
) -> Dict[str, Any]:
    """Return physical hazards, IODA blackouts, Federal Register filings, and cached Mil Air summary."""
    db_file = _get_conn_db_file(conn) if conn is not None else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_haz = pool.submit(_run_with_worker_conn, db_file, conn, get_physical_hazards, theater, force)
        f_out = pool.submit(_run_with_worker_conn, db_file, conn, get_internet_outages, theater, force)
        f_fed = pool.submit(_run_with_worker_conn, db_file, conn, get_federal_register_documents, force)
        hazards = f_haz.result()
        outages = f_out.result()
        fedreg = f_fed.result()

    mil_cached = get_cached_mil_air(conn, theater)
    return {
        "hazards": hazards.get("hazards") or [],
        "fab_zone_alerts": hazards.get("fab_zone_alerts") or [],
        "space_weather": hazards.get("space_weather"),
        "outages": outages.get("alerts") or [],
        "federal_register": fedreg.get("documents") or [],
        "mil_air_total": int(mil_cached["total"]) if mil_cached else None,
        "mil_air_by_theater": mil_cached.get("by_theater") or {} if mil_cached else {},
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
