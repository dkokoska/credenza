from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import yfinance as yf

from .db import get_alpha_connection as get_connection
from .catalysts import (
    _EXCHANGE_LABELS,
    _build_financial_points,
    _extract_company_profile,
    _extract_dividend_events,
    _extract_financial_history,
    _extract_next_earnings_date,
    _format_fin_period,
    _lookup_stmt_row,
    _parse_news_items,
    _to_iso_date,
    fetch_stock_catalysts,
)
from .charts import (
    _downsample_candles_weekly,
    compute_performance_from_candles,
    fetch_chart_series,
)
from .schema import get_settings, record_score_snapshot, upsert_company_profile
from .scoring import score_stock
from .technicals import compute_technicals

_REFRESH_LOCK = threading.Lock()
_YF_DOWNLOAD_LOCK = threading.Lock()
YF_DOWNLOAD_MAX_THREADS = 8
_EXT_QUOTE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_EXT_QUOTE_LOCK = threading.Lock()
_EXT_QUOTE_TTL_SECONDS = 60.0
_MAX_EXT_QUOTE_ENTRIES = 512

UNIVERSE_PULSE_INTERVAL_SEC = 300.0
PORTFOLIO_SNAPSHOT_INTERVAL_SEC = 300.0
SMALL_WATCHLIST_FULL_THRESHOLD = 40
_LAST_UNIVERSE_PULSE_MONO: Optional[float] = None
_LAST_PORTFOLIO_SNAPSHOT_MONO: Optional[float] = None


def reset_price_pulse_state() -> None:
    """Reset in-memory pulse tier and snapshot cadence timers (used by tests)."""
    global _LAST_UNIVERSE_PULSE_MONO, _LAST_PORTFOLIO_SNAPSHOT_MONO
    _LAST_UNIVERSE_PULSE_MONO = None
    _LAST_PORTFOLIO_SNAPSHOT_MONO = None


def clear_extended_quote_cache() -> None:
    """Clear cached extended-hours / 23x5 quotes (used by tests and manual resets)."""
    with _EXT_QUOTE_LOCK:
        _EXT_QUOTE_CACHE.clear()


def invalidate_extended_quote_cache(symbols: Optional[List[str]] = None) -> None:
    """Invalidate cached extended-hours / live quotes for specific symbols (or all)."""
    if symbols is None:
        clear_extended_quote_cache()
        return
    with _EXT_QUOTE_LOCK:
        for raw in symbols:
            sym = str(raw or "").strip().upper()
            if sym:
                _EXT_QUOTE_CACHE.pop(sym, None)


def _safe_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if f != f:  # NaN
            return None
        return f
    except (ValueError, TypeError):
        return None


def _pick_first(*vals: Any) -> Optional[float]:
    for v in vals:
        n = _safe_num(v)
        if n is not None:
            return n
    return None


def _normalize_dividend_yield(info: Dict[str, Any], price: Optional[float]) -> Optional[float]:
    """Normalize Yahoo dividendYield into a decimal ratio (e.g. 0.0245 for 2.45%)."""
    raw_yield = _safe_num(info.get("dividendYield"))
    div_rate = _safe_num(info.get("dividendRate"))
    trailing_y = _safe_num(info.get("trailingAnnualDividendYield"))

    ref_yield: Optional[float] = None
    if div_rate is not None and div_rate > 0 and price is not None and price > 0:
        cand = div_rate / price
        if 0 < cand < 0.35:
            ref_yield = cand
    if ref_yield is None and trailing_y is not None and 0 < trailing_y < 0.35:
        ref_yield = trailing_y

    if raw_yield is None:
        return ref_yield
    if raw_yield <= 0:
        return 0.0

    if ref_yield is not None:
        div100 = raw_yield / 100.0
        return div100 if abs(div100 - ref_yield) <= abs(raw_yield - ref_yield) else raw_yield

    return raw_yield / 100.0 if raw_yield > 0.25 else raw_yield


def _extract_latest_quarterly_eps(ticker: Any) -> Tuple[Optional[float], Optional[float]]:
    """Return (eps_estimate, eps_actual) from the most recent reported quarter in earnings_history."""
    try:
        eh = getattr(ticker, "earnings_history", None)
        if eh is not None and hasattr(eh, "empty") and not eh.empty:
            df = eh.sort_index()
            for _, row in df.iloc[::-1].iterrows():
                est = _safe_num(row.get("epsEstimate"))
                act = _safe_num(row.get("epsActual"))
                if est is not None and act is not None:
                    return est, act
    except Exception:
        pass
    return None, None


def fetch_yahoo_ticker_data(yahoo_symbol: str) -> Dict[str, Any]:
    """Fetch quote, info fundamentals, and 3Y daily OHLCV + technicals from Yahoo Finance."""
    result: Dict[str, Any] = {"ok": False, "yahoo_symbol": yahoo_symbol, "fields": {}, "series": {}}
    try:
        ticker = yf.Ticker(yahoo_symbol)
        hist = ticker.history(period="3y", interval="1d")
        if hist is None or hist.empty:
            hist = ticker.history(period="1y", interval="1d")

        tech = compute_technicals(hist) if hist is not None and not hist.empty else {"latest": {}, "series": {}}
        latest_tech = tech.get("latest", {})
        result["series"] = tech.get("series", {})

        info: Dict[str, Any] = {}
        try:
            info = ticker.info or {}
        except Exception:
            info = {}

        # Derive price/change from latest candles if info is sparse
        price = _pick_first(info.get("currentPrice"), info.get("regularMarketPrice"))
        prev_close = _pick_first(info.get("previousClose"), info.get("regularMarketPreviousClose"))
        open_p = _pick_first(info.get("open"), info.get("regularMarketOpen"))
        day_low = _pick_first(info.get("dayLow"), info.get("regularMarketDayLow"))
        day_high = _pick_first(info.get("dayHigh"), info.get("regularMarketDayHigh"))
        vol = _pick_first(info.get("volume"), info.get("regularMarketVolume"))

        candles = result["series"].get("candles", [])
        if candles:
            last_c = candles[-1]
            if price is None:
                price = last_c["close"]
            if prev_close is None and len(candles) >= 2:
                prev_close = candles[-2]["close"]
            if open_p is None:
                open_p = last_c["open"]
            if day_low is None:
                day_low = last_c["low"]
            if day_high is None:
                day_high = last_c["high"]
            if vol is None:
                vol = last_c["volume"]

        change = (price - prev_close) if (price is not None and prev_close) else _safe_num(info.get("regularMarketChange"))
        change_pct = (change / prev_close) if (change is not None and prev_close) else None
        if change_pct is None and info.get("regularMarketChangePercent") is not None:
            raw_cp = _safe_num(info.get("regularMarketChangePercent"))
            if raw_cp is not None:
                change_pct = raw_cp / 100.0

        # 3M and 3Y performance from candles if missing
        perf_3m = None
        perf_3y = None
        if candles and price:
            if len(candles) >= 64:
                p_3m = candles[-64]["close"]
                if p_3m > 0:
                    perf_3m = (price - p_3m) / p_3m
            if len(candles) >= 250:
                p_start = candles[0]["close"]
                if p_start > 0 and len(candles) >= 650:
                    perf_3y = (price - p_start) / p_start

        # Free cash flow / Debt-to-FCF if available
        total_debt = _safe_num(info.get("totalDebt"))
        fcf = _safe_num(info.get("freeCashflow"))
        ocf = _safe_num(info.get("operatingCashflow"))
        debt_to_fcf = (total_debt / fcf) if (total_debt is not None and fcf and fcf > 0) else None
        mcap = _safe_num(info.get("marketCap"))
        price_to_cf = (mcap / ocf) if (mcap is not None and ocf and ocf > 0) else None
        total_cash = _safe_num(info.get("totalCash"))
        lt_debt_to_cap = None
        if total_debt is not None and mcap and mcap > 0:
            # Approximate LT debt to capital if Debt/Equity present
            dte = _safe_num(info.get("debtToEquity"))
            if dte is not None and dte >= 0:
                lt_debt_to_cap = (dte / 100.0) / (1.0 + (dte / 100.0))

        div_yield = _normalize_dividend_yield(info, price)
        q_eps_est, q_eps_act = _extract_latest_quarterly_eps(ticker)
        is_etf = str(info.get("quoteType") or "").upper() == "ETF"

        fields: Dict[str, Any] = {
            "name": info.get("shortName") or info.get("longName"),
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "price": price,
            "change": change,
            "change_pct": change_pct,
            "volume": vol,
            "avg_vol": _pick_first(info.get("averageVolume"), info.get("averageDailyVolume10Day")),
            "prev_close": prev_close,
            "open_price": open_p,
            "day_low": day_low,
            "day_high": day_high,
            "week52_low": _safe_num(info.get("fiftyTwoWeekLow")),
            "week52_high": _safe_num(info.get("fiftyTwoWeekHigh")),
            "market_cap": mcap,
            "pe_fwd": None if is_etf else _safe_num(info.get("forwardPE")),
            "peg_fwd": _pick_first(info.get("pegRatio"), info.get("trailingPegRatio")),
            "price_to_cf": price_to_cf,
            "eps_growth_fwd": _safe_num(info.get("earningsGrowth")),
            "revenue_fwd": _safe_num(info.get("revenueGrowth")),
            "eps_estimate": q_eps_est,
            "eps_actual": q_eps_act,
            "perf_3m": perf_3m,
            "perf_3y": perf_3y,
            "debt_to_fcf": debt_to_fcf,
            "total_cash": total_cash,
            "lt_debt_to_cap": lt_debt_to_cap,
            "beta_24m": _safe_num(info.get("beta")),
            "insider_pct": _safe_num(info.get("heldPercentInsiders")),
            "short_interest": _safe_num(info.get("shortPercentOfFloat")),
            "yield_fwd": div_yield,
            "div_rate_fwd": _safe_num(info.get("dividendRate")),
            "payout_ratio": _safe_num(info.get("payoutRatio")),
            "next_earnings_date": _extract_next_earnings_date(ticker, info),
            **latest_tech,
        }

        # Drop None values so snapshot data isn't overwritten by missing Yahoo fields
        result["fields"] = {k: v for k, v in fields.items() if v is not None}
        result["company_profile"] = _extract_company_profile(info)
        result["ok"] = bool(result["fields"]) or bool(candles)
        return result
    except Exception as exc:
        result["error"] = str(exc)
        return result


