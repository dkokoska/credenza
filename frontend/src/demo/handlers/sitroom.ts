import type {
  AcledConfigResponse,
  AcledMapPointsResponse,
  CaseAiBrief,
  CaseItemRecord,
  CaseSummary,
  ClusterBriefResponse,
  ConvergenceResponse,
  DirectiveDossierResponse,
  DomesticOverviewResponse,
  FederalRegisterResponse,
  FlashpointsResponse,
  GlobalBriefResponse,
  InternetOutagesResponse,
  LocalSafetyWatchConfig,
  LocalSafetyWatchResponse,
  MapResponse,
  MarketImpactResponse,
  MilAirResponse,
  NewsResponse,
  PhysicalHazardsResponse,
  PredictionMarketsResponse,
  RssFeedItem,
  SitRepResponse,
  SitRoomArticle,
  SitRoomRefreshStatus,
  StrategicSite,
  SymbolGeoExposureResponse,
  TelemetryPulseResponse,
  TheaterDetailResponse,
  TheaterSummary,
  ThreatCrossCheckOverviewResponse,
  ThreatCrossCheckResponse,
  TravelAdvisoryResponse,
  VideoAnalysisResponse,
  WatchAlertsResponse,
} from "../../apps/sitroom/types";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
  todayIsoDate,
} from "../demoStore";

interface SitRoomDemoState {
  theaters: TheaterSummary[];
  sites: StrategicSite[];
  global_brief: GlobalBriefResponse;
  watch_rules: WatchAlertsResponse["rules"];
  rss_feeds?: RssFeedItem[];
  cases?: CaseSummary[];
  case_items?: CaseItemRecord[];
  case_briefs?: Record<number, CaseAiBrief>;
  local_config: LocalSafetyWatchConfig;
  brief_updates: NonNullable<GlobalBriefResponse["updates"]>;
}

function buildInitialSitRoomState(): SitRoomDemoState {
  const now = nowIso();
  const theaters: TheaterSummary[] = [
    { id: "redsea", name: "Red Sea & Bab el-Mandeb", short_name: "Red Sea", description: "Maritime transit security, naval escort ops, and Suez rerouting.", center_lat: 14.5, center_lng: 42.5, zoom: 5, escalation_score: 74, alert_level: "HIGH", events_24h: 12, events_total: 42, surge_pct_24h: 11, market_channels: ["Crude Oil (CL=F)", "Container Freight", "ZIM"], is_custom: false },
    { id: "easteurope", name: "Eastern Europe & Black Sea", short_name: "E. Europe", description: "Energy grid resilience, Black Sea grain corridors, and diplomatic posture.", center_lat: 48.2, center_lng: 33.4, zoom: 5, escalation_score: 68, alert_level: "HIGH", events_24h: 16, events_total: 58, surge_pct_24h: -3, market_channels: ["Wheat / NatGas", "European Defense"], is_custom: false },
    { id: "indopacific", name: "Indo-Pacific & Taiwan Strait", short_name: "Indo-Pacific", description: "Semiconductor supply corridors, naval exercises, and cable patrols.", center_lat: 23.8, center_lng: 121.0, zoom: 5, escalation_score: 54, alert_level: "ELEVATED", events_24h: 9, events_total: 31, surge_pct_24h: 4, market_channels: ["Semiconductors (TSM/NVDA)", "ASML"], is_custom: false },
    { id: "arctic", name: "North Atlantic & Arctic", short_name: "N. Atlantic", description: "Subsea telecom cables, polar shipping routes, and air policing.", center_lat: 64.0, center_lng: 10.0, zoom: 4, escalation_score: 36, alert_level: "WATCH", events_24h: 4, events_total: 14, surge_pct_24h: 0, market_channels: ["Subsea Comms", "LNG Cargo"], is_custom: false },
  ];

  const sites: StrategicSite[] = [
    { id: "s1", name: "Bab el-Mandeb Chokepoint", theater: "redsea", lat: 12.6, lng: 43.3, site_type: "chokepoint", summary: "Critical container & tanker transit bottleneck.", market_channels: ["Crude Oil", "Shipping"] },
    { id: "s2", name: "Strait of Hormuz", theater: "redsea", lat: 26.5, lng: 56.2, site_type: "chokepoint", summary: "20% of global petroleum liquids transit corridor.", market_channels: ["WTI Crude", "XOM"] },
    { id: "s3", name: "Hsinchu Fab Corridor", theater: "indopacific", lat: 24.8, lng: 120.97, site_type: "capital", summary: "Primary leading-edge logic semiconductor cluster.", market_channels: ["NVDA", "AVGO", "ASML"] },
    { id: "s4", name: "Odesa Port Terminal", theater: "easteurope", lat: 46.48, lng: 30.73, site_type: "frontline", summary: "Black Sea agricultural export corridor.", market_channels: ["Grain", "Freight"] },
  ];

  const global_brief: GlobalBriefResponse = {
    headline: "Maritime Rerouting & Indo-Pacific Escort Drills Lead Global Desk Watch",
    overall_posture: "ELEVATED",
    executive_summary: "Commercial shipping insurance spreads remain elevated near the Bab el-Mandeb corridor, while Black Sea grain exports proceed under naval escort. East Asian semiconductor corridors remain unobstructed with moderate coastal exercise activity.",
    theater_bullets: theaters.map((t) => ({
      theater: t.name,
      status: t.alert_level,
      summary: `${t.events_24h} dispatches tracked over 24h · Score ${t.escalation_score}/100.`,
    })),
    top_escalation_risks: ["Red Sea commercial vessel rerouting around Cape of Good Hope extends delivery lead times 10–14 days."],
    portfolio_action_notes: ["Energy proxy XOM acts as natural geopolitical hedge while mega-cap software stays isolated from physical shipping."],
    watch_next_24h: ["Monitor Suez daily transit tonnage reports", "Watch NOAA solar/geomagnetic Kp index forecasts"],
    confidence_note: "Demo synthetic OSINT aggregation · 4 sample theaters",
    model: "credenza-demo-briefcase",
    generated_at: now,
    cached: true,
    updates: [],
  };

  return {
    theaters,
    sites,
    global_brief,
    watch_rules: [
      { id: 1, keyword: "semiconductor", theater: "indopacific", min_severity: "elevated", enabled: true, created_at: now },
      { id: 2, keyword: "chokepoint", theater: "redsea", min_severity: "high", enabled: true, created_at: now },
    ],
    rss_feeds: [
      { id: 1, name: "Maritime Security Wire (Demo)", url: "https://example.com/rss", theater: "redsea", category: "maritime", enabled: true, created_at: now, last_status: "ok", last_item_count: 2 },
      { id: 2, name: "Indo-Pacific Cable & Trade (Demo)", url: "https://example.com/rss2", theater: "indopacific", category: "infrastructure", enabled: true, created_at: now, last_status: "ok", last_item_count: 1 },
    ],
    local_config: {
      state_code: "MA",
      locations: ["Boston, MA", "Cambridge, MA"],
      authority_links: [{ title: "NWS Boston Forecast", url: "https://www.weather.gov/box/" }],
      updated_at: now,
    },
    brief_updates: [],
  };
}

