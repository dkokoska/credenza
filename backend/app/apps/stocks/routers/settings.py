from fastapi import APIRouter

from ....core.database import get_connection
from ....core.scheduler import notify_scheduler_wakeup
from ..schema import get_settings, save_settings
from ..models import SettingsModel
from ..scoring import rescore_all_stocks

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsModel)
def read_settings():
    conn = get_connection()
    try:
        cfg = get_settings(conn)
        cfg["gemini_api_key"] = ""
        return SettingsModel(**cfg)
    finally:
        conn.close()


@router.put("", response_model=SettingsModel)
def update_settings(payload: SettingsModel):
    conn = get_connection()
    try:
        raw_updates = payload.model_dump(exclude_none=True)
        if "guardrails" not in payload.model_fields_set:
            raw_updates.pop("guardrails", None)
        if not str(raw_updates.get("gemini_api_key") or "").strip():
            raw_updates.pop("gemini_api_key", None)
        saved = save_settings(conn, raw_updates)
        rescore_all_stocks(conn, saved)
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