def refresh_single_stock(conn: sqlite3.Connection, symbol: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (symbol.upper(),)).fetchone()
    if not row:
        return False, None
    existing = dict(row)
    yahoo_sym = existing.get("yahoo_symbol") or existing["symbol"]
    fetched = fetch_yahoo_ticker_data(yahoo_sym)
    if not fetched.get("ok"):
        return False, existing

    fresh_row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (symbol.upper(),)).fetchone()
    if not fresh_row:
        return False, None
    existing = dict(fresh_row)
    merged = dict(existing)
    # Preserve Seeking Alpha snapshot metrics when Yahoo only provides rough approximations
    preserve_if_present = {
        "debt_to_fcf", "lt_debt_to_cap", "eps_growth_fwd", "revenue_fwd",
        "ebitda_fwd", "peg_fwd", "price_to_cf", "insider_pct", "short_interest",
        "yield_4y_avg", "payout_4y_avg", "div_growth_3y", "div_growth_5y",
        "div_years_growth", "div_consecutive_years",
    }
    for k, v in fetched["fields"].items():
        if k in preserve_if_present and existing.get(k) is not None and existing.get("data_source") != "yahoo_live":
            continue
        merged[k] = v

    if existing.get("data_source") == "yahoo_live" and "ebitda_fwd" not in fetched["fields"]:
        merged["ebitda_fwd"] = None

    merged["data_source"] = "hybrid_live" if existing.get("data_source") in ("seeking_alpha_import", "hybrid_live") else "yahoo_live"
    merged["last_updated"] = datetime.now(timezone.utc).isoformat()

    if not merged.get("is_benchmark"):
        settings = get_settings(conn)
        scored = score_stock(merged, settings)
        merged["composite_score"] = scored["composite_score"]
        merged["valuation_score"] = scored["valuation_score"]
        merged["growth_score"] = scored["growth_score"]
        merged["health_score"] = scored["health_score"]
        merged["technical_score"] = scored["technical_score"]
        merged["signal_tier"] = scored["signal_tier"]
        merged["score_breakdown_json"] = json.dumps({
            "breakdown": scored["score_breakdown"],
            "top_reasons": scored["top_reasons"],
        })

    updatable = [
        k for k in merged.keys()
        if k not in ("symbol", "notes")
    ]
    assignments = ", ".join(f"{col} = ?" for col in updatable)
    conn.execute(
        f"UPDATE stocks SET {assignments} WHERE symbol = ?",
        [merged[col] for col in updatable] + [merged["symbol"]],
    )
    if not merged.get("is_benchmark"):
        record_score_snapshot(
            conn,
            merged["symbol"],
            merged.get("composite_score"),
            merged.get("price"),
            merged.get("signal_tier"),
        )
    upsert_company_profile(conn, merged["symbol"], fetched.get("company_profile"), commit=False)
    conn.commit()
    invalidate_extended_quote_cache([merged["symbol"], yahoo_sym])
    try:
        if merged.get("model_updated_at") is None:
            from .durability import backfill_baseline_price_targets

            backfill_baseline_price_targets(conn)
            refetched = conn.execute(
                "SELECT * FROM stocks WHERE symbol = ?",
                (merged["symbol"],),
            ).fetchone()
            if refetched:
                merged = dict(refetched)
    except Exception:
        pass
    return True, merged


def _format_bar_date(idx_val: Any) -> str:
    try:
        if hasattr(idx_val, "strftime"):
            return str(idx_val.strftime("%Y-%m-%d"))
    except Exception:
        pass
    s = str(idx_val or "").strip()
    return s[:10] if len(s) >= 10 else ""


def _iso_to_et_date_str(iso_str: Optional[str]) -> Optional[str]:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        try:
            et_tz: Any = ZoneInfo("America/New_York")
        except Exception:
            et_tz = timezone(timedelta(hours=-5))
        return dt.astimezone(et_tz).date().isoformat()
    except Exception:
        return None


def _clean_download_frame(raw_df: Any) -> Any:
    """Drop empty rows while tagging any trailing NaN daily bar date in attrs."""
    trailing_nan_date: Optional[str] = None
    try:
        if raw_df is not None and not raw_df.empty and "Close" in raw_df.columns and len(raw_df) >= 2:
            closes = raw_df["Close"]
            last_close = _safe_num(closes.iloc[-1])
            if last_close is None:
                cand_date = _format_bar_date(raw_df.index[-1])
                last_valid_date: Optional[str] = None
                for pos in range(len(closes) - 2, -1, -1):
                    if _safe_num(closes.iloc[pos]) is not None:
                        last_valid_date = _format_bar_date(raw_df.index[pos])
                        break
                if cand_date and last_valid_date and cand_date > last_valid_date:
                    trailing_nan_date = cand_date
    except Exception:
        trailing_nan_date = None

    df = raw_df.dropna(how="all")
    if trailing_nan_date and not df.empty:
        df.attrs["trailing_nan_date"] = trailing_nan_date
    return df


def _detect_trailing_nan_date(df: Any) -> Optional[str]:
    """Detect trailing NaN daily bar date from cleaned attrs or raw Close series."""
    try:
        attr_val = df.attrs.get("trailing_nan_date") if hasattr(df, "attrs") else None
        if isinstance(attr_val, str) and attr_val:
            return attr_val
        if df is not None and not df.empty and "Close" in df.columns and len(df) >= 2:
            closes = df["Close"]
            if _safe_num(closes.iloc[-1]) is None:
                cand_date = _format_bar_date(df.index[-1])
                for pos in range(len(closes) - 2, -1, -1):
                    if _safe_num(closes.iloc[pos]) is not None:
                        last_valid_date = _format_bar_date(df.index[pos])
                        if cand_date and last_valid_date and cand_date > last_valid_date:
                            return cand_date
                        break
    except Exception:
        pass
    return None


