from datetime import datetime, timedelta, timezone
import json
import os
import sqlite3
import statistics
from typing import Any, Dict, List, Optional, Tuple

import yfinance as yf

from .models import (
    PtArchetypePreset,
    PtBuilderContextResponse,
    PtBuilderInputs,
    PtBuilderOutput,
    PtCalibrationAuditItem,
    PtCustomSummaryItem,
    PtExceptionFlag,
    PtImpliedExpectations,
    PtMethodInput,
    PtMethodResult,
    PtMetricCandidate,
    PtMetricField,
    PtPeerGroupOption,
    PtSensitivityCell,
    PtSensitivityMatrix,
    PtWaterfallStep,
)
from .playbook import get_investor_profile
from .price_target import (
    _clamp,
    _compute_price_target,
    _get_peer_multiples,
    _is_valid_price_to_cf,
    _peek_cached_wall_street_details,
    _safe_float,
)
from .schema import record_price_target_snapshot

_PT_FUND_TTL_SECONDS = 86400
_METHOD_LABELS = {
    "fcf_multiple": "FCF Multiple",
    "forward_pe": "Forward P/E",
    "ev_ebitda": "EV / EBITDA",
    "ev_sales": "EV / Sales",
    "p_tbv": "P / TBV",
    "street_anchor": "Street Consensus",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_rr(price: Optional[float], bear: Optional[float], base: Optional[float]) -> Optional[float]:
    if price is None or price <= 0 or base is None or base <= 0:
        return None
    if base <= price:
        return 0.0
    if bear is not None and price > bear:
        return round((base - price) / (price - bear), 2)
    return None


def _load_company_profile(conn: sqlite3.Connection, sym: str) -> Dict[str, Any]:
    try:
        row = conn.execute(
            "SELECT profile_json FROM stock_company_profiles WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if row and row["profile_json"]:
            data = json.loads(row["profile_json"])
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _load_cached_pt_fundamentals(conn: sqlite3.Connection, sym: str) -> Dict[str, Any]:
    try:
        row = conn.execute(
            "SELECT payload_json, created_at FROM ai_cache WHERE cache_key = ?",
            (f"pt_fund:{sym}",),
        ).fetchone()
        if row and row["payload_json"]:
            data = json.loads(row["payload_json"])
            if isinstance(data, dict):
                if not data.get("fetched_at") and row["created_at"]:
                    data["fetched_at"] = str(row["created_at"])
                return data
    except Exception:
        pass
    return {}


def _is_pt_fund_fresh(live_fund: Dict[str, Any], ttl_seconds: int = _PT_FUND_TTL_SECONDS) -> bool:
    raw = live_fund.get("fetched_at")
    if not raw:
        return False
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        return age < ttl_seconds
    except Exception:
        return False


def _extract_yahoo_sbc(ticker: Any) -> Optional[float]:
    try:
        cf = getattr(ticker, "cashflow", None)
        if cf is None or not hasattr(cf, "empty") or cf.empty:
            return None
        idx_map = {str(r).strip().lower(): r for r in cf.index}
        target_row = None
        for cand in (
            "stock based compensation",
            "share based compensation",
            "stock-based compensation",
            "share-based compensation",
        ):
            if cand in idx_map:
                target_row = idx_map[cand]
                break
        if target_row is None:
            return None
        cols = sorted(list(cf.columns), reverse=True)
        for col in cols:
            v = _safe_float(cf.loc[target_row, col])
            if v is not None and v > 0:
                return v
    except Exception:
        pass
    return None


def _extract_durability_scalars(durability_payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(durability_payload, dict):
        return {}
    out: Dict[str, Any] = {}
    consensus = durability_payload.get("consensus") or {}
    cycle_val = durability_payload.get("cycle_valuation") or {}
    xbrl_hist = cycle_val.get("history") or []
    next_eps = _safe_float(consensus.get("next_year_eps"))
    if next_eps is not None and next_eps > 0:
        out["consensus_next_eps"] = next_eps
    norm_pe = _safe_float(cycle_val.get("normalized_pe"))
    if norm_pe is not None and norm_pe > 0:
        out["xbrl_norm_pe"] = norm_pe
    valid_xbrl_fcfs = [
        _safe_float(h.get("fcf"))
        for h in xbrl_hist
        if isinstance(h, dict) and _safe_float(h.get("fcf")) is not None and (_safe_float(h.get("fcf")) or 0) > 0
    ]
    if valid_xbrl_fcfs:
        out["xbrl_fcf_latest"] = valid_xbrl_fcfs[-1]
        if len(valid_xbrl_fcfs) >= 2:
            out["xbrl_fcf_3y_avg"] = sum(v for v in valid_xbrl_fcfs[-3:] if v is not None) / min(3, len(valid_xbrl_fcfs))
    return out


def _fetch_live_pt_fundamentals(
    conn: sqlite3.Connection,
    sym: str,
    yahoo_sym: str,
    durability_payload: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    out: Dict[str, Any] = {}
    warning: Optional[str] = None
    try:
        ticker = yf.Ticker(yahoo_sym or sym)
        info = ticker.info or {}
        ebitda = _safe_float(info.get("ebitda"))
        free_cf = _safe_float(info.get("freeCashflow"))
        operating_cf = _safe_float(info.get("operatingCashflow"))
        total_debt = _safe_float(info.get("totalDebt"))
        total_cash = _safe_float(info.get("totalCash"))
        shares_out = _safe_float(info.get("sharesOutstanding") or info.get("impliedSharesOutstanding"))
        ev_to_ebitda = _safe_float(info.get("enterpriseToEbitda"))
        ev_to_revenue = _safe_float(info.get("enterpriseToRevenue"))
        total_revenue = _safe_float(info.get("totalRevenue"))
        revenue_ps = _safe_float(info.get("revenuePerShare"))
        book_value = _safe_float(info.get("bookValue"))
        price_to_book = _safe_float(info.get("priceToBook"))
        target_mean = _safe_float(info.get("targetMeanPrice"))
        target_low = _safe_float(info.get("targetLowPrice"))
        target_high = _safe_float(info.get("targetHighPrice"))
        if target_mean is None or target_low is None or target_high is None:
            try:
                apt = getattr(ticker, "analyst_price_targets", None)
                if isinstance(apt, dict):
                    if target_mean is None:
                        target_mean = _safe_float(apt.get("mean") or apt.get("median"))
                    if target_low is None:
                        target_low = _safe_float(apt.get("low"))
                    if target_high is None:
                        target_high = _safe_float(apt.get("high"))
            except Exception:
                pass
        analyst_count = None
        if info.get("numberOfAnalystOpinions") is not None:
            try:
                analyst_count = int(info.get("numberOfAnalystOpinions"))
            except (TypeError, ValueError):
                analyst_count = None
        forward_eps = _safe_float(info.get("forwardEps"))
        trailing_eps = _safe_float(info.get("trailingEps"))
        trailing_pe = _safe_float(info.get("trailingPE"))
        forward_pe_live = _safe_float(info.get("forwardPE"))
        sbc = _extract_yahoo_sbc(ticker)

        out = {
            "ebitda": ebitda,
            "free_cashflow": free_cf,
            "operating_cashflow": operating_cf,
            "total_debt": total_debt,
            "total_cash": total_cash,
            "shares_out": shares_out,
            "ev_to_ebitda": ev_to_ebitda,
            "ev_to_revenue": ev_to_revenue,
            "total_revenue": total_revenue,
            "revenue_ps": revenue_ps,
            "book_value": book_value,
            "price_to_book": price_to_book,
            "target_mean": target_mean,
            "target_low": target_low,
            "target_high": target_high,
            "analyst_count": analyst_count,
            "forward_eps": forward_eps,
            "trailing_eps": trailing_eps,
            "trailing_pe": trailing_pe,
            "forward_pe": forward_pe_live,
            "sbc": sbc,
            "fetched_at": now_iso,
        }
    except Exception as exc:
        warning = f"Live fundamentals refresh skipped ({type(exc).__name__}); using cached snapshot."
        out = {"fetched_at": now_iso}

    # Merge Finnhub free-tier basic metrics & 5Y historical medians when configured
    try:
        from .finnhub import fetch_finnhub_basic_metrics, resolve_finnhub_api_key

        fh_key = resolve_finnhub_api_key(conn)
        if fh_key:
            fh_metrics = fetch_finnhub_basic_metrics(sym, fh_key, conn=conn)
            for k, v in fh_metrics.items():
                if k.startswith("hist_5y_"):
                    out[k] = v
                else:
                    out[f"finnhub_{k}"] = v
    except Exception:
        pass

    # Merge persisted SEC XBRL / durability scalars when available
    for k, v in _extract_durability_scalars(durability_payload).items():
        out[k] = v

    if any(v is not None for k, v in out.items() if k != "fetched_at"):
        try:
            conn.execute(
                """
                INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
                VALUES (?, ?, 'yfinance+finnhub', ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    model_used = excluded.model_used,
                    created_at = excluded.created_at
                """,
                (f"pt_fund:{sym}", json.dumps(out), now_iso),
            )
            conn.commit()
        except Exception:
            pass
    elif not warning:
        warning = "Live provider returned empty fundamentals; using local snapshot."
    return out, warning


def _peek_cached_durability_payload(sym: str) -> Optional[Dict[str, Any]]:
    try:
        from .durability import _DURABILITY_CACHE, _DURABILITY_LOCK

        with _DURABILITY_LOCK:
            entry = _DURABILITY_CACHE.get(sym)
            if entry is not None and isinstance(entry[1], dict):
                return entry[1]
    except Exception:
        pass
    return None


def _list_peer_groups(conn: sqlite3.Connection) -> List[PtPeerGroupOption]:
    try:
        rows = conn.execute(
            """
            SELECT s.sector, s.industry, s.pe_fwd, s.price_to_cf, s.market_cap, p.profile_json
            FROM stocks s
            LEFT JOIN stock_company_profiles p ON p.symbol = s.symbol
            WHERE s.is_benchmark = 0
            """
        ).fetchall()
    except sqlite3.OperationalError:
        rows = conn.execute(
            """
            SELECT sector, industry, pe_fwd, price_to_cf, market_cap, NULL AS profile_json
            FROM stocks
            WHERE is_benchmark = 0
            """
        ).fetchall()

    sec_pe: Dict[str, List[float]] = {}
    sec_pcf: Dict[str, List[float]] = {}
    sec_ev: Dict[str, List[float]] = {}
    sec_evs: Dict[str, List[float]] = {}
    sec_pb: Dict[str, List[float]] = {}
    sec_cnt: Dict[str, int] = {}
    ind_pe: Dict[str, List[float]] = {}
    ind_pcf: Dict[str, List[float]] = {}
    ind_ev: Dict[str, List[float]] = {}
    ind_evs: Dict[str, List[float]] = {}
    ind_pb: Dict[str, List[float]] = {}
    ind_cnt: Dict[str, int] = {}
    ind_label_map: Dict[str, str] = {}
    sec_label_map: Dict[str, str] = {}

    for r in rows:
        sec = (r["sector"] or "").strip()
        ind = (r["industry"] or "").strip()
        pe = _safe_float(r["pe_fwd"])
        pcf = _safe_float(r["price_to_cf"])
        mcap = _safe_float(r["market_cap"])
        ev_ebitda: Optional[float] = None
        pb: Optional[float] = None
        ev_sales: Optional[float] = None
        raw_pj = r["profile_json"]
        if raw_pj:
            try:
                pj = json.loads(raw_pj)
                if isinstance(pj, dict):
                    ev_ebitda = _safe_float(pj.get("ev_to_ebitda"))
                    pb = _safe_float(pj.get("price_to_book"))
                    tot_rev = _safe_float(pj.get("total_revenue"))
                    if mcap and mcap > 0 and tot_rev and tot_rev > 0:
                        ev_sales = mcap / tot_rev
            except Exception:
                pass

        if sec:
            sk = sec.lower()
            sec_label_map.setdefault(sk, sec)
            sec_cnt[sk] = sec_cnt.get(sk, 0) + 1
            if pe is not None and 4.0 < pe < 90.0:
                sec_pe.setdefault(sk, []).append(pe)
            if _is_valid_price_to_cf(pcf, pe) and pcf < 80.0:
                sec_pcf.setdefault(sk, []).append(pcf)
            if ev_ebitda is not None and 3.0 <= ev_ebitda <= 45.0:
                sec_ev.setdefault(sk, []).append(ev_ebitda)
            if ev_sales is not None and 0.3 <= ev_sales <= 30.0:
                sec_evs.setdefault(sk, []).append(ev_sales)
            if pb is not None and 0.3 <= pb <= 15.0:
                sec_pb.setdefault(sk, []).append(pb)
        if ind:
            ik = ind.lower()
            ind_label_map.setdefault(ik, ind)
            ind_cnt[ik] = ind_cnt.get(ik, 0) + 1
            if pe is not None and 4.0 < pe < 90.0:
                ind_pe.setdefault(ik, []).append(pe)
            if _is_valid_price_to_cf(pcf, pe) and pcf < 80.0:
                ind_pcf.setdefault(ik, []).append(pcf)
            if ev_ebitda is not None and 3.0 <= ev_ebitda <= 45.0:
                ind_ev.setdefault(ik, []).append(ev_ebitda)
            if ev_sales is not None and 0.3 <= ev_sales <= 30.0:
                ind_evs.setdefault(ik, []).append(ev_sales)
            if pb is not None and 0.3 <= pb <= 15.0:
                ind_pb.setdefault(ik, []).append(pb)

    options: List[PtPeerGroupOption] = []
    for ik, label in sorted(ind_label_map.items(), key=lambda x: x[1].lower()):
        pe_vals = ind_pe.get(ik, [])
        pcf_vals = ind_pcf.get(ik, [])
        ev_vals = ind_ev.get(ik, [])
        evs_vals = ind_evs.get(ik, [])
        pb_vals = ind_pb.get(ik, [])
        if ind_cnt.get(ik, 0) < 2 and not pe_vals:
            continue
        med_pe = round(_clamp(float(statistics.median(pe_vals)), 8.0, 40.0), 1) if pe_vals else 20.0
        med_pcf = round(_clamp(float(statistics.median(pcf_vals)), 6.0, 32.0), 1) if pcf_vals else 15.0
        med_ev = (
            round(_clamp(float(statistics.median(ev_vals)), 5.0, 32.0), 1)
            if ev_vals
            else round(_clamp(med_pe * 0.72, 6.0, 28.0), 1)
        )
        med_evs = round(_clamp(float(statistics.median(evs_vals)), 1.0, 18.0), 1) if evs_vals else 4.0
        med_pb = round(_clamp(float(statistics.median(pb_vals)), 0.6, 6.0), 2) if pb_vals else 1.8
        options.append(
            PtPeerGroupOption(
                key=f"industry:{label}",
                label=f"{label} (Industry)",
                scope="Industry",
                count=ind_cnt.get(ik, 0),
                median_pe=med_pe,
                median_pcf=med_pcf,
                median_ev_ebitda=med_ev,
                median_ev_sales=med_evs,
                median_p_tbv=med_pb,
            )
        )

    for sk, label in sorted(sec_label_map.items(), key=lambda x: x[1].lower()):
        pe_vals = sec_pe.get(sk, [])
        pcf_vals = sec_pcf.get(sk, [])
        ev_vals = sec_ev.get(sk, [])
        evs_vals = sec_evs.get(sk, [])
        pb_vals = sec_pb.get(sk, [])
        med_pe = round(_clamp(float(statistics.median(pe_vals)), 8.0, 40.0), 1) if pe_vals else 20.0
        med_pcf = round(_clamp(float(statistics.median(pcf_vals)), 6.0, 32.0), 1) if pcf_vals else 15.0
        med_ev = (
            round(_clamp(float(statistics.median(ev_vals)), 5.0, 32.0), 1)
            if ev_vals
            else round(_clamp(med_pe * 0.72, 6.0, 28.0), 1)
        )
        med_evs = round(_clamp(float(statistics.median(evs_vals)), 1.0, 18.0), 1) if evs_vals else 4.0
        med_pb = round(_clamp(float(statistics.median(pb_vals)), 0.6, 6.0), 2) if pb_vals else 1.8
        options.append(
            PtPeerGroupOption(
                key=f"sector:{label}",
                label=f"{label} (Sector)",
                scope="Sector",
                count=sec_cnt.get(sk, 0),
                median_pe=med_pe,
                median_pcf=med_pcf,
                median_ev_ebitda=med_ev,
                median_ev_sales=med_evs,
                median_p_tbv=med_pb,
            )
        )
    return options


def _estimate_algo_haircut_pct(
    algo_pt: Optional[Dict[str, Any]],
    cycle_risk_level: Optional[str],
    durability_score: Optional[int],
    forward_pe: Optional[float],
    peer_median_pe: float,
) -> float:
    if algo_pt and algo_pt.get("peak_cycle_haircut_applied"):
        if cycle_risk_level == "High":
            return 28.0
        if cycle_risk_level == "Elevated":
            return 18.0
        return 10.0
    if cycle_risk_level == "High":
        return 22.0
    if cycle_risk_level == "Elevated":
        return 15.0
    if durability_score is not None and durability_score <= 50:
        return 10.0
    if (
        forward_pe is not None
        and 0.0 < forward_pe < 8.0
        and peer_median_pe > 0
        and forward_pe < peer_median_pe * 0.45
    ):
        return 15.0
    return 0.0


def _build_input_cascade(
    row: sqlite3.Row,
    durability_payload: Optional[Dict[str, Any]],
    live_fund: Dict[str, Any],
    ws_details: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, PtMetricField], float, str, Optional[float], Optional[float], Optional[float], Optional[float], Optional[int]]:
    prof = profile or {}
    price = _safe_float(row["price"]) or 0.0
    market_cap = _safe_float(row["market_cap"])
    forward_pe = _safe_float(row["pe_fwd"])
    price_to_cf = _safe_float(row["price_to_cf"])
    eps_growth_fwd = _safe_float(row["eps_growth_fwd"])
    ebitda_growth_fwd = _safe_float(row["ebitda_fwd"])
    revenue_growth_fwd = _safe_float(row["revenue_fwd"])
    eps_estimate = _safe_float(row["eps_estimate"])
    eps_actual = _safe_float(row["eps_actual"])
    debt_to_fcf = _safe_float(row["debt_to_fcf"])
    total_cash = _safe_float(row["total_cash"])

    shares_out = _safe_float(live_fund.get("shares_out"))
    if (shares_out is None or shares_out <= 0) and market_cap and price > 0:
        shares_out = market_cap / price

    consensus = (durability_payload or {}).get("consensus") or {}
    cycle_val = (durability_payload or {}).get("cycle_valuation") or {}
    xbrl_hist = cycle_val.get("history") or []

    # 1. FCF / share cascade (true FCF first; OCF proxy last and explicitly labeled)
    fcf_cands: List[PtMetricCandidate] = []
    live_fcf = _safe_float(live_fund.get("free_cashflow"))
    prof_fcf = _safe_float(prof.get("free_cashflow"))
    fh_pfcf = _safe_float(live_fund.get("finnhub_pfcf_ttm"))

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
            ntm_fcf_ps = round(true_ttm_fcf_ps * (1.0 + _clamp(eps_growth_fwd, -0.25, 0.35)), 2)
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
        _safe_float(h.get("fcf"))
        for h in xbrl_hist
        if isinstance(h, dict) and _safe_float(h.get("fcf")) is not None and (_safe_float(h.get("fcf")) or 0) > 0
    ]
    xbrl_latest_total = valid_xbrl_fcfs[-1] if valid_xbrl_fcfs else _safe_float(live_fund.get("xbrl_fcf_latest"))
    xbrl_3y_total = (
        (sum(v for v in valid_xbrl_fcfs[-3:] if v is not None) / min(3, len(valid_xbrl_fcfs)))
        if len(valid_xbrl_fcfs) >= 2
        else _safe_float(live_fund.get("xbrl_fcf_3y_avg"))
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
    if _is_valid_price_to_cf(price_to_cf, forward_pe) and price > 0:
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
    next_eps = _safe_float(consensus.get("next_year_eps")) or _safe_float(live_fund.get("consensus_next_eps"))
    if next_eps is not None and next_eps > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"Consensus +1Y EPS (${next_eps:.2f})",
                value=round(next_eps, 2),
                source="NTM",
                note="Next fiscal year consensus EPS",
            )
        )
    live_fwd_eps = _safe_float(live_fund.get("forward_eps"))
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
    fh_norm_eps = _safe_float(live_fund.get("finnhub_eps_normalized_annual"))
    if fh_norm_eps is not None and fh_norm_eps > 0:
        eps_cands.append(
            PtMetricCandidate(
                label=f"Finnhub Norm EPS (${fh_norm_eps:.2f})",
                value=round(fh_norm_eps, 2),
                source="Normalized",
                note="Finnhub normalized annual EPS",
            )
        )
    norm_pe = _safe_float(cycle_val.get("normalized_pe")) or _safe_float(live_fund.get("xbrl_norm_pe"))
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
    live_debt = _safe_float(live_fund.get("total_debt"))
    live_cash = _safe_float(live_fund.get("total_cash"))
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
    live_ebitda = _safe_float(live_fund.get("ebitda"))
    fh_ebitda_ps = _safe_float(live_fund.get("finnhub_ebitda_ps_ttm"))
    prof_ev_ebitda = _safe_float(prof.get("ev_to_ebitda"))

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
            ntm_eb_ps = round(ttm_eb_ps * (1.0 + _clamp(ebitda_growth_fwd, -0.25, 0.40)), 2)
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
    live_rev_ps = _safe_float(live_fund.get("revenue_ps"))
    if (live_rev_ps is None or live_rev_ps <= 0) and shares_out and shares_out > 0:
        live_tot_rev = _safe_float(live_fund.get("total_revenue"))
        if live_tot_rev is not None and live_tot_rev > 0:
            live_rev_ps = live_tot_rev / shares_out
    fh_rev_ps = _safe_float(live_fund.get("finnhub_revenue_ps_ttm"))
    prof_tot_rev = _safe_float(prof.get("total_revenue"))
    prof_rev_ps = (prof_tot_rev / shares_out) if (prof_tot_rev is not None and prof_tot_rev > 0 and shares_out and shares_out > 0) else None

    ttm_rev_ps = live_rev_ps or fh_rev_ps or prof_rev_ps
    rev_label = (
        "Yahoo TTM Rev/sh"
        if live_rev_ps
        else ("Finnhub TTM Rev/sh" if fh_rev_ps else "Profile TTM Rev/sh")
    )
    if ttm_rev_ps is not None and ttm_rev_ps > 0:
        if revenue_growth_fwd is not None:
            ntm_rev_ps = round(ttm_rev_ps * (1.0 + _clamp(revenue_growth_fwd, -0.25, 0.50)), 2)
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
    fh_tbv_ps = _safe_float(live_fund.get("finnhub_tangible_book_ps"))
    if fh_tbv_ps is not None and fh_tbv_ps > 0:
        tbv_cands.append(
            PtMetricCandidate(
                label=f"Finnhub TBV/sh (${fh_tbv_ps:.2f})",
                value=round(fh_tbv_ps, 2),
                source="TTM Fallback",
                note="Tangible book value per share (Finnhub)",
            )
        )
    live_bv = _safe_float(live_fund.get("book_value"))
    fh_bv = _safe_float(live_fund.get("finnhub_book_value_ps"))
    prof_pb = _safe_float(prof.get("price_to_book"))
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
        _safe_float(live_fund.get("target_mean"))
        or _safe_float(ws_details.get("target_mean"))
        or _safe_float(((durability_payload or {}).get("price_target") or {}).get("wall_street_target"))
    )
    street_low = _safe_float(live_fund.get("target_low")) or _safe_float(ws_details.get("target_low"))
    street_high = _safe_float(live_fund.get("target_high")) or _safe_float(ws_details.get("target_high"))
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
    sbc_total = _safe_float(live_fund.get("sbc"))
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
        label = m.label or _METHOD_LABELS.get(mid, mid)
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
                    nd_sign = f"- ${abs(net_debt):.2f}" if net_debt >= 0 else f"+ ${abs(net_debt):.2f}"
                    formula_text = f"${ebitda:.2f} EBITDA/sh × {mult:.1f}x {nd_sign} NetDebt"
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
                    nd_sign = f"- ${abs(net_debt):.2f}" if net_debt >= 0 else f"+ ${abs(net_debt):.2f}"
                    formula_text = f"${rev:.2f} Rev/sh × {mult:.2f}x {nd_sign} NetDebt"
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
) -> PtBuilderOutput:
    methods, raw_blended_pt, unavailable_enabled = _evaluate_methods_for_scale(inputs, 1.0, 0.0)

    haircut_pct = _clamp(float(inputs.cyclical_haircut_pct or 0.0), 0.0, 60.0)
    mos_pct = _clamp(float(inputs.mos_discount_pct or 0.0), 0.0, 50.0)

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

        bear_spread = _clamp(float(inputs.bear_spread_pct or 20.0), 5.0, 60.0)
        bull_spread = _clamp(float(inputs.bull_spread_pct or 22.0), 5.0, 80.0)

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
            asymmetry_rr = _safe_rr(current_price, bear_pt, final_base_pt)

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

    if inputs.fcf_per_share is None or inputs.fcf_per_share <= 0:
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

    expectations = _compute_expectations(
        current_price=current_price,
        final_base_pt=final_base_pt,
        eff_min_upside=eff_min_upside,
        methods=methods,
        net_debt_per_share=float(inputs.net_debt_per_share or 0.0),
        eps_growth_fwd=eps_growth_fwd,
    )

    # 2D Sensitivity Matrix: rows = growth/input scale (-20%..+20%), cols = multiple delta (-4x..+4x)
    growth_deltas = [-20.0, -10.0, 0.0, 10.0, 20.0]
    multiple_deltas = [-4.0, -2.0, 0.0, 2.0, 4.0]
    cells: List[List[PtSensitivityCell]] = []
    for g_pct in growth_deltas:
        row_cells: List[PtSensitivityCell] = []
        scale = 1.0 + g_pct / 100.0
        for m_delta in multiple_deltas:
            _, cell_raw, _ = _evaluate_methods_for_scale(inputs, scale, m_delta)
            if cell_raw is not None and cell_raw > 0:
                cell_pt = round(cell_raw * (1.0 - haircut_pct / 100.0) * (1.0 - mos_pct / 100.0), 2)
                if current_price > 0:
                    up = round((cell_pt - current_price) / current_price, 4)
                    if cell_pt < current_price:
                        zone = "below_price"
                    elif up < 0.12:
                        zone = "near_price"
                    elif up < 0.30:
                        zone = "entry_zone"
                    else:
                        zone = "strong_upside"
                else:
                    up = None
                    zone = "near_price"
            else:
                cell_pt = None
                up = None
                zone = "na"
            row_cells.append(
                PtSensitivityCell(
                    growth_delta_pct=g_pct,
                    multiple_delta=m_delta,
                    pt=cell_pt,
                    upside_pct=up,
                    zone=zone,
                )
            )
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
    )


