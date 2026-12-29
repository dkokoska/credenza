from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import statistics
import threading
from typing import Any, Dict, List, Optional, Tuple

import requests
import yfinance as yf

from ...core.url_safety import validate_outbound_url
from .ecosystem import (
    _ECOSYSTEMS,
    _ECOSYSTEM_CACHE,
    _ECOSYSTEM_LOCK,
    _ECOSYSTEM_TTL_SECONDS,
    _fetch_proxy_capex_item,
    _find_row_series,
    _get_ecosystem_capex,
    _match_ecosystem,
)
from .filings import _get_cik_for_symbol
from .insider import SEC_HEADERS
from .price_target import (
    _clamp,
    _compute_price_target,
    _get_cached_filing_diff_drift,
    _get_sector_peer_median_pe,
    _peek_cached_wall_street_details,
    _peek_cached_wall_street_target,
    backfill_baseline_price_targets,
)
from .schema import get_price_target_history, record_price_target_snapshot

_DURABILITY_TTL_SECONDS = 900
_XBRL_TTL_SECONDS = 86400
_MAX_DURABILITY_ENTRIES = 600
_MAX_XBRL_ENTRIES = 400

_DURABILITY_LOCK = threading.Lock()
_DURABILITY_CACHE: Dict[str, Tuple[datetime, Dict[str, Any]]] = {}

_XBRL_LOCK = threading.Lock()
_XBRL_CACHE: Dict[str, Tuple[datetime, Dict[str, Any]]] = {}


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


def _safe_int(val: Any) -> Optional[int]:
    f = _safe_float(val)
    if f is None:
        return None
    return int(round(f))


def _df_cell(df: Any, row_key: str, col_candidates: Tuple[str, ...]) -> Optional[float]:
    if df is None or not hasattr(df, "empty") or df.empty:
        return None
    try:
        idx_map = {str(i).strip().lower(): i for i in df.index}
        actual_row = idx_map.get(row_key.lower())
        if actual_row is None:
            return None
        col_map = {str(c).strip().lower(): c for c in df.columns}
        for cand in col_candidates:
            actual_col = col_map.get(cand.lower())
            if actual_col is not None:
                val = _safe_float(df.loc[actual_row, actual_col])
                if val is not None:
                    return val
    except Exception:
        return None
    return None


def _extract_consensus_trajectory(ticker: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "cur_year_eps": None,
        "next_year_eps": None,
        "cur_year_eps_growth": None,
        "next_year_eps_growth": None,
        "cur_year_rev_growth": None,
        "next_year_rev_growth": None,
        "eps_deceleration_pp": None,
        "rev_deceleration_pp": None,
        "eps_rev_30d_pct": None,
        "eps_rev_90d_pct": None,
        "next_year_rev_90d_pct": None,
        "up_30d": None,
        "down_30d": None,
        "analyst_count": None,
        "revision_trend": "Unavailable",
    }
    try:
        ee = getattr(ticker, "earnings_estimate", None)
        out["cur_year_eps"] = _df_cell(ee, "0y", ("avg",))
        out["next_year_eps"] = _df_cell(ee, "+1y", ("avg",))
        out["cur_year_eps_growth"] = _df_cell(ee, "0y", ("growth",))
        out["next_year_eps_growth"] = _df_cell(ee, "+1y", ("growth",))
        out["analyst_count"] = _safe_int(_df_cell(ee, "0y", ("numberOfAnalysts", "numberofanalysts")))
    except Exception:
        pass

    try:
        re_df = getattr(ticker, "revenue_estimate", None)
        out["cur_year_rev_growth"] = _df_cell(re_df, "0y", ("growth",))
        out["next_year_rev_growth"] = _df_cell(re_df, "+1y", ("growth",))
    except Exception:
        pass

    if out["cur_year_eps_growth"] is not None and out["next_year_eps_growth"] is not None:
        out["eps_deceleration_pp"] = round(out["next_year_eps_growth"] - out["cur_year_eps_growth"], 4)
    if out["cur_year_rev_growth"] is not None and out["next_year_rev_growth"] is not None:
        out["rev_deceleration_pp"] = round(out["next_year_rev_growth"] - out["cur_year_rev_growth"], 4)

    try:
        et = getattr(ticker, "eps_trend", None)
        cur_0y = _df_cell(et, "0y", ("current",))
        d30_0y = _df_cell(et, "0y", ("30daysAgo", "30daysago"))
        d90_0y = _df_cell(et, "0y", ("90daysAgo", "90daysago"))
        cur_1y = _df_cell(et, "+1y", ("current",))
        d90_1y = _df_cell(et, "+1y", ("90daysAgo", "90daysago"))
        if cur_0y is not None and d30_0y is not None and abs(d30_0y) > 1e-4:
            out["eps_rev_30d_pct"] = round((cur_0y - d30_0y) / abs(d30_0y), 4)
        if cur_0y is not None and d90_0y is not None and abs(d90_0y) > 1e-4:
            out["eps_rev_90d_pct"] = round((cur_0y - d90_0y) / abs(d90_0y), 4)
        if cur_1y is not None and d90_1y is not None and abs(d90_1y) > 1e-4:
            out["next_year_rev_90d_pct"] = round((cur_1y - d90_1y) / abs(d90_1y), 4)
    except Exception:
        pass

    try:
        er = getattr(ticker, "eps_revisions", None)
        out["up_30d"] = _safe_int(_df_cell(er, "0y", ("upLast30days", "uplast30days")))
        out["down_30d"] = _safe_int(_df_cell(er, "0y", ("downLast30days", "downlast30days")))
    except Exception:
        pass

    rev90 = out["eps_rev_90d_pct"]
    rev30 = out["eps_rev_30d_pct"]
    up30 = out["up_30d"] or 0
    down30 = out["down_30d"] or 0

    if rev90 is not None or rev30 is not None or (up30 + down30) > 0:
        if (rev90 is not None and rev90 <= -0.04) or (rev30 is not None and rev30 <= -0.025) or (down30 >= up30 + 3 and down30 >= 3):
            out["revision_trend"] = "Cutting"
        elif (rev90 is not None and rev90 >= 0.04) or (rev30 is not None and rev30 >= 0.02) or (up30 >= down30 + 3 and up30 >= 3):
            out["revision_trend"] = "Upgrading"
        else:
            out["revision_trend"] = "Stable"

    return out


