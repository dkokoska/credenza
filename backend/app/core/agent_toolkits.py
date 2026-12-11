from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Tuple

from ..apps.baseball.valuation import (
    compute_breakout_radar,
    compute_consensus_summary,
    compute_draft_board,
    compute_portfolio_exposure,
    compute_roto_valuations,
    compute_scratchpad,
)
from ..apps.essays.service import (
    compute_stylometrics,
    get_essay_insights,
    get_submission,
    list_assignments,
    list_rubrics,
    list_submissions,
)
from ..apps.games.ai_themes import generate_custom_theme_puzzle
from ..apps.games.db import (
    delete_custom_puzzle,
    get_games_connection,
    get_scoreboard_summary,
    list_active_rooms,
    list_custom_puzzles,
    list_game_history,
    load_room,
    save_custom_puzzle,
)
from ..apps.games.puzzles import (
    get_sudoku_hint,
    list_crossword_themes,
    list_picture_packs,
)
from ..apps.games.rooms import create_room
from ..apps.sidequest.db import (
    add_journal_entry as sq_add_journal_entry,
    compute_crafting_plan as sq_compute_crafting_plan,
    create_pin as sq_create_pin,
    find_nearest_resources as sq_find_nearest_resources,
    get_sidequest_connection,
    get_workspace as sq_get_workspace,
    list_games as sq_list_games,
)
from ..apps.sitroom.intel import (
    fetch_osint_news,
    get_flashpoints_radar,
    get_market_impact,
    get_theater_detail,
    get_theater_summaries,
)
from ..apps.sitroom.polymarket import get_polymarket_payload
from ..apps.sitroom.watches import get_local_daily_timeline, list_watch_rules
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
from ..apps.watchroom.catalog import discover_catalog, search_catalog
from ..apps.watchroom.sports import get_league_scoreboard, get_my_teams_slate, list_favorite_teams
from .agent_runtime import AppAgentSpec, SamplePromptSpec, add_action_card, register_app_agent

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

    raise ValueError(f"Unknown Briefcase tool '{fn}'.")


# ── 4. WATCHROOM AGENT ───────────────────────────────────────────────────────

WATCHROOM_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_streaming_titles",
        "description": "Search movies and TV shows by title across TMDB / TVMaze.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Movie or TV series name."},
                "media_type": {"type": "STRING", "description": "'all', 'movie', or 'tv'."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "discover_on_my_services",
        "description": "Discover trending/top-rated movies or shows available on the user's enabled US streaming subscriptions.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "media_type": {"type": "STRING", "description": "'all', 'movie', or 'tv'."},
                "service": {"type": "STRING", "description": "'all' or service id e.g. 'netflix', 'max', 'hulu', 'prime', 'appletv', 'disney', 'peacock', 'paramount'."},
                "genre": {"type": "STRING", "description": "Optional genre name e.g. 'Thriller', 'Comedy', 'Sci-Fi', 'Drama'."},
            },
        },
    },
    {
        "name": "get_watch_queue",
        "description": "Read the user's current Tube queue (Up Next, Want to Watch, Completed ratings & notes).",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "add_title_to_queue",
        "description": "Add a movie or TV series into the user's Tube queue.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {"type": "STRING"},
                "media_type": {"type": "STRING", "description": "'movie' or 'tv'."},
                "status": {"type": "STRING", "description": "'want' or 'watching'."},
                "notes": {"type": "STRING"},
            },
            "required": ["title", "media_type"],
        },
    },
    {
        "name": "get_live_sports_and_favorites",
        "description": "Check tonight's live/upcoming ESPN games for the user's favorite teams or a specific league scoreboard (MLB, NHL, NFL, NCAA, IndyCar) with streaming service tags.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "league": {"type": "STRING", "description": "'my_teams' (default), 'all', 'nhl', 'mlb', 'nfl', 'ncaafb', 'ncaabb', 'indycar'."},
            },
        },
    },
    {
        "name": "list_living_room_tv_devices",
        "description": "List paired Fire TV & Google TV Streamer devices saved in Tube.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]

WATCHROOM_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="movie_tonight",
        tag="Movie Night",
        level="Beginner",
        title="Pick & Queue a Movie for Tonight",
        what_you_learn="Checks your enabled streaming services + queue history and adds a top match.",
        prompt="Discover top-rated thriller or mystery movies currently streaming on my enabled services, compare them against my Tube queue so we don't repeat anything, and recommend the best 3 picks.",
    ),
    SamplePromptSpec(
        id="sports_tonight",
        tag="Live Sports",
        level="Beginner",
        title="What Games Are On Tonight & Where to Stream?",
        what_you_learn="Pulls live ESPN schedules for your favorite teams mapped to your subscriptions.",
        prompt="Check live and upcoming games for my favorite sports teams plus today's top national matchups, and tell me exact start times and which streaming apps carry them.",
    ),
    SamplePromptSpec(
        id="binge_series",
        tag="TV Series",
        level="Intermediate",
        title="Recommend a Weekend Sci-Fi / Drama Binge",
        what_you_learn="Searches streaming catalogs and ranks acclaimed series on your active subscriptions.",
        prompt="Find top sci-fi or prestige drama series on my subscribed streaming platforms that pair well with Severance or Andor, and summarize episode counts and ratings.",
    ),
    SamplePromptSpec(
        id="queue_triage",
        tag="Backlog",
        level="Beginner",
        title="Triage My Watchlist Queue",
        what_you_learn="Organizes your saved movies/shows by mood and runtime so choosing takes 10 seconds.",
        prompt="Inspect everything sitting in my Tube queue right now and group it into: (1) Quick Tonight Watches, (2) Weekend Binges, and (3) Hidden Gems I haven't started yet.",
    ),
    SamplePromptSpec(
        id="search_and_queue",
        tag="Action",
        level="Intermediate",
        title="Find a Title & Add It to My Queue",
        what_you_learn="Searches TMDB/TVMaze metadata and saves a title directly to Tube.",
        prompt="Search for 'Severance' and 'Fallout', summarize where each streams and how they're rated, and add the one not yet in my queue as 'want' to watch.",
    ),
    SamplePromptSpec(
        id="tv_setup_check",
        tag="Living Room",
        level="Beginner",
        title="Check Paired Living Room TVs & Active Apps",
        what_you_learn="Audits saved Fire TV / Google TV Streamer devices alongside your active services.",
        prompt="List my paired living room TV devices and suggest the best live sports or new releases to launch tonight.",
    ),
]