def _compute_algo_snapshot_offline(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    durability_payload: Optional[Dict[str, Any]],
    ws_details: Dict[str, Any],
    live_fund: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    sym = str(row["symbol"]).upper()
    if durability_payload and durability_payload.get("price_target"):
        # If cache has overlay already, fallback to raw calculation
        cached_pt = dict(durability_payload["price_target"])
        if not cached_pt.get("is_custom"):
            return cached_pt

    price = _safe_float(row["price"])
    if price is None or price <= 0:
        return None
    forward_pe = _safe_float(row["pe_fwd"])
    beta = _safe_float(row["beta_24m"])
    eps_growth_fwd = _safe_float(row["eps_growth_fwd"])
    sector = row["sector"]
    industry = row["industry"]
    cycle_risk_level = (
        (durability_payload or {}).get("cycle_risk_level")
        or row["cycle_risk_level"]
        or "Moderate"
    )
    durability_score = (
        (durability_payload or {}).get("durability_score")
        or row["durability_score"]
    )
    consensus = (durability_payload or {}).get("consensus") or {
        "next_year_eps": _safe_float(row["eps_estimate"]),
        "cur_year_eps": _safe_float(row["eps_actual"]),
        "revision_trend": "Unavailable",
    }
    cycle_val = (durability_payload or {}).get("cycle_valuation") or {"years_analyzed": 0}
    bs = (durability_payload or {}).get("balance_sheet") or {}
    eco = (durability_payload or {}).get("ecosystem_capex")
    metrics = {
        "price_to_cf": _safe_float(row["price_to_cf"]),
        "debt_to_fcf": _safe_float(row["debt_to_fcf"]),
        "lt_debt_to_cap": _safe_float(row["lt_debt_to_cap"]),
        "yield_fwd": _safe_float(row["yield_fwd"]),
        "payout_ratio": _safe_float(row["payout_ratio"]),
        "week52_low": _safe_float(row["week52_low"]),
        "week52_high": _safe_float(row["week52_high"]),
        "sma_200": _safe_float(row["sma_200"]),
        "eps_actual": _safe_float(row["eps_actual"]),
        "eps_estimate": _safe_float(row["eps_estimate"]),
        "short_interest": _safe_float(row["short_interest"]),
    }
    ws_mean = _safe_float(live_fund.get("target_mean")) or _safe_float(ws_details.get("target_mean"))
    ws_low = _safe_float(live_fund.get("target_low")) or _safe_float(ws_details.get("target_low"))
    ws_high = _safe_float(live_fund.get("target_high")) or _safe_float(ws_details.get("target_high"))
    ws_cnt = live_fund.get("analyst_count") or ws_details.get("analyst_count")

    return _compute_price_target(
        conn=conn,
        sym=sym,
        current_price=price,
        beta=beta,
        forward_pe=forward_pe,
        eps_growth_fwd=eps_growth_fwd,
        sector=sector,
        industry=industry,
        wall_street_target=ws_mean,
        wall_street_low=ws_low,
        wall_street_high=ws_high,
        wall_street_analysts=ws_cnt,
        consensus=consensus,
        cycle_val=cycle_val,
        bs=bs,
        eco=eco,
        cycle_risk_level=cycle_risk_level,
        stock_metrics=metrics,
        durability_score=durability_score,
    )


def _detect_valuation_archetype(
    row: sqlite3.Row,
    cycle_risk_level: Optional[str],
    durability_score: Optional[int],
) -> Tuple[str, str, str]:
    sector = str(row["sector"] or "").strip()
    industry = str(row["industry"] or "").strip()
    sec_l = sector.lower()
    ind_l = industry.lower()
    eps_g = _safe_float(row["eps_growth_fwd"])
    rev_g = _safe_float(row["revenue_fwd"])
    yield_fwd = _safe_float(row["yield_fwd"])
    beta = _safe_float(row["beta_24m"])

    is_bank_fin = (
        ("financial" in sec_l and not any(k in ind_l for k in ("credit services", "financial data", "stock exchanges")))
        or any(k in ind_l for k in ("bank", "insurance", "mortgage", "reit", "capital markets", "asset management"))
    )
    if is_bank_fin:
        return (
            "financials",
            "Financials / Banks",
            "Financial institutions exclude EV/EBITDA & raw FCF; weighted 55% Forward P/E, 30% P/TBV, 15% Street.",
        )

    cyc_words = ("semiconductor", "steel", "oil", "gas", "mining", "metal", "auto", "airline", "chemical", "machinery", "equipment")
    if (
        cycle_risk_level in ("Elevated", "High")
        or sec_l in ("energy", "basic materials", "industrials")
        or any(w in ind_l for w in cyc_words)
    ):
        cyc_label = f"{cycle_risk_level} cycle risk" if cycle_risk_level in ("Elevated", "High") else (sector or industry)
        return (
            "cyclical",
            "Cyclical / Industrial",
            f"Cyclical profile ({cyc_label}): emphasizes mid-cycle EV/EBITDA (35%) and Forward P/E (30%).",
        )

    if sec_l in ("utilities", "real estate", "consumer defensive") or (
        yield_fwd is not None and yield_fwd >= 0.032 and (beta is None or beta <= 0.85)
    ):
        return (
            "defensive_income",
            "Defensive / Income",
            "Lower-beta cash return profile: balanced FCF/P/E/EV-EBITDA lenses with tighter bear/bull spreads.",
        )

    if (eps_g is not None and eps_g >= 0.22) or (rev_g is not None and rev_g >= 0.18):
        return (
            "high_growth",
            "High-Growth Secular",
            "Rapid earnings/revenue compounding: prioritizes FCF Multiple (40%) and Forward P/E (35%) with wider bull band.",
        )

    return (
        "compounder_garp",
        "Compounder / GARP",
        "Balanced multi-lens GARP weighting across FCF Multiple (40%), Forward P/E (35%), EV/EBITDA (15%), Street (10%).",
    )


def _compute_volatility_spreads(
    price: float,
    beta: Optional[float],
    week52_low: Optional[float],
    week52_high: Optional[float],
    cycle_risk_level: Optional[str],
    archetype_key: str,
) -> Tuple[float, float]:
    b = beta if (beta is not None and 0.3 <= beta <= 3.0) else 1.1
    beta_scale = _clamp(b / 1.1, 0.65, 1.85)
    if (
        price > 0
        and week52_low is not None
        and week52_high is not None
        and week52_high > week52_low
        and week52_low > 0
    ):
        range_scale = _clamp(((week52_high - week52_low) / price) / 0.45, 0.65, 1.75)
        vol_factor = _clamp(0.55 * beta_scale + 0.45 * range_scale, 0.65, 1.65)
    else:
        vol_factor = _clamp(beta_scale, 0.65, 1.55)

    bear_spread = round(_clamp(18.0 * vol_factor, 10.0, 38.0), 0)
    bull_spread = round(_clamp(20.0 * vol_factor, 12.0, 44.0), 0)

    if cycle_risk_level in ("Elevated", "High") or archetype_key == "cyclical":
        bear_spread = min(38.0, bear_spread + 4.0)
    if archetype_key == "high_growth":
        bull_spread = min(44.0, bull_spread + 4.0)
    elif archetype_key == "defensive_income":
        bear_spread = max(10.0, bear_spread - 3.0)
        bull_spread = max(12.0, bull_spread - 3.0)
    elif archetype_key == "financials":
        bear_spread = min(38.0, bear_spread + 2.0)

    return float(bear_spread), float(bull_spread)


def _build_archetype_presets(
    raw_peer: PtPeerGroupOption,
    base_bear_spread: float,
    base_bull_spread: float,
    fcf_per_share: Optional[float] = None,
) -> List[PtArchetypePreset]:
    fcf_mult = round(_clamp(raw_peer.median_pcf * 1.15, 8.0, 42.0), 1)
    pe_mult = round(raw_peer.median_pe, 1)
    ev_mult = round(raw_peer.median_ev_ebitda, 1)
    evs_mult = round(_clamp(raw_peer.median_ev_sales, 1.0, 18.0), 2)
    ptbv_mult = round(_clamp(raw_peer.median_p_tbv, 0.6, 6.0), 2)
    pre_fcf = fcf_per_share is None or fcf_per_share <= 0

    high_growth_methods = (
        [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=False, weight=0.0, target_multiple=round(_clamp(fcf_mult * 1.05, 10.0, 45.0), 1)),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=round(_clamp(pe_mult * 1.05, 10.0, 42.0), 1)),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=False, weight=0.0, target_multiple=ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=True, weight=45.0, target_multiple=evs_mult),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=20.0, target_multiple=None),
        ]
        if pre_fcf
        else [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=40.0, target_multiple=round(_clamp(fcf_mult * 1.05, 10.0, 45.0), 1)),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=round(_clamp(pe_mult * 1.05, 10.0, 42.0), 1)),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=15.0, target_multiple=ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=10.0, target_multiple=None),
        ]
    )

    return [
        PtArchetypePreset(
            key="compounder_garp",
            label="Compounder / GARP",
            description="Balanced 40% FCF / 35% P/E / 15% EV-EBITDA / 10% Street.",
            methods=[
                PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=40.0, target_multiple=fcf_mult),
                PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=pe_mult),
                PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=15.0, target_multiple=ev_mult),
                PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
                PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
                PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=10.0, target_multiple=None),
            ],
            recommended_bear_spread_pct=round(_clamp(base_bear_spread, 10.0, 38.0), 0),
            recommended_bull_spread_pct=round(_clamp(base_bull_spread, 12.0, 44.0), 0),
        ),
        PtArchetypePreset(
            key="high_growth",
            label="High-Growth",
            description=(
                "Pre-FCF growth mode: 45% EV/Sales / 35% P/E / 20% Street."
                if pre_fcf
                else "40% FCF / 35% P/E / 15% EV-EBITDA / 10% Street with wider upside band."
            ),
            methods=high_growth_methods,
            recommended_bear_spread_pct=round(_clamp(base_bear_spread + 2.0, 10.0, 40.0), 0),
            recommended_bull_spread_pct=round(_clamp(base_bull_spread + 4.0, 14.0, 46.0), 0),
        ),
        PtArchetypePreset(
            key="cyclical",
            label="Cyclical",
            description="35% EV/EBITDA / 30% P/E / 25% FCF / 10% Street for capital-intensive cycles.",
            methods=[
                PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=25.0, target_multiple=round(_clamp(fcf_mult * 0.90, 7.0, 36.0), 1)),
                PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=30.0, target_multiple=round(_clamp(pe_mult * 0.90, 8.0, 34.0), 1)),
                PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=35.0, target_multiple=round(_clamp(ev_mult * 0.95, 6.0, 26.0), 1)),
                PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
                PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
                PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=10.0, target_multiple=None),
            ],
            recommended_bear_spread_pct=round(_clamp(base_bear_spread + 4.0, 14.0, 40.0), 0),
            recommended_bull_spread_pct=round(_clamp(base_bull_spread, 14.0, 44.0), 0),
        ),
        PtArchetypePreset(
            key="financials",
            label="Financials / Banks",
            description="Disables EV/EBITDA & raw FCF; focuses 55% Forward P/E + 30% P/TBV + 15% Street.",
            methods=[
                PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=False, weight=0.0, target_multiple=fcf_mult),
                PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=55.0, target_multiple=pe_mult),
                PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=False, weight=0.0, target_multiple=ev_mult),
                PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
                PtMethodInput(id="p_tbv", label="P / TBV", enabled=True, weight=30.0, target_multiple=ptbv_mult),
                PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=15.0, target_multiple=None),
            ],
            recommended_bear_spread_pct=round(_clamp(base_bear_spread + 2.0, 12.0, 36.0), 0),
            recommended_bull_spread_pct=round(_clamp(base_bull_spread, 12.0, 38.0), 0),
        ),
        PtArchetypePreset(
            key="defensive_income",
            label="Defensive / Income",
            description="35% FCF / 35% P/E / 20% EV-EBITDA / 10% Street with tighter defensive bands.",
            methods=[
                PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=35.0, target_multiple=fcf_mult),
                PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=pe_mult),
                PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=20.0, target_multiple=ev_mult),
                PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
                PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
                PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=10.0, target_multiple=None),
            ],
            recommended_bear_spread_pct=round(_clamp(base_bear_spread - 3.0, 10.0, 30.0), 0),
            recommended_bull_spread_pct=round(_clamp(base_bull_spread - 3.0, 12.0, 32.0), 0),
        ),
    ]


