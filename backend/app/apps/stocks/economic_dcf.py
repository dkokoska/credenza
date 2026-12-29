"""Universal 10Y Economic DCF engine with 3 accounting lenses,
deterministic qualitative Evidence Adjustments (from cached 10-Q briefs,
YoY filing diffs, earnings call briefs, analyst videos, Form 4 insiders,
AI memos, consensus velocity, and ecosystem capex), and 5Y Reverse DCF.
"""

from datetime import datetime, timedelta, timezone
import json
import sqlite3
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


def _is_valid_adr_eps(
    eps: Optional[float],
    current_price: float,
    forward_pe: Optional[float],
) -> bool:
    if eps is None or eps <= 0:
        return False
    if current_price > 0 and forward_pe is not None and forward_pe > 2.0:
        usd_fwd_eps = current_price / forward_pe
        if usd_fwd_eps > 0 and (eps > usd_fwd_eps * 2.5 or eps < usd_fwd_eps * 0.20):
            return False
    return True


def _age_decay(iso_ts: Optional[str]) -> Tuple[Optional[int], float]:
    """Return (age_days, decay_factor): 1.0 <=120d, linear 1.0->0.5 121..240d, 0.0 >240d."""
    if not iso_ts:
        return None, 0.75
    try:
        raw = str(iso_ts).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_days = max(0, (datetime.now(timezone.utc) - dt).days)
    except Exception:
        return None, 0.75

    if age_days <= 120:
        return age_days, 1.0
    if age_days <= 240:
        frac = (age_days - 120) / 120.0
        return age_days, round(1.0 - 0.5 * frac, 3)
    return age_days, 0.0


def _short_snippet(val: Any, max_len: int = 120) -> str:
    txt = str(val or "").strip().replace("\n", " ")
    if len(txt) <= max_len:
        return txt
    return txt[: max_len - 1].rstrip() + "…"


