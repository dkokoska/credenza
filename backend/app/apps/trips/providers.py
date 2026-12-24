from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import math
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter

from ...core.database import get_connection, get_core_settings
from ...core.llm import call_gemini_grounded_json
from .catalog import US_CITIES, build_place_review_links, build_ticket_links, get_team_city_meta, lookup_us_city
from .db import load_cache, save_cache

_HEADERS = {"User-Agent": "TripDesk/1.0 (Credenza Suite)"}
_HTTP_TIMEOUT = 10
_ORIG_REQUESTS_GET = requests.get
_HTTP_SESSION_LOCAL = threading.local()


def _get_http_session() -> requests.Session:
    sess = getattr(_HTTP_SESSION_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.mount("https://", HTTPAdapter(pool_connections=8, pool_maxsize=8))
        sess.mount("http://", HTTPAdapter(pool_connections=8, pool_maxsize=8))
        _HTTP_SESSION_LOCAL.session = sess
    return sess


def _pooled_get(url: str, **kwargs: Any):
    if requests.get is not _ORIG_REQUESTS_GET:
        return requests.get(url, **kwargs)
    return _get_http_session().get(url, **kwargs)


def _trip_months(start_date: str, end_date: str) -> set[int]:
    try:
        sd = date.fromisoformat(start_date[:10])
        ed = date.fromisoformat(end_date[:10])
    except ValueError:
        return set(range(1, 13))
    if ed < sd:
        ed = sd
    span = min(60, (ed - sd).days + 1)
    return {(sd + timedelta(days=i)).month for i in range(max(1, span))}

_WMO_CODES: Dict[int, str] = {
    0: "Clear Sky",
    1: "Mainly Clear",
    2: "Partly Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime Fog",
    51: "Light Drizzle",
    53: "Drizzle",
    55: "Dense Drizzle",
    61: "Light Rain",
    63: "Moderate Rain",
    65: "Heavy Rain",
    71: "Light Snow",
    73: "Snow",
    75: "Heavy Snow",
    80: "Rain Showers",
    81: "Moderate Showers",
    82: "Violent Showers",
    95: "Thunderstorm",
    96: "Thunderstorm / Hail",
}


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_mi = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r_mi * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def _get_trip_api_keys() -> Tuple[str, str]:
    conn = get_connection()
    try:
        cfg = get_core_settings(conn)
        gplaces = str(cfg.get("google_places_api_key") or os.environ.get("GOOGLE_PLACES_API_KEY") or "").strip()
        tm = str(cfg.get("ticketmaster_api_key") or os.environ.get("TICKETMASTER_API_KEY") or "").strip()
        return gplaces, tm
    finally:
        conn.close()


def _get_nps_api_key() -> str:
    conn = get_connection()
    try:
        cfg = get_core_settings(conn)
        return str(cfg.get("nps_api_key") or os.environ.get("NPS_API_KEY") or "").strip()
    finally:
        conn.close()


def _get_gemini_api_key() -> str:
    conn = get_connection()
    try:
        cfg = get_core_settings(conn)
        key = str(cfg.get("gemini_api_key") or "").strip()
        if key:
            return key
    except Exception:
        pass
    finally:
        conn.close()
    return os.environ.get("GEMINI_API_KEY", "").strip()


def geocode_place(conn: sqlite3.Connection, query: str) -> Dict[str, Any]:
    clean = (query or "").strip()
    if not clean:
        raise ValueError("Location query cannot be empty.")

    city_hit = lookup_us_city(clean)
    if city_hit:
        return {
            "name": f"{city_hit['city']}, {city_hit['state']}",
            "city": city_hit["city"],
            "state": city_hit["state"],
            "lat": float(city_hit["lat"]),
            "lon": float(city_hit["lon"]),
            "airport": city_hit["airport"],
            "source": "US City Catalog",
        }

    cache_key = f"geo:v1:{clean.lower()}"
    cached = load_cache(conn, cache_key, ttl_seconds=86400 * 30)
    if isinstance(cached, dict) and cached.get("lat") is not None:
        return cached

    # Photon (OSM-backed, fast & permissive across U.S. & Canada)
    _ca_provinces = {"ON", "QC", "BC", "AB", "MB", "SK", "NS", "NB", "NL", "PE"}
    photon_q = clean if ("," in clean or any(f" {p}" in f" {clean.upper()} " for p in _ca_provinces)) else f"{clean}, USA"
    try:
        r = requests.get(
            "https://photon.komoot.io/api/",
            params={"q": photon_q, "limit": 3},
            headers=_HEADERS,
            timeout=8,
        )
        if r.status_code == 200:
            feats = (r.json() or {}).get("features") or []
            for ft in feats:
                coords = (ft.get("geometry") or {}).get("coordinates") or []
                props = ft.get("properties") or {}
                if len(coords) >= 2:
                    out = {
                        "name": str(props.get("name") or clean),
                        "city": str(props.get("city") or props.get("name") or clean),
                        "state": str(props.get("state") or ""),
                        "lat": round(float(coords[1]), 5),
                        "lon": round(float(coords[0]), 5),
                        "airport": "",
                        "source": "Photon (OSM)",
                    }
                    save_cache(conn, cache_key, out)
                    return out
    except requests.RequestException:
        pass

    # Fallback: Nominatim (U.S. + Canada)
    try:
        r2 = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": clean, "countrycodes": "us,ca", "format": "json", "limit": 1},
            headers=_HEADERS,
            timeout=8,
        )
        if r2.status_code == 200:
            arr = r2.json() or []
            if arr:
                rec = arr[0]
                out = {
                    "name": str(rec.get("display_name") or clean).split(",")[0].strip(),
                    "city": clean.split(",")[0].strip(),
                    "state": "",
                    "lat": round(float(rec["lat"]), 5),
                    "lon": round(float(rec["lon"]), 5),
                    "airport": "",
                    "source": "Nominatim (OSM)",
                }
                save_cache(conn, cache_key, out)
                return out
    except requests.RequestException:
        pass

    raise ValueError(f"Could not geocode U.S./Canada location '{clean}'. Try 'City, State/Province' (e.g. 'Asheville, NC' or 'Montreal, QC').")