def _compute_macro_mos_suggestion(
    conn: sqlite3.Connection,
    sector: Optional[str],
) -> Tuple[Optional[str], Optional[str], float, str]:
    macro: Optional[Dict[str, Any]] = None
    stance: Optional[str] = None
    quad: Optional[str] = None
    try:
        from .macro_engine import get_cached_macro_horizon, get_macro_sector_stance

        macro = get_cached_macro_horizon(conn)
        if isinstance(macro, dict):
            quad = str(macro.get("quadrant") or "") or None
            stance = get_macro_sector_stance(sector, macro)
    except Exception:
        pass

    if not quad:
        return None, None, 0.0, "No cached Macro Horizon regime; default 0% MOS buffer."

    base_map = {
        "Contraction": 8.0,
        "Stagflation": 6.0,
        "Reflation": 2.0,
        "Expansion": 0.0,
    }
    suggested = base_map.get(quad, 0.0)
    parts: List[str] = [f"{quad} (+{suggested:.0f}%)" if suggested > 0 else f"{quad} (0%)"]
    if stance == "headwind":
        suggested += 4.0
        parts.append("Sector Headwind (+4%)")
    elif stance == "tailwind":
        suggested = max(0.0, suggested - 2.0)
        parts.append("Sector Tailwind (-2%)")
    suggested = round(_clamp(suggested, 0.0, 15.0), 0)
    return quad, stance, float(suggested), " · ".join(parts)


