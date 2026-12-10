from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from ..market_data import fetch_chart_series, fetch_extended_quotes
from ..markets import get_markets_overview
from ..models import ExtendedQuotesResponse, MarketChartResponse, MarketsOverviewResponse

router = APIRouter(prefix="/api/markets", tags=["markets"])


@router.get("/overview", response_model=MarketsOverviewResponse)
def read_markets_overview(force_refresh: bool = Query(default=False)):
    return get_markets_overview(force_refresh=force_refresh)


@router.get("/extended-quotes", response_model=ExtendedQuotesResponse)
def read_extended_quotes(
    symbols: str = Query(..., description="Comma-separated ticker symbols"),
    force_refresh: bool = Query(default=False),
):
    sym_list = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()]
    if not sym_list:
        raise HTTPException(status_code=400, detail="At least one symbol is required")
    quotes = fetch_extended_quotes(sym_list, force_refresh=force_refresh)
    return {
        "quotes": quotes,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/chart/{symbol:path}", response_model=MarketChartResponse)
def read_market_chart(symbol: str, period: str = Query(default="1Y")):
    sym = symbol.strip()
    if not sym:
        raise HTTPException(status_code=400, detail="Symbol is required")
    chart = fetch_chart_series(sym, period=period)
    performance = chart.pop("performance", {})
    technical_overview = chart.pop("technical_overview", {})
    if not chart.get("candles"):
        raise HTTPException(status_code=404, detail=f"No chart history available for {sym}")
    return MarketChartResponse(
        symbol=sym,
        chart=chart,
        performance=performance,
        technical_overview=technical_overview,
    )
