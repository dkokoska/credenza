from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pydantic import BaseModel
import requests

from .database import get_connection, get_core_settings

_WEATHER_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_WEATHER_TTL_SEC = 600.0
_WEATHER_HEADERS = {"User-Agent": "Credenza/1.0 (DeskCompanion)"}
_IP_LOC_CACHE: Optional[Tuple[float, Dict[str, Any]]] = None
_IP_LOC_TTL_SEC = 1800.0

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
    66: "Freezing Rain",
    67: "Heavy Freezing Rain",
    71: "Light Snow",
    73: "Snow",
    75: "Heavy Snow",
    77: "Snow Grains",
    80: "Rain Showers",
    81: "Moderate Showers",
    82: "Violent Showers",
    85: "Snow Showers",
    86: "Heavy Snow Showers",
    95: "Thunderstorm",
    96: "Thunderstorm / Hail",
    99: "Severe Thunderstorm",
}

_US_STATE_MAP: Dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}


class DeskWeatherDay(BaseModel):
    date: str
    temp_max_f: Optional[float] = None
    temp_min_f: Optional[float] = None
    precip_prob: Optional[int] = None
    weather_code: int = 0
    condition: str = "Clear Sky"


class DeskWeatherResponse(BaseModel):
    location_label: str
    city_query: str
    latitude: float
    longitude: float
    timezone: str = "auto"
    temp_f: float
    feels_like_f: Optional[float] = None
    humidity_pct: Optional[int] = None
    wind_mph: Optional[float] = None
    weather_code: int = 0
    condition: str = "Clear Sky"
    is_day: bool = True
    daily: List[DeskWeatherDay] = []
    updated_at: str = ""
    source: str = "Open-Meteo"


def clear_ip_loc_cache() -> None:
    global _IP_LOC_CACHE
    _IP_LOC_CACHE = None


def _geocode_desk_city(city_query: str) -> Optional[Dict[str, Any]]:
    raw = city_query.strip()
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",", 1)]
    city_token = parts[0]
    state_hint = parts[1].strip() if len(parts) > 1 else ""
    state_full = _US_STATE_MAP.get(state_hint.upper(), state_hint).lower()

    queries = [raw]
    if city_token and city_token.lower() != raw.lower():
        queries.append(city_token)

    results: List[Dict[str, Any]] = []
    for q in queries:
        resp = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": q, "count": 8, "language": "en", "format": "json"},
            headers=_WEATHER_HEADERS,
            timeout=6,
        )
        if resp.status_code == 200:
            rows = (resp.json() or {}).get("results") or []
            if rows:
                results = rows
                break
    if not results:
        return None

    chosen = results[0]
    if state_full:
        for row in results:
            admin1 = str(row.get("admin1") or "").lower()
            if state_full == admin1 or state_full in admin1:
                chosen = row
                break
    elif any(str(r.get("country_code") or "").upper() == "US" for r in results):
        chosen = next(
            r for r in results if str(r.get("country_code") or "").upper() == "US"
        )

    name = str(chosen.get("name") or city_token)
    admin1 = str(chosen.get("admin1") or "").strip()
    country = str(chosen.get("country_code") or "").strip()
    if admin1 and country == "US":
        abbr = next((k for k, v in _US_STATE_MAP.items() if v.lower() == admin1.lower()), admin1)
        label = f"{name}, {abbr}"
    elif admin1:
        label = f"{name}, {admin1}"
    elif country:
        label = f"{name}, {country}"
    else:
        label = name

    return {
        "label": label,
        "lat": float(chosen["latitude"]),
        "lon": float(chosen["longitude"]),
    }


def _format_city_state_label(city: str, region: str, country_code: str = "US") -> str:
    c = (city or "").strip()
    r = (region or "").strip()
    cc = (country_code or "").strip().upper()
    if not c:
        return "Current Location"
    if r and (cc == "US" or len(r) == 2 or r.lower() in {v.lower() for v in _US_STATE_MAP.values()}):
        abbr = _US_STATE_MAP.get(r.upper())
        if abbr:
            return f"{c}, {r.upper()}"
        matched = next((k for k, v in _US_STATE_MAP.items() if v.lower() == r.lower()), None)
        return f"{c}, {matched or r}"
    if r:
        return f"{c}, {r}"
    return c


def _detect_current_location_via_ip() -> Optional[Dict[str, Any]]:
    global _IP_LOC_CACHE
    now_mono = time.monotonic()
    if _IP_LOC_CACHE and (now_mono - _IP_LOC_CACHE[0]) < _IP_LOC_TTL_SEC:
        return dict(_IP_LOC_CACHE[1])
    try:
        resp = requests.get(
            "http://ip-api.com/json/?fields=status,city,region,countryCode,lat,lon",
            headers=_WEATHER_HEADERS,
            timeout=3,
        )
        if resp.status_code != 200:
            return None
        data = resp.json() or {}
        if data.get("status") != "success":
            return None
        lat = float(data["lat"])
        lon = float(data["lon"])
        label = _format_city_state_label(
            str(data.get("city") or ""),
            str(data.get("region") or ""),
            str(data.get("countryCode") or ""),
        )
        loc = {"label": label, "lat": lat, "lon": lon}
        _IP_LOC_CACHE = (now_mono, loc)
        return dict(loc)
    except Exception:
        return None


