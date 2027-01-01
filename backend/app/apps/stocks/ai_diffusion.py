"""AI Diffusion Monitor engine for Alpha Macro Horizon & Metis.

Tracks whether AI is translating from Big Tech CapEx into real-economy value
across three pillars:
  1. Micro-Economy: U.S. Census BTOS biweekly AI adoption (National & NAICS Sector),
     FRED Business Formation Statistics, Hacker News 'Show HN' AI builder velocity,
     and public SMB / Gig basket revenue growth.
  2. Enterprise Monetization: Big-4 Hyperscaler CapEx YoY vs. Enterprise SaaS/AI
     revenue YoY (CapEx-to-Monetization spread) + FRED Nonfarm Labor Productivity.
  3. Physical Backbone: FRED Electric Power Generation, Electronics & Core Capital
     Goods Orders, Edge AI hardware refresh basket, and Power/Grid relative strength.

Also computes 4-layer value-chain relative strength (Power -> Silicon -> Cloud -> Apps/SMB),
transparent 0-100 pillar scores, a composite regime ('Diffusing', 'Buildout', 'CapEx Air Pocket'),
and explicit bullish / bearish / watch divergence flags.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io
import json
import math
import sqlite3
import statistics
import threading
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
import pandas as pd
import requests
import yfinance as yf

from .macro_engine import _fetch_fred_batch

AI_DIFFUSION_CACHE_KEY = "ai_diffusion_snapshot"
AI_DIFFUSION_TTL_SECONDS = 6 * 3600

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
}

_BTOS_BASE = "https://www.census.gov/hfp/btos/downloads"

NAICS_SECTOR_NAMES: Dict[str, str] = {
    "11": "Agriculture & Forestry",
    "21": "Mining & Oil/Gas",
    "22": "Utilities",
    "23": "Construction",
    "31": "Manufacturing",
    "42": "Wholesale Trade",
    "44": "Retail Trade",
    "48": "Transportation & Warehousing",
    "51": "Information & Software",
    "52": "Finance & Insurance",
    "53": "Real Estate",
    "54": "Professional & Tech Services",
    "55": "Management of Companies",
    "56": "Admin & Support Services",
    "61": "Educational Services",
    "62": "Healthcare & Social",
    "71": "Arts & Entertainment",
    "72": "Accommodation & Food",
    "81": "Other Services",
}
_TECH_NAICS = {"51", "54"}

FRED_DIFFUSION_SERIES: Dict[str, Dict[str, str]] = {
    "BABATOTALSAUS": {"label": "Business Applications", "unit": "apps", "freq": "monthly"},
    "BAHBATOTALSAUS": {"label": "High-Propensity Biz Apps", "unit": "apps", "freq": "monthly"},
    "BUSAPPWNSAUS": {"label": "Weekly Business Apps", "unit": "apps", "freq": "weekly"},
    "OPHNFB": {"label": "Nonfarm Labor Productivity", "unit": "idx", "freq": "quarterly"},
    "A34SNO": {"label": "Electronics New Orders", "unit": "$M", "freq": "monthly"},
    "ACOGNO": {"label": "Core Capital Goods Orders", "unit": "$M", "freq": "monthly"},
    "IPG2211S": {"label": "Electric Power Generation", "unit": "idx", "freq": "monthly"},
    "USINFO": {"label": "Info & Tech Payrolls", "unit": "k", "freq": "monthly"},
    "USPBS": {"label": "Prof & Biz Services Payrolls", "unit": "k", "freq": "monthly"},
    "LNS14027662": {"label": "Bachelor's+ Unemployment", "unit": "%", "freq": "monthly"},
    "UNRATE": {"label": "Headline Unemployment (U-3)", "unit": "%", "freq": "monthly"},
}

VALUE_CHAIN_LAYERS: List[Tuple[str, str, str, List[str]]] = [
    ("power_grid", "Power & Grid", "Layer 0", ["CEG", "VST", "VRT", "GEV", "ETN"]),
    ("silicon", "Silicon", "Layer 1", ["NVDA", "AVGO", "TSM", "MU"]),
    ("cloud", "Cloud", "Layer 2", ["MSFT", "AMZN", "GOOGL", "ORCL"]),
    ("apps_smb", "Apps & SMB", "Layer 3", ["IGV", "NOW", "CRM", "PLTR", "SHOP", "INTU", "APP", "DDOG"]),
]

HYPERSCALER_TICKERS = ["MSFT", "AMZN", "GOOGL", "META"]
ENTERPRISE_SAAS_TICKERS = ["NOW", "CRM", "PLTR", "SNOW", "DDOG", "MDB", "NET"]
SMB_TICKERS = ["SHOP", "INTU", "GDDY", "WIX", "HUBS"]
GIG_TICKERS = ["UPWK", "FVRR"]
EDGE_HARDWARE_TICKERS = ["AAPL", "QCOM", "DELL", "HPQ", "ARM"]

_REFRESH_LOCK = threading.Lock()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(val)))


def _scale(val: Optional[float], lo: float, hi: float, default: float = 50.0) -> float:
    if val is None or not math.isfinite(val) or hi == lo:
        return default
    return _clamp(((val - lo) / (hi - lo)) * 100.0)


def _median_valid(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None and math.isfinite(v)]
    if not clean:
        return None
    return round(statistics.median(clean), 2)


def _parse_pct_cell(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and math.isfinite(raw):
        return round(float(raw) * 100.0, 2) if 0.0 <= float(raw) <= 1.0 else round(float(raw), 2)
    s = str(raw).strip()
    if not s or s in (".", "S", "D", "N", "NA", "N/A", "-"):
        return None
    if s.endswith("%"):
        s = s[:-1].strip()
    try:
        v = float(s)
        return round(v, 2) if math.isfinite(v) else None
    except ValueError:
        return None


def _find_btos_period_start(header_row: Tuple[Any, ...]) -> Optional[int]:
    for idx, val in enumerate(header_row):
        s = str(val or "").strip()
        if len(s) == 6 and s.isdigit():
            return idx
    return None


def parse_btos_national_bytes(raw_bytes: bytes) -> Dict[str, Any]:
    """Parse Census BTOS National.xlsx Response Estimates sheet for Q7, Q8, Q28 ('Yes')."""
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        if "Response Estimates" not in wb.sheetnames:
            return {}
        ws = wb["Response Estimates"]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows:
        return {}
    hdr = rows[0]
    p_start = _find_btos_period_start(hdr)
    if p_start is None:
        return {}
    periods = [str(hdr[i] or "").strip() for i in range(p_start, len(hdr))]

    out: Dict[str, Dict[str, Any]] = {}
    targets = {
        "7": "business_ai",
        "8": "employee_genai",
        "28": "intent_6m",
    }
    for row in rows[1:]:
        if len(row) <= p_start:
            continue
        qid = str(row[0] or "").strip()
        if qid not in targets:
            continue
        ans = str(row[p_start - 1] or "").strip().lower()
        if ans != "yes":
            continue
        series_pts: List[Dict[str, Any]] = []
        for idx, period in enumerate(periods):
            col_i = p_start + idx
            if col_i >= len(row) or not period:
                continue
            pct = _parse_pct_cell(row[col_i])
            if pct is not None:
                series_pts.append({"period": period, "pct": pct})
        # Columns are newest-first; sort chronologically
        series_pts.sort(key=lambda x: x["period"])
        if not series_pts:
            continue
        latest = series_pts[-1]
        ref_idx = max(0, len(series_pts) - 7)
        delta_6p = round(latest["pct"] - series_pts[ref_idx]["pct"], 2) if len(series_pts) > 1 else None
        out[targets[qid]] = {
            "question_id": qid,
            "latest_period": latest["period"],
            "latest_pct": latest["pct"],
            "delta_6p_pp": delta_6p,
            "history": series_pts[-18:],
        }

    latest_period = max(
        (v.get("latest_period", "") for v in out.values()),
        default="",
    )
    return {"latest_period": latest_period, **out}


def parse_btos_sector_bytes(raw_bytes: bytes) -> Dict[str, Any]:
    """Parse Census BTOS Sector.xlsx Response Estimates sheet for Q7 ('Yes') by NAICS."""
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        if "Response Estimates" not in wb.sheetnames:
            return {}
        ws = wb["Response Estimates"]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows:
        return {}
    hdr = rows[0]
    p_start = _find_btos_period_start(hdr)
    if p_start is None:
        return {}
    periods = [str(hdr[i] or "").strip() for i in range(p_start, len(hdr))]

    sectors: List[Dict[str, Any]] = []
    latest_period = ""
    for row in rows[1:]:
        if len(row) <= p_start:
            continue
        code = str(row[0] or "").strip()
        if code in ("", "XX") or code not in NAICS_SECTOR_NAMES:
            continue
        qid = str(row[1] or "").strip()
        if qid != "7":
            continue
        ans = str(row[p_start - 1] or "").strip().lower()
        if ans != "yes":
            continue
        pts: List[Tuple[str, float]] = []
        for idx, period in enumerate(periods):
            col_i = p_start + idx
            if col_i >= len(row) or not period:
                continue
            pct = _parse_pct_cell(row[col_i])
            if pct is not None:
                pts.append((period, pct))
        if not pts:
            continue
        pts.sort(key=lambda x: x[0])
        cur_p, cur_pct = pts[-1]
        if cur_p > latest_period:
            latest_period = cur_p
        prev_idx = max(0, len(pts) - 4)
        delta_3p = round(cur_pct - pts[prev_idx][1], 2) if len(pts) > 1 else None
        sectors.append(
            {
                "code": code,
                "name": NAICS_SECTOR_NAMES[code],
                "pct": cur_pct,
                "period": cur_p,
                "delta_3p_pp": delta_3p,
                "is_tech": code in _TECH_NAICS,
            }
        )

    sectors.sort(key=lambda s: s["pct"], reverse=True)
    non_tech = [s["pct"] for s in sectors if not s["is_tech"]]
    non_tech_median = round(statistics.median(non_tech), 2) if non_tech else None
    breadth_20 = (
        round((sum(1 for v in non_tech if v >= 20.0) / len(non_tech)) * 100.0, 1)
        if non_tech
        else None
    )
    return {
        "latest_period": latest_period,
        "sectors": sectors,
        "non_tech_median_pct": non_tech_median,
        "non_tech_breadth_20_pct": breadth_20,
    }


def _fetch_btos_data() -> Dict[str, Any]:
    nat: Dict[str, Any] = {}
    sec: Dict[str, Any] = {}
    with requests.Session() as sess:
        try:
            r = sess.get(f"{_BTOS_BASE}/National.xlsx", headers=_BROWSER_HEADERS, timeout=18)
            if r.status_code == 200 and len(r.content) > 5000:
                nat = parse_btos_national_bytes(r.content)
        except Exception:
            pass
        try:
            r = sess.get(f"{_BTOS_BASE}/Sector.xlsx", headers=_BROWSER_HEADERS, timeout=22)
            if r.status_code == 200 and len(r.content) > 5000:
                sec = parse_btos_sector_bytes(r.content)
        except Exception:
            pass
    return {
        "latest_period": nat.get("latest_period") or sec.get("latest_period") or "",
        "business_ai": nat.get("business_ai"),
        "employee_genai": nat.get("employee_genai"),
        "intent_6m": nat.get("intent_6m"),
        "sectors": sec.get("sectors") or [],
        "non_tech_median_pct": sec.get("non_tech_median_pct"),
        "non_tech_breadth_20_pct": sec.get("non_tech_breadth_20_pct"),
    }


def _summarize_fred_series(
    sid: str,
    meta: Dict[str, str],
    pts: List[Tuple[str, float]],
) -> Optional[Dict[str, Any]]:
    if not pts:
        return None
    pts_sorted = sorted(pts, key=lambda x: x[0])
    freq = meta["freq"]

    yoy_pp: Optional[float] = None
    if freq == "weekly" and len(pts_sorted) >= 8:
        cur_val = round(sum(v for _, v in pts_sorted[-4:]) / 4.0, 2)
        cur_date = pts_sorted[-1][0]
        yoy_pct = None
        if len(pts_sorted) >= 56:
            prev_val = sum(v for _, v in pts_sorted[-56:-52]) / 4.0
            if prev_val > 0:
                yoy_pct = round(((cur_val - prev_val) / prev_val) * 100.0, 2)
            yoy_pp = round(cur_val - prev_val, 2)
        delta_6m_pct = None
        if len(pts_sorted) >= 30:
            prev6 = sum(v for _, v in pts_sorted[-30:-26]) / 4.0
            if prev6 > 0:
                delta_6m_pct = round(((cur_val - prev6) / prev6) * 100.0, 2)
        spark = [{"date": d, "value": round(v, 2)} for d, v in pts_sorted[-26:]]
    else:
        cur_date, cur_raw = pts_sorted[-1]
        cur_val = round(float(cur_raw), 3)
        lag_yoy = 4 if freq == "quarterly" else 12
        lag_6m = 2 if freq == "quarterly" else 6
        yoy_pct = None
        if len(pts_sorted) > lag_yoy:
            prev = float(pts_sorted[-(lag_yoy + 1)][1])
            if prev > 0:
                yoy_pct = round(((cur_val - prev) / prev) * 100.0, 2)
            yoy_pp = round(cur_val - prev, 2)
        delta_6m_pct = None
        if len(pts_sorted) > lag_6m:
            prev6 = float(pts_sorted[-(lag_6m + 1)][1])
            if prev6 > 0:
                delta_6m_pct = round(((cur_val - prev6) / prev6) * 100.0, 2)
        spark = [{"date": d, "value": round(float(v), 3)} for d, v in pts_sorted[-18:]]

    return {
        "id": sid,
        "label": meta["label"],
        "unit": meta["unit"],
        "freq": freq,
        "latest_date": cur_date,
        "latest_value": cur_val,
        "yoy_pct": yoy_pct,
        "yoy_pp": yoy_pp,
        "delta_6m_pct": delta_6m_pct,
        "history": spark,
    }


def _fetch_fred_diffusion() -> Dict[str, Any]:
    raw_map = _fetch_fred_batch(list(FRED_DIFFUSION_SERIES.keys()), months_back=30)
    out: Dict[str, Any] = {}
    for sid, meta in FRED_DIFFUSION_SERIES.items():
        summary = _summarize_fred_series(sid, meta, raw_map.get(sid, []))
        if summary:
            out[sid] = summary
    return out


def _fetch_hn_velocity() -> Dict[str, Any]:
    now_ts = int(datetime.now(timezone.utc).timestamp())
    d30 = now_ts - 30 * 86400
    d60 = now_ts - 60 * 86400
    base = "https://hn.algolia.com/api/v1/search_by_date"
    with requests.Session() as sess:
        r_ai = sess.get(
            base,
            params={"tags": "show_hn", "query": "AI", "numericFilters": f"created_at_i>{d30}", "hitsPerPage": 1},
            timeout=10,
        ).json()
        r_prev = sess.get(
            base,
            params={
                "tags": "show_hn",
                "query": "AI",
                "numericFilters": f"created_at_i>{d60},created_at_i<={d30}",
                "hitsPerPage": 1,
            },
            timeout=10,
        ).json()
        r_all = sess.get(
            base,
            params={"tags": "show_hn", "numericFilters": f"created_at_i>{d30}", "hitsPerPage": 1},
            timeout=10,
        ).json()
    ai_30 = int(r_ai.get("nbHits") or 0)
    ai_prev = int(r_prev.get("nbHits") or 0)
    total_30 = int(r_all.get("nbHits") or 0)
    mom_pct = round(((ai_30 - ai_prev) / ai_prev) * 100.0, 1) if ai_prev > 0 else None
    share_pct = round((ai_30 / total_30) * 100.0, 1) if total_30 > 0 else None
    return {
        "ai_launches_30d": ai_30,
        "ai_launches_prior_30d": ai_prev,
        "mom_pct": mom_pct,
        "total_show_hn_30d": total_30,
        "ai_share_pct": share_pct,
    }


def _extract_ticker_close_series(df: pd.DataFrame, sym: str, multi: bool) -> pd.Series:
    if df is None or df.empty:
        return pd.Series(dtype=float)
    try:
        if multi:
            if isinstance(df.columns, pd.MultiIndex):
                if sym in df.columns.get_level_values(0):
                    sub = df[sym]
                    col = "Close" if "Close" in sub.columns else ("Adj Close" if "Adj Close" in sub.columns else sub.columns[0])
                    return pd.to_numeric(sub[col], errors="coerce").dropna()
                if "Close" in df.columns.get_level_values(0) and sym in df["Close"].columns:
                    return pd.to_numeric(df["Close"][sym], errors="coerce").dropna()
            return pd.Series(dtype=float)
        col = "Close" if "Close" in df.columns else ("Adj Close" if "Adj Close" in df.columns else df.columns[0])
        return pd.to_numeric(df[col], errors="coerce").dropna()
    except Exception:
        return pd.Series(dtype=float)


def _fetch_value_chain_layers() -> Dict[str, Any]:
    all_syms = sorted({s for _, _, _, syms in VALUE_CHAIN_LAYERS for s in syms})
    df = yf.download(
        all_syms,
        period="6mo",
        interval="1d",
        group_by="ticker",
        auto_adjust=True,
        progress=False,
        threads=True,
    )
    multi = len(all_syms) > 1
    layers_out: List[Dict[str, Any]] = []
    ret3m_by_id: Dict[str, Optional[float]] = {}

    for lid, label, tag, syms in VALUE_CHAIN_LAYERS:
        tickers_out: List[Dict[str, Any]] = []
        r1_list: List[float] = []
        r3_list: List[float] = []
        for sym in syms:
            s = _extract_ticker_close_series(df, sym, multi)
            if len(s) < 5:
                continue
            last_px = float(s.iloc[-1])
            ret_1m = None
            ret_3m = None
            if len(s) >= 22 and float(s.iloc[-22]) > 0:
                ret_1m = round(((last_px / float(s.iloc[-22])) - 1.0) * 100.0, 2)
                r1_list.append(ret_1m)
            if len(s) >= 64 and float(s.iloc[-64]) > 0:
                ret_3m = round(((last_px / float(s.iloc[-64])) - 1.0) * 100.0, 2)
                r3_list.append(ret_3m)
            elif len(s) >= 40 and float(s.iloc[0]) > 0:
                ret_3m = round(((last_px / float(s.iloc[0])) - 1.0) * 100.0, 2)
                r3_list.append(ret_3m)
            tickers_out.append(
                {
                    "symbol": sym,
                    "price": round(last_px, 2),
                    "ret_1m_pct": ret_1m,
                    "ret_3m_pct": ret_3m,
                }
            )
        avg_1m = round(sum(r1_list) / len(r1_list), 2) if r1_list else None
        avg_3m = round(sum(r3_list) / len(r3_list), 2) if r3_list else None
        ret3m_by_id[lid] = avg_3m
        layers_out.append(
            {
                "id": lid,
                "label": label,
                "layer_tag": tag,
                "ret_1m_pct": avg_1m,
                "ret_3m_pct": avg_3m,
                "tickers": tickers_out,
            }
        )

    apps_3m = ret3m_by_id.get("apps_smb")
    infra_vals = [v for v in (ret3m_by_id.get("power_grid"), ret3m_by_id.get("silicon")) if v is not None]
    infra_avg = (sum(infra_vals) / len(infra_vals)) if infra_vals else None
    spread_3m = round(apps_3m - infra_avg, 2) if (apps_3m is not None and infra_avg is not None) else None
    return {
        "layers": layers_out,
        "diffusion_rotation_spread_3m": spread_3m,
    }


def _extract_q_series(df: Optional[pd.DataFrame], candidate_names: Tuple[str, ...]) -> List[Tuple[str, float]]:
    if df is None or df.empty:
        return []
    row_key = None
    lower_map = {str(k).lower(): k for k in df.index}
    for cand in candidate_names:
        if cand in lower_map:
            row_key = lower_map[cand]
            break
    if row_key is None:
        for k in df.index:
            lk = str(k).lower()
            if any(cand in lk for cand in candidate_names):
                row_key = k
                break
    if row_key is None:
        return []
    pts: List[Tuple[str, float]] = []
    for col in df.columns:
        val = df.loc[row_key, col]
        if pd.isna(val):
            continue
        try:
            fv = float(val)
            if math.isfinite(fv):
                pts.append((str(col)[:10], fv))
        except Exception:
            continue
    # Newest first
    pts.sort(key=lambda x: x[0], reverse=True)
    return pts


def _calc_yoy_from_quarterly(pts: List[Tuple[str, float]], abs_val: bool = False) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    if not pts:
        return None, None, None
    latest_date, latest_raw = pts[0]
    cur = abs(latest_raw) if abs_val else latest_raw
    # Match YoY quarter (~330-400d earlier) or fallback to index 4
    prev = None
    try:
        dt0 = datetime.fromisoformat(latest_date)
        for d_str, v_raw in pts[1:]:
            dt = datetime.fromisoformat(d_str)
            gap = (dt0 - dt).days
            if 320 <= gap <= 410:
                prev = abs(v_raw) if abs_val else v_raw
                break
    except Exception:
        pass
    if prev is None and len(pts) >= 5:
        prev = abs(pts[4][1]) if abs_val else pts[4][1]
    yoy = None
    if prev is not None and prev > 0:
        yoy = round(((cur - prev) / prev) * 100.0, 2)
    return round(cur / 1e9, 2), yoy, latest_date


def _fetch_single_ticker_fundamentals(sym: str, need_capex: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "symbol": sym,
        "latest_quarter": None,
        "revenue_q_b": None,
        "revenue_yoy_pct": None,
        "gross_margin_pct": None,
        "capex_q_b": None,
        "capex_ttm_b": None,
        "capex_yoy_pct": None,
    }
    try:
        t = yf.Ticker(sym)
        qis = t.quarterly_income_stmt
        rev_pts = _extract_q_series(qis, ("total revenue", "operating revenue"))
        rev_b, rev_yoy, q_date = _calc_yoy_from_quarterly(rev_pts, abs_val=False)
        out["revenue_q_b"] = rev_b
        out["revenue_yoy_pct"] = rev_yoy
        out["latest_quarter"] = q_date

        gp_pts = _extract_q_series(qis, ("gross profit",))
        if gp_pts and rev_pts and gp_pts[0][0] == rev_pts[0][0] and rev_pts[0][1] > 0:
            out["gross_margin_pct"] = round((gp_pts[0][1] / rev_pts[0][1]) * 100.0, 1)

        if need_capex:
            qcf = t.quarterly_cashflow
            cap_pts = _extract_q_series(qcf, ("capital expenditure", "purchase of ppe"))
            cap_b, cap_yoy, cap_date = _calc_yoy_from_quarterly(cap_pts, abs_val=True)
            out["capex_q_b"] = cap_b
            out["capex_yoy_pct"] = cap_yoy
            if not out["latest_quarter"] and cap_date:
                out["latest_quarter"] = cap_date
            if len(cap_pts) >= 4:
                out["capex_ttm_b"] = round(sum(abs(v) for _, v in cap_pts[:4]) / 1e9, 2)
    except Exception:
        pass
    return out


def _fetch_fundamentals_baskets() -> Dict[str, Any]:
    all_syms = sorted(
        set(HYPERSCALER_TICKERS + ENTERPRISE_SAAS_TICKERS + SMB_TICKERS + GIG_TICKERS + EDGE_HARDWARE_TICKERS)
    )
    capex_set = set(HYPERSCALER_TICKERS)
    by_sym: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {sym: pool.submit(_fetch_single_ticker_fundamentals, sym, sym in capex_set) for sym in all_syms}
        for sym, fut in futs.items():
            try:
                by_sym[sym] = fut.result(timeout=20)
            except Exception:
                by_sym[sym] = {"symbol": sym}

    hyper_items = [by_sym[s] for s in HYPERSCALER_TICKERS if s in by_sym]
    saas_items = [by_sym[s] for s in ENTERPRISE_SAAS_TICKERS if s in by_sym]
    smb_items = [by_sym[s] for s in SMB_TICKERS if s in by_sym]
    gig_items = [by_sym[s] for s in GIG_TICKERS if s in by_sym]
    edge_items = [by_sym[s] for s in EDGE_HARDWARE_TICKERS if s in by_sym]

    hyper_capex_ttm_total = round(sum(float(x.get("capex_ttm_b") or 0.0) for x in hyper_items), 2)
    hyper_capex_q_total = round(sum(float(x.get("capex_q_b") or 0.0) for x in hyper_items), 2)

    return {
        "hyperscalers": {
            "tickers": hyper_items,
            "capex_ttm_total_b": hyper_capex_ttm_total if hyper_capex_ttm_total > 0 else None,
            "capex_q_total_b": hyper_capex_q_total if hyper_capex_q_total > 0 else None,
            "capex_yoy_median_pct": _median_valid([x.get("capex_yoy_pct") for x in hyper_items]),
            "revenue_yoy_median_pct": _median_valid([x.get("revenue_yoy_pct") for x in hyper_items]),
        },
        "enterprise_saas": {
            "tickers": saas_items,
            "revenue_yoy_median_pct": _median_valid([x.get("revenue_yoy_pct") for x in saas_items]),
        },
        "smb_gig": {
            "tickers": smb_items + gig_items,
            "smb_revenue_yoy_median_pct": _median_valid([x.get("revenue_yoy_pct") for x in smb_items]),
            "gig_revenue_yoy_median_pct": _median_valid([x.get("revenue_yoy_pct") for x in gig_items]),
            "combined_revenue_yoy_median_pct": _median_valid(
                [x.get("revenue_yoy_pct") for x in (smb_items + gig_items)]
            ),
        },
        "edge_hardware": {
            "tickers": edge_items,
            "revenue_yoy_median_pct": _median_valid([x.get("revenue_yoy_pct") for x in edge_items]),
            "gross_margin_median_pct": _median_valid([x.get("gross_margin_pct") for x in edge_items]),
        },
    }


def score_and_classify_diffusion(
    *,
    btos: Dict[str, Any],
    fred: Dict[str, Any],
    hn: Dict[str, Any],
    layers_data: Dict[str, Any],
    baskets: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute transparent 0-100 pillar scores, composite regime, and divergence flags."""
    biz_ai_pct = (btos.get("business_ai") or {}).get("latest_pct")
    intent_pct = (btos.get("intent_6m") or {}).get("latest_pct")
    btos_delta = (btos.get("business_ai") or {}).get("delta_6p_pp")
    non_tech_breadth = btos.get("non_tech_breadth_20_pct")

    baba_yoy = (fred.get("BABATOTALSAUS") or {}).get("yoy_pct")
    bahba_yoy = (fred.get("BAHBATOTALSAUS") or {}).get("yoy_pct")
    prod_yoy = (fred.get("OPHNFB") or {}).get("yoy_pct")
    elec_orders_yoy = (fred.get("A34SNO") or {}).get("yoy_pct")
    core_capex_orders_yoy = (fred.get("ACOGNO") or {}).get("yoy_pct")
    power_yoy = (fred.get("IPG2211S") or {}).get("yoy_pct")

    hn_share = hn.get("ai_share_pct")
    hn_mom = hn.get("mom_pct")

    hyper_capex_yoy = (baskets.get("hyperscalers") or {}).get("capex_yoy_median_pct")
    saas_yoy = (baskets.get("enterprise_saas") or {}).get("revenue_yoy_median_pct")
    smb_yoy = (baskets.get("smb_gig") or {}).get("smb_revenue_yoy_median_pct")
    gig_yoy = (baskets.get("smb_gig") or {}).get("gig_revenue_yoy_median_pct")
    edge_yoy = (baskets.get("edge_hardware") or {}).get("revenue_yoy_median_pct")

    layers = layers_data.get("layers") or []
    layer_map = {l["id"]: l for l in layers}
    power_3m = (layer_map.get("power_grid") or {}).get("ret_3m_pct")
    spread_3m = layers_data.get("diffusion_rotation_spread_3m")

    # Pillar 1: Micro-Economy (0-100)
    micro_score = round(
        0.25 * _scale(biz_ai_pct, 8.0, 35.0)
        + 0.15 * _scale(non_tech_breadth, 20.0, 80.0)
        + 0.20 * _scale(bahba_yoy if bahba_yoy is not None else baba_yoy, -5.0, 20.0)
        + 0.15 * _scale(hn_share, 8.0, 30.0)
        + 0.25 * _scale(smb_yoy, 0.0, 25.0),
        1,
    )

    # Pillar 2: Enterprise Monetization (0-100)
    capex_spread = (
        round(saas_yoy - hyper_capex_yoy, 2)
        if (saas_yoy is not None and hyper_capex_yoy is not None)
        else None
    )
    monetization_health = _scale(capex_spread, -45.0, 10.0) if capex_spread is not None else 50.0
    enterprise_score = round(
        0.45 * _scale(saas_yoy, 2.0, 30.0)
        + 0.30 * monetization_health
        + 0.25 * _scale(prod_yoy, 0.0, 3.8),
        1,
    )

    # Pillar 3: Physical Backbone (0-100)
    physical_score = round(
        0.25 * _scale(elec_orders_yoy, -5.0, 20.0)
        + 0.20 * _scale(core_capex_orders_yoy, -5.0, 15.0)
        + 0.15 * _scale(power_yoy, -5.0, 6.0)
        + 0.25 * _scale(edge_yoy, -5.0, 20.0)
        + 0.15 * _scale(power_3m, -12.0, 20.0),
        1,
    )

    composite_score = round(0.35 * micro_score + 0.40 * enterprise_score + 0.25 * physical_score, 1)

    # Regime classification
    if composite_score >= 62.0 and enterprise_score >= 55.0 and micro_score >= 55.0:
        regime = "Diffusing"
        tone = "bullish"
        verdict = (
            "Real-economy adoption, SaaS monetization, and physical buildout are confirming each other — "
            "broadening AI from Big Tech CapEx into an economic engine."
        )
    elif (
        hyper_capex_yoy is not None
        and hyper_capex_yoy >= 25.0
        and (
            enterprise_score < 48.0
            or (saas_yoy is not None and saas_yoy < 10.0 and spread_3m is not None and spread_3m < -15.0)
        )
    ) or composite_score < 45.0:
        regime = "CapEx Air Pocket"
        tone = "bearish"
        verdict = (
            "Hyperscaler CapEx is running well ahead of downstream monetization or SMB diffusion — "
            "watch for ROI scrutiny and multiple compression."
        )
    else:
        regime = "Buildout"
        tone = "neutral"
        verdict = (
            "Infrastructure and physical orders remain strong while downstream enterprise & SMB monetization "
            "is still catching up — watch SaaS YoY vs. CapEx spread for confirmation."
        )

    # Divergence flags
    divergences: List[Dict[str, str]] = []
    if capex_spread is not None and hyper_capex_yoy is not None and saas_yoy is not None:
        if hyper_capex_yoy >= 25.0 and saas_yoy < 15.0:
            divergences.append(
                {
                    "id": "capex_vs_saas_lag",
                    "kind": "bearish",
                    "title": "CapEx-to-Monetization Lag",
                    "detail": (
                        f"Hyperscaler CapEx is growing {hyper_capex_yoy:+.1f}% YoY while the Enterprise SaaS "
                        f"basket median is {saas_yoy:+.1f}% YoY — infrastructure spend still outpaces downstream revenue."
                    ),
                    "metric_badge": f"Spread {capex_spread:+.1f} pp",
                }
            )
        elif saas_yoy >= 18.0 and hyper_capex_yoy >= 15.0:
            divergences.append(
                {
                    "id": "capex_monetization_sync",
                    "kind": "bullish",
                    "title": "CapEx & SaaS Monetization in Sync",
                    "detail": (
                        f"Enterprise SaaS median growth ({saas_yoy:+.1f}% YoY) is validating elevated "
                        f"Hyperscaler CapEx ({hyper_capex_yoy:+.1f}% YoY)."
                    ),
                    "metric_badge": f"SaaS {saas_yoy:+.1f}%",
                }
            )

    if biz_ai_pct is not None and biz_ai_pct >= 20.0 and (baba_yoy or 0) > 5.0:
        divergences.append(
            {
                "id": "real_economy_broadening",
                "kind": "bullish",
                "title": "Real-Economy Adoption Broadening",
                "detail": (
                    f"Census BTOS shows {biz_ai_pct:.1f}% of U.S. businesses using AI "
                    + (f"({intent_pct:.1f}% 6M intent) " if intent_pct is not None else "")
                    + f"alongside {baba_yoy:+.1f}% YoY business applications."
                ),
                "metric_badge": f"BTOS {biz_ai_pct:.1f}%",
            }
        )

    if prod_yoy is not None and prod_yoy >= 2.0:
        divergences.append(
            {
                "id": "productivity_inflection",
                "kind": "bullish",
                "title": "Labor Productivity Inflecting",
                "detail": (
                    f"Nonfarm labor productivity (OPHNFB) is up {prod_yoy:+.2f}% YoY — "
                    "macro output-per-hour gains support the economic-engine thesis."
                ),
                "metric_badge": f"OPHNFB {prod_yoy:+.1f}%",
            }
        )

    if spread_3m is not None:
        if spread_3m >= 6.0:
            divergences.append(
                {
                    "id": "stack_broadening",
                    "kind": "bullish",
                    "title": "Market Rotating Into Diffusion Layer",
                    "detail": (
                        f"Apps & SMB (Layer 3) outperformed Power/Silicon (Layers 0–1) by {spread_3m:+.1f} pp over 3M."
                    ),
                    "metric_badge": f"L3−Infra {spread_3m:+.1f} pp",
                }
            )
        elif spread_3m <= -10.0:
            divergences.append(
                {
                    "id": "infra_only_trade",
                    "kind": "watch",
                    "title": "Infra-Heavy Market Concentration",
                    "detail": (
                        f"Apps & SMB lagged Power/Silicon by {spread_3m:+.1f} pp over 3M — market is still "
                        "pricing picks-and-shovels ahead of software diffusion."
                    ),
                    "metric_badge": f"L3−Infra {spread_3m:+.1f} pp",
                }
            )

    if smb_yoy is not None and gig_yoy is not None and (smb_yoy - gig_yoy) >= 12.0:
        divergences.append(
            {
                "id": "smb_vs_gig_split",
                "kind": "watch",
                "title": "Solopreneur Tools Outpacing Gig Platforms",
                "detail": (
                    f"SMB tooling median revenue is {smb_yoy:+.1f}% YoY vs. Gig marketplaces "
                    f"({gig_yoy:+.1f}% YoY) — consistent with AI empowering operators over commoditized gigs."
                ),
                "metric_badge": f"Δ {smb_yoy - gig_yoy:+.1f} pp",
            }
        )

    if btos_delta is not None and btos_delta <= -2.0:
        divergences.append(
            {
                "id": "btos_cooling",
                "kind": "bearish",
                "title": "Census AI Usage Cooling",
                "detail": f"BTOS business AI adoption slipped {btos_delta:+.1f} pp over the last 6 survey periods.",
                "metric_badge": f"BTOS Δ {btos_delta:+.1f} pp",
            }
        )

    # Unscored diagnostic: White-Collar AI Labor Pulse (USINFO, USPBS, Bachelor's+ Unemp vs U-3)
    usinfo = fred.get("USINFO") or {}
    uspbs = fred.get("USPBS") or {}
    bach_s = fred.get("LNS14027662") or {}
    unrate_s = fred.get("UNRATE") or {}

    info_val = usinfo.get("latest_value")
    info_yoy = usinfo.get("yoy_pct")
    info_6m = usinfo.get("delta_6m_pct")
    pbs_val = uspbs.get("latest_value")
    pbs_yoy = uspbs.get("yoy_pct")
    bach_unemp = bach_s.get("latest_value")
    bach_yoy_pp = bach_s.get("yoy_pp")
    headline_unemp = unrate_s.get("latest_value")
    headline_yoy_pp = unrate_s.get("yoy_pp")
    bach_minus_headline_pp = (
        round(float(bach_unemp) - float(headline_unemp), 2)
        if (bach_unemp is not None and headline_unemp is not None)
        else None
    )

    white_collar_labor: Optional[Dict[str, Any]] = None
    if any(v is not None for v in (info_val, pbs_val, bach_unemp, headline_unemp)):
        if (
            info_yoy is not None
            and info_yoy <= -2.0
            and prod_yoy is not None
            and prod_yoy >= 1.5
            and (headline_unemp is None or headline_unemp <= 4.5)
        ):
            wc_status = "AI Compression"
            wc_tone = "watch"
            wc_summary = (
                f"Info & Tech payrolls are down {info_yoy:+.1f}% YoY while labor productivity climbs "
                f"{prod_yoy:+.2f}% YoY"
                + (f" and broad U-3 holds at {headline_unemp:.1f}%" if headline_unemp is not None else "")
                + " — consistent with white-collar efficiency gains (margin tailwind / per-seat SaaS watch)."
            )
            divergences.append(
                {
                    "id": "white_collar_ai_compression",
                    "kind": "watch",
                    "title": "White-Collar AI Compression",
                    "detail": wc_summary,
                    "metric_badge": f"USINFO {info_yoy:+.1f}% · Prod {prod_yoy:+.1f}%",
                }
            )
        elif info_yoy is not None and info_yoy >= 1.0:
            wc_status = "Hiring Expanding"
            wc_tone = "bullish"
            wc_summary = (
                f"Info & Tech payrolls are expanding ({info_yoy:+.1f}% YoY) alongside broader knowledge-work "
                "demand — no visible headcount substitution drag."
            )
        elif info_yoy is not None and info_yoy <= -2.0:
            wc_status = "Tech Contraction"
            wc_tone = "bearish"
            wc_summary = (
                f"Info & Tech payrolls contracted {info_yoy:+.1f}% YoY without offsetting productivity surge — "
                "watch software seat growth and IT hiring budgets."
            )
        else:
            wc_status = "Balanced"
            wc_tone = "neutral"
            wc_summary = (
                "Knowledge-work payrolls and college-educated unemployment remain broadly balanced relative to "
                "the headline labor market."
            )

        white_collar_labor = {
            "status": wc_status,
            "tone": wc_tone,
            "summary": wc_summary,
            "info_payrolls_k": info_val,
            "info_payrolls_yoy_pct": info_yoy,
            "info_payrolls_6m_pct": info_6m,
            "info_date": usinfo.get("latest_date"),
            "prof_services_k": pbs_val,
            "prof_services_yoy_pct": pbs_yoy,
            "prof_services_date": uspbs.get("latest_date"),
            "bachelors_unemp_pct": bach_unemp,
            "bachelors_unemp_yoy_pp": bach_yoy_pp,
            "headline_unemp_pct": headline_unemp,
            "headline_unemp_yoy_pp": headline_yoy_pp,
            "bachelors_vs_headline_pp": bach_minus_headline_pp,
            "unemp_date": bach_s.get("latest_date") or unrate_s.get("latest_date"),
            "productivity_yoy_pct": prod_yoy,
        }

    return {
        "composite_score": composite_score,
        "regime": regime,
        "tone": tone,
        "verdict": verdict,
        "capex_monetization_spread_pp": capex_spread,
        "white_collar_labor": white_collar_labor,
        "pillars": [
            {
                "id": "micro",
                "label": "Micro-Economy",
                "subtitle": "Census BTOS, Business Apps, Indie Launches & SMB/Gig",
                "score": micro_score,
                "weight_pct": 35,
                "metrics": [
                    {
                        "label": "Census BTOS AI Use",
                        "value": f"{biz_ai_pct:.1f}%" if biz_ai_pct is not None else "—",
                        "delta": f"{btos_delta:+.1f} pp (6p)" if btos_delta is not None else None,
                    },
                    {
                        "label": "6M Forward Intent",
                        "value": f"{intent_pct:.1f}%" if intent_pct is not None else "—",
                        "delta": f"{non_tech_breadth:.0f}% non-tech ≥20%" if non_tech_breadth is not None else None,
                    },
                    {
                        "label": "High-Propensity Apps",
                        "value": f"{int((fred.get('BAHBATOTALSAUS') or {}).get('latest_value', 0)):,}" if fred.get("BAHBATOTALSAUS") else "—",
                        "delta": f"{bahba_yoy:+.1f}% YoY" if bahba_yoy is not None else None,
                    },
                    {
                        "label": "HN 'Show HN' AI Share",
                        "value": f"{hn_share:.1f}%" if hn_share is not None else "—",
                        "delta": f"{hn.get('ai_launches_30d', 0):,} / 30d" + (f" ({hn_mom:+.0f}% MoM)" if hn_mom is not None else ""),
                    },
                    {
                        "label": "SMB Tooling Rev YoY",
                        "value": f"{smb_yoy:+.1f}%" if smb_yoy is not None else "—",
                        "delta": f"Gig: {gig_yoy:+.1f}%" if gig_yoy is not None else None,
                    },
                ],
            },
            {
                "id": "enterprise",
                "label": "Enterprise Monetization",
                "subtitle": "Hyperscaler CapEx vs. SaaS Revenue & Productivity",
                "score": enterprise_score,
                "weight_pct": 40,
                "metrics": [
                    {
                        "label": "Hyperscaler CapEx YoY",
                        "value": f"{hyper_capex_yoy:+.1f}%" if hyper_capex_yoy is not None else "—",
                        "delta": (
                            f"TTM ${(baskets.get('hyperscalers') or {}).get('capex_ttm_total_b'):.0f}B"
                            if (baskets.get("hyperscalers") or {}).get("capex_ttm_total_b")
                            else None
                        ),
                    },
                    {
                        "label": "SaaS Basket Rev YoY",
                        "value": f"{saas_yoy:+.1f}%" if saas_yoy is not None else "—",
                        "delta": f"Spread {capex_spread:+.1f} pp" if capex_spread is not None else None,
                    },
                    {
                        "label": "Labor Productivity YoY",
                        "value": f"{prod_yoy:+.2f}%" if prod_yoy is not None else "—",
                        "delta": (fred.get("OPHNFB") or {}).get("latest_date"),
                    },
                ],
            },
            {
                "id": "physical",
                "label": "Physical Backbone",
                "subtitle": "Power Load, Electronics Orders & Edge Hardware",
                "score": physical_score,
                "weight_pct": 25,
                "metrics": [
                    {
                        "label": "Electronics Orders YoY",
                        "value": f"{elec_orders_yoy:+.1f}%" if elec_orders_yoy is not None else "—",
                        "delta": (
                            f"${(fred.get('A34SNO') or {}).get('latest_value', 0) / 1000:.1f}B"
                            if fred.get("A34SNO")
                            else None
                        ),
                    },
                    {
                        "label": "Core CapEx Orders YoY",
                        "value": f"{core_capex_orders_yoy:+.1f}%" if core_capex_orders_yoy is not None else "—",
                        "delta": (
                            f"${(fred.get('ACOGNO') or {}).get('latest_value', 0) / 1000:.1f}B"
                            if fred.get("ACOGNO")
                            else None
                        ),
                    },
                    {
                        "label": "Electric Power IP YoY",
                        "value": f"{power_yoy:+.1f}%" if power_yoy is not None else "—",
                        "delta": (fred.get("IPG2211S") or {}).get("latest_date"),
                    },
                    {
                        "label": "Edge Hardware Rev YoY",
                        "value": f"{edge_yoy:+.1f}%" if edge_yoy is not None else "—",
                        "delta": (
                            f"GM {(baskets.get('edge_hardware') or {}).get('gross_margin_median_pct'):.1f}%"
                            if (baskets.get("edge_hardware") or {}).get("gross_margin_median_pct") is not None
                            else None
                        ),
                    },
                ],
            },
        ],
        "divergences": divergences,
    }


