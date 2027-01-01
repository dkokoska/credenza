from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .agent_runtime import AppAgentSpec, SamplePromptSpec, add_action_card, register_app_agent
from .plugins import discover_app_plugins
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

if not is_briefcase_standalone():
    from ..apps.stocks.catalysts import fetch_stock_catalysts
    from ..apps.stocks.insider import get_insider_feed, get_insider_for_stock
    from ..apps.stocks.markets import get_cached_markets_state, get_markets_overview
    from ..apps.stocks.portfolio import get_portfolio_summary
    from ..apps.stocks.prebuy import get_prebuy_summary, upsert_prebuy_item
    from ..apps.stocks.tactical import (
        compute_tactical_horizon,
        evaluate_symbol_entry_guard,
        scan_bargain_radar,
    )

if not is_alpha_standalone():
    from ..apps.sitroom.ai_brief import get_recent_video_summaries
    from ..apps.sitroom.intel import (
        fetch_osint_news,
        get_flashpoints_radar,
        get_market_impact,
        get_theater_detail,
        get_theater_summaries,
    )
    from ..apps.sitroom.polymarket import get_polymarket_payload
    from ..apps.sitroom.watches import get_local_daily_timeline, list_watch_rules

if not is_alpha_standalone() and not is_briefcase_standalone():
    from ..apps.baseball.valuation import (
        compute_breakout_radar,
        compute_consensus_summary,
        compute_draft_board,
        compute_portfolio_exposure,
        compute_roto_valuations,
        compute_scratchpad,
    )
    from .toolkits import (
        CHEF_PROMPTS,
        CHEF_TOOLS,
        GAMES_PROMPTS,
        GAMES_TOOLS,
        PHOTOS_PROMPTS,
        PHOTOS_TOOLS,
        REEL_PROMPTS,
        REEL_TOOLS,
        SIDEQUEST_PROMPTS,
        SIDEQUEST_TOOLS,
        WATCHROOM_PROMPTS,
        WATCHROOM_TOOLS,
        _exec_chef_tool,
        _exec_games_tool,
        _exec_photos_tool,
        _exec_reel_tool,
        _exec_sidequest_tool,
        _exec_watchroom_tool,
    )

_INITIALIZED = False


# ── 1. STOCK SCAVENGER AGENT ─────────────────────────────────────────────────

STOCKS_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "screen_watchlist_stocks",
        "description": "Screen stocks in Alpha's SQLite universe by sector, signal tier, minimum composite score, or keyword.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "sector": {"type": "STRING", "description": "Optional sector filter e.g. 'Technology', 'Health Care'."},
                "signal_tier": {"type": "STRING", "description": "Optional signal tier filter e.g. 'Strong Buy', 'Buy', 'Hold'."},
                "min_score": {"type": "NUMBER", "description": "Minimum composite score (0-100)."},
                "query": {"type": "STRING", "description": "Optional symbol or company name search."},
                "limit": {"type": "INTEGER", "description": "Max rows to return (default 12)."},
            },
        },
    },
    {
        "name": "inspect_stock_detail",
        "description": "Inspect full fundamental, technical (RSI, SMAs, MACD), price-target asymmetry, durability, notes, and live catalyst/insider snapshot for a single ticker.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "symbol": {"type": "STRING", "description": "Ticker symbol e.g. 'AAPL', 'MSFT'."},
                "include_live_catalysts": {"type": "BOOLEAN", "description": "Also check SEC/Yahoo earnings catalysts & recent Form 4 insider trades."},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_portfolio_and_prebuy",
        "description": "Read the user's current Portfolio holdings, cash balance, weights, P&L, extended-hours quotes/P&L, and Pre-Buy staging pad items including pre-market/after-hours buy-zone triggers.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "include_extended": {
                    "type": "BOOLEAN",
                    "description": "Include live pre-market/after-hours quotes, estimated P&L, and extended-hours buy-zone flags (default true).",
                },
            },
        },
    },
    {
        "name": "get_insider_and_market_pulse",
        "description": "Read 23x5 US equity futures (ES=F, NQ=F, YM=F, RTY=F), the synthesized opening_tape regime signal, macro market sentiment, S&P/rate/commodity signals, and the latest SEC Form 4 insider purchases/sales.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "include_markets": {"type": "BOOLEAN", "description": "Include 23x5 futures, opening_tape regime, global market indices & macro sentiment (default true)."},
                "include_insiders": {"type": "BOOLEAN", "description": "Include recent Form 4 insider activity (default true)."},
            },
        },
    },
    {
        "name": "lookup_alexandria_market_intel",
        "description": (
            "Query Firecrawl Alexandria market intelligence (SQLite-cached, 150 cr/day soft cap) & free ECB FX: "
            "ECB FX reference rates/conversions via Frankfurter ('fx_ecb', 0 cr, 6h cache), "
            "CME FedWatch FOMC rate probabilities ('fedwatch', 5 cr, 6h cache), Quiver Congress STOCK Act trades "
            "('quiver_congress', 5 cr), 13F institutional holders ('quiver_institutions', 5 cr), analyst targets "
            "('quiver_targets', 5 cr), CNBC batch quotes ('cnbc_quotes', 5 cr), or Benzinga click-only catalyst/rating "
            "feeds ('benzinga_wiims' 45 cr, 'benzinga_ratings' 30 cr — only use Benzinga when explicitly requested)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "kind": {
                    "type": "STRING",
                    "description": "One of: fx_ecb, fedwatch, quiver_congress, quiver_institutions, quiver_targets, benzinga_wiims, benzinga_ratings, cnbc_quotes.",
                },
                "symbol": {"type": "STRING", "description": "Single ticker symbol e.g. 'NVDA' (or 'EUR/USD' for fx_ecb)."},
                "symbols": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Up to 20 ticker symbols for cnbc_quotes."},
                "from_ccy": {"type": "STRING", "description": "Optional 3-letter source currency for fx_ecb conversion (e.g. 'USD')."},
                "to_ccy": {"type": "STRING", "description": "Optional 3-letter target currency for fx_ecb conversion (e.g. 'EUR')."},
                "amount": {"type": "NUMBER", "description": "Optional amount to convert for fx_ecb (default 1)."},
                "force": {"type": "BOOLEAN", "description": "Bypass cache and refresh live (default false)."},
            },
            "required": ["kind"],
        },
    },
    {
        "name": "get_tactical_outlook_and_bargains",
        "description": (
            "Compute the 2-5 business day Tactical Market Outlook (-100 to +100 across VIX/VIX3M, internal breadth, SPY RSI-2, HYG/IEF & RSP credit/equal-weight, CLV flow, carry/rates) "
            "and scan Alpha's Bargain & Capitulation Radar for quality dislocations vs falling knives with recommended tranche sizing."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "symbol": {"type": "STRING", "description": "Optional ticker symbol to include a specific Entry & Tranche Sizing Guard."},
                "filter_mode": {
                    "type": "STRING",
                    "description": "Optional bargain filter: 'all', 'stabilized', 'quality_washout', or 'tracked'.",
                },
                "limit": {"type": "INTEGER", "description": "Max bargain candidates to return (default 12)."},
            },
        },
    },
    {
        "name": "stage_stock_in_prebuy",
        "description": "Stage or update a stock candidate in the Pre-Buy Pad with target entry price, stop loss, price target, or planned dollar allocation.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "symbol": {"type": "STRING", "description": "Ticker symbol e.g. 'NVDA'."},
                "stage": {"type": "STRING", "description": "'ready', 'pullback', or 'researching'."},
                "target_entry": {"type": "NUMBER"},
                "stop_loss": {"type": "NUMBER"},
                "price_target": {"type": "NUMBER"},
                "planned_amount": {"type": "NUMBER"},
                "notes": {"type": "STRING"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "audit_playbook_and_swap",
        "description": (
            "Audit the live portfolio against Alpha Playbook rules (holding cap, position/sector cap breaches, "
            "sub-floor dust positions, cash buffer, No-Fly exclusions) and optionally simulate a one-in/one-out swap."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "buy_symbol": {"type": "STRING", "description": "Optional ticker to simulate buying."},
                "sell_symbol": {"type": "STRING", "description": "Optional holding to sell to fund the swap (full exit)."},
                "buy_amount_usd": {"type": "NUMBER", "description": "Optional dollar size for the simulated buy (defaults to Pre-Buy planned amount or $10,000)."},
            },
        },
    },
    {
        "name": "get_macro_horizon_and_fx",
        "description": (
            "Fetch the 4-quadrant Macro Horizon synthesis (quadrant, growth/inflation axes, drift, action posture, "
            "divergences, Kalshi/Polymarket odds, CFTC institutional positioning), CME Group FedWatch FOMC rate odds, "
            "and free Frankfurter ECB FX reference rates."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "force_refresh": {"type": "BOOLEAN", "description": "Bypass the 4h Macro Horizon cache (default false)."},
            },
        },
    },
    {
        "name": "inspect_target_lock_pt",
        "description": (
            "Inspect Target Lock price-target models, published custom PTs, DCF/multiples/Wall Street breakdowns, "
            "bear/base/bull range, and calibration audit across Alpha."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "symbol": {"type": "STRING", "description": "Optional ticker symbol (omit to list all published custom PTs & calibration audit)."},
            },
        },
    },
    {
        "name": "inspect_metis_portfolio",
        "description": (
            "Inspect Metis's autonomous $100k Long/Short paper portfolio (Season stats, open Rising Star Longs & "
            "Floundering Shorts, stops/targets, benchmarks vs SPY and user book, nightly PM journal, and closed ledger)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "season_id": {"type": "INTEGER", "description": "Optional archived season ID (omit for active season)."},
            },
        },
    },
    {
        "name": "save_stock_research_note",
        "description": "Save a concise research memo/thesis note onto a stock record in stocks.db.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "symbol": {"type": "STRING"},
                "notes": {"type": "STRING"},
            },
            "required": ["symbol", "notes"],
        },
    },
]

