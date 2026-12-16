from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def _safe_float(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    f = float(val)
    if np.isnan(f) or np.isinf(f):
        return None
    return round(f, 4)


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Where avg_loss is 0 and avg_gain > 0, RSI is 100
    rsi = rsi.where(avg_loss != 0.0, np.where(avg_gain > 0.0, 100.0, 50.0))
    return rsi


def compute_technicals(df: pd.DataFrame, intraday: bool = False) -> Dict[str, Any]:
    """Compute indicators from an OHLCV DataFrame with columns Open, High, Low, Close, Volume."""
    if df is None or df.empty:
        return {"latest": {}, "series": {}, "overview": {}}

    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    work = work.sort_index()
    work = work[~work.index.duplicated(keep="last")]
    close = work["Close"].astype(float)
    high = work["High"].astype(float)
    low = work["Low"].astype(float)

    sma_20 = close.rolling(window=20, min_periods=20).mean()
    sma_50 = close.rolling(window=50, min_periods=50).mean()
    sma_200 = close.rolling(window=200, min_periods=200).mean()
    ema_12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema_26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = ema_12 - ema_26
    macd_signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    macd_hist = macd - macd_signal
    rsi_14 = compute_rsi(close, period=14)

    # 14-day Stochastic %K
    low14 = low.rolling(window=14, min_periods=14).min()
    high14 = high.rolling(window=14, min_periods=14).max()
    stoch_denom = (high14 - low14).replace(0.0, np.nan)
    stoch_k = 100.0 * (close - low14) / stoch_denom

    # 14-day ATR (Wilder's EMA of True Range)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr_14 = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()

    # 20-day Bollinger Bands
    std_20 = close.rolling(window=20, min_periods=20).std(ddof=0)
    bb_upper = sma_20 + 2.0 * std_20
    bb_lower = sma_20 - 2.0 * std_20

    if intraday:
        times: List[Any] = [
            int(idx.timestamp()) if hasattr(idx, "timestamp") else str(idx)
            for idx in work.index
        ]
    else:
        times = [
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            for idx in work.index
        ]

    candles: List[Dict[str, Any]] = []
    for i, t in enumerate(times):
        o = _safe_float(work["Open"].iloc[i])
        h = _safe_float(work["High"].iloc[i])
        l = _safe_float(work["Low"].iloc[i])
        c = _safe_float(work["Close"].iloc[i])
        v = _safe_float(work["Volume"].iloc[i]) if "Volume" in work.columns else 0.0
        if None in (o, h, l, c):
            continue
        candles.append({
            "time": t,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": v or 0.0,
        })

    def _to_points(series: pd.Series) -> List[Dict[str, Any]]:
        pts: List[Dict[str, Any]] = []
        for i, t in enumerate(times):
            val = _safe_float(series.iloc[i])
            if val is not None:
                pts.append({"time": t, "value": val})
        return pts

    macd_points: List[Dict[str, Any]] = []
    for i, t in enumerate(times):
        m = _safe_float(macd.iloc[i])
        s = _safe_float(macd_signal.iloc[i])
        h = _safe_float(macd_hist.iloc[i])
        if m is not None or s is not None or h is not None:
            macd_points.append({"time": t, "macd": m, "signal": s, "hist": h})

    latest = {
        "rsi_14": _safe_float(rsi_14.iloc[-1]),
        "sma_20": _safe_float(sma_20.iloc[-1]),
        "sma_50": _safe_float(sma_50.iloc[-1]),
        "sma_200": _safe_float(sma_200.iloc[-1]),
        "ema_12": _safe_float(ema_12.iloc[-1]),
        "ema_26": _safe_float(ema_26.iloc[-1]),
        "macd": _safe_float(macd.iloc[-1]),
        "macd_signal": _safe_float(macd_signal.iloc[-1]),
        "macd_hist": _safe_float(macd_hist.iloc[-1]),
    }

    last_close = _safe_float(close.iloc[-1])
    last_rsi = latest["rsi_14"]
    last_macd = latest["macd"]
    last_sig = latest["macd_signal"]
    last_stoch = _safe_float(stoch_k.iloc[-1])
    last_atr = _safe_float(atr_14.iloc[-1])
    last_bb_lower = _safe_float(bb_lower.iloc[-1])
    last_bb_upper = _safe_float(bb_upper.iloc[-1])

    bb_squeeze = 0
    if sma_20 is not None and bb_upper is not None and bb_lower is not None:
        bb_width = (bb_upper - bb_lower) / sma_20.replace(0, np.nan)
        valid_bw = bb_width.dropna().tail(120)
        if len(valid_bw) >= 20:
            last_bw = float(valid_bw.iloc[-1])
            thresh = float(np.percentile(valid_bw.values, 20))
            if last_bw <= thresh:
                bb_squeeze = 1
    latest["bb_squeeze"] = bb_squeeze

    rsi_label = (
        "Oversold" if (last_rsi is not None and last_rsi < 30.0)
        else "Overbought" if (last_rsi is not None and last_rsi > 70.0)
        else "Neutral"
    )
    macd_label = (
        "Bullish" if (last_macd is not None and last_sig is not None and last_macd > last_sig)
        else "Bearish" if (last_macd is not None and last_sig is not None and last_macd < last_sig)
        else "Neutral"
    )
    stoch_label = (
        "Oversold" if (last_stoch is not None and last_stoch < 20.0)
        else "Overbought" if (last_stoch is not None and last_stoch > 80.0)
        else "Neutral"
    )

    atr_pct = (
        round((last_atr / last_close) * 100.0, 2)
        if (last_atr is not None and last_close is not None and last_close > 0)
        else None
    )
    bb_pct = (
        round(((last_close - last_bb_lower) / (last_bb_upper - last_bb_lower)) * 100.0, 1)
        if (
            last_close is not None
            and last_bb_lower is not None
            and last_bb_upper is not None
            and last_bb_upper > last_bb_lower
        )
        else None
    )

    bullish = 0
    total_signals = 0
    if last_close is not None:
        for ma_key in ("sma_20", "sma_50", "sma_200"):
            ma_val = latest.get(ma_key)
            if ma_val is not None:
                total_signals += 1
                if last_close > ma_val:
                    bullish += 1
    if latest.get("ema_12") is not None and latest.get("ema_26") is not None:
        total_signals += 1
        if latest["ema_12"] > latest["ema_26"]:
            bullish += 1
    if last_macd is not None and last_sig is not None:
        total_signals += 1
        if last_macd > last_sig:
            bullish += 1
    if last_rsi is not None:
        if last_rsi < 30.0:
            total_signals += 1
            bullish += 1
        elif last_rsi > 70.0:
            total_signals += 1
    if last_stoch is not None:
        if last_stoch < 20.0:
            total_signals += 1
            bullish += 1
        elif last_stoch > 80.0:
            total_signals += 1

    buy_pct = round(100 * bullish / total_signals) if total_signals > 0 else None
    overall_signal = (
        "Bullish" if (buy_pct is not None and buy_pct >= 60)
        else "Bearish" if (buy_pct is not None and buy_pct <= 40)
        else "Neutral"
    )

    ma_series = {
        "sma_20": sma_20,
        "sma_50": sma_50,
        "sma_200": sma_200,
        "ema_12": ema_12,
        "ema_26": ema_26,
    }
    ma_rows = _build_moving_averages(latest, last_close, ma_series)
    ma_stack = _compute_ma_stack(latest, last_close)
    sma50_val = latest.get("sma_50")
    ext_pct = (
        round((last_close - sma50_val) / sma50_val, 4)
        if (last_close is not None and sma50_val is not None and sma50_val > 0)
        else None
    )
    ext_atr = (
        round((last_close - sma50_val) / last_atr, 2)
        if (last_close is not None and sma50_val is not None and sma50_val > 0 and last_atr is not None and last_atr > 0)
        else None
    )
    sr_rows, room_to_run_rr = _compute_support_resistance(work, last_close, latest)

    overview = {
        "overall_signal": overall_signal,
        "buy_signals_pct": buy_pct,
        "rsi_14": round(last_rsi, 1) if last_rsi is not None else None,
        "rsi_label": rsi_label,
        "macd": round(last_macd, 2) if last_macd is not None else None,
        "macd_label": macd_label,
        "stoch_k": round(last_stoch, 1) if last_stoch is not None else None,
        "stoch_label": stoch_label,
        "atr_14": round(last_atr, 2) if last_atr is not None else None,
        "atr_pct": atr_pct,
        "bb_pct": bb_pct,
        "bb_lower": round(last_bb_lower, 2) if last_bb_lower is not None else None,
        "bb_upper": round(last_bb_upper, 2) if last_bb_upper is not None else None,
        "bb_squeeze": bb_squeeze,
        "moving_averages": ma_rows,
        "ma_trend": _compute_ma_trend(latest),
        "ma_stack": ma_stack,
        "ext_from_sma50_pct": ext_pct,
        "ext_from_sma50_atr": ext_atr,
        "room_to_run_rr": room_to_run_rr,
        "support_resistance": sr_rows,
    }

    return {
        "latest": latest,
        "overview": overview,
        "series": {
            "candles": candles,
            "sma_20": _to_points(sma_20),
            "sma_50": _to_points(sma_50),
            "sma_200": _to_points(sma_200),
            "ema_12": _to_points(ema_12),
            "ema_26": _to_points(ema_26),
            "rsi_14": _to_points(rsi_14),
            "macd": macd_points,
            "bb_upper": _to_points(bb_upper),
            "bb_lower": _to_points(bb_lower),
        },
    }


def _compute_ma_slope(series: Optional[pd.Series], lookback: int) -> Optional[str]:
    if series is None or series.empty:
        return None
    valid = series.dropna()
    if len(valid) <= lookback:
        return None
    cur = float(valid.iloc[-1])
    prev = float(valid.iloc[-1 - lookback])
    if prev <= 0:
        return None
    pct = (cur - prev) / prev
    if pct > 0.002:
        return "Rising"
    if pct < -0.002:
        return "Falling"
    return "Flat"


def _build_moving_averages(
    latest: Dict[str, Optional[float]],
    last_close: Optional[float],
    ma_series: Optional[Dict[str, pd.Series]] = None,
) -> List[Dict[str, Any]]:
    defs = [
        ("SMA (20)", "sma_20", 5),
        ("SMA (50)", "sma_50", 10),
        ("SMA (200)", "sma_200", 20),
        ("EMA (12)", "ema_12", 5),
        ("EMA (26)", "ema_26", 5),
    ]
    rows: List[Dict[str, Any]] = []
    for label, key, lookback in defs:
        val = latest.get(key)
        signal = "Neutral"
        distance_pct: Optional[float] = None
        if val is not None and last_close is not None:
            if val > 0:
                distance_pct = round((last_close - val) / val, 4)
            if last_close > val:
                signal = "Buy"
            elif last_close < val:
                signal = "Sell"
        slope = _compute_ma_slope((ma_series or {}).get(key), lookback)
        rows.append({
            "indicator": label,
            "value": round(val, 2) if val is not None else None,
            "distance_pct": distance_pct,
            "slope": slope,
            "signal": signal,
        })
    return rows


def _compute_ma_trend(latest: Dict[str, Optional[float]]) -> str:
    sma50 = latest.get("sma_50")
    sma200 = latest.get("sma_200")
    if sma50 is None or sma200 is None:
        return "Neutral"
    if sma50 > sma200:
        return "Golden Cross"
    if sma50 < sma200:
        return "Death Cross"
    return "Neutral"


def _compute_ma_stack(latest: Dict[str, Optional[float]], last_close: Optional[float]) -> str:
    sma20 = latest.get("sma_20")
    sma50 = latest.get("sma_50")
    sma200 = latest.get("sma_200")
    if None in (last_close, sma20, sma50, sma200):
        return "Mixed"
    assert last_close is not None and sma20 is not None and sma50 is not None and sma200 is not None
    if last_close > sma20 > sma50 > sma200:
        return "Stage 2 Bull Stack"
    if sma50 > sma200 and last_close <= sma50 * 1.02 and last_close >= sma200 * 0.98:
        return "Pullback in Uptrend"
    if last_close < sma20 < sma50 < sma200:
        return "Bear Stack"
    if last_close > sma50 and sma50 <= sma200:
        return "Recovery"
    return "Mixed"


def _cluster_levels_with_counts(levels: List[float], tolerance: float = 0.015) -> List[tuple[float, int]]:
    if not levels:
        return []
    ordered = sorted(levels)
    clusters: List[List[float]] = [[ordered[0]]]
    for lvl in ordered[1:]:
        if abs(lvl - clusters[-1][-1]) / max(clusters[-1][-1], 1e-6) <= tolerance:
            clusters[-1].append(lvl)
        else:
            clusters.append([lvl])
    return [(round(sum(c) / len(c), 2), len(c)) for c in clusters]


def _classify_level_details(
    lvl: float,
    touches: int,
    kind: str,
    opposite_swings: List[float],
    latest: Dict[str, Optional[float]],
    w52_high: Optional[float],
    w52_low: Optional[float],
    tol: float = 0.015,
) -> tuple[str, List[str]]:
    if lvl <= 0:
        return "Minor", []
    confluence: List[str] = []
    for ma_key, label in (("sma_20", "SMA 20"), ("sma_50", "SMA 50"), ("sma_200", "SMA 200")):
        ma_val = latest.get(ma_key)
        if ma_val and ma_val > 0 and abs(lvl - ma_val) / lvl <= tol:
            confluence.append(label)
    if w52_high and w52_high > 0 and abs(lvl - w52_high) / lvl <= tol:
        confluence.append("52W High")
    if w52_low and w52_low > 0 and abs(lvl - w52_low) / lvl <= tol:
        confluence.append("52W Low")
    if any(abs(lvl - sw) / lvl <= tol for sw in opposite_swings if sw > 0):
        confluence.append("S/R Flip")

    if (
        touches >= 3
        or (touches >= 2 and len(confluence) >= 1)
        or "SMA 200" in confluence
        or "52W High" in confluence
        or "52W Low" in confluence
    ):
        strength = "Major"
    elif touches == 2 or len(confluence) >= 1:
        strength = "Moderate"
    else:
        strength = "Minor"
    return strength, confluence


def _compute_support_resistance(
    work: pd.DataFrame,
    last_close: Optional[float],
    latest: Optional[Dict[str, Optional[float]]] = None,
) -> tuple[List[Dict[str, Any]], Optional[float]]:
    if last_close is None or last_close <= 0 or work.empty:
        return [], None

    recent = work.tail(252)
    highs = recent["High"].astype(float).tolist()
    lows = recent["Low"].astype(float).tolist()
    n = len(recent)
    window = 5

    swing_highs: List[float] = []
    swing_lows: List[float] = []
    seen_high_idx: set[int] = set()
    seen_low_idx: set[int] = set()
    for i in range(window, n - window):
        h_slice = highs[i - window : i + window + 1]
        l_slice = lows[i - window : i + window + 1]
        if highs[i] == max(h_slice):
            seen_high_idx.add(i)
            swing_highs.append(highs[i])
        if lows[i] == min(l_slice):
            seen_low_idx.add(i)
            swing_lows.append(lows[i])

    for span in (20, 60, 120, 252):
        if n >= min(span, 10):
            start_idx = max(0, n - span)
            h_seg = highs[start_idx:]
            l_seg = lows[start_idx:]
            h_val = max(h_seg)
            l_val = min(l_seg)
            h_idx = start_idx + h_seg.index(h_val)
            l_idx = start_idx + l_seg.index(l_val)
            if h_idx not in seen_high_idx:
                seen_high_idx.add(h_idx)
                swing_highs.append(h_val)
            if l_idx not in seen_low_idx:
                seen_low_idx.add(l_idx)
                swing_lows.append(l_val)

    w52_high = max(highs) if highs else None
    w52_low = min(lows) if lows else None
    latest_map = latest or {}

    res_candidates = _cluster_levels_with_counts([h for h in swing_highs if h > last_close * 1.005])
    sup_candidates = _cluster_levels_with_counts([l for l in swing_lows if l < last_close * 0.995])

    resistances = sorted(res_candidates, key=lambda x: x[0])[:4]
    supports = sorted(sup_candidates, key=lambda x: x[0], reverse=True)[:4]

    rows: List[Dict[str, Any]] = []
    for lvl, touches in resistances:
        strength, confluence = _classify_level_details(
            lvl, touches, "Resistance", swing_lows, latest_map, w52_high, w52_low
        )
        rows.append({
            "type": "Resistance",
            "level": lvl,
            "distance_pct": round((lvl - last_close) / last_close, 4),
            "touches": touches,
            "strength": strength,
            "confluence": confluence,
        })
    rows.append({
        "type": "Current",
        "level": round(last_close, 2),
        "distance_pct": None,
        "touches": 1,
        "strength": "Minor",
        "confluence": [],
    })
    for lvl, touches in supports:
        strength, confluence = _classify_level_details(
            lvl, touches, "Support", swing_highs, latest_map, w52_high, w52_low
        )
        rows.append({
            "type": "Support",
            "level": lvl,
            "distance_pct": round((lvl - last_close) / last_close, 4),
            "touches": touches,
            "strength": strength,
            "confluence": confluence,
        })

    room_to_run_rr: Optional[float] = None
    if resistances and supports:
        r1 = resistances[0][0]
        s1 = supports[0][0]
        if r1 > last_close > s1:
            room_to_run_rr = round((r1 - last_close) / (last_close - s1), 2)

    return rows, room_to_run_rr
