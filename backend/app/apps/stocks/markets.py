from datetime import datetime, timedelta, timezone
import os
import threading
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

from .market_data import fetch_extended_quotes, safe_yf_download

US_FUTURES: List[Tuple[str, str, str]] = [
    ("ES=F", "ES", "S&P 500 Futures"),
    ("NQ=F", "NQ", "Nasdaq 100 Futures"),
    ("YM=F", "YM", "Dow 30 Futures"),
    ("RTY=F", "RTY", "Russell 2000 Futures"),
]

INDICES: List[Tuple[str, str, str]] = [
    ("^GSPC", "SPX", "S&P 500"),
    ("^IXIC", "IXIC", "Nasdaq Composite"),
    ("^DJI", "DJI", "Dow Jones"),
    ("^RUT", "RUT", "Russell 2000"),
    ("^VIX", "VIX", "CBOE Volatility"),
    ("^TNX", "US10Y", "US 10Y Yield"),
]

EUROPEAN_INDICES: List[Tuple[str, str, str]] = [
    ("^FTSE", "FTSE", "FTSE 100 (UK)"),
    ("^GDAXI", "DAX", "DAX (Germany)"),
    ("^FCHI", "CAC", "CAC 40 (France)"),
    ("^STOXX50E", "SX5E", "Euro Stoxx 50"),
    ("^SSMI", "SMI", "SMI (Switzerland)"),
    ("^IBEX", "IBEX", "IBEX 35 (Spain)"),
]

ASIAN_INDICES: List[Tuple[str, str, str]] = [
    ("^N225", "N225", "Nikkei 225 (Japan)"),
    ("^HSI", "HSI", "Hang Seng (Hong Kong)"),
    ("000001.SS", "SSEC", "Shanghai Composite (China)"),
    ("^KS11", "KOSPI", "KOSPI (South Korea)"),
    ("^TWII", "TAIEX", "Taiwan Weighted"),
    ("^BSESN", "SENSEX", "BSE Sensex (India)"),
    ("^AXJO", "ASX200", "ASX 200 (Australia)"),
]

CRYPTO: List[Tuple[str, str, str]] = [
    ("BTC-USD", "BTC", "Bitcoin"),
    ("ETH-USD", "ETH", "Ethereum"),
    ("SOL-USD", "SOL", "Solana"),
    ("XRP-USD", "XRP", "XRP"),
    ("BNB-USD", "BNB", "BNB"),
    ("DOGE-USD", "DOGE", "Dogecoin"),
]

COMMODITIES: List[Tuple[str, str, str]] = [
    ("GC=F", "GOLD", "Gold"),
    ("SI=F", "SILVER", "Silver"),
    ("CL=F", "WTI", "WTI Crude Oil"),
    ("NG=F", "NATGAS", "Natural Gas"),
    ("HG=F", "COPPER", "Copper"),
    ("BZ=F", "BRENT", "Brent Crude"),
]

FX_RATES: List[Tuple[str, str, str]] = [
    ("DX-Y.NYB", "DXY", "US Dollar Index"),
    ("EURUSD=X", "EUR/USD", "Euro / US Dollar"),
    ("JPY=X", "USD/JPY", "US Dollar / Japanese Yen"),
    ("GBPUSD=X", "GBP/USD", "British Pound / US Dollar"),
    ("^IRX", "US3M", "US 3M T-Bill Yield"),
    ("^FVX", "US5Y", "US 5Y Treasury Yield"),
    ("^TNX", "US10Y", "US 10Y Treasury Yield"),
    ("^TYX", "US30Y", "US 30Y Treasury Yield"),
]

SECTOR_ETFS: List[str] = [
    "XLK", "XLF", "XLV", "XLY", "XLP", "XLE", "XLI", "XLB", "XLU", "XLRE", "XLC"
]

SECTOR_NAMES: Dict[str, str] = {
    "XLK": "Information Technology",
    "XLF": "Financials",
    "XLV": "Health Care",
    "XLY": "Consumer Discretionary",
    "XLP": "Consumer Staples",
    "XLE": "Energy",
    "XLI": "Industrials",
    "XLB": "Materials",
    "XLU": "Utilities",
    "XLRE": "Real Estate",
    "XLC": "Communication Services",
}

MACRO_PROXIES: List[str] = ["^IRX", "HYG", "IEF", "DX-Y.NYB", "^VIX3M", "RSP"]

CACHE_TTL_SECONDS = 300
_BASELINE_TTL_SECONDS = 1200  # 20m full 1y baseline frames; 1m pulse fetches 5d deltas
_MARKETS_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"ts": None, "baseline_ts": None, "data": None, "frames": None}


def get_cached_markets_state() -> Tuple[Optional[Dict[str, Any]], Dict[str, pd.DataFrame]]:
    """Return cached markets overview dict and downloaded OHLCV frames without triggering network calls."""
    with _MARKETS_LOCK:
        data = _CACHE.get("data")
        frames = _CACHE.get("frames") or {}
        return data, frames


def _clamp_int(val: float, lo: int = 0, hi: int = 100) -> int:
    return int(round(max(lo, min(hi, val))))


