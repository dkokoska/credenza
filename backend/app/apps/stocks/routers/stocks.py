from datetime import datetime, timezone
import json
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query

from ..db import get_alpha_connection as get_connection, resolve_alpha_db_path
from ..alexandria_intel import (
    fetch_ticker_alt_data,
    get_cached_quiver_badges_map,
    get_ticker_alt_data_cached,
    preview_book_quiver_refresh,
    run_book_quiver_refresh,
)
from ..alerts import dismiss_all_stock_alerts, dismiss_stock_alert, get_stock_alerts
from ..durability import (
    cancel_valuation_upgrade_job,
    get_stock_durability,
    get_valuation_upgrade_status,
    refresh_valuations_batch,
    start_valuation_upgrade_job,
)
from ..filings import (
    analyze_earnings_call,
    diff_sec_filings,
    discover_official_youtube_channel,
    get_cached_call_analysis,
    get_cached_filing_diff,
    get_sec_filings_for_stock,
    search_earnings_call_videos,
    summarize_sec_filing,
)
from ..finra import get_finra_short_flow
from ..finnhub import get_finnhub_pulse
from ..federal_contracts import get_federal_contracts_for_stock
from ..fundamental_charts import (
    delete_saved_fundamental_chart,
    get_fundamental_chart_data,
    list_saved_fundamental_charts,
    save_fundamental_chart,
)
from ..retail_buzz import get_retail_buzz_for_symbol
from ..schema import (
    compute_live_model_metrics,
    get_cached_company_profile,
    get_cached_memo_ratings,
    get_price_target_calibration,
    get_score_deltas_7d,
    get_score_history,
    get_settings,
    record_score_snapshot,
    upsert_company_profile,
)
from ..market_data import (
    fetch_chart_series,
    fetch_stock_catalysts,
    fetch_yahoo_ticker_data,
    get_hydration_status,
    refresh_single_stock,
    refresh_watchlist_prices,
    refresh_watchlist_stocks,
    start_fundamentals_hydration,
)
from ..markets import get_cached_markets_state, get_markets_overview
from ..models import (
    CatalystsResponse,
    CompareRequest,
    EarningsCallAnalysisResponse,
    EarningsCallAnalyzeRequest,
    EarningsCallSearchResponse,
    FilingBriefResponse,
    FinnhubPulseResponse,
    FinraShortFlowResponse,
    GuardrailSettings,
    GuardrailStatusResponse,
    GuardrailVerifyRequest,
    GuardrailVerifyResponse,
    NotesUpdate,
    OfficialYouTubeChannelResponse,
    SecFilingDiffRequest,
    SecFilingDiffResponse,
    SecFilingsResponse,
    SecFilingSummarizeRequest,
    StockAlertsResponse,
    StockDetailResponse,
    StockDurabilityResponse,
    StockSummary,
    SymbolRetailBuzzResponse,
    TacticalSignalsResponse,
    UniversePackInfo,
    ValuationBatchRequest,
    ValuationUpgradeStatusResponse,
)
from ..scoring import rescore_all_stocks, score_stock
from ..screener import lookup_ticker
from ..sp500_seeder import seed_sp500_into_db
from ..tactical import (
    compute_tactical_horizon,
    compute_universe_tactical_map,
    evaluate_symbol_entry_guard,
    scan_bargain_radar,
)
from ..lean_guardrails import (
    DEFAULT_MAX_POSITION_BPS,
    get_guardrail_engine_status,
    get_saved_guardrail_defaults,
    resolve_live_endgame_inputs,
    resolve_live_trade_inputs,
    save_guardrail_defaults,
    verify_guardrails,
)
from ..universe_packs import list_universe_packs, seed_universe_pack
from ..news import get_recent_form4_symbols, get_wsj_news_for_stock

router = APIRouter(prefix="/api", tags=["stocks"])

_CATALYSTS_LOCK = threading.Lock()
_CATALYSTS_CACHE: Dict[Tuple[str, str], Tuple[datetime, CatalystsResponse]] = {}
_CATALYSTS_TTL_SECONDS = 900
_CATALYSTS_MAX_ENTRIES = 200