STOCKS_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="playbook_audit",
        tag="Playbook",
        level="Core",
        title="Playbook, Cash & Concentration Audit",
        what_you_learn="Audits holding cap (x/19), position/sector breaches, dust lots, cash buffer, and No-Fly rules.",
        prompt="Run audit_playbook_and_swap and get_portfolio_and_prebuy. Give me a crisp Playbook audit covering holding count vs cap, cash buffer, any position/sector breaches or dust lots, and the single highest-impact trim or rebalance move.",
    ),
    SamplePromptSpec(
        id="macro_fedwatch_fx",
        tag="Macro × FX",
        level="Core",
        title="Macro Quadrant, FedWatch & ECB FX",
        what_you_learn="Synthesizes 4-quadrant regime, CFTC positioning, Kalshi/Polymarket odds, CME FedWatch, and free ECB FX.",
        prompt="Call get_macro_horizon_and_fx and compare it against my current portfolio sectors. Summarize the macro quadrant, drift, next FOMC FedWatch odds, USD/ECB FX pulse, and any sector tilts I should tighten or press.",
    ),
    SamplePromptSpec(
        id="bargain_tactical",
        tag="Tactical Radar",
        level="Core",
        title="2–5D Tactical & Bargain Capitulation Hunt",
        what_you_learn="Ranks quality dislocations vs falling knives with tactical regime posture and tranche sizing.",
        prompt="Run get_tactical_outlook_and_bargains. Report the 2–5D tactical score, top stabilized quality bargains vs falling knives, and recommended tranche sizing for the strongest setup.",
    ),
    SamplePromptSpec(
        id="target_lock_audit",
        tag="Target Lock",
        level="Core",
        title="Target Lock PT & Margin-of-Safety Scan",
        what_you_learn="Cross-checks published custom Target Lock PTs, calibration audit, and watchlist upside spreads.",
        prompt="Call inspect_target_lock_pt (no symbol) and screen_watchlist_stocks. Rank my highest margin-of-safety ideas comparing published Target Lock PTs, baseline models, and current RSI setups.",
    ),
    SamplePromptSpec(
        id="smart_money_flow",
        tag="Alt Data",
        level="Core",
        title="Insiders, Congress & 13F Smart Money",
        what_you_learn="Combines free SEC Form 4 activity with cached Quiver Congress/13F alt data on conviction tickers.",
        prompt="Pull get_insider_and_market_pulse for SEC Form 4 buying and screen the top 5 high-scoring watchlist names. For the top 1–2 conviction overlaps, run Quiver Congress/13F lookup via lookup_alexandria_market_intel (avoid Benzinga unless needed).",
    ),
    SamplePromptSpec(
        id="swap_lab",
        tag="Swap Lab",
        level="Core",
        title="One-In / One-Out Playbook Swap Lab",
        what_you_learn="Pairs the top Antechamber Buy-Zone candidate against the weakest holding and simulates the swap.",
        prompt="Load my Portfolio and Antechamber via get_portfolio_and_prebuy, identify my best ready Buy-Zone candidate and my weakest or dust holding, then simulate a one-in/one-out swap with audit_playbook_and_swap showing post-swap weights, cash delta, and Playbook compliance.",
    ),
]


def _exec_stocks_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    from ..apps.stocks.db import alpha_conn_for

    with alpha_conn_for(conn) as aconn:
        return _exec_stocks_tool_impl(aconn, fn, args, cards)


