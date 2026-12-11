import json
import re
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from .database import (
    DEFAULT_CHEF_FLUX_BATCH_SIZE,
    DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE,
    DEFAULT_MARKET_REFRESH_SCHEDULE,
    DEFAULT_PHOTOS_VISION_BATCH_SIZE,
    get_connection,
    get_core_settings,
    normalize_chef_flux_batch_size,
    normalize_chef_flux_gpu_batch_size,
    normalize_job_intervals_sec,
    normalize_market_refresh_schedule,
    normalize_photos_vision_batch_size,
    save_core_settings,
)
from .llm import (
    AVAILABLE_GEMINI_LIVE_MODELS,
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_LIVE_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_LOCAL_LLM_URL,
    VALID_GEMINI_LIVE_MODEL_IDS,
    VALID_GEMINI_MODEL_IDS,
    VALID_LOCAL_APP_ROUTES,
    VALID_LOCAL_LLM_ROUTING,
    call_gemini_cloud_only_json,
    call_local_loaded_json,
    probe_local_llm,
)
from .registry import APP_DEFINITIONS, list_registered_jobs
from .scheduler import execute_job_sync, get_jobs_status_snapshot, notify_scheduler_wakeup
from .server_control import (
    control_background_engine,
    get_server_status,
    read_server_logs,
    trigger_server_action,
)
from .url_safety import validate_local_llm_url, validate_outbound_url


class RegisteredAppMeta(BaseModel):
    id: str
    name: str
    subtitle: str
    description: str
    default_enabled: bool = True


class RegisteredJobMeta(BaseModel):
    id: str
    app_id: str
    name: str
    description: str
    default_enabled: bool = True
    requires_local_llm: bool = False
    default_interval_sec: int = 900
    min_interval_sec: int = 30
    max_interval_sec: int = 14400


class MarketRefreshScheduleConfig(BaseModel):
    mode: str = "work_hours"
    timezone: str = "America/New_York"
    work_start_hour: int = 7
    work_end_hour: int = 18
    weekdays_only: bool = True
    active_interval_sec: int = 60
    offhours_mode: str = "23x5_crypto"
    offhours_interval_sec: int = 900
    offhours_full_refresh: str = "throttled"
    desk_extended_tickers: bool = True


class MarketRefreshScheduleUpdate(BaseModel):
    mode: Optional[str] = None
    timezone: Optional[str] = None
    work_start_hour: Optional[int] = None
    work_end_hour: Optional[int] = None
    weekdays_only: Optional[bool] = None
    active_interval_sec: Optional[int] = None
    offhours_mode: Optional[str] = None
    offhours_interval_sec: Optional[int] = None
    offhours_full_refresh: Optional[str] = None
    desk_extended_tickers: Optional[bool] = None


class BackgroundJobRuntimeStatus(BaseModel):
    id: str
    app_id: str
    name: str
    description: str
    requires_local_llm: bool = False
    enabled: bool = True
    parent_app_enabled: bool = True
    can_run: bool = True
    effective_state: str = "active"
    state_label: str = "Active"
    execution_mode: str = "standard"
    configured_interval_sec: int = 900
    effective_interval_sec: int = 900
    running: bool = False
    last_run_at: Optional[str] = None
    last_duration_ms: Optional[int] = None
    last_status: str = "idle"
    last_summary: str = ""
    last_error: str = ""
    next_run_at: Optional[str] = None
    run_count: int = 0


class BackgroundJobsStatusResponse(BaseModel):
    in_active_market_window: bool
    market_window_label: str
    market_session: str
    market_session_label: str
    recommended_ticker_poll_sec: int
    market_refresh_schedule: MarketRefreshScheduleConfig
    local_llm_enabled: bool = False
    local_llm_interactive_busy: bool = False
    jobs: List[BackgroundJobRuntimeStatus] = []
    generated_at: str


class BackgroundJobRunResponse(BaseModel):
    ok: bool
    status: str
    message: str
    job: BackgroundJobRuntimeStatus


class GeminiModelMeta(BaseModel):
    id: str
    label: str
    tier: str
    description: str


class LocalLlmModelMeta(BaseModel):
    id: str
    status: str = "available"
    modalities: List[str] = ["text"]
    context_length: Optional[int] = None
    vram_gb: Optional[float] = None


class LocalLlmProbeRequest(BaseModel):
    url: Optional[str] = None
    model: Optional[str] = None
    run_test: bool = False


class LocalLlmProbeResponse(BaseModel):
    reachable: bool
    url: str
    models: List[LocalLlmModelMeta] = []
    loaded_model: str = ""
    selected_model: str = ""
    test_ok: Optional[bool] = None
    test_latency_ms: Optional[float] = None
    tokens_per_sec: Optional[float] = None
    test_reply: str = ""
    error: str = ""


class SystemSettingsResponse(BaseModel):
    gemini_api_key: str = ""
    gemini_api_key_configured: bool = False
    gemini_api_key_masked: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_live_model: str = DEFAULT_GEMINI_LIVE_MODEL
    available_gemini_models: List[GeminiModelMeta] = []
    available_gemini_live_models: List[GeminiModelMeta] = []
    local_llm_enabled: bool = False
    local_llm_url: str = DEFAULT_LOCAL_LLM_URL
    local_llm_model: str = ""
    local_llm_routing: str = "hybrid"
    local_llm_app_routes: Dict[str, str] = {}
    tmdb_api_key: str = ""
    tmdb_api_key_configured: bool = False
    tmdb_api_key_masked: str = ""
    google_places_api_key: str = ""
    google_places_api_key_configured: bool = False
    google_places_api_key_masked: str = ""
    ticketmaster_api_key: str = ""
    ticketmaster_api_key_configured: bool = False
    ticketmaster_api_key_masked: str = ""
    home_city: str = ""
    home_airport: str = ""
    enabled_apps: Dict[str, bool]
    background_jobs: Dict[str, bool]
    job_intervals_sec: Dict[str, int] = {}
    chef_flux_batch_size: int = DEFAULT_CHEF_FLUX_BATCH_SIZE
    chef_flux_gpu_batch_size: int = DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE
    photos_vision_batch_size: int = DEFAULT_PHOTOS_VISION_BATCH_SIZE
    market_refresh_schedule: MarketRefreshScheduleConfig = MarketRefreshScheduleConfig()
    registered_apps: List[RegisteredAppMeta]
    registered_jobs: List[RegisteredJobMeta]
    job_statuses: List[BackgroundJobRuntimeStatus] = []


