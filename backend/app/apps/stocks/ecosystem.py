from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import threading
from typing import Any, Dict, List, Optional, Tuple

import yfinance as yf

_ECOSYSTEM_TTL_SECONDS = 43200
_MAX_ECOSYSTEM_ENTRIES = 64
_ECOSYSTEM_LOCK = threading.Lock()
_ECOSYSTEM_CACHE: Dict[str, Tuple[datetime, Dict[str, Any]]] = {}

_ECOSYSTEMS: List[Dict[str, Any]] = [
    {
        "id": "ai_hyperscaler_capex",
        "name": "AI & Hyperscaler Capex Cycle",
        "role": "Demand is directly tied to mega-cap cloud & AI infrastructure capex budgets.",
        "symbols": {
            "NVDA", "AVGO", "AMD", "TSM", "ASML", "ANET", "VRT", "SMCI",
            "MU", "MRVL", "ARM", "CLS", "ALAB", "COHR", "LITE", "ETN", "VST", "CEG",
        },
        "industries": (
            "semiconductor", "semiconductors", "electronic components",
            "computer hardware", "communication equipment",
        ),
        "sectors": set(),
        "proxies": [
            ("MSFT", "Microsoft"),
            ("META", "Meta"),
            ("GOOG", "Alphabet"),
            ("AMZN", "Amazon"),
            ("ORCL", "Oracle"),
        ],
    },
    {
        "id": "cloud_enterprise_it",
        "name": "Enterprise Cloud & SaaS IT Budgets",
        "role": "Tracks large-cap cloud & enterprise software spending appetite.",
        "symbols": {"CRM", "NOW", "SNOW", "DDOG", "MDB", "CRWD", "PANW", "ZS", "NET", "PLTR", "ADBE"},
        "industries": ("software", "information technology services"),
        "sectors": set(),
        "proxies": [
            ("MSFT", "Microsoft"),
            ("AMZN", "Amazon"),
            ("GOOG", "Alphabet"),
            ("CRM", "Salesforce"),
            ("NOW", "ServiceNow"),
        ],
    },
    {
        "id": "energy_upstream_capex",
        "name": "Oil & Gas Upstream Capex Cycle",
        "role": "Tracks supermajor & E&P capital expenditure discipline.",
        "symbols": set(),
        "industries": ("oil & gas", "energy equipment"),
        "sectors": {"energy"},
        "proxies": [
            ("XOM", "ExxonMobil"),
            ("CVX", "Chevron"),
            ("COP", "ConocoPhillips"),
            ("EOG", "EOG Resources"),
            ("SLB", "SLB"),
        ],
    },
    {
        "id": "industrial_infra_capex",
        "name": "Grid, Power & Industrial Capex",
        "role": "Tracks utility grid, power buildout, and heavy industrial spending.",
        "symbols": set(),
        "industries": ("electrical equipment", "heavy electrical", "industrial machinery"),
        "sectors": {"industrials"},
        "proxies": [
            ("NEE", "NextEra Energy"),
            ("DUK", "Duke Energy"),
            ("CAT", "Caterpillar"),
            ("UNP", "Union Pacific"),
            ("ETN", "Eaton"),
        ],
    },
    {
        "id": "consumer_retail_demand",
        "name": "Consumer & Retail Spend Pulse",
        "role": "Tracks broad consumer discretionary and retail demand elasticity.",
        "symbols": set(),
        "industries": ("retail", "apparel", "restaurants", "consumer"),
        "sectors": {"consumer cyclical", "consumer discretionary"},
        "proxies": [
            ("WMT", "Walmart"),
            ("COST", "Costco"),
            ("AMZN", "Amazon"),
            ("HD", "Home Depot"),
            ("V", "Visa"),
        ],
    },
]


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


def _find_row_series(df: Any, candidates: Tuple[str, ...]) -> Optional[Dict[str, float]]:
    if df is None or not hasattr(df, "empty") or df.empty:
        return None
    idx_map = {str(r).strip().lower(): r for r in df.index}
    matched = None
    for cand in candidates:
        if cand.lower() in idx_map:
            matched = idx_map[cand.lower()]
            break
    if matched is None:
        return None
    cols = sorted(list(df.columns))
    series: Dict[str, float] = {}
    for col in cols:
        val = _safe_float(df.loc[matched, col])
        if val is not None:
            label = col.strftime("%Y-%m-%d") if hasattr(col, "strftime") else str(col)[:10]
            series[label] = val
    return series if series else None


def _match_ecosystem(symbol: str, sector: Optional[str], industry: Optional[str]) -> Optional[Dict[str, Any]]:
    sym = (symbol or "").strip().upper()
    sec = (sector or "").strip().lower()
    ind = (industry or "").strip().lower()
    for eco in _ECOSYSTEMS:
        if sym in eco["symbols"]:
            return eco
    for eco in _ECOSYSTEMS:
        if ind and any(kw in ind for kw in eco["industries"]):
            return eco
    for eco in _ECOSYSTEMS:
        if sec and sec in eco["sectors"]:
            return eco
    return None