def _fetch_xbrl_companyfacts(cik: str, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
    if not cik:
        return None
    now = datetime.now(timezone.utc)
    if not force_refresh:
        with _XBRL_LOCK:
            entry = _XBRL_CACHE.get(cik)
            if entry is not None:
                ts, payload = entry
                if (now - ts).total_seconds() < _XBRL_TTL_SECONDS:
                    return payload
                _XBRL_CACHE.pop(cik, None)

    url = validate_outbound_url(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        allowed_hosts={"sec.gov"},
        allow_subdomains=True,
    )
    try:
        resp = requests.get(url, headers=SEC_HEADERS, timeout=14)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict) or not data.get("facts"):
            return None
        with _XBRL_LOCK:
            while len(_XBRL_CACHE) >= _MAX_XBRL_ENTRIES:
                oldest = min(_XBRL_CACHE, key=lambda k: _XBRL_CACHE[k][0])
                _XBRL_CACHE.pop(oldest, None)
            _XBRL_CACHE[cik] = (now, data)
        return data
    except Exception:
        return None


def _extract_annual_xbrl_series(facts_root: Dict[str, Any], tags: Tuple[str, ...]) -> Dict[str, float]:
    """Extract annual 10-K duration USD values keyed by ending year, keeping latest filed value."""
    best_by_year: Dict[str, Tuple[str, float]] = {}
    facts = facts_root.get("facts") or {}
    for taxonomy in ("us-gaap", "ifrs-full"):
        tax_map = facts.get(taxonomy)
        if not isinstance(tax_map, dict):
            continue
        for tag in tags:
            concept = tax_map.get(tag)
            if not isinstance(concept, dict):
                continue
            units = (concept.get("units") or {}).get("USD") or []
            for item in units:
                if not isinstance(item, dict):
                    continue
                form = str(item.get("form") or "").upper()
                if form not in ("10-K", "10-K/A", "20-F", "20-F/A"):
                    continue
                start_s = str(item.get("start") or "")[:10]
                end_s = str(item.get("end") or "")[:10]
                val = _safe_float(item.get("val"))
                if not start_s or not end_s or val is None:
                    continue
                try:
                    dt_start = datetime.strptime(start_s, "%Y-%m-%d")
                    dt_end = datetime.strptime(end_s, "%Y-%m-%d")
                except ValueError:
                    continue
                days = (dt_end - dt_start).days
                if days < 320 or days > 390:
                    continue
                yr = end_s[:4]
                filed = str(item.get("filed") or "")
                prev = best_by_year.get(yr)
                if prev is None or filed >= prev[0]:
                    best_by_year[yr] = (filed, val)
            if len(best_by_year) >= 3:
                continue
        if len(best_by_year) >= 3:
            break
    return {yr: v for yr, (_, v) in best_by_year.items()}


def _build_yahoo_annual_history(ticker: Any) -> Tuple[List[Dict[str, Any]], List[float]]:
    history: List[Dict[str, Any]] = []
    tax_rates: List[float] = []
    try:
        fin = getattr(ticker, "financials", None)
        cf = getattr(ticker, "cashflow", None)
        if fin is None or not hasattr(fin, "empty") or fin.empty:
            return [], []

        def _row(df: Any, candidates: Tuple[str, ...], col: Any) -> Optional[float]:
            if df is None or not hasattr(df, "empty") or df.empty or col not in df.columns:
                return None
            idx_map = {str(r).strip().lower(): r for r in df.index}
            for cand in candidates:
                r = idx_map.get(cand.lower())
                if r is not None:
                    val = _safe_float(df.loc[r, col])
                    if val is not None:
                        return val
            return None

        cols = sorted(list(fin.columns))
        prev_rev: Optional[float] = None
        for col in cols:
            yr = col.strftime("%Y") if hasattr(col, "strftime") else str(col)[:4]
            rev = _row(fin, ("Total Revenue", "Operating Revenue"), col)
            gp = _row(fin, ("Gross Profit",), col)
            op_inc = _row(fin, ("Operating Income", "EBIT"), col)
            pretax = _row(fin, ("Pretax Income",), col)
            tax_exp = _row(fin, ("Tax Provision",), col)
            if pretax and pretax > 0 and tax_exp is not None and 0 <= tax_exp / pretax <= 0.45:
                tax_rates.append(tax_exp / pretax)

            ocf = _row(cf, ("Operating Cash Flow", "Total Cash From Operating Activities"), col)
            capex = _row(cf, ("Capital Expenditure", "Capital Expenditures"), col)
            fcf = (ocf - abs(capex)) if (ocf is not None and capex is not None) else _row(cf, ("Free Cash Flow",), col)

            gm = (gp / rev) if (gp is not None and rev and rev > 0) else None
            om = (op_inc / rev) if (op_inc is not None and rev and rev > 0) else None
            fcfm = (fcf / rev) if (fcf is not None and rev and rev > 0) else None
            rev_yoy = ((rev - prev_rev) / abs(prev_rev)) if (rev is not None and prev_rev and prev_rev > 0) else None
            if rev is not None:
                prev_rev = rev

            if rev is not None or op_inc is not None:
                history.append({
                    "year": yr,
                    "revenue": rev,
                    "gross_margin": round(gm, 4) if gm is not None else None,
                    "operating_margin": round(om, 4) if om is not None else None,
                    "fcf": fcf,
                    "fcf_margin": round(fcfm, 4) if fcfm is not None else None,
                    "rev_yoy": round(rev_yoy, 4) if rev_yoy is not None else None,
                })
    except Exception:
        return [], []
    return history[-10:], tax_rates


