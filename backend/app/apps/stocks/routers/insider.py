from typing import List

from fastapi import APIRouter, Query

from ..db import get_alpha_connection as get_connection
from ..insider import get_insider_feed, get_insider_for_stock
from ..models import InsiderFeedResponse, InsiderTransactionItem

router = APIRouter(prefix="/api/insider", tags=["insider"])


@router.get("/feed", response_model=InsiderFeedResponse)
def read_insider_feed(force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_insider_feed(conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/stock/{symbol}", response_model=List[InsiderTransactionItem])
def read_stock_insider(symbol: str):
    conn = get_connection()
    try:
        return get_insider_for_stock(conn, symbol)
    finally:
        conn.close()
