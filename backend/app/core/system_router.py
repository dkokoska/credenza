import json
from typing import Any, Dict, List, Optional

import requests  # noqa: F401 - retained for test monkeypatching of requests.get
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel

from .alpha_lock import is_alpha_unlocked_in_context
from .database import (
    DEFAULT_CHEF_FLUX_BATCH_SIZE,
    DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE,
    DEFAULT_MARKET_REFRESH_SCHEDULE,
    DEFAULT_PHOTOS_VISION_BATCH_SIZE,
    DEFAULT_UI_THEME,
    get_connection,
    get_core_settings,
    normalize_chef_flux_batch_size,
    normalize_chef_flux_gpu_batch_size,
    normalize_job_intervals_sec,
    normalize_market_refresh_schedule,
    normalize_photos_vision_batch_size,
    normalize_ui_theme,
    save_core_settings,
)
from .desk_streams import (
    _DESK_STREAM_CACHE,
    DeskLiveStreamPreset,
    DeskLiveStreamResolveRequest,
    DeskLiveStreamResolveResponse,
    list_desk_stream_presets,
    resolve_desk_stream,
)
from .desk_weather import (
    _WEATHER_CACHE,
    DeskWeatherResponse,
    get_desk_weather,
)
from .desk_window import (
    DeskWindowDockRequest,
    DeskWindowDockResponse,
    _dock_desk_window_win32,
    _select_target_monitor,
)
from .llm import (
    AVAILABLE_GEMINI_LIVE_MODELS,
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_LIVE_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_LOCAL_LLM_URL,
    DEPRECATED_GEMINI_MODEL_ALIASES,
    VALID_GEMINI_LIVE_MODEL_IDS,
    VALID_GEMINI_MODEL_IDS,
    VALID_LOCAL_APP_ROUTES,
    VALID_LOCAL_LLM_ROUTING,
    probe_local_llm,
)
from .registry import list_active_app_definitions, list_registered_jobs
from .runtime_scope import (
    get_active_app_scope,
    get_suite_display_name,
    is_alpha_standalone,
    is_briefcase_standalone,
)
from .scheduler import execute_job_sync, get_jobs_status_snapshot, notify_scheduler_wakeup
from .server_control import (
    control_background_engine,
    get_server_status,
    read_server_logs,
    trigger_server_action,
)
from .url_safety import validate_local_llm_url


class RegisteredAppMeta(BaseModel):
    id: str
    name: str
    subtitle: str
    description: str
    category: str = "home"
    default_enabled: bool = True


class RegisteredJobMeta(BaseModel):
    id: str
    app_id: str
    name: str
    description: str
    lane: str = "fast"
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
    lane: str = "fast"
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
    batch_gpu_lane_paused: bool = False
    active_batch_gpu_job: Optional[str] = None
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
    nps_api_key: str = ""
    nps_api_key_configured: bool = False
    nps_api_key_masked: str = ""
    firecrawl_api_key: str = ""
    firecrawl_api_key_configured: bool = False
    firecrawl_api_key_masked: str = ""
    finnhub_api_key: str = ""
    finnhub_api_key_configured: bool = False
    finnhub_api_key_masked: str = ""
    home_city: str = ""
    home_airport: str = ""
    ui_theme: str = DEFAULT_UI_THEME
    enabled_apps: Dict[str, bool]
    background_jobs: Dict[str, bool]
    job_intervals_sec: Dict[str, int] = {}
    chef_flux_batch_size: int = DEFAULT_CHEF_FLUX_BATCH_SIZE
    chef_flux_gpu_batch_size: int = DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE
    photos_vision_batch_size: int = DEFAULT_PHOTOS_VISION_BATCH_SIZE
    batch_gpu_lane_paused: bool = False
    market_refresh_schedule: MarketRefreshScheduleConfig = MarketRefreshScheduleConfig()
    standalone_app: Optional[str] = None
    app_name: str = "Credenza"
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
    nps_api_key: Optional[str] = None
    clear_nps_api_key: bool = False
    firecrawl_api_key: Optional[str] = None
    clear_firecrawl_api_key: bool = False
    finnhub_api_key: Optional[str] = None
    clear_finnhub_api_key: bool = False
    home_city: Optional[str] = None
    home_airport: Optional[str] = None
    ui_theme: Optional[str] = None
    enabled_apps: Optional[Dict[str, bool]] = None
    background_jobs: Optional[Dict[str, bool]] = None
    job_intervals_sec: Optional[Dict[str, int]] = None
    chef_flux_batch_size: Optional[int] = None
    chef_flux_gpu_batch_size: Optional[int] = None
    photos_vision_batch_size: Optional[int] = None
    batch_gpu_lane_paused: Optional[bool] = None
    market_refresh_schedule: Optional[MarketRefreshScheduleUpdate] = None