def _extract_cycle_valuation(
    symbol: str,
    ticker: Any,
    market_cap: Optional[float],
    forward_pe: Optional[float],
    force_refresh: bool = False,
    total_debt: Optional[float] = None,
    total_cash: Optional[float] = None,
) -> Dict[str, Any]:
    history: List[Dict[str, Any]] = []
    tax_rates: List[float] = []
    source = "none"

    try:
        cik = _get_cik_for_symbol(symbol)
        if cik:
            facts = _fetch_xbrl_companyfacts(cik, force_refresh=force_refresh)
            if facts:
                revs = _extract_annual_xbrl_series(
                    facts,
                    (
                        "RevenueFromContractWithCustomerExcludingAssessedTax",
                        "Revenues",
                        "SalesRevenueNet",
                        "SalesRevenueGoodsNet",
                        "RevenueFromContractWithCustomerIncludingAssessedTax",
                    ),
                )
                gps = _extract_annual_xbrl_series(facts, ("GrossProfit",))
                cors = _extract_annual_xbrl_series(
                    facts, ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")
                )
                ops = _extract_annual_xbrl_series(facts, ("OperatingIncomeLoss",))
                ocfs = _extract_annual_xbrl_series(
                    facts,
                    (
                        "NetCashProvidedByUsedInOperatingActivities",
                        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
                    ),
                )
                capexs = _extract_annual_xbrl_series(
                    facts,
                    ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
                )
                taxes = _extract_annual_xbrl_series(facts, ("IncomeTaxExpenseBenefit",))
                pretaxes = _extract_annual_xbrl_series(
                    facts,
                    (
                        "IncomeBeforeIncomeTaxesAndExtraordinaryItems",
                        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
                    ),
                )
                years = sorted(revs.keys())[-10:]
                prev_rev: Optional[float] = None
                for yr in years:
                    rev = revs.get(yr)
                    gp = gps.get(yr)
                    if gp is None and rev is not None and yr in cors:
                        gp = rev - cors[yr]
                    op = ops.get(yr)
                    ocf = ocfs.get(yr)
                    cx = capexs.get(yr)
                    fcf = (ocf - abs(cx)) if (ocf is not None and cx is not None) else None
                    pt = pretaxes.get(yr)
                    tx = taxes.get(yr)
                    if pt and pt > 0 and tx is not None and 0 <= tx / pt <= 0.45:
                        tax_rates.append(tx / pt)

                    gm = (gp / rev) if (gp is not None and rev and rev > 0) else None
                    om = (op / rev) if (op is not None and rev and rev > 0) else None
                    fcfm = (fcf / rev) if (fcf is not None and rev and rev > 0) else None
                    rev_yoy = ((rev - prev_rev) / abs(prev_rev)) if (rev is not None and prev_rev and prev_rev > 0) else None
                    if rev is not None:
                        prev_rev = rev

                    history.append({
                        "year": yr,
                        "revenue": rev,
                        "gross_margin": round(gm, 4) if gm is not None else None,
                        "operating_margin": round(om, 4) if om is not None else None,
                        "fcf": fcf,
                        "fcf_margin": round(fcfm, 4) if fcfm is not None else None,
                        "rev_yoy": round(rev_yoy, 4) if rev_yoy is not None else None,
                    })
                if len(history) >= 2:
                    source = "sec_xbrl"
                else:
                    history = []
    except Exception:
        history = []

    if not history:
        y_hist, y_tax = _build_yahoo_annual_history(ticker)
        if y_hist:
            history = y_hist
            tax_rates = y_tax
            source = "yahoo_annual"

    op_margins = [h["operating_margin"] for h in history if h.get("operating_margin") is not None]
    gross_margins = [h["gross_margin"] for h in history if h.get("gross_margin") is not None]

    current_op = op_margins[-1] if op_margins else None
    median_op = round(float(statistics.median(op_margins)), 4) if op_margins else None
    op_vs_med_bps = (
        round((current_op - median_op) * 10000.0, 1)
        if (current_op is not None and median_op is not None)
        else None
    )

    current_gm = gross_margins[-1] if gross_margins else None
    peak_gm = max(gross_margins) if gross_margins else None
    gm_off_peak_bps = (
        round((current_gm - peak_gm) * 10000.0, 1)
        if (current_gm is not None and peak_gm is not None)
        else None
    )

    latest_rev = next((h["revenue"] for h in reversed(history) if h.get("revenue") and h["revenue"] > 0), None)
    eff_tax = statistics.median(tax_rates) if tax_rates else 0.21
    eff_tax = max(0.12, min(0.28, eff_tax))

    normalized_pe: Optional[float] = None
    if market_cap and market_cap > 0 and latest_rev and latest_rev > 0 and median_op and median_op > 0:
        norm_ni = latest_rev * median_op * (1.0 - eff_tax)
        if norm_ni > 0:
            debt_val = total_debt
            cash_val = total_cash
            if debt_val is None or cash_val is None:
                try:
                    q_bs = getattr(ticker, "quarterly_balance_sheet", None)
                    if debt_val is None:
                        d_map = _find_row_series(q_bs, ("Total Debt", "Long Term Debt"))
                        if d_map:
                            debt_val = d_map[max(d_map.keys())]
                    if cash_val is None:
                        c_map = _find_row_series(
                            q_bs,
                            (
                                "Cash Cash Equivalents And Short Term Investments",
                                "Cash And Cash Equivalents",
                            ),
                        )
                        if c_map:
                            cash_val = c_map[max(c_map.keys())]
                except Exception:
                    pass
            if debt_val is not None and cash_val is not None:
                net_debt = max(0.0, float(debt_val) - float(cash_val))
                int_drag = min(norm_ni * 0.45, net_debt * 0.05 * (1.0 - eff_tax))
                equity_norm_ni = max(norm_ni * 0.40, norm_ni - int_drag)
                normalized_pe = round(market_cap / equity_norm_ni, 2)
            else:
                normalized_pe = round(market_cap / norm_ni, 2)

    cycle_pe_premium: Optional[float] = None
    if normalized_pe and forward_pe and forward_pe > 0:
        cycle_pe_premium = round((normalized_pe - forward_pe) / forward_pe, 4)

    return {
        "source": source,
        "years_analyzed": len(history),
        "current_op_margin": current_op,
        "median_op_margin": median_op,
        "op_margin_vs_median_bps": op_vs_med_bps,
        "current_gross_margin": current_gm,
        "peak_gross_margin": peak_gm,
        "gross_margin_off_peak_bps": gm_off_peak_bps,
        "forward_pe": forward_pe,
        "normalized_pe": normalized_pe,
        "cycle_pe_premium_pct": cycle_pe_premium,
        "history": history,
    }


