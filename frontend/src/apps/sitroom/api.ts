import { request } from "../../core/http";
import type {
  AcledConfigResponse,
  AcledMapPointsResponse,
  AcledSyncResponse,
  AcledUploadResponse,
  CaseAiBrief,
  CaseDetailResponse,
  CaseItemRecord,
  CaseSummary,
  ClusterBriefRequest,
  ClusterBriefResponse,
  ConvergenceResponse,
  CustomTheaterItem,
  DirectiveDossierResponse,
  DomesticOverviewResponse,
  FederalRegisterResponse,
  FlashpointsResponse,
  GlobalBriefResponse,
  GlobalBriefStatusResponse,
  InternetOutagesResponse,
  LocalOsintTriageResponse,
  LocalOsintTriageStatusResponse,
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
  SitRoomRefreshStatus,
  SymbolGeoExposureResponse,
  TelemetryPulseResponse,
  TheaterDetailResponse,
  TheaterSummary,
  ThreatCrossCheckOverviewResponse,
  ThreatCrossCheckResponse,
  TravelAdvisoryResponse,
  VideoAnalysisResponse,
  WatchAlertsResponse,
  WatchRuleItem,
  YouTubeChannelItem,
  YouTubeFeedResponse,
} from "./types";

export const sitroomApi = {
  getMap: (theater: string, window: string, force = false) =>
    request<MapResponse>(
      `/api/sitroom/map?theater=${encodeURIComponent(theater)}&window=${encodeURIComponent(window)}&force=${force}`
    ),

  getRefreshStatus: () => request<SitRoomRefreshStatus>("/api/sitroom/refresh-status"),

  startRefresh: (opts?: { includeGdelt?: boolean; includeMarket?: boolean }) =>
    request<SitRoomRefreshStatus>(
      `/api/sitroom/refresh?include_gdelt=${Boolean(opts?.includeGdelt)}&include_market=${opts?.includeMarket ?? true}`,
      { method: "POST" }
    ),

  getTheaters: (force = false) =>
    request<TheaterSummary[]>(`/api/sitroom/theaters?force=${force}`),

  createCustomTheater: (payload: {
    name: string;
    short_name?: string;
    description?: string;
    center_lat?: number;
    center_lng?: number;
    zoom?: number;
    keywords?: string[];
    gdelt_query?: string;
    market_channels?: string[];
    theater_id?: string;
  }) =>
    request<CustomTheaterItem>("/api/sitroom/theaters/custom", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteCustomTheater: (theaterId: string) =>
    request<{ deleted: boolean; id: string }>(
      `/api/sitroom/theaters/custom/${encodeURIComponent(theaterId)}`,
      { method: "DELETE" }
    ),

  getTheaterDetail: (theaterId: string, force = false) =>
    request<TheaterDetailResponse>(
      `/api/sitroom/theaters/${encodeURIComponent(theaterId)}?force=${force}`
    ),

  generateSitRep: (theaterId: string, force = false, localOnly = false) =>
    request<SitRepResponse>(
      `/api/sitroom/theaters/${encodeURIComponent(theaterId)}/sitrep?force=${force}&local_only=${localOnly}`,
      { method: "POST", timeoutMs: 180_000 }
    ),

  getFlashpoints: (force = false) =>
    request<FlashpointsResponse>(`/api/sitroom/flashpoints?force=${force}`),

  getMarketImpact: (force = false) =>
    request<MarketImpactResponse>(`/api/sitroom/market-impact?force=${force}`),

  getPredictionMarkets: (theater = "all", limit = 24, force = false) =>
    request<PredictionMarketsResponse>(
      `/api/sitroom/prediction-markets?theater=${encodeURIComponent(theater)}&limit=${limit}&force=${force}`
    ),

  getNews: (params: { theater?: string; category?: string; q?: string; force?: boolean }) => {
    const qs = new URLSearchParams();
    if (params.theater) qs.set("theater", params.theater);
    if (params.category) qs.set("category", params.category);
    if (params.q) qs.set("q", params.q);
    if (params.force) qs.set("force", "true");
    return request<NewsResponse>(`/api/sitroom/news?${qs.toString()}`);
  },

  getRssFeeds: () => request<RssFeedItem[]>("/api/sitroom/rss-feeds"),

  addRssFeed: (payload: { name: string; url: string; theater: string; category: string }) =>
    request<RssFeedItem>("/api/sitroom/rss-feeds", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  toggleRssFeed: (feedId: number, enabled: boolean) =>
    request<RssFeedItem>(`/api/sitroom/rss-feeds/${feedId}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),

  deleteRssFeed: (feedId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/sitroom/rss-feeds/${feedId}`, {
      method: "DELETE",
    }),
  exportRssOpml: async (): Promise<string> => {
    const resp = await request<{ xml?: string } | string>("/api/sitroom/rss-feeds/opml");
    if (typeof resp === "string") return resp;
    if (resp && typeof resp.xml === "string") return resp.xml;
    const raw = await fetch("/api/sitroom/rss-feeds/opml");
    if (!raw.ok) throw new Error(`OPML export failed (${raw.status})`);
    return raw.text();
  },
  importRssOpml: (opml_xml: string, default_theater = "global") =>
    request<{ added: number; skipped: number; rejected: number; errors: string[] }>(
      "/api/sitroom/rss-feeds/import-opml",
      { method: "POST", body: JSON.stringify({ opml_xml, default_theater }) }
    ),

  getYouTubeFeed: (theater = "all", force = false) =>
    request<YouTubeFeedResponse>(
      `/api/sitroom/youtube?theater=${encodeURIComponent(theater)}&force=${force}`
    ),

  addYouTubeChannel: (query: string, focus = "global") =>
    request<YouTubeChannelItem>("/api/sitroom/youtube/channels", {
      method: "POST",
      body: JSON.stringify({ query, focus }),
    }),

  deleteYouTubeChannel: (channelId: string) =>
    request<{ deleted: boolean; channel_id: string }>(
      `/api/sitroom/youtube/channels/${encodeURIComponent(channelId)}`,
      { method: "DELETE" }
    ),

  analyzeVideo: (payload: {
    url_or_id: string;
    title?: string;
    channel_name?: string;
    force?: boolean;
  }) =>
    request<VideoAnalysisResponse>("/api/sitroom/youtube/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getGlobalBrief: () =>
    request<GlobalBriefStatusResponse>("/api/sitroom/global-brief"),

  generateGlobalBrief: (force = false, localOnly = false) =>
    request<GlobalBriefResponse>(
      `/api/sitroom/global-brief?force=${force}&local_only=${localOnly}`,
      { method: "POST", timeoutMs: 180_000 }
    ),

  augmentGlobalBrief: (localOnly = false) =>
    request<GlobalBriefResponse>(
      `/api/sitroom/global-brief/update?local_only=${localOnly}`,
      { method: "POST", timeoutMs: 180_000 }
    ),

  getWatches: (force = false) =>
    request<WatchAlertsResponse>(`/api/sitroom/watches?force=${force}`),

  addWatchRule: (payload: { keyword: string; theater: string; min_severity: string }) =>
    request<WatchRuleItem>("/api/sitroom/watches", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  toggleWatchRule: (ruleId: number, enabled: boolean) =>
    request<WatchRuleItem>(`/api/sitroom/watches/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),

  deleteWatchRule: (ruleId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/sitroom/watches/${ruleId}`, {
      method: "DELETE",
    }),

  getLocalTriage: () =>
    request<LocalOsintTriageStatusResponse>("/api/sitroom/local-triage"),

  runLocalTriage: (force = true) =>
    request<LocalOsintTriageResponse>(`/api/sitroom/local-triage?force=${force}`, {
      method: "POST",
    }),

  getThreatCrossCheck: (theater = "global", force = false) =>
    request<ThreatCrossCheckResponse>(
      `/api/sitroom/threat-crosscheck?theater=${encodeURIComponent(theater)}&force=${force}`
    ),

  getThreatCrossCheckOverview: (force = false) =>
    request<ThreatCrossCheckOverviewResponse>(
      `/api/sitroom/threat-crosscheck/overview?force=${force}`
    ),

  getSymbolExposure: (symbol: string) =>
    request<SymbolGeoExposureResponse>(
      `/api/sitroom/exposure/${encodeURIComponent(symbol.trim().toUpperCase())}`
    ),

  getTravelAdvisory: (destination: string) =>
    request<TravelAdvisoryResponse>(
      `/api/sitroom/travel-advisory?destination=${encodeURIComponent(destination)}`
    ),

  getDomesticOverview: (window = "90d", force = false) =>
    request<DomesticOverviewResponse>(
      `/api/sitroom/domestic/overview?window=${encodeURIComponent(window)}&force=${force}`
    ),

  analyzeCivilDirective: (payload: {
    directive_id?: string;
    title: string;
    url?: string;
    source_tier?: string;
    summary?: string;
    force?: boolean;
  }) =>
    request<DirectiveDossierResponse>("/api/sitroom/domestic/directives/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAcledConfig: () => request<AcledConfigResponse>("/api/sitroom/domestic/acled-config"),

  getAcledStatus: () => request<AcledConfigResponse>("/api/sitroom/acled/status"),

  saveAcledConfig: (payload: {
    email?: string;
    password?: string;
    api_key?: string;
    regions?: string[];
    auto_sync_enabled?: boolean;
  }) =>
    request<AcledConfigResponse>("/api/sitroom/domestic/acled-config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  syncAcled: (regions?: string[]) =>
    request<AcledSyncResponse>("/api/sitroom/acled/sync", {
      method: "POST",
      body: JSON.stringify({ regions: regions ?? null }),
      timeoutMs: 180_000,
    }),

  uploadAcledFile: (file: File, datasetSlug = "manual_upload") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("dataset_slug", datasetSlug);
    return request<AcledUploadResponse>("/api/sitroom/acled/upload", {
      method: "POST",
      body: fd,
    });
  },

  getAcledMapPoints: (theater = "global", weeks = 4) =>
    request<AcledMapPointsResponse>(
      `/api/sitroom/acled/map-points?theater=${encodeURIComponent(theater)}&weeks=${weeks}`
    ),

  getLocalSafetyWatch: (force = false) =>
    request<LocalSafetyWatchResponse>(`/api/sitroom/domestic/local-watch?force=${force ? "true" : "false"}`),

  saveLocalSafetyWatchConfig: (payload: Omit<LocalSafetyWatchConfig, "updated_at">) =>
    request<LocalSafetyWatchResponse>("/api/sitroom/domestic/local-watch/config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMilAir: (theater = "global", force = false) =>
    request<MilAirResponse>(
      `/api/sitroom/telemetry/mil-air?theater=${encodeURIComponent(theater)}&force=${force}`
    ),

  getPhysicalHazards: (theater = "global", force = false) =>
    request<PhysicalHazardsResponse>(
      `/api/sitroom/telemetry/hazards?theater=${encodeURIComponent(theater)}&force=${force}`
    ),

  getInternetOutages: (theater = "global", force = false) =>
    request<InternetOutagesResponse>(
      `/api/sitroom/telemetry/outages?theater=${encodeURIComponent(theater)}&force=${force}`
    ),

  getFederalRegister: (force = false) =>
    request<FederalRegisterResponse>(`/api/sitroom/telemetry/federal-register?force=${force}`),

  getTelemetryPulse: (theater = "global", force = false) =>
    request<TelemetryPulseResponse>(
      `/api/sitroom/telemetry/pulse?theater=${encodeURIComponent(theater)}&force=${force}`
    ),

  getConvergence: (theater = "global") =>
    request<ConvergenceResponse>(
      `/api/sitroom/convergence?theater=${encodeURIComponent(theater)}`
    ),

  synthesizeCluster: (payload: ClusterBriefRequest) =>
    request<ClusterBriefResponse>("/api/sitroom/news/cluster-brief", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  listCases: (status?: string) =>
    request<CaseSummary[]>(
      `/api/sitroom/cases${status && status !== "all" ? `?status=${encodeURIComponent(status)}` : ""}`
    ),

  createCase: (payload: { title: string; theater?: string; summary?: string; notes?: string }) =>
    request<CaseSummary>("/api/sitroom/cases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCase: (caseId: number) =>
    request<CaseDetailResponse>(`/api/sitroom/cases/${caseId}`),

  updateCase: (
    caseId: number,
    payload: { title?: string; theater?: string; status?: string; summary?: string; notes?: string }
  ) =>
    request<CaseSummary>(`/api/sitroom/cases/${caseId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteCase: (caseId: number) =>
    request<{ deleted: number }>(`/api/sitroom/cases/${caseId}`, { method: "DELETE" }),

  addCaseItem: (
    caseId: number,
    payload: {
      item_type: string;
      title: string;
      subtitle?: string;
      url?: string;
      source?: string;
      theater?: string;
      severity?: string;
      occurred_at?: string;
      metadata?: Record<string, unknown>;
      analyst_note?: string;
    }
  ) =>
    request<CaseItemRecord>(`/api/sitroom/cases/${caseId}/items`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateCaseItem: (caseId: number, itemId: number, analyst_note: string) =>
    request<CaseItemRecord>(`/api/sitroom/cases/${caseId}/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify({ analyst_note }),
    }),

  deleteCaseItem: (caseId: number, itemId: number) =>
    request<{ deleted: number }>(`/api/sitroom/cases/${caseId}/items/${itemId}`, {
      method: "DELETE",
    }),

  synthesizeCase: (caseId: number, force = false) =>
    request<CaseAiBrief>(`/api/sitroom/cases/${caseId}/synthesize`, {
      method: "POST",
      body: JSON.stringify({ force }),
      timeoutMs: 180_000,
    }),
};

export function buildOsintLinks(lat: number, lng: number) {
  const lt = lat.toFixed(3);
  const ln = lng.toFixed(3);
  return {
    adsb: `https://globe.adsbexchange.com/?lat=${lt}&lon=${ln}&zoom=7`,
    ais: `https://www.marinetraffic.com/en/ais/home/centerx:${ln}/centery:${lt}/zoom:7`,
    firms: `https://firms.modaps.eosdis.nasa.gov/map/#d:24hrs;@${ln},${lt},7z`,
  };
}

export const THEATER_LABELS: Record<string, string> = {
  global: "Global Overview",
  iran_me: "Iran & Middle East",
  ukraine: "Ukraine & Black Sea",
  korea: "Korean Peninsula",
  indo_pacific: "Taiwan Strait & Indo-Pacific",
  africa_other: "Sudan, Red Sea & Sahel",
  americas_latam: "Americas & Caribbean",
  us_domestic: "US Domestic & Infrastructure",
};

export const CATEGORY_LABELS: Record<string, string> = {
  airstrike_missile: "Airstrikes & Missiles",
  ground_combat: "Ground Combat",
  naval_maritime: "Naval & Maritime",
  nuclear_wmd: "Nuclear / WMD",
  energy_infra: "Energy & Infra",
  diplomacy_sanctions: "Diplomacy & Sanctions",
  cyber_intel: "Cyber & Intel",
  general: "General Security",
};

export function alertBadgeStyle(level: string): string {
  switch (level.toUpperCase()) {
    case "CRITICAL":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    case "HIGH":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    case "ELEVATED":
      return "bg-sky-500/15 border-sky-500/35 text-sky-300";
    default:
      return "bg-slate-800/80 border-slate-700 text-slate-300";
  }
}

export function severityBadgeStyle(sev: string): string {
  switch (sev.toLowerCase()) {
    case "critical":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    case "high":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    case "elevated":
      return "bg-sky-500/15 border-sky-500/35 text-sky-300";
    default:
      return "bg-slate-800/80 border-slate-700 text-slate-300";
  }
}

export function statusDotClass(level: string): string {
  switch ((level || "").toUpperCase()) {
    case "CRITICAL":
      return "bg-rose-400";
    case "HIGH":
      return "bg-amber-400";
    case "ELEVATED":
      return "bg-sky-400";
    default:
      return "bg-slate-400";
  }
}

export function statusTextClass(level: string): string {
  switch ((level || "").toUpperCase()) {
    case "CRITICAL":
      return "text-rose-300";
    case "HIGH":
      return "text-amber-300";
    case "ELEVATED":
      return "text-sky-300";
    default:
      return "text-slate-400";
  }
}

export function crossCheckVerdictStyle(verdict: string): string {
  switch ((verdict || "").toUpperCase()) {
    case "CONFIRMED_HIGH":
      return "bg-rose-500/20 border-rose-500/50 text-rose-200";
    case "SILENT_BUILDUP":
      return "bg-amber-500/20 border-amber-500/50 text-amber-200";
    case "MEDIA_NOISE":
      return "bg-cyan-500/20 border-cyan-500/45 text-cyan-200";
    case "ALIGNED":
      return "bg-emerald-500/20 border-emerald-500/45 text-emerald-200";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

export function chatterVerdictStyle(verdict: string): string {
  switch ((verdict || "").toUpperCase()) {
    case "VERIFIED_ESCALATION":
      return "bg-rose-500/20 border-rose-500/50 text-rose-200";
    case "UNDER_REPORTED_LOCAL":
      return "bg-amber-500/20 border-amber-500/50 text-amber-200";
    case "ONLINE_HYPE":
      return "bg-cyan-500/20 border-cyan-500/45 text-cyan-200";
    case "CALM_BASELINE":
      return "bg-emerald-500/20 border-emerald-500/45 text-emerald-200";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

export function directiveTierStyle(tier: string): string {
  switch ((tier || "").toLowerCase()) {
    case "acute_order":
      return "bg-rose-500/20 border-rose-500/50 text-rose-200";
    case "elevated_advisory":
      return "bg-amber-500/20 border-amber-500/50 text-amber-200";
    default:
      return "bg-slate-800 border-slate-700 text-cyan-200";
  }
}

export function formatRelativeTime(iso?: string | null): string {
  if (!iso) return "Recent";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "Recent";
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const hrs = Math.round(diffMin / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.round(hrs / 24);
  return `${days}d ago`;
}

export function formatUsdCompact(val?: number | null): string {
  if (val == null || !Number.isFinite(val) || val <= 0) return "$0";
  if (val >= 1_000_000) return `$${(val / 1_000_000).toFixed(1)}M`;
  if (val >= 1_000) return `$${Math.round(val / 1_000)}K`;
  return `$${Math.round(val)}`;
}