def _default_inputs_from_context(
    raw_peer: PtPeerGroupOption,
    metrics: Dict[str, PtMetricField],
    net_debt_ps: float,
    algo_haircut_pct: float,
    preset: Optional[PtArchetypePreset] = None,
    bear_spread_pct: float = 20.0,
    bull_spread_pct: float = 22.0,
    macro_mos_pct: float = 0.0,
    sbc_per_share: Optional[float] = None,
) -> PtBuilderInputs:
    fcf_f = metrics["fcf_per_share"]
    eps_f = metrics["ntm_eps"]
    eb_f = metrics["ebitda_per_share"]
    rev_f = metrics.get("revenue_per_share") or PtMetricField()
    tbv_f = metrics.get("tbv_per_share") or PtMetricField()
    ws_f = metrics["street_target"]

    methods = (
        [PtMethodInput(**m.model_dump()) for m in preset.methods]
        if preset is not None and preset.methods
        else [
            PtMethodInput(
                id="fcf_multiple",
                label="FCF Multiple",
                enabled=True,
                weight=35.0,
                target_multiple=round(_clamp(raw_peer.median_pcf * 1.15, 8.0, 42.0), 1),
            ),
            PtMethodInput(
                id="forward_pe",
                label="Forward P/E",
                enabled=True,
                weight=35.0,
                target_multiple=round(raw_peer.median_pe, 1),
            ),
            PtMethodInput(
                id="ev_ebitda",
                label="EV / EBITDA",
                enabled=True,
                weight=20.0,
                target_multiple=round(raw_peer.median_ev_ebitda, 1),
            ),
            PtMethodInput(
                id="ev_sales",
                label="EV / Sales",
                enabled=False,
                weight=0.0,
                target_multiple=round(raw_peer.median_ev_sales, 2),
            ),
            PtMethodInput(
                id="p_tbv",
                label="P / TBV",
                enabled=False,
                weight=0.0,
                target_multiple=round(raw_peer.median_p_tbv, 2),
            ),
            PtMethodInput(
                id="street_anchor",
                label="Street Consensus",
                enabled=True,
                weight=10.0,
                target_multiple=None,
            ),
        ]
    )

    return PtBuilderInputs(
        override_group=raw_peer.key,
        cyclical_haircut_pct=round(algo_haircut_pct, 1),
        mos_discount_pct=round(_clamp(macro_mos_pct, 0.0, 20.0), 1),
        haircut_note="",
        thesis_note="",
        fcf_per_share=fcf_f.value,
        fcf_source=fcf_f.source,
        ntm_eps=eps_f.value,
        eps_source=eps_f.source,
        ebitda_per_share=eb_f.value,
        ebitda_source=eb_f.source,
        revenue_per_share=rev_f.value,
        revenue_source=rev_f.source,
        tbv_per_share=tbv_f.value,
        tbv_source=tbv_f.source,
        subtract_sbc_from_fcf=False,
        sbc_per_share=sbc_per_share,
        net_debt_per_share=net_debt_ps,
        street_target=ws_f.value,
        methods=methods,
        bear_spread_pct=round(_clamp(bear_spread_pct, 8.0, 45.0), 1),
        bull_spread_pct=round(_clamp(bull_spread_pct, 10.0, 60.0), 1),
    )