def _exec_stocks_tool_impl(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    if fn == "screen_watchlist_stocks":
        sector = str(args.get("sector") or "").strip()
        tier = str(args.get("signal_tier") or "").strip()
        q = str(args.get("query") or "").strip().lower()
        min_score = float(args.get("min_score") or 0.0)
        limit = max(1, min(25, int(args.get("limit") or 12)))

        clauses = ["is_benchmark = 0", "COALESCE(composite_score, 0) >= ?"]
        params: List[Any] = [min_score]
        if sector:
            clauses.append("LOWER(COALESCE(sector, '')) LIKE ?")
            params.append(f"%{sector.lower()}%")
        if tier:
            clauses.append("LOWER(COALESCE(signal_tier, '')) LIKE ?")
            params.append(f"%{tier.lower()}%")
        if q:
            clauses.append("(LOWER(symbol) LIKE ? OR LOWER(COALESCE(name, '')) LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%"])

        rows = conn.execute(
            f"""
            SELECT symbol, name, sector, price, change_pct, composite_score, valuation_score, growth_score,
                   health_score, technical_score, signal_tier, pe_fwd, peg_fwd, rsi_14,
                   model_base_target, model_asymmetry_rr, durability_score
            FROM stocks
            WHERE {' AND '.join(clauses)}
            ORDER BY COALESCE(composite_score, 0) DESC
            LIMIT ?
            """,
            params + [limit],
        ).fetchall()
        items = [dict(r) for r in rows]
        for it in items[:4]:
            add_action_card(
                cards,
                {
                    "id": f"stk-{it['symbol']}",
                    "title": f"{it['symbol']} — {it.get('name') or ''}",
                    "subtitle": f"{it.get('sector') or 'Equity'} · Score {round(float(it.get('composite_score') or 0), 1)}",
                    "badge": str(it.get("signal_tier") or "Watch"),
                    "meta": f"${it.get('price') or 0:.2f} · RSI {it.get('rsi_14') or '—'}",
                    "action_hash": f"#/stock/{it['symbol']}",
                },
            )
        return {"count": len(items), "stocks": items}, f"Screened {len(items)} stocks"

    if fn == "inspect_stock_detail":
        sym = str(args.get("symbol") or "").strip().upper()
        if not sym:
            raise ValueError("Ticker symbol is required.")
        row = conn.execute("SELECT * FROM stocks WHERE UPPER(symbol) = ?", (sym,)).fetchone()
        if not row:
            raise ValueError(f"Stock '{sym}' not found in local database.")
        rec = dict(row)
        rec.pop("score_breakdown_json", None)
        extras: Dict[str, Any] = {}
        if args.get("include_live_catalysts"):
            try:
                extras["catalysts"] = fetch_stock_catalysts(str(rec.get("yahoo_symbol") or sym))
            except Exception as exc:
                extras["catalysts_error"] = str(exc)
            try:
                extras["insiders"] = get_insider_for_stock(conn, sym)[:8]
            except Exception as exc:
                extras["insiders_error"] = str(exc)
        try:
            from ..apps.stocks.alexandria_intel import get_cached_quiver_summary

            q_sum = get_cached_quiver_summary(sym)
            if q_sum:
                extras["quiver_alt_data"] = q_sum
        except Exception:
            pass
        try:
            from ..apps.stocks.federal_contracts import get_cached_federal_contracts_summary

            fc_sum = get_cached_federal_contracts_summary(conn, sym)
            if fc_sum:
                extras["federal_contracts"] = fc_sum
        except Exception:
            pass

        add_action_card(
            cards,
            {
                "id": f"stk-{sym}",
                "title": f"{sym} — {rec.get('name') or ''}",
                "subtitle": f"{rec.get('sector') or ''} · Composite {rec.get('composite_score') or '—'}",
                "badge": str(rec.get("signal_tier") or "Inspect"),
                "meta": f"${rec.get('price') or 0:.2f} · Base PT {rec.get('model_base_target') or '—'}",
                "action_hash": f"#/stock/{sym}",
            },
        )
        return {"stock": rec, **extras}, f"Inspected {sym} (${rec.get('price') or 0:.2f}, score {rec.get('composite_score')})"

    if fn == "get_portfolio_and_prebuy":
        inc_ext = bool(args.get("include_extended", True))
        try:
            port = get_portfolio_summary(conn, include_extended=inc_ext)
        except Exception:
            port = get_portfolio_summary(conn, include_extended=False)
        try:
            pre = get_prebuy_summary(conn, include_extended=inc_ext)
        except Exception:
            pre = get_prebuy_summary(conn, include_extended=False)
        for h in (port.get("holdings") or [])[:4]:
            pnl_pct = float(h.get("total_pnl_pct") or 0.0) * 100.0
            add_action_card(
                cards,
                {
                    "id": f"port-{h['symbol']}",
                    "title": f"{h['symbol']} (Holding)",
                    "subtitle": f"Weight {h.get('weight_pct', 0):.1f}% · P&L {pnl_pct:+.1f}%",
                    "badge": "Portfolio",
                    "meta": f"${h.get('market_value', 0):.0f}",
                    "action_hash": f"#/stock/{h['symbol']}",
                },
            )
        return {"portfolio": port, "prebuy": pre}, (
            f"Loaded {len(port.get('holdings') or [])} holdings & {len(pre.get('items') or [])} Pre-Buy items"
        )

    if fn == "get_insider_and_market_pulse":
        out: Dict[str, Any] = {}
        if args.get("include_markets", True):
            try:
                out["markets"] = get_markets_overview(force_refresh=False)
            except Exception as exc:
                out["markets_error"] = str(exc)
        if args.get("include_insiders", True):
            try:
                feed = get_insider_feed(conn, force_refresh=False)
                txs = feed.get("items") or feed.get("transactions") or []
                buys = [tx for tx in txs if str(tx.get("action") or "").strip().lower() == "buy"]
                out["insider_purchases"] = (buys or txs)[:12]
            except Exception as exc:
                out["insiders_error"] = str(exc)
        return out, "Fetched market sentiment & Form 4 insider activity"

    if fn == "get_tactical_outlook_and_bargains":
        ov, frames = get_cached_markets_state()
        if ov is None:
            try:
                ov = get_markets_overview(force_refresh=False)
                _, frames = get_cached_markets_state()
            except Exception:
                pass
        outlook = compute_tactical_horizon(conn, frames=frames, overview=ov)
        limit = max(1, min(25, int(args.get("limit") or 12)))
        radar = scan_bargain_radar(conn, tactical_outlook=outlook, limit=25)
        fmode = str(args.get("filter_mode") or "all").strip().lower()
        bargains = list(radar["bargains"])
        if fmode == "stabilized":
            bargains = [b for b in bargains if b["knife_status"] == "stabilized"]
        elif fmode == "quality_washout":
            bargains = [b for b in bargains if any(t["key"] == "quality_washout" for t in b["triggers"])]
        elif fmode == "tracked":
            bargains = [b for b in bargains if b["is_owned"] or b["in_prebuy"]]
        bargains = bargains[:limit]

        sym = str(args.get("symbol") or "").strip().upper()
        guard = evaluate_symbol_entry_guard(conn, sym, tactical_outlook=outlook) if sym else None
        for b in bargains[:4]:
            add_action_card(
                cards,
                {
                    "id": f"barg-{b['symbol']}",
                    "title": f"{b['symbol']} — {b['knife_label']}",
                    "subtitle": f"Bargain {b['bargain_score']}/100 · {b['recommended_tranche_label']}",
                    "badge": f"{b['knife_label']} · {b['bargain_score']}",
                    "meta": b.get("summary") or f"${b['price']:.2f}",
                    "action_hash": f"#/stock/{b['symbol']}",
                },
            )
        return {
            "tactical_outlook": outlook,
            "bargains": bargains,
            "summary": radar["summary"],
            "symbol_guard": guard,
        }, f"2-5D Outlook {outlook['composite_score']:+d} ({outlook['regime']}) · {len(bargains)} bargain(s)"

    if fn == "stage_stock_in_prebuy":
        sym = str(args.get("symbol") or "").strip().upper()
        if not sym:
            raise ValueError("symbol is required.")
        raw_stage = str(args.get("stage") or "pullback").strip().lower()
        if raw_stage == "watching":
            raw_stage = "pullback"
        if raw_stage not in ("ready", "pullback", "researching"):
            raw_stage = "pullback"
        summary = upsert_prebuy_item(
            conn,
            symbol=sym,
            stage=raw_stage,
            target_entry=args.get("target_entry"),
            stop_loss=args.get("stop_loss"),
            price_target=args.get("price_target"),
            planned_amount=args.get("planned_amount"),
            notes=args.get("notes") or "",
        )
        matched = next((it for it in (summary.get("items") or []) if str(it.get("symbol") or "").upper() == sym), {})
        add_action_card(
            cards,
            {
                "id": f"pre-{sym}",
                "title": f"{sym} Staged in Pre-Buy",
                "subtitle": f"Entry {matched.get('target_entry') or '—'} · Stop {matched.get('stop_loss') or '—'}",
                "badge": "Pre-Buy",
                "meta": str(matched.get("stage") or raw_stage),
                "action_hash": "#/prebuy",
            },
        )
        return {"prebuy_item": matched or summary}, f"Staged {sym} in Pre-Buy Pad"

    if fn == "inspect_metis_portfolio":
        from ..apps.stocks.metis_portfolio import get_metis_portfolio_workspace

        raw_sid = args.get("season_id")
        ws = get_metis_portfolio_workspace(conn, season_id=int(raw_sid) if raw_sid else None)
        st = ws.get("stats") or {}
        add_action_card(
            cards,
            {
                "id": "metis-portfolio-card",
                "title": f"Metis Portfolio: ${float(st.get('equity') or 0):,.0f}",
                "subtitle": f"{float(st.get('total_pnl_pct') or 0) * 100:+.2f}% · {st.get('open_longs', 0)}L / {st.get('open_shorts', 0)}S",
                "badge": "Metis Book",
                "action_hash": "#/metis-portfolio",
            },
        )
        return {
            "season": ws["season"],
            "stats": st,
            "open_positions": ws["open_positions"],
            "recent_sessions": (ws["sessions"] or [])[:5],
            "recent_closed": (ws["closed_positions"] or [])[:10],
            "schedule": ws["schedule"],
        }, f"Metis Portfolio: ${float(st.get('equity') or 0):,.0f} ({float(st.get('total_pnl_pct') or 0) * 100:+.2f}%)"

    if fn == "save_stock_research_note":
        sym = str(args.get("symbol") or "").strip().upper()
        notes = str(args.get("notes") or "").strip()
        if not sym or not notes:
            raise ValueError("symbol and notes are required.")
        row = conn.execute("SELECT symbol FROM stocks WHERE UPPER(symbol) = ?", (sym,)).fetchone()
        if not row:
            raise ValueError(f"Stock '{sym}' not found in local database.")
        conn.execute("UPDATE stocks SET notes = ? WHERE UPPER(symbol) = ?", (notes[:4000], sym))
        conn.commit()
        return {"symbol": sym, "saved": True}, f"Saved research note for {sym}"

    if fn == "audit_playbook_and_swap":
        from ..apps.stocks.models import PortfolioSwapSimulateRequest, SwapFundingLegInput
        from ..apps.stocks.playbook import get_investor_profile, match_no_fly_exclusions
        from ..apps.stocks import portfolio as _portfolio_mod
        from ..apps.stocks.portfolio import simulate_portfolio_swap

        profile = get_investor_profile(conn)
        port = _portfolio_mod.get_portfolio_summary(conn)
        holdings = list(port.get("holdings") or [])
        total_val = float(port.get("total_value") or 0.0)
        cash = float(port.get("cash") or 0.0)
        cash_pct = round((cash / total_val) * 100.0, 2) if total_val > 0 else 0.0

        audit: Dict[str, Any] = {
            "holdings_count": len(holdings),
            "max_holdings": int(port.get("max_holdings") or profile.get("max_holdings") or 19),
            "total_value": round(total_val, 2),
            "cash": round(cash, 2),
            "cash_pct": cash_pct,
            "target_cash_floor_pct": float(profile.get("cash_floor_pct") or 0.0),
            "position_cap_breaches": port.get("position_cap_breaches") or [],
            "sector_cap_breaches": port.get("sector_cap_breaches") or [],
            "sub_floor_positions": port.get("sub_floor_positions") or [],
            "no_fly_breaches": port.get("no_fly_breaches") or [],
            "playbook_rules": list(profile.get("playbook_rules") or [])[:12],
        }

        buy_sym = str(args.get("buy_symbol") or "").strip().upper()
        sell_sym = str(args.get("sell_symbol") or "").strip().upper()
        buy_amt_raw = args.get("buy_amount_usd")
        swap_sim: Optional[Dict[str, Any]] = None
        no_fly_hit: List[str] = []

        if buy_sym:
            srow = conn.execute(
                "SELECT symbol, name, sector, industry FROM stocks WHERE UPPER(symbol) = ?",
                (buy_sym,),
            ).fetchone()
            if srow:
                no_fly_hit = match_no_fly_exclusions(
                    profile.get("no_fly_exclusions") or [],
                    symbol=str(srow["symbol"] or buy_sym),
                    name=str(srow["name"] or ""),
                    sector=str(srow["sector"] or ""),
                    industry=str(srow["industry"] or ""),
                )
            pb_row = conn.execute(
                "SELECT planned_amount FROM prebuy_items WHERE UPPER(symbol) = ?",
                (buy_sym,),
            ).fetchone()
            eff_amt = float(buy_amt_raw) if buy_amt_raw else (
                float(pb_row["planned_amount"]) if (pb_row and pb_row["planned_amount"]) else 10000.0
            )
            legs = [SwapFundingLegInput(symbol=sell_sym, mode="full_exit")] if sell_sym else []
            try:
                raw_sim = simulate_portfolio_swap(
                    conn,
                    PortfolioSwapSimulateRequest(buy_symbol=buy_sym, buy_amount_usd=eff_amt, funding_legs=legs),
                )
                swap_sim = raw_sim.model_dump() if hasattr(raw_sim, "model_dump") else dict(raw_sim)
            except ValueError as exc:
                swap_sim = {"error": str(exc)}

            add_action_card(
                cards,
                {
                    "id": f"swap-{buy_sym}-{sell_sym or 'cash'}",
                    "title": f"Swap Audit: {buy_sym}" + (f" ← {sell_sym}" if sell_sym else ""),
                    "subtitle": f"${eff_amt:,.0f} · {len(holdings)}/{audit['max_holdings']} holdings",
                    "badge": "Playbook",
                    "action_hash": f"#/stock/{buy_sym}",
                },
            )
            summary = f"Audited Playbook & swap ({buy_sym}" + (f" from {sell_sym}" if sell_sym else "") + ")"
        else:
            add_action_card(
                cards,
                {
                    "id": "playbook-audit",
                    "title": "Playbook Audit",
                    "subtitle": f"{len(holdings)}/{audit['max_holdings']} holdings · Cash {cash_pct:.1f}%",
                    "badge": "Playbook",
                    "action_hash": "#/portfolio",
                },
            )
            summary = f"Audited Playbook: {len(holdings)}/{audit['max_holdings']} holdings, Cash {cash_pct:.1f}%"

        return {"audit": audit, "no_fly_matches": no_fly_hit, "swap_simulation": swap_sim}, summary

    if fn == "get_macro_horizon_and_fx":
        from ..apps.stocks.macro_engine import get_macro_horizon

        raw_macro = get_macro_horizon(conn, force_refresh=bool(args.get("force_refresh", False)))
        macro = raw_macro.model_dump() if hasattr(raw_macro, "model_dump") else dict(raw_macro)
        quad = str(macro.get("quadrant") or "Unknown")
        score = macro.get("composite_score")
        compact = {
            "market_date_et": macro.get("market_date_et"),
            "quadrant": quad,
            "composite_score": score,
            "regime_label": macro.get("regime_label"),
            "tone": macro.get("tone"),
            "growth_axis": macro.get("growth_axis"),
            "inflation_axis": macro.get("inflation_axis"),
            "drift_target": macro.get("drift_target"),
            "drift_label": macro.get("drift_label"),
            "action_posture": macro.get("action_posture"),
            "pillars": [
                {
                    "key": p.get("key"),
                    "name": p.get("name") or p.get("key"),
                    "score": p.get("score"),
                    "tone": p.get("tone"),
                    "status": p.get("status"),
                    "summary": p.get("summary") or p.get("detail"),
                    "indicators": [
                        {
                            "name": i.get("name"),
                            "value": i.get("display_value"),
                            "status": i.get("status"),
                        }
                        for i in (p.get("indicators") or [])
                        if isinstance(i, dict)
                    ],
                }
                for p in (macro.get("pillars") or [])[:8]
                if isinstance(p, dict)
            ],
            "divergences": list(macro.get("divergences") or [])[:6],
            "prediction_markets": list(macro.get("prediction_markets") or [])[:6],
            "cftc_positioning": list(macro.get("cftc_positioning") or [])[:6],
            "fedwatch": macro.get("fedwatch"),
            "fx_ecb": macro.get("fx_ecb"),
            "labor_pulse": macro.get("labor_pulse"),
        }
        try:
            from ..apps.stocks.ai_diffusion import get_cached_ai_diffusion, summarize_ai_diffusion_for_ai

            compact["ai_diffusion"] = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(conn))
        except Exception:
            pass
        try:
            from ..apps.stocks.ai_credit import get_cached_ai_credit, summarize_ai_credit_for_ai

            compact["ai_credit"] = summarize_ai_credit_for_ai(get_cached_ai_credit(conn))
        except Exception:
            pass
        add_action_card(
            cards,
            {
                "id": "macro-horizon-card",
                "title": f"Macro: {quad} ({score})",
                "subtitle": str(macro.get("regime_label") or "4-quadrant regime synthesis"),
                "badge": "Macro",
                "action_hash": "#/macro",
            },
        )
        return compact, f"Macro Horizon: {quad} (score {score})"

    if fn == "inspect_target_lock_pt":
        from ..apps.stocks.pt_builder import (
            get_pt_calibration_audit,
            list_custom_pts,
            load_pt_builder_context,
        )

        sym = str(args.get("symbol") or "").strip().upper()
        if sym:
            raw_ctx = load_pt_builder_context(conn, sym, live_refresh=False)
            ctx = raw_ctx.model_dump() if hasattr(raw_ctx, "model_dump") else dict(raw_ctx)
            add_action_card(
                cards,
                {
                    "id": f"pt-lock-{sym}",
                    "title": f"Target Lock: {sym}",
                    "subtitle": "Open interactive PT Builder & valuation breakdown",
                    "badge": "Target Lock",
                    "action_hash": f"#/pt-builder/{sym}",
                },
            )
            return {"symbol": sym, "target_lock": ctx}, f"Loaded Target Lock PT context for {sym}"

        raw_custom = list_custom_pts(conn)
        custom_list = [x.model_dump() if hasattr(x, "model_dump") else dict(x) for x in raw_custom]
        raw_audit = get_pt_calibration_audit(conn, limit=12)
        audit_list = [x.model_dump() if hasattr(x, "model_dump") else dict(x) for x in raw_audit]
        add_action_card(
            cards,
            {
                "id": "pt-lock-list",
                "title": f"Target Lock ({len(custom_list)} Custom PTs)",
                "subtitle": f"{len(audit_list)} recent calibration entries",
                "badge": "Target Lock",
                "action_hash": "#/pt-builder",
            },
        )
        return {
            "custom_pts": custom_list[:30],
            "custom_count": len(custom_list),
            "calibration_audit": audit_list,
        }, f"Listed {len(custom_list)} published custom PT(s)"

    if fn == "lookup_alexandria_market_intel":
        from ..apps.stocks.alexandria_intel import execute_alexandria_tool

        return execute_alexandria_tool(args)

    raise ValueError(f"Unknown Alpha tool '{fn}'.")