def _fetch_proxy_capex_item(proxy_sym: str, name: str) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "symbol": proxy_sym,
        "name": name,
        "latest_capex": None,
        "capex_yoy": None,
        "capex_to_revenue": None,
        "fcf_margin": None,
    }
    try:
        t = yf.Ticker(proxy_sym)
        fin = getattr(t, "financials", None)
        cf = getattr(t, "cashflow", None)
        rev_map = _find_row_series(fin, ("Total Revenue", "Operating Revenue")) or {}
        cx_map = _find_row_series(cf, ("Capital Expenditure", "Capital Expenditures")) or {}
        ocf_map = _find_row_series(cf, ("Operating Cash Flow", "Total Cash From Operating Activities")) or {}
        years = sorted(cx_map.keys())
        if years:
            latest_yr = years[-1]
            latest_cx = abs(cx_map[latest_yr])
            item["latest_capex"] = latest_cx
            if len(years) >= 2:
                prev_cx = abs(cx_map[years[-2]])
                if prev_cx > 0:
                    item["capex_yoy"] = round((latest_cx - prev_cx) / prev_cx, 4)
            rev = rev_map.get(latest_yr)
            if rev and rev > 0:
                item["capex_to_revenue"] = round(latest_cx / rev, 4)
                ocf = ocf_map.get(latest_yr)
                if ocf is not None:
                    item["fcf_margin"] = round((ocf - latest_cx) / rev, 4)
    except Exception:
        pass
    return item


def _get_ecosystem_capex(
    symbol: str,
    sector: Optional[str],
    industry: Optional[str],
    force_refresh: bool = False,
) -> Optional[Dict[str, Any]]:
    eco = _match_ecosystem(symbol, sector, industry)
    if not eco:
        return None
    eco_id = eco["id"]
    now = datetime.now(timezone.utc)
    if not force_refresh:
        with _ECOSYSTEM_LOCK:
            entry = _ECOSYSTEM_CACHE.get(eco_id)
            if entry is not None:
                ts, cached = entry
                if (now - ts).total_seconds() < _ECOSYSTEM_TTL_SECONDS:
                    return cached
                _ECOSYSTEM_CACHE.pop(eco_id, None)

    proxies: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = [pool.submit(_fetch_proxy_capex_item, s, n) for s, n in eco["proxies"]]
        for f in as_completed(futs):
            try:
                proxies.append(f.result())
            except Exception:
                pass
    order = {s: i for i, (s, _) in enumerate(eco["proxies"])}
    proxies.sort(key=lambda x: order.get(x["symbol"], 99))

    valid_cx = [p["latest_capex"] for p in proxies if p.get("latest_capex") is not None]
    agg_cx = sum(valid_cx) if valid_cx else None
    yoys = [p["capex_yoy"] for p in proxies if p.get("capex_yoy") is not None]
    agg_yoy = round(sum(yoys) / len(yoys), 4) if yoys else None
    intensities = [p["capex_to_revenue"] for p in proxies if p.get("capex_to_revenue") is not None]
    avg_int = round(sum(intensities) / len(intensities), 4) if intensities else None

    if agg_yoy is None:
        signal = "Unavailable"
        summary = "Proxy capex data unavailable."
    elif agg_yoy < -0.05:
        signal = "Contracting"
        summary = (
            f"Customer capex fell {agg_yoy * 100:.1f}% YoY across key proxies — "
            "watch for multi-quarter digestion or order air pockets."
        )
    elif agg_yoy < 0.05:
        signal = "Moderating"
        summary = (
            f"Customer capex slowed to {agg_yoy * 100:+.1f}% YoY "
            f"(avg {avg_int * 100:.1f}% of revenue)." if avg_int else f"Customer capex slowed to {agg_yoy * 100:+.1f}% YoY."
        )
    elif agg_yoy >= 0.20 and (avg_int or 0) >= 0.18:
        signal = "Elevated / Watch Peak"
        summary = (
            f"Customer capex surging {agg_yoy * 100:+.1f}% YoY while consuming "
            f"{avg_int * 100:.1f}% of customer sales — watch for future capex digestion."
        )
    else:
        signal = "Accelerating"
        summary = (
            f"Healthy customer capex expansion at {agg_yoy * 100:+.1f}% YoY"
            + (f" ({avg_int * 100:.1f}% of revenue)." if avg_int else ".")
        )

    payload = {
        "ecosystem_id": eco_id,
        "ecosystem_name": eco["name"],
        "role_description": eco["role"],
        "signal": signal,
        "summary": summary,
        "aggregate_capex": round(agg_cx, 2) if agg_cx is not None else None,
        "aggregate_capex_yoy": agg_yoy,
        "avg_capex_intensity": avg_int,
        "proxies": proxies,
    }
    if valid_cx:
        with _ECOSYSTEM_LOCK:
            expired = [
                k for k, (ts, _) in _ECOSYSTEM_CACHE.items()
                if (now - ts).total_seconds() >= _ECOSYSTEM_TTL_SECONDS
            ]
            for k in expired:
                _ECOSYSTEM_CACHE.pop(k, None)
            while len(_ECOSYSTEM_CACHE) >= _MAX_ECOSYSTEM_ENTRIES and eco_id not in _ECOSYSTEM_CACHE:
                oldest_key = min(_ECOSYSTEM_CACHE, key=lambda k: _ECOSYSTEM_CACHE[k][0])
                _ECOSYSTEM_CACHE.pop(oldest_key, None)
            _ECOSYSTEM_CACHE[eco_id] = (now, payload)
    return payload
