from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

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

MACRO_PROXIES: List[str] = ["^IRX", "HYG", "IEF", "DX-Y.NYB"]

CACHE_TTL_SECONDS = 300
_CACHE: Dict[str, Any] = {"ts": None, "data": None}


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


def compute_sentiment_from_frames(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    ref_df = None
    for candidate in ("^GSPC", "SPY", "XLK"):
        df = frames.get(candidate)
        if df is not None and not df.empty:
            ref_df = df
            break
    if ref_df is None:
        non_empty = [f for f in frames.values() if f is not None and not f.empty]
        if not non_empty:
            return {
                "score": 50,
                "sentiment": "Neutral",
                "indicators": [],
                "history": [],
            }
        ref_df = max(non_empty, key=len)

    dates = list(ref_df.index[-30:])
    if not dates:
        return {
            "score": 50,
            "sentiment": "Neutral",
            "indicators": [],
            "history": [],
        }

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

    indicator_defs = [
        ("breadth", "Market Breadth", 20, "Advance/decline ratio across indices & sectors"),
        ("highs_lows", "52-Week Highs vs Lows", 15, "Average proximity to 52-week highs vs lows"),
        ("volume", "Volume Trend", 10, "SPY current volume vs 20-day average volume"),
        ("price_strength", "Price Strength", 15, "Share of markets & sectors above 52W midpoint"),
        ("momentum", "Market Momentum", 15, "S&P 500 daily momentum & trend vs 50D MA"),
        ("sector_breadth", "Sector Breadth", 10, "S&P sectors with positive daily change"),
        ("volatility", "Volatility", 15, "Low VIX = greed, high VIX = fear"),
    ]

    indicators = []
    for key, name, weight, desc in indicator_defs:
        sc = latest_metrics.get(key, 50)
        indicators.append({
            "key": key,
            "name": name,
            "weight": weight,
            "score": sc,
            "sentiment": classify_sentiment(sc),
            "description": desc,
        })

    overall = latest_metrics.get("score", 50)
    return {
        "score": overall,
        "sentiment": classify_sentiment(overall),
        "indicators": indicators,
        "history": history,
    }


def _download_frames(symbols: List[str]) -> Dict[str, pd.DataFrame]:
    frames: Dict[str, pd.DataFrame] = {}
    if not symbols:
        return frames
    try:
        raw = yf.download(
            symbols,
            period="1y",
            interval="1d",
            group_by="ticker",
            threads=True,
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


def get_markets_overview(force_refresh: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if (
        not force_refresh
        and _CACHE["data"] is not None
        and _CACHE["ts"] is not None
        and (now - _CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
    ):
        return _CACHE["data"]

    all_symbols = (
        [s[0] for s in INDICES]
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
    frames = _download_frames(dedup_symbols)

    indices = [_build_asset_item(sym, disp, name, "indices", frames.get(sym)) for sym, disp, name in INDICES]
    europe = [_build_asset_item(sym, disp, name, "europe", frames.get(sym)) for sym, disp, name in EUROPEAN_INDICES]
    asia = [_build_asset_item(sym, disp, name, "asia", frames.get(sym)) for sym, disp, name in ASIAN_INDICES]
    fx_rates = [_build_asset_item(sym, disp, name, "fx_rates", frames.get(sym)) for sym, disp, name in FX_RATES]
    crypto = [_build_asset_item(sym, disp, name, "crypto", frames.get(sym)) for sym, disp, name in CRYPTO]
    commodities = [_build_asset_item(sym, disp, name, "commodities", frames.get(sym)) for sym, disp, name in COMMODITIES]
    sectors = [_build_asset_item(sym, sym, SECTOR_NAMES[sym], "sectors", frames.get(sym)) for sym in SECTOR_ETFS]
    macro_signals = compute_macro_signals(frames)
    sentiment = compute_sentiment_from_frames(frames)

    payload = {
        "indices": indices,
        "europe": europe,
        "asia": asia,
        "fx_rates": fx_rates,
        "crypto": crypto,
        "commodities": commodities,
        "sectors": sectors,
        "macro_signals": macro_signals,
        "sentiment": sentiment,
        "updated_at": now.isoformat(),
    }
    has_live_price = any(
        item.get("price") is not None for item in (indices + sectors + crypto)
    )
    if has_live_price:
        _CACHE["ts"] = now
        _CACHE["data"] = payload
    return payload
