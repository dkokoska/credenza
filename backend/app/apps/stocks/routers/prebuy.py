from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from ....core.database import get_connection
from ..models import (
    AiBriefRequest,
    PreBuyAiRankResponse,
    PreBuyItemUpdate,
    PreBuyItemUpsert,
    PreBuyPromoteRequest,
    PreBuyPromoteResponse,
    PreBuySummaryResponse,
)
from ..prebuy import (
    delete_prebuy_item,
    generate_prebuy_ranker,
    get_cached_prebuy_ranker,
    get_prebuy_summary,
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
        return upsert_prebuy_item(
            conn,
            symbol=payload.symbol,
            stage=payload.stage,
            target_entry=payload.target_entry,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            planned_amount=payload.planned_amount,
            notes=payload.notes,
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
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/ai-rank", response_model=Optional[PreBuyAiRankResponse])
def read_cached_prebuy_ranker():
    conn = get_connection()
    try:
        return get_cached_prebuy_ranker(conn)
    finally:
        conn.close()


@router.post("/ai-rank", response_model=PreBuyAiRankResponse)
def create_prebuy_ranker(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_prebuy_ranker(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
