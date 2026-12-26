import type {
  AiringScheduleResponse,
  ComingSoonResponse,
  DiscoverResponse,
  EntertainmentNewsResponse,
  InTheatersResponse,
  QueueItem,
  SportsGameCenterResponse,
  SportsMyTeamsResponse,
  SportsScoreboardResponse,
  SubscriptionItem,
  TitleBriefResponse,
  TitleDetailResponse,
  TitleSummary,
  TonightResponse,
  TrailersResponse,
} from "../../apps/watchroom/types";
import { getDemoCardSvg } from "../demoMedia";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
  todayIsoDate,
} from "../demoStore";

interface WatchRoomDemoState {
  subscriptions: SubscriptionItem[];
  catalog: TitleSummary[];
  queue: QueueItem[];
}

function buildInitialWatchRoomState(): WatchRoomDemoState {
  const now = nowIso();
  const subscriptions: SubscriptionItem[] = [
    { service_id: "apple_tv", name: "Apple TV+", short_name: "Apple TV+", enabled: true, accent: "#cbd5e1", web_url: "https://tv.apple.com", firetv_package: "com.apple.atve.amazon.appletv" },
    { service_id: "disney", name: "Disney+", short_name: "Disney+", enabled: true, accent: "#38bdf8", web_url: "https://www.disneyplus.com", firetv_package: "com.disney.disneyplus" },
    { service_id: "max", name: "Max", short_name: "Max", enabled: true, accent: "#6366f1", web_url: "https://www.max.com", firetv_package: "com.wbd.stream" },
    { service_id: "netflix", name: "Netflix", short_name: "Netflix", enabled: true, accent: "#ef4444", web_url: "https://www.netflix.com", firetv_package: "com.netflix.ninja" },
    { service_id: "prime", name: "Prime Video", short_name: "Prime", enabled: true, accent: "#0ea5e9", web_url: "https://www.amazon.com/gp/video/storefront", firetv_package: "com.amazon.avod" },
    { service_id: "hulu", name: "Hulu", short_name: "Hulu", enabled: false, accent: "#22c55e", web_url: "https://www.hulu.com", firetv_package: "com.hulu.plus" },
  ];

  const catalog: TitleSummary[] = [
    { source: "tmdb", media_type: "tv", external_id: "1001", title: "Severance", overview: "Office workers undergo a surgical separation between work and personal memories.", poster_url: getDemoCardSvg("Severance", "APPLE TV+ · SCI-FI", "#38bdf8"), year: "2025", rating: 8.9, genres: ["Sci-Fi", "Thriller"], services: ["apple_tv"], in_queue: true, queue_status: "watching" },
    { source: "tmdb", media_type: "tv", external_id: "1002", title: "Andor", overview: "Cassian Andor's path from reluctant thief to rebellion strategist.", poster_url: getDemoCardSvg("Andor", "DISNEY+ · SCI-FI", "#f59e0b"), year: "2025", rating: 8.8, genres: ["Sci-Fi", "Drama"], services: ["disney"], in_queue: true, queue_status: "want" },
    { source: "tmdb", media_type: "tv", external_id: "1003", title: "Slow Horses", overview: "Maverick British intelligence team stationed at Slough House.", poster_url: getDemoCardSvg("Slow Horses", "APPLE TV+ · SPY", "#a78bfa"), year: "2025", rating: 8.7, genres: ["Crime", "Thriller"], services: ["apple_tv"], in_queue: false },
    { source: "tmdb", media_type: "movie", external_id: "2001", title: "Dune: Part Two", overview: "Paul Atreides unites with Chani and the Fremen on Arrakis.", poster_url: getDemoCardSvg("Dune: Part Two", "MAX · FEATURE", "#fb7185"), year: "2024", rating: 8.5, genres: ["Sci-Fi", "Adventure"], services: ["max"], in_queue: false },
  ];

  const queue: QueueItem[] = [
    { id: 1, source: "tmdb", media_type: "tv", external_id: "1001", title: "Severance", poster_url: catalog[0].poster_url, overview: catalog[0].overview, year: "2025", rating: 8.9, services: ["apple_tv"], status: "watching", user_rating: 9, watched_episodes: ["S02E01", "S02E02"], total_episodes: 10, notes: "Strong second season", updated_at: now },
    { id: 2, source: "tmdb", media_type: "tv", external_id: "1002", title: "Andor", poster_url: catalog[1].poster_url, overview: catalog[1].overview, year: "2025", rating: 8.8, services: ["disney"], status: "want", user_rating: null, watched_episodes: [], total_episodes: 12, notes: "Start Season 2 tonight", updated_at: now },
  ];

  return { subscriptions, catalog, queue };
}

