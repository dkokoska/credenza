"""FastAPI router for Metis Portfolio (6:00 PM ET Long/Short paper game)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ....core.database import get_connection
from ..db import alpha_conn_for
from ..metis_portfolio import (
    DEFAULT_STARTING_CAPITAL,
    get_metis_portfolio_home_summary,
    get_metis_portfolio_workspace,
    run_metis_portfolio_session,
    start_new_season,
    update_metis_portfolio_settings,
)

router = APIRouter(prefix="/api/stocks/metis-portfolio", tags=["metis-portfolio"])


class RunSessionRequest(BaseModel):
    force: bool = False


class ResetSeasonRequest(BaseModel):
    name: Optional[str] = None
    starting_capital: float = Field(default=DEFAULT_STARTING_CAPITAL, ge=10_000.0, le=10_000_000.0)


class SettingsUpdateRequest(BaseModel):
    telegram_enabled: Optional[bool] = None


@router.get("")
def read_metis_portfolio(season_id: Optional[int] = Query(default=None)):
    with alpha_conn_for() as conn:
        return get_metis_portfolio_workspace(conn, season_id=season_id)


@router.get("/summary")
def read_metis_portfolio_summary():
    with alpha_conn_for() as conn:
        return get_metis_portfolio_home_summary(conn)


@router.post("/run")
def trigger_metis_portfolio_session(body: RunSessionRequest = RunSessionRequest()):
    core_conn = get_connection()
    try:
        with alpha_conn_for(core_conn) as aconn:
            return run_metis_portfolio_session(
                aconn,
                force=bool(body.force),
                core_conn=core_conn,
            )
    finally:
        core_conn.close()


@router.post("/seasons/reset")
def reset_metis_portfolio_season(body: ResetSeasonRequest = ResetSeasonRequest()):
    with alpha_conn_for() as conn:
        return start_new_season(
            conn,
            name=body.name,
            starting_capital=body.starting_capital,
        )


@router.put("/settings")
def put_metis_portfolio_settings(body: SettingsUpdateRequest):
    with alpha_conn_for() as conn:
        return update_metis_portfolio_settings(
            conn,
            telegram_enabled=body.telegram_enabled,
        )