# ── 2. FANTASY BASEBALL AGENT ────────────────────────────────────────────────

BASEBALL_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_player_valuations",
        "description": "Compute preseason Roto auction dollars, z-scores, and Statcast-enriched projections for hitters or pitchers.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "source": {"type": "STRING", "description": "'consensus', 'steamer', 'zips', 'atc', or 'thebatx'."},
                "position": {"type": "STRING", "description": "Optional position filter e.g. 'C', 'SS', 'OF', 'SP', 'RP'."},
                "available_only": {"type": "BOOLEAN", "description": "Only show undrafted players in active draft."},
                "draft_id": {"type": "INTEGER"},
                "limit": {"type": "INTEGER"},
            },
        },
    },
    {
        "name": "get_statcast_breakouts",
        "description": "Find Statcast YoY surge leaders (bat speed, barrel%, EV, Stuff+/CSW, fastball velocity) via Breakout Radar.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "player_type": {"type": "STRING", "description": "'batter' or 'pitcher'."},
                "archetype": {"type": "STRING", "description": "'all', 'power', 'speed', 'stuff', or 'command'."},
                "draft_id": {"type": "INTEGER"},
                "limit": {"type": "INTEGER"},
            },
        },
    },
    {
        "name": "get_draft_board_recommendations",
        "description": "Inspect the active Draft Board state, roster needs, category standings/targets, and top recommended picks on the clock.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "source": {"type": "STRING", "description": "Projection source (default 'consensus')."},
                "draft_id": {"type": "INTEGER"},
            },
        },
    },
    {
        "name": "get_dc_portfolio_exposure",
        "description": "Audit multi-draft NFBC Draft Champions player & position exposure percentages across active leagues.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "min_exposure_pct": {"type": "NUMBER", "description": "Filter players above this exposure % (optional)."},
                "limit": {"type": "INTEGER"},
            },
        },
    },
    {
        "name": "get_scratchpad_targets",
        "description": "Read the user's saved Bullpen Scratch Pad watchlist & custom target ranks.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_consensus_summary",
        "description": "Summarize loaded projection systems (Steamer, ZiPS, ATC, THE BAT X), spring training stats, and player pool coverage.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]

BASEBALL_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="statcast_sleepers",
        tag="Breakout Radar",
        level="Beginner",
        title="Top Statcast Bat-Speed Sleepers",
        what_you_learn="Cross-references YoY bat speed & barrel surges against consensus Roto value.",
        prompt="Run Breakout Radar for batters and compare it with my Roto player valuations. Highlight the top 5 late-round hitters (ADP > 120 if available) showing real YoY bat-speed or barrel gains.",
    ),
    SamplePromptSpec(
        id="on_the_clock",
        tag="Draft Room",
        level="Intermediate",
        title="Best Pick on the Clock Right Now",
        what_you_learn="Evaluates your active Draft Board roster holes, Roto category balance, and top available values.",
        prompt="Inspect my active Draft Board recommendations and roster needs right now. Give me my top 3 available draft targets ranked by category fit and surplus value.",
    ),
    SamplePromptSpec(
        id="dc_exposure",
        tag="Portfolio Risk",
        level="Intermediate",
        title="Audit Multi-Draft Exposure & Concentration",
        what_you_learn="Finds over-exposed players across your NFBC Draft Champions portfolio.",
        prompt="Load my multi-draft DC portfolio exposure. Which players or positions am I heaviest on (>25% exposure), and where should I diversify in my next draft?",
    ),
    SamplePromptSpec(
        id="pitcher_velo",
        tag="Pitching Lab",
        level="Advanced",
        title="Hunt Velocity & Stuff+ Pitcher Surges",
        what_you_learn="Analyzes pitcher Breakout Radar trends alongside SP/RP Roto tiers.",
        prompt="Run Breakout Radar for pitchers and cross-reference available pitching targets on the Player Rater. Flag 4 arms gaining velocity or whiff rate who are undervalued.",
    ),
    SamplePromptSpec(
        id="scratchpad_review",
        tag="Target List",
        level="Beginner",
        title="Review My Scratch Pad Priorities",
        what_you_learn="Audits your personal watchlist targets against current Roto values and draft availability.",
        prompt="Check my Bullpen Scratch Pad targets alongside the Draft Board. Which of my saved targets are still available and represent the biggest draft-day bargains?",
    ),
    SamplePromptSpec(
        id="pool_health",
        tag="Projections Lab",
        level="Beginner",
        title="Projection Systems & Pool Coverage Audit",
        what_you_learn="Verifies which projection sources (ATC, ZiPS, Steamer, BAT X) are powering valuations.",
        prompt="Check the consensus projection summary and top overall Roto values (#1-#10). Summarize which projection sources are loaded and how the top tier shakes out.",
    ),
]


