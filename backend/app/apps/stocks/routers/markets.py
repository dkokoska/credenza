from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from ..alexandria_intel import (
    get_cme_fedwatch,
    get_congress_tape,
    get_institution_leaderboard,
    get_politician_trades,
)
from ..frankfurter_fx import convert_ecb_fx, get_ecb_fx_snapshot
from ..federal_contracts import detect_congress_contract_convergences
from ..db import get_alpha_connection as get_connection
from ....core.alexandria_client import get_alexandria_budget_status
from ....core.database import get_connection as get_core_connection
from ..macro_engine import (
    generate_macro_forecast,
    get_cached_macro_forecast,
    get_macro_horizon,
)
from ..market_data import fetch_chart_series, fetch_extended_quotes
from ..ipo_radar import get_ipo_radar_data, get_lockup_map
from ..markets import get_markets_overview
from ..retail_buzz import get_retail_buzz_feed
from ..models import (
    AiBriefRequest,
    ExtendedQuotesResponse,
    MacroAiForecastResponse,
    MacroHorizonResponse,
    MarketChartResponse,
    MarketsOverviewResponse,
    RetailBuzzFeedResponse,
)

router = APIRouter(prefix="/api/markets", tags=["markets"])


@router.get("/overview", response_model=MarketsOverviewResponse)
def read_markets_overview(force_refresh: bool = Query(default=False)):
    return get_markets_overview(force_refresh=force_refresh)


@router.get("/macro-horizon", response_model=MacroHorizonResponse)
def read_macro_horizon(force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_macro_horizon(conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/ai-diffusion")
def read_ai_diffusion(force_refresh: bool = Query(default=False)):
    from ..ai_diffusion import get_ai_diffusion

    conn = get_connection()
    try:
        return get_ai_diffusion(conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/ai-credit")
def read_ai_credit(force_refresh: bool = Query(default=False)):
    from ..ai_credit import get_ai_credit

    conn = get_connection()
    try:
        return get_ai_credit(conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.post("/ai-credit/borrower/probe")
def probe_ai_credit_borrower_route(payload: dict):
    from ..ai_credit import probe_ai_credit_borrower

    query = str((payload or {}).get("query") or "").strip()
    ticker = (payload or {}).get("ticker")
    bucket = (payload or {}).get("bucket")
    conn = get_connection()
    try:
        return probe_ai_credit_borrower(conn, query=query, ticker=ticker, bucket=bucket)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/ai-credit/entrants/promote")
def promote_ai_credit_entrant_route(payload: dict):
    from ..ai_credit import promote_ai_credit_entrant

    conn = get_connection()
    try:
        return promote_ai_credit_entrant(conn, payload or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/ai-credit/entrants/dismiss")
def dismiss_ai_credit_entrant_route(payload: dict):
    from ..ai_credit import dismiss_ai_credit_entrant

    slug = str((payload or {}).get("slug") or "").strip()
    if not slug:
        raise HTTPException(status_code=400, detail="slug is required")
    conn = get_connection()
    try:
        dismissed = dismiss_ai_credit_entrant(conn, slug)
        return {"dismissed": dismissed}
    finally:
        conn.close()


@router.get("/ai-credit/borrower/{slug}")
def read_ai_credit_borrower(slug: str, force_refresh: bool = Query(default=False)):
    from ..ai_credit import get_ai_credit_borrower_detail

    conn = get_connection()
    try:
        return get_ai_credit_borrower_detail(conn, slug=slug, force_refresh=force_refresh)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown AI credit borrower: {slug}")
    finally:
        conn.close()


@router.delete("/ai-credit/borrower/{slug}")
def delete_ai_credit_borrower_route(slug: str):
    from ..ai_credit import delete_custom_ai_credit_borrower

    conn = get_connection()
    try:
        return delete_custom_ai_credit_borrower(conn, slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Custom borrower not found: {slug}")
    finally:
        conn.close()


@router.get("/fedwatch")
def read_cme_fedwatch(force_refresh: bool = Query(default=False)):
    return get_cme_fedwatch(force=force_refresh)


@router.get("/fx-ecb")
def read_ecb_fx_rates(force_refresh: bool = Query(default=False)):
    return get_ecb_fx_snapshot(force=force_refresh)


@router.get("/fx-convert")
def read_ecb_fx_convert(
    amount: float = Query(default=100.0, gt=0),
    from_ccy: str = Query(default="USD", min_length=3, max_length=3),
    to_ccy: str = Query(default="EUR", min_length=3, max_length=3),
):
    try:
        return convert_ecb_fx(amount, from_ccy, to_ccy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/alexandria/budget")
def read_alexandria_budget(include_remote: bool = Query(default=False)):
    conn = get_core_connection()
    try:
        return get_alexandria_budget_status(conn, fetch_remote_balance=include_remote)
    finally:
        conn.close()


@router.get("/macro-horizon/forecast", response_model=Optional[MacroAiForecastResponse])
def read_cached_macro_forecast():
    conn = get_connection()
    try:
        return get_cached_macro_forecast(conn)
    finally:
        conn.close()


@router.post("/macro-horizon/forecast", response_model=MacroAiForecastResponse)
def create_macro_forecast(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_macro_forecast(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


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


@router.get("/retail-buzz", response_model=RetailBuzzFeedResponse)
def read_retail_buzz(
    force_refresh: bool = Query(default=False),
    limit: int = Query(default=25, ge=5, le=100),
):
    conn = get_connection()
    try:
        return get_retail_buzz_feed(conn, force_refresh=force_refresh, limit=limit)
    finally:
        conn.close()


@router.get("/ipos")
def read_ipo_radar(force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_ipo_radar_data(conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/ipos/lockups-by-symbol")
def read_ipo_lockups_by_symbol(force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return {
            "lockups": get_lockup_map(conn, force_refresh=force_refresh),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    finally:
        conn.close()


@router.get("/congress-tape")
def read_congress_tape(
    force_refresh: bool = Query(default=False),
    cache_only: bool = Query(default=False),
):
    aconn = get_connection()
    try:
        return get_congress_tape(alpha_conn=aconn, force=force_refresh, cache_only=cache_only)
    finally:
        aconn.close()


@router.get("/congress-politician")
def read_congress_politician(
    name: str = Query(default=""),
    bioguide_id: str = Query(default=""),
    force_refresh: bool = Query(default=False),
):
    try:
        return get_politician_trades(name=name, bioguide_id=bioguide_id, force=force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/institution-leaderboard")
def read_institution_leaderboard(
    force_refresh: bool = Query(default=False),
    cache_only: bool = Query(default=False),
):
    return get_institution_leaderboard(force=force_refresh, cache_only=cache_only)


@router.get("/congress-contract-convergences")
def read_congress_contract_convergences():
    aconn = get_connection()
    try:
        return {
            "convergences": detect_congress_contract_convergences(aconn),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    finally:
        aconn.close()
