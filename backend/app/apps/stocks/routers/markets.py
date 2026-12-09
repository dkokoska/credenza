from fastapi import APIRouter, HTTPException, Query

from ..market_data import fetch_chart_series
from ..markets import get_markets_overview
from ..models import MarketChartResponse, MarketsOverviewResponse

router = APIRouter(prefix="/api/markets", tags=["markets"])


@router.get("/overview", response_model=MarketsOverviewResponse)
def read_markets_overview(force_refresh: bool = Query(default=False)):
    return get_markets_overview(force_refresh=force_refresh)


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
