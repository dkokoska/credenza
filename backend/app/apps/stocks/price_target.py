from datetime import datetime, timedelta, timezone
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


def _is_valid_price_to_cf(pcf: Optional[float], forward_pe: Optional[float]) -> bool:
    """Filter invalid or foreign-ADR currency-mismatched Price/CF values."""
    if pcf is None or pcf < 3.0 or pcf >= 120.0:
        return False
    if forward_pe is not None and forward_pe > 4.0 and pcf < forward_pe * 0.30:
        return False
    return True


def _is_valid_adr_eps(
    eps: Optional[float],
    current_price: float,
    forward_pe: Optional[float],
) -> bool:
    """Reject foreign-currency EPS values on ADRs (e.g., TWD/JPY/CNY vs USD quote)."""
    if eps is None or eps <= 0:
        return False
    if current_price > 0 and forward_pe is not None and forward_pe > 2.0:
        usd_fwd_eps = current_price / forward_pe
        if usd_fwd_eps > 0 and (eps > usd_fwd_eps * 2.5 or eps < usd_fwd_eps * 0.20):
            return False
    return True


_NARROW_CYCLICAL_KEYWORDS = (
    "auto manufacturers",
    "oil",
    "gas",
    "steel",
    "mining",
    "metal",
    "airline",
    "coal",
    "refining",
)


def _is_narrow_cyclical_industry(industry: Optional[str]) -> bool:
    ind_l = (industry or "").strip().lower()
    return any(k in ind_l for k in _NARROW_CYCLICAL_KEYWORDS)


def _resolve_consolidated_shares(
    conn: sqlite3.Connection,
    sym: str,
    name: Optional[str],
    price: Optional[float],
    market_cap: Optional[float],
) -> Optional[float]:
    base_shares = (market_cap / price) if (market_cap and market_cap > 0 and price and price > 0) else None
    nm = (name or "").strip()
    if not nm:
        return base_shares
    try:
        rows = conn.execute(
            """
            SELECT price, market_cap FROM stocks
            WHERE is_benchmark = 0 AND name = ? AND price > 0 AND market_cap > 0
            """,
            (nm,),
        ).fetchall()
        cand_shares = [float(r["market_cap"]) / float(r["price"]) for r in rows]
        if len(cand_shares) >= 2:
            mx = max(cand_shares)
            mn = min(cand_shares)
            if mn > 0 and mx > mn * 1.10:
                return mx
    except Exception:
        pass
    return base_shares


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


