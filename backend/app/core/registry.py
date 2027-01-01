from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class BackgroundJobDefinition:
    id: str
    app_id: str
    name: str
    description: str
    default_enabled: bool = True
    requires_local_llm: bool = False
    lane: str = "fast"
    default_interval_sec: int = 900
    min_interval_sec: int = 30
    max_interval_sec: int = 14400


@dataclass(frozen=True)
class AppDefinition:
    id: str
    name: str
    subtitle: str
    description: str
    category: str = "home"
    default_enabled: bool = True
    background_jobs: List[BackgroundJobDefinition] = field(default_factory=list)


APP_DEFINITIONS: List[AppDefinition] = [
    AppDefinition(
        id="stocks",
        name="Alpha",
        subtitle="GARP & Technical Terminal",
        description="Quantitative equity screener, 23×5 opening tape, 2–5D tactical & bargain radar, technical charting, portfolio tracker, and AI research.",
        category="command",
        default_enabled=True,
        background_jobs=[
            BackgroundJobDefinition(
                id="stocks_ticker_pulse",
                app_id="stocks",
                name="Alpha Market Ticker & Price Pulse",
                description="Lightweight quote & 23×5 ticker pulse with Work-Hours turbo and automatic off-hours throttling.",
                default_enabled=True,
                requires_local_llm=False,
                lane="fast",
                default_interval_sec=60,
                min_interval_sec=30,
                max_interval_sec=3600,
            ),
            BackgroundJobDefinition(
                id="stocks_watchlist_refresh",
                app_id="stocks",
                name="Alpha Full Technicals & Score Refresh",
                description="Refreshes 1Y OHLCV technical indicators, fundamentals, composite scores, and score history snapshots.",
                default_enabled=True,
                requires_local_llm=False,
                lane="fast",
                default_interval_sec=900,
                min_interval_sec=60,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="stocks_local_digest",
                app_id="stocks",
                name="Alpha Local Watchlist Digest",
                description="Periodically refreshes AI News Pulse, auto-analyzes new YouTube videos, flags tone flips & portfolio video signals, and updates the watchlist digest using your loaded local model.",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=1800,
                min_interval_sec=120,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="stocks_local_filings",
                app_id="stocks",
                name="Alpha Local 10-Q/10-K Analyzer",
                description="Periodically summarizes latest 10-Q & 10-K filings locally across all equities (Portfolio -> Pre-Buy -> Buy/Strong Buy -> Rest), runs YoY Risk/MD&A Diffs for Portfolio/Pre-Buy/Buy+, and flags escalating risk drift.",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=900,
                min_interval_sec=180,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="stocks_maintenance",
                app_id="stocks",
                name="Alpha Model PT & Cache Maintenance",
                description="Refreshes stale (>7d) Model PTs (Portfolio & Pre-Buy first + oldest 20 equities, protecting custom Target Lock PTs), warms IPO/Lockup badges, and pre-warms Portfolio/Pre-Buy XBRL charts.",
                default_enabled=True,
                requires_local_llm=False,
                lane="fast",
                default_interval_sec=21600,
                min_interval_sec=1800,
                max_interval_sec=86400,
            ),
            BackgroundJobDefinition(
                id="stocks_metis_portfolio",
                app_id="stocks",
                name="Alpha Metis Portfolio (6 PM ET)",
                description="Checks open Long/Short stops & targets, selects tonight's Rising Star (Long) and Floundering (Short) picks, and updates Metis's $100k paper portfolio once per US trading day at 6:00 PM ET.",
                default_enabled=True,
                requires_local_llm=False,
                lane="fast",
                default_interval_sec=900,
                min_interval_sec=300,
                max_interval_sec=7200,
            ),
        ],
    ),
    AppDefinition(
        id="sitroom",
        name="Briefcase",
        subtitle="Global Conflict & OSINT Tracker",
        description="Live war zone tactical map, Iran/Ukraine/Korea flashpoint radar, OSINT wire & video briefings, AI SitReps, and portfolio impact.",
        category="command",
        default_enabled=True,
        background_jobs=[
            BackgroundJobDefinition(
                id="sitroom_intel_refresh",
                app_id="sitroom",
                name="Briefcase Intel Auto-Refresh",
                description="Periodically warms Briefcase OSINT RSS, GDELT conflict pins/timelines, and market proxies in the background.",
                default_enabled=True,
                requires_local_llm=False,
                lane="fast",
                default_interval_sec=1800,
                min_interval_sec=120,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="sitroom_local_triage",
                app_id="sitroom",
                name="Briefcase Local OSINT Triage",
                description="Periodically deduplicates OSINT dispatches, scores Watch Alert urgency, and regenerates Briefcase SitReps & Global Brief using your loaded local model.",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=1800,
                min_interval_sec=120,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="sitroom_wire_synthesis",
                app_id="sitroom",
                name="Briefcase Intel Wire Auto-Synthesis",
                description="Automatically clusters and synthesizes top Intel Wire stories (including US Domestic / infrastructure alerts) on your local model to feed Theaters, Homeland, and Local Safety Watch.",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=1800,
                min_interval_sec=300,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="sitroom_video_summaries",
                app_id="sitroom",
                name="Briefcase Local Video Summaries",
                description="Periodically fetches Briefcase YouTube feeds and summarizes up to 2 newest unanalyzed analyst videos locally via Ollama, feeding the PDB, SitReps, and Whisper.",
                default_enabled=True,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=3600,
                min_interval_sec=300,
                max_interval_sec=21600,
            ),
        ],
    ),
    AppDefinition(
        id="baseball",
        name="Bullpen",
        subtitle="Roto Draft & Statcast Lab",
        description="Preseason Roto player rater, auction dollar valuations, FanGraphs multi-system consensus, Statcast breakout radar, and draft board.",
        category="command",
        default_enabled=True,
        background_jobs=[
            BackgroundJobDefinition(
                id="baseball_local_scout",
                app_id="baseball",
                name="Bullpen Local News & Role Tagger",
                description="Periodically tags player-pool news for injuries, closer committees, and role changes using your loaded local model.",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=1800,
                min_interval_sec=120,
                max_interval_sec=14400,
            ),
        ],
    ),
    AppDefinition(
        id="chef",
        name="Chef",
        subtitle="AI Kitchen, Meal Plan & Cook Mode",
        description="Ingredient-first dinner matcher, URL/photo/YouTube recipe importer, weekly meal planner, aisle-grouped grocery list with Telegram push, calorie tracking, and tablet-first hands-free Cook Mode.",
        category="home",
        default_enabled=True,
        background_jobs=[
            BackgroundJobDefinition(
                id="chef_local_photo_painter",
                app_id="chef",
                name="Chef Local FLUX Dish Photo Painter",
                description="Paints missing dish photos for Favorites, Cookbook, Meal Plan & Editorial Classics locally on your GPU via FLUX.1-schnell (zero cloud cost).",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=14400,
                min_interval_sec=180,
                max_interval_sec=28800,
            ),
        ],
    ),
    AppDefinition(
        id="photos",
        name="Darkroom",
        subtitle="Photo Archive & AI Studio",
        description="Local-first photo & video archive in your Darkroom vault with 50k+ timeline scrubber, RAW/HEIC decoding, perceptual burst culling, non-destructive develop sliders, Gemini Nano Banana AI Lab, and phone Wi-Fi drop.",
        category="home",
        default_enabled=True,
        background_jobs=[
            BackgroundJobDefinition(
                id="photos_library_scan",
                app_id="photos",
                name="Darkroom Vault Incremental Scan",
                description="Watches your Darkroom vault for newly added or updated photos/videos, builds WebP thumbnails, extracts EXIF/GPS & pHash, and incrementally computes visual embeddings & face auto-matches.",
                default_enabled=True,
                requires_local_llm=False,
                lane="batch_gpu",
                default_interval_sec=600,
                min_interval_sec=60,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="photos_local_vision",
                app_id="photos",
                name="Darkroom Local Vision & OCR Tagger",
                description="Tags unanalyzed photos and extracts receipt/sign OCR strictly via your loaded Local Vision model (zero cloud uploads).",
                default_enabled=False,
                requires_local_llm=True,
                lane="batch_gpu",
                default_interval_sec=1800,
                min_interval_sec=120,
                max_interval_sec=14400,
            ),
            BackgroundJobDefinition(
                id="photos_local_faces",
                app_id="photos",
                name="Darkroom Local Face Indexer",
                description="Detects and clusters faces locally on GPU/CPU for the People & Explore views (100% offline).",
                default_enabled=False,
                requires_local_llm=False,
                lane="batch_gpu",
                default_interval_sec=3600,
                min_interval_sec=300,
                max_interval_sec=28800,
            ),
        ],
    ),
    AppDefinition(
        id="games",
        name="Parlor",
        subtitle="Couch Puzzles & 2-Device Play",
        description="2-device Wi-Fi couch puzzles: Sudoku, Crosswords, Wordle, Connections, Spectrum, Trivia Duel, Word Hunt, plus Gemini custom themes.",
        category="play",
        default_enabled=True,
        background_jobs=[],
    ),
    AppDefinition(
        id="sidequest",
        name="Sidequest",
        subtitle="Game Maps, Crafting & Quest Atlas",
        description="Interactive multi-game atlas & Steam library hub with high-zoom maps, custom pins, live player telemetry, crafting trees, quests, compendium, and spoiler-free AI guide.",
        category="play",
        default_enabled=True,
        background_jobs=[],
    ),
    AppDefinition(
        id="watchroom",
        name="Tube",
        subtitle="Streaming Hub, Live Sports & TV Remotes",
        description="12-service streaming catalog, live sports & GameCenter, trailers, entertainment news, AI concierge, and Fire TV / Google TV Streamer LAN remotes.",
        category="home",
        default_enabled=True,
        background_jobs=[],
    ),
    AppDefinition(
        id="reel",
        name="Reel",
        subtitle="YouTube Deck, Feeds & AI Briefs",
        description="Focused YouTube client with OAuth read-write sync, chronological subscription inbox, Shorts filtering, custom folders, SponsorBlock, interactive transcripts, AI Briefs, and TV casting.",
        category="home",
        default_enabled=True,
        background_jobs=[],
    ),
    AppDefinition(
        id="trips",
        name="Wayfinder",
        subtitle="U.S. Cities, Sports & Itineraries",
        description="U.S. city vacation planner with MLB/pro sports finder, Google Places museums & dining, Leaflet/OSRM route maps, booking PDF import, and AI Travel Agent.",
        category="play",
        default_enabled=True,
        background_jobs=[],
    ),
]