function getWrState(): WatchRoomDemoState {
  return loadSlice("watchroom", buildInitialWatchRoomState);
}

function saveWrState(st: WatchRoomDemoState): void {
  saveSlice("watchroom", st);
}

export function handleWatchroomDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/watchroom/")) return undefined;

  const st = getWrState();

  if (path === "/api/watchroom/subscriptions") return st.subscriptions;
  const subMatch = path.match(/^\/api\/watchroom\/subscriptions\/([^/]+)$/);
  if (subMatch && method === "PATCH") {
    const sid = decodeURIComponent(subMatch[1]);
    const item = st.subscriptions.find((s) => s.service_id === sid);
    if (item) {
      item.enabled = Boolean((body as { enabled?: boolean })?.enabled);
      saveWrState(st);
      return item;
    }
  }

  if (path === "/api/watchroom/discover") {
    const enabledIds = new Set(st.subscriptions.filter((s) => s.enabled).map((s) => s.service_id));
    const items = st.catalog.filter((c) => c.services.some((s) => enabledIds.has(s))).map((c) => {
      const q = st.queue.find((x) => x.external_id === c.external_id);
      return { ...c, in_queue: Boolean(q), queue_status: q?.status ?? null };
    });
    return { catalog_mode: "demo", has_tmdb_key: true, items, page: 1, total_results: items.length, updated_at: nowIso() } as DiscoverResponse;
  }

  if (path === "/api/watchroom/search") {
    const q = (query.get("q") || "").toLowerCase();
    const items = st.catalog.filter((c) => c.title.toLowerCase().includes(q));
    return { catalog_mode: "demo", query: q, items };
  }

  if (path === "/api/watchroom/queue") {
    if (method === "POST") {
      const p = body as Partial<QueueItem>;
      const item: QueueItem = {
        id: nextNumericId(st.queue, 1),
        source: p.source || "tmdb",
        media_type: p.media_type || "tv",
        external_id: p.external_id || String(Date.now()),
        title: p.title || "Queued Title",
        poster_url: p.poster_url || getDemoCardSvg(p.title || "Show", "QUEUE", "#a78bfa"),
        overview: p.overview || "",
        year: p.year || "2026",
        rating: p.rating ?? 8.5,
        services: p.services || ["apple_tv"],
        status: p.status || "want",
        user_rating: null,
        watched_episodes: [],
        total_episodes: 10,
        notes: "",
        updated_at: nowIso(),
      };
      st.queue.unshift(item);
      saveWrState(st);
      return item;
    }
    const statusF = query.get("status") || "all";
    return statusF === "all" ? st.queue : st.queue.filter((x) => x.status === statusF);
  }

  const qItemMatch = path.match(/^\/api\/watchroom\/queue\/(\d+)$/);
  if (qItemMatch) {
    const qid = Number(qItemMatch[1]);
    if (method === "DELETE") {
      st.queue = st.queue.filter((x) => x.id !== qid);
      saveWrState(st);
      return { deleted: qid };
    }
    const found = st.queue.find((x) => x.id === qid);
    if (found && method === "PATCH") {
      Object.assign(found, body as Partial<QueueItem>, { updated_at: nowIso() });
      saveWrState(st);
      return found;
    }
  }

  const titleMatch = path.match(/^\/api\/watchroom\/title\/([^/]+)\/([^/]+)\/([^/]+)(\/ai-brief)?$/);
  if (titleMatch) {
    const [, source, media_type, extId, isBrief] = titleMatch;
    const cat = st.catalog.find((c) => c.external_id === extId) ?? st.catalog[0];
    if (isBrief) {
      return {
        cache_key: `${source}-${extId}`,
        title: cat.title,
        one_line_hook: cat.overview || "Tense character drama with razor-sharp pacing.",
        spoiler_free_pitch: `${cat.title} rewards attentive viewing with tight seasonal arcs and standout ensemble craft.`,
        vibe_tags: cat.genres,
        watch_if: ["You enjoy smart, character-driven tension"],
        skip_if: ["You want light background TV"],
        binge_profile: "1–2 episodes per night",
        similar_vibes: ["The Americans", "Counterpart"],
        model: "credenza-demo",
        generated_at: nowIso(),
        cached: true,
      } as TitleBriefResponse;
    }
    return {
      source,
      media_type,
      external_id: cat.external_id,
      title: cat.title,
      tagline: "Credenza Demo Catalog Feature",
      overview: cat.overview,
      poster_url: cat.poster_url,
      year: cat.year,
      rating: cat.rating,
      genres: cat.genres,
      included_services: cat.services,
      other_providers: [],
      trailers: [],
      cast: [{ name: "Lead Ensemble Cast", character: "Series Regular" }],
      seasons: [{ season_number: 1, name: "Season 1", episode_count: 10 }],
      episodes: [{ id: "ep1", season: 1, number: 1, name: "Episode 1: Good News About Hell", airdate: "2025-01-17", runtime: 50, summary: "Series premiere." }],
      recommendations: st.catalog.filter((c) => c.external_id !== cat.external_id),
      queue_entry: st.queue.find((q) => q.external_id === cat.external_id) ?? null,
    } as TitleDetailResponse;
  }

  if (path === "/api/watchroom/ai/tonight") {
    return {
      mood_summary: "Two sharp picks tailored to your active Apple TV+ and Disney+ subscriptions.",
      picks: [
        { title: "Severance", media_type: "tv", service: "Apple TV+", pitch: "Taut puzzle-box workplace thriller.", why_it_fits: "Already in progress in your Queue", time_commitment: "50 min episode" },
        { title: "Andor", media_type: "tv", service: "Disney+", pitch: "Grounded espionage sci-fi.", why_it_fits: "Queued next in Want-to-Watch", time_commitment: "48 min episode" },
      ],
      model: "credenza-demo",
      generated_at: nowIso(),
    } as TonightResponse;
  }

  const demoEvents = [
    {
      id: "40170001",
      league: "nba",
      league_name: "NBA",
      name: "New York Knicks at Boston Celtics",
      short_name: "NYK @ BOS",
      start_time: nowIso(),
      state: "live",
      status_detail: "Q4 · 4:12",
      venue: "TD Garden",
      is_racing: false,
      is_favorite: true,
      favorite_teams: ["BOS"],
      home: { team_id: "2", name: "Boston Celtics", short_name: "Celtics", abbr: "BOS", score: "98", record: "20-6", home_away: "home", winner: false, is_favorite: true },
      away: { team_id: "18", name: "New York Knicks", short_name: "Knicks", abbr: "NYK", score: "93", record: "17-9", home_away: "away", winner: false, is_favorite: false },
      leaders: ["J. Tatum 31 PTS, 8 REB"],
      broadcasts: ["ESPN"],
      matched_services: ["youtube_tv"],
    },
    {
      id: "40170002",
      league: "nhl",
      league_name: "NHL",
      name: "Boston Bruins at Toronto Maple Leafs",
      short_name: "BOS @ TOR",
      start_time: nowIso(),
      state: "upcoming",
      status_detail: "Tonight 7:30 PM ET",
      venue: "Scotiabank Arena",
      is_racing: false,
      is_favorite: true,
      favorite_teams: ["BOS"],
      home: { team_id: "21", name: "Toronto Maple Leafs", short_name: "Maple Leafs", abbr: "TOR", score: "", record: "18-10-2", home_away: "home", winner: false, is_favorite: false },
      away: { team_id: "1", name: "Boston Bruins", short_name: "Bruins", abbr: "BOS", score: "", record: "17-11-3", home_away: "away", winner: false, is_favorite: true },
      leaders: [],
      broadcasts: ["NESN"],
      matched_services: [],
    },
  ];

  if (path === "/api/watchroom/sports/leagues") {
    return [
      { id: "nba", name: "NBA", short_name: "NBA", sport: "basketball", mode: "team" },
      { id: "nhl", name: "NHL", short_name: "NHL", sport: "hockey", mode: "team" },
      { id: "mlb", name: "MLB", short_name: "MLB", sport: "baseball", mode: "team" },
    ];
  }
  if (path === "/api/watchroom/sports/favorites") return [{ id: 1, league: "nba", league_name: "NBA", team_id: "2", team_name: "Boston Celtics", team_abbr: "BOS", created_at: nowIso() }];
  if (path === "/api/watchroom/sports/my-teams") {
    return { live_games: [demoEvents[0]], upcoming_games: [demoEvents[1]], recent_results: [], team_cards: [], favorites: [], errors: [], updated_at: nowIso() } as SportsMyTeamsResponse;
  }
  if (path === "/api/watchroom/sports/scoreboard") {
    return { league: query.get("league") || "nba", date: todayIsoDate(), events: demoEvents, errors: [], updated_at: nowIso() } as SportsScoreboardResponse;
  }
  if (path.startsWith("/api/watchroom/sports/game/")) {
    const ev = demoEvents[0];
    return { event_id: ev.id, league: ev.league, league_name: ev.league_name, name: ev.name, short_name: ev.short_name, start_time: ev.start_time, state: ev.state, status_detail: ev.status_detail, venue: ev.venue, home: ev.home, away: ev.away, broadcasts: ev.broadcasts, matched_services: [], highlights: [], scoring_plays: [], team_stats: [{ label: "FG%", away_value: "46%", home_value: "49%" }], leaders: [{ category: "Points", team_abbr: "BOS", athlete_name: "J. Tatum", display_value: "31 PTS" }], updated_at: nowIso() } as SportsGameCenterResponse;
  }

  if (path === "/api/watchroom/airing") return { episodes: [], total: 0, updated_at: nowIso() } as AiringScheduleResponse;
  if (path === "/api/watchroom/coming-soon") return { catalog_mode: "demo", has_tmdb_key: true, days: 30, items: [], guides: [], updated_at: nowIso() } as ComingSoonResponse;
  if (path === "/api/watchroom/theaters") return { has_tmdb_key: true, region: "US", now_playing: [], opening_soon: [], updated_at: nowIso() } as InTheatersResponse;
  if (path === "/api/watchroom/trailers") return { trailers: [], channels: [], updated_at: nowIso() } as TrailersResponse;
  if (path === "/api/watchroom/news") return { articles: [], feeds: [], total: 0, updated_at: nowIso() } as EntertainmentNewsResponse;
  if (path === "/api/watchroom/tv/devices") return [];
  if (path === "/api/watchroom/stats/wrapped") {
    return {
      total_titles: 6,
      watched_count: 3,
      watching_count: 2,
      want_count: 1,
      movies_count: 2,
      series_count: 4,
      total_episodes_watched: 24,
      avg_user_rating: 8.7,
      total_monthly_spend: 32.98,
      by_service: [
        { service_id: "appletv", name: "Apple TV+", enabled: true, monthly_cost: 9.99, watched_count: 2, active_count: 1, want_count: 0, cost_per_watched: 5.0, underused: false },
        { service_id: "netflix", name: "Netflix", enabled: true, monthly_cost: 22.99, watched_count: 1, active_count: 1, want_count: 1, cost_per_watched: 22.99, underused: false },
      ],
      top_rated: [{ id: 1, title: "Severance", media_type: "tv", rating: 9.2, year: "2025" }],
    };
  }

  return { ok: true };
}