def _compute_multiple_anchors(
    current_price: float,
    net_debt_ps: float,
    metrics: Dict[str, PtMetricField],
    active_peer: PtPeerGroupOption,
    live_fund: Dict[str, Any],
    profile: Dict[str, Any],
) -> Dict[str, Dict[str, Optional[float]]]:
    def _ratio(num: Optional[float], den: Optional[float], lo: float, hi: float, nd: int = 1) -> Optional[float]:
        if num is None or den is None or num <= 0 or den <= 0:
            return None
        v = num / den
        if v < lo or v > hi:
            return None
        return round(v, nd)

    fcf_v = metrics.get("fcf_per_share", PtMetricField()).value
    eps_v = metrics.get("ntm_eps", PtMetricField()).value
    eb_v = metrics.get("ebitda_per_share", PtMetricField()).value
    rev_v = metrics.get("revenue_per_share", PtMetricField()).value
    tbv_v = metrics.get("tbv_per_share", PtMetricField()).value
    ev_ps = (current_price + net_debt_ps) if current_price > 0 else None

    return {
        "fcf_multiple": {
            "current": _ratio(current_price, fcf_v, 1.0, 120.0, 1),
            "peer": round(_clamp(active_peer.median_pcf * 1.15, 8.0, 42.0), 1),
            "hist_5y": _safe_float(live_fund.get("hist_5y_pfcf")),
        },
        "forward_pe": {
            "current": _ratio(current_price, eps_v, 1.0, 120.0, 1),
            "peer": round(active_peer.median_pe, 1),
            "hist_5y": _safe_float(live_fund.get("hist_5y_pe")),
        },
        "ev_ebitda": {
            "current": _safe_float(profile.get("ev_to_ebitda")) or _ratio(ev_ps, eb_v, 1.0, 80.0, 1),
            "peer": round(active_peer.median_ev_ebitda, 1),
            "hist_5y": _safe_float(live_fund.get("hist_5y_ev_ebitda")),
        },
        "ev_sales": {
            "current": _ratio(ev_ps, rev_v, 0.2, 60.0, 2),
            "peer": round(active_peer.median_ev_sales, 2),
            "hist_5y": _safe_float(live_fund.get("hist_5y_ev_sales")),
        },
        "p_tbv": {
            "current": _ratio(current_price, tbv_v, 0.2, 40.0, 2) or _safe_float(profile.get("price_to_book")),
            "peer": round(active_peer.median_p_tbv, 2),
            "hist_5y": _safe_float(live_fund.get("hist_5y_pb")),
        },
    }


