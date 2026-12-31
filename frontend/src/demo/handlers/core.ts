import type {
  AgentActionCard,
  AgentMessage,
  AgentMeta,
  AgentThreadSummary,
  AgentToolStep,
} from "../../core/components/StandardAgentWorkspace";
import type {
  CuratedAppId,
  CuratedListSummary,
  CuratedListsResponse,
} from "../../core/curatedListsApi";
import type {
  AlphaLockSettingsResponse,
  AlphaLockStatus,
  BackgroundJobsStatusResponse,
  DailyBriefingEditorialNote,
  DailyBriefingGreatReads,
  DailyBriefingResponse,
  DeskLiveStreamPreset,
  DeskWeatherResponse,
  GreatReadArticle,
  GreatReadReaderResponse,
  GreatReadTldr,
  LocalLlmProbeResponse,
  ServerActionResponse,
  ServerHealthResponse,
  ServerLogsResponse,
  ServerStatusResponse,
  SpotifyPlayerState,
  SpotifyPlaylistItem,
  SpotifyStatusResponse,
  SpotifyTrackItem,
  SystemSettingsResponse,
  SystemSettingsUpdate,
  SystemVitalsResponse,
} from "../../core/types";
import { getDemoPhotoUrl } from "../demoMedia";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  peekSlice,
  saveSlice,
  todayIsoDate,
} from "../demoStore";

interface CoreDemoState {
  settings: SystemSettingsResponse;
  jobs: BackgroundJobsStatusResponse;
  greatReadsCursor: number;
  greatReadBookmarks: Record<string, GreatReadArticle>;
  greatReadReadIds: string[];
  greatReadHiddenIds: string[];
  editorial: DailyBriefingEditorialNote;
  photoSkipped: number;
  spotifyPlaying: boolean;
  spotifyLiked: Record<string, boolean>;
  curated: Record<CuratedAppId, CuratedListSummary[]>;
  agentThreads: Record<string, { threads: AgentThreadSummary[]; messages: Record<number, AgentMessage[]> }>;
}

const GREAT_READS_POOL: GreatReadArticle[] = [
  {
    id: "gr-1",
    title: "The Second Act of Hyperscaler Capex: Grid Constraints and Custom Silicon",
    deck: "Why power interconnects and custom inference ASICs are reshaping 2027 margin durability across data-center infrastructure.",
    url: "https://arstechnica.com/example-credenza-demo/hyperscaler-grid",
    source: "Ars Technica",
    kicker: "Deep Tech",
    topic: "Tech",
    author: "Elena Vance",
    published_at: "2026-12-16T08:00:00Z",
    image_url: getDemoPhotoUrl(1),
    read_minutes: 7,
  },
  {
    id: "gr-2",
    title: "Inside the Symbiotic Micro-Engines Driving Deep-Ocean Carbon Sinks",
    deck: "How bioluminescent bacterial mats beneath hydrothermal vents recycle methane faster than climate models assumed.",
    url: "https://quantamagazine.org/example-credenza-demo/deep-ocean-carbon",
    source: "Quanta Magazine",
    kicker: "Science & Math",
    topic: "Science",
    author: "Nadia Darwish",
    published_at: "2026-12-15T14:30:00Z",
    image_url: getDemoPhotoUrl(8),
    read_minutes: 6,
  },
  {
    id: "gr-3",
    title: "Why Attention Felt Deeper Before Everything Was Indexed",
    deck: "On notebooks, margin glosses, and the forgotten civic habit of returning to difficult essays a second time.",
    url: "https://aeon.co/example-credenza-demo/deep-attention-notebooks",
    source: "Aeon",
    kicker: "Ideas & Philosophy",
    topic: "Ideas",
    author: "Julian Vance",
    published_at: "2026-12-14T11:15:00Z",
    image_url: getDemoPhotoUrl(7),
    read_minutes: 8,
  },
  {
    id: "gr-4",
    title: "The Illuminated Cloud Atlases of Nineteenth-Century Meteorologists",
    deck: "Hand-tinted lithographs that taught early mariners to read cirrus filaments before barometer radio networks existed.",
    url: "https://publicdomainreview.org/example-credenza-demo/cloud-atlases",
    source: "Public Domain Review",
    kicker: "Archives & Art",
    topic: "History & Art",
    author: "Clara Hollis",
    published_at: "2026-12-13T10:00:00Z",
    image_url: getDemoPhotoUrl(3),
    read_minutes: 5,
  },
  {
    id: "gr-5",
    title: "The Acoustic Tunnel Under an Old Hokkaido Freight Terminal",
    deck: "Local railway engineers discovered a standing bass resonance that still hums whenever winter sea winds shift north.",
    url: "https://atlasobscura.com/example-credenza-demo/acoustic-tunnel",
    source: "Atlas Obscura",
    kicker: "Curiosities & Places",
    topic: "Curiosities",
    author: "Kenji Sato",
    published_at: "2026-12-12T09:15:00Z",
    image_url: getDemoPhotoUrl(5),
    read_minutes: 4,
  },
];

function buildDemoReaderDoc(article: GreatReadArticle): GreatReadReaderResponse {
  return {
    id: article.id,
    title: article.title,
    deck: article.deck,
    url: article.url,
    source: article.source,
    kicker: article.kicker,
    topic: article.topic || "Ideas",
    author: article.author,
    published_at: article.published_at,
    lead_image: article.image_url,
    read_minutes: article.read_minutes,
    word_count: 680,
    cached: true,
    blocks: [
      {
        type: "p",
        text: `${article.deck} Across long-cycle notebooks and field dispatches, patterns emerge slowly before they crystallize into consensus.`,
      },
      {
        type: "h2",
        text: "Why the Signal First Appears at the Edges",
      },
      {
        type: "p",
        text: "Most observers notice structural shifts only once headline metrics move, yet practitioners close to the primary instruments usually see constraint bottlenecks months or years in advance.",
      },
      {
        type: "blockquote",
        text: "Precision comes from comparing primary measurements against first principles rather than chasing noisy daily commentary.",
      },
      {
        type: "p",
        text: "In Credenza Demo Mode, in-app reading renders sanitized typography cleanly alongside an on-demand 3-Bullet TL;DR and direct capture into your Metis Desk Pad.",
      },
    ],
  };
}

function buildDemoTldr(article: GreatReadArticle): GreatReadTldr {
  return {
    headline_takeaway: article.deck,
    bullets: [
      `${article.source} highlights early structural constraints in ${article.kicker.toLowerCase()} before consensus catches up.`,
      "Primary measurement discipline beats reactive short-term noise across complex systems.",
      "Capture key takeaways directly into your Metis Desk Pad for synthesis alongside live workspace telemetry.",
    ],
    why_it_matters: "Separating durable underlying mechanics from passing headlines sharpens long-horizon judgment.",
    model: "demo-sample",
    provider: "demo",
    generated_at: nowIso(),
    cached: false,
  };
}

