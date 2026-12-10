import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .schema import record_score_snapshot


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _interp(val: float, points: List[Tuple[float, float]]) -> float:
    """Piecewise linear interpolation over sorted (x, score) anchor points."""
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


def _fmt_pct(val: Optional[float]) -> str:
    return f"{val * 100:.1f}%" if val is not None else "—"


def _fmt_num(val: Optional[float], decimals: int = 2) -> str:
    return f"{val:.{decimals}f}" if val is not None else "—"


def _score_valuation(s: Dict[str, Any]) -> Tuple[float, List[Dict[str, Any]]]:
    items: List[Tuple[str, str, Optional[float], str, float, float]] = []

    peg = s.get("peg_fwd")
    if peg is not None and peg > 0:
        sub = _interp(peg, [(0.5, 98), (1.0, 88), (1.5, 70), (2.2, 48), (3.5, 22), (5.0, 8)])
        items.append(("peg_fwd", "PEG Forward", peg, _fmt_num(peg), sub, 0.35))

    pe = s.get("pe_fwd")
    if pe is not None:
        if pe > 0:
            sub = _interp(pe, [(10, 95), (16, 84), (24, 68), (35, 45), (60, 22), (120, 8)])
            items.append(("pe_fwd", "Forward P/E", pe, f"{pe:.1f}x", sub, 0.30))
        else:
            items.append(("pe_fwd", "Forward P/E", pe, "Neg", 18.0, 0.30))

    pcf = s.get("price_to_cf")
    if pcf is not None:
        if pcf > 0:
            sub = _interp(pcf, [(8, 95), (15, 82), (24, 65), (40, 40), (80, 15), (120, 5)])
            items.append(("price_to_cf", "Price / Cash Flow", pcf, f"{pcf:.1f}x", sub, 0.25))
        else:
            items.append(("price_to_cf", "Price / Cash Flow", pcf, "Neg FCF", 15.0, 0.25))

    y_fwd = s.get("yield_fwd")
    y_4y = s.get("yield_4y_avg")
    if y_fwd is not None and y_fwd > 0:
        if y_4y and y_4y > 0:
            ratio = y_fwd / y_4y
            sub = _interp(ratio, [(0.6, 35), (0.9, 55), (1.0, 68), (1.25, 85), (1.6, 95)])
            disp = f"{y_fwd * 100:.2f}% (vs {y_4y * 100:.2f}% 4Y)"
        else:
            sub = _interp(y_fwd, [(0.005, 50), (0.015, 65), (0.03, 80), (0.05, 90)])
            disp = f"{y_fwd * 100:.2f}%"
        items.append(("yield_vs_4y", "Dividend Yield vs 4Y", y_fwd, disp, sub, 0.10))

    return _finalize_pillar("Valuation", items)