class SystemSettingsUpdate(BaseModel):
    gemini_api_key: Optional[str] = None
    clear_gemini_api_key: bool = False
    gemini_model: Optional[str] = None
    gemini_live_model: Optional[str] = None
    local_llm_enabled: Optional[bool] = None
    local_llm_url: Optional[str] = None
    local_llm_model: Optional[str] = None
    local_llm_routing: Optional[str] = None
    local_llm_app_routes: Optional[Dict[str, str]] = None
    tmdb_api_key: Optional[str] = None
    clear_tmdb_api_key: bool = False
    google_places_api_key: Optional[str] = None
    clear_google_places_api_key: bool = False
    ticketmaster_api_key: Optional[str] = None
    clear_ticketmaster_api_key: bool = False
    home_city: Optional[str] = None
    home_airport: Optional[str] = None
    enabled_apps: Optional[Dict[str, bool]] = None
    background_jobs: Optional[Dict[str, bool]] = None
    job_intervals_sec: Optional[Dict[str, int]] = None
    chef_flux_batch_size: Optional[int] = None
    chef_flux_gpu_batch_size: Optional[int] = None
    photos_vision_batch_size: Optional[int] = None
    market_refresh_schedule: Optional[MarketRefreshScheduleUpdate] = None


router = APIRouter(prefix="/api/system", tags=["system"])


def _mask_api_key(key: str) -> str:
    cleaned = (key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) >= 6:
        return f"••••{cleaned[-4:]}"
    return "••••"


def _build_response(cfg: Dict, conn=None) -> SystemSettingsResponse:
    raw_key = str(cfg.get("gemini_api_key") or "").strip()
    raw_tmdb = str(cfg.get("tmdb_api_key") or "").strip()
    raw_gplaces = str(cfg.get("google_places_api_key") or "").strip()
    raw_tm = str(cfg.get("ticketmaster_api_key") or "").strip()
    raw_model = str(cfg.get("gemini_model") or "").strip()
    raw_live = str(cfg.get("gemini_live_model") or "").strip()
    raw_local_routing = str(cfg.get("local_llm_routing") or "hybrid").strip().lower()
    raw_app_routes = cfg.get("local_llm_app_routes") if isinstance(cfg.get("local_llm_app_routes"), dict) else {}
    sched = normalize_market_refresh_schedule(cfg.get("market_refresh_schedule") or DEFAULT_MARKET_REFRESH_SCHEDULE)
    intervals = normalize_job_intervals_sec(cfg.get("job_intervals_sec"))
    snapshot = get_jobs_status_snapshot(conn)
    return SystemSettingsResponse(
        gemini_api_key="",
        gemini_api_key_configured=bool(raw_key),
        gemini_api_key_masked=_mask_api_key(raw_key),
        gemini_model=raw_model if raw_model in VALID_GEMINI_MODEL_IDS else DEFAULT_GEMINI_MODEL,
        gemini_live_model=raw_live if raw_live in VALID_GEMINI_LIVE_MODEL_IDS else DEFAULT_GEMINI_LIVE_MODEL,
        available_gemini_models=[GeminiModelMeta(**m) for m in AVAILABLE_GEMINI_MODELS],
        available_gemini_live_models=[GeminiModelMeta(**m) for m in AVAILABLE_GEMINI_LIVE_MODELS],
        local_llm_enabled=bool(cfg.get("local_llm_enabled", False)),
        local_llm_url=str(cfg.get("local_llm_url") or DEFAULT_LOCAL_LLM_URL).strip() or DEFAULT_LOCAL_LLM_URL,
        local_llm_model=str(cfg.get("local_llm_model") or "").strip(),
        local_llm_routing=raw_local_routing if raw_local_routing in VALID_LOCAL_LLM_ROUTING else "hybrid",
        local_llm_app_routes={str(k): str(v) for k, v in raw_app_routes.items()},
        tmdb_api_key="",
        tmdb_api_key_configured=bool(raw_tmdb),
        tmdb_api_key_masked=_mask_api_key(raw_tmdb),
        google_places_api_key="",
        google_places_api_key_configured=bool(raw_gplaces),
        google_places_api_key_masked=_mask_api_key(raw_gplaces),
        ticketmaster_api_key="",
        ticketmaster_api_key_configured=bool(raw_tm),
        ticketmaster_api_key_masked=_mask_api_key(raw_tm),
        home_city=str(cfg.get("home_city") or "").strip(),
        home_airport=str(cfg.get("home_airport") or "").strip(),
        enabled_apps=dict(cfg.get("enabled_apps") or {}),
        background_jobs=dict(cfg.get("background_jobs") or {}),
        job_intervals_sec=intervals,
        chef_flux_batch_size=normalize_chef_flux_batch_size(cfg.get("chef_flux_batch_size")),
        chef_flux_gpu_batch_size=normalize_chef_flux_gpu_batch_size(cfg.get("chef_flux_gpu_batch_size")),
        photos_vision_batch_size=normalize_photos_vision_batch_size(cfg.get("photos_vision_batch_size")),
        market_refresh_schedule=MarketRefreshScheduleConfig(**sched),
        registered_apps=[
            RegisteredAppMeta(
                id=a.id,
                name=a.name,
                subtitle=a.subtitle,
                description=a.description,
                default_enabled=a.default_enabled,
            )
            for a in APP_DEFINITIONS
        ],
        registered_jobs=[
            RegisteredJobMeta(
                id=j.id,
                app_id=j.app_id,
                name=j.name,
                description=j.description,
                default_enabled=j.default_enabled,
                requires_local_llm=j.requires_local_llm,
                default_interval_sec=j.default_interval_sec,
                min_interval_sec=j.min_interval_sec,
                max_interval_sec=j.max_interval_sec,
            )
            for j in list_registered_jobs()
        ],
        job_statuses=[BackgroundJobRuntimeStatus(**j) for j in snapshot["jobs"]],
    )


@router.get("/settings", response_model=SystemSettingsResponse)
def read_system_settings():
    conn = get_connection()
    try:
        return _build_response(get_core_settings(conn), conn=conn)
    finally:
        conn.close()