from .plugins import discover_app_plugins as _discover_app_plugins

for _plugin in _discover_app_plugins():
    if _plugin.app_definition is not None:
        APP_DEFINITIONS.append(_plugin.app_definition)


def list_active_app_definitions() -> List[AppDefinition]:
    from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

    if is_alpha_standalone():
        return [app_def for app_def in APP_DEFINITIONS if app_def.id == "stocks"]
    if is_briefcase_standalone():
        return [app_def for app_def in APP_DEFINITIONS if app_def.id == "sitroom"]
    return list(APP_DEFINITIONS)


def get_default_enabled_apps() -> Dict[str, bool]:
    return {app_def.id: app_def.default_enabled for app_def in list_active_app_definitions()}


SUITE_BACKGROUND_JOBS: List[BackgroundJobDefinition] = [
    BackgroundJobDefinition(
        id="metis_proactive_pulse",
        app_id="metis",
        name="Metis Proactive Mentor & Comms Pulse",
        description="Runs scheduled Morning Brief & Day Wrap syntheses, Pre-Buy & portfolio holding guardrails, Bargain Radar alerts, live team kickoffs, synced Desk timers, and Telegram/Gmail mentor digests (respects Quiet Hours).",
        default_enabled=True,
        requires_local_llm=False,
        lane="fast",
        default_interval_sec=300,
        min_interval_sec=60,
        max_interval_sec=7200,
    ),
    BackgroundJobDefinition(
        id="metis_memory_consolidation",
        app_id="metis",
        name="Metis Auto-Memory Consolidation",
        description="Periodically reviews recent Metis chats and Desk Pad using local Gemma 4 to auto-save everyday durable facts and stage high-stakes rules/decisions for 1-click review.",
        default_enabled=True,
        requires_local_llm=True,
        lane="local",
        default_interval_sec=21600,
        min_interval_sec=3600,
        max_interval_sec=86400,
    ),
    BackgroundJobDefinition(
        id="metis_mnemosyne_cycle",
        app_id="metis",
        name="Mnemosyne Engine (Closeout & Dreaming)",
        description="Runs overnight high-temp Dream synthesis (~3–6 AM ET) and ensures daily 6 PM ET Episodic Closeout captures non-trading days too.",
        default_enabled=True,
        requires_local_llm=True,
        lane="local",
        default_interval_sec=3600,
        min_interval_sec=900,
        max_interval_sec=86400,
    ),
]


