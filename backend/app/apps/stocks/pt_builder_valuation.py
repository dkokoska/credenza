import sqlite3
import statistics
import sys
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    PtBuilderInputs,
    PtBuilderOutput,
    PtExceptionFlag,
    PtImpliedExpectations,
    PtMethodResult,
    PtMetricCandidate,
    PtMetricField,
    PtSensitivityCell,
    PtSensitivityMatrix,
    PtWaterfallStep,
)

def _ptb():
    mod = sys.modules.get("app.apps.stocks.pt_builder")
    if mod is None:
        from . import pt_builder as mod  # type: ignore[no-redef]
    return mod


def _estimate_algo_haircut_pct(
    algo_pt: Optional[Dict[str, Any]],
    cycle_risk_level: Optional[str],
    durability_score: Optional[int],
    forward_pe: Optional[float],
    peer_median_pe: float,
    eps_growth_fwd: Optional[float] = None,
    sector: Optional[str] = None,
    industry: Optional[str] = None,
) -> float:
    sec_l = str(sector or "").strip().lower()
    ind_l = str(industry or "").strip().lower()
    is_auto_oem = "auto manufacturers" in ind_l
    is_commodity_cyc = (
        sec_l in ("energy", "basic materials")
        or any(k in ind_l for k in ("oil", "gas", "steel", "mining", "metal", "airline", "auto manufacturers", "refining", "coal", "chemicals"))
    )
    if algo_pt and algo_pt.get("peak_cycle_haircut_applied"):
        if forward_pe is not None and 0.0 < forward_pe < 5.0:
            if cycle_risk_level == "High":
                return 42.0
            if cycle_risk_level == "Elevated":
                return 38.0
            return 30.0
        if is_auto_oem and forward_pe is not None and 0.0 < forward_pe < 7.0:
            return 20.0
        if cycle_risk_level == "High":
            val = 28.0
        elif cycle_risk_level == "Elevated":
            val = 18.0
        else:
            val = 10.0
    elif (
        forward_pe is not None
        and forward_pe >= 12.0
        and eps_growth_fwd is not None
        and eps_growth_fwd >= 0.25
        and not is_commodity_cyc
    ):
        return 10.0 if cycle_risk_level in ("Elevated", "High") else 0.0
    elif is_auto_oem and forward_pe is not None and 0.0 < forward_pe < 7.0:
        return 20.0
    elif cycle_risk_level == "High":
        val = 22.0
    elif cycle_risk_level == "Elevated":
        val = 15.0
    elif durability_score is not None and durability_score <= 50:
        val = 10.0
    elif (
        forward_pe is not None
        and 0.0 < forward_pe < 8.0
        and peer_median_pe > 0
        and forward_pe < peer_median_pe * 0.45
    ):
        val = 15.0
    else:
        return 0.0

    if (
        forward_pe is not None
        and forward_pe >= 12.0
        and eps_growth_fwd is not None
        and eps_growth_fwd >= 0.25
        and not is_commodity_cyc
    ):
        return min(val, 10.0)
    return val


