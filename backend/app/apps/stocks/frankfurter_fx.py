"""Free, keyless ECB reference FX rates backed by Frankfurter v1 (api.frankfurter.dev)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import requests

from ...core.database import get_connection as get_core_connection, register_schema_initializer

logger = logging.getLogger(__name__)

FRANKFURTER_API_BASE = "https://api.frankfurter.dev/v1"
FX_CACHE_KEY = "ecb:usd_majors_35d"
FX_CACHE_TTL_SECONDS = 6 * 3600
TRACKED_CURRENCIES: Tuple[str, ...] = ("EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "CNY", "MXN")

# (currency, pair_label, inverted_from_usd, decimals, yfinance_symbol, name)
_PAIR_SPECS: Tuple[Tuple[str, str, bool, int, str, str], ...] = (
    ("EUR", "EUR/USD", True, 4, "EURUSD=X", "Euro / US Dollar"),
    ("GBP", "GBP/USD", True, 4, "GBPUSD=X", "British Pound / US Dollar"),
    ("JPY", "USD/JPY", False, 2, "JPY=X", "US Dollar / Japanese Yen"),
    ("CHF", "USD/CHF", False, 4, "CHF=X", "US Dollar / Swiss Franc"),
    ("CAD", "USD/CAD", False, 4, "CAD=X", "US Dollar / Canadian Dollar"),
    ("AUD", "AUD/USD", True, 4, "AUDUSD=X", "Australian Dollar / US Dollar"),
    ("CNY", "USD/CNY", False, 4, "CNY=X", "US Dollar / Chinese Yuan"),
    ("MXN", "USD/MXN", False, 4, "MXN=X", "US Dollar / Mexican Peso"),
)


def init_fx_ecb_schema(conn: sqlite3.Connection) -> None:
    """Idempotently initialize the SQLite cache table for Frankfurter ECB FX data."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS fx_ecb_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )


register_schema_initializer(init_fx_ecb_schema)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(val: str) -> Optional[datetime]:
    raw = str(val or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _read_cache(
    conn: sqlite3.Connection,
    cache_key: str,
    *,
    allow_stale: bool = False,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    init_fx_ecb_schema(conn)
    row = conn.execute(
        "SELECT payload_json, fetched_at, expires_at FROM fx_ecb_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    eff_now = now_utc or _now_utc()
    exp_dt = _parse_iso(str(row["expires_at"]))
    if not allow_stale and exp_dt is not None and eff_now >= exp_dt:
        return None
    try:
        payload = json.loads(str(row["payload_json"]))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    payload["fetched_at"] = str(row["fetched_at"])
    payload["cached"] = True
    return payload


def _write_cache(
    conn: sqlite3.Connection,
    cache_key: str,
    payload: Dict[str, Any],
    *,
    ttl_seconds: int = FX_CACHE_TTL_SECONDS,
    now_utc: Optional[datetime] = None,
) -> None:
    init_fx_ecb_schema(conn)
    eff_now = now_utc or _now_utc()
    fetched_at = eff_now.isoformat()
    expires_at = (eff_now + timedelta(seconds=ttl_seconds)).isoformat()
    conn.execute(
        """
        INSERT INTO fx_ecb_cache (cache_key, payload_json, fetched_at, expires_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            fetched_at = excluded.fetched_at,
            expires_at = excluded.expires_at
        """,
        (cache_key, json.dumps(payload), fetched_at, expires_at),
    )
    conn.commit()


def _pct_change(curr: float, prev: Optional[float]) -> Optional[float]:
    if prev is None or prev == 0:
        return None
    return round(((curr - prev) / prev) * 100.0, 2)


def _display_rate(raw_usd_to_ccy: float, inverted: bool, decimals: int) -> float:
    val = (1.0 / raw_usd_to_ccy) if inverted else raw_usd_to_ccy
    return round(val, decimals)


def normalize_frankfurter_series(
    raw_series: Dict[str, Any],
    *,
    fetched_at: str = "",
    cached: bool = False,
) -> Optional[Dict[str, Any]]:
    """Normalize a Frankfurter v1 time-series (or /latest) payload into structured USD majors."""
    if not isinstance(raw_series, dict):
        return None
    rates_obj = raw_series.get("rates")
    if not isinstance(rates_obj, dict) or not rates_obj:
        return None

    # Handle both time-series {"YYYY-MM-DD": {ccy: val}} and /latest {ccy: val}
    sample_val = next(iter(rates_obj.values()))
    if isinstance(sample_val, dict):
        dated_rows: List[Tuple[str, Dict[str, Any]]] = sorted(
            ((str(d), r) for d, r in rates_obj.items() if isinstance(r, dict)),
            key=lambda x: x[0],
        )
    else:
        single_date = str(raw_series.get("date") or _now_utc().strftime("%Y-%m-%d"))
        dated_rows = [(single_date, rates_obj)]

    if not dated_rows:
        return None

    latest_date, latest_map = dated_rows[-1]
    usd_rates: Dict[str, float] = {"USD": 1.0}
    pairs: List[Dict[str, Any]] = []
    stronger = 0
    weaker = 0
    pair_map_for_summary: Dict[str, Optional[float]] = {}

    for ccy, pair_label, inverted, decimals, yf_sym, name in _PAIR_SPECS:
        history: List[Tuple[str, float]] = []
        for dt_str, rmap in dated_rows:
            raw_v = rmap.get(ccy)
            try:
                num = float(raw_v)
            except (TypeError, ValueError):
                continue
            if num <= 0:
                continue
            history.append((dt_str, num))
        if not history:
            continue

        latest_raw = history[-1][1]
        usd_rates[ccy] = latest_raw

        disp_series = [_display_rate(v, inverted, decimals) for _, v in history]
        rate = disp_series[-1]
        prev_rate = disp_series[-2] if len(disp_series) >= 2 else None
        ref_1w = disp_series[-6] if len(disp_series) >= 6 else (disp_series[0] if len(disp_series) >= 2 else None)
        ref_1m = disp_series[-21] if len(disp_series) >= 21 else (disp_series[0] if len(disp_series) >= 2 else None)

        chg_1d = _pct_change(rate, prev_rate)
        chg_1w = _pct_change(rate, ref_1w)
        chg_1m = _pct_change(rate, ref_1m)

        # Determine USD 1M direction respecting quote convention
        usd_dir = "flat"
        if chg_1m is not None and abs(chg_1m) >= 0.05:
            usd_up = (chg_1m < 0) if inverted else (chg_1m > 0)
            usd_dir = "stronger" if usd_up else "weakened"
            if usd_up:
                stronger += 1
            else:
                weaker += 1

        pair_map_for_summary[pair_label] = chg_1m
        pairs.append(
            {
                "pair": pair_label,
                "base": ccy if inverted else "USD",
                "quote": "USD" if inverted else ccy,
                "currency": ccy,
                "inverted": inverted,
                "decimals": decimals,
                "yfinance_symbol": yf_sym,
                "name": name,
                "rate": rate,
                "prev_rate": prev_rate,
                "chg_1d_pct": chg_1d,
                "chg_1w_pct": chg_1w,
                "chg_1m_pct": chg_1m,
                "sparkline": disp_series[-20:],
                "usd_1m_direction": usd_dir,
            }
        )

    if not pairs:
        return None

    total_pairs = len(pairs)
    highlights: List[str] = []
    for key in ("EUR/USD", "USD/JPY"):
        v = pair_map_for_summary.get(key)
        if v is not None:
            highlights.append(f"{key} {v:+.1f}%")
    hl_str = f" ({', '.join(highlights)})" if highlights else ""
    if stronger > weaker:
        summary = f"USD stronger vs {stronger}/{total_pairs} ECB majors over 1M{hl_str}."
    elif weaker > stronger:
        summary = f"USD weaker vs {weaker}/{total_pairs} ECB majors over 1M{hl_str}."
    else:
        summary = f"USD mixed across ECB majors over 1M ({stronger} stronger, {weaker} weaker){hl_str}."

    return {
        "as_of_date": latest_date,
        "window_start": dated_rows[0][0],
        "window_days": len(dated_rows),
        "base": "USD",
        "pairs": pairs,
        "usd_rates": usd_rates,
        "usd_pulse": {
            "usd_stronger_count": stronger,
            "usd_weaker_count": weaker,
            "total_pairs": total_pairs,
            "summary": summary,
        },
        "source": "ECB via Frankfurter (Free)",
        "source_url": "https://www.frankfurter.dev/",
        "fetched_at": fetched_at or _now_utc().isoformat(),
        "cached": cached,
    }


def _fetch_frankfurter_from_network(now_utc: datetime) -> Dict[str, Any]:
    symbols_q = ",".join(TRACKED_CURRENCIES)
    end_date = now_utc.strftime("%Y-%m-%d")
    start_date = (now_utc - timedelta(days=35)).strftime("%Y-%m-%d")
    range_url = f"{FRANKFURTER_API_BASE}/{start_date}..{end_date}"
    try:
        resp = requests.get(
            range_url,
            params={"base": "USD", "symbols": symbols_q},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict) and data.get("rates"):
                return data
        logger.warning("Frankfurter range endpoint returned %s; falling back to /latest", resp.status_code)
    except Exception as exc:
        logger.warning("Frankfurter range fetch failed (%s); falling back to /latest", exc)

    resp2 = requests.get(
        f"{FRANKFURTER_API_BASE}/latest",
        params={"base": "USD", "symbols": symbols_q},
        timeout=10,
    )
    resp2.raise_for_status()
    return resp2.json()


def get_ecb_fx_snapshot(
    core_conn: Optional[sqlite3.Connection] = None,
    *,
    force: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Return 6h SQLite-cached ECB FX reference rates via Frankfurter (free, keyless)."""
    owns = core_conn is None
    conn = core_conn if core_conn is not None else get_core_connection()
    eff_now = now_utc or _now_utc()
    try:
        if not force:
            hit = _read_cache(conn, FX_CACHE_KEY, allow_stale=False, now_utc=eff_now)
            if hit:
                return {"ok": True, "cached": True, "fx": hit}

        if os.environ.get("CREDENZA_TESTING") == "1":
            stale = _read_cache(conn, FX_CACHE_KEY, allow_stale=True, now_utc=eff_now)
            if stale:
                return {"ok": True, "cached": True, "stale": True, "fx": stale}
            return {"ok": False, "cached": False, "error": "Offline test mode", "fx": None}

        try:
            raw = _fetch_frankfurter_from_network(eff_now)
            norm = normalize_frankfurter_series(raw, fetched_at=eff_now.isoformat(), cached=False)
            if not norm:
                raise ValueError("Empty Frankfurter FX response.")
            _write_cache(conn, FX_CACHE_KEY, norm, ttl_seconds=FX_CACHE_TTL_SECONDS, now_utc=eff_now)
            return {"ok": True, "cached": False, "fx": norm}
        except Exception as exc:
            stale = _read_cache(conn, FX_CACHE_KEY, allow_stale=True, now_utc=eff_now)
            if stale:
                return {"ok": True, "cached": True, "stale": True, "error": str(exc), "fx": stale}
            return {"ok": False, "cached": False, "error": str(exc), "fx": None}
    finally:
        if owns:
            conn.close()


def convert_ecb_fx(
    amount: float,
    from_ccy: str,
    to_ccy: str,
    *,
    core_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Convert between currencies using cached ECB USD pivot rates (or live /latest for non-major codes)."""
    src = str(from_ccy or "USD").strip().upper()
    dst = str(to_ccy or "EUR").strip().upper()
    if len(src) != 3 or len(dst) != 3:
        raise ValueError("Currency codes must be 3-letter ISO codes (e.g. USD, EUR, JPY).")
    amt = float(amount)
    if amt <= 0:
        raise ValueError("Amount must be greater than zero.")
    if src == dst:
        return {
            "ok": True,
            "amount": amt,
            "from": src,
            "to": dst,
            "rate": 1.0,
            "converted": round(amt, 4),
            "as_of_date": _now_utc().strftime("%Y-%m-%d"),
            "source": "ECB via Frankfurter",
        }

    snap_res = get_ecb_fx_snapshot(core_conn=core_conn, force=False)
    fx = snap_res.get("fx") or {}
    usd_rates = fx.get("usd_rates") if isinstance(fx.get("usd_rates"), dict) else {}

    if src in usd_rates and dst in usd_rates:
        rate = float(usd_rates[dst]) / float(usd_rates[src])
        dec = 2 if dst in ("JPY", "KRW", "HUF") else 4
        return {
            "ok": True,
            "amount": amt,
            "from": src,
            "to": dst,
            "rate": round(rate, 6),
            "converted": round(amt * rate, dec),
            "as_of_date": str(fx.get("as_of_date") or ""),
            "source": "ECB via Frankfurter",
        }

    if os.environ.get("CREDENZA_TESTING") == "1":
        return {
            "ok": False,
            "amount": amt,
            "from": src,
            "to": dst,
            "error": "Offline test mode (currency not in cached USD majors)",
        }

    try:
        resp = requests.get(
            f"{FRANKFURTER_API_BASE}/latest",
            params={"base": src, "symbols": dst},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        rate_val = float((data.get("rates") or {})[dst])
        dec = 2 if dst in ("JPY", "KRW", "HUF") else 4
        return {
            "ok": True,
            "amount": amt,
            "from": src,
            "to": dst,
            "rate": round(rate_val, 6),
            "converted": round(amt * rate_val, dec),
            "as_of_date": str(data.get("date") or ""),
            "source": "ECB via Frankfurter",
        }
    except Exception as exc:
        return {"ok": False, "amount": amt, "from": src, "to": dst, "error": str(exc)}
