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


def _normalize_fund_key(name: str) -> str:
    s = str(name or "").upper().replace(",", "").replace(".", "")
    for suffix in (" LLC", " LP", " INC", " CORP", " LTD", " CO", " PLC", " NA"):
        if s.endswith(suffix):
            s = s[: -len(suffix)].strip()
    return " ".join(s.split())


def _build_leaderboard_map(raw: Any) -> Dict[str, Dict[str, Any]]:
    """Build {NORMALIZED_FUND_NAME: {rank, est_return_pct}} from institution_leaderboard payload."""
    if not isinstance(raw, dict):
        return {}
    rows = raw.get("funds") or raw.get("institutions") or raw.get("leaderboard") or raw.get("data") or []
    if not isinstance(rows, list):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for idx, f in enumerate(rows[:100]):
        if not isinstance(f, dict):
            continue
        name = str(f.get("fund") or f.get("name") or f.get("institution") or "").strip()
        if not name:
            continue
        rank = int(f.get("rank") or (idx + 1))
        ret = _safe_float(
            f.get("estimated_return_pct")
            if f.get("estimated_return_pct") is not None
            else f.get("return_pct")
            if f.get("return_pct") is not None
            else f.get("estimated_return")
        )
        out[_normalize_fund_key(name)] = {"rank": rank, "est_return_pct": ret}
    return out