def _get_peer_multiples(
    conn: sqlite3.Connection,
    symbol: str,
    sector: Optional[str],
    industry: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute industry-first peer median Forward P/E and P/CF with sector fallback."""
    ind = (industry or "").strip()
    sec = (sector or "").strip()

    ind_pe: List[float] = []
    ind_pcf: List[float] = []
    sec_pe: List[float] = []
    sec_pcf: List[float] = []

    try:
        if ind:
            rows = conn.execute(
                """
                SELECT pe_fwd, price_to_cf FROM stocks
                WHERE is_benchmark = 0
                  AND symbol != ?
                  AND LOWER(COALESCE(industry, '')) = LOWER(?)
                """,
                (symbol, ind),
            ).fetchall()
            for r in rows:
                pe = _safe_float(r["pe_fwd"])
                pcf = _safe_float(r["price_to_cf"])
                if pe is not None and 4.0 < pe < 90.0:
                    ind_pe.append(pe)
                if _is_valid_price_to_cf(pcf, pe) and pcf < 80.0:
                    ind_pcf.append(pcf)

        if sec:
            rows = conn.execute(
                """
                SELECT pe_fwd, price_to_cf FROM stocks
                WHERE is_benchmark = 0
                  AND symbol != ?
                  AND LOWER(COALESCE(sector, '')) = LOWER(?)
                """,
                (symbol, sec),
            ).fetchall()
            for r in rows:
                pe = _safe_float(r["pe_fwd"])
                pcf = _safe_float(r["price_to_cf"])
                if pe is not None and 4.0 < pe < 90.0:
                    sec_pe.append(pe)
                if _is_valid_price_to_cf(pcf, pe) and pcf < 80.0:
                    sec_pcf.append(pcf)
    except Exception:
        pass

    narrow_cyc = _is_narrow_cyclical_industry(ind)
    sec_med_pe = _clamp(float(statistics.median(sec_pe)), 10.0, 35.0) if len(sec_pe) >= 3 else 20.0
    if len(ind_pe) >= 4:
        ind_med = _clamp(float(statistics.median(ind_pe)), 9.0, 38.0)
        eff_sec_pe = min(sec_med_pe, ind_med * 1.15) if narrow_cyc else sec_med_pe
        w_ind = 0.75 if narrow_cyc else 0.70
        peer_pe = round(_clamp(w_ind * ind_med + (1.0 - w_ind) * eff_sec_pe, 10.0, 36.0), 2)
        scope = "Industry"
        peer_count = len(ind_pe)
    elif len(ind_pe) >= 2 and len(sec_pe) >= 3:
        ind_med = _clamp(float(statistics.median(ind_pe)), 9.0, 38.0)
        if narrow_cyc:
            eff_sec_pe = min(sec_med_pe, ind_med * 1.15)
            peer_pe = round(_clamp(0.75 * ind_med + 0.25 * eff_sec_pe, 8.0, 35.0), 2)
        else:
            peer_pe = round(_clamp(0.40 * ind_med + 0.60 * sec_med_pe, 10.0, 35.0), 2)
        scope = "Industry/Sector"
        peer_count = len(sec_pe)
    elif len(sec_pe) >= 3:
        peer_pe = round(sec_med_pe, 2)
        scope = "Sector"
        peer_count = len(sec_pe)
    else:
        peer_pe = 20.0
        scope = "Market Default"
        peer_count = 0

    sec_med_pcf = _clamp(float(statistics.median(sec_pcf)), 7.0, 28.0) if len(sec_pcf) >= 3 else 15.0
    if len(ind_pcf) >= 4:
        ind_pcf_med = _clamp(float(statistics.median(ind_pcf)), 7.0, 30.0)
        eff_sec_pcf = min(sec_med_pcf, ind_pcf_med * 1.15) if narrow_cyc else sec_med_pcf
        w_ind = 0.75 if narrow_cyc else 0.70
        peer_pcf = round(_clamp(w_ind * ind_pcf_med + (1.0 - w_ind) * eff_sec_pcf, 7.0, 30.0), 2)
    elif len(ind_pcf) >= 2 and len(sec_pcf) >= 3:
        ind_pcf_med = _clamp(float(statistics.median(ind_pcf)), 7.0, 30.0)
        if narrow_cyc:
            eff_sec_pcf = min(sec_med_pcf, ind_pcf_med * 1.15)
            peer_pcf = round(_clamp(0.75 * ind_pcf_med + 0.25 * eff_sec_pcf, 6.0, 28.0), 2)
        else:
            peer_pcf = round(_clamp(0.40 * ind_pcf_med + 0.60 * sec_med_pcf, 7.0, 28.0), 2)
    else:
        peer_pcf = round(sec_med_pcf, 2)

    return {
        "peer_median_pe": peer_pe,
        "peer_median_pcf": peer_pcf,
        "peer_group_scope": scope,
        "peer_count": peer_count,
    }


def _get_live_macro_rate_context() -> Dict[str, Any]:
    """Read cached ^TNX risk-free yield and HYG/IEF credit trend without network I/O."""
    rf = 0.0425
    source = "fallback"
    credit_spread = 0.0

    try:
        from .markets import get_cached_markets_state

        _, frames = get_cached_markets_state()
        tnx_df = frames.get("^TNX") if isinstance(frames, dict) else None
        if tnx_df is not None and not tnx_df.empty and "Close" in tnx_df.columns:
            closes = tnx_df["Close"].dropna()
            if not closes.empty:
                raw_yield = _safe_float(closes.iloc[-1])
                if raw_yield is not None and raw_yield > 0:
                    normalized = raw_yield / 100.0 if raw_yield > 0.25 else raw_yield
                    rf = round(_clamp(normalized, 0.025, 0.065), 4)
                    source = "live_tnx"

        hyg_df = frames.get("HYG") if isinstance(frames, dict) else None
        ief_df = frames.get("IEF") if isinstance(frames, dict) else None
        if (
            hyg_df is not None
            and ief_df is not None
            and not hyg_df.empty
            and not ief_df.empty
            and "Close" in hyg_df.columns
            and "Close" in ief_df.columns
        ):
            hyg_c = hyg_df["Close"].dropna()
            ief_c = ief_df["Close"].dropna()
            common = hyg_c.index.intersection(ief_c.index)
            if len(common) >= 21:
                ratio = hyg_c.loc[common] / ief_c.loc[common]
                r_prev = _safe_float(ratio.iloc[-21])
                r_now = _safe_float(ratio.iloc[-1])
                if r_prev and r_prev > 0 and r_now and r_now > 0:
                    chg_20d = (r_now - r_prev) / r_prev
                    if chg_20d <= -0.025:
                        credit_spread = 0.0075
                    elif chg_20d <= -0.012:
                        credit_spread = 0.0035
    except Exception:
        pass

    return {
        "risk_free_rate": rf,
        "macro_rate_source": source,
        "credit_spread": credit_spread,
    }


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


def _peek_cached_wall_street_details(symbol: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "target_mean": None,
        "target_low": None,
        "target_high": None,
        "analyst_count": None,
    }
    try:
        from .db import resolve_alpha_db_path
        from .routers import stocks as stocks_router

        key = (symbol or "").strip().upper()
        if not key:
            return out
        cache_key = (str(resolve_alpha_db_path()), key)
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
                    return out
                for src_k, dst_k in (
                    ("target_mean", "target_mean"),
                    ("target_low", "target_low"),
                    ("target_high", "target_high"),
                ):
                    raw = targets.get(src_k) if isinstance(targets, dict) else getattr(targets, src_k, None)
                    out[dst_k] = _safe_float(raw)
                raw_cnt = (
                    targets.get("analyst_count")
                    if isinstance(targets, dict)
                    else getattr(targets, "analyst_count", None)
                )
                if raw_cnt is not None:
                    try:
                        out["analyst_count"] = int(raw_cnt)
                    except (TypeError, ValueError):
                        pass
    except Exception:
        pass
    return out


def _peek_cached_wall_street_target(symbol: str) -> Optional[float]:
    return _peek_cached_wall_street_details(symbol).get("target_mean")


def _gather_signal_overlay(
    conn: sqlite3.Connection,
    sym: str,
    stock_metrics: Dict[str, Any],
    eco: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute bounded conviction score & alignment from local DB signals + catalysts."""
    score = 50.0
    notes: List[str] = []

    # 1. Ecosystem Capex symmetry
    eco_sig = (eco or {}).get("signal")
    if eco_sig == "Accelerating":
        score += 10
        notes.append("Ecosystem Capex Accelerating")
    elif eco_sig == "Contracting":
        score -= 14
        notes.append("Ecosystem Capex Contracting")
    elif eco_sig == "Elevated / Watch Peak":
        score -= 6
        notes.append("Ecosystem Capex Near Peak")

    # 2. Latest quarterly EPS surprise
    eps_act = _safe_float(stock_metrics.get("eps_actual"))
    eps_est = _safe_float(stock_metrics.get("eps_estimate"))
    if eps_act is not None and eps_est is not None and abs(eps_est) > 1e-4:
        surp = (eps_act - eps_est) / abs(eps_est)
        if surp >= 0.05:
            score += 8
            notes.append(f"EPS Beat (+{surp * 100:.0f}%)")
        elif surp <= -0.05:
            score -= 10
            notes.append(f"EPS Miss ({surp * 100:.0f}%)")

    # 3. Short interest crowding check
    short_pct = _safe_float(stock_metrics.get("short_interest"))
    if short_pct is not None:
        if short_pct >= 0.15:
            score -= 8
            notes.append(f"High Short Interest ({short_pct * 100:.1f}%)")
        elif short_pct >= 0.10:
            score -= 4

    # 4. Cached SEC Form 4 insider activity
    try:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = 'insider_form4_feed'"
        ).fetchone()
        if row and row["payload_json"]:
            feed = json.loads(row["payload_json"])
            txs = feed.get("transactions") or []
            buys = sum(1 for t in txs if str(t.get("symbol") or "").upper() == sym and t.get("action") == "Buy")
            sells = sum(1 for t in txs if str(t.get("symbol") or "").upper() == sym and t.get("action") == "Sell")
            if buys >= 2 and buys > sells:
                score += 10
                notes.append(f"Insider Cluster Buying ({buys} Form 4)")
            elif buys == 1 and sells == 0:
                score += 5
                notes.append("Recent Insider Buy")
            elif sells >= 3 and buys == 0:
                score -= 6
                notes.append(f"Insider Selling ({sells} Form 4)")
    except Exception:
        pass

    # 5. Cached AI Investment Memo verdict
    try:
        mrow = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (f"memo:{sym}",),
        ).fetchone()
        if mrow and mrow["payload_json"]:
            memo = json.loads(mrow["payload_json"])
            verdict = str(memo.get("verdict") or "")
            if verdict in ("Strong Buy", "Buy"):
                score += 8
                notes.append(f"AI Memo: {verdict}")
            elif verdict in ("Avoid", "Caution", "Trim / Avoid"):
                score -= 9
                notes.append(f"AI Memo: {verdict}")
    except Exception:
        pass

    # 6. Recent 30-day YouTube Analyst Video Zone mentions
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        yrows = conn.execute(
            """
            SELECT stance, tickers_json
            FROM youtube_analyses
            WHERE analyzed_at >= ?
            """,
            (cutoff,),
        ).fetchall()
        bull_v = 0
        bear_v = 0
        for yr in yrows:
            try:
                tlist = json.loads(yr["tickers_json"] or "[]")
            except Exception:
                tlist = []
            if sym in {str(x).upper() for x in tlist}:
                st = str(yr["stance"] or "Neutral")
                if st == "Bullish":
                    bull_v += 1
                elif st == "Bearish":
                    bear_v += 1
        if bull_v > bear_v and bull_v >= 1:
            score += 6
            notes.append(f"Video Mention: Bullish ({bull_v})")
        elif bear_v > bull_v and bear_v >= 1:
            score -= 6
            notes.append(f"Video Mention: Bearish ({bear_v})")
    except Exception:
        pass

    conv = int(round(_clamp(score, 5.0, 98.0)))
    if conv >= 62:
        alignment = "Supportive"
    elif conv <= 38:
        alignment = "Cautious"
    elif len(notes) >= 2:
        alignment = "Mixed"
    else:
        alignment = "Neutral"

    return {
        "conviction_score": conv,
        "signal_alignment": alignment,
        "signal_notes": notes[:4],
    }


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
    industry: Optional[str] = None,
    wall_street_low: Optional[float] = None,
    wall_street_high: Optional[float] = None,
    wall_street_analysts: Optional[int] = None,
    stock_metrics: Optional[Dict[str, Any]] = None,
    peer_multiples_override: Optional[Dict[str, Any]] = None,
    durability_score: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    if current_price is None or current_price <= 0:
        return None

    metrics = stock_metrics or {}
    if peer_multiples_override is not None:
        peers = dict(peer_multiples_override)
    elif peer_median_pe_override is not None:
        peers = {
            "peer_median_pe": peer_median_pe_override,
            "peer_median_pcf": 15.0,
            "peer_group_scope": "Sector",
            "peer_count": 0,
        }
    else:
        peers = _get_peer_multiples(conn, sym, sector, industry)

    peer_median_pe = float(peers.get("peer_median_pe") or 20.0)
    peer_median_pcf = float(peers.get("peer_median_pcf") or 15.0)
    peer_group_scope = str(peers.get("peer_group_scope") or "Sector")
    filing_drift = _get_cached_filing_diff_drift(conn, sym)
    macro = _get_live_macro_rate_context()
    signal_overlay = _gather_signal_overlay(conn, sym, metrics, eco)

    # Phase 1 Primary Valuation Engine: Universal 10Y Economic DCF (3 accounting lenses)
    # + Deterministic Evidence Adjustments (±40% cap) + 5Y Reverse DCF.
    # Peer multiples and Street consensus are kept strictly as reference cross-checks.
    from .economic_dcf import _load_profile_from_db, compute_economic_valuation

    prof_in = dict(metrics.get("profile")) if isinstance(metrics.get("profile"), dict) else {}
    if not prof_in:
        prof_in = _load_profile_from_db(conn, sym)
    if prof_in.get("total_revenue") is None and metrics.get("total_revenue") is not None:
        prof_in["total_revenue"] = metrics.get("total_revenue")
    if prof_in.get("ev_to_ebitda") is None and metrics.get("ev_to_ebitda") is not None:
        prof_in["ev_to_ebitda"] = metrics.get("ev_to_ebitda")
    shares_out_in = _safe_float(metrics.get("shares_out"))
    mcap_in = _safe_float(metrics.get("market_cap"))
    if shares_out_in is None or shares_out_in <= 0:
        shares_out_in = _resolve_consolidated_shares(conn, sym, metrics.get("name"), current_price, mcap_in)

    econ = compute_economic_valuation(
        conn=conn,
        sym=sym,
        current_price=current_price,
        sector=sector,
        industry=industry,
        market_cap=mcap_in,
        forward_pe=forward_pe,
        price_to_cf=_safe_float(metrics.get("price_to_cf")),
        eps_growth_fwd=eps_growth_fwd,
        revenue_fwd=_safe_float(metrics.get("revenue_fwd")),
        beta=beta,
        yield_fwd=_safe_float(metrics.get("yield_fwd")),
        payout_ratio=_safe_float(metrics.get("payout_ratio")),
        lt_debt_to_cap=_safe_float(metrics.get("lt_debt_to_cap")),
        debt_to_fcf=_safe_float(metrics.get("debt_to_fcf")),
        eps_estimate=_safe_float(metrics.get("eps_estimate")),
        shares_out=shares_out_in,
        profile=prof_in,
        consensus=consensus,
        eco=eco,
        macro=macro,
    )
    if econ is not None:
        base_target = float(econ["final_fair_value"])
        discount_rate = float(econ["effective_discount_rate"])
        rf = float(macro["risk_free_rate"])
        b = beta if (beta is not None and 0.3 <= beta <= 3.0) else 1.1
        years_analyzed = int(cycle_val.get("years_analyzed") or 0)

        ws_clean = round(wall_street_target, 2) if (wall_street_target is not None and wall_street_target > 0) else None
        ws_low_clean = round(wall_street_low, 2) if (wall_street_low is not None and wall_street_low > 0) else None
        ws_high_clean = round(wall_street_high, 2) if (wall_street_high is not None and wall_street_high > 0) else None
        ws_dispersion_pct: Optional[float] = None
        if ws_clean is not None and ws_low_clean is not None and ws_high_clean is not None and ws_high_clean >= ws_low_clean:
            ws_dispersion_pct = round((ws_high_clean - ws_low_clean) / ws_clean, 4)

        beta_scale = _clamp(b / 1.1, 0.55, 2.0)
        w52_lo = _safe_float(metrics.get("week52_low"))
        w52_hi = _safe_float(metrics.get("week52_high"))
        if w52_lo is not None and w52_hi is not None and w52_hi > w52_lo and w52_lo > 0:
            range_scale = _clamp(((w52_hi - w52_lo) / current_price) / 0.45, 0.60, 1.85)
            vol_factor = _clamp(0.55 * beta_scale + 0.45 * range_scale, 0.65, 1.65)
        else:
            vol_factor = _clamp(beta_scale, 0.65, 1.55)
        if ws_dispersion_pct is not None:
            disp_scale = _clamp(ws_dispersion_pct / 0.45, 0.75, 1.45)
            band_scale = round(_clamp(0.80 * vol_factor + 0.20 * disp_scale, 0.65, 1.65), 2)
        else:
            band_scale = round(vol_factor, 2)

        bear_spread = _clamp(0.18 * band_scale, 0.11, 0.34)
        bull_spread = _clamp(0.18 * band_scale, 0.12, 0.38)
        if cycle_risk_level in ("Elevated", "High") or filing_drift == "Escalating":
            bear_spread += 0.04
            bull_spread -= 0.02
        eco_sig = (eco or {}).get("signal")
        if eco_sig == "Accelerating":
            bull_spread += 0.04
        elif eco_sig == "Contracting":
            bear_spread += 0.04
            bull_spread = max(0.10, bull_spread - 0.04)
        if consensus.get("revision_trend") == "Upgrading":
            bull_spread += 0.03
        elif consensus.get("revision_trend") == "Cutting":
            bear_spread += 0.03
            bull_spread = max(0.10, bull_spread - 0.02)
        if signal_overlay["signal_alignment"] == "Supportive":
            bull_spread += 0.025
        elif signal_overlay["signal_alignment"] == "Cautious":
            bear_spread += 0.025
        bear_spread = _clamp(bear_spread, 0.10, 0.38)
        bull_spread = _clamp(bull_spread, 0.12, 0.44)

        bear_target = round(max(min(current_price * 0.20, base_target * 0.45), base_target * (1.0 - bear_spread)), 2)
        if bear_target >= base_target:
            bear_target = round(base_target * 0.85, 2)
        bull_target = round(max(base_target * 1.12, base_target * (1.0 + bull_spread)), 2)

        sma_200 = _safe_float(metrics.get("sma_200"))
        technical_bear_note: Optional[str] = None
        if sma_200 is not None and sma_200 > 0:
            if abs((bear_target - sma_200) / sma_200) <= 0.05:
                technical_bear_note = f"Near 200-DMA (${sma_200:.2f})"
            elif current_price < sma_200 and bear_target < current_price:
                technical_bear_note = f"Price below 200-DMA (${sma_200:.2f})"
        if technical_bear_note is None and w52_lo is not None and w52_lo > 0:
            if abs((bear_target - w52_lo) / w52_lo) <= 0.06:
                technical_bear_note = f"Near 52W Low (${w52_lo:.2f})"

        upside_to_base_pct = round((base_target - current_price) / current_price, 4)
        downside_to_bear_pct = round((bear_target - current_price) / current_price, 4)
        upside_to_bull_pct = round((bull_target - current_price) / current_price, 4)
        if base_target <= current_price:
            asymmetry_rr: Optional[float] = 0.0
        elif current_price > bear_target:
            asymmetry_rr = round((base_target - current_price) / (current_price - bear_target), 2)
        else:
            asymmetry_rr = None
        vs_wall_street_pct = round((base_target - ws_clean) / ws_clean, 4) if ws_clean is not None else None

        # Reference cross-checks (strictly informational — do NOT drive base_target)
        peer_implied_pt: Optional[float] = None
        if forward_pe is not None and forward_pe > 0 and peer_median_pe > 0:
            peer_eps = _safe_float(consensus.get("next_year_eps"))
            if not _is_valid_adr_eps(peer_eps, current_price, forward_pe):
                peer_eps = current_price / forward_pe
            if peer_eps and peer_eps > 0:
                peer_implied_pt = round(peer_eps * peer_median_pe, 2)
        cross_checks = {
            "peer_implied_pt": peer_implied_pt,
            "peer_median_pe": peer_median_pe,
            "peer_group_scope": peer_group_scope,
            "wall_street_target": ws_clean,
            "wall_street_low": ws_low_clean,
            "wall_street_high": ws_high_clean,
        }

        ev_rows = econ["evidence_adjustments"]
        anchors_out = [
            {
                "id": "pure_quant_dcf",
                "name": f"Pure Quant 10Y ({econ['lens_label']})",
                "implied_price": econ["pure_quant_target"],
                "weight_pct": 100.0,
                "summary": econ["pure_quant_summary"],
            }
        ]
        if abs(econ["evidence_delta_usd"]) >= 0.01:
            anchors_out.append({
                "id": "evidence_overlay",
                "name": f"Evidence Adjustments ({len(ev_rows)} signal{'s' if len(ev_rows) != 1 else ''})",
                "implied_price": base_target,
                "weight_pct": 0.0,
                "summary": f"{econ['evidence_delta_usd']:+.2f}/sh ({econ['evidence_delta_pct'] * 100:+.1f}%) net qualitative DCF delta",
            })
        if peer_implied_pt is not None:
            anchors_out.append({
                "id": "peer_cross_check",
                "name": f"Peer Ref ({peer_group_scope} P/E)",
                "implied_price": peer_implied_pt,
                "weight_pct": 0.0,
                "summary": f"{peer_median_pe:.1f}x {peer_group_scope.lower()} P/E reference cross-check (0% weight)",
            })

        wide_dispersion = ws_dispersion_pct is not None and ws_dispersion_pct > 0.65
        low_coverage = wall_street_analysts is not None and wall_street_analysts < 3
        if econ["has_cached_qualitative"] and not wide_dispersion and not low_coverage:
            confidence = "High"
        elif econ["accounting_lens"] in ("operating_owner_dcf", "financials_excess_return", "reit_affo"):
            confidence = "Medium"
        else:
            confidence = "Low"

        peak_applied = bool(econ["is_peak"])
        cyc_note = f"Peak-cycle EPS haircut ({econ['peak_hc']:.2f}x EPS)" if peak_applied else None
        if forward_pe is not None and forward_pe >= 70.0 and base_target < current_price * 0.35:
            val_flag: Optional[str] = "optionality_premium"
        elif econ["accounting_lens"] == "hypergrowth_rev_dcf":
            val_flag = "hypergrowth_rev_dcf"
        elif peak_applied:
            val_flag = "peak_cycle_compressed"
        else:
            val_flag = None

        rate_src_label = f"{rf * 100:.2f}% 10Y" + (" live" if macro["macro_rate_source"] == "live_tnx" else "")
        ev_note = (
            f" + {econ['evidence_delta_usd']:+.2f} evidence ({len(ev_rows)} signal{'s' if len(ev_rows) != 1 else ''})"
            if ev_rows
            else ""
        )
        methodology_summary = (
            f"{econ['lens_label']} 10Y Economic DCF (moat {econ['moat_score']:.0f}, "
            f"{discount_rate * 100:.1f}% hurdle / {rate_src_label}){ev_note}."
            + (" (+Escalating 10-Q/K risk spread)" if filing_drift == "Escalating" else "")
            + (f" ({cyc_note})" if cyc_note else "")
            + (
                " Market prices optionality beyond current earnings; use Custom PT Builder for SOTP/Street blend."
                if val_flag == "optionality_premium"
                else ""
            )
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
            "wall_street_low": ws_low_clean,
            "wall_street_high": ws_high_clean,
            "ws_dispersion_pct": ws_dispersion_pct,
            "peer_median_pe": peer_median_pe,
            "peer_median_pcf": peer_median_pcf,
            "peer_group_scope": peer_group_scope,
            "discount_rate": discount_rate,
            "risk_free_rate": rf,
            "macro_rate_source": macro["macro_rate_source"],
            "volatility_band_scale": band_scale,
            "technical_bear_note": technical_bear_note,
            "peak_cycle_haircut_applied": peak_applied,
            "cyclical_adjustment_note": cyc_note,
            "valuation_regime_flag": val_flag,
            "signal_alignment": signal_overlay["signal_alignment"],
            "conviction_score": signal_overlay["conviction_score"],
            "signal_notes": signal_overlay["signal_notes"],
            "confidence": confidence,
            "weighting_regime": econ["lens_label"],
            "methodology_summary": methodology_summary,
            "anchors": anchors_out,
            "accounting_lens": econ["accounting_lens"],
            "moat_score": econ["moat_score"],
            "pure_quant_target": econ["pure_quant_target"],
            "evidence_delta_usd": econ["evidence_delta_usd"],
            "evidence_delta_pct": econ["evidence_delta_pct"],
            "evidence_adjustments": ev_rows,
            "reverse_dcf": econ["reverse_dcf"],
            "cross_checks": cross_checks,
        }

    # Fallback: legacy multi-anchor peer-multiple formula (if economic DCF inputs unavailable)
    # Upgrade 1: Live Macro + CAPM + Leverage + Quality hurdle rate
    rf = float(macro["risk_free_rate"])
    credit_spread = float(macro["credit_spread"])
    b = beta if (beta is not None and 0.3 <= beta <= 3.0) else 1.1
    r = rf + b * 0.045 + credit_spread

    debt_to_fcf = _safe_float(metrics.get("debt_to_fcf"))
    lt_debt_to_cap = _safe_float(metrics.get("lt_debt_to_cap"))
    if (debt_to_fcf is not None and debt_to_fcf > 6.0) or (lt_debt_to_cap is not None and lt_debt_to_cap > 0.65):
        r += 0.010
    elif (debt_to_fcf is not None and debt_to_fcf > 3.5) or (lt_debt_to_cap is not None and lt_debt_to_cap > 0.45):
        r += 0.005
    elif debt_to_fcf is not None and debt_to_fcf <= 1.0 and (lt_debt_to_cap is None or lt_debt_to_cap <= 0.20):
        r -= 0.0025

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

    discount_rate = round(_clamp(r, 0.075, 0.155), 4)
    years_analyzed = int(cycle_val.get("years_analyzed") or 0)

    # Sector/industry guardrails against software-style GARP inflation on cyclicals & financials
    sec_l = str(sector or "").strip().lower()
    ind_l = str(industry or "").strip().lower()
    is_financial_inst = (
        ("financial" in sec_l and not any(k in ind_l for k in ("credit services", "financial data", "stock exchanges")))
        or any(k in ind_l for k in ("bank", "insurance", "mortgage", "reit", "capital markets", "asset management"))
    )
    is_commodity_cyclical = (
        sec_l in ("energy", "basic materials")
        or any(k in ind_l for k in ("oil", "gas", "steel", "mining", "metal", "airline", "auto manufacturers", "refining", "coal", "chemicals"))
    )
    is_auto_oem = "auto manufacturers" in ind_l
    g1_probe = _safe_float(consensus.get("next_year_eps_growth"))
    if g1_probe is None:
        g1_probe = eps_growth_fwd
    rev_trend_probe = consensus.get("revision_trend")

    # Cyclical multiple compression & peak-earnings haircut
    cyclical_mult_factor = 1.0
    if cycle_risk_level in ("Elevated", "High") or (durability_score is not None and durability_score <= 50):
        base_cyc = 0.72 if cycle_risk_level == "High" else (0.82 if cycle_risk_level == "Elevated" else 0.90)
        dur_pen = (
            _clamp((55.0 - float(durability_score)) / 55.0 * 0.22, 0.0, 0.18)
            if (durability_score is not None and durability_score <= 55)
            else 0.0
        )
        cyclical_mult_factor = round(_clamp(base_cyc - dur_pen, 0.52, 1.0), 4)
        # Protect non-commodity structural high-growth reratings (e.g. nuclear/AI power IPPs)
        if (
            forward_pe is not None
            and forward_pe >= 12.0
            and g1_probe is not None
            and g1_probe >= 0.25
            and rev_trend_probe != "Cutting"
            and not is_commodity_cyclical
        ):
            cyclical_mult_factor = max(cyclical_mult_factor, 0.85)

    peak_eps_haircut = 1.0
    peak_trigger = (
        forward_pe is not None
        and (
            (
                0.0 < forward_pe < 8.0
                and forward_pe < peer_median_pe * 0.45
                and (
                    cycle_risk_level in ("Elevated", "High")
                    or (durability_score is not None and durability_score <= 55)
                    or forward_pe < 5.0
                )
            )
            or (
                is_commodity_cyclical
                and 0.0 < forward_pe < 7.0
                and forward_pe < peer_median_pe * 0.50
            )
        )
    )
    if peak_trigger and forward_pe is not None:
        if forward_pe < 4.5:
            raw_haircut = _clamp(0.28 + 0.08 * forward_pe, 0.35, 0.55)
            if years_analyzed < 5:
                raw_haircut = max(0.35, raw_haircut * 0.88)
        else:
            pe_ratio = _clamp(forward_pe / max(peer_median_pe, 10.0), 0.10, 0.50)
            raw_haircut = _clamp(0.45 + 0.90 * pe_ratio, 0.50, 0.90)
            if years_analyzed < 5:
                raw_haircut = max(0.45, raw_haircut * 0.88)
        peak_eps_haircut = round(raw_haircut, 4)

    # Build up to 5 valuation anchors
    raw_anchors: Dict[str, Dict[str, Any]] = {}

    # Anchor 1: +1Y Consensus Earnings (Upgrade 3: prefers +1Y revision velocity & breadth)
    next_eps = _safe_float(consensus.get("next_year_eps"))
    cur_eps = _safe_float(consensus.get("cur_year_eps"))
    next_eps_g = _safe_float(consensus.get("next_year_eps_growth"))
    if not _is_valid_adr_eps(next_eps, current_price, forward_pe):
        next_eps = None
    if not _is_valid_adr_eps(cur_eps, current_price, forward_pe):
        cur_eps = None
    if (next_eps is None or next_eps <= 0) and cur_eps is not None and cur_eps > 0 and next_eps_g is not None:
        cand_next = cur_eps * (1.0 + _clamp(next_eps_g, -0.40, 0.60))
        if _is_valid_adr_eps(cand_next, current_price, forward_pe):
            next_eps = cand_next
    if (next_eps is None or next_eps <= 0) and forward_pe is not None and forward_pe > 0:
        next_eps = current_price / forward_pe

    g1 = next_eps_g if next_eps_g is not None else (eps_growth_fwd if eps_growth_fwd is not None else 0.10)
    ev_to_ebitda_val = _safe_float(metrics.get("ev_to_ebitda"))
    rev_g_val = _safe_float(metrics.get("revenue_fwd"))
    is_low_mult_rebound = (
        forward_pe is not None
        and 0.0 < forward_pe < 15.0
        and g1 > 0.30
        and (
            (ev_to_ebitda_val is not None and ev_to_ebitda_val < 9.5)
            or (rev_g_val is not None and rev_g_val < 0.25)
        )
    )

    if next_eps is not None and next_eps > 0:
        rev_90_1y = _safe_float(consensus.get("next_year_rev_90d_pct"))
        rev_90_0y = _safe_float(consensus.get("eps_rev_90d_pct"))
        rev_vel = rev_90_1y if rev_90_1y is not None else rev_90_0y
        rev_trend = consensus.get("revision_trend")
        up30 = int(consensus.get("up_30d") or 0)
        down30 = int(consensus.get("down_30d") or 0)

        if rev_vel is not None:
            rev_factor = _clamp(1.0 + rev_vel * 0.5, 0.90, 1.07)
        elif rev_trend == "Cutting":
            rev_factor = 0.95
        elif rev_trend == "Upgrading":
            rev_factor = 1.03
        else:
            rev_factor = 1.0

        if (up30 + down30) >= 4:
            breadth = (up30 - down30) / (up30 + down30)
            rev_factor = _clamp(rev_factor + breadth * 0.02, 0.90, 1.07)

        if cycle_risk_level in ("Elevated", "High"):
            rev_factor *= 0.95

        g1_mult_cap = 0.05 if peak_eps_haircut < 1.0 else (0.15 if cyclical_mult_factor < 1.0 else 0.30)
        if is_low_mult_rebound:
            g1_mult_cap = min(g1_mult_cap, 0.12)
        if is_commodity_cyclical or is_financial_inst:
            g1_mult_cap = min(g1_mult_cap, 0.08)
            garp_pe = _clamp(8.0 + _clamp(g1 * 100.0, 0.0, g1_mult_cap * 100.0) * 0.60, 7.0, 16.0)
            pe_cap = max(6.5, min(peer_median_pe * 1.35, 18.0))
            cons_mult = _clamp(0.80 * peer_median_pe + 0.20 * garp_pe, 6.5, pe_cap)
        else:
            garp_pe = _clamp(12.0 + _clamp(g1 * 100.0, 0.0, g1_mult_cap * 100.0) * 0.85, 11.0, 36.0)
            pe_cap = min(38.0, max(peer_median_pe * 1.50, 16.0))
            cons_mult = _clamp(0.55 * peer_median_pe + 0.45 * garp_pe, 10.0, pe_cap)
        if is_low_mult_rebound:
            cons_mult = min(cons_mult, peer_median_pe * 1.15)
        if is_auto_oem and forward_pe is not None and 0.0 < forward_pe < 18.0:
            cons_mult = min(cons_mult, 9.5)
        if cyclical_mult_factor < 1.0:
            cons_mult = _clamp(cons_mult * cyclical_mult_factor, 6.5, 38.0)
        eff_next_eps = next_eps
        peak_suffix = ""
        if peak_eps_haircut < 1.0:
            cyc_cap = 11.5 if cycle_risk_level == "High" else 13.5
            cons_mult = min(cons_mult, cyc_cap)
            eff_next_eps = next_eps * peak_eps_haircut
            peak_suffix = " (peak-cycle adj)"

        cons_implied = round(eff_next_eps * rev_factor * cons_mult, 2)
        if cons_implied > 0:
            rev_label = "+1Y rev" if rev_90_1y is not None else "rev adj"
            raw_anchors["consensus_1y"] = {
                "id": "consensus_1y",
                "name": "+1Y Consensus (Rev-Adj)",
                "implied_price": cons_implied,
                "summary": (
                    f"${eff_next_eps:.2f} +1Y EPS x {rev_factor:.2f}x {rev_label} x {cons_mult:.1f}x {peer_group_scope.lower()} P/E{peak_suffix}"
                ),
            }

    # Anchor 2: Mid-Cycle Normalized Earnings
    norm_pe = _safe_float(cycle_val.get("normalized_pe"))
    med_om = _safe_float(cycle_val.get("median_op_margin"))
    norm_pe_valid = (
        norm_pe is not None
        and norm_pe > 0
        and not (forward_pe is not None and forward_pe > 2.0 and norm_pe < max(3.0, forward_pe * 0.25))
    )
    if norm_pe_valid and med_om is not None and med_om > 0:
        eff_norm_pe = norm_pe
        assert eff_norm_pe is not None
        if (
            forward_pe is not None
            and forward_pe >= 12.0
            and g1 >= 0.25
            and eff_norm_pe > forward_pe * 2.0
            and not is_commodity_cyclical
        ):
            eff_norm_pe = forward_pe * 1.65
        mid_eps = current_price / eff_norm_pe
        if peak_eps_haircut < 1.0 and years_analyzed < 5:
            norm_blend = 0.0 if years_analyzed <= 2 else 0.5
            mid_eps *= norm_blend + (1.0 - norm_blend) * peak_eps_haircut
        mid_mult = _clamp(peer_median_pe, 11.0, 28.0)
        if cyclical_mult_factor < 1.0:
            mid_mult = _clamp(mid_mult * (0.5 + 0.5 * cyclical_mult_factor), 8.0, 28.0)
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
    if _is_valid_adr_eps(cur_eps, current_price, forward_pe):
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
        if peak_eps_haircut < 1.0:
            eff_eps0 = eps0 * peak_eps_haircut
            g_y2 = _clamp(g_y2_raw, -0.15, 0.05)
            g_term = 0.04
        elif is_commodity_cyclical or is_financial_inst:
            eff_eps0 = eps0
            g_y2 = _clamp(g_y2_raw, -0.10, 0.08)
            g_term = 0.035
        else:
            eff_eps0 = eps0
            g_y2_cap = 0.12 if is_low_mult_rebound else 0.35
            g_y2 = _clamp(g_y2_raw, -0.10, g_y2_cap)
            g_term = 0.05 if cycle_risk_level in ("Elevated", "High") else 0.06
        if eps0_is_fwd:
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
        if is_commodity_cyclical or is_financial_inst:
            term_mult = _clamp(peer_median_pe * 0.90, 7.0, 14.0)
        else:
            term_mult = _clamp(peer_median_pe * 0.85, 12.0, 24.0)
        if is_auto_oem and forward_pe is not None and 0.0 < forward_pe < 18.0:
            term_mult = min(term_mult, 8.5)
        if cyclical_mult_factor < 1.0:
            term_mult = _clamp(term_mult * cyclical_mult_factor, 7.5, 24.0)
        if peak_eps_haircut < 1.0:
            term_mult = min(term_mult, 11.0 if cycle_risk_level == "High" else 12.5)

        eps_t = eff_eps0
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
                    f"{discount_rate * 100:.1f}% hurdle ({rf * 100:.2f}% 10Y), {term_mult:.1f}x exit"
                ),
            }

    # Anchor 4: Cash Flow & Dividend Total-Return Anchor (Upgrade 2)
    # Exclude distorted P/CF cash-flow anchor for banks, insurers, asset managers, and captive-finance auto OEMs.
    price_to_cf = _safe_float(metrics.get("price_to_cf"))
    yield_fwd = _safe_float(metrics.get("yield_fwd"))
    payout_ratio = _safe_float(metrics.get("payout_ratio"))
    is_captive_finance_auto = is_auto_oem and (
        (lt_debt_to_cap is not None and lt_debt_to_cap >= 0.55)
        or (debt_to_fcf is not None and debt_to_fcf >= 4.0)
    )
    if (not is_financial_inst) and (not is_captive_finance_auto) and _is_valid_price_to_cf(price_to_cf, forward_pe):
        assert price_to_cf is not None
        cfps = current_price / price_to_cf
        g1_pcf_cap = 0.05 if peak_eps_haircut < 1.0 else (0.15 if cyclical_mult_factor < 1.0 else 0.25)
        if is_low_mult_rebound:
            g1_pcf_cap = min(g1_pcf_cap, 0.12)
        if is_commodity_cyclical:
            g1_pcf_cap = min(g1_pcf_cap, 0.08)
            garp_pcf = _clamp(6.0 + _clamp(g1 * 100.0, 0.0, g1_pcf_cap * 100.0) * 0.45, 5.0, 12.0)
            pcf_cap = max(4.5, min(peer_median_pcf * 1.30, 12.0))
            target_pcf = _clamp(0.80 * peer_median_pcf + 0.20 * garp_pcf, 4.5, pcf_cap)
        else:
            garp_pcf = _clamp(9.0 + _clamp(g1 * 100.0, 0.0, g1_pcf_cap * 100.0) * 0.65, 8.0, 28.0)
            pcf_cap = min(32.0, max(peer_median_pcf * 1.45, 12.0))
            target_pcf = _clamp(0.60 * peer_median_pcf + 0.40 * garp_pcf, 7.0, pcf_cap)
        if cyclical_mult_factor < 1.0:
            target_pcf = _clamp(target_pcf * cyclical_mult_factor, 4.5, 32.0)
        if peak_eps_haircut < 1.0:
            target_pcf = min(target_pcf, 10.5)

        extra_parts: List[str] = []
        if peak_eps_haircut < 1.0 and price_to_cf < peer_median_pcf * 0.65:
            cf_haircut = _clamp(0.55 + 0.45 * peak_eps_haircut, 0.65, 0.95)
            cfps *= cf_haircut
            extra_parts.append("peak-cycle CF adj")

        yield_mult = 1.0
        if yield_fwd is not None and yield_fwd >= 0.025 and (payout_ratio is None or payout_ratio <= 0.85):
            yield_mult = 1.0 + _clamp((yield_fwd - 0.02) * 1.2, 0.0, 0.08)

        lev_mult = 1.0
        if debt_to_fcf is not None:
            if debt_to_fcf <= 1.0:
                lev_mult = 1.04
            elif debt_to_fcf >= 5.0:
                lev_mult = 0.95

        cf_implied = round(cfps * target_pcf * yield_mult * lev_mult, 2)
        if cf_implied > 0:
            if yield_mult > 1.0 and yield_fwd is not None:
                extra_parts.append(f"+{(yield_mult - 1.0) * 100:.1f}% yield credit")
            if lev_mult != 1.0:
                extra_parts.append(f"{'net cash' if lev_mult > 1.0 else 'debt'} adj")
            extra_txt = f" ({', '.join(extra_parts)})" if extra_parts else ""
            raw_anchors["cash_flow"] = {
                "id": "cash_flow",
                "name": "Cash Flow & Yield",
                "implied_price": cf_implied,
                "summary": f"${cfps:.2f} CF/sh x {target_pcf:.1f}x peer/GARP P/CF{extra_txt}",
            }

    # Anchor 5: Growth-Aware EV / Sales (for pre-profit / hypergrowth stocks)
    total_revenue = _safe_float(metrics.get("total_revenue"))
    mcap_val = _safe_float(metrics.get("market_cap"))
    shares_out_val = _safe_float(metrics.get("shares_out"))
    if shares_out_val is None or shares_out_val <= 0:
        shares_out_val = _resolve_consolidated_shares(
            conn, sym, metrics.get("name"), current_price, mcap_val
        )
    rev_ps = (
        (total_revenue / shares_out_val)
        if (total_revenue is not None and total_revenue > 0 and shares_out_val is not None and shares_out_val > 0)
        else None
    )
    is_preprofit_or_hyper = (
        forward_pe is None
        or forward_pe <= 0
        or forward_pe >= 60.0
        or (next_eps is not None and next_eps > 0 and (next_eps / current_price) < 0.012)
    )
    if (
        rev_ps is not None
        and rev_ps > 0
        and rev_g_val is not None
        and rev_g_val >= 0.35
        and is_preprofit_or_hyper
    ):
        clamped_rev_g = _clamp(rev_g_val, 0.0, 2.00)
        fwd_rev_ps = rev_ps * (1.0 + clamped_rev_g)
        target_evs = round(_clamp(3.0 + 9.0 * min(clamped_rev_g, 1.50), 4.0, 16.5), 2)
        net_debt_ps_val = _safe_float(metrics.get("net_debt_per_share")) or 0.0
        evs_implied = round(max(0.0, fwd_rev_ps * target_evs - net_debt_ps_val), 2)
        if evs_implied > 0:
            raw_anchors["ev_sales"] = {
                "id": "ev_sales",
                "name": "Hypergrowth EV / Sales",
                "implied_price": evs_implied,
                "summary": (
                    f"${fwd_rev_ps:.2f} Fwd Rev/sh (+{clamped_rev_g * 100:.0f}%) x {target_evs:.1f}x EV/Sales"
                ),
            }
            # Drop meaningless near-breakeven stub EPS / DCF when company is still pre-profit
            if forward_pe is None or forward_pe <= 0:
                if next_eps is not None and (next_eps / current_price) < 0.01:
                    raw_anchors.pop("consensus_1y", None)
                if cur_eps is None or cur_eps <= 0:
                    raw_anchors.pop("fade_dcf", None)

    if not raw_anchors:
        return None

    # Dynamic Weighting Regime by cycle_risk_level (preserves 45/35/20, 45/30/25, 35/35/30 3-anchor ratios)
    if cycle_risk_level == "Low":
        base_weights = {"fade_dcf": 0.36, "consensus_1y": 0.28, "mid_cycle": 0.16, "cash_flow": 0.20}
        weighting_regime = "Growth-Led"
    elif cycle_risk_level in ("Elevated", "High"):
        base_weights = {"mid_cycle": 0.3375, "consensus_1y": 0.225, "fade_dcf": 0.1875, "cash_flow": 0.25}
        weighting_regime = "Mid-Cycle Heavy"
    else:
        if yield_fwd is not None and yield_fwd >= 0.035:
            base_weights = {"fade_dcf": 0.2625, "consensus_1y": 0.2625, "mid_cycle": 0.225, "cash_flow": 0.25}
        else:
            base_weights = {"fade_dcf": 0.28, "consensus_1y": 0.28, "mid_cycle": 0.24, "cash_flow": 0.20}
        weighting_regime = "Balanced"

    if "ev_sales" in raw_anchors:
        if forward_pe is None or forward_pe <= 0:
            base_weights = {"ev_sales": 0.85, "consensus_1y": 0.15, "fade_dcf": 0.15, "mid_cycle": 0.10, "cash_flow": 0.10}
            weighting_regime = "Hypergrowth EV/S"
        else:
            base_weights["ev_sales"] = 0.25

    ordered_ids = [
        aid for aid in ("consensus_1y", "mid_cycle", "fade_dcf", "cash_flow", "ev_sales") if aid in raw_anchors
    ]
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

    # Wall Street Dispersion (Upgrade 3)
    ws_clean = round(wall_street_target, 2) if (wall_street_target is not None and wall_street_target > 0) else None
    ws_low_clean = round(wall_street_low, 2) if (wall_street_low is not None and wall_street_low > 0) else None
    ws_high_clean = round(wall_street_high, 2) if (wall_street_high is not None and wall_street_high > 0) else None
    ws_dispersion_pct: Optional[float] = None
    if ws_clean is not None and ws_low_clean is not None and ws_high_clean is not None and ws_high_clean >= ws_low_clean:
        ws_dispersion_pct = round((ws_high_clean - ws_low_clean) / ws_clean, 4)

    # Upgrade 4: Volatility- & Dispersion-Scaled Bear/Bull Bands + Technical Cross-Check
    beta_scale = _clamp(b / 1.1, 0.55, 2.0)
    w52_lo = _safe_float(metrics.get("week52_low"))
    w52_hi = _safe_float(metrics.get("week52_high"))
    if w52_lo is not None and w52_hi is not None and w52_hi > w52_lo and w52_lo > 0:
        range_scale = _clamp(((w52_hi - w52_lo) / current_price) / 0.45, 0.60, 1.85)
        vol_factor = _clamp(0.55 * beta_scale + 0.45 * range_scale, 0.65, 1.65)
    else:
        vol_factor = _clamp(beta_scale, 0.65, 1.55)

    if ws_dispersion_pct is not None:
        disp_scale = _clamp(ws_dispersion_pct / 0.45, 0.75, 1.45)
        band_scale = _clamp(0.80 * vol_factor + 0.20 * disp_scale, 0.65, 1.65)
    else:
        band_scale = vol_factor
    band_scale = round(band_scale, 2)

    bear_spread = _clamp(0.18 * band_scale, 0.11, 0.34)
    bull_spread = _clamp(0.18 * band_scale, 0.12, 0.38)

    if cycle_risk_level in ("Elevated", "High") or filing_drift == "Escalating":
        bear_spread += 0.04
        bull_spread -= 0.02

    eco_sig = (eco or {}).get("signal")
    if eco_sig == "Accelerating":
        bull_spread += 0.04
    elif eco_sig == "Contracting":
        bear_spread += 0.04
        bull_spread = max(0.10, bull_spread - 0.04)
    elif eco_sig == "Elevated / Watch Peak":
        bear_spread += 0.02
        bull_spread = max(0.10, bull_spread - 0.02)

    if consensus.get("revision_trend") == "Upgrading":
        bull_spread += 0.03
    elif consensus.get("revision_trend") == "Cutting":
        bear_spread += 0.03
        bull_spread = max(0.10, bull_spread - 0.02)

    if signal_overlay["signal_alignment"] == "Supportive":
        bull_spread += 0.025
    elif signal_overlay["signal_alignment"] == "Cautious":
        bear_spread += 0.025

    bear_spread = _clamp(bear_spread, 0.10, 0.38)
    bull_spread = _clamp(bull_spread, 0.12, 0.44)

    raw_bear = min(min_a * (1.0 - bear_spread * 0.45), base_target * (1.0 - bear_spread))
    if peak_eps_haircut < 1.0:
        trough_bear = round(current_price * (1.0 - bear_spread * 0.85), 2)
        raw_bear = min(raw_bear, trough_bear)
    bear_floor = min(current_price * 0.20, base_target * 0.45)
    bear_cap = round(base_target * 0.90, 2)
    bear_target = round(max(bear_floor, min(bear_cap, raw_bear)), 2)
    if bear_target >= base_target:
        bear_target = round(base_target * 0.85, 2)

    raw_bull = max(max_a * (1.0 + bull_spread * 0.45), base_target * (1.0 + bull_spread))
    bull_target = round(max(base_target * 1.12, raw_bull), 2)

    # Technical structure cross-check on Bear case
    sma_200 = _safe_float(metrics.get("sma_200"))
    technical_bear_note: Optional[str] = None
    if sma_200 is not None and sma_200 > 0:
        dist_200 = (bear_target - sma_200) / sma_200
        if abs(dist_200) <= 0.05:
            technical_bear_note = f"Near 200-DMA (${sma_200:.2f})"
        elif current_price < sma_200 and bear_target < current_price:
            technical_bear_note = f"Price below 200-DMA (${sma_200:.2f})"
    if technical_bear_note is None and w52_lo is not None and w52_lo > 0:
        if abs((bear_target - w52_lo) / w52_lo) <= 0.06:
            technical_bear_note = f"Near 52W Low (${w52_lo:.2f})"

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
    if ws_clean is not None:
        vs_wall_street_pct = round((base_target - ws_clean) / ws_clean, 4)

    wide_dispersion = ws_dispersion_pct is not None and ws_dispersion_pct > 0.65
    low_coverage = wall_street_analysts is not None and wall_street_analysts < 3
    if (
        len(anchors_out) >= 3
        and years_analyzed >= 5
        and consensus.get("revision_trend") != "Unavailable"
        and not wide_dispersion
        and not low_coverage
    ):
        confidence = "High"
    elif len(anchors_out) >= 2:
        confidence = "Medium"
    else:
        confidence = "Low"

    peak_cycle_haircut_applied = (peak_eps_haircut < 1.0) or (cyclical_mult_factor < 1.0)
    if peak_eps_haircut < 1.0 and cyclical_mult_factor < 1.0:
        cyclical_adjustment_note: Optional[str] = (
            f"Peak-cycle haircut ({peak_eps_haircut:.2f}x EPS, {cyclical_mult_factor:.2f}x mult)"
        )
    elif peak_eps_haircut < 1.0:
        cyclical_adjustment_note = f"Peak-cycle EPS haircut ({peak_eps_haircut:.2f}x EPS)"
    elif cyclical_mult_factor < 1.0:
        cyclical_adjustment_note = f"Cyclical multiple compression ({cyclical_mult_factor:.2f}x mult)"
    else:
        cyclical_adjustment_note = None

    valuation_regime_flag: Optional[str] = None
    if forward_pe is not None and forward_pe >= 70.0 and base_target < current_price * 0.35:
        valuation_regime_flag = "optionality_premium"
    elif "ev_sales" in raw_anchors:
        valuation_regime_flag = "hypergrowth_ev_sales"
    elif peak_cycle_haircut_applied:
        valuation_regime_flag = "peak_cycle_compressed"

    rate_src_label = f"{rf * 100:.2f}% 10Y" + (" live" if macro["macro_rate_source"] == "live_tnx" else "")
    methodology_summary = (
        f"{weighting_regime} ({cycle_risk_level} cycle risk) using {peer_median_pe:.1f}x {peer_group_scope.lower()} P/E, "
        f"{discount_rate * 100:.1f}% hurdle ({rate_src_label}), {band_scale:.2f}x vol band"
        + (" (+Escalating 10-Q/K risk spread)" if filing_drift == "Escalating" else "")
        + (f" ({cyclical_adjustment_note})" if cyclical_adjustment_note else "")
        + "."
        + (
            " Market prices optionality beyond current earnings; use Custom PT Builder for SOTP/Street blend."
            if valuation_regime_flag == "optionality_premium"
            else ""
        )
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
        "wall_street_low": ws_low_clean,
        "wall_street_high": ws_high_clean,
        "ws_dispersion_pct": ws_dispersion_pct,
        "peer_median_pe": peer_median_pe,
        "peer_median_pcf": peer_median_pcf,
        "peer_group_scope": peer_group_scope,
        "discount_rate": discount_rate,
        "risk_free_rate": rf,
        "macro_rate_source": macro["macro_rate_source"],
        "volatility_band_scale": band_scale,
        "technical_bear_note": technical_bear_note,
        "peak_cycle_haircut_applied": peak_cycle_haircut_applied,
        "cyclical_adjustment_note": cyclical_adjustment_note,
        "valuation_regime_flag": valuation_regime_flag,
        "signal_alignment": signal_overlay["signal_alignment"],
        "conviction_score": signal_overlay["conviction_score"],
        "signal_notes": signal_overlay["signal_notes"],
        "confidence": confidence,
        "weighting_regime": weighting_regime,
        "methodology_summary": methodology_summary,
        "anchors": anchors_out,
    }