@router.put("/settings", response_model=SystemSettingsResponse)
def update_system_settings(payload: SystemSettingsUpdate):
    conn = get_connection()
    try:
        current = get_core_settings(conn)
        update_dict: Dict = {}

        if payload.clear_gemini_api_key:
            update_dict["gemini_api_key"] = ""
        elif payload.gemini_api_key is not None and payload.gemini_api_key.strip():
            update_dict["gemini_api_key"] = payload.gemini_api_key.strip()

        if payload.gemini_model is not None:
            m_clean = payload.gemini_model.strip()
            if m_clean not in VALID_GEMINI_MODEL_IDS:
                raise HTTPException(status_code=400, detail=f"Unsupported Gemini model '{m_clean}'.")
            update_dict["gemini_model"] = m_clean

        if payload.gemini_live_model is not None:
            lm_clean = payload.gemini_live_model.strip()
            if lm_clean not in VALID_GEMINI_LIVE_MODEL_IDS:
                raise HTTPException(status_code=400, detail=f"Unsupported Gemini Live model '{lm_clean}'.")
            update_dict["gemini_live_model"] = lm_clean

        if payload.local_llm_enabled is not None:
            update_dict["local_llm_enabled"] = bool(payload.local_llm_enabled)

        if payload.local_llm_url is not None:
            try:
                update_dict["local_llm_url"] = validate_local_llm_url(payload.local_llm_url)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

        if payload.local_llm_model is not None:
            update_dict["local_llm_model"] = payload.local_llm_model.strip()[:200]

        if payload.local_llm_routing is not None:
            rt_clean = payload.local_llm_routing.strip().lower()
            if rt_clean not in VALID_LOCAL_LLM_ROUTING:
                raise HTTPException(status_code=400, detail=f"Unsupported local LLM routing mode '{rt_clean}'.")
            update_dict["local_llm_routing"] = rt_clean

        valid_app_ids = {a.id for a in APP_DEFINITIONS}
        valid_llm_app_ids = valid_app_ids | {"metis"}
        if payload.local_llm_app_routes is not None:
            cleaned_routes: Dict[str, str] = {}
            for app_id, route_val in payload.local_llm_app_routes.items():
                if app_id not in valid_llm_app_ids:
                    continue
                rv_clean = str(route_val or "inherit").strip().lower()
                if rv_clean not in VALID_LOCAL_APP_ROUTES:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Unsupported per-app LLM route '{rv_clean}' for '{app_id}'.",
                    )
                if rv_clean != "inherit":
                    cleaned_routes[app_id] = rv_clean
            update_dict["local_llm_app_routes"] = cleaned_routes

        if payload.clear_tmdb_api_key:
            update_dict["tmdb_api_key"] = ""
        elif payload.tmdb_api_key is not None and payload.tmdb_api_key.strip():
            update_dict["tmdb_api_key"] = payload.tmdb_api_key.strip()

        if payload.clear_google_places_api_key:
            update_dict["google_places_api_key"] = ""
        elif payload.google_places_api_key is not None and payload.google_places_api_key.strip():
            update_dict["google_places_api_key"] = payload.google_places_api_key.strip()

        if payload.clear_ticketmaster_api_key:
            update_dict["ticketmaster_api_key"] = ""
        elif payload.ticketmaster_api_key is not None and payload.ticketmaster_api_key.strip():
            update_dict["ticketmaster_api_key"] = payload.ticketmaster_api_key.strip()

        if payload.home_city is not None:
            update_dict["home_city"] = payload.home_city.strip()[:80]
        if payload.home_airport is not None:
            update_dict["home_airport"] = payload.home_airport.strip().upper()[:4]

        valid_app_ids = {a.id for a in APP_DEFINITIONS}
        if payload.enabled_apps is not None:
            merged_apps = dict(current.get("enabled_apps") or {})
            for app_id, enabled in payload.enabled_apps.items():
                if app_id in valid_app_ids:
                    merged_apps[app_id] = bool(enabled)
            if not any(merged_apps.get(a.id, True) for a in APP_DEFINITIONS):
                raise HTTPException(status_code=400, detail="At least one app must remain enabled.")
            update_dict["enabled_apps"] = merged_apps

        valid_job_ids = {j.id for j in list_registered_jobs()}
        if payload.background_jobs is not None:
            merged_jobs = dict(current.get("background_jobs") or {})
            for job_id, enabled in payload.background_jobs.items():
                if job_id in valid_job_ids:
                    merged_jobs[job_id] = bool(enabled)
            update_dict["background_jobs"] = merged_jobs

        if payload.job_intervals_sec is not None:
            merged_intervals = dict(current.get("job_intervals_sec") or {})
            for job_id, val in payload.job_intervals_sec.items():
                if job_id in valid_job_ids:
                    merged_intervals[job_id] = val
            update_dict["job_intervals_sec"] = normalize_job_intervals_sec(merged_intervals)

        if payload.chef_flux_batch_size is not None:
            update_dict["chef_flux_batch_size"] = normalize_chef_flux_batch_size(payload.chef_flux_batch_size)
        if payload.chef_flux_gpu_batch_size is not None:
            update_dict["chef_flux_gpu_batch_size"] = normalize_chef_flux_gpu_batch_size(
                payload.chef_flux_gpu_batch_size
            )
        if payload.photos_vision_batch_size is not None:
            update_dict["photos_vision_batch_size"] = normalize_photos_vision_batch_size(
                payload.photos_vision_batch_size
            )

        if payload.market_refresh_schedule is not None:
            sched_patch = payload.market_refresh_schedule.model_dump(exclude_none=True)
            if "mode" in sched_patch and str(sched_patch["mode"]).strip().lower() not in {
                "work_hours",
                "rth_only",
                "always_fast",
            }:
                raise HTTPException(status_code=400, detail=f"Unsupported schedule mode '{sched_patch['mode']}'.")
            if "timezone" in sched_patch and str(sched_patch["timezone"]).strip() not in {
                "America/New_York",
                "local",
            }:
                raise HTTPException(status_code=400, detail=f"Unsupported schedule timezone '{sched_patch['timezone']}'.")
            if "offhours_mode" in sched_patch and str(sched_patch["offhours_mode"]).strip().lower() not in {
                "23x5_crypto",
                "throttled",
                "paused",
            }:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported off-hours mode '{sched_patch['offhours_mode']}'.",
                )
            if "offhours_full_refresh" in sched_patch and str(sched_patch["offhours_full_refresh"]).strip().lower() not in {
                "throttled",
                "paused",
            }:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported off-hours full refresh mode '{sched_patch['offhours_full_refresh']}'.",
                )
            merged_sched = {**(current.get("market_refresh_schedule") or {}), **sched_patch}
            update_dict["market_refresh_schedule"] = normalize_market_refresh_schedule(merged_sched)

        saved = save_core_settings(conn, update_dict)
        notify_scheduler_wakeup()
        return _build_response(saved, conn=conn)
    finally:
        conn.close()