function getSitState(): SitRoomDemoState {
  return loadSlice("briefcase", buildInitialSitRoomState);
}

function saveSitState(st: SitRoomDemoState): void {
  saveSlice("briefcase", st);
}

function getRssFeeds(st: SitRoomDemoState): RssFeedItem[] {
  if (!Array.isArray(st.rss_feeds) || st.rss_feeds.length === 0) {
    const now = nowIso();
    st.rss_feeds = [
      { id: 1, name: "Maritime Security Wire (Demo)", url: "https://example.com/rss", theater: "redsea", category: "maritime", enabled: true, created_at: now, last_status: "ok", last_item_count: 2 },
      { id: 2, name: "Indo-Pacific Cable & Trade (Demo)", url: "https://example.com/rss2", theater: "indopacific", category: "infrastructure", enabled: true, created_at: now, last_status: "ok", last_item_count: 1 },
    ];
  }
  return st.rss_feeds;
}

function buildTheaterCrossCheck(st: SitRoomDemoState, theaterId: string): ThreatCrossCheckResponse {
  const th = st.theaters.find((t) => t.id === theaterId);
  const mediaScore = th?.escalation_score ?? 58;
  const calibratedScore = th ? Math.max(0, th.escalation_score - 2) : 56;
  const level = th?.alert_level ?? "ELEVATED";
  return {
    theater: th?.id ?? "global",
    theater_name: th?.name ?? "Global Posture",
    media_score: mediaScore,
    media_level: level,
    external_consensus_score: Math.max(0, calibratedScore - 2),
    calibrated_score: calibratedScore,
    calibrated_level: level,
    spread: calibratedScore - mediaScore,
    verdict: "ALIGNED",
    verdict_label: "Aligned",
    verdict_summary: th
      ? `${th.name}: media intensity, prediction markets, and hard physical telemetry align cleanly.`
      : "Media intensity, prediction markets, and hard physical telemetry align cleanly.",
    pillars: [
      { key: "media", label: "OSINT Media", score: mediaScore, available: true, level, detail: `${th?.events_total ?? 42} tracked regional dispatches` },
      { key: "polymarket", label: "Prediction Odds", score: Math.max(10, calibratedScore - 4), available: true, level: "MODERATE", detail: "Regional odds steady" },
      { key: "markets", label: "Market Proxies", score: 49, available: true, level: "MODERATE", detail: "Brent/Gold spreads calm" },
      { key: "external", label: "Physical Telemetry", score: 55, available: true, level: "ELEVATED", detail: "Zero fab-zone seismic shocks" },
    ],
    external_sources: [
      { id: "state_dept", name: "State Dept", available: true, score: 52, badge: "L2–L4", summary: "Regional travel advisories steady.", url: "https://travel.state.gov" },
      { id: "cisa_kev", name: "CISA / GDACS", available: true, score: 48, badge: "Normal", summary: "No active elevated civil hazard bulletins.", url: "https://www.cisa.gov" },
    ],
    degraded_sources: [],
    updated_at: nowIso(),
  };
}

function buildLocalSafetyWatch(st: SitRoomDemoState): LocalSafetyWatchResponse {
  return {
    config: st.local_config,
    nws_alerts: [
      { id: "nws-1", event: "Coastal Wind Advisory", category: "weather", severity: "Moderate", urgency: "Expected", headline: "Gusts up to 35 mph along Massachusetts Bay overnight", area_desc: "Suffolk & Middlesex Counties", sent_at: nowIso(), expires_at: nowIso(), url: "https://weather.gov" },
    ],
    breaking_items: [
      { id: "brk-1", title: "MBTA Commuter Rail Running on Normal Winter Schedule", source: "Local Transit Wire (Demo)", matched_location: "Boston, MA", category: "infrastructure", severity: "elevated", published_at: nowIso(), url: "https://example.com", summary: "No active service disruptions reported across downtown corridors." },
    ],
    authority_links: st.local_config.authority_links,
    active_critical_count: 0,
    sources_status: { nws: "ok", local_feeds: "ok" },
    updated_at: nowIso(),
  };
}