def row_to_summary(row: sqlite3.Row | Dict[str, Any]) -> StockSummary:
    d = dict(row)
    breakdown = d.get("score_breakdown") or []
    top_reasons = d.get("top_reasons") or []
    raw_json = d.pop("score_breakdown_json", None)
    if raw_json and not breakdown:
        try:
            parsed = json.loads(raw_json)
            breakdown = parsed.get("breakdown", [])
            top_reasons = parsed.get("top_reasons", [])
        except Exception:
            pass
    d["score_breakdown"] = breakdown
    d["top_reasons"] = top_reasons
    d["notes"] = d.get("notes") or ""
    d["data_source"] = d.get("data_source") or "snapshot"
    d["model_pt_is_custom"] = bool(d.get("model_pt_is_custom"))
    vol = d.get("volume")
    avg_vol = d.get("avg_vol")
    if vol is not None and avg_vol is not None and float(avg_vol) > 0:
        d["rel_volume"] = round(float(vol) / float(avg_vol), 2)
    live_up, live_rr = compute_live_model_metrics(
        d.get("price"),
        d.get("model_bear_target"),
        d.get("model_base_target"),
    )
    if live_up is not None:
        d["model_upside_pct"] = live_up
        d["model_asymmetry_rr"] = live_rr
    elif live_rr is not None:
        d["model_asymmetry_rr"] = live_rr
    return StockSummary(**d)


@router.get("/stocks", response_model=List[StockSummary])
def list_watchlist_stocks():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT * FROM stocks
            WHERE is_benchmark = 0 AND in_watchlist = 1
            ORDER BY COALESCE(composite_score, 0) DESC, symbol ASC
            """
        ).fetchall()
        deltas = get_score_deltas_7d(conn)
        form4_syms = get_recent_form4_symbols()
        memo_map = get_cached_memo_ratings(conn)
        try:
            tactical_map = compute_universe_tactical_map(conn)
        except Exception:
            tactical_map = {}
        results = []
        for r in rows:
            summary = row_to_summary(r)
            summary.score_delta_7d = deltas.get(summary.symbol)
            summary.has_recent_form4 = summary.symbol in form4_syms
            if memo := memo_map.get(summary.symbol):
                summary.ai_verdict = memo.get("ai_verdict")
                summary.ai_conviction = memo.get("ai_conviction")
                summary.ai_memo_at = memo.get("ai_memo_at")
            if tac := tactical_map.get(summary.symbol.upper()):
                summary.bargain_score = tac.get("bargain_score")
                summary.knife_status = tac.get("knife_status")
                summary.knife_label = tac.get("knife_label")
                summary.recommended_tranche_label = tac.get("recommended_tranche_label")
                summary.tactical_top_trigger = tac.get("tactical_top_trigger")
                summary.tactical_triggers = list(tac.get("tactical_triggers") or [])
            results.append(summary)
        return results
    finally:
        conn.close()


@router.get("/benchmarks", response_model=List[StockSummary])
def list_benchmarks():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT * FROM stocks
            WHERE is_benchmark = 1
            ORDER BY CASE symbol
                WHEN 'SPX:IND' THEN 0
                WHEN 'COMP:IND' THEN 1
                WHEN 'DJI' THEN 2
                WHEN 'BTC-USD' THEN 3
                WHEN 'GC=F' THEN 4
                WHEN 'CL=F' THEN 5
                ELSE 6
            END, symbol ASC
            """
        ).fetchall()
        return [row_to_summary(r) for r in rows]
    finally:
        conn.close()


@router.post("/stocks/refresh")
def refresh_all():
    conn = get_connection()
    try:
        return refresh_watchlist_stocks(conn)
    finally:
        conn.close()


@router.post("/stocks/refresh-prices")
def refresh_prices():
    conn = get_connection()
    try:
        return refresh_watchlist_prices(conn)
    finally:
        conn.close()


