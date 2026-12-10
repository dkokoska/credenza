import json
import sqlite3
import statistics
from typing import Any, Dict, List, Optional, Tuple


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _get_sector_peer_median_pe(
    conn: sqlite3.Connection,
    symbol: str,
    sector: Optional[str],
) -> float:
    sec = (sector or "").strip()
    if sec:
        try:
            rows = conn.execute(
                """
                SELECT pe_fwd FROM stocks
                WHERE is_benchmark = 0
                  AND symbol != ?
                  AND LOWER(COALESCE(sector, '')) = LOWER(?)
                  AND pe_fwd IS NOT NULL AND pe_fwd > 4 AND pe_fwd < 90
                """,
                (symbol, sec),
            ).fetchall()
            vals = [float(r["pe_fwd"]) for r in rows if r["pe_fwd"] is not None]
            if len(vals) >= 3:
                return round(_clamp(float(statistics.median(vals)), 10.0, 35.0), 2)
        except Exception:
            pass
    return 20.0


def _get_cached_filing_diff_drift(conn: sqlite3.Connection, sym: str) -> Optional[str]:
    try:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (f"filing_diff_latest:{sym}",),
        ).fetchone()
        if row and row["payload_json"]:
            payload = json.loads(row["payload_json"])
            drift = payload.get("risk_drift")
            return str(drift) if isinstance(drift, str) else None
    except Exception:
        pass
    return None


def _peek_cached_wall_street_target(symbol: str) -> Optional[float]:
    try:
        from ...core import database
        from .routers import stocks as stocks_router

        key = (symbol or "").strip().upper()
        if not key:
            return None
        cache_key = (str(database.DB_PATH), key)
        with stocks_router._CATALYSTS_LOCK:
            entry = stocks_router._CATALYSTS_CACHE.get(cache_key)
            if entry is not None:
                data = entry[1]
                targets = (
                    data.get("analyst_targets")
                    if isinstance(data, dict)
                    else getattr(data, "analyst_targets", None)
                )
                if targets is None:
                    return None
                target_mean = (
                    targets.get("target_mean")
                    if isinstance(targets, dict)
                    else getattr(targets, "target_mean", None)
                )
                return _safe_float(target_mean)
    except Exception:
        pass
    return None