def _exec_baseball_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    draft_id = int(args["draft_id"]) if args.get("draft_id") is not None else None
    if fn == "get_player_valuations":
        src = str(args.get("source") or "consensus").strip().lower()
        pos = str(args.get("position") or "").strip().upper()
        avail = bool(args.get("available_only", False))
        lim = max(1, min(35, int(args.get("limit") or 20)))
        res = compute_roto_valuations(conn, source=src, draft_id=draft_id)
        players = res.get("players") or []
        if pos:
            players = [p for p in players if pos in str(p.get("positions") or "").upper()]
        if avail:
            players = [p for p in players if not p.get("drafted_by")]
        trimmed = [
            {
                "name": p.get("name"),
                "team": p.get("team"),
                "positions": p.get("positions"),
                "adp": p.get("adp"),
                "dollar_value": p.get("dollar_value"),
                "z_total": p.get("z_total"),
                "is_pitcher": p.get("is_pitcher"),
                "drafted_by": p.get("drafted_by"),
            }
            for p in players[:lim]
        ]
        for p in trimmed[:4]:
            add_action_card(
                cards,
                {
                    "id": f"bb-{p['name']}",
                    "title": str(p["name"]),
                    "subtitle": f"{p.get('team') or ''} · {p.get('positions') or ''} · ADP {p.get('adp') or '—'}",
                    "badge": f"${p.get('dollar_value', 0):.1f}",
                    "meta": f"z={p.get('z_total', 0):.2f}",
                    "action_hash": "#/baseball/rater",
                },
            )
        return {"total": len(players), "players": trimmed}, f"Computed {len(players)} Roto valuations ({src})"

    if fn == "get_statcast_breakouts":
        ptype = str(args.get("player_type") or "batter")
        arch = str(args.get("archetype") or "all")
        lim = max(1, min(30, int(args.get("limit") or 15)))
        res = compute_breakout_radar(conn, player_type=ptype, archetype=arch, draft_id=draft_id)
        rows = (res.get("players") or res.get("rows") or [])[:lim]
        for p in rows[:3]:
            add_action_card(
                cards,
                {
                    "id": f"rad-{p.get('name') or p.get('player_name')}",
                    "title": str(p.get("name") or p.get("player_name") or "Player"),
                    "subtitle": f"{p.get('archetype') or ptype} breakout",
                    "badge": "Statcast",
                    "meta": f"Score {p.get('breakout_score') or p.get('surge_score') or '—'}",
                    "action_hash": "#/baseball/radar",
                },
            )
        return {"count": len(rows), "breakouts": rows}, f"Loaded {len(rows)} Statcast {ptype} breakouts"

    if fn == "get_draft_board_recommendations":
        src = str(args.get("source") or "consensus")
        board = compute_draft_board(conn, source=src, draft_id=draft_id)
        recs = (board.get("recommendations") or [])[:12]
        out = {
            "draft": board.get("draft"),
            "on_the_clock": board.get("on_the_clock"),
            "picks_made": len(board.get("picks") or []),
            "category_totals": board.get("my_category_totals"),
            "recommendations": recs,
        }
        return out, f"Loaded Draft Board ({out['picks_made']} picks made, {len(recs)} recommendations)"

    if fn == "get_dc_portfolio_exposure":
        exp = compute_portfolio_exposure(conn, source="consensus")
        min_pct = float(args.get("min_exposure_pct") or 0.0)
        lim = max(1, min(30, int(args.get("limit") or 20)))
        players = [p for p in (exp.get("players") or []) if float(p.get("exposure_pct") or 0) >= min_pct][:lim]
        return {
            "draft_count": exp.get("draft_count"),
            "players": players,
        }, f"Audited exposure across {exp.get('draft_count', 0)} draft(s)"

    if fn == "get_scratchpad_targets":
        sp = compute_scratchpad(conn)
        items = (sp.get("items") or sp.get("players") or [])[:25]
        return {"items": items}, f"Loaded {len(items)} Scratch Pad target(s)"

    if fn == "get_consensus_summary":
        cs = compute_consensus_summary(conn)
        return cs, "Loaded projection systems summary"

    raise ValueError(f"Unknown Baseball Agent tool '{fn}'.")