def _yoy_from_quarterly_map(q_map: Optional[Dict[str, float]]) -> Tuple[Optional[float], List[Dict[str, Any]]]:
    if not q_map:
        return None, []
    parsed: List[Tuple[datetime, str, float]] = []
    for k, v in q_map.items():
        try:
            dt = datetime.strptime(str(k)[:10], "%Y-%m-%d")
            parsed.append((dt, str(k)[:10], float(v)))
        except (ValueError, TypeError):
            continue
    parsed.sort(key=lambda x: x[0])
    traj: List[Dict[str, Any]] = []
    for idx, (cur_dt, cur_str, cur_val) in enumerate(parsed):
        best_prev: Optional[Tuple[int, float]] = None
        for prev_dt, _, prev_val in parsed[:idx]:
            days = (cur_dt - prev_dt).days
            if 330 <= days <= 400:
                diff = abs(days - 365)
                if best_prev is None or diff < best_prev[0]:
                    best_prev = (diff, prev_val)
        if best_prev is not None and abs(best_prev[1]) > 1e-6:
            yoy = round((cur_val - best_prev[1]) / abs(best_prev[1]), 4)
            traj.append({"quarter": cur_str, "rev_yoy": yoy})
    latest = traj[-1]["rev_yoy"] if traj else None
    return latest, traj[-4:]


def _extract_balance_sheet_signals(ticker: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "rev_yoy_trajectory": [],
        "rev_accel_delta": None,
        "inventory_yoy": None,
        "receivables_yoy": None,
        "latest_rev_yoy": None,
        "inv_vs_rev_spread": None,
        "rec_vs_rev_spread": None,
        "fcf_to_net_income": None,
        "capex_to_revenue": None,
    }
    try:
        q_inc = getattr(ticker, "quarterly_income_stmt", None)
        q_bs = getattr(ticker, "quarterly_balance_sheet", None)
        q_cf = getattr(ticker, "quarterly_cashflow", None)

        rev_map = _find_row_series(q_inc, ("Total Revenue", "Operating Revenue"))
        latest_rev_yoy, rev_traj = _yoy_from_quarterly_map(rev_map)
        out["rev_yoy_trajectory"] = rev_traj
        out["latest_rev_yoy"] = latest_rev_yoy
        if len(rev_traj) >= 2:
            out["rev_accel_delta"] = round(rev_traj[-1]["rev_yoy"] - rev_traj[-2]["rev_yoy"], 4)

        inv_map = _find_row_series(q_bs, ("Inventory", "Inventories", "Total Inventory"))
        inv_yoy, _ = _yoy_from_quarterly_map(inv_map)
        out["inventory_yoy"] = inv_yoy
        if inv_yoy is not None and latest_rev_yoy is not None:
            out["inv_vs_rev_spread"] = round(inv_yoy - latest_rev_yoy, 4)

        rec_map = _find_row_series(q_bs, ("Accounts Receivable", "Receivables", "Net Receivables"))
        rec_yoy, _ = _yoy_from_quarterly_map(rec_map)
        out["receivables_yoy"] = rec_yoy
        if rec_yoy is not None and latest_rev_yoy is not None:
            out["rec_vs_rev_spread"] = round(rec_yoy - latest_rev_yoy, 4)

        ni_map = _find_row_series(q_inc, ("Net Income", "Net Income Common Stockholders"))
        ocf_map = _find_row_series(q_cf, ("Operating Cash Flow", "Total Cash From Operating Activities"))
        cx_map = _find_row_series(q_cf, ("Capital Expenditure", "Capital Expenditures"))
        fcf_map = _find_row_series(q_cf, ("Free Cash Flow",))

        if ni_map:
            last4_q = [k for k, _ in sorted(ni_map.items())[-4:]]
            ttm_ni = sum(ni_map[k] for k in last4_q)
            if fcf_map and all(k in fcf_map for k in last4_q) and ttm_ni > 0:
                ttm_fcf = sum(fcf_map[k] for k in last4_q)
                out["fcf_to_net_income"] = round(ttm_fcf / ttm_ni, 2)
            elif ocf_map and cx_map and all(k in ocf_map and k in cx_map for k in last4_q) and ttm_ni > 0:
                ttm_fcf = sum(ocf_map[k] - abs(cx_map[k]) for k in last4_q)
                out["fcf_to_net_income"] = round(ttm_fcf / ttm_ni, 2)

        if rev_map and cx_map:
            common_q = [k for k, _ in sorted(rev_map.items())[-4:] if k in cx_map]
            if len(common_q) >= 2:
                ttm_rev = sum(rev_map[k] for k in common_q)
                ttm_cx = sum(abs(cx_map[k]) for k in common_q)
                if ttm_rev > 0:
                    out["capex_to_revenue"] = round(ttm_cx / ttm_rev, 4)
    except Exception:
        pass
    return out


