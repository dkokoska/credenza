"""Alpha market intel service backed by Firecrawl Alexandria (CME FedWatch, Quiver, Benzinga, CNBC)."""

from __future__ import annotations

import logging
import os
import sqlite3
import statistics
from typing import Any, Dict, Iterable, List, Optional

from ...core.alexandria_client import (
    call_alexandria,
    get_alexandria_budget_status,
    read_alexandria_cache,
)
from ...core.database import get_connection as get_core_connection

logger = logging.getLogger(__name__)

VALID_ALT_SECTIONS = ("congress", "institutions", "targets", "benzinga_wiims", "benzinga_ratings")


def _safe_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        n = float(val)
        return n if n == n else None
    except (TypeError, ValueError):
        return None


def _normalize_sym(symbol: str) -> str:
    return str(symbol or "").strip().upper().replace("$", "")


def _normalize_fedwatch(raw: Any, *, fetched_at: str = "", cached: bool = False, credits_cost: int = 0) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    sel = raw.get("selected_meeting") if isinstance(raw.get("selected_meeting"), dict) else {}
    probs = sel.get("probabilities_pct") if isinstance(sel.get("probabilities_pct"), dict) else {}
    raw_rates = sel.get("target_rates") if isinstance(sel.get("target_rates"), list) else []
    active_rates: List[Dict[str, Any]] = []
    for row in raw_rates:
        if not isinstance(row, dict):
            continue
        vals = (row.get("now_pct"), row.get("one_day_pct"), row.get("one_week_pct"), row.get("one_month_pct"))
        if any(v is not None for v in vals):
            active_rates.append(
                {
                    "range_bps": str(row.get("range_bps") or ""),
                    "current": bool(row.get("current")),
                    "now_pct": _safe_float(row.get("now_pct")),
                    "one_day_pct": _safe_float(row.get("one_day_pct")),
                    "one_week_pct": _safe_float(row.get("one_week_pct")),
                    "one_month_pct": _safe_float(row.get("one_month_pct")),
                }
            )
    meetings = []
    for m in (raw.get("meetings") or [])[:10]:
        if not isinstance(m, dict):
            continue
        meetings.append(
            {
                "index": int(m.get("index") or 0),
                "label": str(m.get("label") or ""),
                "meeting_date": str(m.get("meeting_date") or ""),
                "selected": bool(m.get("selected")),
            }
        )
    return {
        "data_as_of": str(raw.get("data_as_of") or ""),
        "data_as_of_iso": str(raw.get("data_as_of_iso") or ""),
        "source_url": str(raw.get("source_url") or "https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html"),
        "note": str(raw.get("note") or ""),
        "meetings": meetings,
        "selected_meeting": {
            "meeting_date": str(sel.get("meeting_date") or ""),
            "contract": str(sel.get("contract") or ""),
            "current_target_range_bps": str(sel.get("current_target_range_bps") or ""),
            "mid_price": _safe_float(sel.get("mid_price")),
            "prior_volume": sel.get("prior_volume"),
            "prior_open_interest": sel.get("prior_open_interest"),
            "comparison_dates": sel.get("comparison_dates") if isinstance(sel.get("comparison_dates"), dict) else {},
            "probabilities_pct": {
                "ease": _safe_float(probs.get("ease")) or 0.0,
                "no_change": _safe_float(probs.get("no_change")) or 0.0,
                "hike": _safe_float(probs.get("hike")) or 0.0,
            },
            "target_rates": active_rates[:10],
        },
        "fetched_at": fetched_at,
        "cached": cached,
        "credits_cost": credits_cost,
    }


def _normalize_congress(raw: Any, *, fetched_at: str = "", cached: bool = False) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    trades = []
    for t in (raw.get("trades") or [])[:20]:
        if not isinstance(t, dict):
            continue
        trades.append(
            {
                "trade_id": str(t.get("trade_id") or ""),
                "ticker": str(t.get("ticker") or "").upper(),
                "politician": str(t.get("politician_full_name") or t.get("politician") or ""),
                "party": str(t.get("party") or ""),
                "chamber": str(t.get("chamber") or ""),
                "transaction": str(t.get("transaction") or ""),
                "amount_range": str(t.get("amount_range") or ""),
                "traded_date": str(t.get("traded_date") or ""),
                "filed_date": str(t.get("filed_date") or ""),
                "excess_return_pct": _safe_float(t.get("excess_return_pct")),
                "trade_url": str(t.get("trade_url") or ""),
            }
        )
    return {
        "matched": int(raw.get("matched") or len(trades)),
        "window": str(raw.get("window") or ""),
        "source_url": str(raw.get("source_url") or "https://www.quiverquant.com/congresstrading/"),
        "trades": trades,
        "fetched_at": fetched_at,
        "cached": cached,
    }


