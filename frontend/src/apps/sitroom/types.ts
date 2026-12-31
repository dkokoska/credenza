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
  location_precision?: "exact" | "country" | "region_approx" | null;
  source: string;
  source_type: string;
  url: string;
  published_at?: string | null;
  mention_count: number;
  related_links: { title: string; url: string }[];
}

export interface AlertScoreComponent {
  label: string;
  points: number;
  detail?: string;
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
  score_breakdown?: AlertScoreComponent[];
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
  location_precision?: "exact" | "country" | "region_approx" | null;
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
  exposed_holdings?: PortfolioExposureItem[];
  alpha_locked?: boolean;
  wire_syntheses?: ClusterBriefResponse[];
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
  score_breakdown?: AlertScoreComponent[];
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
  alpha_locked?: boolean;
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
  cluster_briefs?: Record<string, ClusterBriefResponse>;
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

export interface GlobalBriefUpdate {
  id: string;
  generated_at: string;
  headline: string;
  overall_posture: string;
  posture_shifted: boolean;
  previous_posture?: string | null;
  what_changed: string[];
  action_watch: string[];
  deltas_vs_baseline?: {
    theater_score_deltas?: Record<string, number>;
    biggest_mover?: { theater: string; delta: number } | null;
    proxy_deltas_pp?: Record<string, number>;
  } | null;
  model: string;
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
  baseline_snapshot?: Record<string, unknown> | null;
  updates?: GlobalBriefUpdate[];
  current_headline?: string | null;
  current_posture?: string | null;
  last_updated_at?: string | null;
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

export interface ThreatCrossCheckPillar {
  key: "media" | "polymarket" | "markets" | "external" | string;
  label: string;
  score?: number | null;
  available: boolean;
  level: string;
  detail: string;
}

export interface ThreatExternalSourceItem {
  id: string;
  name: string;
  available: boolean;
  score?: number | null;
  badge: string;
  summary: string;
  url: string;
}

export interface ThreatCrossCheckResponse {
  theater: string;
  theater_name: string;
  media_score: number;
  media_level: string;
  external_consensus_score?: number | null;
  calibrated_score: number;
  calibrated_level: string;
  spread?: number | null;
  verdict: "CONFIRMED_HIGH" | "SILENT_BUILDUP" | "MEDIA_NOISE" | "ALIGNED" | "UNVERIFIED" | string;
  verdict_label: string;
  verdict_summary: string;
  pillars: ThreatCrossCheckPillar[];
  external_sources: ThreatExternalSourceItem[];
  degraded_sources: string[];
  updated_at: string;
}

export interface TheaterCrossCheckCompact {
  theater: string;
  media_score: number;
  external_consensus_score?: number | null;
  calibrated_score: number;
  calibrated_level: string;
  spread?: number | null;
  verdict: string;
  verdict_label: string;
}

export interface ThreatCrossCheckOverviewResponse {
  global_check: ThreatCrossCheckResponse;
  theaters: TheaterCrossCheckCompact[];
  updated_at: string;
}

export interface SymbolExposureTheater {
  id: string;
  name: string;
  escalation_score: number;
  alert_level: string;
  calibrated_score?: number | null;
  verdict?: string | null;
  verdict_label?: string | null;
}

export interface SymbolGeoExposureResponse {
  symbol: string;
  exposed: boolean;
  channel?: string | null;
  sensitivity?: string | null;
  theaters: SymbolExposureTheater[];
  highest_theater?: string | null;
  highest_score: number;
  highest_level: string;
  verdict?: string | null;
  verdict_label?: string | null;
  summary?: string | null;
}

export interface TravelAdvisoryGdacsItem {
  title: string;
  url: string;
  country: string;
  alert_level: string;
  published_at: string;
}

export interface TravelAdvisoryResponse {
  destination: string;
  matched: boolean;
  country?: string | null;
  advisory_level?: number | null;
  advisory_title?: string | null;
  advisory_url?: string | null;
  gdacs_alerts: TravelAdvisoryGdacsItem[];
  theater_id?: string | null;
  severity: "critical" | "high" | "elevated" | "normal" | string;
}

export interface DomesticEventItem {
  id: string;
  title: string;
  category:
    | "peaceful_protest"
    | "protest_intervention"
    | "violent_unrest"
    | "fema_declaration"
    | "cyber_infra"
    | string;
  severity: string;
  severity_score: number;
  lat: number;
  lng: number;
  city: string;
  state: string;
  actors: string[];
  source: string;
  url: string;
  published_at?: string | null;
  summary: string;
  peaceful?: boolean | null;
}

export interface DomesticCityStat {
  city: string;
  state: string;
  total: number;
  peaceful: number;
  intervention: number;
  violent: number;
  lat: number;
  lng: number;
}

export interface DomesticActorStat {
  actor: string;
  count: number;
  violent_count: number;
  sources: string[];
}

export interface DomesticDailyPoint {
  date: string;
  verified_events: number;
  violent_events: number;
  baseline_avg: number;
  chatter_volume: number;
}

export interface DomesticFemaDeclaration {
  disaster_number: string;
  state: string;
  declaration_type: string;
  incident_type: string;
  title: string;
  designated_area: string;
  declared_at: string;
  url: string;
}

export interface DomesticGroundTruthPayload {
  ground_truth_index: number;
  alert_level?: "CRITICAL" | "HIGH" | "ELEVATED" | "WATCH" | string;
  score_breakdown?: AlertScoreComponent[];
  wire_syntheses?: ClusterBriefResponse[];
  infra_emergency_count?: number;
  events_7d: number;
  events_30d: number;
  baseline_weekly_avg_90d: number;
  vs_baseline_pct: number;
  peaceful_count: number;
  intervention_count: number;
  violent_count: number;
  peaceful_pct: number;
  top_cities: DomesticCityStat[];
  top_actors: DomesticActorStat[];
  daily_series: DomesticDailyPoint[];
  fema_summary: {
    count_30d?: number;
    count_90d?: number;
    monthly_avg_90d?: number;
    recent?: DomesticFemaDeclaration[];
  };
  ntas_status: {
    status?: "quiet" | "elevated" | "imminent" | string;
    active_count?: number;
    level?: string;
    headline?: string;
    url?: string;
  };
  cisa_ics_summary: {
    count_14d?: number;
    grid_energy_14d?: number;
    recent?: { title: string; url: string; published_at: string; is_infra: boolean; summary: string }[];
  };
  acled_configured: boolean;
  sources_status: Record<string, string>;
  space_weather?: SpaceWeatherStatus | null;
  events: DomesticEventItem[];
  updated_at: string;
}

export interface CivilDirectiveItem {
  id: string;
  title: string;
  agency_or_source: string;
  source_tier: "primary_agency" | "media_echo" | string;
  tier: "standing_policy" | "elevated_advisory" | "acute_order" | string;
  threat_vector: string;
  published_at?: string | null;
  url: string;
  summary: string;
  is_recycled_guidance: boolean;
  provenance_note: string;
}

export interface DirectiveDossierResponse {
  directive_key: string;
  title: string;
  tier: string;
  source_tier: string;
  origin_and_provenance: string;
  why_now: string;
  threat_vector_and_actors: string;
  severity_vs_baseline: string;
  what_to_expect: string;
  primary_links: { title: string; url: string; agency: string }[];
  confidence_note: string;
  model: string;
  generated_at: string;
  cached: boolean;
}

export interface ChatterPostItem {
  id: string;
  platform: string;
  board_or_handle: string;
  title_or_text: string;
  url: string;
  published_at?: string | null;
  engagement: number;
  topic_key: string;
}

export interface ChatterTopicItem {
  topic: string;
  post_count: number;
  corroborated: boolean;
  corroboration_note: string;
}

export interface ChatterVsRealityPayload {
  chatter_index: number;
  verdict: "ONLINE_HYPE" | "UNDER_REPORTED_LOCAL" | "VERIFIED_ESCALATION" | "CALM_BASELINE" | string;
  verdict_label: string;
  verdict_summary: string;
  quarantined: boolean;
  top_chatter_topics: ChatterTopicItem[];
  posts: ChatterPostItem[];
  polymarket_markets: PredictionMarketItem[];
  sources_status: Record<string, string>;
  updated_at: string;
}

export interface DomesticOverviewResponse {
  ground_truth: DomesticGroundTruthPayload;
  directives: CivilDirectiveItem[];
  chatter: ChatterVsRealityPayload;
  updated_at: string;
  stale_refreshing?: boolean;
}

export interface LocalAuthorityLink {
  title: string;
  url: string;
}

export interface LocalSafetyWatchConfig {
  state_code: string;
  locations: string[];
  authority_links: LocalAuthorityLink[];
  updated_at?: string | null;
}

export interface LocalNwsAlertItem {
  id: string;
  event: string;
  category: "civil_emergency" | "weather" | string;
  severity: string;
  urgency: string;
  headline: string;
  area_desc: string;
  sent_at: string;
  expires_at: string;
  url: string;
}

export interface LocalBreakingItem {
  id: string;
  title: string;
  source: string;
  matched_location: string;
  category: "public_safety" | "weather" | "infrastructure" | string;
  severity: "critical" | "high" | "elevated" | string;
  published_at: string;
  url: string;
  summary: string;
}

export interface LocalSafetyWatchResponse {
  config: LocalSafetyWatchConfig;
  nws_alerts: LocalNwsAlertItem[];
  breaking_items: LocalBreakingItem[];
  authority_links: LocalAuthorityLink[];
  active_critical_count: number;
  sources_status: Record<string, string>;
  updated_at: string;
  stale_refreshing?: boolean;
}

export interface AcledRegionInfo {
  slug: string;
  label: string;
  url: string;
  default_theater: string;
}

export interface AcledConfigResponse {
  configured: boolean;
  auth_mode: "none" | "myacled_web" | "legacy_api" | string;
  email_masked: string;
  has_password: boolean;
  has_api_key: boolean;
  regions: string[];
  auto_sync_enabled: boolean;
  row_count: number;
  latest_week?: string | null;
  region_counts: Record<string, number>;
  last_sync_at?: string | null;
  last_sync_status?: string | null;
  last_sync_message?: string | null;
  cooldown_until?: string | null;
  available_regions: AcledRegionInfo[];
  updated_at?: string | null;
}

export interface AcledRegionSyncResult {
  slug: string;
  label: string;
  status: string;
  imported_rows: number;
  latest_week?: string | null;
  message: string;
}

export interface AcledSyncResponse {
  status: string;
  message: string;
  imported_rows: number;
  latest_week?: string | null;
  cooldown_until?: string | null;
  regions: AcledRegionSyncResult[];
}

export interface AcledUploadResponse {
  imported_rows: number;
  weeks_covered: number;
  latest_week?: string | null;
  countries_count: number;
  filename: string;
  dataset_slug: string;
}

export interface AcledMapPoint {
  id: string;
  country: string;
  admin1: string;
  theater: string;
  lat: number;
  lng: number;
  events: number;
  fatalities: number;
  violent_events: number;
  demonstration_events: number;
  max_population_exposure: number;
  top_event_type: string;
  latest_week: string;
  weeks_covered: number;
  trend_pct?: number | null;
}

export interface AcledMapPointsResponse {
  theater: string;
  weeks: number;
  latest_week?: string | null;
  total_events: number;
  total_fatalities: number;
  points: AcledMapPoint[];
}

export interface MilAirAircraft {
  hex: string;
  callsign: string;
  reg: string;
  aircraft_type: string;
  role: "tanker" | "recon" | "airlift" | "fighter" | "heli" | "patrol" | "other" | string;
  lat: number;
  lon: number;
  alt_ft?: number | null;
  speed_kt?: number | null;
  heading?: number | null;
  squawk: string;
  on_ground: boolean;
  theater: string;
  nac_p?: number | null;
  nic?: number | null;
  sil?: number | null;
  adsb_type?: string;
  gps_degraded?: boolean;
}

export interface GpsJammingZone {
  zone_id: string;
  lat: number;
  lon: number;
  radius_km: number;
  degraded_count: number;
  total_count: number;
  degraded_pct: number;
  severity: "high" | "elevated" | string;
  theater: string;
  sample_callsigns: string[];
}

export interface MilAirResponse {
  aircraft: MilAirAircraft[];
  total: number;
  by_theater: Record<string, number>;
  by_role: Record<string, number>;
  gps_jamming_zones?: GpsJammingZone[];
  gps_degraded_count?: number;
  degraded: boolean;
  rate_limited: boolean;
  updated_at: string;
}

export interface SpaceWeatherAlertItem {
  product_id: string;
  issued_at: string;
  headline: string;
  summary: string;
}

export interface SpaceWeatherStatus {
  kp_index?: number | null;
  kp_max_24h?: number | null;
  kp_time?: string | null;
  storm_scale: string;
  storm_label: string;
  alerts: SpaceWeatherAlertItem[];
  updated_at?: string | null;
}

export interface PhysicalHazardItem {
  id: string;
  kind: "earthquake" | "wildfire" | "volcano" | "storm" | "hazard" | string;
  title: string;
  category: string;
  severity: string;
  magnitude?: number | null;
  depth_km?: number | null;
  lat: number;
  lon: number;
  tsunami: boolean;
  fab_zone_risk: boolean;
  fab_zone_name?: string | null;
  theater: string;
  occurred_at: string;
  url: string;
}

export interface PhysicalHazardsResponse {
  hazards: PhysicalHazardItem[];
  total: number;
  earthquake_count: number;
  eonet_count: number;
  fab_zone_alerts: PhysicalHazardItem[];
  space_weather?: SpaceWeatherStatus | null;
  degraded: boolean;
  updated_at: string;
}

export interface InternetOutageAlert {
  id: string;
  country_code: string;
  country_name: string;
  theater: string;
  datasource: string;
  level: "critical" | "warning" | string;
  condition: string;
  value?: number | null;
  history_value?: number | null;
  detected_at: string;
  url: string;
}

export interface InternetOutagesResponse {
  alerts: InternetOutageAlert[];
  total_active: number;
  by_theater: Record<string, number>;
  degraded: boolean;
  updated_at: string;
}

export interface FederalRegisterDoc {
  document_number: string;
  title: string;
  doc_type: string;
  category: "executive_order" | "ofac_sanctions" | "bis_export_control" | string;
  agencies: string[];
  abstract: string;
  publication_date: string;
  url: string;
}

export interface FederalRegisterResponse {
  documents: FederalRegisterDoc[];
  total: number;
  degraded: boolean;
  updated_at: string;
}

export interface TelemetryPulseResponse {
  hazards: PhysicalHazardItem[];
  fab_zone_alerts: PhysicalHazardItem[];
  space_weather?: SpaceWeatherStatus | null;
  outages: InternetOutageAlert[];
  federal_register: FederalRegisterDoc[];
  mil_air_total?: number | null;
  mil_air_by_theater: Record<string, number>;
  updated_at: string;
}

export interface ConvergenceSignal {
  stream: string;
  label: string;
  current: number;
  baseline_mean: number;
  baseline_samples: number;
  z_score?: number | null;
  is_cold_start: boolean;
  detail: string;
}

export interface ConvergenceAlert {
  theater: string;
  theater_name: string;
  level: "CRITICAL" | "HIGH" | "ELEVATED" | string;
  stream_count: number;
  score: number;
  headline: string;
  signals: ConvergenceSignal[];
  detected_at: string;
}

export interface ConvergenceResponse {
  alerts: ConvergenceAlert[];
  baselines_tracked: number;
  streams_evaluated: number;
  updated_at: string;
}

export interface ClusterBriefArticleInput {
  title: string;
  publisher?: string;
  summary?: string;
  published_at?: string;
  url?: string;
  severity?: string;
}

export interface ClusterBriefRequest {
  cluster_key?: string;
  theater: string;
  articles: ClusterBriefArticleInput[];
  force?: boolean;
}

export interface ClusterBriefResponse {
  cluster_key: string;
  headline: string;
  corroboration_grade: "HIGH" | "MODERATE" | "LOW" | string;
  source_count: number;
  what_happened: string;
  confirmed_points: string[];
  disputed_or_unclear: string[];
  market_angle: string;
  theater?: string;
  category?: string;
  severity?: string;
  affected_states?: string[];
  infra_emergency?: boolean;
  local_state_match?: boolean;
  auto_synthesized?: boolean;
  lead_url?: string;
  lead_published_at?: string;
  publishers?: string[];
  model_used: string;
  cached: boolean;
  generated_at: string;
}

export interface CaseItemRecord {
  id: number;
  case_id: number;
  item_type: string;
  title: string;
  subtitle: string;
  url: string;
  source: string;
  theater: string;
  severity: string;
  occurred_at: string;
  metadata: Record<string, unknown>;
  analyst_note: string;
  created_at: string;
}

export interface CaseSummary {
  id: number;
  title: string;
  theater: string;
  status: "active" | "monitoring" | "closed" | string;
  summary: string;
  notes: string;
  item_count: number;
  has_ai_brief: boolean;
  ai_model: string;
  ai_generated_at: string;
  latest_item_at: string;
  created_at: string;
  updated_at: string;
}

export interface CaseAiBrief {
  executive_assessment: string;
  key_findings: string[];
  corroboration_gaps: string[];
  timeline: string[];
  market_implications: string[];
  next_questions: string[];
  model_used: string;
  generated_at: string;
  cached: boolean;
}

export interface CaseDetailResponse {
  case: CaseSummary;
  items: CaseItemRecord[];
  ai_brief?: CaseAiBrief | null;
}