def _score_growth(s: Dict[str, Any]) -> Tuple[float, List[Dict[str, Any]]]:
    items: List[Tuple[str, str, Optional[float], str, float, float]] = []

    eps_g = s.get("eps_growth_fwd")
    if eps_g is not None:
        sub = _interp(eps_g, [(-0.10, 10), (0.0, 30), (0.10, 55), (0.20, 74), (0.35, 88), (0.60, 98)])
        items.append(("eps_growth_fwd", "EPS Growth (FWD)", eps_g, _fmt_pct(eps_g), sub, 0.30))

    rev_g = s.get("revenue_fwd")
    if rev_g is not None:
        sub = _interp(rev_g, [(-0.05, 12), (0.03, 40), (0.10, 62), (0.20, 78), (0.35, 92), (0.60, 98)])
        items.append(("revenue_fwd", "Revenue Growth (FWD)", rev_g, _fmt_pct(rev_g), sub, 0.25))

    ebitda_g = s.get("ebitda_fwd")
    if ebitda_g is not None:
        sub = _interp(ebitda_g, [(-0.05, 12), (0.05, 45), (0.15, 68), (0.30, 84), (0.60, 96)])
        items.append(("ebitda_fwd", "EBITDA Growth (FWD)", ebitda_g, _fmt_pct(ebitda_g), sub, 0.15))

    eps_est = s.get("eps_estimate")
    eps_act = s.get("eps_actual")
    if eps_est is not None and eps_act is not None and abs(eps_est) > 1e-4:
        surprise = (eps_act - eps_est) / abs(eps_est)
        sub = _interp(surprise, [(-0.25, 15), (-0.05, 40), (0.0, 60), (0.10, 80), (0.25, 92)])
        items.append(("eps_surprise", "EPS Beat / Miss", surprise, _fmt_pct(surprise), sub, 0.10))

    perf_3m = s.get("perf_3m")
    if perf_3m is not None:
        sub = _interp(perf_3m, [(-0.35, 25), (-0.10, 48), (0.05, 68), (0.20, 84), (0.40, 90)])
        items.append(("perf_3m", "3M Performance", perf_3m, _fmt_pct(perf_3m), sub, 0.10))

    perf_3y = s.get("perf_3y")
    if perf_3y is not None:
        sub = _interp(perf_3y, [(-0.30, 15), (0.0, 40), (0.40, 64), (1.0, 80), (2.5, 95)])
        items.append(("perf_3y", "3Y Performance", perf_3y, _fmt_pct(perf_3y), sub, 0.10))

    return _finalize_pillar("Growth", items)


def _score_health(s: Dict[str, Any]) -> Tuple[float, List[Dict[str, Any]]]:
    items: List[Tuple[str, str, Optional[float], str, float, float]] = []

    dtfcf = s.get("debt_to_fcf")
    if dtfcf is not None:
        if dtfcf >= 0:
            sub = _interp(dtfcf, [(0.3, 96), (1.5, 84), (3.0, 68), (6.0, 44), (12.0, 22), (25.0, 10)])
            items.append(("debt_to_fcf", "Debt / FCF", dtfcf, f"{dtfcf:.2f}x", sub, 0.30))
        else:
            items.append(("debt_to_fcf", "Debt / FCF", dtfcf, "Neg FCF", 20.0, 0.30))

    lt_debt = s.get("lt_debt_to_cap")
    if lt_debt is not None and lt_debt >= 0:
        sub = _interp(lt_debt, [(0.10, 95), (0.25, 82), (0.40, 65), (0.60, 42), (0.85, 18)])
        items.append(("lt_debt_to_cap", "LT Debt / Capital", lt_debt, _fmt_pct(lt_debt), sub, 0.25))

    cash = s.get("total_cash")
    mcap = s.get("market_cap")
    if cash is not None and mcap is not None and mcap > 0:
        cash_pct = cash / mcap
        sub = _interp(cash_pct, [(0.01, 35), (0.04, 58), (0.10, 78), (0.20, 92), (0.35, 96)])
        items.append(("cash_to_mcap", "Cash / Market Cap", cash_pct, _fmt_pct(cash_pct), sub, 0.20))

    beta = s.get("beta_24m")
    if beta is not None and beta > 0:
        sub = _interp(beta, [(0.6, 86), (1.0, 78), (1.35, 64), (1.8, 46), (2.4, 28)])
        items.append(("beta_24m", "24M Beta", beta, _fmt_num(beta), sub, 0.10))

    short_int = s.get("short_interest")
    if short_int is not None and short_int >= 0:
        sub = _interp(short_int, [(0.01, 90), (0.025, 76), (0.05, 56), (0.10, 32), (0.20, 12)])
        items.append(("short_interest", "Short Interest", short_int, _fmt_pct(short_int), sub, 0.10))

    insider = s.get("insider_pct")
    if insider is not None and insider >= 0:
        sub = _interp(insider, [(0.001, 45), (0.01, 60), (0.05, 78), (0.15, 90)])
        items.append(("insider_pct", "Insider Ownership", insider, _fmt_pct(insider), sub, 0.05))

    return _finalize_pillar("Health", items)


