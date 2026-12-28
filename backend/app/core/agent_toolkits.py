from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Tuple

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
        id="garp_breakouts",
        tag="Screening",
        level="Beginner",
        title="Find Top GARP & Score Leaders",
        what_you_learn="Screens your SQLite universe by composite score, valuation, growth, and RSI setup.",
        prompt="Screen my watchlist for the top 8 highest-scoring non-benchmark stocks, compare their forward P/E, PEG, RSI-14, and price-target upside, and highlight the cleanest risk/reward entries.",
    ),
    SamplePromptSpec(
        id="portfolio_audit",
        tag="Portfolio Risk",
        level="Beginner",
        title="Audit My Portfolio Concentration & Cash",
        what_you_learn="Cross-checks live holdings, sector weights, cash buffer, and Pre-Buy candidates.",
        prompt="Load my Portfolio and Pre-Buy Pad. Audit sector concentration, biggest winners/losers, cash allocation, and suggest which Pre-Buy candidate best diversifies what I already own.",
    ),
    SamplePromptSpec(
        id="stage_setup",
        tag="Execution",
        level="Intermediate",
        title="Evaluate Two Tickers & Stage the Winner",
        what_you_learn="Compares fundamentals/technicals/catalysts side-by-side and writes a Pre-Buy plan directly to the DB.",
        prompt="Inspect AAPL and MSFT in detail, compare their composite score, forward valuation, durability, and technical trend, and stage the stronger setup in my Pre-Buy Pad with a realistic target entry and stop loss.",
    ),
    SamplePromptSpec(
        id="insider_clusters",
        tag="Insider Flow",
        level="Intermediate",
        title="Check Insider Buying & Macro Pulse",
        what_you_learn="Combines SEC Form 4 insider activity with macro market sentiment indicators.",
        prompt="Pull the latest macro market sentiment signals and recent Form 4 insider transactions, then cross-check if any notable insider purchases overlap with high-scoring stocks in my universe.",
    ),
    SamplePromptSpec(
        id="oversold_quality",
        tag="Technical Pullbacks",
        level="Advanced",
        title="Hunt Oversold High-Durability Pullbacks",
        what_you_learn="Finds quality businesses trading near oversold RSI levels with intact 200-day trends.",
        prompt="Screen my watchlist for stocks with composite score >= 60 and inspect the ones with lower RSI-14 or pullback setups near key SMAs. Rank the top 3 turnaround candidates with bull/base/bear targets.",
    ),
    SamplePromptSpec(
        id="thesis_note",
        tag="Research Memo",
        level="Beginner",
        title="Write & Save a Concise Stock Thesis",
        what_you_learn="Builds a structured bull/bear summary from DB metrics and saves it to the stock's note field.",
        prompt="Inspect NVDA (or my top portfolio holding), check its valuation, growth, durability, and catalyst dates, write a 4-bullet investment thesis with key risks, and save it to the ticker's research notes.",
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
        port = get_portfolio_summary(conn)
        return {
            "market_impact": mkt,
            "portfolio_holdings": port.get("holdings") or [],
            "portfolio_cash": port.get("cash_balance", 0.0),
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
                "action_hash": "#/sitroom/videos",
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
            title="Alpha Quant & Portfolio Agent",
            subtitle="Tool-grounded across Watchlist Scoring, Technicals, SEC Form 4 Insiders, Macro Signals & Pre-Buy Pad",
            accent="cyan",
            system_instruction=(
                "You are Alpha's disciplined Quantitative Equity & Portfolio Copilot.\n"
                "Never invent prices, P/E ratios, composite scores, or holdings — always query your tools first.\n"
                "Give crisp, risk-aware analysis covering valuation, durability, technical setups (RSI/SMAs), and position sizing. "
                "When discussing near-term timing, market open direction, or extended-hours moves, check `get_insider_and_market_pulse` for live 23x5 US futures (`opening_tape`) and `get_portfolio_and_prebuy` for extended-hours P&L and pre-market buy-zone triggers. "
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