def load_pt_builder_context(
    conn: sqlite3.Connection,
    symbol: str,
    live_refresh: bool = False,
) -> PtBuilderContextResponse:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")

    yahoo_sym = str(row["yahoo_symbol"] or sym)
    current_price = _safe_float(row["price"]) or 0.0
    forward_pe = _safe_float(row["pe_fwd"])
    profile = _load_company_profile(conn, sym)

    durability_payload = _peek_cached_durability_payload(sym)
    if live_refresh:
        try:
            from .durability import get_stock_durability

            durability_payload = get_stock_durability(conn, sym, force_refresh=True)
        except Exception:
            pass

    live_warning: Optional[str] = None
    auto_hydrated = False
    live_fund = _load_cached_pt_fundamentals(conn, sym)
    should_auto_hydrate = (
        not live_refresh
        and not _is_pt_fund_fresh(live_fund)
        and os.environ.get("CREDENZA_TESTING") != "1"
    )
    if live_refresh or should_auto_hydrate:
        fetched, fetch_warn = _fetch_live_pt_fundamentals(
            conn, sym, yahoo_sym, durability_payload=durability_payload
        )
        if fetched:
            live_fund = {**live_fund, **{k: v for k, v in fetched.items() if v is not None}}
        if should_auto_hydrate:
            auto_hydrated = True
            if fetch_warn and not any(live_fund.get(k) for k in ("free_cashflow", "ebitda", "target_mean")):
                live_warning = None
        elif fetch_warn:
            live_warning = fetch_warn

    ws_details = _peek_cached_wall_street_details(sym)
    if ws_details.get("target_mean") is None and yahoo_sym != sym:
        ws_details = _peek_cached_wall_street_details(yahoo_sym)

    peer_groups = _list_peer_groups(conn)
    algo_peers = _get_peer_multiples(conn, sym, row["sector"], row["industry"])
    raw_med_pe = float(algo_peers.get("peer_median_pe") or 20.0)
    raw_med_pcf = float(algo_peers.get("peer_median_pcf") or 15.0)
    raw_scope = str(algo_peers.get("peer_group_scope") or "Sector")
    raw_label = (row["industry"] or row["sector"] or "Market Default").strip()
    raw_key = (
        f"industry:{row['industry']}"
        if row["industry"] and any(pg.key == f"industry:{row['industry']}" for pg in peer_groups)
        else (
            f"sector:{row['sector']}"
            if row["sector"] and any(pg.key == f"sector:{row['sector']}" for pg in peer_groups)
            else "market:default"
        )
    )
    matched_pg = next((pg for pg in peer_groups if pg.key == raw_key), None)
    raw_peer_group = PtPeerGroupOption(
        key=raw_key,
        label=f"{raw_label} ({raw_scope})",
        scope=raw_scope,
        count=int(algo_peers.get("peer_count") or (matched_pg.count if matched_pg else 0)),
        median_pe=round(raw_med_pe, 1),
        median_pcf=round(raw_med_pcf, 1),
        median_ev_ebitda=matched_pg.median_ev_ebitda if matched_pg else round(_clamp(raw_med_pe * 0.72, 6.0, 28.0), 1),
        median_ev_sales=matched_pg.median_ev_sales if matched_pg else 4.0,
        median_p_tbv=matched_pg.median_p_tbv if matched_pg else 1.8,
    )

    algo_pt = _compute_algo_snapshot_offline(conn, row, durability_payload, ws_details, live_fund)
    eff_cycle = (durability_payload or {}).get("cycle_risk_level") or row["cycle_risk_level"]
    eff_dur = (durability_payload or {}).get("durability_score") or row["durability_score"]
    algo_haircut_pct = _estimate_algo_haircut_pct(
        algo_pt, eff_cycle, eff_dur, forward_pe, raw_med_pe
    )

    (
        metrics,
        net_debt_ps,
        net_debt_source,
        sbc_per_share,
        street_low,
        street_high,
        street_analyst_count,
        _,
    ) = _build_input_cascade(row, durability_payload, live_fund, ws_details, profile=profile)

    fcf_val_for_sbc = metrics["fcf_per_share"].value
    sbc_pct_of_fcf = (
        round((sbc_per_share / fcf_val_for_sbc) * 100.0, 1)
        if (sbc_per_share and sbc_per_share > 0 and fcf_val_for_sbc and fcf_val_for_sbc > 0)
        else None
    )

    custom_row = conn.execute(
        "SELECT * FROM custom_price_targets WHERE symbol = ?",
        (sym,),
    ).fetchone()
    is_custom_published = bool(row["model_pt_is_custom"]) and custom_row is not None
    custom_updated_at = str(custom_row["updated_at"]) if custom_row is not None else None

    arch_key, arch_label, arch_reason = _detect_valuation_archetype(row, eff_cycle, eff_dur)
    rec_bear, rec_bull = _compute_volatility_spreads(
        price=current_price,
        beta=_safe_float(row["beta_24m"]),
        week52_low=_safe_float(row["week52_low"]),
        week52_high=_safe_float(row["week52_high"]),
        cycle_risk_level=eff_cycle,
        archetype_key=arch_key,
    )
    presets = _build_archetype_presets(
        raw_peer_group, rec_bear, rec_bull, fcf_per_share=metrics["fcf_per_share"].value
    )
    matched_preset = next((p for p in presets if p.key == arch_key), presets[0] if presets else None)
    macro_quad, macro_stance, macro_mos_pct, macro_mos_reason = _compute_macro_mos_suggestion(
        conn, row["sector"]
    )
    profile_cfg = get_investor_profile(conn)
    min_upside_pct = float(profile_cfg.get("min_upside_to_base_pct") or 18.0)
    min_asymmetry_rr = float(profile_cfg.get("min_asymmetry_rr") or 1.75)

    if custom_row is not None and custom_row["payload_json"]:
        try:
            saved = json.loads(custom_row["payload_json"])
            inputs = PtBuilderInputs(**saved)
            # Hydrate new fields cleanly for legacy saved Custom PTs
            if inputs.sbc_per_share is None and sbc_per_share is not None:
                inputs.sbc_per_share = sbc_per_share
            if inputs.revenue_per_share is None and metrics["revenue_per_share"].value is not None:
                inputs.revenue_per_share = metrics["revenue_per_share"].value
                inputs.revenue_source = metrics["revenue_per_share"].source
            if inputs.tbv_per_share is None and metrics["tbv_per_share"].value is not None:
                inputs.tbv_per_share = metrics["tbv_per_share"].value
                inputs.tbv_source = metrics["tbv_per_share"].source
            existing_ids = {m.id for m in inputs.methods}
            if "ev_sales" not in existing_ids:
                inputs.methods.append(
                    PtMethodInput(
                        id="ev_sales",
                        label="EV / Sales",
                        enabled=False,
                        weight=0.0,
                        target_multiple=round(raw_peer_group.median_ev_sales, 2),
                    )
                )
            if "p_tbv" not in existing_ids:
                inputs.methods.append(
                    PtMethodInput(
                        id="p_tbv",
                        label="P / TBV",
                        enabled=False,
                        weight=0.0,
                        target_multiple=round(raw_peer_group.median_p_tbv, 2),
                    )
                )
        except Exception:
            inputs = _default_inputs_from_context(
                raw_peer_group,
                metrics,
                net_debt_ps,
                algo_haircut_pct,
                preset=matched_preset,
                bear_spread_pct=matched_preset.recommended_bear_spread_pct if matched_preset else rec_bear,
                bull_spread_pct=matched_preset.recommended_bull_spread_pct if matched_preset else rec_bull,
                macro_mos_pct=macro_mos_pct,
                sbc_per_share=sbc_per_share,
            )
    else:
        inputs = _default_inputs_from_context(
            raw_peer_group,
            metrics,
            net_debt_ps,
            algo_haircut_pct,
            preset=matched_preset,
            bear_spread_pct=matched_preset.recommended_bear_spread_pct if matched_preset else rec_bear,
            bull_spread_pct=matched_preset.recommended_bull_spread_pct if matched_preset else rec_bull,
            macro_mos_pct=macro_mos_pct,
            sbc_per_share=sbc_per_share,
        )

    active_peer_obj = next((pg for pg in peer_groups if pg.key == inputs.override_group), raw_peer_group)
    multiple_anchors = _compute_multiple_anchors(
        current_price=current_price,
        net_debt_ps=inputs.net_debt_per_share,
        metrics=metrics,
        active_peer=active_peer_obj,
        live_fund=live_fund,
        profile=profile,
    )

    algo_base = _safe_float((algo_pt or {}).get("base_target"))
    preview = calculate_pt_preview(
        current_price=current_price,
        inputs=inputs,
        algo_base_pt=algo_base,
        algo_haircut_pct=algo_haircut_pct,
        min_upside_pct=min_upside_pct,
        min_asymmetry_rr=min_asymmetry_rr,
        eps_growth_fwd=_safe_float(row["eps_growth_fwd"]),
        hist_5y_pe=(multiple_anchors.get("forward_pe") or {}).get("hist_5y"),
        peer_median_pe=active_peer_obj.median_pe,
    )

    return PtBuilderContextResponse(
        symbol=sym,
        name=row["name"],
        sector=row["sector"],
        industry=row["industry"],
        current_price=round(current_price, 2),
        market_cap=_safe_float(row["market_cap"]),
        pe_fwd=forward_pe,
        price_to_cf=_safe_float(row["price_to_cf"]),
        eps_growth_fwd=_safe_float(row["eps_growth_fwd"]),
        ebitda_growth_fwd=_safe_float(row["ebitda_fwd"]),
        beta_24m=_safe_float(row["beta_24m"]),
        durability_score=int(eff_dur) if eff_dur is not None else None,
        cycle_risk_level=eff_cycle,
        is_custom_published=is_custom_published,
        custom_updated_at=custom_updated_at,
        fundamentals_fetched_at=live_fund.get("fetched_at"),
        auto_hydrated=auto_hydrated,
        live_refresh_warning=live_warning,
        algo_pt=algo_pt,
        algo_haircut_pct=algo_haircut_pct,
        detected_archetype_key=arch_key,
        detected_archetype_label=arch_label,
        detected_archetype_reason=arch_reason,
        archetype_presets=presets,
        macro_quadrant=macro_quad,
        macro_sector_stance=macro_stance,
        macro_mos_suggested_pct=macro_mos_pct,
        macro_mos_reason=macro_mos_reason,
        street_low=street_low,
        street_high=street_high,
        street_analyst_count=street_analyst_count,
        sbc_per_share=sbc_per_share,
        sbc_pct_of_fcf=sbc_pct_of_fcf,
        multiple_anchors=multiple_anchors,
        raw_peer_group=raw_peer_group,
        peer_groups=peer_groups,
        metrics=metrics,
        net_debt_per_share=net_debt_ps,
        net_debt_source=net_debt_source,
        inputs=inputs,
        preview=preview,
    )


