from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import sqlite3
import statistics
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
    call_gemini_json,
    call_gemini_multimodal_json,
    call_local_loaded_json,
    get_last_llm_model_used,
)
from ...core.metis_db import (
    add_nudge_if_new,
    get_metis_config,
    has_recent_nudge_matching,
    is_in_quiet_hours,
)
from ...core.metis_telegram import (
    format_nudge_bundle_for_telegram,
    format_nudge_for_telegram,
    select_telegram_nudges,
    send_telegram_push,
)
from .insider import INSIDER_FEED_CACHE_KEY
from .schema import (
    compute_live_model_metrics,
    get_cached_company_profile,
    get_score_deltas_7d,
    get_score_history,
    get_settings,
    upsert_company_profile,
)
from .market_data import fetch_chart_series, fetch_extended_quotes, fetch_stock_catalysts
from .markets import get_markets_overview, summarize_opening_tape_for_ai
from .news import get_recent_form4_symbols, get_wsj_news, get_wsj_news_for_stock
from .playbook import format_investor_profile_for_ai, format_investor_profile_prompt_block


def _clean_tickers(val: Any, limit: int = 10) -> List[str]:
    items = _str_list(val)
    seen: set[str] = set()
    cleaned: List[str] = []
    for t in items:
        sym = re.sub(r"[^A-Z0-9.-]", "", t.upper())
        if sym and sym not in seen:
            seen.add(sym)
            cleaned.append(sym)
        if len(cleaned) >= limit:
            break
    return cleaned


def _get_cached_ai(conn: sqlite3.Connection, cache_key: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["payload_json"])
    except Exception:
        return None


def _save_cached_ai(
    conn: sqlite3.Connection,
    cache_key: str,
    payload: Dict[str, Any],
    model_used: str,
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps(payload), model_used, now_iso),
    )
    conn.commit()


def _now_et() -> datetime:
    """Return current US/Eastern timestamp using portfolio's timezone/DST helper."""
    from .portfolio import _us_eastern_tz

    now_utc = datetime.now(timezone.utc)
    return now_utc.astimezone(_us_eastern_tz(now_utc))


def _et_session_label(now_et: datetime) -> str:
    """Classify an Eastern timestamp into an equity session window."""
    if now_et.weekday() >= 5:
        return "Weekend"
    hm = (now_et.hour, now_et.minute)
    if hm < (9, 30):
        return "Premarket"
    if hm < (11, 0):
        return "Opening Hour"
    if hm < (14, 30):
        return "Midday"
    if hm < (16, 0):
        return "Power Hour"
    return "After Hours"


def _today_brief_key() -> str:
    return f"brief:{_now_et().strftime('%Y-%m-%d')}"


def _legacy_utc_brief_key() -> str:
    return f"brief:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"


def _normalize_regime(val: Any) -> str:
    regime = str(val or "Neutral").strip()
    if regime not in ("Risk-On", "Neutral", "Risk-Off"):
        return "Neutral"
    return regime


def _clean_action_calls(val: Any, limit: int = 4) -> List[Dict[str, Any]]:
    """Normalize structured action calls returned by the LLM."""
    if not isinstance(val, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in val:
        if isinstance(item, dict):
            raw_act = str(item.get("action") or "").strip().lower()
            raw_sym = item.get("symbol")
            rationale = str(item.get("rationale") or item.get("text") or "").strip()
        elif isinstance(item, str):
            raw_act = ""
            raw_sym = None
            rationale = item.strip()
        else:
            continue
        if not rationale:
            continue

        if any(k in raw_act for k in ("buy", "stage", "add", "enter")):
            action = "Buy / Stage"
        elif any(k in raw_act for k in ("trim", "sell", "stop", "reduce", "cut")):
            action = "Trim / Watch Stop"
        elif any(k in raw_act for k in ("hold", "wait", "sit", "cash", "defensive", "pass")):
            action = "Hold / Wait"
        else:
            action = "Watch"

        sym: Optional[str] = None
        if raw_sym is not None:
            cleaned_sym = re.sub(r"[^A-Z0-9.-]", "", str(raw_sym).upper())
            if cleaned_sym and cleaned_sym not in ("NONE", "NULL", "NA", "N/A"):
                sym = cleaned_sym

        out.append({"action": action, "symbol": sym, "rationale": rationale})
        if len(out) >= limit:
            break
    return out


def _normalize_brief_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure legacy cached briefs satisfy the Living Day Brief schema."""
    out = dict(payload)
    updates = out.get("updates")
    norm_updates: List[Dict[str, Any]] = []
    if isinstance(updates, list):
        for idx, upd in enumerate(updates):
            if not isinstance(upd, dict):
                continue
            u = dict(upd)
            u.setdefault("id", f"upd-{idx + 1}")
            u.setdefault("session_label", "Intraday")
            u.setdefault("generated_at", out.get("generated_at") or "")
            u["headline"] = str(u.get("headline") or "").strip()
            u["regime"] = _normalize_regime(u.get("regime"))
            u["regime_shifted"] = bool(u.get("regime_shifted", False))
            u["what_changed"] = _str_list(u.get("what_changed"), 5)
            u["action_calls"] = _clean_action_calls(u.get("action_calls"), 4)
            u["featured_tickers"] = _clean_tickers(u.get("featured_tickers"), 8)
            u.setdefault("model_used", out.get("model_used") or "")
            norm_updates.append(u)

    latest = norm_updates[-1] if norm_updates else None
    out["regime"] = _normalize_regime(out.get("regime"))
    out["action_calls"] = _clean_action_calls(out.get("action_calls"), 4)
    out["bargain_highlights"] = _str_list(out.get("bargain_highlights"), 4)
    out["updates"] = norm_updates
    out["current_headline"] = str(
        out.get("current_headline") or (latest or {}).get("headline") or out.get("headline") or ""
    ).strip()
    out["current_regime"] = _normalize_regime(
        out.get("current_regime") or (latest or {}).get("regime") or out.get("regime")
    )
    out["last_updated_at"] = str(
        out.get("last_updated_at") or (latest or {}).get("generated_at") or out.get("generated_at") or ""
    )
    return out


def get_cached_morning_brief(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    et_key = _today_brief_key()
    cached = _get_cached_ai(conn, et_key)
    if not cached:
        utc_key = _legacy_utc_brief_key()
        if utc_key != et_key:
            cached = _get_cached_ai(conn, utc_key)
    return _normalize_brief_payload(cached) if cached else None


def _round_opt(val: Any, digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        return round(float(val), digits)
    except (TypeError, ValueError):
        return None


def _to_pct_points(val: Any, digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        return round(float(val) * 100.0, digits)
    except (TypeError, ValueError):
        return None


def _build_brief_snapshot(
    now_et: datetime,
    markets_ctx: Dict[str, Any],
    tactical_ctx: Optional[Dict[str, Any]],
    portfolio_ctx: Optional[Dict[str, Any]],
    prebuy_ctx: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Capture numeric market, tactical, portfolio, and prebuy state for delta tracking."""
    indices = markets_ctx.get("us_indices") or []

    def _find_index(candidates: tuple[str, ...]) -> Optional[Dict[str, Any]]:
        for item in indices:
            sym = str(item.get("symbol") or "").upper()
            name = str(item.get("name") or "").upper()
            if any(c in sym or c in name for c in candidates):
                return item
        return None

    spx = _find_index(("SPX", "S&P 500", "^GSPC"))
    ixic = _find_index(("IXIC", "NASDAQ", "^IXIC"))
    vix = _find_index(("VIX", "^VIX"))
    us10y = _find_index(("US10Y", "10-YR", "10Y", "^TNX"))
    sent = markets_ctx.get("sentiment") or {}

    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "session_label": _et_session_label(now_et),
        "spx_chg_pct": spx.get("chg_1d_pct") if spx else None,
        "ixic_chg_pct": ixic.get("chg_1d_pct") if ixic else None,
        "vix_price": _round_opt(vix.get("price"), 2) if vix else None,
        "us10y_price": _round_opt(us10y.get("price"), 2) if us10y else None,
        "sentiment_score": sent.get("score"),
        "tactical_score": (tactical_ctx or {}).get("composite_score"),
        "tactical_regime": (tactical_ctx or {}).get("regime"),
        "portfolio_day_pnl": (portfolio_ctx or {}).get("day_pnl"),
        "portfolio_day_pnl_pct": (portfolio_ctx or {}).get("day_pnl_pct"),
        "cash_pct": (portfolio_ctx or {}).get("cash_pct"),
        "in_buy_zone_count": (prebuy_ctx or {}).get("in_buy_zone_count"),
    }


