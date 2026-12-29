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
    PtDcfInputs,
    PtExceptionFlag,
    PtImpliedExpectations,
    PtMethodInput,
    PtMethodResult,
    PtMetricCandidate,
    PtMetricField,
    PtPeerGroupOption,
    PtSensitivityCell,
    PtSensitivityMatrix,
    PtSotpSegment,
    PtWaterfallStep,
)
from .playbook import get_investor_profile
from .price_target import (
    _clamp,
    _compute_price_target,
    _get_peer_multiples,
    _is_valid_price_to_cf,
    _peek_cached_wall_street_details,
    _resolve_consolidated_shares,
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




def _compute_algo_snapshot_offline(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    durability_payload: Optional[Dict[str, Any]],
    ws_details: Dict[str, Any],
    live_fund: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
    consolidated_shares: Optional[float] = None,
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
    prof = profile or {}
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
    mcap = _safe_float(row["market_cap"])
    tot_rev = _safe_float(live_fund.get("total_revenue")) or _safe_float(prof.get("total_revenue"))
    ev_eb = _safe_float(live_fund.get("ev_to_ebitda")) or _safe_float(prof.get("ev_to_ebitda"))
    shares_out = _safe_float(live_fund.get("shares_out")) or consolidated_shares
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
        "revenue_fwd": _safe_float(row["revenue_fwd"]),
        "market_cap": mcap,
        "total_cash": _safe_float(row["total_cash"]),
        "total_revenue": tot_rev,
        "ev_to_ebitda": ev_eb,
        "shares_out": shares_out,
        "name": row["name"],
        "profile": prof,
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
    profile: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, str]:
    sector = str(row["sector"] or "").strip()
    industry = str(row["industry"] or "").strip()
    sec_l = sector.lower()
    ind_l = industry.lower()
    eps_g = _safe_float(row["eps_growth_fwd"])
    rev_g = _safe_float(row["revenue_fwd"])
    yield_fwd = _safe_float(row["yield_fwd"])
    beta = _safe_float(row["beta_24m"])
    pe_fwd = _safe_float(row["pe_fwd"])
    ev_ebitda = _safe_float((profile or {}).get("ev_to_ebitda"))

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

    is_high_growth_utility = (
        sec_l == "utilities"
        and eps_g is not None
        and eps_g >= 0.25
        and pe_fwd is not None
        and pe_fwd >= 12.0
    )
    if is_high_growth_utility:
        return (
            "compounder_garp",
            "Compounder / GARP",
            "High-growth power/utility rerating: balanced GARP weighting avoids over-penalizing growth CapEx.",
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

    is_low_mult_rebound = (
        pe_fwd is not None
        and 0.0 < pe_fwd < 15.0
        and ev_ebitda is not None
        and ev_ebitda < 9.5
    )
    if (not is_low_mult_rebound) and (
        (eps_g is not None and eps_g >= 0.22) or (rev_g is not None and rev_g >= 0.18)
    ):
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
    revenue_fwd: Optional[float] = None,
    pe_fwd: Optional[float] = None,
    industry: Optional[str] = None,
    net_debt_ps: float = 0.0,
    current_price: float = 0.0,
    lt_debt_to_cap: Optional[float] = None,
) -> List[PtArchetypePreset]:
    fcf_mult = round(_clamp(raw_peer.median_pcf * 1.15, 8.0, 42.0), 1)
    pe_mult = round(raw_peer.median_pe, 1)
    ev_mult = round(raw_peer.median_ev_ebitda, 1)
    evs_mult = round(_clamp(raw_peer.median_ev_sales, 1.0, 18.0), 2)
    ptbv_mult = round(_clamp(raw_peer.median_p_tbv, 0.6, 6.0), 2)
    pre_fcf = fcf_per_share is None or fcf_per_share <= 0
    is_preprofit_hyper = (
        pre_fcf
        and revenue_fwd is not None
        and revenue_fwd >= 0.50
        and (pe_fwd is None or pe_fwd <= 0)
    )
    ind_l = str(industry or "").strip().lower()
    is_auto_oem = "auto manufacturers" in ind_l and pe_fwd is not None and 0.0 < pe_fwd < 18.0
    is_captive_auto = is_auto_oem and (
        (lt_debt_to_cap is not None and lt_debt_to_cap >= 0.55)
        or (current_price > 0 and net_debt_ps > current_price * 0.75)
    )

    if is_preprofit_hyper and revenue_fwd is not None:
        hyper_evs = max(evs_mult, round(_clamp(3.0 + 9.0 * min(revenue_fwd, 1.50), 4.0, 16.5), 2))
        high_growth_methods = [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=False, weight=0.0, target_multiple=round(_clamp(fcf_mult * 1.05, 10.0, 45.0), 1)),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=False, weight=0.0, target_multiple=round(_clamp(pe_mult * 1.05, 10.0, 42.0), 1)),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=False, weight=0.0, target_multiple=ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=True, weight=80.0, target_multiple=hyper_evs),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=20.0, target_multiple=None),
        ]
        hg_desc = "Pre-profit hypergrowth mode: 80% EV/Sales / 20% Street."
    elif pre_fcf:
        high_growth_methods = [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=False, weight=0.0, target_multiple=round(_clamp(fcf_mult * 1.05, 10.0, 45.0), 1)),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=round(_clamp(pe_mult * 1.05, 10.0, 42.0), 1)),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=False, weight=0.0, target_multiple=ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=True, weight=45.0, target_multiple=evs_mult),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=20.0, target_multiple=None),
        ]
        hg_desc = "Pre-FCF growth mode: 45% EV/Sales / 35% P/E / 20% Street."
    else:
        high_growth_methods = [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=40.0, target_multiple=round(_clamp(fcf_mult * 1.05, 10.0, 45.0), 1)),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=round(_clamp(pe_mult * 1.05, 10.0, 42.0), 1)),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=15.0, target_multiple=ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=10.0, target_multiple=None),
        ]
        hg_desc = "40% FCF / 35% P/E / 15% EV-EBITDA / 10% Street with wider upside band."

    cyc_fcf_mult = round(_clamp(fcf_mult * 0.90, 7.0, 36.0), 1)
    cyc_pe_mult = round(_clamp(pe_mult * 0.90, 8.0, 34.0), 1)
    cyc_ev_mult = round(_clamp(ev_mult * 0.95, 6.0, 26.0), 1)
    if pe_fwd is not None and 0.0 < pe_fwd < 5.0:
        cyc_fcf_mult = min(cyc_fcf_mult, 12.0)
    if is_auto_oem:
        cyc_pe_mult = min(round(_clamp(pe_mult * 0.90, 6.0, 34.0), 1), 9.5)
        cyc_ev_mult = min(round(_clamp(ev_mult * 0.95, 5.5, 26.0), 1), 8.5)
    if is_captive_auto:
        cyc_methods = [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=False, weight=0.0, target_multiple=cyc_fcf_mult),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=50.0, target_multiple=cyc_pe_mult),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=35.0, target_multiple=cyc_ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=15.0, target_multiple=None),
        ]
        cyc_desc = "Captive-finance Auto OEM: excludes FCF; 50% P/E / 35% EV-EBITDA / 15% Street."
    else:
        cyc_methods = [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=25.0, target_multiple=cyc_fcf_mult),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=30.0, target_multiple=cyc_pe_mult),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=35.0, target_multiple=cyc_ev_mult),
            PtMethodInput(id="ev_sales", label="EV / Sales", enabled=False, weight=0.0, target_multiple=evs_mult),
            PtMethodInput(id="p_tbv", label="P / TBV", enabled=False, weight=0.0, target_multiple=ptbv_mult),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=10.0, target_multiple=None),
        ]
        cyc_desc = "35% EV/EBITDA / 30% P/E / 25% FCF / 10% Street for capital-intensive cycles."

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
            description=hg_desc,
            methods=high_growth_methods,
            recommended_bear_spread_pct=round(_clamp(base_bear_spread + 2.0, 10.0, 40.0), 0),
            recommended_bull_spread_pct=round(_clamp(base_bull_spread + 4.0, 14.0, 46.0), 0),
        ),
        PtArchetypePreset(
            key="cyclical",
            label="Cyclical",
            description=cyc_desc,
            methods=cyc_methods,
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

    consolidated_shares = _resolve_consolidated_shares(
        conn, sym, row["name"], current_price, _safe_float(row["market_cap"])
    )
    algo_pt = _compute_algo_snapshot_offline(
        conn,
        row,
        durability_payload,
        ws_details,
        live_fund,
        profile=profile,
        consolidated_shares=consolidated_shares,
    )
    eff_cycle = (durability_payload or {}).get("cycle_risk_level") or row["cycle_risk_level"]
    eff_dur = (durability_payload or {}).get("durability_score") or row["durability_score"]
    algo_haircut_pct = _estimate_algo_haircut_pct(
        algo_pt,
        eff_cycle,
        eff_dur,
        forward_pe,
        raw_med_pe,
        eps_growth_fwd=_safe_float(row["eps_growth_fwd"]),
        sector=row["sector"],
        industry=row["industry"],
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
    ) = _build_input_cascade(
        row,
        durability_payload,
        live_fund,
        ws_details,
        profile=profile,
        consolidated_shares=consolidated_shares,
    )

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

    arch_key, arch_label, arch_reason = _detect_valuation_archetype(
        row, eff_cycle, eff_dur, profile=profile
    )
    rec_bear, rec_bull = _compute_volatility_spreads(
        price=current_price,
        beta=_safe_float(row["beta_24m"]),
        week52_low=_safe_float(row["week52_low"]),
        week52_high=_safe_float(row["week52_high"]),
        cycle_risk_level=eff_cycle,
        archetype_key=arch_key,
    )
    presets = _build_archetype_presets(
        raw_peer_group,
        rec_bear,
        rec_bull,
        fcf_per_share=metrics["fcf_per_share"].value,
        revenue_fwd=_safe_float(row["revenue_fwd"]),
        pe_fwd=forward_pe,
        industry=row["industry"],
        net_debt_ps=net_debt_ps,
        current_price=current_price,
        lt_debt_to_cap=_safe_float(row["lt_debt_to_cap"]),
    )
    matched_preset = next((p for p in presets if p.key == arch_key), presets[0] if presets else None)
    macro_quad, macro_stance, macro_mos_pct, macro_mos_reason = _compute_macro_mos_suggestion(
        conn, row["sector"]
    )
    profile_cfg = get_investor_profile(conn)
    min_upside_pct = float(profile_cfg.get("min_upside_to_base_pct") or 18.0)
    min_asymmetry_rr = float(profile_cfg.get("min_asymmetry_rr") or 1.75)

    # Hydrate Phase 2 DCF + Evidence inputs and share count (for DCF + Evidence and SOTP modes)
    from .economic_dcf import compute_economic_valuation

    shares_out_m = round(consolidated_shares / 1e6, 2) if (consolidated_shares and consolidated_shares > 0) else None
    default_dcf_inputs: Optional[PtDcfInputs] = None
    try:
        econ_ctx = compute_economic_valuation(
            conn=conn,
            sym=sym,
            current_price=current_price,
            sector=row["sector"],
            industry=row["industry"],
            market_cap=_safe_float(row["market_cap"]),
            forward_pe=forward_pe,
            price_to_cf=_safe_float(row["price_to_cf"]),
            eps_growth_fwd=_safe_float(row["eps_growth_fwd"]),
            revenue_fwd=_safe_float(row["revenue_fwd"]),
            beta=_safe_float(row["beta_24m"]),
            yield_fwd=_safe_float(row["yield_fwd"]),
            payout_ratio=_safe_float(row["payout_ratio"]),
            lt_debt_to_cap=_safe_float(row["lt_debt_to_cap"]),
            debt_to_fcf=_safe_float(row["debt_to_fcf"]),
            eps_estimate=_safe_float(row["eps_estimate"]),
            shares_out=consolidated_shares,
            profile=profile,
            consensus=(durability_payload or {}).get("consensus") or {},
            eco=(durability_payload or {}).get("ecosystem_capex"),
        )
        if econ_ctx is not None:
            pq = econ_ctx.get("pure_quant_detail") or {}
            default_dcf_inputs = PtDcfInputs(
                accounting_lens=str(econ_ctx["accounting_lens"]),
                metric_label=str(econ_ctx["metric_label"]),
                metric0=round(float(pq.get("metric0") or econ_ctx["metric0"]), 4),
                g0_pct=round(float(pq.get("g0") or 0.08) * 100.0, 2),
                g_term_pct=round(float(pq.get("g_term") or 0.03) * 100.0, 2),
                decay=round(float(pq.get("decay") or 0.72), 3),
                hurdle_pct=round(float(pq.get("r_disc") or 0.095) * 100.0, 2),
                oe_conv=round(float(pq.get("oe_conv") or 0.85), 3),
                exit_reinv_keep=0.80,
                bv0=_safe_float(pq.get("bv0")),
                roe0_pct=round(float(pq["roe0"]) * 100.0, 2) if pq.get("roe0") is not None else None,
                payout_ratio=_safe_float(row["payout_ratio"]),
                cur_opm_pct=round(float(profile.get("operating_margin") or -0.10) * 100.0, 1) if econ_ctx["accounting_lens"] == "hypergrowth_rev_dcf" else None,
                target_opm_pct=round(float(pq["target_opm"]) * 100.0, 1) if pq.get("target_opm") is not None else None,
                disabled_evidence_ids=[],
                evidence_items=list(econ_ctx.get("evidence_adjustments") or []),
            )
    except Exception:
        default_dcf_inputs = None

    if custom_row is not None and custom_row["payload_json"]:
        try:
            saved = json.loads(custom_row["payload_json"])
            inputs = PtBuilderInputs(**saved)
            if inputs.dcf_inputs is None and default_dcf_inputs is not None:
                inputs.dcf_inputs = default_dcf_inputs
            if inputs.shares_out_m is None and shares_out_m is not None:
                inputs.shares_out_m = shares_out_m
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
            inputs.dcf_inputs = default_dcf_inputs
            inputs.shares_out_m = shares_out_m
            if default_dcf_inputs is not None:
                inputs.valuation_mode = "dcf_evidence"
                inputs.cyclical_haircut_pct = 0.0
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
        inputs.dcf_inputs = default_dcf_inputs
        inputs.shares_out_m = shares_out_m
        if default_dcf_inputs is not None:
            inputs.valuation_mode = "dcf_evidence"
            # Economic DCF already applies peak-cycle & moat discipline — avoid double-haircutting
            inputs.cyclical_haircut_pct = 0.0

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
        forward_pe=forward_pe,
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

# Re-export cohesive submodules for backwards compatibility
from .pt_builder_valuation import (  # noqa: E402,F401
    _build_input_cascade,
    _compute_expectations,
    _estimate_algo_haircut_pct,
    _evaluate_methods_for_scale,
    calculate_pt_preview,
)
from .pt_builder_storage import (  # noqa: E402,F401
    _evict_ticker_caches,
    apply_custom_pt_overlay,
    get_pt_calibration_audit,
    list_custom_pts,
    preview_pt_for_symbol,
    publish_custom_pt,
    reset_custom_pt,
)
