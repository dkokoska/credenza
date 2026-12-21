from datetime import date, datetime, timezone
import json
import math
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from .db import get_alpha_connection as get_connection
from .schema import compute_live_model_metrics


def _clean_float(val: Any, decimals: int = 4) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, decimals)


def _clamp_int(val: float, lo: int = -100, hi: int = 100) -> int:
    return int(round(max(lo, min(hi, float(val)))))


def _tone_from_score(score: int, thresh: int = 15) -> str:
    if score >= thresh:
        return "bullish"
    if score <= -thresh:
        return "bearish"
    return "neutral"


def _days_until_str(date_str: Optional[str]) -> Optional[int]:
    if not date_str:
        return None
    raw = str(date_str).strip()[:10]
    if len(raw) < 10:
        return None
    try:
        return (date.fromisoformat(raw) - datetime.now(timezone.utc).date()).days
    except ValueError:
        return None


def _compute_rsi_series(close: pd.Series, period: int = 2) -> Optional[float]:
    if close is None or len(close) < period + 2:
        return None
    delta = close.diff().dropna()
    if len(delta) < period:
        return None
    gains = delta.clip(lower=0.0)
    losses = (-delta).clip(lower=0.0)
    avg_gain = float(gains.ewm(alpha=1.0 / period, adjust=False).mean().iloc[-1])
    avg_loss = float(losses.ewm(alpha=1.0 / period, adjust=False).mean().iloc[-1])
    if math.isnan(avg_gain) or math.isnan(avg_loss):
        return None
    if avg_loss <= 1e-12:
        return 100.0 if avg_gain > 1e-12 else 50.0
    rs = avg_gain / avg_loss
    return _clean_float(100.0 - (100.0 / (1.0 + rs)), 2)


def _series_for(frames: Dict[str, pd.DataFrame], sym: str, col: str = "Close") -> pd.Series:
    df = frames.get(sym)
    if df is None or df.empty or col not in df.columns:
        return pd.Series(dtype=float)
    s = pd.to_numeric(df[col], errors="coerce").dropna().astype(float)
    return s


def _compute_universe_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute(
        """
        SELECT price, change_pct, sma_20, sma_50, rsi_14, day_low, day_high
        FROM stocks
        WHERE is_benchmark = 0 AND price IS NOT NULL AND price > 0
        """
    ).fetchall()
    total = len(rows)
    if total == 0:
        return {
            "total": 0,
            "pct_above_20": None,
            "pct_above_50": None,
            "pct_oversold_30": None,
            "pct_advancing": None,
            "median_clv": None,
        }

    c20_tot = c20_above = 0
    c50_tot = c50_above = 0
    rsi_tot = rsi_under30 = 0
    chg_tot = chg_pos = 0
    clvs: List[float] = []

    for r in rows:
        p = float(r["price"])
        sma20 = r["sma_20"]
        sma50 = r["sma_50"]
        rsi = r["rsi_14"]
        chg = r["change_pct"]
        lo = r["day_low"]
        hi = r["day_high"]

        if sma20 is not None and float(sma20) > 0:
            c20_tot += 1
            if p >= float(sma20):
                c20_above += 1
        if sma50 is not None and float(sma50) > 0:
            c50_tot += 1
            if p >= float(sma50):
                c50_above += 1
        if rsi is not None:
            rsi_tot += 1
            if float(rsi) < 30.0:
                rsi_under30 += 1
        if chg is not None:
            chg_tot += 1
            if float(chg) > 0:
                chg_pos += 1
        if lo is not None and hi is not None:
            span = float(hi) - float(lo)
            if span > 1e-9:
                clv = max(0.0, min(1.0, (p - float(lo)) / span))
                clvs.append(clv)

    median_clv = _clean_float(float(np.median(clvs)), 3) if clvs else None
    return {
        "total": total,
        "pct_above_20": _clean_float(100.0 * c20_above / c20_tot, 1) if c20_tot else None,
        "pct_above_50": _clean_float(100.0 * c50_above / c50_tot, 1) if c50_tot else None,
        "pct_oversold_30": _clean_float(100.0 * rsi_under30 / rsi_tot, 1) if rsi_tot else None,
        "pct_advancing": _clean_float(100.0 * chg_pos / chg_tot, 1) if chg_tot else None,
        "median_clv": median_clv,
    }


def _sub_vix_term_structure(
    frames: Dict[str, pd.DataFrame],
    bench_map: Dict[str, sqlite3.Row],
) -> Dict[str, Any]:
    vix = _series_for(frames, "^VIX")
    vix3m = _series_for(frames, "^VIX3M")

    if not vix.empty and not vix3m.empty:
        aligned = pd.concat([vix.rename("vix"), vix3m.rename("vix3m")], axis=1).dropna()
        aligned = aligned[aligned["vix3m"] > 0]
        if not aligned.empty:
            ratio_s = aligned["vix"] / aligned["vix3m"]
            cur = float(ratio_s.iloc[-1])
            prev = float(ratio_s.iloc[-2]) if len(ratio_s) >= 2 else cur
            slope = cur - prev
            if cur >= 1.07 and slope <= -0.015:
                sc = _clamp_int(55 + min(30, (cur - 1.05) * 180))
                status = "Peak Backwardation Hook"
                detail = f"VIX/VIX3M at {cur:.3f} curling down ({slope:+.3f}/d): acute panic exhaustion setup."
            elif cur >= 1.02:
                sc = _clamp_int(-50 - min(45, (cur - 1.02) * 350 + max(0.0, slope) * 400))
                status = "Inverted (Panic Stress)"
                detail = f"Front VIX exceeds 3M vol ({cur:.3f}, {slope:+.3f}/d): hedging pressure favors caution."
            elif cur >= 0.96:
                sc = -25 if slope > 0.01 else -10
                status = "Flattening Curve"
                detail = f"VIX/VIX3M at {cur:.3f} nearing inversion ({slope:+.3f}/d): elevated near-term caution."
            elif cur <= 0.88:
                sc = 32
                status = "Steep Contango"
                detail = f"VIX/VIX3M calm at {cur:.3f}: benign volatility curve supports dip-buying."
            else:
                sc = 12
                status = "Normal Contango"
                detail = f"VIX/VIX3M healthy at {cur:.3f}: no near-term volatility inversion."
            return {
                "key": "vix_term_structure",
                "name": "VIX Term Structure",
                "weight": 20,
                "score": sc,
                "tone": _tone_from_score(sc),
                "display_value": f"{cur:.2f}x",
                "status": status,
                "detail": detail,
            }

    # Offline / single-series fallback via VIX vs 20D SMA
    vix_val: Optional[float] = float(vix.iloc[-1]) if not vix.empty else None
    vix_sma20: Optional[float] = float(vix.tail(20).mean()) if len(vix) >= 5 else None
    if vix_val is None and "^VIX" in bench_map:
        vix_val = _clean_float(bench_map["^VIX"]["price"], 2)
        vix_sma20 = _clean_float(bench_map["^VIX"]["sma_20"], 2)

    if vix_val is not None:
        ref = vix_sma20 if (vix_sma20 and vix_sma20 > 0) else 19.0
        rel = vix_val / ref
        if rel >= 1.25 or vix_val >= 28.0:
            sc = -55
            status = "Vol Spike"
            detail = f"VIX at {vix_val:.1f} ({rel:.2f}x 20D): acute volatility expansion."
        elif rel >= 1.08 or vix_val >= 22.0:
            sc = -25
            status = "Elevated Vol"
            detail = f"VIX at {vix_val:.1f} above baseline ({rel:.2f}x): near-term risk-off hedge bid."
        elif vix_val <= 15.0:
            sc = 28
            status = "Low Vol"
            detail = f"VIX calm at {vix_val:.1f}: supportive volatility backdrop."
        else:
            sc = 8
            status = "Normal Vol"
            detail = f"VIX stable at {vix_val:.1f}."
        return {
            "key": "vix_term_structure",
            "name": "VIX Term Structure",
            "weight": 20,
            "score": sc,
            "tone": _tone_from_score(sc),
            "display_value": f"VIX {vix_val:.1f}",
            "status": status,
            "detail": detail,
        }

    return {
        "key": "vix_term_structure",
        "name": "VIX Term Structure",
        "weight": 20,
        "score": 0,
        "tone": "neutral",
        "display_value": "—",
        "status": "Unavailable",
        "detail": "Volatility term data unavailable.",
    }