def _load_priority_symbols_ordered(conn: sqlite3.Connection) -> List[str]:
    """Return deduplicated uppercase symbols ordered: holdings, benchmarks, prebuy."""
    ordered: List[str] = []
    seen: set[str] = set()
    queries = (
        "SELECT symbol FROM portfolio_holdings ORDER BY symbol ASC",
        "SELECT symbol FROM stocks WHERE is_benchmark = 1 ORDER BY symbol ASC",
        "SELECT symbol FROM prebuy_items ORDER BY symbol ASC",
    )
    for sql in queries:
        for r in conn.execute(sql).fetchall():
            if not r or not r[0]:
                continue
            sym = str(r[0]).strip().upper()
            if sym and sym not in seen:
                seen.add(sym)
                ordered.append(sym)
    return ordered


def _load_priority_symbols(conn: sqlite3.Connection) -> set[str]:
    """Return uppercase symbols in holdings, pre-buy staging, or benchmarks."""
    return set(_load_priority_symbols_ordered(conn))


def _sync_priority_live_quotes(
    conn: sqlite3.Connection,
    frames_by_sym: Dict[str, Any],
    targets: List[Tuple[str, str]],
) -> Tuple[Dict[str, str], Dict[str, Dict[str, Any]]]:
    """Detect trailing-NaN bars and refresh live quotes for all priority symbols."""
    trailing_nan_by_sym: Dict[str, str] = {}
    for sym, _ in targets:
        df = frames_by_sym.get(sym)
        if df is not None and not df.empty:
            nan_dt = _detect_trailing_nan_date(df)
            if nan_dt:
                trailing_nan_by_sym[sym] = nan_dt

    live_quotes: Dict[str, Dict[str, Any]] = {}
    priority_ordered = _load_priority_symbols_ordered(conn)
    sym_to_ysym = {str(s).upper(): (ys or s) for s, ys in targets}
    sync_req: List[Tuple[str, str]] = [
        (sym_up, sym_to_ysym[sym_up])
        for sym_up in priority_ordered
        if sym_up in sym_to_ysym
    ]
    if sync_req:
        try:
            for idx in range(0, len(sync_req), 60):
                chunk = sync_req[idx : idx + 60]
                raw_q = fetch_extended_quotes([ys for _, ys in chunk], force_refresh=True)
                for sym_up, ysym in chunk:
                    q = raw_q.get(str(ysym).upper()) or raw_q.get(sym_up)
                    if q:
                        live_quotes[sym_up] = q
        except Exception:
            pass
    return trailing_nan_by_sym, live_quotes


_repair_priority_nan_quotes = _sync_priority_live_quotes


def _apply_live_quote_overlay(
    q: Optional[Dict[str, Any]],
    last_bar_date: str,
    nan_date: Optional[str],
    price: float,
    prev_close: Optional[float],
    change: Optional[float],
    change_pct: Optional[float],
    open_price: Optional[float],
    day_high: Optional[float],
    day_low: Optional[float],
    volume: Optional[float],
    existing_open: Optional[float],
    existing_high: Optional[float],
    existing_low: Optional[float],
    existing_vol: Optional[float],
) -> Tuple[bool, float, Optional[float], Optional[float], Optional[float], Optional[float], Optional[float], Optional[float], Optional[float]]:
    """Overlay authoritative regular-session live quote fields when fresh."""
    q_px = _safe_num(q.get("regular_price")) if q else None
    q_dt = str(q.get("regular_market_date") or "") if q else ""
    if nan_date:
        is_fresh = bool(
            q and q_px is not None and q_px > 0 and (not q_dt or not last_bar_date or q_dt > last_bar_date)
        )
    else:
        is_fresh = bool(
            q and q_px is not None and q_px > 0 and (not q_dt or not last_bar_date or q_dt >= last_bar_date)
        )

    if not is_fresh or q is None or q_px is None:
        return (False, price, prev_close, change, change_pct, open_price, day_high, day_low, volume)

    price = q_px
    q_prev = _safe_num(q.get("regular_prev_close"))
    q_chg = _safe_num(q.get("regular_change"))
    q_chg_pct = _safe_num(q.get("regular_change_pct"))

    if q_prev is not None and q_prev > 0:
        prev_close = q_prev
    elif q_chg is not None and (price - q_chg) > 0:
        prev_close = price - q_chg

    if q_chg is not None:
        change = q_chg
    elif prev_close is not None and prev_close > 0:
        change = price - prev_close

    if q_chg_pct is not None:
        change_pct = q_chg_pct
    elif change is not None and prev_close is not None and prev_close > 0:
        change_pct = change / prev_close

    if nan_date:
        open_price = _safe_num(q.get("regular_open")) or existing_open or open_price
        day_high = _safe_num(q.get("regular_day_high")) or existing_high or day_high
        day_low = _safe_num(q.get("regular_day_low")) or existing_low or day_low
        volume = _safe_num(q.get("regular_volume")) or existing_vol or volume
    else:
        open_price = _safe_num(q.get("regular_open")) or open_price or existing_open
        day_high = _safe_num(q.get("regular_day_high")) or day_high or existing_high
        day_low = _safe_num(q.get("regular_day_low")) or day_low or existing_low
        volume = _safe_num(q.get("regular_volume")) or volume or existing_vol

    return (True, price, prev_close, change, change_pct, open_price, day_high, day_low, volume)


def safe_yf_download(tickers: Any, **kwargs: Any) -> Any:
    """Serialize yf.download calls and cap worker threads to prevent curl_cffi thread storms."""
    if isinstance(tickers, (str, bytes)):
        n_tickers = 1
    else:
        try:
            n_tickers = len(tickers)
        except TypeError:
            n_tickers = 1

    req_threads = kwargs.pop("threads", None)
    if n_tickers <= 1 or req_threads is False:
        eff_threads: Any = False
    elif isinstance(req_threads, int) and not isinstance(req_threads, bool) and req_threads > 0:
        eff_threads = min(req_threads, YF_DOWNLOAD_MAX_THREADS, n_tickers)
    else:
        eff_threads = min(YF_DOWNLOAD_MAX_THREADS, n_tickers)

    with _YF_DOWNLOAD_LOCK:
        return yf.download(tickers, threads=eff_threads, **kwargs)


