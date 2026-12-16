from datetime import datetime, timedelta, timezone
import threading
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import yfinance as yf

from .technicals import compute_technicals

_CHART_LOCK = threading.Lock()
_CHART_CACHE: Dict[Tuple[str, str], Tuple[datetime, Dict[str, Any]]] = {}
_CHART_TTL_SECONDS = 600
_INTRADAY_TTL_SECONDS = 180
_CHART_MAX_ENTRIES = 150

try:
    _ET_TZ = ZoneInfo("America/New_York")
except Exception:
    _ET_TZ = timezone(timedelta(hours=-5))


def clear_chart_cache() -> None:
    with _CHART_LOCK:
        _CHART_CACHE.clear()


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


def compute_performance_from_candles(
    candles: List[Dict[str, Any]],
    fallback: Optional[Dict[str, Any]] = None,
) -> Dict[str, Optional[float]]:
    """Compute multi-horizon return percentages from chronological daily candles."""
    fb = fallback or {}
    out: Dict[str, Optional[float]] = {
        "d1": _safe_num(fb.get("change_pct")),
        "w1": None,
        "m1": None,
        "m3": _safe_num(fb.get("perf_3m")),
        "m6": None,
        "y1": None,
        "ytd": None,
        "y3": _safe_num(fb.get("perf_3y")),
    }
    if not candles:
        return out

    parsed: List[Tuple[datetime, float]] = []
    for c in candles:
        t = c.get("time")
        cl = _safe_num(c.get("close"))
        if not t or cl is None or cl <= 0:
            continue
        try:
            dt = datetime.strptime(str(t)[:10], "%Y-%m-%d")
            parsed.append((dt, cl))
        except ValueError:
            continue

    if not parsed:
        return out

    latest_dt, latest_close = parsed[-1]

    if out["d1"] is None and len(parsed) >= 2:
        prev_close = parsed[-2][1]
        if prev_close > 0:
            out["d1"] = (latest_close - prev_close) / prev_close

    def _ret_for_days(days: int) -> Optional[float]:
        target = latest_dt - timedelta(days=days)
        base_close: Optional[float] = None
        for dt, cl in parsed:
            if dt <= target:
                base_close = cl
            else:
                break
        if base_close is None and (parsed[0][0] - target).days <= 5:
            base_close = parsed[0][1]
        if base_close and base_close > 0:
            return (latest_close - base_close) / base_close
        return None

    out["w1"] = _ret_for_days(7)
    out["m1"] = _ret_for_days(30)
    m3_val = _ret_for_days(91)
    if m3_val is not None:
        out["m3"] = m3_val
    out["m6"] = _ret_for_days(182)
    out["y1"] = _ret_for_days(365)

    # YTD: last close strictly before Jan 1 of latest_dt.year, else first close in that year
    jan1 = datetime(latest_dt.year, 1, 1)
    ytd_base: Optional[float] = None
    for dt, cl in parsed:
        if dt < jan1:
            ytd_base = cl
        else:
            if ytd_base is None:
                ytd_base = cl
            break
    if ytd_base and ytd_base > 0:
        out["ytd"] = (latest_close - ytd_base) / ytd_base

    # 3Y: first candle if total span >= 900 days
    if (latest_dt - parsed[0][0]).days >= 900 and parsed[0][1] > 0:
        out["y3"] = (latest_close - parsed[0][1]) / parsed[0][1]

    return out