def _score_technical(s: Dict[str, Any]) -> Tuple[float, List[Dict[str, Any]]]:
    items: List[Tuple[str, str, Optional[float], str, float, float]] = []

    rsi = s.get("rsi_14")
    if rsi is not None:
        # GARP entry sweet spot: oversold-to-neutral 30-45 scores highest; overbought >75 scores lower
        sub = _interp(rsi, [(20, 72), (32, 92), (42, 88), (55, 68), (68, 45), (80, 22)])
        items.append(("rsi_14", "RSI (14)", rsi, f"{rsi:.1f}", sub, 0.25))

    price = s.get("price")
    w52l = s.get("week52_low")
    w52h = s.get("week52_high")
    if price is not None and w52h is not None and w52l is not None and w52h > w52l:
        pullback = (w52h - price) / w52h  # 0 at 52W high, 0.30 = 30% off high
        # Moderate pullback (10%-35% off high) is attractive entry if not collapsing
        sub = _interp(pullback, [(0.0, 52), (0.10, 74), (0.22, 88), (0.35, 82), (0.55, 55), (0.80, 30)])
        pullback_disp = f"+{abs(pullback) * 100:.1f}% above high" if pullback < 0 else f"-{pullback * 100:.1f}%"
        items.append(("pullback_52w", "Pullback from 52W High", pullback, pullback_disp, sub, 0.30))

    sma50 = s.get("sma_50")
    sma200 = s.get("sma_200")
    if price is not None and (sma50 is not None or sma200 is not None):
        ma_score = 50.0
        parts = []
        if sma50 and sma50 > 0:
            diff50 = (price - sma50) / sma50
            parts.append(_interp(diff50, [(-0.20, 45), (-0.05, 76), (0.02, 82), (0.12, 65), (0.25, 45)]))
        if sma200 and sma200 > 0:
            diff200 = (price - sma200) / sma200
            parts.append(_interp(diff200, [(-0.25, 35), (-0.03, 72), (0.05, 86), (0.20, 70), (0.40, 45)]))
        if parts:
            ma_score = sum(parts) / len(parts)
            disp_parts = []
            if sma50:
                disp_parts.append(f"50D {'+' if price >= sma50 else ''}{(price - sma50) / sma50 * 100:.1f}%")
            if sma200:
                disp_parts.append(f"200D {'+' if price >= sma200 else ''}{(price - sma200) / sma200 * 100:.1f}%")
            items.append(("price_vs_ma", "Price vs SMA 50/200", price, " / ".join(disp_parts), ma_score, 0.20))

    macd_hist = s.get("macd_hist")
    if macd_hist is not None and price and price > 0:
        norm_hist = macd_hist / price
        sub = _interp(norm_hist, [(-0.015, 25), (-0.003, 45), (0.0, 62), (0.005, 84), (0.015, 92)])
        items.append(("macd_hist", "MACD Histogram", macd_hist, f"{macd_hist:+.3f}", sub, 0.15))

    vol = s.get("volume")
    avg_vol = s.get("avg_vol")
    change_pct = s.get("change_pct")
    if vol is not None and avg_vol is not None and avg_vol > 0:
        vratio = vol / avg_vol
        if change_pct is not None and change_pct < -0.005:
            sub = _interp(vratio, [(0.4, 52), (0.9, 48), (1.3, 35), (2.2, 18)])
            disp = f"{vratio:.2f}x (Dist)"
        else:
            sub = _interp(vratio, [(0.4, 48), (0.9, 62), (1.3, 78), (2.2, 86)])
            disp = f"{vratio:.2f}x"
        items.append(("volume_ratio", "Volume / Avg Vol", vratio, disp, sub, 0.10))

    return _finalize_pillar("Technical", items)