def _download_chunk_frames(
    targets: List[Tuple[str, str]],
    period: str,
    chunk_size: int = 80,
) -> Dict[str, Any]:
    if not targets:
        return {}
    chunks = [targets[i : i + chunk_size] for i in range(0, len(targets), chunk_size)]

    def _download_one(chunk: List[Tuple[str, str]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        ysym_to_sym = {ysym: sym for sym, ysym in chunk}
        ysyms = [ysym for _, ysym in chunk]
        try:
            raw = safe_yf_download(
                ysyms,
                period=period,
                interval="1d",
                group_by="ticker",
                progress=False,
            )
            if raw is None or raw.empty:
                return out
            if hasattr(raw.columns, "levels") and raw.columns.nlevels > 1:
                lvl0 = set(raw.columns.get_level_values(0))
                for ysym, sym in ysym_to_sym.items():
                    if ysym in lvl0:
                        df = _clean_download_frame(raw[ysym])
                        if not df.empty:
                            out[sym] = df
            elif len(chunk) == 1:
                df = _clean_download_frame(raw)
                if not df.empty:
                    out[chunk[0][0]] = df
        except Exception:
            pass
        return out

    frames_by_sym: Dict[str, Any] = {}
    for ch in chunks:
        frames_by_sym.update(_download_one(ch))
    return frames_by_sym


def _refresh_watchlist_batched(
    conn: sqlite3.Connection,
    targets: List[Tuple[str, str]],
) -> Dict[str, Any]:
    """Fast chunked yf.download refresh for large watchlists (prices + technicals)."""
    settings = get_settings(conn)
    now = datetime.now(timezone.utc).isoformat()
    refreshed: List[str] = []
    failed: List[str] = []

    frames_by_sym = _download_chunk_frames(targets, period="1y", chunk_size=80)
    trailing_nan_by_sym, live_quotes = _sync_priority_live_quotes(conn, frames_by_sym, targets)

    # Fetch SPY benchmark 3-month return once for Relative Strength calculation
    spy_3m_ret: Optional[float] = None
    try:
        spy_raw = frames_by_sym.get("SPY")
        if spy_raw is None or spy_raw.empty:
            spy_raw = yf.Ticker("SPY").history(period="1y", interval="1d")
        if spy_raw is not None and not spy_raw.empty and "Close" in spy_raw.columns:
            spy_close = spy_raw["Close"].squeeze().dropna().astype(float)
            if len(spy_close) >= 64 and float(spy_close.iloc[-64]) > 0:
                spy_3m_ret = (float(spy_close.iloc[-1]) - float(spy_close.iloc[-64])) / float(spy_close.iloc[-64])
    except Exception:
        spy_3m_ret = None

    for sym, _ in targets:
        df = frames_by_sym.get(sym)
        if df is None or df.empty or "Close" not in df.columns:
            failed.append(sym)
            continue

        row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        if not row:
            continue

        valid = df.dropna(subset=["Close"])
        if valid.empty:
            failed.append(sym)
            continue

        tech = compute_technicals(valid)
        latest_tech = tech.get("latest", {})
        candles = tech.get("series", {}).get("candles", [])
        if not candles:
            failed.append(sym)
            continue

        last_c = candles[-1]
        price = float(last_c["close"])
        prev_close = float(candles[-2]["close"]) if len(candles) >= 2 else None
        change = (price - prev_close) if prev_close else None
        change_pct = (change / prev_close) if (change is not None and prev_close) else None
        open_p = float(last_c["open"])
        day_lo = float(last_c["low"])
        day_hi = float(last_c["high"])
        vol_v = float(last_c["volume"])
        w52_high = max(float(c["high"]) for c in candles)
        w52_low = min(float(c["low"]) for c in candles)

        existing = dict(row)
        nan_date = trailing_nan_by_sym.get(sym)
        last_bar_date = _format_bar_date(valid.index[-1])
        repaired_applied = False
        preserve_existing_quote = False
        q = live_quotes.get(str(sym).upper())
        (
            overlay_applied,
            price,
            prev_close,
            change,
            change_pct,
            open_p,
            day_hi,
            day_lo,
            vol_v,
        ) = _apply_live_quote_overlay(
            q=q,
            last_bar_date=last_bar_date,
            nan_date=nan_date,
            price=price,
            prev_close=prev_close,
            change=change,
            change_pct=change_pct,
            open_price=open_p,
            day_high=day_hi,
            day_low=day_lo,
            volume=vol_v,
            existing_open=_safe_num(existing.get("open_price")),
            existing_high=_safe_num(existing.get("day_high")),
            existing_low=_safe_num(existing.get("day_low")),
            existing_vol=_safe_num(existing.get("volume")),
        )
        if overlay_applied:
            w52_high = max(w52_high, day_hi or price, price)
            w52_low = min(w52_low, day_lo or price, price)
            repaired_applied = True
        elif nan_date:
            db_upd_date = _iso_to_et_date_str(existing.get("last_updated"))
            db_px = _safe_num(existing.get("price"))
            if db_px is not None and db_px > 0 and db_upd_date and db_upd_date >= nan_date:
                preserve_existing_quote = True

        vols = [float(c["volume"]) for c in candles[-20:] if c.get("volume") is not None]
        avg_vol = (sum(vols) / len(vols)) if vols else None

        perf_3m = None
        if len(candles) >= 64 and candles[-64]["close"] > 0:
            perf_3m = (price - candles[-64]["close"]) / candles[-64]["close"]

        merged = dict(existing)
        updates: Dict[str, Any] = {
            "avg_vol": avg_vol,
            "week52_low": min(w52_low, _safe_num(existing.get("week52_low")) or w52_low),
            "week52_high": max(w52_high, _safe_num(existing.get("week52_high")) or w52_high),
            "last_updated": now,
            **{k: v for k, v in latest_tech.items() if v is not None},
        }
        if not preserve_existing_quote or repaired_applied:
            updates.update({
                "price": price,
                "change": change,
                "change_pct": change_pct,
                "volume": vol_v,
                "prev_close": prev_close,
                "open_price": open_p,
                "day_low": day_lo,
                "day_high": day_hi,
            })
        if perf_3m is not None:
            updates["perf_3m"] = perf_3m
        if perf_3m is not None and spy_3m_ret is not None:
            updates["rs_vs_spy_3m"] = round(perf_3m - spy_3m_ret, 6)

        merged.update(updates)
        if existing.get("data_source") == "seeking_alpha_import":
            merged["data_source"] = "hybrid_live"

        if not merged.get("is_benchmark"):
            scored = score_stock(merged, settings)
            merged["composite_score"] = scored["composite_score"]
            merged["valuation_score"] = scored["valuation_score"]
            merged["growth_score"] = scored["growth_score"]
            merged["health_score"] = scored["health_score"]
            merged["technical_score"] = scored["technical_score"]
            merged["signal_tier"] = scored["signal_tier"]
            merged["score_breakdown_json"] = json.dumps({
                "breakdown": scored["score_breakdown"],
                "top_reasons": scored["top_reasons"],
            })

        updatable = [k for k in merged.keys() if k not in ("symbol", "notes")]
        assignments = ", ".join(f"{col} = ?" for col in updatable)
        conn.execute(
            f"UPDATE stocks SET {assignments} WHERE symbol = ?",
            [merged[col] for col in updatable] + [sym],
        )
        if not merged.get("is_benchmark"):
            record_score_snapshot(
                conn,
                sym,
                merged.get("composite_score"),
                merged.get("price"),
                merged.get("signal_tier"),
            )
        refreshed.append(sym)

    conn.commit()
    try:
        from .portfolio import record_portfolio_snapshot

        record_portfolio_snapshot(conn, commit=True)
    except Exception:
        pass
    try:
        from .durability import backfill_baseline_price_targets

        backfill_baseline_price_targets(conn)
    except Exception:
        pass
    return {"refreshed": len(refreshed), "failed": len(failed), "symbols": refreshed}


def _apply_5d_price_frames(
    conn: sqlite3.Connection,
    targets: List[Tuple[str, str]],
) -> Tuple[List[str], List[str]]:
    """Fetch 5d daily frames for targets and bulk-update lightweight OHLCV/price columns."""
    if not targets:
        return [], []
    frames_by_sym = _download_chunk_frames(targets, period="5d", chunk_size=180)
    trailing_nan_by_sym, live_quotes = _sync_priority_live_quotes(conn, frames_by_sym, targets)
    existing_by_sym: Dict[str, sqlite3.Row] = {}
    sym_list = [sym for sym, _ in targets]
    for idx in range(0, len(sym_list), 400):
        sub = sym_list[idx : idx + 400]
        ph = ",".join("?" for _ in sub)
        for r in conn.execute(
            f"""
            SELECT symbol, price, change, change_pct, prev_close, open_price,
                   day_high, day_low, volume, week52_high, week52_low, last_updated
            FROM stocks WHERE symbol IN ({ph})
            """,
            sub,
        ).fetchall():
            existing_by_sym[str(r["symbol"])] = r

    now = datetime.now(timezone.utc).isoformat()
    refreshed: List[str] = []
    failed: List[str] = []
    update_rows: List[Tuple[Any, ...]] = []

    for sym, _ in targets:
        row = existing_by_sym.get(sym)
        if not row:
            continue

        q = live_quotes.get(str(sym).upper())
        df = frames_by_sym.get(sym)
        valid = df.dropna(subset=["Close"]) if (df is not None and not df.empty and "Close" in df.columns) else None
        if valid is None or valid.empty:
            q_px = _safe_num(q.get("regular_price")) if q else None
            if q and q_px is not None and q_px > 0:
                price = q_px
                prev_close = _safe_num(row["prev_close"])
                change = None
                change_pct = None
                open_price = _safe_num(row["open_price"])
                day_high = _safe_num(row["day_high"])
                day_low = _safe_num(row["day_low"])
                volume = _safe_num(row["volume"])
                (
                    overlay_applied,
                    price,
                    prev_close,
                    change,
                    change_pct,
                    open_price,
                    day_high,
                    day_low,
                    volume,
                ) = _apply_live_quote_overlay(
                    q=q,
                    last_bar_date="",
                    nan_date=None,
                    price=price,
                    prev_close=prev_close,
                    change=change,
                    change_pct=change_pct,
                    open_price=open_price,
                    day_high=day_high,
                    day_low=day_low,
                    volume=volume,
                    existing_open=_safe_num(row["open_price"]),
                    existing_high=_safe_num(row["day_high"]),
                    existing_low=_safe_num(row["day_low"]),
                    existing_vol=_safe_num(row["volume"]),
                )
                if overlay_applied:
                    existing_w52_high = _safe_num(row["week52_high"])
                    existing_w52_low = _safe_num(row["week52_low"])
                    hi_probe = day_high if (day_high is not None and day_high > 0) else price
                    lo_probe = day_low if (day_low is not None and day_low > 0) else price
                    w52_high = max(existing_w52_high, hi_probe) if existing_w52_high is not None else hi_probe
                    w52_low = min(existing_w52_low, lo_probe) if existing_w52_low is not None else lo_probe
                    update_rows.append(
                        (
                            price,
                            prev_close,
                            change,
                            change_pct,
                            open_price,
                            day_high,
                            day_low,
                            volume,
                            w52_high,
                            w52_low,
                            now,
                            sym,
                        )
                    )
                    refreshed.append(sym)
                    continue
            failed.append(sym)
            continue

        last = valid.iloc[-1]
        price = _safe_num(last.get("Close"))
        if price is None or price <= 0:
            failed.append(sym)
            continue

        open_price = _safe_num(last.get("Open"))
        if open_price is None:
            open_price = _safe_num(row["open_price"])
        day_high = _safe_num(last.get("High"))
        if day_high is None:
            day_high = _safe_num(row["day_high"])
        day_low = _safe_num(last.get("Low"))
        if day_low is None:
            day_low = _safe_num(row["day_low"])
        volume = _safe_num(last.get("Volume"))
        if volume is None:
            volume = _safe_num(row["volume"])

        prev_close = _safe_num(valid.iloc[-2].get("Close")) if len(valid) >= 2 else _safe_num(row["prev_close"])
        change = (price - prev_close) if (prev_close is not None and prev_close > 0) else None
        change_pct = (change / prev_close) if (change is not None and prev_close is not None and prev_close > 0) else None

        nan_date = trailing_nan_by_sym.get(sym)
        last_bar_date = _format_bar_date(valid.index[-1])
        (
            overlay_applied,
            price,
            prev_close,
            change,
            change_pct,
            open_price,
            day_high,
            day_low,
            volume,
        ) = _apply_live_quote_overlay(
            q=q,
            last_bar_date=last_bar_date,
            nan_date=nan_date,
            price=price,
            prev_close=prev_close,
            change=change,
            change_pct=change_pct,
            open_price=open_price,
            day_high=day_high,
            day_low=day_low,
            volume=volume,
            existing_open=_safe_num(row["open_price"]),
            existing_high=_safe_num(row["day_high"]),
            existing_low=_safe_num(row["day_low"]),
            existing_vol=_safe_num(row["volume"]),
        )
        if not overlay_applied and nan_date:
            db_upd_date = _iso_to_et_date_str(row["last_updated"])
            db_px = _safe_num(row["price"])
            if db_px is not None and db_px > 0 and db_upd_date and db_upd_date >= nan_date:
                # Do not roll a fresh quote back to an older bar when Yahoo emits trailing NaN
                refreshed.append(sym)
                continue

        existing_w52_high = _safe_num(row["week52_high"])
        existing_w52_low = _safe_num(row["week52_low"])
        hi_probe = day_high if (day_high is not None and day_high > 0) else price
        lo_probe = day_low if (day_low is not None and day_low > 0) else price
        w52_high = max(existing_w52_high, hi_probe) if existing_w52_high is not None else hi_probe
        w52_low = min(existing_w52_low, lo_probe) if existing_w52_low is not None else lo_probe

        update_rows.append(
            (
                price,
                prev_close,
                change,
                change_pct,
                open_price,
                day_high,
                day_low,
                volume,
                w52_high,
                w52_low,
                now,
                sym,
            )
        )
        refreshed.append(sym)

    if update_rows:
        conn.executemany(
            """
            UPDATE stocks
            SET price = ?,
                prev_close = ?,
                change = ?,
                change_pct = ?,
                open_price = ?,
                day_high = ?,
                day_low = ?,
                volume = ?,
                week52_high = ?,
                week52_low = ?,
                last_updated = ?
            WHERE symbol = ?
            """,
            update_rows,
        )
    conn.commit()
    return refreshed, failed


def refresh_watchlist_prices(conn: sqlite3.Connection, *, force_full: bool = False) -> Dict[str, Any]:
    """Lightweight two-tier price refresh (60s active positions/candidates vs 5m broad universe)."""
    with _REFRESH_LOCK:
        return _refresh_watchlist_prices_impl(conn, force_full=force_full)


def _refresh_watchlist_prices_impl(conn: sqlite3.Connection, *, force_full: bool = False) -> Dict[str, Any]:
    global _LAST_UNIVERSE_PULSE_MONO, _LAST_PORTFOLIO_SNAPSHOT_MONO

    full_sql = """
        SELECT symbol, yahoo_symbol FROM stocks
        WHERE in_watchlist = 1 OR is_benchmark = 1
           OR symbol IN (SELECT symbol FROM portfolio_holdings)
           OR symbol IN (SELECT symbol FROM prebuy_items)
    """
    active_sql = """
        SELECT symbol, yahoo_symbol FROM stocks
        WHERE is_benchmark = 1
           OR symbol IN (SELECT symbol FROM portfolio_holdings)
           OR symbol IN (SELECT symbol FROM prebuy_items)
           OR symbol LIKE '%-USD'
           OR yahoo_symbol LIKE '%-USD'
    """

    total_eligible = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM stocks
            WHERE in_watchlist = 1 OR is_benchmark = 1
               OR symbol IN (SELECT symbol FROM portfolio_holdings)
               OR symbol IN (SELECT symbol FROM prebuy_items)
            """
        ).fetchone()[0]
    )
    if total_eligible <= 0:
        return {"refreshed": 0, "failed": 0, "symbols": [], "mode": "prices_only", "tier": "full"}

    now_mono = time.monotonic()
    run_full = (
        force_full
        or total_eligible <= SMALL_WATCHLIST_FULL_THRESHOLD
        or _LAST_UNIVERSE_PULSE_MONO is None
        or (now_mono - _LAST_UNIVERSE_PULSE_MONO) >= UNIVERSE_PULSE_INTERVAL_SEC
    )
    rows = conn.execute(full_sql if run_full else active_sql).fetchall()
    if not rows and not run_full:
        run_full = True
        rows = conn.execute(full_sql).fetchall()

    targets = [(r["symbol"], r["yahoo_symbol"] or r["symbol"]) for r in rows]
    if not targets:
        return {
            "refreshed": 0,
            "failed": 0,
            "symbols": [],
            "mode": "prices_only",
            "tier": "full" if run_full else "active",
        }

    refreshed, failed = _apply_5d_price_frames(conn, targets)
    if run_full:
        _LAST_UNIVERSE_PULSE_MONO = now_mono

    need_snapshot = (
        run_full
        or _LAST_PORTFOLIO_SNAPSHOT_MONO is None
        or (now_mono - _LAST_PORTFOLIO_SNAPSHOT_MONO) >= PORTFOLIO_SNAPSHOT_INTERVAL_SEC
    )
    if need_snapshot:
        try:
            from .portfolio import record_portfolio_snapshot

            record_portfolio_snapshot(conn, commit=True)
            _LAST_PORTFOLIO_SNAPSHOT_MONO = now_mono
        except Exception:
            pass

    return {
        "refreshed": len(refreshed),
        "failed": len(failed),
        "symbols": refreshed,
        "mode": "prices_only",
        "tier": "full" if run_full else "active",
    }


def refresh_23x5_and_crypto_prices(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Off-hours pulse: refresh 24/7 crypto pairs in stocks DB and 23x5 US equity futures tape."""
    with _REFRESH_LOCK:
        rows = conn.execute(
            """
            SELECT symbol, yahoo_symbol FROM stocks
            WHERE (symbol LIKE '%-USD' OR yahoo_symbol LIKE '%-USD')
              AND (
                  in_watchlist = 1 OR is_benchmark = 1
                  OR symbol IN (SELECT symbol FROM portfolio_holdings)
                  OR symbol IN (SELECT symbol FROM prebuy_items)
              )
            """
        ).fetchall()
        targets = [(r["symbol"], r["yahoo_symbol"] or r["symbol"]) for r in rows]
        refreshed, failed = _apply_5d_price_frames(conn, targets)

    fut_refreshed = 0
    try:
        from .markets import refresh_23x5_futures_tape

        fut_refreshed = refresh_23x5_futures_tape(force_refresh=True)
    except Exception:
        fut_refreshed = 0

    return {
        "refreshed": len(refreshed),
        "failed": len(failed),
        "futures_refreshed": fut_refreshed,
        "symbols": refreshed,
        "mode": "23x5_crypto",
    }


def refresh_watchlist_stocks(conn: sqlite3.Connection) -> Dict[str, Any]:
    with _REFRESH_LOCK:
        return _refresh_watchlist_stocks_impl(conn)


def _refresh_watchlist_stocks_impl(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute(
        """
        SELECT symbol, yahoo_symbol FROM stocks
        WHERE in_watchlist = 1 OR is_benchmark = 1
           OR symbol IN (SELECT symbol FROM portfolio_holdings)
           OR symbol IN (SELECT symbol FROM prebuy_items)
        """
    ).fetchall()
    targets = [(r["symbol"], r["yahoo_symbol"] or r["symbol"]) for r in rows]
    if not targets:
        return {"refreshed": 0, "failed": 0, "symbols": []}

    if len(targets) > 40:
        return _refresh_watchlist_batched(conn, targets)

    fetched_map: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch_yahoo_ticker_data, ysym): sym for sym, ysym in targets}
        for fut in as_completed(futures):
            sym = futures[fut]
            try:
                fetched_map[sym] = fut.result()
            except Exception as exc:
                fetched_map[sym] = {"ok": False, "error": str(exc)}

    settings = get_settings(conn)
    now = datetime.now(timezone.utc).isoformat()
    refreshed: List[str] = []
    failed: List[str] = []

    preserve_if_present = {
        "debt_to_fcf", "lt_debt_to_cap", "eps_growth_fwd", "revenue_fwd",
        "ebitda_fwd", "peg_fwd", "price_to_cf", "insider_pct", "short_interest",
        "yield_4y_avg", "payout_4y_avg", "div_growth_3y", "div_growth_5y",
        "div_years_growth", "div_consecutive_years",
    }

    for sym, _ in targets:
        fetched = fetched_map.get(sym, {})
        if not fetched.get("ok"):
            failed.append(sym)
            continue
        row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        if not row:
            continue
        existing = dict(row)
        merged = dict(existing)
        for k, v in fetched.get("fields", {}).items():
            if k in preserve_if_present and existing.get(k) is not None and existing.get("data_source") != "yahoo_live":
                continue
            merged[k] = v

        merged["data_source"] = "hybrid_live" if existing.get("data_source") in ("seeking_alpha_import", "hybrid_live") else "yahoo_live"
        merged["last_updated"] = now

        if not merged.get("is_benchmark"):
            scored = score_stock(merged, settings)
            merged["composite_score"] = scored["composite_score"]
            merged["valuation_score"] = scored["valuation_score"]
            merged["growth_score"] = scored["growth_score"]
            merged["health_score"] = scored["health_score"]
            merged["technical_score"] = scored["technical_score"]
            merged["signal_tier"] = scored["signal_tier"]
            merged["score_breakdown_json"] = json.dumps({
                "breakdown": scored["score_breakdown"],
                "top_reasons": scored["top_reasons"],
            })

        updatable = [k for k in merged.keys() if k not in ("symbol", "notes")]
        assignments = ", ".join(f"{col} = ?" for col in updatable)
        conn.execute(
            f"UPDATE stocks SET {assignments} WHERE symbol = ?",
            [merged[col] for col in updatable] + [sym],
        )
        if not merged.get("is_benchmark"):
            record_score_snapshot(
                conn,
                sym,
                merged.get("composite_score"),
                merged.get("price"),
                merged.get("signal_tier"),
            )
        refreshed.append(sym)

    conn.commit()
    if refreshed:
        sym_to_ysym = {sym: ysym for sym, ysym in targets}
        inv_syms: List[str] = []
        for s in refreshed:
            inv_syms.append(s)
            ys = sym_to_ysym.get(s)
            if ys and ys != s:
                inv_syms.append(ys)
        invalidate_extended_quote_cache(inv_syms)
    try:
        from .portfolio import record_portfolio_snapshot

        record_portfolio_snapshot(conn, commit=True)
    except Exception:
        pass
    try:
        from .durability import backfill_baseline_price_targets

        backfill_baseline_price_targets(conn)
    except Exception:
        pass
    return {"refreshed": len(refreshed), "failed": len(failed), "symbols": refreshed}


_HYDRATE_LOCK = threading.Lock()
_HYDRATE_STATE: Dict[str, Any] = {
    "running": False,
    "total": 0,
    "completed": 0,
    "succeeded": 0,
    "failed": 0,
    "current_symbol": None,
    "started_at": None,
    "finished_at": None,
}


def fetch_yahoo_fundamentals_only(yahoo_symbol: str) -> Dict[str, Any]:
    """Fetch Yahoo Finance ticker.info fundamentals + next earnings date without candle history."""
    result: Dict[str, Any] = {"ok": False, "yahoo_symbol": yahoo_symbol, "fields": {}}
    try:
        ticker = yf.Ticker(yahoo_symbol)
        info: Dict[str, Any] = {}
        try:
            info = ticker.info or {}
        except Exception:
            info = {}

        if not info:
            return result

        mcap = _safe_num(info.get("marketCap"))
        price = _pick_first(
            _safe_num(info.get("currentPrice")),
            _safe_num(info.get("regularMarketPrice")),
            _safe_num(info.get("previousClose")),
        )
        total_debt = _safe_num(info.get("totalDebt"))
        fcf = _safe_num(info.get("freeCashflow"))
        ocf = _safe_num(info.get("operatingCashflow"))
        debt_to_fcf = (total_debt / fcf) if (total_debt is not None and fcf and fcf > 0) else None
        price_to_cf = (mcap / ocf) if (mcap is not None and ocf and ocf > 0) else None

        lt_debt_to_cap = None
        dte = _safe_num(info.get("debtToEquity"))
        if dte is not None and dte >= 0:
            lt_debt_to_cap = (dte / 100.0) / (1.0 + (dte / 100.0))

        div_yield = _normalize_dividend_yield(info, price)
        is_etf = str(info.get("quoteType") or "").upper() == "ETF"

        fields: Dict[str, Any] = {
            "name": info.get("shortName") or info.get("longName"),
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "market_cap": mcap,
            "pe_fwd": None if is_etf else _safe_num(info.get("forwardPE")),
            "peg_fwd": _pick_first(info.get("pegRatio"), info.get("trailingPegRatio")),
            "price_to_cf": price_to_cf,
            "eps_growth_fwd": _safe_num(info.get("earningsGrowth")),
            "revenue_fwd": _safe_num(info.get("revenueGrowth")),
            "debt_to_fcf": debt_to_fcf,
            "total_cash": _safe_num(info.get("totalCash")),
            "lt_debt_to_cap": lt_debt_to_cap,
            "beta_24m": _safe_num(info.get("beta")),
            "insider_pct": _safe_num(info.get("heldPercentInsiders")),
            "short_interest": _safe_num(info.get("shortPercentOfFloat")),
            "yield_fwd": div_yield,
            "div_rate_fwd": _safe_num(info.get("dividendRate")),
            "payout_ratio": _safe_num(info.get("payoutRatio")),
            "week52_low": _safe_num(info.get("fiftyTwoWeekLow")),
            "week52_high": _safe_num(info.get("fiftyTwoWeekHigh")),
            "next_earnings_date": _extract_next_earnings_date(ticker, info),
        }
        result["fields"] = {k: v for k, v in fields.items() if v is not None}
        result["company_profile"] = _extract_company_profile(info)
        result["ok"] = bool(result["fields"])
        return result
    except Exception as exc:
        result["error"] = str(exc)
        return result


def get_hydration_status() -> Dict[str, Any]:
    conn = get_connection()
    try:
        missing_count = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM stocks
            WHERE is_benchmark = 0 AND in_watchlist = 1
              AND (
                data_source IN ('sp500_seed', 'pack_seed')
                OR price IS NULL
                OR (
                  COALESCE(universe_pack, '') != 'etfs'
                  AND COALESCE(sector, '') != 'ETF'
                  AND market_cap IS NULL
                  AND pe_fwd IS NULL
                )
              )
            """
        ).fetchone()["cnt"]
    finally:
        conn.close()

    with _HYDRATE_LOCK:
        return {**_HYDRATE_STATE, "missing_count": missing_count}


def _hydrate_worker(targets: List[Tuple[str, str]]) -> None:
    preserve_if_present = {
        "debt_to_fcf", "lt_debt_to_cap", "eps_growth_fwd", "revenue_fwd",
        "ebitda_fwd", "peg_fwd", "price_to_cf", "insider_pct", "short_interest",
        "yield_4y_avg", "payout_4y_avg", "div_growth_3y", "div_growth_5y",
        "div_years_growth", "div_consecutive_years",
    }

    conn = get_connection()
    try:
        settings = get_settings(conn)
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(fetch_yahoo_fundamentals_only, ysym): sym for sym, ysym in targets}
            for fut in as_completed(futures):
                sym = futures[fut]
                ok = False
                try:
                    fetched = fut.result()
                    if fetched.get("ok"):
                        row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
                        if row:
                            existing = dict(row)
                            merged = dict(existing)
                            is_sa = existing.get("data_source") in ("seeking_alpha_import", "hybrid_live")
                            for k, v in fetched.get("fields", {}).items():
                                if is_sa and k in preserve_if_present and existing.get(k) is not None:
                                    continue
                                merged[k] = v

                            if existing.get("data_source") == "seeking_alpha_import":
                                merged["data_source"] = "hybrid_live"
                            elif existing.get("data_source") in ("sp500_seed", "pack_seed"):
                                merged["data_source"] = "yahoo_live"
                            merged["last_updated"] = datetime.now(timezone.utc).isoformat()

                            scored = score_stock(merged, settings)
                            merged["composite_score"] = scored["composite_score"]
                            merged["valuation_score"] = scored["valuation_score"]
                            merged["growth_score"] = scored["growth_score"]
                            merged["health_score"] = scored["health_score"]
                            merged["technical_score"] = scored["technical_score"]
                            merged["signal_tier"] = scored["signal_tier"]
                            merged["score_breakdown_json"] = json.dumps({
                                "breakdown": scored["score_breakdown"],
                                "top_reasons": scored["top_reasons"],
                            })

                            updatable = [k for k in merged.keys() if k not in ("symbol", "notes")]
                            assignments = ", ".join(f"{col} = ?" for col in updatable)
                            conn.execute(
                                f"UPDATE stocks SET {assignments} WHERE symbol = ?",
                                [merged[col] for col in updatable] + [sym],
                            )
                            record_score_snapshot(
                                conn,
                                sym,
                                merged.get("composite_score"),
                                merged.get("price"),
                                merged.get("signal_tier"),
                            )
                            upsert_company_profile(conn, sym, fetched.get("company_profile"), commit=False)
                            conn.commit()
                            ok = True
                except Exception:
                    ok = False

                with _HYDRATE_LOCK:
                    _HYDRATE_STATE["completed"] += 1
                    _HYDRATE_STATE["current_symbol"] = sym
                    if ok:
                        _HYDRATE_STATE["succeeded"] += 1
                    else:
                        _HYDRATE_STATE["failed"] += 1
        try:
            from .durability import backfill_baseline_price_targets

            backfill_baseline_price_targets(conn)
        except Exception:
            pass
    finally:
        conn.close()
        with _HYDRATE_LOCK:
            _HYDRATE_STATE["running"] = False
            _HYDRATE_STATE["current_symbol"] = None
            _HYDRATE_STATE["finished_at"] = datetime.now(timezone.utc).isoformat()


def start_fundamentals_hydration(only_missing: bool = True) -> Dict[str, Any]:
    with _HYDRATE_LOCK:
        if _HYDRATE_STATE["running"]:
            already_running = True
        else:
            already_running = False
            _HYDRATE_STATE["running"] = True
    if already_running:
        return get_hydration_status()

    try:
        conn = get_connection()
        try:
            if only_missing:
                rows = conn.execute(
                    """
                    SELECT symbol, yahoo_symbol FROM stocks
                    WHERE is_benchmark = 0 AND in_watchlist = 1
                      AND (
                        data_source IN ('sp500_seed', 'pack_seed')
                        OR price IS NULL
                        OR (
                          COALESCE(universe_pack, '') != 'etfs'
                          AND COALESCE(sector, '') != 'ETF'
                          AND market_cap IS NULL
                          AND pe_fwd IS NULL
                        )
                      )
                    ORDER BY symbol ASC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT symbol, yahoo_symbol FROM stocks
                    WHERE is_benchmark = 0 AND in_watchlist = 1
                    ORDER BY symbol ASC
                    """
                ).fetchall()
            targets = [(r["symbol"], r["yahoo_symbol"] or r["symbol"]) for r in rows]
        finally:
            conn.close()

        now = datetime.now(timezone.utc).isoformat()
        if not targets:
            with _HYDRATE_LOCK:
                _HYDRATE_STATE.update({
                    "running": False,
                    "total": 0,
                    "completed": 0,
                    "succeeded": 0,
                    "failed": 0,
                    "current_symbol": None,
                    "started_at": now,
                    "finished_at": now,
                })
            return get_hydration_status()

        with _HYDRATE_LOCK:
            _HYDRATE_STATE.update({
                "running": True,
                "total": len(targets),
                "completed": 0,
                "succeeded": 0,
                "failed": 0,
                "current_symbol": targets[0][0],
                "started_at": now,
                "finished_at": None,
            })

        thread = threading.Thread(target=_hydrate_worker, args=(targets,), daemon=True)
        thread.start()
        return get_hydration_status()
    except Exception:
        with _HYDRATE_LOCK:
            _HYDRATE_STATE["running"] = False
            _HYDRATE_STATE["current_symbol"] = None
            _HYDRATE_STATE["finished_at"] = datetime.now(timezone.utc).isoformat()
        raise


def _fetch_single_extended_quote(symbol: str) -> Dict[str, Any]:
    """Fetch regular + extended-hours (pre/post) or 23x5 futures quote via Yahoo Finance."""
    try:
        tk = yf.Ticker(symbol)
        info: Dict[str, Any] = {}
        try:
            info = tk.info or {}
        except Exception:
            info = {}

        fi: Dict[str, Any] = {}
        if not info or _pick_first(info.get("regularMarketPrice"), info.get("currentPrice")) is None:
            try:
                hist = tk.history(period="5d", interval="1d", auto_adjust=False)
                if hist is not None and not hist.empty:
                    last_row = hist.iloc[-1]
                    prev_row = hist.iloc[-2] if len(hist) >= 2 else None
                    fi = {
                        "lastPrice": _safe_num(last_row.get("Close")),
                        "previousClose": _safe_num(prev_row.get("Close")) if prev_row is not None else None,
                        "open": _safe_num(last_row.get("Open")),
                        "dayHigh": _safe_num(last_row.get("High")),
                        "dayLow": _safe_num(last_row.get("Low")),
                        "lastVolume": _safe_num(last_row.get("Volume")),
                    }
            except Exception:
                fi = {}

        if not info and not fi:
            return {}

        market_state = str(info.get("marketState") or "").strip().upper() or None
        reg_time = _safe_num(info.get("regularMarketTime"))
        reg_market_date: Optional[str] = None
        if reg_time is not None and reg_time > 0:
            try:
                et_tz: Any
                try:
                    et_tz = ZoneInfo("America/New_York")
                except Exception:
                    et_tz = timezone(timedelta(hours=-5))
                reg_market_date = (
                    datetime.fromtimestamp(reg_time, tz=timezone.utc)
                    .astimezone(et_tz)
                    .date()
                    .isoformat()
                )
            except Exception:
                reg_market_date = None
        reg_price = _pick_first(
            info.get("regularMarketPrice"),
            info.get("currentPrice"),
            fi.get("lastPrice"),
        )
        reg_prev = _pick_first(
            info.get("regularMarketPreviousClose"),
            info.get("previousClose"),
            fi.get("regularMarketPreviousClose"),
            fi.get("previousClose"),
        )
        reg_open = _pick_first(info.get("regularMarketOpen"), info.get("open"), fi.get("open"))
        reg_high = _pick_first(info.get("regularMarketDayHigh"), info.get("dayHigh"), fi.get("dayHigh"))
        reg_low = _pick_first(info.get("regularMarketDayLow"), info.get("dayLow"), fi.get("dayLow"))
        reg_vol = _pick_first(info.get("regularMarketVolume"), info.get("volume"), fi.get("lastVolume"))

        if reg_price is not None and reg_prev is not None and reg_prev > 0:
            reg_change: Optional[float] = reg_price - reg_prev
            reg_change_pct: Optional[float] = reg_change / reg_prev
        else:
            reg_change = _safe_num(info.get("regularMarketChange"))
            raw_reg_pct = _safe_num(info.get("regularMarketChangePercent"))
            reg_change_pct = (raw_reg_pct / 100.0) if raw_reg_pct is not None else None

        pre_price = _safe_num(info.get("preMarketPrice"))
        post_price = _safe_num(info.get("postMarketPrice"))
        raw_pre_pct = _safe_num(info.get("preMarketChangePercent"))
        raw_post_pct = _safe_num(info.get("postMarketChangePercent"))

        ext_session: Optional[str] = None
        ext_price: Optional[float] = None
        ext_change: Optional[float] = None
        ext_change_pct: Optional[float] = None

        if market_state in ("PRE", "PREPRE") and pre_price is not None and pre_price > 0:
            ext_session = "pre"
            ext_price = pre_price
            if reg_price is not None and reg_price > 0:
                ext_change = pre_price - reg_price
                ext_change_pct = ext_change / reg_price
            else:
                ext_change = _safe_num(info.get("preMarketChange"))
                ext_change_pct = (raw_pre_pct / 100.0) if raw_pre_pct is not None else None
        elif market_state in ("POST", "POSTPOST", "CLOSED") and post_price is not None and post_price > 0:
            ext_session = "post"
            ext_price = post_price
            if reg_price is not None and reg_price > 0:
                ext_change = post_price - reg_price
                ext_change_pct = ext_change / reg_price
            else:
                ext_change = _safe_num(info.get("postMarketChange"))
                ext_change_pct = (raw_post_pct / 100.0) if raw_post_pct is not None else None

        return {
            "symbol": symbol,
            "market_state": market_state,
            "regular_market_date": reg_market_date,
            "regular_price": round(reg_price, 4) if reg_price is not None else None,
            "regular_prev_close": round(reg_prev, 4) if reg_prev is not None else None,
            "regular_change": round(reg_change, 4) if reg_change is not None else None,
            "regular_change_pct": round(reg_change_pct, 6) if reg_change_pct is not None else None,
            "regular_open": round(reg_open, 4) if reg_open is not None else None,
            "regular_day_high": round(reg_high, 4) if reg_high is not None else None,
            "regular_day_low": round(reg_low, 4) if reg_low is not None else None,
            "regular_volume": reg_vol,
            "ext_session": ext_session,
            "ext_price": round(ext_price, 4) if ext_price is not None else None,
            "ext_change": round(ext_change, 4) if ext_change is not None else None,
            "ext_change_pct": round(ext_change_pct, 6) if ext_change_pct is not None else None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception:
        return {}


def fetch_extended_quotes(
    symbols: List[str],
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Fetch extended-hours / 23x5 quotes for up to 60 symbols with a 60s TTL cache."""
    clean_syms: List[str] = []
    seen = set()
    for raw in symbols:
        sym = str(raw or "").strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            clean_syms.append(sym)
        if len(clean_syms) >= 60:
            break

    if not clean_syms:
        return {}

    now_mono = time.monotonic()
    out: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []

    if not force_refresh:
        with _EXT_QUOTE_LOCK:
            for sym in clean_syms:
                cached = _EXT_QUOTE_CACHE.get(sym)
                if cached and (now_mono - cached[0]) < _EXT_QUOTE_TTL_SECONDS:
                    out[sym] = dict(cached[1])
                else:
                    missing.append(sym)
    else:
        missing = list(clean_syms)

    if missing:
        fetched: Dict[str, Dict[str, Any]] = {}
        workers = min(4, len(missing))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            future_map = {ex.submit(_fetch_single_extended_quote, sym): sym for sym in missing}
            for fut in as_completed(future_map):
                sym = future_map[fut]
                try:
                    data = fut.result()
                    if data:
                        fetched[sym] = data
                except Exception:
                    pass

        still_missing = [s for s in missing if s not in fetched or not fetched[s].get("regular_price")]
        if still_missing:
            import os as _os

            if _os.environ.get("CREDENZA_TESTING") != "1":
                try:
                    from .alexandria_intel import fetch_cnbc_quote_fallback

                    fb_quotes = fetch_cnbc_quote_fallback(still_missing)
                    for sym, q in fb_quotes.items():
                        price = _safe_num(q.get("price"))
                        if price is None or price <= 0:
                            continue
                        prev_close = _safe_num(q.get("prev_close"))
                        chg = _safe_num(q.get("change"))
                        chg_pct = _safe_num(q.get("change_pct"))
                        fetched[sym] = {
                            "symbol": sym,
                            "market_state": "REGULAR" if q.get("real_time") else "CLOSED",
                            "regular_market_date": None,
                            "regular_price": round(price, 4),
                            "regular_prev_close": round(prev_close, 4) if prev_close is not None else None,
                            "regular_change": round(chg, 4) if chg is not None else None,
                            "regular_change_pct": round(chg_pct, 6) if chg_pct is not None else None,
                            "regular_open": None,
                            "regular_day_high": _safe_num(q.get("high")),
                            "regular_day_low": _safe_num(q.get("low")),
                            "regular_volume": q.get("volume"),
                            "ext_session": None,
                            "ext_price": None,
                            "ext_change": None,
                            "ext_change_pct": None,
                            "source": "cnbc_alexandria",
                            "updated_at": datetime.now(timezone.utc).isoformat(),
                        }
                except Exception:
                    pass

        store_ts = time.monotonic()
        with _EXT_QUOTE_LOCK:
            expired = [
                k for k, (ts, _) in _EXT_QUOTE_CACHE.items()
                if (store_ts - ts) >= _EXT_QUOTE_TTL_SECONDS
            ]
            for k in expired:
                _EXT_QUOTE_CACHE.pop(k, None)
            for sym, data in fetched.items():
                _EXT_QUOTE_CACHE[sym] = (store_ts, dict(data))
                out[sym] = data
            if len(_EXT_QUOTE_CACHE) > _MAX_EXT_QUOTE_ENTRIES:
                overflow = len(_EXT_QUOTE_CACHE) - _MAX_EXT_QUOTE_ENTRIES
                for oldest_key in sorted(
                    _EXT_QUOTE_CACHE, key=lambda k: _EXT_QUOTE_CACHE[k][0]
                )[:overflow]:
                    _EXT_QUOTE_CACHE.pop(oldest_key, None)

    return out