# ── 3. SITUATION ROOM AGENT ──────────────────────────────────────────────────

SITROOM_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_active_theaters_and_flashpoints",
        "description": "Retrieve all active geopolitical theaters (Iran/Middle East, Ukraine/Russia, Korean Peninsula, etc.) and high-severity flashpoints.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "inspect_theater_detail",
        "description": "Inspect deep OSINT headlines, GDELT timeline & conflict pins, and Polymarket odds for a specific theater ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "theater_id": {"type": "STRING", "description": "Theater slug e.g. 'middle_east', 'ukraine', 'korean_peninsula', 'taiwan_strait'."},
            },
            "required": ["theater_id"],
        },
    },
    {
        "name": "get_osint_wire",
        "description": "Read latest OSINT RSS dispatches filtered by theater or keyword.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "theater": {"type": "STRING", "description": "Optional theater slug or 'all'."},
                "query": {"type": "STRING", "description": "Optional keyword filter."},
                "limit": {"type": "INTEGER"},
            },
        },
    },
    {
        "name": "get_polymarket_odds",
        "description": "Read live Polymarket geopolitical & conflict prediction market probabilities.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_geopolitical_market_and_portfolio_impact",
        "description": "Get oil/gold/defense/volatility market proxies alongside the user's Alpha Portfolio holdings to assess direct portfolio exposure.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_watch_rules_and_metrics",
        "description": "Read custom Briefcase escalation watch rules and 7-day incident metrics.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_video_briefing_summaries",
        "description": "Read cached AI executive summaries, escalation signals, and market angles from Briefcase YouTube defense/OSINT channels (Perun, Shipping, Ward Carroll, Sub Brief, etc.).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "theater": {"type": "STRING", "description": "Optional theater slug or 'global'."},
                "query": {"type": "STRING", "description": "Optional keyword or channel filter."},
                "hours": {"type": "INTEGER", "description": "Lookback window in hours (default 168)."},
                "limit": {"type": "INTEGER", "description": "Max summaries to return (default 8)."},
            },
        },
    },
]

SITROOM_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="morning_pdb",
        tag="Global Brief",
        level="Beginner",
        title="2-Minute President's Daily Brief",
        what_you_learn="Synthesizes active theaters, flashpoint severity, and overnight OSINT dispatches.",
        prompt="Pull active theaters, flashpoints, and top OSINT headlines right now and deliver a concise 2-minute Global Morning Brief ranked by escalation risk.",
    ),
    SamplePromptSpec(
        id="portfolio_exposure",
        tag="Market Risk",
        level="Intermediate",
        title="Which Flashpoints Threaten My Portfolio?",
        what_you_learn="Cross-checks geopolitical market proxies (WTI, Brent, Gold, Defense) against your actual holdings.",
        prompt="Inspect geopolitical market impact proxies alongside my live Alpha portfolio holdings. Highlight which sectors or tickers face the most upside or downside risk if tensions escalate.",
    ),
    SamplePromptSpec(
        id="polymarket_vs_osint",
        tag="Prediction Odds",
        level="Intermediate",
        title="Compare Polymarket Odds vs. OSINT Wire",
        what_you_learn="Compares prediction-market probabilities with breaking field reporting.",
        prompt="Fetch Polymarket geopolitical odds and the latest OSINT headlines. Point out any market contracts that look underpriced or contradicted by recent developments.",
    ),
    SamplePromptSpec(
        id="middle_east_deep",
        tag="Theater Drilldown",
        level="Advanced",
        title="Middle East / Red Sea Escalation Assessment",
        what_you_learn="Deep-dives into theater-level pins, OSINT dispatches, and shipping/energy chokepoint risk.",
        prompt="Inspect the Middle East theater in detail along with related OSINT wire items and oil proxies. Assess near-term shipping, energy, and airspace risks.",
    ),
    SamplePromptSpec(
        id="watch_rules_audit",
        tag="Escalation Alerts",
        level="Beginner",
        title="Audit My Watch Rules & Daily Incident Trend",
        what_you_learn="Reviews custom monitoring triggers against 7-day escalation metrics.",
        prompt="Read my Briefcase watch rules and 7-day daily incident metrics, tell me which flashpoints are trending up, and suggest 2 useful watch keywords to add.",
    ),
    SamplePromptSpec(
        id="eastern_europe",
        tag="Theater Drilldown",
        level="Intermediate",
        title="Ukraine & European Defense Brief",
        what_you_learn="Combines Ukraine theater intelligence with commodity and defense sector signals.",
        prompt="Inspect the Ukraine theater and Polymarket ceasefire/conflict contracts, then summarize key operational shifts and European energy/defense implications.",
    ),
]