def _interp(val: float, points: List[Tuple[float, float]]) -> float:
    if val <= points[0][0]:
        return points[0][1]
    if val >= points[-1][0]:
        return points[-1][1]
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        if x0 <= val <= x1:
            if x1 == x0:
                return y0
            t = (val - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
    return points[-1][1]


def classify_sentiment(score: int) -> str:
    if score < 20:
        return "Extreme Fear"
    if score < 40:
        return "Fear"
    if score < 60:
        return "Neutral"
    if score < 80:
        return "Greed"
    return "Extreme Greed"


def _normalize_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    work = df.dropna(how="all").copy()
    if work.empty:
        return pd.DataFrame()
    if hasattr(work.index, "tz") and work.index.tz is not None:
        work.index = work.index.tz_localize(None)
    work.index = pd.to_datetime(work.index).normalize()
    work = work[~work.index.duplicated(keep="last")].sort_index()
    return work


def _build_asset_item(
    symbol: str,
    display_symbol: str,
    name: str,
    category: str,
    df: Optional[pd.DataFrame],
) -> Dict[str, Any]:
    if df is None or df.empty or "Close" not in df.columns:
        return {
            "symbol": symbol,
            "display_symbol": display_symbol,
            "name": name,
            "category": category,
            "price": None,
            "change": None,
            "change_pct": None,
            "perf_1w": None,
            "perf_1m": None,
            "trend": "Neutral",
            "sparkline": [],
        }

    close = df["Close"].dropna().astype(float)
    if close.empty:
        return {
            "symbol": symbol,
            "display_symbol": display_symbol,
            "name": name,
            "category": category,
            "price": None,
            "change": None,
            "change_pct": None,
            "perf_1w": None,
            "perf_1m": None,
            "trend": "Neutral",
            "sparkline": [],
        }

    latest_price = float(close.iloc[-1])
    prev_price = float(close.iloc[-2]) if len(close) >= 2 else None
    change = (latest_price - prev_price) if prev_price else None
    change_pct = (change / prev_price) if (change is not None and prev_price) else None

    latest_dt = close.index[-1]

    def _ret_days(days: int) -> Optional[float]:
        target = latest_dt - timedelta(days=days)
        sub = close[close.index <= target]
        if sub.empty:
            return None
        base = float(sub.iloc[-1])
        return (latest_price - base) / base if base > 0 else None

    perf_1w = _ret_days(7)
    perf_1m = _ret_days(30)

    trend = "Neutral"
    if len(close) >= 20:
        sma20 = float(close.tail(20).mean())
        if latest_price > sma20 * 1.005:
            trend = "Bullish"
        elif latest_price < sma20 * 0.995:
            trend = "Bearish"

    spark = [round(float(x), 4) for x in close.tail(30).tolist()]
    return {
        "symbol": symbol,
        "display_symbol": display_symbol,
        "name": name,
        "category": category,
        "price": round(latest_price, 4),
        "change": round(change, 4) if change is not None else None,
        "change_pct": round(change_pct, 6) if change_pct is not None else None,
        "perf_1w": round(perf_1w, 6) if perf_1w is not None else None,
        "perf_1m": round(perf_1m, 6) if perf_1m is not None else None,
        "trend": trend,
        "sparkline": spark,
    }


def _compute_day_sentiment(
    dt: pd.Timestamp,
    frames: Dict[str, pd.DataFrame],
) -> Dict[str, int]:
    breadth_pool = SECTOR_ETFS + ["^GSPC", "^IXIC", "^DJI", "^RUT"]

    # 1. Market Breadth (20%) & 6. Sector Breadth (10%)
    adv_all = 0
    tot_all = 0
    adv_sec = 0
    tot_sec = 0
    pos_52w_list: List[float] = []
    above_mid = 0
    tot_mid = 0

    for sym in breadth_pool:
        df = frames.get(sym)
        if df is None or df.empty or "Close" not in df.columns:
            continue
        hist = df.loc[:dt]
        close = hist["Close"].dropna().astype(float)
        if len(close) < 2:
            continue
        cur = float(close.iloc[-1])
        prev = float(close.iloc[-2])
        if prev > 0:
            tot_all += 1
            if cur > prev:
                adv_all += 1
            if sym in SECTOR_ETFS:
                tot_sec += 1
                if cur > prev:
                    adv_sec += 1

        win52 = close.tail(252)
        hi52 = float(win52.max())
        lo52 = float(win52.min())
        if hi52 > lo52:
            pos = (cur - lo52) / (hi52 - lo52)
            pos_52w_list.append(pos * 100.0)
            tot_mid += 1
            if cur > (hi52 + lo52) / 2.0:
                above_mid += 1

    breadth_score = _clamp_int(100.0 * adv_all / tot_all) if tot_all > 0 else 50
    sector_score = _clamp_int(100.0 * adv_sec / tot_sec) if tot_sec > 0 else breadth_score
    highs_lows_score = _clamp_int(sum(pos_52w_list) / len(pos_52w_list)) if pos_52w_list else 50
    price_strength_score = _clamp_int(100.0 * above_mid / tot_mid) if tot_mid > 0 else 50

    # 3. Volume Trend (10%) via SPY (or ^GSPC)
    vol_score = 50
    vol_df = frames.get("SPY") if frames.get("SPY") is not None and not frames["SPY"].empty else frames.get("^GSPC")
    if vol_df is not None and not vol_df.empty and "Volume" in vol_df.columns:
        vhist = vol_df.loc[:dt]
        vclose = vhist["Close"].dropna().astype(float)
        vvol = vhist["Volume"].dropna().astype(float)
        if len(vclose) >= 2 and len(vvol) >= 20 and float(vvol.tail(20).mean()) > 0:
            ret = (float(vclose.iloc[-1]) - float(vclose.iloc[-2])) / float(vclose.iloc[-2])
            ratio = float(vvol.iloc[-1]) / float(vvol.tail(20).mean())
            delta = min(40.0, max(-15.0, (ratio - 1.0) * 45.0 + 8.0))
            vol_score = _clamp_int(50.0 + delta if ret >= 0 else 50.0 - delta)

    # 5. Market Momentum (15%) via ^GSPC (fallback SPY)
    mom_score = 50
    mom_df = frames.get("^GSPC") if frames.get("^GSPC") is not None and not frames["^GSPC"].empty else frames.get("SPY")
    if mom_df is not None and not mom_df.empty:
        mclose = mom_df.loc[:dt, "Close"].dropna().astype(float)
        if len(mclose) >= 2:
            cur = float(mclose.iloc[-1])
            prev = float(mclose.iloc[-2])
            chg = (cur - prev) / prev if prev > 0 else 0.0
            ma_ref = float(mclose.tail(min(50, len(mclose))).mean())
            ma_diff = (cur - ma_ref) / ma_ref if ma_ref > 0 else 0.0
            mom_score = _clamp_int(50.0 + chg * 1400.0 + ma_diff * 350.0)

    # 7. Volatility (15%) via ^VIX
    vix_score = 50
    vix_df = frames.get("^VIX")
    if vix_df is not None and not vix_df.empty:
        vix_close = vix_df.loc[:dt, "Close"].dropna().astype(float)
        if not vix_close.empty:
            vix_val = float(vix_close.iloc[-1])
            vix_score = _clamp_int(_interp(vix_val, [(12, 92), (16, 72), (20, 52), (25, 34), (32, 16), (45, 5)]))

    composite = _clamp_int(
        breadth_score * 0.20
        + highs_lows_score * 0.15
        + vol_score * 0.10
        + price_strength_score * 0.15
        + mom_score * 0.15
        + sector_score * 0.10
        + vix_score * 0.15
    )

    return {
        "score": composite,
        "breadth": breadth_score,
        "highs_lows": highs_lows_score,
        "volume": vol_score,
        "price_strength": price_strength_score,
        "momentum": mom_score,
        "sector_breadth": sector_score,
        "volatility": vix_score,
    }


_SENTIMENT_INDICATOR_DEFS: List[Tuple[str, str, int, str]] = [
    ("breadth", "Market Breadth", 20, "Advance/decline ratio across indices & sectors"),
    ("highs_lows", "52-Week Highs vs Lows", 15, "Average proximity to 52-week highs vs lows"),
    ("volume", "Volume Trend", 10, "SPY current volume vs 20-day average volume"),
    ("price_strength", "Price Strength", 15, "Share of markets & sectors above 52W midpoint"),
    ("momentum", "Market Momentum", 15, "S&P 500 daily momentum & trend vs 50D MA"),
    ("sector_breadth", "Sector Breadth", 10, "S&P sectors with positive daily change"),
    ("volatility", "Volatility", 15, "Low VIX = greed, high VIX = fear"),
]


def _pick_sentiment_reference_df(frames: Dict[str, pd.DataFrame]) -> Optional[pd.DataFrame]:
    for candidate in ("^GSPC", "SPY", "XLK"):
        df = frames.get(candidate)
        if df is not None and not df.empty:
            return df
    non_empty = [f for f in frames.values() if f is not None and not f.empty]
    return max(non_empty, key=len) if non_empty else None


def _build_sentiment_indicators(metrics: Dict[str, int]) -> List[Dict[str, Any]]:
    indicators = []
    for key, name, weight, desc in _SENTIMENT_INDICATOR_DEFS:
        sc = metrics.get(key, 50)
        indicators.append({
            "key": key,
            "name": name,
            "weight": weight,
            "score": sc,
            "sentiment": classify_sentiment(sc),
            "description": desc,
        })
    return indicators


def _empty_sentiment() -> Dict[str, Any]:
    return {
        "score": 50,
        "sentiment": "Neutral",
        "indicators": [],
        "history": [],
    }


def compute_sentiment_from_frames(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    ref_df = _pick_sentiment_reference_df(frames)
    if ref_df is None:
        return _empty_sentiment()

    dates = list(ref_df.index[-30:])
    if not dates:
        return _empty_sentiment()

    history: List[Dict[str, Any]] = []
    latest_metrics: Dict[str, int] = {}

    for dt in dates:
        m = _compute_day_sentiment(dt, frames)
        latest_metrics = m
        history.append({
            "date": dt.strftime("%b %d").replace(" 0", " "),
            "score": m["score"],
            "sentiment": classify_sentiment(m["score"]),
            "breadth": m["breadth"],
            "highs_lows": m["highs_lows"],
            "momentum": m["momentum"],
            "volatility": m["volatility"],
        })

    history.reverse()  # newest first
    overall = latest_metrics.get("score", 50)
    return {
        "score": overall,
        "sentiment": classify_sentiment(overall),
        "indicators": _build_sentiment_indicators(latest_metrics),
        "history": history,
    }


def _update_sentiment_latest_day(
    prev_sentiment: Optional[Dict[str, Any]],
    frames: Dict[str, pd.DataFrame],
) -> Dict[str, Any]:
    """Recompute only the latest trading day on cached 30-day sentiment history."""
    if not isinstance(prev_sentiment, dict) or len(prev_sentiment.get("history") or []) < 2:
        return compute_sentiment_from_frames(frames)

    ref_df = _pick_sentiment_reference_df(frames)
    if ref_df is None or ref_df.empty:
        return compute_sentiment_from_frames(frames)

    latest_dt = ref_df.index[-1]
    m = _compute_day_sentiment(latest_dt, frames)
    latest_label = latest_dt.strftime("%b %d").replace(" 0", " ")
    entry = {
        "date": latest_label,
        "score": m["score"],
        "sentiment": classify_sentiment(m["score"]),
        "breadth": m["breadth"],
        "highs_lows": m["highs_lows"],
        "momentum": m["momentum"],
        "volatility": m["volatility"],
    }
    history = list(prev_sentiment["history"])
    if history and history[0].get("date") == latest_label:
        history[0] = entry
    else:
        history = [entry] + history[:29]

    overall = m.get("score", 50)
    return {
        "score": overall,
        "sentiment": classify_sentiment(overall),
        "indicators": _build_sentiment_indicators(m),
        "history": history,
    }


def _merge_delta_frames(
    baseline_frames: Dict[str, pd.DataFrame],
    delta_frames: Dict[str, pd.DataFrame],
) -> Dict[str, pd.DataFrame]:
    """Patch fresh short-window OHLCV bars onto cached 1y baseline frames."""
    merged: Dict[str, pd.DataFrame] = {}
    for sym in set(baseline_frames) | set(delta_frames):
        base = baseline_frames.get(sym)
        delta = delta_frames.get(sym)
        if base is None or base.empty:
            merged[sym] = delta if delta is not None else pd.DataFrame()
        elif delta is None or delta.empty:
            merged[sym] = base
        else:
            combined = pd.concat([base, delta])
            combined = combined[~combined.index.duplicated(keep="last")].sort_index()
            merged[sym] = combined.tail(270)
    return merged


def _download_frames(symbols: List[str], *, period: str = "1y") -> Dict[str, pd.DataFrame]:
    frames: Dict[str, pd.DataFrame] = {}
    if not symbols:
        return frames
    try:
        raw = safe_yf_download(
            symbols,
            period=period,
            interval="1d",
            group_by="ticker",
            progress=False,
        )
        if raw is None or raw.empty:
            return frames

        if isinstance(raw.columns, pd.MultiIndex):
            lvl0 = set(raw.columns.get_level_values(0))
            for sym in symbols:
                if sym in lvl0:
                    frames[sym] = _normalize_frame(raw[sym])
        elif len(symbols) == 1:
            frames[symbols[0]] = _normalize_frame(raw)
    except Exception:
        pass
    return frames


def compute_macro_signals(frames: Dict[str, pd.DataFrame]) -> List[Dict[str, Any]]:
    def _close_series(sym: str) -> pd.Series:
        df = frames.get(sym)
        if df is None or df.empty or "Close" not in df.columns:
            return pd.Series(dtype=float)
        return df["Close"].dropna().astype(float)

    def _ago_val(series: pd.Series, days: int = 30) -> Optional[float]:
        if series.empty:
            return None
        target = series.index[-1] - timedelta(days=days)
        sub = series[series.index <= target]
        if sub.empty:
            return None
        return float(sub.iloc[-1])

    def _spark(series: pd.Series, decimals: int = 4) -> List[float]:
        return [round(float(x), decimals) for x in series.tail(30).tolist()]

    signals: List[Dict[str, Any]] = []

    # 1. 10Y - 3M Yield Curve Spread
    tnx = _close_series("^TNX")
    irx = _close_series("^IRX")
    if not tnx.empty and not irx.empty:
        aligned = pd.concat([tnx.rename("tnx"), irx.rename("irx")], axis=1).dropna()
        if not aligned.empty:
            spread_series = aligned["tnx"] - aligned["irx"]
            cur = float(spread_series.iloc[-1])
            prev_1m = _ago_val(spread_series, 30)
            delta_bps = (cur - prev_1m) * 100.0 if prev_1m is not None else None
            if cur < 0:
                status, tone = "Inverted", "bearish"
            elif cur < 0.25:
                status, tone = "Flat", "neutral"
            else:
                status, tone = "Normal", "bullish"
            signals.append({
                "key": "yield_curve_10y_3m",
                "name": "10Y–3M Yield Curve",
                "value": round(cur, 3),
                "display_value": f"{cur:+.2f}%",
                "chg_1m": f"{delta_bps:+.0f} bps (1M)" if delta_bps is not None else None,
                "status": status,
                "tone": tone,
                "description": "Treasury 10Y minus 3M yield spread — inversion signals tight liquidity/recession risk",
                "sparkline": _spark(spread_series, 3),
            })

    # 2. Credit Risk Appetite (HYG / IEF)
    hyg = _close_series("HYG")
    ief = _close_series("IEF")
    if not hyg.empty and not ief.empty:
        aligned = pd.concat([hyg.rename("hyg"), ief.rename("ief")], axis=1).dropna()
        if not aligned.empty and (aligned["ief"] > 0).all():
            ratio = aligned["hyg"] / aligned["ief"]
            cur = float(ratio.iloc[-1])
            prev_1m = _ago_val(ratio, 30)
            pct_1m = ((cur - prev_1m) / prev_1m) * 100.0 if (prev_1m is not None and prev_1m > 0) else None
            if pct_1m is not None and pct_1m >= 0.6:
                status, tone = "Risk-On Credit", "bullish"
            elif pct_1m is not None and pct_1m <= -0.6:
                status, tone = "Credit Stress", "bearish"
            else:
                status, tone = "Stable", "neutral"
            signals.append({
                "key": "credit_hyg_ief",
                "name": "Credit Appetite (HYG/IEF)",
                "value": round(cur, 4),
                "display_value": f"{cur:.3f}",
                "chg_1m": f"{pct_1m:+.2f}% (1M)" if pct_1m is not None else None,
                "status": status,
                "tone": tone,
                "description": "High-yield corporate bonds vs. 7–10Y Treasuries — falling ratio warns of credit stress",
                "sparkline": _spark(ratio, 4),
            })

    # 3. Copper / Gold Growth-to-Safety Ratio
    hg = _close_series("HG=F")
    gc = _close_series("GC=F")
    if not hg.empty and not gc.empty:
        aligned = pd.concat([hg.rename("hg"), gc.rename("gc")], axis=1).dropna()
        if not aligned.empty and (aligned["gc"] > 0).all():
            cg = (aligned["hg"] / aligned["gc"]) * 1000.0
            cur = float(cg.iloc[-1])
            prev_1m = _ago_val(cg, 30)
            pct_1m = ((cur - prev_1m) / prev_1m) * 100.0 if (prev_1m is not None and prev_1m > 0) else None
            if pct_1m is not None and pct_1m >= 2.0:
                status, tone = "Growth Expansion", "bullish"
            elif pct_1m is not None and pct_1m <= -2.0:
                status, tone = "Defensive / Deflationary", "bearish"
            else:
                status, tone = "Neutral", "neutral"
            signals.append({
                "key": "copper_gold",
                "name": "Copper / Gold Ratio",
                "value": round(cur, 3),
                "display_value": f"{cur:.2f}",
                "chg_1m": f"{pct_1m:+.2f}% (1M)" if pct_1m is not None else None,
                "status": status,
                "tone": tone,
                "description": "Industrial copper vs. safe-haven gold (×1000) — tracks cyclical growth vs. safety bid",
                "sparkline": _spark(cg, 3),
            })

    # 4. US Dollar Index (DXY)
    dxy = _close_series("DX-Y.NYB")
    if not dxy.empty:
        cur = float(dxy.iloc[-1])
        prev_1m = _ago_val(dxy, 30)
        pct_1m = ((cur - prev_1m) / prev_1m) * 100.0 if (prev_1m is not None and prev_1m > 0) else None
        if pct_1m is not None and pct_1m >= 1.5:
            status, tone = "Tightening (Strong USD)", "bearish"
        elif pct_1m is not None and pct_1m <= -1.5:
            status, tone = "Easing (Weak USD)", "bullish"
        else:
            status, tone = "Neutral", "neutral"
        signals.append({
            "key": "us_dollar",
            "name": "US Dollar Index (DXY)",
            "value": round(cur, 2),
            "display_value": f"{cur:.2f}",
            "chg_1m": f"{pct_1m:+.2f}% (1M)" if pct_1m is not None else None,
            "status": status,
            "tone": tone,
            "description": "Rapid USD strength tightens global financial conditions; weaker USD eases liquidity",
            "sparkline": _spark(dxy, 2),
        })

    # 5. VIX Volatility Regime
    vix = _close_series("^VIX")
    if not vix.empty:
        cur = float(vix.iloc[-1])
        prev_1m = _ago_val(vix, 30)
        delta_1m = (cur - prev_1m) if prev_1m is not None else None
        if cur < 15.0:
            status, tone = "Calm / Low Vol", "bullish"
        elif cur >= 22.0:
            status, tone = "Elevated / Stress", "bearish"
        else:
            status, tone = "Normal", "neutral"
        signals.append({
            "key": "vix_regime",
            "name": "VIX Volatility Regime",
            "value": round(cur, 2),
            "display_value": f"{cur:.2f}",
            "chg_1m": f"{delta_1m:+.2f} pts (1M)" if delta_1m is not None else None,
            "status": status,
            "tone": tone,
            "description": "CBOE Volatility Index — sub-15 signals calm risk appetite; above 22 signals hedging stress",
            "sparkline": _spark(vix, 2),
        })

    # 6. Small vs. Large Cap (RUT / SPX)
    rut = _close_series("^RUT")
    spx = _close_series("^GSPC")
    if not rut.empty and not spx.empty:
        aligned = pd.concat([rut.rename("rut"), spx.rename("spx")], axis=1).dropna()
        if not aligned.empty and (aligned["spx"] > 0).all():
            ratio = aligned["rut"] / aligned["spx"]
            cur = float(ratio.iloc[-1])
            prev_1m = _ago_val(ratio, 30)
            pct_1m = ((cur - prev_1m) / prev_1m) * 100.0 if (prev_1m is not None and prev_1m > 0) else None
            if pct_1m is not None and pct_1m >= 1.5:
                status, tone = "Broadening (Small-Cap Lead)", "bullish"
            elif pct_1m is not None and pct_1m <= -1.5:
                status, tone = "Narrow / Mega-Cap Lead", "bearish"
            else:
                status, tone = "Balanced", "neutral"
            signals.append({
                "key": "rut_spx_ratio",
                "name": "Small vs. Large Cap (RUT/SPX)",
                "value": round(cur, 4),
                "display_value": f"{cur:.3f}",
                "chg_1m": f"{pct_1m:+.2f}% (1M)" if pct_1m is not None else None,
                "status": status,
                "tone": tone,
                "description": "Russell 2000 vs. S&P 500 ratio — rising ratio confirms broad cyclical risk appetite",
                "sparkline": _spark(ratio, 4),
            })

    return signals


def get_effective_markets_cache_ttl_sec() -> int:
    """Return dynamic market overview cache TTL (faster during active work-hours window)."""
    try:
        from ...core.scheduler import get_active_market_cache_ttl_sec

        return get_active_market_cache_ttl_sec(default_ttl=CACHE_TTL_SECONDS)
    except Exception:
        return CACHE_TTL_SECONDS


def refresh_23x5_futures_tape(force_refresh: bool = True) -> int:
    """Refresh live 23x5 US equity futures quotes and update the cached Opening Tape if present."""
    live_fut = fetch_extended_quotes([s[0] for s in US_FUTURES], force_refresh=force_refresh)
    if not live_fut:
        return 0
    updated_count = 0
    with _MARKETS_LOCK:
        cached = _CACHE.get("data")
        frames = _CACHE.get("frames") or {}
    now = datetime.now(timezone.utc)
    if isinstance(cached, dict):
        futures = cached.get("futures") or []
        for item in futures:
            live = live_fut.get(item.get("symbol"))
            if not live:
                continue
            reg_p = live.get("regular_price")
            if reg_p is not None and reg_p > 0:
                item["price"] = round(float(reg_p), 4)
                if live.get("regular_change") is not None:
                    item["change"] = round(float(live["regular_change"]), 4)
                if live.get("regular_change_pct") is not None:
                    item["change_pct"] = round(float(live["regular_change_pct"]), 6)
                spark = list(item.get("sparkline") or [])
                if not spark or abs(float(spark[-1]) - float(reg_p)) > 1e-6:
                    spark.append(round(float(reg_p), 4))
                    item["sparkline"] = spark[-30:]
                updated_count += 1
        cached["opening_tape"] = compute_opening_tape(
            futures=futures,
            europe=cached.get("europe") or [],
            asia=cached.get("asia") or [],
            indices=cached.get("indices") or [],
            fx_rates=cached.get("fx_rates") or [],
            commodities=cached.get("commodities") or [],
            now_utc=now,
        )
        try:
            from .tactical import compute_tactical_horizon

            cached["tactical_outlook"] = compute_tactical_horizon(frames=frames, overview=cached)
        except Exception:
            pass
        cached["updated_at"] = now.isoformat()
        with _MARKETS_LOCK:
            _CACHE["ts"] = now
    else:
        for sym, _, _ in US_FUTURES:
            live = live_fut.get(sym)
            if live and live.get("regular_price"):
                updated_count += 1
    return updated_count


def get_markets_overview(force_refresh: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    effective_ttl = get_effective_markets_cache_ttl_sec()
    with _MARKETS_LOCK:
        cached_ts = _CACHE.get("ts")
        cached_baseline_ts = _CACHE.get("baseline_ts")
        cached_data = _CACHE.get("data")
        cached_frames = _CACHE.get("frames")

    if (
        not force_refresh
        and cached_data is not None
        and cached_ts is not None
        and (now - cached_ts).total_seconds() < effective_ttl
    ):
        return cached_data

    all_symbols = (
        [s[0] for s in US_FUTURES]
        + [s[0] for s in INDICES]
        + [s[0] for s in EUROPEAN_INDICES]
        + [s[0] for s in ASIAN_INDICES]
        + [s[0] for s in FX_RATES]
        + [s[0] for s in CRYPTO]
        + [s[0] for s in COMMODITIES]
        + SECTOR_ETFS
        + MACRO_PROXIES
        + ["SPY"]
    )
    dedup_symbols = list(dict.fromkeys(all_symbols))

    use_delta = bool(
        cached_frames
        and cached_baseline_ts is not None
        and (now - cached_baseline_ts).total_seconds() < _BASELINE_TTL_SECONDS
    )
    if use_delta:
        delta_frames = _download_frames(dedup_symbols, period="5d")
        frames = _merge_delta_frames(cached_frames, delta_frames)
        next_baseline_ts = cached_baseline_ts
    else:
        frames = _download_frames(dedup_symbols, period="1y")
        next_baseline_ts = now

    futures = [_build_asset_item(sym, disp, name, "futures", frames.get(sym)) for sym, disp, name in US_FUTURES]
    session_key, _ = get_us_market_session(now)
    if session_key != "regular" or any(item.get("price") is None for item in futures):
        live_fut = fetch_extended_quotes([s[0] for s in US_FUTURES], force_refresh=force_refresh)
        for item in futures:
            live = live_fut.get(item["symbol"])
            if not live:
                continue
            reg_p = live.get("regular_price")
            if reg_p is not None and reg_p > 0:
                item["price"] = round(float(reg_p), 4)
                if live.get("regular_change") is not None:
                    item["change"] = round(float(live["regular_change"]), 4)
                if live.get("regular_change_pct") is not None:
                    item["change_pct"] = round(float(live["regular_change_pct"]), 6)
                spark = list(item.get("sparkline") or [])
                if not spark or abs(float(spark[-1]) - float(reg_p)) > 1e-6:
                    spark.append(round(float(reg_p), 4))
                    item["sparkline"] = spark[-30:]

    indices = [_build_asset_item(sym, disp, name, "indices", frames.get(sym)) for sym, disp, name in INDICES]
    europe = [_build_asset_item(sym, disp, name, "europe", frames.get(sym)) for sym, disp, name in EUROPEAN_INDICES]
    asia = [_build_asset_item(sym, disp, name, "asia", frames.get(sym)) for sym, disp, name in ASIAN_INDICES]
    fx_rates = [_build_asset_item(sym, disp, name, "fx_rates", frames.get(sym)) for sym, disp, name in FX_RATES]
    # Free ECB FX backfill via Frankfurter when yfinance misses EURUSD=X / JPY=X / GBPUSD=X
    if os.environ.get("CREDENZA_TESTING") != "1":
        ecb_syms = {"EURUSD=X", "JPY=X", "GBPUSD=X"}
        if any(item.get("price") is None and item.get("symbol") in ecb_syms for item in fx_rates):
            try:
                from .frankfurter_fx import get_ecb_fx_snapshot

                ecb_res = get_ecb_fx_snapshot(force=False)
                ecb_pairs = (ecb_res.get("fx") or {}).get("pairs") or []
                by_yf = {str(p.get("yfinance_symbol") or ""): p for p in ecb_pairs if isinstance(p, dict)}
                for item in fx_rates:
                    if item.get("price") is None and item.get("symbol") in by_yf:
                        ep = by_yf[item["symbol"]]
                        item["price"] = ep.get("rate")
                        if ep.get("prev_rate") is not None:
                            item["change"] = round(float(ep["rate"]) - float(ep["prev_rate"]), 5)
                        if ep.get("chg_1d_pct") is not None:
                            item["change_pct"] = ep.get("chg_1d_pct")
                        if ep.get("sparkline"):
                            item["sparkline"] = list(ep["sparkline"])
            except Exception:
                pass
    crypto = [_build_asset_item(sym, disp, name, "crypto", frames.get(sym)) for sym, disp, name in CRYPTO]
    commodities = [_build_asset_item(sym, disp, name, "commodities", frames.get(sym)) for sym, disp, name in COMMODITIES]
    sectors = [_build_asset_item(sym, sym, SECTOR_NAMES[sym], "sectors", frames.get(sym)) for sym in SECTOR_ETFS]
    macro_signals = compute_macro_signals(frames)
    if use_delta and isinstance(cached_data, dict) and cached_data.get("sentiment"):
        sentiment = _update_sentiment_latest_day(cached_data["sentiment"], frames)
    else:
        sentiment = compute_sentiment_from_frames(frames)
    opening_tape = compute_opening_tape(
        futures=futures,
        europe=europe,
        asia=asia,
        indices=indices,
        fx_rates=fx_rates,
        commodities=commodities,
        now_utc=now,
    )

    payload: Dict[str, Any] = {
        "futures": futures,
        "indices": indices,
        "europe": europe,
        "asia": asia,
        "fx_rates": fx_rates,
        "crypto": crypto,
        "commodities": commodities,
        "sectors": sectors,
        "macro_signals": macro_signals,
        "sentiment": sentiment,
        "opening_tape": opening_tape,
        "updated_at": now.isoformat(),
    }
    try:
        from .tactical import compute_tactical_horizon

        payload["tactical_outlook"] = compute_tactical_horizon(frames=frames, overview=payload)
    except Exception:
        payload["tactical_outlook"] = None

    has_live_price = any(
        item.get("price") is not None for item in (futures + indices + sectors + crypto)
    )
    if has_live_price:
        with _MARKETS_LOCK:
            _CACHE["ts"] = now
            _CACHE["baseline_ts"] = next_baseline_ts
            _CACHE["data"] = payload
            _CACHE["frames"] = frames
    return payload


def _us_eastern_now(now_utc: Optional[datetime] = None) -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    try:
        return base.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return base.astimezone(timezone(timedelta(hours=-5)))


def get_us_market_session(now_utc: Optional[datetime] = None) -> Tuple[str, str]:
    """Return (session_key, human_label) for US 23x5 equities/futures clock."""
    now_et = _us_eastern_now(now_utc)
    wd = now_et.weekday()  # 0=Mon .. 6=Sun
    mins = now_et.hour * 60 + now_et.minute

    if wd == 5 or (wd == 6 and mins < 18 * 60) or (wd == 4 and mins >= 20 * 60):
        return ("weekend", "Weekend (Closed)")
    if wd <= 4 and (4 * 60) <= mins < (9 * 60 + 30):
        return ("premarket", "Pre-Market (23×5)")
    if wd <= 4 and (9 * 60 + 30) <= mins < (16 * 60):
        return ("regular", "Regular Session")
    if wd <= 4 and (16 * 60) <= mins < (20 * 60):
        return ("afterhours", "After-Hours (23×5)")
    return ("overnight", "Overnight Futures (23×5)")


def compute_opening_tape(
    futures: List[Dict[str, Any]],
    europe: List[Dict[str, Any]],
    asia: List[Dict[str, Any]],
    indices: List[Dict[str, Any]],
    fx_rates: List[Dict[str, Any]],
    commodities: List[Dict[str, Any]],
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Synthesize a 23x5 Opening Tape regime signal from US futures, Europe/Asia, VIX, 10Y, and DXY."""
    now_ts = now_utc or datetime.now(timezone.utc)
    session_key, session_label = get_us_market_session(now_ts)

    fut_by_sym = {str(it.get("symbol") or ""): it for it in futures}
    weights = [("ES=F", 0.40), ("NQ=F", 0.35), ("YM=F", 0.15), ("RTY=F", 0.10)]
    w_sum = 0.0
    weighted_ret = 0.0
    for sym, w in weights:
        chg = fut_by_sym.get(sym, {}).get("change_pct")
        if chg is not None:
            weighted_ret += float(chg) * w
            w_sum += w

    avg_fut: Optional[float] = (weighted_ret / w_sum) if w_sum > 0 else None
    es_chg = fut_by_sym.get("ES=F", {}).get("change_pct")
    nq_chg = fut_by_sym.get("NQ=F", {}).get("change_pct")
    ym_chg = fut_by_sym.get("YM=F", {}).get("change_pct")
    rty_chg = fut_by_sym.get("RTY=F", {}).get("change_pct")

    suffix = "Open" if session_key in ("premarket", "overnight") else "Tape"
    if avg_fut is None:
        regime, tone = "Flat / Mixed", "neutral"
    elif avg_fut <= -0.010:
        regime, tone = f"Risk-Off {suffix}", "bearish"
    elif avg_fut <= -0.003:
        regime, tone = f"Soft {suffix}", "bearish"
    elif avg_fut < 0.003:
        regime, tone = "Flat / Mixed", "neutral"
    elif avg_fut < 0.010:
        regime, tone = f"Firm {suffix}", "bullish"
    else:
        regime, tone = f"Risk-On {suffix}", "bullish"

    lead_index: Optional[str] = None
    if es_chg is not None and nq_chg is not None and abs(nq_chg - es_chg) >= 0.0025:
        lead_index = "Tech leading" if nq_chg > es_chg else "Tech lagging"
    else:
        named_moves = [
            (name, val)
            for name, val in [("S&P 500", es_chg), ("Nasdaq 100", nq_chg), ("Dow 30", ym_chg), ("Russell 2000", rty_chg)]
            if val is not None
        ]
        if named_moves:
            if avg_fut is not None and avg_fut < 0:
                weakest = min(named_moves, key=lambda x: x[1])
                lead_index = f"{weakest[0]} dragging ({weakest[1] * 100:+.2f}%)"
            else:
                strongest = max(named_moves, key=lambda x: x[1])
                lead_index = f"{strongest[0]} leading ({strongest[1] * 100:+.2f}%)"

    drivers: List[str] = []
    if es_chg is not None and nq_chg is not None:
        drivers.append(f"ES {es_chg * 100:+.2f}% · NQ {nq_chg * 100:+.2f}%")
    elif avg_fut is not None:
        drivers.append(f"US Futures {avg_fut * 100:+.2f}%")

    eu_chgs = [float(x["change_pct"]) for x in europe if x.get("change_pct") is not None]
    if eu_chgs:
        eu_avg = sum(eu_chgs) / len(eu_chgs)
        if abs(eu_avg) >= 0.003:
            drivers.append(f"Europe {'up' if eu_avg >= 0 else 'down'} ({eu_avg * 100:+.2f}%)")

    asia_chgs = [float(x["change_pct"]) for x in asia if x.get("change_pct") is not None]
    if asia_chgs:
        asia_avg = sum(asia_chgs) / len(asia_chgs)
        if abs(asia_avg) >= 0.005:
            drivers.append(f"Asia {'up' if asia_avg >= 0 else 'down'} ({asia_avg * 100:+.2f}%)")

    vix_item = next((x for x in indices if x.get("symbol") == "^VIX"), None)
    if vix_item and vix_item.get("price") is not None:
        vix_val = float(vix_item["price"])
        if vix_val >= 18.0 or vix_val < 14.0:
            vix_lbl = "elevated" if vix_val >= 20.0 else ("firm" if vix_val >= 18.0 else "calm")
            drivers.append(f"VIX {vix_val:.1f} ({vix_lbl})")

    tnx_item = next((x for x in indices if x.get("symbol") == "^TNX"), None)
    if tnx_item and tnx_item.get("price") is not None and tnx_item.get("change") is not None:
        tnx_p = float(tnx_item["price"])
        tnx_bps = float(tnx_item["change"]) * 100.0
        if abs(tnx_bps) >= 3.0:
            drivers.append(f"US10Y {tnx_p:.2f}% ({tnx_bps:+.0f} bps)")

    dxy_item = next((x for x in fx_rates if x.get("symbol") == "DX-Y.NYB"), None)
    if dxy_item and dxy_item.get("change_pct") is not None:
        dxy_chg = float(dxy_item["change_pct"])
        if abs(dxy_chg) >= 0.003:
            drivers.append(f"DXY {dxy_chg * 100:+.2f}%")

    wti_item = next((x for x in commodities if x.get("symbol") == "CL=F"), None)
    if wti_item and wti_item.get("change_pct") is not None:
        wti_chg = float(wti_item["change_pct"])
        if abs(wti_chg) >= 0.015:
            drivers.append(f"WTI {wti_chg * 100:+.1f}%")

    if avg_fut is None:
        headline = "Live futures unavailable — check regional sessions and commodities."
    else:
        dir_word = "pointing lower" if avg_fut <= -0.003 else ("pointing higher" if avg_fut >= 0.003 else "little changed")
        lead_note = f" with {lead_index.lower()}" if lead_index else ""
        if session_key in ("premarket", "overnight"):
            headline = f"US equity futures {dir_word} ({avg_fut * 100:+.2f}% wtd) ahead of the cash open{lead_note}."
        elif session_key == "afterhours":
            headline = f"After-hours US futures {dir_word} ({avg_fut * 100:+.2f}% wtd){lead_note}."
        elif session_key == "regular":
            headline = f"Intraday US futures {dir_word} ({avg_fut * 100:+.2f}% wtd){lead_note}."
        else:
            headline = f"Weekend closure — latest US futures settled {avg_fut * 100:+.2f}% wtd{lead_note}."

    return {
        "session": session_key,
        "session_label": session_label,
        "regime": regime,
        "tone": tone,
        "headline": headline,
        "avg_futures_pct": round(avg_fut, 6) if avg_fut is not None else None,
        "es_change_pct": round(float(es_chg), 6) if es_chg is not None else None,
        "nq_change_pct": round(float(nq_chg), 6) if nq_chg is not None else None,
        "ym_change_pct": round(float(ym_chg), 6) if ym_chg is not None else None,
        "rty_change_pct": round(float(rty_chg), 6) if rty_chg is not None else None,
        "lead_index": lead_index,
        "drivers": drivers[:4],
        "updated_at": now_ts.isoformat(),
    }


def summarize_opening_tape_for_ai(overview: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Serialize 23x5 futures and Opening Tape signal with unambiguous percentage-point units for LLMs."""
    ov = overview
    if ov is None:
        try:
            ov = get_markets_overview(force_refresh=False)
        except Exception:
            return {}
    if not isinstance(ov, dict):
        return {}

    tape = ov.get("opening_tape") or {}
    futs = ov.get("futures") or []
    if not tape and not futs:
        return {}

    avg_pct = tape.get("avg_futures_pct")
    return {
        "session": tape.get("session"),
        "session_label": tape.get("session_label"),
        "regime": tape.get("regime"),
        "tone": tape.get("tone"),
        "headline": tape.get("headline"),
        "avg_futures_chg_pct_pts": round(float(avg_pct) * 100.0, 2) if avg_pct is not None else None,
        "lead_index": tape.get("lead_index"),
        "drivers": list(tape.get("drivers") or []),
        "futures": [
            {
                "symbol": f.get("display_symbol") or f.get("symbol"),
                "name": f.get("name"),
                "price": f.get("price"),
                "chg_pct_pts": (
                    round(float(f["change_pct"]) * 100.0, 2)
                    if f.get("change_pct") is not None
                    else None
                ),
            }
            for f in futs
            if f.get("price") is not None or f.get("change_pct") is not None
        ],
        "updated_at": tape.get("updated_at"),
    }