@router.get("/jobs", response_model=BackgroundJobsStatusResponse)
def read_system_jobs():
    conn = get_connection()
    try:
        return BackgroundJobsStatusResponse(**get_jobs_status_snapshot(conn))
    finally:
        conn.close()


@router.post("/jobs/{job_id}/run", response_model=BackgroundJobRunResponse)
def run_system_job_now(job_id: str):
    try:
        res = execute_job_sync(job_id, manual=True)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown background job '{job_id}'.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    snapshot = get_jobs_status_snapshot()
    job_entry = next((j for j in snapshot["jobs"] if j["id"] == job_id), None)
    if job_entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown background job '{job_id}'.")

    status_val = str(res.get("status") or "ok")
    if status_val == "ok":
        msg = job_entry["last_summary"] or "Job completed."
    elif status_val == "error":
        msg = job_entry["last_error"] or str(res.get("error") or "Job failed.")
    else:
        msg = f"Job status: {status_val}"

    return BackgroundJobRunResponse(
        ok=(status_val == "ok"),
        status=status_val,
        message=msg,
        job=BackgroundJobRuntimeStatus(**job_entry),
    )


@router.post("/local-llm/probe", response_model=LocalLlmProbeResponse)
def probe_local_llm_endpoint(payload: LocalLlmProbeRequest):
    conn = get_connection()
    try:
        cfg = get_core_settings(conn)
        target_url = (payload.url if payload.url is not None else cfg.get("local_llm_url") or DEFAULT_LOCAL_LLM_URL)
        target_model = (payload.model if payload.model is not None else cfg.get("local_llm_model") or "")
    finally:
        conn.close()

    try:
        validate_local_llm_url(target_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    result = probe_local_llm(target_url, model=target_model, run_test=bool(payload.run_test))
    return LocalLlmProbeResponse(**result)


_WEATHER_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_WEATHER_TTL_SEC = 600.0
_WEATHER_HEADERS = {"User-Agent": "Credenza/1.0 (DeskCompanion)"}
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


_IP_LOC_CACHE: Optional[Tuple[float, Dict[str, Any]]] = None
_IP_LOC_TTL_SEC = 1800.0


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


@router.get("/weather", response_model=DeskWeatherResponse)
def get_desk_weather_endpoint(
    city: str = Query(default=""),
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    auto_location: bool = Query(default=False),
    force: bool = Query(default=False),
):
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


class DeskAskMessage(BaseModel):
    role: str = "user"
    text: str


class DeskAskRequest(BaseModel):
    question: str
    history: List[DeskAskMessage] = []
    provider: str = "auto"


class DeskAskResponse(BaseModel):
    answer: str
    model_used: str
    provider_used: str


@router.post("/desk-ask", response_model=DeskAskResponse)
def desk_ask_endpoint(payload: DeskAskRequest):
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if len(question) > 2000:
        raise HTTPException(status_code=400, detail="Question exceeds 2000 characters.")

    provider = (payload.provider or "auto").strip().lower()
    if provider not in {"auto", "local", "cloud"}:
        raise HTTPException(status_code=400, detail="Provider must be 'auto', 'local', or 'cloud'.")

    history_lines: List[str] = []
    for msg in (payload.history or [])[-6:]:
        text = (msg.text or "").strip()
        if not text:
            continue
        role_lbl = "Assistant" if (msg.role or "").strip().lower() == "assistant" else "User"
        history_lines.append(f"{role_lbl}: {text[:600]}")

    history_block = "\n".join(history_lines) if history_lines else "(no prior turns)"
    prompt = (
        "You are Credenza Desk AI, a concise, accurate, helpful desktop assistant.\n"
        "Answer clearly in plain text (short paragraphs or crisp bullets, no markdown headings).\n"
        'Respond strictly with JSON in this schema: {"answer": "<your helpful plain-text answer>"}.\n\n'
        f"Recent conversation:\n{history_block}\n\n"
        f"User question:\n{question}"
    )

    conn = get_connection()
    try:
        cfg = get_core_settings(conn)
        local_enabled = bool(cfg.get("local_llm_enabled"))

        parsed: Dict[str, Any]
        model_used: str
        provider_used: str

        if provider == "local":
            parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.3, timeout=60)
            provider_used = "local"
        elif provider == "cloud":
            parsed, model_used = call_gemini_cloud_only_json(conn, prompt, temperature=0.3, timeout=45)
            provider_used = "cloud"
        else:
            if local_enabled:
                try:
                    parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.3, timeout=60)
                    provider_used = "local"
                except Exception:
                    parsed, model_used = call_gemini_cloud_only_json(conn, prompt, temperature=0.3, timeout=45)
                    provider_used = "cloud"
            else:
                parsed, model_used = call_gemini_cloud_only_json(conn, prompt, temperature=0.3, timeout=45)
                provider_used = "cloud"
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Desk AI request failed: {exc}")
    finally:
        conn.close()

    answer = ""
    if isinstance(parsed, dict):
        answer = str(
            parsed.get("answer")
            or parsed.get("response")
            or parsed.get("text")
            or ""
        ).strip()
        if not answer and parsed:
            answer = "\n".join(f"{k}: {v}" for k, v in parsed.items() if v is not None).strip()
    elif parsed is not None:
        answer = str(parsed).strip()

    if not answer:
        answer = "(Model returned an empty answer.)"

    return DeskAskResponse(answer=answer, model_used=model_used, provider_used=provider_used)


class DeskWindowDockRequest(BaseModel):
    title_hint: str = "Credenza Desk Companion"
    monitor: int = 2
    fullscreen: Optional[bool] = True