def preview_pt_for_symbol(
    conn: sqlite3.Connection,
    symbol: str,
    inputs: PtBuilderInputs,
) -> PtBuilderOutput:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")
    current_price = _safe_float(row["price"]) or 0.0
    durability_payload = _peek_cached_durability_payload(sym)
    live_fund = _load_cached_pt_fundamentals(conn, sym)
    ws_details = _peek_cached_wall_street_details(sym)
    algo_pt = _compute_algo_snapshot_offline(conn, row, durability_payload, ws_details, live_fund)
    algo_peers = _get_peer_multiples(conn, sym, row["sector"], row["industry"])
    eff_cycle = (durability_payload or {}).get("cycle_risk_level") or row["cycle_risk_level"]
    eff_dur = (durability_payload or {}).get("durability_score") or row["durability_score"]
    algo_haircut_pct = _estimate_algo_haircut_pct(
        algo_pt,
        eff_cycle,
        eff_dur,
        _safe_float(row["pe_fwd"]),
        float(algo_peers.get("peer_median_pe") or 20.0),
    )
    profile = get_investor_profile(conn)
    return calculate_pt_preview(
        current_price=current_price,
        inputs=inputs,
        algo_base_pt=_safe_float((algo_pt or {}).get("base_target")),
        algo_haircut_pct=algo_haircut_pct,
        min_upside_pct=float(profile.get("min_upside_to_base_pct") or 18.0),
        min_asymmetry_rr=float(profile.get("min_asymmetry_rr") or 1.75),
        eps_growth_fwd=_safe_float(row["eps_growth_fwd"]),
        hist_5y_pe=_safe_float(live_fund.get("hist_5y_pe")),
        peer_median_pe=float(algo_peers.get("peer_median_pe") or 20.0),
    )


def _evict_ticker_caches(conn: sqlite3.Connection, sym: str) -> None:
    try:
        from .durability import _DURABILITY_CACHE, _DURABILITY_LOCK

        with _DURABILITY_LOCK:
            _DURABILITY_CACHE.pop(sym, None)
    except Exception:
        pass
    try:
        conn.execute(
            "DELETE FROM ai_cache WHERE cache_key = ? OR cache_key LIKE 'prebuy_ai_rank%'",
            (f"memo:{sym}",),
        )
    except Exception:
        pass


def publish_custom_pt(
    conn: sqlite3.Connection,
    symbol: str,
    inputs: PtBuilderInputs,
) -> PtBuilderContextResponse:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")
    current_price = _safe_float(row["price"]) or 0.0
    preview = preview_pt_for_symbol(conn, sym, inputs)
    if (
        preview.final_base_pt is None
        or preview.final_base_pt <= 0
        or preview.bear_pt is None
        or preview.bull_pt is None
    ):
        raise ValueError("Cannot publish Custom PT: final Base, Bear, and Bull targets must be positive.")

    now_iso = _now_iso()
    today_iso = now_iso[:10]
    conn.execute(
        """
        INSERT INTO custom_price_targets (
            symbol, updated_at, payload_json, raw_pt, final_base_pt, bear_pt, bull_pt,
            asymmetry_rr, override_group, cyclical_haircut_pct, mos_discount_pct,
            haircut_note, thesis_note
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            updated_at = excluded.updated_at,
            payload_json = excluded.payload_json,
            raw_pt = excluded.raw_pt,
            final_base_pt = excluded.final_base_pt,
            bear_pt = excluded.bear_pt,
            bull_pt = excluded.bull_pt,
            asymmetry_rr = excluded.asymmetry_rr,
            override_group = excluded.override_group,
            cyclical_haircut_pct = excluded.cyclical_haircut_pct,
            mos_discount_pct = excluded.mos_discount_pct,
            haircut_note = excluded.haircut_note,
            thesis_note = excluded.thesis_note
        """,
        (
            sym,
            now_iso,
            inputs.model_dump_json(),
            preview.raw_blended_pt,
            preview.final_base_pt,
            preview.bear_pt,
            preview.bull_pt,
            preview.asymmetry_rr,
            inputs.override_group,
            float(inputs.cyclical_haircut_pct or 0.0),
            float(inputs.mos_discount_pct or 0.0),
            (inputs.haircut_note or "").strip(),
            (inputs.thesis_note or "").strip(),
        ),
    )

    conn.execute(
        """
        UPDATE stocks
        SET model_bear_target = ?,
            model_base_target = ?,
            model_bull_target = ?,
            model_asymmetry_rr = ?,
            model_pt_is_custom = 1,
            model_updated_at = ?
        WHERE symbol = ?
        """,
        (
            preview.bear_pt,
            preview.final_base_pt,
            preview.bull_pt,
            preview.asymmetry_rr,
            now_iso,
            sym,
        ),
    )

    record_price_target_snapshot(
        conn,
        sym,
        {
            "current_price": current_price,
            "bear_target": preview.bear_pt,
            "base_target": preview.final_base_pt,
            "bull_target": preview.bull_pt,
            "weighting_regime": "Custom PT",
            "confidence": "Custom",
            "discount_rate": None,
            "signal_alignment": "Custom",
        },
    )
    conn.execute(
        "UPDATE score_history SET model_base_target = ? WHERE symbol = ? AND date = ?",
        (preview.final_base_pt, sym, today_iso),
    )
    _evict_ticker_caches(conn, sym)
    conn.commit()
    return load_pt_builder_context(conn, sym, live_refresh=False)


def reset_custom_pt(conn: sqlite3.Connection, symbol: str) -> PtBuilderContextResponse:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")

    conn.execute("DELETE FROM custom_price_targets WHERE symbol = ?", (sym,))
    conn.execute("UPDATE stocks SET model_pt_is_custom = 0 WHERE symbol = ?", (sym,))

    durability_payload = _peek_cached_durability_payload(sym)
    live_fund = _load_cached_pt_fundamentals(conn, sym)
    ws_details = _peek_cached_wall_street_details(sym)
    algo_pt = _compute_algo_snapshot_offline(conn, row, durability_payload, ws_details, live_fund)

    now_iso = _now_iso()
    if algo_pt is not None:
        conn.execute(
            """
            UPDATE stocks
            SET model_bear_target = ?,
                model_base_target = ?,
                model_bull_target = ?,
                model_asymmetry_rr = ?,
                model_pt_is_custom = 0,
                model_updated_at = ?
            WHERE symbol = ?
            """,
            (
                algo_pt.get("bear_target"),
                algo_pt.get("base_target"),
                algo_pt.get("bull_target"),
                algo_pt.get("asymmetry_rr"),
                now_iso,
                sym,
            ),
        )
        record_price_target_snapshot(conn, sym, algo_pt)
    else:
        conn.execute(
            """
            UPDATE stocks
            SET model_bear_target = NULL,
                model_base_target = NULL,
                model_bull_target = NULL,
                model_asymmetry_rr = NULL,
                model_pt_is_custom = 0,
                model_updated_at = NULL
            WHERE symbol = ?
            """,
            (sym,),
        )

    _evict_ticker_caches(conn, sym)
    conn.commit()
    return load_pt_builder_context(conn, sym, live_refresh=False)


def list_custom_pts(conn: sqlite3.Connection) -> List[PtCustomSummaryItem]:
    rows = conn.execute(
        """
        SELECT c.*, s.name, s.sector, s.price, s.model_pt_is_custom
        FROM custom_price_targets c
        LEFT JOIN stocks s ON s.symbol = c.symbol
        WHERE COALESCE(s.model_pt_is_custom, 1) = 1
        ORDER BY c.updated_at DESC
        """
    ).fetchall()
    items: List[PtCustomSummaryItem] = []
    for r in rows:
        px = _safe_float(r["price"])
        base = float(r["final_base_pt"])
        bear = float(r["bear_pt"])
        bull = float(r["bull_pt"])
        upside = round((base - px) / px, 4) if (px is not None and px > 0) else None
        rr = _safe_rr(px, bear, base)
        items.append(
            PtCustomSummaryItem(
                symbol=str(r["symbol"]).upper(),
                name=r["name"],
                sector=r["sector"],
                price=round(px, 2) if px is not None else None,
                bear_pt=round(bear, 2),
                final_base_pt=round(base, 2),
                bull_pt=round(bull, 2),
                upside_pct=upside,
                asymmetry_rr=rr,
                override_group=r["override_group"],
                cyclical_haircut_pct=float(r["cyclical_haircut_pct"] or 0.0),
                mos_discount_pct=float(r["mos_discount_pct"] or 0.0),
                haircut_note=str(r["haircut_note"] or ""),
                thesis_note=str(r["thesis_note"] or ""),
                updated_at=str(r["updated_at"]),
            )
        )
    return items


