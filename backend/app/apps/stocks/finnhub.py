"""Finnhub Street Recommendation Drift & Insider Sentiment MSPR service.

Free tier (60 req/min, API key required in System Settings -> Keys & Home):
  - GET https://finnhub.io/api/v1/stock/recommendation
  - GET https://finnhub.io/api/v1/stock/insider-sentiment
  - GET https://finnhub.io/api/v1/quote (verify-key single tiny check)

Strictly orthogonal context — never modifies Alpha's 4-pillar Composite Score.
Thread-safe pacing + persistent SQLite 429 cooldown in `ai_cache`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

import requests

from ...core import database

FINNHUB_BASE_URL = "https://finnhub.io/api/v1"
FINNHUB_HEADERS = {
    "User-Agent": "Credenza/1.0",
    "Accept": "application/json",
}
CACHE_TTL_SECONDS = 12 * 3600  # 12 hours
COOLDOWN_KEY = "finnhub_rate_limit_until"
MODEL_TAG = "finnhub"

_FINNHUB_LOCK = threading.Lock()
_LAST_REQUEST_MONO = 0.0
_MIN_INTERVAL_SEC = 1.1  # gentle pacing well below 60 req/min


def _cache_key(symbol: str) -> str:
    return f"finnhub_pulse:{symbol.strip().upper()}"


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


def _read_setting_from_alpha_db(conn: Optional[sqlite3.Connection], key: str) -> str:
    def _extract(c: sqlite3.Connection) -> str:
        row = c.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if not row or not row["value"]:
            return ""
        try:
            val = json.loads(row["value"])
        except Exception:
            val = row["value"]
        return str(val or "").strip()

    try:
        if conn is not None:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'"
            ).fetchone()
            if has_tbl:
                return _extract(conn)
    except Exception:
        pass
    try:
        from .db import get_alpha_connection

        aconn = get_alpha_connection()
        try:
            return _extract(aconn)
        finally:
            aconn.close()
    except Exception:
        return ""


def resolve_finnhub_api_key(conn: Optional[sqlite3.Connection] = None) -> str:
    """Resolve Finnhub API key from env -> active core_settings -> alpha.db settings."""
    env_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        core_conn = database.get_connection()
        try:
            cfg = database.get_core_settings(core_conn)
            val = str(cfg.get("finnhub_api_key") or "").strip()
            if val:
                return val
        finally:
            core_conn.close()
    except Exception:
        pass
    return _read_setting_from_alpha_db(conn, "finnhub_api_key")


def sync_finnhub_key_to_alpha_db(api_key: str) -> None:
    """Mirror Finnhub API key into alpha.db settings so :8080 and :8085 stay in sync."""
    try:
        from .db import get_alpha_connection

        aconn = get_alpha_connection()
        try:
            aconn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("finnhub_api_key", json.dumps(str(api_key or "").strip())),
            )
            aconn.commit()
        finally:
            aconn.close()
    except Exception:
        pass


def _get_cooldown_until(conn: sqlite3.Connection) -> Optional[datetime]:
    try:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (COOLDOWN_KEY,),
        ).fetchone()
        if not row or not row["payload_json"]:
            return None
        data = json.loads(row["payload_json"])
        until = _parse_iso_utc(data.get("until"))
        if until and until > datetime.now(timezone.utc):
            return until
    except Exception:
        pass
    return None


def _set_cooldown(conn: sqlite3.Connection, retry_after_sec: int = 65) -> None:
    try:
        secs = max(15, min(600, int(retry_after_sec)))
        now = datetime.now(timezone.utc)
        until = now + timedelta(seconds=secs)
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (COOLDOWN_KEY, json.dumps({"until": until.isoformat()}), MODEL_TAG, now.isoformat()),
        )
        conn.commit()
    except Exception:
        pass


def _pace_request() -> None:
    global _LAST_REQUEST_MONO
    with _FINNHUB_LOCK:
        now = time.monotonic()
        wait = _MIN_INTERVAL_SEC - (now - _LAST_REQUEST_MONO)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_MONO = time.monotonic()


def _finnhub_get(path: str, params: Dict[str, Any], api_key: str, conn: Optional[sqlite3.Connection] = None) -> Any:
    if conn is not None:
        cd = _get_cooldown_until(conn)
        if cd is not None:
            rem = int((cd - datetime.now(timezone.utc)).total_seconds())
            raise RuntimeError(f"Finnhub rate-limit cooldown active ({max(1, rem)}s remaining)")

    _pace_request()
    resp = requests.get(
        f"{FINNHUB_BASE_URL}{path}",
        params={**params, "token": api_key},
        headers=FINNHUB_HEADERS,
        timeout=12,
    )
    resp.encoding = "utf-8"
    if resp.status_code == 429:
        ra_raw = resp.headers.get("Retry-After")
        try:
            ra_sec = int(float(ra_raw)) if ra_raw else 65
        except Exception:
            ra_sec = 65
        if conn is not None:
            _set_cooldown(conn, ra_sec)
        raise RuntimeError(f"Finnhub HTTP 429 rate limit hit (cooling down {ra_sec}s)")
    if resp.status_code in (401, 403):
        raise RuntimeError(f"Finnhub HTTP {resp.status_code}: check your API key")
    if resp.status_code != 200:
        raise RuntimeError(f"Finnhub returned HTTP {resp.status_code}")
    return resp.json()


def fetch_finnhub_recommendations(
    symbol: str,
    api_key: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    data = _finnhub_get("/stock/recommendation", {"symbol": symbol.strip().upper()}, api_key, conn=conn)
    return data if isinstance(data, list) else []


def fetch_finnhub_insider_sentiment(
    symbol: str,
    api_key: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    end_d = date.today()
    start_d = end_d - timedelta(days=200)
    data = _finnhub_get(
        "/stock/insider-sentiment",
        {
            "symbol": symbol.strip().upper(),
            "from": start_d.isoformat(),
            "to": end_d.isoformat(),
        },
        api_key,
        conn=conn,
    )
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return data["data"]
    return []


def _safe_pos_float(val: Any) -> Optional[float]:
    try:
        f = float(val)
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _series_5y_median(annual_series: Dict[str, Any], keys: Tuple[str, ...], lo: float = 0.2, hi: float = 120.0) -> Optional[float]:
    import statistics

    for k in keys:
        items = annual_series.get(k)
        if not isinstance(items, list) or not items:
            continue
        sorted_items = sorted(
            (it for it in items if isinstance(it, dict)),
            key=lambda x: str(x.get("period") or ""),
            reverse=True,
        )
        vals: List[float] = []
        for it in sorted_items[:5]:
            v = _safe_pos_float(it.get("v"))
            if v is not None and lo <= v <= hi:
                vals.append(v)
        if vals:
            return round(float(statistics.median(vals)), 2)
    return None


def fetch_finnhub_basic_metrics(
    symbol: str,
    api_key: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Fetch free-tier `/stock/metric?metric=all` scalars and 5Y historical medians.

    NEVER calls `/stock/price-target` (HTTP 403 on free tier).
    """
    key = str(api_key or "").strip()
    if not key:
        return {}
    if os.environ.get("CREDENZA_TESTING") == "1" and getattr(_finnhub_get, "__module__", "") == __name__:
        return {}

    data = _finnhub_get(
        "/stock/metric",
        {"symbol": symbol.strip().upper(), "metric": "all"},
        key,
        conn=conn,
    )
    if not isinstance(data, dict):
        return {}

    m = data.get("metric") if isinstance(data.get("metric"), dict) else {}
    series = data.get("series") if isinstance(data.get("series"), dict) else {}
    annual = series.get("annual") if isinstance(series.get("annual"), dict) else {}

    out: Dict[str, Any] = {
        "pfcf_ttm": _safe_pos_float(m.get("pfcfShareTTM")),
        "ebitda_ps_ttm": _safe_pos_float(m.get("ebitdPerShareTTM")),
        "ev_ebitda_ttm": _safe_pos_float(m.get("evEbitdaTTM")),
        "eps_ttm": _safe_pos_float(m.get("epsTTM")),
        "eps_normalized_annual": _safe_pos_float(m.get("epsNormalizedAnnual")),
        "revenue_ps_ttm": _safe_pos_float(m.get("revenuePerShareTTM")),
        "book_value_ps": (
            _safe_pos_float(m.get("bookValuePerShareQuarterly"))
            or _safe_pos_float(m.get("bookValuePerShareAnnual"))
        ),
        "tangible_book_ps": (
            _safe_pos_float(m.get("tangibleBookValuePerShareQuarterly"))
            or _safe_pos_float(m.get("tangibleBookValuePerShareAnnual"))
        ),
        "ps_ttm": _safe_pos_float(m.get("psTTM")),
        "pb_quarterly": _safe_pos_float(m.get("pbQuarterly")),
        "cash_ps": _safe_pos_float(m.get("cashPerSharePerShareQuarterly")),
        "hist_5y_pe": _series_5y_median(annual, ("pe", "peTTM"), lo=3.0, hi=90.0),
        "hist_5y_pb": _series_5y_median(annual, ("pb", "pbQuarterly"), lo=0.2, hi=40.0),
        "hist_5y_ev_sales": _series_5y_median(annual, ("ps", "evToSales", "evSales"), lo=0.2, hi=40.0),
        "hist_5y_pfcf": _series_5y_median(annual, ("pfcf", "fcfMultiple", "currentEv/freeCashFlow"), lo=2.0, hi=90.0),
        "hist_5y_ev_ebitda": _series_5y_median(annual, ("evToEbitda", "evEbitda", "ev"), lo=2.0, hi=60.0),
    }
    return {k: v for k, v in out.items() if v is not None}