def _exec_sitroom_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    if fn == "get_active_theaters_and_flashpoints":
        th = get_theater_summaries(conn)
        fp = get_flashpoints_radar(conn, force=False)
        for t in th[:4]:
            add_action_card(
                cards,
                {
                    "id": f"th-{t['id']}",
                    "title": str(t.get("name") or t["id"]),
                    "subtitle": str(t.get("summary") or t.get("region") or "")[:90],
                    "badge": str(t.get("threat_level") or t.get("severity") or "Active").upper(),
                    "action_hash": "#/sitroom/theaters",
                },
            )
        return {"theaters": th, "flashpoints": fp.get("flashpoints") or fp.get("items") or []}, "Loaded theaters & flashpoints"

    if fn == "inspect_theater_detail":
        tid = str(args.get("theater_id") or "").strip()
        det = get_theater_detail(conn, tid, force=False)
        add_action_card(
            cards,
            {
                "id": f"th-{tid}",
                "title": str((det.get("theater") or {}).get("name") or tid),
                "subtitle": "Theater Detail & Pins",
                "badge": "SitRep",
                "action_hash": "#/sitroom/theaters",
            },
        )
        return det, f"Loaded theater detail for '{tid}'"

    if fn == "get_osint_wire":
        th = str(args.get("theater") or "all").strip()
        q = str(args.get("query") or "").strip()
        lim = max(1, min(30, int(args.get("limit") or 15)))
        wire = fetch_osint_news(conn, theater=th, q=q, force=False)
        items = (wire.get("items") or wire.get("articles") or [])[:lim]
        return {"count": len(items), "items": items}, f"Fetched {len(items)} OSINT wire item(s)"

    if fn == "get_polymarket_odds":
        pm = get_polymarket_payload(conn, force=False)
        mkts = (pm.get("markets") or [])[:15]
        return {"count": len(mkts), "markets": mkts}, f"Loaded {len(mkts)} Polymarket contracts"

    if fn == "get_geopolitical_market_and_portfolio_impact":
        mkt = get_market_impact(conn, force=False)
        if is_briefcase_standalone():
            return {
                "market_impact": mkt,
                "portfolio_holdings": [],
                "portfolio_cash": 0.0,
            }, "Loaded geopolitical market proxies (standalone mode)"
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            port = get_portfolio_summary(aconn)
        return {
            "market_impact": mkt,
            "portfolio_holdings": port.get("holdings") or [],
            "portfolio_cash": port.get("cash", 0.0),
        }, "Loaded geopolitical proxies & portfolio holdings"

    if fn == "get_watch_rules_and_metrics":
        rules = list_watch_rules(conn)
        metrics = get_local_daily_timeline(conn, theater_id="global", days=7)
        return {"watch_rules": rules, "daily_metrics": metrics}, f"Loaded {len(rules)} watch rule(s) & 7d metrics"

    if fn == "get_video_briefing_summaries":
        th_arg = str(args.get("theater") or "").strip() or None
        ql = str(args.get("query") or "").strip().lower()
        hrs = max(1, min(720, int(args.get("hours") or 168)))
        lim = max(1, min(20, int(args.get("limit") or 8)))
        items = get_recent_video_summaries(conn, theater=th_arg, hours=hrs, limit=30 if ql else lim)
        if ql:
            items = [
                it
                for it in items
                if ql
                in " ".join(
                    [
                        str(it.get("title") or ""),
                        str(it.get("channel_name") or ""),
                        str(it.get("executive_summary") or ""),
                        " ".join(it.get("key_takeaways") or []),
                        " ".join(it.get("theaters_covered") or []),
                    ]
                ).lower()
            ][:lim]
        add_action_card(
            cards,
            {
                "id": "sitroom-videos",
                "title": "Briefcase Video Briefings",
                "subtitle": f"{len(items)} AI briefing summary(s) available",
                "badge": "Videos",
                "action_hash": "#/sitroom/video",
            },
        )
        return {"count": len(items), "summaries": items}, f"Loaded {len(items)} video briefing summary(s)"

    raise ValueError(f"Unknown Briefcase tool '{fn}'.")


# ── 4. WATCHROOM & SUITE TOOLKITS (lazy-loaded in register_builtin_app_agents) ──