def _load_cached_leaderboard_map(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    try:
        hit = read_alexandria_cache(conn, "quiver:institutions:leaderboard", max_age_hours=168.0)
        if hit and hit.get("data"):
            return _build_leaderboard_map(hit["data"])
    except Exception:
        pass
    return {}


def _normalize_institutions(
    raw: Any,
    *,
    fetched_at: str = "",
    cached: bool = False,
    leaderboard_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    lb = leaderboard_map or {}
    holders = []
    for h in (raw.get("holders") or [])[:15]:
        if not isinstance(h, dict):
            continue
        fund_name = str(h.get("fund") or "")
        lb_hit = lb.get(_normalize_fund_key(fund_name))
        holders.append(
            {
                "fund": fund_name,
                "shares": _safe_float(h.get("shares")),
                "change_shares": _safe_float(h.get("change_shares")),
                "pct_change": _safe_float(h.get("pct_change")),
                "value_usd": _safe_float(h.get("value_usd")),
                "report_period": str(h.get("report_period") or ""),
                "filed_at": str(h.get("filed_at") or ""),
                "new_position": bool(h.get("new_position")),
                "url": str(h.get("url") or ""),
                "top_fund_rank": lb_hit["rank"] if lb_hit else None,
                "top_fund_est_return_pct": lb_hit["est_return_pct"] if lb_hit else None,
            }
        )

    option_holders = []
    call_shares = 0.0
    put_shares = 0.0
    for oh in (raw.get("option_holders") or [])[:15]:
        if not isinstance(oh, dict):
            continue
        opt_type = str(oh.get("option_type") or "").strip().capitalize()
        sh = _safe_float(oh.get("shares")) or 0.0
        if opt_type == "Call":
            call_shares += abs(sh)
        elif opt_type == "Put":
            put_shares += abs(sh)
        option_holders.append(
            {
                "fund": str(oh.get("fund") or ""),
                "option_type": opt_type,
                "shares": _safe_float(oh.get("shares")),
                "change_shares": _safe_float(oh.get("change_shares")),
                "pct_change": _safe_float(oh.get("pct_change")),
                "report_period": str(oh.get("report_period") or ""),
                "filed_at": str(oh.get("filed_at") or ""),
                "new_position": bool(oh.get("new_position")),
                "url": str(oh.get("url") or ""),
            }
        )

    call_put_ratio = round(call_shares / put_shares, 2) if put_shares > 0 else None
    options_sentiment: Optional[str] = None
    if call_shares > 0 or put_shares > 0:
        if call_shares > put_shares * 1.35:
            options_sentiment = "Bullish"
        elif put_shares > call_shares * 1.35:
            options_sentiment = "Bearish"
        else:
            options_sentiment = "Balanced"

    return {
        "holders": holders,
        "option_holders": option_holders,
        "call_shares": round(call_shares, 0) if call_shares > 0 else 0.0,
        "put_shares": round(put_shares, 0) if put_shares > 0 else 0.0,
        "call_put_ratio": call_put_ratio,
        "options_sentiment": options_sentiment,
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

        lb_map = _load_cached_leaderboard_map(conn)
        return {
            "symbol": sym,
            "congress": _load(f"quiver:congress:{sym}", 24.0, _normalize_congress),
            "institutions": _load(
                f"quiver:institutions:{sym}",
                168.0,
                lambda raw, fetched_at="", cached=False: _normalize_institutions(
                    raw, fetched_at=fetched_at, cached=cached, leaderboard_map=lb_map
                ),
            ),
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

        lb_map = _load_cached_leaderboard_map(conn)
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
                168.0,
                5,
                lambda raw, fetched_at="", cached=False: _normalize_institutions(
                    raw, fetched_at=fetched_at, cached=cached, leaderboard_map=lb_map
                ),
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


def _load_alpha_book_and_universe(alpha_conn: Optional[sqlite3.Connection]) -> tuple[set[str], set[str], set[str]]:
    held: set[str] = set()
    staged: set[str] = set()
    universe: set[str] = set()
    close_conn = False
    conn = alpha_conn
    if conn is None:
        try:
            from .db import get_alpha_connection

            conn = get_alpha_connection()
            close_conn = True
        except Exception:
            return held, staged, universe
    try:
        for r in conn.execute("SELECT DISTINCT UPPER(symbol) FROM portfolio_holdings WHERE shares > 0").fetchall():
            if r[0]:
                held.add(str(r[0]))
    except Exception:
        pass
    try:
        for r in conn.execute("SELECT DISTINCT UPPER(symbol) FROM prebuy_items").fetchall():
            if r[0]:
                staged.add(str(r[0]))
    except Exception:
        pass
    try:
        for r in conn.execute("SELECT DISTINCT UPPER(symbol) FROM stocks WHERE is_benchmark = 0").fetchall():
            if r[0]:
                universe.add(str(r[0]))
    except Exception:
        pass
    if close_conn:
        try:
            conn.close()
        except Exception:
            pass
    return held, staged, universe


def _emit_congress_nudges(core_conn: sqlite3.Connection, trades: List[Dict[str, Any]], cluster_buys: List[Dict[str, Any]]) -> None:
    try:
        from ...core.metis_db import add_nudge_if_new

        for t in trades:
            if t.get("is_held") and t.get("trade_id"):
                sym = t.get("ticker") or ""
                pol = t.get("politician") or "Congress member"
                act = t.get("transaction") or "trade"
                amt = t.get("amount_range") or ""
                add_nudge_if_new(
                    core_conn,
                    dedup_key=f"quiver_congress_held:{t['trade_id']}",
                    category="holding_guard",
                    severity="normal",
                    title=f"Congress {act}: {sym}",
                    body=f"{pol} ({t.get('party') or '?'}-{t.get('chamber') or '?'}) disclosed {act} on held position {sym} ({amt}).",
                    action_hash=f"#/stock/{sym}",
                )
        for cb in cluster_buys:
            if cb.get("in_universe") and int(cb.get("count") or 0) >= 2:
                sym = cb["symbol"]
                bi = "Bipartisan " if cb.get("bipartisan") else ""
                pols = ", ".join(cb.get("politicians") or [])[:120]
                add_nudge_if_new(
                    core_conn,
                    dedup_key=f"quiver_congress_cluster:{sym}:{cb.get('latest_date') or ''}",
                    category="alpha_signal",
                    severity="normal",
                    title=f"{bi}Congress Cluster Buy: {sym}",
                    body=f"{cb['count']} members ({pols}) bought {sym} recently.",
                    action_hash=f"#/stock/{sym}",
                )
    except Exception:
        pass


def get_congress_tape(
    core_conn: Optional[sqlite3.Connection] = None,
    alpha_conn: Optional[sqlite3.Connection] = None,
    *,
    force: bool = False,
    cache_only: bool = False,
) -> Dict[str, Any]:
    """Fetch (24h cached, 5 cr) market-wide Capitol Hill STOCK Act tape with cluster-buy detection."""
    conn, owns = _with_core_conn(core_conn)
    try:
        cache_key = "quiver:congress:market_tape"
        raw: Any = None
        fetched_at = ""
        cached_flag = True
        stale_flag = False
        err_msg: Optional[str] = None
        credits_spent = 0

        if cache_only or (not force and os.environ.get("CREDENZA_TESTING") == "1"):
            hit = read_alexandria_cache(conn, cache_key, max_age_hours=24.0)
            if hit:
                raw = hit.get("data")
                fetched_at = str(hit.get("fetched_at") or "")
                stale_flag = bool(hit.get("stale"))
        else:
            res = call_alexandria(
                conn,
                provider="quiverquant-com",
                capability="congress-and-insider-trading/congress_trades",
                options={},
                cache_key=cache_key,
                ttl_hours=24.0,
                force=force,
                estimated_cost=5,
            )
            if res.get("ok"):
                raw = res.get("data")
                fetched_at = str(res.get("fetched_at") or "")
                cached_flag = bool(res.get("cached"))
                credits_spent = int(res.get("credits_cost") or 0)
            else:
                err_msg = str(res.get("error") or "Congress tape lookup failed.")
                stale_hit = read_alexandria_cache(conn, cache_key, max_age_hours=None)
                if stale_hit:
                    raw = stale_hit.get("data")
                    fetched_at = str(stale_hit.get("fetched_at") or "")
                    stale_flag = True

        held, staged, universe = _load_alpha_book_and_universe(alpha_conn)
        trades: List[Dict[str, Any]] = []
        if isinstance(raw, dict):
            for t in (raw.get("trades") or [])[:100]:
                if not isinstance(t, dict):
                    continue
                sym = str(t.get("ticker") or "").strip().upper()
                trades.append(
                    {
                        "trade_id": str(t.get("trade_id") or ""),
                        "ticker": sym,
                        "asset_name": str(t.get("asset_name") or ""),
                        "politician": str(t.get("politician_full_name") or t.get("politician") or ""),
                        "bioguide_id": str(t.get("bioguide_id") or ""),
                        "party": str(t.get("party") or ""),
                        "chamber": str(t.get("chamber") or ""),
                        "transaction": str(t.get("transaction") or ""),
                        "amount_range": str(t.get("amount_range") or ""),
                        "traded_date": str(t.get("traded_date") or ""),
                        "filed_date": str(t.get("filed_date") or ""),
                        "excess_return_pct": _safe_float(t.get("excess_return_pct")),
                        "trade_url": str(t.get("trade_url") or ""),
                        "politician_url": str(t.get("politician_url") or ""),
                        "is_held": bool(sym and sym in held),
                        "is_staged": bool(sym and sym in staged),
                        "in_universe": bool(sym and sym in universe),
                    }
                )

        # Cluster-buy detection (>= 2 distinct politicians buying same ticker)
        buy_groups: Dict[str, Dict[str, Any]] = {}
        buys = 0
        sells = 0
        for t in trades:
            tx = str(t.get("transaction") or "")
            is_buy = "purchase" in tx.lower() or "buy" in tx.lower()
            is_sell = "sale" in tx.lower() or "sell" in tx.lower()
            if is_buy:
                buys += 1
            elif is_sell:
                sells += 1
            sym = t["ticker"]
            if is_buy and sym:
                g = buy_groups.setdefault(
                    sym,
                    {"politicians": [], "parties": set(), "latest_date": ""},
                )
                pol = t["politician"]
                if pol and pol not in g["politicians"]:
                    g["politicians"].append(pol)
                if t["party"]:
                    g["parties"].add(t["party"].upper()[:1])
                dt = t["filed_date"] or t["traded_date"] or ""
                if dt > g["latest_date"]:
                    g["latest_date"] = dt

        cluster_buys: List[Dict[str, Any]] = []
        for sym, g in buy_groups.items():
            if len(g["politicians"]) >= 2:
                parties_sorted = sorted(g["parties"])
                cluster_buys.append(
                    {
                        "symbol": sym,
                        "politicians": g["politicians"],
                        "count": len(g["politicians"]),
                        "parties": parties_sorted,
                        "bipartisan": ("D" in g["parties"] and "R" in g["parties"]),
                        "latest_date": g["latest_date"],
                        "is_held": sym in held,
                        "is_staged": sym in staged,
                        "in_universe": sym in universe,
                    }
                )
        cluster_buys.sort(
            key=lambda c: (1 if c["bipartisan"] else 0, c["count"], c["latest_date"]),
            reverse=True,
        )

        if not cached_flag and os.environ.get("CREDENZA_TESTING") != "1" and trades:
            _emit_congress_nudges(conn, trades, cluster_buys)

        return {
            "ok": raw is not None,
            "trades": trades,
            "cluster_buys": cluster_buys,
            "summary": {
                "total": len(trades),
                "buys": buys,
                "sells": sells,
                "held_hits": sum(1 for t in trades if t["is_held"]),
                "staged_hits": sum(1 for t in trades if t["is_staged"]),
                "cluster_count": len(cluster_buys),
            },
            "cached": cached_flag,
            "stale": stale_flag,
            "credits_cost": credits_spent,
            "fetched_at": fetched_at,
            "error": err_msg,
            "budget": get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()


def get_politician_trades(
    name: str = "",
    bioguide_id: str = "",
    *,
    force: bool = False,
    core_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Fetch (24h cached, 5 cr) full disclosed trade history for one member of Congress."""
    clean_bio = str(bioguide_id or "").strip()
    clean_name = str(name or "").strip()
    if not clean_bio and not clean_name:
        raise ValueError("Politician name or bioguide_id is required.")

    conn, owns = _with_core_conn(core_conn)
    try:
        key_id = (clean_bio or clean_name).lower().replace(" ", "_")
        opts = {"bioguide_id": clean_bio} if clean_bio else {"politician": clean_name}
        res = call_alexandria(
            conn,
            provider="quiverquant-com",
            capability="congress-and-insider-trading/politician_trades",
            options=opts,
            cache_key=f"quiver:politician:{key_id}",
            ttl_hours=24.0,
            force=force,
            estimated_cost=5,
        )
        if not res.get("ok"):
            return {
                "ok": False,
                "politician": clean_name or clean_bio,
                "bioguide_id": clean_bio,
                "net_worth": None,
                "yearly_volume": [],
                "sectors": [],
                "trades": [],
                "error": str(res.get("error") or "Politician lookup failed."),
                "budget": res.get("budget") or get_alexandria_budget_status(conn),
            }
        raw = res.get("data") if isinstance(res.get("data"), dict) else {}
        trades = []
        for t in (raw.get("trades") or [])[:40]:
            if not isinstance(t, dict):
                continue
            trades.append(
                {
                    "ticker": str(t.get("ticker") or "").upper(),
                    "transaction": str(t.get("transaction") or ""),
                    "amount_range": str(t.get("amount_range") or ""),
                    "traded_date": str(t.get("traded_date") or ""),
                    "filed_date": str(t.get("filed_date") or ""),
                    "excess_return_pct": _safe_float(t.get("excess_return_pct")),
                }
            )
        return {
            "ok": True,
            "politician": str(raw.get("politician") or raw.get("name") or clean_name or clean_bio),
            "bioguide_id": str(raw.get("bioguide_id") or clean_bio),
            "party": str(raw.get("party") or ""),
            "chamber": str(raw.get("chamber") or ""),
            "net_worth": raw.get("net_worth") or raw.get("estimated_net_worth"),
            "yearly_volume": raw.get("yearly_volume") or raw.get("volume_by_year") or [],
            "sectors": raw.get("sectors") or raw.get("sector_counts") or [],
            "trades": trades,
            "fetched_at": str(res.get("fetched_at") or ""),
            "cached": bool(res.get("cached")),
            "credits_cost": int(res.get("credits_cost") or 0),
            "error": None,
            "budget": res.get("budget") or get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()


def get_institution_leaderboard(
    core_conn: Optional[sqlite3.Connection] = None,
    *,
    force: bool = False,
    cache_only: bool = False,
) -> Dict[str, Any]:
    """Fetch (7d cached, 5 cr) Quiver 13F hedge fund leaderboard ranked by estimated return."""
    conn, owns = _with_core_conn(core_conn)
    try:
        cache_key = "quiver:institutions:leaderboard"
        raw: Any = None
        fetched_at = ""
        cached_flag = True
        stale_flag = False
        err_msg: Optional[str] = None
        credits_spent = 0

        if cache_only or (not force and os.environ.get("CREDENZA_TESTING") == "1"):
            hit = read_alexandria_cache(conn, cache_key, max_age_hours=168.0)
            if hit:
                raw = hit.get("data")
                fetched_at = str(hit.get("fetched_at") or "")
                stale_flag = bool(hit.get("stale"))
        else:
            res = call_alexandria(
                conn,
                provider="quiverquant-com",
                capability="congress-and-insider-trading/institution_leaderboard",
                options={},
                cache_key=cache_key,
                ttl_hours=168.0,
                force=force,
                estimated_cost=5,
            )
            if res.get("ok"):
                raw = res.get("data")
                fetched_at = str(res.get("fetched_at") or "")
                cached_flag = bool(res.get("cached"))
                credits_spent = int(res.get("credits_cost") or 0)
            else:
                err_msg = str(res.get("error") or "Leaderboard lookup failed.")

        funds: List[Dict[str, Any]] = []
        if isinstance(raw, dict):
            rows = raw.get("funds") or raw.get("institutions") or raw.get("leaderboard") or raw.get("data") or []
            if isinstance(rows, list):
                for idx, f in enumerate(rows[:100]):
                    if not isinstance(f, dict):
                        continue
                    funds.append(
                        {
                            "rank": int(f.get("rank") or (idx + 1)),
                            "fund": str(f.get("fund") or f.get("name") or f.get("institution") or ""),
                            "estimated_return_pct": _safe_float(
                                f.get("estimated_return_pct")
                                if f.get("estimated_return_pct") is not None
                                else f.get("return_pct")
                                if f.get("return_pct") is not None
                                else f.get("estimated_return")
                            ),
                            "holdings_count": f.get("holdings_count"),
                            "aum_usd": _safe_float(f.get("aum_usd") or f.get("estimated_aum")),
                            "report_period": str(f.get("report_period") or ""),
                        }
                    )
        return {
            "ok": raw is not None,
            "funds": funds,
            "cached": cached_flag,
            "stale": stale_flag,
            "credits_cost": credits_spent,
            "fetched_at": fetched_at,
            "error": err_msg,
            "budget": get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()


def get_cached_quiver_summary(
    symbol: str,
    core_conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Return compact 0-credit summary of cached Quiver intel for AI memos, Target Lock, and Metis."""
    sym = _normalize_sym(symbol)
    if not sym:
        return None
    conn, owns = _with_core_conn(core_conn)
    try:
        cached = get_ticker_alt_data_cached(sym, core_conn=conn)
        out: Dict[str, Any] = {}
        headline_parts: List[str] = []

        t_data = cached.get("targets")
        if isinstance(t_data, dict):
            raises = 0
            cuts = 0
            for a in t_data.get("analysts") or []:
                pt = a.get("price_target")
                prior = a.get("prior_price_target")
                if pt is not None and prior is not None:
                    if pt > prior:
                        raises += 1
                    elif pt < prior:
                        cuts += 1
            out["targets"] = {
                "median_target": t_data.get("median_target"),
                "analyst_count": t_data.get("analyst_count"),
                "raises": raises,
                "cuts": cuts,
            }
            if t_data.get("median_target"):
                headline_parts.append(f"Quiver PT ${t_data['median_target']:.0f} ({raises}↑/{cuts}↓)")

        i_data = cached.get("institutions")
        if isinstance(i_data, dict):
            holders = i_data.get("holders") or []
            net_adds = sum(1 for h in holders if (h.get("change_shares") or 0) > 0)
            net_trims = sum(1 for h in holders if (h.get("change_shares") or 0) < 0)
            top_buyers = [
                h["fund"] for h in holders if h.get("top_fund_rank") and (h.get("change_shares") or 0) > 0
            ][:3]
            out["institutions"] = {
                "top_fund_buyers": top_buyers,
                "net_adds": net_adds,
                "net_trims": net_trims,
                "options_sentiment": i_data.get("options_sentiment"),
                "call_put_ratio": i_data.get("call_put_ratio"),
            }
            if i_data.get("options_sentiment"):
                cpr = i_data.get("call_put_ratio")
                headline_parts.append(
                    f"13F Opts {i_data['options_sentiment']}" + (f" ({cpr:.2f} C/P)" if cpr is not None else "")
                )

        # Merge per-ticker congress cache with market-wide tape hits if present
        c_trades = list((cached.get("congress") or {}).get("trades") or [])
        if not c_trades:
            tape_hit = read_alexandria_cache(conn, "quiver:congress:market_tape", max_age_hours=48.0)
            if tape_hit and isinstance(tape_hit.get("data"), dict):
                c_trades = [
                    t for t in (tape_hit["data"].get("trades") or [])
                    if isinstance(t, dict) and str(t.get("ticker") or "").upper() == sym
                ]
        if c_trades:
            buys = sum(1 for t in c_trades if "purchase" in str(t.get("transaction") or "").lower() or "buy" in str(t.get("transaction") or "").lower())
            sells = sum(1 for t in c_trades if "sale" in str(t.get("transaction") or "").lower() or "sell" in str(t.get("transaction") or "").lower())
            latest_pol = str(c_trades[0].get("politician_full_name") or c_trades[0].get("politician") or "")
            out["congress"] = {"buys": buys, "sells": sells, "latest_politician": latest_pol}
            headline_parts.append(f"Congress {buys}B/{sells}S")

        if not out:
            return None
        out["headline"] = " · ".join(headline_parts)
        return out
    finally:
        if owns:
            conn.close()


def get_cached_quiver_badges_map(
    core_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Dict[str, Any]]:
    """Single SQL query returning 0-credit smart-money badges for Portfolio & Pre-Buy rows."""
    conn, owns = _with_core_conn(core_conn)
    try:
        import json as _json

        rows = conn.execute(
            "SELECT cache_key, payload_json FROM alexandria_cache WHERE cache_key LIKE 'quiver:%'"
        ).fetchall()
        lb_map: Dict[str, Dict[str, Any]] = {}
        raw_map: Dict[str, Any] = {}
        for r in rows:
            ck = str(r[0] or "")
            try:
                raw_map[ck] = _json.loads(r[1] or "null")
            except Exception:
                continue
        if "quiver:institutions:leaderboard" in raw_map:
            lb_map = _build_leaderboard_map(raw_map["quiver:institutions:leaderboard"])

        badges: Dict[str, Dict[str, Any]] = {}

        def _ensure(sym: str) -> Dict[str, Any]:
            return badges.setdefault(
                sym,
                {
                    "congress_buys": 0,
                    "congress_sells": 0,
                    "options_sentiment": None,
                    "call_put_ratio": None,
                    "top_fund_count": 0,
                    "median_target": None,
                    "tooltip": "",
                },
            )

        for ck, data in raw_map.items():
            if ck.startswith("quiver:institutions:") and ck != "quiver:institutions:leaderboard":
                sym = ck.split(":", 2)[2].upper()
                norm = _normalize_institutions(data, leaderboard_map=lb_map)
                if norm:
                    b = _ensure(sym)
                    b["options_sentiment"] = norm.get("options_sentiment")
                    b["call_put_ratio"] = norm.get("call_put_ratio")
                    b["top_fund_count"] = sum(1 for h in norm.get("holders") or [] if h.get("top_fund_rank"))
            elif ck.startswith("quiver:targets:"):
                sym = ck.split(":", 2)[2].upper()
                norm = _normalize_targets(data)
                if norm and norm.get("median_target") is not None:
                    _ensure(sym)["median_target"] = norm["median_target"]
            elif ck.startswith("quiver:congress:") and ck != "quiver:congress:market_tape":
                sym = ck.split(":", 2)[2].upper()
                if isinstance(data, dict):
                    for t in data.get("trades") or []:
                        tx = str(t.get("transaction") or "").lower()
                        if "purchase" in tx or "buy" in tx:
                            _ensure(sym)["congress_buys"] += 1
                        elif "sale" in tx or "sell" in tx:
                            _ensure(sym)["congress_sells"] += 1

        # Add market-wide congress tape hits if per-ticker congress wasn't loaded
        tape = raw_map.get("quiver:congress:market_tape")
        if isinstance(tape, dict):
            seen_per_ticker = {
                ck.split(":", 2)[2].upper()
                for ck in raw_map
                if ck.startswith("quiver:congress:") and ck != "quiver:congress:market_tape"
            }
            for t in tape.get("trades") or []:
                if not isinstance(t, dict):
                    continue
                sym = str(t.get("ticker") or "").strip().upper()
                if not sym or sym in seen_per_ticker:
                    continue
                tx = str(t.get("transaction") or "").lower()
                if "purchase" in tx or "buy" in tx:
                    _ensure(sym)["congress_buys"] += 1
                elif "sale" in tx or "sell" in tx:
                    _ensure(sym)["congress_sells"] += 1

        for sym, b in list(badges.items()):
            tips: List[str] = []
            if b["congress_buys"] or b["congress_sells"]:
                tips.append(f"Congress: {b['congress_buys']}B / {b['congress_sells']}S")
            if b["options_sentiment"]:
                cpr = f" ({b['call_put_ratio']:.2f} C/P)" if b["call_put_ratio"] is not None else ""
                tips.append(f"13F Options: {b['options_sentiment']}{cpr}")
            if b["top_fund_count"]:
                tips.append(f"{b['top_fund_count']} Top-100 Fund(s)")
            if b["median_target"] is not None:
                tips.append(f"Quiver PT ${b['median_target']:.0f}")
            b["tooltip"] = " · ".join(tips)
            if not tips:
                badges.pop(sym, None)

        return badges
    finally:
        if owns:
            conn.close()


_SECTION_TTLS = {
    "targets": 24.0,
    "congress": 24.0,
    "institutions": 168.0,
}


def preview_book_quiver_refresh(
    alpha_conn: sqlite3.Connection,
    core_conn: Optional[sqlite3.Connection] = None,
    *,
    sections: Iterable[str] = ("targets", "institutions", "congress"),
) -> Dict[str, Any]:
    """Compute exact stale (symbol, section) refresh count & credit estimate (0 credits)."""
    held, staged, _ = _load_alpha_book_and_universe(alpha_conn)
    book_syms = sorted(held | staged)[:40]
    req_secs = [s for s in sections if s in _SECTION_TTLS]

    conn, owns = _with_core_conn(core_conn)
    try:
        by_section: Dict[str, int] = {s: 0 for s in req_secs}
        stale_symbols: List[str] = []
        calls_needed = 0
        for sym in book_syms:
            sym_stale = False
            for sec in req_secs:
                ttl = _SECTION_TTLS[sec]
                hit = read_alexandria_cache(conn, f"quiver:{sec}:{sym}", max_age_hours=ttl)
                if not hit or hit.get("stale"):
                    by_section[sec] += 1
                    calls_needed += 1
                    sym_stale = True
            if sym_stale:
                stale_symbols.append(sym)
        lb_hit = read_alexandria_cache(conn, "quiver:institutions:leaderboard", max_age_hours=168.0)
        return {
            "symbols_count": len(book_syms),
            "calls_needed": calls_needed,
            "estimated_credits": calls_needed * 5,
            "by_section": by_section,
            "stale_symbols": stale_symbols,
            "leaderboard_stale": (not lb_hit) or bool(lb_hit.get("stale")),
            "budget": get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()


def run_book_quiver_refresh(
    alpha_conn: sqlite3.Connection,
    core_conn: Optional[sqlite3.Connection] = None,
    *,
    sections: Iterable[str] = ("targets", "institutions", "congress"),
    max_credits: Optional[int] = None,
) -> Dict[str, Any]:
    """Refresh stale Quiver sections across Portfolio + Pre-Buy, respecting daily soft cap."""
    req_secs = [s for s in sections if s in _SECTION_TTLS]
    held, staged, _ = _load_alpha_book_and_universe(alpha_conn)
    book_syms = sorted(held | staged)[:40]

    conn, owns = _with_core_conn(core_conn)
    try:
        refreshed_calls = 0
        credits_spent = 0
        symbols_updated: List[str] = []
        cap_reached = False
        for sym in book_syms:
            stale_secs = []
            for sec in req_secs:
                hit = read_alexandria_cache(conn, f"quiver:{sec}:{sym}", max_age_hours=_SECTION_TTLS[sec])
                if not hit or hit.get("stale"):
                    stale_secs.append(sec)
            if not stale_secs:
                continue
            budget = get_alexandria_budget_status(conn)
            if budget["daily_remaining"] < 5 or (max_credits is not None and credits_spent + 5 > max_credits):
                cap_reached = True
                break
            res = fetch_ticker_alt_data(sym, sections=stale_secs, force=False, core_conn=conn)
            spent = int(res.get("credits_spent_now") or 0)
            if spent > 0 or not res.get("errors"):
                credits_spent += spent
                refreshed_calls += len(stale_secs) - len(res.get("errors") or {})
                symbols_updated.append(sym)
            if any("soft cap" in str(v).lower() for v in (res.get("errors") or {}).values()):
                cap_reached = True
                break

        return {
            "refreshed_calls": refreshed_calls,
            "credits_spent": credits_spent,
            "symbols_updated": symbols_updated,
            "cap_reached": cap_reached,
            "budget": get_alexandria_budget_status(conn),
        }
    finally:
        if owns:
            conn.close()