@router.post("/stocks/refresh-valuations")
def refresh_valuations(payload: ValuationBatchRequest):
    symbols = [s.strip().upper() for s in (payload.symbols or []) if s and s.strip()]
    if not symbols:
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT symbol FROM portfolio_holdings
                UNION
                SELECT symbol FROM prebuy_items
                """
            ).fetchall()
            symbols = [str(r["symbol"]).upper() for r in rows]
        finally:
            conn.close()
    return refresh_valuations_batch(symbols, force_refresh=payload.force_refresh)


@router.get("/stocks/upgrade-cycle-pts/status", response_model=ValuationUpgradeStatusResponse)
def get_upgrade_cycle_pts_status():
    return get_valuation_upgrade_status()


@router.post("/stocks/upgrade-cycle-pts", response_model=ValuationUpgradeStatusResponse)
def start_upgrade_cycle_pts(payload: ValuationBatchRequest):
    symbols = [s.strip().upper() for s in (payload.symbols or []) if s and s.strip()]
    return start_valuation_upgrade_job(
        symbols=symbols or None,
        limit=payload.limit,
        force_refresh=payload.force_refresh,
        stale_days=payload.stale_days,
    )


@router.post("/stocks/upgrade-cycle-pts/cancel", response_model=ValuationUpgradeStatusResponse)
def cancel_upgrade_cycle_pts():
    return cancel_valuation_upgrade_job()


@router.post("/stocks/recalc-baseline-pts")
def recalc_baseline_pts():
    from ..price_target import backfill_baseline_price_targets

    conn = get_connection()
    try:
        recalculated = backfill_baseline_price_targets(
            conn, force_non_custom=True, include_upgraded=True
        )
        return {"recalculated": recalculated}
    finally:
        conn.close()


@router.post("/stocks/seed-sp500")
def seed_sp500_watchlist():
    conn = get_connection()
    try:
        seeded = seed_sp500_into_db(conn)
        refreshed = refresh_watchlist_stocks(conn)
        return {**seeded, "refreshed": refreshed.get("refreshed", 0), "failed": refreshed.get("failed", 0)}
    finally:
        conn.close()


@router.post("/stocks/hydrate-fundamentals")
def hydrate_fundamentals(only_missing: bool = Query(default=True)):
    return start_fundamentals_hydration(only_missing=only_missing)


@router.get("/stocks/hydrate-status")
def hydrate_status():
    return get_hydration_status()


@router.post("/stocks/compare", response_model=List[StockSummary])
def compare_stocks(payload: CompareRequest):
    seen = set()
    symbols: List[str] = []
    for s in payload.symbols:
        sym = s.strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            symbols.append(sym)
        if len(symbols) >= 4:
            break

    conn = get_connection()
    try:
        deltas = get_score_deltas_7d(conn)
        form4_syms = get_recent_form4_symbols()
        memo_map = get_cached_memo_ratings(conn)
        results: List[StockSummary] = []
        for sym in symbols:
            row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
            if row:
                summary = row_to_summary(row)
                if (
                    not summary.is_benchmark
                    and (
                        summary.data_source in ("sp500_seed", "pack_seed")
                        or (summary.market_cap is None and summary.pe_fwd is None)
                    )
                ):
                    _, updated = refresh_single_stock(conn, sym)
                    if updated:
                        summary = row_to_summary(updated)
                summary.score_delta_7d = deltas.get(summary.symbol)
                summary.has_recent_form4 = summary.symbol in form4_syms
                if memo := memo_map.get(summary.symbol):
                    summary.ai_verdict = memo.get("ai_verdict")
                    summary.ai_conviction = memo.get("ai_conviction")
                    summary.ai_memo_at = memo.get("ai_memo_at")
                results.append(summary)
            else:
                looked = lookup_ticker(conn, sym)
                if looked:
                    summary = StockSummary(**looked)
                    summary.score_delta_7d = deltas.get(summary.symbol)
                    summary.has_recent_form4 = summary.symbol in form4_syms
                    if memo := memo_map.get(summary.symbol):
                        summary.ai_verdict = memo.get("ai_verdict")
                        summary.ai_conviction = memo.get("ai_conviction")
                        summary.ai_memo_at = memo.get("ai_memo_at")
                    results.append(summary)
        return results
    finally:
        conn.close()


@router.get("/stocks/alerts", response_model=StockAlertsResponse)
def read_stock_alerts():
    conn = get_connection()
    try:
        return get_stock_alerts(conn)
    finally:
        conn.close()


@router.post("/stocks/alerts/dismiss-all", response_model=StockAlertsResponse)
def dismiss_all_alerts_endpoint():
    conn = get_connection()
    try:
        return dismiss_all_stock_alerts(conn)
    finally:
        conn.close()


@router.post("/stocks/alerts/{alert_id:path}/dismiss", response_model=StockAlertsResponse)
def dismiss_alert_endpoint(alert_id: str):
    conn = get_connection()
    try:
        return dismiss_stock_alert(conn, alert_id)
    finally:
        conn.close()


@router.get("/stocks/tactical-signals", response_model=TacticalSignalsResponse)
def read_tactical_signals(
    symbol: Optional[str] = Query(default=None),
    limit: int = Query(default=24, ge=1, le=100),
    live_markets: bool = Query(default=True),
    force_refresh: bool = Query(default=False),
):
    ov, frames = get_cached_markets_state()
    if force_refresh or (ov is None and live_markets):
        try:
            ov = get_markets_overview(force_refresh=force_refresh)
            _, frames = get_cached_markets_state()
        except Exception:
            pass

    conn = get_connection()
    try:
        outlook = compute_tactical_horizon(conn, frames=frames, overview=ov)
        radar = scan_bargain_radar(conn, tactical_outlook=outlook, limit=limit)
        guard = (
            evaluate_symbol_entry_guard(conn, symbol, tactical_outlook=outlook)
            if symbol and symbol.strip()
            else None
        )
        return TacticalSignalsResponse(
            tactical_outlook=outlook,
            bargains=radar["bargains"],
            summary=radar["summary"],
            symbol_guard=guard,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
    finally:
        conn.close()


@router.get("/stocks/universe-packs", response_model=List[UniversePackInfo])
def get_universe_packs():
    conn = get_connection()
    try:
        return list_universe_packs(conn)
    finally:
        conn.close()


@router.post("/stocks/universe-packs/{pack_id}/seed")
def seed_universe_pack_endpoint(pack_id: str):
    conn = get_connection()
    try:
        return seed_universe_pack(conn, pack_id, fetch_live=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/valuation/calibration")
def get_valuation_calibration(min_age_days: int = Query(default=30, ge=1, le=365)):
    conn = get_connection()
    try:
        return get_price_target_calibration(conn, min_age_days=min_age_days)
    finally:
        conn.close()


@router.get("/stocks/alt-data/badges")
def read_quiver_badges():
    """Return 0-credit cached smart-money badges map for Portfolio & Pre-Buy pills."""
    return {
        "badges": get_cached_quiver_badges_map(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/stocks/alt-data/book-preview")
def read_book_quiver_preview(
    sections: str = Query(default="targets,institutions,congress"),
):
    sec_list = [s.strip().lower() for s in (sections or "").split(",") if s.strip()]
    conn = get_connection()
    try:
        return preview_book_quiver_refresh(conn, sections=sec_list or ("targets", "institutions", "congress"))
    finally:
        conn.close()


@router.post("/stocks/alt-data/book-refresh")
def execute_book_quiver_refresh(payload: Optional[Dict[str, Any]] = None):
    body = payload or {}
    secs = body.get("sections") or ["targets", "institutions", "congress"]
    max_cr = body.get("max_credits")
    conn = get_connection()
    try:
        return run_book_quiver_refresh(
            conn,
            sections=secs,
            max_credits=int(max_cr) if max_cr is not None else None,
        )
    finally:
        conn.close()


@router.get("/stocks/fundamentals/chart")
def read_fundamental_chart(
    symbols: str = Query(..., description="Comma-separated ticker symbols (up to 5)"),
    force_refresh: bool = Query(default=False),
):
    sym_list = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()]
    if not sym_list:
        raise HTTPException(status_code=400, detail="At least one symbol is required")
    conn = get_connection()
    try:
        return get_fundamental_chart_data(conn, sym_list, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/stocks/fundamentals/saved")
def read_saved_fundamental_charts():
    conn = get_connection()
    try:
        return {"items": list_saved_fundamental_charts(conn)}
    finally:
        conn.close()


@router.post("/stocks/fundamentals/saved")
def create_saved_fundamental_chart(payload: Dict[str, Any]):
    name = str((payload or {}).get("name") or "").strip()
    config = (payload or {}).get("config") or {}
    if not name:
        raise HTTPException(status_code=400, detail="Chart name is required")
    if not isinstance(config, dict):
        raise HTTPException(status_code=400, detail="config must be an object")
    conn = get_connection()
    try:
        return save_fundamental_chart(conn, name=name, config=config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/stocks/fundamentals/saved/{chart_id}")
def remove_saved_fundamental_chart(chart_id: str):
    conn = get_connection()
    try:
        deleted = delete_saved_fundamental_chart(conn, chart_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Saved chart not found")
        return {"ok": True, "id": chart_id}
    finally:
        conn.close()


@router.get("/stocks/{symbol}", response_model=StockDetailResponse)
def get_stock_detail(symbol: str, period: str = Query(default="1Y")):
    sym = symbol.strip().upper()
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        if row:
            stock_summary = row_to_summary(row)
            if (
                not stock_summary.is_benchmark
                and (
                    stock_summary.data_source in ("sp500_seed", "pack_seed")
                    or (stock_summary.market_cap is None and stock_summary.pe_fwd is None)
                )
            ):
                _, updated = refresh_single_stock(conn, sym)
                if updated:
                    stock_summary = row_to_summary(updated)
            yahoo_sym = stock_summary.yahoo_symbol or sym
        else:
            looked = lookup_ticker(conn, sym)
            if not looked:
                raise HTTPException(status_code=404, detail=f"Ticker {sym} not found")
            stock_summary = StockSummary(**looked)
            yahoo_sym = stock_summary.yahoo_symbol or sym

        chart = fetch_chart_series(
            yahoo_sym,
            period=period,
            fallback={
                "change_pct": stock_summary.change_pct,
                "perf_3m": stock_summary.perf_3m,
                "perf_3y": stock_summary.perf_3y,
            },
        )
        performance = chart.pop("performance", {})
        technical_overview = chart.pop("technical_overview", {})
        history = get_score_history(conn, sym)
        stock_summary.has_recent_form4 = stock_summary.symbol in get_recent_form4_symbols()
        stock_summary.score_delta_7d = get_score_deltas_7d(conn).get(stock_summary.symbol)
        if memo := get_cached_memo_ratings(conn).get(stock_summary.symbol):
            stock_summary.ai_verdict = memo.get("ai_verdict")
            stock_summary.ai_conviction = memo.get("ai_conviction")
            stock_summary.ai_memo_at = memo.get("ai_memo_at")
        cached_profile = get_cached_company_profile(conn, sym)
        return StockDetailResponse(
            stock=stock_summary,
            chart=chart,
            performance=performance,
            technical_overview=technical_overview,
            score_history=history,
            company_profile=cached_profile,
        )
    finally:
        conn.close()


@router.get("/stocks/{symbol}/catalysts", response_model=CatalystsResponse)
def get_stock_catalysts(symbol: str, force_refresh: bool = Query(default=False)):
    sym = symbol.strip().upper()
    cache_key = (str(resolve_alpha_db_path()), sym)
    now = datetime.now(timezone.utc)
    if not force_refresh:
        with _CATALYSTS_LOCK:
            entry = _CATALYSTS_CACHE.get(cache_key)
            if entry is not None:
                cached_ts, cached_resp = entry
                if (now - cached_ts).total_seconds() < _CATALYSTS_TTL_SECONDS:
                    return cached_resp
                _CATALYSTS_CACHE.pop(cache_key, None)

    conn = get_connection()
    try:
        row = conn.execute("SELECT symbol, yahoo_symbol, name FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        yahoo_sym = (row["yahoo_symbol"] or sym) if row else sym
        company_name = row["name"] if row else None
        data = fetch_stock_catalysts(yahoo_sym)
        live_profile = data.get("company_profile")
        if live_profile:
            upsert_company_profile(conn, sym, live_profile, commit=True)
            effective_profile = live_profile
        else:
            effective_profile = get_cached_company_profile(conn, sym)
        profile = effective_profile or {}
        long_name = profile.get("company_name")
        backfill_name = None
        if long_name and (
            not company_name
            or company_name.strip().upper() == sym
            or len(long_name) > len(company_name.strip())
        ):
            backfill_name = long_name

        if row and (
            data.get("next_earnings_date")
            or profile.get("sector")
            or profile.get("industry")
            or backfill_name
        ):
            conn.execute(
                """
                UPDATE stocks
                SET next_earnings_date = COALESCE(?, next_earnings_date),
                    sector = COALESCE(NULLIF(sector, ''), ?),
                    industry = COALESCE(NULLIF(industry, ''), ?),
                    name = COALESCE(?, name)
                WHERE symbol = ?
                """,
                (
                    data.get("next_earnings_date"),
                    profile.get("sector"),
                    profile.get("industry"),
                    backfill_name,
                    sym,
                ),
            )
            conn.commit()
            if backfill_name:
                company_name = backfill_name

        yahoo_news = data.get("news", [])
        wsj_news: List[Dict[str, Any]] = []
        try:
            wsj_news = get_wsj_news_for_stock(
                sym,
                name=company_name,
                conn=conn,
                limit=6,
                direct_only=True,
            )
        except Exception:
            wsj_news = []

        seen_titles = {item.get("title", "").strip().lower() for item in wsj_news}
        merged_news = list(wsj_news)
        for item in yahoo_news:
            t_key = (item.get("title") or "").strip().lower()
            if t_key and t_key in seen_titles:
                continue
            merged_news.append(item)

        resp = CatalystsResponse(
            symbol=sym,
            next_earnings_date=data.get("next_earnings_date"),
            earnings_history=data.get("earnings_history", []),
            news=merged_news,
            analyst_targets=data.get("analyst_targets"),
            company_profile=effective_profile,
            financials_annual=data.get("financials_annual", []),
            financials_quarterly=data.get("financials_quarterly", []),
            dividend_events=data.get("dividend_events", []),
        )
        has_data = any(
            [
                resp.next_earnings_date,
                resp.earnings_history,
                resp.news,
                resp.analyst_targets,
                resp.company_profile,
                resp.financials_annual,
                resp.financials_quarterly,
            ]
        )
        if has_data:
            with _CATALYSTS_LOCK:
                expired = [
                    k
                    for k, (ts, _) in _CATALYSTS_CACHE.items()
                    if (now - ts).total_seconds() >= _CATALYSTS_TTL_SECONDS
                ]
                for k in expired:
                    _CATALYSTS_CACHE.pop(k, None)
                while len(_CATALYSTS_CACHE) >= _CATALYSTS_MAX_ENTRIES:
                    oldest_key = min(_CATALYSTS_CACHE, key=lambda k: _CATALYSTS_CACHE[k][0])
                    _CATALYSTS_CACHE.pop(oldest_key, None)
                _CATALYSTS_CACHE[cache_key] = (now, resp)
        return resp
    finally:
        conn.close()


@router.post("/stocks/{symbol}/refresh", response_model=StockSummary)
def refresh_one_stock(symbol: str):
    sym = symbol.strip().upper()
    conn = get_connection()
    try:
        ok, updated = refresh_single_stock(conn, sym)
        if updated:
            return row_to_summary(updated)
        looked = lookup_ticker(conn, sym)
        if looked:
            return StockSummary(**looked)
        raise HTTPException(status_code=404, detail=f"Ticker {sym} not found in database")
    finally:
        conn.close()


@router.post("/stocks/{symbol}", response_model=StockSummary)
def add_to_watchlist(symbol: str):
    sym = symbol.strip().upper()
    conn = get_connection()
    try:
        existing = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        settings = get_settings(conn)
        now = datetime.now(timezone.utc).isoformat()

        if existing:
            conn.execute("UPDATE stocks SET in_watchlist = 1 WHERE symbol = ?", (sym,))
            conn.commit()
            _, updated = refresh_single_stock(conn, sym)
            row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
            return row_to_summary(row)

        fetched = fetch_yahoo_ticker_data(sym)
        if not fetched.get("ok"):
            raise HTTPException(status_code=404, detail=f"Could not find market data for {sym}")

        data: Dict[str, Any] = {
            "symbol": sym,
            "yahoo_symbol": sym,
            "is_benchmark": 0,
            "in_watchlist": 1,
            "notes": "",
            "data_source": "yahoo_live",
            "last_updated": now,
            **fetched.get("fields", {}),
        }
        if not data.get("name"):
            data["name"] = sym
        scored = score_stock(data, settings)
        data["composite_score"] = scored["composite_score"]
        data["valuation_score"] = scored["valuation_score"]
        data["growth_score"] = scored["growth_score"]
        data["health_score"] = scored["health_score"]
        data["technical_score"] = scored["technical_score"]
        data["signal_tier"] = scored["signal_tier"]
        data["score_breakdown_json"] = json.dumps({
            "breakdown": scored["score_breakdown"],
            "top_reasons": scored["top_reasons"],
        })

        cols = list(data.keys())
        placeholders = ", ".join(["?"] * len(cols))
        conn.execute(
            f"INSERT INTO stocks ({', '.join(cols)}) VALUES ({placeholders})",
            [data[c] for c in cols],
        )
        record_score_snapshot(
            conn,
            sym,
            data.get("composite_score"),
            data.get("price"),
            data.get("signal_tier"),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        return row_to_summary(row)
    finally:
        conn.close()


@router.delete("/stocks/{symbol}")
def remove_from_watchlist(symbol: str):
    sym = symbol.strip().upper()
    conn = get_connection()
    try:
        row = conn.execute("SELECT symbol FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Ticker {sym} not found")
        conn.execute("UPDATE stocks SET in_watchlist = 0 WHERE symbol = ?", (sym,))
        conn.commit()
        return {"removed": sym}
    finally:
        conn.close()


@router.put("/stocks/{symbol}/notes")
def update_stock_notes(symbol: str, payload: NotesUpdate):
    sym = symbol.strip().upper()
    conn = get_connection()
    try:
        row = conn.execute("SELECT symbol FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        if not row:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, yahoo_symbol, name, is_benchmark, in_watchlist, notes, data_source, last_updated
                ) VALUES (?, ?, ?, 0, 0, ?, 'yahoo_live', ?)
                """,
                (sym, sym, sym, payload.notes, now),
            )
        else:
            conn.execute("UPDATE stocks SET notes = ? WHERE symbol = ?", (payload.notes, sym))
        conn.commit()
        return {"symbol": sym, "notes": payload.notes}
    finally:
        conn.close()