def _read_cached_row(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    try:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ? LIMIT 1",
            (AI_DIFFUSION_CACHE_KEY,),
        ).fetchone()
        if not row or not row[0]:
            return None
        return json.loads(row[0])
    except Exception:
        return None


def _write_cached_row(conn: sqlite3.Connection, payload: Dict[str, Any]) -> None:
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (AI_DIFFUSION_CACHE_KEY, json.dumps(payload)),
        )
        conn.commit()
    except Exception:
        pass


def get_cached_ai_diffusion(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """Zero-network fast read of the cached AI Diffusion snapshot."""
    return _read_cached_row(conn)


def get_ai_diffusion(conn: sqlite3.Connection, force_refresh: bool = False) -> Dict[str, Any]:
    """Return cached or freshly computed AI Diffusion Monitor snapshot."""
    cached = _read_cached_row(conn)
    if cached and not force_refresh:
        gen_str = str(cached.get("generated_at") or "")
        try:
            gen_dt = datetime.fromisoformat(gen_str.replace("Z", "+00:00"))
            age_sec = (datetime.now(timezone.utc) - gen_dt).total_seconds()
            if age_sec < AI_DIFFUSION_TTL_SECONDS:
                return cached
        except Exception:
            pass

    with _REFRESH_LOCK:
        # Re-check cache inside lock in case another worker just refreshed
        if not force_refresh:
            cached2 = _read_cached_row(conn)
            if cached2:
                try:
                    gen_dt = datetime.fromisoformat(str(cached2.get("generated_at") or "").replace("Z", "+00:00"))
                    if (datetime.now(timezone.utc) - gen_dt).total_seconds() < AI_DIFFUSION_TTL_SECONDS:
                        return cached2
                except Exception:
                    pass

        btos: Dict[str, Any] = {}
        fred: Dict[str, Any] = {}
        hn: Dict[str, Any] = {}
        layers_data: Dict[str, Any] = {"layers": [], "diffusion_rotation_spread_3m": None}
        baskets: Dict[str, Any] = {}

        with ThreadPoolExecutor(max_workers=5) as pool:
            f_btos = pool.submit(_fetch_btos_data)
            f_fred = pool.submit(_fetch_fred_diffusion)
            f_hn = pool.submit(_fetch_hn_velocity)
            f_layers = pool.submit(_fetch_value_chain_layers)
            f_baskets = pool.submit(_fetch_fundamentals_baskets)
            for name, fut in (
                ("btos", f_btos),
                ("fred", f_fred),
                ("hn", f_hn),
                ("layers", f_layers),
                ("baskets", f_baskets),
            ):
                try:
                    res = fut.result(timeout=45)
                    if name == "btos":
                        btos = res
                    elif name == "fred":
                        fred = res
                    elif name == "hn":
                        hn = res
                    elif name == "layers":
                        layers_data = res
                    elif name == "baskets":
                        baskets = res
                except Exception:
                    pass

        scored = score_and_classify_diffusion(
            btos=btos,
            fred=fred,
            hn=hn,
            layers_data=layers_data,
            baskets=baskets,
        )

        snapshot: Dict[str, Any] = {
            "generated_at": _utc_now_iso(),
            **scored,
            "btos": btos,
            "fred": fred,
            "hn": hn,
            "value_chain": layers_data,
            "baskets": baskets,
        }
        _write_cached_row(conn, snapshot)
        return snapshot


def summarize_ai_diffusion_for_ai(snap: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Compact structured summary for Metis chat, debates, briefings, and Quant Agent."""
    if not snap or not isinstance(snap, dict):
        return None
    btos = snap.get("btos") or {}
    fred = snap.get("fred") or {}
    hn = snap.get("hn") or {}
    baskets = snap.get("baskets") or {}
    vc = snap.get("value_chain") or {}
    layers = vc.get("layers") or []
    return {
        "generated_at": snap.get("generated_at"),
        "regime": snap.get("regime"),
        "tone": snap.get("tone"),
        "composite_score": snap.get("composite_score"),
        "verdict": snap.get("verdict"),
        "pillar_scores": {p["id"]: p["score"] for p in (snap.get("pillars") or []) if "id" in p},
        "btos_business_ai_pct": (btos.get("business_ai") or {}).get("latest_pct"),
        "btos_employee_genai_pct": (btos.get("employee_genai") or {}).get("latest_pct"),
        "btos_intent_6m_pct": (btos.get("intent_6m") or {}).get("latest_pct"),
        "btos_period": btos.get("latest_period"),
        "btos_non_tech_median_pct": btos.get("non_tech_median_pct"),
        "biz_apps_yoy_pct": (fred.get("BABATOTALSAUS") or {}).get("yoy_pct"),
        "high_propensity_apps_yoy_pct": (fred.get("BAHBATOTALSAUS") or {}).get("yoy_pct"),
        "labor_productivity_yoy_pct": (fred.get("OPHNFB") or {}).get("yoy_pct"),
        "electronics_orders_yoy_pct": (fred.get("A34SNO") or {}).get("yoy_pct"),
        "power_generation_yoy_pct": (fred.get("IPG2211S") or {}).get("yoy_pct"),
        "hn_ai_launches_30d": hn.get("ai_launches_30d"),
        "hn_ai_share_pct": hn.get("ai_share_pct"),
        "hyperscaler_capex_ttm_b": (baskets.get("hyperscalers") or {}).get("capex_ttm_total_b"),
        "hyperscaler_capex_yoy_pct": (baskets.get("hyperscalers") or {}).get("capex_yoy_median_pct"),
        "saas_rev_yoy_pct": (baskets.get("enterprise_saas") or {}).get("revenue_yoy_median_pct"),
        "smb_rev_yoy_pct": (baskets.get("smb_gig") or {}).get("smb_revenue_yoy_median_pct"),
        "gig_rev_yoy_pct": (baskets.get("smb_gig") or {}).get("gig_revenue_yoy_median_pct"),
        "edge_hw_rev_yoy_pct": (baskets.get("edge_hardware") or {}).get("revenue_yoy_median_pct"),
        "capex_monetization_spread_pp": snap.get("capex_monetization_spread_pp"),
        "diffusion_rotation_spread_3m": vc.get("diffusion_rotation_spread_3m"),
        "layers_3m_pct": {l["id"]: l.get("ret_3m_pct") for l in layers if "id" in l},
        "white_collar_labor": snap.get("white_collar_labor"),
        "info_payrolls_yoy_pct": (snap.get("white_collar_labor") or {}).get("info_payrolls_yoy_pct"),
        "prof_services_yoy_pct": (snap.get("white_collar_labor") or {}).get("prof_services_yoy_pct"),
        "bachelors_unemp_pct": (snap.get("white_collar_labor") or {}).get("bachelors_unemp_pct"),
        "headline_unemp_pct": (snap.get("white_collar_labor") or {}).get("headline_unemp_pct"),
        "bachelors_vs_headline_pp": (snap.get("white_collar_labor") or {}).get("bachelors_vs_headline_pp"),
        "white_collar_status": (snap.get("white_collar_labor") or {}).get("status"),
        "divergences": [
            f"[{d.get('kind', '').upper()}] {d.get('title')}: {d.get('metric_badge')}"
            for d in (snap.get("divergences") or [])[:5]
        ],
    }