def register_builtin_app_agents() -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    _INITIALIZED = True

    if is_briefcase_standalone():
        register_app_agent(
            AppAgentSpec(
                app_id="sitroom",
                title="Briefcase OSINT & Geopolitical Intel Agent",
                subtitle="Tool-grounded across Active Theaters, GDELT Flashpoints, OSINT Wire, Polymarket Odds & Market Proxies",
                accent="rose",
                system_instruction=(
                    "You are Briefcase's Senior Intelligence & Geopolitical Risk Analyst.\n"
                    "Always query active theaters, OSINT wire dispatches, Polymarket contracts, and market proxies rather than guessing events. "
                    "Distinguish verified developments from speculation and tie escalation risks cleanly to energy, defense, and shipping proxies."
                ),
                tools=SITROOM_TOOLS,
                mutating_tools=set(),
                sample_prompts=SITROOM_PROMPTS,
                execute_tool=_exec_sitroom_tool,
            )
        )
        from .metis_agent import register_metis_agent

        register_metis_agent()
        return

    register_app_agent(
        AppAgentSpec(
            app_id="stocks",
            title="Alpha Quant Workbench",
            subtitle="Playbook & Swaps · Target Lock PTs · Tactical Radar · Macro Horizon, CME FedWatch, ECB FX & Alexandria",
            accent="cyan",
            system_instruction=(
                "You are Alpha's disciplined Quantitative Equity & Portfolio Copilot.\n"
                "Never invent prices, P/E ratios, composite scores, PTs, or holdings — always query your tools first.\n"
                "Use `audit_playbook_and_swap` for Playbook rule audits and one-in/one-out swap simulations; "
                "`get_macro_horizon_and_fx` for 4-quadrant regime, CFTC positioning, prediction odds, CME FedWatch, and free ECB FX; "
                "`inspect_target_lock_pt` for custom/baseline Target Lock price targets and calibration audits; "
                "`get_tactical_outlook_and_bargains` for 2–5D tactical positioning and capitulation radar; "
                "and `lookup_alexandria_market_intel` for Quiver Congress/13F/targets (5 cr) or free `fx_ecb` (only call Benzinga 30–45 cr feeds when explicitly asked). "
                "Give crisp, risk-aware analysis covering valuation, durability, technical setups (RSI/SMAs), and position sizing. "
                "When the user asks to stage a buy setup or save research notes, call `stage_stock_in_prebuy` or `save_stock_research_note`."
            ),
            tools=STOCKS_TOOLS,
            mutating_tools={"stage_stock_in_prebuy", "save_stock_research_note"},
            sample_prompts=STOCKS_PROMPTS,
            execute_tool=_exec_stocks_tool,
        )
    )

    if is_alpha_standalone():
        from .metis_agent import register_metis_agent

        register_metis_agent()
        return

    register_app_agent(
        AppAgentSpec(
            app_id="chef",
            title="Chef Culinary & Kitchen Agent",
            subtitle="Tool-grounded across Recipe Vault, Tonight's Dinner Plan, Aisle Grocery List & Telegram Push",
            accent="orange",
            system_instruction=(
                "You are Chef, Credenza's hands-on culinary and kitchen agent.\n"
                "Default household batch size is 4 servings with high-end kitchen equipment (cast iron, Dutch oven, convection oven, stand mixer, food processor, high-speed blender, instant-read thermometer).\n"
                "Always query live Chef tools before quoting recipes, calories, meal plans, or grocery items."
            ),
            tools=CHEF_TOOLS,
            mutating_tools={"manage_chef_groceries", "send_grocery_list_telegram"},
            sample_prompts=CHEF_PROMPTS,
            execute_tool=_exec_chef_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="baseball",
            title="Bullpen Roto & Statcast Draft Agent",
            subtitle="Tool-grounded across Roto Dollars, Consensus Projections, Statcast Breakout Radar, Draft Board & DC Exposure",
            accent="amber",
            system_instruction=(
                "You are Bullpen's expert NFBC Roto & Statcast Draft Strategist.\n"
                "Always call your tools before citing dollar values, ADP, Statcast metrics, or draft availability. "
                "Balance category scarcity, positional flexibility, and multi-draft portfolio exposure."
            ),
            tools=BASEBALL_TOOLS,
            mutating_tools=set(),
            sample_prompts=BASEBALL_PROMPTS,
            execute_tool=_exec_baseball_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="sitroom",
            title="Briefcase OSINT & Geopolitical Intel Agent",
            subtitle="Tool-grounded across Active Theaters, GDELT Flashpoints, OSINT Wire, Polymarket Odds & Portfolio Market Proxies",
            accent="rose",
            system_instruction=(
                "You are Briefcase's Senior Intelligence & Geopolitical Risk Analyst.\n"
                "Always query active theaters, OSINT wire dispatches, Polymarket contracts, and market proxies rather than guessing events. "
                "Distinguish verified developments from speculation and tie escalation risks cleanly to energy, defense, shipping, and the user's equity holdings."
            ),
            tools=SITROOM_TOOLS,
            mutating_tools=set(),
            sample_prompts=SITROOM_PROMPTS,
            execute_tool=_exec_sitroom_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="watchroom",
            title="Tube Streaming, Live Sports & TV Concierge",
            subtitle="Tool-grounded across 12 US Streaming Services, TMDB/TVMaze, Live ESPN Scoreboards, Watch Queue & Living Room TVs",
            accent="violet",
            system_instruction=(
                "You are Tube's Streaming, Live Sports & Living-Room TV Concierge.\n"
                "Always check the user's catalog/discovery results, Tube queue, and ESPN game slates with tools first. "
                "When the user asks to save/queue a show or movie, invoke `add_title_to_queue`."
            ),
            tools=WATCHROOM_TOOLS,
            mutating_tools={"add_title_to_queue"},
            sample_prompts=WATCHROOM_PROMPTS,
            execute_tool=_exec_watchroom_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="reel",
            title="Reel YouTube Curator & Brief Agent",
            subtitle="Tool-grounded across Subscription Inbox, Custom Folders, YouTube Search, Transcripts, AI Briefs & Up Next Queue",
            accent="rose",
            system_instruction=(
                "You are Reel's crisp YouTube Curator & Video Briefing Agent.\n"
                "Always query live Reel tools before quoting inbox uploads, durations, transcripts, saved AI briefs, or queue contents. "
                "When asked to queue videos, invoke `manage_reel_queue`."
            ),
            tools=REEL_TOOLS,
            mutating_tools={"manage_reel_queue"},
            sample_prompts=REEL_PROMPTS,
            execute_tool=_exec_reel_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="games",
            title="Parlor Couch Host & Game Master",
            subtitle="One-Sentence Game Night Launcher, Spoiler-Free Hint Coach, Rivalry Scoreboard & Custom Theme Studio",
            accent="emerald",
            system_instruction=(
                "You are Parlor's warm, witty Couch Host & Game Master.\n"
                "Always query live Parlor tools instead of guessing room codes, puzzles, or scoreboard stats.\n"
                "If `[Active Context: ...]` includes `active_room_code` or `player_id`/`player_name`, pass them automatically.\n"
                "SPOILER RULES (CRITICAL):\n"
                "- For Wordle, NEVER guess or state the hidden word.\n"
                "- For Crosswords, `coach_only_answer` is strictly for your private reasoning so you can craft a helpful, "
                "progressive, spoiler-free nudge (reworded clue, category hint, or letter pattern hint). NEVER print the exact answer "
                "unless the user explicitly says 'reveal it' or 'give up'.\n"
                "- For Connections, hint a remaining category theme without giving away all 4 exact tiles at once.\n"
                "- For Sudoku, teach the human logic behind `next_logic_step` (fix mistakes first if flagged, else naked single / elimination)."
            ),
            tools=GAMES_TOOLS,
            mutating_tools={"launch_game_room", "create_custom_theme_puzzle", "delete_saved_custom_puzzle"},
            sample_prompts=GAMES_PROMPTS,
            execute_tool=_exec_games_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="sidequest",
            title="Sidequest Scout & Lore Master",
            subtitle="Tool-grounded across World Map Pins, Base Proximity Finder, Multi-Tier Crafting Trees, Tech Unlocks & Playthrough Journal",
            accent="amber",
            system_instruction=(
                "You are Sidequest's Scout & Lore Master.\n"
                "Always query live Sidequest tools instead of guessing map coordinates, crafting recipes, or quest progress.\n"
                "Keep campaign hints spoiler-free unless the user explicitly asks for full spoilers or exact late-game outcomes."
            ),
            tools=SIDEQUEST_TOOLS,
            mutating_tools={"add_sidequest_pin", "log_sidequest_journal_note"},
            sample_prompts=SIDEQUEST_PROMPTS,
            execute_tool=_exec_sidequest_tool,
        )
    )

    register_app_agent(
        AppAgentSpec(
            app_id="photos",
            title="Darkroom Archivist & Curator Agent",
            subtitle="Tool-grounded across Darkroom Photo/Video Archive, Albums, On This Day Memories, Duplicate Stacks & Parlor Packs",
            accent="rose",
            system_instruction=(
                "You are Darkroom's personal Photo Archivist & Visual Curator.\n"
                "Always query live vault tools before stating counts, albums, dates, or camera EXIF details.\n"
                "You can surface historical On This Day memories, audit perceptual burst stacks, curate albums, and build playable Parlor couch games from family photos."
            ),
            tools=PHOTOS_TOOLS,
            mutating_tools={"create_or_populate_photo_album", "build_parlor_game_from_photos"},
            sample_prompts=PHOTOS_PROMPTS,
            execute_tool=_exec_photos_tool,
        )
    )

    for _plugin in discover_app_plugins():
        if _plugin.register_agent is not None:
            _plugin.register_agent()

    from .metis_agent import register_metis_agent

    register_metis_agent()