def backfill_baseline_price_targets(
    conn: sqlite3.Connection,
    force_non_custom: bool = False,
    include_upgraded: bool = False,
) -> int:
    """Populate baseline Bear/Base/Bull Model PTs from stored valuation, cash-flow & peer medians.

    Leaves cycle_risk_level, durability_score, and model_updated_at NULL so Screening Room
    can distinguish fast baseline estimates from full SEC/Consensus cycle-adjusted targets.
    """
    rows = conn.execute(
        """
        SELECT UPPER(symbol) AS sym,
               LOWER(COALESCE(sector, '')) AS sec,
               LOWER(COALESCE(industry, '')) AS ind,
               pe_fwd,
               price_to_cf
        FROM stocks
        WHERE is_benchmark = 0
        """
    ).fetchall()
    pe_by_sec: Dict[str, List[Tuple[str, float]]] = {}
    pcf_by_sec: Dict[str, List[Tuple[str, float]]] = {}
    pe_by_ind: Dict[str, List[Tuple[str, float]]] = {}
    pcf_by_ind: Dict[str, List[Tuple[str, float]]] = {}

    for r in rows:
        rsym = str(r["sym"] or "").upper()
        sec = r["sec"] or ""
        ind = r["ind"] or ""
        pe = _safe_float(r["pe_fwd"])
        pcf = _safe_float(r["price_to_cf"])
        if pe is not None and 4.0 < pe < 90.0:
            if sec:
                pe_by_sec.setdefault(sec, []).append((rsym, pe))
            if ind:
                pe_by_ind.setdefault(ind, []).append((rsym, pe))
        if _is_valid_price_to_cf(pcf, pe) and pcf < 80.0:
            if sec:
                pcf_by_sec.setdefault(sec, []).append((rsym, pcf))
            if ind:
                pcf_by_ind.setdefault(ind, []).append((rsym, pcf))

    where_clauses = [
        "s.is_benchmark = 0",
        "COALESCE(s.model_pt_is_custom, 0) = 0",
        "s.price IS NOT NULL AND s.price > 0",
        "((s.pe_fwd IS NOT NULL AND s.pe_fwd > 0) OR (s.price_to_cf IS NOT NULL AND s.price_to_cf > 0) OR (s.revenue_fwd IS NOT NULL AND s.revenue_fwd >= 0.35) OR LOWER(COALESCE(s.sector, '')) = 'real estate' OR LOWER(COALESCE(s.industry, '')) LIKE '%reit%' OR LOWER(COALESCE(s.sector, '')) LIKE '%financial%')",
    ]
    if not (force_non_custom and include_upgraded):
        where_clauses.append("s.model_updated_at IS NULL")
    where_sql = " AND ".join(where_clauses)
    try:
        target_rows = conn.execute(
            f"""
            SELECT s.symbol, s.name, s.sector, s.industry, s.price, s.market_cap, s.beta_24m,
                   s.pe_fwd, s.eps_growth_fwd, s.revenue_fwd, s.total_cash,
                   s.price_to_cf, s.debt_to_fcf, s.lt_debt_to_cap, s.yield_fwd, s.payout_ratio,
                   s.week52_low, s.week52_high, s.sma_200, s.eps_actual, s.eps_estimate, s.short_interest,
                   s.cycle_risk_level, s.durability_score, p.profile_json
            FROM stocks s
            LEFT JOIN stock_company_profiles p ON p.symbol = s.symbol
            WHERE {where_sql}
            """
        ).fetchall()
    except sqlite3.OperationalError:
        target_rows = conn.execute(
            f"""
            SELECT s.symbol, s.name, s.sector, s.industry, s.price, s.market_cap, s.beta_24m,
                   s.pe_fwd, s.eps_growth_fwd, s.revenue_fwd, s.total_cash,
                   s.price_to_cf, s.debt_to_fcf, s.lt_debt_to_cap, s.yield_fwd, s.payout_ratio,
                   s.week52_low, s.week52_high, s.sma_200, s.eps_actual, s.eps_estimate, s.short_interest,
                   s.cycle_risk_level, s.durability_score, NULL AS profile_json
            FROM stocks s
            WHERE {where_sql}
            """
        ).fetchall()

    # Build consolidated share count map for dual-class tickers sharing exact company name
    shares_by_name: Dict[str, float] = {}
    try:
        all_share_rows = conn.execute(
            "SELECT name, price, market_cap FROM stocks WHERE is_benchmark = 0 AND name IS NOT NULL AND price > 0 AND market_cap > 0"
        ).fetchall()
        grouped_shares: Dict[str, List[float]] = {}
        for sr in all_share_rows:
            nm = str(sr["name"]).strip()
            if nm:
                grouped_shares.setdefault(nm, []).append(float(sr["market_cap"]) / float(sr["price"]))
        for nm, slist in grouped_shares.items():
            if len(slist) >= 2 and min(slist) > 0 and max(slist) > min(slist) * 1.10:
                shares_by_name[nm] = max(slist)
    except Exception:
        pass

    updates: List[Tuple[Any, ...]] = []
    for r in target_rows:
        sym = str(r["symbol"]).upper()
        sec_low = (r["sector"] or "").strip().lower()
        ind_low = (r["industry"] or "").strip().lower()
        narrow_cyc = _is_narrow_cyclical_industry(ind_low)

        sec_pe_vals = [v for s, v in pe_by_sec.get(sec_low, []) if s != sym]
        ind_pe_vals = [v for s, v in pe_by_ind.get(ind_low, []) if s != sym]
        sec_med_pe = _clamp(float(statistics.median(sec_pe_vals)), 10.0, 35.0) if len(sec_pe_vals) >= 3 else 20.0
        if len(ind_pe_vals) >= 4:
            ind_med = _clamp(float(statistics.median(ind_pe_vals)), 9.0, 38.0)
            eff_sec_pe = min(sec_med_pe, ind_med * 1.15) if narrow_cyc else sec_med_pe
            w_ind = 0.75 if narrow_cyc else 0.70
            peer_pe = round(_clamp(w_ind * ind_med + (1.0 - w_ind) * eff_sec_pe, 10.0, 36.0), 2)
            scope = "Industry"
            cnt = len(ind_pe_vals)
        elif len(ind_pe_vals) >= 2 and len(sec_pe_vals) >= 3:
            ind_med = _clamp(float(statistics.median(ind_pe_vals)), 9.0, 38.0)
            if narrow_cyc:
                eff_sec_pe = min(sec_med_pe, ind_med * 1.15)
                peer_pe = round(_clamp(0.75 * ind_med + 0.25 * eff_sec_pe, 8.0, 35.0), 2)
            else:
                peer_pe = round(_clamp(0.40 * ind_med + 0.60 * sec_med_pe, 10.0, 35.0), 2)
            scope = "Industry/Sector"
            cnt = len(sec_pe_vals)
        elif len(sec_pe_vals) >= 3:
            peer_pe = round(sec_med_pe, 2)
            scope = "Sector"
            cnt = len(sec_pe_vals)
        else:
            peer_pe = 20.0
            scope = "Market Default"
            cnt = 0

        sec_pcf_vals = [v for s, v in pcf_by_sec.get(sec_low, []) if s != sym]
        ind_pcf_vals = [v for s, v in pcf_by_ind.get(ind_low, []) if s != sym]
        sec_med_pcf = _clamp(float(statistics.median(sec_pcf_vals)), 7.0, 28.0) if len(sec_pcf_vals) >= 3 else 15.0
        if len(ind_pcf_vals) >= 4:
            ind_pcf_m = _clamp(float(statistics.median(ind_pcf_vals)), 7.0, 30.0)
            eff_sec_pcf = min(sec_med_pcf, ind_pcf_m * 1.15) if narrow_cyc else sec_med_pcf
            w_ind = 0.75 if narrow_cyc else 0.70
            peer_pcf = round(_clamp(w_ind * ind_pcf_m + (1.0 - w_ind) * eff_sec_pcf, 7.0, 30.0), 2)
        elif len(ind_pcf_vals) >= 2 and len(sec_pcf_vals) >= 3:
            ind_pcf_m = _clamp(float(statistics.median(ind_pcf_vals)), 7.0, 30.0)
            if narrow_cyc:
                eff_sec_pcf = min(sec_med_pcf, ind_pcf_m * 1.15)
                peer_pcf = round(_clamp(0.75 * ind_pcf_m + 0.25 * eff_sec_pcf, 6.0, 28.0), 2)
            else:
                peer_pcf = round(_clamp(0.40 * ind_pcf_m + 0.60 * sec_med_pcf, 7.0, 28.0), 2)
        else:
            peer_pcf = round(sec_med_pcf, 2)

        prof_tot_rev: Optional[float] = None
        prof_ev_ebitda: Optional[float] = None
        prof_dict: Dict[str, Any] = {}
        raw_pj = r["profile_json"]
        if raw_pj:
            try:
                pj = json.loads(raw_pj)
                if isinstance(pj, dict):
                    prof_dict = pj
                    prof_tot_rev = _safe_float(pj.get("total_revenue"))
                    prof_ev_ebitda = _safe_float(pj.get("ev_to_ebitda"))
            except Exception:
                pass

        px = _safe_float(r["price"])
        mcap = _safe_float(r["market_cap"])
        nm = str(r["name"] or "").strip()
        shares_out = shares_by_name.get(nm) or ((mcap / px) if (mcap and mcap > 0 and px and px > 0) else None)

        stock_metrics = {
            "price_to_cf": r["price_to_cf"],
            "debt_to_fcf": r["debt_to_fcf"],
            "lt_debt_to_cap": r["lt_debt_to_cap"],
            "yield_fwd": r["yield_fwd"],
            "payout_ratio": r["payout_ratio"],
            "week52_low": r["week52_low"],
            "week52_high": r["week52_high"],
            "sma_200": r["sma_200"],
            "eps_actual": r["eps_actual"],
            "eps_estimate": r["eps_estimate"],
            "short_interest": r["short_interest"],
            "revenue_fwd": r["revenue_fwd"],
            "market_cap": mcap,
            "total_cash": r["total_cash"],
            "total_revenue": prof_tot_rev,
            "ev_to_ebitda": prof_ev_ebitda,
            "shares_out": shares_out,
            "name": nm or None,
            "profile": prof_dict,
        }

        pt = _compute_price_target(
            conn=conn,
            sym=sym,
            current_price=px,
            beta=_safe_float(r["beta_24m"]),
            forward_pe=_safe_float(r["pe_fwd"]),
            eps_growth_fwd=_safe_float(r["eps_growth_fwd"]),
            sector=r["sector"],
            industry=r["industry"],
            wall_street_target=None,
            consensus={},
            cycle_val={},
            bs={},
            eco=None,
            cycle_risk_level=str(r["cycle_risk_level"] or "Moderate"),
            stock_metrics=stock_metrics,
            peer_multiples_override={
                "peer_median_pe": peer_pe,
                "peer_median_pcf": peer_pcf,
                "peer_group_scope": scope,
                "peer_count": cnt,
            },
            durability_score=(int(r["durability_score"]) if r["durability_score"] is not None else None),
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
        update_guard = (
            "WHERE symbol = ? AND COALESCE(model_pt_is_custom, 0) = 0"
            if (force_non_custom and include_upgraded)
            else "WHERE symbol = ? AND model_updated_at IS NULL AND COALESCE(model_pt_is_custom, 0) = 0"
        )
        conn.executemany(
            f"""
            UPDATE stocks
            SET model_bear_target = ?,
                model_base_target = ?,
                model_bull_target = ?,
                model_asymmetry_rr = ?
            {update_guard}
            """,
            updates,
        )
        conn.commit()
    return len(updates)