def compute_route(
    conn: sqlite3.Connection,
    coords: List[Tuple[float, float]],
    profile: str = "driving",
) -> Dict[str, Any]:
    if len(coords) < 2:
        return {"distance_miles": 0.0, "duration_min": 0.0, "legs": [], "geometry": list(coords), "source": "None"}

    clean_prof = "foot" if profile in ("walking", "foot") else "driving"
    coord_sig = ";".join(f"{round(lon, 4)},{round(lat, 4)}" for lat, lon in coords)
    cache_key = f"route:v1:{clean_prof}:{coord_sig}"
    cached = load_cache(conn, cache_key, ttl_seconds=86400 * 7)
    if isinstance(cached, dict) and cached.get("geometry"):
        return cached

    try:
        r = requests.get(
            f"https://router.project-osrm.org/route/v1/{clean_prof}/{coord_sig}",
            params={"overview": "full", "geometries": "geojson"},
            headers=_HEADERS,
            timeout=8,
        )
        if r.status_code == 200:
            body = r.json() or {}
            routes = body.get("routes") or []
            if routes:
                rt = routes[0]
                geom = [[float(pt[1]), float(pt[0])] for pt in ((rt.get("geometry") or {}).get("coordinates") or [])]
                legs_out = []
                for idx, lg in enumerate(rt.get("legs") or []):
                    legs_out.append(
                        {
                            "leg_index": idx,
                            "distance_miles": round(float(lg.get("distance") or 0.0) / 1609.34, 2),
                            "duration_min": round(float(lg.get("duration") or 0.0) / 60.0, 1),
                        }
                    )
                res = {
                    "distance_miles": round(float(rt.get("distance") or 0.0) / 1609.34, 2),
                    "duration_min": round(float(rt.get("duration") or 0.0) / 60.0, 1),
                    "legs": legs_out,
                    "geometry": geom or [[lat, lon] for lat, lon in coords],
                    "source": "OSRM",
                }
                save_cache(conn, cache_key, res)
                return res
    except requests.RequestException:
        pass

    # Deterministic Haversine fallback (circuity x1.28; 28 mph urban / 55 mph highway)
    total_mi = 0.0
    total_min = 0.0
    legs_fb = []
    speed = 3.0 if clean_prof == "foot" else 35.0
    for i in range(len(coords) - 1):
        d = haversine_miles(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1]) * 1.25
        dur = (d / speed) * 60.0
        total_mi += d
        total_min += dur
        legs_fb.append({"leg_index": i, "distance_miles": round(d, 2), "duration_min": round(dur, 1)})
    return {
        "distance_miles": round(total_mi, 2),
        "duration_min": round(total_min, 1),
        "legs": legs_fb,
        "geometry": [[float(lat), float(lon)] for lat, lon in coords],
        "source": "Haversine Estimate",
    }