class DeskWindowDockResponse(BaseModel):
    ok: bool
    message: str
    monitor_count: int = 0
    monitor_index: int = 1
    bounds: Optional[Dict[str, int]] = None
    fullscreen: Optional[bool] = None


def _select_target_monitor(monitors: List[Dict[str, Any]], preferred_monitor: int) -> Tuple[int, Dict[str, Any]]:
    """Order monitors deterministically (Primary = 1, secondaries = 2+) and pick target."""
    if not monitors:
        raise ValueError("No monitors available.")

    ordered = sorted(
        monitors,
        key=lambda m: (0 if m.get("primary") else 1, int(m.get("left", 0)), int(m.get("top", 0))),
    )
    if preferred_monitor == 2 and len(ordered) >= 2:
        secondaries = [m for m in ordered[1:]]
        # Prefer ultrawide companion geometry (e.g. 2560x720 or aspect >= 2.5) if multiple secondaries exist
        for m in secondaries:
            w = max(1, int(m.get("width", 0)))
            h = max(1, int(m.get("height", 0)))
            if (w == 2560 and h == 720) or (w / h >= 2.5):
                idx = ordered.index(m) + 1
                return idx, m
        return 2, ordered[1]

    idx = min(max(int(preferred_monitor), 1), len(ordered))
    return idx, ordered[idx - 1]


def _dock_desk_window_win32(
    title_hint: str,
    monitor: int = 2,
    fullscreen: Optional[bool] = True,
) -> DeskWindowDockResponse:
    """Move a browser popup matching title_hint onto the target Windows monitor and toggle borderless F11."""
    if sys.platform != "win32":
        return DeskWindowDockResponse(
            ok=False,
            message="Native monitor docking is only supported on Windows.",
        )

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    monitors: List[Dict[str, Any]] = []

    def _enum_mon_cb(hmon, _hdc, _lprc, _lparam):
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            monitors.append(
                {
                    "left": int(mi.rcMonitor.left),
                    "top": int(mi.rcMonitor.top),
                    "right": int(mi.rcMonitor.right),
                    "bottom": int(mi.rcMonitor.bottom),
                    "width": int(mi.rcMonitor.right - mi.rcMonitor.left),
                    "height": int(mi.rcMonitor.bottom - mi.rcMonitor.top),
                    "primary": bool(mi.dwFlags & 1),
                }
            )
        return True

    enum_mon_proc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )(_enum_mon_cb)
    user32.EnumDisplayMonitors(0, 0, enum_mon_proc, 0)

    if not monitors:
        return DeskWindowDockResponse(ok=False, message="No Windows display monitors detected.")

    mon_idx, target_mon = _select_target_monitor(monitors, monitor)
    mon_bounds = {
        "left": int(target_mon["left"]),
        "top": int(target_mon["top"]),
        "width": int(target_mon["width"]),
        "height": int(target_mon["height"]),
    }

    needle = title_hint.strip().lower()

    def _find_window() -> Optional[int]:
        matches: List[int] = []

        def _enum_win_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value or ""
            if needle in title.lower():
                matches.append(int(hwnd))
            return True

        enum_win_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(_enum_win_cb)
        user32.EnumWindows(enum_win_proc, 0)
        return matches[0] if matches else None

    hwnd: Optional[int] = None
    for _ in range(12):
        hwnd = _find_window()
        if hwnd is not None:
            break
        time.sleep(0.15)

    if hwnd is None:
        return DeskWindowDockResponse(
            ok=False,
            message=f"Window matching '{title_hint}' not found.",
            monitor_count=len(monitors),
            monitor_index=mon_idx,
            bounds=mon_bounds,
        )

    def _get_rects(h: int) -> Tuple[wintypes.RECT, wintypes.RECT]:
        win_r = wintypes.RECT()
        cli_r = wintypes.RECT()
        user32.GetWindowRect(h, ctypes.byref(win_r))
        user32.GetClientRect(h, ctypes.byref(cli_r))
        return win_r, cli_r

    def _is_on_monitor(win_r: wintypes.RECT, m: Dict[str, Any]) -> bool:
        cx = (win_r.left + win_r.right) // 2
        cy = (win_r.top + win_r.bottom) // 2
        return m["left"] <= cx < m["right"] and m["top"] <= cy < m["bottom"]

    def _is_fullscreen_on_monitor(h: int, m: Dict[str, Any]) -> bool:
        win_r, cli_r = _get_rects(h)
        if not _is_on_monitor(win_r, m):
            return False
        cli_w = cli_r.right - cli_r.left
        cli_h = cli_r.bottom - cli_r.top
        return cli_w >= m["width"] - 6 and cli_h >= m["height"] - 6

    def _is_fullscreen_anywhere(h: int) -> bool:
        win_r, _ = _get_rects(h)
        for m in monitors:
            if _is_fullscreen_on_monitor(h, m):
                return True
        # Also catch single-monitor fallback rect tolerance
        return (win_r.right - win_r.left) >= target_mon["width"] and (win_r.bottom - win_r.top) >= target_mon["height"] and _is_on_monitor(win_r, target_mon)

    def _focus_hwnd(h: int) -> None:
        fg = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        target_tid = user32.GetWindowThreadProcessId(h, None)
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid != cur_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            user32.BringWindowToTop(h)
            user32.SetForegroundWindow(h)
        finally:
            if attached_target and target_tid:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg and fg_tid:
                user32.AttachThreadInput(cur_tid, fg_tid, False)

    def _send_f11(h: int) -> None:
        _focus_hwnd(h)
        time.sleep(0.05)
        user32.keybd_event(0x7A, 0, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(0x7A, 0, 0x0002, 0)

    SW_RESTORE = 9
    SWP_SHOWWINDOW = 0x0040

    def _place_on_target_monitor(h: int) -> None:
        user32.ShowWindow(h, SW_RESTORE)
        user32.SetWindowPos(
            h,
            0,
            mon_bounds["left"],
            mon_bounds["top"],
            mon_bounds["width"],
            mon_bounds["height"],
            SWP_SHOWWINDOW,
        )
        time.sleep(0.12)
        user32.SetWindowPos(
            h,
            0,
            mon_bounds["left"],
            mon_bounds["top"],
            mon_bounds["width"],
            mon_bounds["height"],
            SWP_SHOWWINDOW,
        )

    currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)

    if not currently_fs_target:
        # If currently fullscreen on another monitor, exit F11 before moving across monitors
        if _is_fullscreen_anywhere(hwnd):
            _send_f11(hwnd)
            time.sleep(0.18)
        _place_on_target_monitor(hwnd)
        time.sleep(0.08)

    currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)
    if fullscreen is True and not currently_fs_target:
        _send_f11(hwnd)
        time.sleep(0.18)
        currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)
    elif fullscreen is False and (currently_fs_target or _is_fullscreen_anywhere(hwnd)):
        _send_f11(hwnd)
        time.sleep(0.18)
        _place_on_target_monitor(hwnd)
        currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)

    return DeskWindowDockResponse(
        ok=True,
        message=(
            f"Docked to Monitor {mon_idx} ({mon_bounds['width']}x{mon_bounds['height']})"
            + (" in borderless fullscreen." if currently_fs_target else ".")
        ),
        monitor_count=len(monitors),
        monitor_index=mon_idx,
        bounds=mon_bounds,
        fullscreen=currently_fs_target,
    )