def verify_finnhub_key(api_key: str) -> Dict[str, Any]:
    """Perform 1 tiny `/quote?symbol=AAPL` call to verify a Finnhub API key."""
    key = str(api_key or "").strip()
    if not key:
        return {"ok": False, "error": "Finnhub API key is not configured"}
    if os.environ.get("CREDENZA_TESTING") == "1" and getattr(_finnhub_get, "__module__", "") == __name__:
        return {"ok": False, "error": "Skipped live Finnhub check in offline test mode"}
    try:
        data = _finnhub_get("/quote", {"symbol": "AAPL"}, key, conn=None)
        if isinstance(data, dict) and "c" in data:
            return {"ok": True, "sample_symbol": "AAPL", "sample_price": data.get("c"), "error": None}
        return {"ok": False, "error": "Unexpected Finnhub quote response"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _to_int(val: Any) -> int:
    try:
        return int(round(float(val or 0)))
    except Exception:
        return 0


def _to_float(val: Any) -> float:
    try:
        return float(val or 0.0)
    except Exception:
        return 0.0


def build_finnhub_pulse_payload(
    symbol: str,
    recs: List[Dict[str, Any]],
    insider_rows: List[Dict[str, Any]],
    fetched_at: Optional[str] = None,
    cached: bool = False,
) -> Dict[str, Any]:
    """Compute 4M recommendation drift + 3M Insider MSPR metrics."""
    sym = symbol.strip().upper()
    ts = fetched_at or datetime.now(timezone.utc).isoformat()

    # 1. Recommendation Trends (up to 4 most recent months ascending)
    parsed_recs: List[Dict[str, Any]] = []
    for r in recs or []:
        if not isinstance(r, dict):
            continue
        period = str(r.get("period") or "").strip()[:10]
        if not period:
            continue
        sb = max(0, _to_int(r.get("strongBuy")))
        b = max(0, _to_int(r.get("buy")))
        h = max(0, _to_int(r.get("hold")))
        s = max(0, _to_int(r.get("sell")))
        ss = max(0, _to_int(r.get("strongSell")))
        tot = sb + b + h + s + ss
        if tot <= 0:
            continue
        buy_pct = round(((sb + b) / tot) * 100.0, 1)
        parsed_recs.append(
            {
                "period": period,
                "strong_buy": sb,
                "buy": b,
                "hold": h,
                "sell": s,
                "strong_sell": ss,
                "total": tot,
                "buy_pct": buy_pct,
            }
        )
    parsed_recs.sort(key=lambda x: x["period"])
    rec_months = parsed_recs[-4:]

    latest_buy_pct: Optional[float] = None
    prior_buy_pct: Optional[float] = None
    buy_pct_drift: Optional[float] = None
    total_analysts = 0
    revision_trend = "Stable"
    if rec_months:
        latest_buy_pct = rec_months[-1]["buy_pct"]
        total_analysts = rec_months[-1]["total"]
        if len(rec_months) >= 2:
            prior_buy_pct = rec_months[0]["buy_pct"]
            buy_pct_drift = round(latest_buy_pct - prior_buy_pct, 1)
            if buy_pct_drift >= 4.0:
                revision_trend = "Upgrading"
            elif buy_pct_drift <= -4.0:
                revision_trend = "Downgrading"
        else:
            prior_buy_pct = latest_buy_pct
            buy_pct_drift = 0.0

    # 2. Insider Sentiment MSPR (up to 6 most recent months ascending)
    parsed_ins: List[Dict[str, Any]] = []
    for r in insider_rows or []:
        if not isinstance(r, dict):
            continue
        yr = _to_int(r.get("year"))
        mo = _to_int(r.get("month"))
        if yr <= 0 or mo < 1 or mo > 12:
            continue
        parsed_ins.append(
            {
                "period": f"{yr:04d}-{mo:02d}",
                "year": yr,
                "month": mo,
                "change": _to_int(r.get("change")),
                "mspr": round(_to_float(r.get("mspr")), 2),
            }
        )
    parsed_ins.sort(key=lambda x: (x["year"], x["month"]))
    ins_months = parsed_ins[-6:]

    latest_mspr: Optional[float] = None
    avg_3m_mspr: Optional[float] = None
    net_share_chg_3m: Optional[int] = None
    insider_stance = "Neutral"
    if ins_months:
        latest_mspr = ins_months[-1]["mspr"]
        tail3 = ins_months[-3:]
        avg_3m_mspr = round(sum(x["mspr"] for x in tail3) / len(tail3), 2)
        net_share_chg_3m = int(sum(x["change"] for x in tail3))
        if avg_3m_mspr >= 15.0:
            insider_stance = "Accumulating"
        elif avg_3m_mspr <= -15.0:
            insider_stance = "Distributing"

    available = bool(rec_months or ins_months)
    parts: List[str] = []
    if rec_months and latest_buy_pct is not None:
        drift_txt = f" ({buy_pct_drift:+.1f}pp vs {rec_months[0]['period'][:7]})" if len(rec_months) >= 2 and buy_pct_drift is not None else ""
        parts.append(f"Street consensus is {latest_buy_pct:.1f}% Buy across {total_analysts} analysts — {revision_trend}{drift_txt}.")
    if ins_months and avg_3m_mspr is not None:
        parts.append(f"3M insider MSPR averages {avg_3m_mspr:+.1f} ({insider_stance}).")
    summary = " ".join(parts) if parts else f"No Finnhub recommendation or insider MSPR data returned for {sym}."

    return {
        "symbol": sym,
        "configured": True,
        "available": available,
        "status": "ok" if available else "no_data",
        "source": "Finnhub",
        "fetched_at": ts,
        "cached": cached,
        "latest_buy_pct": latest_buy_pct,
        "prior_buy_pct": prior_buy_pct,
        "buy_pct_drift": buy_pct_drift,
        "total_analysts": total_analysts,
        "revision_trend": revision_trend,
        "recommendations": rec_months,
        "latest_mspr": latest_mspr,
        "avg_3m_mspr": avg_3m_mspr,
        "net_share_change_3m": net_share_chg_3m,
        "insider_stance": insider_stance,
        "insider_sentiment": ins_months,
        "summary": summary,
        "error": None,
    }


def _read_cache(conn: sqlite3.Connection, symbol: str) -> Optional[tuple[Dict[str, Any], Optional[datetime]]]:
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


def _save_cache(conn: sqlite3.Connection, symbol: str, payload: Dict[str, Any]) -> None:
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


def get_cached_finnhub_pulse(conn: sqlite3.Connection, symbol: str) -> Optional[Dict[str, Any]]:
    """Pure SQLite read of cached Finnhub pulse (zero network)."""
    entry = _read_cache(conn, symbol)
    if not entry:
        return None
    data, _ = entry
    return {**data, "cached": True}


def get_finnhub_pulse(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    now = datetime.now(timezone.utc)
    api_key = resolve_finnhub_api_key(conn)
    if not api_key:
        return {
            "symbol": sym,
            "configured": False,
            "available": False,
            "status": "unconfigured",
            "source": "Finnhub",
            "fetched_at": now.isoformat(),
            "cached": False,
            "recommendations": [],
            "insider_sentiment": [],
            "summary": "Add a free Finnhub API key in System Settings → Keys & Home to unlock Street Revision Drift & Insider MSPR.",
            "error": None,
        }

    cached_entry = _read_cache(conn, sym)
    if cached_entry and not force_refresh:
        data, created_at = cached_entry
        if created_at is not None and (now - created_at).total_seconds() < CACHE_TTL_SECONDS:
            return {**data, "configured": True, "cached": True}

    both_unpatched = (
        getattr(fetch_finnhub_recommendations, "__module__", "") == __name__
        and getattr(fetch_finnhub_insider_sentiment, "__module__", "") == __name__
    )
    if os.environ.get("CREDENZA_TESTING") == "1" and both_unpatched:
        return {
            "symbol": sym,
            "configured": True,
            "available": False,
            "status": "skipped_testing",
            "source": "Finnhub",
            "fetched_at": now.isoformat(),
            "cached": False,
            "recommendations": [],
            "insider_sentiment": [],
            "summary": "Live Finnhub fetch skipped in offline test mode.",
            "error": None,
        }

    try:
        recs = fetch_finnhub_recommendations(sym, api_key, conn=conn)
        insider = fetch_finnhub_insider_sentiment(sym, api_key, conn=conn)
        payload = build_finnhub_pulse_payload(sym, recs, insider, fetched_at=now.isoformat(), cached=False)
        _save_cache(conn, sym, payload)
        return payload
    except Exception as exc:
        err = str(exc)
        if cached_entry:
            return {
                **cached_entry[0],
                "configured": True,
                "cached": True,
                "error": f"Refresh failed (showing cached data): {err}",
            }
        return {
            "symbol": sym,
            "configured": True,
            "available": False,
            "status": "error",
            "source": "Finnhub",
            "fetched_at": now.isoformat(),
            "cached": False,
            "recommendations": [],
            "insider_sentiment": [],
            "summary": "Unable to fetch Finnhub data right now.",
            "error": err,
        }
