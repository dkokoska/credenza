"""Free, keyless US Federal Contract Awards engine powered by USAspending.gov.

Fetches quarterly contract obligations (for TTM & YoY growth trends) and top active
awards (with agency breakdown and direct usaspending.gov award links), caches per
symbol in SQLite (``alpha_federal_contracts_cache``, 7d TTL), and exposes zero-credit
helpers for Target Lock, AI Memos, Metis, and Congress × Contract convergence alerts.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import requests

from ...core.url_safety import validate_outbound_url

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 7 * 24 * 3600
_SPENDING_OVER_TIME_URL = "https://api.usaspending.gov/api/v2/search/spending_over_time/"
_SPENDING_BY_AWARD_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
_HEADERS = {
    "User-Agent": "Credenza/1.0 (local-research-workbench)",
    "Content-Type": "application/json",
    "Accept": "application/json",
}

RECIPIENT_ALIAS_MAP: Dict[str, List[str]] = {
    "LMT": ["LOCKHEED MARTIN"],
    "NOC": ["NORTHROP GRUMMAN"],
    "RTX": ["RAYTHEON", "PRATT & WHITNEY", "COLLINS AEROSPACE"],
    "GD": ["GENERAL DYNAMICS"],
    "LHX": ["L3HARRIS"],
    "BA": ["BOEING"],
    "PLTR": ["PALANTIR"],
    "LDOS": ["LEIDOS"],
    "BAH": ["BOOZ ALLEN HAMILTON"],
    "SAIC": ["SCIENCE APPLICATIONS INTERNATIONAL"],
    "CACI": ["CACI INTERNATIONAL"],
    "HII": ["HUNTINGTON INGALLS"],
    "AMZN": ["AMAZON WEB SERVICES", "AMAZON.COM"],
    "MSFT": ["MICROSOFT"],
    "GOOG": ["GOOGLE LLC"],
    "GOOGL": ["GOOGLE LLC"],
    "ORCL": ["ORACLE AMERICA"],
    "IBM": ["INTERNATIONAL BUSINESS MACHINES"],
    "ACN": ["ACCENTURE FEDERAL"],
    "UNH": ["OPTUM", "UNITEDHEALTH"],
    "HUM": ["HUMANA"],
    "CVS": ["AETNA", "CVS HEALTH"],
    "PFE": ["PFIZER"],
    "MRK": ["MERCK"],
    "CEG": ["CONSTELLATION ENERGY"],
    "GE": ["GENERAL ELECTRIC", "GE AEROSPACE"],
    "HON": ["HONEYWELL"],
    "CAT": ["CATERPILLAR"],
    "NVDA": ["NVIDIA"],
    "AMD": ["ADVANCED MICRO DEVICES"],
    "INTC": ["INTEL CORPORATION"],
    "TSLA": ["TESLA"],
    "CRWD": ["CROWDSTRIKE"],
    "PANW": ["PALO ALTO NETWORKS"],
    "SNOW": ["SNOWFLAKE"],
    "CRM": ["SALESFORCE"],
    "DELL": ["DELL FEDERAL"],
    "HPE": ["HEWLETT PACKARD ENTERPRISE"],
}

_SUFFIX_RE = re.compile(
    r"\b(incorporated|inc|corporation|corp|holdings|holding|group|plc|ltd|limited|company|co|llc|lp|nv|sa|se|class\s+[abc]|the|common\s+stock)\b\.?",
    re.IGNORECASE,
)


def ensure_federal_contracts_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alpha_federal_contracts_cache (
            symbol TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _resolve_recipient_terms(symbol: str, company_name: Optional[str] = None) -> List[str]:
    sym = str(symbol or "").strip().upper()
    if sym in RECIPIENT_ALIAS_MAP:
        return list(RECIPIENT_ALIAS_MAP[sym])
    raw = str(company_name or "").strip()
    if not raw:
        return []
    cleaned = _SUFFIX_RE.sub(" ", raw)
    cleaned = re.sub(r"[,\.\(\)]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().upper()
    if len(cleaned) < 4:
        return []
    return [cleaned]


def _safe_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    except (TypeError, ValueError):
        return None


def _compute_signal_label(
    ttm_usd: float,
    prior_ttm_usd: Optional[float],
    yoy_pct: Optional[float],
    award_count: int,
) -> str:
    if ttm_usd <= 0 and award_count == 0:
        return "None"
    if yoy_pct is not None and yoy_pct >= 25.0 and ttm_usd >= 50e6:
        return "Surging"
    if yoy_pct is not None and yoy_pct >= 5.0 and ttm_usd >= 10e6:
        return "Growing"
    if yoy_pct is not None and yoy_pct <= -15.0 and (prior_ttm_usd or 0.0) >= 10e6:
        return "Declining"
    if ttm_usd >= 100e6:
        return "Material"
    return "Minimal"


def build_federal_contracts_payload(
    symbol: str,
    recipient_terms: List[str],
    over_time_json: Optional[Dict[str, Any]],
    awards_json: Optional[Dict[str, Any]],
    *,
    revenue_usd: Optional[float] = None,
) -> Dict[str, Any]:
    """Pure parser building chart-ready federal contract obligations & award summary."""
    sym = str(symbol or "").strip().upper()

    # 1. Quarterly obligations series
    raw_ot = ((over_time_json or {}).get("results") or []) if isinstance(over_time_json, dict) else []
    q_parsed: List[Tuple[int, int, float]] = []
    for row in raw_ot:
        if not isinstance(row, dict):
            continue
        tp = row.get("time_period") or {}
        try:
            fy = int(tp.get("fiscal_year"))
            q = int(tp.get("quarter"))
        except (TypeError, ValueError):
            continue
        amt = _safe_float(row.get("Contract_Obligations"))
        if amt is None:
            amt = _safe_float(row.get("aggregated_amount"))
        q_parsed.append((fy, q, amt or 0.0))

    q_parsed.sort(key=lambda x: (x[0], x[1]))
    quarterly_series = [
        {
            "period": f"FY{str(fy)[-2:]} Q{q}",
            "fiscal_year": fy,
            "quarter": q,
            "amount_usd": round(amt, 2),
        }
        for fy, q, amt in q_parsed[-12:]
    ]

    ttm_usd = 0.0
    prior_ttm_usd: Optional[float] = None
    if len(q_parsed) >= 4:
        ttm_usd = round(sum(x[2] for x in q_parsed[-4:]), 2)
    elif q_parsed:
        ttm_usd = round(sum(x[2] for x in q_parsed), 2)

    if len(q_parsed) >= 8:
        prior_ttm_usd = round(sum(x[2] for x in q_parsed[-8:-4]), 2)

    yoy_growth_pct: Optional[float] = None
    if prior_ttm_usd is not None and prior_ttm_usd >= 100_000:
        yoy_growth_pct = round(((ttm_usd - prior_ttm_usd) / prior_ttm_usd) * 100.0, 1)

    contracts_to_rev_pct: Optional[float] = None
    if revenue_usd is not None and revenue_usd > 0 and ttm_usd > 0:
        contracts_to_rev_pct = round((ttm_usd / revenue_usd) * 100.0, 2)

    # 2. Top awards & agency breakdown
    raw_awards = ((awards_json or {}).get("results") or []) if isinstance(awards_json, dict) else []
    awards: List[Dict[str, Any]] = []
    agency_totals: Dict[str, Dict[str, Any]] = {}
    for row in raw_awards[:15]:
        if not isinstance(row, dict):
            continue
        amt = _safe_float(row.get("Award Amount")) or 0.0
        agency = str(row.get("Awarding Agency") or "Unknown").strip()
        gen_id = str(row.get("generated_internal_id") or "").strip()
        award_url = f"https://www.usaspending.gov/award/{gen_id}" if gen_id else None
        awards.append(
            {
                "award_id": str(row.get("Award ID") or ""),
                "recipient_name": str(row.get("Recipient Name") or ""),
                "amount_usd": round(amt, 2),
                "agency": agency,
                "start_date": str(row.get("Start Date") or ""),
                "description": str(row.get("Description") or "").strip()[:240],
                "award_url": award_url,
            }
        )
        ag_entry = agency_totals.setdefault(agency, {"agency": agency, "amount_usd": 0.0, "count": 0})
        ag_entry["amount_usd"] += amt
        ag_entry["count"] += 1

    agency_breakdown = sorted(
        (
            {
                "agency": v["agency"],
                "amount_usd": round(v["amount_usd"], 2),
                "count": int(v["count"]),
            }
            for v in agency_totals.values()
        ),
        key=lambda x: x["amount_usd"],
        reverse=True,
    )[:6]

    top_agency = agency_breakdown[0]["agency"] if agency_breakdown else None
    signal_label = _compute_signal_label(ttm_usd, prior_ttm_usd, yoy_growth_pct, len(awards))

    return {
        "symbol": sym,
        "recipient_terms": recipient_terms,
        "ttm_obligations_usd": ttm_usd,
        "prior_ttm_obligations_usd": prior_ttm_usd,
        "yoy_growth_pct": yoy_growth_pct,
        "contracts_to_revenue_pct": contracts_to_rev_pct,
        "top_agency": top_agency,
        "signal_label": signal_label,
        "quarterly_series": quarterly_series,
        "agency_breakdown": agency_breakdown,
        "awards": awards,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def _post_usaspending(url: str, payload: Dict[str, Any], timeout: int = 12) -> Optional[Dict[str, Any]]:
    safe_url = validate_outbound_url(url, allowed_hosts={"usaspending.gov"}, allow_subdomains=True)
    try:
        resp = requests.post(safe_url, json=payload, headers=_HEADERS, timeout=timeout)
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            logger.debug("USAspending %s -> HTTP %s", url, resp.status_code)
            return None
        data = resp.json()
        return data if isinstance(data, dict) else None
    except Exception as exc:
        logger.debug("USAspending request error %s: %s", url, exc)
        return None


def _load_cache(conn: sqlite3.Connection, symbol: str, *, allow_stale: bool = False) -> Optional[Tuple[Dict[str, Any], bool]]:
    ensure_federal_contracts_table(conn)
    row = conn.execute(
        "SELECT payload_json, updated_at FROM alpha_federal_contracts_cache WHERE symbol = ?",
        (symbol,),
    ).fetchone()
    if not row:
        return None
    try:
        payload_s = str(row["payload_json"] if isinstance(row, sqlite3.Row) else row[0])
        updated_s = str(row["updated_at"] if isinstance(row, sqlite3.Row) else row[1])
        dt = datetime.fromisoformat(updated_s.replace("Z", "+00:00"))
        stale = (datetime.now(timezone.utc) - dt).total_seconds() >= _CACHE_TTL_SECONDS
        if stale and not allow_stale:
            return None
        return json.loads(payload_s), stale
    except Exception:
        return None


def _save_cache(conn: sqlite3.Connection, symbol: str, payload: Dict[str, Any]) -> None:
    ensure_federal_contracts_table(conn)
    conn.execute(
        """
        INSERT INTO alpha_federal_contracts_cache (symbol, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (symbol, json.dumps(payload), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()


def _lookup_stock_meta(conn: sqlite3.Connection, symbol: str) -> Tuple[Optional[str], Optional[float]]:
    try:
        row = conn.execute(
            "SELECT name, revenue_fwd FROM stocks WHERE UPPER(symbol) = ?",
            (symbol,),
        ).fetchone()
        if not row:
            return None, None
        return (str(row[0]) if row[0] else None), _safe_float(row[1])
    except Exception:
        return None, None


def get_federal_contracts_for_stock(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    force_refresh: bool = False,
    cache_only: bool = False,
) -> Dict[str, Any]:
    """Return cached or freshly fetched USAspending.gov federal contracts payload for a ticker."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")

    if not force_refresh:
        hit = _load_cache(conn, sym, allow_stale=cache_only)
        if hit is not None:
            out = dict(hit[0])
            out["cached"] = True
            out["stale"] = bool(hit[1])
            return out

    company_name, revenue_usd = _lookup_stock_meta(conn, sym)
    terms = _resolve_recipient_terms(sym, company_name)

    if cache_only or os.environ.get("CREDENZA_TESTING") == "1" or not terms:
        stale_hit = _load_cache(conn, sym, allow_stale=True)
        if stale_hit is not None:
            out = dict(stale_hit[0])
            out["cached"] = True
            out["stale"] = bool(stale_hit[1])
            return out
        empty = build_federal_contracts_payload(sym, terms, None, None, revenue_usd=revenue_usd)
        empty["cached"] = False
        empty["stale"] = False
        return empty

    today = datetime.now(timezone.utc).date()
    start_3y = (today - timedelta(days=3 * 365)).isoformat()
    start_1y = (today - timedelta(days=365)).isoformat()
    end_s = today.isoformat()

    ot_payload = {
        "group": "quarter",
        "filters": {
            "recipient_search_text": terms,
            "time_period": [{"start_date": start_3y, "end_date": end_s}],
            "award_type_codes": ["A", "B", "C", "D"],
        },
    }
    aw_payload = {
        "fields": [
            "Award ID",
            "Recipient Name",
            "Award Amount",
            "Awarding Agency",
            "Start Date",
            "Description",
            "generated_internal_id",
        ],
        "filters": {
            "recipient_search_text": terms,
            "time_period": [{"start_date": start_1y, "end_date": end_s}],
            "award_type_codes": ["A", "B", "C", "D"],
        },
        "limit": 15,
        "page": 1,
        "sort": "Award Amount",
        "order": "desc",
    }

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_ot = pool.submit(_post_usaspending, _SPENDING_OVER_TIME_URL, ot_payload)
        f_aw = pool.submit(_post_usaspending, _SPENDING_BY_AWARD_URL, aw_payload)
        ot_json = f_ot.result()
        aw_json = f_aw.result()

    if ot_json is None and aw_json is None:
        stale_hit = _load_cache(conn, sym, allow_stale=True)
        if stale_hit is not None:
            out = dict(stale_hit[0])
            out["cached"] = True
            out["stale"] = True
            return out

    result = build_federal_contracts_payload(sym, terms, ot_json, aw_json, revenue_usd=revenue_usd)
    _save_cache(conn, sym, result)
    result["cached"] = False
    result["stale"] = False
    return result


def get_cached_federal_contracts_summary(
    conn: sqlite3.Connection,
    symbol: str,
) -> Optional[Dict[str, Any]]:
    """Zero-credit compact summary for Target Lock, AI Memos, and Metis."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    hit = _load_cache(conn, sym, allow_stale=True)
    if hit is None:
        return None
    data = hit[0]
    if data.get("signal_label") == "None":
        return None
    return {
        "ttm_obligations_usd": data.get("ttm_obligations_usd"),
        "yoy_growth_pct": data.get("yoy_growth_pct"),
        "contracts_to_revenue_pct": data.get("contracts_to_revenue_pct"),
        "top_agency": data.get("top_agency"),
        "signal_label": data.get("signal_label"),
        "award_count": len(data.get("awards") or []),
    }


def detect_congress_contract_convergences(
    alpha_conn: sqlite3.Connection,
    core_conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Intersect cached Congress buy disclosures with cached federal contract awards (0 credits)."""
    ensure_federal_contracts_table(alpha_conn)
    contracts_map: Dict[str, Dict[str, Any]] = {}
    try:
        for row in alpha_conn.execute(
            "SELECT symbol, payload_json FROM alpha_federal_contracts_cache"
        ).fetchall():
            sym = str(row[0] or "").upper()
            try:
                data = json.loads(row[1] or "{}")
            except Exception:
                continue
            ttm = float(data.get("ttm_obligations_usd") or 0.0)
            if ttm >= 10_000_000 or len(data.get("awards") or []) > 0:
                contracts_map[sym] = data
    except Exception:
        return []

    if not contracts_map:
        return []

    close_core = False
    c_conn = core_conn
    if c_conn is None:
        try:
            from ...core.database import get_connection as get_core_connection

            c_conn = get_core_connection()
            close_core = True
        except Exception:
            return []

    buy_by_sym: Dict[str, Dict[str, Any]] = {}
    try:
        rows = c_conn.execute(
            "SELECT cache_key, payload_json FROM alexandria_cache WHERE cache_key LIKE 'quiver:congress:%'"
        ).fetchall()
        for r in rows:
            ck = str(r[0] or "")
            try:
                payload = json.loads(r[1] or "{}")
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            for t in payload.get("trades") or []:
                if not isinstance(t, dict):
                    continue
                tx = str(t.get("transaction") or "").lower()
                if "purchase" not in tx and "buy" not in tx:
                    continue
                sym = str(t.get("ticker") or (ck.split(":", 2)[2] if ck != "quiver:congress:market_tape" else "")).strip().upper()
                if not sym or sym not in contracts_map:
                    continue
                g = buy_by_sym.setdefault(
                    sym,
                    {"politicians": [], "parties": set(), "count": 0, "latest_date": ""},
                )
                g["count"] += 1
                pol = str(t.get("politician_full_name") or t.get("politician") or "").strip()
                if pol and pol not in g["politicians"]:
                    g["politicians"].append(pol)
                party = str(t.get("party") or "").strip().upper()[:1]
                if party:
                    g["parties"].add(party)
                dt = str(t.get("filed_date") or t.get("traded_date") or "")
                if dt > g["latest_date"]:
                    g["latest_date"] = dt
    except Exception:
        pass
    finally:
        if close_core:
            try:
                c_conn.close()
            except Exception:
                pass

    out: List[Dict[str, Any]] = []
    for sym, g in buy_by_sym.items():
        c = contracts_map[sym]
        out.append(
            {
                "symbol": sym,
                "politicians": g["politicians"],
                "congress_buys": g["count"],
                "bipartisan": ("D" in g["parties"] and "R" in g["parties"]),
                "latest_trade_date": g["latest_date"],
                "ttm_obligations_usd": c.get("ttm_obligations_usd"),
                "yoy_growth_pct": c.get("yoy_growth_pct"),
                "contracts_to_revenue_pct": c.get("contracts_to_revenue_pct"),
                "top_agency": c.get("top_agency"),
                "signal_label": c.get("signal_label"),
            }
        )
    out.sort(
        key=lambda x: (1 if x["bipartisan"] else 0, x["congress_buys"], float(x["ttm_obligations_usd"] or 0.0)),
        reverse=True,
    )
    return out
