from typing import List
from fastapi import APIRouter, HTTPException

from ..db import get_alpha_connection as get_connection
from ..models import ScreenerFilters, StockSummary
from ..screener import UNIVERSE_PRESETS, lookup_ticker, scan_universe
from .stocks import row_to_summary

router = APIRouter(prefix="/api/screener", tags=["screener"])


@router.get("/presets")
def get_presets():
    return [
        {
            "id": key,
            "label": val["label"],
            "description": val["description"],
            "count": len(val["symbols"]) if val["symbols"] else None,
        }
        for key, val in UNIVERSE_PRESETS.items()
    ]


@router.post("/scan", response_model=List[StockSummary])
def run_screener_scan(filters: ScreenerFilters):
    conn = get_connection()
    try:
        results = scan_universe(conn, filters)
        return [row_to_summary(item) for item in results]
    finally:
        conn.close()


@router.get("/lookup/{symbol}", response_model=StockSummary)
def lookup_single_ticker(symbol: str):
    conn = get_connection()
    try:
        item = lookup_ticker(conn, symbol)
        if not item:
            raise HTTPException(status_code=404, detail=f"No data found for ticker {symbol.upper()}")
        return row_to_summary(item)
    finally:
        conn.close()