def _normalize_institutions(raw: Any, *, fetched_at: str = "", cached: bool = False) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    holders = []
    for h in (raw.get("holders") or [])[:15]:
        if not isinstance(h, dict):
            continue
        holders.append(
            {
                "fund": str(h.get("fund") or ""),
                "shares": _safe_float(h.get("shares")),
                "change_shares": _safe_float(h.get("change_shares")),
                "pct_change": _safe_float(h.get("pct_change")),
                "value_usd": _safe_float(h.get("value_usd")),
                "report_period": str(h.get("report_period") or ""),
                "filed_at": str(h.get("filed_at") or ""),
                "new_position": bool(h.get("new_position")),
                "url": str(h.get("url") or ""),
            }
        )
    return {
        "holders": holders,
        "fetched_at": fetched_at,
        "cached": cached,
    }


def _normalize_targets(raw: Any, *, fetched_at: str = "", cached: bool = False) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    raw_list = raw.get("analysts") if isinstance(raw.get("analysts"), list) else []
    pts: List[float] = []
    analysts = []
    for a in raw_list:
        if not isinstance(a, dict):
            continue
        pt = _safe_float(a.get("price_target"))
        if pt is not None and pt > 0:
            pts.append(pt)
        if len(analysts) < 20:
            analysts.append(
                {
                    "analyst_name": str(a.get("analyst_name") or ""),
                    "firm": str(a.get("firm") or ""),
                    "new_grade": str(a.get("new_grade") or ""),
                    "previous_grade": str(a.get("previous_grade") or ""),
                    "price_target": pt,
                    "prior_price_target": _safe_float(a.get("prior_price_target")),
                    "published_date": str(a.get("published_date") or ""),
                }
            )
    return {
        "analyst_count": int(raw.get("analyst_count") or len(raw_list)),
        "median_target": round(statistics.median(pts), 2) if pts else None,
        "low_target": round(min(pts), 2) if pts else None,
        "high_target": round(max(pts), 2) if pts else None,
        "analysts": analysts,
        "fetched_at": fetched_at,
        "cached": cached,
    }


def _normalize_benzinga_wiims(raw: Any, *, fetched_at: str = "", cached: bool = False) -> Optional[Dict[str, Any]]:
    items_raw = raw if isinstance(raw, list) else (raw.get("data") or raw.get("items") or [] if isinstance(raw, dict) else [])
    if not isinstance(items_raw, list):
        return None
    items = []
    for it in items_raw[:8]:
        if not isinstance(it, dict):
            continue
        items.append(
            {
                "id": str(it.get("id") or ""),
                "title": str(it.get("title") or "").strip(),
                "teaser": str(it.get("teaser") or "").strip(),
                "author": str(it.get("author") or "Benzinga Newsdesk"),
                "created": str(it.get("created") or ""),
                "url": str(it.get("url") or ""),
            }
        )
    return {"items": items, "fetched_at": fetched_at, "cached": cached}


def _normalize_benzinga_ratings(raw: Any, *, fetched_at: str = "", cached: bool = False) -> Optional[Dict[str, Any]]:
    items_raw = raw if isinstance(raw, list) else (raw.get("ratings") or raw.get("data") or raw.get("items") or [] if isinstance(raw, dict) else [])
    if not isinstance(items_raw, list):
        return None
    items = []
    for it in items_raw[:12]:
        if not isinstance(it, dict):
            continue
        items.append(
            {
                "id": str(it.get("id") or ""),
                "date": str(it.get("date") or it.get("updated") or ""),
                "analyst": str(it.get("analyst") or it.get("analyst_name") or ""),
                "firm": str(it.get("analyst_firm") or it.get("firm") or ""),
                "action_company": str(it.get("action_company") or it.get("action_pt") or ""),
                "rating_prior": str(it.get("rating_prior") or ""),
                "rating_current": str(it.get("rating_current") or ""),
                "pt_prior": _safe_float(it.get("pt_prior")),
                "pt_current": _safe_float(it.get("pt_current")),
                "url": str(it.get("url") or ""),
            }
        )
    return {"items": items, "fetched_at": fetched_at, "cached": cached}