def get_default_background_jobs() -> Dict[str, bool]:
    jobs: Dict[str, bool] = {}
    for job in list_registered_jobs():
        jobs[job.id] = job.default_enabled
    return jobs


def list_registered_jobs() -> List[BackgroundJobDefinition]:
    from .runtime_scope import (
        ALPHA_ALLOWED_JOB_IDS,
        BRIEFCASE_ALLOWED_JOB_IDS,
        is_alpha_standalone,
        is_briefcase_standalone,
    )

    jobs: List[BackgroundJobDefinition] = []
    for app_def in list_active_app_definitions():
        jobs.extend(app_def.background_jobs)
    jobs.extend(SUITE_BACKGROUND_JOBS)
    if is_alpha_standalone():
        return [j for j in jobs if j.id in ALPHA_ALLOWED_JOB_IDS]
    if is_briefcase_standalone():
        return [j for j in jobs if j.id in BRIEFCASE_ALLOWED_JOB_IDS]
    return jobs


def get_default_job_intervals_sec() -> Dict[str, int]:
    return {job.id: int(job.default_interval_sec) for job in list_registered_jobs()}


def get_registered_job(job_id: str) -> BackgroundJobDefinition | None:
    for job in list_registered_jobs():
        if job.id == job_id:
            return job
    return None
