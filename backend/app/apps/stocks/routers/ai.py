from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from ..ai import (
    ask_copilot,
    augment_morning_brief,
    generate_local_watchlist_digest,
    generate_morning_brief,
    generate_peer_comparison,
    generate_stock_memo,
    get_cached_local_watchlist_digest,
    get_cached_morning_brief,
    get_cached_peer_comparison,
    get_cached_stock_memo,
    get_stock_memo_status,
)
from ..db import get_alpha_connection as get_connection
from ..models import (
    AiBriefRequest,
    CopilotRequest,
    CopilotResponse,
    LocalWatchlistDigestResponse,
    MorningBriefResponse,
    PeerCompareAiRequest,
    PeerCompareAiResponse,
    StockMemoResponse,
)

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/compare", response_model=Optional[PeerCompareAiResponse])
def read_cached_peer_compare(symbols: str = Query(default="")):
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    if len(sym_list) < 2:
        return None
    conn = get_connection()
    try:
        return get_cached_peer_comparison(conn, sym_list)
    finally:
        conn.close()


@router.post("/compare", response_model=PeerCompareAiResponse)
def create_peer_compare(payload: PeerCompareAiRequest):
    conn = get_connection()
    try:
        return generate_peer_comparison(
            conn,
            payload.symbols,
            force_refresh=payload.force_refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/brief", response_model=Optional[MorningBriefResponse])
def read_cached_brief():
    conn = get_connection()
    try:
        return get_cached_morning_brief(conn)
    finally:
        conn.close()


@router.post("/brief", response_model=MorningBriefResponse)
def create_morning_brief(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_morning_brief(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/brief/update", response_model=MorningBriefResponse)
def update_morning_brief_intraday(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return augment_morning_brief(
            conn,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/memo/{symbol}/status")
def read_stock_memo_status(symbol: str, lens: str = Query(default="balanced")):
    return get_stock_memo_status(symbol, lens=lens)


@router.get("/memo/{symbol}", response_model=Optional[StockMemoResponse])
def read_cached_memo(symbol: str, lens: str = Query(default="balanced")):
    conn = get_connection()
    try:
        return get_cached_stock_memo(conn, symbol, lens=lens)
    finally:
        conn.close()


@router.post("/memo/{symbol}", response_model=StockMemoResponse)
def create_stock_memo(symbol: str, payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_stock_memo(
            conn,
            symbol,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
            lens=payload.lens,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/conflicts/{symbol}")
def read_stock_signal_conflicts(symbol: str):
    from ..ai import compute_signal_conflicts

    conn = get_connection()
    try:
        return compute_signal_conflicts(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/copilot", response_model=CopilotResponse)
def post_copilot(payload: CopilotRequest):
    conn = get_connection()
    try:
        history = [m.model_dump() for m in payload.history]
        return ask_copilot(
            conn,
            payload.question,
            history=history,
            active_symbol=payload.active_symbol,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/local-watchlist-digest", response_model=Optional[LocalWatchlistDigestResponse])
def read_cached_local_watchlist_digest():
    conn = get_connection()
    try:
        return get_cached_local_watchlist_digest(conn)
    finally:
        conn.close()


@router.post("/local-watchlist-digest", response_model=LocalWatchlistDigestResponse)
def create_local_watchlist_digest(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_local_watchlist_digest(conn, force_refresh=payload.force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
