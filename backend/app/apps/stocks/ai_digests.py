from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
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
from .markets import summarize_opening_tape_for_ai


def _ai_mod():
    mod = sys.modules.get("app.apps.stocks.ai")
    if mod is None:
        from . import ai as mod  # type: ignore[no-redef]
    return mod


def generate_news_digest(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
    refresh_feed: bool = False,
) -> Dict[str, Any]:
    if not force_refresh:
        cached = _ai_mod()._get_cached_ai(conn, _ai_mod().NEWS_DIGEST_CACHE_KEY)
        if cached:
            return cached

    prev_cached = _ai_mod()._get_cached_ai(conn, _ai_mod().NEWS_DIGEST_CACHE_KEY)
    prev_tone = (
        str(prev_cached.get("tone") or "").strip().title()
        if isinstance(prev_cached, dict) and prev_cached.get("tone")
        else None
    )

    api_key = "" if local_only else _require_gemini_key(conn)
    feed = _ai_mod().get_wsj_news(conn=conn, force_refresh=refresh_feed)
    articles = feed.get("articles", [])[:30]
    if not articles:
        raise ValueError("No news articles available to summarize.")

    sig = _ai_mod()._news_feed_signature(articles)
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
        parsed, actual_model = _ai_mod().call_local_loaded_json(conn, prompt, temperature=0.25, timeout=75)
    else:
        parsed = _ai_mod().call_gemini_json(api_key, prompt, temperature=0.25)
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
        "tickers": _ai_mod()._clean_tickers(parsed.get("tickers"), 8),
        "feed_signature": sig,
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _ai_mod()._save_cached_ai(conn, _ai_mod().NEWS_DIGEST_CACHE_KEY, result, actual_model)

    if prev_tone and prev_tone != tone:
        _ai_mod()._save_cached_ai(
            conn,
            _ai_mod().NEWS_PULSE_FLIP_CACHE_KEY,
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
    feed = _ai_mod().get_wsj_news(conn=conn, force_refresh=True)
    cached = _ai_mod()._get_cached_ai(conn, _ai_mod().NEWS_DIGEST_CACHE_KEY)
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

    sig = _ai_mod()._news_feed_signature(articles[:30])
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


def generate_local_watchlist_digest(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Run a loaded-model local LLM sweep over top watchlist tickers, news & cached SEC catalysts."""
    if not force_refresh:
        cached = _ai_mod().get_cached_local_watchlist_digest(conn)
        if cached and cached.get("generated_at"):
            try:
                gen_dt = datetime.fromisoformat(str(cached["generated_at"]).replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - gen_dt).total_seconds() < _ai_mod()._LOCAL_WATCHLIST_TTL_SECONDS:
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
        wsj = _ai_mod().get_wsj_news(conn, force_refresh=False)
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
        cached_pulse = _ai_mod().get_cached_news_digest(conn)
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

    parsed, model_used = _ai_mod().call_local_loaded_json(conn, prompt, temperature=0.2, timeout=75)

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
    _ai_mod()._save_cached_ai(conn, _ai_mod().LOCAL_WATCHLIST_DIGEST_CACHE_KEY, result, model_used)
    return result


def _emit_alpha_signal_nudges_impl(
    conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    pulse_res: Dict[str, Any],
    yt_res: Dict[str, Any],
    *,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    cfg = get_metis_config(core_conn)
    if not cfg.get("enabled", True):
        return []

    now_utc = now_utc or datetime.now(timezone.utc)
    try:
        today_et = now_utc.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
        et_date = now_utc.astimezone(ZoneInfo("America/New_York")).date()
    except Exception:
        today_et = now_utc.strftime("%Y-%m-%d")
        et_date = now_utc.date()
    from ...core.metis_proactive import _is_us_market_day

    is_market_day = _is_us_market_day(et_date)
    quiet = is_in_quiet_hours(cfg, now_utc=now_utc)
    created: List[Dict[str, Any]] = []

    if pulse_res.get("tone_flipped") and is_market_day:
        if not has_recent_nudge_matching(core_conn, "news_pulse_flip:%", hours=12, now_utc=now_utc):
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
            notified_syms_this_run: set[str] = set()
            cutoff_24h = (now_utc - timedelta(hours=24)).isoformat()
            for video in yt_res.get("analyzed") or []:
                stance = str(video.get("stance") or "Neutral")
                if stance not in ("Bullish", "Bearish"):
                    continue
                matched = sorted({str(t).upper() for t in (video.get("tickers") or [])} & held_syms)
                if not matched:
                    continue
                # Filter out tickers already nudged earlier in this batch or within the last 24h
                fresh_matched: List[str] = []
                for sym in matched:
                    if sym in notified_syms_this_run:
                        continue
                    try:
                        recent_vid = core_conn.execute(
                            """
                            SELECT 1 FROM metis_nudges
                            WHERE category = 'holding_video'
                              AND (action_hash = ? OR title LIKE ?)
                              AND created_at >= ?
                            LIMIT 1
                            """,
                            (f"#/stock/{sym}", f"%{sym}%", cutoff_24h),
                        ).fetchone()
                        if recent_vid is not None:
                            continue
                    except Exception:
                        pass
                    fresh_matched.append(sym)
                if not fresh_matched:
                    continue
                primary_sym = fresh_matched[0]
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
                    title=f"Video {stance} Signal: {', '.join(fresh_matched[:3])}",
                    body=f"{ch_name} — {v_title}: {v_sum}".strip(": "),
                    action_hash=f"#/stock/{primary_sym}",
                )
                if nudge:
                    created.append(nudge)
                    notified_syms_this_run.update(fresh_matched)

    if created and cfg.get("telegram_enabled"):
        tg_nudges = select_telegram_nudges(created, cfg, quiet=quiet)
        if tg_nudges:
            try:
                if len(tg_nudges) == 1:
                    tg_body = format_nudge_for_telegram(tg_nudges[0])
                else:
                    tg_body = format_nudge_bundle_for_telegram(tg_nudges, header="⚡ Metis Alpha Signal")
                send_telegram_push(core_conn, tg_body, silent=False)
            except Exception:
                pass

    return created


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
        pulse_res = _ai_mod().refresh_local_news_pulse(conn, force=force_news_pulse)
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
        nudges = _ai_mod()._emit_alpha_signal_nudges(conn, pulse_res, yt_res)
    except Exception:
        nudges = []

    _ai_mod().generate_local_watchlist_digest(conn, force_refresh=force_refresh)

    prebuy_ranker_refreshed = False
    prebuy_ranker_skipped_cloud = False
    try:
        from .prebuy import generate_prebuy_ranker, get_prebuy_summary

        if _ai_mod()._has_same_day_cloud_ranker(conn):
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