def _load_profile_from_db(conn: sqlite3.Connection, sym: str) -> Dict[str, Any]:
    try:
        row = conn.execute(
            "SELECT profile_json FROM stock_company_profiles WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if row and row[0]:
            data = json.loads(row[0])
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _load_evidence_inputs(conn: sqlite3.Connection, sym: str) -> Dict[str, Any]:
    """Read cached qualitative evidence from local SQLite only (zero network/LLM)."""
    out: Dict[str, Any] = {
        "valuation_synthesis": None,
        "filing_brief": None,
        "filing_diff": None,
        "call_brief": None,
        "memo": None,
        "insider_buys": 0,
        "insider_sells": 0,
        "video_bull": 0,
        "video_bear": 0,
        "video_count": 0,
        "video_latest_at": None,
    }

    def _read_cache(key: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        try:
            row = conn.execute(
                "SELECT payload_json, created_at FROM ai_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row and row[0]:
                payload = json.loads(row[0])
                if isinstance(payload, dict):
                    return payload, (str(row[1]) if row[1] else None)
        except Exception:
            pass
        return None, None

    vs, vs_ts = _read_cache(f"valuation_synthesis:{sym}")
    if vs:
        vs["_cached_at"] = vs.get("generated_at") or vs_ts
        out["valuation_synthesis"] = vs

    fb, fb_ts = _read_cache(f"filing_brief_latest:{sym}")
    if fb:
        fb["_cached_at"] = fb.get("generated_at") or fb.get("filing_date") or fb_ts
        out["filing_brief"] = fb

    fd, fd_ts = _read_cache(f"filing_diff_latest:{sym}")
    if fd:
        fd["_cached_at"] = fd.get("generated_at") or fd.get("current_filing_date") or fd_ts
        out["filing_diff"] = fd

    cb, cb_ts = _read_cache(f"call_brief:{sym}")
    if cb:
        cb["_cached_at"] = cb.get("generated_at") or cb_ts
        out["call_brief"] = cb

    memo, memo_ts = _read_cache(f"memo:{sym}")
    if memo:
        memo["_cached_at"] = memo.get("generated_at") or memo_ts
        out["memo"] = memo

    feed, _ = _read_cache("insider_form4_feed")
    if feed:
        txs = feed.get("transactions") or []
        out["insider_buys"] = sum(
            1 for t in txs if isinstance(t, dict) and str(t.get("symbol") or "").upper() == sym and t.get("action") == "Buy"
        )
        out["insider_sells"] = sum(
            1 for t in txs if isinstance(t, dict) and str(t.get("symbol") or "").upper() == sym and t.get("action") == "Sell"
        )

    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
        yrows = conn.execute(
            "SELECT stance, tickers_json, analyzed_at FROM youtube_analyses WHERE analyzed_at >= ? ORDER BY analyzed_at DESC",
            (cutoff,),
        ).fetchall()
        for yr in yrows:
            try:
                tlist = json.loads(yr[1] or "[]")
            except Exception:
                tlist = []
            if sym in {str(x).upper() for x in tlist}:
                st = str(yr[0] or "Neutral")
                if st == "Bullish":
                    out["video_bull"] += 1
                elif st == "Bearish":
                    out["video_bear"] += 1
                out["video_count"] += 1
                if out["video_latest_at"] is None and yr[2]:
                    out["video_latest_at"] = str(yr[2])
    except Exception:
        pass

    return out


_LENS_LABELS = {
    "reit_affo": "REIT AFFO",
    "financials_excess_return": "Financials Excess Return",
    "hypergrowth_rev_dcf": "Hypergrowth Rev DCF",
    "operating_owner_dcf": "Operating DCF",
}


def compute_pure_quant_dcf(
    *,
    current_price: float,
    sector: Optional[str],
    industry: Optional[str],
    market_cap: Optional[float],
    forward_pe: Optional[float],
    price_to_cf: Optional[float],
    eps_growth_fwd: Optional[float],
    revenue_fwd: Optional[float],
    beta: Optional[float],
    yield_fwd: Optional[float],
    payout_ratio: Optional[float],
    lt_debt_to_cap: Optional[float],
    debt_to_fcf: Optional[float],
    eps_estimate: Optional[float],
    shares_out: Optional[float],
    profile: Optional[Dict[str, Any]],
    consensus: Optional[Dict[str, Any]] = None,
    macro: Optional[Dict[str, Any]] = None,
    g0_delta: float = 0.0,
    decay_delta: float = 0.0,
    hurdle_delta: float = 0.0,
    margin_delta: float = 0.0,
    roe_delta: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """Run the 10Y Economic DCF using 1 of 3 accounting lenses (no Yahoo peer multiples)."""
    if current_price is None or current_price <= 0:
        return None

    prof = profile or {}
    cons = consensus or {}
    mac = macro or {}

    sec_l = str(sector or "").strip().lower()
    ind_l = str(industry or "").strip().lower()
    rf = float(mac.get("risk_free_rate") or 0.0425)
    credit_spread = float(mac.get("credit_spread") or 0.0)
    b = float(beta) if (beta is not None and 0.3 <= beta <= 3.0) else 1.1
    yld = _safe_float(yield_fwd) or 0.0
    mcap = _safe_float(market_cap) or 0.0
    pe = _safe_float(forward_pe)
    pcf = _safe_float(price_to_cf)
    eps_g = _safe_float(cons.get("next_year_eps_growth"))
    if eps_g is None:
        eps_g = _safe_float(eps_growth_fwd)
    rev_g = _safe_float(revenue_fwd)
    ltd = _safe_float(lt_debt_to_cap)
    d2fcf = _safe_float(debt_to_fcf)
    sh = _safe_float(shares_out)
    if (sh is None or sh <= 0) and mcap > 0 and current_price > 0:
        sh = mcap / current_price

    roe = _safe_float(prof.get("roe"))
    roa = _safe_float(prof.get("roa"))
    opm = _safe_float(prof.get("operating_margin"))
    gm = _safe_float(prof.get("gross_margin"))
    pb = _safe_float(prof.get("price_to_book"))
    tot_rev = _safe_float(prof.get("total_revenue"))
    fcf = _safe_float(prof.get("free_cashflow"))
    ev_eb = _safe_float(prof.get("ev_to_ebitda"))

    # Lens 1: REITs — AFFO 10Y DCF
    is_reit = (sec_l == "real estate") or ("reit" in ind_l)
    if is_reit:
        affo0 = 0.0
        if pcf is not None and 3.0 <= pcf <= 60.0:
            affo0 = (current_price / pcf) * 0.85
        elif fcf is not None and fcf > 0 and sh and sh > 0:
            affo0 = fcf / sh
        elif yld > 0:
            affo0 = (current_price * yld) / 0.80
        if affo0 <= 0:
            return None

        base_g0 = (rev_g if rev_g is not None else 0.03) * 0.50
        g0 = _clamp(base_g0 + g0_delta, -0.07, 0.11)
        g_term = 0.025 if g0 >= 0 else 0.015
        r_disc = _clamp(
            rf
            + _clamp(b, 0.70, 1.45) * 0.048
            + credit_spread
            + (0.015 if (g0 < -0.02 or yld > 0.065) else 0.0)
            + hurdle_delta,
            0.074,
            0.145,
        )
        decay = _clamp(0.68 + decay_delta, 0.45, 0.85)
        pv = 0.0
        cf = affo0
        for t in range(1, 11):
            gt = g_term + (g0 - g_term) * (decay ** (t - 1))
            cf *= 1.0 + gt
            pv += cf / ((1.0 + r_disc) ** t)
        spread = max(0.050, r_disc - g_term)
        tv = cf * (1.0 + g_term) / spread
        fv = max(0.5, pv + tv / ((1.0 + r_disc) ** 10))
        moat = round(_clamp(45.0 + (opm or 0.30) * 35.0, 25.0, 80.0), 1)
        exit_mult = round((1.0 + g_term) / spread, 2)
        return {
            "accounting_lens": "reit_affo",
            "lens_label": _LENS_LABELS["reit_affo"],
            "fair_value": round(fv, 2),
            "metric0": round(affo0, 4),
            "metric_label": "AFFO/sh",
            "g0": round(g0, 4),
            "g_term": round(g_term, 4),
            "consensus_g": round(_clamp(base_g0, -0.06, 0.10), 4),
            "r_disc": round(r_disc, 4),
            "decay": round(decay, 4),
            "moat_score": moat,
            "oe_conv": 1.0,
            "exit_mult_y10": exit_mult,
            "is_peak": False,
            "peak_hc": 1.0,
            "summary": f"${affo0:.2f} AFFO/sh, {g0 * 100:+.1f}%→{g_term * 100:.1f}% fade, {r_disc * 100:.1f}% hurdle, {exit_mult:.1f}x exit",
        }

    # Lens 2: Balance-Sheet Financials — 10Y Excess-Return Model
    is_fin = (
        (
            ("financial" in sec_l and not any(k in ind_l for k in ("financial data", "stock exchanges")))
            or any(k in ind_l for k in ("bank", "insurance", "mortgage", "capital markets", "asset management", "credit services"))
        )
        and pb is not None
        and 0.2 <= pb <= 6.0
    )
    if is_fin:
        assert pb is not None
        bv0 = current_price / pb
        imp_roe = (1.0 / pe * pb) if (pe is not None and pe > 2.0) else None
        if roe is not None and imp_roe is not None:
            base_roe = 0.60 * roe + 0.40 * imp_roe
        else:
            base_roe = roe if roe is not None else (imp_roe if imp_roe is not None else 0.11)
        roe0 = _clamp(base_roe + roe_delta, 0.04, 0.24)
        coe = _clamp(
            rf + _clamp(b, 0.85, 1.60) * 0.050 + credit_spread + hurdle_delta,
            0.082,
            0.145,
        )
        roe_term = min(roe0, coe + 0.035) if roe0 > coe else max(roe0, coe - 0.015)
        ret = _clamp(1.0 - (_safe_float(payout_ratio) or 0.35), 0.25, 0.65)
        decay = _clamp(0.75 + decay_delta, 0.50, 0.88)

        bv = bv0
        pv_ex = 0.0
        for t in range(1, 11):
            rt = roe_term + (roe0 - roe_term) * (decay ** (t - 1))
            ex = bv * (rt - coe)
            pv_ex += ex / ((1.0 + coe) ** t)
            bv *= 1.0 + _clamp(rt * ret, 0.01, 0.09)
        tv_ex = bv * max(0.0, roe_term - coe) / max(0.045, coe - 0.03)
        fv = max(bv0 * 0.40, bv0 + pv_ex + tv_ex / ((1.0 + coe) ** 10))
        eps0 = (current_price / pe) if (pe is not None and pe > 0) else (bv0 * roe0)
        g0 = _clamp(roe0 * ret + g0_delta, 0.01, 0.14)
        moat = round(_clamp((roe0 / 0.20) * 75.0, 25.0, 90.0), 1)
        exit_pe = round(_clamp(1.0 / max(0.055, coe - 0.03), 7.0, 18.0), 1)
        return {
            "accounting_lens": "financials_excess_return",
            "lens_label": _LENS_LABELS["financials_excess_return"],
            "fair_value": round(fv, 2),
            "metric0": round(eps0, 4),
            "metric_label": "EPS",
            "bv0": round(bv0, 2),
            "roe0": round(roe0, 4),
            "g0": round(g0, 4),
            "g_term": 0.03,
            "consensus_g": round(_clamp(base_roe * ret, 0.01, 0.12), 4),
            "r_disc": round(coe, 4),
            "decay": round(decay, 4),
            "moat_score": moat,
            "oe_conv": 1.0,
            "exit_mult_y10": exit_pe,
            "is_peak": False,
            "peak_hc": 1.0,
            "summary": f"${bv0:.2f} BV/sh, {roe0 * 100:.1f}%→{roe_term * 100:.1f}% ROE vs {coe * 100:.1f}% CoE",
        }

    # Resolve validated forward EPS & revenue per share
    next_eps = _safe_float(cons.get("next_year_eps"))
    if not _is_valid_adr_eps(next_eps, current_price, pe):
        next_eps = None
    eps_est_clean = _safe_float(eps_estimate)
    if not _is_valid_adr_eps(eps_est_clean, current_price, pe):
        eps_est_clean = None
    fwd_eps_cand: Optional[float] = (
        next_eps
        if (next_eps is not None and next_eps > 0)
        else (
            (current_price / pe)
            if (pe is not None and pe > 0)
            else eps_est_clean
        )
    )
    rev_ps = (tot_rev / sh) if (tot_rev is not None and tot_rev > 0 and sh and sh > 0) else None

    # Lens 3a: Pre-Profit / Minimal-Earnings Hypergrowth Revenue-to-Margin 10Y DCF
    is_preprofit_hyper = (
        rev_ps is not None
        and rev_ps > 0
        and rev_g is not None
        and rev_g >= 0.35
        and (pe is None or pe <= 0 or (fwd_eps_cand is not None and fwd_eps_cand > 0 and (fwd_eps_cand / current_price) < 0.012))
    )
    if is_preprofit_hyper:
        assert rev_ps is not None and rev_g is not None
        g_r0 = _clamp(rev_g + g0_delta, 0.35, 1.75)
        g_term = 0.035
        cur_opm = _clamp(opm if opm is not None else -0.10, -0.25, 0.15)
        target_opm = _clamp(max(0.25, (gm or 0.55) * 0.45) + margin_delta, 0.18, 0.34)
        r_disc = _clamp(
            rf + _clamp(b, 1.15, 1.65) * 0.048 + credit_spread + 0.005 + hurdle_delta,
            0.092,
            0.145,
        )
        decay = _clamp(0.62 + decay_delta, 0.45, 0.78)
        rev = rev_ps
        pv = 0.0
        fcf_last = 0.0
        for t in range(1, 11):
            gt = g_term + (g_r0 - g_term) * (decay ** (t - 1))
            rev *= 1.0 + gt
            ramp = min(1.0, t / 5.5)
            opm_t = cur_opm + (target_opm - cur_opm) * ramp
            fcf_t = rev * opm_t * 0.79 * 0.88
            fcf_last = fcf_t
            pv += fcf_t / ((1.0 + r_disc) ** t)
        spread = max(0.055, r_disc - g_term)
        tv = max(0.0, fcf_last) * (1.0 + g_term) / spread
        fv = max(1.0, pv + tv / ((1.0 + r_disc) ** 10))
        exit_ev_s = round(target_opm * 0.79 * 0.88 * (1.0 + g_term) / spread, 2)
        return {
            "accounting_lens": "hypergrowth_rev_dcf",
            "lens_label": _LENS_LABELS["hypergrowth_rev_dcf"],
            "fair_value": round(fv, 2),
            "metric0": round(rev_ps, 4),
            "metric_label": "Rev/sh",
            "target_opm": round(target_opm, 4),
            "g0": round(g_r0, 4),
            "g_term": round(g_term, 4),
            "consensus_g": round(_clamp(rev_g, 0.0, 1.50), 4),
            "r_disc": round(r_disc, 4),
            "decay": round(decay, 4),
            "moat_score": round(_clamp(50.0 + (gm or 0.55) * 40.0, 35.0, 85.0), 1),
            "oe_conv": round(target_opm * 0.79 * 0.88, 4),
            "exit_mult_y10": exit_ev_s,
            "is_peak": False,
            "peak_hc": 1.0,
            "summary": f"${rev_ps:.2f} Rev/sh ({g_r0 * 100:.0f}%→{g_term * 100:.1f}% fade) → {target_opm * 100:.0f}% OpM, {r_disc * 100:.1f}% hurdle",
        }

    # Lens 3b: Operating Business — 10Y Owner-Earnings Economic DCF
    if fwd_eps_cand is None or fwd_eps_cand <= 0:
        return None

    is_comm = (
        sec_l in ("energy", "basic materials")
        or any(k in ind_l for k in ("oil", "gas", "steel", "mining", "metal", "airline", "auto manufacturers", "refining", "coal", "chemicals"))
    )
    is_fin_fallback = (
        ("financial" in sec_l and not any(k in ind_l for k in ("financial data", "stock exchanges")))
        or any(k in ind_l for k in ("bank", "insurance", "mortgage", "capital markets", "asset management"))
    )
    is_hw_semi = any(k in ind_l for k in ("semiconductor", "computer hardware"))
    is_auto = "auto manufacturers" in ind_l

    is_peak = (
        (pe is not None and 0.0 < pe < 6.5 and (is_comm or (eps_g is not None and eps_g > 0.80) or pe < 4.5))
        or (is_hw_semi and pe is not None and 0.0 < pe < 5.5)
    )
    peak_hc = 1.0
    if is_peak and pe is not None:
        if pe < 4.5:
            peak_hc = _clamp(0.22 + 0.06 * pe, 0.28, 0.45)
        else:
            peak_hc = _clamp(0.50 + 0.045 * pe, 0.60, 0.82)
    eff_eps = fwd_eps_cand * peak_hc

    # Economic moat score (0..100) from ROA, ROE, OpM, GM
    s_roa = _clamp(((roa if roa is not None else 0.06) / 0.18) * 100.0, 0.0, 100.0)
    s_roe = _clamp(((roe if roe is not None else 0.12) / 0.30) * 100.0, 0.0, 100.0)
    s_opm = _clamp(((opm if opm is not None else 0.12) / 0.30) * 100.0, 0.0, 100.0)
    s_gm = _clamp(((gm if gm is not None else 0.30) / 0.65) * 100.0, 0.0, 100.0)
    moat = 0.30 * s_roa + 0.25 * s_roe + 0.25 * s_opm + 0.20 * s_gm
    if is_peak or is_comm or is_fin_fallback:
        moat = min(moat, 45.0)
    if is_auto and pe is not None and pe < 18.0:
        moat = min(moat, 30.0)

    # Sustainable starting growth with scale cap (law of large numbers)
    scale_g_cap = 0.16 if mcap >= 500e9 else (0.20 if mcap >= 100e9 else 0.24)
    is_low_reb = (
        pe is not None
        and 0.0 < pe < 15.0
        and eps_g is not None
        and eps_g > 0.30
        and ((ev_eb is not None and ev_eb < 9.5) or (rev_g is not None and rev_g < 0.25))
    )
    if is_peak:
        base_g0 = _clamp((rev_g if rev_g is not None else 0.04) * 0.20, 0.0, 0.06)
    elif is_comm or is_fin_fallback or is_low_reb:
        base_g0 = _clamp(
            0.30 * _clamp(eps_g if eps_g is not None else 0.05, -0.05, 0.10)
            + 0.70 * _clamp(rev_g if rev_g is not None else 0.05, -0.05, 0.10),
            -0.04,
            0.08,
        )
    elif eps_g is not None and rev_g is not None:
        # Guard against one-time GAAP EPS comps (NOL tax releases, unrealized gains, M&A
        # amortization) where headline eps_g is negative even though the business is
        # profitable and growing top-line revenue cleanly.
        if (
            (eps_g < 0.0 and rev_g >= 0.10 and (opm or 0.0) >= 0.12)
            or (eps_g <= -0.35 and rev_g >= 0.06 and (opm or 0.0) >= 0.08)
        ):
            base_g0 = _clamp(0.80 * rev_g, 0.04, scale_g_cap)
        else:
            base_g0 = _clamp(
                0.50 * _clamp(eps_g, -0.08, 0.28) + 0.50 * _clamp(rev_g, -0.05, 0.28),
                -0.06,
                scale_g_cap,
            )
    elif eps_g is not None:
        base_g0 = _clamp(eps_g, -0.06, scale_g_cap)
    elif rev_g is not None:
        base_g0 = _clamp(rev_g, -0.04, scale_g_cap)
    else:
        base_g0 = 0.06

    g0 = _clamp(base_g0 + g0_delta, -0.08, scale_g_cap + 0.05)
    decay = _clamp((0.50 if is_peak else 0.62 + (moat / 100.0) * 0.16) + decay_delta, 0.42, 0.84)
    g_term = 0.025 + (moat / 100.0) * 0.008
    est_roic = _clamp((roa * 1.6) if (roa is not None and roa > 0) else 0.12, 0.07, 0.35)
    if is_peak or is_comm:
        est_roic = min(est_roic, 0.12)
    oe_conv = _clamp(0.76 + (moat / 100.0) * 0.14 + margin_delta * 0.5, 0.70, 0.94)
    term_reinv_keep = _clamp(1.0 - (g_term / est_roic), 0.62, 0.90)

    # Quality-calibrated dynamic hurdle rate
    if (d2fcf is not None and d2fcf > 6.0) or (ltd is not None and ltd > 0.65):
        lev_spread = 0.010
    elif (d2fcf is not None and d2fcf > 3.5) or (ltd is not None and ltd > 0.45):
        lev_spread = 0.005
    elif d2fcf is not None and d2fcf <= 1.0 and (ltd is None or ltd <= 0.20):
        lev_spread = -0.0025
    else:
        lev_spread = 0.0

    if moat >= 75.0 and (ltd is None or ltd <= 0.45):
        qual_disc = -0.0040
    elif moat >= 60.0:
        qual_disc = -0.0020
    else:
        qual_disc = 0.0

    if (
        mcap >= 500e9
        and (ltd is None or ltd <= 0.45)
        and not is_peak
        and not is_comm
        and not is_hw_semi
        and moat >= 55.0
    ):
        beta_upper = 1.25
    else:
        beta_upper = 1.85

    r_disc = _clamp(
        rf
        + _clamp(b, 0.80, beta_upper) * 0.050
        + credit_spread
        + lev_spread
        + qual_disc
        + (0.012 if is_peak else 0.0)
        + hurdle_delta,
        0.082,
        0.155,
    )

    pv = 0.0
    eps_t = eff_eps
    for t in range(1, 11):
        gt = g_term + (g0 - g_term) * (decay ** (t - 1))
        eps_t *= 1.0 + gt
        pv += (eps_t * oe_conv) / ((1.0 + r_disc) ** t)
    spread = max(0.054, r_disc - g_term)
    tv_cf = eps_t * term_reinv_keep * (1.0 + g_term)
    tv = tv_cf / spread
    fv = max(0.5, pv + tv / ((1.0 + r_disc) ** 10))
    exit_mult = round(term_reinv_keep * (1.0 + g_term) / spread, 2)
    peak_note = f" (peak-cycle {peak_hc:.2f}x EPS)" if is_peak else ""
    return {
        "accounting_lens": "operating_owner_dcf",
        "lens_label": _LENS_LABELS["operating_owner_dcf"],
        "fair_value": round(fv, 2),
        "metric0": round(eff_eps, 4),
        "metric_label": "EPS",
        "g0": round(g0, 4),
        "g_term": round(g_term, 4),
        "consensus_g": round(_clamp(base_g0, -0.08, 0.30), 4),
        "r_disc": round(r_disc, 4),
        "decay": round(decay, 4),
        "moat_score": round(moat, 1),
        "oe_conv": round(oe_conv, 4),
        "exit_mult_y10": exit_mult,
        "is_peak": is_peak,
        "peak_hc": round(peak_hc, 4),
        "summary": f"${eff_eps:.2f} EPS{peak_note}, {g0 * 100:+.1f}%→{g_term * 100:.1f}% fade (moat {moat:.0f}), {r_disc * 100:.1f}% hurdle, {exit_mult:.1f}x exit",
    }


def _valuation_signals_to_deltas(vs: Dict[str, Any], dec: float) -> Tuple[float, float, float, float]:
    """Map structured valuation_signals JSON into (g0_d, dec_d, r_d, m_d)."""
    g0_d = 0.0
    dec_d = 0.0
    r_d = 0.0
    m_d = 0.0
    md = str(vs.get("margin_durability") or "").lower()
    if md == "expanding_structural":
        m_d += 0.018 * dec
        dec_d += 0.025 * dec
    elif md == "cyclical_peak":
        m_d -= 0.015 * dec
        dec_d -= 0.03 * dec
        r_d += 0.003 * dec
    elif md == "compressing":
        m_d -= 0.018 * dec
        r_d += 0.0025 * dec

    mt = str(vs.get("moat_trend") or "").lower()
    if mt == "widening":
        dec_d += 0.03 * dec
        r_d -= 0.002 * dec
    elif mt == "eroding":
        dec_d -= 0.035 * dec
        r_d += 0.0035 * dec

    gc = str(vs.get("growth_confidence") or "").lower()
    if gc == "accelerating":
        g0_d += 0.018 * dec
    elif gc == "decelerating":
        g0_d -= 0.018 * dec

    sm = str(vs.get("segment_mix_shift") or "").lower()
    if sm == "positive":
        m_d += 0.01 * dec
        g0_d += 0.005 * dec
    elif sm == "negative":
        m_d -= 0.01 * dec
        g0_d -= 0.005 * dec

    return g0_d, dec_d, r_d, m_d


def _collect_evidence_levers(
    evidence: Dict[str, Any],
    consensus: Optional[Dict[str, Any]],
    eco: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Build ordered list of qualitative DCF lever nudges from cached data."""
    items: List[Dict[str, Any]] = []
    cons = consensus or {}

    # 0. Precedence: On-Demand AI Valuation Synthesis replaces raw text parsing
    ai_syn = evidence.get("valuation_synthesis")
    syn_active = False
    if isinstance(ai_syn, dict):
        age_d, dec = _age_decay(ai_syn.get("_cached_at"))
        if dec > 0:
            syn_active = True
            g0_d = _clamp(float(ai_syn.get("g0_delta_pct") or 0.0) / 100.0, -0.06, 0.06) * dec
            dec_d = _clamp(float(ai_syn.get("decay_delta") or 0.0), -0.10, 0.10) * dec
            r_d = _clamp(float(ai_syn.get("hurdle_delta_bps") or 0.0) / 10000.0, -0.010, 0.015) * dec
            m_d = _clamp(float(ai_syn.get("margin_delta_pct") or 0.0) / 100.0, -0.05, 0.05) * dec
            if any(abs(v) > 1e-6 for v in (g0_d, dec_d, r_d, m_d)):
                items.append({
                    "id": "ai_synthesis",
                    "source": "AI Synthesis",
                    "sentiment": "positive" if (g0_d + m_d * 0.5 - r_d * 4.0) >= 0 else "negative",
                    "age_days": age_d,
                    "decay": dec,
                    "g0_delta": g0_d,
                    "decay_delta": dec_d,
                    "hurdle_delta": r_d,
                    "margin_delta": m_d,
                    "roe_delta": g0_d * 0.6,
                    "detail": _short_snippet(ai_syn.get("summary") or "On-demand AI valuation synthesis."),
                })

    # 1. 10-Q / 10-K Filing Brief (skipped when AI Synthesis is active)
    fb = evidence.get("filing_brief") if not syn_active else None
    if isinstance(fb, dict):
        age_d, dec = _age_decay(fb.get("_cached_at"))
        if dec > 0:
            vs = fb.get("valuation_signals")
            if isinstance(vs, dict) and any(vs.get(k) for k in ("margin_durability", "moat_trend", "growth_confidence", "segment_mix_shift")):
                g0_d, dec_d, r_d, m_d = _valuation_signals_to_deltas(vs, dec)
                detail = _short_snippet(vs.get("rationale") or fb.get("headline") or f"Tone: {fb.get('tone')}")
            else:
                tone = str(fb.get("tone") or "").lower()
                segs = " ".join(str(x) for x in (fb.get("segment_highlights") or [])).lower()
                guid = " ".join(str(x) for x in (fb.get("guidance_updates") or [])).lower()
                g0_d = 0.0
                dec_d = 0.0
                r_d = 0.0
                m_d = 0.0
                if any(w in tone for w in ("bullish", "constructive", "positive", "strong")):
                    g0_d += 0.015 * dec
                    dec_d += 0.03 * dec
                    r_d -= 0.0025 * dec
                elif any(w in tone for w in ("bearish", "cautious", "negative", "weak")):
                    g0_d -= 0.015 * dec
                    dec_d -= 0.03 * dec
                    r_d += 0.0035 * dec
                tailwind_hits = any(w in (segs + " " + guid) for w in ("backlog", "cloud", "ai ", "accelerating", "raised guidance", "record"))
                if tailwind_hits:
                    m_d += 0.015 * dec
                    dec_d += 0.02 * dec
                detail = _short_snippet(fb.get("headline") or (fb.get("segment_highlights") or [""])[0] or f"Tone: {fb.get('tone')}")
            if any(abs(v) > 1e-6 for v in (g0_d, dec_d, r_d, m_d)):
                items.append({
                    "id": "filing_brief",
                    "source": "10-Q Brief",
                    "sentiment": "positive" if (g0_d > 0 or r_d < 0 or m_d > 0) else "negative",
                    "age_days": age_d,
                    "decay": dec,
                    "g0_delta": g0_d,
                    "decay_delta": dec_d,
                    "hurdle_delta": r_d,
                    "margin_delta": m_d,
                    "roe_delta": g0_d * 0.6,
                    "detail": detail,
                })

    # 2. YoY 10-Q/K Filing Diff (skipped when AI Synthesis is active)
    fd = evidence.get("filing_diff") if not syn_active else None
    if isinstance(fd, dict):
        age_d, dec = _age_decay(fd.get("_cached_at"))
        if dec > 0:
            drift = str(fd.get("risk_drift") or "").lower()
            shifts_txt = " ".join(
                str(x) for x in ((fd.get("demand_and_backlog_shifts") or []) + (fd.get("margin_and_pricing_shifts") or []))
            ).lower()
            g0_d = 0.0
            dec_d = 0.0
            r_d = 0.0
            m_d = 0.0
            if "escalat" in drift:
                r_d += 0.0085 * dec
                dec_d -= 0.02 * dec
            elif "improv" in drift or "eas" in drift:
                r_d -= 0.0035 * dec
                dec_d += 0.02 * dec
            if any(w in shifts_txt for w in ("backlog", "pricing power", "strong demand", "accelerating", "expansion")):
                g0_d += 0.010 * dec
                m_d += 0.010 * dec
            if any(abs(v) > 1e-6 for v in (g0_d, dec_d, r_d, m_d)):
                detail = _short_snippet(f"Risk drift: {fd.get('risk_drift') or 'Mixed'}. {fd.get('headline') or ''}")
                items.append({
                    "id": "filing_diff",
                    "source": "10-Q Diff",
                    "sentiment": "negative" if r_d > 0.002 else "positive",
                    "age_days": age_d,
                    "decay": dec,
                    "g0_delta": g0_d,
                    "decay_delta": dec_d,
                    "hurdle_delta": r_d,
                    "margin_delta": m_d,
                    "roe_delta": -r_d * 0.4,
                    "detail": detail,
                })

    # 3. Earnings Call Brief (skipped when AI Synthesis is active)
    cb = evidence.get("call_brief") if not syn_active else None
    if isinstance(cb, dict):
        age_d, dec = _age_decay(cb.get("_cached_at"))
        if dec > 0:
            vs = cb.get("valuation_signals")
            if isinstance(vs, dict) and any(vs.get(k) for k in ("margin_durability", "moat_trend", "growth_confidence", "segment_mix_shift")):
                g0_d, dec_d, r_d, _ = _valuation_signals_to_deltas(vs, dec)
                detail = _short_snippet(vs.get("rationale") or (cb.get("guidance_highlights") or [cb.get("headline") or ""])[0])
            else:
                tone = str(cb.get("management_tone") or "").lower()
                bull_n = len(cb.get("bullish_signals") or [])
                red_n = len(cb.get("red_flags") or [])
                g0_d = 0.0
                dec_d = 0.0
                r_d = 0.0
                if any(w in tone for w in ("confident", "bullish", "constructive", "optimistic")):
                    g0_d += 0.012 * dec
                    dec_d += 0.02 * dec
                    r_d -= 0.0020 * dec
                elif any(w in tone for w in ("cautious", "defensive", "bearish", "concerned")):
                    g0_d -= 0.012 * dec
                    dec_d -= 0.02 * dec
                    r_d += 0.0025 * dec
                if bull_n >= red_n + 2:
                    g0_d += 0.004 * dec
                elif red_n >= bull_n + 2:
                    g0_d -= 0.004 * dec
                guid_list = cb.get("guidance_highlights") or []
                detail = _short_snippet(guid_list[0] if guid_list else (cb.get("headline") or f"Tone: {cb.get('management_tone')}"))
            if any(abs(v) > 1e-6 for v in (g0_d, dec_d, r_d)):
                items.append({
                    "id": "call_brief",
                    "source": "Earnings Call",
                    "sentiment": "positive" if (g0_d > 0 or r_d < 0) else "negative",
                    "age_days": age_d,
                    "decay": dec,
                    "g0_delta": g0_d,
                    "decay_delta": dec_d,
                    "hurdle_delta": r_d,
                    "margin_delta": 0.0,
                    "roe_delta": g0_d * 0.5,
                    "detail": detail,
                })

    # 4. Analyst Videos (60d) (skipped when AI Synthesis is active)
    vb = int(evidence.get("video_bull") or 0) if not syn_active else 0
    vr = int(evidence.get("video_bear") or 0) if not syn_active else 0
    if vb != vr and (vb + vr) >= 1:
        age_d, dec = _age_decay(evidence.get("video_latest_at"))
        if dec > 0:
            if vb > vr:
                g0_d, r_d = 0.005 * dec, -0.0020 * dec
                sent = "positive"
                detail = f"{vb} bullish vs {vr} bearish analyst video(s) (60d)"
            else:
                g0_d, r_d = -0.005 * dec, 0.0025 * dec
                sent = "negative"
                detail = f"{vr} bearish vs {vb} bullish analyst video(s) (60d)"
            items.append({
                "id": "youtube_videos",
                "source": "Videos",
                "sentiment": sent,
                "age_days": age_d,
                "decay": dec,
                "g0_delta": g0_d,
                "decay_delta": 0.0,
                "hurdle_delta": r_d,
                "margin_delta": 0.0,
                "roe_delta": g0_d * 0.4,
                "detail": detail,
            })

    # 5. SEC Form 4 Insiders
    buys = int(evidence.get("insider_buys") or 0)
    sells = int(evidence.get("insider_sells") or 0)
    if buys >= 2 and buys > sells:
        items.append({
            "id": "form4_insiders",
            "source": "Form 4",
            "sentiment": "positive",
            "age_days": None,
            "decay": 1.0,
            "g0_delta": 0.0,
            "decay_delta": 0.0,
            "hurdle_delta": -0.0025,
            "margin_delta": 0.0,
            "roe_delta": 0.002,
            "detail": f"Insider cluster buying ({buys} buys vs {sells} sells)",
        })
    elif sells >= 3 and buys == 0:
        items.append({
            "id": "form4_insiders",
            "source": "Form 4",
            "sentiment": "negative",
            "age_days": None,
            "decay": 1.0,
            "g0_delta": 0.0,
            "decay_delta": 0.0,
            "hurdle_delta": 0.0020,
            "margin_delta": 0.0,
            "roe_delta": -0.001,
            "detail": f"Concentrated insider selling ({sells} Form 4 sales, 0 buys)",
        })

    # 6. Cached AI Investment Memo (skipped when AI Synthesis is active)
    memo = evidence.get("memo") if not syn_active else None
    if isinstance(memo, dict):
        age_d, dec = _age_decay(memo.get("_cached_at"))
        verdict = str(memo.get("verdict") or "")
        if dec > 0 and verdict in ("Strong Buy", "Buy", "Avoid", "Caution", "Trim / Avoid"):
            if verdict in ("Strong Buy", "Buy"):
                g0_d, r_d, sent = 0.010 * dec, -0.0020 * dec, "positive"
            else:
                g0_d, r_d, sent = -0.010 * dec, 0.0030 * dec, "negative"
            items.append({
                "id": "ai_memo",
                "source": "AI Memo",
                "sentiment": sent,
                "age_days": age_d,
                "decay": dec,
                "g0_delta": g0_d,
                "decay_delta": 0.0,
                "hurdle_delta": r_d,
                "margin_delta": 0.0,
                "roe_delta": g0_d * 0.5,
                "detail": f"Cached AI Investment Memo verdict: {verdict}",
            })

    # 7. Consensus Revision Velocity
    rev_90_1y = _safe_float(cons.get("next_year_rev_90d_pct"))
    rev_90_0y = _safe_float(cons.get("eps_rev_90d_pct"))
    rev_vel = rev_90_1y if rev_90_1y is not None else rev_90_0y
    rev_trend = str(cons.get("revision_trend") or "")
    if rev_vel is not None and abs(rev_vel) >= 0.02:
        g0_d = _clamp(rev_vel * 0.25, -0.020, 0.020)
        r_d = -0.0015 if rev_vel > 0 else 0.0020
        items.append({
            "id": "consensus_rev",
            "source": "Revisions",
            "sentiment": "positive" if rev_vel > 0 else "negative",
            "age_days": 0,
            "decay": 1.0,
            "g0_delta": g0_d,
            "decay_delta": 0.0,
            "hurdle_delta": r_d,
            "margin_delta": 0.0,
            "roe_delta": g0_d * 0.4,
            "detail": f"90d consensus EPS revisions {rev_vel * 100:+.1f}%",
        })
    elif rev_trend in ("Upgrading", "Cutting"):
        g0_d = 0.010 if rev_trend == "Upgrading" else -0.010
        r_d = -0.0015 if rev_trend == "Upgrading" else 0.0020
        items.append({
            "id": "consensus_rev",
            "source": "Revisions",
            "sentiment": "positive" if rev_trend == "Upgrading" else "negative",
            "age_days": 0,
            "decay": 1.0,
            "g0_delta": g0_d,
            "decay_delta": 0.0,
            "hurdle_delta": r_d,
            "margin_delta": 0.0,
            "roe_delta": g0_d * 0.4,
            "detail": f"Consensus estimate trend: {rev_trend}",
        })

    # 8. Ecosystem Capex Symmetry
    eco_sig = (eco or {}).get("signal")
    if eco_sig in ("Accelerating", "Contracting", "Elevated / Watch Peak"):
        if eco_sig == "Accelerating":
            g0_d, r_d, sent = 0.010, -0.0020, "positive"
        elif eco_sig == "Contracting":
            g0_d, r_d, sent = -0.012, 0.0025, "negative"
        else:
            g0_d, r_d, sent = -0.005, 0.0010, "negative"
        items.append({
            "id": "eco_capex",
            "source": "Capex Cycle",
            "sentiment": sent,
            "age_days": 0,
            "decay": 1.0,
            "g0_delta": g0_d,
            "decay_delta": 0.0,
            "hurdle_delta": r_d,
            "margin_delta": 0.0,
            "roe_delta": 0.0,
            "detail": f"Customer ecosystem capex: {eco_sig}",
        })

    return items


def _format_lever_summary(item: Dict[str, Any]) -> str:
    parts: List[str] = []
    if abs(item["g0_delta"]) >= 0.001:
        parts.append(f"g {item['g0_delta'] * 100:+.1f}pp")
    if abs(item["decay_delta"]) >= 0.005:
        parts.append(f"fade {item['decay_delta']:+.2f}")
    if abs(item["margin_delta"]) >= 0.002:
        parts.append(f"margin {item['margin_delta'] * 100:+.1f}pp")
    if abs(item["hurdle_delta"]) >= 0.0005:
        parts.append(f"r {item['hurdle_delta'] * 10000:+.0f}bps")
    return " · ".join(parts) if parts else "minor nudge"


def compute_reverse_dcf_5y(
    *,
    current_price: float,
    quant: Dict[str, Any],
    final_fair_value: float,
    forward_pe: Optional[float],
) -> Dict[str, Any]:
    """Solve 5Y Reverse DCF for Implied 5Y Growth Rate AND Implied Year-5 Exit Multiple."""
    metric0 = float(quant.get("metric0") or 0.0)
    oe_conv = float(quant.get("oe_conv") or 0.85)
    r_disc = float(quant.get("r_disc") or 0.10)
    lens = str(quant.get("accounting_lens") or "operating_owner_dcf")
    cons_g = float(quant.get("consensus_g") or 0.08)

    if current_price <= 0 or metric0 <= 0:
        return {
            "implied_5y_growth_pct": None,
            "implied_exit_multiple": None,
            "assumed_exit_multiple": None,
            "consensus_5y_growth_pct": round(cons_g * 100.0, 1),
            "metric_label": str(quant.get("metric_label") or "EPS"),
            "market_bar_label": "Fair Bar",
            "summary": "Insufficient base cash flow to solve 5Y Reverse DCF.",
        }

    # Benchmark Year-5 exit multiple anchored to the stock's own economic terminal multiple
    # (converted to P/Rev for hypergrowth_rev_dcf so units match metric0)
    assumed_exit = float(quant.get("exit_mult_y10") or 15.0)
    if lens == "hypergrowth_rev_dcf":
        # metric0 is Rev/sh; exit_mult_y10 is already EV/Sales equivalent at mature margin
        assumed_exit = _clamp(assumed_exit, 2.0, 14.0)
    else:
        assumed_exit = _clamp(assumed_exit, 6.0, 32.0)

    def _pv_5y(g: float, exit_m: float) -> float:
        m = metric0
        pv = 0.0
        for t in range(1, 6):
            m *= 1.0 + g
            pv += (m * oe_conv) / ((1.0 + r_disc) ** t)
        pv_tv = (m * exit_m) / ((1.0 + r_disc) ** 5)
        return pv + pv_tv

    # Binary search implied 5Y annualized growth rate in [-0.35, +1.50]
    lo, hi = -0.35, 1.50
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if _pv_5y(mid, assumed_exit) < current_price:
            lo = mid
        else:
            hi = mid
    implied_g = 0.5 * (lo + hi)

    # Solve exact Year-5 exit multiple implied if the company grows at consensus_g
    cons_g_clamped = _clamp(cons_g, -0.25, 0.80)
    m_c = metric0
    pv_cf_c = 0.0
    for t in range(1, 6):
        m_c *= 1.0 + cons_g_clamped
        pv_cf_c += (m_c * oe_conv) / ((1.0 + r_disc) ** t)
    disc5 = (1.0 + r_disc) ** 5
    if m_c > 0:
        raw_exit_m = ((current_price - pv_cf_c) * disc5) / m_c
        implied_exit_m = round(_clamp(raw_exit_m, 0.5, 250.0), 1)
    else:
        implied_exit_m = None

    # Market Bar label
    if (
        (forward_pe is not None and forward_pe >= 70.0 and final_fair_value < current_price * 0.40)
        or (implied_g >= 0.40 and cons_g < 0.20)
    ):
        bar = "Optionality Bet"
    elif implied_g <= cons_g - 0.03 and final_fair_value >= current_price * 1.05:
        bar = "Underpriced Bar"
    elif implied_g >= cons_g + 0.04 or final_fair_value <= current_price * 0.85:
        bar = "Rich Bar"
    else:
        bar = "Fair Bar"

    unit = "EV/S" if lens == "hypergrowth_rev_dcf" else "x"
    m_lbl = str(quant.get("metric_label") or "EPS")
    if implied_exit_m is not None:
        summary = (
            f"Market prices in {implied_g * 100:+.1f}%/yr 5Y {m_lbl} growth ({assumed_exit:.1f}{unit} exit), "
            f"or {implied_exit_m:.1f}{unit} exit at {cons_g_clamped * 100:+.1f}%/yr consensus."
        )
    else:
        summary = f"Market prices in {implied_g * 100:+.1f}%/yr 5Y {m_lbl} growth ({assumed_exit:.1f}{unit} exit)."

    return {
        "implied_5y_growth_pct": round(implied_g * 100.0, 1),
        "implied_exit_multiple": implied_exit_m,
        "assumed_exit_multiple": round(assumed_exit, 1),
        "consensus_5y_growth_pct": round(cons_g_clamped * 100.0, 1),
        "metric_label": m_lbl,
        "exit_unit": unit,
        "market_bar_label": bar,
        "summary": summary,
    }


def compute_economic_valuation(
    *,
    conn: sqlite3.Connection,
    sym: str,
    current_price: float,
    sector: Optional[str],
    industry: Optional[str],
    market_cap: Optional[float],
    forward_pe: Optional[float],
    price_to_cf: Optional[float],
    eps_growth_fwd: Optional[float],
    revenue_fwd: Optional[float],
    beta: Optional[float],
    yield_fwd: Optional[float],
    payout_ratio: Optional[float],
    lt_debt_to_cap: Optional[float],
    debt_to_fcf: Optional[float],
    eps_estimate: Optional[float],
    shares_out: Optional[float],
    profile: Optional[Dict[str, Any]],
    consensus: Optional[Dict[str, Any]] = None,
    eco: Optional[Dict[str, Any]] = None,
    macro: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Compute Pure Quant 10Y DCF -> Evidence Adjustments (±40% cap) -> Fair Value + 5Y Reverse DCF."""
    prof = profile if isinstance(profile, dict) and profile else _load_profile_from_db(conn, sym)
    base_kwargs = dict(
        current_price=current_price,
        sector=sector,
        industry=industry,
        market_cap=market_cap,
        forward_pe=forward_pe,
        price_to_cf=price_to_cf,
        eps_growth_fwd=eps_growth_fwd,
        revenue_fwd=revenue_fwd,
        beta=beta,
        yield_fwd=yield_fwd,
        payout_ratio=payout_ratio,
        lt_debt_to_cap=lt_debt_to_cap,
        debt_to_fcf=debt_to_fcf,
        eps_estimate=eps_estimate,
        shares_out=shares_out,
        profile=prof,
        consensus=consensus,
        macro=macro,
    )

    pure_quant = compute_pure_quant_dcf(**base_kwargs)
    if pure_quant is None:
        return None

    pure_fv = float(pure_quant["fair_value"])
    evidence = _load_evidence_inputs(conn, sym)
    lever_items = _collect_evidence_levers(evidence, consensus, eco)

    # Apply evidence levers sequentially to measure exact incremental DCF dollar delta per item
    cum_g0 = 0.0
    cum_dec = 0.0
    cum_r = 0.0
    cum_m = 0.0
    cum_roe = 0.0
    prev_fv = pure_fv
    adj_rows: List[Dict[str, Any]] = []

    for item in lever_items:
        cum_g0 += float(item["g0_delta"])
        cum_dec += float(item["decay_delta"])
        cum_r += float(item["hurdle_delta"])
        cum_m += float(item["margin_delta"])
        cum_roe += float(item["roe_delta"])
        step_res = compute_pure_quant_dcf(
            **base_kwargs,
            g0_delta=cum_g0,
            decay_delta=cum_dec,
            hurdle_delta=cum_r,
            margin_delta=cum_m,
            roe_delta=cum_roe,
        )
        if step_res is None:
            continue
        step_fv = float(step_res["fair_value"])
        delta_usd = round(step_fv - prev_fv, 2)
        prev_fv = step_fv
        if abs(delta_usd) < 0.01:
            continue
        adj_rows.append({
            "id": item["id"],
            "source": item["source"],
            "sentiment": item["sentiment"],
            "delta_usd": delta_usd,
            "lever_summary": _format_lever_summary(item),
            "detail": item["detail"],
            "age_days": item["age_days"],
            "decay": item["decay"],
        })

    # Reconcile cumulative adjustment with hard ±40% cap
    raw_delta = prev_fv - pure_fv
    max_delta = pure_fv * 0.40
    capped_delta = _clamp(raw_delta, -max_delta, max_delta)
    final_fv = round(max(0.5, pure_fv + capped_delta), 2)
    actual_delta = round(final_fv - pure_fv, 2)

    if adj_rows:
        sum_rows = sum(r["delta_usd"] for r in adj_rows)
        if abs(raw_delta) > max_delta + 1e-6 and abs(sum_rows) > 1e-6:
            scale = actual_delta / sum_rows
            for r in adj_rows:
                r["delta_usd"] = round(r["delta_usd"] * scale, 2)
        # Reconcile rounding penny onto largest absolute adjustment
        drift = round(actual_delta - sum(r["delta_usd"] for r in adj_rows), 2)
        if abs(drift) > 0:
            biggest = max(adj_rows, key=lambda x: abs(x["delta_usd"]))
            biggest["delta_usd"] = round(biggest["delta_usd"] + drift, 2)

    eff_res = compute_pure_quant_dcf(
        **base_kwargs,
        g0_delta=cum_g0,
        decay_delta=cum_dec,
        hurdle_delta=cum_r,
        margin_delta=cum_m,
        roe_delta=cum_roe,
    ) or pure_quant

    ev_delta_pct = round((actual_delta / pure_fv), 4) if pure_fv > 0 else 0.0
    reverse_dcf = compute_reverse_dcf_5y(
        current_price=current_price,
        quant=eff_res,
        final_fair_value=final_fv,
        forward_pe=forward_pe,
    )

    return {
        "accounting_lens": pure_quant["accounting_lens"],
        "lens_label": pure_quant["lens_label"],
        "moat_score": pure_quant["moat_score"],
        "pure_quant_target": round(pure_fv, 2),
        "evidence_delta_usd": actual_delta,
        "evidence_delta_pct": ev_delta_pct,
        "evidence_adjustments": adj_rows,
        "final_fair_value": final_fv,
        "effective_discount_rate": float(eff_res["r_disc"]),
        "pure_quant_discount_rate": float(pure_quant["r_disc"]),
        "pure_quant_summary": pure_quant["summary"],
        "reverse_dcf": reverse_dcf,
        "is_peak": bool(pure_quant.get("is_peak")),
        "peak_hc": float(pure_quant.get("peak_hc") or 1.0),
        "g0": float(eff_res["g0"]),
        "g_term": float(eff_res["g_term"]),
        "exit_mult_y10": float(eff_res["exit_mult_y10"]),
        "metric0": float(pure_quant["metric0"]),
        "metric_label": str(pure_quant["metric_label"]),
        "has_cached_qualitative": bool(
            evidence.get("valuation_synthesis")
            or evidence.get("filing_brief")
            or evidence.get("filing_diff")
            or evidence.get("call_brief")
            or evidence.get("video_count")
        ),
        "evidence_raw": evidence,
        "pure_quant_detail": pure_quant,
    }


def evaluate_custom_dcf_inputs(
    *,
    current_price: float,
    accounting_lens: str,
    metric_label: str,
    metric0: float,
    g0_pct: float,
    g_term_pct: float,
    decay: float,
    hurdle_pct: float,
    oe_conv: float = 0.85,
    exit_reinv_keep: float = 0.80,
    bv0: Optional[float] = None,
    roe0_pct: Optional[float] = None,
    payout_ratio: Optional[float] = None,
    cur_opm_pct: Optional[float] = None,
    target_opm_pct: Optional[float] = None,
    enabled_evidence_delta_usd: float = 0.0,
    forward_pe: Optional[float] = None,
) -> Tuple[Optional[float], Optional[float], Optional[Dict[str, Any]]]:
    """Evaluate editable Target Lock DCF dials with exact parity to the 10Y Economic DCF engine."""
    if metric0 <= 0 and not (accounting_lens == "financials_excess_return" and bv0 and bv0 > 0):
        return None, None, None

    g0 = _clamp(g0_pct / 100.0, -0.25, 2.00)
    g_term = _clamp(g_term_pct / 100.0, 0.005, 0.06)
    dec = _clamp(decay, 0.30, 0.92)
    r_disc = _clamp(hurdle_pct / 100.0, 0.05, 0.22)
    conv = _clamp(oe_conv, 0.10, 1.10)
    reinv = _clamp(exit_reinv_keep, 0.40, 1.00)
    exit_mult = 15.0

    if accounting_lens == "reit_affo":
        pv = 0.0
        cf = metric0
        for t in range(1, 11):
            gt = g_term + (g0 - g_term) * (dec ** (t - 1))
            cf *= 1.0 + gt
            pv += cf / ((1.0 + r_disc) ** t)
        spread = max(0.04, r_disc - g_term)
        pure_fv = max(0.5, pv + (cf * (1.0 + g_term) / spread) / ((1.0 + r_disc) ** 10))
        exit_mult = (1.0 + g_term) / spread
    elif accounting_lens == "financials_excess_return" and bv0 and bv0 > 0:
        roe0 = _clamp((roe0_pct if roe0_pct is not None else 12.0) / 100.0, 0.02, 0.35)
        roe_term = min(roe0, r_disc + 0.035) if roe0 > r_disc else max(roe0, r_disc - 0.015)
        ret = _clamp(1.0 - (payout_ratio if payout_ratio is not None else 0.35), 0.20, 0.75)
        bv = float(bv0)
        pv_ex = 0.0
        for t in range(1, 11):
            rt = roe_term + (roe0 - roe_term) * (dec ** (t - 1))
            pv_ex += (bv * (rt - r_disc)) / ((1.0 + r_disc) ** t)
            bv *= 1.0 + _clamp(rt * ret, 0.01, 0.12)
        tv_ex = bv * max(0.0, roe_term - r_disc) / max(0.04, r_disc - 0.03)
        pure_fv = max(bv0 * 0.40, bv0 + pv_ex + tv_ex / ((1.0 + r_disc) ** 10))
        exit_mult = _clamp(1.0 / max(0.05, r_disc - 0.03), 7.0, 18.0)
    elif accounting_lens == "hypergrowth_rev_dcf":
        cur_opm = _clamp((cur_opm_pct if cur_opm_pct is not None else -10.0) / 100.0, -0.40, 0.30)
        target_opm = _clamp((target_opm_pct if target_opm_pct is not None else 25.0) / 100.0, 0.05, 0.50)
        rev = metric0
        pv = 0.0
        fcf_last = 0.0
        for t in range(1, 11):
            gt = g_term + (g0 - g_term) * (dec ** (t - 1))
            rev *= 1.0 + gt
            opm_t = cur_opm + (target_opm - cur_opm) * min(1.0, t / 5.5)
            fcf_t = rev * opm_t * 0.79 * 0.88
            fcf_last = fcf_t
            pv += fcf_t / ((1.0 + r_disc) ** t)
        spread = max(0.045, r_disc - g_term)
        pure_fv = max(0.5, pv + (max(0.0, fcf_last) * (1.0 + g_term) / spread) / ((1.0 + r_disc) ** 10))
        exit_mult = target_opm * 0.79 * 0.88 * (1.0 + g_term) / spread
        conv = target_opm * 0.79 * 0.88
    else:
        pv = 0.0
        eps_t = metric0
        for t in range(1, 11):
            gt = g_term + (g0 - g_term) * (dec ** (t - 1))
            eps_t *= 1.0 + gt
            pv += (eps_t * conv) / ((1.0 + r_disc) ** t)
        spread = max(0.04, r_disc - g_term)
        pure_fv = max(0.5, pv + (eps_t * reinv * (1.0 + g_term) / spread) / ((1.0 + r_disc) ** 10))
        exit_mult = reinv * (1.0 + g_term) / spread

    pure_fv = round(pure_fv, 2)
    max_delta = pure_fv * 0.40
    capped_delta = _clamp(enabled_evidence_delta_usd, -max_delta, max_delta)
    adj_fv = round(max(0.5, pure_fv + capped_delta), 2)

    rdcf = compute_reverse_dcf_5y(
        current_price=current_price,
        quant={
            "accounting_lens": accounting_lens,
            "metric0": metric0 if metric0 > 0 else (bv0 or 1.0) * ((roe0_pct or 10.0) / 100.0),
            "metric_label": metric_label,
            "oe_conv": conv,
            "r_disc": r_disc,
            "consensus_g": g0,
            "exit_mult_y10": exit_mult,
        },
        final_fair_value=adj_fv,
        forward_pe=forward_pe,
    )
    return pure_fv, adj_fv, rdcf