def optimize_stop_sequence(stops: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Nearest-neighbor + 2-opt TSP ordering over geo-tagged stops in one day."""
    geo_stops = [s for s in stops if s.get("lat") is not None and s.get("lon") is not None]
    non_geo = [s for s in stops if s.get("lat") is None or s.get("lon") is None]
    if len(geo_stops) < 3:
        return {
            "ordered_ids": [int(s["id"]) for s in stops],
            "original_miles": 0.0,
            "optimized_miles": 0.0,
            "miles_saved": 0.0,
        }

    def _path_len(seq: List[Dict[str, Any]]) -> float:
        return sum(
            haversine_miles(seq[i]["lat"], seq[i]["lon"], seq[i + 1]["lat"], seq[i + 1]["lon"])
            for i in range(len(seq) - 1)
        )

    orig_mi = _path_len(geo_stops)

    # Keep first stop fixed (usually hotel or morning anchor), optimize remainder
    ordered = [geo_stops[0]]
    remaining = list(geo_stops[1:])
    while remaining:
        last = ordered[-1]
        best_idx = min(
            range(len(remaining)),
            key=lambda i: haversine_miles(last["lat"], last["lon"], remaining[i]["lat"], remaining[i]["lon"]),
        )
        ordered.append(remaining.pop(best_idx))

    # 2-opt polish keeping index 0 anchored
    improved = True
    while improved:
        improved = False
        for i in range(1, len(ordered) - 1):
            for j in range(i + 1, len(ordered)):
                cand = ordered[:i] + ordered[i : j + 1][::-1] + ordered[j + 1 :]
                if _path_len(cand) + 1e-4 < _path_len(ordered):
                    ordered = cand
                    improved = True

    opt_mi = _path_len(ordered)
    combined = ordered + non_geo
    return {
        "ordered_ids": [int(s["id"]) for s in combined],
        "original_miles": round(orig_mi, 2),
        "optimized_miles": round(opt_mi, 2),
        "miles_saved": round(max(0.0, orig_mi - opt_mi), 2),
    }


def fetch_trip_weather(
    conn: sqlite3.Connection,
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
) -> Dict[str, Any]:
    cache_key = f"wx:v1:{round(lat, 2)}:{round(lon, 2)}:{start_date}:{end_date}"
    cached = load_cache(conn, cache_key, ttl_seconds=3600 * 6)
    if isinstance(cached, dict) and cached.get("days"):
        return cached

    try:
        sd = date.fromisoformat(start_date)
        ed = date.fromisoformat(end_date)
    except ValueError:
        return {"is_historical_estimate": False, "source": "Unavailable", "days": [], "packing_hints": []}

    if ed < sd:
        ed = sd
    today = datetime.now().date()
    days_ahead = (ed - today).days
    is_hist = days_ahead > 15 or sd < today

    req_sd = sd
    req_ed = ed
    if is_hist:
        # Use same calendar dates from last year as realistic historical seasonal climate benchmark
        try:
            req_sd = sd.replace(year=today.year - 1)
            req_ed = ed.replace(year=today.year - 1)
        except ValueError:
            req_sd = today.replace(month=sd.month, day=min(28, sd.day), year=today.year - 1)
            req_ed = today.replace(month=ed.month, day=min(28, ed.day), year=today.year - 1)
        url = "https://archive-api.open-meteo.com/v1/archive"
        params = {
            "latitude": lat,
            "longitude": lon,
            "start_date": req_sd.isoformat(),
            "end_date": req_ed.isoformat(),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
            "temperature_unit": "fahrenheit",
            "timezone": "auto",
        }
    else:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "start_date": sd.isoformat(),
            "end_date": ed.isoformat(),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "temperature_unit": "fahrenheit",
            "timezone": "auto",
        }

    days_out: List[Dict[str, Any]] = []
    try:
        r = requests.get(url, params=params, headers=_HEADERS, timeout=8)
        if r.status_code == 200:
            daily = (r.json() or {}).get("daily") or {}
            dates = daily.get("time") or []
            tmaxs = daily.get("temperature_2m_max") or []
            tmins = daily.get("temperature_2m_min") or []
            codes = daily.get("weather_code") or []
            probs = daily.get("precipitation_probability_max") or []
            psums = daily.get("precipitation_sum") or []
            for i, d_str in enumerate(dates[:14]):
                code = int(codes[i]) if i < len(codes) and codes[i] is not None else 2
                prob = (
                    int(probs[i])
                    if (not is_hist and i < len(probs) and probs[i] is not None)
                    else (65 if (i < len(psums) and (psums[i] or 0) > 2.0) else 20)
                )
                days_out.append(
                    {
                        "date": str((sd + (date.fromisoformat(d_str) - req_sd)).isoformat()) if is_hist else d_str,
                        "temp_max_f": round(float(tmaxs[i]), 1) if i < len(tmaxs) and tmaxs[i] is not None else None,
                        "temp_min_f": round(float(tmins[i]), 1) if i < len(tmins) and tmins[i] is not None else None,
                        "precip_prob_pct": prob,
                        "weather_code": code,
                        "condition": _WMO_CODES.get(code, "Mixed Conditions"),
                    }
                )
    except requests.RequestException:
        pass

    hints: List[str] = []
    highs = [d["temp_max_f"] for d in days_out if d.get("temp_max_f") is not None]
    lows = [d["temp_min_f"] for d in days_out if d.get("temp_min_f") is not None]
    rain_days = sum(1 for d in days_out if (d.get("precip_prob_pct") or 0) >= 45)
    if lows and min(lows) < 52:
        hints.append("Pack a jacket or fleece for cool mornings/night games.")
    if highs and max(highs) >= 82:
        hints.append("High heat expected — pack breathable fabrics, sunscreen & hat for day games.")
    if rain_days > 0:
        hints.append(f"{rain_days} day(s) show rain risk — pack a compact umbrella/poncho and keep an indoor museum option ready.")

    res = {
        "is_historical_estimate": is_hist,
        "source": "Open-Meteo Historical Climate" if is_hist else "Open-Meteo 16-Day Forecast",
        "days": days_out,
        "packing_hints": hints,
    }
    if days_out:
        save_cache(conn, cache_key, res)
    return res


def _fetch_mlb_events(
    city: str,
    start_date: str,
    end_date: str,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    clean_city = (city or "").strip()
    city_meta = None if clean_city.upper() == "ALL" else lookup_us_city(clean_city)
    target_team_ids = {int(t["team_id"]) for t in (city_meta["mlb_teams"] if city_meta else [])}

    if clean_city.upper() != "ALL" and city_meta and not target_team_ids:
        return [], None

    try:
        r = _pooled_get(
            "https://statsapi.mlb.com/api/v1/schedule",
            params={
                "sportId": 1,
                "startDate": start_date,
                "endDate": end_date,
                "hydrate": "team,venue",
            },
            headers=_HEADERS,
            timeout=_HTTP_TIMEOUT,
        )
        if r.status_code != 200:
            return [], f"MLB schedule returned HTTP {r.status_code}"
        data = r.json() or {}
    except requests.RequestException as exc:
        return [], f"MLB schedule lookup failed: {exc}"

    events: List[Dict[str, Any]] = []
    for day_blk in data.get("dates") or []:
        d_str = str(day_blk.get("date") or "")
        for g in day_blk.get("games") or []:
            teams = g.get("teams") or {}
            home = (teams.get("home") or {}).get("team") or {}
            away = (teams.get("away") or {}).get("team") or {}
            hid = int(home.get("id") or 0)
            if target_team_ids and hid not in target_team_ids:
                continue
            venue = g.get("venue") or {}
            team_city = get_team_city_meta(hid)
            v_lat = team_city["lat"] if team_city else (city_meta["lat"] if city_meta else None)
            v_lon = team_city["lon"] if team_city else (city_meta["lon"] if city_meta else None)
            ev_city = team_city["city"] if team_city else (city_meta["city"] if city_meta else clean_city)
            ev_state = team_city["state"] if team_city else (city_meta["state"] if city_meta else "")
            if clean_city.upper() != "ALL" and not target_team_ids:
                if clean_city.lower() not in ev_city.lower() and clean_city.lower() not in str(venue.get("name") or "").lower():
                    continue
            home_name = str(home.get("name") or "Home")
            away_name = str(away.get("name") or "Away")
            events.append(
                {
                    "event_id": f"mlb-{g.get('gamePk')}",
                    "source": "MLB",
                    "category": "Sports · MLB",
                    "league": "MLB",
                    "title": f"{away_name} at {home_name}",
                    "venue": str(venue.get("name") or (team_city["stadium"] if team_city else "Ballpark")),
                    "city": ev_city,
                    "state": ev_state,
                    "lat": v_lat,
                    "lon": v_lon,
                    "date": d_str,
                    "start_time": str(g.get("gameDate") or ""),
                    "price_min": None,
                    "price_max": None,
                    "url": f"https://www.mlb.com/gameday/{g.get('gamePk')}" if g.get("gamePk") else "",
                    "image_url": None,
                    "ticket_links": build_ticket_links(f"{home_name} {ev_city}".strip()),
                }
            )
    return events, None


_MILB_LEVELS: Dict[int, str] = {
    11: "Triple-A",
    12: "Double-A",
    13: "High-A",
    14: "Single-A",
}


def _fetch_milb_events(
    city: str,
    state: str,
    start_date: str,
    end_date: str,
    exclude_game_pks: Optional[set] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    clean_city = (city or "").strip()
    if not clean_city or clean_city.upper() == "ALL":
        return [], None
    low_city = clean_city.split(",")[0].strip().lower()
    clean_state = (state or "").strip().upper()[:2]

    try:
        r = _pooled_get(
            "https://statsapi.mlb.com/api/v1/schedule",
            params={
                "sportId": "11,12,13,14",
                "startDate": start_date,
                "endDate": end_date,
                "hydrate": "team,venue(location)",
            },
            headers=_HEADERS,
            timeout=_HTTP_TIMEOUT,
        )
        if r.status_code != 200:
            return [], f"MiLB schedule returned HTTP {r.status_code}"
        data = r.json() or {}
    except requests.RequestException as exc:
        return [], f"MiLB schedule lookup failed: {exc}"

    events: List[Dict[str, Any]] = []
    seen_pks = {str(x) for x in (exclude_game_pks or set())}
    for day_blk in data.get("dates") or []:
        d_str = str(day_blk.get("date") or "")
        for g in day_blk.get("games") or []:
            gpk = str(g.get("gamePk") or "")
            if gpk and gpk in seen_pks:
                continue
            teams = g.get("teams") or {}
            home = (teams.get("home") or {}).get("team") or {}
            away = (teams.get("away") or {}).get("team") or {}
            hid = int(home.get("id") or 0)
            if hid and get_team_city_meta(hid) is not None:
                continue

            venue = g.get("venue") or {}
            vloc = venue.get("location") or {}
            v_city = str(vloc.get("city") or home.get("locationName") or "").strip()
            v_state = str(vloc.get("stateAbbrev") or "").strip().upper()
            home_name = str(home.get("name") or "Home")
            away_name = str(away.get("name") or "Away")
            venue_name = str(venue.get("name") or "Ballpark")

            hay = " | ".join([v_city.lower(), str(home.get("locationName") or "").lower(), home_name.lower(), venue_name.lower()])
            if low_city not in hay:
                continue
            if clean_state and v_state and v_state != clean_state:
                continue

            sport_id = int((home.get("sport") or {}).get("id") or (g.get("sport") or {}).get("id") or 11)
            level = _MILB_LEVELS.get(sport_id, "MiLB")
            coords = vloc.get("defaultCoordinates") or {}
            v_lat = float(coords["latitude"]) if coords.get("latitude") is not None else None
            v_lon = float(coords["longitude"]) if coords.get("longitude") is not None else None
            ev_city = v_city or clean_city
            ev_state = v_state or clean_state
            if gpk:
                seen_pks.add(gpk)
            events.append(
                {
                    "event_id": f"milb-{gpk}",
                    "source": "MiLB",
                    "category": f"Sports · MiLB ({level})",
                    "league": "MiLB",
                    "title": f"{away_name} at {home_name}",
                    "venue": venue_name,
                    "city": ev_city,
                    "state": ev_state,
                    "lat": v_lat,
                    "lon": v_lon,
                    "date": d_str,
                    "start_time": str(g.get("gameDate") or ""),
                    "price_min": None,
                    "price_max": None,
                    "url": f"https://www.milb.com/gameday/{gpk}" if gpk else "",
                    "image_url": None,
                    "ticket_links": build_ticket_links(f"{home_name} {ev_city}".strip()),
                }
            )
    return events, None


_METRO_CITY_ALIASES: Dict[str, List[str]] = {
    "new york": ["brooklyn", "queens", "bronx", "east rutherford", "elmont", "harrison", "uniondale"],
    "dallas": ["arlington", "frisco"],
    "los angeles": ["inglewood", "anaheim", "carson", "pasadena"],
    "san francisco": ["santa clara", "oakland", "san jose"],
    "miami": ["miami gardens", "sunrise", "fort lauderdale"],
    "phoenix": ["glendale", "tempe", "scottsdale"],
    "washington": ["landover"],
    "boston": ["foxborough", "foxboro"],
    "atlanta": ["cumberland", "marietta"],
    "minneapolis": ["st. paul", "saint paul"],
    "chicago": ["evanston", "rosemont", "bridgeview"],
    "tampa": ["st. petersburg"],
    "denver": ["commerce city"],
}


def _enumerate_trip_days(start_date: str, end_date: str, max_days: int = 10) -> List[str]:
    try:
        sd = date.fromisoformat(start_date)
        ed = date.fromisoformat(end_date)
    except ValueError:
        return [start_date] if start_date else []
    if ed < sd:
        ed = sd
    span = min(max_days, (ed - sd).days + 1)
    return [(sd + timedelta(days=i)).isoformat() for i in range(max(1, span))]


def _shift_utc_to_us_date(ev_date: str) -> str:
    raw = (ev_date or "").strip()
    if len(raw) >= 16 and "T" in raw:
        try:
            iso_part = raw.replace("Z", "")
            dt = datetime.fromisoformat(iso_part)
            return (dt - timedelta(hours=5)).date().isoformat()
        except ValueError:
            pass
    return raw[:10]


_ESPN_LEAGUE_MONTHS: Dict[str, set[int]] = {
    "nba": {10, 11, 12, 1, 2, 3, 4, 5, 6},
    "nhl": {10, 11, 12, 1, 2, 3, 4, 5, 6},
    "wnba": {5, 6, 7, 8, 9, 10},
    "nfl": {8, 9, 10, 11, 12, 1, 2},
    "college-football": {8, 9, 10, 11, 12, 1},
    "usa.1": {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12},
    "usa.nwsl": {3, 4, 5, 6, 7, 8, 9, 10, 11},
    "mens-college-basketball": {11, 12, 1, 2, 3, 4},
    "womens-college-basketball": {11, 12, 1, 2, 3, 4},
    "college-baseball": {2, 3, 4, 5, 6},
    "irl": {3, 4, 5, 6, 7, 8, 9},
    "nascar-premier": {2, 3, 4, 5, 6, 7, 8, 9, 10, 11},
    "pga": {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11},
}
_MLB_ACTIVE_MONTHS = {2, 3, 4, 5, 6, 7, 8, 9, 10, 11}


def _extract_espn_city_matches(
    raw_events: List[Dict[str, Any]],
    *,
    label: str,
    lg: str,
    mode: str,
    forced_day: Optional[str],
    city: str,
    clean_state: str,
    city_tokens: List[str],
    low_city: str,
    start_date: str,
    end_date: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for ev in raw_events:
        comp = ((ev.get("competitions") or [{}])[0])
        venue = comp.get("venue") or {}
        v_addr = venue.get("address") or {}
        if not v_addr and isinstance(ev.get("circuit"), dict):
            v_addr = (ev["circuit"].get("address") or {})
        if not v_addr and isinstance(ev.get("courses"), list) and ev["courses"]:
            v_addr = ((ev["courses"][0] or {}).get("address") or {})

        title = str(ev.get("name") or ev.get("shortName") or f"{label} Event")
        venue_name = str(
            venue.get("fullName")
            or (ev.get("circuit") or {}).get("fullName")
            or (ev.get("courses", [{}])[0] or {}).get("name")
            or ""
        )
        v_city = str(v_addr.get("city") or "").strip()
        v_state = str(v_addr.get("state") or "").strip().upper()

        if v_city:
            v_city_low = v_city.lower()
            if not any(tok in v_city_low for tok in city_tokens):
                continue
        elif mode == "season":
            if low_city not in title.lower() and low_city not in venue_name.lower():
                continue
        else:
            continue

        if clean_state and v_state and len(v_state) == 2 and v_state != clean_state:
            if not any(tok in v_city.lower() for tok in _METRO_CITY_ALIASES.get(low_city, [])):
                continue

        ev_date = str(ev.get("date") or "")
        if mode == "daily" and forced_day:
            ev_day = forced_day
        else:
            ev_day = _shift_utc_to_us_date(ev_date)
            if ev_day and start_date and end_date and (ev_day < start_date or ev_day > end_date):
                continue

        link = ""
        for lk in ev.get("links") or []:
            if lk.get("href"):
                link = str(lk["href"])
                break
        out.append(
            {
                "event_id": f"espn-{lg}-{ev.get('id')}",
                "source": "ESPN",
                "category": f"Sports · {label}",
                "league": label,
                "title": title,
                "venue": venue_name or f"{v_city or city} Venue",
                "city": v_city or city,
                "state": v_state or clean_state,
                "lat": None,
                "lon": None,
                "date": ev_day,
                "start_time": ev_date,
                "price_min": None,
                "price_max": None,
                "url": link,
                "image_url": None,
                "ticket_links": build_ticket_links(f"{title} {v_city or city}".strip()),
            }
        )
    return out


def _fetch_espn_city_events(
    city: str,
    state: str,
    start_date: str,
    end_date: str,
    categories: Optional[List[str]] = None,
    conn: Optional[sqlite3.Connection] = None,
    force: bool = False,
) -> List[Dict[str, Any]]:
    if not city or city.upper() == "ALL":
        return []
    low_city = city.split(",")[0].strip().lower()
    clean_state = (state or "").strip().upper()[:2]
    city_tokens = [low_city] + _METRO_CITY_ALIASES.get(low_city, [])
    active_months = _trip_months(start_date, end_date)

    # (sport, league_slug, label, mode, extra_params)
    leagues: List[Tuple[str, str, str, str, Dict[str, Any]]] = [
        ("basketball", "nba", "NBA", "daily", {}),
        ("basketball", "wnba", "WNBA", "daily", {}),
        ("hockey", "nhl", "NHL", "daily", {}),
        ("football", "nfl", "NFL", "daily", {}),
        ("soccer", "usa.1", "MLS", "daily", {}),
        ("soccer", "usa.nwsl", "NWSL", "daily", {}),
        ("football", "college-football", "NCAA FB", "daily", {"groups": "80"}),
        ("basketball", "mens-college-basketball", "NCAA MBB", "daily", {"groups": "50"}),
        ("basketball", "womens-college-basketball", "NCAA WBB", "daily", {"groups": "50"}),
        ("baseball", "college-baseball", "NCAA Baseball", "daily", {}),
        ("racing", "irl", "IndyCar", "season", {}),
        ("racing", "nascar-premier", "NASCAR", "season", {}),
        ("golf", "pga", "PGA Tour", "season", {}),
    ]

    explicit_filter = False
    if categories:
        want = [c.strip().lower() for c in categories if c and c.strip()]
        if not any(w in ("all", "sports") for w in want):
            explicit_filter = True
            leagues = [
                sp for sp in leagues if any(w in sp[2].lower() or sp[2].lower() in w for w in want)
            ]
    if not explicit_filter:
        leagues = [
            sp for sp in leagues if not active_months or (_ESPN_LEAGUE_MONTHS.get(sp[1], active_months) & active_months)
        ]
    if not leagues:
        return []

    day_list = _enumerate_trip_days(start_date, end_date, max_days=10)
    years: List[str] = []
    for d in day_list:
        y = d[:4]
        if y not in years:
            years.append(y)
    if not years and start_date:
        years = [start_date[:4]]

    tasks: List[Tuple[Tuple[str, str, str, str, Dict[str, Any]], str, Optional[str]]] = []
    for sp in leagues:
        if sp[3] == "daily":
            for d_iso in day_list:
                tasks.append((sp, d_iso.replace("-", ""), d_iso))
        else:
            for yr in years:
                tasks.append((sp, yr, None))

    cached_boards: Dict[str, List[Dict[str, Any]]] = {}
    pending_tasks: List[Tuple[Tuple[str, str, str, str, Dict[str, Any]], str, Optional[str]]] = []
    for sp, date_param, forced_day in tasks:
        sb_key = f"espn_sb:v1:{sp[0]}:{sp[1]}:{date_param}"
        if conn is not None and not force:
            hit = load_cache(conn, sb_key, ttl_seconds=3600 * 6)
            if isinstance(hit, list):
                cached_boards[sb_key] = hit
                continue
        pending_tasks.append((sp, date_param, forced_day))

    def _fetch_board(job: Tuple[Tuple[str, str, str, str, Dict[str, Any]], str, Optional[str]]) -> Tuple[str, List[Dict[str, Any]]]:
        (sport, lg, _label, _mode, extra_params), date_param, _forced_day = job
        sb_key = f"espn_sb:v1:{sport}:{lg}:{date_param}"
        req_params: Dict[str, Any] = {"dates": date_param, "limit": 100}
        req_params.update(extra_params)
        try:
            r = _pooled_get(
                f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{lg}/scoreboard",
                params=req_params,
                headers=_HEADERS,
                timeout=6,
            )
            if r.status_code != 200:
                return sb_key, []
            return sb_key, list((r.json() or {}).get("events") or [])
        except requests.RequestException:
            return sb_key, []

    if pending_tasks:
        with ThreadPoolExecutor(max_workers=12) as pool:
            for sb_key, raw_evs in pool.map(_fetch_board, pending_tasks):
                cached_boards[sb_key] = raw_evs
                if conn is not None:
                    save_cache(conn, sb_key, raw_evs)

    seen_ids = set()
    events: List[Dict[str, Any]] = []
    for (sport, lg, label, mode, _extra), date_param, forced_day in tasks:
        sb_key = f"espn_sb:v1:{sport}:{lg}:{date_param}"
        raw_evs = cached_boards.get(sb_key) or []
        for ev in _extract_espn_city_matches(
            raw_evs,
            label=label,
            lg=lg,
            mode=mode,
            forced_day=forced_day,
            city=city,
            clean_state=clean_state,
            city_tokens=city_tokens,
            low_city=low_city,
            start_date=start_date,
            end_date=end_date,
        ):
            eid = ev["event_id"]
            if eid not in seen_ids:
                seen_ids.add(eid)
                events.append(ev)
    return events


def _fetch_gemini_live_entertainment_uncached(
    gemini_key: str,
    city: str,
    state: str,
    start_date: str,
    end_date: str,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    clean_city = (city or "").strip()
    clean_state = (state or "").strip()
    if not gemini_key or not clean_city or clean_city.upper() == "ALL":
        return [], None

    loc_label = f"{clean_city}, {clean_state}".strip(", ")
    prompt = (
        f"Use Google Search to find real live entertainment events happening in {loc_label} between {start_date} and {end_date}.\n"
        f"Look for: concerts, touring Broadway/theater shows, comedy club headliners, major local festivals, and limited-run museum exhibitions.\n"
        f"Return STRICT JSON ONLY with this schema (no markdown fence):\n"
        f'{{"events": [{{"title": "Event Name", "category": "Music · Concert", "league": "Music", "venue": "Venue Name", '
        f'"date": "YYYY-MM-DD", "start_time": "19:30", "price_min": null, "price_max": null, "url": "https://..."}}]}}\n'
        f'Rules: "league" must be one of "Music", "Comedy", "Theater", "Arts". Only include events actually verified for {loc_label} during those dates (up to 10 events). '
        f"If none are found, return {{\"events\": []}}."
    )
    try:
        parsed = call_gemini_grounded_json(gemini_key, prompt, temperature=0.15, timeout=35)
    except ValueError as exc:
        return [], f"Live shows search note: {exc}"

    raw_evs = parsed.get("events")
    if not isinstance(raw_evs, list):
        return [], None

    grounding_urls = parsed.get("_grounding_urls") or []
    fallback_url = str(grounding_urls[0].get("uri") or "") if grounding_urls and isinstance(grounding_urls[0], dict) else ""
    valid_leagues = {"music": "Music", "comedy": "Comedy", "theater": "Theater", "arts": "Arts"}

    out: List[Dict[str, Any]] = []
    for i, item in enumerate(raw_evs[:12]):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        raw_lg = str(item.get("league") or "Music").strip().lower()
        lg = valid_leagues.get(raw_lg, "Music" if "music" in raw_lg or "concert" in raw_lg else "Arts")
        ev_date = str(item.get("date") or start_date)[:10]
        raw_time = str(item.get("start_time") or "").strip()
        start_ts = f"{ev_date}T{raw_time}" if raw_time and "T" not in raw_time else (raw_time or ev_date)
        pmin = item.get("price_min")
        pmax = item.get("price_max")
        url_val = str(item.get("url") or "").strip() or fallback_url
        out.append(
            {
                "event_id": f"web-{i}-{abs(hash(title + ev_date)) % 100000}",
                "source": "Live Web (Gemini)",
                "category": str(item.get("category") or f"{lg} · Live"),
                "league": lg,
                "title": title,
                "venue": str(item.get("venue") or loc_label),
                "city": clean_city,
                "state": clean_state,
                "lat": None,
                "lon": None,
                "date": ev_date,
                "start_time": start_ts,
                "price_min": float(pmin) if isinstance(pmin, (int, float)) else None,
                "price_max": float(pmax) if isinstance(pmax, (int, float)) else None,
                "url": url_val,
                "image_url": None,
                "ticket_links": build_ticket_links(f"{title} {clean_city}".strip()),
            }
        )
    return out, None


def _fetch_gemini_live_entertainment(
    conn: sqlite3.Connection,
    gemini_key: str,
    city: str,
    state: str,
    start_date: str,
    end_date: str,
    force: bool = False,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    clean_city = (city or "").strip()
    clean_state = (state or "").strip()
    if not gemini_key or not clean_city or clean_city.upper() == "ALL":
        return [], None

    cache_key = f"ent:v1:{clean_city.lower()}:{clean_state.lower()}:{start_date}:{end_date}"
    if not force:
        cached = load_cache(conn, cache_key, ttl_seconds=86400 * 3)
        if isinstance(cached, list):
            return cached, None

    out, err = _fetch_gemini_live_entertainment_uncached(gemini_key, clean_city, clean_state, start_date, end_date)
    if out and err is None:
        save_cache(conn, cache_key, out)
    return out, err


def _fetch_ticketmaster_events(
    tm_key: str,
    city: str,
    state: str,
    start_date: str,
    end_date: str,
    categories: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    if not tm_key or not city or city.upper() == "ALL":
        return [], None
    params: Dict[str, Any] = {
        "apikey": tm_key,
        "countryCode": "US",
        "city": city.split(",")[0].strip(),
        "startDateTime": f"{start_date}T00:00:00Z",
        "endDateTime": f"{end_date}T23:59:59Z",
        "size": 30,
        "sort": "date,asc",
    }
    if state:
        params["stateCode"] = state.strip().upper()[:2]
    if categories and len(categories) == 1:
        params["classificationName"] = categories[0]

    try:
        r = _pooled_get("https://app.ticketmaster.com/discovery/v2/events.json", params=params, headers=_HEADERS, timeout=_HTTP_TIMEOUT)
        if r.status_code != 200:
            return [], f"Ticketmaster API returned HTTP {r.status_code}"
        items = ((r.json() or {}).get("_embedded") or {}).get("events") or []
    except requests.RequestException as exc:
        return [], f"Ticketmaster lookup failed: {exc}"

    out: List[Dict[str, Any]] = []
    for ev in items:
        venues = ((ev.get("_embedded") or {}).get("venues") or [])
        ven = venues[0] if venues else {}
        loc = ven.get("location") or {}
        dates = ((ev.get("dates") or {}).get("start") or {})
        classes = (ev.get("classifications") or [{}])[0]
        seg = ((classes.get("segment") or {}).get("name") or "Live Event")
        genre = ((classes.get("genre") or {}).get("name") or "")
        prices = (ev.get("priceRanges") or [{}])[0]
        imgs = ev.get("images") or []
        out.append(
            {
                "event_id": f"tm-{ev.get('id')}",
                "source": "Ticketmaster",
                "category": f"{seg} · {genre}" if genre and genre != "Undefined" else seg,
                "league": seg,
                "title": str(ev.get("name") or "Live Event"),
                "venue": str(ven.get("name") or ""),
                "city": str((ven.get("city") or {}).get("name") or city),
                "state": str((ven.get("state") or {}).get("stateCode") or state),
                "lat": float(loc["latitude"]) if loc.get("latitude") else None,
                "lon": float(loc["longitude"]) if loc.get("longitude") else None,
                "date": str(dates.get("localDate") or start_date),
                "start_time": f"{dates.get('localDate', '')}T{dates.get('localTime', '19:00:00')}" if dates.get("localTime") else str(dates.get("localDate") or ""),
                "price_min": float(prices["min"]) if prices.get("min") is not None else None,
                "price_max": float(prices["max"]) if prices.get("max") is not None else None,
                "url": str(ev.get("url") or ""),
                "image_url": str(imgs[0]["url"]) if imgs and imgs[0].get("url") else None,
                "ticket_links": build_ticket_links(f"{ev.get('name', 'Live Event')} {city}".strip()),
            }
        )
    return out, None


def search_sports_and_events(
    conn: sqlite3.Connection,
    city: str,
    state: str,
    start_date: str,
    end_date: str,
    categories: Optional[List[str]] = None,
    include_ai_shows: bool = True,
    force: bool = False,
) -> Dict[str, Any]:
    _, tm_key = _get_trip_api_keys()
    gemini_key = _get_gemini_api_key()
    clean_city = (city or "").strip()
    clean_state = (state or "").strip()
    cat_sig = ",".join(sorted(c.lower() for c in (categories or [])))
    cache_key = (
        f"events:v4:{clean_city.lower()}:{clean_state.lower()}:{start_date}:{end_date}:"
        f"{cat_sig}:{int(bool(tm_key))}:{int(bool(gemini_key))}:{int(bool(include_ai_shows))}"
    )
    if not force:
        cached = load_cache(conn, cache_key, ttl_seconds=3600 * 6)
        if isinstance(cached, dict) and cached.get("events") is not None:
            return cached

    low_cats = [c.strip().lower() for c in (categories or []) if c and c.strip()]
    want_all = not low_cats or any(c in ("all", "sports") for c in low_cats)
    active_months = _trip_months(start_date, end_date)
    baseball_in_season = bool(not active_months or (_MLB_ACTIVE_MONTHS & active_months))

    want_mlb = (want_all and baseball_in_season) or any(c == "mlb" for c in low_cats)
    want_milb = (want_all and baseball_in_season) or any(c == "milb" for c in low_cats)
    ent_keywords = ("music", "concert", "comedy", "theater", "arts", "exhibit", "festival", "show", "event")
    want_entertainment = want_all or any(any(k in c for k in ent_keywords) for c in low_cats)
    run_ai_shows = bool(include_ai_shows and gemini_key and want_entertainment and clean_city.upper() != "ALL")

    # Pre-check Gemini Live Entertainment cache on main SQLite thread before concurrent fan-out
    ent_cache_key = f"ent:v1:{clean_city.lower()}:{clean_state.lower()}:{start_date}:{end_date}"
    cached_web_evs: Optional[List[Dict[str, Any]]] = None
    if run_ai_shows and not force:
        hit_ent = load_cache(conn, ent_cache_key, ttl_seconds=86400 * 3)
        if isinstance(hit_ent, list):
            cached_web_evs = hit_ent

    warnings: List[str] = []
    sources_used: List[str] = []
    mlb_evs: List[Dict[str, Any]] = []
    milb_evs: List[Dict[str, Any]] = []
    espn_evs: List[Dict[str, Any]] = []
    web_evs: List[Dict[str, Any]] = []
    tm_evs: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=5) as pool:
        f_mlb = pool.submit(_fetch_mlb_events, clean_city, start_date, end_date) if want_mlb else None
        f_milb = (
            pool.submit(_fetch_milb_events, clean_city, clean_state, start_date, end_date)
            if (want_milb and clean_city.upper() != "ALL")
            else None
        )
        f_tm = (
            pool.submit(_fetch_ticketmaster_events, tm_key, clean_city, clean_state, start_date, end_date, categories)
            if (tm_key and clean_city.upper() != "ALL")
            else None
        )
        f_web = (
            pool.submit(
                _fetch_gemini_live_entertainment_uncached,
                gemini_key,
                clean_city,
                clean_state,
                start_date,
                end_date,
            )
            if (run_ai_shows and cached_web_evs is None)
            else None
        )

        # ESPN manages its own thread pool & SQLite cache safely on calling thread
        if clean_city.upper() != "ALL":
            espn_evs = _fetch_espn_city_events(
                clean_city,
                clean_state,
                start_date,
                end_date,
                categories=categories,
                conn=conn,
                force=force,
            )
            if espn_evs or want_all or not (want_mlb or want_milb or want_entertainment):
                sources_used.append("ESPN Pro/College/Racing")

        if f_mlb is not None:
            mlb_evs, w_mlb = f_mlb.result()
            if w_mlb:
                warnings.append(w_mlb)
            sources_used.append("MLB StatsAPI")

        mlb_pks = {e["event_id"].replace("mlb-", "") for e in mlb_evs}
        if f_milb is not None:
            milb_raw, w_milb = f_milb.result()
            milb_evs = [ev for ev in milb_raw if ev["event_id"].replace("milb-", "") not in mlb_pks]
            if w_milb:
                warnings.append(w_milb)
            sources_used.append("MiLB StatsAPI")

        if f_tm is not None:
            sources_used.append("Ticketmaster Discovery")
            tm_evs, w_tm = f_tm.result()
            if w_tm:
                warnings.append(w_tm)

        if run_ai_shows:
            if cached_web_evs is not None:
                web_evs = cached_web_evs
                sources_used.append("Live Shows (Gemini Search)")
            elif f_web is not None:
                web_evs, w_web = f_web.result()
                if w_web:
                    warnings.append(w_web)
                elif web_evs:
                    save_cache(conn, ent_cache_key, web_evs)
                sources_used.append("Live Shows (Gemini Search)")

    combined = mlb_evs + milb_evs + espn_evs + web_evs + tm_evs
    if categories:
        want = {c.lower() for c in categories}
        filtered = []
        for ev in combined:
            c_low = f"{ev['category']} {ev['league']}".lower()
            if any(w in c_low for w in want):
                filtered.append(ev)
        combined = filtered

    combined.sort(key=lambda e: (e.get("date") or "", e.get("start_time") or ""))
    city_ticket_q = f"{clean_city} {clean_state}".strip() if clean_city.upper() != "ALL" else "MLB Baseball"
    res = {
        "city": clean_city,
        "start_date": start_date,
        "end_date": end_date,
        "ticketmaster_configured": bool(tm_key),
        "gemini_entertainment_enabled": bool(gemini_key),
        "sources_used": sources_used,
        "warnings": warnings,
        "city_ticket_links": build_ticket_links(city_ticket_q),
        "events": combined[:80],
    }
    if not warnings:
        save_cache(conn, cache_key, res)
    return res


_OVERPASS_FILTERS: Dict[str, str] = {
    "museum": '["tourism"~"museum|gallery"]',
    "attraction": '["tourism"~"attraction|viewpoint|theme_park|zoo|aquarium"]',
    "dining": '["amenity"~"restaurant|cafe"]',
    "nightlife": '["amenity"~"bar|pub|biergarten|brewery"]',
    "park": '["leisure"~"park|garden|nature_reserve"]',
    "coffee": '["amenity"="cafe"]',
    "hotel": '["tourism"~"hotel|boutique_hotel"]',
}

_GPLACES_QUERY: Dict[str, str] = {
    "museum": "best museums art galleries",
    "attraction": "top tourist attractions landmarks",
    "dining": "best local restaurants dining",
    "nightlife": "popular craft breweries rooftop bars",
    "park": "scenic parks gardens waterfront",
    "coffee": "best specialty coffee bakeries",
    "hotel": "best hotels downtown",
}


def search_places(
    conn: sqlite3.Connection,
    city: str,
    state: str,
    lat: float,
    lon: float,
    category: str = "museum",
    query: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    gplaces_key, _ = _get_trip_api_keys()
    clean_cat = (category or "museum").strip().lower()
    clean_q = (query or "").strip()
    cache_key = f"places:v2:{city.lower()}:{state.lower()}:{clean_cat}:{clean_q.lower()}:{int(bool(gplaces_key))}"
    if not force:
        cached = load_cache(conn, cache_key, ttl_seconds=86400 * 3)
        if isinstance(cached, dict) and cached.get("places") is not None:
            return cached

    warnings: List[str] = []
    places: List[Dict[str, Any]] = []
    source_used = "OpenStreetMap (Overpass)"

    if gplaces_key:
        text_q = f"{clean_q} in {city}, {state}".strip() if clean_q else f"{_GPLACES_QUERY.get(clean_cat, clean_cat)} in {city}, {state}"
        try:
            r = requests.post(
                "https://places.googleapis.com/v1/places:searchText",
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": gplaces_key,
                    "X-Goog-FieldMask": (
                        "places.id,places.displayName,places.formattedAddress,places.location,"
                        "places.rating,places.userRatingCount,places.priceLevel,"
                        "places.regularOpeningHours.weekdayDescriptions,places.editorialSummary,"
                        "places.websiteUri,places.googleMapsUri,places.primaryTypeDisplayName,"
                        "places.photos,places.reservable,places.outdoorSeating,"
                        "places.servesCocktails,places.servesBeer"
                    ),
                },
                json={
                    "textQuery": text_q,
                    "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lon}, "radius": 18000.0}},
                    "pageSize": 15,
                },
                timeout=_HTTP_TIMEOUT,
            )
            if r.status_code == 200:
                source_used = "Google Places API"
                for p in (r.json() or {}).get("places") or []:
                    loc = p.get("location") or {}
                    p_lat = loc.get("latitude")
                    p_lon = loc.get("longitude")
                    hrs = ((p.get("regularOpeningHours") or {}).get("weekdayDescriptions") or [])
                    price_raw = str(p.get("priceLevel") or "")
                    price_map = {
                        "PRICE_LEVEL_FREE": "Free",
                        "PRICE_LEVEL_INEXPENSIVE": "$",
                        "PRICE_LEVEL_MODERATE": "$$",
                        "PRICE_LEVEL_EXPENSIVE": "$$$",
                        "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
                    }
                    p_name = str((p.get("displayName") or {}).get("text") or "Place")
                    p_cat = str((p.get("primaryTypeDisplayName") or {}).get("text") or clean_cat.title())
                    photos = p.get("photos") or []
                    first_photo = str(photos[0].get("name") or "") if photos and isinstance(photos[0], dict) else ""
                    attrs: List[str] = []
                    if p.get("reservable"):
                        attrs.append("Reservations")
                    if p.get("outdoorSeating"):
                        attrs.append("Patio")
                    if p.get("servesCocktails"):
                        attrs.append("Cocktails")
                    if p.get("servesBeer"):
                        attrs.append("Craft Beer")
                    places.append(
                        {
                            "place_id": str(p.get("id") or ""),
                            "source": "Google Places",
                            "name": p_name,
                            "category": p_cat,
                            "address": str(p.get("formattedAddress") or ""),
                            "lat": float(p_lat) if p_lat is not None else lat,
                            "lon": float(p_lon) if p_lon is not None else lon,
                            "rating": float(p["rating"]) if p.get("rating") is not None else None,
                            "review_count": int(p["userRatingCount"]) if p.get("userRatingCount") is not None else None,
                            "price_tier": price_map.get(price_raw, ""),
                            "hours_summary": hrs[0] if hrs else "",
                            "summary": str((p.get("editorialSummary") or {}).get("text") or ""),
                            "website": str(p.get("websiteUri") or ""),
                            "maps_url": str(p.get("googleMapsUri") or ""),
                            "photo_ref": first_photo,
                            "attributes": attrs,
                            "review_links": build_place_review_links(p_name, city, state, f"{clean_cat} {p_cat}"),
                        }
                    )
            else:
                warnings.append(f"Google Places returned HTTP {r.status_code}; fell back to OpenStreetMap.")
        except requests.RequestException as exc:
            warnings.append(f"Google Places unavailable ({exc}); fell back to OpenStreetMap.")

    # Overpass OSM fallback when Google Places key absent or returned empty
    if not places:
        osm_filter = _OVERPASS_FILTERS.get(clean_cat, _OVERPASS_FILTERS["attraction"])
        name_regex = f'["name"~"{clean_q}",i]' if clean_q else '["name"]'
        overpass_q = (
            f"[out:json][timeout:12];"
            f"(node{osm_filter}{name_regex}(around:9000,{lat},{lon});"
            f"way{osm_filter}{name_regex}(around:9000,{lat},{lon}););"
            f"out center 25;"
        )
        try:
            r2 = requests.post(
                "https://overpass-api.de/api/interpreter",
                data={"data": overpass_q},
                headers=_HEADERS,
                timeout=12,
            )
            if r2.status_code == 200:
                seen_names: set[str] = set()
                for el in (r2.json() or {}).get("elements") or []:
                    tags = el.get("tags") or {}
                    nm = str(tags.get("name") or "").strip()
                    if not nm or nm.lower() in seen_names:
                        continue
                    seen_names.add(nm.lower())
                    center = el.get("center") or {}
                    p_lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
                    p_lon = el.get("lon") if el.get("lon") is not None else center.get("lon")
                    if p_lat is None or p_lon is None:
                        continue
                    addr_parts = [tags.get("addr:housenumber"), tags.get("addr:street"), tags.get("addr:city")]
                    addr = " ".join(str(x) for x in addr_parts if x).strip()
                    cuisine = str(tags.get("cuisine") or "").replace(";", ", ")
                    places.append(
                        {
                            "place_id": f"osm-{el.get('id')}",
                            "source": "OpenStreetMap",
                            "name": nm,
                            "category": cuisine.title() if cuisine else clean_cat.title(),
                            "address": addr or f"{city}, {state}",
                            "lat": float(p_lat),
                            "lon": float(p_lon),
                            "rating": None,
                            "review_count": None,
                            "price_tier": "",
                            "hours_summary": str(tags.get("opening_hours") or ""),
                            "summary": str(tags.get("description") or ""),
                            "website": str(tags.get("website") or tags.get("contact:website") or ""),
                            "maps_url": f"https://www.google.com/maps/search/?api=1&query={p_lat},{p_lon}",
                            "photo_ref": "",
                            "attributes": ["Outdoor Seating"] if str(tags.get("outdoor_seating") or "").lower() == "yes" else [],
                            "review_links": build_place_review_links(nm, city, state, f"{clean_cat} {cuisine}"),
                        }
                    )
                    if len(places) >= 18:
                        break
            else:
                warnings.append(f"OpenStreetMap Overpass returned HTTP {r2.status_code}")
        except requests.RequestException as exc:
            warnings.append(f"OpenStreetMap lookup failed: {exc}")

    res = {
        "city": city,
        "category": clean_cat,
        "source_used": source_used,
        "google_places_configured": bool(gplaces_key),
        "warnings": warnings,
        "places": places,
    }
    if places and not warnings:
        save_cache(conn, cache_key, res)
    return res


def fetch_city_guide_summary(conn: sqlite3.Connection, city: str, state: str) -> Dict[str, Any]:
    title_q = f"{city}, {state}".strip(", ") if state else city
    cache_key = f"guide:v1:{title_q.lower()}"
    cached = load_cache(conn, cache_key, ttl_seconds=86400 * 14)
    if isinstance(cached, dict) and cached.get("extract"):
        return cached

    for candidate_title in (f"{city}", f"{city}, {state}" if state else city):
        try:
            r = requests.get(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(candidate_title.replace(' ', '_'))}",
                headers=_HEADERS,
                timeout=6,
            )
            if r.status_code == 200:
                body = r.json() or {}
                extract = str(body.get("extract") or "").strip()
                if extract:
                    res = {
                        "title": str(body.get("title") or city),
                        "extract": extract[:600],
                        "thumbnail_url": str((body.get("thumbnail") or {}).get("source") or ""),
                        "url": str(((body.get("content_urls") or {}).get("desktop") or {}).get("page") or ""),
                    }
                    save_cache(conn, cache_key, res)
                    return res
        except requests.RequestException:
            continue
    return {"title": title_q, "extract": "", "thumbnail_url": "", "url": ""}