def _exec_watchroom_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    if fn == "search_streaming_titles":
        q = str(args.get("query") or "").strip()
        mt = str(args.get("media_type") or "all").strip()
        res = search_catalog(conn, q=q, media_type=mt)
        items = (res.get("items") or [])[:12]
        for it in items[:4]:
            add_action_card(
                cards,
                {
                    "id": f"wr-{it.get('external_id') or it.get('title')}",
                    "title": str(it.get("title") or "Title"),
                    "subtitle": f"{str(it.get('media_type') or '').upper()} · {it.get('year') or ''} · ★{it.get('rating') or '—'}",
                    "badge": str(it.get("source") or "Catalog"),
                    "action_hash": "#/watchroom/discover",
                },
            )
        return {"count": len(items), "items": items}, f"Found {len(items)} title(s) matching '{q}'"

    if fn == "discover_on_my_services":
        mt = str(args.get("media_type") or "all").strip()
        svc = str(args.get("service") or "all").strip()
        genre = str(args.get("genre") or "").strip()
        res = discover_catalog(conn, media_type=mt, service=svc, genre=genre, page=1, force=False)
        items = (res.get("items") or [])[:15]
        for it in items[:4]:
            add_action_card(
                cards,
                {
                    "id": f"disc-{it.get('external_id') or it.get('title')}",
                    "title": str(it.get("title") or "Title"),
                    "subtitle": f"{', '.join((it.get('services') or [])[:3]) or 'Streaming'} · ★{it.get('rating') or '—'}",
                    "badge": str(it.get("media_type") or "tv").upper(),
                    "action_hash": "#/watchroom/discover",
                },
            )
        return {"mode": res.get("catalog_mode"), "count": len(items), "items": items}, f"Discovered {len(items)} streaming titles"

    if fn == "get_watch_queue":
        rows = conn.execute("SELECT * FROM watchroom_queue ORDER BY updated_at DESC LIMIT 40").fetchall()
        items = [dict(r) for r in rows]
        return {"count": len(items), "queue": items}, f"Loaded {len(items)} queued title(s)"

    if fn == "add_title_to_queue":
        title = str(args.get("title") or "").strip()
        mt = str(args.get("media_type") or "tv").strip().lower()
        status = str(args.get("status") or "want").strip().lower()
        notes = str(args.get("notes") or "").strip()
        if not title:
            raise ValueError("title is required.")
        ext_id = f"agent-{abs(hash(title.lower() + mt)) % 10000000}"
        try:
            hit = search_catalog(conn, q=title, media_type=mt).get("items") or []
            if hit:
                best = hit[0]
                ext_id = str(best.get("external_id") or ext_id)
                mt = str(best.get("media_type") or mt)
                title = str(best.get("title") or title)
        except Exception:
            pass
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO watchroom_queue (source, media_type, external_id, title, status, notes, updated_at)
            VALUES ('agent', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, media_type, external_id) DO UPDATE SET
              status = excluded.status,
              notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE watchroom_queue.notes END,
              updated_at = excluded.updated_at
            """,
            (mt, ext_id, title, status, notes, now),
        )
        conn.commit()
        add_action_card(
            cards,
            {
                "id": f"q-{ext_id}",
                "title": title,
                "subtitle": f"Added to Tube Queue ({status})",
                "badge": "Queued",
                "action_hash": "#/watchroom/queue",
            },
        )
        return {"title": title, "media_type": mt, "status": status}, f"Queued '{title}' ({mt})"

    if fn == "get_live_sports_and_favorites":
        lg = str(args.get("league") or "my_teams").strip().lower()
        favs = list_favorite_teams(conn)
        if lg == "my_teams":
            slate = get_my_teams_slate(conn, force=False)
            return {"favorites": favs, "slate": slate}, f"Loaded slate for {len(favs)} favorite team(s)"
        sb = get_league_scoreboard(conn, league=lg, force=False)
        return {"favorites": favs, "scoreboard": sb}, f"Loaded ESPN {lg.upper()} scoreboard"

    if fn == "list_living_room_tv_devices":
        devs = conn.execute("SELECT id, name, device_type, host, port, is_default, last_connected_at FROM watchroom_tv_devices").fetchall()
        subs = conn.execute("SELECT service_id, display_name, enabled FROM watchroom_subscriptions WHERE enabled = 1").fetchall()
        return {
            "devices": [dict(d) for d in devs],
            "enabled_subscriptions": [dict(s) for s in subs],
        }, f"Listed {len(devs)} TV device(s) & {len(subs)} active service(s)"

    raise ValueError(f"Unknown Tube Agent tool '{fn}'.")


# ── 5. ESSAY GRADER AGENT ────────────────────────────────────────────────────

ESSAYS_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_rubrics_and_assignments",
        "description": "List all saved Inkwell rubrics (criteria & point scales) and classroom writing assignments.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_class_performance_insights",
        "description": "Retrieve aggregated rubric criterion averages, recurring writing error categories, and trends across graded student essays.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "assignment_id": {"type": "INTEGER", "description": "Optional assignment ID filter."},
                "student_name": {"type": "STRING", "description": "Optional student name filter."},
                "class_period": {"type": "STRING", "description": "Optional class period filter."},
            },
        },
    },
    {
        "name": "list_graded_submissions",
        "description": "List recently graded student essay submissions with total scores, letter grades, and metadata.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "assignment_id": {"type": "INTEGER"},
                "limit": {"type": "INTEGER"},
            },
        },
    },
    {
        "name": "inspect_submission_detail",
        "description": "Inspect criterion scores, annotated strengths/gaps, teacher overrides, and stylometric stats for a specific submission ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "submission_id": {"type": "INTEGER"},
            },
            "required": ["submission_id"],
        },
    },
    {
        "name": "analyze_sample_writing_stylometrics",
        "description": "Run objective readability, sentence variety (burstiness), vocabulary diversity, and transition metrics on any writing passage.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "essay_text": {"type": "STRING"},
                "grade_level": {"type": "STRING", "description": "e.g. 'Middle School', 'High School', 'College'."},
            },
            "required": ["essay_text"],
        },
    },
]

ESSAYS_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="class_diagnosis",
        tag="Class Insights",
        level="Beginner",
        title="Diagnose Top 3 Class Writing Weaknesses",
        what_you_learn="Aggregates criterion-level rubric scores and error patterns across student essays.",
        prompt="Pull my assignments and class performance insights right now. Identify the 3 lowest-scoring rubric areas or most common writing errors across graded essays and explain how to address them.",
    ),
    SamplePromptSpec(
        id="mini_lesson",
        tag="Instruction",
        level="Intermediate",
        title="Build a 15-Minute Targeted Mini-Lesson",
        what_you_learn="Turns class analytics directly into an actionable bell-ringer + model revision exercise.",
        prompt="Inspect my class performance insights to find our biggest weakness, then design a crisp 15-minute mini-lesson (learning target, 1 weak vs. strong example, and a 5-minute peer-revision drill).",
    ),
    SamplePromptSpec(
        id="rubric_alignment",
        tag="Rubric Design",
        level="Beginner",
        title="Audit My Saved Rubrics & Assignments",
        what_you_learn="Checks point weights, criterion clarity, and assignment coverage.",
        prompt="List all my saved rubrics and assignments. Highlight which rubrics emphasize argument/evidence vs. journalism/mechanics and suggest one practical improvement to my primary rubric.",
    ),
    SamplePromptSpec(
        id="recent_essays",
        tag="Feedback Coaching",
        level="Intermediate",
        title="Review Recent Graded Essays & Conference Talking Points",
        what_you_learn="Turns criterion feedback into encouraging 1-on-1 student writing conference notes.",
        prompt="List my recent graded essay submissions, inspect the lowest- or most-interesting submission in detail, and draft 3 specific, encouraging 1-on-1 conference talking points for that student.",
    ),
    SamplePromptSpec(
        id="readability_check",
        tag="Stylometrics",
        level="Beginner",
        title="Analyze Sentence Variety & Readability of a Sample",
        what_you_learn="Uses Inkwell's local stylometric engine to measure burstiness and vocabulary richness.",
        prompt="Run stylometrics on a typical middle-school/high-school paragraph and show me how you diagnose repetitive sentence openings and flat pacing.",
    ),
    SamplePromptSpec(
        id="differentiation",
        tag="Differentiation",
        level="Advanced",
        title="Group Students by Rubric Need for Small-Group Stations",
        what_you_learn="Uses submission breakdowns to cluster instructional support.",
        prompt="Analyze recent graded submissions and insights to propose 3 targeted small-group writing stations (e.g. Claim/Thesis Clarity, Evidence Integration, Conventions & Polish).",
    ),
]


def _exec_essays_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    if fn == "list_rubrics_and_assignments":
        rubrics = list_rubrics(conn)
        assignments = list_assignments(conn)
        for a in assignments[:3]:
            add_action_card(
                cards,
                {
                    "id": f"asgn-{a['id']}",
                    "title": str(a.get("title") or f"Assignment #{a['id']}"),
                    "subtitle": f"Rubric: {a.get('rubric_id') or 'default'} · {a.get('grade_level') or ''}",
                    "badge": "Assignment",
                    "action_hash": "#/essays/assignments",
                },
            )
        return {"rubrics": rubrics, "assignments": assignments}, f"Loaded {len(rubrics)} rubric(s) & {len(assignments)} assignment(s)"

    if fn == "get_class_performance_insights":
        aid = int(args["assignment_id"]) if args.get("assignment_id") is not None else None
        stu = str(args.get("student_name") or "").strip() or None
        per = str(args.get("class_period") or "").strip() or None
        ins = get_essay_insights(conn, scope="assignment" if aid else "overall", assignment_id=aid, class_period=per, student_name=stu)
        return ins, "Computed class rubric & error analytics"

    if fn == "list_graded_submissions":
        aid = int(args["assignment_id"]) if args.get("assignment_id") is not None else None
        lim = max(1, min(30, int(args.get("limit") or 15)))
        subs = list_submissions(conn)
        if aid is not None:
            subs = [s for s in subs if s.get("assignment_id") == aid]
        trimmed = [
            {
                "id": s.get("id"),
                "student_name": s.get("student_name"),
                "essay_title": s.get("essay_title"),
                "assignment_id": s.get("assignment_id"),
                "overall_pct": s.get("overall_pct"),
                "letter_grade": s.get("letter_grade"),
                "created_at": s.get("created_at"),
            }
            for s in subs[:lim]
        ]
        for s in trimmed[:3]:
            add_action_card(
                cards,
                {
                    "id": f"sub-{s['id']}",
                    "title": f"{s.get('student_name') or 'Student'} — {s.get('essay_title') or 'Essay'}",
                    "subtitle": f"Score {s.get('overall_pct', 0):.1f}% ({s.get('letter_grade') or '—'})",
                    "badge": "Submission",
                    "action_hash": "#/essays/history",
                },
            )
        return {"count": len(trimmed), "submissions": trimmed}, f"Listed {len(trimmed)} graded submission(s)"

    if fn == "inspect_submission_detail":
        sid = int(args["submission_id"])
        sub = get_submission(conn, sid)
        return sub, f"Inspected submission #{sid} ({sub.get('student_name') or 'Student'})"

    if fn == "analyze_sample_writing_stylometrics":
        txt = str(args.get("essay_text") or "").strip()
        gl = str(args.get("grade_level") or "Middle School").strip()
        res = compute_stylometrics(txt, grade_level=gl)
        return res, f"Analyzed {res.get('word_count', 0)} words"

    raise ValueError(f"Unknown Inkwell tool '{fn}'.")


# ── 6. GAMEROOM GAME MASTER AGENT ────────────────────────────────────────────

GAMES_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_active_game_rooms",
        "description": "List open/active Parlor Wi-Fi rooms with their 4-letter codes, titles, game types, and joined players.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "launch_game_room",
        "description": (
            "Create and launch a live Parlor Wi-Fi room for any of the 7 games "
            "(connections, crossword, spectrum, sudoku, trivia, wordhunt, wordle) and return a clickable join card."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {
                    "type": "STRING",
                    "description": "One of: connections, crossword, spectrum, sudoku, trivia, wordhunt, wordle.",
                },
                "mode": {
                    "type": "STRING",
                    "description": "Game mode: 'coop' or 'race' (sudoku/wordle/connections); 'coop' (crossword/spectrum); 'duel' (trivia/wordhunt).",
                },
                "difficulty": {
                    "type": "STRING",
                    "description": "Sudoku: easy|medium|hard|expert. Crossword: easy|medium|hard.",
                },
                "player_id": {"type": "STRING", "description": "Optional creator player_id from active context."},
                "player_name": {"type": "STRING", "description": "Optional creator display name."},
                "size": {
                    "type": "STRING",
                    "description": "Crossword size: mini, midi, quick, standard, or sunday.",
                },
                "daily": {"type": "BOOLEAN", "description": "Use today's daily seed (sudoku, crossword, wordle, connections)."},
                "picture_pack_index": {
                    "type": "INTEGER",
                    "description": "0-based curated Picture Crossword pack index (see list_builtin_packs).",
                },
                "custom_puzzle_id": {
                    "type": "INTEGER",
                    "description": "Optional saved custom puzzle ID to launch.",
                },
                "category": {
                    "type": "STRING",
                    "description": "Trivia category: mixed, movies_tv, food_travel, science_nature, sports_history, or geography.",
                },
                "count": {"type": "INTEGER", "description": "Number of Trivia questions (e.g. 8)."},
                "rounds": {"type": "INTEGER", "description": "Number of Spectrum cards (e.g. 10)."},
                "board_size": {"type": "INTEGER", "description": "Word Hunt grid size: 4 (classic) or 5 (Big Boggle)."},
                "duration_seconds": {"type": "INTEGER", "description": "Word Hunt round duration in seconds: 60, 120, or 180."},
                "total_rounds": {"type": "INTEGER", "description": "Word Hunt format: 1 (single) or 3 (Best of 3)."},
                "custom_word": {"type": "STRING", "description": "Optional 5-letter target word for Custom Wordle."},
            },
            "required": ["game_type"],
        },
    },
    {
        "name": "inspect_room_for_hints",
        "description": (
            "Inspect a live Parlor board for spoiler-free hint coaching. "
            "Returns visible board state, logical Sudoku steps, masked Crossword clue patterns, "
            "or remaining Connections theme names without revealing raw answers to Wordle/Trivia/Spectrum."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "room_code": {"type": "STRING", "description": "4-letter room code to inspect."},
                "player_id": {"type": "STRING", "description": "Optional player_id for race/duel views."},
                "clue_number": {"type": "INTEGER", "description": "Optional Crossword clue number to focus on."},
                "direction": {"type": "STRING", "description": "Optional Crossword direction ('across' or 'down')."},
            },
            "required": ["room_code"],
        },
    },
    {
        "name": "get_scoreboard_and_history",
        "description": "Fetch overall Parlor scoreboard summary (total games, co-op wins, ties, player wins) and recent match log.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {"type": "INTEGER", "description": "Recent match rows to include (default 25, max 50)."},
            },
        },
    },
    {
        "name": "list_builtin_packs",
        "description": "List all built-in Crossword themes and curated Picture Crossword packs (with their pack indices).",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "list_saved_custom_puzzles",
        "description": "List saved AI/custom puzzles stored in Parlor, optionally filtered by game_type.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {"type": "STRING", "description": "Optional filter: crossword, connections, trivia, or spectrum."},
            },
        },
    },
    {
        "name": "create_custom_theme_puzzle",
        "description": (
            "Generate a brand-new custom themed puzzle via Gemini for crossword, connections, trivia, or spectrum, "
            "save it to the library, and optionally launch an active room right away."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {"type": "STRING", "description": "crossword, connections, trivia, or spectrum."},
                "theme": {"type": "STRING", "description": "Topic, inside joke, place, movie, or concept."},
                "size": {"type": "STRING", "description": "Crossword size: mini, midi, quick, standard, sunday (default midi)."},
                "difficulty": {"type": "STRING", "description": "Crossword difficulty: easy, medium, or hard."},
                "include_picture": {"type": "BOOLEAN", "description": "Fetch a Wikipedia topic image to weave into the puzzle."},
                "picture_query": {"type": "STRING", "description": "Specific Wikipedia photo subject (defaults to theme)."},
                "hide_caption": {"type": "BOOLEAN", "description": "Hide photo caption until solved (default true)."},
                "launch_immediately": {"type": "BOOLEAN", "description": "Also create an active room with the new puzzle (default true)."},
                "player_id": {"type": "STRING"},
                "player_name": {"type": "STRING"},
            },
            "required": ["game_type", "theme"],
        },
    },
    {
        "name": "delete_saved_custom_puzzle",
        "description": "Delete a saved custom puzzle from the Parlor library by its integer ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "puzzle_id": {"type": "INTEGER", "description": "Custom puzzle ID to remove."},
            },
            "required": ["puzzle_id"],
        },
    },
]

GAMES_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="gm-date-night",
        tag="1 · Game Night Launcher",
        level="Beginner",
        title="Plan a 2-Game Cozy Date Night",
        what_you_learn="Launches multiple live Parlor boards in one request and gives clickable join cards.",
        prompt=(
            "Plan a 2-game cozy date night: first inspect built-in picture packs, then launch a 9x9 Medium "
            "Picture Crossword AND a 4x4 Connections Co-op room, and give us clickable join cards for both."
        ),
    ),
    SamplePromptSpec(
        id="gm-hint-coach",
        tag="2 · Spoiler-Free Coach",
        level="Intermediate",
        title="Nudge Us on Our Active Board",
        what_you_learn="Reads live Crossword, Sudoku, Wordle, or Connections state and gives progressive hints without spoiling answers.",
        prompt=(
            "Inspect my currently active Parlor board (or list open rooms if none is set) and give us a "
            "gentle, spoiler-free nudge for our next move — do NOT reveal the raw answer."
        ),
    ),
    SamplePromptSpec(
        id="gm-scoreboard",
        tag="3 · Couch Rivalry",
        level="Beginner",
        title="Recap Scoreboard & Suggest a Rematch",
        what_you_learn="Analyzes head-to-head match history, fastest finishes, ties, and streaks.",
        prompt=(
            "Check our Parlor scoreboard and recent match log. Summarize head-to-head wins, co-op streaks, "
            "fastest solves, and recommend what game we should play next."
        ),
    ),
    SamplePromptSpec(
        id="gm-custom-studio",
        tag="4 · Custom Puzzle Studio",
        level="Advanced",
        title="Build a Custom Picture Crossword & Launch",
        what_you_learn="Generates a personalized AI theme puzzle with a linked Wikipedia mystery photo and launches a live room.",
        prompt=(
            "Build a custom 9x9 Medium Picture Crossword themed around 'Space Exploration' featuring a mystery photo "
            "of the 'James Webb Space Telescope' (caption hidden until solved), save it, and launch a live room right away."
        ),
    ),
]


def _exec_games_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    gconn = get_games_connection()
    try:
        if fn == "list_active_game_rooms":
            rooms = list_active_rooms(gconn, limit=30)
            for rm in rooms[:4]:
                pnames = ", ".join(p["name"] for p in (rm.get("players") or [])) or "Waiting"
                add_action_card(
                    cards,
                    {
                        "id": f"room-{rm['room_code']}",
                        "title": rm["title"] or rm["game_type"].title(),
                        "subtitle": f"{rm['game_type'].upper()} · {rm['mode']} · {pnames}",
                        "badge": rm["room_code"],
                        "action_hash": f"#/games?room={rm['room_code']}",
                    },
                )
            return {"count": len(rooms), "rooms": rooms}, f"Found {len(rooms)} active room(s)"

        if fn == "launch_game_room":
            gt = str(args.get("game_type") or "").strip().lower()
            default_mode = "duel" if gt in ("trivia", "wordhunt") else "coop"
            mode = str(args.get("mode") or default_mode).strip().lower()
            diff = str(args.get("difficulty") or "medium").strip().lower()
            pid = str(args.get("player_id") or "gm_host").strip()[:48]
            pname = str(args.get("player_name") or "Couch Player").strip()[:28]

            opts: Dict[str, Any] = {}
            for key in (
                "size",
                "daily",
                "picture_pack_index",
                "custom_puzzle_id",
                "category",
                "count",
                "rounds",
                "board_size",
                "duration_seconds",
                "total_rounds",
                "custom_word",
            ):
                if args.get(key) is not None and args.get(key) != "":
                    opts[key] = args[key]
            if gt == "crossword" and diff in ("easy", "medium", "hard") and "difficulty" not in opts:
                opts["difficulty"] = diff

            room = create_room(
                gconn,
                game_type=gt,
                mode=mode,
                difficulty=diff,
                player_id=pid,
                player_name=pname,
                options=opts,
            )
            code = room["room_code"]
            add_action_card(
                cards,
                {
                    "id": f"launch-{code}",
                    "title": f"Join {room['title']}",
                    "subtitle": f"Room {code} · {room['game_type'].upper()} ({room['mode']})",
                    "badge": code,
                    "action_hash": f"#/games?room={code}",
                },
            )
            return {
                "room_code": code,
                "game_type": room["game_type"],
                "mode": room["mode"],
                "title": room["title"],
                "difficulty": room["difficulty"],
                "join_hash": f"#/games?room={code}",
            }, f"Launched {room['title']} (room {code})"

        if fn == "inspect_room_for_hints":
            code = str(args.get("room_code") or "").strip().upper()
            room = load_room(gconn, code)
            if room is None:
                raise ValueError(f"Room '{code}' was not found.")
            gt = room["game_type"]
            mode = room["mode"]
            puzzle = room.get("puzzle") or {}
            state = room.get("state") or {}
            players = room.get("players") or []
            pid = str(args.get("player_id") or "").strip()
            if not pid and players:
                pid = str(players[0]["id"])

            add_action_card(
                cards,
                {
                    "id": f"inspect-{code}",
                    "title": f"Open {room['title']}",
                    "subtitle": f"Room {code} · {gt.upper()} ({room['status']})",
                    "badge": code,
                    "action_hash": f"#/games?room={code}",
                },
            )

            if gt == "sudoku":
                givens = puzzle["givens"]
                sol = puzzle["solution"]
                board = (
                    (state.get("boards") or {}).get(pid) or [row[:] for row in givens]
                    if mode == "race"
                    else (state.get("board") or [row[:] for row in givens])
                )
                hint = get_sudoku_hint(board, sol)
                filled = sum(1 for r in range(9) for c in range(9) if board[r][c] != 0)
                return {
                    "room_code": code,
                    "game_type": gt,
                    "status": room["status"],
                    "filled_cells": filled,
                    "mistakes": (
                        int((state.get("mistakes") or {}).get(pid, 0))
                        if mode == "race"
                        else int(state.get("mistakes") or 0)
                    ),
                    "next_logic_step": (
                        {
                            "row_1_based": hint["row"] + 1,
                            "col_1_based": hint["col"] + 1,
                            "suggested_digit": hint["value"],
                            "reason": hint["reason"],
                            "is_mistake_fix": board[hint["row"]][hint["col"]] != 0,
                        }
                        if hint
                        else None
                    ),
                }, f"Analyzed Sudoku room {code}"

            if gt == "crossword":
                grid = state.get("grid") or []
                sol = puzzle["solution"]
                target_num = args.get("clue_number")
                target_dir = str(args.get("direction") or "").strip().lower()
                unsolved_clues: List[Dict[str, Any]] = []
                for dir_key in ("across", "down"):
                    if target_dir and target_dir != dir_key:
                        continue
                    dr, dc = (0, 1) if dir_key == "across" else (1, 0)
                    for item in (puzzle.get("clues") or {}).get(dir_key) or []:
                        if target_num is not None and int(item["number"]) != int(target_num):
                            continue
                        rr0, cc0, L = int(item["row"]), int(item["col"]), int(item["length"])
                        pattern_chars: List[str] = []
                        is_solved = True
                        for step in range(L):
                            rr, cc = rr0 + step * dr, cc0 + step * dc
                            ch = str((grid[rr][cc] if rr < len(grid) and cc < len(grid[rr]) else "") or "")
                            pattern_chars.append(ch if ch else "_")
                            if ch != sol[rr][cc]:
                                is_solved = False
                        if not is_solved or target_num is not None:
                            unsolved_clues.append(
                                {
                                    "number": item["number"],
                                    "direction": dir_key,
                                    "clue": item["clue"],
                                    "length": L,
                                    "current_pattern": "".join(pattern_chars),
                                    "coach_only_answer": item.get("answer") or "".join(
                                        sol[rr0 + step * dr][cc0 + step * dc] for step in range(L)
                                    ),
                                }
                            )
                return {
                    "room_code": code,
                    "game_type": gt,
                    "title": puzzle.get("title"),
                    "difficulty": puzzle.get("difficulty") or "medium",
                    "picture_subject": puzzle.get("image_subject"),
                    "picture_caption_unlocked": (
                        puzzle.get("image_caption") if room["status"] == "completed" else None
                    ),
                    "unsolved_clues_count": len(unsolved_clues),
                    "unsolved_clues": unsolved_clues[:20],
                }, f"Inspected {len(unsolved_clues)} Crossword clue(s) in {code}"

            if gt == "connections":
                groups = puzzle.get("groups") or []
                if mode == "race":
                    mine = (state.get("player_states") or {}).get(pid) or {}
                    solved_groups = mine.get("solved_groups") or []
                    mistakes_left = int(mine.get("mistakes_left", 4))
                else:
                    solved_groups = state.get("solved_groups") or []
                    mistakes_left = int(state.get("mistakes_left", 4))
                solved_cats = {g["category"] for g in solved_groups}
                solved_items = {it for g in solved_groups for it in g["items"]}
                return {
                    "room_code": code,
                    "game_type": gt,
                    "status": room["status"],
                    "mistakes_left": mistakes_left,
                    "solved_categories": list(solved_cats),
                    "remaining_tiles": [t for t in (puzzle.get("tiles") or []) if t not in solved_items],
                    # Intentionally omit the 4-word answer lists so agent can hint categories cleanly
                    "unsolved_group_themes": [
                        {"color": g["color"], "category": g["category"]}
                        for g in groups
                        if g["category"] not in solved_cats
                    ],
                }, f"Inspected Connections room {code} ({len(solved_cats)}/4 solved)"

            if gt == "wordle":
                # NEVER include puzzle["target"] unless board is already won/lost
                if mode == "race":
                    mine = (state.get("player_states") or {}).get(pid) or {}
                    guesses = mine.get("guesses") or []
                    won = bool(mine.get("won"))
                    lost = bool(mine.get("lost"))
                else:
                    guesses = state.get("guesses") or []
                    won = bool(state.get("won"))
                    lost = bool(state.get("lost"))
                greens: Dict[int, str] = {}
                presents: set[str] = set()
                eliminated: set[str] = set()
                for g in guesses:
                    w = str(g.get("word") or "")
                    sts = g.get("statuses") or []
                    for i, ch in enumerate(w):
                        if i < len(sts):
                            if sts[i] == "green":
                                greens[i + 1] = ch
                                presents.add(ch)
                            elif sts[i] == "yellow":
                                presents.add(ch)
                            else:
                                eliminated.add(ch)
                eliminated -= presents
                return {
                    "room_code": code,
                    "game_type": gt,
                    "guesses": [{"word": g.get("word"), "statuses": g.get("statuses")} for g in guesses],
                    "won": won,
                    "lost": lost,
                    "confirmed_green_positions_1_based": greens,
                    "confirmed_present_letters": sorted(presents),
                    "eliminated_letters": sorted(eliminated),
                    "untried_common_letters": [
                        ch
                        for ch in "ETAOINSHRDLUCMWFGYPBVKJXQZ"
                        if ch not in presents and ch not in eliminated
                    ][:12],
                }, f"Inspected Wordle guesses in {code} ({len(guesses)}/6, spoiler-free)"

            if gt == "wordhunt":
                phase = state.get("phase") or "playing"
                out: Dict[str, Any] = {
                    "room_code": code,
                    "game_type": gt,
                    "phase": phase,
                    "board_size": state.get("board_size"),
                    "min_word_len": state.get("min_word_len"),
                    "paused": bool(state.get("paused", False)),
                }
                if phase == "results":
                    out["board_stats"] = state.get("board_stats") or {}
                    out["missed_words"] = state.get("missed_words") or []
                return out, f"Inspected Word Hunt room {code} ({phase})"

            if gt == "spectrum":
                rounds = puzzle.get("rounds") or []
                r_idx = int(state.get("round_index") or 0)
                cur = rounds[r_idx] if r_idx < len(rounds) else {}
                phase = state.get("phase") or "guessing"
                out_sp: Dict[str, Any] = {
                    "room_code": code,
                    "game_type": gt,
                    "phase": phase,
                    "round_num": r_idx + 1,
                    "total_rounds": len(rounds),
                    "left": cur.get("left"),
                    "right": cur.get("right"),
                    "clue_text": state.get("clue_text") or "",
                    "dial_position": state.get("dial_position"),
                    "team_score": state.get("team_score") or 0,
                }
                if phase == "revealed":
                    out_sp["target"] = cur.get("target")
                    out_sp["round_points"] = state.get("round_points")
                return out_sp, f"Inspected Spectrum room {code} (round {r_idx + 1})"

            if gt == "trivia":
                questions = puzzle.get("questions") or []
                q_idx = int(state.get("q_index") or 0)
                cur_q = questions[q_idx] if q_idx < len(questions) else {}
                phase = state.get("phase") or "answering"
                out_tr: Dict[str, Any] = {
                    "room_code": code,
                    "game_type": gt,
                    "phase": phase,
                    "q_index_1_based": q_idx + 1,
                    "total_questions": len(questions),
                    "question": cur_q.get("question"),
                    "options": cur_q.get("options"),
                    "scores": state.get("scores") or {},
                }
                if phase == "revealed":
                    out_tr["correct_index"] = cur_q.get("correct_index")
                    out_tr["fun_fact"] = cur_q.get("fun_fact")
                return out_tr, f"Inspected Trivia room {code} (Q{q_idx + 1})"

            return {"room_code": code, "game_type": gt, "status": room["status"]}, f"Inspected room {code}"

        if fn == "get_scoreboard_and_history":
            lim = max(1, min(50, int(args.get("limit") or 25)))
            summary = get_scoreboard_summary(gconn)
            history = list_game_history(gconn, limit=lim)
            cw_times = [
                int(h["duration_seconds"])
                for h in history
                if h["game_type"] == "crossword" and h["outcome"] == "coop_win" and int(h["duration_seconds"] or 0) > 0
            ]
            add_action_card(
                cards,
                {
                    "id": "gm-history",
                    "title": "Scores & Saved Themes",
                    "subtitle": f"{summary['total_games']} finished · {summary['coop_wins']} co-op wins",
                    "badge": "Scoreboard",
                    "action_hash": "#/games/history",
                },
            )
            return {
                "summary": summary,
                "fastest_crossword_seconds": min(cw_times) if cw_times else None,
                "recent_matches": history[:15],
            }, f"Loaded scoreboard ({summary['total_games']} total matches)"

        if fn == "list_builtin_packs":
            return {
                "crossword_themes": list_crossword_themes(),
                "picture_packs": list_picture_packs(),
            }, "Listed built-in Crossword themes and Picture packs"

        if fn == "list_saved_custom_puzzles":
            gt_filter = str(args.get("game_type") or "").strip().lower() or None
            items = list_custom_puzzles(gconn, game_type=gt_filter)
            for cp in items[:4]:
                add_action_card(
                    cards,
                    {
                        "id": f"custom-{cp['id']}",
                        "title": cp["title"],
                        "subtitle": f"Saved {cp['game_type'].upper()} · Theme: {cp['theme']}",
                        "badge": f"#{cp['id']}",
                        "action_hash": "#/games/history",
                    },
                )
            return {"count": len(items), "custom_puzzles": items}, f"Found {len(items)} saved custom puzzle(s)"

        if fn == "create_custom_theme_puzzle":
            gt = str(args.get("game_type") or "").strip().lower()
            theme = str(args.get("theme") or "").strip()
            sz = str(args.get("size") or "midi").strip().lower()
            diff = str(args.get("difficulty") or "medium").strip().lower()
            inc_pic = bool(args.get("include_picture", False))
            pic_q = str(args.get("picture_query") or "").strip()
            hide_cap = bool(args.get("hide_caption", True))
            launch_now = args.get("launch_immediately", True) is not False

            generated = generate_custom_theme_puzzle(
                conn,
                game_type=gt,
                theme=theme,
                size=sz,
                difficulty=diff,
                include_picture=inc_pic,
                picture_query=pic_q,
                hide_caption=hide_cap,
            )
            saved = save_custom_puzzle(
                gconn,
                game_type=gt,
                theme=theme,
                title=generated["title"],
                puzzle=generated["puzzle"],
                source="gemini",
            )
            out_res: Dict[str, Any] = {
                "custom_puzzle_id": saved["id"],
                "title": saved["title"],
                "game_type": gt,
                "theme": theme,
                "has_picture": bool((generated["puzzle"] or {}).get("image_data_url")),
            }
            if launch_now:
                pid = str(args.get("player_id") or "gm_host").strip()[:48]
                pname = str(args.get("player_name") or "Couch Player").strip()[:28]
                room = create_room(
                    gconn,
                    game_type=gt,
                    mode="duel" if gt == "trivia" else "coop",
                    difficulty=diff if gt == "crossword" else "medium",
                    player_id=pid,
                    player_name=pname,
                    options={"custom_puzzle_id": saved["id"]},
                )
                code = room["room_code"]
                out_res["room_code"] = code
                out_res["join_hash"] = f"#/games?room={code}"
                add_action_card(
                    cards,
                    {
                        "id": f"launch-{code}",
                        "title": f"Play {saved['title']}",
                        "subtitle": f"Room {code} · Custom {gt.upper()}",
                        "badge": code,
                        "action_hash": f"#/games?room={code}",
                    },
                )
            else:
                add_action_card(
                    cards,
                    {
                        "id": f"saved-{saved['id']}",
                        "title": saved["title"],
                        "subtitle": f"Saved Custom {gt.upper()} (#{saved['id']})",
                        "badge": "Saved",
                        "action_hash": "#/games/history",
                    },
                )
            return out_res, f"Created custom {gt} puzzle '{saved['title']}'"

        if fn == "delete_saved_custom_puzzle":
            pid = int(args["puzzle_id"])
            ok = delete_custom_puzzle(gconn, pid)
            if not ok:
                raise ValueError(f"Custom puzzle #{pid} was not found.")
            return {"deleted": True, "puzzle_id": pid}, f"Deleted custom puzzle #{pid}"

        raise ValueError(f"Unknown Game Master tool '{fn}'.")
    finally:
        gconn.close()


# ── 7. SIDEQUEST SCOUT & LORE MASTER ────────────────────────────────────────

SIDEQUEST_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_sidequest_games",
        "description": "List all game companions saved in Sidequest (including Bellwright) with pin, recipe, tech, and quest counts.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "inspect_game_workspace",
        "description": "Inspect the active game's base coordinates, progression stage, active/completed quests, shopping list, and recent journal entries.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (e.g. 'bellwright'). Defaults to active/first game."},
            },
        },
    },
    {
        "name": "find_nearest_game_resources",
        "description": "Compute nearest map nodes, distances, and 8-point compass directions from a base location for requested resource categories.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "categories": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Resource categories to search, e.g. ['Copper Ore', 'Tin Ore', 'Flax Plants'].",
                },
                "base_x": {"type": "NUMBER", "description": "Optional base X coordinate (0-1000). Uses saved base if omitted."},
                "base_y": {"type": "NUMBER", "description": "Optional base Y coordinate (0-1000). Uses saved base if omitted."},
                "radius": {"type": "NUMBER", "description": "Map-unit radius (default 250)."},
            },
        },
    },
    {
        "name": "calculate_crafting_tree",
        "description": "Compute recursive raw materials, crafting steps, stations required, and craft time for any recipe.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "recipe_name_or_id": {"type": "STRING", "description": "Recipe name or ID, e.g. 'Brigandine Armor' or 'Bronze Pickaxe'."},
                "quantity": {"type": "INTEGER", "description": "Quantity to craft (default 1)."},
            },
            "required": ["recipe_name_or_id"],
        },
    },
    {
        "name": "add_sidequest_pin",
        "description": "Add a custom map pin/marker to a game world map.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "title": {"type": "STRING", "description": "Marker title."},
                "category": {"type": "STRING", "description": "Category e.g. 'Copper Ore', 'Bandit Camp', 'Village', 'Shrine'."},
                "group_name": {"type": "STRING", "description": "Group name e.g. 'Ore & Mining', 'Settlements & POIs'."},
                "region": {"type": "STRING", "description": "Optional region name."},
                "x": {"type": "NUMBER", "description": "X coordinate 0-1000."},
                "y": {"type": "NUMBER", "description": "Y coordinate 0-1000."},
                "description": {"type": "STRING", "description": "Notes or details."},
            },
            "required": ["title", "x", "y"],
        },
    },
    {
        "name": "log_sidequest_journal_note",
        "description": "Save a timestamped 'Where I Left Off' playthrough note into the game's journal.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "title": {"type": "STRING", "description": "Short session headline."},
                "body": {"type": "STRING", "description": "Progress notes and next goals."},
            },
            "required": ["title", "body"],
        },
    },
]

SIDEQUEST_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="sq_base_scouting",
        tag="Resource Finder",
        level="Beginner",
        title="Best Copper, Tin & Flax Near My Base",
        what_you_learn="Calculates exact map distances and compass headings from your current base.",
        prompt="Inspect my active Bellwright workspace and find the nearest Copper Ore, Tin Ore, and Flax Plants within 300 units of my base.",
    ),
    SamplePromptSpec(
        id="sq_craft_bom",
        tag="Crafting BOM",
        level="Intermediate",
        title="Full Materials Tree for Brigandine Armor",
        what_you_learn="Expands multi-tier ingots, leather, cloth, rivets, and craft stations.",
        prompt="Calculate the full recursive crafting plan and raw materials needed for 2x Brigandine Armor in Bellwright.",
    ),
    SamplePromptSpec(
        id="sq_quest_next",
        tag="Progression",
        level="Beginner",
        title="What Should I Tackle Next?",
        what_you_learn="Reviews your stage, incomplete quests, and latest journal note without spoilers.",
        prompt="Review my current quests, tech unlocks, and latest journal note in my active game and suggest my top 3 spoiler-free next objectives.",
    ),
    SamplePromptSpec(
        id="sq_log_session",
        tag="Journal",
        level="Fast Action",
        title="Log Where I Left Off Tonight",
        what_you_learn="Persists a clean playthrough bookmark into your SQLite journal.",
        prompt="Check my active game and save a concise journal entry titled 'End of Session Wrap-Up' summarizing my current base and open quests.",
    ),
    SamplePromptSpec(
        id="sq_pin_mark",
        tag="Cartography",
        level="Mutating",
        title="Pin a Newly Discovered Outpost",
        what_you_learn="Adds a persistent custom marker directly onto the interactive world map.",
        prompt="Add a custom Point of Interest pin on the Bellwright map at (490, 560) titled 'Forward Lumber Stash' in Lowlands.",
    ),
    SamplePromptSpec(
        id="sq_liberation_prep",
        tag="Strategy",
        level="Advanced",
        title="Village Liberation Readiness Audit",
        what_you_learn="Cross-checks Age 2/3 tech unlocks against equipment recipes and camp threats.",
        prompt="Check my tech unlocks and crafting recipes for Bellwright and tell me what gear & stations I still need before liberating a village.",
    ),
]


def _exec_sidequest_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    sq_conn = get_sidequest_connection()
    try:
        if fn == "list_sidequest_games":
            games = sq_list_games(sq_conn)
            for g in games[:4]:
                add_action_card(
                    cards,
                    {
                        "id": f"sq-game-{g.id}",
                        "title": g.name,
                        "subtitle": f"{g.world_name} · {g.pin_count} pins · {g.recipe_count} recipes",
                        "badge": f"Stage {g.active_stage}",
                        "meta": f"{g.quest_done}/{g.quest_total} quests",
                        "action_hash": "#/sidequest/hub",
                    },
                )
            return {"count": len(games), "games": [g.model_dump() for g in games]}, f"Listed {len(games)} Sidequest games"

        gid = str(args.get("game_id") or "bellwright").strip() or "bellwright"

        if fn == "inspect_game_workspace":
            ws = sq_get_workspace(sq_conn, game_id=gid)
            g = ws.game
            active_q = [q.title for q in ws.quests if q.status == "active"][:6]
            open_q = [q.title for q in ws.quests if q.status == "not_started"][:6]
            add_action_card(
                cards,
                {
                    "id": f"sq-ws-{g.id}",
                    "title": f"{g.name} ({g.world_name})",
                    "subtitle": f"Base: {g.base_label} ({round(g.base_x)}, {round(g.base_y)})",
                    "badge": f"Stage {g.active_stage}",
                    "meta": f"{g.found_count}/{g.pin_count} pins · {g.tech_unlocked}/{g.tech_total} tech",
                    "action_hash": "#/sidequest/map",
                },
            )
            return {
                "game": g.model_dump(),
                "active_quests": active_q,
                "next_not_started_quests": open_q,
                "unlocked_tech": [t.name for t in ws.tech_nodes if t.unlocked],
                "shopping_list": [s.model_dump() for s in ws.shopping_list if not s.completed],
                "latest_journal": [j.model_dump() for j in ws.journal[:3]],
            }, f"Inspected {g.name}"

        if fn == "find_nearest_game_resources":
            ws = sq_get_workspace(sq_conn, game_id=gid)
            bx = float(args["base_x"]) if args.get("base_x") is not None else ws.game.base_x
            by = float(args["base_y"]) if args.get("base_y") is not None else ws.game.base_y
            cats = [str(c) for c in (args.get("categories") or []) if str(c).strip()]
            radius = float(args.get("radius") or 250.0)
            res = sq_find_nearest_resources(sq_conn, gid, bx, by, cats, radius=radius)
            for grp in res.groups[:4]:
                if grp.nearest:
                    top = grp.nearest[0]
                    add_action_card(
                        cards,
                        {
                            "id": f"sq-res-{grp.category}",
                            "title": f"{grp.category}: {top.title}",
                            "subtitle": f"{top.distance} units {top.direction} · {top.region}",
                            "badge": f"{grp.within_radius_count} in radius",
                            "meta": f"Total nodes: {grp.total_count}",
                            "action_hash": "#/sidequest/map",
                        },
                    )
            return res.model_dump(), f"Found nearest nodes across {len(res.groups)} categories"

        if fn == "calculate_crafting_tree":
            target = str(args.get("recipe_name_or_id") or "").strip()
            qty = max(1, min(999, int(args.get("quantity") or 1)))
            plan = sq_compute_crafting_plan(sq_conn, gid, target, quantity=qty)
            add_action_card(
                cards,
                {
                    "id": f"sq-craft-{plan.recipe.id}",
                    "title": f"{plan.recipe.name} x{qty}",
                    "subtitle": f"{len(plan.raw_materials)} raw mats · {len(plan.steps)} steps",
                    "badge": f"{plan.total_time_sec}s",
                    "meta": ", ".join(plan.stations_needed) or plan.recipe.station,
                    "action_hash": "#/sidequest/crafting",
                },
            )
            return plan.model_dump(), f"Computed crafting BOM for {plan.recipe.name} x{qty}"

        if fn == "add_sidequest_pin":
            pin = sq_create_pin(
                sq_conn,
                gid,
                {
                    "title": args.get("title"),
                    "category": args.get("category") or "Point of Interest",
                    "group_name": args.get("group_name") or "Settlements & POIs",
                    "region": args.get("region") or "",
                    "x": float(args.get("x") or 500.0),
                    "y": float(args.get("y") or 500.0),
                    "description": args.get("description") or "",
                },
            )
            add_action_card(
                cards,
                {
                    "id": f"sq-pin-{pin.id}",
                    "title": f"Pinned: {pin.title}",
                    "subtitle": f"{pin.category} at ({round(pin.x)}, {round(pin.y)})",
                    "badge": "Saved Pin",
                    "meta": pin.region or pin.group_name,
                    "action_hash": "#/sidequest/map",
                },
            )
            return pin.model_dump(), f"Added map pin '{pin.title}'"

        if fn == "log_sidequest_journal_note":
            entry = sq_add_journal_entry(
                sq_conn,
                gid,
                title=str(args.get("title") or "Session Note"),
                body=str(args.get("body") or ""),
                tags=["agent-log"],
            )
            add_action_card(
                cards,
                {
                    "id": f"sq-j-{entry.id}",
                    "title": f"Saved Journal: {entry.title}",
                    "subtitle": entry.body[:120],
                    "badge": "Journal",
                    "action_hash": "#/sidequest/quests",
                },
            )
            return entry.model_dump(), f"Logged journal note '{entry.title}'"

        raise ValueError(f"Unknown Sidequest tool '{fn}'")
    finally:
        sq_conn.close()


# ── 8. DARKROOM PHOTO ARCHIVE & AI STUDIO AGENT ──────────────────────────────

PHOTOS_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_darkroom_library_overview",
        "description": "Get Darkroom photo/video vault stats (total items, RAWs, videos, favorites, edits, creations, geotagged count, On This Day count) and album list.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "search_photos_archive",
        "description": "Search Darkroom photos/videos by keyword (FTS across filename, location, tags, AI caption, OCR text), year_month ('2026-12'), favorites_only, or min_rating.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Optional search text e.g. 'Chicago', 'receipt', 'sunset', 'golden retriever'."},
                "year_month": {"type": "STRING", "description": "Optional YYYY-MM filter."},
                "favorites_only": {"type": "BOOLEAN", "description": "Filter starred favorites."},
                "min_rating": {"type": "INTEGER", "description": "Minimum 1-5 star rating."},
                "limit": {"type": "INTEGER", "description": "Max items (default 15)."},
            },
        },
    },
    {
        "name": "get_on_this_day_memories",
        "description": "Return historical Darkroom photos captured on today's calendar month & day across past years.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "list_duplicate_and_burst_stacks",
        "description": "Inspect exact SHA-256 duplicates and perceptual dHash burst stacks with sharpness-based recommended keepers.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "create_or_populate_photo_album",
        "description": "Create a Darkroom album (or add matching photo_ids to an existing album).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Album title."},
                "description": {"type": "STRING", "description": "Optional description."},
                "photo_ids": {"type": "ARRAY", "items": {"type": "INTEGER"}, "description": "Photo IDs to add."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "build_parlor_game_from_photos",
        "description": "Turn Darkroom photos or an album into a playable 2-device Parlor Trivia or Picture Crossword pack.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {"type": "STRING", "description": "'trivia' or 'crossword'."},
                "title": {"type": "STRING", "description": "Pack title e.g. '2026 Family Memories'."},
                "album_id": {"type": "INTEGER", "description": "Optional Darkroom album ID."},
            },
            "required": ["game_type", "title"],
        },
    },
]

PHOTOS_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="photos_overview",
        tag="VAULT",
        level="Quick",
        title="Vault Overview",
        what_you_learn="Summarizes vault stats and albums.",
        prompt="Give me a breakdown of my Darkroom library, albums, RAW/video counts, and storage usage.",
    ),
    SamplePromptSpec(
        id="photos_otd",
        tag="MEMORY",
        level="Quick",
        title="On This Day",
        what_you_learn="Surfaces historical memories for today's date.",
        prompt="Show me 'On This Day' photo memories captured on this calendar date in past years.",
    ),
    SamplePromptSpec(
        id="photos_dups",
        tag="CULL",
        level="Quick",
        title="Burst & Dupes Audit",
        what_you_learn="Reports exact SHA-256 & perceptual burst stacks.",
        prompt="How many exact duplicates or blurry burst stacks can I clean up in Darkroom right now?",
    ),
    SamplePromptSpec(
        id="photos_search",
        tag="SEARCH",
        level="Tool",
        title="Search Archive & OCR",
        what_you_learn="Queries FTS5 captions, OCR text, and EXIF location.",
        prompt="Search my archive for photos with 'Chicago' or tagged favorites with 4+ stars.",
    ),
    SamplePromptSpec(
        id="photos_parlor",
        tag="PARLOR",
        level="Action",
        title="Create Family Trivia",
        what_you_learn="Mutating tool: builds a playable Parlor pack.",
        prompt="Turn my top favorite Darkroom photos into a Parlor Trivia couch game pack called 'Favorite Moments'.",
    ),
    SamplePromptSpec(
        id="photos_curate",
        tag="ALBUM",
        level="Action",
        title="Curate Best Shots",
        what_you_learn="Mutating tool: creates a curated album.",
        prompt="Find my 5-star or favorite photos and group them into an album named 'Best of Archive'.",
    ),
]


def _exec_photos_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    from ..apps.photos.db import (
        get_photos_connection,
        list_albums as sq_list_albums,
        resolve_photos_root,
        row_to_photo_item,
    )
    from ..apps.photos.indexer import find_duplicate_and_burst_groups
    from ..apps.photos.integrations import build_parlor_pack_from_photos

    active_root, _ = resolve_photos_root(conn)
    pconn = get_photos_connection(active_root)
    try:
        if fn == "get_darkroom_library_overview":
            today_md = datetime.now(timezone.utc).strftime("%m-%d")
            row = pconn.execute(
                """
                SELECT
                    COUNT(CASE WHEN trashed = 0 THEN 1 END) AS total,
                    COUNT(CASE WHEN trashed = 0 AND media_type = 'raw' THEN 1 END) AS raws,
                    COUNT(CASE WHEN trashed = 0 AND media_type = 'video' THEN 1 END) AS videos,
                    COUNT(CASE WHEN trashed = 0 AND favorite = 1 THEN 1 END) AS favs,
                    COUNT(CASE WHEN trashed = 0 AND has_edits = 1 THEN 1 END) AS edits,
                    COUNT(CASE WHEN trashed = 0 AND month_day = ? THEN 1 END) AS otd,
                    COALESCE(SUM(CASE WHEN trashed = 0 THEN file_size ELSE 0 END), 0) AS bytes
                FROM photos
                """,
                (today_md,),
            ).fetchone()
            albs = sq_list_albums(pconn)
            add_action_card(
                cards,
                {
                    "id": "darkroom-timeline",
                    "title": f"Darkroom Vault · {int(row['total'] or 0)} items",
                    "subtitle": f"{active_root} · {int(row['favs'] or 0)} favorites · {len(albs)} albums",
                    "badge": "Darkroom",
                    "action_hash": "#/photos/timeline",
                },
            )
            return {
                "active_root": str(active_root),
                "total": int(row["total"] or 0),
                "raws": int(row["raws"] or 0),
                "videos": int(row["videos"] or 0),
                "favorites": int(row["favs"] or 0),
                "edited": int(row["edits"] or 0),
                "on_this_day": int(row["otd"] or 0),
                "total_mb": round(float(row["bytes"] or 0) / (1024.0 * 1024.0), 2),
                "albums": albs[:15],
            }, f"Loaded Darkroom overview ({int(row['total'] or 0)} items)"

        if fn == "search_photos_archive":
            q = str(args.get("query") or "").strip()
            ym = str(args.get("year_month") or "").strip()
            fav = bool(args.get("favorites_only", False))
            min_r = int(args.get("min_rating") or 0)
            lim = max(1, min(30, int(args.get("limit") or 15)))
            joins: List[str] = []
            where = ["p.trashed = 0"]
            params: List[Any] = []
            if q:
                joins.append("JOIN photos_fts fts ON fts.rowid = p.id")
                where.append("photos_fts MATCH ?")
                params.append(" ".join(f"{tok}*" for tok in q.split()[:6] if tok.isalnum()))
            if ym:
                where.append("p.year_month = ?")
                params.append(ym)
            if fav:
                where.append("p.favorite = 1")
            if min_r > 0:
                where.append("p.rating >= ?")
                params.append(min_r)
            rows = pconn.execute(
                f"SELECT p.* FROM photos p {' '.join(joins)} WHERE {' AND '.join(where)} ORDER BY p.captured_at DESC LIMIT ?",
                [*params, lim],
            ).fetchall()
            items = [row_to_photo_item(r) for r in rows]
            if items:
                add_action_card(
                    cards,
                    {
                        "id": "darkroom-search",
                        "title": f"Darkroom Search ({len(items)} matches)",
                        "subtitle": q or ym or "Archive filter",
                        "badge": "Timeline",
                        "action_hash": "#/photos/timeline",
                    },
                )
            return {
                "count": len(items),
                "items": [
                    {
                        "id": it["id"],
                        "filename": it["filename"],
                        "captured_date": it["captured_date"],
                        "location_label": it["location_label"],
                        "rating": it["rating"],
                        "favorite": it["favorite"],
                        "ai_caption": it["ai_caption"],
                    }
                    for it in items
                ],
            }, f"Found {len(items)} Darkroom item(s)"

        if fn == "get_on_this_day_memories":
            today_md = datetime.now(timezone.utc).strftime("%m-%d")
            rows = pconn.execute(
                "SELECT * FROM photos WHERE trashed = 0 AND month_day = ? ORDER BY captured_at DESC LIMIT 20",
                (today_md,),
            ).fetchall()
            items = [row_to_photo_item(r) for r in rows]
            if items:
                add_action_card(
                    cards,
                    {
                        "id": "darkroom-otd",
                        "title": f"On This Day ({len(items)} memories)",
                        "subtitle": f"Calendar date {today_md}",
                        "badge": "Memory",
                        "action_hash": "#/photos/timeline?on_this_day=1",
                    },
                )
            return {
                "month_day": today_md,
                "count": len(items),
                "items": [
                    {
                        "id": it["id"],
                        "filename": it["filename"],
                        "captured_date": it["captured_date"],
                        "location_label": it["location_label"],
                    }
                    for it in items
                ],
            }, f"Loaded {len(items)} On This Day photo(s)"

        if fn == "list_duplicate_and_burst_stacks":
            dups = find_duplicate_and_burst_groups(pconn)
            add_action_card(
                cards,
                {
                    "id": "darkroom-cull",
                    "title": f"Duplicate & Burst Stacks ({dups['total_reclaimable_items']} reclaimable)",
                    "subtitle": f"{len(dups['exact_groups'])} exact · {len(dups['burst_groups'])} perceptual bursts",
                    "badge": "Cull",
                    "action_hash": "#/photos/cull",
                },
            )
            return {
                "exact_group_count": len(dups["exact_groups"]),
                "burst_group_count": len(dups["burst_groups"]),
                "total_reclaimable_items": dups["total_reclaimable_items"],
            }, f"{dups['total_reclaimable_items']} reclaimable duplicate/burst shots"

        if fn == "create_or_populate_photo_album":
            name = str(args.get("name") or "").strip()
            if not name:
                raise ValueError("Album name is required.")
            desc = str(args.get("description") or "").strip()
            pids = [int(x) for x in (args.get("photo_ids") or []) if int(x) > 0]
            now_iso = datetime.now(timezone.utc).isoformat()
            ex = pconn.execute("SELECT id FROM photo_albums WHERE name = ?", (name,)).fetchone()
            if ex is None:
                cur = pconn.execute(
                    "INSERT INTO photo_albums (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (name, desc, now_iso, now_iso),
                )
                aid = int(cur.lastrowid)
            else:
                aid = int(ex["id"])
            for idx, pid in enumerate(pids):
                pconn.execute(
                    "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, ?, ?)",
                    (aid, pid, idx, now_iso),
                )
            pconn.execute("UPDATE photo_albums SET updated_at = ? WHERE id = ?", (now_iso, aid))
            pconn.commit()
            add_action_card(
                cards,
                {
                    "id": f"darkroom-album-{aid}",
                    "title": f"Album Ready: {name}",
                    "subtitle": f"Added {len(pids)} item(s)",
                    "badge": "Album",
                    "action_hash": "#/photos/albums",
                },
            )
            return {"album_id": aid, "name": name, "added": len(pids)}, f"Updated album '{name}'"

        if fn == "build_parlor_game_from_photos":
            res = build_parlor_pack_from_photos(
                conn,
                active_root,
                game_type=str(args.get("game_type") or "trivia"),
                title=str(args.get("title") or "Family Photo Pack"),
                album_id=int(args["album_id"]) if args.get("album_id") is not None else None,
            )
            add_action_card(
                cards,
                {
                    "id": f"darkroom-parlor-{res['puzzle_id']}",
                    "title": f"Parlor Pack: {res['title']}",
                    "subtitle": f"{res['item_count']} items · Launch 2-device play",
                    "badge": "Play",
                    "action_hash": res["launch_hash"],
                },
            )
            return res, f"Created Parlor pack '{res['title']}'"

        raise ValueError(f"Unknown Darkroom tool '{fn}'")
    finally:
        pconn.close()


CHEF_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_chef_recipes",
        "description": "Search all 83,000+ indexed Chef recipes by keyword, on-hand ingredients (using Pantry Staples), cuisine, source domain, max minutes, max calories, or min protein.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Optional search keyword, title, or dish."},
                "ingredients": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Optional on-hand ingredients to rank recipes across the full library.",
                },
                "cuisine": {"type": "STRING", "description": "Optional cuisine filter e.g. Italian, French, Asian."},
                "source_domain": {"type": "STRING", "description": "Optional source domain e.g. seriouseats.com, bbcgoodfood.com."},
                "scope": {"type": "STRING", "description": "'all', 'cookbook', or 'library'."},
                "max_minutes": {"type": "INTEGER", "description": "Optional max total minutes."},
                "max_calories": {"type": "INTEGER", "description": "Optional max calories per serving."},
                "min_protein": {"type": "INTEGER", "description": "Optional minimum protein grams per serving."},
                "favorite_only": {"type": "BOOLEAN", "description": "Only return favorite recipes."},
            },
        },
    },
    {
        "name": "build_zero_waste_meal_plan",
        "description": "Build a zero-waste multi-day dinner plan that shares perishable ingredients across days to reduce food waste, optionally saving it to the Meal Plan.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "start_date": {"type": "STRING", "description": "YYYY-MM-DD start date (defaults to next Monday or today)."},
                "days": {"type": "INTEGER", "description": "Number of dinners to plan (default 5, 1-14)."},
                "max_minutes": {"type": "INTEGER", "description": "Optional max total minutes per dinner."},
                "max_calories": {"type": "INTEGER", "description": "Optional max calories per serving."},
                "save_to_plan": {"type": "BOOLEAN", "description": "Set true to save the generated meals onto Chef's calendar."},
            },
        },
    },
    {
        "name": "get_chef_meal_plan",
        "description": "List planned meals and prep/thaw reminders in Chef for the upcoming days.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "start_date": {"type": "STRING", "description": "Optional YYYY-MM-DD start date."},
                "end_date": {"type": "STRING", "description": "Optional YYYY-MM-DD end date."},
            },
        },
    },
    {
        "name": "manage_chef_groceries",
        "description": "Read or add items to Chef's aisle-grouped grocery list (with automatic unit & aisle normalization).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "'list' or 'add'."},
                "items": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Grocery item names to add when action='add'.",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "send_grocery_list_telegram",
        "description": "Send the current unchecked aisle-grouped Chef grocery list directly to Telegram via Metis.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]

CHEF_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="chef_weeknight",
        tag="What's For Dinner",
        level="4 Servings",
        title="Fast 30-Minute High-Protein Dinners",
        what_you_learn="Searches Vault recipes under 30 min using your high-end kitchen gear.",
        prompt="Find dinner recipes under 35 minutes and list any missing groceries I should add.",
    ),
    SamplePromptSpec(
        id="chef_grocery_sync",
        tag="Groceries",
        level="Telegram",
        title="Audit Week's Meal Plan & Grocery List",
        what_you_learn="Reviews planned dinners and formats unchecked items by grocery aisle.",
        prompt="Show what's on this week's meal plan and summarize what's still unchecked on my grocery list.",
    ),
]


def _exec_chef_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    from ..apps.chef.db import (
        add_or_merge_grocery_item,
        create_meal_plan_entry,
        format_grocery_list_for_telegram,
        get_chef_connection,
        init_chef_db,
        list_grocery_items,
        list_meal_plan,
    )
    from ..apps.chef.search_engine import (
        build_zero_waste_week_plan,
        match_vault_recipes_indexed,
        search_recipes_indexed,
    )
    from .metis_telegram import send_telegram_push

    init_chef_db()
    cconn = get_chef_connection()
    try:
        if fn == "search_chef_recipes":
            ings = [str(x).strip() for x in (args.get("ingredients") or []) if str(x).strip()]
            max_min = int(args["max_minutes"]) if args.get("max_minutes") is not None else None
            max_cal = int(args["max_calories"]) if args.get("max_calories") is not None else None
            min_prot = int(args["min_protein"]) if args.get("min_protein") is not None else None
            cuis = str(args.get("cuisine") or "")
            dom = str(args.get("source_domain") or "")
            scope = str(args.get("scope") or "all")

            if ings:
                res = match_vault_recipes_indexed(
                    cconn,
                    ingredients=ings,
                    mood=str(args.get("query") or ""),
                    max_minutes=max_min,
                    max_calories=max_cal,
                    min_protein=min_prot,
                    cuisine=cuis,
                    scope=scope,
                    use_pantry=True,
                    limit=12,
                )
                matches = res["matches"]
                for m in matches[:3]:
                    r = m["recipe"]
                    add_action_card(
                        cards,
                        {
                            "id": f"chef-recipe-{r['id']}",
                            "title": r["title"],
                            "subtitle": f"{m['match_pct']}% match · {r['total_minutes']} min · {r['calories'] or '—'} kcal/srv",
                            "badge": "Cook Mode",
                            "action_hash": f"#/chef/cook/{r['id']}",
                        },
                    )
                compact = [
                    {
                        "id": m["recipe"]["id"],
                        "title": m["recipe"]["title"],
                        "cuisine": m["recipe"]["cuisine"],
                        "source_domain": m["recipe"].get("source_domain") or "",
                        "total_minutes": m["recipe"]["total_minutes"],
                        "calories": m["recipe"]["calories"],
                        "protein_g": m["recipe"]["protein_g"],
                        "match_pct": m["match_pct"],
                        "matched_ingredients": m["matched_ingredients"],
                        "missing_ingredients": m["missing_ingredients"],
                    }
                    for m in matches
                ]
                return {
                    "count": len(compact),
                    "searched_count": res["searched_count"],
                    "recipes": compact,
                }, f"Matched {len(compact)} recipe(s) across {res['searched_count']:,}"

            recs = search_recipes_indexed(
                cconn,
                q=str(args.get("query") or ""),
                scope=scope,
                cuisine=cuis,
                source_domain=dom,
                favorite_only=bool(args.get("favorite_only", False)),
                max_minutes=max_min,
                max_calories=max_cal,
                min_protein=min_prot,
                limit=15,
            )
            for r in recs[:3]:
                add_action_card(
                    cards,
                    {
                        "id": f"chef-recipe-{r['id']}",
                        "title": r["title"],
                        "subtitle": f"{r['total_minutes']} min · {r['calories'] or '—'} kcal/srv · {r['cuisine'] or r['category']}",
                        "badge": "Cook Mode",
                        "action_hash": f"#/chef/cook/{r['id']}",
                    },
                )
            compact = [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "cuisine": r["cuisine"],
                    "source_domain": r.get("source_domain") or "",
                    "total_minutes": r["total_minutes"],
                    "calories": r["calories"],
                    "protein_g": r["protein_g"],
                    "servings": r["servings"],
                    "ingredients": [ing["item"] for ing in r["ingredients"][:12]],
                }
                for r in recs
            ]
            return {"count": len(compact), "recipes": compact}, f"Found {len(compact)} recipe(s)"

        if fn == "build_zero_waste_meal_plan":
            start_dt = str(args.get("start_date") or "").strip()
            days_n = int(args.get("days") or 5)
            plan = build_zero_waste_week_plan(
                cconn,
                start_date=start_dt,
                days=days_n,
                max_minutes=int(args["max_minutes"]) if args.get("max_minutes") is not None else None,
                max_calories=int(args["max_calories"]) if args.get("max_calories") is not None else None,
            )
            saved_cnt = 0
            if args.get("save_to_plan"):
                for ent in plan["entries"]:
                    create_meal_plan_entry(cconn, ent)
                    saved_cnt += 1
            add_action_card(
                cards,
                {
                    "id": "chef-zero-waste-plan",
                    "title": f"Zero-Waste Menu ({len(plan['entries'])} dinners)",
                    "subtitle": plan["savings_summary"][:120],
                    "badge": "Meal Plan",
                    "action_hash": "#/chef/plan",
                },
            )
            return {
                "saved": saved_cnt,
                "savings_summary": plan["savings_summary"],
                "shared_perishables": plan["shared_perishables"],
                "entries": [
                    {
                        "plan_date": e["plan_date"],
                        "recipe_id": e["recipe_id"],
                        "title": e["recipe"]["title"] if e.get("recipe") else e["custom_title"],
                        "total_minutes": e["recipe"]["total_minutes"] if e.get("recipe") else None,
                        "notes": e["notes"],
                    }
                    for e in plan["entries"]
                ],
            }, plan["savings_summary"]

        if fn == "get_chef_meal_plan":
            plan = list_meal_plan(
                cconn,
                start_date=args.get("start_date"),
                end_date=args.get("end_date"),
            )
            add_action_card(
                cards,
                {
                    "id": "chef-plan",
                    "title": f"Chef Meal Plan ({len(plan)} scheduled)",
                    "subtitle": "Open weekly calendar & prep reminders",
                    "badge": "Meal Plan",
                    "action_hash": "#/chef/plan",
                },
            )
            return {"count": len(plan), "entries": plan[:20]}, f"Loaded {len(plan)} meal plan entry(s)"

        if fn == "manage_chef_groceries":
            act = str(args.get("action") or "list").strip().lower()
            added: List[Dict[str, Any]] = []
            if act == "add":
                for raw_item in args.get("items") or []:
                    s = str(raw_item).strip()
                    if s:
                        added.append(add_or_merge_grocery_item(cconn, item_name=s))
            items = list_grocery_items(cconn)
            unchecked = [it for it in items if not it["checked"]]
            add_action_card(
                cards,
                {
                    "id": "chef-groceries",
                    "title": f"Grocery List ({len(unchecked)} unchecked)",
                    "subtitle": "Grouped by grocery aisle",
                    "badge": "Groceries",
                    "action_hash": "#/chef/groceries",
                },
            )
            return {
                "added": added,
                "unchecked_count": len(unchecked),
                "items": unchecked[:40],
            }, (f"Added {len(added)} grocery item(s); {len(unchecked)} unchecked total" if act == "add" else f"{len(unchecked)} unchecked grocery item(s)")

        if fn == "send_grocery_list_telegram":
            msg = format_grocery_list_for_telegram(cconn)
            res = send_telegram_push(conn, msg)
            if not res.get("ok"):
                raise ValueError(str(res.get("error") or "Telegram send failed"))
            return {"ok": True, "message": msg}, "Sent grocery list to Telegram"

        raise ValueError(f"Unknown Chef tool '{fn}'")
    finally:
        cconn.close()


def register_builtin_app_agents() -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    _INITIALIZED = True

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
            app_id="essays",
            title="Inkwell Teaching & Writing Coach Agent",
            subtitle="Tool-grounded across Saved Rubrics, Assignments, Class Analytics, Graded Submissions & Stylometrics",
            accent="indigo",
            system_instruction=(
                "You are Inkwell's Pedagogical Writing Coach & Curriculum Strategist.\n"
                "Always pull real rubrics, class performance analytics, and graded submissions with your tools before making claims. "
                "Keep advice constructive, concrete, classroom-ready, and focused on actionable revision."
            ),
            tools=ESSAYS_TOOLS,
            mutating_tools=set(),
            sample_prompts=ESSAYS_PROMPTS,
            execute_tool=_exec_essays_tool,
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
            subtitle="Tool-grounded across D:\\credpic Photo/Video Archive, Albums, On This Day Memories, Duplicate Stacks & Parlor Packs",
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

    from .metis_agent import register_metis_agent

    register_metis_agent()