def _build_input_cascade(
    row: sqlite3.Row,
    durability_payload: Optional[Dict[str, Any]],
    live_fund: Dict[str, Any],
    ws_details: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
    consolidated_shares: Optional[float] = None,
) -> Tuple[Dict[str, PtMetricField], float, str, Optional[float], Optional[float], Optional[float], Optional[float], Optional[int]]:
    prof = profile or {}
    price = _ptb()._safe_float(row["price"]) or 0.0
    market_cap = _ptb()._safe_float(row["market_cap"])
    forward_pe = _ptb()._safe_float(row["pe_fwd"])
    price_to_cf = _ptb()._safe_float(row["price_to_cf"])
    eps_growth_fwd = _ptb()._safe_float(row["eps_growth_fwd"])
    ebitda_growth_fwd = _ptb()._safe_float(row["ebitda_fwd"])
    revenue_growth_fwd = _ptb()._safe_float(row["revenue_fwd"])
    eps_estimate = _ptb()._safe_float(row["eps_estimate"])
    eps_actual = _ptb()._safe_float(row["eps_actual"])
    debt_to_fcf = _ptb()._safe_float(row["debt_to_fcf"])
    total_cash = _ptb()._safe_float(row["total_cash"])

    shares_out = _ptb()._safe_float(live_fund.get("shares_out"))
    if (shares_out is None or shares_out <= 0) and consolidated_shares and consolidated_shares > 0:
        shares_out = consolidated_shares
    if (shares_out is None or shares_out <= 0) and market_cap and price > 0:
        shares_out = market_cap / price

    consensus = (durability_payload or {}).get("consensus") or {}
    cycle_val = (durability_payload or {}).get("cycle_valuation") or {}
    xbrl_hist = cycle_val.get("history") or []

    # 1. FCF / share cascade (true FCF first; OCF proxy last and explicitly labeled)
    fcf_cands: List[PtMetricCandidate] = []
    live_fcf = _ptb()._safe_float(live_fund.get("free_cashflow"))
    prof_fcf = _ptb()._safe_float(prof.get("free_cashflow"))
    fh_pfcf = _ptb()._safe_float(live_fund.get("finnhub_pfcf_ttm"))

    true_ttm_fcf_ps: Optional[float] = None
    true_ttm_label = "Yahoo TTM FCF/sh"
    true_ttm_note = "True Free Cash Flow (OCF − CapEx) ÷ shares"
    if live_fcf is not None and live_fcf > 0 and shares_out and shares_out > 0:
        true_ttm_fcf_ps = live_fcf / shares_out
    elif prof_fcf is not None and prof_fcf > 0 and shares_out and shares_out > 0:
        true_ttm_fcf_ps = prof_fcf / shares_out
        true_ttm_label = "Profile TTM FCF/sh"
        true_ttm_note = "Stored profile Free Cash Flow (OCF − CapEx) ÷ shares"
    elif fh_pfcf is not None and fh_pfcf > 0 and price > 0:
        true_ttm_fcf_ps = price / fh_pfcf
        true_ttm_label = "Finnhub TTM FCF/sh"
        true_ttm_note = f"Spot ${price:.2f} ÷ Finnhub {fh_pfcf:.1f}x P/FCF"

    if true_ttm_fcf_ps is not None and true_ttm_fcf_ps > 0:
        if eps_growth_fwd is not None:
            ntm_fcf_ps = round(true_ttm_fcf_ps * (1.0 + _ptb()._clamp(eps_growth_fwd, -0.25, 0.35)), 2)
            if ntm_fcf_ps > 0:
                fcf_cands.append(
                    PtMetricCandidate(
                        label=f"Forward FCF/sh (${ntm_fcf_ps:.2f})",
                        value=ntm_fcf_ps,
                        source="NTM",
                        note="True TTM FCF/sh × clamped forward growth",
                    )
                )
        fcf_cands.append(
            PtMetricCandidate(
                label=f"{true_ttm_label} (${true_ttm_fcf_ps:.2f})",
                value=round(true_ttm_fcf_ps, 2),
                source="TTM Fallback",
                note=true_ttm_note,
            )
        )

    # SEC XBRL 3Y normalized & latest annual FCF (live RAM or persisted in pt_fund)
    valid_xbrl_fcfs = [
        _ptb()._safe_float(h.get("fcf"))
        for h in xbrl_hist
        if isinstance(h, dict) and _ptb()._safe_float(h.get("fcf")) is not None and (_ptb()._safe_float(h.get("fcf")) or 0) > 0
    ]
    xbrl_latest_total = valid_xbrl_fcfs[-1] if valid_xbrl_fcfs else _ptb()._safe_float(live_fund.get("xbrl_fcf_latest"))
    xbrl_3y_total = (
        (sum(v for v in valid_xbrl_fcfs[-3:] if v is not None) / min(3, len(valid_xbrl_fcfs)))
        if len(valid_xbrl_fcfs) >= 2
        else _ptb()._safe_float(live_fund.get("xbrl_fcf_3y_avg"))
    )
    if shares_out and shares_out > 0:
        if xbrl_3y_total is not None and xbrl_3y_total > 0:
            avg_3y = xbrl_3y_total / shares_out
            if avg_3y > 0:
                fcf_cands.append(
                    PtMetricCandidate(
                        label=f"3Y Avg Norm FCF/sh (${avg_3y:.2f})",
                        value=round(avg_3y, 2),
                        source="Normalized",
                        note="3-Year Avg SEC XBRL FCF ÷ shares",
                    )
                )
        if xbrl_latest_total is not None and xbrl_latest_total > 0:
            latest_xbrl = xbrl_latest_total / shares_out
            if latest_xbrl > 0:
                fcf_cands.append(
                    PtMetricCandidate(
                        label=f"SEC XBRL FCF/sh (${latest_xbrl:.2f})",
                        value=round(latest_xbrl, 2),
                        source="TTM Fallback",
                        note="Latest SEC XBRL annual FCF ÷ shares",
                    )
                )

    # P/CF is Operating Cash Flow (before CapEx) — always last & clearly labeled as proxy
    if _ptb()._is_valid_price_to_cf(price_to_cf, forward_pe) and price > 0:
        assert price_to_cf is not None
        pcf_cfps = round(price / price_to_cf, 2)
        if pcf_cfps > 0:
            fcf_cands.append(
                PtMetricCandidate(
                    label=f"TTM OCF Proxy via P/CF (${pcf_cfps:.2f})",
                    value=pcf_cfps,
                    source="TTM Fallback",
                    note=f"Operating CF proxy (Spot ${price:.2f} ÷ {price_to_cf:.1f}x P/CF, before CapEx) — fetch live for true FCF",
                )
            )

    if fcf_cands:
        fcf_field = PtMetricField(
            value=fcf_cands[0].value,
            source=fcf_cands[0].source,
            note=fcf_cands[0].note,
            candidates=fcf_cands,
        )
    else:
        fcf_field = PtMetricField(
            value=None,
            source="Unavailable",
            note="No positive FCF / OCF metric available in profile, snapshot, or cache.",
            candidates=[],
        )

    # 2. Forward EPS cascade
    eps_cands: List[PtMetricCandidate] = []
    next_eps = _ptb()._safe_float(consensus.get("next_year_eps")) or _ptb()._safe_float(live_fund.get("consensus_next_eps"))
    if next_eps is not None and next_eps > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"Consensus +1Y EPS (${next_eps:.2f})",
                value=round(next_eps, 2),
                source="NTM",
                note="Next fiscal year consensus EPS",
            )
        )
    live_fwd_eps = _ptb()._safe_float(live_fund.get("forward_eps"))
    if live_fwd_eps is not None and live_fwd_eps > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"Yahoo Fwd EPS (${live_fwd_eps:.2f})",
                value=round(live_fwd_eps, 2),
                source="NTM",
                note="Yahoo Finance forward EPS",
            )
        )
    if eps_estimate is not None and eps_estimate > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"Forward EPS Estimate (${eps_estimate:.2f})",
                value=round(eps_estimate, 2),
                source="NTM",
                note="Stored annual forward EPS estimate",
            )
        )
    if forward_pe is not None and forward_pe > 0 and price > 0:
        imp_eps = round(price / forward_pe, 2)
        if imp_eps > 0:
            eps_cands.append(
                PtMetricCandidate(
                    label=f"Implied Fwd EPS (${imp_eps:.2f})",
                    value=imp_eps,
                    source="NTM",
                    note=f"Spot ${price:.2f} ÷ {forward_pe:.1f}x Fwd P/E",
                )
            )
    if eps_actual is not None and eps_actual > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"TTM Actual EPS (${eps_actual:.2f})",
                value=round(eps_actual, 2),
                source="TTM Fallback",
                note="Trailing 12M reported EPS",
            )
        )
    fh_norm_eps = _ptb()._safe_float(live_fund.get("finnhub_eps_normalized_annual"))
    if fh_norm_eps is not None and fh_norm_eps > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"Finnhub Norm EPS (${fh_norm_eps:.2f})",
                value=round(fh_norm_eps, 2),
                source="Normalized",
                note="Finnhub normalized annual EPS",
            )
        )
    norm_pe = _ptb()._safe_float(cycle_val.get("normalized_pe")) or _ptb()._safe_float(live_fund.get("xbrl_norm_pe"))
    if norm_pe is not None and norm_pe > 0 and price > 0:
        norm_eps = round(price / norm_pe, 2)
        if norm_eps > 0:
            eps_cands.append(
                PtMetricCandidate(
                    label=f"Mid-Cycle Norm EPS (${norm_eps:.2f})",
                    value=norm_eps,
                    source="Normalized",
                    note=f"Mid-cycle normalized P/E {norm_pe:.1f}x",
                )
            )

    if eps_cands:
        eps_field = PtMetricField(
            value=eps_cands[0].value,
            source=eps_cands[0].source,
            note=eps_cands[0].note,
            candidates=eps_cands,
        )
    else:
        eps_field = PtMetricField(
            value=None,
            source="Unavailable",
            note="No positive forward or TTM EPS available.",
            candidates=[],
        )

    # 3. Net Debt / share (compute before profile EV/EBITDA back-solve)
    net_debt_ps = 0.0
    net_debt_source = "Neutral (0)"
    live_debt = _ptb()._safe_float(live_fund.get("total_debt"))
    live_cash = _ptb()._safe_float(live_fund.get("total_cash"))
    if live_cash is None:
        live_cash = total_cash
    if live_debt is not None and shares_out and shares_out > 0:
        net_debt_ps = round((live_debt - (live_cash or 0.0)) / shares_out, 2)
        net_debt_source = "Yahoo Balance Sheet"
    elif (
        debt_to_fcf is not None
        and fcf_field.value is not None
        and fcf_field.value > 0
        and shares_out
        and shares_out > 0
    ):
        est_debt_ps = debt_to_fcf * fcf_field.value
        est_cash_ps = (live_cash or 0.0) / shares_out
        net_debt_ps = round(est_debt_ps - est_cash_ps, 2)
        net_debt_source = "Est. from Debt/FCF & Cash"

    # 4. EBITDA / share cascade (remember stocks.ebitda_fwd is a growth rate!)
    ebitda_cands: List[PtMetricCandidate] = []
    live_ebitda = _ptb()._safe_float(live_fund.get("ebitda"))
    fh_ebitda_ps = _ptb()._safe_float(live_fund.get("finnhub_ebitda_ps_ttm"))
    prof_ev_ebitda = _ptb()._safe_float(prof.get("ev_to_ebitda"))

    ttm_eb_ps: Optional[float] = None
    eb_label = "Yahoo TTM EBITDA/sh"
    eb_note = "Yahoo TTM EBITDA ÷ shares"
    if live_ebitda is not None and live_ebitda > 0 and shares_out and shares_out > 0:
        ttm_eb_ps = live_ebitda / shares_out
    elif fh_ebitda_ps is not None and fh_ebitda_ps > 0:
        ttm_eb_ps = fh_ebitda_ps
        eb_label = "Finnhub TTM EBITDA/sh"
        eb_note = "Finnhub reported TTM EBITDA / share"
    elif prof_ev_ebitda is not None and prof_ev_ebitda > 0 and market_cap and market_cap > 0 and shares_out and shares_out > 0:
        implied_ev = market_cap + net_debt_ps * shares_out
        if implied_ev > 0:
            ttm_eb_ps = (implied_ev / prof_ev_ebitda) / shares_out
            eb_label = "Profile EV/EBITDA Implied"
            eb_note = f"Implied from stored {prof_ev_ebitda:.1f}x EV/EBITDA & EV"

    if ttm_eb_ps is not None and ttm_eb_ps > 0:
        if ebitda_growth_fwd is not None:
            ntm_eb_ps = round(ttm_eb_ps * (1.0 + _ptb()._clamp(ebitda_growth_fwd, -0.25, 0.40)), 2)
            if ntm_eb_ps > 0:
                ebitda_cands.append(
                    PtMetricCandidate(
                        label=f"Forward EBITDA/sh (${ntm_eb_ps:.2f})",
                        value=ntm_eb_ps,
                        source="NTM",
                        note="TTM EBITDA/sh × clamped EBITDA growth",
                    )
                )
        ebitda_cands.append(
            PtMetricCandidate(
                label=f"{eb_label} (${ttm_eb_ps:.2f})",
                value=round(ttm_eb_ps, 2),
                source="TTM Fallback",
                note=eb_note,
            )
        )

    if ebitda_cands:
        ebitda_field = PtMetricField(
            value=ebitda_cands[0].value,
            source=ebitda_cands[0].source,
            note=ebitda_cands[0].note,
            candidates=ebitda_cands,
        )
    else:
        ebitda_field = PtMetricField(
            value=None,
            source="Unavailable",
            note="No EBITDA/sh found in profile, Yahoo, or Finnhub; enter manually.",
            candidates=[],
        )

    # 5. Revenue / share cascade (for EV/Sales lens)
    rev_cands: List[PtMetricCandidate] = []
    live_rev_ps = _ptb()._safe_float(live_fund.get("revenue_ps"))
    if (live_rev_ps is None or live_rev_ps <= 0) and shares_out and shares_out > 0:
        live_tot_rev = _ptb()._safe_float(live_fund.get("total_revenue"))
        if live_tot_rev is not None and live_tot_rev > 0:
            live_rev_ps = live_tot_rev / shares_out
    fh_rev_ps = _ptb()._safe_float(live_fund.get("finnhub_revenue_ps_ttm"))
    prof_tot_rev = _ptb()._safe_float(prof.get("total_revenue"))
    prof_rev_ps = (prof_tot_rev / shares_out) if (prof_tot_rev is not None and prof_tot_rev > 0 and shares_out and shares_out > 0) else None

    ttm_rev_ps = live_rev_ps or fh_rev_ps or prof_rev_ps
    rev_label = (
        "Yahoo TTM Rev/sh"
        if live_rev_ps
        else ("Finnhub TTM Rev/sh" if fh_rev_ps else "Profile TTM Rev/sh")
    )
    if ttm_rev_ps is not None and ttm_rev_ps > 0:
        if revenue_growth_fwd is not None:
            ntm_rev_ps = round(ttm_rev_ps * (1.0 + _ptb()._clamp(revenue_growth_fwd, -0.25, 2.00)), 2)
            if ntm_rev_ps > 0:
                rev_cands.append(
                    PtMetricCandidate(
                        label=f"Forward Rev/sh (${ntm_rev_ps:.2f})",
                        value=ntm_rev_ps,
                        source="NTM",
                        note="TTM Revenue/sh × clamped forward revenue growth",
                    )
                )
        rev_cands.append(
            PtMetricCandidate(
                label=f"{rev_label} (${ttm_rev_ps:.2f})",
                value=round(ttm_rev_ps, 2),
                source="TTM Fallback",
                note="Trailing 12M revenue per share",
            )
        )
    rev_field = (
        PtMetricField(value=rev_cands[0].value, source=rev_cands[0].source, note=rev_cands[0].note, candidates=rev_cands)
        if rev_cands
        else PtMetricField(value=None, source="Unavailable", note="No revenue/sh data available.", candidates=[])
    )

    # 6. Tangible Book / Book Value / share cascade (for P/TBV lens)
    tbv_cands: List[PtMetricCandidate] = []
    fh_tbv_ps = _ptb()._safe_float(live_fund.get("finnhub_tangible_book_ps"))
    if fh_tbv_ps is not None and fh_tbv_ps > 0:
        tbv_cands.append(
            PtMetricCandidate(
                label=f"Finnhub TBV/sh (${fh_tbv_ps:.2f})",
                value=round(fh_tbv_ps, 2),
                source="TTM Fallback",
                note="Tangible book value per share (Finnhub)",
            )
        )
    live_bv = _ptb()._safe_float(live_fund.get("book_value"))
    fh_bv = _ptb()._safe_float(live_fund.get("finnhub_book_value_ps"))
    prof_pb = _ptb()._safe_float(prof.get("price_to_book"))
    prof_bv = (price / prof_pb) if (prof_pb is not None and prof_pb > 0 and price > 0) else None
    bv_val = live_bv or fh_bv or prof_bv
    bv_label = "Yahoo Book/sh" if live_bv else ("Finnhub Book/sh" if fh_bv else "Profile Book/sh")
    if bv_val is not None and bv_val > 0:
        tbv_cands.append(
            PtMetricCandidate(
                label=f"{bv_label} (${bv_val:.2f})",
                value=round(bv_val, 2),
                source="TTM Fallback",
                note="Book value per share (proxy if TBV unavailable)",
            )
        )
    tbv_field = (
        PtMetricField(value=tbv_cands[0].value, source=tbv_cands[0].source, note=tbv_cands[0].note, candidates=tbv_cands)
        if tbv_cands
        else PtMetricField(value=None, source="Unavailable", note="No TBV/Book Value data available.", candidates=[])
    )

    # 7. Street Consensus Target (+ low/high/count)
    street_val = (
        _ptb()._safe_float(live_fund.get("target_mean"))
        or _ptb()._safe_float(ws_details.get("target_mean"))
        or _ptb()._safe_float(((durability_payload or {}).get("price_target") or {}).get("wall_street_target"))
    )
    street_low = _ptb()._safe_float(live_fund.get("target_low")) or _ptb()._safe_float(ws_details.get("target_low"))
    street_high = _ptb()._safe_float(live_fund.get("target_high")) or _ptb()._safe_float(ws_details.get("target_high"))
    street_cnt_raw = live_fund.get("analyst_count") or ws_details.get("analyst_count")
    street_analyst_count: Optional[int] = None
    if street_cnt_raw is not None:
        try:
            street_analyst_count = int(street_cnt_raw)
        except (TypeError, ValueError):
            street_analyst_count = None

    if street_val is not None and street_val > 0:
        rng_note = (
            f"Mean of {street_analyst_count} analysts (${street_low:.0f}–${street_high:.0f})"
            if (street_analyst_count and street_low and street_high)
            else "Consensus analyst mean target"
        )
        street_field = PtMetricField(
            value=round(street_val, 2),
            source="Street Consensus",
            note=rng_note,
            candidates=[
                PtMetricCandidate(
                    label=f"Wall Street Mean (${street_val:.2f})",
                    value=round(street_val, 2),
                    source="Street Consensus",
                    note=rng_note,
                )
            ],
        )
    else:
        street_field = PtMetricField(
            value=None,
            source="Unavailable",
            note="No cached Wall Street target; click Fetch Live Fundamentals or enter manually.",
            candidates=[],
        )

    # 8. SBC / share (for Owner Earnings FCF - SBC toggle)
    sbc_total = _ptb()._safe_float(live_fund.get("sbc"))
    sbc_per_share: Optional[float] = None
    if sbc_total is not None and sbc_total > 0 and shares_out and shares_out > 0:
        sbc_per_share = round(sbc_total / shares_out, 2)

    return (
        {
            "fcf_per_share": fcf_field,
            "ntm_eps": eps_field,
            "ebitda_per_share": ebitda_field,
            "revenue_per_share": rev_field,
            "tbv_per_share": tbv_field,
            "street_target": street_field,
        },
        net_debt_ps,
        net_debt_source,
        sbc_per_share,
        street_low,
        street_high,
        street_analyst_count,
        None,
    )