@router.post("/desk-window/dock", response_model=DeskWindowDockResponse)
def desk_window_dock_endpoint(payload: DeskWindowDockRequest):
    title_hint = (payload.title_hint or "").strip()
    if not title_hint:
        raise HTTPException(status_code=400, detail="title_hint cannot be empty.")
    if len(title_hint) > 120:
        raise HTTPException(status_code=400, detail="title_hint exceeds 120 characters.")
    if payload.monitor < 1 or payload.monitor > 8:
        raise HTTPException(status_code=400, detail="monitor must be between 1 and 8.")
    return _dock_desk_window_win32(
        title_hint=title_hint,
        monitor=payload.monitor,
        fullscreen=payload.fullscreen,
    )


class DeskLiveStreamPreset(BaseModel):
    id: str
    title: str
    channel_name: str
    category: str
    handle: str
    url: str
    fallback_channel_id: Optional[str] = None


class DeskLiveStreamResolveRequest(BaseModel):
    preset_id: Optional[str] = None
    url: Optional[str] = None
    force: bool = False


class DeskLiveStreamResolveResponse(BaseModel):
    title: str
    channel_name: str
    embed_url: str
    watch_url: str
    video_id: Optional[str] = None
    channel_id: Optional[str] = None
    is_live: bool = False
    source: str


