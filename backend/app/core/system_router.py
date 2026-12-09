from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .database import get_connection, get_core_settings, save_core_settings
from .llm import (
    AVAILABLE_GEMINI_LIVE_MODELS,
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_LIVE_MODEL,
    DEFAULT_GEMINI_MODEL,
    VALID_GEMINI_LIVE_MODEL_IDS,
    VALID_GEMINI_MODEL_IDS,
)
from .registry import APP_DEFINITIONS, list_registered_jobs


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


class GeminiModelMeta(BaseModel):
    id: str
    label: str
    tier: str
    description: str


class SystemSettingsResponse(BaseModel):
    gemini_api_key: str = ""
    gemini_api_key_configured: bool = False
    gemini_api_key_masked: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_live_model: str = DEFAULT_GEMINI_LIVE_MODEL
    available_gemini_models: List[GeminiModelMeta] = []
    available_gemini_live_models: List[GeminiModelMeta] = []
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
    registered_apps: List[RegisteredAppMeta]
    registered_jobs: List[RegisteredJobMeta]


class SystemSettingsUpdate(BaseModel):
    gemini_api_key: Optional[str] = None
    clear_gemini_api_key: bool = False
    gemini_model: Optional[str] = None
    gemini_live_model: Optional[str] = None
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


router = APIRouter(prefix="/api/system", tags=["system"])


def _mask_api_key(key: str) -> str:
    cleaned = (key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) >= 6:
        return f"••••{cleaned[-4:]}"
    return "••••"


def _build_response(cfg: Dict) -> SystemSettingsResponse:
    raw_key = str(cfg.get("gemini_api_key") or "").strip()
    raw_tmdb = str(cfg.get("tmdb_api_key") or "").strip()
    raw_gplaces = str(cfg.get("google_places_api_key") or "").strip()
    raw_tm = str(cfg.get("ticketmaster_api_key") or "").strip()
    raw_model = str(cfg.get("gemini_model") or "").strip()
    raw_live = str(cfg.get("gemini_live_model") or "").strip()
    return SystemSettingsResponse(
        gemini_api_key="",
        gemini_api_key_configured=bool(raw_key),
        gemini_api_key_masked=_mask_api_key(raw_key),
        gemini_model=raw_model if raw_model in VALID_GEMINI_MODEL_IDS else DEFAULT_GEMINI_MODEL,
        gemini_live_model=raw_live if raw_live in VALID_GEMINI_LIVE_MODEL_IDS else DEFAULT_GEMINI_LIVE_MODEL,
        available_gemini_models=[GeminiModelMeta(**m) for m in AVAILABLE_GEMINI_MODELS],
        available_gemini_live_models=[GeminiModelMeta(**m) for m in AVAILABLE_GEMINI_LIVE_MODELS],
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
            )
            for j in list_registered_jobs()
        ],
    )


@router.get("/settings", response_model=SystemSettingsResponse)
def read_system_settings():
    conn = get_connection()
    try:
        return _build_response(get_core_settings(conn))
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

        saved = save_core_settings(conn, update_dict)
        return _build_response(saved)
    finally:
        conn.close()