@router.get("/stocks/{symbol}/filings", response_model=SecFilingsResponse)
def list_stock_filings(symbol: str, force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_sec_filings_for_stock(conn, symbol, force_refresh=force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/stocks/{symbol}/filings/summarize", response_model=FilingBriefResponse)
def summarize_stock_filing(symbol: str, payload: SecFilingSummarizeRequest):
    conn = get_connection()
    try:
        return summarize_sec_filing(
            conn,
            symbol=symbol,
            accession_number=payload.accession_number,
            form=payload.form,
            primary_document=payload.primary_document,
            filing_url=payload.filing_url,
            filing_date=payload.filing_date,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/{symbol}/earnings-call/search", response_model=EarningsCallSearchResponse)
def search_stock_earnings_calls(
    symbol: str,
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=8, ge=1, le=15),
):
    conn = get_connection()
    try:
        return search_earnings_call_videos(conn, symbol=symbol, query=q, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/{symbol}/earnings-call", response_model=Optional[EarningsCallAnalysisResponse])
def read_cached_earnings_call(symbol: str):
    conn = get_connection()
    try:
        return get_cached_call_analysis(conn, symbol)
    finally:
        conn.close()


@router.post("/stocks/{symbol}/earnings-call", response_model=EarningsCallAnalysisResponse)
def analyze_stock_earnings_call(symbol: str, payload: EarningsCallAnalyzeRequest):
    conn = get_connection()
    try:
        return analyze_earnings_call(
            conn,
            symbol=symbol,
            transcript_text=payload.transcript_text,
            youtube_url=payload.youtube_url,
            quarter_label=payload.quarter_label,
            force_refresh=payload.force_refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/{symbol}/official-youtube", response_model=OfficialYouTubeChannelResponse)
def get_official_youtube_channel(
    symbol: str,
    website: Optional[str] = Query(default=None),
    force_refresh: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return discover_official_youtube_channel(
            conn,
            symbol=symbol,
            website=website,
            force_refresh=force_refresh,
        )
    finally:
        conn.close()


@router.get("/stocks/{symbol}/durability", response_model=StockDurabilityResponse)
def read_stock_durability(symbol: str, force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_stock_durability(conn, symbol, force_refresh=force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/{symbol}/filings/diff", response_model=Optional[SecFilingDiffResponse])
def read_cached_stock_filing_diff(symbol: str, form: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        return get_cached_filing_diff(conn, symbol, form=form)
    finally:
        conn.close()


@router.post("/stocks/{symbol}/filings/diff", response_model=SecFilingDiffResponse)
def run_stock_filing_diff(symbol: str, payload: SecFilingDiffRequest):
    conn = get_connection()
    try:
        return diff_sec_filings(
            conn,
            symbol=symbol,
            form=payload.form,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/guardrails/status", response_model=GuardrailStatusResponse)
def read_guardrails_status():
    return get_guardrail_engine_status()


@router.get("/stocks/guardrails/defaults", response_model=GuardrailSettings)
def read_guardrail_defaults():
    conn = get_connection()
    try:
        return GuardrailSettings(**get_saved_guardrail_defaults(conn))
    finally:
        conn.close()


@router.put("/stocks/guardrails/defaults", response_model=GuardrailSettings)
def update_guardrail_defaults(payload: GuardrailSettings):
    conn = get_connection()
    try:
        saved = save_guardrail_defaults(conn, payload.model_dump())
        return GuardrailSettings(**saved)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/stocks/guardrails/verify", response_model=GuardrailVerifyResponse)
def verify_stock_guardrails(payload: GuardrailVerifyRequest):
    conn = get_connection()
    try:
        saved = get_saved_guardrail_defaults(conn)
        symbol = payload.symbol
        cash_usd = float(payload.cash_usd or 0.0)
        portfolio_total_usd = float(payload.portfolio_total_usd or 0.0)
        existing_position_usd = float(payload.existing_position_usd or 0.0)
        max_position_bps = payload.max_position_bps
        wants_trade_check = (
            payload.use_live_portfolio
            or payload.trade_amount_usd > 0
            or payload.portfolio_total_usd is not None
            or payload.existing_position_usd is not None
            or payload.cash_usd is not None
            or (payload.plan is None and payload.endgame is None and not payload.use_live_endgame)
        )
        if payload.min_cash_buffer_usd is not None:
            min_cash_buffer_usd = float(payload.min_cash_buffer_usd)
        elif wants_trade_check:
            min_cash_buffer_usd = float(saved["min_cash_buffer_usd"])
        else:
            min_cash_buffer_usd = 0.0

        if payload.use_live_portfolio:
            live_trade = resolve_live_trade_inputs(
                conn,
                symbol=symbol,
                max_position_bps=max_position_bps,
            )
            symbol = live_trade["symbol"]
            if payload.cash_usd is None:
                cash_usd = live_trade["cash_usd"]
            if payload.portfolio_total_usd is None:
                portfolio_total_usd = live_trade["portfolio_total_usd"]
            if payload.existing_position_usd is None:
                existing_position_usd = live_trade["existing_position_usd"]
            if max_position_bps is None:
                max_position_bps = live_trade["max_position_bps"]

        if max_position_bps is None:
            max_position_bps = int(round(float(saved["max_position_pct"]) * 100)) or DEFAULT_MAX_POSITION_BPS

        plan_dict: Optional[Dict[str, Any]] = None
        if payload.plan is not None:
            plan_dict = payload.plan.model_dump()
            if "min_rr_bps" not in payload.plan.model_fields_set:
                plan_dict["min_rr_bps"] = int(round(float(saved["min_rr"]) * 10000))

        endgame_dict = payload.endgame.model_dump() if payload.endgame is not None else None
        audited_year: Optional[int] = None
        audited_primary_age: Optional[int] = None

        if payload.use_live_endgame and endgame_dict is None:
            live_eg = resolve_live_endgame_inputs(
                conn,
                min_cash_months=payload.min_cash_months,
                irmaa_cliff_usd=payload.irmaa_cliff_usd,
            )
            endgame_dict = live_eg["endgame"]
            audited_year = live_eg["audited_year"]
            audited_primary_age = live_eg["audited_primary_age"]

        result = verify_guardrails(
            symbol=symbol,
            cash_usd=cash_usd,
            portfolio_total_usd=portfolio_total_usd,
            existing_position_usd=existing_position_usd,
            trade_amount_usd=payload.trade_amount_usd,
            max_position_bps=max_position_bps,
            min_cash_buffer_usd=min_cash_buffer_usd,
            plan=plan_dict,
            endgame=endgame_dict,
        )
        result["audited_year"] = audited_year
        result["audited_primary_age"] = audited_primary_age
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/{symbol}/finra-short", response_model=FinraShortFlowResponse)
def get_stock_finra_short_flow(symbol: str, force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_finra_short_flow(conn, symbol, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/stocks/{symbol}/federal-contracts")
def read_stock_federal_contracts(
    symbol: str,
    force_refresh: bool = Query(default=False),
    cache_only: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return get_federal_contracts_for_stock(
            conn,
            symbol,
            force_refresh=force_refresh,
            cache_only=cache_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/stocks/{symbol}/retail-buzz", response_model=SymbolRetailBuzzResponse)
def get_stock_retail_buzz(symbol: str, force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_retail_buzz_for_symbol(conn, symbol, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/stocks/{symbol}/finnhub-pulse", response_model=FinnhubPulseResponse)
def get_stock_finnhub_pulse(symbol: str, force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_finnhub_pulse(conn, symbol, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/stocks/{symbol}/alt-data")
def get_stock_alt_data(symbol: str):
    """Read cached Firecrawl Alexandria alt-data for a ticker (0 credits)."""
    return get_ticker_alt_data_cached(symbol)


@router.post("/stocks/{symbol}/alt-data/fetch")
def post_stock_alt_data_fetch(symbol: str, payload: Dict[str, Any]):
    """Explicitly fetch selected Alexandria alt-data sections (Quiver / Benzinga)."""
    sections = payload.get("sections") if isinstance(payload, dict) else None
    if not isinstance(sections, list) or not sections:
        raise HTTPException(status_code=400, detail="Provide a non-empty 'sections' list.")
    try:
        return fetch_ticker_alt_data(
            symbol,
            sections=[str(s) for s in sections],
            force=bool(payload.get("force", False)),
            allow_over_cap=bool(payload.get("allow_over_cap", False)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