function sampleArticles(st: SitRoomDemoState): SitRoomArticle[] {
  const now = nowIso();
  return [
    { id: "art-1", title: "Naval Escorts Hold Bab el-Mandeb Transit Lane Open for Tanker Convoys", link: "https://example.com/osint/1", summary: "Escort destroyers cleared 14 merchant vessels without incident overnight.", published_at: now, publisher: "Maritime Wire (Demo)", theater: "redsea", category: "maritime", severity: "high", severity_score: 76, location_name: "Red Sea", lat: 13.8, lng: 42.9 },
    { id: "art-2", title: "Pacific Grid Operators Complete Undersea Cable Inspection Near Luzon", link: "https://example.com/osint/2", summary: "Telemetry confirms normal latency across trans-Pacific fiber trunks.", published_at: now, publisher: "Cable Watch (Demo)", theater: "indopacific", category: "infrastructure", severity: "elevated", severity_score: 52, location_name: "Luzon Strait", lat: 20.5, lng: 121.4 },
    { id: "art-3", title: "Black Sea Maritime Insurance Premia Ease Slightly on Steady Grain Flow", link: "https://example.com/osint/3", summary: "Port loadings matched 30-day moving average despite regional air alerts.", published_at: now, publisher: "Euro Desk (Demo)", theater: "easteurope", category: "security", severity: "elevated", severity_score: 64, location_name: "Black Sea", lat: 45.2, lng: 31.5 },
    { id: "art-4", title: "Arctic Icebreaker Corridors Clear Early Winter Passage Drills", link: "https://example.com/osint/4", summary: "Routine seasonal readiness reporting across northern sea lanes.", published_at: now, publisher: "Polar Monitor (Demo)", theater: "arctic", category: "security", severity: "moderate", severity_score: 38, location_name: "Norwegian Sea", lat: 67.0, lng: 11.2 },
  ];
}