def _compute_price_target(
    conn: sqlite3.Connection,
    sym: str,
    current_price: Optional[float],
    beta: Optional[float],
    forward_pe: Optional[float],
    eps_growth_fwd: Optional[float],
    sector: Optional[str],
    wall_street_target: Optional[float],
    consensus: Dict[str, Any],
    cycle_val: Dict[str, Any],
    bs: Dict[str, Any],
    eco: Optional[Dict[str, Any]],
    cycle_risk_level: str,
    peer_median_pe_override: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    if current_price is None or current_price <= 0:
        return None

    peer_median_pe = (
        peer_median_pe_override
        if peer_median_pe_override is not None
        else _get_sector_peer_median_pe(conn, sym, sector)
    )
    filing_drift = _get_cached_filing_diff_drift(conn, sym)

    # Risk-adjusted hurdle / discount rate
    b = beta if (beta is not None and 0.3 <= beta <= 3.0) else 1.1
    r = 0.085 + max(0.0, (b - 1.0) * 0.02)
    if cycle_risk_level == "High":
        r += 0.015
    elif cycle_risk_level == "Elevated":
        r += 0.010

    fcf_conv = _safe_float(bs.get("fcf_to_net_income"))
    if fcf_conv is not None and fcf_conv < 0.70:
        r += 0.0075

    inv_spread = _safe_float(bs.get("inv_vs_rev_spread"))
    if inv_spread is not None and inv_spread >= 0.15:
        r += 0.0075

    if filing_drift == "Escalating":
        r += 0.010

    discount_rate = round(_clamp(r, 0.08, 0.145), 4)

    # Build up to 3 valuation anchors
    raw_anchors: Dict[str, Dict[str, Any]] = {}

    # Anchor 1: +1Y Consensus Earnings (Revision-Adjusted)
    next_eps = _safe_float(consensus.get("next_year_eps"))
    cur_eps = _safe_float(consensus.get("cur_year_eps"))
    next_eps_g = _safe_float(consensus.get("next_year_eps_growth"))
    if (next_eps is None or next_eps <= 0) and cur_eps is not None and cur_eps > 0 and next_eps_g is not None:
        next_eps = cur_eps * (1.0 + _clamp(next_eps_g, -0.40, 0.60))
    if (next_eps is None or next_eps <= 0) and forward_pe is not None and forward_pe > 0:
        next_eps = current_price / forward_pe

    if next_eps is not None and next_eps > 0:
        rev90 = _safe_float(consensus.get("eps_rev_90d_pct"))
        rev_trend = consensus.get("revision_trend")
        if rev90 is not None:
            rev_factor = _clamp(1.0 + rev90 * 0.5, 0.92, 1.05)
        elif rev_trend == "Cutting":
            rev_factor = 0.95
        elif rev_trend == "Upgrading":
            rev_factor = 1.03
        else:
            rev_factor = 1.0

        if cycle_risk_level in ("Elevated", "High"):
            rev_factor *= 0.95

        g1 = next_eps_g if next_eps_g is not None else (eps_growth_fwd if eps_growth_fwd is not None else 0.10)
        garp_pe = _clamp(12.0 + _clamp(g1 * 100.0, 0.0, 30.0) * 0.85, 11.0, 36.0)
        cons_mult = _clamp(0.55 * peer_median_pe + 0.45 * garp_pe, 10.0, 38.0)
        cons_implied = round(next_eps * rev_factor * cons_mult, 2)
        if cons_implied > 0:
            raw_anchors["consensus_1y"] = {
                "id": "consensus_1y",
                "name": "+1Y Consensus (Rev-Adj)",
                "implied_price": cons_implied,
                "summary": (
                    f"${next_eps:.2f} +1Y EPS x {rev_factor:.2f}x rev adj x {cons_mult:.1f}x blended P/E"
                ),
            }

    # Anchor 2: Mid-Cycle Normalized Earnings
    norm_pe = _safe_float(cycle_val.get("normalized_pe"))
    med_om = _safe_float(cycle_val.get("median_op_margin"))
    if norm_pe is not None and norm_pe > 0 and med_om is not None and med_om > 0:
        mid_eps = current_price / norm_pe
        mid_mult = _clamp(peer_median_pe, 11.0, 28.0)
        mid_implied = round(mid_eps * mid_mult, 2)
        if mid_implied > 0:
            raw_anchors["mid_cycle"] = {
                "id": "mid_cycle",
                "name": "Mid-Cycle Normalized",
                "implied_price": mid_implied,
                "summary": (
                    f"${mid_eps:.2f} mid-cycle EPS ({med_om * 100:.1f}% median op margin) x {mid_mult:.1f}x peer P/E"
                ),
            }

    # Anchor 3: 5Y Multi-Stage Fade DCF
    eps0_is_fwd = False
    if cur_eps is not None and cur_eps > 0:
        eps0: Optional[float] = cur_eps
    elif forward_pe is not None and forward_pe > 0:
        eps0 = current_price / forward_pe
        eps0_is_fwd = True
    else:
        eps0 = None

    if eps0 is not None and eps0 > 0:
        g_y2_raw = (
            next_eps_g
            if next_eps_g is not None
            else (eps_growth_fwd * 0.85 if eps_growth_fwd is not None else 0.09)
        )
        g_y2 = _clamp(g_y2_raw, -0.10, 0.35)
        g_term = 0.05 if cycle_risk_level in ("Elevated", "High") else 0.06
        if eps0_is_fwd:
            # eps0 is already +1Y forward EPS; Year 1 applies no additional growth before fading Years 2-5
            growths = [
                0.0,
                g_y2,
                g_y2 + (g_term - g_y2) / 2.0,
                g_term,
                g_term,
            ]
        else:
            growths = [
                g_y2,
                g_y2 + (g_term - g_y2) / 3.0,
                g_y2 + 2.0 * (g_term - g_y2) / 3.0,
                g_term,
                g_term,
            ]
        fcf_mult = _clamp(fcf_conv, 0.55, 1.05) if fcf_conv is not None else 0.85
        term_mult = _clamp(peer_median_pe * 0.85, 12.0, 24.0)

        eps_t = eps0
        pv_fcf = 0.0
        for idx, g_yr in enumerate(growths, start=1):
            eps_t = eps_t * (1.0 + g_yr)
            pv_fcf += (eps_t * fcf_mult) / ((1.0 + discount_rate) ** idx)
        pv_tv = (eps_t * term_mult) / ((1.0 + discount_rate) ** 5)
        dcf_implied = round(pv_fcf + pv_tv, 2)
        if dcf_implied > 0:
            raw_anchors["fade_dcf"] = {
                "id": "fade_dcf",
                "name": "5Y Fade-Rate DCF",
                "implied_price": dcf_implied,
                "summary": (
                    f"{g_y2 * 100:.0f}%->{g_term * 100:.1f}% EPS fade, {fcf_mult:.2f}x FCF conv, "
                    f"{discount_rate * 100:.1f}% hurdle, {term_mult:.1f}x exit"
                ),
            }

    if not raw_anchors:
        return None

    # Dynamic Weighting Regime by cycle_risk_level
    if cycle_risk_level == "Low":
        base_weights = {"fade_dcf": 0.45, "consensus_1y": 0.35, "mid_cycle": 0.20}
        weighting_regime = "Growth-Led"
    elif cycle_risk_level in ("Elevated", "High"):
        base_weights = {"fade_dcf": 0.25, "consensus_1y": 0.30, "mid_cycle": 0.45}
        weighting_regime = "Mid-Cycle Heavy"
    else:
        base_weights = {"fade_dcf": 0.35, "consensus_1y": 0.35, "mid_cycle": 0.30}
        weighting_regime = "Balanced"

    ordered_ids = [aid for aid in ("consensus_1y", "mid_cycle", "fade_dcf") if aid in raw_anchors]
    raw_sum = sum(base_weights[aid] for aid in ordered_ids)
    if raw_sum <= 0:
        return None

    anchors_out: List[Dict[str, Any]] = []
    running_pct = 0.0
    base_accum = 0.0
    for i, aid in enumerate(ordered_ids):
        norm_w = base_weights[aid] / raw_sum
        if i == len(ordered_ids) - 1:
            w_pct = round(100.0 - running_pct, 1)
        else:
            w_pct = round(norm_w * 100.0, 1)
            running_pct += w_pct
        item = raw_anchors[aid]
        base_accum += item["implied_price"] * norm_w
        anchors_out.append({
            "id": item["id"],
            "name": item["name"],
            "implied_price": item["implied_price"],
            "weight_pct": w_pct,
            "summary": item["summary"],
        })

    base_target = round(base_accum, 2)
    implied_vals = [a["implied_price"] for a in anchors_out]
    min_a = min(implied_vals)
    max_a = max(implied_vals)

    # Scenario Band (Bear / Bull)
    if cycle_risk_level in ("Elevated", "High") or filing_drift == "Escalating":
        raw_bear = min(min_a * 0.85, base_target * 0.75)
    else:
        raw_bear = min(min_a * 0.90, base_target * 0.80)
    bear_floor = min(current_price * 0.20, base_target * 0.50)
    bear_cap = round(base_target * 0.90, 2)
    bear_target = round(max(bear_floor, min(bear_cap, raw_bear)), 2)
    if bear_target >= base_target:
        bear_target = round(base_target * 0.85, 2)

    if consensus.get("revision_trend") == "Upgrading" or (eco and eco.get("signal") == "Accelerating"):
        raw_bull = max(max_a * 1.15, base_target * 1.22)
    else:
        raw_bull = max(max_a * 1.12, base_target * 1.18)
    bull_target = round(max(base_target * 1.12, raw_bull), 2)

    upside_to_base_pct = round((base_target - current_price) / current_price, 4)
    downside_to_bear_pct = round((bear_target - current_price) / current_price, 4)
    upside_to_bull_pct = round((bull_target - current_price) / current_price, 4)

    if base_target <= current_price:
        asymmetry_rr: Optional[float] = 0.0
    elif current_price > bear_target:
        asymmetry_rr = round((base_target - current_price) / (current_price - bear_target), 2)
    else:
        asymmetry_rr = None

    vs_wall_street_pct: Optional[float] = None
    ws_clean = round(wall_street_target, 2) if (wall_street_target is not None and wall_street_target > 0) else None
    if ws_clean is not None:
        vs_wall_street_pct = round((base_target - ws_clean) / ws_clean, 4)

    years_analyzed = int(cycle_val.get("years_analyzed") or 0)
    if len(anchors_out) == 3 and years_analyzed >= 5 and consensus.get("revision_trend") != "Unavailable":
        confidence = "High"
    elif len(anchors_out) >= 2:
        confidence = "Medium"
    else:
        confidence = "Low"

    methodology_summary = (
        f"{weighting_regime} blend ({cycle_risk_level} cycle risk) using {peer_median_pe:.1f}x peer median P/E "
        f"and {discount_rate * 100:.1f}% hurdle rate"
        + (" (+Escalating 10-Q/K risk spread)." if filing_drift == "Escalating" else ".")
    )

    return {
        "current_price": round(current_price, 2),
        "bear_target": bear_target,
        "base_target": base_target,
        "bull_target": bull_target,
        "upside_to_base_pct": upside_to_base_pct,
        "downside_to_bear_pct": downside_to_bear_pct,
        "upside_to_bull_pct": upside_to_bull_pct,
        "asymmetry_rr": asymmetry_rr,
        "wall_street_target": ws_clean,
        "vs_wall_street_pct": vs_wall_street_pct,
        "peer_median_pe": peer_median_pe,
        "discount_rate": discount_rate,
        "confidence": confidence,
        "weighting_regime": weighting_regime,
        "methodology_summary": methodology_summary,
        "anchors": anchors_out,
    }


def backfill_baseline_price_targets(conn: sqlite3.Connection) -> int:
    """Populate baseline Bear/Base/Bull Model PTs from stored Forward P/E, growth & sector medians.

    Leaves cycle_risk_level, durability_score, and model_updated_at NULL so Screening Room
    can distinguish fast baseline estimates from full SEC/Consensus cycle-adjusted targets.
    """
    pe_rows = conn.execute(
        """
        SELECT LOWER(COALESCE(sector, '')) AS sec, pe_fwd
        FROM stocks
        WHERE is_benchmark = 0 AND pe_fwd IS NOT NULL AND pe_fwd > 4 AND pe_fwd < 90
        """
    ).fetchall()
    by_sec: Dict[str, List[float]] = {}
    for r in pe_rows:
        sec = r["sec"] or ""
        if sec and r["pe_fwd"] is not None:
            by_sec.setdefault(sec, []).append(float(r["pe_fwd"]))
    sector_medians = {
        sec: round(_clamp(float(statistics.median(vals)), 10.0, 35.0), 2)
        for sec, vals in by_sec.items()
        if len(vals) >= 3
    }

    target_rows = conn.execute(
        """
        SELECT symbol, sector, price, beta_24m, pe_fwd, eps_growth_fwd
        FROM stocks
        WHERE is_benchmark = 0
          AND model_updated_at IS NULL
          AND price IS NOT NULL AND price > 0
          AND pe_fwd IS NOT NULL AND pe_fwd > 0
        """
    ).fetchall()

    updates: List[Tuple[Any, ...]] = []
    for r in target_rows:
        sym = str(r["symbol"]).upper()
        sec_low = (r["sector"] or "").strip().lower()
        peer_pe = sector_medians.get(sec_low, 20.0)
        pt = _compute_price_target(
            conn=conn,
            sym=sym,
            current_price=_safe_float(r["price"]),
            beta=_safe_float(r["beta_24m"]),
            forward_pe=_safe_float(r["pe_fwd"]),
            eps_growth_fwd=_safe_float(r["eps_growth_fwd"]),
            sector=r["sector"],
            wall_street_target=None,
            consensus={},
            cycle_val={},
            bs={},
            eco=None,
            cycle_risk_level="Moderate",
            peer_median_pe_override=peer_pe,
        )
        if pt is not None:
            updates.append((
                pt["bear_target"],
                pt["base_target"],
                pt["bull_target"],
                pt["asymmetry_rr"],
                sym,
            ))

    if updates:
        conn.executemany(
            """
            UPDATE stocks
            SET model_bear_target = ?,
                model_base_target = ?,
                model_bull_target = ?,
                model_asymmetry_rr = ?
            WHERE symbol = ? AND model_updated_at IS NULL
            """,
            updates,
        )
        conn.commit()
    return len(updates)
