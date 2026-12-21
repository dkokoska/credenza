from fastapi import APIRouter, Query

from ..db import get_alpha_connection as get_connection
from ....core.scheduler import notify_scheduler_wakeup
from ..playbook import (
    get_investor_profile,
    import_metis_rules_into_playbook,
    save_investor_profile,
)
from ..schema import get_scoring_overview, get_settings, record_scoring_settings_change, save_settings
from ..models import (
    InvestorProfileSettings,
    ScoringCalibrationPreviewResponse,
    ScoringOverviewResponse,
    ScoringPreviewRequest,
    SettingsModel,
)
from ..scoring import preview_scoring_calibration, rescore_all_stocks

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsModel)
def read_settings():
    conn = get_connection()
    try:
        cfg = get_settings(conn)
        cfg["investor_profile"] = get_investor_profile(conn)
        cfg["gemini_api_key"] = ""
        return SettingsModel(**cfg)
    finally:
        conn.close()


@router.get("/playbook", response_model=InvestorProfileSettings)
def read_playbook():
    conn = get_connection()
    try:
        return InvestorProfileSettings(**get_investor_profile(conn))
    finally:
        conn.close()


@router.put("/playbook", response_model=InvestorProfileSettings)
def update_playbook(payload: InvestorProfileSettings):
    conn = get_connection()
    try:
        saved = save_investor_profile(conn, payload.model_dump())
        return InvestorProfileSettings(**saved)
    finally:
        conn.close()


@router.post("/playbook/import-metis", response_model=InvestorProfileSettings)
def sync_playbook_from_metis():
    conn = get_connection()
    try:
        saved = import_metis_rules_into_playbook(conn)
        return InvestorProfileSettings(**saved)
    finally:
        conn.close()


@router.get("/scoring-overview", response_model=ScoringOverviewResponse)
def read_scoring_overview(limit: int = Query(default=20, ge=1, le=50)):
    conn = get_connection()
    try:
        return get_scoring_overview(conn, limit=limit)
    finally:
        conn.close()


@router.post("/scoring-preview", response_model=ScoringCalibrationPreviewResponse)
def preview_scoring(payload: ScoringPreviewRequest):
    conn = get_connection()
    try:
        draft_cfg = {
            "weights": payload.weights.model_dump(),
            "thresholds": payload.thresholds.model_dump(),
            "scoring_rules": payload.scoring_rules.model_dump(),
        }
        return preview_scoring_calibration(conn, draft_cfg)
    finally:
        conn.close()


@router.put("", response_model=SettingsModel)
def update_settings(payload: SettingsModel):
    conn = get_connection()
    try:
        prev_cfg = get_settings(conn)
        raw_updates = payload.model_dump(exclude_none=True)
        if "guardrails" not in payload.model_fields_set:
            raw_updates.pop("guardrails", None)
        if "investor_profile" not in payload.model_fields_set:
            raw_updates.pop("investor_profile", None)
        if "scoring_rules" not in payload.model_fields_set:
            raw_updates.pop("scoring_rules", None)
        if not str(raw_updates.get("gemini_api_key") or "").strip():
            raw_updates.pop("gemini_api_key", None)
        saved = save_settings(conn, raw_updates)
        rescored_count = rescore_all_stocks(conn, saved)
        record_scoring_settings_change(conn, prev_cfg, saved, rescored_count)
        conn.execute(
            "DELETE FROM ai_cache WHERE cache_key IN "
            "('portfolio_review', 'prebuy_ai_ranker', 'prebuy_ai_ranker_with_portfolio') "
            "OR cache_key LIKE 'memo:%' OR cache_key LIKE 'compare:%' OR cache_key LIKE 'brief:%'"
        )
        conn.commit()
        notify_scheduler_wakeup()
        saved_safe = dict(saved)
        saved_safe["gemini_api_key"] = ""
        return SettingsModel(**saved_safe)
    finally:
        conn.close()