def _compute_snapshot_deltas(
    prev_snap: Optional[Dict[str, Any]],
    curr_snap: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute numeric diffs between two brief snapshots for non-null pairs."""
    if not prev_snap or not curr_snap:
        return {}
    pairs = (
        ("spx_chg_pct", "spx_delta_pp", 2),
        ("ixic_chg_pct", "ixic_delta_pp", 2),
        ("vix_price", "vix_delta", 2),
        ("us10y_price", "us10y_delta", 2),
        ("sentiment_score", "sentiment_delta", 1),
        ("tactical_score", "tactical_delta", 0),
        ("portfolio_day_pnl", "portfolio_day_pnl_delta", 2),
        ("portfolio_day_pnl_pct", "portfolio_day_pnl_pct_delta_pp", 2),
        ("in_buy_zone_count", "in_buy_zone_delta", 0),
    )
    deltas: Dict[str, Any] = {}
    for src_key, dst_key, digits in pairs:
        a = prev_snap.get(src_key)
        b = curr_snap.get(src_key)
        if a is None or b is None:
            continue
        try:
            diff = float(b) - float(a)
            deltas[dst_key] = int(round(diff)) if digits == 0 else round(diff, digits)
        except (TypeError, ValueError):
            continue
    return deltas


def _collect_brief_context(
    conn: sqlite3.Connection,
    force_refresh_live: bool = False,
) -> Dict[str, Any]:
    """Collect live markets, news, YouTube, watchlist, tactical, portfolio, and prebuy context."""
    now_et = _now_et()

    # 1. Markets & Sentiment
    markets_ctx: Dict[str, Any] = {}
    try:
        try:
            ov = get_markets_overview(force_refresh=force_refresh_live)
        except Exception:
            if not force_refresh_live:
                raise
            ov = get_markets_overview(force_refresh=False)

        def _slim(arr: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [
                {
                    "symbol": x.get("display_symbol"),
                    "name": x.get("name"),
                    "price": x.get("price"),
                    "chg_1d_pct": _to_pct_points(x.get("change_pct")),
                    "chg_1w_pct": _to_pct_points(x.get("perf_1w")),
                }
                for x in arr
            ]

        sent = ov.get("sentiment") or {}
        opening_tape_ctx = summarize_opening_tape_for_ai(ov)
        markets_ctx = {
            "opening_tape": opening_tape_ctx,
            "us_futures": _slim(ov.get("futures", [])),
            "us_indices": _slim(ov.get("indices", [])),
            "europe": _slim(ov.get("europe", [])),
            "asia": _slim(ov.get("asia", [])),
            "sentiment": {"score": sent.get("score"), "label": sent.get("sentiment")},
        }
    except Exception:
        markets_ctx = {}

    # 2. Recent Multi-Source News
    news_ctx: List[Dict[str, Any]] = []
    try:
        try:
            nf = get_wsj_news(conn=conn, force_refresh=force_refresh_live)
        except Exception:
            if not force_refresh_live:
                raise
            nf = get_wsj_news(conn=conn, force_refresh=False)
        for art in nf.get("articles", [])[:15]:
            news_ctx.append({
                "source": art.get("publisher"),
                "category": art.get("category"),
                "title": art.get("title"),
                "tickers": art.get("tickers", []),
                "published_at": art.get("published_at"),
            })
    except Exception:
        pass

    # 3. Recent Analyzed YouTube Videos
    yt_rows = conn.execute(
        "SELECT title, channel_name, stance, summary, tickers_json FROM youtube_analyses ORDER BY analyzed_at DESC LIMIT 6"
    ).fetchall()
    yt_ctx = [
        {
            "channel": r["channel_name"],
            "title": r["title"],
            "stance": r["stance"],
            "summary": r["summary"],
        }
        for r in yt_rows
    ]

    # 4. Top Watchlist Stocks & 7D Score Movers
    top_rows = conn.execute(
        """
        SELECT symbol, name, sector, price, change_pct, composite_score, signal_tier, pe_fwd, peg_fwd, rsi_14
        FROM stocks
        WHERE is_benchmark = 0 AND in_watchlist = 1 AND composite_score IS NOT NULL
        ORDER BY composite_score DESC
        LIMIT 10
        """
    ).fetchall()
    top_stocks = [dict(r) for r in top_rows]

    deltas = get_score_deltas_7d(conn)
    top_movers = sorted(deltas.items(), key=lambda kv: abs(kv[1]), reverse=True)[:8]

    # 5. 2-5D Tactical Outlook & Unstaged Bargain Setups
    tactical_ctx: Optional[Dict[str, Any]] = None
    unstaged_bargains: List[Dict[str, Any]] = []
    try:
        from .markets import get_cached_markets_state
        from .tactical import compute_tactical_horizon, scan_bargain_radar

        ov_b, frames_b = get_cached_markets_state()
        outlook_b = compute_tactical_horizon(conn, frames=frames_b, overview=ov_b)
        if outlook_b:
            tactical_ctx = {
                "composite_score": outlook_b.get("composite_score"),
                "regime": outlook_b.get("regime"),
                "horizon_bias": outlook_b.get("horizon_bias"),
                "probability_up_pct": outlook_b.get("probability_up_pct"),
                "tranche_label": outlook_b.get("tranche_label"),
                "action_posture": outlook_b.get("action_posture"),
            }
        radar_b = scan_bargain_radar(conn, tactical_outlook=outlook_b, limit=20)
        for b in radar_b.get("bargains") or []:
            if b.get("is_owned") or b.get("in_prebuy") or b.get("knife_status") == "falling_knife":
                continue
            unstaged_bargains.append(
                {
                    "symbol": b["symbol"],
                    "bargain_score": b["bargain_score"],
                    "knife_status": b["knife_status"],
                    "knife_label": b["knife_label"],
                    "recommended_tranche": b.get("recommended_tranche_label"),
                    "summary": b.get("summary"),
                }
            )
            if len(unstaged_bargains) >= 6:
                break
    except Exception:
        tactical_ctx = None
        unstaged_bargains = []

    # 6. Live Portfolio Book (pure SQLite snapshot; avoid network fetches)
    portfolio_ctx: Optional[Dict[str, Any]] = None
    try:
        from .portfolio import get_portfolio_summary

        ps = get_portfolio_summary(conn, include_extended=False)
        holdings = ps.get("holdings") or []
        total_val = float(ps.get("total_value") or 0.0)
        cash_val = float(ps.get("cash") or 0.0)
        cash_pct = round((cash_val / total_val) * 100.0, 1) if total_val > 0 else None

        movers_sorted = sorted(
            holdings,
            key=lambda h: abs(float(h.get("day_pnl") or 0.0)),
            reverse=True,
        )[:5]
        top_day_movers = [
            {
                "symbol": h.get("symbol"),
                "price": h.get("price"),
                "day_pnl": h.get("day_pnl"),
                "day_pnl_pct": _to_pct_points(h.get("day_pnl_pct")),
                "weight_pct": h.get("weight_pct"),
                "knife_label": h.get("knife_label"),
                "risk_flags": h.get("risk_flags") or [],
            }
            for h in movers_sorted
        ]

        alerts: List[Dict[str, Any]] = []
        for h in holdings:
            s_dist = h.get("stop_distance_pct")
            t_dist = h.get("target_distance_pct")
            r_flags = h.get("risk_flags") or []
            if (
                (s_dist is not None and s_dist <= 0.05)
                or (t_dist is not None and t_dist <= 0.05)
                or bool(r_flags)
            ):
                alerts.append({
                    "symbol": h.get("symbol"),
                    "price": h.get("price"),
                    "stop_loss": h.get("stop_loss"),
                    "stop_distance_pct": _to_pct_points(s_dist, 1),
                    "price_target": h.get("price_target"),
                    "target_distance_pct": _to_pct_points(t_dist, 1),
                    "knife_label": h.get("knife_label"),
                    "risk_flags": r_flags,
                })
        alerts = alerts[:6]

        portfolio_ctx = {
            "total_value": ps.get("total_value"),
            "equities_value": ps.get("equities_value"),
            "cash": ps.get("cash"),
            "cash_pct": cash_pct,
            "day_pnl": ps.get("day_pnl"),
            "day_pnl_pct": _to_pct_points(ps.get("day_pnl_pct")),
            "equities_day_pnl_pct": _to_pct_points(ps.get("equities_day_pnl_pct")),
            "total_pnl": ps.get("total_pnl"),
            "total_pnl_pct": _to_pct_points(ps.get("total_pnl_pct")),
            "weighted_score": ps.get("weighted_score"),
            "weighted_beta": ps.get("weighted_beta"),
            "holdings_count": len(holdings),
            "top_day_movers": top_day_movers,
            "stop_or_target_alerts": alerts,
        }
    except Exception:
        portfolio_ctx = None

    # 7. Live Pre-Buy Staged Queue (pure SQLite snapshot)
    prebuy_ctx: Optional[Dict[str, Any]] = None
    try:
        from .prebuy import get_prebuy_summary

        pb = get_prebuy_summary(conn, include_extended=False)
        pb_items = pb.get("items") or []
        pb_sorted = sorted(
            pb_items,
            key=lambda x: (
                0 if x.get("in_buy_zone") else 1,
                0 if x.get("near_buy_zone") else 1,
                0 if str(x.get("stage") or "").lower() == "ready" else 1,
                abs(float(x["pct_to_entry"])) if x.get("pct_to_entry") is not None else 999.0,
            ),
        )[:8]
        prebuy_ctx = {
            "total_count": pb.get("total_count", 0),
            "in_buy_zone_count": pb.get("in_buy_zone_count", 0),
            "near_buy_zone_count": pb.get("near_buy_zone_count", 0),
            "ready_count": pb.get("ready_count", 0),
            "total_planned_amount": pb.get("total_planned_amount"),
            "actionable_items": [
                {
                    "symbol": x.get("symbol"),
                    "stage": x.get("stage"),
                    "price": x.get("price"),
                    "target_entry": x.get("target_entry"),
                    "pct_to_entry": x.get("pct_to_entry"),
                    "in_buy_zone": bool(x.get("in_buy_zone")),
                    "near_buy_zone": bool(x.get("near_buy_zone")),
                    "knife_label": x.get("knife_label"),
                    "recommended_tranche_label": x.get("recommended_tranche_label"),
                    "earnings_days": x.get("earnings_days"),
                    "planned_amount": x.get("planned_amount"),
                }
                for x in pb_sorted
            ],
        }
    except Exception:
        prebuy_ctx = None

    # 8. Cached AI Pre-Buy Ranker (pure SQLite lookup)
    prebuy_ranker_ctx: Optional[Dict[str, Any]] = None
    try:
        from .prebuy import get_cached_prebuy_ranker

        cached_ranker = get_cached_prebuy_ranker(conn, include_portfolio=True)
        if not cached_ranker:
            cached_ranker = get_cached_prebuy_ranker(conn, include_portfolio=False)
        if isinstance(cached_ranker, dict) and cached_ranker.get("ranked_picks"):
            prebuy_ranker_ctx = {
                "headline": cached_ranker.get("headline"),
                "cash_plan": cached_ranker.get("cash_plan"),
                "model_used": cached_ranker.get("model_used"),
                "generated_at": cached_ranker.get("generated_at"),
                "include_portfolio": bool(cached_ranker.get("include_portfolio")),
                "top_picks": [
                    {
                        "rank": p.get("rank"),
                        "symbol": p.get("symbol"),
                        "action": p.get("action"),
                        "suggested_allocation": p.get("suggested_allocation"),
                        "risk_flag": p.get("risk_flag"),
                        "in_portfolio": bool(p.get("in_portfolio")),
                    }
                    for p in (cached_ranker.get("ranked_picks") or [])[:6]
                    if isinstance(p, dict)
                ],
            }
    except Exception:
        prebuy_ranker_ctx = None

    # 9. Cached 1-3M Macro Horizon (pure SQLite lookup)
    macro_horizon_ctx: Optional[Dict[str, Any]] = None
    try:
        from .macro_engine import get_cached_macro_horizon

        mh = get_cached_macro_horizon(conn)
        if mh:
            posture_mh = mh.get("action_posture") or {}
            macro_horizon_ctx = {
                "quadrant": mh.get("quadrant"),
                "regime_label": mh.get("regime_label"),
                "composite_score": mh.get("composite_score"),
                "drift_label": mh.get("drift_label"),
                "pillar_scores": {p["key"]: p["score"] for p in (mh.get("pillars") or [])},
                "divergences": [d.get("title") for d in (mh.get("divergences") or [])],
                "favored_sectors": posture_mh.get("favored_sectors") or [],
                "headwind_sectors": posture_mh.get("headwind_sectors") or [],
                "entry_rule": posture_mh.get("entry_rule"),
                "exit_rule": posture_mh.get("exit_rule"),
            }
    except Exception:
        macro_horizon_ctx = None

    snapshot = _build_brief_snapshot(now_et, markets_ctx, tactical_ctx, portfolio_ctx, prebuy_ctx)
    return {
        "now_et": now_et,
        "market_date_et": now_et.strftime("%Y-%m-%d"),
        "session_label": _et_session_label(now_et),
        "markets": markets_ctx,
        "headlines": news_ctx,
        "youtube_analyses": yt_ctx,
        "top_scored_stocks": top_stocks,
        "top_7d_score_movers": top_movers,
        "tactical_outlook": tactical_ctx,
        "unstaged_bargains": unstaged_bargains,
        "portfolio": portfolio_ctx,
        "prebuy": prebuy_ctx,
        "prebuy_ranker": prebuy_ranker_ctx,
        "macro_horizon": macro_horizon_ctx,
        "snapshot": snapshot,
    }


def generate_morning_brief(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    cache_key = _today_brief_key()
    if not force_refresh:
        cached = get_cached_morning_brief(conn)
        if cached:
            return cached

    api_key = "" if local_only else _require_gemini_key(conn)
    ctx = _collect_brief_context(conn, force_refresh_live=force_refresh)

    port_cash = (ctx.get("portfolio") or {}).get("cash") if isinstance(ctx.get("portfolio"), dict) else None
    investor_ctx = format_investor_profile_for_ai(conn, cash=port_cash)
    investor_block = format_investor_profile_prompt_block(conn, cash=port_cash)

    data_payload = {
        "market_date_et": ctx["market_date_et"],
        "session_label": ctx["session_label"],
        "markets": ctx["markets"],
        "tactical_outlook": ctx["tactical_outlook"],
        "portfolio": ctx["portfolio"],
        "prebuy": ctx["prebuy"],
        "prebuy_ranker": ctx.get("prebuy_ranker"),
        "macro_horizon": ctx.get("macro_horizon"),
        "investor_playbook": investor_ctx,
        "headlines": ctx["headlines"],
        "youtube_analyses": ctx["youtube_analyses"],
        "top_scored_stocks": ctx["top_scored_stocks"],
        "top_7d_score_movers": ctx["top_7d_score_movers"],
        "unstaged_bargains": ctx["unstaged_bargains"],
    }

    prompt = (
        "You are a senior macro strategist and equity portfolio manager writing the morning briefing for an institutional terminal.\n"
        "Synthesize today's global market action, 23x5 US equity futures / opening_tape regime, sentiment internals, 2-5D tactical_outlook, financial news, macro YouTube analyses, top quant-scored watchlist setups, unstaged Bargain & Capitulation setups, AND the user's live portfolio book, Pre-Buy staged entries, any cached prebuy_ranker deployment order, and personal investor_playbook.\n"
        "Respect the Opportunistic Barbell cash buffer (distinguish permanent safety cash from deployable equity cash), holding sleeves (core vs swing vs turnaround), sector cap, target beta band, and minimum buy hurdles.\n"
        "Whenever opening_tape.session is 'premarket', 'overnight', or 'afterhours', lead with live 23x5 US equity futures (ES/NQ/YM/RTY) and overnight Europe/Asia/VIX/10Y drivers to frame the expected opening posture rather than only recapping the prior cash close.\n"
        "Ground your action_calls in concrete portfolio stop/target alerts, deployable cash cushion, tactical tranche sizing, and Pre-Buy proximity — align with prebuy_ranker.top_picks / cash_plan when consistent with the live tape (or note why tape shifts override it), and explicitly recommend 'Hold / Wait' when discipline favors sitting on hands.\n\n"
        f"{investor_block}\n\n"
        f"Data Context:\n{json.dumps(data_payload, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence morning headline\n'
        '- "regime": one of "Risk-On", "Neutral", or "Risk-Off"\n'
        '- "macro_summary": 2-3 sentences tying together 23x5 US futures / opening tape, US/Europe/Asia indices, yields/VIX, sentiment, news, and macro video themes\n'
        '- "portfolio_pulse": 1-2 sentences summarizing portfolio P&L/cash posture, top risk alerts, and Pre-Buy queue readiness relative to the tactical outlook\n'
        '- "action_calls": array of 2-4 objects with keys {"action": one of "Buy / Stage"|"Trim / Watch Stop"|"Hold / Wait"|"Watch", "symbol": uppercase ticker or null, "rationale": crisp 1-sentence instruction}\n'
        '- "key_themes": array of 3-4 concise bullet strings on dominant macro or sector themes\n'
        '- "watchlist_highlights": array of 3-4 concise bullet strings calling out standout Strong Buy setups or 7D score movers from the watchlist context\n'
        '- "risks_to_watch": array of 2-3 concise bullet strings covering key near-term macro or market risks\n'
        '- "featured_tickers": array of 3-8 uppercase ticker symbols explicitly referenced\n'
        '- "bargain_highlights": array of 2-3 concise bullet strings highlighting top unstaged bargain or capitulation setups from unstaged_bargains (or empty array if none)\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=75)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    regime = _normalize_regime(parsed.get("regime"))
    headline = str(parsed.get("headline") or "Daily Market & Watchlist Brief").strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "headline": headline,
        "regime": regime,
        "macro_summary": str(parsed.get("macro_summary") or "").strip(),
        "key_themes": _str_list(parsed.get("key_themes"), 5),
        "watchlist_highlights": _str_list(parsed.get("watchlist_highlights"), 5),
        "risks_to_watch": _str_list(parsed.get("risks_to_watch"), 4),
        "featured_tickers": _clean_tickers(parsed.get("featured_tickers"), 8),
        "bargain_highlights": _str_list(parsed.get("bargain_highlights"), 4),
        "model_used": actual_model,
        "generated_at": now_iso,
        "market_date_et": ctx["market_date_et"],
        "session_label": ctx["session_label"],
        "action_calls": _clean_action_calls(parsed.get("action_calls"), 4),
        "portfolio_pulse": str(parsed.get("portfolio_pulse") or "").strip() or None,
        "baseline_snapshot": ctx["snapshot"],
        "updates": [],
        "current_headline": headline,
        "current_regime": regime,
        "last_updated_at": now_iso,
    }
    _save_cached_ai(conn, cache_key, result, actual_model)
    try:
        from .signal_backtest import record_signal_call

        for call in result["action_calls"]:
            if not isinstance(call, dict) or not call.get("symbol"):
                continue
            record_signal_call(
                conn,
                source="morning_brief",
                symbol=str(call["symbol"]),
                action=str(call.get("action") or "Watch"),
                conviction="Medium",
                lens="balanced",
                rationale=str(call.get("rationale") or "")[:240],
                signal_date=result["market_date_et"],
            )
    except Exception:
        pass
    return result


def augment_morning_brief(
    conn: sqlite3.Connection,
    local_only: bool = False,
) -> Dict[str, Any]:
    """Append an intraday check-in update to today's morning brief without overwriting baseline."""
    cached = get_cached_morning_brief(conn)
    if not cached:
        return generate_morning_brief(conn, force_refresh=True, local_only=local_only)

    api_key = "" if local_only else _require_gemini_key(conn)
    ctx = _collect_brief_context(conn, force_refresh_live=True)

    prior_updates = list(cached.get("updates") or [])
    last_snap = (
        prior_updates[-1].get("snapshot")
        if prior_updates and prior_updates[-1].get("snapshot")
        else cached.get("baseline_snapshot")
    )
    deltas_vs_baseline = _compute_snapshot_deltas(cached.get("baseline_snapshot"), ctx["snapshot"])
    deltas_vs_previous = _compute_snapshot_deltas(last_snap, ctx["snapshot"])
    previous_regime = _normalize_regime(cached.get("current_regime") or cached.get("regime"))

    prior_checkins_ctx = [
        {
            "session_label": u.get("session_label"),
            "generated_at": u.get("generated_at"),
            "headline": u.get("headline"),
            "regime": u.get("regime"),
            "what_changed": u.get("what_changed") or [],
            "action_calls": u.get("action_calls") or [],
        }
        for u in prior_updates[-3:]
    ]

    port_cash = (ctx.get("portfolio") or {}).get("cash") if isinstance(ctx.get("portfolio"), dict) else None
    investor_ctx = format_investor_profile_for_ai(conn, cash=port_cash)
    investor_block = format_investor_profile_prompt_block(conn, cash=port_cash)

    update_payload = {
        "session_label": ctx["session_label"],
        "morning_baseline": {
            "session_label": cached.get("session_label"),
            "generated_at": cached.get("generated_at"),
            "headline": cached.get("headline"),
            "regime": cached.get("regime"),
            "macro_summary": cached.get("macro_summary"),
            "action_calls": cached.get("action_calls") or [],
            "snapshot": cached.get("baseline_snapshot"),
        },
        "prior_updates": prior_checkins_ctx,
        "deltas_vs_baseline": deltas_vs_baseline,
        "deltas_vs_previous": deltas_vs_previous,
        "live_markets": ctx["markets"],
        "tactical_outlook": ctx["tactical_outlook"],
        "portfolio": ctx["portfolio"],
        "prebuy": ctx["prebuy"],
        "prebuy_ranker": ctx.get("prebuy_ranker"),
        "macro_horizon": ctx.get("macro_horizon"),
        "investor_playbook": investor_ctx,
        "unstaged_bargains": ctx["unstaged_bargains"],
        "headlines": ctx["headlines"][:12],
    }

    prompt = (
        "You are a senior equity desk strategist giving an intraday desk check-in to augment today's Morning Brief.\n"
        "Compare the live tape, tactical_outlook, portfolio P&L / stop-target risk alerts, Pre-Buy queue, cached prebuy_ranker deployment plan, investor_playbook guardrails, and latest headlines against the morning_baseline and prior_updates.\n"
        "Explain clearly how the session has evolved since the morning / last check-in and give 2-4 concrete 'What to Do Now' action_calls tied to real holdings, cash %, tactical sizing, or Pre-Buy targets (keeping aligned with prebuy_ranker or noting tape overrides). Explicitly recommend 'Hold / Wait' when discipline or Bearish Drift / Falling Knife guards say to sit on hands.\n\n"
        f"{investor_block}\n\n"
        f"Intraday Context:\n{json.dumps(update_payload, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence intraday update headline reflecting what shifted\n'
        '- "regime": current regime, one of "Risk-On", "Neutral", or "Risk-Off"\n'
        '- "what_changed": array of 2-4 concise bullets detailing key market, tactical, news, or book shifts vs. morning/last check-in\n'
        '- "action_calls": array of 2-4 objects with keys {"action": one of "Buy / Stage"|"Trim / Watch Stop"|"Hold / Wait"|"Watch", "symbol": uppercase ticker or null, "rationale": crisp 1-sentence instruction}\n'
        '- "featured_tickers": array of 2-6 uppercase ticker symbols central to this check-in\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=75)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    new_regime = _normalize_regime(parsed.get("regime"))
    new_headline = str(parsed.get("headline") or f"{ctx['session_label']} Desk Check-In").strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    new_update = {
        "id": f"upd-{len(prior_updates) + 1}-{int(datetime.now(timezone.utc).timestamp())}",
        "session_label": ctx["session_label"],
        "generated_at": now_iso,
        "headline": new_headline,
        "regime": new_regime,
        "regime_shifted": new_regime != previous_regime,
        "previous_regime": previous_regime,
        "what_changed": _str_list(parsed.get("what_changed"), 4),
        "action_calls": _clean_action_calls(parsed.get("action_calls"), 4),
        "featured_tickers": _clean_tickers(parsed.get("featured_tickers"), 6),
        "snapshot": ctx["snapshot"],
        "deltas_vs_baseline": deltas_vs_baseline,
        "model_used": actual_model,
    }

    updates = (prior_updates + [new_update])[-12:]
    updated = _normalize_brief_payload({
        **cached,
        "updates": updates,
        "current_headline": new_headline,
        "current_regime": new_regime,
        "last_updated_at": now_iso,
    })
    _save_cached_ai(conn, _today_brief_key(), updated, actual_model)
    return updated


VALID_MEMO_LENSES = ("balanced", "core_compounder", "tactical_swing", "event_catalyst", "committee")

_MEMO_LENS_INSTRUCTIONS: Dict[str, str] = {
    "balanced": (
        "Analytical Lens: Balanced Institutional — weigh valuation, multi-year fundamentals, "
        "technical setup, and catalysts equally."
    ),
    "core_compounder": (
        "Analytical Lens: Core Compounder — prioritize ROIC/margins, moat durability, balance sheet safety, "
        "multi-year FCF compounding, and mid-cycle valuation over short-term price noise."
    ),
    "tactical_swing": (
        "Analytical Lens: Tactical Swing — prioritize technical trend, SMA 50/200 stack, S/R confluence, "
        "ATR/RSI-2 extension, tight stop/target reward-to-risk, and avoiding falling knives."
    ),
    "event_catalyst": (
        "Analytical Lens: Event & Catalyst — prioritize upcoming earnings dates, EPS surprise/revision velocity, "
        "Form 4 insider clusters, SEC filing language drift, and Direct company news catalysts."
    ),
    "committee": (
        "Analytical Lens: 3-Voice Investment Committee Debate — inside the memo fields, synthesize three distinct "
        "investor personas debating this stock: (1) Quality Compounder (Buffett lens — moat, ROIC, durability), "
        "(2) Deep Value (Graham lens — margin of safety, valuation multiples, balance sheet floor), and "
        "(3) Skeptical Short-Seller (thesis breakers, accounting/margin risks, crowded positioning). "
        "Highlight the sharpest disagreement between the three voices and end with a decisive committee vote/verdict."
    ),
}


def normalize_memo_lens(lens: Optional[str]) -> str:
    clean = str(lens or "balanced").strip().lower().replace("-", "_").replace(" ", "_")
    return clean if clean in VALID_MEMO_LENSES else "balanced"


def _memo_cache_key(symbol: str, lens: str = "balanced") -> str:
    sym = symbol.strip().upper()
    eff_lens = normalize_memo_lens(lens)
    return f"memo:{sym}" if eff_lens == "balanced" else f"memo:{sym}:{eff_lens}"


def compute_signal_conflicts(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    """Deterministically grade 5 Alpha signal pillars and flag concrete conflicts (0 LLM calls)."""
    sym = symbol.strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if not row:
        raise ValueError(f"Stock {sym} not found in database.")
    s = dict(row)

    pillars: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []

    # 1. Quant Signal
    tier = str(s.get("signal_tier") or "Hold / Watch")
    comp_score = s.get("composite_score")
    if tier in ("Strong Buy", "Buy"):
        q_stance = "bullish"
    elif tier == "Avoid":
        q_stance = "bearish"
    else:
        q_stance = "neutral"
    q_detail = f"{tier} ({round(float(comp_score), 1)})" if comp_score is not None else tier
    pillars.append({"pillar": "Quant Signal", "stance": q_stance, "detail": q_detail})

    # 2. Valuation / Model PT
    upside = s.get("model_upside_pct")
    if upside is None and s.get("price") and s.get("model_base_target") and float(s["price"]) > 0:
        upside = (float(s["model_base_target"]) - float(s["price"])) / float(s["price"]) * 100.0
    if upside is not None:
        up_pct = round(float(upside), 1)
        if up_pct >= 15.0:
            v_stance = "bullish"
        elif up_pct <= -5.0:
            v_stance = "bearish"
        else:
            v_stance = "neutral"
        v_detail = f"{up_pct:+.1f}% vs Base PT"
    else:
        v_stance = "neutral"
        v_detail = "No Base PT"
    pillars.append({"pillar": "Valuation / PT", "stance": v_stance, "detail": v_detail})

    # 3. Technical / Knife Guard
    t_stance = "neutral"
    t_detail = "Mixed trend"
    rsi = s.get("rsi_14")
    price = s.get("price")
    sma50 = s.get("sma_50")
    sma200 = s.get("sma_200")
    knife_flag = False
    try:
        from .tactical import evaluate_symbol_entry_guard

        guard = evaluate_symbol_entry_guard(conn, sym)
        knife = str(guard.get("knife_status") or "").lower()
        if "falling" in knife or "avoid" in knife or "knife" in knife:
            t_stance = "bearish"
            t_detail = str(guard.get("knife_label") or "Falling knife risk")
            knife_flag = True
        elif "stabiliz" in knife or "clear" in knife:
            t_stance = "bullish"
            t_detail = str(guard.get("knife_label") or "Trend stabilized")
    except Exception:
        pass
    if not knife_flag and price and sma50 and sma200:
        p_f, s50, s200 = float(price), float(sma50), float(sma200)
        if p_f > s50 and s50 > s200:
            t_stance = "bullish"
            t_detail = "Above 50D & 200D SMA"
        elif p_f < s50 and p_f < s200:
            t_stance = "bearish"
            t_detail = "Below 50D & 200D SMA"
        elif rsi is not None:
            t_detail = f"RSI-14 {round(float(rsi), 0):.0f}"
    pillars.append({"pillar": "Technicals", "stance": t_stance, "detail": t_detail})

    # 4. Insiders & Filings
    i_stance = "neutral"
    i_detail = "No recent flags"
    try:
        ins_row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = 'insider_form4_feed'"
        ).fetchone()
        if ins_row and ins_row["payload_json"]:
            ins_data = json.loads(ins_row["payload_json"])
            txs = [t for t in (ins_data.get("transactions") or []) if str(t.get("symbol") or "").upper() == sym]
            buys = sum(1 for t in txs if "buy" in str(t.get("transaction_type") or t.get("side") or "").lower() or str(t.get("code") or "").upper() == "P")
            sells = sum(1 for t in txs if "sale" in str(t.get("transaction_type") or t.get("side") or "").lower() or str(t.get("code") or "").upper() == "S")
            if buys > sells and buys > 0:
                i_stance = "bullish"
                i_detail = f"{buys} insider buy{'s' if buys != 1 else ''}"
            elif sells >= 2 and buys == 0:
                i_stance = "bearish"
                i_detail = f"{sells} insider sales"
    except Exception:
        pass
    try:
        diff_row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (f"filing_diff_latest:{sym}",),
        ).fetchone()
        if diff_row and diff_row["payload_json"]:
            diff_data = json.loads(diff_row["payload_json"])
            if str(diff_data.get("risk_direction") or "").lower() in ("escalating", "higher", "worsening"):
                i_stance = "bearish"
                i_detail = "SEC filing risk escalating"
    except Exception:
        pass
    pillars.append({"pillar": "Insiders & Filings", "stance": i_stance, "detail": i_detail})

    # 5. Cached AI Memo Verdict (balanced baseline)
    ai_cached = get_cached_stock_memo(conn, sym, lens="balanced")
    ai_stance = "neutral"
    ai_detail = "No memo yet"
    if ai_cached:
        av = str(ai_cached.get("verdict") or "Hold / Watch")
        ai_detail = av
        if av in ("Strong Buy", "Buy"):
            ai_stance = "bullish"
        elif av == "Avoid":
            ai_stance = "bearish"
        pillars.append({"pillar": "AI Memo", "stance": ai_stance, "detail": ai_detail})

    # 6. Orthogonal FINRA Off-Exchange Short / Dark-Pool Flow (only if cached in SQLite)
    f_stance = "neutral"
    f_detail = ""
    finra_cached: Optional[Dict[str, Any]] = None
    try:
        from .finra import get_cached_finra_short_flow

        finra_cached = get_cached_finra_short_flow(conn, sym)
    except Exception:
        finra_cached = None
    if finra_cached and finra_cached.get("available") and finra_cached.get("avg_5d_pct") is not None:
        avg_5d = float(finra_cached["avg_5d_pct"])
        delta_pp = float(finra_cached.get("trend_delta_pct") or 0.0)
        f_regime = str(finra_cached.get("regime") or "")
        if f_regime == "Heavy Short Flow":
            f_stance = "bearish"
        elif f_regime == "Light / Covering":
            f_stance = "bullish"
        f_detail = f"5D short {avg_5d:.1f}% ({delta_pp:+.1f}pp)"
        pillars.append({"pillar": "Short / Dark-Pool", "stance": f_stance, "detail": f_detail})

    # 7. Cached Finnhub Street Revisions (only if cached in SQLite, zero network)
    fh_cached: Optional[Dict[str, Any]] = None
    fh_trend = "Stable"
    fh_detail = ""
    try:
        from .finnhub import get_cached_finnhub_pulse

        fh_cached = get_cached_finnhub_pulse(conn, sym)
    except Exception:
        fh_cached = None
    if fh_cached and fh_cached.get("available") and fh_cached.get("latest_buy_pct") is not None:
        buy_pct = float(fh_cached["latest_buy_pct"])
        drift_pp = float(fh_cached.get("buy_pct_drift") or 0.0)
        fh_trend = str(fh_cached.get("revision_trend") or "Stable")
        if fh_trend == "Upgrading" and buy_pct >= 60.0:
            fh_stance = "bullish"
        elif fh_trend == "Downgrading" or buy_pct < 35.0:
            fh_stance = "bearish"
        else:
            fh_stance = "neutral"
        fh_detail = f"{buy_pct:.0f}% Buy ({fh_trend}, {drift_pp:+.1f}pp)"
        pillars.append({"pillar": "Street Revisions", "stance": fh_stance, "detail": fh_detail})

    # 8. Cached ApeWisdom Retail Crowding (only if cached & surging, zero network)
    buzz_cached: Optional[Dict[str, Any]] = None
    try:
        from .retail_buzz import get_cached_retail_buzz_for_symbol

        buzz_cached = get_cached_retail_buzz_for_symbol(conn, sym)
    except Exception:
        buzz_cached = None

    # Detect concrete opposing pairs
    if v_stance == "bullish" and t_stance == "bearish":
        conflicts.append({
            "pair": "Valuation vs. Technicals",
            "severity": "high",
            "summary": f"Model sees upside ({v_detail}), but technicals warn ({t_detail}).",
        })
    if v_stance == "bearish" and t_stance == "bullish":
        conflicts.append({
            "pair": "Valuation vs. Momentum",
            "severity": "medium",
            "summary": f"Trend is constructive ({t_detail}), but price looks stretched ({v_detail}).",
        })
    if ai_cached and q_stance != "neutral" and ai_stance != "neutral" and q_stance != ai_stance:
        conflicts.append({
            "pair": "Quant vs. AI Memo",
            "severity": "high",
            "summary": f"Quant reads {q_detail} while AI Memo says {ai_detail}.",
        })
    if q_stance == "bullish" and i_stance == "bearish":
        conflicts.append({
            "pair": "Quant vs. Insiders/Filings",
            "severity": "medium",
            "summary": f"Quant reads {q_detail}, conflicting with {i_detail}.",
        })
    if q_stance == "bearish" and i_stance == "bullish":
        conflicts.append({
            "pair": "Quant vs. Insider Buying",
            "severity": "medium",
            "summary": f"Quant reads {q_detail}, but insiders are active ({i_detail}).",
        })
    if t_stance == "bullish" and i_stance == "bearish":
        conflicts.append({
            "pair": "Technicals vs. Insiders/Filings",
            "severity": "medium",
            "summary": f"Price trend is bullish ({t_detail}), yet {i_detail}.",
        })
    if q_stance == "bullish" and f_stance == "bearish":
        conflicts.append({
            "pair": "Quant vs. Short Flow",
            "severity": "medium",
            "summary": f"Quant reads {q_detail}, but FINRA off-exchange short flow is heavy ({f_detail}).",
        })
    if t_stance == "bullish" and f_stance == "bearish":
        conflicts.append({
            "pair": "Technicals vs. Short Flow",
            "severity": "medium",
            "summary": f"Price trend is constructive ({t_detail}), yet FINRA dark-pool short flow is heavy ({f_detail}).",
        })
    if q_stance == "bullish" and fh_cached and fh_cached.get("available") and fh_trend == "Downgrading":
        conflicts.append({
            "pair": "Quant vs. Street Drift",
            "severity": "medium",
            "summary": f"Quant reads {q_detail}, while Finnhub analyst consensus is downgrading ({fh_detail}).",
        })
    if buzz_cached and buzz_cached.get("trending") and isinstance(buzz_cached.get("item"), dict):
        b_item = buzz_cached["item"]
        if b_item.get("crowding_level") == "Surging Buzz":
            overbought_rsi = rsi is not None and float(rsi) >= 70.0
            heavy_short = bool(finra_cached and finra_cached.get("regime") == "Heavy Short Flow")
            if overbought_rsi or heavy_short:
                why_parts = []
                if overbought_rsi:
                    why_parts.append(f"RSI-14 {float(rsi):.0f}")
                if heavy_short:
                    why_parts.append("heavy FINRA short flow")
                conflicts.append({
                    "pair": "Retail Crowding Alert",
                    "severity": "medium",
                    "summary": (
                        f"Reddit buzz is surging (#{b_item.get('rank')}, {b_item.get('mentions')} mentions) "
                        f"alongside {' and '.join(why_parts)} — elevated crowding / squeeze volatility risk."
                    ),
                })

    bull_c = sum(1 for p in pillars if p["stance"] == "bullish")
    bear_c = sum(1 for p in pillars if p["stance"] == "bearish")
    neut_c = sum(1 for p in pillars if p["stance"] == "neutral")
    decided = bull_c + bear_c
    agreement_score = int(round(max(bull_c, bear_c) / decided * 100)) if decided else 100

    if any(c["severity"] == "high" for c in conflicts) or (bull_c >= 2 and bear_c >= 2):
        alignment = "Conflicted"
    elif conflicts or (bull_c >= 1 and bear_c >= 1):
        alignment = "Mixed"
    else:
        alignment = "Aligned"

    return {
        "symbol": sym,
        "alignment": alignment,
        "agreement_score": agreement_score,
        "bullish_count": bull_c,
        "bearish_count": bear_c,
        "neutral_count": neut_c,
        "pillars": pillars,
        "conflicts": conflicts,
    }


def get_cached_stock_memo(
    conn: sqlite3.Connection,
    symbol: str,
    lens: str = "balanced",
) -> Optional[Dict[str, Any]]:
    eff_lens = normalize_memo_lens(lens)
    cached = _get_cached_ai(conn, _memo_cache_key(symbol, eff_lens))
    if cached and "lens" not in cached:
        cached["lens"] = eff_lens
    return cached


_MEMO_IN_FLIGHT_LOCK = threading.Lock()
_MEMO_IN_FLIGHT: Dict[Tuple[str, str], Dict[str, Any]] = {}


def get_stock_memo_status(symbol: str, lens: str = "balanced") -> Dict[str, Any]:
    sym = symbol.strip().upper()
    eff_lens = normalize_memo_lens(lens)
    with _MEMO_IN_FLIGHT_LOCK:
        entry = _MEMO_IN_FLIGHT.get((sym, eff_lens))
        if entry is None:
            return {
                "symbol": sym,
                "lens": eff_lens,
                "running": False,
                "started_at": None,
                "elapsed_sec": None,
            }
        return {
            "symbol": sym,
            "lens": eff_lens,
            "running": True,
            "started_at": entry["started_at"],
            "elapsed_sec": max(0, int(time.monotonic() - entry["started_mono"])),
        }




def ask_copilot(
    conn: sqlite3.Connection,
    question: str,
    history: List[Dict[str, str]] | None = None,
    active_symbol: Optional[str] = None,
) -> Dict[str, Any]:
    q = (question or "").strip()
    if not q:
        raise ValueError("Please enter a question.")
    api_key = _require_gemini_key(conn)

    all_rows = conn.execute(
        """
        SELECT symbol, name, sector, price, change_pct, market_cap, pe_fwd, peg_fwd,
               eps_growth_fwd, revenue_fwd, yield_fwd, debt_to_fcf, rsi_14,
               sma_50, sma_200, composite_score, signal_tier, next_earnings_date
        FROM stocks
        WHERE is_benchmark = 0 AND in_watchlist = 1
        ORDER BY COALESCE(composite_score, 0) DESC, symbol ASC
        """
    ).fetchall()
    all_stocks = [dict(r) for r in all_rows]
    by_symbol = {s["symbol"]: s for s in all_stocks}

    # Find tickers explicitly mentioned in question
    mentioned_syms = [
        tok for tok in re.findall(r"\b[A-Z]{1,5}(?:-[A-Z])?\b", q.upper())
        if tok in by_symbol
    ]

    # Filter watchlist slice relevant to query keywords
    q_lower = q.lower()
    matched_pool = list(all_stocks)
    for sec in {s["sector"] for s in all_stocks if s.get("sector")}:
        if sec.lower() in q_lower or sec.lower().split()[0] in q_lower:
            sec_matches = [s for s in matched_pool if (s.get("sector") or "") == sec]
            if sec_matches:
                matched_pool = sec_matches
                break

    if "earnings" in q_lower:
        with_earn = [s for s in matched_pool if s.get("next_earnings_date")]
        if with_earn:
            matched_pool = sorted(with_earn, key=lambda s: s["next_earnings_date"])
    elif "peg" in q_lower or "value" in q_lower or "cheap" in q_lower:
        with_peg = [s for s in matched_pool if s.get("peg_fwd") is not None and s["peg_fwd"] > 0]
        if with_peg:
            matched_pool = sorted(with_peg, key=lambda s: s["peg_fwd"])
    elif "rsi" in q_lower or "oversold" in q_lower or "pullback" in q_lower:
        with_rsi = [s for s in matched_pool if s.get("rsi_14") is not None]
        if with_rsi:
            matched_pool = sorted(with_rsi, key=lambda s: s["rsi_14"])
    elif "dividend" in q_lower or "yield" in q_lower:
        with_yld = [s for s in matched_pool if s.get("yield_fwd") is not None and s["yield_fwd"] > 0]
        if with_yld:
            matched_pool = sorted(with_yld, key=lambda s: -s["yield_fwd"])
    elif "growth" in q_lower:
        with_gr = [s for s in matched_pool if s.get("eps_growth_fwd") is not None]
        if with_gr:
            matched_pool = sorted(with_gr, key=lambda s: -s["eps_growth_fwd"])

    selected_slice: List[Dict[str, Any]] = []
    seen_s: set[str] = set()
    active_ctx: Dict[str, Any] = {}
    act_sym = (active_symbol or "").strip().upper()
    if act_sym:
        act_row = conn.execute(
            """
            SELECT symbol, name, sector, industry, price, change_pct, market_cap, pe_fwd, peg_fwd,
                   price_to_cf, eps_growth_fwd, revenue_fwd, yield_fwd, debt_to_fcf, rsi_14,
                   sma_50, sma_200, composite_score, signal_tier, next_earnings_date,
                   model_bear_target, model_base_target, model_bull_target,
                   cycle_risk_level, durability_score
            FROM stocks WHERE symbol = ?
            """,
            (act_sym,),
        ).fetchone()
        if act_row:
            act_dict = dict(act_row)
            seen_s.add(act_sym)
            selected_slice.append(act_dict)
            act_memo = _get_cached_ai(conn, f"memo:{act_sym}")
            active_ctx = {
                "active_symbol": act_sym,
                "stock": act_dict,
                "cached_memo_summary": act_memo.get("executive_summary") if act_memo else None,
                "cached_memo_verdict": act_memo.get("verdict") if act_memo else None,
            }
    for sym in mentioned_syms:
        if sym not in seen_s:
            seen_s.add(sym)
            selected_slice.append(by_symbol[sym])
    for s in matched_pool:
        if s["symbol"] not in seen_s:
            seen_s.add(s["symbol"])
            selected_slice.append(s)
        if len(selected_slice) >= 25:
            break

    tier_counts: Dict[str, int] = {}
    for s in all_stocks:
        t = s.get("signal_tier") or "Unscored"
        tier_counts[t] = tier_counts.get(t, 0) + 1

    # Recent news & sentiment & YouTube context
    news_ctx: List[Dict[str, Any]] = []
    try:
        nf = get_wsj_news(conn=conn, force_refresh=False)
        for art in nf.get("articles", [])[:10]:
            news_ctx.append({
                "source": art.get("publisher"),
                "title": art.get("title"),
                "tickers": art.get("tickers", []),
            })
    except Exception:
        pass

    sentiment_ctx: Dict[str, Any] = {}
    opening_tape_ctx: Dict[str, Any] = {}
    try:
        ov = get_markets_overview(force_refresh=False)
        s = ov.get("sentiment") or {}
        sentiment_ctx = {"score": s.get("score"), "label": s.get("sentiment")}
        opening_tape_ctx = summarize_opening_tape_for_ai(ov)
    except Exception:
        pass

    ext_syms = list(dict.fromkeys(([act_sym] if act_sym else []) + mentioned_syms))[:6]
    if ext_syms:
        try:
            ext_map = fetch_extended_quotes(ext_syms, force_refresh=False) or {}
            if active_ctx and active_ctx.get("stock"):
                ext_act = ext_map.get(act_sym) or {}
                if ext_act.get("ext_price") is not None:
                    ext_pct = ext_act.get("ext_change_pct")
                    active_ctx["stock"]["ext_session"] = ext_act.get("ext_session")
                    active_ctx["stock"]["ext_price"] = ext_act.get("ext_price")
                    active_ctx["stock"]["ext_change_pct_pts"] = (
                        round(float(ext_pct) * 100.0, 2) if ext_pct is not None else None
                    )
            for idx_item in selected_slice:
                sym_i = str(idx_item.get("symbol") or "").upper()
                ext_i = ext_map.get(sym_i) or {}
                if ext_i.get("ext_price") is not None:
                    ext_pct = ext_i.get("ext_change_pct")
                    idx_item["ext_session"] = ext_i.get("ext_session")
                    idx_item["ext_price"] = ext_i.get("ext_price")
                    idx_item["ext_change_pct_pts"] = (
                        round(float(ext_pct) * 100.0, 2) if ext_pct is not None else None
                    )
        except Exception:
            pass

    yt_rows = conn.execute(
        "SELECT title, channel_name, stance, summary, tickers_json FROM youtube_analyses ORDER BY analyzed_at DESC LIMIT 4"
    ).fetchall()
    yt_ctx = [dict(r) for r in yt_rows]

    # Portfolio context (if holdings or cash exist)
    portfolio_ctx: Dict[str, Any] = {}
    try:
        from .portfolio import get_portfolio_summary
        try:
            ps = get_portfolio_summary(conn, include_extended=True)
        except Exception:
            ps = get_portfolio_summary(conn, include_extended=False)
        if ps["holdings"] or ps["cash"] > 0:
            ext_pnl_pct = ps.get("extended_pnl_pct")
            portfolio_ctx = {
                "total_value": ps["total_value"],
                "cash": ps["cash"],
                "total_pnl": ps["total_pnl"],
                "total_pnl_pct": ps["total_pnl_pct"],
                "weighted_score": ps["weighted_score"],
                "weighted_beta": ps["weighted_beta"],
                "extended_session": ps.get("extended_session"),
                "extended_pnl": ps.get("extended_pnl"),
                "extended_pnl_pct_pts": round(float(ext_pnl_pct) * 100.0, 2) if ext_pnl_pct is not None else None,
                "holdings": [
                    {
                        "symbol": h["symbol"],
                        "shares": h["shares"],
                        "avg_cost": h["avg_cost"],
                        "market_value": h["market_value"],
                        "weight_pct": h["weight_pct"],
                        "total_pnl": h["total_pnl"],
                        "composite_score": h["composite_score"],
                        "signal_tier": h["signal_tier"],
                        "next_earnings_date": h["next_earnings_date"],
                        "ext_session": h.get("ext_session"),
                        "ext_price": h.get("ext_price"),
                        "ext_change_pct_pts": (
                            round(float(h["ext_change_pct"]) * 100.0, 2)
                            if h.get("ext_change_pct") is not None
                            else None
                        ),
                        "ext_pnl": h.get("ext_pnl"),
                    }
                    for h in ps["holdings"]
                ],
            }
    except Exception:
        portfolio_ctx = {}

    hist_turns = (history or [])[-6:]
    hist_text = "\n".join(
        f"{m.get('role', 'user').upper()}: {m.get('content', '')}"
        for m in hist_turns
        if m.get("content")
    )

    investor_block = format_investor_profile_prompt_block(conn, cash=portfolio_ctx.get("cash"))

    prompt = (
        "You are Credenza Alpha AI, a sharp quantitative equity & macro research copilot.\n"
        "Answer the user's question accurately using ONLY the live database snapshot below (do not invent stock numbers not in the context).\n"
        "Keep answers concise, scannable, and data-backed.\n\n"
        f"{investor_block}\n\n"
        f"Watchlist Summary ({len(all_stocks)} stocks): {json.dumps(tier_counts)}\n"
        + (f"Currently Open Stock Detail: {json.dumps(active_ctx, default=str)}\n" if active_ctx else "")
        + f"User Portfolio: {json.dumps(portfolio_ctx, default=str)}\n"
        f"Market Sentiment: {json.dumps(sentiment_ctx)}\n"
        f"Opening Tape & 23x5 Futures: {json.dumps(opening_tape_ctx, default=str)}\n"
        f"Relevant Watchlist Equities (up to 25): {json.dumps(selected_slice, default=str)}\n"
        f"Recent Headlines: {json.dumps(news_ctx)}\n"
        f"Recent YouTube Analyses: {json.dumps(yt_ctx)}\n\n"
        + (f"Recent Conversation:\n{hist_text}\n\n" if hist_text else "")
        + f"User Question: {q}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "answer": clear, concise markdown/plain-text answer citing concrete metrics and tickers from context\n'
        '- "tickers": array of uppercase ticker symbols mentioned or recommended (max 8)\n'
        '- "follow_ups": array of 2-3 short suggested follow-up questions\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.25)
    return {
        "answer": str(parsed.get("answer") or "").strip(),
        "tickers": _clean_tickers(parsed.get("tickers"), 8),
        "follow_ups": _str_list(parsed.get("follow_ups"), 3),
        "model_used": get_last_llm_model_used() or DEFAULT_GEMINI_MODEL,
    }


NEWS_DIGEST_CACHE_KEY = "news_digest"
NEWS_PULSE_FLIP_CACHE_KEY = "news_pulse_flip_latest"


def _news_feed_signature(articles: List[Dict[str, Any]]) -> str:
    h = hashlib.sha256()
    for art in articles[:20]:
        line = f"{art.get('title') or ''}|{art.get('link') or ''}\n"
        h.update(line.encode("utf-8", errors="ignore"))
    return h.hexdigest()


def get_cached_news_digest(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    return _get_cached_ai(conn, NEWS_DIGEST_CACHE_KEY)




def _normalize_compare_symbols(symbols: List[str]) -> List[str]:
    seen: set[str] = set()
    clean: List[str] = []
    for raw in symbols:
        sym = re.sub(r"[^A-Z0-9.-]", "", str(raw).strip().upper())
        if sym and sym not in seen:
            seen.add(sym)
            clean.append(sym)
        if len(clean) >= 4:
            break
    return clean


def _compare_cache_key(symbols: List[str]) -> str:
    clean = _normalize_compare_symbols(symbols)
    return f"compare:{','.join(sorted(clean))}"




def get_cached_peer_comparison(conn: sqlite3.Connection, symbols: List[str]) -> Optional[Dict[str, Any]]:
    clean = _normalize_compare_symbols(symbols)
    if len(clean) < 2:
        return None
    cached = _get_cached_ai(conn, _compare_cache_key(clean))
    if cached:
        cached["symbols"] = clean
    return cached




LOCAL_WATCHLIST_DIGEST_CACHE_KEY = "local_watchlist_digest"
_LOCAL_WATCHLIST_TTL_SECONDS = 1800


def get_cached_local_watchlist_digest(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    cached = _get_cached_ai(conn, LOCAL_WATCHLIST_DIGEST_CACHE_KEY)
    if not isinstance(cached, dict):
        return None
    out = dict(cached)
    out["cached"] = True
    return out




def _emit_alpha_signal_nudges(
    conn: sqlite3.Connection,
    pulse_res: Dict[str, Any],
    yt_res: Dict[str, Any],
) -> List[Dict[str, Any]]:
    has_metis = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'metis_nudges'"
        ).fetchone()
        is not None
    )
    core_conn = conn
    close_core = False
    if not has_metis:
        from ...core.database import get_connection as _get_core_conn

        core_conn = _get_core_conn()
        close_core = True

    try:
        return _emit_alpha_signal_nudges_impl(conn, core_conn, pulse_res, yt_res)
    finally:
        if close_core:
            core_conn.close()




def _has_same_day_cloud_ranker(conn: sqlite3.Connection) -> bool:
    """Return True when a non-local Cloud Ranker ran earlier today (US/Eastern)."""
    from .portfolio import _us_eastern_tz
    from .prebuy import get_cached_prebuy_ranker, is_local_model_name

    cached = get_cached_prebuy_ranker(conn, include_portfolio=True)
    if not isinstance(cached, dict):
        return False
    if is_local_model_name(cached.get("model_used")):
        return False
    raw_ts = str(cached.get("generated_at") or "").strip()
    if not raw_ts:
        return False
    try:
        dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_et = dt.astimezone(_us_eastern_tz(dt))
        return dt_et.strftime("%Y-%m-%d") == _now_et().strftime("%Y-%m-%d")
    except Exception:
        return False


# Re-export cohesive submodules for backwards compatibility
from .ai_digests import (  # noqa: E402,F401
    _compute_active_signals,
    _emit_alpha_signal_nudges_impl,
    generate_local_watchlist_digest,
    generate_news_digest,
    refresh_local_news_pulse,
    run_stocks_local_intelligence_sweep,
)
from .ai_memo import (  # noqa: E402,F401
    _generate_stock_memo_impl,
    generate_peer_comparison,
    generate_stock_memo,
)