function buildInitialCoreState(): CoreDemoState {
  const isStandaloneAlpha = import.meta.env.VITE_ALPHA_STANDALONE === "true";
  const isStandaloneBriefcase = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const allRegisteredApps = [
    { id: "stocks", name: "Alpha", subtitle: "GARP & Technical Terminal", description: "Screener, PT Builder, Portfolio, Endgame", category: "command" as const, default_enabled: true },
    { id: "sitroom", name: "Briefcase", subtitle: "Global Conflict & OSINT Tracker", description: "Situation Desk, Map, Theaters, Telemetry", category: "command" as const, default_enabled: true },
    { id: "baseball", name: "Bullpen", subtitle: "Roto Draft & Statcast Lab", description: "Projections, Rater, Draft Board, Radar", category: "command" as const, default_enabled: true },
    { id: "chef", name: "Chef", subtitle: "AI Kitchen, Plan & Cook Mode", description: "Recipes, Meal Plan, Groceries, Cook Mode", category: "home" as const, default_enabled: true },
    { id: "photos", name: "Darkroom", subtitle: "Photo Archive & AI Studio", description: "Timeline, Studio Recipes, Culling, Map", category: "home" as const, default_enabled: true },
    { id: "games", name: "Parlor", subtitle: "Couch Puzzles & 2-Device Play", description: "Wordle, Connections, Sudoku, Crossword, Trivia", category: "play" as const, default_enabled: true },
    { id: "sidequest", name: "Sidequest", subtitle: "Game Hub, Steam & Atlas", description: "Game Library, Interactive Atlas, Video Zone", category: "play" as const, default_enabled: true },
    { id: "watchroom", name: "Tube", subtitle: "Streaming Hub & TV Remotes", description: "Discover, Sports Ticker, Queue, Remotes", category: "home" as const, default_enabled: true },
    { id: "reel", name: "Reel", subtitle: "YouTube Deck, Feeds & AI Briefs", description: "OAuth Sync, Inbox, Shorts Filter, SponsorBlock, AI Briefs", category: "home" as const, default_enabled: true },
    { id: "trips", name: "Wayfinder", subtitle: "U.S. Cities, Sports & Trips", description: "Itineraries, OSRM Routes, Ballparks, Packing", category: "play" as const, default_enabled: true },
  ];
  const registeredApps = isStandaloneAlpha
    ? allRegisteredApps.filter((a) => a.id === "stocks")
    : isStandaloneBriefcase
    ? allRegisteredApps.filter((a) => a.id === "sitroom")
    : allRegisteredApps;

  const allRegisteredJobs = [
    { id: "stocks_refresh", app_id: "stocks", name: "Alpha Quote & Technical Sweep", description: "Refreshes equity quotes, RSI, and 20/50/200-DMAs.", lane: "fast" as const, default_enabled: true, default_interval_sec: 900 },
    { id: "sitroom_sync", app_id: "sitroom", name: "Briefcase Telemetry Pulse", description: "Aggregates OSINT feeds, seismic, flights, and outage signals.", lane: "fast" as const, default_enabled: true, default_interval_sec: 600 },
    { id: "sidequest_enrich", app_id: "sidequest", name: "Sidequest Library Metadata Sync", description: "Updates critic scores, playtimes, and patch notes.", lane: "batch_gpu" as const, default_enabled: false, default_interval_sec: 3600 },
    { id: "photos_vision", app_id: "photos", name: "Darkroom Local Vision Tagging", description: "Tags scenes and perceptual hashes on local archive.", lane: "batch_gpu" as const, default_enabled: false, requires_local_llm: true, default_interval_sec: 7200 },
  ];
  const registeredJobs = isStandaloneAlpha
    ? allRegisteredJobs.filter((j) => j.app_id === "stocks")
    : isStandaloneBriefcase
    ? allRegisteredJobs.filter((j) => j.app_id === "sitroom")
    : allRegisteredJobs;

  const enabledApps: Record<string, boolean> = {};
  for (const app of registeredApps) enabledApps[app.id] = app.default_enabled;

  const settings: SystemSettingsResponse = {
    standalone_app: isStandaloneAlpha ? "stocks" : isStandaloneBriefcase ? "sitroom" : null,
    app_name: isStandaloneAlpha ? "Alpha" : isStandaloneBriefcase ? "Briefcase" : "Credenza",
    gemini_api_key: "",
    gemini_api_key_configured: true,
    gemini_api_key_masked: "demo••••••••key",
    gemini_model: "gemini-helium",
    gemini_live_model: "gemini-4-live",
    available_gemini_models: [
      { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite", tier: "Free / Budget", description: "Fastest & cheapest ($0.30/$2.50 per 1M tokens) — great default for batch jobs & quick chats" },
      { id: "gemini-3.8-flash", label: "Gemini 3.8 Flash", tier: "Balanced", description: "Fast general-purpose Flash with strong tool calling" },
      { id: "gemini-helium", label: "Gemini Helium", tier: "Free / Fast G4", description: "Latest fast Gemini 4 (Dec 2026) — 1M context, 40%+ fewer output tokens, 5 thinking levels ($1.50/$7.50 per 1M)" },
      { id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen", tier: "Free / Fast G4", description: "Fast everyday Gemini 4 upgrade ($1.50/$7.50 per 1M tokens)" },
      { id: "gemini-4-neon", label: "Gemini 4 Neon", tier: "Paid / Frontier", description: "Frontier-level Gemini 4 intelligence ($3.00/$15.00 per 1M tokens)" },
      { id: "gemini-4-carbon", label: "Gemini 4 Carbon", tier: "Paid / Deep Science", description: "Deep reasoning for agentic science, chemistry & complex analysis ($4.00/$20.00 per 1M tokens)" },
    ],
    available_gemini_live_models: [
      { id: "gemini-4-live", label: "Gemini 4 Live", tier: "live", description: "Low-latency duplex voice & barge-in" },
    ],
    local_llm_enabled: true,
    local_llm_url: "http://127.0.0.1:11434",
    local_llm_model: "gemma4:e4b-it-q4_K_M",
    local_llm_routing: "hybrid",
    local_llm_app_routes: { stocks: "auto", sitroom: "local", chef: "local" },
    tmdb_api_key_configured: true,
    tmdb_api_key_masked: "demo••••••••tmdb",
    google_places_api_key_configured: false,
    ticketmaster_api_key_configured: false,
    firecrawl_api_key_configured: true,
    firecrawl_api_key_masked: "••••demo",
    finnhub_api_key_configured: true,
    finnhub_api_key_masked: "••••demo",
    home_city: "Boston",
    home_airport: "BOS",
    ui_theme: "obsidian",
    enabled_apps: enabledApps,
    background_jobs: {
      stocks_refresh: true,
      sitroom_sync: true,
      sidequest_enrich: false,
      photos_vision: false,
    },
    job_intervals_sec: { stocks_refresh: 900, sitroom_sync: 600, sidequest_enrich: 3600, photos_vision: 7200 },
    chef_flux_batch_size: 4,
    chef_flux_gpu_batch_size: 8,
    photos_vision_batch_size: 12,
    batch_gpu_lane_paused: false,
    market_refresh_schedule: {
      mode: "work_hours",
      timezone: "America/New_York",
      work_start_hour: 9,
      work_end_hour: 16,
      weekdays_only: true,
      active_interval_sec: 120,
      offhours_mode: "23x5_crypto",
      offhours_interval_sec: 300,
      offhours_full_refresh: "throttled",
      desk_extended_tickers: true,
    },
    registered_apps: registeredApps,
    registered_jobs: registeredJobs,
  };

  const now = nowIso();
  const jobs: BackgroundJobsStatusResponse = {
    in_active_market_window: true,
    market_window_label: "RTH Demo Session (ET)",
    market_session: "regular",
    market_session_label: "Regular Hours (Simulated)",
    recommended_ticker_poll_sec: 120,
    market_refresh_schedule: settings.market_refresh_schedule!,
    local_llm_enabled: true,
    local_llm_interactive_busy: false,
    batch_gpu_lane_paused: false,
    active_batch_gpu_job: null,
    jobs: registeredJobs.map((j, idx) => ({
      ...j,
      requires_local_llm: Boolean(j.requires_local_llm),
      enabled: Boolean(settings.background_jobs[j.id]),
      parent_app_enabled: true,
      can_run: true,
      effective_state: settings.background_jobs[j.id] ? "active" : "paused",
      state_label: settings.background_jobs[j.id] ? "Active (Demo)" : "Paused",
      execution_mode: "demo_simulated",
      configured_interval_sec: j.default_interval_sec ?? 900,
      effective_interval_sec: j.default_interval_sec ?? 900,
      running: false,
      last_run_at: now,
      last_duration_ms: 420 + idx * 180,
      last_status: "ok",
      last_summary: "Sample demo snapshot synced cleanly.",
      last_error: "",
      next_run_at: now,
      run_count: 12 + idx * 4,
    })),
    generated_at: now,
  };

  const curated: Record<CuratedAppId, CuratedListSummary[]> = {
    chef: [
      {
        id: 101,
        app_id: "chef",
        slug: "weeknight-essentials",
        title: "Essential 30-Minute Classics",
        subtitle: "High-leverage weeknight techniques matched to your Vault & Pantry",
        source_name: "Credenza Kitchen Editorial",
        source_url: "",
        score_label: "Rating",
        score_max: 10,
        category_label: "Technique",
        is_builtin: true,
        enabled_for_advice: true,
        total_items: 4,
        done_count: 2,
        active_count: 1,
        available_count: 4,
        completion_pct: 50,
        category_breakdown: [
          { category: "Skillet", total: 2, done: 1, active: 1, available: 2 },
          { category: "Pasta", total: 2, done: 1, active: 0, available: 2 },
        ],
        items: [
          { id: 1, list_id: 101, rank: 1, title: "Miso Butter Seared Salmon", year: "2026", category: "Skillet", sub_type: "Dinner", score: 9.4, platform_hint: "20 min", note: "Matches Vault recipe #1", user_status: "done", user_rating: 9, match_state: "done", match_label: "Cooked Twice", matched_local_id: 1, matched_meta: {} },
          { id: 2, list_id: 101, rank: 2, title: "Rigatoni alla Vodka with Calabrian Chili", year: "2026", category: "Pasta", sub_type: "Dinner", score: 9.2, platform_hint: "25 min", note: "Matches Vault recipe #2", user_status: "queued", user_rating: null, match_state: "active", match_label: "In Vault", matched_local_id: 2, matched_meta: {} },
          { id: 3, list_id: 101, rank: 3, title: "Crispy Skin Chicken Thighs & Herb Jus", year: "2026", category: "Skillet", sub_type: "Dinner", score: 9.0, platform_hint: "30 min", note: "Matches Vault recipe #3", user_status: "done", user_rating: 8, match_state: "done", match_label: "Cooked", matched_local_id: 3, matched_meta: {} },
          { id: 4, list_id: 101, rank: 4, title: "Cacio e Pepe", year: "2026", category: "Pasta", sub_type: "Dinner", score: 8.9, platform_hint: "18 min", note: "Classic Roman emulsion", user_status: "", user_rating: null, match_state: "available", match_label: "Ready", matched_local_id: null, matched_meta: {} },
        ],
        created_at: now,
        updated_at: now,
      },
    ],
    sidequest: [
      {
        id: 201,
        app_id: "sidequest",
        slug: "pc-gamer-top-rpgs",
        title: "Modern RPG & Tactics Canon",
        subtitle: "Critically acclaimed open-world & tactical adventures matched to your library",
        source_name: "Sidequest Curated",
        source_url: "",
        score_label: "Metacritic",
        score_max: 100,
        category_label: "Genre",
        is_builtin: true,
        enabled_for_advice: true,
        total_items: 4,
        done_count: 2,
        active_count: 1,
        available_count: 1,
        completion_pct: 50,
        category_breakdown: [
          { category: "Action RPG", total: 2, done: 1, active: 1, available: 0 },
          { category: "Tactics", total: 2, done: 1, active: 0, available: 1 },
        ],
        items: [
          { id: 21, list_id: 201, rank: 1, title: "Elden Ring: Shadow Edition", year: "2024", category: "Action RPG", sub_type: "Steam", score: 96, platform_hint: "PC", note: "Owned in demo library", user_status: "done", user_rating: 10, match_state: "done", match_label: "Completed", matched_local_id: 1, matched_meta: {} },
          { id: 22, list_id: 201, rank: 2, title: "Baldur's Gate III", year: "2023", category: "Tactics", sub_type: "Steam", score: 96, platform_hint: "PC", note: "Owned in demo library", user_status: "done", user_rating: 10, match_state: "done", match_label: "Completed", matched_local_id: 2, matched_meta: {} },
          { id: 23, list_id: 201, rank: 3, title: "Chronicles of Starfall", year: "2026", category: "Action RPG", sub_type: "Steam", score: 91, platform_hint: "PC", note: "Active Atlas workspace", user_status: "queued", user_rating: null, match_state: "active", match_label: "Playing Now", matched_local_id: 3, matched_meta: {} },
          { id: 24, list_id: 201, rank: 4, title: "Hades II", year: "2025", category: "Tactics", sub_type: "Steam", score: 93, platform_hint: "PC", note: "On demo wishlist", user_status: "", user_rating: null, match_state: "available", match_label: "Wishlist", matched_local_id: null, matched_meta: {} },
        ],
        created_at: now,
        updated_at: now,
      },
    ],
    watchroom: [
      {
        id: 301,
        app_id: "watchroom",
        slug: "prestige-scifi-series",
        title: "Prestige Sci-Fi & Thrillers",
        subtitle: "Critically acclaimed shows matched to your active streaming subscriptions",
        source_name: "Tube Editorial",
        source_url: "",
        score_label: "Score",
        score_max: 10,
        category_label: "Genre",
        is_builtin: true,
        enabled_for_advice: true,
        total_items: 3,
        done_count: 1,
        active_count: 1,
        available_count: 1,
        completion_pct: 33,
        category_breakdown: [
          { category: "Sci-Fi", total: 2, done: 1, active: 1, available: 0 },
          { category: "Thriller", total: 1, done: 0, active: 0, available: 1 },
        ],
        items: [
          { id: 31, list_id: 301, rank: 1, title: "Severance", year: "2025", category: "Sci-Fi", sub_type: "Series", score: 9.2, platform_hint: "Apple TV+", note: "Season 2 complete", user_status: "done", user_rating: 9, match_state: "done", match_label: "Watched", matched_local_id: 1, matched_meta: {} },
          { id: 32, list_id: 301, rank: 2, title: "Andor", year: "2025", category: "Sci-Fi", sub_type: "Series", score: 9.0, platform_hint: "Disney+", note: "Queued for tonight", user_status: "queued", user_rating: null, match_state: "active", match_label: "In Queue", matched_local_id: 2, matched_meta: {} },
          { id: 33, list_id: 301, rank: 3, title: "Slow Horses", year: "2025", category: "Thriller", sub_type: "Series", score: 8.8, platform_hint: "Apple TV+", note: "Streaming now", user_status: "", user_rating: null, match_state: "available", match_label: "Apple TV+", matched_local_id: null, matched_meta: {} },
        ],
        created_at: now,
        updated_at: now,
      },
    ],
  };

  const editorial: DailyBriefingEditorialNote = {
    date_et: todayIsoDate(),
    headline: "Semis & Grid Infrastructure Lead While Two Pre-Buy Setups Enter Strike Range",
    deck: "A disciplined read of your synthetic $500K Alpha book, heightened Red Sea shipping watch, and tonight's 25-minute salmon prep.",
    body: "With semiconductors and utility grid equipment showing relative strength against a slightly firmer 10-year yield, the sample portfolio stays comfortably inside the 0.85–1.15 beta guardrail while holding an ample $160K cash reserve.\n\nElsewhere across the desk: Briefcase keeps Strait of Hormuz freight spreads at Elevated watch, Chef flags wild salmon fillets ready for tonight's miso-butter glaze, and Wayfinder shows sunny autumn afternoons for your upcoming Boston weekend.",
    bullets: [
      "MSFT and COST sit within 1.5% of staged Pre-Buy strike levels; NVDA remains a Core compounder above both DMAs.",
      "Briefcase shows calm domestic weather with moderate maritime transit rerouting alerts.",
      "Tonight in Chef: Miso Butter Seared Salmon (20 min prep) — pantry ingredients stocked.",
    ],
    generated_at: now,
    model: "demo-synthetic-brief",
    provider: "demo",
    alpha_locked: false,
    cached: true,
  };

  return {
    settings,
    jobs,
    greatReadsCursor: 0,
    greatReadBookmarks: {},
    greatReadReadIds: [],
    greatReadHiddenIds: [],
    editorial,
    photoSkipped: 0,
    spotifyPlaying: true,
    spotifyLiked: { "spotify:track:demo1": true, "spotify:track:demo2": true },
    curated,
    agentThreads: {},
  };
}

function buildDemoGreatReads(st: CoreDemoState): DailyBriefingGreatReads {
  const bookmarks = st.greatReadBookmarks || {};
  const readSet = new Set(st.greatReadReadIds || []);
  const hiddenSet = new Set(st.greatReadHiddenIds || []);
  const visible = GREAT_READS_POOL.filter((a) => !hiddenSet.has(a.id)).map((a) => ({
    ...a,
    saved: Boolean(bookmarks[a.id]),
    read: readSet.has(a.id),
  }));
  const saved_articles = Object.values(bookmarks)
    .sort((a, b) => String(b.saved_at || "").localeCompare(String(a.saved_at || "")))
    .map((a) => ({ ...a, saved: true, read: readSet.has(a.id) }));
  const poolCount = visible.length;
  const cursor = poolCount > 0 ? st.greatReadsCursor % poolCount : 0;
  const featured = poolCount > 0 ? visible[cursor] : null;
  const more_reads = visible.filter((_, i) => i !== cursor).slice(0, 3);
  return {
    featured,
    more_reads,
    articles: visible,
    saved_articles,
    saved_count: saved_articles.length,
    read_count: visible.filter((a) => a.read).length,
    pool_count: poolCount,
    cursor,
    fetched_at: nowIso(),
    stale: false,
  };
}

function getCoreState(): CoreDemoState {
  return loadSlice("core", buildInitialCoreState);
}

function saveCoreState(st: CoreDemoState): void {
  saveSlice("core", st);
}

const AGENT_META_MAP: Record<string, AgentMeta> = {
  stocks: {
    app_id: "stocks",
    title: "Alpha Analyst",
    subtitle: "Portfolio stress-testing, valuation checks, and Pre-Buy playbook review",
    accent: "cyan",
    tools: ["portfolio_snapshot", "pt_builder_math", "playbook_hurdles", "earnings_calendar"],
    sample_prompts: [
      { id: "st-1", tag: "Playbook", level: "Intermediate", title: "Audit Portfolio Guardrails", what_you_learn: "Check barbell cash buffer, sector cap, and beta band", prompt: "Audit my portfolio against the Investor Playbook hurdles and flag any concentration risks." },
      { id: "st-2", tag: "Pre-Buy", level: "Beginner", title: "Rank Pre-Buy Candidates", what_you_learn: "Compare upside-to-base and asymmetry R/R across staged names", prompt: "Which Pre-Buy candidate offers the cleanest risk-reward today?" },
    ],
  },
  sitroom: {
    app_id: "sitroom",
    title: "Intel Officer",
    subtitle: "OSINT triangulation, theater escalation, and market proxy transmission",
    accent: "rose",
    tools: ["theater_deltas", "osint_wire", "market_proxies"],
    sample_prompts: [
      { id: "sr-1", tag: "Chokepoints", level: "Intermediate", title: "Summarize Shipping Risks", what_you_learn: "Connect maritime advisories to energy & freight proxies", prompt: "Give me a crisp summary of the top two active maritime flashpoints and their market transmission channels." },
    ],
  },
  baseball: {
    app_id: "baseball",
    title: "Bench Coach",
    subtitle: "5x5 Roto valuation, Breakout Radar, and Draft Room strategy",
    accent: "amber",
    tools: ["player_rater", "breakout_radar", "scratch_pad"],
    sample_prompts: [
      { id: "bb-1", tag: "Draft", level: "Beginner", title: "Value Bats in Tiers 3–5", what_you_learn: "Find positive auction surplus above ADP", prompt: "Who are the highest-surplus hitters in our Player Rater right now?" },
    ],
  },
  chef: {
    app_id: "chef",
    title: "Sous Chef",
    subtitle: "Pantry-first dinner ideas, scaling, and flavor pairings",
    accent: "amber",
    tools: ["pantry_inventory", "meal_plan", "recipe_vault"],
    sample_prompts: [
      { id: "ch-1", tag: "Dinner", level: "Beginner", title: "30-Min Pantry Dinner", what_you_learn: "Match expiring fridge items to Recipe Vault", prompt: "What should I cook tonight using items already in the fridge?" },
    ],
  },
  photos: {
    app_id: "photos",
    title: "Archivist",
    subtitle: "Color recipe advice, culling triage, and album organization",
    accent: "rose",
    tools: ["photo_facets", "cull_summary", "edit_recipes"],
    sample_prompts: [
      { id: "ph-1", tag: "Studio", level: "Beginner", title: "Contrast & Golden Hour", what_you_learn: "Dial in darkroom tone curves without clipping shadows", prompt: "Suggest a clean filmic preset starting point for sunset landscapes." },
    ],
  },
  games: {
    app_id: "games",
    title: "Game Master",
    subtitle: "Spoiler-free puzzle hints for Connections, Wordle, and Sudoku",
    accent: "emerald",
    tools: ["active_room", "hint_coach"],
    sample_prompts: [
      { id: "gm-1", tag: "Hint", level: "Beginner", title: "Wordle Strategy", what_you_learn: "Maximize consonant elimination in opener pairs", prompt: "Give me a spoiler-free tip for solving 5-letter Wordle boards faster." },
    ],
  },
  sidequest: {
    app_id: "sidequest",
    title: "Loremaster",
    subtitle: "Spoiler-free quest nudges, crafting math, and backlog curation",
    accent: "amber",
    tools: ["quest_journal", "map_pins", "library_shelf"],
    sample_prompts: [
      { id: "sq-1", tag: "Next Up", level: "Beginner", title: "Pick Tonight's Game", what_you_learn: "Match backlog runtime to a 90-minute evening session", prompt: "Recommend what to play tonight from my backlog if I only have 90 minutes." },
    ],
  },
  watchroom: {
    app_id: "watchroom",
    title: "Program Director",
    subtitle: "Subscription discovery, live sports slates, and queue triage",
    accent: "violet",
    tools: ["subscriptions", "sports_ticker", "watch_queue"],
    sample_prompts: [
      { id: "wr-1", tag: "Tonight", level: "Beginner", title: "Build Tonight's Double Feature", what_you_learn: "Pair a live game window with a queued series episode", prompt: "What fits best tonight based on my active streaming services?" },
    ],
  },
  reel: {
    app_id: "reel",
    title: "Reel YouTube Curator",
    subtitle: "Subscription inbox, custom folders, transcripts, AI briefs & queue",
    accent: "rose",
    tools: ["get_reel_inbox", "search_reel_youtube", "get_reel_video_transcript_or_brief", "manage_reel_queue"],
    sample_prompts: [
      { id: "rl-1", tag: "Inbox", level: "Beginner", title: "Digest My Unwatched Videos", what_you_learn: "Ranks latest unwatched uploads with Shorts hidden", prompt: "Pick the top 3 unwatched videos from my Reel inbox worth watching tonight." },
    ],
  },
};

function buildSpotifyState(st: CoreDemoState): SpotifyPlayerState {
  const track: SpotifyTrackItem = {
    id: "demo1",
    uri: "spotify:track:demo1",
    name: "Midnight Observatory",
    artists: "Chromatics & Signal",
    album_name: "Night Shift Sessions",
    album_art_url: getDemoPhotoUrl(5),
    duration_ms: 234_000,
    external_url: "https://open.spotify.com",
    item_type: "track",
  };
  return {
    active: true,
    is_playing: st.spotifyPlaying,
    progress_ms: 78_000,
    duration_ms: track.duration_ms,
    shuffle_state: false,
    repeat_state: "off",
    timestamp_ms: Date.now(),
    device: { id: "demo-desk", name: "Credenza Studio Monitors", type: "Computer", is_active: true, is_restricted: false, volume_percent: 62 },
    item: track,
  };
}

function buildDailyBriefing(st: CoreDemoState): DailyBriefingResponse {
  const alphaSlice = peekSlice<{
    cash?: number;
    holdings?: Array<{ symbol: string; shares: number; avg_cost: number }>;
    stocks?: Array<{ symbol: string; price?: number | null; change_pct?: number | null }>;
  }>("alpha");
  const sitSlice = peekSlice<{
    global_brief?: { headline: string; summary: string; alert_level: string; generated_at: string };
    theaters?: Array<{ id: string; name: string; escalation_score: number; events_24h?: number }>;
  }>("briefcase");
  const chefSlice = peekSlice<{
    plan?: Array<{ id: number; plan_date: string; meal_slot: string; recipe_id: number | null; title?: string; custom_title?: string; servings: number; prep_reminder_time: string; prep_reminder_text: string }>;
    pantry?: Array<{ id: number; item_name?: string; name?: string; location: string; quantity_text?: string; expires_on: string | null; days_until_expiry: number | null; expiry_status: string }>;
    groceries?: Array<{ id: number; checked: boolean }>;
  }>("chef");

  const stockPriceMap = new Map<string, { price: number; change_pct: number }>();
  for (const s of alphaSlice?.stocks || []) {
    if (s.price != null) {
      stockPriceMap.set(s.symbol, { price: s.price, change_pct: s.change_pct ?? 0 });
    }
  }
  const holdings = (alphaSlice?.holdings && alphaSlice.holdings.length > 0
    ? alphaSlice.holdings.map((h) => {
        const q = stockPriceMap.get(h.symbol);
        return {
          symbol: h.symbol,
          shares: h.shares,
          avg_cost: h.avg_cost,
          price: q?.price ?? h.avg_cost,
          change_pct: q?.change_pct ?? 0.65,
        };
      })
    : [
        { symbol: "NVDA", shares: 540, avg_cost: 124.5, price: 162.4, change_pct: 1.85 },
        { symbol: "MSFT", shares: 185, avg_cost: 396.0, price: 438.2, change_pct: 0.92 },
        { symbol: "LLY", shares: 72, avg_cost: 765.0, price: 842.5, change_pct: -0.45 },
      ]);
  const cash = alphaSlice?.cash ?? 162_450;
  const eqVal = holdings.reduce((s, h) => s + h.shares * h.price, 0);
  const dayPnl = holdings.reduce((s, h) => s + h.shares * h.price * ((h.change_pct || 0) / 100), 0);

  const todayStr = todayIsoDate();
  const featuredPhotoId = ((st.photoSkipped % 8) + 1);
  const base = {
    meta: {
      generated_at: nowIso(),
      date_et: todayStr,
      date_label: new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" }),
      greeting: "Good morning",
      alpha_locked: false,
      telegram_ready: false,
    },
    alpha: {
      enabled: st.settings.enabled_apps.stocks ?? true,
      locked: false,
      regime: "Constructive Pullback",
      indices: [
        { symbol: "SPY", name: "S&P 500", price: 602.45, change_pct: 0.48 },
        { symbol: "QQQ", name: "Nasdaq 100", price: 524.18, change_pct: 0.82 },
        { symbol: "IWM", name: "Russell 2000", price: 228.9, change_pct: -0.19 },
      ],
      commodities: [
        { symbol: "GC=F", name: "Gold", price: 2684.3, change_pct: 0.31 },
        { symbol: "CL=F", name: "WTI Crude", price: 70.15, change_pct: -0.64 },
      ],
      tactical: { composite_score: 28, regime: "Constructive / Selective" },
    portfolio: {
      total_value: Math.round(eqVal + cash),
      cash: Math.round(cash),
      day_pnl: Math.round(dayPnl),
      day_pnl_pct: eqVal > 0 ? Number(((dayPnl / (eqVal + cash)) * 100).toFixed(2)) : 0.4,
      holding_count: holdings.length,
      top_movers: holdings.slice(0, 4).map((h) => ({ symbol: h.symbol, price: h.price, change_pct: h.change_pct })),
    },
    playbook: {
      holdings_count: holdings.length,
      max_holdings: 19,
      holdings_cap_status: holdings.length > 19 ? "over" : holdings.length === 19 ? "at" : "ok",
      permanent_cash_buffer_usd: 100_000,
      deployable_cash_usd: Math.max(0, Math.round(cash) - 100_000),
      beta_band_status: "ok",
      breach_count: 0,
      breaches: [],
    },
    macro: {
      quadrant: "Reflation",
      regime_label: "Constructive Risk-On",
      drift_label: "Steady Growth Impulse",
      exposure_status: "in_band",
      tailwind_weight_pct: 64.5,
      headwind_weight_pct: 8.2,
    },
    prebuy: {
      in_buy_zone_count: 2,
      in_buy_zone: [
        { symbol: "MSFT", current_price: 438.2, target_price: 440, distance_pct: -0.41, planned_amount: 12000 },
        { symbol: "COST", current_price: 912.5, target_price: 915, distance_pct: -0.27, planned_amount: 10000 },
      ],
    },
    },
    briefcase: {
      enabled: st.settings.enabled_apps.sitroom ?? true,
      global_brief: sitSlice?.global_brief ?? {
        headline: "Red Sea Escort Ops & East Asia Grid Drills Lead Overnight OSINT",
        summary: "Commercial shipping reroutes keep container premiums elevated; energy pipelines & domestic weather remain orderly.",
        alert_level: "elevated",
        generated_at: nowIso(),
      },
      osint_triage: {
        cluster_count: 6,
        watch_alert_count: 2,
        summary: "Maritime corridor delays and telecom cable inspections dominate overnight dispatch clusters.",
        generated_at: nowIso(),
      },
      theater_deltas: (sitSlice?.theaters || [
        { id: "redsea", name: "Red Sea & Gulf", escalation_score: 74, events_24h: 12 },
        { id: "easteurope", name: "Eastern Europe", escalation_score: 68, events_24h: 16 },
        { id: "indopacific", name: "Indo-Pacific", escalation_score: 54, events_24h: 9 },
      ]).map((t) => ({
        theater: t.name,
        escalation_score: t.escalation_score,
        delta: 2,
        high_crit_count: 2,
        article_count: t.events_24h ?? 8,
        metric_date: todayStr,
      })),
      top_headlines: [
        { title: "Naval Escort Corridors Hold Steady Through Bab el-Mandeb", source: "Maritime Wire", theater: "Red Sea & Gulf", severity: "high", url: "#sitroom/theaters" },
        { title: "Grid Operators Add Winter Peak Reserve Margin Across New England", source: "Civic Desk", theater: "Domestic", severity: "low", url: "#sitroom/domestic" },
      ],
      watch_rules_count: 4,
      domestic_headline: "Quiet domestic slate — crisp 41°F morning in Boston, coastal wind advisory tonight.",
      domestic_updated_at: nowIso(),
    },
    chef: {
      enabled: st.settings.enabled_apps.chef ?? true,
      today_meals: (chefSlice?.plan && chefSlice.plan.length > 0)
        ? chefSlice.plan.slice(0, 2).map((m) => ({
            id: m.id,
            plan_date: m.plan_date,
            meal_slot: m.meal_slot,
            recipe_id: m.recipe_id ?? null,
            title: m.title || m.custom_title || "Planned Meal",
            servings: m.servings,
            prep_reminder_time: m.prep_reminder_time,
            prep_reminder_text: m.prep_reminder_text,
          }))
        : [{ id: 1, plan_date: todayStr, meal_slot: "dinner", recipe_id: 1, title: "Miso Butter Seared Salmon", servings: 2, prep_reminder_time: "17:45", prep_reminder_text: "Pat fillets dry 20 min before searing" }],
      tomorrow_meals: [{ id: 2, plan_date: todayStr, meal_slot: "dinner", recipe_id: 2, title: "Rigatoni alla Vodka with Calabrian Chili", servings: 4, prep_reminder_time: "18:00", prep_reminder_text: "Reserve 1 cup pasta water" }],
      expiring_pantry: (chefSlice?.pantry || [])
        .filter((p) => p.expiry_status === "soon")
        .slice(0, 3)
        .map((p) => ({
          id: p.id,
          name: p.name || p.item_name || "Item",
          location: p.location,
          quantity_text: p.quantity_text || "1",
          expires_on: p.expires_on,
          days_until_expiry: p.days_until_expiry,
          expiry_status: p.expiry_status,
        })),
      pantry_count: chefSlice?.pantry?.length ?? 4,
      expiring_soon_count: 2,
      unchecked_groceries_count: chefSlice?.groceries ? chefSlice.groceries.filter((g) => !g.checked).length : 3,
      hopper_count: 3,
      hopper_unsynced_count: 1,
      hopper_active: [
        { id: 1, recipe_id: 1, title: "Miso Butter Seared Salmon", use_first: true, plan_date: todayStr, servings: 2, groceries_synced: true, total_minutes: 20 },
        { id: 2, recipe_id: 2, title: "Rigatoni alla Vodka with Calabrian Chili", use_first: false, plan_date: "", servings: 4, groceries_synced: false, total_minutes: 25 },
        { id: 3, recipe_id: 3, title: "Crispy Skin Chicken Thighs & Herb Jus", use_first: false, plan_date: "", servings: 4, groceries_synced: true, total_minutes: 30 },
      ],
    },
    watchroom: {
      enabled: st.settings.enabled_apps.watchroom ?? true,
      favorite_teams_count: 3,
      live_games: [
        { id: "esp-1", league: "nba", name: "BOS 94 vs NYK 89", status_detail: "Q4 · 4:12", broadcasts: ["ESPN"] },
      ],
      upcoming_games: [
        { id: "esp-2", league: "nhl", name: "BOS @ TOR", status_detail: "Tonight 7:30 PM ET", broadcasts: ["NESN", "NHL Network"] },
      ],
      queue_items: [
        { id: 1, title: "Andor", media_type: "tv", status: "queued", year: 2025, services: ["Disney+"] },
        { id: 2, title: "Slow Horses", media_type: "tv", status: "watching", year: 2025, services: ["Apple TV+"] },
      ],
      slate_loaded: true,
    },
    trips: {
      enabled: st.settings.enabled_apps.trips ?? true,
      upcoming: [
        { id: 1, name: "Boston & Fenway Weekend", destination_city: "Boston", destination_state: "MA", start_date: todayStr, end_date: todayStr, days_until: 12 },
      ],
      bucket_count: 4,
      completed_count: 2,
      bucket_next: [
        { id: 1, title: "Acadia Autumn Foliage & Lobsters", destination_city: "Bar Harbor", destination_state: "ME", target_season: "Fall", est_days: 4, priority: "next" },
        { id: 2, title: "Chicago River Architecture & Wrigley", destination_city: "Chicago", destination_state: "IL", target_season: "Summer", est_days: 3, priority: "someday" },
      ],
    },
    photos: {
      enabled: st.settings.enabled_apps.photos ?? true,
      total_photos: 8,
      on_this_day_count: 3,
      featured: {
        id: featuredPhotoId,
        mode: "featured",
        years_ago: 2,
        filename: `demo_frame_0${featuredPhotoId}.jpg`,
        captured_date: "2024-10-14",
        location_label: "Acadia National Park, ME",
        ai_caption: "Granite coastline bathed in crisp October twilight — Darkroom sample vault.",
        favorite: true,
        thumb_url: getDemoPhotoUrl(featuredPhotoId),
      },
    },
    games: {
      enabled: st.settings.enabled_apps.games ?? true,
      total_games: 7,
      daily_streak: 5,
      played_today: ["wordle"],
      recent_game: { game_type: "wordle", title: "Wordle 4/6", outcome: "Solved in 4 guesses", completed_at: nowIso() },
      daily_puzzles: [
        { id: "wordle", label: "Wordle", hash: "#/games/wordle", played_today: true },
        { id: "connections", label: "Connections", hash: "#/games/connections", played_today: false },
        { id: "sudoku", label: "Sudoku", hash: "#/games/sudoku", played_today: false },
        { id: "crossword", label: "Mini Crossword", hash: "#/games/crossword", played_today: false },
      ],
    },
    editorial: st.editorial,
    great_reads: buildDemoGreatReads(st),
    suite: {
      nudges: [
        { id: 1, category: "prebuy", severity: "info", title: "2 Pre-Buy names in strike range", body: "MSFT and COST sit within 1.5% of staged target entry prices.", action_hash: "#/prebuy", created_at: nowIso() },
      ],
      jobs: {
        total_jobs: st.jobs.jobs.length,
        enabled_jobs: st.jobs.jobs.filter((j) => j.enabled).length,
        running_jobs: [],
        errored_jobs: [],
        batch_gpu_lane_paused: false,
      },
      tasks: {
        open_count: 3,
        overdue_count: 0,
        due_today_count: 2,
        upcoming_count: 1,
        todo_count: 1,
        pinned_today_count: 2,
        pinned_today_items: [
          { id: 1, title: "Review NVDA vs MSFT custom price target assumptions in Target Lock", due_at: nowIso(), is_overdue: false, priority: 1, app_tag: "alpha", pinned_today: true },
          { id: 2, title: "Marinate wild salmon with white miso & ginger before 5:45 PM", due_at: nowIso(), is_overdue: false, priority: 2, app_tag: "chef", pinned_today: true },
        ],
        top_three_items: [
          { id: 1, title: "Review NVDA vs MSFT custom price target assumptions in Target Lock", due_at: nowIso(), is_overdue: false, priority: 1, app_tag: "alpha", pinned_today: true },
          { id: 2, title: "Marinate wild salmon with white miso & ginger before 5:45 PM", due_at: nowIso(), is_overdue: false, priority: 2, app_tag: "chef", pinned_today: true },
          { id: 3, title: "Confirm Fenway seat section for Saturday afternoon game", due_at: nowIso(), is_overdue: false, priority: 2, app_tag: "wayfinder", pinned_today: false },
        ],
        overdue_items: [],
        due_today_items: [
          { id: 1, title: "Review NVDA vs MSFT custom price target assumptions in Target Lock", due_at: nowIso(), is_overdue: false, priority: 1, app_tag: "alpha", pinned_today: true },
          { id: 2, title: "Marinate wild salmon with white miso & ginger before 5:45 PM", due_at: nowIso(), is_overdue: false, priority: 2, app_tag: "chef", pinned_today: true },
        ],
        upcoming_items: [{ id: 3, title: "Confirm Fenway seat section for Saturday afternoon game", due_at: nowIso(), is_overdue: false, priority: 2, app_tag: "wayfinder", pinned_today: false }],
        todos: [{ id: 4, title: "Explore Sidequest Interactive Atlas pins in Frostspire Peaks", due_at: null, priority: 3, app_tag: "sidequest", pinned_today: false }],
      },
    },
  };
  return base;
}

export function handleCoreDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  const st = getCoreState();

  if (path === "/api/health") {
    const res: ServerHealthResponse = {
      status: "ok",
      pid: 4242,
      boot_id: "demo-browser-boot",
      started_at: nowIso(),
      uptime_sec: Math.round(performance.now() / 1000),
    };
    return res;
  }

  if (path === "/api/system/settings") {
    if (method === "PUT") {
      const upd = (body || {}) as SystemSettingsUpdate;
      st.settings = {
        ...st.settings,
        ...(upd.ui_theme ? { ui_theme: upd.ui_theme } : {}),
        ...(upd.home_city ? { home_city: upd.home_city } : {}),
        ...(upd.home_airport ? { home_airport: upd.home_airport } : {}),
        ...(upd.local_llm_enabled !== undefined ? { local_llm_enabled: upd.local_llm_enabled } : {}),
        ...(upd.local_llm_model ? { local_llm_model: upd.local_llm_model } : {}),
        ...(upd.enabled_apps ? { enabled_apps: { ...st.settings.enabled_apps, ...upd.enabled_apps } } : {}),
        ...(upd.background_jobs ? { background_jobs: { ...st.settings.background_jobs, ...upd.background_jobs } } : {}),
        ...(upd.clear_firecrawl_api_key
          ? { firecrawl_api_key_configured: false, firecrawl_api_key_masked: "" }
          : upd.firecrawl_api_key
          ? {
              firecrawl_api_key_configured: true,
              firecrawl_api_key_masked: `••••${upd.firecrawl_api_key.slice(-4)}`,
            }
          : {}),
        ...(upd.clear_finnhub_api_key
          ? { finnhub_api_key_configured: false, finnhub_api_key_masked: "" }
          : upd.finnhub_api_key
          ? {
              finnhub_api_key_configured: true,
              finnhub_api_key_masked: `••••${upd.finnhub_api_key.slice(-4)}`,
            }
          : {}),
      };
      for (const job of st.jobs.jobs) {
        job.enabled = Boolean(st.settings.background_jobs[job.id]);
        job.effective_state = job.enabled ? "active" : "paused";
        job.state_label = job.enabled ? "Active (Demo)" : "Paused";
      }
      saveCoreState(st);
    }
    return { ...st.settings, job_statuses: st.jobs.jobs };
  }

  if (path === "/api/system/finnhub/status") {
    const ok = Boolean(st.settings.finnhub_api_key_configured);
    return {
      configured: ok,
      masked: st.settings.finnhub_api_key_masked || "",
      ok: ok ? true : null,
      sample_symbol: ok ? "AAPL" : null,
      sample_price: ok ? 248.35 : null,
      error: ok ? "" : "Finnhub API key not configured",
    };
  }

  if (path === "/api/system/firecrawl/status") {
    return {
      configured: Boolean(st.settings.firecrawl_api_key_configured),
      masked: st.settings.firecrawl_api_key_masked || "",
      ok: Boolean(st.settings.firecrawl_api_key_configured),
      remaining_credits: st.settings.firecrawl_api_key_configured ? 1200 : null,
      plan_credits: st.settings.firecrawl_api_key_configured ? 1000 : null,
      billing_period_start: "2026-12-21T00:00:00Z",
      billing_period_end: "2027-01-21T00:00:00Z",
      cached_urls: 4,
      error: "",
    };
  }

  if (path === "/api/system/firecrawl/test" && method === "POST") {
    return {
      configured: true,
      ok: true,
      remaining_credits: 1200,
      plan_credits: 1000,
      billing_period_start: "2026-12-21T00:00:00Z",
      billing_period_end: "2027-01-21T00:00:00Z",
      cached_urls: 4,
      error: "",
    };
  }

  if (path === "/api/system/firecrawl/scrape" && method === "POST") {
    const reqUrl = String((body as { url?: string } | null)?.url || "https://example.com");
    return {
      url: reqUrl,
      title: "Demo Deep Read Preview",
      description: "Simulated Firecrawl Markdown extraction in Live Browser Demo mode.",
      markdown:
        `# Demo Deep Read Preview\n\n` +
        `Source: ${reqUrl}\n\n` +
        `In self-hosted Credenza, Firecrawl extracts full JavaScript-rendered articles, ` +
        `investor-relations press releases, recipes, and game wikis into clean Markdown ` +
        `and caches them locally in SQLite so repeat reads cost **0 credits**.`,
      source: "firecrawl",
      cached: true,
      credits_used: 0,
      fetched_at: nowIso(),
      warning: "",
    };
  }

  if (path === "/api/system/local-llm/probe") {
    const res: LocalLlmProbeResponse = {
      reachable: true,
      url: st.settings.local_llm_url || "http://127.0.0.1:11434",
      models: [
        { id: "gemma4:e4b-it-q4_K_M", status: "loaded", modalities: ["text", "vision"], context_length: 32768, vram_gb: 5.4 },
      ],
      loaded_model: "gemma4:e4b-it-q4_K_M",
      selected_model: "gemma4:e4b-it-q4_K_M",
      test_ok: true,
      test_latency_ms: 42,
      tokens_per_sec: 58.4,
      test_reply: "Demo mode: simulated local Ollama adapter ready.",
      error: "",
    };
    return res;
  }

  if (path === "/api/system/vitals") {
    const t = Date.now() / 1000;
    const wave = (amp: number, period: number, phase = 0) =>
      Math.sin((t / period) * Math.PI * 2 + phase) * amp;
    const cpuPct = Math.max(2, Math.min(95, Number((11.5 + wave(6.5, 19) + wave(2.5, 7, 1.1)).toFixed(1))));
    const memUsed = Number((29.2 + wave(0.4, 37)).toFixed(1));
    const memTotal = 64.0;
    const gpuUtil = Math.max(1, Math.min(98, Number((12 + wave(7, 17, 0.7)).toFixed(1))));
    const gpuTemp = Number((31.2 + wave(2.4, 29, 0.3)).toFixed(1));
    const vramUsed = Number((10.4 + wave(0.3, 41)).toFixed(1));
    const vramTotal = 32.0;
    const vitals: SystemVitalsResponse = {
      sampled_at: nowIso(),
      cpu: { percent: cpuPct, freq_ghz: 4.7, cores_logical: 24 },
      memory: { used_gb: memUsed, total_gb: memTotal, percent: Number(((memUsed / memTotal) * 100).toFixed(1)) },
      gpu: {
        name: "NVIDIA GeForce RTX 5090",
        short_name: "RTX 5090",
        util_pct: gpuUtil,
        temp_c: gpuTemp,
        vram_used_gb: vramUsed,
        vram_total_gb: vramTotal,
        vram_pct: Number(((vramUsed / vramTotal) * 100).toFixed(1)),
        power_w: Number((62 + gpuUtil * 1.4).toFixed(1)),
        power_limit_w: 575,
      },
      disks: [
        { label: "/", mountpoint: "/", used_gb: 412.6, total_gb: 1862.0, free_gb: 1449.4, percent: 22.2 },
        { label: "/data", mountpoint: "/data", used_gb: 1840.2, total_gb: 3726.0, free_gb: 1885.8, percent: 49.4 },
        { label: "/archive", mountpoint: "/archive", used_gb: 690.5, total_gb: 1862.0, free_gb: 1171.5, percent: 37.1 },
      ],
      disk_io: {
        read_mb_s: Number(Math.max(0, 1.8 + wave(1.4, 11, 0.4)).toFixed(2)),
        write_mb_s: Number(Math.max(0, 0.6 + wave(0.5, 13, 1.8)).toFixed(2)),
      },
      network: {
        name: "Ethernet 2",
        send_kbps: Number(Math.max(8, 42 + wave(28, 9, 0.2)).toFixed(1)),
        recv_kbps: Number(Math.max(16, 128 + wave(85, 7, 1.4)).toFixed(1)),
      },
      ollama: {
        enabled: true,
        url: "http://127.0.0.1:11434",
        host_label: "localhost",
        reachable: true,
        configured_model: "gemma4:26b",
        loaded_models: [
          {
            name: "gemma4:26b",
            vram_gb: 18.73,
            gpu_pct: 100,
            context_length: 32768,
            expires_at: new Date(Date.now() + 28 * 60_000).toISOString(),
          },
        ],
      },
    };
    return vitals;
  }

  if (path === "/api/system/jobs") {
    return st.jobs;
  }

  const jobRunMatch = path.match(/^\/api\/system\/jobs\/([^/]+)\/run$/);
  if (jobRunMatch && method === "POST") {
    const id = decodeURIComponent(jobRunMatch[1]);
    const job = st.jobs.jobs.find((j) => j.id === id) ?? st.jobs.jobs[0];
    job.last_run_at = nowIso();
    job.run_count += 1;
    job.last_summary = "Demo job cycle completed cleanly.";
    saveCoreState(st);
    return { ok: true, status: "ok", message: `Ran ${job.name} (demo sample data)`, job };
  }

  if (path === "/api/system/weather") {
    const city = query.get("city") || st.settings.home_city || "Boston";
    const today = new Date();
    const res: DeskWeatherResponse = {
      location_label: `${city}, US`,
      city_query: city,
      latitude: 42.3601,
      longitude: -71.0589,
      timezone: "America/New_York",
      temp_f: 44,
      feels_like_f: 40,
      humidity_pct: 56,
      wind_mph: 9,
      weather_code: 2,
      condition: "Partly Cloudy",
      is_day: true,
      daily: [0, 1, 2, 3, 4].map((d) => {
        const dt = new Date(today.getTime() + d * 86_400_000);
        return {
          date: dt.toISOString().slice(0, 10),
          temp_max_f: 48 + d,
          temp_min_f: 33 + d,
          precip_prob: d === 2 ? 35 : 10,
          weather_code: d === 2 ? 61 : 2,
          condition: d === 2 ? "Light Rain" : "Crisp & Clear",
        };
      }),
      updated_at: nowIso(),
      source: "Demo Weather Fixture",
    };
    return res;
  }

  if (path === "/api/system/desk-window/dock") {
    return { ok: true, message: "Multi-monitor window docking runs on local Windows Credenza.", monitor_count: 2, monitor_index: 1, bounds: null, fullscreen: false };
  }

  if (path === "/api/system/desk-streams/presets") {
    const presets: DeskLiveStreamPreset[] = [
      { id: "bloomberg-demo", title: "Market Open Desk", channel_name: "Markets Live (Sample)", category: "Markets", handle: "@markets", url: "" },
      { id: "nasa-earth", title: "Orbital Earth Horizon", channel_name: "Space Telemetry", category: "Science", handle: "@space", url: "" },
      { id: "lofi-study", title: "Focus Synth & Ambience", channel_name: "Desk Radio", category: "Music", handle: "@desk", url: "" },
    ];
    return presets;
  }

  if (path === "/api/system/desk-streams/resolve") {
    return {
      title: "Credenza Demo Stream Preview",
      channel_name: "Local Server Required for Live YouTube Embeds",
      embed_url: "",
      watch_url: "https://github.com/dkokoska/credenza",
      video_id: null,
      channel_id: null,
      is_live: false,
      source: "demo",
    };
  }

  if (path === "/api/system/spotify/status") {
    const res: SpotifyStatusResponse = {
      configured: true,
      connected: true,
      client_id_masked: "demo••••spotify",
      has_client_secret: true,
      redirect_uri: "http://127.0.0.1:8000/callback",
      user_id: "credenza-demo",
      user_display_name: "Demo Studio Listener",
      user_product: "premium",
      is_premium: true,
      user_image_url: "",
      scopes: "user-read-playback-state",
      can_modify_library: true,
      updated_at: nowIso(),
    };
    return res;
  }

  if (path === "/api/system/spotify/player") {
    return buildSpotifyState(st);
  }

  if (path === "/api/system/spotify/player/control" && method === "POST") {
    const act = String((body as { action?: string })?.action || "play");
    if (act === "pause") st.spotifyPlaying = false;
    else if (act === "play") st.spotifyPlaying = true;
    else if (act === "next" || act === "previous") st.spotifyPlaying = true;
    saveCoreState(st);
    return { ok: true, action: act };
  }

  if (path === "/api/system/spotify/devices") {
    return { devices: [buildSpotifyState(st).device] };
  }

  if (path === "/api/system/spotify/playlists" || path === "/api/system/spotify/made-for-you") {
    const items: SpotifyPlaylistItem[] = [
      { id: "pl1", uri: "spotify:playlist:pl1", name: "Deep Work Architecture", description: "Instrumental synths & ambient focus", owner: "Demo Studio", track_count: 28, image_url: getDemoPhotoUrl(5), external_url: "https://open.spotify.com", pinned: true },
      { id: "pl2", uri: "spotify:playlist:pl2", name: "Late Tape Closing Bell", description: "Downtempo electronic & jazz fusion", owner: "Demo Studio", track_count: 19, image_url: getDemoPhotoUrl(2), external_url: "https://open.spotify.com" },
    ];
    return { items };
  }

  if (path.startsWith("/api/system/spotify/")) {
    const tracks: SpotifyTrackItem[] = [
      buildSpotifyState(st).item!,
      { id: "demo2", uri: "spotify:track:demo2", name: "North Pier Fog", artists: "Kiasmos", album_name: "Harbor Glass", album_art_url: getDemoPhotoUrl(7), duration_ms: 268_000, external_url: "https://open.spotify.com", item_type: "track" },
    ];
    if (path.includes("/liked/contains")) return { liked: st.spotifyLiked };
    if (path.includes("/liked/toggle")) {
      const p = body as { uri?: string; liked?: boolean };
      if (p.uri) st.spotifyLiked[p.uri] = Boolean(p.liked);
      saveCoreState(st);
      return { ok: true, uri: p.uri || "", liked: Boolean(p.liked) };
    }
    if (path.includes("/queue")) return { currently_playing: tracks[0], queue: tracks.slice(1) };
    if (path.includes("/lyrics")) return { found: false, instrumental: true, synced: false, synced_lines: [], plain_lyrics: "Instrumental demo track.", track_name: tracks[0].name, artist_name: tracks[0].artists, source: "demo" };
    if (path.includes("/music-video")) return { found: false, video_id: "", title: "", channel_name: "", embed_url: "", watch_url: "", thumbnail_url: "" };
    if (path.includes("/albums")) return { items: [{ id: "alb1", uri: "spotify:album:alb1", name: "Night Shift Sessions", artists: "Chromatics & Signal", release_date: "2025", total_tracks: 10, image_url: getDemoPhotoUrl(5), external_url: "https://open.spotify.com" }] };
    if (path.includes("/search")) return { artists: [], tracks, playlists: [], albums: [] };
    return { items: tracks };
  }

  if (path === "/api/system/server/status") {
    const res: ServerStatusResponse = {
      status: "ok",
      pid: 4242,
      boot_id: "demo-browser-boot",
      started_at: nowIso(),
      uptime_sec: Math.round(performance.now() / 1000),
      port: 8080,
      lan_url: "https://dkokoska.github.io/credenza/",
      python_version: "Demo (Static)",
      platform: "GitHub Pages Browser Demo",
      scheduler_running: true,
      active_jobs: st.jobs.jobs.filter((j) => j.enabled).map((j) => j.id),
      manage_script_available: false,
      supports_restart: false,
      last_control_action: null,
    };
    return res;
  }

  if (path === "/api/system/server/logs") {
    const res: ServerLogsResponse = {
      stdout: ["[demo] Credenza static GitHub Pages runtime active.", "[demo] All API calls handled locally with synthetic fixtures & localStorage."],
      stderr: [],
      stdout_path: "browser://demo/stdout.log",
      stderr_path: "browser://demo/stderr.log",
    };
    return res;
  }

  if (path === "/api/system/server/action") {
    const res: ServerActionResponse = {
      ok: true,
      action: "restart",
      port: 8080,
      previous_boot_id: "demo-browser-boot",
      previous_pid: 4242,
      message: "Demo mode runs purely in your browser — use Reset Demo in the top bar to restore initial fixtures.",
    };
    return res;
  }

  if (path === "/api/system/server/scheduler") {
    return { ok: true, action: "start", scheduler_running: true, message: "Scheduler controls are simulated in Demo Mode." };
  }

  if (path === "/api/alpha-lock/status") {
    const res: AlphaLockStatus = { enabled: false, unlocked: true };
    return res;
  }

  if (path === "/api/alpha-lock/settings") {
    const res: AlphaLockSettingsResponse = { enabled: false, bypass_localhost: true, trusted_ips: [], client_ip: "127.0.0.1" };
    return res;
  }

  if (path.startsWith("/api/alpha-lock/")) {
    return { enabled: false, unlocked: true };
  }

  if (path === "/api/system/daily-briefing") {
    return buildDailyBriefing(st);
  }

  if (path === "/api/system/daily-briefing/great-reads") {
    return buildDemoGreatReads(st);
  }

  if (path === "/api/system/daily-briefing/great-reads/cycle" && method === "POST") {
    const visibleCount = GREAT_READS_POOL.filter((a) => !(st.greatReadHiddenIds || []).includes(a.id)).length;
    if (visibleCount > 0) {
      st.greatReadsCursor = (st.greatReadsCursor + 1) % visibleCount;
      saveCoreState(st);
    }
    return buildDemoGreatReads(st);
  }

  if (path === "/api/system/daily-briefing/great-reads/bookmark" && method === "POST") {
    const b = (body ?? {}) as { article?: GreatReadArticle; saved?: boolean };
    const art = b.article;
    if (art?.id) {
      const bookmarks = { ...(st.greatReadBookmarks || {}) };
      const shouldSave = typeof b.saved === "boolean" ? b.saved : !bookmarks[art.id];
      if (shouldSave) {
        bookmarks[art.id] = { ...art, saved: true, saved_at: nowIso() };
      } else {
        delete bookmarks[art.id];
      }
      st.greatReadBookmarks = bookmarks;
      saveCoreState(st);
    }
    return buildDemoGreatReads(st);
  }

  if (path === "/api/system/daily-briefing/great-reads/state" && method === "POST") {
    const b = (body ?? {}) as { article_id?: string; action?: string };
    const aid = String(b.article_id || "");
    const act = String(b.action || "");
    if (aid) {
      let reads = (st.greatReadReadIds || []).filter((x) => x !== aid);
      let hids = (st.greatReadHiddenIds || []).filter((x) => x !== aid);
      if (act === "read") reads = [...reads, aid];
      if (act === "hide") hids = [...hids, aid];
      st.greatReadReadIds = reads;
      st.greatReadHiddenIds = hids;
      saveCoreState(st);
    }
    return buildDemoGreatReads(st);
  }

  if (path === "/api/system/daily-briefing/great-reads/reader") {
    const targetUrl = query.get("url") || "";
    const art = GREAT_READS_POOL.find((a) => a.url === targetUrl) ?? GREAT_READS_POOL[0];
    if (art?.id && !(st.greatReadReadIds || []).includes(art.id)) {
      st.greatReadReadIds = [...(st.greatReadReadIds || []), art.id];
      saveCoreState(st);
    }
    return buildDemoReaderDoc(art);
  }

  if (path === "/api/system/daily-briefing/great-reads/tldr" && method === "POST") {
    const targetUrl = typeof (body as { url?: string })?.url === "string" ? (body as { url: string }).url : "";
    const art = GREAT_READS_POOL.find((a) => a.url === targetUrl) ?? GREAT_READS_POOL[0];
    return buildDemoTldr(art);
  }

  if (path === "/api/system/daily-briefing/editors-note" && method === "POST") {
    st.editorial = {
      ...st.editorial,
      generated_at: nowIso(),
      cached: false,
      headline: `${st.editorial.headline.split("·")[0].trim()} · Updated ${new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}`,
    };
    saveCoreState(st);
    return st.editorial;
  }

  if (path === "/api/system/daily-briefing/photo/action" && method === "POST") {
    st.photoSkipped += 1;
    saveCoreState(st);
    const nextId = (st.photoSkipped % 8) + 1;
    return {
      enabled: true,
      total_photos: 8,
      featured: {
        id: nextId,
        mode: "featured",
        years_ago: 1,
        filename: `demo_frame_0${nextId}.jpg`,
        captured_date: "2025-06-18",
        location_label: "Boston Charles River",
        ai_caption: "Next sample Darkroom frame cycled in Demo Mode.",
        favorite: true,
        thumb_url: getDemoPhotoUrl(nextId),
      },
    };
  }

  if (path === "/api/system/daily-briefing/spoken-script") {
    return {
      date_et: todayIsoDate(),
      alpha_locked: false,
      script: "Good morning. This is your Credenza Chronicle demo brief. The sample Alpha portfolio is up modestly on semiconductor and grid strength while holding an ample cash reserve. Tonight in Chef: twenty-minute miso butter seared salmon.",
    };
  }

  if (path === "/api/system/daily-briefing/telegram") {
    return { ok: true, skipped: "demo_mode", sent_chunks: 0, preview: "Telegram delivery requires a local Credenza server and bot token." };
  }

  // Curated lists
  const curatedMatch = path.match(/^\/api\/curated-lists\/(chef|sidequest|watchroom)(?:\/(.+))?$/);
  if (curatedMatch) {
    const appId = curatedMatch[1] as CuratedAppId;
    const tail = curatedMatch[2] || "";
    const lists = st.curated[appId] || [];
    if (!tail && method === "GET") {
      const res: CuratedListsResponse = { app_id: appId, lists };
      return res;
    }
    if (tail === "import-text" && method === "POST") {
      const p = body as { title?: string; source_name?: string; raw_text?: string };
      const lines = (p.raw_text || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      const id = nextNumericId(lists, 500);
      const created: CuratedListSummary = {
        id,
        app_id: appId,
        slug: `custom-${id}`,
        title: p.title?.trim() || `Custom List #${id}`,
        subtitle: `${lines.length || 3} imported demo entries`,
        source_name: p.source_name?.trim() || "Demo Import",
        source_url: "",
        score_label: "Score",
        score_max: 10,
        category_label: "Category",
        is_builtin: false,
        enabled_for_advice: true,
        total_items: lines.length || 2,
        done_count: 0,
        active_count: 0,
        available_count: lines.length || 2,
        completion_pct: 0,
        category_breakdown: [{ category: "General", total: lines.length || 2, done: 0, active: 0, available: lines.length || 2 }],
        items: (lines.length ? lines : ["Sample Imported Entry 1", "Sample Imported Entry 2"]).map((t, i) => ({
          id: id * 100 + i + 1,
          list_id: id,
          rank: i + 1,
          title: t.replace(/^\d+[.)]\s*/, ""),
          year: "2026",
          category: "General",
          sub_type: appId,
          score: 8.5,
          platform_hint: "Demo",
          note: "",
          user_status: "",
          user_rating: null,
          match_state: "available",
          match_label: "Imported",
          matched_local_id: null,
          matched_meta: {},
        })),
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.curated[appId] = [created, ...lists];
      saveCoreState(st);
      return created;
    }
    const listMatch = tail.match(/^lists\/(\d+)$/);
    if (listMatch) {
      const lid = Number(listMatch[1]);
      if (method === "DELETE") {
        st.curated[appId] = lists.filter((l) => l.id !== lid);
        saveCoreState(st);
        return { deleted: true, id: lid };
      }
      if (method === "PATCH") {
        const p = body as { enabled_for_advice?: boolean; title?: string };
        const found = lists.find((l) => l.id === lid);
        if (found) {
          if (p.enabled_for_advice !== undefined) found.enabled_for_advice = p.enabled_for_advice;
          if (p.title) found.title = p.title;
          saveCoreState(st);
          return found;
        }
      }
    }
    const itemMatch = tail.match(/^items\/(\d+)$/);
    if (itemMatch && method === "PATCH") {
      const iid = Number(itemMatch[1]);
      const p = body as { user_status?: "" | "done" | "queued" | "skip"; user_rating?: number };
      for (const l of lists) {
        const item = l.items.find((it) => it.id === iid);
        if (item) {
          if (p.user_status !== undefined) {
            item.user_status = p.user_status;
            item.match_state = p.user_status === "done" ? "done" : p.user_status === "queued" ? "active" : p.user_status === "skip" ? "skipped" : "available";
          }
          if (p.user_rating !== undefined) item.user_rating = p.user_rating;
          l.done_count = l.items.filter((x) => x.match_state === "done").length;
          l.active_count = l.items.filter((x) => x.match_state === "active").length;
          l.completion_pct = l.items.length ? Math.round((l.done_count / l.items.length) * 100) : 0;
          saveCoreState(st);
          return l;
        }
      }
    }
  }

  // StandardAgentWorkspace (/api/agents/:appId/...)
  const agentMatch = path.match(/^\/api\/agents\/([^/]+)\/(.+)$/);
  if (agentMatch) {
    const appId = agentMatch[1];
    const sub = agentMatch[2];
    const store = st.agentThreads[appId] ?? { threads: [], messages: {} };
    st.agentThreads[appId] = store;

    if (sub === "meta") {
      return (
        AGENT_META_MAP[appId] ?? {
          app_id: appId,
          title: `${appId} Agent`,
          subtitle: "Interactive demo specialist workspace",
          accent: "cyan",
          tools: ["demo_workspace_read"],
          sample_prompts: [],
        }
      );
    }
    if (sub === "threads" && method === "GET") {
      return store.threads;
    }
    const thMatch = sub.match(/^threads\/(\d+)$/);
    if (thMatch) {
      const tid = Number(thMatch[1]);
      if (method === "DELETE") {
        store.threads = store.threads.filter((t) => t.id !== tid);
        delete store.messages[tid];
        saveCoreState(st);
        return { deleted: true, id: tid };
      }
      const th = store.threads.find((t) => t.id === tid) ?? store.threads[0];
      return { thread: th, messages: store.messages[tid] || [] };
    }
    if (sub === "chat" && method === "POST") {
      const p = body as { message?: string; thread_id?: number | null };
      const text = (p.message || "").trim();
      let tid = p.thread_id || 0;
      let th = store.threads.find((t) => t.id === tid);
      if (!th) {
        tid = nextNumericId(store.threads, 1);
        th = {
          id: tid,
          app_id: appId,
          title: text.slice(0, 48) || "Demo Session",
          message_count: 0,
          created_at: nowIso(),
          updated_at: nowIso(),
        };
        store.threads.unshift(th);
        store.messages[tid] = [];
      }
      const msgs = store.messages[tid] || [];
      const userMsg: AgentMessage = {
        id: nextNumericId(msgs, 1),
        thread_id: tid,
        role: "user",
        content: text,
        tool_steps: [],
        cards: [],
        model: "",
        created_at: nowIso(),
      };
      const meta = AGENT_META_MAP[appId];
      const steps: AgentToolStep[] = (meta?.tools || ["demo_context"]).slice(0, 2).map((t) => ({
        tool: t,
        status: "ok",
        summary: `Inspected ${appId} demo fixtures`,
        duration_ms: 48,
      }));
      const cards: AgentActionCard[] = [
        { id: "c1", title: `Open ${meta?.title || appId} Overview`, subtitle: "Jump directly to the interactive workspace", badge: "DEMO", action_hash: `#/${appId === "stocks" ? "portfolio" : appId}` },
      ];
      const replyText = [
        `### ${meta?.title || appId} (Demo Mode Response)`,
        `Based on the live sample fixtures in **${appId}**:`,
        `- Your request (**"${text}"**) was evaluated against client-side demo data with **zero network or API calls**.`,
        `- Interactive changes you make across tables, sliders, plans, or checklists persist in \`localStorage\` until you click **Reset Demo**.`,
        `- When running Credenza locally with FastAPI + Ollama / Gemini, this panel executes real workspace tools and multi-step reasoning.`,
      ].join("\n\n");
      const assistantMsg: AgentMessage = {
        id: userMsg.id + 1,
        thread_id: tid,
        role: "assistant",
        content: replyText,
        tool_steps: steps,
        cards,
        model: "credenza-demo-agent",
        created_at: nowIso(),
      };
      store.messages[tid] = [...msgs, userMsg, assistantMsg];
      th.message_count = store.messages[tid].length;
      th.updated_at = nowIso();
      saveCoreState(st);
      return { thread: th, message: assistantMsg, mutated: false };
    }
  }

  // Wave 1 Platform Handlers: Omnisearch, Quick Actions, Clip Stash, Backup Vault & MCP Config
  if (path === "/api/system/search" && method === "GET") {
    const q = (query.get("q") || "").trim().toLowerCase();
    const allDemo = [
      { id: "stock:NVDA", kind: "stock", app_id: "stocks", title: "NVDA", subtitle: "NVIDIA Corporation", badge: "Held", hash: "#/detail/NVDA" },
      { id: "stock:MSFT", kind: "stock", app_id: "stocks", title: "MSFT", subtitle: "Microsoft Corporation", badge: "Antechamber", hash: "#/detail/MSFT" },
      { id: "recipe:1", kind: "recipe", app_id: "chef", title: "Miso Butter Seared Salmon", subtitle: "Japanese · Dinner", badge: "Chef", hash: "#/chef/vault?recipe=1" },
      { id: "recipe:2", kind: "recipe", app_id: "chef", title: "Rigatoni alla Vodka", subtitle: "Italian · Dinner", badge: "Chef", hash: "#/chef/vault?recipe=2" },
      { id: "person:1", kind: "person", app_id: "photos", title: "Sample Family", subtitle: "Darkroom Person", badge: "Person", hash: "#/photos/explore" },
      { id: "game:1", kind: "game", app_id: "sidequest", title: "Chronicles of Starfall", subtitle: "Interactive Atlas", badge: "Atlas", hash: "#/sidequest/atlas" },
      { id: "media:1", kind: "media", app_id: "watchroom", title: "Andor (2025)", subtitle: "Tube · Series", badge: "queued", hash: "#/watchroom/queue" },
      { id: "trip:1", kind: "trip", app_id: "trips", title: "Boston Fall Weekend", subtitle: "Boston, MA", badge: "planned", hash: "#/trips/itinerary" },
      { id: "dossier:1", kind: "dossier", app_id: "sitroom", title: "Red Sea Maritime Watch", subtitle: "Briefcase Dossier · global", badge: "active", hash: "#/sitroom/desk" },
    ];
    const results = q
      ? allDemo.filter(
          (item) =>
            item.title.toLowerCase().includes(q) ||
            item.subtitle.toLowerCase().includes(q) ||
            item.app_id.toLowerCase().includes(q)
        )
      : allDemo.slice(0, 4);
    return { query: q, alpha_unlocked: true, results, counts: { demo: results.length } };
  }

  if (path === "/api/system/quick-action" && method === "POST") {
    const p = body as { action?: string; payload?: Record<string, unknown> };
    return { ok: true, action: p.action || "demo", message: `Demo simulated: ${p.action || "action"}` };
  }

  if (path === "/api/system/clips" && method === "GET") {
    const demoClips = [
      {
        id: 1,
        url: "https://www.seriouseats.com/classic-chicken-piccata",
        domain: "seriouseats.com",
        title: "Classic Chicken Piccata Recipe",
        excerpt: "Bright lemon-caper pan sauce in 25 minutes.",
        image_url: "",
        note: "Try this Friday night",
        clip_type: "recipe",
        suggested_app: "chef",
        tags: ["recipe"],
        routed_to: "",
        routed_ref: "",
        archived: false,
        created_at: nowIso(),
        updated_at: nowIso(),
      },
      {
        id: 2,
        url: "https://www.reuters.com/world/maritime-watch",
        domain: "reuters.com",
        title: "Maritime Freight Spreads Update",
        excerpt: "Sample OSINT clipping in Demo Mode.",
        image_url: "",
        note: "",
        clip_type: "osint",
        suggested_app: "sitroom",
        tags: ["osint"],
        routed_to: "",
        routed_ref: "",
        archived: false,
        created_at: nowIso(),
        updated_at: nowIso(),
      },
    ];
    return { clips: query.get("archived") === "true" ? [] : demoClips, count: query.get("archived") === "true" ? 0 : demoClips.length };
  }

  if (path === "/api/system/clips" && method === "POST") {
    const p = body as { url?: string; note?: string; title?: string };
    return {
      id: Date.now() % 100000,
      url: p.url || "",
      domain: p.url ? "example.com" : "",
      title: p.title || p.note || p.url || "Demo Clip",
      excerpt: "Saved in Demo Mode.",
      image_url: "",
      note: p.note || "",
      clip_type: p.url ? "article" : "note",
      suggested_app: "metis",
      tags: ["demo"],
      routed_to: "",
      routed_ref: "",
      archived: false,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
  }

  if (/^\/api\/system\/clips\/\d+\/route$/.test(path) && method === "POST") {
    const p = body as { target_app?: string };
    const dest = p.target_app || "metis";
    const hashMap: Record<string, string> = {
      metis: "#/",
      chef: "#/chef/import",
      stocks: "#/news",
      sitroom: "#/sitroom/desk",
      watchroom: "#/watchroom/discover",
      sidequest: "#/sidequest/hub",
      trips: "#/trips/discover",
    };
    return {
      clip: { id: 1, routed_to: dest },
      navigate_hash: hashMap[dest] || "#/",
      message: `Sent to ${dest} (Demo Mode).`,
    };
  }

  if (/^\/api\/system\/clips\/\d+$/.test(path) && (method === "PATCH" || method === "DELETE")) {
    return { ok: true };
  }

  if (path === "/api/system/backups" && method === "GET") {
    return {
      config: {
        enabled: true,
        backup_dir: "~/.credenza-backups",
        daily_keep: 7,
        weekly_keep: 4,
        include_catalogs: false,
        rsync_target: "",
        interval_hours: 24,
        last_run_at: nowIso(),
        last_status: "ok",
        last_error: "",
        last_snapshot_id: "snap-demo-001",
        last_rsync_status: "",
      },
      databases: [
        { name: "stockpicker.db", path: "backend/stockpicker.db", size_bytes: 60_000_000, tier: "active" },
        { name: "chef.db", path: "backend/chef.db", size_bytes: 463_000_000, tier: "active" },
        { name: "photos.db", path: ".credenza/photos.db", size_bytes: 35_000_000, tier: "active" },
      ],
      active_db_bytes: 558_000_000,
      catalog_db_bytes: 0,
      external_atlas_timer_active: false,
      snapshots: [
        {
          snapshot_id: "snap-demo-001",
          created_at: nowIso(),
          include_catalogs: false,
          total_raw_bytes: 558_000_000,
          total_gz_bytes: 162_000_000,
          integrity_ok: true,
          files: [
            { name: "stockpicker.db", tier: "active", raw_bytes: 60_000_000, gz_bytes: 14_000_000, sha256: "demo", integrity: "ok" },
          ],
        },
      ],
    };
  }

  if (path === "/api/system/backups/run" && method === "POST") {
    return {
      snapshot_id: `snap-demo-${Date.now() % 1000}`,
      created_at: nowIso(),
      include_catalogs: false,
      total_raw_bytes: 558_000_000,
      total_gz_bytes: 162_000_000,
      integrity_ok: true,
      files: [],
      pruned: [],
      rsync_status: "",
    };
  }

  if (path.startsWith("/api/system/backups/verify/") && method === "POST") {
    return { snapshot_id: path.split("/").pop() || "snap-demo-001", ok: true, checked_at: nowIso(), files: [] };
  }

  if (path === "/api/system/backups/config" && method === "PUT") {
    return { ...(body as Record<string, unknown>) };
  }

  if (path.startsWith("/api/system/backups/") && method === "DELETE") {
    return { ok: true, snapshot_id: path.split("/").pop() || "" };
  }

  if (path === "/api/system/mcp-config" && method === "GET") {
    return {
      python_path: "/path/to/backend/.venv/bin/python",
      script_path: "/path/to/backend/credenza_mcp.py",
      read_only_config: {
        mcpServers: { credenza: { command: "python", args: ["backend/credenza_mcp.py"] } },
      },
      read_write_config: {
        mcpServers: { credenza: { command: "python", args: ["backend/credenza_mcp.py", "--allow-writes"] } },
      },
      read_only_tools: ["credenza_search", "alpha_portfolio_summary", "chef_pantry_and_expiring", "briefcase_status", "darkroom_summary"],
      write_tools: ["metis_add_reminder", "chef_add_grocery_item", "clips_save_clip", "briefcase_add_dossier_note"],
    };
  }

  if (path === "/api/system/atlas-scraper/status" && method === "GET") {
    return {
      configured: false,
      url: "",
      reachable: false,
      chrome_available: false,
      searxng_reachable: false,
      rsshub_reachable: false,
    };
  }

  if (path === "/api/system/hifi-radio/now-playing" && method === "GET") {
    return {
      "rp-main": {
        artist: "Khruangbin",
        title: "Time (You and I)",
        album: "Mordechai",
      },
      "rp-mellow": {
        artist: "Ólafur Arnalds",
        title: "Saman",
        album: "re:member",
      },
      "rp-rock": {
        artist: "Queens of the Stone Age",
        title: "No One Knows",
        album: "Songs for the Deaf",
      },
      "rp-global": {
        artist: "Fela Kuti",
        title: "Water No Get Enemy",
        album: "Expensive Shit",
      },
      "somafm-groovesalad": {
        artist: "Tycho",
        title: "Awake",
        listeners: 1248,
      },
      "somafm-dronezone": {
        artist: "Steve Roach",
        title: "Structures from Silence",
        listeners: 612,
      },
      "somafm-lush": {
        artist: "Cocteau Twins",
        title: "Cherry-Coloured Funk",
        listeners: 418,
      },
      "somafm-secretagent": {
        artist: "Combustible Edison",
        title: "Millionaire's Holiday",
        listeners: 389,
      },
      "somafm-defcon": {
        artist: "Com Truise",
        title: "Brokendate",
        listeners: 504,
      },
    };
  }

  return undefined;
}