def _evaluate_methods_for_scale(
    inputs: PtBuilderInputs,
    metric_scale: float = 1.0,
    multiple_delta: float = 0.0,
) -> Tuple[List[PtMethodResult], Optional[float], List[str]]:
    raw_fcf = inputs.fcf_per_share * metric_scale if (inputs.fcf_per_share is not None and inputs.fcf_per_share > 0) else None
    sbc_ps = (inputs.sbc_per_share * metric_scale) if (inputs.sbc_per_share is not None and inputs.sbc_per_share > 0) else 0.0
    fcf = (raw_fcf - sbc_ps) if (raw_fcf is not None and inputs.subtract_sbc_from_fcf and sbc_ps > 0) else raw_fcf
    eps = inputs.ntm_eps * metric_scale if (inputs.ntm_eps is not None and inputs.ntm_eps > 0) else None
    ebitda = inputs.ebitda_per_share * metric_scale if (inputs.ebitda_per_share is not None and inputs.ebitda_per_share > 0) else None
    rev = inputs.revenue_per_share * metric_scale if (inputs.revenue_per_share is not None and inputs.revenue_per_share > 0) else None
    tbv = inputs.tbv_per_share * metric_scale if (inputs.tbv_per_share is not None and inputs.tbv_per_share > 0) else None
    net_debt = float(inputs.net_debt_per_share or 0.0)
    street = inputs.street_target if (inputs.street_target is not None and inputs.street_target > 0) else None

    results: List[PtMethodResult] = []
    unavailable_enabled: List[str] = []
    active_raw_weight = 0.0

    for m in inputs.methods:
        mid = m.id
        label = m.label or _ptb()._METHOD_LABELS.get(mid, mid)
        mult = None
        if m.target_multiple is not None and mid != "street_anchor":
            if mid == "ev_sales":
                mult = max(0.5, round(float(m.target_multiple) + multiple_delta * 0.25, 2))
            elif mid == "p_tbv":
                mult = max(0.3, round(float(m.target_multiple) + multiple_delta * 0.15, 2))
            else:
                mult = max(3.0, round(float(m.target_multiple) + multiple_delta, 2))
        elif mid != "street_anchor":
            mult = m.target_multiple

        available = False
        implied: Optional[float] = None
        input_val: Optional[float] = None
        input_src = "Unavailable"
        formula_text = ""
        reason: Optional[str] = None

        if mid == "fcf_multiple":
            input_val = round(fcf, 2) if fcf is not None else None
            input_src = f"{inputs.fcf_source} (-SBC)" if (inputs.subtract_sbc_from_fcf and sbc_ps > 0 and raw_fcf is not None) else inputs.fcf_source
            if raw_fcf is not None and inputs.subtract_sbc_from_fcf and sbc_ps > 0 and fcf is not None and fcf <= 0:
                reason = "FCF <= 0 after subtracting SBC"
            elif fcf is not None and fcf > 0 and mult is not None and mult > 0:
                implied = round(fcf * mult, 2)
                available = True
                if inputs.subtract_sbc_from_fcf and sbc_ps > 0 and raw_fcf is not None:
                    formula_text = f"(${raw_fcf:.2f} FCF − ${sbc_ps:.2f} SBC) × {mult:.1f}x"
                else:
                    formula_text = f"${fcf:.2f} FCF/sh × {mult:.1f}x"
            else:
                reason = "Missing or non-positive FCF/sh" if fcf is None else "Set target multiple > 0"
        elif mid == "forward_pe":
            input_val = round(eps, 2) if eps is not None else None
            input_src = inputs.eps_source
            if eps is not None and eps > 0 and mult is not None and mult > 0:
                implied = round(eps * mult, 2)
                available = True
                formula_text = f"${eps:.2f} EPS × {mult:.1f}x"
            else:
                reason = "Missing or non-positive EPS" if eps is None else "Set target P/E > 0"
        elif mid == "ev_ebitda":
            input_val = round(ebitda, 2) if ebitda is not None else None
            input_src = inputs.ebitda_source
            if ebitda is not None and ebitda > 0 and mult is not None and mult > 0:
                eq_ps = (ebitda * mult) - net_debt
                if eq_ps > 0:
                    implied = round(eq_ps, 2)
                    available = True
                    nd_label = f"- ${abs(net_debt):.2f} Net Debt" if net_debt >= 0 else f"+ ${abs(net_debt):.2f} Net Cash"
                    formula_text = f"${ebitda:.2f} EBITDA/sh × {mult:.1f}x {nd_label}"
                else:
                    reason = "Implied equity value <= 0 after net debt"
            else:
                reason = "EBITDA/sh unavailable" if ebitda is None else "Set target EV/EBITDA > 0"
        elif mid == "ev_sales":
            input_val = round(rev, 2) if rev is not None else None
            input_src = inputs.revenue_source
            if rev is not None and rev > 0 and mult is not None and mult > 0:
                eq_ps = (rev * mult) - net_debt
                if eq_ps > 0:
                    implied = round(eq_ps, 2)
                    available = True
                    nd_label = f"- ${abs(net_debt):.2f} Net Debt" if net_debt >= 0 else f"+ ${abs(net_debt):.2f} Net Cash"
                    formula_text = f"${rev:.2f} Rev/sh × {mult:.2f}x {nd_label}"
                else:
                    reason = "Implied equity value <= 0 after net debt"
            else:
                reason = "Revenue/sh unavailable" if rev is None else "Set target EV/Sales > 0"
        elif mid == "p_tbv":
            input_val = round(tbv, 2) if tbv is not None else None
            input_src = inputs.tbv_source
            if tbv is not None and tbv > 0 and mult is not None and mult > 0:
                implied = round(tbv * mult, 2)
                available = True
                formula_text = f"${tbv:.2f} TBV/Book/sh × {mult:.2f}x"
            else:
                reason = "TBV/Book/sh unavailable" if tbv is None else "Set target P/TBV > 0"
        elif mid == "street_anchor":
            input_val = round(street, 2) if street is not None else None
            input_src = "Street Consensus" if street is not None else "Unavailable"
            if street is not None and street > 0:
                implied = round(street, 2)
                available = True
                formula_text = f"${street:.2f} Street Mean PT"
            else:
                reason = "Wall Street target unavailable"

        if m.enabled and not available and m.weight > 0:
            unavailable_enabled.append(label)
        if m.enabled and available and m.weight > 0 and implied is not None:
            active_raw_weight += float(m.weight)

        results.append(
            PtMethodResult(
                id=mid,
                label=label,
                enabled=bool(m.enabled),
                available=available,
                input_value=input_val,
                input_source=input_src,
                target_multiple=mult,
                implied_price=implied,
                raw_weight=round(float(m.weight), 1),
                effective_weight_pct=0.0,
                formula_text=formula_text,
                unavailable_reason=reason,
            )
        )

    if active_raw_weight <= 0:
        return results, None, unavailable_enabled

    raw_blended = 0.0
    active_indices = [
        idx
        for idx, res in enumerate(results)
        if res.enabled and res.available and res.raw_weight > 0 and res.implied_price is not None
    ]
    running_pct = 0.0
    for pos, idx in enumerate(active_indices):
        res = results[idx]
        norm = res.raw_weight / active_raw_weight
        if pos == len(active_indices) - 1:
            eff_pct = round(100.0 - running_pct, 1)
        else:
            eff_pct = round(norm * 100.0, 1)
            running_pct += eff_pct
        res.effective_weight_pct = eff_pct
        raw_blended += (res.implied_price or 0.0) * norm

    return results, round(raw_blended, 2), unavailable_enabled


