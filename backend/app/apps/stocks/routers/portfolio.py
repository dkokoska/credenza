from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from ....core.database import get_connection
from ..models import (
    AiBriefRequest,
    ClosedTradesScorecardResponse,
    PortfolioAiReviewResponse,
    PortfolioAutoPlanLevelsRequest,
    PortfolioCashFlowRequest,
    PortfolioCashUpdate,
    PortfolioCorrelationResponse,
    PortfolioHistoryResponse,
    PortfolioHoldingCreate,
    PortfolioHoldingUpdate,
    HoldingSleeveUpdate,
    PortfolioSummaryResponse,
    PortfolioSwapExecuteRequest,
    PortfolioSwapExecuteResponse,
    PortfolioSwapSimulateRequest,
    PortfolioSwapSimulateResponse,
    PortfolioTradeRequest,
    PortfolioTransactionItem,
    PortfolioTransactionMetaUpdate,
)
from ..portfolio import (
    apply_cash_flow,
    auto_plan_portfolio_levels,
    delete_holding,
    delete_transaction,
    execute_portfolio_swap,
    execute_trade,
    generate_portfolio_review,
    get_cached_portfolio_review,
    get_closed_trades_scorecard,
    get_portfolio_correlation,
    get_portfolio_history,
    get_portfolio_summary,
    list_transactions,
    simulate_portfolio_swap,
    update_holding,
    update_holding_sleeve,
    update_portfolio_cash,
    update_transaction_meta,
    upsert_holding,
)

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("", response_model=PortfolioSummaryResponse)
def read_portfolio(
    include_extended: bool = Query(default=False),
    force_extended: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return get_portfolio_summary(
            conn,
            include_extended=include_extended,
            force_extended=force_extended,
        )
    finally:
        conn.close()


@router.post("/holdings", response_model=PortfolioSummaryResponse)
def add_portfolio_holding(payload: PortfolioHoldingCreate):
    conn = get_connection()
    try:
        return upsert_holding(
            conn,
            symbol=payload.symbol,
            shares=payload.shares,
            avg_cost=payload.avg_cost,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            target_weight_pct=payload.target_weight_pct,
            sleeve=payload.sleeve,
            adjust_cash=payload.adjust_cash,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/holdings/{symbol}", response_model=PortfolioSummaryResponse)
def edit_portfolio_holding(symbol: str, payload: PortfolioHoldingUpdate):
    conn = get_connection()
    try:
        return update_holding(
            conn,
            symbol=symbol,
            shares=payload.shares,
            avg_cost=payload.avg_cost,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            target_weight_pct=payload.target_weight_pct,
            sleeve=payload.sleeve,
            adjust_cash=payload.adjust_cash,
            execution_price=payload.execution_price,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/holdings/{symbol}/sleeve", response_model=PortfolioSummaryResponse)
def patch_holding_sleeve(symbol: str, payload: HoldingSleeveUpdate):
    conn = get_connection()
    try:
        return update_holding_sleeve(conn, symbol=symbol, sleeve=payload.sleeve)
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 400, detail=str(exc))
    finally:
        conn.close()


@router.post("/holdings/{symbol}/trade", response_model=PortfolioSummaryResponse)
def trade_portfolio_holding(symbol: str, payload: PortfolioTradeRequest):
    conn = get_connection()
    try:
        return execute_trade(
            conn,
            symbol=symbol,
            action=payload.action,
            shares=payload.shares,
            price=payload.price,
            adjust_cash=payload.adjust_cash,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            target_weight_pct=payload.target_weight_pct,
            notes=payload.notes,
            exit_tag=payload.exit_tag,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/holdings/{symbol}", response_model=PortfolioSummaryResponse)
def remove_portfolio_holding(
    symbol: str,
    adjust_cash: bool = Query(default=False),
    sale_price: Optional[float] = Query(default=None),
):
    conn = get_connection()
    try:
        return delete_holding(conn, symbol, adjust_cash=adjust_cash, sale_price=sale_price)
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 400, detail=str(exc))
    finally:
        conn.close()


@router.post("/holdings/auto-plan", response_model=PortfolioSummaryResponse)
def auto_plan_holdings_levels(
    payload: PortfolioAutoPlanLevelsRequest = PortfolioAutoPlanLevelsRequest(),
):
    conn = get_connection()
    try:
        return auto_plan_portfolio_levels(
            conn,
            symbol=payload.symbol,
            atr_multiplier=payload.atr_multiplier,
            overwrite=payload.overwrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/swap/simulate", response_model=PortfolioSwapSimulateResponse)
def preview_portfolio_swap(payload: PortfolioSwapSimulateRequest):
    conn = get_connection()
    try:
        return simulate_portfolio_swap(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/swap/execute", response_model=PortfolioSwapExecuteResponse)
def run_portfolio_swap(payload: PortfolioSwapExecuteRequest):
    conn = get_connection()
    try:
        return execute_portfolio_swap(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/cash", response_model=PortfolioSummaryResponse)
def set_portfolio_cash(payload: PortfolioCashUpdate):
    conn = get_connection()
    try:
        return update_portfolio_cash(conn, payload.cash, cash_apy_pct=payload.cash_apy_pct)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/cash-flow", response_model=PortfolioSummaryResponse)
def post_portfolio_cash_flow(payload: PortfolioCashFlowRequest):
    conn = get_connection()
    try:
        return apply_cash_flow(conn, payload.action, payload.amount, notes=payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/transactions", response_model=List[PortfolioTransactionItem])
def read_portfolio_transactions(limit: int = Query(default=50, ge=1, le=200)):
    conn = get_connection()
    try:
        return list_transactions(conn, limit=limit)
    finally:
        conn.close()


@router.get("/closed-trades", response_model=ClosedTradesScorecardResponse)
def read_closed_trades(timeframe: str = Query(default="all")):
    conn = get_connection()
    try:
        return get_closed_trades_scorecard(conn, timeframe=timeframe)
    finally:
        conn.close()


@router.patch("/transactions/{tx_id}", response_model=PortfolioTransactionItem)
def patch_portfolio_transaction_meta(tx_id: int, payload: PortfolioTransactionMetaUpdate):
    conn = get_connection()
    try:
        return update_transaction_meta(
            conn,
            tx_id=tx_id,
            exit_tag=payload.exit_tag,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/transactions/{tx_id}", response_model=PortfolioSummaryResponse)
def remove_portfolio_transaction(tx_id: int):
    conn = get_connection()
    try:
        return delete_transaction(conn, tx_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/history", response_model=PortfolioHistoryResponse)
def read_portfolio_history(
    period: str = Query(default="3M"),
    mode: str = Query(default="auto"),
):
    conn = get_connection()
    try:
        return get_portfolio_history(conn, period=period, mode=mode)
    finally:
        conn.close()


@router.get("/correlation", response_model=PortfolioCorrelationResponse)
def read_portfolio_correlation(lookback_days: int = Query(default=90, ge=20, le=252)):
    conn = get_connection()
    try:
        return get_portfolio_correlation(conn, lookback_days=lookback_days)
    finally:
        conn.close()


@router.get("/ai-review", response_model=Optional[PortfolioAiReviewResponse])
def read_cached_review():
    conn = get_connection()
    try:
        return get_cached_portfolio_review(conn)
    finally:
        conn.close()


@router.post("/ai-review", response_model=PortfolioAiReviewResponse)
def create_portfolio_review(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_portfolio_review(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