def _downsample_candles_weekly(candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate long daily OHLCV histories (> ~6y) into weekly bars using week-end dates."""
    if len(candles) <= 1500:
        return candles
    grouped: List[Dict[str, Any]] = []
    cur_key: Optional[Tuple[int, int]] = None
    cur_bar: Optional[Dict[str, Any]] = None
    for c in candles:
        t = str(c.get("time") or "")[:10]
        try:
            iso = datetime.strptime(t, "%Y-%m-%d").isocalendar()
            key = (iso[0], iso[1])
        except ValueError:
            continue
        if cur_key != key or cur_bar is None:
            if cur_bar is not None:
                grouped.append(cur_bar)
            cur_key = key
            cur_bar = {
                "time": t,
                "open": float(c["open"]),
                "high": float(c["high"]),
                "low": float(c["low"]),
                "close": float(c["close"]),
                "volume": float(c.get("volume") or 0.0),
            }
        else:
            cur_bar["time"] = t
            cur_bar["high"] = max(cur_bar["high"], float(c["high"]))
            cur_bar["low"] = min(cur_bar["low"], float(c["low"]))
            cur_bar["close"] = float(c["close"])
            cur_bar["volume"] += float(c.get("volume") or 0.0)
    if cur_bar is not None:
        grouped.append(cur_bar)
    return grouped


def fetch_chart_series(
    yahoo_symbol: str,
    period: str = "1Y",
    fallback: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Fetch 3Y (or full max for ALL, or 30m intraday for 1W) OHLCV history to compute indicators and slice."""
    p_upper = (period or "1Y").strip().upper()
    is_all = p_upper in ("ALL", "MAX")
    is_1w = p_upper in ("1W", "5D")
    days_map = {
        "1W": 10,
        "5D": 10,
        "1M": 32,
        "3M": 95,
        "6M": 185,
        "1Y": 366,
        "3Y": 1100,
    }
    days = days_map.get(p_upper, 366)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    empty_perf = compute_performance_from_candles([], fallback)
    cache_key = (yahoo_symbol.strip().upper(), "max" if is_all else "3y")

    def _build_empty_resp() -> Dict[str, Any]:
        return {
            "period": "ALL" if is_all else period,
            "candles": [],
            "sma_20": [],
            "sma_50": [],
            "sma_200": [],
            "ema_12": [],
            "ema_26": [],
            "rsi_14": [],
            "macd": [],
            "bb_upper": [],
            "bb_lower": [],
            "performance": empty_perf,
            "technical_overview": {},
        }

    try:
        cached_tech: Optional[Dict[str, Any]] = None
        now = datetime.now(timezone.utc)
        with _CHART_LOCK:
            entry = _CHART_CACHE.get(cache_key)
            if entry is not None:
                ts, payload = entry
                if (now - ts).total_seconds() < _CHART_TTL_SECONDS:
                    cached_tech = payload
                else:
                    _CHART_CACHE.pop(cache_key, None)

        if cached_tech is None:
            ticker = yf.Ticker(yahoo_symbol)
            hist = ticker.history(period="max" if is_all else "3y", interval="1d")
            if hist is None or hist.empty:
                return _build_empty_resp()
            tech = compute_technicals(hist)
            all_candles = (tech.get("series") or {}).get("candles", [])
            cached_tech = {
                "series": tech.get("series", {}),
                "overview": tech.get("overview", {}),
                "all_candles": all_candles,
            }
            with _CHART_LOCK:
                if len(_CHART_CACHE) >= _CHART_MAX_ENTRIES:
                    oldest_key = min(_CHART_CACHE, key=lambda k: _CHART_CACHE[k][0])
                    _CHART_CACHE.pop(oldest_key, None)
                _CHART_CACHE[cache_key] = (datetime.now(timezone.utc), cached_tech)

        series = cached_tech.get("series", {})
        all_candles = cached_tech.get("all_candles", [])
        perf = compute_performance_from_candles(all_candles, fallback)

        if is_1w:
            try:
                intra_key = (yahoo_symbol.strip().upper(), "1w_30m")
                cached_intra: Optional[Dict[str, Any]] = None
                now_intra = datetime.now(timezone.utc)
                with _CHART_LOCK:
                    entry_intra = _CHART_CACHE.get(intra_key)
                    if entry_intra is not None:
                        ts_intra, payload_intra = entry_intra
                        if (now_intra - ts_intra).total_seconds() < _INTRADAY_TTL_SECONDS:
                            cached_intra = payload_intra
                        else:
                            _CHART_CACHE.pop(intra_key, None)

                if cached_intra is None:
                    intra_hist = yf.Ticker(yahoo_symbol).history(period="1mo", interval="30m")
                    if intra_hist is not None and not intra_hist.empty:
                        intra_tech = compute_technicals(intra_hist, intraday=True)
                        intra_candles = (intra_tech.get("series") or {}).get("candles", [])
                        if intra_candles:
                            cached_intra = {
                                "series": intra_tech.get("series", {}),
                                "all_candles": intra_candles,
                            }
                            with _CHART_LOCK:
                                if len(_CHART_CACHE) >= _CHART_MAX_ENTRIES:
                                    oldest_k = min(_CHART_CACHE, key=lambda k: _CHART_CACHE[k][0])
                                    _CHART_CACHE.pop(oldest_k, None)
                                _CHART_CACHE[intra_key] = (datetime.now(timezone.utc), cached_intra)

                if cached_intra:
                    intra_candles = cached_intra.get("all_candles", [])
                    intra_series = cached_intra.get("series", {})
                    if intra_candles:
                        def _bar_et_date(val: Any):
                            if isinstance(val, (int, float)):
                                return datetime.fromtimestamp(int(val), tz=_ET_TZ).date()
                            return datetime.strptime(str(val)[:10], "%Y-%m-%d").date()

                        recent_dates = sorted({_bar_et_date(c["time"]) for c in intra_candles})[-5:]
                        if recent_dates:
                            first_keep_date = recent_dates[0]
                            keep_times = {
                                c["time"] for c in intra_candles if _bar_et_date(c["time"]) >= first_keep_date
                            }
                            return {
                                "period": period,
                                "candles": [c for c in intra_candles if c["time"] in keep_times],
                                "sma_20": [p for p in intra_series.get("sma_20", []) if p["time"] in keep_times],
                                "sma_50": [p for p in intra_series.get("sma_50", []) if p["time"] in keep_times],
                                "sma_200": [p for p in intra_series.get("sma_200", []) if p["time"] in keep_times],
                                "ema_12": [p for p in intra_series.get("ema_12", []) if p["time"] in keep_times],
                                "ema_26": [p for p in intra_series.get("ema_26", []) if p["time"] in keep_times],
                                "rsi_14": [p for p in intra_series.get("rsi_14", []) if p["time"] in keep_times],
                                "macd": [p for p in intra_series.get("macd", []) if p["time"] in keep_times],
                                "bb_upper": [p for p in intra_series.get("bb_upper", []) if p["time"] in keep_times],
                                "bb_lower": [p for p in intra_series.get("bb_lower", []) if p["time"] in keep_times],
                                "performance": perf,
                                "technical_overview": dict(cached_tech.get("overview", {})),
                            }
            except Exception:
                pass

        if is_all:
            out_candles = _downsample_candles_weekly(all_candles)
            keep_times = {c["time"] for c in out_candles}
            return {
                "period": "ALL",
                "candles": out_candles,
                "sma_20": [p for p in series.get("sma_20", []) if p["time"] in keep_times],
                "sma_50": [p for p in series.get("sma_50", []) if p["time"] in keep_times],
                "sma_200": [p for p in series.get("sma_200", []) if p["time"] in keep_times],
                "ema_12": [p for p in series.get("ema_12", []) if p["time"] in keep_times],
                "ema_26": [p for p in series.get("ema_26", []) if p["time"] in keep_times],
                "rsi_14": [p for p in series.get("rsi_14", []) if p["time"] in keep_times],
                "macd": [p for p in series.get("macd", []) if p["time"] in keep_times],
                "bb_upper": [p for p in series.get("bb_upper", []) if p["time"] in keep_times],
                "bb_lower": [p for p in series.get("bb_lower", []) if p["time"] in keep_times],
                "performance": perf,
                "technical_overview": dict(cached_tech.get("overview", {})),
            }

        return {
            "period": period,
            "candles": [c for c in all_candles if c["time"] >= cutoff],
            "sma_20": [p for p in series.get("sma_20", []) if p["time"] >= cutoff],
            "sma_50": [p for p in series.get("sma_50", []) if p["time"] >= cutoff],
            "sma_200": [p for p in series.get("sma_200", []) if p["time"] >= cutoff],
            "ema_12": [p for p in series.get("ema_12", []) if p["time"] >= cutoff],
            "ema_26": [p for p in series.get("ema_26", []) if p["time"] >= cutoff],
            "rsi_14": [p for p in series.get("rsi_14", []) if p["time"] >= cutoff],
            "macd": [p for p in series.get("macd", []) if p["time"] >= cutoff],
            "bb_upper": [p for p in series.get("bb_upper", []) if p["time"] >= cutoff],
            "bb_lower": [p for p in series.get("bb_lower", []) if p["time"] >= cutoff],
            "performance": perf,
            "technical_overview": dict(cached_tech.get("overview", {})),
        }
    except Exception:
        return _build_empty_resp()