def _compute_expectations(
    current_price: float,
    final_base_pt: Optional[float],
    eff_min_upside: float,
    methods: List[PtMethodResult],
    net_debt_per_share: float,
    eps_growth_fwd: Optional[float],
) -> PtImpliedExpectations:
    if current_price <= 0 or final_base_pt is None or final_base_pt <= 0:
        return PtImpliedExpectations(verdict="Unavailable", summary="Insufficient valuation inputs to infer expectations.")

    non_street = [
        m for m in methods
        if m.effective_weight_pct > 0 and m.id != "street_anchor" and m.input_value and m.input_value > 0
    ]
    primary = max(non_street, key=lambda m: m.effective_weight_pct) if non_street else None
    primary_label = primary.label if primary else "Blended"
    implied_exit_mult: Optional[float] = None
    if primary and primary.input_value and primary.input_value > 0:
        if primary.id in ("ev_ebitda", "ev_sales"):
            implied_exit_mult = round((current_price + net_debt_per_share) / primary.input_value, 1)
        else:
            implied_exit_mult = round(current_price / primary.input_value, 1)

    implied_1y_delta_pct = round(((current_price / final_base_pt) - 1.0) * 100.0, 1)
    hurdle_target = current_price * (1.0 + eff_min_upside / 100.0)
    ratio = hurdle_target / final_base_pt
    implied_3y_cagr_pct = round(((ratio ** (1.0 / 3.0)) - 1.0) * 100.0, 1) if ratio > 0 else None
    cons_pct = round(eps_growth_fwd * 100.0, 1) if eps_growth_fwd is not None else None
    eff_cons = min(cons_pct, 25.0) if cons_pct is not None else None

    if implied_3y_cagr_pct is None:
        verdict = "Unavailable"
    elif implied_3y_cagr_pct <= 0 and final_base_pt >= current_price:
        verdict = "Underpriced Bar"
    elif implied_3y_cagr_pct > 22.0:
        verdict = "Rich Expectations"
    elif eff_cons is not None:
        if implied_3y_cagr_pct < eff_cons - 3.0 and implied_3y_cagr_pct <= 18.0:
            verdict = "Underpriced Bar"
        elif implied_3y_cagr_pct > eff_cons + 3.0:
            verdict = "Rich Expectations"
        else:
            verdict = "Fairly Priced"
    else:
        if implied_3y_cagr_pct < 8.0:
            verdict = "Underpriced Bar"
        elif implied_3y_cagr_pct > 18.0:
            verdict = "Rich Expectations"
        else:
            verdict = "Fairly Priced"

    if implied_3y_cagr_pct is not None and implied_3y_cagr_pct <= 0 and final_base_pt >= current_price:
        summary = f"Current fundamentals already clear your +{eff_min_upside:.0f}% hurdle at today's target multiples."
    elif implied_3y_cagr_pct is not None and cons_pct is not None and cons_pct > 25.0:
        summary = (
            f"Needs {implied_3y_cagr_pct:.1f}%/yr 3Y CAGR to clear +{eff_min_upside:.0f}% hurdle "
            f"vs 25% capped 3Y benchmark ({cons_pct:.1f}% 1Y est)."
        )
    elif implied_3y_cagr_pct is not None and cons_pct is not None:
        summary = f"Needs {implied_3y_cagr_pct:.1f}%/yr 3Y CAGR to clear +{eff_min_upside:.0f}% hurdle vs {cons_pct:.1f}% fwd consensus."
    elif implied_3y_cagr_pct is not None:
        summary = f"Needs {implied_3y_cagr_pct:.1f}%/yr 3Y CAGR to clear +{eff_min_upside:.0f}% hurdle at these multiples."
    else:
        summary = ""

    return PtImpliedExpectations(
        implied_exit_multiple=implied_exit_mult,
        primary_lens_label=primary_label,
        implied_1y_delta_for_spot_pct=implied_1y_delta_pct,
        implied_3y_cagr_for_hurdle_pct=implied_3y_cagr_pct,
        consensus_fwd_growth_pct=cons_pct,
        verdict=verdict,
        summary=summary,
    )