def _reverse_geocode_label(lat: float, lon: float) -> str:
    try:
        resp = requests.get(
            "https://api.bigdatacloud.net/data/reverse-geocode-client",
            params={"latitude": lat, "longitude": lon, "localityLanguage": "en"},
            headers=_WEATHER_HEADERS,
            timeout=3,
        )
        if resp.status_code != 200:
            return "Current Location"
        data = resp.json() or {}
        city = str(data.get("city") or data.get("locality") or "").strip()
        region = str(data.get("principalSubdivision") or "").strip()
        cc = str(data.get("countryCode") or "").strip()
        return _format_city_state_label(city, region, cc)
    except Exception:
        return "Current Location"


def get_desk_weather(
    *,
    city: str = "",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    auto_location: bool = False,
    force: bool = False,
) -> DeskWeatherResponse:
    now_mono = time.monotonic()
    target_city = city.strip()
    geo: Optional[Dict[str, Any]] = None
    cache_key = ""

    if lat is not None and lon is not None:
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise HTTPException(status_code=400, detail="Invalid latitude or longitude.")
        cache_key = f"geo:{lat:.2f},{lon:.2f}"
        if not force:
            cached = _WEATHER_CACHE.get(cache_key)
            if cached and (now_mono - cached[0]) < _WEATHER_TTL_SEC:
                return DeskWeatherResponse(**cached[1])
        label = _reverse_geocode_label(lat, lon)
        geo = {"label": label, "lat": float(lat), "lon": float(lon)}
        target_city = label
    else:
        if not target_city and auto_location:
            ip_geo = _detect_current_location_via_ip()
            if ip_geo:
                geo = ip_geo
                target_city = ip_geo["label"]
                cache_key = f"ip:{ip_geo['lat']:.2f},{ip_geo['lon']:.2f}"

        if geo is None:
            if not target_city:
                conn = get_connection()
                try:
                    cfg = get_core_settings(conn)
                    target_city = str(cfg.get("home_city") or "").strip()
                finally:
                    conn.close()
            if not target_city:
                target_city = "New York, NY"
            cache_key = target_city.lower()

        if not force:
            cached = _WEATHER_CACHE.get(cache_key)
            if cached and (now_mono - cached[0]) < _WEATHER_TTL_SEC:
                return DeskWeatherResponse(**cached[1])

        if geo is None:
            try:
                geo = _geocode_desk_city(target_city)
            except requests.RequestException as exc:
                raise HTTPException(status_code=502, detail=f"Weather geocoding failed: {exc}")

            if not geo:
                raise HTTPException(status_code=404, detail=f"Could not find location '{target_city}'.")

    try:
        resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": geo["lat"],
                "longitude": geo["lon"],
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "forecast_days": 5,
                "timezone": "auto",
            },
            headers=_WEATHER_HEADERS,
            timeout=6,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Weather forecast request failed: {exc}")

    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Upstream weather provider returned status {resp.status_code}.",
        )

    data = resp.json() or {}
    current = data.get("current") or {}
    daily = data.get("daily") or {}

    cur_code = int(current.get("weather_code") if current.get("weather_code") is not None else 0)
    days_out: List[Dict[str, Any]] = []
    dates = daily.get("time") or []
    tmaxs = daily.get("temperature_2m_max") or []
    tmins = daily.get("temperature_2m_min") or []
    codes = daily.get("weather_code") or []
    probs = daily.get("precipitation_probability_max") or []
    for idx, d_str in enumerate(dates[:5]):
        dc = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else 0
        days_out.append(
            {
                "date": str(d_str),
                "temp_max_f": round(float(tmaxs[idx]), 1) if idx < len(tmaxs) and tmaxs[idx] is not None else None,
                "temp_min_f": round(float(tmins[idx]), 1) if idx < len(tmins) and tmins[idx] is not None else None,
                "precip_prob": int(probs[idx]) if idx < len(probs) and probs[idx] is not None else None,
                "weather_code": dc,
                "condition": _WMO_CODES.get(dc, "Mixed Conditions"),
            }
        )

    payload: Dict[str, Any] = {
        "location_label": geo["label"],
        "city_query": target_city,
        "latitude": geo["lat"],
        "longitude": geo["lon"],
        "timezone": str(data.get("timezone") or "auto"),
        "temp_f": round(float(current.get("temperature_2m") or 0.0), 1),
        "feels_like_f": (
            round(float(current["apparent_temperature"]), 1)
            if current.get("apparent_temperature") is not None
            else None
        ),
        "humidity_pct": (
            int(round(float(current["relative_humidity_2m"])))
            if current.get("relative_humidity_2m") is not None
            else None
        ),
        "wind_mph": (
            round(float(current["wind_speed_10m"]), 1)
            if current.get("wind_speed_10m") is not None
            else None
        ),
        "weather_code": cur_code,
        "condition": _WMO_CODES.get(cur_code, "Mixed Conditions"),
        "is_day": bool(current.get("is_day", 1)),
        "daily": days_out,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": "Open-Meteo",
    }
    _WEATHER_CACHE[cache_key] = (now_mono, payload)
    return DeskWeatherResponse(**payload)