def _compute_durability_assessment(
    consensus: Dict[str, Any],
    cycle_val: Dict[str, Any],
    bs: Dict[str, Any],
    eco: Optional[Dict[str, Any]],
) -> Tuple[int, str, List[str], List[Dict[str, str]]]:
    score = 70
    notes: List[str] = []
    flags: List[Dict[str, str]] = []

    eps_decel = consensus.get("eps_deceleration_pp")
    if eps_decel is not None and eps_decel <= -0.25:
        score -= 14
        pp = round(eps_decel * 100)
        flags.append({
            "id": "growth_cliff",
            "label": f"Growth Cliff ({pp}pp)",
            "tone": "amber",
            "title": "Next-year (+1Y) consensus EPS growth decelerates sharply vs current year (0Y)",
        })
        notes.append(f"Consensus EPS growth drops {abs(pp)}pp from 0Y to +1Y.")
    elif eps_decel is not None and eps_decel >= 0.08:
        score += 6
        notes.append(f"Consensus EPS growth accelerates +{eps_decel * 100:.0f}pp in +1Y.")

    rev90 = consensus.get("eps_rev_90d_pct")
    if consensus.get("revision_trend") == "Cutting":
        score -= 14
        pct_str = f" ({rev90 * 100:+.1f}% 90d)" if rev90 is not None else ""
        flags.append({
            "id": "estimates_cut",
            "label": f"Est. Cut{pct_str}",
            "tone": "rose",
            "title": "90-day consensus EPS estimates are trending lower",
        })
        notes.append("Analyst EPS revisions have rolled over over the last 30–90 days.")
    elif consensus.get("revision_trend") == "Upgrading":
        score += 8
        notes.append("Analyst EPS estimates continue revising higher over 30–90 days.")

    op_bps = cycle_val.get("op_margin_vs_median_bps")
    pe_prem = cycle_val.get("cycle_pe_premium_pct")
    norm_pe = cycle_val.get("normalized_pe")
    fwd_pe = cycle_val.get("forward_pe")
    if op_bps is not None and op_bps >= 1000 and pe_prem is not None and pe_prem >= 0.30:
        next_eps_g = consensus.get("next_year_eps_growth")
        rev_trend = consensus.get("revision_trend")
        is_structural_expansion = (
            next_eps_g is not None
            and next_eps_g >= 0.15
            and rev_trend != "Cutting"
            and (eps_decel is None or eps_decel > -0.25)
        )
        score -= 6 if is_structural_expansion else 12
        flags.append({
            "id": "peak_margins",
            "label": f"Mid-Cycle P/E {norm_pe:.0f}x",
            "tone": "amber",
            "title": (
                f"Operating margin is +{op_bps:.0f} bps above multi-year median; "
                f"mid-cycle normalized P/E is {norm_pe:.1f}x vs {fwd_pe:.1f}x forward P/E"
                if norm_pe and fwd_pe
                else "Operating margin is well above multi-year median"
            ),
        })
        if is_structural_expansion:
            notes.append(
                f"Margin expansion above median (+{op_bps:.0f} bps) supported by +{next_eps_g * 100:.0f}% +1Y EPS growth."
            )
        else:
            notes.append(
                f"Peak margins mask true valuation: normalized mid-cycle P/E ~{norm_pe:.1f}x vs {fwd_pe:.1f}x forward."
                if norm_pe and fwd_pe
                else "Current operating margin is materially above multi-year median."
            )

    gm_off = cycle_val.get("gross_margin_off_peak_bps")
    if gm_off is not None and gm_off <= -200:
        score -= 10
        flags.append({
            "id": "gm_compression",
            "label": f"GM {gm_off:.0f}bps",
            "tone": "amber",
            "title": f"Gross margin is {abs(gm_off):.0f} bps below multi-year peak",
        })
        notes.append(f"Gross margin sits {abs(gm_off):.0f} bps below cycle peak.")

    inv_spread = bs.get("inv_vs_rev_spread")
    if inv_spread is not None and inv_spread >= 0.15:
        score -= 12
        flags.append({
            "id": "inv_buildup",
            "label": f"Inv > Sales (+{inv_spread * 100:.0f}pp)",
            "tone": "rose",
            "title": "Quarterly inventory YoY growth is outpacing revenue growth by >= 15pp",
        })
        notes.append(f"Inventory growth outpaces revenue growth by +{inv_spread * 100:.0f}pp.")

    rec_spread = bs.get("rec_vs_rev_spread")
    if rec_spread is not None and rec_spread >= 0.15:
        score -= 8
        flags.append({
            "id": "rec_buildup",
            "label": f"Rec > Sales (+{rec_spread * 100:.0f}pp)",
            "tone": "amber",
            "title": "Accounts receivable YoY growth exceeds revenue growth by >= 15pp",
        })
        notes.append(f"Receivables are growing +{rec_spread * 100:.0f}pp faster than revenue.")

    fcf_conv = bs.get("fcf_to_net_income")
    if fcf_conv is not None:
        if fcf_conv < 0.70:
            capex_to_rev = bs.get("capex_to_revenue")
            latest_rev_yoy = bs.get("latest_rev_yoy")
            is_growth_capex = (
                capex_to_rev is not None
                and capex_to_rev >= 0.12
                and latest_rev_yoy is not None
                and latest_rev_yoy >= 0.15
            )
            if is_growth_capex:
                score -= 4
                flags.append({
                    "id": "growth_capex_drag",
                    "label": f"CapEx Drag (FCF/NI {fcf_conv:.2f}x)",
                    "tone": "amber",
                    "title": (
                        f"TTM FCF/NI is {fcf_conv:.2f}x due to elevated growth CapEx "
                        f"({capex_to_rev * 100:.0f}% of sales with +{latest_rev_yoy * 100:.0f}% YoY revenue growth)"
                    ),
                })
                notes.append(
                    f"Growth CapEx reinvestment ({capex_to_rev * 100:.0f}% of revenue) temporarily depresses FCF/NI ({fcf_conv:.2f}x)."
                )
            else:
                score -= 10
                flags.append({
                    "id": "weak_fcf_conv",
                    "label": f"FCF/NI {fcf_conv:.2f}x",
                    "tone": "rose",
                    "title": "TTM Free Cash Flow is converting below 70% of Net Income",
                })
                notes.append(f"Weak cash conversion: TTM FCF/Net Income is {fcf_conv:.2f}x.")
        elif fcf_conv >= 0.95:
            score += 6
            notes.append(f"High earnings quality: TTM FCF converts {fcf_conv:.2f}x Net Income.")

    rev_accel = bs.get("rev_accel_delta")
    if rev_accel is not None and rev_accel <= -0.15:
        score -= 6
        notes.append(f"Quarterly YoY revenue growth slowed by {abs(rev_accel) * 100:.0f}pp QoQ.")

    if eco:
        sig = eco.get("signal")
        if sig == "Contracting":
            score -= 12
            flags.append({
                "id": "eco_contracting",
                "label": "Cust Capex Down",
                "tone": "rose",
                "title": eco.get("summary") or "Key customer capex is contracting YoY",
            })
        elif sig == "Elevated / Watch Peak":
            score -= 6
            flags.append({
                "id": "eco_peak",
                "label": "Cust Capex Peak Risk",
                "tone": "amber",
                "title": eco.get("summary") or "Customer capex intensity is historically elevated",
            })

    score = max(5, min(98, int(round(score))))
    if score >= 75:
        risk = "Low"
    elif score >= 55:
        risk = "Moderate"
    elif score >= 38:
        risk = "Elevated"
    else:
        risk = "High"

    flags.sort(key=lambda f: 0 if f["tone"] == "rose" else 1)
    return score, risk, notes[:5], flags[:4]