def calculate_pt_preview(
    current_price: float,
    inputs: PtBuilderInputs,
    algo_base_pt: Optional[float] = None,
    algo_haircut_pct: float = 0.0,
    min_upside_pct: float = 18.0,
    min_asymmetry_rr: float = 1.75,
    eps_growth_fwd: Optional[float] = None,
    hist_5y_pe: Optional[float] = None,
    peer_median_pe: Optional[float] = None,
    forward_pe: Optional[float] = None,
) -> PtBuilderOutput:
    val_mode = str(inputs.valuation_mode or "multiples")
    dcf_pure_quant_pt: Optional[float] = None
    dcf_evidence_delta_usd: Optional[float] = None
    sotp_total_ev_b: Optional[float] = None
    sotp_equity_b: Optional[float] = None
    reverse_dcf_out: Optional[Dict[str, Any]] = None

    methods: List[PtMethodResult] = []
    unavailable_enabled: List[str] = []
    raw_blended_pt: Optional[float] = None

    if val_mode == "dcf_evidence" and inputs.dcf_inputs is not None:
        from .economic_dcf import evaluate_custom_dcf_inputs

        di = inputs.dcf_inputs
        disabled_set = {str(x) for x in (di.disabled_evidence_ids or [])}
        enabled_ev_delta = sum(
            float(ev.get("delta_usd") or 0.0)
            for ev in (di.evidence_items or [])
            if isinstance(ev, dict) and str(ev.get("id") or "") not in disabled_set
        )
        pure_pt, adj_pt, rdcf = evaluate_custom_dcf_inputs(
            current_price=current_price,
            accounting_lens=di.accounting_lens,
            metric_label=di.metric_label,
            metric0=float(di.metric0 or 0.0),
            g0_pct=float(di.g0_pct or 0.0),
            g_term_pct=float(di.g_term_pct or 3.0),
            decay=float(di.decay or 0.72),
            hurdle_pct=float(di.hurdle_pct or 9.5),
            oe_conv=float(di.oe_conv or 0.85),
            exit_reinv_keep=float(di.exit_reinv_keep or 0.80),
            bv0=di.bv0,
            roe0_pct=di.roe0_pct,
            payout_ratio=di.payout_ratio,
            cur_opm_pct=di.cur_opm_pct,
            target_opm_pct=di.target_opm_pct,
            enabled_evidence_delta_usd=enabled_ev_delta,
            forward_pe=forward_pe,
        )
        dcf_pure_quant_pt = pure_pt
        if pure_pt is not None and adj_pt is not None:
            dcf_evidence_delta_usd = round(adj_pt - pure_pt, 2)
            raw_blended_pt = adj_pt
        reverse_dcf_out = rdcf
    elif val_mode == "sotp" and inputs.sotp_segments:
        shares_m = float(inputs.shares_out_m or 0.0)
        en_segs = [s for s in inputs.sotp_segments if s.enabled and s.value_b > 0 and s.multiple > 0]
        if en_segs and shares_m > 0:
            ev_b = sum(float(s.value_b) * float(s.multiple) for s in en_segs)
            net_debt_b = (float(inputs.net_debt_per_share or 0.0) * shares_m) / 1000.0
            eq_b = max(0.0, ev_b - net_debt_b)
            sotp_total_ev_b = round(ev_b, 2)
            sotp_equity_b = round(eq_b, 2)
            if eq_b > 0:
                raw_blended_pt = round((eq_b * 1000.0) / shares_m, 2)
    else:
        val_mode = "multiples"
        methods, raw_blended_pt, unavailable_enabled = _evaluate_methods_for_scale(inputs, 1.0, 0.0)

    haircut_pct = _ptb()._clamp(float(inputs.cyclical_haircut_pct or 0.0), 0.0, 60.0)
    mos_pct = _ptb()._clamp(float(inputs.mos_discount_pct or 0.0), 0.0, 50.0)

    after_haircut_pt: Optional[float] = None
    final_base_pt: Optional[float] = None
    bear_pt: Optional[float] = None
    bull_pt: Optional[float] = None
    upside_to_base_pct: Optional[float] = None
    downside_to_bear_pct: Optional[float] = None
    upside_to_bull_pct: Optional[float] = None
    asymmetry_rr: Optional[float] = None
    suggested_entry_low: Optional[float] = None
    suggested_entry_high: Optional[float] = None
    hurdle_max_buy_price: Optional[float] = None
    hurdle_limiting_factor: Optional[str] = None
    hurdle_gap_pct: Optional[float] = None
    hurdle_clears_now: bool = False
    eff_min_upside = max(0.0, float(min_upside_pct or 0.0))
    eff_min_rr = max(0.25, float(min_asymmetry_rr or 1.75))
    vs_algo_pct: Optional[float] = None
    vs_street_pct: Optional[float] = None

    waterfall: List[PtWaterfallStep] = []
    exceptions: List[PtExceptionFlag] = []

    if raw_blended_pt is not None and raw_blended_pt > 0:
        after_haircut_pt = round(raw_blended_pt * (1.0 - haircut_pct / 100.0), 2)
        final_base_pt = round(after_haircut_pt * (1.0 - mos_pct / 100.0), 2)

        bear_spread = _ptb()._clamp(float(inputs.bear_spread_pct or 20.0), 5.0, 60.0)
        bull_spread = _ptb()._clamp(float(inputs.bull_spread_pct or 22.0), 5.0, 80.0)

        if inputs.manual_bear_pt is not None and 0 < inputs.manual_bear_pt < final_base_pt:
            bear_pt = round(float(inputs.manual_bear_pt), 2)
        else:
            bear_pt = round(final_base_pt * (1.0 - bear_spread / 100.0), 2)

        if inputs.manual_bull_pt is not None and inputs.manual_bull_pt > final_base_pt:
            bull_pt = round(float(inputs.manual_bull_pt), 2)
        else:
            bull_pt = round(final_base_pt * (1.0 + bull_spread / 100.0), 2)

        if current_price > 0:
            upside_to_base_pct = round((final_base_pt - current_price) / current_price, 4)
            downside_to_bear_pct = round((bear_pt - current_price) / current_price, 4)
            upside_to_bull_pct = round((bull_pt - current_price) / current_price, 4)
            asymmetry_rr = _ptb()._safe_rr(current_price, bear_pt, final_base_pt)

        # Solve exact Playbook Hurdle Max Buy Price clearing both min upside & min R/R
        p_up = final_base_pt / (1.0 + eff_min_upside / 100.0)
        p_rr = (final_base_pt + eff_min_rr * bear_pt) / (1.0 + eff_min_rr)
        hurdle_max_buy_price = round(min(p_up, p_rr), 2)
        if abs(p_up - p_rr) <= 0.05:
            hurdle_limiting_factor = "both"
        elif p_up < p_rr:
            hurdle_limiting_factor = "upside"
        else:
            hurdle_limiting_factor = "rr"
        if current_price > 0 and hurdle_max_buy_price > 0:
            hurdle_gap_pct = round((hurdle_max_buy_price - current_price) / current_price, 4)
            hurdle_clears_now = current_price <= hurdle_max_buy_price + 1e-6

        suggested_entry_high = hurdle_max_buy_price
        suggested_entry_low = round(min(bear_pt * 1.02, hurdle_max_buy_price * 0.92), 2)
        if suggested_entry_low > suggested_entry_high:
            suggested_entry_low = round(hurdle_max_buy_price * 0.92, 2)

        if algo_base_pt is not None and algo_base_pt > 0:
            vs_algo_pct = round((final_base_pt - algo_base_pt) / algo_base_pt, 4)
        if inputs.street_target is not None and inputs.street_target > 0:
            vs_street_pct = round((final_base_pt - inputs.street_target) / inputs.street_target, 4)

        haircut_delta = round(after_haircut_pt - raw_blended_pt, 2)
        mos_delta = round(final_base_pt - after_haircut_pt, 2)
        if val_mode == "dcf_evidence" and dcf_pure_quant_pt is not None:
            ev_d = float(dcf_evidence_delta_usd or 0.0)
            ev_pct = round((ev_d / dcf_pure_quant_pt) * 100.0, 1) if dcf_pure_quant_pt > 0 else 0.0
            waterfall = [
                PtWaterfallStep(
                    id="pure_quant",
                    label="Pure Quant 10Y DCF",
                    value=dcf_pure_quant_pt,
                    delta=0.0,
                    delta_pct=0.0,
                    note=f"{inputs.dcf_inputs.accounting_lens if inputs.dcf_inputs else 'DCF'}",
                ),
                PtWaterfallStep(
                    id="evidence_adj",
                    label="Evidence Adjustments",
                    value=raw_blended_pt,
                    delta=ev_d,
                    delta_pct=ev_pct,
                    note=f"{ev_d:+.2f}/sh net active evidence",
                ),
                PtWaterfallStep(
                    id="cyclical_haircut",
                    label="Haircut",
                    value=after_haircut_pt,
                    delta=haircut_delta,
                    delta_pct=round(-haircut_pct, 1),
                    note=inputs.haircut_note.strip() or (f"-{haircut_pct:.1f}% haircut" if haircut_pct > 0 else "No extra haircut"),
                ),
                PtWaterfallStep(
                    id="mos_discount",
                    label="Margin of Safety",
                    value=final_base_pt,
                    delta=mos_delta,
                    delta_pct=round(-mos_pct, 1),
                    note=f"-{mos_pct:.1f}% execution buffer" if mos_pct > 0 else "0% MOS buffer",
                ),
                PtWaterfallStep(
                    id="final_base",
                    label="Final Base PT",
                    value=final_base_pt,
                    delta=round(final_base_pt - dcf_pure_quant_pt, 2),
                    delta_pct=round(((final_base_pt - dcf_pure_quant_pt) / dcf_pure_quant_pt) * 100.0, 1) if dcf_pure_quant_pt > 0 else 0.0,
                    note=f"Bear ${bear_pt:.2f} / Bull ${bull_pt:.2f}",
                ),
            ]
        elif val_mode == "sotp" and sotp_total_ev_b is not None and inputs.shares_out_m:
            shares_m = float(inputs.shares_out_m)
            ev_ps = round((sotp_total_ev_b * 1000.0) / shares_m, 2)
            nd_ps = round(float(inputs.net_debt_per_share or 0.0), 2)
            waterfall = [
                PtWaterfallStep(
                    id="sotp_ev",
                    label="SOTP Total EV/sh",
                    value=ev_ps,
                    delta=0.0,
                    delta_pct=0.0,
                    note=f"${sotp_total_ev_b:.1f}B EV ÷ {shares_m:.0f}M shares",
                ),
                PtWaterfallStep(
                    id="net_debt",
                    label="Less Net Debt/sh",
                    value=raw_blended_pt,
                    delta=-nd_ps,
                    delta_pct=round((-nd_ps / ev_ps) * 100.0, 1) if ev_ps > 0 else 0.0,
                    note=f"Net debt ${nd_ps:.2f}/sh",
                ),
                PtWaterfallStep(
                    id="mos_discount",
                    label="Margin of Safety",
                    value=final_base_pt,
                    delta=mos_delta,
                    delta_pct=round(-mos_pct, 1),
                    note=f"-{mos_pct:.1f}% execution buffer" if mos_pct > 0 else "0% MOS buffer",
                ),
                PtWaterfallStep(
                    id="final_base",
                    label="Final Base PT",
                    value=final_base_pt,
                    delta=round(final_base_pt - raw_blended_pt, 2),
                    delta_pct=round(((final_base_pt - raw_blended_pt) / raw_blended_pt) * 100.0, 1) if raw_blended_pt > 0 else 0.0,
                    note=f"Bear ${bear_pt:.2f} / Bull ${bull_pt:.2f}",
                ),
            ]
        else:
            waterfall = [
                PtWaterfallStep(
                    id="raw_blended",
                    label="Raw Blended PT",
                    value=raw_blended_pt,
                    delta=0.0,
                    delta_pct=0.0,
                    note=f"Weighted blend across {sum(1 for m in methods if m.effective_weight_pct > 0)} active lens(es)",
                ),
                PtWaterfallStep(
                    id="cyclical_haircut",
                    label="Sector / Cyclical Haircut",
                    value=after_haircut_pt,
                    delta=haircut_delta,
                    delta_pct=round(-haircut_pct, 1),
                    note=inputs.haircut_note.strip() or (f"-{haircut_pct:.1f}% cycle compression" if haircut_pct > 0 else "No cyclical haircut"),
                ),
                PtWaterfallStep(
                    id="mos_discount",
                    label="Margin of Safety",
                    value=final_base_pt,
                    delta=mos_delta,
                    delta_pct=round(-mos_pct, 1),
                    note=f"-{mos_pct:.1f}% execution buffer" if mos_pct > 0 else "0% MOS buffer",
                ),
                PtWaterfallStep(
                    id="final_base",
                    label="Final Base PT",
                    value=final_base_pt,
                    delta=round(final_base_pt - raw_blended_pt, 2),
                    delta_pct=round(((final_base_pt - raw_blended_pt) / raw_blended_pt) * 100.0, 1) if raw_blended_pt > 0 else 0.0,
                    note=f"Bear ${bear_pt:.2f} / Bull ${bull_pt:.2f}",
                ),
            ]
    else:
        exceptions.append(
            PtExceptionFlag(
                code="NO_ACTIVE_METHODS",
                severity="error",
                title="No Active Valuation Methods",
                detail="All enabled methods lack valid inputs or weights sum to 0%. Enter a manual metric or enable another lens.",
                action_hint="apply_archetype",
            )
        )

    if val_mode == "multiples" and (inputs.fcf_per_share is None or inputs.fcf_per_share <= 0):
        exceptions.append(
            PtExceptionFlag(
                code="NEGATIVE_OR_MISSING_FCF",
                severity="warning",
                title="FCF/Share Unavailable or Non-Positive",
                detail="Free cash flow per share is missing or <= 0. FCF Multiple cannot price negative cash flow.",
                action_hint="switch_fcf_to_ev_sales",
            )
        )
    elif inputs.fcf_source in ("TTM Fallback", "Normalized"):
        exceptions.append(
            PtExceptionFlag(
                code="USED_TTM_FCF_FALLBACK",
                severity="info",
                title=f"Using {inputs.fcf_source} FCF",
                detail=f"Forward NTM FCF was unavailable; cascaded to {inputs.fcf_source} (${inputs.fcf_per_share:.2f}/sh).",
                action_hint="upgrade_fcf_source",
            )
        )

    if (
        inputs.sbc_per_share is not None
        and inputs.sbc_per_share > 0
        and inputs.fcf_per_share is not None
        and inputs.fcf_per_share > 0
        and not inputs.subtract_sbc_from_fcf
    ):
        sbc_pct = (inputs.sbc_per_share / inputs.fcf_per_share) * 100.0
        if sbc_pct >= 20.0:
            exceptions.append(
                PtExceptionFlag(
                    code="HIGH_SBC_DRAG",
                    severity="warning",
                    title=f"High SBC Drag ({sbc_pct:.0f}% of FCF)",
                    detail=f"Stock-based comp (${inputs.sbc_per_share:.2f}/sh) consumes {sbc_pct:.0f}% of reported FCF (${inputs.fcf_per_share:.2f}/sh).",
                    action_hint="enable_sbc_adjust",
                )
            )

    if unavailable_enabled:
        exceptions.append(
            PtExceptionFlag(
                code="METHOD_UNAVAILABLE",
                severity="warning",
                title="Auto-Reweighted Missing Method(s)",
                detail=f"Auto-reweighted remaining methods because {', '.join(unavailable_enabled)} had unavailable inputs.",
                action_hint="disable_na_methods",
            )
        )

    if algo_haircut_pct >= 5.0 and haircut_pct < algo_haircut_pct * 0.5 and not (inputs.haircut_note or "").strip():
        exceptions.append(
            PtExceptionFlag(
                code="HAIRCUT_WAIVED_WITHOUT_NOTE",
                severity="warning",
                title="Cyclical Haircut Reduced Without Note",
                detail=f"Algo applied ~{algo_haircut_pct:.0f}% cyclical haircut vs your {haircut_pct:.0f}%. Document why in Rationale.",
                action_hint="focus_haircut_note",
            )
        )

    if final_base_pt is not None and current_price > 0:
        if upside_to_base_pct is not None and upside_to_base_pct > 1.50:
            exceptions.append(
                PtExceptionFlag(
                    code="UPSIDE_ABOVE_150PCT",
                    severity="warning",
                    title="Upside Above +150%",
                    detail=f"Implied upside is +{(upside_to_base_pct * 100):.0f}%. Double-check per-share units or cyclical peak multiples.",
                    action_hint="tame_extreme_upside",
                )
            )
        if final_base_pt < current_price:
            exceptions.append(
                PtExceptionFlag(
                    code="PT_BELOW_PRICE",
                    severity="warning",
                    title="Base PT Below Spot Price",
                    detail=f"Final Base PT (${final_base_pt:.2f}) sits {abs((upside_to_base_pct or 0) * 100):.1f}% below current spot (${current_price:.2f}).",
                    action_hint="stage_pullback_or_trim",
                )
            )

    active_method_objs = [m for m in methods if m.effective_weight_pct > 0 and m.implied_price is not None]
    active_implieds = [float(m.implied_price) for m in active_method_objs if m.implied_price is not None]
    if len(active_implieds) >= 2 and min(active_implieds) > 0:
        spread_ratio = max(active_implieds) / min(active_implieds)
        if spread_ratio >= 1.75:
            med_implied = float(statistics.median(active_implieds))
            outlier_m = max(active_method_objs, key=lambda m: abs(float(m.implied_price or 0.0) - med_implied))
            exceptions.append(
                PtExceptionFlag(
                    code="WIDE_METHOD_DISPERSION",
                    severity="info",
                    title="Wide Lens Dispersion",
                    detail=(
                        f"Highest lens (${max(active_implieds):.2f}) is {spread_ratio:.2f}x the lowest lens "
                        f"(${min(active_implieds):.2f}). Furthest outlier: {outlier_m.label} (${float(outlier_m.implied_price or 0):.2f})."
                    ),
                    action_hint="drop_outlier_lens",
                    action_meta={
                        "outlier_id": outlier_m.id,
                        "outlier_label": outlier_m.label,
                        "outlier_price": round(float(outlier_m.implied_price or 0.0), 2),
                    },
                )
            )

    if hist_5y_pe is not None and peer_median_pe is not None and hist_5y_pe > 0 and peer_median_pe > 0:
        pe_method = next((m for m in inputs.methods if m.id == "forward_pe" and m.enabled), None)
        if (
            pe_method is not None
            and pe_method.target_multiple is not None
            and hist_5y_pe >= peer_median_pe * 2.2
            and pe_method.target_multiple < hist_5y_pe * 0.55
        ):
            exceptions.append(
                PtExceptionFlag(
                    code="PEER_MULTIPLE_MISMATCH",
                    severity="warning",
                    title="Peer Multiple Mismatch",
                    detail=(
                        f"Stock's 5Y median P/E ({hist_5y_pe:.1f}x) is {(hist_5y_pe / peer_median_pe):.1f}x its peer group "
                        f"({peer_median_pe:.1f}x), depressing target P/E ({pe_method.target_multiple:.1f}x)."
                    ),
                    action_hint="snap_5y_multiples",
                )
            )

    if final_base_pt is not None and current_price > 0 and final_base_pt < current_price * 0.40:
        high_mult = forward_pe is not None and forward_pe >= 60.0
        street_gap = inputs.street_target is not None and inputs.street_target >= final_base_pt * 2.0
        if high_mult or street_gap:
            why_parts: List[str] = []
            if high_mult and forward_pe is not None:
                why_parts.append(f"{forward_pe:.0f}x fwd P/E")
            if street_gap and inputs.street_target is not None:
                why_parts.append(f"Street mean ${inputs.street_target:.0f}")
            why_str = " / ".join(why_parts)
            exceptions.append(
                PtExceptionFlag(
                    code="EXTREME_MULTIPLE_OPTIONALITY",
                    severity="warning",
                    title="Optionality / Narrative Multiple Premium",
                    detail=(
                        f"Market price (${current_price:.2f}) embeds optionality well beyond current-earnings PT "
                        f"(${final_base_pt:.2f}; {why_str}). Consider blending Street Consensus or SOTP."
                    ),
                    action_hint="blend_street_optionality",
                )
            )

    expectations = _compute_expectations(
        current_price=current_price,
        final_base_pt=final_base_pt,
        eff_min_upside=eff_min_upside,
        methods=methods,
        net_debt_per_share=float(inputs.net_debt_per_share or 0.0),
        eps_growth_fwd=eps_growth_fwd,
    )

    # 2D Sensitivity Matrix
    def _zone_for(cell_pt_val: Optional[float]) -> Tuple[Optional[float], str]:
        if cell_pt_val is None or cell_pt_val <= 0:
            return None, "na"
        if current_price > 0:
            up_v = round((cell_pt_val - current_price) / current_price, 4)
            if cell_pt_val < current_price:
                return up_v, "below_price"
            if up_v < 0.12:
                return up_v, "near_price"
            if up_v < 0.30:
                return up_v, "entry_zone"
            return up_v, "strong_upside"
        return None, "near_price"

    cells: List[List[PtSensitivityCell]] = []
    if val_mode == "dcf_evidence" and inputs.dcf_inputs is not None:
        from .economic_dcf import evaluate_custom_dcf_inputs

        di = inputs.dcf_inputs
        disabled_set = {str(x) for x in (di.disabled_evidence_ids or [])}
        enabled_ev_delta = sum(
            float(ev.get("delta_usd") or 0.0)
            for ev in (di.evidence_items or [])
            if isinstance(ev, dict) and str(ev.get("id") or "") not in disabled_set
        )
        growth_deltas = [-4.0, -2.0, 0.0, 2.0, 4.0]
        multiple_deltas = [-2.0, -1.0, 0.0, 1.0, 2.0]  # hurdle delta (pp)
        for g_d in growth_deltas:
            row_cells: List[PtSensitivityCell] = []
            for r_d in multiple_deltas:
                _, c_adj, _ = evaluate_custom_dcf_inputs(
                    current_price=current_price,
                    accounting_lens=di.accounting_lens,
                    metric_label=di.metric_label,
                    metric0=float(di.metric0 or 0.0),
                    g0_pct=float(di.g0_pct or 0.0) + g_d,
                    g_term_pct=float(di.g_term_pct or 3.0),
                    decay=float(di.decay or 0.72),
                    hurdle_pct=float(di.hurdle_pct or 9.5) + r_d,
                    oe_conv=float(di.oe_conv or 0.85),
                    exit_reinv_keep=float(di.exit_reinv_keep or 0.80),
                    bv0=di.bv0,
                    roe0_pct=di.roe0_pct,
                    payout_ratio=di.payout_ratio,
                    cur_opm_pct=di.cur_opm_pct,
                    target_opm_pct=di.target_opm_pct,
                    enabled_evidence_delta_usd=enabled_ev_delta,
                    forward_pe=forward_pe,
                )
                c_pt = round(c_adj * (1.0 - haircut_pct / 100.0) * (1.0 - mos_pct / 100.0), 2) if (c_adj and c_adj > 0) else None
                up, zone = _zone_for(c_pt)
                row_cells.append(PtSensitivityCell(growth_delta_pct=g_d, multiple_delta=r_d, pt=c_pt, upside_pct=up, zone=zone))
            cells.append(row_cells)
    elif val_mode == "sotp" and inputs.sotp_segments:
        shares_m = float(inputs.shares_out_m or 0.0)
        en_segs = [s for s in inputs.sotp_segments if s.enabled and s.value_b > 0 and s.multiple > 0]
        net_debt_b = (float(inputs.net_debt_per_share or 0.0) * shares_m) / 1000.0
        growth_deltas = [-20.0, -10.0, 0.0, 10.0, 20.0]
        multiple_deltas = [-4.0, -2.0, 0.0, 2.0, 4.0]
        for g_pct in growth_deltas:
            row_cells = []
            scale = 1.0 + g_pct / 100.0
            for m_d in multiple_deltas:
                if en_segs and shares_m > 0:
                    ev_b = sum((float(s.value_b) * scale) * max(0.5, float(s.multiple) + m_d) for s in en_segs)
                    eq_b = max(0.0, ev_b - net_debt_b)
                    c_raw = (eq_b * 1000.0) / shares_m if eq_b > 0 else None
                else:
                    c_raw = None
                c_pt = round(c_raw * (1.0 - haircut_pct / 100.0) * (1.0 - mos_pct / 100.0), 2) if (c_raw and c_raw > 0) else None
                up, zone = _zone_for(c_pt)
                row_cells.append(PtSensitivityCell(growth_delta_pct=g_pct, multiple_delta=m_d, pt=c_pt, upside_pct=up, zone=zone))
            cells.append(row_cells)
    else:
        growth_deltas = [-20.0, -10.0, 0.0, 10.0, 20.0]
        multiple_deltas = [-4.0, -2.0, 0.0, 2.0, 4.0]
        for g_pct in growth_deltas:
            row_cells = []
            scale = 1.0 + g_pct / 100.0
            for m_delta in multiple_deltas:
                _, cell_raw, _ = _evaluate_methods_for_scale(inputs, scale, m_delta)
                c_pt = round(cell_raw * (1.0 - haircut_pct / 100.0) * (1.0 - mos_pct / 100.0), 2) if (cell_raw is not None and cell_raw > 0) else None
                up, zone = _zone_for(c_pt)
                row_cells.append(PtSensitivityCell(growth_delta_pct=g_pct, multiple_delta=m_delta, pt=c_pt, upside_pct=up, zone=zone))
            cells.append(row_cells)

    return PtBuilderOutput(
        current_price=round(current_price, 2),
        raw_blended_pt=raw_blended_pt,
        after_haircut_pt=after_haircut_pt,
        final_base_pt=final_base_pt,
        bear_pt=bear_pt,
        bull_pt=bull_pt,
        upside_to_base_pct=upside_to_base_pct,
        downside_to_bear_pct=downside_to_bear_pct,
        upside_to_bull_pct=upside_to_bull_pct,
        asymmetry_rr=asymmetry_rr,
        suggested_entry_low=suggested_entry_low,
        suggested_entry_high=suggested_entry_high,
        hurdle_max_buy_price=hurdle_max_buy_price,
        hurdle_min_upside_pct=round(eff_min_upside, 1),
        hurdle_min_rr=round(eff_min_rr, 2),
        hurdle_limiting_factor=hurdle_limiting_factor,
        hurdle_gap_pct=hurdle_gap_pct,
        hurdle_clears_now=hurdle_clears_now,
        vs_algo_pct=vs_algo_pct,
        vs_street_pct=vs_street_pct,
        expectations=expectations,
        methods=methods,
        waterfall=waterfall,
        exceptions=exceptions,
        sensitivity=PtSensitivityMatrix(
            growth_deltas=growth_deltas,
            multiple_deltas=multiple_deltas,
            cells=cells,
        ),
        valuation_mode=val_mode,
        dcf_pure_quant_pt=dcf_pure_quant_pt,
        dcf_evidence_delta_usd=dcf_evidence_delta_usd,
        sotp_total_ev_b=sotp_total_ev_b,
        sotp_equity_b=sotp_equity_b,
        reverse_dcf=reverse_dcf_out,
    )