router = APIRouter(prefix="/api/system", tags=["system"])

def _require_suite_briefing():
    if is_alpha_standalone() or is_briefcase_standalone():
        raise HTTPException(
            status_code=404,
            detail="Daily Briefing is not available in standalone mode.",
        )
    from . import daily_briefing as _db_mod
    from . import great_reads as _gr_mod

    return _db_mod, _gr_mod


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
    raw_nps = str(cfg.get("nps_api_key") or "").strip()
    raw_firecrawl = str(cfg.get("firecrawl_api_key") or "").strip()
    raw_finnhub = str(cfg.get("finnhub_api_key") or "").strip()
    if not raw_finnhub:
        try:
            from ..apps.stocks.finnhub import resolve_finnhub_api_key

            raw_finnhub = resolve_finnhub_api_key()
        except Exception:
            raw_finnhub = ""
    raw_model = str(cfg.get("gemini_model") or "").strip()
    raw_model = DEPRECATED_GEMINI_MODEL_ALIASES.get(raw_model, raw_model)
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
        nps_api_key="",
        nps_api_key_configured=bool(raw_nps),
        nps_api_key_masked=_mask_api_key(raw_nps),
        firecrawl_api_key="",
        firecrawl_api_key_configured=bool(raw_firecrawl),
        firecrawl_api_key_masked=_mask_api_key(raw_firecrawl),
        finnhub_api_key="",
        finnhub_api_key_configured=bool(raw_finnhub),
        finnhub_api_key_masked=_mask_api_key(raw_finnhub),
        home_city=str(cfg.get("home_city") or "").strip(),
        home_airport=str(cfg.get("home_airport") or "").strip(),
        ui_theme=normalize_ui_theme(cfg.get("ui_theme")),
        enabled_apps=dict(cfg.get("enabled_apps") or {}),
        background_jobs=dict(cfg.get("background_jobs") or {}),
        job_intervals_sec=intervals,
        chef_flux_batch_size=normalize_chef_flux_batch_size(cfg.get("chef_flux_batch_size")),
        chef_flux_gpu_batch_size=normalize_chef_flux_gpu_batch_size(cfg.get("chef_flux_gpu_batch_size")),
        photos_vision_batch_size=normalize_photos_vision_batch_size(cfg.get("photos_vision_batch_size")),
        batch_gpu_lane_paused=bool(cfg.get("batch_gpu_lane_paused", False)),
        market_refresh_schedule=MarketRefreshScheduleConfig(**sched),
        standalone_app=get_active_app_scope(),
        app_name=get_suite_display_name(),
        registered_apps=[
            RegisteredAppMeta(
                id=a.id,
                name=a.name,
                subtitle=a.subtitle,
                description=a.description,
                category=a.category,
                default_enabled=a.default_enabled,
            )
            for a in list_active_app_definitions()
        ],
        registered_jobs=[
            RegisteredJobMeta(
                id=j.id,
                app_id=j.app_id,
                name=j.name,
                description=j.description,
                lane=j.lane,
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

        valid_app_ids = {a.id for a in list_active_app_definitions()}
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

        if payload.clear_nps_api_key:
            update_dict["nps_api_key"] = ""
        elif payload.nps_api_key is not None and payload.nps_api_key.strip():
            update_dict["nps_api_key"] = payload.nps_api_key.strip()

        if payload.clear_firecrawl_api_key:
            update_dict["firecrawl_api_key"] = ""
        elif payload.firecrawl_api_key is not None and payload.firecrawl_api_key.strip():
            update_dict["firecrawl_api_key"] = payload.firecrawl_api_key.strip()

        finnhub_sync_val: Optional[str] = None
        if payload.clear_finnhub_api_key:
            update_dict["finnhub_api_key"] = ""
            finnhub_sync_val = ""
        elif payload.finnhub_api_key is not None and payload.finnhub_api_key.strip():
            update_dict["finnhub_api_key"] = payload.finnhub_api_key.strip()
            finnhub_sync_val = update_dict["finnhub_api_key"]
        if finnhub_sync_val is not None:
            try:
                from ..apps.stocks.finnhub import sync_finnhub_key_to_alpha_db

                sync_finnhub_key_to_alpha_db(finnhub_sync_val)
            except Exception:
                pass

        if payload.home_city is not None:
            update_dict["home_city"] = payload.home_city.strip()[:80]
        if payload.home_airport is not None:
            update_dict["home_airport"] = payload.home_airport.strip().upper()[:4]
        if payload.ui_theme is not None:
            update_dict["ui_theme"] = normalize_ui_theme(payload.ui_theme)

        valid_app_ids = {a.id for a in list_active_app_definitions()}
        if payload.enabled_apps is not None:
            merged_apps = dict(current.get("enabled_apps") or {})
            for app_id, enabled in payload.enabled_apps.items():
                if app_id in valid_app_ids:
                    merged_apps[app_id] = bool(enabled)
            if not any(merged_apps.get(a.id, True) for a in list_active_app_definitions()):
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
        if payload.batch_gpu_lane_paused is not None:
            update_dict["batch_gpu_lane_paused"] = bool(payload.batch_gpu_lane_paused)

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
    elif status_val == "deferred":
        msg = str(res.get("message") or job_entry.get("last_summary") or "Job deferred (lane or Local LLM busy).")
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


@router.get("/weather", response_model=DeskWeatherResponse)
def get_desk_weather_endpoint(
    city: str = Query(default=""),
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    auto_location: bool = Query(default=False),
    force: bool = Query(default=False),
):
    return get_desk_weather(
        city=city,
        lat=lat,
        lon=lon,
        auto_location=auto_location,
        force=force,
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


@router.get("/desk-streams/presets", response_model=List[DeskLiveStreamPreset])
def desk_streams_presets_endpoint():
    return list_desk_stream_presets()


@router.post("/desk-streams/resolve", response_model=DeskLiveStreamResolveResponse)
def desk_streams_resolve_endpoint(payload: DeskLiveStreamResolveRequest):
    return resolve_desk_stream(payload)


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


@router.get("/daily-briefing")
def get_daily_briefing_endpoint(
    live_sports: bool = Query(default=False),
    force: bool = Query(default=False),
):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        alpha_unlocked = is_alpha_unlocked_in_context()
        return _db_mod.build_daily_briefing(
            conn,
            alpha_unlocked=alpha_unlocked,
            include_live_sports=bool(live_sports),
            force=bool(force),
        )
    finally:
        conn.close()


@router.get("/daily-briefing/great-reads")
def get_daily_briefing_great_reads_endpoint(force: bool = Query(default=False)):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        today_et = _db_mod._eastern_now().strftime("%Y-%m-%d")
        res = _gr_mod.refresh_great_reads(conn, today_et=today_et, force=bool(force))
        _db_mod.invalidate_daily_briefing_cache()
        return res
    finally:
        conn.close()


@router.post("/daily-briefing/great-reads/cycle")
def cycle_daily_briefing_great_reads_endpoint():
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        today_et = _db_mod._eastern_now().strftime("%Y-%m-%d")
        res = _gr_mod.cycle_great_read(conn, today_et=today_et)
        _db_mod.invalidate_daily_briefing_cache()
        return res
    finally:
        conn.close()


class GreatReadTldrRequest(BaseModel):
    url: str
    title: str = ""
    force: bool = False


class GreatReadBookmarkRequest(BaseModel):
    article: Dict[str, Any]
    saved: Optional[bool] = None


class GreatReadStateRequest(BaseModel):
    article_id: str
    action: str  # "read" | "unread" | "hide" | "unhide"


@router.post("/daily-briefing/great-reads/bookmark")
def toggle_daily_briefing_great_read_bookmark_endpoint(body: GreatReadBookmarkRequest):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        today_et = _db_mod._eastern_now().strftime("%Y-%m-%d")
        res = _gr_mod.toggle_great_read_bookmark(
            conn,
            article=body.article,
            saved=body.saved,
            today_et=today_et,
        )
        _db_mod.invalidate_daily_briefing_cache()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/daily-briefing/great-reads/state")
def update_daily_briefing_great_read_state_endpoint(body: GreatReadStateRequest):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        today_et = _db_mod._eastern_now().strftime("%Y-%m-%d")
        res = _gr_mod.mark_great_read_state(
            conn,
            article_id=body.article_id,
            action=body.action,
            today_et=today_et,
        )
        _db_mod.invalidate_daily_briefing_cache()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/daily-briefing/great-reads/reader")
def get_daily_briefing_great_read_reader_endpoint(
    url: str = Query(..., min_length=8),
    force: bool = Query(default=False),
):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        return _gr_mod.fetch_great_read_reader_view(conn, url=url, force=bool(force))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Could not fetch article: {exc}")
    finally:
        conn.close()


@router.post("/daily-briefing/great-reads/tldr")
def generate_daily_briefing_great_read_tldr_endpoint(body: GreatReadTldrRequest):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        return _gr_mod.summarize_great_read_tldr(
            conn,
            url=body.url,
            title=body.title,
            force=bool(body.force),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Could not fetch article: {exc}")
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    finally:
        conn.close()


@router.post("/daily-briefing/telegram")
def push_daily_briefing_telegram_endpoint(live_sports: bool = Query(default=True)):
    _db_mod, _gr_mod = _require_suite_briefing()
    from .metis_telegram import send_telegram_push

    conn = get_connection()
    try:
        alpha_unlocked = is_alpha_unlocked_in_context()
        payload = _db_mod.build_daily_briefing(
            conn,
            alpha_unlocked=alpha_unlocked,
            include_live_sports=bool(live_sports),
        )
        text = _db_mod.format_daily_briefing_telegram(payload)
        res = send_telegram_push(conn, text)
        return {
            "ok": bool(res.get("ok")),
            "skipped": str(res.get("skipped") or ""),
            "sent_chunks": int(res.get("sent_chunks") or 0),
            "preview": text,
        }
    finally:
        conn.close()


@router.post("/daily-briefing/editors-note")
def generate_daily_briefing_editors_note_endpoint(
    force: bool = Query(default=False),
    live_sports: bool = Query(default=False),
    provider: str = Query(default="auto"),
):
    _db_mod, _gr_mod = _require_suite_briefing()
    prov = (provider or "auto").strip().lower()
    if prov not in {"auto", "local", "cloud"}:
        raise HTTPException(status_code=400, detail="Provider must be 'auto', 'local', or 'cloud'.")

    conn = get_connection()
    try:
        alpha_unlocked = is_alpha_unlocked_in_context()
        return _db_mod.generate_editors_note(
            conn,
            alpha_unlocked=alpha_unlocked,
            force=bool(force),
            include_live_sports=bool(live_sports),
            provider=prov,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Editor's Note generation failed: {exc}")
    finally:
        conn.close()


class DailyBriefingPhotoActionRequest(BaseModel):
    photo_id: int
    action: str = "skip"


@router.post("/daily-briefing/photo/action")
def daily_briefing_photo_action_endpoint(payload: DailyBriefingPhotoActionRequest):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        return _db_mod.act_on_daily_briefing_photo(
            conn,
            photo_id=int(payload.photo_id),
            action=str(payload.action or "skip").strip().lower(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/daily-briefing/spoken-script")
def get_daily_briefing_spoken_script_endpoint(live_sports: bool = Query(default=False)):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        alpha_unlocked = is_alpha_unlocked_in_context()
        snapshot = _db_mod.build_daily_briefing(
            conn,
            alpha_unlocked=alpha_unlocked,
            include_live_sports=bool(live_sports),
        )
        return {
            "date_et": str(snapshot["meta"]["date_et"]),
            "alpha_locked": bool(snapshot["meta"]["alpha_locked"]),
            "script": _db_mod.build_briefing_spoken_script(snapshot),
        }
    finally:
        conn.close()


@router.post("/daily-briefing/audio")
def generate_daily_briefing_audio_endpoint(
    voice: str = Query(default="Charon"),
    force: bool = Query(default=False),
    live_sports: bool = Query(default=False),
):
    _db_mod, _gr_mod = _require_suite_briefing()
    conn = get_connection()
    try:
        alpha_unlocked = is_alpha_unlocked_in_context()
        res = _db_mod.synthesize_daily_briefing_audio(
            conn,
            alpha_unlocked=alpha_unlocked,
            voice=voice,
            force=bool(force),
            include_live_sports=bool(live_sports),
        )
        return Response(
            content=res["wav_bytes"],
            media_type="audio/wav",
            headers={
                "X-Audio-Model": str(res["model"]),
                "X-Audio-Voice": str(res["voice"]),
                "X-Audio-Cached": "true" if res["cached"] else "false",
                "Cache-Control": "no-store",
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Morning briefing TTS failed: {exc}")
    finally:
        conn.close()


class FirecrawlTestRequest(BaseModel):
    api_key: Optional[str] = None


class FirecrawlScrapeRequest(BaseModel):
    url: str
    force: bool = False


@router.get("/firecrawl/status")
def get_firecrawl_status_endpoint(check_live: bool = Query(default=False)):
    from .firecrawl_client import (
        get_firecrawl_cache_stats,
        get_firecrawl_credit_usage,
        resolve_firecrawl_api_key,
    )

    conn = get_connection()
    try:
        key = resolve_firecrawl_api_key(conn)
        cache_stats = get_firecrawl_cache_stats(conn)
        if not check_live or not key:
            return {
                "configured": bool(key),
                "masked": _mask_api_key(key),
                "ok": None,
                "remaining_credits": None,
                "plan_credits": None,
                "billing_period_start": None,
                "billing_period_end": None,
                "cached_urls": cache_stats["cached_urls"],
                "error": "",
            }
        usage = get_firecrawl_credit_usage(conn)
        usage["masked"] = _mask_api_key(key)
        return usage
    finally:
        conn.close()


@router.post("/firecrawl/test")
def test_firecrawl_endpoint(payload: FirecrawlTestRequest):
    from .firecrawl_client import get_firecrawl_credit_usage

    conn = get_connection()
    try:
        return get_firecrawl_credit_usage(conn, api_key_override=payload.api_key)
    finally:
        conn.close()


@router.post("/firecrawl/scrape")
def scrape_url_endpoint(payload: FirecrawlScrapeRequest):
    from .firecrawl_client import deep_read_url

    conn = get_connection()
    try:
        res = deep_read_url(conn, payload.url, force=bool(payload.force))
        return {
            "url": res["url"],
            "title": res["title"],
            "description": res["description"],
            "markdown": res["markdown"],
            "source": res["source"],
            "cached": res["cached"],
            "credits_used": res["credits_used"],
            "fetched_at": res["fetched_at"],
            "warning": res.get("warning", ""),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    finally:
        conn.close()


@router.get("/finnhub/status")
def get_finnhub_status_endpoint(verify: bool = Query(default=False)):
    from ..apps.stocks.finnhub import resolve_finnhub_api_key, verify_finnhub_key

    key = resolve_finnhub_api_key()
    if not verify or not key:
        return {
            "configured": bool(key),
            "masked": _mask_api_key(key),
            "ok": None,
            "sample_symbol": None,
            "sample_price": None,
            "error": "",
        }
    res = verify_finnhub_key(key)
    return {
        "configured": True,
        "masked": _mask_api_key(key),
        "ok": bool(res.get("ok")),
        "sample_symbol": res.get("sample_symbol"),
        "sample_price": res.get("sample_price"),
        "error": res.get("error") or "",
    }


class SystemCpuVitals(BaseModel):
    percent: float
    freq_ghz: Optional[float] = None
    cores_logical: Optional[int] = None


class SystemMemoryVitals(BaseModel):
    used_gb: float
    total_gb: float
    percent: float


class SystemGpuVitals(BaseModel):
    name: str
    short_name: str
    util_pct: float
    temp_c: Optional[float] = None
    vram_used_gb: float
    vram_total_gb: float
    vram_pct: float
    power_w: Optional[float] = None
    power_limit_w: Optional[float] = None


class SystemDiskVitals(BaseModel):
    label: str
    mountpoint: str
    used_gb: float
    total_gb: float
    free_gb: float
    percent: float


class SystemDiskIoVitals(BaseModel):
    read_mb_s: Optional[float] = None
    write_mb_s: Optional[float] = None


class SystemNetworkVitals(BaseModel):
    name: str
    send_kbps: float
    recv_kbps: float


class SystemOllamaModelVitals(BaseModel):
    name: str
    vram_gb: Optional[float] = None
    gpu_pct: Optional[float] = None
    context_length: Optional[int] = None
    expires_at: Optional[str] = None


class SystemOllamaNodeVitals(BaseModel):
    enabled: bool
    url: str
    host_label: str
    reachable: bool
    configured_model: str
    loaded_models: List[SystemOllamaModelVitals] = []


class SystemVitalsResponse(BaseModel):
    sampled_at: str
    cpu: SystemCpuVitals
    memory: SystemMemoryVitals
    gpu: Optional[SystemGpuVitals] = None
    disks: List[SystemDiskVitals] = []
    disk_io: Optional[SystemDiskIoVitals] = None
    network: Optional[SystemNetworkVitals] = None
    ollama: Optional[SystemOllamaNodeVitals] = None


@router.get("/vitals", response_model=SystemVitalsResponse)
def get_system_vitals_endpoint(include_ollama: bool = Query(default=True)):
    from .system_vitals import collect_system_vitals

    return collect_system_vitals(include_ollama=include_ollama)


# ── Omnisearch & Quick Actions ──────────────────────────────────────────────

class QuickActionRequest(BaseModel):
    action: str
    payload: Dict[str, Any] = {}


@router.get("/search")
def system_omnisearch_endpoint(
    q: str = Query(default=""),
    limit: int = Query(default=24, ge=1, le=60),
):
    from .alpha_lock import is_alpha_unlocked_in_context
    from .omnisearch import search_suite

    conn = get_connection()
    try:
        return search_suite(
            conn,
            q,
            alpha_unlocked=is_alpha_unlocked_in_context(),
            limit=limit,
        )
    finally:
        conn.close()


@router.post("/quick-action")
def system_quick_action_endpoint(body: QuickActionRequest):
    from .alpha_lock import is_alpha_unlocked_in_context
    from .omnisearch import execute_quick_action

    conn = get_connection()
    try:
        return execute_quick_action(
            conn,
            body.action,
            body.payload,
            alpha_unlocked=is_alpha_unlocked_in_context(),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


# ── Clip Stash Inbox ────────────────────────────────────────────────────────

class ClipCreateRequest(BaseModel):
    url: str = ""
    note: str = ""
    title: str = ""
    tags: List[str] = []


class ClipUpdateRequest(BaseModel):
    note: Optional[str] = None
    title: Optional[str] = None
    tags: Optional[List[str]] = None
    archived: Optional[bool] = None


class ClipRouteRequest(BaseModel):
    target_app: str
    dossier_id: Optional[int] = None


@router.get("/clips")
def list_clips_endpoint(
    q: str = Query(default=""),
    app: str = Query(default=""),
    archived: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
):
    from .clips import list_clips

    conn = get_connection()
    try:
        items = list_clips(conn, query=q, app=app, archived=archived, limit=limit)
        return {"clips": items, "count": len(items)}
    finally:
        conn.close()


@router.post("/clips")
def create_clip_endpoint(body: ClipCreateRequest):
    from .clips import create_clip

    conn = get_connection()
    try:
        return create_clip(conn, url=body.url, note=body.note, title=body.title, tags=body.tags)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/clips/{clip_id}/route")
def route_clip_endpoint(clip_id: int, body: ClipRouteRequest):
    from .clips import route_clip_to_app

    conn = get_connection()
    try:
        return route_clip_to_app(conn, clip_id, body.target_app, dossier_id=body.dossier_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/clips/{clip_id}")
def update_clip_endpoint(clip_id: int, body: ClipUpdateRequest):
    from .clips import update_clip

    conn = get_connection()
    try:
        updated = update_clip(
            conn,
            clip_id,
            note=body.note,
            title=body.title,
            tags=body.tags,
            archived=body.archived,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Clip not found.")
        return updated
    finally:
        conn.close()


@router.delete("/clips/{clip_id}")
def delete_clip_endpoint(clip_id: int):
    from .clips import delete_clip

    conn = get_connection()
    try:
        ok = delete_clip(conn, clip_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Clip not found.")
        return {"ok": True, "id": clip_id}
    finally:
        conn.close()


# ── SQLite Backup Vault ─────────────────────────────────────────────────────

class BackupRunRequest(BaseModel):
    include_catalogs: Optional[bool] = None
    run_rsync: bool = True


class BackupConfigUpdateRequest(BaseModel):
    enabled: Optional[bool] = None
    backup_dir: Optional[str] = None
    daily_keep: Optional[int] = None
    weekly_keep: Optional[int] = None
    include_catalogs: Optional[bool] = None
    rsync_target: Optional[str] = None
    interval_hours: Optional[int] = None


@router.get("/backups")
def get_backups_status_endpoint():
    from .backup_vault import get_backup_status_payload

    conn = get_connection()
    try:
        return get_backup_status_payload(conn)
    finally:
        conn.close()


@router.post("/backups/run")
def run_backup_endpoint(body: BackupRunRequest):
    from .backup_vault import run_backup_snapshot

    conn = get_connection()
    try:
        return run_backup_snapshot(
            conn,
            include_catalogs=body.include_catalogs,
            run_rsync=body.run_rsync,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        conn.close()


@router.post("/backups/verify/{snapshot_id}")
def verify_backup_endpoint(snapshot_id: str):
    from pathlib import Path
    from .backup_vault import get_backup_config, verify_backup_snapshot

    conn = get_connection()
    try:
        cfg = get_backup_config(conn)
        return verify_backup_snapshot(Path(cfg["backup_dir"]).expanduser(), snapshot_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.put("/backups/config")
def update_backup_config_endpoint(body: BackupConfigUpdateRequest):
    from .backup_vault import save_backup_config

    conn = get_connection()
    try:
        return save_backup_config(conn, body.model_dump(exclude_none=True))
    finally:
        conn.close()


@router.delete("/backups/{snapshot_id}")
def delete_backup_endpoint(snapshot_id: str):
    from pathlib import Path
    from .backup_vault import delete_backup_snapshot, get_backup_config

    conn = get_connection()
    try:
        cfg = get_backup_config(conn)
        ok = delete_backup_snapshot(Path(cfg["backup_dir"]).expanduser(), snapshot_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Snapshot not found.")
        return {"ok": True, "snapshot_id": snapshot_id}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


# ── Local MCP Server Config ─────────────────────────────────────────────────

@router.get("/mcp-config")
def get_mcp_config_endpoint():
    from pathlib import Path
    import sys

    backend_dir = Path(__file__).resolve().parent.parent.parent
    if is_briefcase_standalone():
        script_path = str((backend_dir / "briefcase_mcp.py").resolve())
        python_path = str(Path(sys.executable).resolve())
        return {
            "python_path": python_path,
            "script_path": script_path,
            "read_only_config": {
                "mcpServers": {
                    "briefcase": {
                        "command": python_path,
                        "args": [script_path],
                    }
                }
            },
            "read_write_config": {
                "mcpServers": {
                    "briefcase": {
                        "command": python_path,
                        "args": [script_path, "--allow-writes"],
                    }
                }
            },
            "read_only_tools": [
                "briefcase_status",
                "metis_reminders_and_memories",
                "system_backup_status",
            ],
            "write_tools": [
                "briefcase_add_dossier_note",
                "metis_add_reminder",
            ],
        }
    script_path = str((backend_dir / "credenza_mcp.py").resolve())
    python_path = str(Path(sys.executable).resolve())
    return {
        "python_path": python_path,
        "script_path": script_path,
        "read_only_config": {
            "mcpServers": {
                "credenza": {
                    "command": python_path,
                    "args": [script_path],
                }
            }
        },
        "read_write_config": {
            "mcpServers": {
                "credenza": {
                    "command": python_path,
                    "args": [script_path, "--allow-writes"],
                }
            }
        },
        "read_only_tools": [
            "credenza_search",
            "alpha_portfolio_summary",
            "alpha_screen_stocks",
            "chef_pantry_and_expiring",
            "chef_search_recipes",
            "briefcase_status",
            "darkroom_summary",
            "metis_reminders_and_memories",
            "clips_list",
            "system_backup_status",
        ],
        "write_tools": [
            "metis_add_reminder",
            "chef_add_grocery_item",
            "clips_save_clip",
            "briefcase_add_dossier_note",
        ],
    }


@router.get("/atlas-scraper/status")
def get_atlas_scraper_status_endpoint():
    from .atlas_scraper import get_atlas_scraper_health

    return get_atlas_scraper_health()


@router.get("/hifi-radio/now-playing")
def get_hifi_radio_now_playing_endpoint(force: bool = False):
    from .hifi_radio import get_hifi_radio_now_playing

    return get_hifi_radio_now_playing(force=force)