def _sub_internal_breadth(u: Dict[str, Any]) -> Dict[str, Any]:
    total = int(u.get("total") or 0)
    p20 = u.get("pct_above_20")
    p50 = u.get("pct_above_50")
    pos30 = u.get("pct_oversold_30") or 0.0
    adv = u.get("pct_advancing")

    if total == 0 or p20 is None:
        return {
            "key": "internal_breadth",
            "name": "Universe Breadth",
            "weight": 20,
            "score": 0,
            "tone": "neutral",
            "display_value": "—",
            "status": "No Universe Data",
            "detail": "SQLite equity universe needs at least one refresh for internal breadth.",
        }

    if p20 <= 18.0 or pos30 >= 30.0:
        sc = _clamp_int(38 + (pos30 - 15.0) * 0.8)
        status = "Washout Coil"
        detail = f"Only {p20:.0f}% above 20-DMA & {pos30:.0f}% RSI<30 across {total} stocks: washed-out rebound coil."
    elif adv is not None and adv >= 74.0 and p20 >= 50.0:
        sc = 52
        status = "Breadth Thrust"
        detail = f"{adv:.0f}% advancing today with {p20:.0f}% above 20-DMA: strong 2-5D follow-through breadth."
    elif p20 < 48.0 and (adv is None or adv < 38.0):
        sc = -48
        status = "Early Breakdown"
        detail = f"{p20:.0f}% above 20-DMA with {adv if adv is not None else 0:.0f}% advancing: mid-cycle distribution risk."
    elif p20 >= 62.0 and (p50 is None or p50 >= 55.0):
        sc = 25
        status = "Constructive"
        detail = f"{p20:.0f}% above 20-DMA ({p50 if p50 is not None else 0:.0f}% >50D): healthy participation."
    else:
        sc = 0
        status = "Mixed Breadth"
        detail = f"{p20:.0f}% above 20-DMA, {pos30:.0f}% oversold across {total} stocks."

    return {
        "key": "internal_breadth",
        "name": "Universe Breadth",
        "weight": 20,
        "score": sc,
        "tone": _tone_from_score(sc),
        "display_value": f"{p20:.0f}% >20D",
        "status": status,
        "detail": detail,
    }


def _sub_rsi2_stretch(
    frames: Dict[str, pd.DataFrame],
    bench_map: Dict[str, sqlite3.Row],
) -> Dict[str, Any]:
    close = _series_for(frames, "SPY")
    label_sym = "SPY"
    if close.empty:
        close = _series_for(frames, "^GSPC")
        label_sym = "SPX"

    if len(close) >= 25:
        cur = float(close.iloc[-1])
        sma20 = float(close.tail(20).mean())
        std20 = float(close.tail(20).std(ddof=0))
        sma200 = float(close.tail(min(200, len(close))).mean()) if len(close) >= 60 else sma20
        z20 = (cur - sma20) / std20 if (std20 and std20 > 1e-9 and not math.isnan(std20)) else 0.0
        rsi2 = _compute_rsi_series(close, 2)
        rsi2_val = rsi2 if rsi2 is not None else 50.0
        above_200 = cur >= sma200

        if above_200:
            if rsi2_val <= 12.0 or z20 <= -1.8:
                sc = 65
                status = "Bull-Trend Dip"
                detail = f"{label_sym} above 200-DMA with RSI-2 {rsi2_val:.0f} ({z20:+.1f}σ): high-probability 2-5D mean reversion."
            elif rsi2_val <= 26.0 or z20 <= -1.0:
                sc = 35
                status = "Pullback Buy Zone"
                detail = f"{label_sym} >200-DMA cooling to RSI-2 {rsi2_val:.0f} ({z20:+.1f}σ): constructive dip."
            elif rsi2_val >= 92.0 and z20 >= 1.8:
                sc = -30
                status = "Short-Term Stretched"
                detail = f"{label_sym} RSI-2 {rsi2_val:.0f} at +{z20:.1f}σ above 20-DMA: pause risk."
            else:
                sc = 12
                status = "Uptrend Intact"
                detail = f"{label_sym} holding above 200-DMA (RSI-2 {rsi2_val:.0f}, {z20:+.1f}σ)."
        else:
            if rsi2_val <= 6.0 and z20 <= -2.4:
                sc = 25
                status = "Extreme Stretch (<200D)"
                detail = f"{label_sym} below 200-DMA but washed out (RSI-2 {rsi2_val:.0f}, {z20:+.1f}σ): tactical bounce risk."
            elif rsi2_val >= 82.0:
                sc = -55
                status = "Bear-Rally Overbought"
                detail = f"{label_sym} below 200-DMA with RSI-2 {rsi2_val:.0f}: fade/supply risk."
            elif z20 <= -0.6 and rsi2_val < 48.0:
                sc = -48
                status = "Downtrend Slide"
                detail = f"{label_sym} below 200-DMA & sliding ({z20:+.1f}σ, RSI-2 {rsi2_val:.0f}): fragile trend."
            else:
                sc = -20
                status = "Sub-200D Caution"
                detail = f"{label_sym} below 200-DMA (RSI-2 {rsi2_val:.0f}, {z20:+.1f}σ)."

        return {
            "key": "rsi2_regime_stretch",
            "name": f"{label_sym} RSI-2 & 20D Stretch",
            "weight": 20,
            "score": sc,
            "tone": _tone_from_score(sc),
            "display_value": f"RSI2 {rsi2_val:.0f} · {z20:+.1f}σ",
            "status": status,
            "detail": detail,
        }

    # Offline fallback from benchmark row in SQLite
    ref_row = bench_map.get("COMP:IND") or bench_map.get("DJI")
    if ref_row is not None and ref_row["price"] and ref_row["sma_20"]:
        cur = float(ref_row["price"])
        sma20 = float(ref_row["sma_20"])
        sma200 = float(ref_row["sma_200"] or sma20)
        rsi14 = float(ref_row["rsi_14"] or 50.0)
        pct20 = ((cur - sma20) / sma20) * 100.0
        above_200 = cur >= sma200
        if rsi14 < 34.0:
            sc = 40 if above_200 else -15
            status = "Oversold Pullback" if above_200 else "Sub-200D Washout"
        elif cur < sma20 and not above_200:
            sc = -45
            status = "Downtrend Slide"
        elif cur < sma20:
            sc = -15
            status = "Below 20-DMA"
        else:
            sc = 22
            status = "Above 20-DMA"
        return {
            "key": "rsi2_regime_stretch",
            "name": "Index Trend & Stretch",
            "weight": 20,
            "score": sc,
            "tone": _tone_from_score(sc),
            "display_value": f"RSI14 {rsi14:.0f} ({pct20:+.1f}%)",
            "status": status,
            "detail": f"Benchmark {ref_row['symbol']} is {pct20:+.1f}% vs 20-DMA (RSI-14 {rsi14:.1f}).",
        }

    return {
        "key": "rsi2_regime_stretch",
        "name": "Index RSI-2 & Stretch",
        "weight": 20,
        "score": 0,
        "tone": "neutral",
        "display_value": "—",
        "status": "Unavailable",
        "detail": "SPY/S&P 500 series unavailable.",
    }