def _with_core_conn(core_conn: Optional[sqlite3.Connection]):
    if core_conn is not None:
        return core_conn, False
    return get_core_connection(), True


def get_cme_fedwatch(
    core_conn: Optional[sqlite3.Connection] = None,
    *,
    force: bool = False,
    cache_only: bool = False,
) -> Dict[str, Any]:
    """Fetch (6h cached) CME Group FedWatch FOMC rate probabilities."""
    conn, owns = _with_core_conn(core_conn)
    try:
        cache_key = "cme:fedwatch_meetings"
        if cache_only or (not force and os.environ.get("CREDENZA_TESTING") == "1"):
            cached = read_alexandria_cache(conn, cache_key, max_age_hours=6.0)
            norm = _normalize_fedwatch(cached["data"], fetched_at=cached["fetched_at"], cached=True, credits_cost=0) if cached else None
            return {
                "ok": norm is not None,
                "fedwatch": norm,
                "cached": bool(cached),
                "stale": bool(cached["stale"]) if cached else False,
                "budget": get_alexandria_budget_status(conn),
            }

        res = call_alexandria(
            conn,
            provider="cmegroup-com",
            capability="fomc-rate-probabilities/fedwatch_meetings",
            options={},
            cache_key=cache_key,
            ttl_hours=6.0,
            force=force,
            estimated_cost=5,
        )
        if not res.get("ok"):
            # Fall back to stale cached FedWatch if available
            stale_hit = read_alexandria_cache(conn, cache_key, max_age_hours=None)
            norm_stale = _normalize_fedwatch(stale_hit["data"], fetched_at=stale_hit["fetched_at"], cached=True, credits_cost=0) if stale_hit else None
            return {
                "ok": False,
                "error": res.get("error"),
                "cap_reached": bool(res.get("cap_reached")),
                "fedwatch": norm_stale,
                "stale": bool(norm_stale),
                "budget": res.get("budget") or get_alexandria_budget_status(conn),
            }
        norm = _normalize_fedwatch(
            res.get("data"),
            fetched_at=str(res.get("fetched_at") or ""),
            cached=bool(res.get("cached")),
            credits_cost=int(res.get("credits_cost") or 0),
        )
        return {
            "ok": norm is not None,
            "fedwatch": norm,
            "cached": bool(res.get("cached")),
            "credits_cost": int(res.get("credits_cost") or 0),
            "budget": res.get("budget") or get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()


def get_ticker_alt_data_cached(
    symbol: str,
    core_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Read all cached Alexandria alt-data sections for a ticker (0 credits)."""
    sym = _normalize_sym(symbol)
    conn, owns = _with_core_conn(core_conn)
    try:
        def _load(key: str, ttl: float, fn):
            hit = read_alexandria_cache(conn, key, max_age_hours=ttl)
            if not hit:
                return None
            out = fn(hit["data"], fetched_at=hit["fetched_at"], cached=True)
            if isinstance(out, dict):
                out["stale"] = bool(hit["stale"])
            return out

        return {
            "symbol": sym,
            "congress": _load(f"quiver:congress:{sym}", 24.0, _normalize_congress),
            "institutions": _load(f"quiver:institutions:{sym}", 24.0, _normalize_institutions),
            "targets": _load(f"quiver:targets:{sym}", 24.0, _normalize_targets),
            "benzinga_wiims": _load(f"benzinga:wiims:{sym}", 12.0, _normalize_benzinga_wiims),
            "benzinga_ratings": _load(f"benzinga:ratings:{sym}", 12.0, _normalize_benzinga_ratings),
            "errors": {},
            "credits_spent_now": 0,
            "budget": get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()


def fetch_ticker_alt_data(
    symbol: str,
    *,
    sections: Iterable[str],
    force: bool = False,
    allow_over_cap: bool = False,
    core_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Explicitly fetch selected Alexandria alt-data sections for a single ticker."""
    sym = _normalize_sym(symbol)
    if not sym:
        raise ValueError("Ticker symbol is required.")
    req_sections = [s.strip().lower() for s in sections if str(s or "").strip()]
    valid = [s for s in req_sections if s in VALID_ALT_SECTIONS]
    if not valid:
        raise ValueError(f"Select at least one valid section: {', '.join(VALID_ALT_SECTIONS)}.")

    conn, owns = _with_core_conn(core_conn)
    try:
        out = get_ticker_alt_data_cached(sym, core_conn=conn)
        errors: Dict[str, str] = {}
        spent = 0

        spec = {
            "congress": (
                "quiverquant-com",
                "congress-and-insider-trading/congress_trades",
                {"ticker": sym},
                f"quiver:congress:{sym}",
                24.0,
                5,
                _normalize_congress,
            ),
            "institutions": (
                "quiverquant-com",
                "congress-and-insider-trading/stock_institutional_holders",
                {"ticker": sym},
                f"quiver:institutions:{sym}",
                24.0,
                5,
                _normalize_institutions,
            ),
            "targets": (
                "quiverquant-com",
                "congress-and-insider-trading/stock_analyst_targets",
                {"ticker": sym},
                f"quiver:targets:{sym}",
                24.0,
                5,
                _normalize_targets,
            ),
            "benzinga_wiims": (
                "benzinga",
                "news/wiims",
                {"tickers": sym, "pageSize": 6},
                f"benzinga:wiims:{sym}",
                12.0,
                45,
                _normalize_benzinga_wiims,
            ),
            "benzinga_ratings": (
                "benzinga",
                "calendar/ratings",
                {"parameters[tickers]": sym, "pageSize": 10},
                f"benzinga:ratings:{sym}",
                12.0,
                30,
                _normalize_benzinga_ratings,
            ),
        }

        for sec in valid:
            prov, cap, opts, ck, ttl, est, norm_fn = spec[sec]
            res = call_alexandria(
                conn,
                provider=prov,
                capability=cap,
                options=opts,
                cache_key=ck,
                ttl_hours=ttl,
                force=force,
                estimated_cost=est,
                allow_over_cap=allow_over_cap,
            )
            if res.get("ok"):
                spent += int(res.get("credits_cost") or 0)
                out[sec] = norm_fn(
                    res.get("data"),
                    fetched_at=str(res.get("fetched_at") or ""),
                    cached=bool(res.get("cached")),
                )
                if isinstance(out[sec], dict):
                    out[sec]["stale"] = False
            else:
                errors[sec] = str(res.get("error") or "Lookup failed.")

        out["errors"] = errors
        out["credits_spent_now"] = spent
        out["budget"] = get_alexandria_budget_status(conn)
        return out
    finally:
        if owns:
            conn.close()


def fetch_cnbc_quote_fallback(
    symbols: List[str],
    core_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Dict[str, Any]]:
    """Batch up to 20 symbols in a single 5-credit CNBC quote fallback call."""
    if os.environ.get("CREDENZA_TESTING") == "1":
        return {}
    clean: List[str] = []
    seen = set()
    for s in symbols:
        sym = _normalize_sym(s)
        if sym and sym not in seen and sym.isalpha() and len(sym) <= 5:
            seen.add(sym)
            clean.append(sym)
        if len(clean) >= 20:
            break
    if not clean:
        return {}

    conn, owns = _with_core_conn(core_conn)
    try:
        cache_key = f"cnbc:quotes:{','.join(sorted(clean))}"
        res = call_alexandria(
            conn,
            provider="cnbc-com",
            capability="news/quotes",
            options={"symbols": clean},
            cache_key=cache_key,
            ttl_hours=5.0 / 60.0,
            force=False,
            estimated_cost=5,
        )
        if not res.get("ok") or not isinstance(res.get("data"), dict):
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for q in (res["data"].get("quotes") or []):
            if not isinstance(q, dict):
                continue
            sym = _normalize_sym(str(q.get("symbol") or q.get("short_name") or ""))
            last_val = _safe_float(q.get("last_value"))
            if not sym or last_val is None or last_val <= 0:
                continue
            pct_raw = _safe_float(q.get("change_percent"))
            out[sym] = {
                "price": last_val,
                "change": _safe_float(q.get("change_value")),
                "change_pct": (pct_raw / 100.0) if pct_raw is not None else None,
                "prev_close": _safe_float(q.get("previous_close_value")),
                "high": _safe_float(q.get("high_value")),
                "low": _safe_float(q.get("low_value")),
                "volume": q.get("volume_value"),
                "real_time": bool(q.get("real_time")),
                "last_time": str(q.get("last_time") or ""),
                "source": "cnbc_alexandria",
            }
        return out
    finally:
        if owns:
            conn.close()


def execute_alexandria_tool(
    args: Dict[str, Any],
    *,
    core_conn: Optional[sqlite3.Connection] = None,
) -> tuple[Dict[str, Any], str]:
    """Shared executor for Quant Agent and Metis lookup_alexandria_market_intel tool."""
    kind = str(args.get("kind") or "fedwatch").strip().lower()
    sym = _normalize_sym(str(args.get("symbol") or ""))
    force = bool(args.get("force", False))

    if kind == "fx_ecb":
        from .frankfurter_fx import convert_ecb_fx, get_ecb_fx_snapshot

        fx_res = get_ecb_fx_snapshot(core_conn=core_conn, force=force)
        fx = fx_res.get("fx") or {}
        pulse = (fx.get("usd_pulse") or {}).get("summary") or ""
        out_payload: Dict[str, Any] = dict(fx_res)
        from_ccy = str(args.get("from_ccy") or "").strip().upper()
        to_ccy = str(args.get("to_ccy") or "").strip().upper()
        amount = args.get("amount")
        if (not from_ccy or not to_ccy) and sym and "/" in sym:
            parts = sym.split("/", 1)
            if len(parts[0]) == 3 and len(parts[1]) == 3:
                from_ccy, to_ccy = parts[0], parts[1]
        if from_ccy and to_ccy:
            conv = convert_ecb_fx(float(amount or 1.0), from_ccy, to_ccy, core_conn=core_conn)
            out_payload["conversion"] = conv
            if conv.get("ok"):
                return out_payload, f"ECB FX: {conv['amount']} {from_ccy} = {conv['converted']} {to_ccy} (as of {conv.get('as_of_date', '')})"
        summary = f"ECB FX (free, as of {fx.get('as_of_date', '')}): {pulse}" if fx_res.get("ok") else f"ECB FX unavailable: {fx_res.get('error', 'error')}"
        return out_payload, summary

    if kind == "fedwatch":
        res = get_cme_fedwatch(core_conn=core_conn, force=force)
        fw = res.get("fedwatch") or {}
        sm = fw.get("selected_meeting") or {}
        probs = sm.get("probabilities_pct") or {}
        summary = (
            f"CME FedWatch {sm.get('meeting_date', '')}: Ease {probs.get('ease', 0):.0f}% / "
            f"Hold {probs.get('no_change', 0):.0f}% / Hike {probs.get('hike', 0):.0f}%"
            if res.get("ok")
            else f"CME FedWatch unavailable: {res.get('error', 'error')}"
        )
        return res, summary

    if kind == "cnbc_quotes":
        syms = list(args.get("symbols") or [])
        if sym and sym not in syms:
            syms.insert(0, sym)
        quotes = fetch_cnbc_quote_fallback(syms, core_conn=core_conn)
        return {"quotes": quotes, "count": len(quotes)}, f"Fetched {len(quotes)} CNBC quote(s)"

    sec_map = {
        "quiver_congress": "congress",
        "quiver_institutions": "institutions",
        "quiver_targets": "targets",
        "benzinga_wiims": "benzinga_wiims",
        "benzinga_ratings": "benzinga_ratings",
    }
    sec = sec_map.get(kind)
    if not sec:
        raise ValueError(f"Unknown Alexandria intel kind '{kind}'.")
    if not sym:
        raise ValueError(f"symbol is required for kind='{kind}'.")
    res = fetch_ticker_alt_data(sym, sections=[sec], force=force, core_conn=core_conn)
    err = (res.get("errors") or {}).get(sec)
    if err:
        return res, f"{kind} for {sym} failed: {err}"
    return res, f"Fetched {kind} for {sym} ({res.get('credits_spent_now', 0)} cr)"