def _finalize_pillar(
    pillar: str,
    items: List[Tuple[str, str, Optional[float], str, float, float]],
) -> Tuple[float, List[Dict[str, Any]]]:
    if not items:
        return 50.0, []
    total_w = sum(it[5] for it in items)
    pillar_score = 0.0
    breakdown: List[Dict[str, Any]] = []
    for metric, label, raw_val, disp, sub, w in items:
        norm_w = w / total_w if total_w > 0 else 1.0 / len(items)
        contrib = sub * norm_w
        pillar_score += contrib
        breakdown.append({
            "pillar": pillar,
            "metric": metric,
            "label": label,
            "raw_value": raw_val,
            "display_value": disp,
            "sub_score": round(sub, 1),
            "weight_in_pillar": round(norm_w * 100, 1),
            "contribution": round(contrib, 1),
        })
    if len(items) == 1 and total_w < 0.25:
        pillar_score = 0.5 * pillar_score + 0.5 * 50.0
    return round(_clamp(pillar_score), 1), breakdown


def classify_tier(score: float, thresholds: Dict[str, float]) -> str:
    if score >= float(thresholds.get("strong_buy", 80)):
        return "Strong Buy"
    if score >= float(thresholds.get("buy", 65)):
        return "Buy"
    if score >= float(thresholds.get("hold", 45)):
        return "Hold / Watch"
    return "Caution"


def score_stock(stock: Dict[str, Any], settings: Dict[str, Any]) -> Dict[str, Any]:
    weights = settings.get("weights", {"valuation": 30, "growth": 25, "health": 20, "technical": 25})
    thresholds = settings.get("thresholds", {"strong_buy": 80, "buy": 65, "hold": 45})

    val_score, val_bd = _score_valuation(stock)
    gro_score, gro_bd = _score_growth(stock)
    hea_score, hea_bd = _score_health(stock)
    tec_score, tec_bd = _score_technical(stock)

    w_val = max(0.0, float(weights.get("valuation", 30)))
    w_gro = max(0.0, float(weights.get("growth", 25)))
    w_hea = max(0.0, float(weights.get("health", 20)))
    w_tec = max(0.0, float(weights.get("technical", 25)))
    w_sum = w_val + w_gro + w_hea + w_tec
    if w_sum <= 0:
        w_val, w_gro, w_hea, w_tec, w_sum = 30.0, 25.0, 20.0, 25.0, 100.0

    composite = (
        val_score * (w_val / w_sum)
        + gro_score * (w_gro / w_sum)
        + hea_score * (w_hea / w_sum)
        + tec_score * (w_tec / w_sum)
    )
    composite = round(_clamp(composite), 1)
    tier = classify_tier(composite, thresholds)

    all_bd = val_bd + gro_bd + hea_bd + tec_bd
    sorted_reasons = sorted(all_bd, key=lambda x: x["sub_score"], reverse=True)
    top_reasons = [
        f"{item['label']}: {item['display_value']} ({item['sub_score']:.0f}/100)"
        for item in sorted_reasons[:4]
    ]

    return {
        "composite_score": composite,
        "valuation_score": val_score,
        "growth_score": gro_score,
        "health_score": hea_score,
        "technical_score": tec_score,
        "signal_tier": tier,
        "score_breakdown": all_bd,
        "top_reasons": top_reasons,
    }


def rescore_all_stocks(conn: sqlite3.Connection, settings: Dict[str, Any]) -> int:
    rows = conn.execute("SELECT * FROM stocks WHERE is_benchmark = 0").fetchall()
    updated = 0
    for row in rows:
        stock_dict = dict(row)
        res = score_stock(stock_dict, settings)
        conn.execute(
            """
            UPDATE stocks SET
                composite_score = ?,
                valuation_score = ?,
                growth_score = ?,
                health_score = ?,
                technical_score = ?,
                signal_tier = ?,
                score_breakdown_json = ?
            WHERE symbol = ?
            """,
            (
                res["composite_score"],
                res["valuation_score"],
                res["growth_score"],
                res["health_score"],
                res["technical_score"],
                res["signal_tier"],
                json.dumps({"breakdown": res["score_breakdown"], "top_reasons": res["top_reasons"]}),
                stock_dict["symbol"],
            ),
        )
        record_score_snapshot(
            conn,
            stock_dict["symbol"],
            res["composite_score"],
            stock_dict.get("price"),
            res["signal_tier"],
        )
        updated += 1
    conn.commit()
    return updated