_DESK_STREAM_CACHE: Dict[str, Tuple[float, DeskLiveStreamResolveResponse]] = {}
_DESK_STREAM_CACHE_TTL_SEC = 900
_YT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
_YT_CANONICAL_VID_RE = re.compile(
    r'<link\s+rel="canonical"\s+href="https?://(?:www\.)?youtube\.com/watch\?v=([A-Za-z0-9_-]{11})"',
    re.IGNORECASE,
)
_YT_WATCH_VID_RE = re.compile(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"')
_YT_EXT_CID_RE = re.compile(r'"(?:externalId|channelId|browseId)"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"')
_YT_TITLE_RE = re.compile(r'<meta\s+property="og:title"\s+content="([^"]+)"', re.IGNORECASE)

DESK_LIVE_STREAM_PRESETS: List[Dict[str, Any]] = [
    # Markets
    {
        "id": "bloomberg",
        "title": "Bloomberg Live",
        "channel_name": "Bloomberg Television",
        "category": "Markets",
        "handle": "@Bloomberg",
        "url": "https://www.youtube.com/channel/UCIALMKvObZNtJ6AmdCLP7Lg",
        "fallback_channel_id": "UCIALMKvObZNtJ6AmdCLP7Lg",
        "keywords": ["live", "bloomberg"],
    },
    {
        "id": "yahoo_finance",
        "title": "Yahoo Finance Live",
        "channel_name": "Yahoo Finance",
        "category": "Markets",
        "handle": "@YahooFinance",
        "url": "https://www.youtube.com/@YahooFinance/live",
        "fallback_channel_id": None,
        "keywords": ["live", "yahoo finance", "market"],
    },
    {
        "id": "cnbc",
        "title": "CNBC Television",
        "channel_name": "CNBC",
        "category": "Markets",
        "handle": "@CNBCtelevision",
        "url": "https://www.youtube.com/channel/UCrp_UI8XtuYfpiqluWLD7Lw",
        "fallback_channel_id": "UCrp_UI8XtuYfpiqluWLD7Lw",
        "keywords": ["live", "cnbc"],
    },
    {
        "id": "schwab",
        "title": "Schwab Network",
        "channel_name": "Schwab Network",
        "category": "Markets",
        "handle": "@SchwabNetwork",
        "url": "https://www.youtube.com/channel/UCqoSrYgusd8ZddtMoWhjHYA",
        "fallback_channel_id": "UCqoSrYgusd8ZddtMoWhjHYA",
        "keywords": ["live", "schwab"],
    },
    # News
    {
        "id": "al_jazeera",
        "title": "Al Jazeera English",
        "channel_name": "Al Jazeera English",
        "category": "News",
        "handle": "@aljazeeraenglish",
        "url": "https://www.youtube.com/channel/UCNye-wNBqNL5ZzHSJj3l8Bg",
        "fallback_channel_id": "UCNye-wNBqNL5ZzHSJj3l8Bg",
        "keywords": ["live", "al jazeera"],
    },
    {
        "id": "dw_news",
        "title": "DW News",
        "channel_name": "DW News",
        "category": "News",
        "handle": "@dwnews",
        "url": "https://www.youtube.com/channel/UCknLrEdhRCp1aegoMqRaCZg",
        "fallback_channel_id": "UCknLrEdhRCp1aegoMqRaCZg",
        "keywords": ["live", "dw news"],
    },
    {
        "id": "abc_news",
        "title": "ABC News Live",
        "channel_name": "ABC News",
        "category": "News",
        "handle": "@ABCNews",
        "url": "https://www.youtube.com/channel/UCBi2mrWuNuyYy4gbM6fU18Q",
        "fallback_channel_id": "UCBi2mrWuNuyYy4gbM6fU18Q",
        "keywords": ["live", "abc news"],
    },
    {
        "id": "sky_news",
        "title": "Sky News Live",
        "channel_name": "Sky News",
        "category": "News",
        "handle": "@SkyNews",
        "url": "https://www.youtube.com/channel/UCoMdktPbSTixAyNGwb-UYkQ",
        "fallback_channel_id": "UCoMdktPbSTixAyNGwb-UYkQ",
        "keywords": ["live", "sky news"],
    },
    # Cams
    {
        "id": "aquarium",
        "title": "Monterey Bay Aquarium",
        "channel_name": "Monterey Bay Aquarium",
        "category": "Cams",
        "handle": "@montereybayaquarium",
        "url": "https://www.youtube.com/@montereybayaquarium/streams",
        "fallback_channel_id": None,
        "keywords": ["jelly", "open sea", "kelp", "otter", "bay", "live cam"],
    },
    {
        "id": "shibuya",
        "title": "Shibuya Crossing Live",
        "channel_name": "Tokyo Shibuya 24/7 Cam",
        "category": "Cams",
        "handle": "@ANNnewsCH",
        "url": "https://www.youtube.com/@ANNnewsCH/streams",
        "fallback_channel_id": None,
        "keywords": ["shibuya", "渋谷", "scramble", "スクランブル"],
    },
    {
        "id": "times_square",
        "title": "Times Square NYC 4K",
        "channel_name": "EarthCam Live",
        "category": "Cams",
        "handle": "@earthcam",
        "url": "https://www.youtube.com/@earthcam/streams",
        "fallback_channel_id": None,
        "keywords": ["times square"],
    },
    # Music
    {
        "id": "jazz_cafe",
        "title": "Jazz & Coffee Shop BGM",
        "channel_name": "Cafe Music BGM",
        "category": "Music",
        "handle": "@cafemusicbgmchannel",
        "url": "https://www.youtube.com/@cafemusicbgmchannel/streams",
        "fallback_channel_id": None,
        "keywords": ["jazz", "coffee", "cafe", "bossa", "live"],
    },
    {
        "id": "lofi_girl",
        "title": "Lofi Girl Radio",
        "channel_name": "Lofi Girl",
        "category": "Music",
        "handle": "@LofiGirl",
        "url": "https://www.youtube.com/channel/UCSJ4gkVC6NrvII8umztf0Ow",
        "fallback_channel_id": "UCSJ4gkVC6NrvII8umztf0Ow",
        "keywords": ["lofi", "relax", "study"],
    },
]


def _extract_yt_initial_data(html_text: str) -> Optional[Dict[str, Any]]:
    for marker in ("var ytInitialData = ", "window[\"ytInitialData\"] = ", "ytInitialData = "):
        idx = html_text.find(marker)
        if idx < 0:
            continue
        start = html_text.find("{", idx + len(marker))
        if start < 0:
            continue
        depth = 0
        in_str = False
        esc = False
        for pos in range(start, min(len(html_text), start + 3_500_000)):
            ch = html_text[pos]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(html_text[start : pos + 1])
                        except json.JSONDecodeError:
                            break
    return None


def _collect_yt_stream_candidates(node: Any, out: List[Dict[str, Any]]) -> None:
    if isinstance(node, dict):
        for key in ("videoRenderer", "gridVideoRenderer"):
            vr = node.get(key)
            if isinstance(vr, dict) and vr.get("videoId"):
                vid = str(vr["videoId"])
                if not re.match(r"^[A-Za-z0-9_-]{11}$", vid):
                    continue
                title_obj = vr.get("title") or {}
                title_text = ""
                if isinstance(title_obj, dict):
                    if isinstance(title_obj.get("simpleText"), str):
                        title_text = title_obj["simpleText"]
                    elif isinstance(title_obj.get("runs"), list):
                        title_text = "".join(
                            str(r.get("text", "")) for r in title_obj["runs"] if isinstance(r, dict)
                        )
                blob = json.dumps(vr).lower()
                is_live = (
                    "badge_style_type_live_now" in blob
                    or '"style": "live"' in blob
                    or '"style":"live"' in blob
                    or "watching" in blob
                )
                out.append({"video_id": vid, "title": title_text.strip(), "is_live": is_live})
        for val in node.values():
            if isinstance(val, (dict, list)):
                _collect_yt_stream_candidates(val, out)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                _collect_yt_stream_candidates(item, out)


def _extract_yt_base_url(raw_url_or_handle: str) -> Tuple[str, Optional[str]]:
    raw = (raw_url_or_handle or "").strip()
    if raw.startswith("@"):
        return f"https://www.youtube.com/{raw}", None
    safe = validate_outbound_url(raw, allowed_hosts={"youtube.com", "youtu.be"}, allow_subdomains=True)
    parsed = urlparse(safe)
    path = parsed.path or ""
    cid_match = re.search(r"/channel/(UC[A-Za-z0-9_-]{20,})", path)
    if cid_match:
        cid = cid_match.group(1)
        return f"https://www.youtube.com/channel/{cid}", cid
    handle_match = re.search(r"/@([A-Za-z0-9._-]+)", path)
    if handle_match:
        return f"https://www.youtube.com/@{handle_match.group(1)}", None
    c_match = re.search(r"^/(?:c|user)/([^/]+)", path)
    if c_match:
        return f"https://www.youtube.com/{c_match.group(1)}", None
    base_seg = path.strip("/").split("/")[0]
    if base_seg and base_seg not in ("watch", "embed", "live", "shorts", "playlist"):
        return f"https://www.youtube.com/{base_seg}", None
    return f"https://www.youtube.com{path.rstrip('/')}", None


def _resolve_youtube_live_stream(
    handle_or_url: str,
    *,
    keywords: Optional[List[str]] = None,
    fallback_channel_id: Optional[str] = None,
    fallback_title: str = "YouTube Live Stream",
    fallback_channel: str = "YouTube",
    source_tag: str = "resolved",
    force: bool = False,
) -> DeskLiveStreamResolveResponse:
    kw_list = [k.strip().lower() for k in (keywords or []) if k and k.strip()]
    cache_key = f"{handle_or_url.strip().lower()}|{'|'.join(kw_list)}"
    now = time.time()
    if not force:
        cached = _DESK_STREAM_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _DESK_STREAM_CACHE_TTL_SEC:
            return cached[1]

    base_url, extracted_cid = _extract_yt_base_url(handle_or_url)
    channel_id = extracted_cid or fallback_channel_id
    video_id: Optional[str] = None
    resolved_title = fallback_title
    is_live = False

    def _safe_get(target: str) -> Optional[str]:
        validated = validate_outbound_url(target, allowed_hosts={"youtube.com", "youtu.be"}, allow_subdomains=True)
        try:
            resp = requests.get(validated, headers=_YT_HEADERS, timeout=10)
            if resp.status_code == 200 and resp.text:
                return resp.text
        except requests.RequestException:
            return None
        return None

    # 1. Check /streams first when multi-cam keywords are specified (picks exact stream out of multiple live feeds)
    if kw_list:
        streams_html = _safe_get(f"{base_url}/streams")
        if streams_html:
            if not channel_id:
                m_cid = _YT_EXT_CID_RE.search(streams_html)
                if m_cid:
                    channel_id = m_cid.group(1)
            yt_data = _extract_yt_initial_data(streams_html)
            candidates: List[Dict[str, Any]] = []
            if yt_data:
                _collect_yt_stream_candidates(yt_data, candidates)
            if candidates:
                best: Optional[Dict[str, Any]] = None
                best_score = -1
                for idx_c, cand in enumerate(candidates):
                    t_low = cand["title"].lower()
                    kw_hit = any(k in t_low for k in kw_list)
                    score = (4 if cand["is_live"] else 0) + (2 if kw_hit else 0)
                    if score > best_score:
                        best_score = score
                        best = cand
                    elif score == best_score and best is None:
                        best = cand
                    if idx_c == 0 and best is None:
                        best = cand
                if best and (best["is_live"] or any(k in best["title"].lower() for k in kw_list)):
                    video_id = best["video_id"]
                    if best["title"]:
                        resolved_title = best["title"]
                    is_live = bool(best["is_live"])

    # 2. Fallback or single-stream check via /live canonical watch URL
    if not video_id:
        live_html = _safe_get(f"{base_url}/live")
        if live_html:
            if not channel_id:
                m_cid = _YT_EXT_CID_RE.search(live_html)
                if m_cid:
                    channel_id = m_cid.group(1)
            m_canon = _YT_CANONICAL_VID_RE.search(live_html)
            if m_canon:
                video_id = m_canon.group(1)
                is_live = True
            else:
                m_vid = _YT_WATCH_VID_RE.search(live_html)
                if m_vid and '"islivenow":true' in live_html.lower():
                    video_id = m_vid.group(1)
                    is_live = True
            m_title = _YT_TITLE_RE.search(live_html)
            if m_title and fallback_title == "YouTube Live Stream":
                resolved_title = m_title.group(1).strip()

    if video_id:
        result = DeskLiveStreamResolveResponse(
            title=resolved_title,
            channel_name=fallback_channel,
            embed_url=f"https://www.youtube.com/embed/{video_id}?autoplay=1&rel=0&modestbranding=1",
            watch_url=f"https://www.youtube.com/watch?v={video_id}",
            video_id=video_id,
            channel_id=channel_id,
            is_live=is_live,
            source=source_tag,
        )
        _DESK_STREAM_CACHE[cache_key] = (now, result)
        return result

    if channel_id:
        result = DeskLiveStreamResolveResponse(
            title=resolved_title,
            channel_name=fallback_channel,
            embed_url=f"https://www.youtube.com/embed/live_stream?channel={channel_id}&autoplay=1",
            watch_url=f"https://www.youtube.com/channel/{channel_id}/live",
            video_id=None,
            channel_id=channel_id,
            is_live=True,
            source=source_tag,
        )
        _DESK_STREAM_CACHE[cache_key] = (now, result)
        return result

    raise HTTPException(
        status_code=502,
        detail=f"Could not find an active YouTube live stream for '{fallback_title}'.",
    )


@router.get("/desk-streams/presets", response_model=List[DeskLiveStreamPreset])
def desk_streams_presets_endpoint():
    return [
        DeskLiveStreamPreset(
            id=p["id"],
            title=p["title"],
            channel_name=p["channel_name"],
            category=p["category"],
            handle=p["handle"],
            url=p["url"],
            fallback_channel_id=p.get("fallback_channel_id"),
        )
        for p in DESK_LIVE_STREAM_PRESETS
    ]


@router.post("/desk-streams/resolve", response_model=DeskLiveStreamResolveResponse)
def desk_streams_resolve_endpoint(payload: DeskLiveStreamResolveRequest):
    preset_id = (payload.preset_id or "").strip().lower()
    raw_url = (payload.url or "").strip()

    if preset_id:
        preset = next((p for p in DESK_LIVE_STREAM_PRESETS if p["id"] == preset_id), None)
        if not preset:
            raise HTTPException(status_code=404, detail=f"Unknown live stream preset '{preset_id}'.")
        return _resolve_youtube_live_stream(
            preset["handle"],
            keywords=preset.get("keywords"),
            fallback_channel_id=preset.get("fallback_channel_id"),
            fallback_title=preset["title"],
            fallback_channel=preset["channel_name"],
            source_tag=preset["category"],
            force=payload.force,
        )

    if not raw_url:
        raise HTTPException(status_code=400, detail="Either preset_id or url is required.")

    try:
        return _resolve_youtube_live_stream(
            raw_url,
            fallback_title=raw_url,
            fallback_channel="YouTube Live",
            source_tag="Live URL",
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ServerActionRequest(BaseModel):
    action: str  # "restart" | "rebuild" | "stop"
    force: bool = False


class SchedulerControlRequest(BaseModel):
    action: str  # "start" | "stop"


@router.get("/server/status")
def server_status_endpoint(request: Request):
    port = request.url.port or 8080
    return get_server_status(port=int(port))


@router.get("/server/logs")
def server_logs_endpoint(lines: int = Query(default=80, ge=10, le=300)):
    return read_server_logs(tail_lines=lines)


@router.post("/server/action")
def server_action_endpoint(payload: ServerActionRequest, request: Request):
    port = request.url.port or 8080
    try:
        return trigger_server_action(payload.action, port=int(port), force=bool(payload.force))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/server/scheduler")
async def server_scheduler_control_endpoint(payload: SchedulerControlRequest):
    try:
        return await control_background_engine(payload.action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

