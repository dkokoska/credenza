import type {
  AcledConfigResponse,
  AcledMapPointsResponse,
  AcledSyncResponse,
  AcledUploadResponse,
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
import { getPublicBriefcaseSnapshot } from "../publicSnapshot";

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
    { id: "s3", name: "Suez Canal North", theater: "redsea", lat: 31.26, lng: 32.3, site_type: "chokepoint", summary: "Mediterranean gateway controlling Europe–Asia vessel flow.", market_channels: ["Container Freight", "ZIM"] },
    { id: "s4", name: "Hsinchu Fab Corridor", theater: "indopacific", lat: 24.8, lng: 120.97, site_type: "capital", summary: "Primary leading-edge logic semiconductor cluster.", market_channels: ["NVDA", "AVGO", "ASML"] },
    { id: "s5", name: "Luzon Subsea Landing", theater: "indopacific", lat: 18.2, lng: 120.6, site_type: "base", summary: "High-density trans-Pacific fiber cable landing junction.", market_channels: ["Subsea Comms", "Cloud Infra"] },
    { id: "s6", name: "Odesa Port Terminal", theater: "easteurope", lat: 46.48, lng: 30.73, site_type: "frontline", summary: "Black Sea agricultural export corridor.", market_channels: ["Grain", "Freight"] },
    { id: "s7", name: "GIUK Acoustic Gap", theater: "arctic", lat: 63.2, lng: -12.4, site_type: "base", summary: "North Atlantic maritime patrol and subsea monitoring line.", market_channels: ["LNG Cargo", "Defense"] },
  ];

  const cases: CaseSummary[] = [
    {
      id: 1,
      title: "Red Sea Maritime Transit & Insurance Risk",
      theater: "redsea",
      status: "active",
      summary: "Tracking commercial rerouting, naval escort tempo, and localized GNSS interference along the Bab el-Mandeb corridor.",
      notes: "Compare daily tanker counts against 90-day Suez baseline before raising freight exposure watch.",
      item_count: 3,
      has_ai_brief: true,
      ai_model: "credenza-demo-briefcase",
      ai_generated_at: now,
      latest_item_at: now,
      created_at: new Date(Date.now() - 3 * 86_400_000).toISOString(),
      updated_at: now,
    },
    {
      id: 2,
      title: "Indo-Pacific Subsea Fiber & Fab Corridor Watch",
      theater: "indopacific",
      status: "active",
      summary: "Monitoring Luzon Strait cable maintenance, coastal naval exercises, and seismic proximity to Hsinchu foundries.",
      notes: "Zero physical disruptions confirmed; maintain passive telemetry monitoring.",
      item_count: 2,
      has_ai_brief: false,
      ai_model: "",
      ai_generated_at: "",
      latest_item_at: now,
      created_at: new Date(Date.now() - 5 * 86_400_000).toISOString(),
      updated_at: now,
    },
  ];

  const case_items: CaseItemRecord[] = [
    {
      id: 1,
      case_id: 1,
      item_type: "article",
      title: "Naval Escorts Hold Bab el-Mandeb Transit Lane Open for Tanker Convoys",
      subtitle: "Maritime Wire (Demo) · High severity",
      url: "https://example.com/osint/1",
      source: "Maritime Wire (Demo)",
      theater: "redsea",
      severity: "high",
      occurred_at: new Date(Date.now() - 6 * 3_600_000).toISOString(),
      metadata: { category: "maritime", lat: 13.8, lng: 42.9 },
      analyst_note: "Matches ADS-B tanker/recon orbit persistence north of Djibouti.",
      created_at: new Date(Date.now() - 5 * 3_600_000).toISOString(),
    },
    {
      id: 2,
      case_id: 1,
      item_type: "telemetry",
      title: "GPS Jamming Cluster Detected Over Red Sea Approach (75% Degraded)",
      subtitle: "ADS-B.lol NACp Anomaly · 3/4 tracks degraded",
      url: "https://api.adsb.lol/v2/mil",
      source: "ADS-B Telemetry (Demo)",
      theater: "redsea",
      severity: "high",
      occurred_at: new Date(Date.now() - 12 * 3_600_000).toISOString(),
      metadata: { zone_id: "gpsjam_15_41", degraded_pct: 75 },
      analyst_note: "Corroborates vessel AIS spoofing bulletins reported by regional maritime desk.",
      created_at: new Date(Date.now() - 10 * 3_600_000).toISOString(),
    },
    {
      id: 3,
      case_id: 1,
      item_type: "note",
      title: "Strategic Chokepoint Baseline: Suez North–South Tonnage",
      subtitle: "Container transit lead-time delta +11 days via Cape route",
      url: "",
      source: "Analyst Note",
      theater: "redsea",
      severity: "elevated",
      occurred_at: new Date(Date.now() - 28 * 3_600_000).toISOString(),
      metadata: { corridor: "suez-redsea" },
      analyst_note: "War-risk insurance quotes remain elevated but flat week-over-week.",
      created_at: new Date(Date.now() - 24 * 3_600_000).toISOString(),
    },
    {
      id: 4,
      case_id: 2,
      item_type: "article",
      title: "Pacific Grid Operators Complete Undersea Cable Inspection Near Luzon",
      subtitle: "Cable Watch (Demo) · Elevated severity",
      url: "https://example.com/osint/2",
      source: "Cable Watch (Demo)",
      theater: "indopacific",
      severity: "elevated",
      occurred_at: new Date(Date.now() - 14 * 3_600_000).toISOString(),
      metadata: { category: "infrastructure", lat: 20.5, lng: 121.4 },
      analyst_note: "Latency telemetry remained within 2% of 30-day normal across all trunks.",
      created_at: new Date(Date.now() - 12 * 3_600_000).toISOString(),
    },
    {
      id: 5,
      case_id: 2,
      item_type: "telemetry",
      title: "M4.8 Offshore Kuril Islands — Zero Fab-Zone Seismic Trigger",
      subtitle: "USGS Seismic Feed · Depth 35 km",
      url: "https://earthquake.usgs.gov",
      source: "USGS Hazards (Demo)",
      theater: "indopacific",
      severity: "moderate",
      occurred_at: new Date(Date.now() - 22 * 3_600_000).toISOString(),
      metadata: { magnitude: 4.8, fab_zone_risk: false },
      analyst_note: "Well outside Hsinchu and Kyushu fab exclusion rings.",
      created_at: new Date(Date.now() - 20 * 3_600_000).toISOString(),
    },
  ];

  const case_briefs: Record<number, CaseAiBrief> = {
    1: {
      executive_assessment:
        "Converging open-source dispatches and ADS-B navigation degradation indicate sustained tactical pressure in the southern Red Sea approach, while escort operations keep commercial convoy lanes passable under elevated insurance premia.",
      key_findings: [
        "Three independent streams converge: high-severity maritime dispatches (+2.4σ), persistent GNSS degradation cluster (75% NACp drop), and elevated military patrol sorties.",
        "War-risk hull surcharges remain sticky, encouraging Europe–Asia liners to keep 10–14 day Cape of Good Hope diversions in Q1 schedules.",
        "No confirmed disruption to northern Suez Canal lock operations or Mediterranean discharge terminals.",
      ],
      corroboration_gaps: [
        "Independent AIS dark-activity totals beyond 24h window require commercial satellite pass confirmation.",
        "Official naval coalition convoy counts are published on a 48h lag.",
      ],
      timeline: [
        "T-28h — Analyst baseline logged: Cape route diversion adds +11 days median transit.",
        "T-12h — ADS-B telemetry flagged 3/4 aircraft reporting degraded navigation accuracy near 15°N 41°E.",
        "T-6h — Escort destroyers cleared 14 merchant vessels through Bab el-Mandeb without incident.",
      ],
      market_implications: [
        "Container freight indices and bunker fuel demand retain upside asymmetry during prolonged rerouting.",
        "WTI/Brent spreads reflect modest geopolitical risk premium rather than acute physical supply loss.",
      ],
      next_questions: [
        "Does the GNSS jamming zone persist across consecutive 12h ADS-B sampling windows?",
        "Do weekly Suez Canal Authority transit counts drop below 1,100 vessels?",
      ],
      model_used: "credenza-demo-briefcase",
      generated_at: now,
      cached: true,
    },
  };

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
    cases,
    case_items,
    case_briefs,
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
  const h = (hrs: number) => new Date(Date.now() - hrs * 3_600_000).toISOString();
  return [
    { id: "art-1", title: "Naval Escorts Hold Bab el-Mandeb Transit Lane Open for Tanker Convoys", link: "https://example.com/osint/1", summary: "Escort destroyers cleared 14 merchant vessels without incident overnight.", published_at: h(2), publisher: "Maritime Wire (Demo)", theater: "redsea", category: "maritime", severity: "critical", severity_score: 86, location_name: "Bab el-Mandeb", lat: 13.4, lng: 43.1 },
    { id: "art-2", title: "Suez War-Risk Insurance Premia Hold Elevated Amid Cape Diversions", link: "https://example.com/osint/2", summary: "P&I clubs keep Q1 transit quotes steady while container operators extend reroutes.", published_at: h(5), publisher: "Lloyd's Brief (Demo)", theater: "redsea", category: "shipping", severity: "high", severity_score: 74, location_name: "Red Sea North", lat: 21.8, lng: 38.4 },
    { id: "art-3", title: "Strait of Hormuz Tanker Queues Steady as Regional Patrols Rotate", link: "https://example.com/osint/3", summary: "Daily crude transit tonnage tracked within 4% of 30-day average.", published_at: h(8), publisher: "Energy Desk (Demo)", theater: "redsea", category: "energy", severity: "elevated", severity_score: 58, location_name: "Strait of Hormuz", lat: 26.4, lng: 56.3 },
    { id: "art-4", title: "Pacific Grid Operators Complete Undersea Cable Inspection Near Luzon", link: "https://example.com/osint/4", summary: "Telemetry confirms normal latency across trans-Pacific fiber trunks.", published_at: h(4), publisher: "Cable Watch (Demo)", theater: "indopacific", category: "infrastructure", severity: "elevated", severity_score: 55, location_name: "Luzon Strait", lat: 20.5, lng: 121.4 },
    { id: "art-5", title: "Taiwan Strait Maritime Patrols Expand Around Penghu Exercise Zone", link: "https://example.com/osint/5", summary: "Commercial aviation corridors remain open with minor routing buffers.", published_at: h(10), publisher: "Indo-Pac Monitor (Demo)", theater: "indopacific", category: "maritime", severity: "high", severity_score: 72, location_name: "Taiwan Strait", lat: 23.9, lng: 119.8 },
    { id: "art-6", title: "Black Sea Maritime Insurance Premia Ease Slightly on Steady Grain Flow", link: "https://example.com/osint/6", summary: "Port loadings matched 30-day moving average despite regional air alerts.", published_at: h(3), publisher: "Euro Desk (Demo)", theater: "easteurope", category: "security", severity: "high", severity_score: 76, location_name: "Black Sea", lat: 45.2, lng: 31.5 },
    { id: "art-7", title: "Eastern Grid Substations Complete Automated Cold-Snap Load Tests", link: "https://example.com/osint/7", summary: "Regional reserve margins held above 14% during overnight demand peak.", published_at: h(12), publisher: "Grid Intel (Demo)", theater: "easteurope", category: "infrastructure", severity: "elevated", severity_score: 61, location_name: "Dnipro Corridor", lat: 48.5, lng: 35.0 },
    { id: "art-8", title: "Baltic Interconnect Telemetry Confirms Normal Subsea HVDC Capacity", link: "https://example.com/osint/8", summary: "Routine acoustic survey logged zero anchor-drag anomalies along cable corridor.", published_at: h(16), publisher: "Nordic Wire (Demo)", theater: "easteurope", category: "infrastructure", severity: "moderate", severity_score: 42, location_name: "Baltic Sea", lat: 57.6, lng: 19.4 },
    { id: "art-9", title: "Arctic Icebreaker Corridors Clear Early Winter Passage Drills", link: "https://example.com/osint/9", summary: "Routine seasonal readiness reporting across northern sea lanes.", published_at: h(18), publisher: "Polar Monitor (Demo)", theater: "arctic", category: "security", severity: "moderate", severity_score: 38, location_name: "Norwegian Sea", lat: 67.0, lng: 11.2 },
    { id: "art-10", title: "North Atlantic Patrol Sorties Monitor GIUK Gap Acoustic Array", link: "https://example.com/osint/10", summary: "Joint air policing completed standard winter calibration passes.", published_at: h(21), publisher: "NATO Watch (Demo)", theater: "arctic", category: "aviation", severity: "moderate", severity_score: 44, location_name: "GIUK Gap", lat: 63.4, lng: -12.0 },
  ];
}