def get_stock_durability(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")

    now = datetime.now(timezone.utc)
    if not force_refresh:
        with _DURABILITY_LOCK:
            entry = _DURABILITY_CACHE.get(sym)
            if entry is not None:
                ts, cached = entry
                if (now - ts).total_seconds() < _DURABILITY_TTL_SECONDS:
                    try:
                        chk = conn.execute(
                            "SELECT model_updated_at, price FROM stocks WHERE symbol = ?",
                            (sym,),
                        ).fetchone()
                        if chk is not None and chk["model_updated_at"] is None:
                            _persist_durability_snapshot(
                                conn,
                                sym,
                                int(cached.get("durability_score") or 50),
                                str(cached.get("cycle_risk_level") or "Moderate"),
                                cached.get("price_target"),
                                str(cached.get("updated_at") or now.isoformat()),
                            )
                        from .pt_builder import apply_custom_pt_overlay

                        out_cached = dict(cached)
                        cur_px = _safe_float(chk["price"]) if chk is not None else None
                        out_cached["price_target"] = apply_custom_pt_overlay(
                            conn, sym, cur_px, cached.get("price_target")
                        )
                        return out_cached
                    except Exception:
                        pass
                    return cached
                _DURABILITY_CACHE.pop(sym, None)

    row = conn.execute(
        """
        SELECT symbol, yahoo_symbol, name, sector, industry, market_cap, pe_fwd, price, beta_24m,
               eps_growth_fwd, revenue_fwd, total_cash,
               price_to_cf, debt_to_fcf, lt_debt_to_cap, yield_fwd, payout_ratio, div_growth_5y,
               week52_low, week52_high, sma_200, eps_actual, eps_estimate, short_interest
        FROM stocks WHERE symbol = ?
        """,
        (sym,),
    ).fetchone()
    yahoo_sym = (row["yahoo_symbol"] or sym) if row else sym
    stock_name = row["name"] if row else None
    sector = row["sector"] if row else None
    industry = row["industry"] if row else None
    market_cap = _safe_float(row["market_cap"]) if row else None
    forward_pe = _safe_float(row["pe_fwd"]) if row else None
    current_price = _safe_float(row["price"]) if row else None
    beta = _safe_float(row["beta_24m"]) if row else None
    eps_growth_fwd = _safe_float(row["eps_growth_fwd"]) if row else None
    revenue_fwd = _safe_float(row["revenue_fwd"]) if row else None
    total_cash = _safe_float(row["total_cash"]) if row else None
    prof_total_rev: Optional[float] = None
    prof_ev_ebitda: Optional[float] = None
    prof_dict: Dict[str, Any] = {}
    try:
        prow = conn.execute(
            "SELECT profile_json FROM stock_company_profiles WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if prow and prow["profile_json"]:
            pdata = json.loads(prow["profile_json"])
            if isinstance(pdata, dict):
                prof_dict = pdata
                prof_total_rev = _safe_float(pdata.get("total_revenue"))
                prof_ev_ebitda = _safe_float(pdata.get("ev_to_ebitda"))
    except Exception:
        pass
    stock_metrics: Dict[str, Any] = {
        "price_to_cf": _safe_float(row["price_to_cf"]) if row else None,
        "debt_to_fcf": _safe_float(row["debt_to_fcf"]) if row else None,
        "lt_debt_to_cap": _safe_float(row["lt_debt_to_cap"]) if row else None,
        "yield_fwd": _safe_float(row["yield_fwd"]) if row else None,
        "payout_ratio": _safe_float(row["payout_ratio"]) if row else None,
        "div_growth_5y": _safe_float(row["div_growth_5y"]) if row else None,
        "week52_low": _safe_float(row["week52_low"]) if row else None,
        "week52_high": _safe_float(row["week52_high"]) if row else None,
        "sma_200": _safe_float(row["sma_200"]) if row else None,
        "eps_actual": _safe_float(row["eps_actual"]) if row else None,
        "eps_estimate": _safe_float(row["eps_estimate"]) if row else None,
        "short_interest": _safe_float(row["short_interest"]) if row else None,
        "revenue_fwd": revenue_fwd,
        "market_cap": market_cap,
        "total_cash": total_cash,
        "total_revenue": prof_total_rev,
        "ev_to_ebitda": prof_ev_ebitda,
        "name": stock_name,
        "profile": prof_dict,
    }

    ws_details = _peek_cached_wall_street_details(sym)
    if ws_details.get("target_mean") is None and yahoo_sym != sym:
        ws_details = _peek_cached_wall_street_details(yahoo_sym)
    wall_street_target = ws_details.get("target_mean")
    wall_street_low = ws_details.get("target_low")
    wall_street_high = ws_details.get("target_high")
    wall_street_analysts = ws_details.get("analyst_count")

    ticker = yf.Ticker(yahoo_sym)
    if (
        not sector
        or not industry
        or market_cap is None
        or current_price is None
        or wall_street_target is None
        or stock_metrics["week52_low"] is None
    ):
        try:
            info = ticker.info or {}
            sector = sector or info.get("sector")
            industry = industry or info.get("industry")
            if market_cap is None:
                market_cap = _safe_float(info.get("marketCap"))
                stock_metrics["market_cap"] = market_cap
            if stock_metrics["total_revenue"] is None:
                stock_metrics["total_revenue"] = _safe_float(info.get("totalRevenue"))
            if stock_metrics["ev_to_ebitda"] is None:
                stock_metrics["ev_to_ebitda"] = _safe_float(info.get("enterpriseToEbitda"))
            if forward_pe is None:
                forward_pe = _safe_float(info.get("forwardPE"))
            if current_price is None:
                current_price = _safe_float(info.get("currentPrice") or info.get("regularMarketPrice"))
            if beta is None:
                beta = _safe_float(info.get("beta"))
            if wall_street_target is None:
                wall_street_target = _safe_float(info.get("targetMeanPrice"))
            if wall_street_low is None:
                wall_street_low = _safe_float(info.get("targetLowPrice"))
            if wall_street_high is None:
                wall_street_high = _safe_float(info.get("targetHighPrice"))
            if wall_street_analysts is None:
                wall_street_analysts = _safe_int(info.get("numberOfAnalystOpinions"))
            if stock_metrics["week52_low"] is None:
                stock_metrics["week52_low"] = _safe_float(info.get("fiftyTwoWeekLow"))
            if stock_metrics["week52_high"] is None:
                stock_metrics["week52_high"] = _safe_float(info.get("fiftyTwoWeekHigh"))
            if stock_metrics["sma_200"] is None:
                stock_metrics["sma_200"] = _safe_float(info.get("twoHundredDayAverage"))
            if stock_metrics["short_interest"] is None:
                stock_metrics["short_interest"] = _safe_float(info.get("shortPercentOfFloat"))
            if stock_metrics["yield_fwd"] is None:
                stock_metrics["yield_fwd"] = _safe_float(info.get("dividendYield"))
        except Exception:
            pass

    with ThreadPoolExecutor(max_workers=4) as pool:
        fut_cons = pool.submit(_extract_consensus_trajectory, ticker)
        fut_bs = pool.submit(_extract_balance_sheet_signals, ticker)
        fut_cycle = pool.submit(
            _extract_cycle_valuation,
            sym,
            ticker,
            market_cap,
            forward_pe,
            force_refresh,
            None,
            total_cash,
        )
        fut_eco = pool.submit(_get_ecosystem_capex, sym, sector, industry, force_refresh)

        consensus = fut_cons.result()
        bs = fut_bs.result()
        cycle_val = fut_cycle.result()
        eco = fut_eco.result()

    score, risk, notes, flags = _compute_durability_assessment(consensus, cycle_val, bs, eco)
    price_target = _compute_price_target(
        conn=conn,
        sym=sym,
        current_price=current_price,
        beta=beta,
        forward_pe=forward_pe,
        eps_growth_fwd=eps_growth_fwd,
        sector=sector,
        industry=industry,
        wall_street_target=wall_street_target,
        wall_street_low=wall_street_low,
        wall_street_high=wall_street_high,
        wall_street_analysts=wall_street_analysts,
        consensus=consensus,
        cycle_val=cycle_val,
        bs=bs,
        eco=eco,
        cycle_risk_level=risk,
        stock_metrics=stock_metrics,
        durability_score=score,
    )

    has_signal = (
        cycle_val.get("years_analyzed", 0) > 0
        or consensus.get("revision_trend") != "Unavailable"
        or bool(bs.get("rev_yoy_trajectory"))
        or price_target is not None
    )
    if has_signal:
        _persist_durability_snapshot(conn, sym, score, risk, price_target, now.isoformat())

    target_history = get_price_target_history(conn, sym)
    cache_payload: Dict[str, Any] = {
        "symbol": sym,
        "durability_score": score,
        "cycle_risk_level": risk,
        "summary_notes": notes,
        "watchout_flags": flags,
        "consensus": consensus,
        "cycle_valuation": cycle_val,
        "balance_sheet": bs,
        "ecosystem_capex": eco,
        "price_target": price_target,
        "target_history": target_history,
        "updated_at": now.isoformat(),
    }

    if has_signal:
        with _DURABILITY_LOCK:
            expired = [
                k for k, (ts, _) in _DURABILITY_CACHE.items()
                if (now - ts).total_seconds() >= _DURABILITY_TTL_SECONDS
            ]
            for k in expired:
                _DURABILITY_CACHE.pop(k, None)
            while len(_DURABILITY_CACHE) >= _MAX_DURABILITY_ENTRIES:
                oldest = min(_DURABILITY_CACHE, key=lambda k: _DURABILITY_CACHE[k][0])
                _DURABILITY_CACHE.pop(oldest, None)
            _DURABILITY_CACHE[sym] = (now, cache_payload)

    payload = dict(cache_payload)
    try:
        from .pt_builder import apply_custom_pt_overlay

        payload["price_target"] = apply_custom_pt_overlay(
            conn, sym, current_price, price_target
        )
    except Exception:
        pass

    return payload


def _persist_durability_snapshot(
    conn: sqlite3.Connection,
    sym: str,
    score: int,
    risk: str,
    price_target: Optional[Dict[str, Any]],
    now_iso: str,
) -> None:
    try:
        cust_row = conn.execute(
            "SELECT COALESCE(model_pt_is_custom, 0) AS is_custom FROM stocks WHERE symbol = ?",
            (sym,),
        ).fetchone()
        is_custom = bool(cust_row and int(cust_row["is_custom"] or 0) == 1)

        if price_target is not None and not is_custom:
            conn.execute(
                """
                UPDATE stocks
                SET durability_score = ?,
                    cycle_risk_level = ?,
                    model_bear_target = ?,
                    model_base_target = ?,
                    model_bull_target = ?,
                    model_asymmetry_rr = ?,
                    model_updated_at = ?
                WHERE symbol = ?
                """,
                (
                    int(score),
                    risk,
                    price_target.get("bear_target"),
                    price_target.get("base_target"),
                    price_target.get("bull_target"),
                    price_target.get("asymmetry_rr"),
                    now_iso,
                    sym,
                ),
            )
            record_price_target_snapshot(conn, sym, price_target)
        else:
            conn.execute(
                """
                UPDATE stocks
                SET durability_score = ?,
                    cycle_risk_level = ?,
                    model_updated_at = ?
                WHERE symbol = ?
                """,
                (int(score), risk, now_iso, sym),
            )
        conn.commit()
    except Exception:
        pass


def refresh_valuations_batch(
    symbols: List[str],
    force_refresh: bool = False,
) -> Dict[str, Any]:
    from .db import get_alpha_connection as get_connection

    seen = set()
    clean: List[str] = []
    for s in symbols:
        sym = str(s or "").strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            clean.append(sym)
        if len(clean) >= 100:
            break

    if not clean:
        return {"refreshed": 0, "failed": 0, "symbols": []}

    def _run_one(sym: str) -> bool:
        c = get_connection()
        try:
            res = get_stock_durability(c, sym, force_refresh=force_refresh)
            return res.get("price_target") is not None
        except Exception:
            return False
        finally:
            c.close()

    ok: List[str] = []
    failed: List[str] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = {pool.submit(_run_one, sym): sym for sym in clean}
        for f in as_completed(futs):
            sym = futs[f]
            try:
                if f.result():
                    ok.append(sym)
                else:
                    failed.append(sym)
            except Exception:
                failed.append(sym)

    order = {s: i for i, s in enumerate(clean)}
    ok.sort(key=lambda s: order.get(s, 999))
    return {"refreshed": len(ok), "failed": len(failed), "symbols": ok}


_VALUATION_JOB_LOCK = threading.RLock()
_VALUATION_CANCEL_EVENT = threading.Event()
_VALUATION_JOB_STATE: Dict[str, Any] = {
    "running": False,
    "total": 0,
    "completed": 0,
    "succeeded": 0,
    "failed": 0,
    "current_symbol": None,
    "started_at": None,
    "finished_at": None,
    "cancelled": False,
}


def get_valuation_upgrade_status() -> Dict[str, Any]:
    from .db import get_alpha_connection as get_connection

    remaining = 0
    stale_count = 0
    stale_cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) FROM stocks
            WHERE in_watchlist = 1
              AND is_benchmark = 0
              AND (cycle_risk_level IS NULL OR cycle_risk_level = '')
            """
        ).fetchone()
        remaining = int(row[0]) if row else 0
        srow = conn.execute(
            """
            SELECT COUNT(*) FROM stocks
            WHERE in_watchlist = 1
              AND is_benchmark = 0
              AND cycle_risk_level IS NOT NULL
              AND cycle_risk_level != ''
              AND (model_updated_at IS NULL OR model_updated_at < ?)
            """,
            (stale_cutoff,),
        ).fetchone()
        stale_count = int(srow[0]) if srow else 0
    finally:
        conn.close()

    with _VALUATION_JOB_LOCK:
        snap = dict(_VALUATION_JOB_STATE)
    snap["remaining_baseline_count"] = remaining
    snap["stale_cycle_count"] = stale_count
    return snap


def cancel_valuation_upgrade_job() -> Dict[str, Any]:
    _VALUATION_CANCEL_EVENT.set()
    with _VALUATION_JOB_LOCK:
        if _VALUATION_JOB_STATE["running"]:
            _VALUATION_JOB_STATE["cancelled"] = True
    return get_valuation_upgrade_status()


def start_valuation_upgrade_job(
    symbols: Optional[List[str]] = None,
    limit: Optional[int] = None,
    force_refresh: bool = False,
    stale_days: Optional[int] = None,
) -> Dict[str, Any]:
    from .db import get_alpha_connection as get_connection

    with _VALUATION_JOB_LOCK:
        if _VALUATION_JOB_STATE["running"]:
            return get_valuation_upgrade_status()

    effective_force = bool(force_refresh or (stale_days is not None and stale_days > 0))
    seen = set()
    clean: List[str] = []
    if symbols:
        for s in symbols:
            sym = str(s or "").strip().upper()
            if sym and sym not in seen:
                seen.add(sym)
                clean.append(sym)
    elif stale_days is not None and stale_days > 0:
        cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=int(stale_days))).isoformat()
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT symbol FROM stocks
                WHERE in_watchlist = 1
                  AND is_benchmark = 0
                  AND cycle_risk_level IS NOT NULL
                  AND cycle_risk_level != ''
                  AND (model_updated_at IS NULL OR model_updated_at < ?)
                ORDER BY COALESCE(model_updated_at, '') ASC, COALESCE(composite_score, 0) DESC, symbol ASC
                """,
                (cutoff_iso,),
            ).fetchall()
            for r in rows:
                sym = str(r["symbol"] or "").strip().upper()
                if sym and sym not in seen:
                    seen.add(sym)
                    clean.append(sym)
        finally:
            conn.close()
    else:
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT symbol FROM stocks
                WHERE in_watchlist = 1
                  AND is_benchmark = 0
                  AND (cycle_risk_level IS NULL OR cycle_risk_level = '')
                ORDER BY COALESCE(composite_score, 0) DESC, symbol ASC
                """
            ).fetchall()
            for r in rows:
                sym = str(r["symbol"] or "").strip().upper()
                if sym and sym not in seen:
                    seen.add(sym)
                    clean.append(sym)
        finally:
            conn.close()

    if limit is not None and limit > 0:
        clean = clean[:limit]

    now_iso = datetime.now(timezone.utc).isoformat()
    if not clean:
        with _VALUATION_JOB_LOCK:
            _VALUATION_JOB_STATE.update(
                {
                    "running": False,
                    "total": 0,
                    "completed": 0,
                    "succeeded": 0,
                    "failed": 0,
                    "current_symbol": None,
                    "finished_at": now_iso,
                    "cancelled": False,
                }
            )
        return get_valuation_upgrade_status()

    _VALUATION_CANCEL_EVENT.clear()
    with _VALUATION_JOB_LOCK:
        _VALUATION_JOB_STATE.update(
            {
                "running": True,
                "total": len(clean),
                "completed": 0,
                "succeeded": 0,
                "failed": 0,
                "current_symbol": clean[0],
                "started_at": now_iso,
                "finished_at": None,
                "cancelled": False,
            }
        )

    def _run_one(sym: str) -> bool:
        if _VALUATION_CANCEL_EVENT.is_set():
            return False
        c = get_connection()
        try:
            res = get_stock_durability(c, sym, force_refresh=effective_force)
            return res.get("price_target") is not None
        except Exception:
            return False
        finally:
            c.close()

    def _worker() -> None:
        try:
            chunk_size = 6
            for i in range(0, len(clean), chunk_size):
                if _VALUATION_CANCEL_EVENT.is_set():
                    break
                chunk = clean[i : i + chunk_size]
                with _VALUATION_JOB_LOCK:
                    _VALUATION_JOB_STATE["current_symbol"] = chunk[0]
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futs = {pool.submit(_run_one, sym): sym for sym in chunk}
                    for fut in as_completed(futs):
                        sym = futs[fut]
                        if _VALUATION_CANCEL_EVENT.is_set():
                            continue
                        ok_one = False
                        try:
                            ok_one = bool(fut.result())
                        except Exception:
                            ok_one = False
                        with _VALUATION_JOB_LOCK:
                            _VALUATION_JOB_STATE["current_symbol"] = sym
                            _VALUATION_JOB_STATE["completed"] += 1
                            if ok_one:
                                _VALUATION_JOB_STATE["succeeded"] += 1
                            else:
                                _VALUATION_JOB_STATE["failed"] += 1
        finally:
            done_iso = datetime.now(timezone.utc).isoformat()
            with _VALUATION_JOB_LOCK:
                _VALUATION_JOB_STATE["running"] = False
                _VALUATION_JOB_STATE["current_symbol"] = None
                _VALUATION_JOB_STATE["finished_at"] = done_iso
                _VALUATION_JOB_STATE["cancelled"] = _VALUATION_CANCEL_EVENT.is_set()

    threading.Thread(target=_worker, daemon=True).start()
    return get_valuation_upgrade_status()
