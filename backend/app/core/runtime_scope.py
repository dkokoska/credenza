"""Runtime deployment scope helpers (Credenza suite vs. Standalone Alpha / Briefcase)."""

from __future__ import annotations

import os
from typing import Optional

_SCOPE_OVERRIDE: Optional[str] = None

# Metis tools permitted when running Standalone Alpha (zero other Credenza apps)
ALPHA_METIS_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        # Core Metis mentor, memory, tasks, comms & web tools
        "remember_mentor_fact",
        "manage_mentor_memory",
        "recall_mentor_memories",
        "navigate_credenza_ui",
        "manage_tasks",
        "manage_metis_nudges",
        "confirm_or_reject_pending_action",
        "deliver_proactive_briefing",
        "check_gmail_inbox",
        "send_email_via_metis",
        "send_telegram_note",
        "search_web",
        "scrape_web_page",
        "deep_research_web",
        "discover_website",
        "read_rsshub_feed",
        # Alpha financial & portfolio tools
        "query_alpha_and_endgame",
        "socratic_stress_test",
        "stage_guarded_financial_action",
        # Quant Agent / Alpha toolkit tools
        "screen_watchlist_stocks",
        "inspect_stock_detail",
        "get_portfolio_and_prebuy",
        "get_insider_and_market_pulse",
        "get_tactical_outlook_and_bargains",
        "stage_stock_in_prebuy",
        "save_stock_research_note",
    }
)

ALPHA_METIS_DISALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "query_suite_app",
        "sidequest_gaming_copilot",
        "play_interactive_game",
        "manage_chef_kitchen",
        "control_desk_timer",
        "manage_desk_pad",
    }
)

# Metis tools permitted when running Standalone Briefcase (zero Alpha/family/other apps)
BRIEFCASE_METIS_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        # Core Metis mentor, memory, tasks, comms & web tools
        "remember_mentor_fact",
        "manage_mentor_memory",
        "recall_mentor_memories",
        "navigate_credenza_ui",
        "manage_tasks",
        "manage_metis_nudges",
        "confirm_or_reject_pending_action",
        "deliver_proactive_briefing",
        "check_gmail_inbox",
        "send_email_via_metis",
        "send_telegram_note",
        "search_web",
        "scrape_web_page",
        "deep_research_web",
        "discover_website",
        "read_rsshub_feed",
        # Briefcase / Whisper OSINT toolkit tools
        "get_active_theaters_and_flashpoints",
        "inspect_theater_detail",
        "get_osint_wire",
        "get_polymarket_odds",
        "get_geopolitical_market_and_portfolio_impact",
        "get_watch_rules_and_metrics",
        "get_video_briefing_summaries",
    }
)

BRIEFCASE_METIS_DISALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "query_suite_app",
        "query_alpha_and_endgame",
        "socratic_stress_test",
        "stage_guarded_financial_action",
        "sidequest_gaming_copilot",
        "play_interactive_game",
        "manage_chef_kitchen",
        "control_desk_timer",
        "manage_desk_pad",
    }
)

# Screen navigation keys allowed inside Standalone Alpha
ALPHA_ALLOWED_SCREEN_KEYS: frozenset[str] = frozenset(
    {
        "stocks",
        "alpha",
        "home",
        "screening",
        "themes",
        "portfolio",
        "endgame",
        "prebuy",
        "antechamber",
        "markets",
        "macro",
        "sentiment",
        "news",
        "media_coverage",
        "youtube",
        "compare",
        "scoring_settings",
        "settings",
        "pt_builder",
        "target_lock",
        "academy",
        "stocks_agent",
        "quant_agent",
        "system",
    }
)

# Screen navigation keys allowed inside Standalone Briefcase
BRIEFCASE_ALLOWED_SCREEN_KEYS: frozenset[str] = frozenset(
    {
        "sitroom",
        "briefcase",
        "sitroom_desk",
        "situation_desk",
        "sitroom_radar",
        "radar",
        "sitroom_map",
        "sitroom_theaters",
        "active_theaters",
        "theaters",
        "sitroom_domestic",
        "homeland",
        "homeland_security",
        "domestic",
        "sitroom_flashpoints",
        "flashpoints",
        "sitroom_news",
        "osint",
        "sitroom_video",
        "sitroom_agent",
        "whisper",
        "system",
        "settings",
    }
)

# Background job IDs permitted when running Standalone Alpha
ALPHA_ALLOWED_JOB_IDS: frozenset[str] = frozenset(
    {
        "stocks_ticker_pulse",
        "stocks_watchlist_refresh",
        "stocks_local_digest",
        "stocks_local_filings",
        "stocks_maintenance",
        "stocks_metis_portfolio",
        "metis_proactive_pulse",
    }
)

# Background job IDs permitted when running Standalone Briefcase
BRIEFCASE_ALLOWED_JOB_IDS: frozenset[str] = frozenset(
    {
        "sitroom_intel_refresh",
        "sitroom_local_triage",
        "sitroom_wire_synthesis",
        "sitroom_video_summaries",
        "metis_proactive_pulse",
    }
)


def set_app_scope_override(scope: Optional[str]) -> None:
    """Explicitly override runtime scope (primarily for tests)."""
    global _SCOPE_OVERRIDE
    _SCOPE_OVERRIDE = scope.strip().lower() if scope else None


def get_active_app_scope() -> Optional[str]:
    """Return 'stocks' (Alpha), 'sitroom' (Briefcase), or None for full Credenza."""
    if _SCOPE_OVERRIDE is not None:
        if _SCOPE_OVERRIDE in ("stocks", "alpha"):
            return "stocks"
        if _SCOPE_OVERRIDE in ("sitroom", "briefcase"):
            return "sitroom"
        return None
    flag_alpha = os.environ.get("ALPHA_STANDALONE", "").strip().lower()
    if flag_alpha in ("1", "true", "yes"):
        return "stocks"
    flag_briefcase = os.environ.get("BRIEFCASE_STANDALONE", "").strip().lower()
    if flag_briefcase in ("1", "true", "yes"):
        return "sitroom"
    env_scope = os.environ.get("CREDENZA_APP_SCOPE", "").strip().lower()
    if env_scope in ("stocks", "alpha"):
        return "stocks"
    if env_scope in ("sitroom", "briefcase"):
        return "sitroom"
    return None


def is_alpha_standalone() -> bool:
    """Return True when the backend is running as Standalone Alpha."""
    return get_active_app_scope() == "stocks"


def is_briefcase_standalone() -> bool:
    """Return True when the backend is running as Standalone Briefcase."""
    return get_active_app_scope() == "sitroom"


def get_suite_display_name() -> str:
    if is_alpha_standalone():
        return "Alpha"
    if is_briefcase_standalone():
        return "Briefcase"
    return "Credenza"


def is_metis_tool_allowed_in_scope(tool_name: str) -> bool:
    name = (tool_name or "").strip()
    if is_alpha_standalone():
        if not name or name in ALPHA_METIS_DISALLOWED_TOOLS:
            return False
        return name in ALPHA_METIS_ALLOWED_TOOLS
    if is_briefcase_standalone():
        if not name or name in BRIEFCASE_METIS_DISALLOWED_TOOLS:
            return False
        return name in BRIEFCASE_METIS_ALLOWED_TOOLS
    return True
