from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import sqlite3
import statistics
import sys
import threading
import time
from typing import Any, Dict, List, Optional

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
    get_last_llm_model_used,
)
from .insider import INSIDER_FEED_CACHE_KEY
from .markets import summarize_opening_tape_for_ai
from .playbook import format_investor_profile_for_ai, format_investor_profile_prompt_block
from .schema import (
    compute_live_model_metrics,
    get_cached_company_profile,
    get_score_deltas_7d,
    get_score_history,
    upsert_company_profile,
)


def _ai_mod():
    mod = sys.modules.get("app.apps.stocks.ai")
    if mod is None:
        from . import ai as mod  # type: ignore[no-redef]
    return mod


def _get_cached_ai(conn, key):
    return _ai_mod()._get_cached_ai(conn, key)


def _save_cached_ai(conn, key, payload, model_used):
    return _ai_mod()._save_cached_ai(conn, key, payload, model_used)


def _memo_cache_key(symbol, lens):
    return _ai_mod()._memo_cache_key(symbol, lens)


def _compare_cache_key(symbols):
    return _ai_mod()._compare_cache_key(symbols)


def _normalize_compare_symbols(symbols):
    return _ai_mod()._normalize_compare_symbols(symbols)


def normalize_memo_lens(lens):
    return _ai_mod().normalize_memo_lens(lens)


def _memo_lens_instructions():
    return _ai_mod()._MEMO_LENS_INSTRUCTIONS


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
    with _ai_mod()._MEMO_IN_FLIGHT_LOCK:
        existing = _ai_mod()._MEMO_IN_FLIGHT.get(inflight_key)
        if existing is None:
            entry = {
                "started_at": datetime.now(timezone.utc).isoformat(),
                "started_mono": time.monotonic(),
                "event": threading.Event(),
                "result": None,
                "error": None,
            }
            _ai_mod()._MEMO_IN_FLIGHT[inflight_key] = entry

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
        result = _ai_mod()._generate_stock_memo_impl(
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
        with _ai_mod()._MEMO_IN_FLIGHT_LOCK:
            if _ai_mod()._MEMO_IN_FLIGHT.get(inflight_key) is entry:
                _ai_mod()._MEMO_IN_FLIGHT.pop(inflight_key, None)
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
            _ai_mod().get_wsj_news_for_stock(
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
        return _ai_mod().fetch_stock_catalysts(yahoo_sym) or {}

    def _get_chart() -> Dict[str, Any]:
        return _ai_mod().fetch_chart_series(yahoo_sym, period="1Y") or {}

    def _get_mkt() -> Dict[str, Any]:
        return _ai_mod().get_markets_overview(force_refresh=False)

    def _get_ext() -> Dict[str, Any]:
        return _ai_mod().fetch_extended_quotes([yahoo_sym], force_refresh=False) or {}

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
        "has_recent_form4": sym in _ai_mod().get_recent_form4_symbols(),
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
    signal_conflicts = _ai_mod().compute_signal_conflicts(conn, sym)
    lens_instruction = _ai_mod()._MEMO_LENS_INSTRUCTIONS.get(eff_lens, _ai_mod()._MEMO_LENS_INSTRUCTIONS["balanced"])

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

    quiver_ctx: Optional[Dict[str, Any]] = None
    try:
        from .alexandria_intel import get_cached_quiver_summary

        quiver_ctx = get_cached_quiver_summary(sym)
    except Exception:
        quiver_ctx = None

    fed_contracts_ctx: Optional[Dict[str, Any]] = None
    try:
        from .federal_contracts import get_cached_federal_contracts_summary

        fed_contracts_ctx = get_cached_federal_contracts_summary(conn, sym)
    except Exception:
        fed_contracts_ctx = None

    memo_context = {
        "fundamentals_and_scores": stock,
        "signal_conflicts": signal_conflicts,
        **({"finra_short_flow": finra_short_ctx} if finra_short_ctx else {}),
        **({"finnhub_pulse": finnhub_ctx} if finnhub_ctx else {}),
        **({"retail_buzz": retail_buzz_ctx} if retail_buzz_ctx else {}),
        **({"quiver_alt_data": quiver_ctx} if quiver_ctx else {}),
        **({"federal_contracts": fed_contracts_ctx} if fed_contracts_ctx else {}),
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
        parsed, actual_model = _ai_mod().call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    else:
        parsed = _ai_mod().call_gemini_json(api_key, prompt, temperature=0.2)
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
    form4_syms = _ai_mod().get_recent_form4_symbols()
    try:
        from .alexandria_intel import get_cached_quiver_badges_map

        quiver_badges = get_cached_quiver_badges_map()
    except Exception:
        quiver_badges = {}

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
        qb = quiver_badges.get(sym)
        if qb and qb.get("tooltip"):
            stock["quiver_signal"] = qb["tooltip"]
        stock["active_signals"] = _ai_mod()._compute_active_signals(stock)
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

    parsed = _ai_mod().call_gemini_json(api_key, prompt, temperature=0.2)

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
