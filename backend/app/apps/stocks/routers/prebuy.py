from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from ..db import get_alpha_connection as get_connection
from ..models import (
    PreBuyAiRankRequest,
    PreBuyAiRankResponse,
    PreBuyAutoPlanRequest,
    PreBuyItemUpdate,
    PreBuyItemUpsert,
    PreBuyPromoteRequest,
    PreBuyPromoteResponse,
    PreBuyScorecardResponse,
    PreBuySummaryResponse,
    PreBuyTradeImpactResponse,
)
from ..prebuy import (
    auto_plan_prebuy_items,
    delete_prebuy_item,
    generate_prebuy_ranker,
    get_cached_prebuy_ranker,
    get_prebuy_scorecard,
    get_prebuy_summary,
    get_prebuy_trade_impact,
    promote_prebuy_to_portfolio,
    update_prebuy_item,
    upsert_prebuy_item,
)

router = APIRouter(prefix="/api/prebuy", tags=["prebuy"])


@router.get("", response_model=PreBuySummaryResponse)
def read_prebuy(
    include_extended: bool = Query(default=False),
    force_extended: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return get_prebuy_summary(
            conn,
            include_extended=include_extended,
            force_extended=force_extended,
        )
    finally:
        conn.close()


@router.post("", response_model=PreBuySummaryResponse)
def stage_prebuy_item(payload: PreBuyItemUpsert):
    conn = get_connection()
    try:
        res = upsert_prebuy_item(
            conn,
            symbol=payload.symbol,
            stage=payload.stage,
            sleeve=payload.sleeve,
            target_entry=payload.target_entry,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            planned_amount=payload.planned_amount,
            notes=payload.notes,
        )
        try:
            from datetime import datetime, timezone
            from zoneinfo import ZoneInfo
            from ....core.metis_mnemosyne import log_decision_safe

            sym = (payload.symbol or "").strip().upper()
            today_et = datetime.now(timezone.utc).astimezone(ZoneInfo("America/New_York")).date().isoformat()
            entry_txt = f" @ ${payload.target_entry:.2f}" if payload.target_entry else ""
            log_decision_safe(
                title=f"Staged {sym} ({payload.stage}){entry_txt}",
                rationale=(payload.notes or f"Staged in Antechamber ({payload.stage})").strip(),
                source="prebuy",
                symbol=sym,
                target_price=payload.target_entry,
                review_days=14,
                action_hash=f"#/stock/{sym}",
                dedup_key=f"prebuy:{sym}:{today_et}",
            )
        except Exception:
            pass
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/auto-plan", response_model=PreBuySummaryResponse)
def auto_plan_items(payload: PreBuyAutoPlanRequest = PreBuyAutoPlanRequest()):
    conn = get_connection()
    try:
        return auto_plan_prebuy_items(
            conn,
            symbol=payload.symbol,
            sizing_mode=payload.sizing_mode,
            portfolio_pct=payload.portfolio_pct,
            risk_pct=payload.risk_pct,
            fixed_usd=payload.fixed_usd,
            overwrite=payload.overwrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/impact", response_model=PreBuyTradeImpactResponse)
def read_prebuy_trade_impact(
    symbol: str = Query(..., min_length=1),
    amount: float = Query(..., ge=0.0),
    include_correlation: bool = Query(default=True),
):
    conn = get_connection()
    try:
        return get_prebuy_trade_impact(
            conn,
            symbol=symbol,
            amount=amount,
            include_correlation=include_correlation,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/scorecard", response_model=PreBuyScorecardResponse)
def read_prebuy_scorecard():
    conn = get_connection()
    try:
        return get_prebuy_scorecard(conn)
    finally:
        conn.close()


@router.get("/signal-backtest")
def read_signal_backtest(
    force_refresh: bool = Query(default=False),
    source: str = Query(default="all"),
):
    from ..signal_backtest import run_signal_backtest

    conn = get_connection()
    try:
        return run_signal_backtest(conn, force_refresh=force_refresh, source_filter=source)
    finally:
        conn.close()


@router.post("/signal-backtest/run")
def run_signal_backtest_endpoint(source: str = Query(default="all")):
    from ..signal_backtest import run_signal_backtest

    conn = get_connection()
    try:
        return run_signal_backtest(conn, force_refresh=True, source_filter=source)
    finally:
        conn.close()


@router.get("/ai-rank", response_model=Optional[PreBuyAiRankResponse])
def read_cached_prebuy_ranker(include_portfolio: bool = Query(default=True)):
    conn = get_connection()
    try:
        return get_cached_prebuy_ranker(conn, include_portfolio=include_portfolio)
    finally:
        conn.close()


@router.post("/ai-rank", response_model=PreBuyAiRankResponse)
def create_prebuy_ranker(payload: PreBuyAiRankRequest = PreBuyAiRankRequest()):
    conn = get_connection()
    try:
        return generate_prebuy_ranker(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
            include_portfolio=payload.include_portfolio,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/{symbol}", response_model=PreBuySummaryResponse)
def edit_prebuy_item(symbol: str, payload: PreBuyItemUpdate):
    conn = get_connection()
    try:
        fields = payload.model_dump(include=payload.model_fields_set)
        return update_prebuy_item(conn, symbol=symbol, fields=fields)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/{symbol}", response_model=PreBuySummaryResponse)
def remove_prebuy_item(symbol: str):
    conn = get_connection()
    try:
        return delete_prebuy_item(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/{symbol}/promote", response_model=PreBuyPromoteResponse)
def promote_item_to_portfolio(symbol: str, payload: PreBuyPromoteRequest):
    conn = get_connection()
    try:
        return promote_prebuy_to_portfolio(
            conn,
            symbol=symbol,
            shares=payload.shares,
            avg_cost=payload.avg_cost,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            notes=payload.notes,
            deduct_cash=payload.deduct_cash,
            keep_in_prebuy=payload.keep_in_prebuy,
            next_entry_step_pct=payload.next_entry_step_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
