export interface StrategicSite {
  id: string;
  name: string;
  theater: string;
  lat: number;
  lng: number;
  site_type: "chokepoint" | "nuclear" | "frontline" | "base" | "capital" | string;
  summary: string;
  market_channels: string[];
}

export interface TacticalOverlay {
  id: string;
  name: string;
  theater: string;
  overlay_type: string;
  color: string;
  summary: string;
  points: [number, number][];
}

export interface ConflictEvent {
  id: string;
  title: string;
  summary?: string | null;
  theater: string;
  category: string;
  severity: "critical" | "high" | "elevated" | "moderate" | string;
  severity_score: number;
  lat: number;
  lng: number;
  location_name: string;
  source: string;
  source_type: string;
  url: string;
  published_at?: string | null;
  mention_count: number;
  related_links: { title: string; url: string }[];
}

export interface TheaterSummary {
  id: string;
  name: string;
  short_name: string;
  description: string;
  center_lat: number;
  center_lng: number;
  zoom: number;
  escalation_score: number;
  alert_level: "CRITICAL" | "HIGH" | "ELEVATED" | "WATCH" | string;
  events_24h: number;
  events_total: number;
  surge_pct_24h: number;
  avg_tone?: number | null;
  market_channels: string[];
  is_custom?: boolean;
}

export interface MapResponse {
  theater: string;
  window: string;
  center_lat: number;
  center_lng: number;
  zoom: number;
  events: ConflictEvent[];
  sites: StrategicSite[];
  overlays?: TacticalOverlay[];
  theaters: TheaterSummary[];
  gdelt_count: number;
  osint_count: number;
  degraded_sources: string[];
  updated_at: string;
}

export interface TimelinePoint {
  date: string;
  volume: number;
  avg_tone?: number | null;
}

export interface CategoryCount {
  category: string;
  count: number;
}

export interface SitRepResponse {
  theater: string;
  theater_name: string;
  headline: string;
  threat_level: string;
  escalation_trajectory: string;
  executive_summary: string;
  key_developments: string[];
  watchouts_72h: string[];
  market_implications: string[];
  confidence_note: string;
  model: string;
  generated_at: string;
  cached: boolean;
}

export interface SitRoomArticle {
  id: string;
  title: string;
  link: string;
  summary?: string | null;
  published_at?: string | null;
  publisher: string;
  feed_id?: number | null;
  theater: string;
  category: string;
  severity: string;
  severity_score: number;
  location_name?: string | null;
  lat?: number | null;
  lng?: number | null;
}

export interface PredictionMarketItem {
  id: string;
  event_id: string;
  slug: string;
  title: string;
  question: string;
  outcome_label?: string | null;
  theater: string;
  yes_prob: number;
  change_24h_pts?: number | null;
  volume_24h: number;
  total_volume: number;
  liquidity: number;
  end_date?: string | null;
  url: string;
  source: string;
}

export interface PredictionMarketsResponse {
  markets: PredictionMarketItem[];
  movers: PredictionMarketItem[];
  total: number;
  degraded: boolean;
  updated_at: string;
}

export interface TheaterDetailResponse {
  summary: TheaterSummary;
  timeline: TimelinePoint[];
  timeline_source?: "gdelt" | "local_history" | "rss_fallback" | string;
  category_breakdown: CategoryCount[];
  sites: StrategicSite[];
  events: ConflictEvent[];
  articles: SitRoomArticle[];
  prediction_markets?: PredictionMarketItem[];
  sitrep?: SitRepResponse | null;
  has_gemini_key: boolean;
  updated_at: string;
}

export interface FlashpointAlert {
  theater: string;
  name: string;
  short_name: string;
  escalation_score: number;
  alert_level: string;
  surge_pct_24h: number;
  events_24h: number;
  prior_daily_avg: number;
  avg_tone?: number | null;
  center_lat: number;
  center_lng: number;
  zoom: number;
  market_channels: string[];
  top_headlines: string[];
  is_custom?: boolean;
}

export interface CustomTheaterItem {
  id: string;
  name: string;
  short_name: string;
  description: string;
  center_lat: number;
  center_lng: number;
  zoom: number;
  gdelt_query: string;
  keywords: string[];
  market_channels: string[];
  is_custom: boolean;
  created_at: string;
}

export interface EmergingTheaterCandidate {
  suggested_id: string;
  name: string;
  short_name: string;
  description: string;
  center_lat: number;
  center_lng: number;
  keywords: string[];
  gdelt_query: string;
  severity: string;
  source_count: number;
  rationale: string;
}

export interface FlashpointsResponse {
  alerts: FlashpointAlert[];
  updated_at: string;
}

