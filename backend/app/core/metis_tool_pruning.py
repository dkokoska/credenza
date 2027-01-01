"""Tool selection, output pruning, and quick-reply helpers extracted from metis_agent.py."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from .alpha_lock import ALPHA_LOCKED_METIS_TOOLS, is_alpha_unlocked_in_context
from .metis_constants import (
    METIS_TOOLS,
    _COMMON_UPPER_WORDS,
    _METIS_TOOL_STATUS_LABELS,
    _PARALLEL_SAFE_METIS_TOOLS,
    _REPLIES_TRAILER_RE,
)
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone, is_metis_tool_allowed_in_scope

def _normalize_speed_mode(speed_mode: Optional[str]) -> str:
    """Normalize Metis chat speed mode to 'fast', 'web', or 'deep'."""
    raw = (speed_mode or "").strip().lower()
    if raw == "deep":
        return "deep"
    if raw in ("web", "fast_web", "fast-web"):
        return "web"
    return "fast"

def select_metis_tools(
    message: str,
    active_context: Optional[Dict[str, Any]] = None,
    *,
    speed_mode: str = "fast",
    has_active_game: bool = False,
    has_pending_actions: bool = False,
    has_screen_image: bool = False,
    web_search_enabled: bool = True,
) -> List[Dict[str, Any]]:
    """Select only the Metis tool declarations relevant to the user turn (fast vs web vs deep)."""
    alpha_unlocked = is_alpha_unlocked_in_context()
    eff = _normalize_speed_mode(speed_mode)
    if eff == "deep":
        tools = (
            list(METIS_TOOLS)
            if web_search_enabled
            else [t for t in METIS_TOOLS if t.get("name") not in {"search_web", "scrape_web_page"}]
        )
        if not alpha_unlocked:
            tools = [t for t in tools if t.get("name") not in ALPHA_LOCKED_METIS_TOOLS]
        if is_alpha_standalone() or is_briefcase_standalone():
            tools = [t for t in tools if is_metis_tool_allowed_in_scope(str(t.get("name") or ""))]
        return tools
    if eff == "web":
        tools = (
            [t for t in METIS_TOOLS if t.get("name") in {"search_web", "scrape_web_page"}]
            if web_search_enabled
            else []
        )
        if not alpha_unlocked:
            tools = [t for t in tools if t.get("name") not in ALPHA_LOCKED_METIS_TOOLS]
        return tools

    raw = message or ""
    low = raw.lower()
    ctx = active_context if isinstance(active_context, dict) else {}
    app_ctx = str(ctx.get("active_app") or ctx.get("app") or "").strip().lower()
    selected: set[str] = set()

    has_dollar_ticker = bool(re.search(r"\$[a-z]{1,5}\b", low))
    upper_tokens = [
        tok for tok in re.findall(r"\b[A-Z]{2,5}\b", raw) if tok not in _COMMON_UPPER_WORDS
    ]
    alpha_kw = (
        "stock", "ticker", "market", "portfolio", "holding", "prebuy", "pre-buy",
        "bargain", "capitulation", "tactical", "futures", "insider", "form 4",
        "buy", "sell", "trade", "cash", "endgame", "retire", "pension",
        "allocation", "stop", "target", "earnings", "rsi", "peg", "dcf",
        "valuation", "watchlist", "stress-test", "stress test", "knife",
        "diffusion", "btos", "census", "capex", "solopreneur", "monetization",
        "air pocket", "productivity", "hyperscaler", "edge ai", "saas",
        "macro", "pillar", "pillars", "inflation", "core pce", "pce",
        "unemployment", "jobs", "jobless", "claims", "sahm", "jolts", "quits",
        "temp help", "wages", "yield curve", "recession", "liquidity", "m2",
        "broad usd", "private credit", "ai credit", "bdc", "credit spread",
        "oas", "sloos", "nfci", "cftc", "kalshi", "polymarket", "copper",
        "metis portfolio", "rising star", "floundering", "paper book",
        "spy", "qqq", "nvda", "aapl", "msft", "crm", "vix", "alpha",
    )
    if (
        has_dollar_ticker
        or bool(upper_tokens)
        or app_ctx == "stocks"
        or bool(ctx.get("symbol"))
        or any(k in low for k in alpha_kw)
    ):
        selected.update({"query_alpha_and_endgame", "socratic_stress_test", "stage_guarded_financial_action"})

    if has_pending_actions or any(
        k in low for k in ("approve", "reject", "confirm", "pending", "cancel action")
    ):
        selected.add("confirm_or_reject_pending_action")

    if any(
        k in low
        for k in (
            "navigate", "open ", "go to", "show ", "switch", "monitor", "screen",
            "dock", "video", "music", "frame", "bloomberg", "cnbc", "youtube",
            "timer", "countdown", "alarm", "pomodoro", "stopwatch", "pause", "resume",
        )
    ):
        selected.update({"navigate_credenza_ui", "control_desk_timer"})

    if (
        re.search(r"\bpad\b", low)
        or any(
            k in low
            for k in (
                "desk pad",
                "deskpad",
                "scratchpad",
                "scratch pad",
                "notepad",
                "note pad",
                "jot down",
                "jot ",
                "write down",
                "desk note",
                "sticky note",
                "leave a note",
                "leave me a note",
            )
        )
        or (ctx.get("monitor") == "companion" and any(k in low for k in ("note", "jot", "write", "list")))
    ):
        selected.add("manage_desk_pad")

    if any(
        k in low
        for k in ("morning", "brief", "wrap", "recap", "nudge", "alert", "dismiss", "clear", "how was our day")
    ):
        selected.update({"deliver_proactive_briefing", "manage_metis_nudges"})

    if any(
        k in low
        for k in (
            "remind", "reminder", "reminders", "todo", "to-do", "to do",
            "task", "tasks", "snooze", "overdue", "checklist", "deadline", "remember to",
        )
    ) or ctx.get("monitor") == "companion":
        selected.add("manage_tasks")

    if any(
        k in low for k in ("email", "gmail", "inbox", "mail", "reply", "send", "telegram", "tg", "text me")
    ):
        selected.update({"check_gmail_inbox", "send_email_via_metis", "send_telegram_note"})

    if app_ctx in ("baseball", "sitroom", "watchroom", "reel", "tripdesk", "trips", "photos", "games", "mollab") or any(
        k in low
        for k in (
            "baseball", "fantasy", "draft", "briefcase", "osint", "sitroom",
            "conflict", "watchroom", "reel", "watch queue", "video inbox",
            "youtube queue", "saved videos", "tv", "movie", "sports", "team",
            "tripdesk", "trips", "wayfinder", "trip", "flight", "hotel",
            "bucket list", "bucket", "scrapbook", "photos", "darkroom", "picture",
            "album", "on this day", "memory", "memories", "gameroom", "mollab",
        )
    ):
        selected.add("query_suite_app")

    if app_ctx == "sidequest" or any(
        k in low
        for k in ("sidequest", "quest", "map", "pin", "craft", "skill", "boss", "lore", "crimson", "bellwright", "dawnwalker", "spoiler")
    ):
        selected.add("sidequest_gaming_copilot")

    if app_ctx == "chef" or any(
        k in low
        for k in (
            "chef", "dinner", "supper", "hopper", "cook", "recipe", "pantry",
            "fridge", "expiring", "use first", "barcode", "grocery", "meal",
            "ingredient", "kitchen", "calorie",
        )
    ):
        selected.add("manage_chef_kitchen")

    if has_active_game or any(
        k in low for k in ("trivia", "riddle", "20 questions", "play a game", "arcade", "hint")
    ):
        selected.add("play_interactive_game")

    if any(
        k in low
        for k in ("remember", "save", "memorize", "forget", "memory", "memories", "rule", "preference", "note", "update memory", "delete memory")
    ):
        selected.update({"remember_mentor_fact", "recall_mentor_memories", "manage_mentor_memory"})

    if web_search_enabled and any(
        k in low
        for k in (
            "search ", "search the web", "look up", "lookup", "google ", "on the web",
            "online", "latest news", "breaking", "headline", "why is ", "why did ",
            "what happened", "who is ", "who won", "when is ", "sold comps", "ebay",
            "patch notes", "irs ", "rmd ", "tax rule", "hours for", "current price of",
            "recent news", "check online", "web search",
        )
    ):
        selected.add("search_web")

    if web_search_enabled and (
        re.search(r"https?://\S+", raw)
        or any(
            k in low
            for k in (
                "read this url", "read this page", "read this link",
                "summarize this link", "summarize this page", "summarize this url",
                "open this link", "scrape ", "firecrawl",
            )
        )
    ):
        selected.add("scrape_web_page")

    if web_search_enabled and any(
        k in low for k in ("deep research", "research ", "investigate ", "multi-hop", "deep dive into")
    ):
        selected.add("deep_research_web")

    if web_search_enabled and any(k in low for k in ("llms.txt", "sitemap", "discover site", "map site")):
        selected.add("discover_website")

    if any(k in low for k in ("rss", "rsshub", "hackernews", "hacker news", "feed ")):
        selected.add("read_rsshub_feed")

    if any(
        k in low
        for k in (
            "fedwatch", "fomc", "rate cut", "rate hike", "cme ", "congress trade",
            "pelosi", "politician trade", "13f", "institutional holder", "quiver",
            "benzinga", "why is it moving", "wiim", "analyst target", "alexandria",
            "eur/usd", "usd/jpy", "gbp/usd", "exchange rate", "frankfurter", "ecb fx",
            "fx rate", "currency conversion",
        )
    ):
        selected.add("lookup_alexandria_market_intel")

    if any(
        k in low
        for k in ("4090", "gpu", "vram", "atlas", "backup", "homelab", "scraper", "lightpanda", "service health", "temps", "temperature")
    ):
        selected.add("query_atlas_homelab")

    if any(
        k in low
        for k in ("cogworks", "flashcard", "srs", "due card", "study", "codex", "dossier", "quiz me")
    ):
        selected.add("query_cogworks")

    if any(
        k in low
        for k in ("dude page", "board game", "boardgame", "bgg", "gear list", "gaming list")
    ):
        selected.add("query_dude_page")

    if has_screen_image and not selected:
        selected.update(
            {
                "navigate_credenza_ui",
                "query_suite_app",
                "query_alpha_and_endgame",
                "sidequest_gaming_copilot",
            }
        )

    if not alpha_unlocked:
        selected.difference_update(ALPHA_LOCKED_METIS_TOOLS)

    if not selected:
        return []

    selected.update({"remember_mentor_fact", "recall_mentor_memories"})
    return [
        t
        for t in METIS_TOOLS
        if t.get("name") in selected and is_metis_tool_allowed_in_scope(str(t.get("name") or ""))
    ]

def _slim_holding_row(h: Dict[str, Any]) -> Dict[str, Any]:
    keys = (
        "symbol", "shares", "price", "avg_cost", "market_value", "weight_pct",
        "day_pnl", "total_pnl_pct", "composite_score", "signal_tier",
        "model_base_target", "model_upside_pct", "model_pt_summary",
        "knife_status", "bargain_score", "risk_flags",
    )
    return {k: h.get(k) for k in keys if h.get(k) is not None and h.get(k) != []}

def _slim_prebuy_row(it: Dict[str, Any]) -> Dict[str, Any]:
    keys = (
        "symbol", "stage", "price", "target_entry", "pct_to_entry",
        "in_buy_zone", "near_buy_zone", "stop_loss", "price_target",
        "planned_amount", "knife_status", "bargain_score", "model_pt_summary", "notes",
    )
    out = {k: it.get(k) for k in keys if it.get(k) is not None and it.get(k) != ""}
    if isinstance(out.get("notes"), str) and len(out["notes"]) > 140:
        out["notes"] = out["notes"][:137] + "..."
    return out

def _shrink_obj_recursive(val: Any, depth: int = 0) -> Any:
    if isinstance(val, str):
        return val if len(val) <= 320 else val[:317] + "..."
    if isinstance(val, list):
        limit = 8 if depth <= 1 else 4
        return [_shrink_obj_recursive(x, depth + 1) for x in val[:limit]]
    if isinstance(val, dict):
        return {k: _shrink_obj_recursive(v, depth + 1) for k, v in list(val.items())[:24]}
    return val

def _prune_tool_output_for_llm(
    tool_name: str,
    out_obj: Dict[str, Any],
    max_chars: int = 6000,
) -> Dict[str, Any]:
    """Compact oversized tool payloads before appending them to LLM conversation history."""
    if not isinstance(out_obj, dict):
        return {"result": str(out_obj)[:max_chars]}

    pruned: Dict[str, Any] = dict(out_obj)

    if isinstance(pruned.get("portfolio"), dict):
        p = dict(pruned["portfolio"])
        holdings = p.get("holdings") or []
        sectors = p.get("sector_weights") or []
        p_slim = {
            k: p.get(k)
            for k in (
                "cash", "equities_value", "total_value", "total_cost",
                "day_pnl", "day_pnl_pct", "total_pnl", "total_pnl_pct",
                "weighted_score", "portfolio_beta", "annual_income", "extended_session",
                "extended_pnl",
            )
            if p.get(k) is not None
        }
        p_slim["sector_weights"] = [
            {"sector": s.get("sector"), "weight_pct": s.get("weight_pct")}
            for s in sectors[:6]
            if isinstance(s, dict)
        ]
        p_slim["holdings"] = [_slim_holding_row(h) for h in holdings[:20] if isinstance(h, dict)]
        if len(holdings) > 20:
            p_slim["holdings_omitted"] = len(holdings) - 20
        pruned["portfolio"] = p_slim

    if isinstance(pruned.get("prebuy"), dict):
        pb = dict(pruned["prebuy"])
        items = pb.get("items") or []
        disc = pb.get("discovery_candidates") or []
        pb_slim = {
            k: pb.get(k)
            for k in (
                "total_count", "in_buy_zone_count", "near_buy_zone_count",
                "total_planned", "tactical_regime", "tactical_score",
            )
            if pb.get(k) is not None
        }
        pb_slim["items"] = [_slim_prebuy_row(it) for it in items[:15] if isinstance(it, dict)]
        if disc:
            pb_slim["discovery_candidates"] = [
                {
                    "symbol": d.get("symbol"),
                    "bargain_score": d.get("bargain_score"),
                    "knife_status": d.get("knife_status"),
                    "headline_reason": d.get("headline_reason"),
                }
                for d in disc[:5]
                if isinstance(d, dict)
            ]
        pruned["prebuy"] = pb_slim

    if isinstance(pruned.get("markets"), dict):
        mk = dict(pruned["markets"])
        def _slim_quotes(arr: Any, cap: int) -> List[Dict[str, Any]]:
            if not isinstance(arr, list):
                return []
            return [
                {
                    "symbol": q.get("display_symbol") or q.get("symbol"),
                    "price": q.get("price"),
                    "change_pct": q.get("change_pct"),
                }
                for q in arr[:cap]
                if isinstance(q, dict)
            ]

        mk_slim: Dict[str, Any] = {
            "sentiment": mk.get("sentiment"),
            "opening_tape": mk.get("opening_tape"),
        }
        if isinstance(mk.get("tactical_outlook"), dict):
            to = mk["tactical_outlook"]
            mk_slim["tactical_outlook"] = {
                "composite_score": to.get("composite_score"),
                "regime": to.get("regime"),
                "tone": to.get("tone"),
                "tranche_label": to.get("tranche_label"),
            }
        for key_name, cap in (("futures", 4), ("indices", 6), ("commodities", 4), ("crypto", 3)):
            if mk.get(key_name):
                mk_slim[key_name] = _slim_quotes(mk[key_name], cap)
        pruned["markets"] = mk_slim

    if isinstance(pruned.get("bargains"), list):
        pruned["bargains"] = [
            {
                "symbol": b.get("symbol"),
                "price": b.get("price"),
                "bargain_score": b.get("bargain_score"),
                "knife_status": b.get("knife_status"),
                "recommended_tranche_label": b.get("recommended_tranche_label"),
                "summary": b.get("summary"),
                "is_owned": b.get("is_owned"),
                "in_prebuy": b.get("in_prebuy"),
            }
            for b in pruned["bargains"][:10]
            if isinstance(b, dict)
        ]

    try:
        encoded = json.dumps(pruned, default=str)
    except Exception:
        return {"summary": str(pruned)[:max_chars], "_truncated": True}

    if len(encoded) <= max_chars:
        return pruned

    shrunk = _shrink_obj_recursive(pruned)
    if isinstance(shrunk, dict):
        shrunk["_truncated"] = True
        return shrunk
    return {"summary": str(shrunk)[:max_chars], "_truncated": True}

def _wants_live_fetch(message: str) -> bool:
    low = (message or "").lower()
    return any(
        k in low
        for k in (
            "extended", "premarket", "pre-market", "afterhours", "after-hours",
            "overnight", "live", "catalyst", "news", "fresh", "refresh",
        )
    )

def _status_label_for_tools(fcalls: List[Dict[str, Any]]) -> str:
    if len(fcalls) == 1:
        fn = str(fcalls[0].get("name") or "")
        return _METIS_TOOL_STATUS_LABELS.get(fn, f"Running {fn}...")
    names = [str(fc.get("name") or "") for fc in fcalls]
    if all(n in _PARALLEL_SAFE_METIS_TOOLS for n in names):
        return f"Running {len(names)} checks in parallel..."
    return _METIS_TOOL_STATUS_LABELS.get(names[0], f"Running {len(names)} tools...")

def _infer_web_search_focus(message: str) -> str:
    """Infer 'finance', 'news', or 'general' focus for direct Fast Web search queries."""
    raw = message or ""
    low = raw.lower()
    finance_kw = (
        "stock", "ticker", "market", "earnings", "fed", "cpi", "inflation",
        "yield", "tariff", "sec", "10-k", "ipo", "dividend", "guidance",
        "analyst", "price target",
    )
    if re.search(r"\$[a-z]{1,5}\b", low) or any(k in low for k in finance_kw):
        return "finance"
    news_kw = ("news", "today", "latest", "breaking", "headline", "happened", "update", "tonight")
    if any(k in low for k in news_kw):
        return "news"
    return "general"

def parse_quick_replies(text: str) -> Tuple[str, List[str]]:
    """Extract and strip a trailing `[[REPLIES: opt1 | opt2 | ...]]` trailer."""
    raw = str(text or "")
    m = _REPLIES_TRAILER_RE.search(raw)
    if not m:
        return raw.strip(), []
    clean = raw[: m.start()].rstrip()
    inner = m.group(1).strip()
    chips: List[str] = []
    seen: set[str] = set()
    for part in re.split(r"\s*\|\s*|\n+", inner):
        item = re.sub(r"^[-*•\d.)\s]+", "", part).strip().strip("\"'`").strip()
        if not item:
            continue
        if len(item) > 56:
            item = item[:53].rstrip() + "..."
        low = item.lower()
        if low in seen:
            continue
        seen.add(low)
        chips.append(item)
        if len(chips) >= 4:
            break
    return clean, chips

def build_fallback_quick_replies(
    clean_msg: str,
    reply_text: str,
    tool_steps: List[Dict[str, Any]],
    active_context: Optional[Dict[str, Any]] = None,
) -> List[str]:
    tools_used = {str(s.get("tool") or "") for s in (tool_steps or [])}
    ctx = active_context or {}
    active_app = str(ctx.get("active_app") or "").lower()

    if "manage_tasks" in tools_used:
        return ["Show my Top 3", "Add another /todo", "What's overdue?"]
    if "socratic_stress_test" in tools_used or "query_alpha_and_endgame" in tools_used:
        return ["Stress-test entry sizing", "Set a check reminder", "Pin summary to Desk Pad"]
    if "deliver_proactive_briefing" in tools_used:
        return ["What needs action first?", "Check my open tasks", "Any Pre-Buy strikes close?"]
    if "query_suite_app" in tools_used:
        if "briefcase" in active_app or "sitroom" in str(ctx.get("hash") or "").lower():
            return ["Show active theaters", "Summarize homeland risk", "Pin brief to Desk Pad"]
        if "chef" in active_app:
            return ["Check missing groceries", "Suggest quick alternatives", "Set dinner prep reminder"]
    if active_app == "stocks" or "alpha" in active_app:
        return ["Check Antechamber near-strikes", "Portfolio risk check", "Go deeper on this"]
    return ["Go deeper on this", "Summarize in 2 bullets", "Show my Top 3 tasks"]
