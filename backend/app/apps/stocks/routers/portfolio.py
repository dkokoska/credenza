from typing import Optional

from fastapi import APIRouter, HTTPException

from ....core.database import get_connection
from ..models import (
    AiBriefRequest,
    PortfolioAiReviewResponse,
    PortfolioCashUpdate,
    PortfolioHoldingCreate,
    PortfolioHoldingUpdate,
    PortfolioSummaryResponse,
)
from ..portfolio import (
    delete_holding,
    generate_portfolio_review,
    get_cached_portfolio_review,
    get_portfolio_summary,
    update_holding,
    update_portfolio_cash,
    upsert_holding,
)

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("", response_model=PortfolioSummaryResponse)
def read_portfolio():
    conn = get_connection()
    try:
        return get_portfolio_summary(conn)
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
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/holdings/{symbol}", response_model=PortfolioSummaryResponse)
def remove_portfolio_holding(symbol: str):
    conn = get_connection()
    try:
        return delete_holding(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.put("/cash", response_model=PortfolioSummaryResponse)
def set_portfolio_cash(payload: PortfolioCashUpdate):
    conn = get_connection()
    try:
        return update_portfolio_cash(conn, payload.cash)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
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
        return generate_portfolio_review(conn, force_refresh=payload.force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