export interface MarketProxyQuote {
  symbol: string;
  name: string;
  group: string;
  theaters: string[];
  price?: number | null;
  change_pct?: number | null;
}

export interface PortfolioExposureItem {
  symbol: string;
  name: string;
  shares: number;
  price?: number | null;
  market_value?: number | null;
  unrealized_pnl_pct?: number | null;
  channel: string;
  sensitivity: string;
  theaters: string[];
}

export interface MarketImpactResponse {
  proxies: MarketProxyQuote[];
  portfolio_exposures: PortfolioExposureItem[];
  portfolio_total_exposed_value: number;
  updated_at: string;
}

export interface RssFeedItem {
  id: number;
  name: string;
  url: string;
  theater: string;
  category: string;
  enabled: boolean;
  created_at: string;
  last_status?: "ok" | "error" | string | null;
  last_item_count?: number | null;
  last_error?: string | null;
  last_checked_at?: string | null;
}

export interface SitRoomRefreshStatus {
  running: boolean;
  stage: "idle" | "rss" | "market" | "gdelt" | "done" | "error" | string;
  mode: "fast" | "full" | string;
  started_at?: string | null;
  finished_at?: string | null;
  last_rss_at?: string | null;
  last_market_at?: string | null;
  last_polymarket_at?: string | null;
  last_gdelt_at?: string | null;
  feeds_total: number;
  feeds_ok: number;
  feeds_failed: number;
  articles_count: number;
  polymarket_count?: number;
  gdelt_timelines_warmed: number;
  gdelt_geo_count: number;
  error?: string | null;
  revision: number;
}

export interface NewsResponse {
  articles: SitRoomArticle[];
  feeds: RssFeedItem[];
  total: number;
  updated_at: string;
}

export interface YouTubeChannelItem {
  id: number;
  channel_id: string;
  name: string;
  handle: string;
  focus: string;
  enabled: boolean;
  created_at: string;
}

export interface VideoAnalysisResponse {
  video_id: string;
  title: string;
  channel_name: string;
  video_url: string;
  executive_summary: string;
  theaters_covered: string[];
  key_takeaways: string[];
  escalation_signals: string[];
  market_angles: string[];
  model: string;
  analyzed_at: string;
  cached: boolean;
}

export interface SitRoomVideo {
  video_id: string;
  title: string;
  channel_id: string;
  channel_name: string;
  video_url: string;
  thumbnail_url?: string | null;
  published_at?: string | null;
  theater: string;
  analyzed: boolean;
  analysis?: VideoAnalysisResponse | null;
}

export interface YouTubeFeedResponse {
  videos: SitRoomVideo[];
  channels: YouTubeChannelItem[];
  has_gemini_key: boolean;
  updated_at: string;
}

export interface GlobalBriefTheaterItem {
  theater: string;
  status: string;
  summary: string;
}

export interface GlobalBriefResponse {
  headline: string;
  overall_posture: string;
  executive_summary: string;
  theater_bullets: GlobalBriefTheaterItem[];
  top_escalation_risks: string[];
  portfolio_action_notes: string[];
  watch_next_24h: string[];
  confidence_note: string;
  model: string;
  generated_at: string;
  cached: boolean;
}

export interface GlobalBriefStatusResponse {
  brief?: GlobalBriefResponse | null;
  has_gemini_key: boolean;
}

export interface WatchRuleItem {
  id: number;
  keyword: string;
  theater: string;
  min_severity: string;
  enabled: boolean;
  created_at: string;
}

export interface WatchMatchItem {
  rule_id: number;
  keyword: string;
  article_id: string;
  title: string;
  link: string;
  publisher: string;
  theater: string;
  severity: string;
  location_name?: string | null;
  published_at?: string | null;
}

export interface WatchAlertsResponse {
  rules: WatchRuleItem[];
  matches: WatchMatchItem[];
  total_matches: number;
}

export interface LocalOsintCluster {
  headline: string;
  theater: string;
  severity: string;
  escalation_score: number;
  actors: string[];
  locations: string[];
  source_count: number;
  summary: string;
}

export interface LocalWatchTriageItem {
  rule_keyword: string;
  urgency: string;
  rationale: string;
}

export interface LocalOsintTriageResponse {
  clusters: LocalOsintCluster[];
  watch_triage: LocalWatchTriageItem[];
  emerging_theaters?: EmergingTheaterCandidate[];
  total_articles_scanned: number;
  deduped_count: number;
  model_used: string;
  generated_at: string;
  cached: boolean;
}

export interface LocalOsintTriageStatusResponse {
  triage?: LocalOsintTriageResponse | null;
}
