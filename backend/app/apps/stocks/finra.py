"""FINRA RegSHO Daily Off-Exchange Short-Sale Volume service.

Provides orthogonal short/dark-pool flow positioning context per equity ticker
without modifying Alpha's 4-pillar Composite Score.

Endpoint (zero auth):
  POST https://api.finra.org/data/group/otcMarket/name/regShoDaily

Note: FINRA rejects `sortFields` unless every partition key is provided in an
EQUAL CompareFilter. Always filter with `compareFilters` + `dateRangeFilters`
and sort aggregated dates locally.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

import requests

FINRA_REGSHO_URL = "https://api.finra.org/data/group/otcMarket/name/regShoDaily"
FINRA_HEADERS = {
    "User-Agent": "Credenza/1.0",
    "Accept": "application/json",
    "Content-Type": "application/json",
}

CACHE_TTL_AVAILABLE_SECONDS = 6 * 3600  # 6 hours
CACHE_TTL_EMPTY_SECONDS = 2 * 3600      # 2 hours for confirmed no_data
MODEL_TAG = "finra_regsho"


def _cache_key(symbol: str) -> str:
    return f"finra_short:{symbol.strip().upper()}"


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _to_float(val: Any) -> float:
    try:
        return float(val)
    except Exception:
        return 0.0


def _normalize_short_interest_pct(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    try:
        val = float(raw)
    except Exception:
        return None
    if val < 0:
        return None
    return round(val * 100.0, 2) if val <= 1.0 else round(val, 2)


def _lookup_yahoo_short_interest_pct(conn: sqlite3.Connection, symbol: str) -> Optional[float]:
    try:
        row = conn.execute(
            "SELECT short_interest FROM stocks WHERE symbol = ?",
            (symbol.strip().upper(),),
        ).fetchone()
        if row is None:
            return None
        return _normalize_short_interest_pct(row["short_interest"])
    except Exception:
        return None


def aggregate_finra_regsho_rows(rows: List[Dict[str, Any]], max_days: int = 20) -> List[Dict[str, Any]]:
    """Aggregate multi-facility FINRA RegSHO rows (NCTRF/NQTRF/NYTRF/ADF) by tradeReportDate."""
    by_date: Dict[str, Dict[str, float]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        dt_str = str(row.get("tradeReportDate") or "").strip()[:10]
        if not dt_str:
            continue
        short_v = _to_float(row.get("shortParQuantity"))
        exempt_v = _to_float(row.get("shortExemptParQuantity"))
        total_v = _to_float(row.get("totalParQuantity"))
        if total_v <= 0 and short_v <= 0:
            continue
        bucket = by_date.setdefault(dt_str, {"short": 0.0, "exempt": 0.0, "total": 0.0})
        bucket["short"] += max(0.0, short_v)
        bucket["exempt"] += max(0.0, exempt_v)
        bucket["total"] += max(0.0, total_v)

    daily: List[Dict[str, Any]] = []
    for dt_str in sorted(by_date.keys()):
        b = by_date[dt_str]
        total_v = b["total"]
        if total_v <= 0:
            continue
        short_v = b["short"]
        exempt_v = b["exempt"]
        daily.append(
            {
                "date": dt_str,
                "short_volume": int(round(short_v)),
                "short_exempt_volume": int(round(exempt_v)),
                "total_volume": int(round(total_v)),
                "short_ratio_pct": round((short_v / total_v) * 100.0, 2),
                "short_exempt_pct": round((exempt_v / total_v) * 100.0, 2),
            }
        )
    if max_days > 0 and len(daily) > max_days:
        return daily[-max_days:]
    return daily


def build_finra_short_flow_payload(
    symbol: str,
    daily: List[Dict[str, Any]],
    yahoo_short_interest: Any = None,
    fetched_at: Optional[str] = None,
    cached: bool = False,
) -> Dict[str, Any]:
    """Compute rolling 5D/20D metrics, trend delta, regime badge, and summary."""
    sym = symbol.strip().upper()
    ts = fetched_at or datetime.now(timezone.utc).isoformat()
    si_pct = _normalize_short_interest_pct(yahoo_short_interest)

    if not daily:
        return {
            "symbol": sym,
            "available": False,
            "status": "no_data",
            "source": "FINRA RegSHO Daily",
            "fetched_at": ts,
            "cached": cached,
            "latest_date": None,
            "latest_short_ratio_pct": None,
            "latest_short_volume": None,
            "latest_short_exempt_volume": None,
            "latest_total_volume": None,
            "avg_5d_pct": None,
            "avg_20d_pct": None,
            "trend_delta_pct": None,
            "elevated_days_5d": 0,
            "yahoo_short_interest_pct": si_pct,
            "regime": "No RegSHO Data",
            "tone": "neutral",
            "summary": f"No FINRA off-exchange RegSHO short-volume records found for {sym} in the last 35 days.",
            "days": [],
            "error": None,
        }

    ordered = sorted(daily, key=lambda d: d["date"])[-20:]
    latest = ordered[-1]
    last_5 = ordered[-5:]
    latest_ratio = float(latest["short_ratio_pct"])
    avg_5d = round(sum(float(d["short_ratio_pct"]) for d in last_5) / len(last_5), 2)
    avg_20d = round(sum(float(d["short_ratio_pct"]) for d in ordered) / len(ordered), 2)
    trend_delta = round(avg_5d - avg_20d, 2)
    elevated_5d = sum(1 for d in last_5 if float(d["short_ratio_pct"]) >= 50.0)

    if avg_5d >= 55.0 or (latest_ratio >= 58.0 and avg_5d >= 50.0):
        regime = "Heavy Short Flow"
        tone = "bearish"
    elif avg_5d >= 48.0 or trend_delta >= 6.0:
        regime = "Elevated Short Flow"
        tone = "warning"
    elif avg_5d <= 38.0 or (avg_5d <= 42.0 and trend_delta <= -4.0):
        regime = "Light / Covering"
        tone = "bullish"
    else:
        regime = "Balanced Flow"
        tone = "neutral"

    dir_word = "above" if trend_delta > 0.2 else "below" if trend_delta < -0.2 else "inline with"
    summary = (
        f"Latest FINRA off-exchange short ratio is {latest_ratio:.1f}% ({latest['date']}). "
        f"5D avg {avg_5d:.1f}% sits {abs(trend_delta):.1f}pp {dir_word} the {len(ordered)}D baseline ({avg_20d:.1f}%), "
        f"with {elevated_5d}/{len(last_5)} recent sessions >=50%."
    )

    return {
        "symbol": sym,
        "available": True,
        "status": "ok",
        "source": "FINRA RegSHO Daily",
        "fetched_at": ts,
        "cached": cached,
        "latest_date": latest["date"],
        "latest_short_ratio_pct": round(latest_ratio, 2),
        "latest_short_volume": int(latest["short_volume"]),
        "latest_short_exempt_volume": int(latest["short_exempt_volume"]),
        "latest_total_volume": int(latest["total_volume"]),
        "avg_5d_pct": avg_5d,
        "avg_20d_pct": avg_20d,
        "trend_delta_pct": trend_delta,
        "elevated_days_5d": elevated_5d,
        "yahoo_short_interest_pct": si_pct,
        "regime": regime,
        "tone": tone,
        "summary": summary,
        "days": ordered,
        "error": None,
    }


def fetch_finra_regsho_daily(symbol: str, lookback_calendar_days: int = 35, max_days: int = 20) -> List[Dict[str, Any]]:
    """Query FINRA RegSHO daily off-exchange short sale volume for a single symbol.

    Returns aggregated daily list (empty list if HTTP 204 / empty body / no rows).
    Raises RuntimeError on transient HTTP 4xx/5xx or network errors so callers avoid caching failures.
    """
    sym = symbol.strip().upper()
    if not sym:
        return []
    end_date = date.today()
    start_date = end_date - timedelta(days=lookback_calendar_days)
    payload = {
        "compareFilters": [
            {
                "compareType": "equal",
                "fieldName": "securitiesInformationProcessorSymbolIdentifier",
                "fieldValue": sym,
            }
        ],
        "dateRangeFilters": [
            {
                "fieldName": "tradeReportDate",
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
            }
        ],
        "limit": 200,
    }
    resp = requests.post(
        FINRA_REGSHO_URL,
        json=payload,
        headers=FINRA_HEADERS,
        timeout=12,
    )
    resp.encoding = "utf-8"
    if resp.status_code == 204 or (resp.status_code == 200 and not resp.text.strip()):
        return []
    if resp.status_code != 200:
        raise RuntimeError(f"FINRA RegSHO returned HTTP {resp.status_code}")
    raw = resp.json()
    if not isinstance(raw, list):
        return []
    return aggregate_finra_regsho_rows(raw, max_days=max_days)


def _read_cache_row(conn: sqlite3.Connection, symbol: str) -> Optional[tuple[Dict[str, Any], Optional[datetime]]]:
    try:
        row = conn.execute(
            "SELECT payload_json, created_at FROM ai_cache WHERE cache_key = ?",
            (_cache_key(symbol),),
        ).fetchone()
        if not row or not row["payload_json"]:
            return None
        data = json.loads(row["payload_json"])
        if not isinstance(data, dict):
            return None
        return data, _parse_iso_utc(row["created_at"])
    except Exception:
        return None


def _save_cache_row(conn: sqlite3.Connection, symbol: str, payload: Dict[str, Any]) -> None:
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (_cache_key(symbol), json.dumps(payload), MODEL_TAG, now_iso),
        )
        conn.commit()
    except Exception:
        pass


def get_cached_finra_short_flow(conn: sqlite3.Connection, symbol: str) -> Optional[Dict[str, Any]]:
    """Pure SQLite read of cached FINRA short-flow payload (zero network)."""
    entry = _read_cache_row(conn, symbol)
    if not entry:
        return None
    data, _ = entry
    out = dict(data)
    out["cached"] = True
    return out


def get_finra_short_flow(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Return FINRA off-exchange short flow, using SQLite cache when fresh.

    Never caches transient HTTP/network failures. Skips live HTTP when
    CREDENZA_TESTING == "1" unless `fetch_finra_regsho_daily` is monkeypatched.
    """
    sym = symbol.strip().upper()
    cached_entry = _read_cache_row(conn, sym)
    now = datetime.now(timezone.utc)
    if cached_entry and not force_refresh:
        data, created_at = cached_entry
        ttl = CACHE_TTL_AVAILABLE_SECONDS if data.get("available") else CACHE_TTL_EMPTY_SECONDS
        if created_at is not None and (now - created_at).total_seconds() < ttl:
            out = dict(data)
            out["cached"] = True
            return out

    si_pct = _lookup_yahoo_short_interest_pct(conn, sym)

    # Guard real live requests inside pytest unless caller explicitly monkeypatched fetch_finra_regsho_daily
    if os.environ.get("CREDENZA_TESTING") == "1" and getattr(fetch_finra_regsho_daily, "__module__", "") == __name__:
        return {
            "symbol": sym,
            "available": False,
            "status": "skipped_testing",
            "source": "FINRA RegSHO Daily",
            "fetched_at": now.isoformat(),
            "cached": False,
            "latest_date": None,
            "latest_short_ratio_pct": None,
            "latest_short_volume": None,
            "latest_short_exempt_volume": None,
            "latest_total_volume": None,
            "avg_5d_pct": None,
            "avg_20d_pct": None,
            "trend_delta_pct": None,
            "elevated_days_5d": 0,
            "yahoo_short_interest_pct": si_pct,
            "regime": "Unavailable in Test",
            "tone": "neutral",
            "summary": "Live FINRA RegSHO fetch skipped in offline test mode.",
            "days": [],
            "error": None,
        }

    try:
        daily = fetch_finra_regsho_daily(sym)
        payload = build_finra_short_flow_payload(
            sym,
            daily,
            yahoo_short_interest=si_pct,
            fetched_at=now.isoformat(),
            cached=False,
        )
        _save_cache_row(conn, sym, payload)
        return payload
    except Exception as exc:
        err_msg = str(exc)
        # Do NOT cache transient failures or overwrite valid cached rows
        if cached_entry:
            out = dict(cached_entry[0])
            out["cached"] = True
            out["error"] = f"Refresh failed (showing cached data): {err_msg}"
            return out
        return {
            "symbol": sym,
            "available": False,
            "status": "error",
            "source": "FINRA RegSHO Daily",
            "fetched_at": now.isoformat(),
            "cached": False,
            "latest_date": None,
            "latest_short_ratio_pct": None,
            "latest_short_volume": None,
            "latest_short_exempt_volume": None,
            "latest_total_volume": None,
            "avg_5d_pct": None,
            "avg_20d_pct": None,
            "trend_delta_pct": None,
            "elevated_days_5d": 0,
            "yahoo_short_interest_pct": si_pct,
            "regime": "Fetch Unavailable",
            "tone": "neutral",
            "summary": "Unable to reach FINRA RegSHO daily API right now.",
            "days": [],
            "error": err_msg,
        }
