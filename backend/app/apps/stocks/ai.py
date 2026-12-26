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
from ...core.metis_db import add_nudge_if_new, get_metis_config, is_in_quiet_hours
from ...core.metis_telegram import send_telegram_push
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


def generate_stock_memo(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
    local_only: bool = False,
    lens: str = "balanced",
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    eff_lens = normalize_memo_lens(lens)
    cache_key = _memo_cache_key(sym, eff_lens)
    if not force_refresh:
        cached = _get_cached_ai(conn, cache_key)
        if cached:
            cached.setdefault("lens", eff_lens)
            return cached

    inflight_key = (sym, eff_lens)
    existing: Optional[Dict[str, Any]] = None
    entry: Optional[Dict[str, Any]] = None
    with _MEMO_IN_FLIGHT_LOCK:
        existing = _MEMO_IN_FLIGHT.get(inflight_key)
        if existing is None:
            entry = {
                "started_at": datetime.now(timezone.utc).isoformat(),
                "started_mono": time.monotonic(),
                "event": threading.Event(),
                "result": None,
                "error": None,
            }
            _MEMO_IN_FLIGHT[inflight_key] = entry

    if existing is not None:
        existing["event"].wait(timeout=185.0)
        if existing["error"] is not None:
            raise existing["error"]
        if existing["result"] is not None:
            return dict(existing["result"])
        cached = _get_cached_ai(conn, cache_key)
        if cached:
            cached.setdefault("lens", eff_lens)
            return cached
        raise RuntimeError(f"Memo synthesis for {sym} timed out while awaiting active run.")

    assert entry is not None
    try:
        result = _generate_stock_memo_impl(
            conn,
            sym,
            eff_lens=eff_lens,
            cache_key=cache_key,
            local_only=local_only,
        )
        entry["result"] = result
        return result
    except Exception as exc:
        entry["error"] = exc
        raise
    finally:
        with _MEMO_IN_FLIGHT_LOCK:
            if _MEMO_IN_FLIGHT.get(inflight_key) is entry:
                _MEMO_IN_FLIGHT.pop(inflight_key, None)
        entry["event"].set()


def _generate_stock_memo_impl(
    conn: sqlite3.Connection,
    sym: str,
    *,
    eff_lens: str,
    cache_key: str,
    local_only: bool = False,
) -> Dict[str, Any]:
    api_key = "" if local_only else _require_gemini_key(conn)

    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if not row:
        raise ValueError(f"Stock {sym} not found in database.")
    stock = dict(row)
    stock.pop("score_breakdown_json", None)
    yahoo_sym = stock.get("yahoo_symbol") or sym

    # Peek warm in-memory catalysts cache before spawning network fetches
    cached_cat_dict: Optional[Dict[str, Any]] = None
    try:
        from .db import resolve_alpha_db_path
        from .routers import stocks as _stocks_router

        _c_key = (str(resolve_alpha_db_path()), sym)
        with _stocks_router._CATALYSTS_LOCK:
            _entry = _stocks_router._CATALYSTS_CACHE.get(_c_key)
            if _entry is not None:
                _ts, _resp = _entry
                if (datetime.now(timezone.utc) - _ts).total_seconds() < _stocks_router._CATALYSTS_TTL_SECONDS:
                    cached_cat_dict = (
                        _resp.model_dump() if hasattr(_resp, "model_dump") else dict(_resp)
                    )
    except Exception:
        cached_cat_dict = None

    # 1. Fetch news on main thread with Direct > Sector > Macro ranking
    news_items: List[Dict[str, Any]] = []
    try:
        news_items.extend(
            get_wsj_news_for_stock(
                sym,
                name=stock.get("name"),
                sector=stock.get("sector"),
                conn=conn,
                limit=6,
            )
        )
    except Exception:
        pass

    def _get_cat() -> Dict[str, Any]:
        if cached_cat_dict is not None:
            return cached_cat_dict
        return fetch_stock_catalysts(yahoo_sym) or {}

    def _get_chart() -> Dict[str, Any]:
        return fetch_chart_series(yahoo_sym, period="1Y") or {}

    def _get_mkt() -> Dict[str, Any]:
        return get_markets_overview(force_refresh=False)

    def _get_ext() -> Dict[str, Any]:
        return fetch_extended_quotes([yahoo_sym], force_refresh=False) or {}

    with ThreadPoolExecutor(max_workers=4) as pool:
        fut_cat = pool.submit(_get_cat)
        fut_chart = pool.submit(_get_chart)
        fut_mkt = pool.submit(_get_mkt)
        fut_ext = pool.submit(_get_ext)
        try:
            cat = fut_cat.result()
        except Exception:
            cat = {}
        try:
            chart_res = fut_chart.result()
        except Exception:
            chart_res = {}
        try:
            ov_mkt = fut_mkt.result()
        except Exception:
            ov_mkt = {}
        try:
            ext_quotes = fut_ext.result()
        except Exception:
            ext_quotes = {}

    analyst_targets: Optional[Dict[str, Any]] = cat.get("analyst_targets")
    next_earnings_date: Optional[str] = cat.get("next_earnings_date") or stock.get("next_earnings_date")
    earnings_history: List[Dict[str, Any]] = (cat.get("earnings_history") or [])[:6]
    financials_annual: List[Dict[str, Any]] = (cat.get("financials_annual") or [])[:4]
    financials_quarterly: List[Dict[str, Any]] = (cat.get("financials_quarterly") or [])[:4]
    company_profile_ctx: Optional[Dict[str, Any]] = None
    live_prof = cat.get("company_profile")
    if live_prof:
        upsert_company_profile(conn, sym, live_prof, commit=True)
    raw_prof = live_prof or get_cached_company_profile(conn, sym) or {}
    if raw_prof:
        company_profile_ctx = {
            k: raw_prof.get(k)
            for k in (
                "industry",
                "gross_margin",
                "operating_margin",
                "profit_margin",
                "roe",
                "roa",
                "total_revenue",
                "free_cashflow",
                "ev_to_ebitda",
                "price_to_book",
                "institutional_pct",
            )
            if raw_prof.get(k) is not None
        }
    for n in cat.get("news", [])[:5]:
        news_items.append({"publisher": n.get("publisher"), "title": n.get("title")})

    # 2. Sector Peers & Medians (relative valuation context)
    sector_peers_ctx: Dict[str, Any] = {}
    sector_name = str(stock.get("sector") or "").strip()
    if sector_name:
        try:
            peer_rows = conn.execute(
                """
                SELECT symbol, composite_score, pe_fwd, peg_fwd, eps_growth_fwd, yield_fwd
                FROM stocks
                WHERE is_benchmark = 0
                  AND symbol != ?
                  AND LOWER(COALESCE(sector, '')) = LOWER(?)
                ORDER BY COALESCE(composite_score, -1) DESC, symbol ASC
                """,
                (sym, sector_name),
            ).fetchall()
            peers = [dict(r) for r in peer_rows]
            if peers:
                def _med(field: str) -> Optional[float]:
                    vals = [float(p[field]) for p in peers if p.get(field) is not None]
                    return round(statistics.median(vals), 3) if vals else None

                sector_peers_ctx = {
                    "sector": sector_name,
                    "peer_count": len(peers),
                    "top_peers": peers[:3],
                    "sector_medians": {
                        "composite_score": _med("composite_score"),
                        "pe_fwd": _med("pe_fwd"),
                        "peg_fwd": _med("peg_fwd"),
                        "eps_growth_fwd": _med("eps_growth_fwd"),
                    },
                }
        except Exception:
            sector_peers_ctx = {}

    # 3. Cached Insider Form 4 Activity
    insider_ctx: Dict[str, Any] = {
        "has_recent_form4": sym in get_recent_form4_symbols(),
        "recent_transactions": [],
    }
    try:
        cached_insider = _get_cached_ai(conn, INSIDER_FEED_CACHE_KEY)
        if cached_insider and isinstance(cached_insider.get("transactions"), list):
            sym_txs = [
                {
                    "insider_name": tx.get("insider_name"),
                    "insider_title": tx.get("insider_title"),
                    "action": tx.get("action"),
                    "transaction_date": tx.get("transaction_date"),
                    "value": tx.get("value"),
                }
                for tx in cached_insider["transactions"]
                if str(tx.get("symbol") or "").upper() == sym
            ]
            insider_ctx["recent_transactions"] = sym_txs[:6]
    except Exception:
        pass

    # 4. Personal Context (Notes, Portfolio Position & Pre-Buy Plan)
    personal_ctx: Dict[str, Any] = {}
    if (stock.get("notes") or "").strip():
        personal_ctx["personal_notes"] = stock.get("notes").strip()
    try:
        h_row = conn.execute(
            "SELECT shares, avg_cost, notes, COALESCE(sleeve, 'core') AS sleeve FROM portfolio_holdings WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if h_row:
            personal_ctx["portfolio_position"] = {
                "shares": float(h_row["shares"]),
                "avg_cost": float(h_row["avg_cost"]),
                "sleeve": h_row["sleeve"],
                "notes": h_row["notes"] or "",
            }
    except Exception:
        pass
    try:
        pb_row = conn.execute(
            "SELECT stage, COALESCE(sleeve, 'core') AS sleeve, target_entry, stop_loss, price_target, planned_amount, notes FROM prebuy_items WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if pb_row:
            personal_ctx["prebuy_plan"] = {
                "stage": pb_row["stage"],
                "sleeve": pb_row["sleeve"],
                "target_entry": pb_row["target_entry"],
                "stop_loss": pb_row["stop_loss"],
                "price_target": pb_row["price_target"],
                "planned_amount": pb_row["planned_amount"],
                "notes": pb_row["notes"] or "",
            }
    except Exception:
        pass

    # 5. Score Momentum, Technical Levels & Market Regime
    score_trend_ctx: Dict[str, Any] = {
        "score_delta_7d": get_score_deltas_7d(conn).get(sym),
        "score_history_recent": get_score_history(conn, sym)[-10:],
    }
    technical_levels_ctx: Dict[str, Any] = {}
    try:
        t_ov = chart_res.get("technical_overview") or {}
        if t_ov:
            sr_list = t_ov.get("support_resistance") or []
            supports = [
                {k: r.get(k) for k in ("level", "distance_pct", "touches", "strength", "confluence")}
                for r in sr_list
                if r.get("type") == "Support"
            ][:2]
            resistances = [
                {k: r.get(k) for k in ("level", "distance_pct", "touches", "strength", "confluence")}
                for r in sr_list
                if r.get("type") == "Resistance"
            ][:2]
            technical_levels_ctx = {
                "overall_signal": t_ov.get("overall_signal"),
                "ma_trend": t_ov.get("ma_trend"),
                "ma_stack": t_ov.get("ma_stack"),
                "atr_14": t_ov.get("atr_14"),
                "atr_pct": t_ov.get("atr_pct"),
                "ext_from_sma50_pct": t_ov.get("ext_from_sma50_pct"),
                "ext_from_sma50_atr": t_ov.get("ext_from_sma50_atr"),
                "room_to_run_rr": t_ov.get("room_to_run_rr"),
                "moving_averages": t_ov.get("moving_averages"),
                "key_supports": supports,
                "key_resistances": resistances,
            }
    except Exception:
        technical_levels_ctx = {}

    market_sentiment_ctx: Dict[str, Any] = {}
    opening_tape_ctx: Dict[str, Any] = {}
    try:
        sent = ov_mkt.get("sentiment") or {}
        if sent:
            market_sentiment_ctx = {"score": sent.get("score"), "label": sent.get("sentiment")}
        opening_tape_ctx = summarize_opening_tape_for_ai(ov_mkt)
    except Exception:
        pass

    extended_quote_ctx: Dict[str, Any] = {}
    try:
        ext_raw = ext_quotes.get(yahoo_sym) or ext_quotes.get(sym) or {}
        if ext_raw.get("ext_price") is not None:
            ext_chg_pct = ext_raw.get("ext_change_pct")
            extended_quote_ctx = {
                "market_state": ext_raw.get("market_state"),
                "ext_session": ext_raw.get("ext_session"),
                "ext_price": ext_raw.get("ext_price"),
                "ext_change": ext_raw.get("ext_change"),
                "ext_change_pct_pts": round(float(ext_chg_pct) * 100.0, 2) if ext_chg_pct is not None else None,
            }
    except Exception:
        extended_quote_ctx = {}

    # Pull YouTube analyses mentioning this ticker
    yt_rows = conn.execute(
        "SELECT title, channel_name, stance, summary, tickers_json FROM youtube_analyses ORDER BY analyzed_at DESC LIMIT 20"
    ).fetchall()
    yt_mentions = []
    for r in yt_rows:
        try:
            tlist = json.loads(r["tickers_json"] or "[]")
        except Exception:
            tlist = []
        if sym in tlist:
            yt_mentions.append({
                "channel": r["channel_name"],
                "title": r["title"],
                "stance": r["stance"],
                "summary": r["summary"],
            })

    latest_filing_brief = _get_cached_ai(conn, f"filing_brief_latest:{sym}")
    latest_call_brief = _get_cached_ai(conn, f"call_brief:{sym}")
    latest_filing_diff = _get_cached_ai(conn, f"filing_diff_latest:{sym}")

    durability_ctx: Dict[str, Any] = {}
    try:
        from .durability import get_stock_durability

        dur = get_stock_durability(conn, sym, force_refresh=False)
        cy = dict(dur.get("cycle_valuation") or {})
        cy.pop("history", None)
        durability_ctx = {
            "durability_score": dur.get("durability_score"),
            "cycle_risk_level": dur.get("cycle_risk_level"),
            "watchout_flags": [f.get("label") for f in (dur.get("watchout_flags") or [])],
            "summary_notes": dur.get("summary_notes"),
            "consensus": dur.get("consensus"),
            "cycle_valuation": cy,
            "balance_sheet": dur.get("balance_sheet"),
            "ecosystem_capex": dur.get("ecosystem_capex"),
            "price_target": dur.get("price_target"),
        }
    except Exception:
        durability_ctx = {}

    investor_block = format_investor_profile_prompt_block(conn)
    investor_ctx = format_investor_profile_for_ai(conn)
    signal_conflicts = compute_signal_conflicts(conn, sym)
    lens_instruction = _MEMO_LENS_INSTRUCTIONS.get(eff_lens, _MEMO_LENS_INSTRUCTIONS["balanced"])

    finra_short_ctx: Optional[Dict[str, Any]] = None
    try:
        from .finra import get_cached_finra_short_flow

        fc = get_cached_finra_short_flow(conn, sym)
        if fc and fc.get("available"):
            finra_short_ctx = {
                "latest_date": fc.get("latest_date"),
                "latest_short_ratio_pct": fc.get("latest_short_ratio_pct"),
                "avg_5d_pct": fc.get("avg_5d_pct"),
                "avg_20d_pct": fc.get("avg_20d_pct"),
                "trend_delta_pct": fc.get("trend_delta_pct"),
                "regime": fc.get("regime"),
                "summary": fc.get("summary"),
            }
    except Exception:
        finra_short_ctx = None

    finnhub_ctx: Optional[Dict[str, Any]] = None
    try:
        from .finnhub import get_cached_finnhub_pulse

        fhc = get_cached_finnhub_pulse(conn, sym)
        if fhc and fhc.get("available"):
            finnhub_ctx = {
                "latest_buy_pct": fhc.get("latest_buy_pct"),
                "buy_pct_drift": fhc.get("buy_pct_drift"),
                "revision_trend": fhc.get("revision_trend"),
                "avg_3m_mspr": fhc.get("avg_3m_mspr"),
                "insider_stance": fhc.get("insider_stance"),
                "summary": fhc.get("summary"),
            }
    except Exception:
        finnhub_ctx = None

    retail_buzz_ctx: Optional[Dict[str, Any]] = None
    try:
        from .retail_buzz import get_cached_retail_buzz_for_symbol

        rbc = get_cached_retail_buzz_for_symbol(conn, sym)
        if rbc and rbc.get("trending") and isinstance(rbc.get("item"), dict):
            bi = rbc["item"]
            retail_buzz_ctx = {
                "rank": bi.get("rank"),
                "mentions": bi.get("mentions"),
                "mention_ratio_24h": bi.get("mention_ratio_24h"),
                "crowding_level": bi.get("crowding_level"),
                "summary": rbc.get("summary"),
            }
    except Exception:
        retail_buzz_ctx = None

    memo_context = {
        "fundamentals_and_scores": stock,
        "signal_conflicts": signal_conflicts,
        **({"finra_short_flow": finra_short_ctx} if finra_short_ctx else {}),
        **({"finnhub_pulse": finnhub_ctx} if finnhub_ctx else {}),
        **({"retail_buzz": retail_buzz_ctx} if retail_buzz_ctx else {}),
        "company_profile_and_margins": company_profile_ctx,
        "financials_annual": financials_annual,
        "financials_quarterly": financials_quarterly,
        "next_earnings_date": next_earnings_date,
        "earnings_history": earnings_history,
        "sector_peers_context": sector_peers_ctx,
        "insider_activity": insider_ctx,
        "personal_context": personal_ctx,
        "investor_playbook": investor_ctx,
        "score_trend": score_trend_ctx,
        "technical_levels": technical_levels_ctx,
        "market_sentiment": market_sentiment_ctx,
        "opening_tape": opening_tape_ctx,
        **({"extended_hours_quote": extended_quote_ctx} if extended_quote_ctx else {}),
        "analyst_targets": analyst_targets,
        "recent_news": news_items[:8],
        "youtube_mentions": yt_mentions[:3],
        "latest_sec_filing_brief": latest_filing_brief,
        "latest_earnings_call_brief": latest_call_brief,
        "latest_sec_filing_diff": latest_filing_diff,
        "durability_and_cycle_signals": durability_ctx,
    }

    prompt = (
        f"You are an institutional equity research analyst writing a focused Investment Memo for {sym}.\n"
        f"{lens_instruction}\n"
        "Base your analysis strictly on the quantitative fundamentals, 4-pillar scores, signal_conflicts, financial trajectory & margins, EPS surprise history, sector peer medians, insider Form 4 filings, personal notes/trade plan/sleeve, personal investor_playbook hurdles, technical momentum, market sentiment, analyst targets, news, video commentary, durability/cycle-risk signals, and any SEC filing diffs below.\n"
        "Explicitly evaluate multi-year/quarterly revenue, margin & FCF trajectory, consensus deceleration (0Y vs +1Y), estimate revision velocity, peak-margin vs mid-cycle P/E distortion, inventory/receivables trends, ecosystem customer capex trends, YoY filing language drift if available, our proprietary cycle-adjusted Bear/Base/Bull price_target (and how its dynamic anchor weighting compares vs Wall Street analyst_targets, including whether upside/R:R clears the user's minimum buy hurdles), relative valuation vs sector_peers_context, insider signals, and any user personal_context. Factor score_trend and market_sentiment into entry_timing.\n"
        "Important news hygiene: prefer Direct company news over Sector/Macro headlines, and NEVER cite any news item marked date_unknown=true as a near-term catalyst.\n\n"
        f"{investor_block}\n\n"
        f"Stock Data:\n{json.dumps(memo_context, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "verdict": one of "Strong Buy", "Buy", "Hold / Watch", or "Avoid"\n'
        '- "conviction": one of "High", "Medium", or "Low"\n'
        '- "executive_summary": 2-3 sentence synthesis covering valuation vs peers, growth/margin trajectory, balance sheet, and current setup\n'
        '- "bull_case": array of 3-4 specific bullet strings citing metrics, financials, insider buys, or catalysts\n'
        '- "bear_case": array of 2-3 specific bullet strings citing valuation, margin/FCF, balance-sheet, insider sales, or macro risks\n'
        '- "catalyst_watch": array of 2-3 near-term catalysts (earnings dates, EPS beat streak, Form 4s, headlines, price targets, macro drivers)\n'
        '- "entry_timing": 1-2 sentences evaluating current technical entry (RSI-14, distance from 52W high, SMA 50/200 slopes/stack, key S/R levels & confluence, ATR, extension from 50D SMA, score_trend, market_sentiment, opening_tape 23x5 futures backdrop, any extended_hours_quote move as tactical timing context without overriding fundamental valuation/verdict, and Pre-Buy entry/stop levels if provided)\n'
        '- "conflict_reconciliation": 1-2 concise sentences resolving any opposing signals listed in signal_conflicts (state which pillar carries more weight under the active lens, or note "Signals are broadly aligned." if none)\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.2)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    verdict = str(parsed.get("verdict") or stock.get("signal_tier") or "Hold / Watch").strip()
    if verdict not in ("Strong Buy", "Buy", "Hold / Watch", "Avoid"):
        verdict = stock.get("signal_tier") or "Hold / Watch"
    conviction = str(parsed.get("conviction") or "Medium").strip().title()
    if conviction not in ("High", "Medium", "Low"):
        conviction = "Medium"

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "symbol": sym,
        "verdict": verdict,
        "conviction": conviction,
        "lens": eff_lens,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "bull_case": _str_list(parsed.get("bull_case"), 5),
        "bear_case": _str_list(parsed.get("bear_case"), 4),
        "catalyst_watch": _str_list(parsed.get("catalyst_watch"), 4),
        "entry_timing": str(parsed.get("entry_timing") or "").strip(),
        "conflict_reconciliation": str(parsed.get("conflict_reconciliation") or "").strip(),
        "signal_conflicts": signal_conflicts,
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai(conn, cache_key, result, actual_model)
    try:
        from .signal_backtest import record_signal_call

        record_signal_call(
            conn,
            source="stock_memo",
            symbol=sym,
            action=verdict,
            conviction=conviction,
            lens=eff_lens,
            entry_price=stock.get("price"),
            stop_loss=personal_ctx.get("stop_loss"),
            target_price=stock.get("model_base_target"),
            rationale=result["executive_summary"][:240],
        )
    except Exception:
        pass
    return result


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


def generate_news_digest(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
    refresh_feed: bool = False,
) -> Dict[str, Any]:
    if not force_refresh:
        cached = _get_cached_ai(conn, NEWS_DIGEST_CACHE_KEY)
        if cached:
            return cached

    prev_cached = _get_cached_ai(conn, NEWS_DIGEST_CACHE_KEY)
    prev_tone = (
        str(prev_cached.get("tone") or "").strip().title()
        if isinstance(prev_cached, dict) and prev_cached.get("tone")
        else None
    )

    api_key = "" if local_only else _require_gemini_key(conn)
    feed = get_wsj_news(conn=conn, force_refresh=refresh_feed)
    articles = feed.get("articles", [])[:30]
    if not articles:
        raise ValueError("No news articles available to summarize.")

    sig = _news_feed_signature(articles)
    digest_input = [
        {
            "source": a.get("publisher"),
            "category": a.get("category"),
            "title": a.get("title"),
            "summary": (a.get("summary") or "")[:200],
            "tickers": a.get("tickers", []),
        }
        for a in articles
    ]

    prompt = (
        "You are a financial news editor and macro strategist writing a crisp News Pulse across WSJ, Seeking Alpha, CNBC, MarketWatch, FT, Fed, and SEC EDGAR feeds.\n"
        f"Headlines & Summaries:\n{json.dumps(digest_input)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "tone": one of "Bullish", "Mixed", or "Bearish" reflecting overall news sentiment\n'
        '- "summary": concise 2-sentence overview of the dominant market narrative across sources\n'
        '- "top_stories": array of 3-4 crisp bullet strings summarizing the biggest developing macro/market stories\n'
        '- "catalyst_highlights": array of 2-3 crisp bullet strings calling out notable individual stock or SEC filing catalysts\n'
        '- "tickers": array of up to 8 uppercase ticker symbols featured or impacted\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=75)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    tone = str(parsed.get("tone") or "Mixed").strip().title()
    if tone not in ("Bullish", "Mixed", "Bearish"):
        tone = "Mixed"

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "tone": tone,
        "previous_tone": prev_tone,
        "summary": str(parsed.get("summary") or "").strip(),
        "top_stories": _str_list(parsed.get("top_stories"), 4),
        "catalyst_highlights": _str_list(parsed.get("catalyst_highlights"), 4),
        "tickers": _clean_tickers(parsed.get("tickers"), 8),
        "feed_signature": sig,
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai(conn, NEWS_DIGEST_CACHE_KEY, result, actual_model)

    if prev_tone and prev_tone != tone:
        _save_cached_ai(
            conn,
            NEWS_PULSE_FLIP_CACHE_KEY,
            {
                "previous_tone": prev_tone,
                "tone": tone,
                "summary": result["summary"],
                "tickers": result["tickers"],
                "flipped_at": now_iso,
            },
            actual_model,
        )
    return result


def refresh_local_news_pulse(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    min_refresh_age_sec: int = 1500,
) -> Dict[str, Any]:
    """Refresh market RSS feeds and regenerate AI News Pulse locally when headlines change or cache ages out."""
    feed = get_wsj_news(conn=conn, force_refresh=True)
    cached = _get_cached_ai(conn, NEWS_DIGEST_CACHE_KEY)
    articles = feed.get("articles") or []
    prev_tone = (
        str(cached.get("tone") or "").strip().title()
        if isinstance(cached, dict) and cached.get("tone")
        else None
    )

    if not articles:
        return {
            "refreshed": False,
            "skipped_reason": "no_articles",
            "digest": cached,
            "tone_flipped": False,
            "previous_tone": prev_tone,
            "tone": prev_tone,
        }

    sig = _news_feed_signature(articles[:30])
    if not force and isinstance(cached, dict) and cached.get("feed_signature") == sig:
        gen_raw = cached.get("generated_at")
        if gen_raw:
            try:
                gen_dt = datetime.fromisoformat(str(gen_raw).replace("Z", "+00:00"))
                if gen_dt.tzinfo is None:
                    gen_dt = gen_dt.replace(tzinfo=timezone.utc)
                if (datetime.now(timezone.utc) - gen_dt).total_seconds() < min_refresh_age_sec:
                    return {
                        "refreshed": False,
                        "skipped_reason": "unchanged_headlines",
                        "digest": cached,
                        "tone_flipped": False,
                        "previous_tone": prev_tone,
                        "tone": prev_tone,
                    }
            except Exception:
                pass

    digest = generate_news_digest(conn, force_refresh=True, local_only=True, refresh_feed=False)
    new_tone = digest.get("tone")
    tone_flipped = bool(prev_tone and new_tone and prev_tone != new_tone)
    return {
        "refreshed": True,
        "digest": digest,
        "previous_tone": prev_tone,
        "tone": new_tone,
        "tone_flipped": tone_flipped,
    }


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


def _compute_active_signals(stock: Dict[str, Any]) -> List[str]:
    signals: List[str] = []
    price = stock.get("price")
    change_pct = stock.get("change_pct")
    rel_vol = stock.get("rel_volume")
    short_int = stock.get("short_interest")
    peg_fwd = stock.get("peg_fwd")
    eps_gr = stock.get("eps_growth_fwd")
    w52_high = stock.get("week52_high")
    w52_low = stock.get("week52_low")
    rsi = stock.get("rsi_14")
    rs_3m = stock.get("rs_vs_spy_3m")
    sma50 = stock.get("sma_50")
    sma200 = stock.get("sma_200")
    macd = stock.get("macd")
    macd_sig = stock.get("macd_signal")
    macd_hist = stock.get("macd_hist")
    cash = stock.get("total_cash")
    mcap = stock.get("market_cap")
    debt_fcf = stock.get("debt_to_fcf")
    eps_est = stock.get("eps_estimate")
    eps_act = stock.get("eps_actual")

    if short_int is not None and short_int >= 0.10 and ((change_pct or 0) > 0 or (rel_vol or 0) >= 1.3):
        signals.append(f"SHORT SQZ ({short_int * 100:.1f}% short interest)")
    if stock.get("bb_squeeze") == 1:
        signals.append("BB SQUEEZE (tight volatility coil)")
    if stock.get("has_recent_form4"):
        signals.append("FORM 4 (recent SEC insider filing)")
    if peg_fwd is not None and 0 < peg_fwd < 0.8 and eps_gr is not None and eps_gr >= 0.15:
        signals.append(f"DEEP GARP (PEG {peg_fwd:.2f}, EPS gr {eps_gr * 100:.1f}%)")
    if price is not None and w52_high is not None and w52_high > 0 and price >= w52_high * 0.98:
        signals.append("52W HIGH (within 2% of 52W high)")
    if price is not None and w52_low is not None and w52_low > 0 and price <= w52_low * 1.03:
        signals.append("52W LOW (within 3% of 52W low)")
    if rsi is not None and rsi < 30:
        signals.append(f"OVERSOLD (RSI {rsi:.1f})")
    if rel_vol is not None and rel_vol >= 1.5:
        direction = "accumulation up day" if (change_pct or 0) >= 0 else "distribution down day"
        signals.append(f"VOL {rel_vol:.1f}x ({direction})")
    if rs_3m is not None and rs_3m >= 0.05:
        signals.append(f"RS +{rs_3m * 100:.0f}% vs SPY (3M)")
    if sma50 is not None and sma200 is not None and sma200 > 0:
        if sma200 < sma50 <= sma200 * 1.05:
            signals.append("GOLDEN X (50D SMA just above 200D SMA)")
        elif sma200 * 0.95 <= sma50 < sma200:
            signals.append("DEATH X (50D SMA just below 200D SMA)")
    if macd is not None and macd_sig is not None and macd_hist is not None and macd > macd_sig and macd_hist > 0 and (rsi if rsi is not None else 50) < 65:
        signals.append("MACD + (bullish crossover)")
    if cash is not None and mcap is not None and mcap > 0 and (cash / mcap) >= 0.15 and (debt_fcf is None or debt_fcf < 2.0):
        signals.append(f"CASH RICH ({(cash / mcap) * 100:.0f}% of mcap)")
    if eps_est is not None and eps_act is not None and eps_est > 0 and eps_act >= eps_est * 1.05:
        signals.append(f"EPS BEAT (+{((eps_act - eps_est) / eps_est) * 100:.1f}%)")
    return signals


def get_cached_peer_comparison(conn: sqlite3.Connection, symbols: List[str]) -> Optional[Dict[str, Any]]:
    clean = _normalize_compare_symbols(symbols)
    if len(clean) < 2:
        return None
    cached = _get_cached_ai(conn, _compare_cache_key(clean))
    if cached:
        cached["symbols"] = clean
    return cached


def generate_peer_comparison(
    conn: sqlite3.Connection,
    symbols: List[str],
    force_refresh: bool = False,
) -> Dict[str, Any]:
    clean = _normalize_compare_symbols(symbols)
    if len(clean) < 2:
        raise ValueError("Select at least 2 stocks to run Gemini peer comparison.")

    cache_key = _compare_cache_key(clean)
    if not force_refresh:
        cached = _get_cached_ai(conn, cache_key)
        if cached:
            cached["symbols"] = clean
            return cached

    api_key = _require_gemini_key(conn)

    from .screener import lookup_ticker

    deltas = get_score_deltas_7d(conn)
    form4_syms = get_recent_form4_symbols()

    holdings_rows = conn.execute(
        "SELECT symbol, shares, avg_cost FROM portfolio_holdings"
    ).fetchall()
    owned_map = {
        str(r["symbol"]).upper(): {"shares": r["shares"], "avg_cost": r["avg_cost"]}
        for r in holdings_rows
    }

    peers_ctx: List[Dict[str, Any]] = []
    for sym in clean:
        row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
        if row:
            stock = dict(row)
        else:
            looked = lookup_ticker(conn, sym)
            if not looked:
                continue
            stock = dict(looked)

        stock.pop("score_breakdown_json", None)
        stock.pop("score_breakdown", None)
        vol = stock.get("volume")
        avg_vol = stock.get("avg_vol")
        if vol is not None and avg_vol is not None and float(avg_vol) > 0:
            stock["rel_volume"] = round(float(vol) / float(avg_vol), 2)
        stock["score_delta_7d"] = deltas.get(sym)
        stock["has_recent_form4"] = sym in form4_syms
        stock["active_signals"] = _compute_active_signals(stock)
        live_up, live_rr = compute_live_model_metrics(
            stock.get("price"), stock.get("model_bear_target"), stock.get("model_base_target")
        )
        if live_up is not None:
            stock["model_upside_pct"] = live_up
            stock["model_asymmetry_rr"] = live_rr
        elif live_rr is not None:
            stock["model_asymmetry_rr"] = live_rr
        if sym in owned_map:
            stock["user_owned_position"] = owned_map[sym]
        peers_ctx.append(stock)

    if len(peers_ctx) < 2:
        raise ValueError("Could not load at least 2 valid equities to compare.")

    prompt = (
        f"You are an institutional equity research strategist comparing {', '.join(clean)} side-by-side.\n"
        "Compare their valuation, cycle-adjusted Model Price Targets (model_base_target, model_upside_pct, model_asymmetry_rr, cycle_risk_level, durability_score), forward growth, balance-sheet quality, 4-pillar quant scores, active watchlist signals, technical setups, and whether the user already owns any of them.\n"
        "Cite exact numbers and active signals from the JSON context below; do not invent data.\n\n"
        f"Peer Comparison Data:\n{json.dumps(peers_ctx, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        f'- "top_pick": uppercase ticker symbol from {json.dumps(clean)} representing the strongest overall risk-adjusted setup right now\n'
        '- "headline": crisp 1-sentence comparison verdict headline\n'
        '- "executive_summary": 2-3 sentences synthesizing which peer leads on value/GARP, growth, balance sheet, and technical timing\n'
        '- "peer_verdicts": array with one object per compared ticker: {"symbol": "<TICKER>", "role": "2-4 word archetype e.g. Top GARP Leader or Income Anchor or Overextended Momentum", "takeaway": "1-2 concise sentences summarizing bull/bear case and active signals"}\n'
        '- "key_differentiators": array of 3-4 concise bullets highlighting decisive metric or signal gaps between peers\n'
        '- "risks_and_tradeoffs": array of 2-3 concise bullets noting key valuation, balance sheet, earnings, or technical risks across the group\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.2)

    raw_top = str(parsed.get("top_pick") or "").strip().upper()
    if raw_top not in clean:
        best_peer = max(peers_ctx, key=lambda s: float(s.get("composite_score") or -1))
        raw_top = str(best_peer.get("symbol") or clean[0]).upper()

    parsed_verdicts = parsed.get("peer_verdicts")
    verdict_by_sym: Dict[str, Dict[str, str]] = {}
    if isinstance(parsed_verdicts, list):
        for item in parsed_verdicts:
            if not isinstance(item, dict):
                continue
            sym = str(item.get("symbol") or "").strip().upper()
            if sym in clean and sym not in verdict_by_sym:
                verdict_by_sym[sym] = {
                    "symbol": sym,
                    "role": str(item.get("role") or "Peer Contender").strip()[:60],
                    "takeaway": str(item.get("takeaway") or "").strip(),
                }

    peer_verdicts: List[Dict[str, str]] = []
    for p in peers_ctx:
        sym = str(p["symbol"]).upper()
        if sym in verdict_by_sym and verdict_by_sym[sym]["takeaway"]:
            peer_verdicts.append(verdict_by_sym[sym])
        else:
            peer_verdicts.append({
                "symbol": sym,
                "role": str(p.get("signal_tier") or "Peer"),
                "takeaway": f"Composite score {p.get('composite_score', 'N/A')} with signal tier {p.get('signal_tier') or 'N/A'}.",
            })

    actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "symbols": clean,
        "top_pick": raw_top,
        "headline": str(parsed.get("headline") or f"{raw_top} leads the peer group on risk-adjusted setup").strip(),
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "peer_verdicts": peer_verdicts,
        "key_differentiators": _str_list(parsed.get("key_differentiators"), 5),
        "risks_and_tradeoffs": _str_list(parsed.get("risks_and_tradeoffs"), 4),
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai(conn, cache_key, result, actual_model)
    return result


LOCAL_WATCHLIST_DIGEST_CACHE_KEY = "local_watchlist_digest"
_LOCAL_WATCHLIST_TTL_SECONDS = 1800


def get_cached_local_watchlist_digest(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    cached = _get_cached_ai(conn, LOCAL_WATCHLIST_DIGEST_CACHE_KEY)
    if not isinstance(cached, dict):
        return None
    out = dict(cached)
    out["cached"] = True
    return out


def generate_local_watchlist_digest(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Run a loaded-model local LLM sweep over top watchlist tickers, news & cached SEC catalysts."""
    if not force_refresh:
        cached = get_cached_local_watchlist_digest(conn)
        if cached and cached.get("generated_at"):
            try:
                gen_dt = datetime.fromisoformat(str(cached["generated_at"]).replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - gen_dt).total_seconds() < _LOCAL_WATCHLIST_TTL_SECONDS:
                    return cached
            except Exception:
                pass

    rows = conn.execute(
        """
        SELECT symbol, name, sector, price, composite_score, signal_tier, pe_fwd, peg_fwd,
               rsi_14, next_earnings_date, model_base_target, cycle_risk_level, durability_score
        FROM stocks
        WHERE is_benchmark = 0 AND in_watchlist = 1
        ORDER BY COALESCE(composite_score, 0) DESC, symbol ASC
        LIMIT 20
        """
    ).fetchall()
    if not rows:
        raise ValueError("Add at least one stock to your Alpha watchlist before running a local sweep.")

    memo_rows = conn.execute(
        "SELECT cache_key, payload_json FROM ai_cache WHERE cache_key LIKE 'memo:%'"
    ).fetchall()
    memo_by_sym: Dict[str, str] = {}
    for mr in memo_rows:
        sym = str(mr["cache_key"]).split(":", 1)[-1].upper()
        try:
            mp = json.loads(mr["payload_json"] or "{}")
            cat_list = mp.get("catalyst_watch") or []
            verdict = mp.get("verdict") or ""
            memo_by_sym[sym] = f"{verdict}; {'; '.join(str(x) for x in cat_list[:2])}".strip("; ")
        except Exception:
            pass

    ticker_ctx = []
    valid_syms: set[str] = set()
    for r in rows:
        sym = str(r["symbol"]).upper()
        valid_syms.add(sym)
        ticker_ctx.append(
            {
                "symbol": sym,
                "name": r["name"],
                "sector": r["sector"],
                "price": r["price"],
                "score": r["composite_score"],
                "tier": r["signal_tier"],
                "rsi_14": r["rsi_14"],
                "next_earnings": r["next_earnings_date"],
                "cycle_risk": r["cycle_risk_level"],
                "cached_sec_memo": memo_by_sym.get(sym, ""),
            }
        )

    news_lines: List[str] = []
    try:
        wsj = get_wsj_news(conn, force_refresh=False)
        for art in (wsj.get("articles") or [])[:15]:
            news_lines.append(f"- {art.get('title') or ''} ({', '.join(art.get('tickers') or [])})")
    except Exception:
        pass

    opening_tape_ctx: Dict[str, Any] = {}
    try:
        opening_tape_ctx = summarize_opening_tape_for_ai()
    except Exception:
        opening_tape_ctx = {}

    pulse_ctx: Optional[Dict[str, Any]] = None
    try:
        cached_pulse = get_cached_news_digest(conn)
        if isinstance(cached_pulse, dict) and cached_pulse.get("summary"):
            pulse_ctx = {
                "tone": cached_pulse.get("tone"),
                "previous_tone": cached_pulse.get("previous_tone"),
                "summary": cached_pulse.get("summary"),
                "catalyst_highlights": (cached_pulse.get("catalyst_highlights") or [])[:3],
                "tickers": (cached_pulse.get("tickers") or [])[:8],
            }
    except Exception:
        pulse_ctx = None

    yt_ctx: List[Dict[str, Any]] = []
    try:
        yt_rows = conn.execute(
            "SELECT title, channel_name, stance, summary, tickers_json FROM youtube_analyses ORDER BY analyzed_at DESC LIMIT 6"
        ).fetchall()
        for r in yt_rows:
            try:
                t_list = json.loads(r["tickers_json"] or "[]")
            except Exception:
                t_list = []
            yt_ctx.append(
                {
                    "channel": r["channel_name"],
                    "title": r["title"],
                    "stance": r["stance"],
                    "summary": (r["summary"] or "")[:240],
                    "tickers": t_list[:6] if isinstance(t_list, list) else [],
                }
            )
    except Exception:
        yt_ctx = []

    unstaged_bargains: List[Dict[str, Any]] = []
    try:
        from .markets import get_cached_markets_state
        from .tactical import compute_tactical_horizon, scan_bargain_radar

        ov_d, frames_d = get_cached_markets_state()
        outlook_d = compute_tactical_horizon(conn, frames=frames_d, overview=ov_d)
        radar_d = scan_bargain_radar(conn, tactical_outlook=outlook_d, limit=20)
        for b in radar_d.get("bargains") or []:
            if b.get("is_owned") or b.get("in_prebuy") or b.get("knife_status") == "falling_knife":
                continue
            sym_b = str(b.get("symbol") or "").upper()
            if sym_b:
                valid_syms.add(sym_b)
                unstaged_bargains.append(
                    {
                        "symbol": sym_b,
                        "bargain_score": b.get("bargain_score"),
                        "knife_status": b.get("knife_status"),
                        "knife_label": b.get("knife_label"),
                        "recommended_tranche": b.get("recommended_tranche_label"),
                        "summary": b.get("summary"),
                    }
                )
            if len(unstaged_bargains) >= 6:
                break
    except Exception:
        unstaged_bargains = []

    prompt = (
        "You are a quantitative equity research assistant scanning a user's watchlist locally.\n"
        "Summarize the top catalysts, technical setups, earnings/SEC notes, AI News Pulse narrative, recent YouTube commentary, unstaged Bargain & Capitulation setups, and risks across the watchlist below, factoring in the current 23x5 opening tape regime when provided.\n\n"
        f"Watchlist Stocks ({len(ticker_ctx)}):\n{json.dumps(ticker_ctx, default=str)[:9500]}\n\n"
        + (f"Top Unstaged Bargain & Capitulation Setups:\n{json.dumps(unstaged_bargains, default=str)}\n\n" if unstaged_bargains else "")
        + (f"Opening Tape (23x5 Futures): {json.dumps(opening_tape_ctx, default=str)}\n\n" if opening_tape_ctx else "")
        + (f"AI News Pulse: {json.dumps(pulse_ctx, default=str)}\n\n" if pulse_ctx else "")
        + (f"Recent Analyzed YouTube Videos: {json.dumps(yt_ctx, default=str)[:2500]}\n\n" if yt_ctx else "")
        + "Recent Market Headlines:\n"
        + ("\n".join(news_lines) if news_lines else "- None cached.")
        + "\n\nReturn a valid JSON object with these exact keys:\n"
        '- "headline": crisp 7-12 word headline summarizing today\'s watchlist posture\n'
        '- "ticker_signals": array of 4-8 highest-signal tickers:\n'
        '  {"symbol": "<TICKER>", "stance": "Bullish|Neutral|Bearish", "catalyst": "short catalyst/SEC note", '
        '"risk_flag": "short risk or empty", "summary": "1 concise sentence"}\n'
        '- "top_action_items": array of 3-4 concise monitoring or research action items\n'
    )

    parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=75)

    signals: List[Dict[str, str]] = []
    raw_sigs = parsed.get("ticker_signals") or []
    if isinstance(raw_sigs, list):
        for item in raw_sigs[:8]:
            if not isinstance(item, dict):
                continue
            sym = re.sub(r"[^A-Z0-9.-]", "", str(item.get("symbol") or "").upper())
            if not sym:
                continue
            stance_raw = str(item.get("stance") or "Neutral").strip().title()
            stance = stance_raw if stance_raw in ("Bullish", "Neutral", "Bearish") else "Neutral"
            signals.append(
                {
                    "symbol": sym,
                    "stance": stance,
                    "catalyst": str(item.get("catalyst") or "").strip(),
                    "risk_flag": str(item.get("risk_flag") or "").strip(),
                    "summary": str(item.get("summary") or "").strip(),
                }
            )

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "headline": str(parsed.get("headline") or "Local Watchlist Catalyst & Risk Digest").strip(),
        "ticker_signals": signals,
        "top_action_items": _str_list(parsed.get("top_action_items"), 4),
        "tickers_scanned": len(ticker_ctx),
        "model_used": model_used,
        "generated_at": now_iso,
        "cached": False,
    }
    _save_cached_ai(conn, LOCAL_WATCHLIST_DIGEST_CACHE_KEY, result, model_used)
    return result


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


def _emit_alpha_signal_nudges_impl(
    conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    pulse_res: Dict[str, Any],
    yt_res: Dict[str, Any],
) -> List[Dict[str, Any]]:
    cfg = get_metis_config(core_conn)
    if not cfg.get("enabled", True):
        return []

    now_utc = datetime.now(timezone.utc)
    try:
        today_et = now_utc.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        today_et = now_utc.strftime("%Y-%m-%d")
    quiet = is_in_quiet_hours(cfg, now_utc=now_utc)
    created: List[Dict[str, Any]] = []

    if pulse_res.get("tone_flipped"):
        prev_t = str(pulse_res.get("previous_tone") or "Mixed")
        new_t = str(pulse_res.get("tone") or "Mixed")
        digest = pulse_res.get("digest") or {}
        severity = "high" if (new_t == "Bearish" or {prev_t, new_t} == {"Bullish", "Bearish"}) else "info"
        summary = str(digest.get("summary") or "").strip() or f"Headlines shifted from {prev_t} to {new_t}."
        nudge = add_nudge_if_new(
            core_conn,
            dedup_key=f"news_pulse_flip:{today_et}:{prev_t}->{new_t}",
            category="news_pulse",
            severity=severity,
            title=f"Alpha News Pulse Flipped: {prev_t} → {new_t}",
            body=summary,
            action_hash="#/news",
        )
        if nudge:
            created.append(nudge)

    if cfg.get("proactive_holding_alerts", True) and yt_res.get("analyzed"):
        held_syms = {
            str(r["symbol"]).upper()
            for r in conn.execute("SELECT symbol FROM portfolio_holdings WHERE shares > 0").fetchall()
        }
        if held_syms:
            for video in yt_res.get("analyzed") or []:
                stance = str(video.get("stance") or "Neutral")
                if stance not in ("Bullish", "Bearish"):
                    continue
                matched = sorted({str(t).upper() for t in (video.get("tickers") or [])} & held_syms)
                if not matched:
                    continue
                severity = "high" if stance == "Bearish" else "info"
                vid = str(video.get("video_id") or "")
                ch_name = str(video.get("channel_name") or "YouTube")
                v_title = str(video.get("title") or vid)
                v_sum = str(video.get("summary") or "").strip()
                nudge = add_nudge_if_new(
                    core_conn,
                    dedup_key=f"yt_holding_signal:{vid}",
                    category="holding_video",
                    severity=severity,
                    title=f"Video {stance} Signal: {', '.join(matched[:3])}",
                    body=f"{ch_name} — {v_title}: {v_sum}".strip(": "),
                    action_hash=f"#/stock/{matched[0]}",
                )
                if nudge:
                    created.append(nudge)

    if created and cfg.get("telegram_enabled"):
        tg_filter = str(cfg.get("telegram_nudge_filter") or "all").strip().lower()
        if tg_filter == "off":
            tg_nudges: List[Dict[str, Any]] = []
        elif tg_filter == "high_and_briefs":
            tg_nudges = [n for n in created if n.get("severity") == "high"]
        else:
            tg_nudges = list(created)

        if len(tg_nudges) == 1:
            n = tg_nudges[0]
            try:
                send_telegram_push(
                    core_conn,
                    f"[{n['category']}] {n['title']}\n{n['body']}",
                    silent=quiet,
                )
            except Exception:
                pass
        elif len(tg_nudges) >= 2:
            bundle_lines = [f"⚡ Metis Alpha Signal ({len(tg_nudges)} updates)", ""]
            for idx, n in enumerate(tg_nudges, 1):
                bundle_lines.append(f"{idx}. [{n['category']}] {n['title']}\n{n['body']}")
            try:
                send_telegram_push(core_conn, "\n".join(bundle_lines), silent=quiet)
            except Exception:
                pass

    return created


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


def run_stocks_local_intelligence_sweep(
    conn: sqlite3.Connection,
    *,
    force_refresh: bool = True,
    force_news_pulse: bool = False,
    max_videos: int = 3,
    max_video_age_hours: int = 72,
) -> Dict[str, Any]:
    """Run local News Pulse refresh, incoming YouTube auto-analysis, proactive nudges, and watchlist digest."""
    try:
        pulse_res = refresh_local_news_pulse(conn, force=force_news_pulse)
    except Exception as exc:
        pulse_res = {
            "refreshed": False,
            "tone_flipped": False,
            "error": str(exc),
        }

    try:
        from .youtube import auto_analyze_new_youtube_videos

        yt_res = auto_analyze_new_youtube_videos(
            conn,
            max_videos=max_videos,
            max_age_hours=max_video_age_hours,
            force_feed_refresh=True,
        )
    except Exception as exc:
        yt_res = {"analyzed": [], "skipped_no_transcript": 0, "errors": [str(exc)]}

    try:
        nudges = _emit_alpha_signal_nudges(conn, pulse_res, yt_res)
    except Exception:
        nudges = []

    generate_local_watchlist_digest(conn, force_refresh=force_refresh)

    prebuy_ranker_refreshed = False
    prebuy_ranker_skipped_cloud = False
    try:
        from .prebuy import generate_prebuy_ranker, get_prebuy_summary

        if _has_same_day_cloud_ranker(conn):
            prebuy_ranker_skipped_cloud = True
        else:
            pb = get_prebuy_summary(conn, include_extended=False)
            active_zone = [
                it for it in (pb.get("items") or []) if it.get("in_buy_zone") or it.get("near_buy_zone")
            ]
            if active_zone:
                generate_prebuy_ranker(
                    conn, force_refresh=True, local_only=True, include_portfolio=True
                )
                prebuy_ranker_refreshed = True
    except Exception:
        prebuy_ranker_refreshed = False

    return {
        "news_pulse_refreshed": bool(pulse_res.get("refreshed")),
        "news_tone": pulse_res.get("tone"),
        "tone_flipped": bool(pulse_res.get("tone_flipped")),
        "videos_analyzed": len(yt_res.get("analyzed") or []),
        "videos_skipped_no_transcript": int(yt_res.get("skipped_no_transcript") or 0),
        "nudges_created": len(nudges),
        "prebuy_ranker_refreshed": prebuy_ranker_refreshed,
        "prebuy_ranker_skipped_cloud": prebuy_ranker_skipped_cloud,
        "digest_updated": True,
    }