export function handleSitroomDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/sitroom/")) return undefined;

  const st = getSitState();
  const articles = sampleArticles(st);
  const events = articles.map((a) => ({
    id: a.id,
    title: a.title,
    summary: a.summary,
    theater: a.theater,
    category: a.category,
    severity: a.severity,
    severity_score: a.severity_score,
    lat: a.lat || 25,
    lng: a.lng || 35,
    location_name: a.location_name || "Global",
    source: a.publisher,
    source_type: "rss",
    url: a.link,
    published_at: a.published_at,
    mention_count: 3,
    related_links: [],
  }));

  if (path === "/api/sitroom/map") {
    const th = query.get("theater") || "all";
    const foundTh = st.theaters.find((t) => t.id === th);
    const showAll = th === "all" || th === "global" || !foundTh;
    return {
      theater: th,
      window: query.get("window") || "7d",
      center_lat: foundTh?.center_lat ?? 26,
      center_lng: foundTh?.center_lng ?? 22,
      zoom: foundTh?.zoom ?? 2,
      events: showAll ? events : events.filter((e) => e.theater === th),
      sites: showAll ? st.sites : st.sites.filter((s) => s.theater === th),
      overlays: [
        { id: "ov-1", name: "Suez–Red Sea Sea Lane", theater: "redsea", overlay_type: "corridor", color: "#f59e0b", summary: "Primary Europe–Asia shipping artery", points: [[30.0, 32.5], [22.0, 38.0], [12.6, 43.3], [12.0, 48.0]] },
      ],
      theaters: st.theaters,
      gdelt_count: 24,
      osint_count: events.length,
      degraded_sources: [],
      updated_at: nowIso(),
    } as MapResponse;
  }

  if (path === "/api/sitroom/flashpoints") {
    return {
      alerts: st.theaters.slice(0, 3).map((t) => ({
        theater: t.id,
        name: t.name,
        short_name: t.short_name,
        escalation_score: t.escalation_score,
        alert_level: t.alert_level,
        surge_pct_24h: t.surge_pct_24h,
        events_24h: t.events_24h,
        prior_daily_avg: 8,
        center_lat: t.center_lat,
        center_lng: t.center_lng,
        zoom: t.zoom,
        market_channels: t.market_channels,
        top_headlines: articles.filter((a) => a.theater === t.id).map((a) => a.title),
      })),
      updated_at: nowIso(),
    } as FlashpointsResponse;
  }

  if (path === "/api/sitroom/theaters" && method === "GET") {
    return st.theaters;
  }
  if ((path === "/api/sitroom/theaters" || path === "/api/sitroom/theaters/custom") && method === "POST") {
    const p = body as { name: string; short_name?: string; description?: string; center_lat?: number; center_lng?: number; zoom?: number; keywords?: string[]; gdelt_query?: string; market_channels?: string[]; theater_id?: string };
    const id = p.theater_id || `custom-${Date.now()}`;
    const created: TheaterSummary = {
      id,
      name: p.name,
      short_name: p.short_name || p.name.slice(0, 14),
      description: p.description || "Custom demo watch theater",
      center_lat: p.center_lat || 25,
      center_lng: p.center_lng || 15,
      zoom: p.zoom || 5,
      escalation_score: 42,
      alert_level: "WATCH",
      events_24h: 2,
      events_total: 5,
      surge_pct_24h: 0,
      market_channels: p.market_channels?.length ? p.market_channels : ["Regional Equities"],
      is_custom: true,
    };
    st.theaters.push(created);
    saveSitState(st);
    return { ...created, keywords: p.keywords || [], gdelt_query: p.gdelt_query || p.name, created_at: nowIso() };
  }
  const customDelMatch = path.match(/^\/api\/sitroom\/theaters\/custom\/([^/]+)$/);
  if (customDelMatch && method === "DELETE") {
    const tid = decodeURIComponent(customDelMatch[1]);
    st.theaters = st.theaters.filter((x) => x.id !== tid);
    saveSitState(st);
    return { deleted: true, id: tid };
  }

  const thSitrepMatch = path.match(/^\/api\/sitroom\/theaters\/([^/]+)\/sitrep$/);
  if (thSitrepMatch) {
    const tid = decodeURIComponent(thSitrepMatch[1]);
    const t = st.theaters.find((x) => x.id === tid) ?? st.theaters[0];
    return {
      theater: t.id,
      theater_name: t.name,
      headline: `${t.name}: Maritime & Infrastructure Posture ${t.alert_level}`,
      threat_level: t.alert_level,
      escalation_trajectory: t.surge_pct_24h > 5 ? "Rising" : "Steady",
      executive_summary: `${t.description} Demo synthesis confirms steady monitoring across ${t.events_total} indexed signals.`,
      key_developments: articles.filter((a) => a.theater === t.id).map((a) => a.title),
      watchouts_72h: ["Monitor shipping schedule advisories and satellite imagery releases."],
      market_implications: t.market_channels.map((c) => `Watch transmission via ${c}`),
      confidence_note: "Demo synthetic SitRep",
      model: "credenza-demo",
      generated_at: nowIso(),
      cached: false,
    } as SitRepResponse;
  }

  const thMatch = path.match(/^\/api\/sitroom\/theaters\/([^/]+)$/);
  if (thMatch) {
    const tid = decodeURIComponent(thMatch[1]);
    if (method === "DELETE") {
      st.theaters = st.theaters.filter((x) => x.id !== tid);
      saveSitState(st);
      return { deleted: true, id: tid };
    }
    const summary = st.theaters.find((x) => x.id === tid) ?? st.theaters[0];
    return {
      summary,
      timeline: [0, 1, 2, 3, 4, 5, 6].map((d) => ({
        date: new Date(Date.now() - (6 - d) * 86_400_000).toISOString().slice(0, 10),
        volume: 8 + ((d * 3) % 7),
        avg_tone: -1.8,
      })),
      timeline_source: "demo",
      category_breakdown: [{ category: "Maritime", count: 5 }, { category: "Infrastructure", count: 3 }],
      sites: st.sites.filter((s) => s.theater === summary.id),
      events: events.filter((e) => e.theater === summary.id),
      articles: articles.filter((a) => a.theater === summary.id),
      prediction_markets: [],
      sitrep: null,
      has_gemini_key: true,
      exposed_holdings: [],
      alpha_locked: false,
      updated_at: nowIso(),
    } as TheaterDetailResponse;
  }

  if (
    path === "/api/sitroom/global-brief" ||
    path === "/api/sitroom/global-brief/update" ||
    path === "/api/sitroom/brief" ||
    path === "/api/sitroom/brief/update"
  ) {
    if (method === "POST" && path.endsWith("/update")) {
      const upd = {
        id: `upd-${Date.now()}`,
        generated_at: nowIso(),
        headline: "Intraday Briefcase Check-In · Corridors Steady",
        overall_posture: "ELEVATED",
        posture_shifted: false,
        what_changed: ["No new critical outages or seismic triggers detected in latest pulse."],
        action_watch: ["Keep monitoring Bab el-Mandeb tanker transit volume."],
        deltas_vs_baseline: { theater_score_deltas: { redsea: 1 }, biggest_mover: { theater: "redsea", delta: 1 } },
        model: "credenza-demo",
      };
      st.global_brief = { ...st.global_brief, updates: [...(st.global_brief.updates || []), upd], last_updated_at: nowIso() };
      saveSitState(st);
      return st.global_brief;
    }
    return method === "POST" ? st.global_brief : { brief: st.global_brief, has_gemini_key: true };
  }

  if (path === "/api/sitroom/domestic/local-watch/config") {
    if (method === "PUT" || method === "POST") {
      st.local_config = { ...st.local_config, ...(body as Partial<LocalSafetyWatchConfig>), updated_at: nowIso() };
      saveSitState(st);
    }
    return buildLocalSafetyWatch(st);
  }

  if (path === "/api/sitroom/domestic/local-watch") {
    return buildLocalSafetyWatch(st);
  }

  if (path === "/api/sitroom/domestic/directives/analyze" && method === "POST") {
    const p = body as { directive_id?: string; title?: string; source_tier?: string; url?: string };
    return {
      directive_key: p.directive_id || "dir-1",
      title: p.title || "Winter Grid Reliability & Reserve Margin Guidance",
      tier: "standing_policy",
      source_tier: p.source_tier || "primary_agency",
      origin_and_provenance: "Issued as routine seasonal utility coordination notice (Demo).",
      why_now: "Winter peak demand preparedness cycle across regional interconnects.",
      threat_vector_and_actors: "Weather-driven load balancing & transmission reserve margins.",
      severity_vs_baseline: "Normal seasonal baseline",
      what_to_expect: "Routine grid operator advisories with no acute outage posture expected.",
      primary_links: p.url ? [{ title: "Primary Agency Release", url: p.url, agency: "FERC / NERC" }] : [],
      confidence_note: "Demo synthetic dossier",
      model: "credenza-demo",
      generated_at: nowIso(),
      cached: true,
    } as DirectiveDossierResponse;
  }

  if (path === "/api/sitroom/domestic/overview" || path === "/api/sitroom/domestic") {
    return {
      ground_truth: {
        ground_truth_index: 22,
        events_7d: 14,
        events_30d: 58,
        baseline_weekly_avg_90d: 15,
        vs_baseline_pct: -6.7,
        peaceful_count: 13,
        intervention_count: 1,
        violent_count: 0,
        peaceful_pct: 92.9,
        top_cities: [{ city: "Boston", state: "MA", total: 3, peaceful: 3, intervention: 0, violent: 0, lat: 42.36, lng: -71.06 }],
        top_actors: [{ actor: "Civic Coalitions", count: 6, violent_count: 0, sources: ["Demo Wire"] }],
        daily_series: [0, 1, 2, 3, 4, 5, 6].map((d) => ({ date: todayIsoDate(), verified_events: 2, violent_events: 0, baseline_avg: 2.1, chatter_volume: 14 + d })),
        fema_summary: { count_30d: 2, count_90d: 7, monthly_avg_90d: 2.3, recent: [] },
        ntas_status: { status: "quiet", active_count: 0, level: "Baseline", headline: "No active elevated NTAS bulletins (Demo)" },
        cisa_ics_summary: { count_14d: 3, grid_energy_14d: 1, recent: [{ title: "ICS Advisory: SCADA Firmware Update Recommended", url: "https://cisa.gov", published_at: nowIso(), is_infra: true, summary: "Routine vendor patch cycle." }] },
        acled_configured: false,
        sources_status: { acled: "demo", fema: "ok", cisa: "ok" },
        events: [],
        updated_at: nowIso(),
      },
      directives: [
        { id: "dir-1", title: "Winter Grid Reliability & Reserve Margin Guidance", agency_or_source: "FERC / NERC (Demo)", source_tier: "primary_agency", tier: "standing_policy", threat_vector: "Weather / Grid", published_at: nowIso(), url: "https://ferc.gov", summary: "Seasonal preparedness bulletin.", is_recycled_guidance: false, provenance_note: "Primary utility regulator" },
      ],
      chatter: {
        chatter_index: 26,
        verdict: "CALM_BASELINE",
        verdict_label: "Calm Baseline",
        verdict_summary: "Social chatter volume aligns with verified local civic reporting.",
        quarantined: false,
        top_chatter_topics: [{ topic: "Winter Storm Transit Prep", post_count: 14, corroborated: true, corroboration_note: "Matches NWS Wind Advisory" }],
        posts: [{ id: "cp-1", platform: "Mastodon", board_or_handle: "@boston_civic", title_or_text: "Crisp morning commute across Charles River bridges; minor gusts forecast tonight.", url: "https://example.com", published_at: nowIso(), engagement: 42, topic_key: "transit" }],
        polymarket_markets: [],
        sources_status: { mastodon: "ok", lemmy: "ok" },
        updated_at: nowIso(),
      },
      updated_at: nowIso(),
    } as DomesticOverviewResponse;
  }

  if (path === "/api/sitroom/market-impact") {
    return {
      proxies: [
        { symbol: "CL=F", name: "WTI Crude Oil", group: "Energy", theaters: ["redsea"], price: 70.15, change_pct: -0.64 },
        { symbol: "GC=F", name: "Gold Futures", group: "Safe Haven", theaters: ["redsea", "easteurope"], price: 2684.3, change_pct: 0.31 },
        { symbol: "SMH", name: "VanEck Semiconductor ETF", group: "Tech", theaters: ["indopacific"], price: 254.2, change_pct: 1.12 },
      ],
      portfolio_exposures: [
        { symbol: "NVDA", name: "NVIDIA Corporation", shares: 540, price: 162.4, market_value: 87696, unrealized_pnl_pct: 30.4, channel: "Foundry Supply Chain", sensitivity: "Moderate", theaters: ["indopacific"] },
        { symbol: "XOM", name: "Exxon Mobil", shares: 260, price: 114.6, market_value: 29796, unrealized_pnl_pct: -3.3, channel: "Crude & Tanker Spreads", sensitivity: "High", theaters: ["redsea"] },
      ],
      portfolio_total_exposed_value: 117492,
      alpha_locked: false,
      updated_at: nowIso(),
    } as MarketImpactResponse;
  }

  if (path === "/api/sitroom/telemetry/pulse" || path === "/api/sitroom/telemetry-pulse") {
    return {
      hazards: [{ id: "eq-1", kind: "earthquake", title: "M4.8 Offshore Kuril Islands", category: "Seismic", severity: "moderate", magnitude: 4.8, depth_km: 35, lat: 46.2, lon: 151.1, tsunami: false, fab_zone_risk: false, theater: "indopacific", occurred_at: nowIso(), url: "https://earthquake.usgs.gov" }],
      fab_zone_alerts: [],
      space_weather: { kp_index: 2.3, kp_max_24h: 3.0, kp_time: nowIso(), storm_scale: "G0", storm_label: "Quiet Geomagnetic Field", alerts: [] },
      outages: [],
      federal_register: [{ document_number: "2026-24102", title: "Export Control Technical Corrections on Advanced Packaging Equipment", doc_type: "Rule", category: "bis_export_control", agencies: ["BIS"], abstract: "Routine technical clarification (Demo).", publication_date: todayIsoDate(), url: "https://federalregister.gov" }],
      mil_air_total: 18,
      mil_air_by_theater: { easteurope: 8, redsea: 5, indopacific: 5 },
      updated_at: nowIso(),
    } as TelemetryPulseResponse;
  }

  if (path === "/api/sitroom/prediction-markets") {
    return {
      markets: [{ id: "pm-1", event_id: "ev-1", slug: "red-sea-transit", title: "Suez Monthly Transits Above Baseline by Q2?", question: "Will Suez transits exceed 1,400 vessels?", theater: "redsea", yes_prob: 0.34, change_24h_pts: -2, volume_24h: 85000, total_volume: 620000, liquidity: 95000, url: "https://polymarket.com", source: "Polymarket (Demo)" }],
      movers: [],
      total: 1,
      degraded: false,
      updated_at: nowIso(),
    } as PredictionMarketsResponse;
  }

  if (path === "/api/sitroom/threat-crosscheck/overview" || path === "/api/sitroom/cross-check") {
    return {
      global_check: buildTheaterCrossCheck(st, "global"),
      theaters: st.theaters.map((t) => ({
        theater: t.id,
        media_score: t.escalation_score,
        external_consensus_score: Math.max(0, t.escalation_score - 3),
        calibrated_score: Math.max(0, t.escalation_score - 1),
        calibrated_level: t.alert_level,
        spread: -1,
        verdict: "ALIGNED",
        verdict_label: "Aligned",
      })),
      updated_at: nowIso(),
    } as ThreatCrossCheckOverviewResponse;
  }

  if (path === "/api/sitroom/threat-crosscheck") {
    const th = query.get("theater") || "global";
    return buildTheaterCrossCheck(st, th);
  }

  if (path === "/api/sitroom/rss-feeds") {
    const feeds = getRssFeeds(st);
    if (method === "POST") {
      const p = body as { name: string; url: string; theater?: string; category?: string };
      const created: RssFeedItem = {
        id: nextNumericId(feeds, 1),
        name: p.name || "Custom RSS Feed",
        url: p.url || "https://example.com/rss",
        theater: p.theater || "global",
        category: p.category || "general",
        enabled: true,
        created_at: nowIso(),
        last_status: "ok",
        last_item_count: 0,
      };
      feeds.push(created);
      saveSitState(st);
      return created;
    }
    return feeds;
  }
  const rssMatch = path.match(/^\/api\/sitroom\/rss-feeds\/(\d+)$/);
  if (rssMatch) {
    const fid = Number(rssMatch[1]);
    const feeds = getRssFeeds(st);
    if (method === "DELETE") {
      st.rss_feeds = feeds.filter((f) => f.id !== fid);
      saveSitState(st);
      return { deleted: true, id: fid };
    }
    const found = feeds.find((f) => f.id === fid) ?? feeds[0];
    if (found && method === "PATCH") {
      Object.assign(found, body as Partial<RssFeedItem>);
      saveSitState(st);
    }
    return found;
  }

  if (path === "/api/sitroom/news") {
    return {
      articles,
      feeds: getRssFeeds(st),
      total: articles.length,
      updated_at: nowIso(),
    } as NewsResponse;
  }

  if (path === "/api/sitroom/watches" || path === "/api/sitroom/watch-alerts") {
    if (method === "POST") {
      const p = body as { keyword: string; theater?: string; min_severity?: string };
      const rule = { id: nextNumericId(st.watch_rules, 1), keyword: p.keyword, theater: p.theater || "all", min_severity: p.min_severity || "all", enabled: true, created_at: nowIso() };
      st.watch_rules.push(rule);
      saveSitState(st);
      if (path === "/api/sitroom/watches") return rule;
    }
    return { rules: st.watch_rules, matches: [], total_matches: 0 } as WatchAlertsResponse;
  }
  const waDel = path.match(/^\/api\/sitroom\/(?:watches|watch-alerts)\/(\d+)$/);
  if (waDel) {
    const wid = Number(waDel[1]);
    if (method === "PATCH") {
      const rule = st.watch_rules.find((r) => r.id === wid) ?? st.watch_rules[0];
      if (rule) {
        Object.assign(rule, body as Record<string, unknown>);
        saveSitState(st);
      }
      return rule;
    }
    if (method === "DELETE") {
      st.watch_rules = st.watch_rules.filter((r) => r.id !== wid);
      saveSitState(st);
      return { deleted: true, id: wid };
    }
  }

  if (path === "/api/sitroom/refresh-status" || path === "/api/sitroom/refresh") {
    return { running: false, stage: "done", mode: "fast", finished_at: nowIso(), last_rss_at: nowIso(), last_market_at: nowIso(), feeds_total: getRssFeeds(st).length, feeds_ok: getRssFeeds(st).length, feeds_failed: 0, articles_count: articles.length, gdelt_timelines_warmed: 4, gdelt_geo_count: 4, revision: 1 } as SitRoomRefreshStatus;
  }

  if (path === "/api/sitroom/telemetry/hazards" || path === "/api/sitroom/physical-hazards") return { hazards: [], total: 0, earthquake_count: 0, eonet_count: 0, fab_zone_alerts: [], degraded: false, updated_at: nowIso() } as PhysicalHazardsResponse;
  if (path === "/api/sitroom/telemetry/outages" || path === "/api/sitroom/outages") return { alerts: [], total_active: 0, by_theater: {}, degraded: false, updated_at: nowIso() } as InternetOutagesResponse;
  if (path === "/api/sitroom/telemetry/federal-register" || path === "/api/sitroom/federal-register") return { documents: [], total: 0, degraded: false, updated_at: nowIso() } as FederalRegisterResponse;
  if (path === "/api/sitroom/telemetry/mil-air" || path === "/api/sitroom/mil-air") {
    return {
      aircraft: [],
      total: 0,
      by_theater: {},
      by_role: {},
      gps_jamming_zones: [
        { zone_id: "gpsjam_34_36", lat: 34.4, lon: 35.8, radius_km: 145, degraded_count: 3, total_count: 4, degraded_pct: 75, severity: "high", theater: "iran_me", sample_callsigns: ["DEMO01", "DEMO02"] },
      ],
      gps_degraded_count: 3,
      degraded: false,
      rate_limited: false,
      updated_at: nowIso(),
    } as MilAirResponse;
  }
  if (path === "/api/sitroom/convergence") {
    return {
      alerts: [
        {
          theater: "redsea",
          theater_name: "Red Sea & Bab el-Mandeb",
          level: "HIGH",
          stream_count: 3,
          score: 76,
          headline: "Red Sea & Bab el-Mandeb: 3 converging streams (RSS High/Crit, GPS Jamming, Mil Air)",
          signals: [
            { stream: "rss_high_crit", label: "RSS High/Crit", current: 6, baseline_mean: 2.2, baseline_samples: 12, z_score: 2.4, is_cold_start: false, detail: "6 (+2.4σ)" },
            { stream: "gps_jamming", label: "GPS Jamming", current: 3, baseline_mean: 0.6, baseline_samples: 12, z_score: 2.1, is_cold_start: false, detail: "3 (+2.1σ)" },
            { stream: "mil_air", label: "Mil Air", current: 7, baseline_mean: 3.1, baseline_samples: 12, z_score: 1.9, is_cold_start: false, detail: "7 (+1.9σ)" },
          ],
          detected_at: nowIso(),
        },
      ],
      baselines_tracked: 24,
      streams_evaluated: 32,
      updated_at: nowIso(),
    } as ConvergenceResponse;
  }
  if (path === "/api/sitroom/news/cluster-brief" && method === "POST") {
    const p = (body || {}) as { cluster_key?: string; articles?: Array<{ title: string; publisher?: string }> };
    const arts = p.articles || [];
    const pubs = Array.from(new Set(arts.map((a) => a.publisher || "").filter(Boolean)));
    const cnt = Math.max(1, pubs.length || arts.length);
    return {
      cluster_key: p.cluster_key || "demo-cluster",
      headline: arts[0]?.title || "Corroborated Dispatch Summary",
      corroboration_grade: cnt >= 4 ? "HIGH" : cnt >= 2 ? "MODERATE" : "LOW",
      source_count: cnt,
      what_happened: `${cnt} source(s) (${pubs.join(", ") || "demo feeds"}) report overlapping details on this event.`,
      confirmed_points: arts.slice(0, 3).map((a) => `${a.publisher || "Source"}: ${a.title}`),
      disputed_or_unclear: ["Operational specifics await independent satellite confirmation."],
      market_angle: "Watch maritime freight rates and Brent crude spreads for spillover.",
      model_used: "credenza-demo",
      cached: false,
      generated_at: nowIso(),
    } as ClusterBriefResponse;
  }
  if (path === "/api/sitroom/cases") {
    const cases = st.cases || [];
    const items = st.case_items || [];
    const briefs = st.case_briefs || {};
    if (method === "POST") {
      const p = (body || {}) as { title?: string; theater?: string; summary?: string; notes?: string };
      const ts = nowIso();
      const created: CaseSummary = {
        id: nextNumericId(cases, 1),
        title: (p.title || "Untitled Case").trim(),
        theater: p.theater || "global",
        status: "active",
        summary: p.summary || "",
        notes: p.notes || "",
        item_count: 0,
        has_ai_brief: false,
        ai_model: "",
        ai_generated_at: "",
        latest_item_at: "",
        created_at: ts,
        updated_at: ts,
      };
      st.cases = [created, ...cases];
      saveSlice("sitroom", st);
      return created;
    }
    const statusFilter = query.get("status");
    return cases
      .filter((c) => (!statusFilter || statusFilter === "all" ? true : c.status === statusFilter))
      .map((c) => {
        const cItems = items.filter((i) => i.case_id === c.id);
        return {
          ...c,
          item_count: cItems.length,
          has_ai_brief: Boolean(briefs[c.id]),
          latest_item_at: cItems[0]?.created_at || "",
        };
      });
  }
  const caseSynthMatch = path.match(/^\/api\/sitroom\/cases\/(\d+)\/synthesize$/);
  if (caseSynthMatch && method === "POST") {
    const cid = Number(caseSynthMatch[1]);
    const c = (st.cases || []).find((x) => x.id === cid);
    const cItems = (st.case_items || []).filter((x) => x.case_id === cid);
    const brief: CaseAiBrief = {
      executive_assessment: `Demo synthesis for "${c?.title || `Case #${cid}`}" covering ${cItems.length} pinned item(s).`,
      key_findings: cItems.slice(0, 4).map((it) => `${it.source || it.item_type}: ${it.title}`),
      corroboration_gaps: ["Demo mode — attach additional primary sources for deeper cross-checking."],
      timeline: cItems.slice(0, 5).map((it) => `${(it.occurred_at || it.created_at).slice(0, 10)} — ${it.title}`),
      market_implications: ["Monitor exposed energy, shipping, and semiconductor channels."],
      next_questions: ["Do independent telemetry feeds confirm the latest developments?"],
      model_used: "credenza-demo",
      generated_at: nowIso(),
      cached: false,
    };
    st.case_briefs = { ...(st.case_briefs || {}), [cid]: brief };
    saveSlice("sitroom", st);
    return brief;
  }
  const caseItemIdMatch = path.match(/^\/api\/sitroom\/cases\/(\d+)\/items\/(\d+)$/);
  if (caseItemIdMatch) {
    const cid = Number(caseItemIdMatch[1]);
    const iid = Number(caseItemIdMatch[2]);
    const items = st.case_items || [];
    if (method === "DELETE") {
      st.case_items = items.filter((i) => !(i.case_id === cid && i.id === iid));
      saveSlice("sitroom", st);
      return { deleted: iid };
    }
    if (method === "PATCH") {
      const target = items.find((i) => i.case_id === cid && i.id === iid);
      if (target) {
        target.analyst_note = ((body || {}) as { analyst_note?: string }).analyst_note || "";
        saveSlice("sitroom", st);
      }
      return target;
    }
  }
  const caseItemsMatch = path.match(/^\/api\/sitroom\/cases\/(\d+)\/items$/);
  if (caseItemsMatch && method === "POST") {
    const cid = Number(caseItemsMatch[1]);
    const p = (body || {}) as Partial<CaseItemRecord>;
    const items = st.case_items || [];
    const created: CaseItemRecord = {
      id: nextNumericId(items, 1),
      case_id: cid,
      item_type: p.item_type || "article",
      title: p.title || "Pinned Evidence",
      subtitle: p.subtitle || "",
      url: p.url || "",
      source: p.source || "",
      theater: p.theater || "global",
      severity: p.severity || "moderate",
      occurred_at: p.occurred_at || nowIso(),
      metadata: p.metadata || {},
      analyst_note: p.analyst_note || "",
      created_at: nowIso(),
    };
    st.case_items = [created, ...items];
    saveSlice("sitroom", st);
    return created;
  }
  const caseIdMatch = path.match(/^\/api\/sitroom\/cases\/(\d+)$/);
  if (caseIdMatch) {
    const cid = Number(caseIdMatch[1]);
    const cases = st.cases || [];
    const items = st.case_items || [];
    const briefs = st.case_briefs || {};
    if (method === "DELETE") {
      st.cases = cases.filter((c) => c.id !== cid);
      st.case_items = items.filter((i) => i.case_id !== cid);
      saveSlice("sitroom", st);
      return { deleted: cid };
    }
    const found = cases.find((c) => c.id === cid);
    if (method === "PATCH" && found) {
      Object.assign(found, body || {}, { updated_at: nowIso() });
      saveSlice("sitroom", st);
      return found;
    }
    if (found) {
      const cItems = items.filter((i) => i.case_id === cid);
      return { case: { ...found, item_count: cItems.length, has_ai_brief: Boolean(briefs[cid]) }, items: cItems, ai_brief: briefs[cid] || null };
    }
  }
  if (path === "/api/sitroom/domestic/acled-config" || path === "/api/sitroom/acled/status" || path === "/api/sitroom/acled/config") return { configured: false, auth_mode: "none", email_masked: "", has_password: false, has_api_key: false, regions: [], auto_sync_enabled: false, row_count: 0, region_counts: {}, available_regions: [] } as AcledConfigResponse;
  if (path === "/api/sitroom/acled/map-points" || path === "/api/sitroom/acled/points") return { theater: query.get("theater") || "global", weeks: Number(query.get("weeks") || 4), total_events: 0, total_fatalities: 0, points: [] } as AcledMapPointsResponse;
  if (path === "/api/sitroom/travel-advisory") return { destination: query.get("destination") || "", matched: false, gdacs_alerts: [], severity: "normal" } as TravelAdvisoryResponse;
  if (path === "/api/sitroom/local-triage" || path === "/api/sitroom/local-osint-triage") {
    if (method === "POST") {
      return { clusters: [], watch_triage: [], emerging_theaters: [], total_articles_scanned: articles.length, deduped_count: articles.length, model_used: "credenza-demo", generated_at: nowIso(), cached: true };
    }
    return { triage: null };
  }
  if (path === "/api/sitroom/youtube/analyze" && method === "POST") {
    const p = body as { url_or_id?: string; title?: string; channel_name?: string };
    return {
      video_id: p.url_or_id || "demo-vid",
      title: p.title || "Regional Briefcase Video Summary (Demo)",
      channel_name: p.channel_name || "Briefcase Analyst",
      video_url: "https://youtube.com",
      executive_summary: "Demo briefing summary: maritime transit lanes and infrastructure posture remain stable.",
      theaters_covered: ["redsea", "indopacific"],
      key_takeaways: ["Commercial shipping routing stays steady around key chokepoints."],
      escalation_signals: [],
      market_angles: ["Monitor Brent crude spreads and semiconductor transit lead times."],
      model: "credenza-demo",
      analyzed_at: nowIso(),
      cached: true,
    } as VideoAnalysisResponse;
  }
  if (path === "/api/sitroom/youtube") return { videos: [], channels: [], has_gemini_key: true, updated_at: nowIso() };
  if (path.startsWith("/api/sitroom/exposure/") || path.startsWith("/api/sitroom/symbol-exposure/")) {
    const sym = decodeURIComponent(path.split("/").pop() || "NVDA").toUpperCase();
    return { symbol: sym, exposed: true, channel: "Semiconductor Supply", sensitivity: "Moderate", theaters: [], highest_score: 54, highest_level: "ELEVATED", summary: "Normal supply monitoring." } as SymbolGeoExposureResponse;
  }

  return {};
}