def get_pt_calibration_audit(conn: sqlite3.Connection, limit: int = 15) -> List[PtCalibrationAuditItem]:
    """Identify Portfolio, Antechamber, and Custom PT tickers needing PT calibration review."""
    lim = max(1, min(50, int(limit)))
    port_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    }
    prebuy_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM prebuy_items").fetchall()
    }
    custom_rows = conn.execute(
        "SELECT symbol, updated_at, payload_json FROM custom_price_targets"
    ).fetchall()
    custom_map = {str(r["symbol"]).upper(): dict(r) for r in custom_rows}
    target_syms = sorted(port_syms | prebuy_syms | set(custom_map.keys()))
    if not target_syms:
        return []

    placeholders = ",".join("?" for _ in target_syms)
    srows = conn.execute(
        f"""
        SELECT symbol, yahoo_symbol, name, sector, price, model_base_target,
               model_pt_is_custom, model_updated_at
        FROM stocks
        WHERE symbol IN ({placeholders})
        """,
        tuple(target_syms),
    ).fetchall()
    now = datetime.now(timezone.utc)
    items: List[Tuple[int, PtCalibrationAuditItem]] = []

    for r in srows:
        sym = str(r["symbol"]).upper()
        yahoo_sym = str(r["yahoo_symbol"] or sym)
        px = _safe_float(r["price"])
        base_pt = _safe_float(r["model_base_target"])
        in_port = sym in port_syms
        in_pb = sym in prebuy_syms
        is_custom = bool(r["model_pt_is_custom"]) and sym in custom_map

        c_row = custom_map.get(sym)
        street_pt: Optional[float] = None
        if c_row and c_row.get("payload_json"):
            try:
                pjson = json.loads(c_row["payload_json"])
                street_pt = _safe_float(pjson.get("street_target"))
            except Exception:
                pass
        if street_pt is None:
            ws = _peek_cached_wall_street_details(sym)
            if ws.get("target_mean") is None and yahoo_sym != sym:
                ws = _peek_cached_wall_street_details(yahoo_sym)
            street_pt = _safe_float(ws.get("target_mean"))
        if street_pt is None:
            lf = _load_cached_pt_fundamentals(conn, sym)
            street_pt = _safe_float(lf.get("target_mean"))

        vs_street_pct: Optional[float] = None
        if base_pt is not None and street_pt is not None and street_pt > 0:
            vs_street_pct = round((base_pt - street_pt) / street_pt, 4)

        ref_ts = (c_row.get("updated_at") if is_custom and c_row else None) or r["model_updated_at"]
        days_old: Optional[int] = None
        if ref_ts:
            try:
                dt = datetime.fromisoformat(str(ref_ts).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                days_old = max(0, (now - dt).days)
            except Exception:
                days_old = None

        flags: List[str] = []
        notes: List[str] = []
        if base_pt is None or base_pt <= 0:
            flags.append("missing_pt")
            notes.append("No Model PT")
        if is_custom and days_old is not None and days_old > 45:
            flags.append("stale_custom")
            notes.append(f"Custom PT {days_old}d old")
        if vs_street_pct is not None and abs(vs_street_pct) >= 0.25:
            flags.append("wide_street_divergence")
            notes.append(f"{vs_street_pct * 100:+.0f}% vs Street")
        if in_pb and px is not None and px > 0 and base_pt is not None and base_pt > 0 and base_pt < px:
            flags.append("below_spot")
            notes.append("PT below spot")

        if not flags:
            continue

        severity = "critical" if ("missing_pt" in flags or "below_spot" in flags) else "warning"
        priority = (2 if in_port else (1 if in_pb else 0)) * 10 + len(flags) * 3 + (2 if severity == "critical" else 0)
        items.append(
            (
                priority,
                PtCalibrationAuditItem(
                    symbol=sym,
                    name=r["name"],
                    sector=r["sector"],
                    price=round(px, 2) if px is not None else None,
                    in_portfolio=in_port,
                    in_prebuy=in_pb,
                    is_custom=is_custom,
                    model_base_target=round(base_pt, 2) if base_pt is not None else None,
                    street_target=round(street_pt, 2) if street_pt is not None else None,
                    vs_street_pct=vs_street_pct,
                    days_since_update=days_old,
                    flags=flags,
                    severity=severity,
                    summary=" · ".join(notes),
                ),
            )
        )

    items.sort(key=lambda pair: (-pair[0], pair[1].symbol))
    return [pair[1] for pair in items[:lim]]


def apply_custom_pt_overlay(
    conn: sqlite3.Connection,
    sym: str,
    current_price: Optional[float],
    algo_pt: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Overlay a published Custom PT onto a durability price_target dict without mutating algo_pt."""
    key = (sym or "").strip().upper()
    srow = conn.execute(
        "SELECT COALESCE(model_pt_is_custom, 0) AS is_custom, price, sector, industry FROM stocks WHERE symbol = ?",
        (key,),
    ).fetchone()
    if srow is None or int(srow["is_custom"] or 0) != 1:
        return algo_pt

    crow = conn.execute(
        "SELECT * FROM custom_price_targets WHERE symbol = ?",
        (key,),
    ).fetchone()
    if crow is None:
        return algo_pt

    px = current_price if (current_price is not None and current_price > 0) else (_safe_float(srow["price"]) or 0.0)
    bear = float(crow["bear_pt"])
    base = float(crow["final_base_pt"])
    bull = float(crow["bull_pt"])

    inputs_obj: Optional[PtBuilderInputs] = None
    anchors_out: List[Dict[str, Any]] = []
    if crow["payload_json"]:
        try:
            inputs_obj = PtBuilderInputs(**json.loads(crow["payload_json"]))
            prev = calculate_pt_preview(px if px > 0 else base, inputs_obj)
            for m in prev.methods:
                if m.enabled and m.available and m.effective_weight_pct > 0 and m.implied_price is not None:
                    anchors_out.append(
                        {
                            "id": m.id,
                            "name": m.label,
                            "implied_price": m.implied_price,
                            "weight_pct": m.effective_weight_pct,
                            "summary": m.formula_text,
                        }
                    )
        except Exception:
            pass

    out = dict(algo_pt) if algo_pt else {}
    algo_base = _safe_float((algo_pt or {}).get("base_target"))

    upside_base = round((base - px) / px, 4) if px > 0 else 0.0
    downside_bear = round((bear - px) / px, 4) if px > 0 else 0.0
    upside_bull = round((bull - px) / px, 4) if px > 0 else 0.0
    rr = _safe_rr(px, bear, base)

    ws_target = _safe_float(out.get("wall_street_target"))
    if ws_target is None and inputs_obj and inputs_obj.street_target:
        ws_target = _safe_float(inputs_obj.street_target)
    vs_ws = round((base - ws_target) / ws_target, 4) if (ws_target is not None and ws_target > 0) else None

    note_parts = []
    if crow["override_group"]:
        note_parts.append(f"Group: {crow['override_group'].split(':', 1)[-1]}")
    if float(crow["cyclical_haircut_pct"] or 0.0) > 0:
        note_parts.append(f"Cycle Haircut -{float(crow['cyclical_haircut_pct']):.0f}%")
    if float(crow["mos_discount_pct"] or 0.0) > 0:
        note_parts.append(f"MOS -{float(crow['mos_discount_pct']):.0f}%")
    if algo_base is not None:
        note_parts.append(f"Algo PT ${algo_base:.2f}")
    custom_note = (crow["thesis_note"] or "").strip() or (crow["haircut_note"] or "").strip() or None

    out.update(
        {
            "current_price": round(px, 2),
            "bear_target": round(bear, 2),
            "base_target": round(base, 2),
            "bull_target": round(bull, 2),
            "upside_to_base_pct": upside_base,
            "downside_to_bear_pct": downside_bear,
            "upside_to_bull_pct": upside_bull,
            "asymmetry_rr": rr,
            "wall_street_target": round(ws_target, 2) if ws_target is not None else out.get("wall_street_target"),
            "vs_wall_street_pct": vs_ws,
            "peer_median_pe": out.get("peer_median_pe") or 20.0,
            "peer_group_scope": (crow["override_group"] or out.get("peer_group_scope") or "Custom"),
            "discount_rate": out.get("discount_rate") or 0.095,
            "signal_alignment": out.get("signal_alignment") or "Neutral",
            "conviction_score": out.get("conviction_score") or 50,
            "signal_notes": out.get("signal_notes") or [],
            "confidence": "Custom",
            "weighting_regime": "Custom PT",
            "methodology_summary": (
                f"Published Custom PT ({', '.join(note_parts) if note_parts else 'custom valuation blend'})."
                + (f" Thesis: {custom_note}" if custom_note else "")
            ),
            "anchors": anchors_out or out.get("anchors") or [],
            "is_custom": True,
            "algo_base_target": round(algo_base, 2) if algo_base is not None else None,
            "custom_updated_at": str(crow["updated_at"]),
            "custom_note": custom_note,
            "override_group": crow["override_group"],
        }
    )
    return out