def _sub_credit_and_equal_weight(
    frames: Dict[str, pd.DataFrame],
    overview: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    hyg = _series_for(frames, "HYG")
    ief = _series_for(frames, "IEF")
    rsp = _series_for(frames, "RSP")
    spy = _series_for(frames, "SPY")

    credit_5d: Optional[float] = None
    eq_5d: Optional[float] = None
    spy_5d: Optional[float] = None

    if not hyg.empty and not ief.empty:
        al = pd.concat([hyg.rename("hyg"), ief.rename("ief")], axis=1).dropna()
        al = al[al["ief"] > 0]
        if len(al) >= 6:
            r = al["hyg"] / al["ief"]
            credit_5d = ((float(r.iloc[-1]) - float(r.iloc[-6])) / float(r.iloc[-6])) * 100.0
    if not rsp.empty and not spy.empty:
        al = pd.concat([rsp.rename("rsp"), spy.rename("spy")], axis=1).dropna()
        al = al[al["spy"] > 0]
        if len(al) >= 6:
            r = al["rsp"] / al["spy"]
            eq_5d = ((float(r.iloc[-1]) - float(r.iloc[-6])) / float(r.iloc[-6])) * 100.0
            spy_5d = ((float(al["spy"].iloc[-1]) - float(al["spy"].iloc[-6])) / float(al["spy"].iloc[-6])) * 100.0

    if credit_5d is not None or eq_5d is not None:
        c5 = credit_5d or 0.0
        e5 = eq_5d or 0.0
        if spy_5d is not None and spy_5d <= -1.2 and (c5 >= -0.15 or e5 >= 0.35):
            sc = 42
            status = "Bullish Divergence"
            detail = f"SPY down {spy_5d:+.1f}% 5D while HYG/IEF ({c5:+.2f}%) & RSP/SPY ({e5:+.2f}%) hold firm."
        elif c5 <= -0.55 and (eq_5d is None or e5 <= -0.35):
            sc = -52
            status = "Credit + Breadth Confirm"
            detail = f"HYG/IEF ({c5:+.2f}% 5D) & RSP/SPY ({e5:+.2f}% 5D) both breaking down: institutional de-risking."
        elif c5 >= 0.35 and e5 >= 0.25:
            sc = 35
            status = "Broad Risk-On"
            detail = f"Credit HYG/IEF ({c5:+.2f}% 5D) & equal-weight RSP/SPY ({e5:+.2f}% 5D) expanding."
        elif c5 <= -0.45:
            sc = -30
            status = "Credit Softening"
            detail = f"HYG/IEF down {c5:+.2f}% over 5 sessions."
        else:
            sc = 5
            status = "Balanced"
            detail = f"5D HYG/IEF {c5:+.2f}% · RSP/SPY {e5:+.2f}%."
        return {
            "key": "credit_and_equal_weight",
            "name": "Credit & Equal-Weight (HYG/RSP)",
            "weight": 15,
            "score": sc,
            "tone": _tone_from_score(sc),
            "display_value": f"HY {c5:+.1f}% · EW {e5:+.1f}%",
            "status": status,
            "detail": detail,
        }

    # Macro overview fallback
    sigs = (overview or {}).get("macro_signals") or []
    credit_sig = next((s for s in sigs if s.get("key") == "credit_hyg_ief"), None)
    if credit_sig:
        tone = str(credit_sig.get("tone") or "neutral")
        sc = 28 if tone == "bullish" else (-35 if tone == "bearish" else 0)
        return {
            "key": "credit_and_equal_weight",
            "name": "Credit & Equal-Weight",
            "weight": 15,
            "score": sc,
            "tone": _tone_from_score(sc),
            "display_value": str(credit_sig.get("display_value") or "—"),
            "status": str(credit_sig.get("status") or "Neutral"),
            "detail": str(credit_sig.get("description") or ""),
        }

    return {
        "key": "credit_and_equal_weight",
        "name": "Credit & Equal-Weight",
        "weight": 15,
        "score": 0,
        "tone": "neutral",
        "display_value": "—",
        "status": "Neutral",
        "detail": "HYG/IEF & RSP confirmation series unavailable.",
    }


def _sub_close_location_flow(
    frames: Dict[str, pd.DataFrame],
    universe_stats: Dict[str, Any],
) -> Dict[str, Any]:
    df = frames.get("SPY")
    src = "SPY"
    if df is None or df.empty:
        df = frames.get("^GSPC")
        src = "SPX"

    if df is not None and not df.empty and {"High", "Low", "Close"}.issubset(df.columns):
        sub = df.dropna(subset=["High", "Low", "Close"]).copy()
        if not sub.empty:
            hi = float(sub["High"].iloc[-1])
            lo = float(sub["Low"].iloc[-1])
            cl = float(sub["Close"].iloc[-1])
            prev_cl = float(sub["Close"].iloc[-2]) if len(sub) >= 2 else cl
            chg = (cl - prev_cl) / prev_cl if prev_cl > 0 else 0.0
            span = hi - lo
            clv = max(0.0, min(1.0, (cl - lo) / span)) if span > 1e-9 else 0.5
            rvol = 1.0
            if "Volume" in sub.columns and len(sub) >= 20:
                v_ser = pd.to_numeric(sub["Volume"], errors="coerce").dropna().astype(float)
                avg_v = float(v_ser.tail(20).mean()) if not v_ser.empty else 0.0
                if avg_v > 0:
                    rvol = float(v_ser.iloc[-1]) / avg_v

            if clv <= 0.22 and chg <= -0.004:
                sc = -58 if rvol >= 1.15 else -38
                status = "Closing on Lows"
                detail = f"{src} CLV {clv * 100:.0f}% on {rvol:.2f}x vol: institutional sell programs finishing near lows."
            elif clv >= 0.65 and chg <= 0.002 and rvol >= 1.15:
                sc = 55
                status = "Intraday Absorption"
                detail = f"{src} closed upper {clv * 100:.0f}% of range on {rvol:.2f}x vol: buyers absorbed flush."
            elif clv >= 0.72 and chg > 0.004:
                sc = 40
                status = "Strong Close"
                detail = f"{src} closed top {clv * 100:.0f}% of range ({rvol:.2f}x vol): momentum follow-through."
            elif clv <= 0.32:
                sc = -22
                status = "Weak Close"
                detail = f"{src} finished in bottom {clv * 100:.0f}% of intraday range."
            else:
                sc = 6
                status = "Balanced Flow"
                detail = f"{src} CLV {clv * 100:.0f}% on {rvol:.2f}x average volume."

            return {
                "key": "close_location_flow",
                "name": "Close Location & Volume Flow",
                "weight": 15,
                "score": sc,
                "tone": _tone_from_score(sc),
                "display_value": f"CLV {clv * 100:.0f}% · {rvol:.1f}x Vol",
                "status": status,
                "detail": detail,
            }

    med_clv = universe_stats.get("median_clv")
    if med_clv is not None:
        if med_clv <= 0.25:
            sc = -42
            status = "Universe Closing Low"
        elif med_clv >= 0.70:
            sc = 36
            status = "Universe Bid High"
        else:
            sc = 0
            status = "Mid-Range Closes"
        return {
            "key": "close_location_flow",
            "name": "Universe Intraday CLV",
            "weight": 15,
            "score": sc,
            "tone": _tone_from_score(sc),
            "display_value": f"CLV {med_clv * 100:.0f}%",
            "status": status,
            "detail": f"Median stock Close Location Value is {med_clv * 100:.0f}% of daily range.",
        }

    return {
        "key": "close_location_flow",
        "name": "Close Location & Volume Flow",
        "weight": 15,
        "score": 0,
        "tone": "neutral",
        "display_value": "—",
        "status": "Unavailable",
        "detail": "Intraday range data unavailable.",
    }


def _sub_carry_and_rates(
    frames: Dict[str, pd.DataFrame],
    overview: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    jpy = _series_for(frames, "JPY=X")
    tnx = _series_for(frames, "^TNX")

    jpy_2d: Optional[float] = None
    if len(jpy) >= 3 and float(jpy.iloc[-3]) > 0:
        jpy_2d = ((float(jpy.iloc[-1]) - float(jpy.iloc[-3])) / float(jpy.iloc[-3])) * 100.0

    tnx_2d_bps: Optional[float] = None
    if len(tnx) >= 3:
        tnx_2d_bps = (float(tnx.iloc[-1]) - float(tnx.iloc[-3])) * 100.0

    tape = (overview or {}).get("opening_tape") or {}
    fut_avg = tape.get("avg_futures_pct")

    parts: List[str] = []
    sc = 0
    if jpy_2d is not None:
        parts.append(f"JPY {jpy_2d:+.2f}% (2D)")
        if jpy_2d <= -1.2:
            sc -= 45
        elif jpy_2d >= 0.8:
            sc += 18
    if tnx_2d_bps is not None:
        parts.append(f"10Y {tnx_2d_bps:+.0f}bps")
        if tnx_2d_bps >= 8.0:
            sc -= 35
        elif tnx_2d_bps <= -6.0:
            sc += 18
    if fut_avg is not None:
        fp = float(fut_avg) * 100.0
        parts.append(f"Fut {fp:+.2f}%")
        if fp <= -0.8:
            sc -= 20
        elif fp >= 0.7:
            sc += 20

    sc = _clamp_int(sc, -100, 100)
    if sc <= -35:
        status = "Carry / Rate Shock"
    elif sc >= 20:
        status = "Macro Tailwind"
    else:
        status = "Contained"

    disp = " · ".join(parts[:2]) if parts else "Steady"
    detail = " | ".join(parts) if parts else "No acute yen-carry unwind or 10Y rate shock detected."
    return {
        "key": "carry_and_rates_velocity",
        "name": "FX Carry & 10Y Velocity",
        "weight": 10,
        "score": sc,
        "tone": _tone_from_score(sc),
        "display_value": disp,
        "status": status,
        "detail": detail,
    }


def compute_tactical_horizon(
    conn: Optional[sqlite3.Connection] = None,
    *,
    frames: Optional[Dict[str, pd.DataFrame]] = None,
    overview: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute a 2-5 business day (-100 to +100) equity index horizon score across 6 institutional sub-signals."""
    own_conn = conn is None
    db = conn or get_connection()
    try:
        frame_map = frames or {}
        universe_stats = _compute_universe_stats(db)
        bench_rows = db.execute("SELECT * FROM stocks WHERE is_benchmark = 1").fetchall()
        bench_map = {str(r["symbol"]).upper(): r for r in bench_rows}

        sub_signals = [
            _sub_vix_term_structure(frame_map, bench_map),
            _sub_internal_breadth(universe_stats),
            _sub_rsi2_stretch(frame_map, bench_map),
            _sub_credit_and_equal_weight(frame_map, overview),
            _sub_close_location_flow(frame_map, universe_stats),
            _sub_carry_and_rates(frame_map, overview),
        ]

        total_w = sum(s["weight"] for s in sub_signals) or 100
        weighted = sum(s["score"] * s["weight"] for s in sub_signals) / float(total_w)
        comp = _clamp_int(weighted, -100, 100)
        prob_up = _clamp_int(50.0 + comp * 0.28, 22, 78)

        if comp <= -38:
            regime = "Liquidation Follow-Through"
            tone = "bearish"
            bias = "Bearish 2-5D"
            tranche_guidance = "starter_third"
            tranche_label = "1/3 Starter Only · Hold Cash"
            headline = "Multiple short-horizon stress signals align lower — avoid heavy catching until selling pressure abates."
            posture = "Keep dry powder; restrict fresh buys to 1/3 starter tranches at major 200-DMA or model bear floors."
        elif comp <= -15:
            regime = "Bearish Drift / Caution"
            tone = "bearish"
            bias = "Bearish 2-5D"
            tranche_guidance = "half_tranche"
            tranche_label = "1/2 Tranche · Selective"
            headline = "Near-term tape leans defensive — demand clear intraday stabilization before deploying full size."
            posture = "Scale entries in 1/2 tranches and wait for closing-range strength before averaging down."
        elif comp < 15:
            regime = "Neutral / Two-Way Chop"
            tone = "neutral"
            bias = "Neutral / Range 2-5D"
            tranche_guidance = "half_tranche"
            tranche_label = "Selective 1/2–Full"
            headline = "Cross-currents across volatility, breadth, and credit suggest two-way index rotation over 2-5 days."
            posture = "Focus on stock-specific quality pullbacks near Pre-Buy zones rather than chasing beta."
        elif comp < 38:
            regime = "Oversold Bounce Watch"
            tone = "bullish"
            bias = "Bullish 2-5D"
            tranche_guidance = "full_or_add"
            tranche_label = "Deploy on Stabilization"
            headline = "Short-horizon stretch & internal risk appetite favor a 2-5 day mean-reversion bounce."
            posture = "Favor stabilized quality washouts above 200-DMA support or high-CLV absorption setups."
        else:
            regime = "Capitulation Springboard"
            tone = "bullish"
            bias = "Bullish 2-5D"
            tranche_guidance = "full_or_add"
            tranche_label = "High-Conviction Deploy"
            headline = "Extreme oversold washout & panic exhaustion align for a high-probability 2-5 day rebound."
            posture = "Activate top Bargain Radar setups & Pre-Buy targets cleanly once intraday CLV confirms bid support."

        return {
            "composite_score": comp,
            "regime": regime,
            "tone": tone,
            "horizon_bias": bias,
            "probability_up_pct": prob_up,
            "tranche_guidance": tranche_guidance,
            "tranche_label": tranche_label,
            "headline": headline,
            "action_posture": posture,
            "sub_signals": sub_signals,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    finally:
        if own_conn:
            db.close()


def _load_cached_insider_buy_symbols(conn: sqlite3.Connection) -> Dict[str, int]:
    """Read Form 4 open-market buy counts locally from ai_cache without triggering network requests."""
    counts: Dict[str, int] = {}
    try:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = 'insider_form4_feed'"
        ).fetchone()
    except sqlite3.OperationalError:
        return counts
    if not row or not row["payload_json"]:
        return counts
    try:
        parsed = json.loads(row["payload_json"])
        txs = parsed.get("transactions") or parsed.get("items") or []
        for tx in txs:
            if str(tx.get("action") or "").strip().lower() == "buy":
                sym = str(tx.get("symbol") or "").strip().upper()
                if sym:
                    counts[sym] = counts.get(sym, 0) + 1
    except Exception:
        pass
    return counts


def _load_escalating_filing_symbols(conn: sqlite3.Connection) -> Set[str]:
    flagged: Set[str] = set()
    try:
        rows = conn.execute(
            "SELECT cache_key, payload_json FROM ai_cache WHERE cache_key LIKE 'filing_diff_latest:%'"
        ).fetchall()
    except sqlite3.OperationalError:
        return flagged
    for r in rows:
        sym = str(r["cache_key"]).split(":", 1)[-1].strip().upper()
        if not sym:
            continue
        try:
            payload = json.loads(r["payload_json"] or "{}")
            if str(payload.get("risk_drift") or "").strip().lower() == "escalating":
                flagged.add(sym)
        except Exception:
            pass
    return flagged


def _get_benchmark_change_pct(conn: sqlite3.Connection) -> float:
    rows = conn.execute(
        "SELECT symbol, change_pct FROM stocks WHERE is_benchmark = 1"
    ).fetchall()
    for pref in ("COMP:IND", "DJI", "SPY"):
        for r in rows:
            if str(r["symbol"]).upper() == pref and r["change_pct"] is not None:
                return float(r["change_pct"])
    return 0.0


def _evaluate_row(
    r: Dict[str, Any],
    *,
    bench_chg: float,
    tactical_score: int,
    owned_set: Set[str],
    prebuy_map: Dict[str, Dict[str, Any]],
    insider_buys: Dict[str, int],
    escalating_filings: Set[str],
) -> Dict[str, Any]:
    sym = str(r["symbol"]).upper()
    price = float(r["price"])
    chg_pct = _clean_float(r.get("change_pct"), 5)
    rsi = _clean_float(r.get("rsi_14"), 1)
    sma20 = _clean_float(r.get("sma_20"), 4)
    sma50 = _clean_float(r.get("sma_50"), 4)
    sma200 = _clean_float(r.get("sma_200"), 4)
    macd_hist = _clean_float(r.get("macd_hist"), 4)
    val_score = _clean_float(r.get("valuation_score"), 1)
    health_score = _clean_float(r.get("health_score"), 1)
    comp_score = _clean_float(r.get("composite_score"), 1)
    dur_raw = r.get("durability_score")
    durability = int(dur_raw) if dur_raw is not None else None
    peg = _clean_float(r.get("peg_fwd"), 2)
    beta = _clean_float(r.get("beta_24m"), 2)
    w52_hi = _clean_float(r.get("week52_high"), 4)

    vol = _clean_float(r.get("volume"), 2)
    avg_vol = _clean_float(r.get("avg_vol"), 2)
    rel_vol = _clean_float(vol / avg_vol, 2) if (vol is not None and avg_vol and avg_vol > 0) else None

    day_lo = _clean_float(r.get("day_low"), 4)
    day_hi = _clean_float(r.get("day_high"), 4)
    clv: Optional[float] = None
    if day_lo is not None and day_hi is not None and (day_hi - day_lo) > 1e-9:
        clv = _clean_float(max(0.0, min(1.0, (price - day_lo) / (day_hi - day_lo))), 3)

    pct_vs_20 = _clean_float((price - sma20) / sma20, 4) if (sma20 and sma20 > 0) else None
    pct_vs_50 = _clean_float((price - sma50) / sma50, 4) if (sma50 and sma50 > 0) else None
    pct_vs_200 = _clean_float((price - sma200) / sma200, 4) if (sma200 and sma200 > 0) else None
    drawdown_52w = _clean_float((price - w52_hi) / w52_hi, 4) if (w52_hi and w52_hi > 0) else None

    live_up, live_rr = compute_live_model_metrics(
        price, r.get("model_bear_target"), r.get("model_base_target")
    )
    model_up = _clean_float(live_up, 4)
    model_rr = _clean_float(live_rr, 2)
    bear_pt = _clean_float(r.get("model_bear_target"), 2)

    earnings_days = _days_until_str(r.get("next_earnings_date"))
    imminent_earnings = earnings_days is not None and 0 <= earnings_days <= 7
    escalating_sec = sym in escalating_filings

    pb_entry = prebuy_map.get(sym)
    pb_target = _clean_float(pb_entry.get("target_entry"), 2) if pb_entry else None

    triggers: List[Dict[str, Any]] = []
    score = 0

    # 1. Quality-Washout Divergence ("Baby Thrown Out With the Bathwater")
    durability_ok = (durability is not None and durability >= 62) or (
        durability is None and ((peg is not None and 0 < peg <= 1.7) or (comp_score is not None and comp_score >= 65))
    )
    quality_ok = (val_score is not None and val_score >= 70.0) and (
        health_score is not None and health_score >= 62.0
    ) and durability_ok
    washed_out = (rsi is not None and rsi < 34.0) or (pct_vs_20 is not None and pct_vs_20 <= -0.055)
    if quality_ok and washed_out:
        score += 36
        triggers.append({
            "key": "quality_washout",
            "label": "Quality Washout",
            "tone": "bullish",
            "detail": f"Val {val_score:.0f}/Health {health_score:.0f} with oversold stretch (RSI {rsi if rsi is not None else '—'}).",
        })

    # 2. 200-DMA & Bear-Target Floor Confluence
    near_sma200 = pct_vs_200 is not None and -0.025 <= pct_vs_200 <= 0.022
    near_bear_floor = bear_pt is not None and bear_pt > 0 and price <= bear_pt * 1.05
    strong_rr = (model_rr is not None and model_rr >= 2.5) or (model_up is not None and model_up >= 0.22)
    if (near_sma200 or near_bear_floor) and (strong_rr or (val_score is not None and val_score >= 65)):
        pts = 28 if not imminent_earnings else 16
        score += pts
        floor_desc = (
            f"testing 200-DMA ({pct_vs_200 * 100:+.1f}%)"
            if near_sma200
            else f"near Bear PT ${bear_pt:.2f}"
        )
        triggers.append({
            "key": "floor_confluence",
            "label": "200-DMA / Bear Floor" if near_sma200 else "Bear-Target Floor",
            "tone": "bullish",
            "detail": f"Price {floor_desc} with {f'{model_rr:.1f}x R/R' if model_rr else 'upside support'}.",
        })

    # 3. Capitulation Climax + Absorption Reversal
    pullback_context = (rsi is not None and rsi < 45.0) or (pct_vs_20 is not None and pct_vs_20 <= -0.01) or (drawdown_52w is not None and drawdown_52w <= -0.10)
    if pullback_context and rel_vol is not None and rel_vol >= 1.45 and clv is not None and clv >= 0.50:
        score += 24
        triggers.append({
            "key": "capitulation_reversal",
            "label": "Volume Absorption",
            "tone": "bullish",
            "detail": f"{rel_vol:.1f}x volume flushing & closing at {clv * 100:.0f}% of day range.",
        })

    # 4. Beta-Adjusted Sympathy Overshoot
    expected_chg = (beta if beta is not None else 1.0) * bench_chg
    if chg_pct is not None and chg_pct <= expected_chg - 0.015 and not escalating_sec:
        overshoot = (chg_pct - expected_chg) * 100.0
        score += 20
        triggers.append({
            "key": "beta_overshoot",
            "label": "Sympathy Overshoot",
            "tone": "bullish",
            "detail": f"Down {chg_pct * 100:+.1f}% ({overshoot:+.1f}% vs beta-implied market move).",
        })

    # 5. Insider Floor Confluence
    form4_buys = insider_buys.get(sym, 0)
    if form4_buys > 0 and drawdown_52w is not None and drawdown_52w <= -0.10:
        score += 22
        triggers.append({
            "key": "insider_floor",
            "label": f"Insider Buy Floor ({form4_buys})",
            "tone": "bullish",
            "detail": f"{form4_buys} recent Form 4 open-market buy(s) with stock {drawdown_52w * 100:.0f}% off 52W high.",
        })

    # Pre-Buy buy-zone bonus (when combined with at least moderate dislocation or valuation)
    in_prebuy_zone = pb_target is not None and pb_target > 0 and price <= pb_target * 1.01
    if in_prebuy_zone and ((val_score is not None and val_score >= 60) or triggers):
        score += 12
        triggers.append({
            "key": "prebuy_zone",
            "label": "In Pre-Buy Zone",
            "tone": "bullish",
            "detail": f"Live ${price:.2f} sits inside staged entry target ${pb_target:.2f}.",
        })

    # Risk deductions & flags
    if imminent_earnings:
        score = max(0, score - 12)
        triggers.append({
            "key": "earnings_window",
            "label": f"Earnings in {earnings_days}d",
            "tone": "warning",
            "detail": "Binary earnings event within 7 days — binary gap risk.",
        })
    if escalating_sec:
        score = max(0, score - 15)
        triggers.append({
            "key": "sec_drift",
            "label": "SEC Risk Escalating",
            "tone": "bearish",
            "detail": "Latest 10-Q/10-K diff flagged escalating risk disclosures.",
        })

    # Knife vs Stabilization classification
    below_20 = pct_vs_20 is not None and pct_vs_20 < -0.005
    below_50 = pct_vs_50 is not None and pct_vs_50 < -0.005
    weak_momentum = (rsi is not None and rsi < 38.0) or (macd_hist is not None and macd_hist < 0)
    high_vol_absorption = rel_vol is not None and rel_vol >= 1.35 and clv is not None and clv >= 0.55

    if not below_20 and (not below_50 or (macd_hist is not None and macd_hist >= 0)):
        if rsi is not None and rsi >= 68.0:
            knife_status = "stretched_high"
            knife_label = "Extended High"
        elif triggers:
            knife_status = "stabilized"
            knife_label = "Reversal Stabilized"
        else:
            knife_status = "constructive_trend"
            knife_label = "Constructive Trend"
    elif high_vol_absorption or (near_sma200 and clv is not None and clv >= 0.55 and (chg_pct is None or chg_pct > -0.015)):
        knife_status = "stabilized"
        knife_label = "Reversal Stabilized"
    elif below_20 and below_50 and weak_momentum:
        knife_status = "falling_knife"
        knife_label = "Falling Knife"
    else:
        knife_status = "pullback_watch"
        knife_label = "Pullback Watch"

    # Recommended tranche sizing
    if knife_status == "falling_knife":
        if tactical_score <= -25 or imminent_earnings:
            rec_frac = 0.3333
            rec_label = "1/3 Starter Only"
        else:
            rec_frac = 0.5
            rec_label = "1/2 Tranche Only"
    elif knife_status == "pullback_watch":
        if tactical_score <= -30 or imminent_earnings:
            rec_frac = 0.3333
            rec_label = "1/3 Starter"
        else:
            rec_frac = 0.5
            rec_label = "1/2 Tranche"
    elif knife_status == "stretched_high":
        rec_frac = 0.5
        rec_label = "Wait / 1/2 Scale"
    else:
        if tactical_score <= -35 or imminent_earnings:
            rec_frac = 0.5
            rec_label = "1/2 Tranche (Macro Caution)"
        else:
            rec_frac = 1.0
            rec_label = "Full / Deploy"

    bull_triggers = [t for t in triggers if t["tone"] == "bullish"]
    if len(bull_triggers) >= 2 and comp_score is not None and comp_score >= 68:
        score = min(100, score + 8)

    score = _clamp_int(score, 0, 100)
    summary_parts = [t["label"] for t in triggers[:3]]
    summary_text = " · ".join(summary_parts) if summary_parts else "No dislocation triggers active"

    return {
        "symbol": sym,
        "name": str(r.get("name") or sym),
        "sector": r.get("sector"),
        "price": round(price, 2),
        "change_pct": chg_pct,
        "bargain_score": score,
        "knife_status": knife_status,
        "knife_label": knife_label,
        "recommended_tranche_fraction": rec_frac,
        "recommended_tranche_label": rec_label,
        "composite_score": comp_score,
        "valuation_score": val_score,
        "health_score": health_score,
        "durability_score": durability,
        "rsi_14": rsi,
        "pct_vs_sma20": pct_vs_20,
        "pct_vs_sma50": pct_vs_50,
        "pct_vs_sma200": pct_vs_200,
        "drawdown_52w": drawdown_52w,
        "clv": clv,
        "rel_volume": rel_vol,
        "model_upside_pct": model_up,
        "model_asymmetry_rr": model_rr,
        "earnings_days": earnings_days,
        "is_owned": sym in owned_set,
        "in_prebuy": sym in prebuy_map,
        "in_watchlist": bool(r.get("in_watchlist")),
        "prebuy_target_entry": pb_target,
        "triggers": triggers,
        "bull_trigger_count": len(bull_triggers),
        "summary": summary_text,
    }


def scan_bargain_radar(
    conn: sqlite3.Connection,
    *,
    tactical_outlook: Optional[Dict[str, Any]] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Scan local SQLite stock universe for quality dislocations & capitulation vs falling knives."""
    outlook = tactical_outlook or compute_tactical_horizon(conn)
    tactical_score = int(outlook.get("composite_score") or 0)
    bench_chg = _get_benchmark_change_pct(conn)

    owned_set = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    }
    prebuy_map: Dict[str, Dict[str, Any]] = {
        str(r["symbol"]).upper(): dict(r)
        for r in conn.execute("SELECT * FROM prebuy_items").fetchall()
    }
    insider_buys = _load_cached_insider_buy_symbols(conn)
    escalating_filings = _load_escalating_filing_symbols(conn)

    rows = conn.execute(
        """
        SELECT * FROM stocks
        WHERE is_benchmark = 0 AND price IS NOT NULL AND price > 0
        """
    ).fetchall()

    evaluated: List[Dict[str, Any]] = []
    for row in rows:
        item = _evaluate_row(
            dict(row),
            bench_chg=bench_chg,
            tactical_score=tactical_score,
            owned_set=owned_set,
            prebuy_map=prebuy_map,
            insider_buys=insider_buys,
            escalating_filings=escalating_filings,
        )
        if item["bull_trigger_count"] > 0 and item["bargain_score"] >= 20:
            evaluated.append(item)

    evaluated.sort(
        key=lambda x: (
            x["bargain_score"],
            {
                "stabilized": 3,
                "pullback_watch": 2,
                "constructive_trend": 1,
                "stretched_high": 0,
                "falling_knife": 0,
            }.get(x["knife_status"], 0),
            x["composite_score"] or 0.0,
            1 if (x["is_owned"] or x["in_prebuy"]) else 0,
        ),
        reverse=True,
    )

    stabilized_cnt = sum(1 for x in evaluated if x["knife_status"] == "stabilized")
    knife_cnt = sum(1 for x in evaluated if x["knife_status"] == "falling_knife")
    quality_cnt = sum(
        1 for x in evaluated if any(t["key"] == "quality_washout" for t in x["triggers"])
    )
    tracked_cnt = sum(1 for x in evaluated if x["is_owned"] or x["in_prebuy"])
    unstaged_cnt = sum(1 for x in evaluated if not x["is_owned"] and not x["in_prebuy"])

    trimmed: List[Dict[str, Any]] = []
    for x in evaluated[: max(1, min(100, limit))]:
        copy = dict(x)
        copy.pop("bull_trigger_count", None)
        trimmed.append(copy)

    return {
        "bargains": trimmed,
        "summary": {
            "total_candidates": len(evaluated),
            "stabilized_count": stabilized_cnt,
            "falling_knife_count": knife_cnt,
            "quality_washout_count": quality_cnt,
            "tracked_count": tracked_cnt,
            "unstaged_count": unstaged_cnt,
        },
    }


def compute_universe_tactical_map(
    conn: sqlite3.Connection,
    *,
    tactical_outlook: Optional[Dict[str, Any]] = None,
    symbols: Optional[List[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Evaluate local Bargain & Guard metrics across the stock universe without network calls."""
    if tactical_outlook is None:
        ov, frames = None, None
        try:
            from .markets import get_cached_markets_state

            ov, frames = get_cached_markets_state()
        except Exception:
            pass
        tactical_outlook = compute_tactical_horizon(conn, frames=frames, overview=ov)

    tactical_score = int(tactical_outlook.get("composite_score") or 0)
    bench_chg = _get_benchmark_change_pct(conn)
    owned_set = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    }
    prebuy_map: Dict[str, Dict[str, Any]] = {
        str(r["symbol"]).upper(): dict(r)
        for r in conn.execute("SELECT * FROM prebuy_items").fetchall()
    }
    insider_buys = _load_cached_insider_buy_symbols(conn)
    escalating_filings = _load_escalating_filing_symbols(conn)

    if symbols is not None:
        clean_syms = [str(s).strip().upper() for s in symbols if str(s or "").strip()]
        if not clean_syms:
            return {}
        placeholders = ",".join("?" for _ in clean_syms)
        rows = conn.execute(
            f"""
            SELECT * FROM stocks
            WHERE is_benchmark = 0 AND price IS NOT NULL AND price > 0
              AND UPPER(symbol) IN ({placeholders})
            """,
            clean_syms,
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM stocks
            WHERE is_benchmark = 0 AND price IS NOT NULL AND price > 0
            """
        ).fetchall()

    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        ev = _evaluate_row(
            dict(row),
            bench_chg=bench_chg,
            tactical_score=tactical_score,
            owned_set=owned_set,
            prebuy_map=prebuy_map,
            insider_buys=insider_buys,
            escalating_filings=escalating_filings,
        )
        sym = ev["symbol"]
        triggers = ev.get("triggers") or []
        out[sym] = {
            "bargain_score": int(ev.get("bargain_score") or 0),
            "knife_status": ev.get("knife_status"),
            "knife_label": ev.get("knife_label"),
            "recommended_tranche_label": ev.get("recommended_tranche_label"),
            "tactical_top_trigger": triggers[0]["label"] if triggers else None,
            "tactical_triggers": [str(t.get("key") or "") for t in triggers if t.get("key")],
        }
    return out


def evaluate_symbol_entry_guard(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    tactical_outlook: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate trend/knife state and tranche sizing guardrails for any individual symbol."""
    sym = (symbol or "").strip().upper()
    outlook = tactical_outlook or compute_tactical_horizon(conn)
    tactical_score = int(outlook.get("composite_score") or 0)
    tactical_regime = str(outlook.get("regime") or "Neutral / Two-Way Chop")

    row = conn.execute("SELECT * FROM stocks WHERE UPPER(symbol) = ?", (sym,)).fetchone()
    if not row:
        return {
            "symbol": sym,
            "price": None,
            "bargain_score": 0,
            "knife_status": "pullback_watch",
            "knife_label": "No Local History",
            "should_warn_full_size": tactical_score <= -20,
            "recommended_tranche_fraction": 0.5 if tactical_score <= -20 else 1.0,
            "recommended_tranche_label": "1/2 Tranche" if tactical_score <= -20 else "Full Planned Size",
            "tactical_regime": tactical_regime,
            "tactical_score": tactical_score,
            "guard_headline": (
                f"2-5D regime is {tactical_regime} ({tactical_score:+d}) — consider scaling with 1/2 tranche."
                if tactical_score <= -20
                else f"2-5D regime is {tactical_regime} ({tactical_score:+d})."
            ),
            "guard_reasons": (
                [f"Macro 2-5D outlook is bearish ({tactical_score:+d})."]
                if tactical_score <= -20
                else []
            ),
            "triggers": [],
            "summary": "",
        }

    if row["price"] is None or float(row["price"]) <= 0:
        return {
            "symbol": sym,
            "price": None,
            "bargain_score": 0,
            "knife_status": "pullback_watch",
            "knife_label": "Price Unavailable",
            "should_warn_full_size": tactical_score <= -20,
            "recommended_tranche_fraction": 0.5 if tactical_score <= -20 else 1.0,
            "recommended_tranche_label": "1/2 Tranche" if tactical_score <= -20 else "Full Planned Size",
            "tactical_regime": tactical_regime,
            "tactical_score": tactical_score,
            "guard_headline": f"Live price missing; 2-5D regime is {tactical_regime} ({tactical_score:+d}).",
            "guard_reasons": [],
            "triggers": [],
            "summary": "",
        }

    bench_chg = _get_benchmark_change_pct(conn)
    owned_set = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    }
    prebuy_map: Dict[str, Dict[str, Any]] = {
        str(r["symbol"]).upper(): dict(r)
        for r in conn.execute("SELECT * FROM prebuy_items").fetchall()
    }
    insider_buys = _load_cached_insider_buy_symbols(conn)
    escalating_filings = _load_escalating_filing_symbols(conn)

    ev = _evaluate_row(
        dict(row),
        bench_chg=bench_chg,
        tactical_score=tactical_score,
        owned_set=owned_set,
        prebuy_map=prebuy_map,
        insider_buys=insider_buys,
        escalating_filings=escalating_filings,
    )

    reasons: List[str] = []
    if ev["knife_status"] == "falling_knife":
        reasons.append(
            f"{sym} is below both 20-DMA ({ev['pct_vs_sma20'] * 100:+.1f}%) and 50-DMA ({ev['pct_vs_sma50'] * 100:+.1f}%) with soft momentum (RSI {ev['rsi_14'] if ev['rsi_14'] is not None else '—'})."
        )
    elif ev["knife_status"] == "pullback_watch":
        if ev["pct_vs_sma20"] is not None and ev["pct_vs_sma20"] < 0:
            reasons.append(f"{sym} is pulling back {ev['pct_vs_sma20'] * 100:+.1f}% below its 20-DMA without volume reversal confirmation yet.")
    elif ev["knife_status"] == "stretched_high":
        reasons.append(f"{sym} RSI-14 is elevated at {ev['rsi_14']:.1f} — avoid chasing full size.")

    if tactical_score <= -20:
        reasons.append(f"2-5D Tactical Market Outlook is {tactical_regime} ({tactical_score:+d}).")
    if ev["earnings_days"] is not None and 0 <= ev["earnings_days"] <= 7:
        reasons.append(f"Earnings report in {ev['earnings_days']} day(s) creates binary gap risk.")
    if ev["clv"] is not None and ev["clv"] <= 0.25:
        reasons.append(f"Intraday CLV ({ev['clv'] * 100:.0f}%) shows selling near session lows.")

    warn = bool(
        ev["knife_status"] == "falling_knife"
        or tactical_score <= -25
        or (ev["earnings_days"] is not None and 0 <= ev["earnings_days"] <= 7)
        or (ev["knife_status"] == "pullback_watch" and tactical_score <= -15)
        or ev["knife_status"] == "stretched_high"
    )

    if ev["knife_status"] == "falling_knife":
        headline = f"⚠️ Falling Knife Guard: Avoid 100% single-shot sizing in {sym} — stage a {ev['recommended_tranche_label']}."
    elif warn:
        headline = f"⚠️ Entry Sizing Caution: {ev['knife_label']} under {tactical_regime} — favor {ev['recommended_tranche_label']}."
    else:
        headline = f"✅ {ev['knife_label']}: Trend & 2-5D regime ({tactical_regime}) support {ev['recommended_tranche_label']}."

    return {
        "symbol": sym,
        "price": ev["price"],
        "bargain_score": ev["bargain_score"],
        "knife_status": ev["knife_status"],
        "knife_label": ev["knife_label"],
        "should_warn_full_size": warn,
        "recommended_tranche_fraction": ev["recommended_tranche_fraction"],
        "recommended_tranche_label": ev["recommended_tranche_label"],
        "tactical_regime": tactical_regime,
        "tactical_score": tactical_score,
        "rsi_14": ev["rsi_14"],
        "pct_vs_sma20": ev["pct_vs_sma20"],
        "pct_vs_sma50": ev["pct_vs_sma50"],
        "pct_vs_sma200": ev["pct_vs_sma200"],
        "clv": ev["clv"],
        "earnings_days": ev["earnings_days"],
        "guard_headline": headline,
        "guard_reasons": reasons,
        "triggers": ev["triggers"],
        "summary": ev["summary"],
    }