export function handleSitroomDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/sitroom/")) return undefined;

  const st = getSitState();
  const snap = getPublicBriefcaseSnapshot();
  const customTheaters = st.theaters.filter((t) => t.is_custom);
  const activeTheaters: TheaterSummary[] =
    snap && snap.theaters.length > 0 ? [...snap.theaters, ...customTheaters] : st.theaters;
  const activeSites: StrategicSite[] =
    snap && snap.sites.length > 0 ? snap.sites : st.sites;
  const activeGlobalBrief: GlobalBriefResponse =
    snap && snap.global_brief
      ? {
          ...snap.global_brief,
          updates: st.global_brief.updates || snap.global_brief.updates || [],
        }
      : st.global_brief;
  const activeUpdatedAt = snap?.generated_at || nowIso();

  const articles = snap && snap.articles.length > 0 ? snap.articles : sampleArticles(st);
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
    source_type: snap ? "public_snapshot" : "rss",
    url: a.link,
    published_at: a.published_at,
    mention_count: 3,
    related_links: [],
  }));

  if (path === "/api/sitroom/map") {
    const th = query.get("theater") || "all";
    const foundTh = activeTheaters.find((t) => t.id === th);
    const showAll = th === "all" || th === "global" || !foundTh;
    return {
      theater: th,
      window: query.get("window") || "7d",
      center_lat: foundTh?.center_lat ?? 26,
      center_lng: foundTh?.center_lng ?? 22,
      zoom: foundTh?.zoom ?? 2,
      events: showAll ? events : events.filter((e) => e.theater === th),
      sites: showAll ? activeSites : activeSites.filter((s) => s.theater === th),
      overlays: [
        { id: "ov-1", name: "Suez–Red Sea Sea Lane", theater: snap ? "iran_me" : "redsea", overlay_type: "corridor", color: "#f59e0b", summary: "Primary Europe–Asia shipping artery", points: [[30.0, 32.5], [22.0, 38.0], [12.6, 43.3], [12.0, 48.0]] },
        { id: "ov-2", name: "Luzon–Taiwan Semiconductor Transit", theater: snap ? "indo_pacific" : "indopacific", overlay_type: "corridor", color: "#38bdf8", summary: "Leading-edge wafer logistics & subsea fiber corridor", points: [[18.2, 120.6], [21.0, 120.8], [23.8, 120.5], [24.8, 120.97], [26.0, 122.4]] },
      ],
      theaters: activeTheaters,
      gdelt_count: snap ? snap.articles.length : 142,
      osint_count: events.length,
      degraded_sources: [],
      updated_at: activeUpdatedAt,
    } as MapResponse;
  }

  if (path === "/api/sitroom/flashpoints") {
    return {
      alerts: activeTheaters.slice(0, 3).map((t) => ({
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
        top_headlines: articles.filter((a) => a.theater === t.id).slice(0, 4).map((a) => a.title),
      })),
      updated_at: activeUpdatedAt,
    } as FlashpointsResponse;
  }

  if (path === "/api/sitroom/theaters" && method === "GET") {
    return activeTheaters;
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
    const summary = activeTheaters.find((x) => x.id === tid) ?? activeTheaters[0];
    const thMarkets =
      snap && snap.prediction_markets.length > 0
        ? snap.prediction_markets.filter((m) => m.theater === summary.id).slice(0, 6)
        : [
            { id: "pm-th-1", event_id: "ev-1", slug: "red-sea-transit", title: "Suez Monthly Transits Above Baseline by Q2?", question: "Will Suez transits exceed 1,400 vessels?", theater: summary.id, yes_prob: 34, change_24h_pts: -2, volume_24h: 85000, total_volume: 620000, liquidity: 95000, url: "https://polymarket.com", source: "Polymarket (Demo)" },
            { id: "pm-th-2", event_id: "ev-2", slug: "brent-90-q1", title: "Brent Crude Closes Above $90 in Q1?", question: "Will front-month Brent settle above $90/bbl?", theater: summary.id, yes_prob: 21, change_24h_pts: 3, volume_24h: 112000, total_volume: 890000, liquidity: 140000, url: "https://kalshi.com", source: "Kalshi (Demo)" },
          ];
    return {
      summary,
      timeline: [0, 1, 2, 3, 4, 5, 6].map((d) => ({
        date: new Date(Date.now() - (6 - d) * 86_400_000).toISOString().slice(0, 10),
        volume: 8 + ((d * 3) % 7),
        avg_tone: -1.8,
      })),
      timeline_source: snap ? "public_snapshot" : "demo",
      category_breakdown: [{ category: "Maritime", count: 5 }, { category: "Infrastructure", count: 3 }],
      sites: activeSites.filter((s) => s.theater === summary.id),
      events: events.filter((e) => e.theater === summary.id),
      articles: articles.filter((a) => a.theater === summary.id),
      prediction_markets: thMarkets,
      sitrep: {
        theater: summary.id,
        theater_name: summary.name,
        headline: `${summary.name}: Posture ${summary.alert_level}`,
        threat_level: summary.alert_level,
        escalation_trajectory: summary.surge_pct_24h > 5 ? "Rising" : "Steady",
        executive_summary: `${summary.description} ${snap ? "Public OSINT snapshot tracking " + articles.filter((a) => a.theater === summary.id).length + " recent dispatches." : "Multi-stream telemetry indicates steady escort tempo alongside persistent localized GNSS interference near narrow transit approaches."}`,
        key_developments: articles.filter((a) => a.theater === summary.id).slice(0, 5).map((a) => a.title),
        watchouts_72h: [
          "Monitor consecutive 12h ADS-B navigation degradation windows near choke approaches.",
          "Track weekly maritime insurance surcharge notices from major P&I clubs.",
        ],
        market_implications: summary.market_channels.map((c) => `Primary transmission channel: ${c}`),
        confidence_note: snap ? "Public OSINT snapshot · deterministic summary" : "Demo synthetic SitRep · zero live API calls",
        model: snap ? "public-snapshot-deterministic" : "credenza-demo-briefcase",
        generated_at: activeUpdatedAt,
        cached: true,
      },
      has_gemini_key: true,
      exposed_holdings: [],
      alpha_locked: false,
      updated_at: activeUpdatedAt,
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
        overall_posture: activeGlobalBrief.overall_posture || "ELEVATED",
        posture_shifted: false,
        what_changed: ["No new critical outages or seismic triggers detected in latest pulse."],
        action_watch: ["Keep monitoring Bab el-Mandeb tanker transit volume."],
        deltas_vs_baseline: { theater_score_deltas: { redsea: 1 }, biggest_mover: { theater: "redsea", delta: 1 } },
        model: "credenza-demo",
      };
      st.global_brief = { ...activeGlobalBrief, updates: [...(st.global_brief.updates || []), upd], last_updated_at: nowIso() };
      saveSitState(st);
      return st.global_brief;
    }
    return method === "POST" ? activeGlobalBrief : { brief: activeGlobalBrief, has_gemini_key: true };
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
    const dayStr = (daysAgo: number) => new Date(Date.now() - daysAgo * 86_400_000).toISOString().slice(0, 10);
    if (snap && snap.domestic_ground_truth) {
      return {
        ground_truth: snap.domestic_ground_truth,
        directives:
          snap.domestic_directives && snap.domestic_directives.length > 0
            ? snap.domestic_directives
            : [
                { id: "dir-1", title: "Winter Grid Reliability & Reserve Margin Guidance", agency_or_source: "FERC / NERC (Demo)", source_tier: "primary_agency", tier: "standing_policy", threat_vector: "Weather / Grid", published_at: activeUpdatedAt, url: "https://ferc.gov", summary: "Seasonal preparedness bulletin.", is_recycled_guidance: false, provenance_note: "Primary utility regulator" },
              ],
        chatter: {
          chatter_index: 26,
          verdict: "CALM_BASELINE",
          verdict_label: "Public Snapshot",
          verdict_summary: "Self-host Briefcase to enable live Mastodon/Lemmy chatter cross-checking.",
          quarantined: false,
          top_chatter_topics: [],
          posts: [],
          polymarket_markets: snap.prediction_markets.filter((m) => m.theater === "us_domestic").slice(0, 6),
          sources_status: { public_snapshot: "ok" },
          updated_at: activeUpdatedAt,
        },
        updated_at: activeUpdatedAt,
      } as DomesticOverviewResponse;
    }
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
        top_cities: [
          { city: "Boston", state: "MA", total: 3, peaceful: 3, intervention: 0, violent: 0, lat: 42.36, lng: -71.06 },
          { city: "Chicago", state: "IL", total: 2, peaceful: 2, intervention: 0, violent: 0, lat: 41.88, lng: -87.63 },
          { city: "Seattle", state: "WA", total: 2, peaceful: 1, intervention: 1, violent: 0, lat: 47.61, lng: -122.33 },
        ],
        top_actors: [
          { actor: "Civic Coalitions", count: 6, violent_count: 0, sources: ["Demo Wire"] },
          { actor: "Port Labor Union", count: 3, violent_count: 0, sources: ["Maritime Wire"] },
        ],
        daily_series: [
          { date: dayStr(6), verified_events: 2, violent_events: 0, baseline_avg: 2.1, chatter_volume: 14 },
          { date: dayStr(5), verified_events: 1, violent_events: 0, baseline_avg: 2.1, chatter_volume: 12 },
          { date: dayStr(4), verified_events: 3, violent_events: 0, baseline_avg: 2.1, chatter_volume: 19 },
          { date: dayStr(3), verified_events: 2, violent_events: 0, baseline_avg: 2.1, chatter_volume: 16 },
          { date: dayStr(2), verified_events: 2, violent_events: 0, baseline_avg: 2.1, chatter_volume: 15 },
          { date: dayStr(1), verified_events: 3, violent_events: 0, baseline_avg: 2.1, chatter_volume: 21 },
          { date: dayStr(0), verified_events: 1, violent_events: 0, baseline_avg: 2.1, chatter_volume: 13 },
        ],
        fema_summary: { count_30d: 2, count_90d: 7, monthly_avg_90d: 2.3, recent: [] },
        ntas_status: { status: "quiet", active_count: 0, level: "Baseline", headline: "No active elevated NTAS bulletins (Demo)" },
        cisa_ics_summary: { count_14d: 3, grid_energy_14d: 1, recent: [{ title: "ICS Advisory: SCADA Firmware Update Recommended", url: "https://cisa.gov", published_at: nowIso(), is_infra: true, summary: "Routine vendor patch cycle." }] },
        acled_configured: false,
        sources_status: { acled: "demo", fema: "ok", cisa: "ok" },
        events: [
          { id: "us-1", title: "Civic Transit Funding Rally — City Hall Plaza", category: "peaceful_protest", severity: "moderate", severity_score: 24, lat: 42.3601, lng: -71.0589, city: "Boston", state: "MA", actors: ["Civic Coalitions"], source: "CCC Demo", url: "https://example.com/us/1", published_at: nowIso(), summary: "Permitted afternoon demonstration; zero incidents reported.", peaceful: true },
          { id: "us-2", title: "FEMA DR-4812 Coastal Flood Recovery Assistance", category: "fema_declaration", severity: "elevated", severity_score: 48, lat: 29.7604, lng: -95.3698, city: "Houston", state: "TX", actors: ["FEMA"], source: "OpenFEMA (Demo)", url: "https://www.fema.gov", published_at: nowIso(), summary: "Individual & public infrastructure assistance authorized for coastal counties.", peaceful: null },
          { id: "us-3", title: "CISA ICS Bulletin: Midwest Substation SCADA Patching", category: "cyber_infra", severity: "elevated", severity_score: 52, lat: 41.8781, lng: -87.6298, city: "Chicago", state: "IL", actors: ["CISA / Utilities"], source: "CISA ICS (Demo)", url: "https://www.cisa.gov", published_at: nowIso(), summary: "Scheduled telemetry controller firmware update across regional grid operators.", peaceful: null },
          { id: "us-4", title: "Port Corridor Picketing & Traffic Diversion Notice", category: "protest_intervention", severity: "elevated", severity_score: 41, lat: 47.6062, lng: -122.3321, city: "Seattle", state: "WA", actors: ["Port Labor Union"], source: "Local Wire (Demo)", url: "https://example.com/us/4", published_at: nowIso(), summary: "Brief terminal gate slowdown cleared peacefully following city coordination.", peaceful: false },
          { id: "us-5", title: "Regional Water Utility Emergency Declaration — Winter Freeze", category: "fema_declaration", severity: "moderate", severity_score: 36, lat: 39.7392, lng: -104.9903, city: "Denver", state: "CO", actors: ["State OEM"], source: "OpenFEMA (Demo)", url: "https://www.fema.gov", published_at: nowIso(), summary: "Precautionary reserve mobilization ahead of arctic cold front.", peaceful: null },
        ],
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
    if (snap && snap.market_proxies.length > 0) {
      return {
        proxies: snap.market_proxies,
        portfolio_exposures: [],
        portfolio_total_exposed_value: 0,
        alpha_locked: false,
        updated_at: activeUpdatedAt,
      } as MarketImpactResponse;
    }
    return {
      proxies: [
        { symbol: "CL=F", name: "WTI Crude Oil", group: "Energy", theaters: ["redsea"], price: 70.15, change_pct: -0.0064 },
        { symbol: "GC=F", name: "Gold Futures", group: "Safe Haven", theaters: ["redsea", "easteurope"], price: 2684.3, change_pct: 0.0031 },
        { symbol: "SMH", name: "VanEck Semiconductor ETF", group: "Tech", theaters: ["indopacific"], price: 254.2, change_pct: 0.0112 },
      ],
      portfolio_exposures: [],
      portfolio_total_exposed_value: 0,
      alpha_locked: false,
      updated_at: nowIso(),
    } as MarketImpactResponse;
  }

  if (path === "/api/sitroom/telemetry/pulse" || path === "/api/sitroom/telemetry-pulse") {
    if (snap) {
      const fabAlerts = (snap.hazards || []).filter((h) => h.fab_zone_risk);
      return {
        hazards: snap.hazards || [],
        fab_zone_alerts: fabAlerts,
        space_weather: snap.space_weather,
        outages: snap.outages || [],
        federal_register: snap.federal_register || [],
        mil_air_total: 0,
        mil_air_by_theater: {},
        updated_at: activeUpdatedAt,
      } as TelemetryPulseResponse;
    }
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
    if (snap && snap.prediction_markets.length > 0) {
      const markets = snap.prediction_markets;
      const movers = [...markets]
        .sort((a, b) => Math.abs(b.change_24h_pts || 0) - Math.abs(a.change_24h_pts || 0))
        .slice(0, 6);
      return {
        markets,
        movers,
        total: markets.length,
        degraded: false,
        updated_at: activeUpdatedAt,
      } as PredictionMarketsResponse;
    }
    const markets = [
      { id: "pm-1", event_id: "ev-1", slug: "red-sea-transit", title: "Suez Monthly Transits Above Baseline by Q2?", question: "Will Suez transits exceed 1,400 vessels?", theater: "redsea", yes_prob: 34, change_24h_pts: -2, volume_24h: 85000, total_volume: 620000, liquidity: 95000, url: "https://polymarket.com", source: "Polymarket (Demo)" },
      { id: "pm-2", event_id: "ev-2", slug: "brent-90-q1", title: "Brent Crude Closes Above $90 in Q1?", question: "Will front-month Brent settle above $90/bbl?", theater: "redsea", yes_prob: 21, change_24h_pts: 3, volume_24h: 112000, total_volume: 890000, liquidity: 140000, url: "https://kalshi.com", source: "Kalshi (Demo)" },
      { id: "pm-3", event_id: "ev-3", slug: "black-sea-grain-q2", title: "Black Sea Grain Corridor Stays Open Through Q2?", question: "Will monthly shipments stay above 3M metric tons?", theater: "easteurope", yes_prob: 78, change_24h_pts: 4, volume_24h: 54000, total_volume: 410000, liquidity: 72000, url: "https://polymarket.com", source: "Polymarket (Demo)" },
    ];
    return {
      markets,
      movers: [markets[2], markets[1], markets[0]],
      total: markets.length,
      degraded: false,
      updated_at: nowIso(),
    } as PredictionMarketsResponse;
  }

  if (path === "/api/sitroom/threat-crosscheck/overview" || path === "/api/sitroom/cross-check") {
    return {
      global_check: buildTheaterCrossCheck(st, "global"),
      theaters: activeTheaters.map((t) => ({
        theater: t.id,
        media_score: t.escalation_score,
        external_consensus_score: Math.max(0, t.escalation_score - 3),
        calibrated_score: Math.max(0, t.escalation_score - 1),
        calibrated_level: t.alert_level,
        spread: -1,
        verdict: "ALIGNED",
        verdict_label: "Aligned",
      })),
      updated_at: activeUpdatedAt,
    } as ThreatCrossCheckOverviewResponse;
  }

  if (path === "/api/sitroom/threat-crosscheck") {
    const th = query.get("theater") || "global";
    return buildTheaterCrossCheck(st, th);
  }

  if (path === "/api/sitroom/rss-feeds/opml" && method === "GET") {
    const feeds = getRssFeeds(st);
    const items = feeds
      .map(
        (f) =>
          `      <outline type="rss" text="${f.name.replace(/"/g, "&quot;")}" xmlUrl="${f.url.replace(/"/g, "&quot;")}" />`
      )
      .join("\n");
    return {
      xml: `<?xml version="1.0" encoding="UTF-8"?>\n<opml version="2.0">\n  <head><title>Briefcase OSINT RSS Feeds (Demo)</title></head>\n  <body>\n    <outline text="global">\n${items}\n    </outline>\n  </body>\n</opml>\n`,
    };
  }
  if (path === "/api/sitroom/rss-feeds/import-opml" && method === "POST") {
    return { added: 1, skipped: 0, rejected: 0, errors: [] };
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
    const thFilter = (query.get("theater") || "").trim().toLowerCase();
    const filtered =
      thFilter && thFilter !== "all" && thFilter !== "global"
        ? articles.filter((a) => a.theater === thFilter)
        : articles;
    return {
      articles: filtered,
      feeds: getRssFeeds(st),
      total: filtered.length,
      updated_at: activeUpdatedAt,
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

  if (path === "/api/sitroom/telemetry/hazards" || path === "/api/sitroom/physical-hazards") {
    return {
      hazards: [
        { id: "eq-1", kind: "earthquake", title: "M4.8 Offshore Kuril Islands", category: "Seismic", severity: "moderate", magnitude: 4.8, depth_km: 35, lat: 46.2, lon: 151.1, tsunami: false, fab_zone_risk: false, theater: "indopacific", occurred_at: nowIso(), url: "https://earthquake.usgs.gov" },
        { id: "wf-1", kind: "wildfire", title: "Aegean Coastal Scrub Wildfire", category: "Wildfires", severity: "elevated", lat: 38.1, lon: 23.9, tsunami: false, fab_zone_risk: false, theater: "easteurope", occurred_at: nowIso(), url: "https://eonet.gsfc.nasa.gov" },
      ],
      total: 2,
      earthquake_count: 1,
      eonet_count: 1,
      fab_zone_alerts: [],
      degraded: false,
      updated_at: nowIso(),
    } as PhysicalHazardsResponse;
  }
  if (path === "/api/sitroom/telemetry/outages" || path === "/api/sitroom/outages") return { alerts: [], total_active: 0, by_theater: {}, degraded: false, updated_at: nowIso() } as InternetOutagesResponse;
  if (path === "/api/sitroom/telemetry/federal-register" || path === "/api/sitroom/federal-register") return { documents: [], total: 0, degraded: false, updated_at: nowIso() } as FederalRegisterResponse;
  if (path === "/api/sitroom/telemetry/mil-air" || path === "/api/sitroom/mil-air") {
    return {
      aircraft: [
        { hex: "ae1001", callsign: "ESCORT11", reg: "DEMO-01", aircraft_type: "P-8A", role: "patrol", lat: 15.6, lon: 41.2, alt_ft: 24000, speed_kt: 390, heading: 145, squawk: "4412", on_ground: false, theater: "redsea", nac_p: 5, gps_degraded: true },
        { hex: "ae1002", callsign: "SHELL42", reg: "DEMO-02", aircraft_type: "KC-135R", role: "tanker", lat: 24.4, lon: 51.8, alt_ft: 26000, speed_kt: 420, heading: 270, squawk: "4508", on_ground: false, theater: "redsea", nac_p: 9, gps_degraded: false },
        { hex: "ae1003", callsign: "LANCE07", reg: "DEMO-03", aircraft_type: "RQ-4B", role: "recon", lat: 43.9, lon: 31.8, alt_ft: 51000, speed_kt: 310, heading: 92, squawk: "4621", on_ground: false, theater: "easteurope", nac_p: 6, gps_degraded: true },
        { hex: "ae1004", callsign: "PACER19", reg: "DEMO-04", aircraft_type: "EP-3E", role: "recon", lat: 21.9, lon: 122.4, alt_ft: 22000, speed_kt: 295, heading: 210, squawk: "4704", on_ground: false, theater: "indopacific", nac_p: 9, gps_degraded: false },
      ],
      total: 4,
      by_theater: { redsea: 2, easteurope: 1, indopacific: 1 },
      by_role: { patrol: 1, tanker: 1, recon: 2 },
      gps_jamming_zones: [
        { zone_id: "gpsjam_15_41", lat: 15.4, lon: 41.4, radius_km: 155, degraded_count: 3, total_count: 4, degraded_pct: 75, severity: "high", theater: "redsea", sample_callsigns: ["ESCORT11", "DEMO02"] },
        { zone_id: "gpsjam_44_32", lat: 44.2, lon: 32.1, radius_km: 140, degraded_count: 2, total_count: 4, degraded_pct: 50, severity: "elevated", theater: "easteurope", sample_callsigns: ["LANCE07"] },
      ],
      gps_degraded_count: 5,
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
      saveSitState(st);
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
    saveSitState(st);
    return brief;
  }
  const caseItemIdMatch = path.match(/^\/api\/sitroom\/cases\/(\d+)\/items\/(\d+)$/);
  if (caseItemIdMatch) {
    const cid = Number(caseItemIdMatch[1]);
    const iid = Number(caseItemIdMatch[2]);
    const items = st.case_items || [];
    if (method === "DELETE") {
      st.case_items = items.filter((i) => !(i.case_id === cid && i.id === iid));
      saveSitState(st);
      return { deleted: iid };
    }
    if (method === "PATCH") {
      const target = items.find((i) => i.case_id === cid && i.id === iid);
      if (target) {
        target.analyst_note = ((body || {}) as { analyst_note?: string }).analyst_note || "";
        saveSitState(st);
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
    saveSitState(st);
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
      saveSitState(st);
      return { deleted: cid };
    }
    const found = cases.find((c) => c.id === cid);
    if (method === "PATCH" && found) {
      Object.assign(found, body || {}, { updated_at: nowIso() });
      saveSitState(st);
      return found;
    }
    if (found) {
      const cItems = items.filter((i) => i.case_id === cid);
      return { case: { ...found, item_count: cItems.length, has_ai_brief: Boolean(briefs[cid]) }, items: cItems, ai_brief: briefs[cid] || null };
    }
  }
  if (path === "/api/sitroom/domestic/acled-config" || path === "/api/sitroom/acled/status" || path === "/api/sitroom/acled/config") return { configured: false, auth_mode: "none", email_masked: "", has_password: false, has_api_key: false, regions: [], auto_sync_enabled: false, row_count: 0, region_counts: {}, available_regions: [] } as AcledConfigResponse;
  if (path === "/api/sitroom/acled/map-points" || path === "/api/sitroom/acled/points") return { theater: query.get("theater") || "global", weeks: Number(query.get("weeks") || 4), total_events: 0, total_fatalities: 0, points: [] } as AcledMapPointsResponse;
  if (path === "/api/sitroom/acled/sync" && method === "POST") {
    return {
      status: "demo",
      message: "Demo mode uses bundled sample data — configure ACLED on a local Credenza server to sync live conflict datasets.",
      imported_rows: 0,
      latest_week: null,
      cooldown_until: null,
      regions: [],
    } as AcledSyncResponse;
  }
  if (path === "/api/sitroom/acled/upload" && method === "POST") {
    return {
      imported_rows: 0,
      weeks_covered: 0,
      latest_week: null,
      countries_count: 0,
      filename: "demo-upload.csv",
      dataset_slug: "manual_upload",
    } as AcledUploadResponse;
  }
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
  if (path === "/api/sitroom/youtube") {
    const h = (hrs: number) => new Date(Date.now() - hrs * 3_600_000).toISOString();
    return {
      videos: [
        { video_id: "demo-vid-1", title: "Red Sea Escort Tempo & Container Freight Outlook", channel_id: "UC_DEMO_1", channel_name: "Maritime Brief (Demo)", video_url: "https://youtube.com", published_at: h(5), theater: "redsea", analyzed: false },
        { video_id: "demo-vid-2", title: "Subsea Fiber Resilience Across the Luzon Strait", channel_id: "UC_DEMO_2", channel_name: "Infra Desk (Demo)", video_url: "https://youtube.com", published_at: h(12), theater: "indopacific", analyzed: false },
        { video_id: "demo-vid-3", title: "Black Sea Grain Corridor Weekly Assessment", channel_id: "UC_DEMO_3", channel_name: "Euro Intel Brief (Demo)", video_url: "https://youtube.com", published_at: h(19), theater: "easteurope", analyzed: false },
      ],
      channels: [
        { id: 1, channel_id: "UC_DEMO_1", name: "Maritime Brief (Demo)", handle: "@maritimebrief", focus: "Shipping & chokepoints", enabled: true, created_at: nowIso() },
        { id: 2, channel_id: "UC_DEMO_2", name: "Infra Desk (Demo)", handle: "@infradesk", focus: "Subsea cables & energy", enabled: true, created_at: nowIso() },
      ],
      has_gemini_key: true,
      updated_at: nowIso(),
    };
  }
  if (path.startsWith("/api/sitroom/exposure/") || path.startsWith("/api/sitroom/symbol-exposure/")) {
    const sym = decodeURIComponent(path.split("/").pop() || "NVDA").toUpperCase();
    return { symbol: sym, exposed: true, channel: "Semiconductor Supply", sensitivity: "Moderate", theaters: [], highest_score: 54, highest_level: "ELEVATED", summary: "Normal supply monitoring." } as SymbolGeoExposureResponse;
  }

  return {};
}
