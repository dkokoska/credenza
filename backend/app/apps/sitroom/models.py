from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class StrategicSite(BaseModel):
    id: str
    name: str
    theater: str
    lat: float
    lng: float
    site_type: str
    summary: str
    market_channels: List[str] = Field(default_factory=list)


class TacticalOverlay(BaseModel):
    id: str
    name: str
    theater: str
    overlay_type: str
    color: str
    summary: str
    points: List[List[float]] = Field(default_factory=list)


class ConflictEvent(BaseModel):
    id: str
    title: str
    summary: Optional[str] = None
    theater: str
    category: str
    severity: str
    severity_score: int
    lat: float
    lng: float
    location_name: str
    location_precision: Optional[str] = None
    source: str
    source_type: str
    url: str
    published_at: Optional[str] = None
    mention_count: int = 1
    related_links: List[dict] = Field(default_factory=list)


class AlertScoreComponent(BaseModel):
    label: str
    points: float
    detail: str = ""


class TheaterSummary(BaseModel):
    id: str
    name: str
    short_name: str
    description: str
    center_lat: float
    center_lng: float
    zoom: int
    escalation_score: int
    alert_level: str
    events_24h: int
    events_total: int
    surge_pct_24h: float
    avg_tone: Optional[float] = None
    market_channels: List[str] = Field(default_factory=list)
    is_custom: bool = False
    score_breakdown: List[AlertScoreComponent] = Field(default_factory=list)


class MapResponse(BaseModel):
    theater: str
    window: str
    center_lat: float
    center_lng: float
    zoom: int
    events: List[ConflictEvent]
    sites: List[StrategicSite]
    overlays: List[TacticalOverlay] = Field(default_factory=list)
    theaters: List[TheaterSummary]
    gdelt_count: int
    osint_count: int
    degraded_sources: List[str] = Field(default_factory=list)
    updated_at: str


class TimelinePoint(BaseModel):
    date: str
    volume: int
    avg_tone: Optional[float] = None


class CategoryCount(BaseModel):
    category: str
    count: int


class SitRepResponse(BaseModel):
    theater: str
    theater_name: str
    headline: str
    threat_level: str
    escalation_trajectory: str
    executive_summary: str
    key_developments: List[str] = Field(default_factory=list)
    watchouts_72h: List[str] = Field(default_factory=list)
    market_implications: List[str] = Field(default_factory=list)
    confidence_note: str = ""
    model: str = ""
    generated_at: str
    cached: bool = False


class SitRoomArticle(BaseModel):
    id: str
    title: str
    link: str
    summary: Optional[str] = None
    published_at: Optional[str] = None
    publisher: str
    feed_id: Optional[int] = None
    theater: str
    category: str
    severity: str
    severity_score: int
    location_name: Optional[str] = None
    location_precision: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None


class PredictionMarketItem(BaseModel):
    id: str
    event_id: str
    slug: str
    title: str
    question: str
    outcome_label: Optional[str] = None
    theater: str
    yes_prob: float
    change_24h_pts: Optional[float] = None
    volume_24h: float = 0.0
    total_volume: float = 0.0
    liquidity: float = 0.0
    end_date: Optional[str] = None
    url: str
    source: str = "Polymarket"


class PredictionMarketsResponse(BaseModel):
    markets: List[PredictionMarketItem]
    movers: List[PredictionMarketItem]
    total: int
    degraded: bool = False
    updated_at: str


class PortfolioExposureItem(BaseModel):
    symbol: str
    name: str
    shares: float
    price: Optional[float] = None
    market_value: Optional[float] = None
    unrealized_pnl_pct: Optional[float] = None
    channel: str
    sensitivity: str
    theaters: List[str] = Field(default_factory=list)


class TheaterDetailResponse(BaseModel):
    summary: TheaterSummary
    timeline: List[TimelinePoint]
    timeline_source: str = "gdelt"
    category_breakdown: List[CategoryCount]
    sites: List[StrategicSite]
    events: List[ConflictEvent]
    articles: List[SitRoomArticle]
    prediction_markets: List[PredictionMarketItem] = Field(default_factory=list)
    sitrep: Optional[SitRepResponse] = None
    has_gemini_key: bool = False
    exposed_holdings: List[PortfolioExposureItem] = Field(default_factory=list)
    alpha_locked: bool = False
    wire_syntheses: List["ClusterBriefResponse"] = Field(default_factory=list)
    updated_at: str


class FlashpointAlert(BaseModel):
    theater: str
    name: str
    short_name: str
    escalation_score: int
    alert_level: str
    surge_pct_24h: float
    events_24h: int
    prior_daily_avg: float
    avg_tone: Optional[float] = None
    center_lat: float
    center_lng: float
    zoom: int
    market_channels: List[str] = Field(default_factory=list)
    top_headlines: List[str] = Field(default_factory=list)
    is_custom: bool = False
    score_breakdown: List[AlertScoreComponent] = Field(default_factory=list)


class CustomTheaterCreate(BaseModel):
    name: str
    short_name: str = ""
    description: str = ""
    center_lat: float = 20.0
    center_lng: float = 0.0
    zoom: int = 5
    keywords: List[str] = Field(default_factory=list)
    gdelt_query: str = ""
    market_channels: List[str] = Field(default_factory=list)
    theater_id: Optional[str] = None


class CustomTheaterItem(BaseModel):
    id: str
    name: str
    short_name: str
    description: str = ""
    center_lat: float
    center_lng: float
    zoom: int
    gdelt_query: str
    keywords: List[str] = Field(default_factory=list)
    market_channels: List[str] = Field(default_factory=list)
    is_custom: bool = True
    created_at: str = ""


class EmergingTheaterCandidate(BaseModel):
    suggested_id: str
    name: str
    short_name: str
    description: str = ""
    center_lat: float
    center_lng: float
    keywords: List[str] = Field(default_factory=list)
    gdelt_query: str = ""
    severity: str = "elevated"
    source_count: int = 1
    rationale: str = ""


class FlashpointsResponse(BaseModel):
    alerts: List[FlashpointAlert]
    updated_at: str


class MarketProxyQuote(BaseModel):
    symbol: str
    name: str
    group: str
    theaters: List[str] = Field(default_factory=list)
    price: Optional[float] = None
    change_pct: Optional[float] = None


class MarketImpactResponse(BaseModel):
    proxies: List[MarketProxyQuote]
    portfolio_exposures: List[PortfolioExposureItem]
    portfolio_total_exposed_value: float
    alpha_locked: bool = False
    updated_at: str


class RssFeedItem(BaseModel):
    id: int
    name: str
    url: str
    theater: str
    category: str
    enabled: bool
    created_at: str
    last_status: Optional[str] = None
    last_item_count: Optional[int] = None
    last_error: Optional[str] = None
    last_checked_at: Optional[str] = None


class RssFeedCreate(BaseModel):
    name: str
    url: str
    theater: str = "global"
    category: str = "wire"


class RssFeedToggle(BaseModel):
    enabled: bool


class NewsResponse(BaseModel):
    articles: List[SitRoomArticle]
    feeds: List[RssFeedItem]
    total: int
    cluster_briefs: Dict[str, "ClusterBriefResponse"] = Field(default_factory=dict)
    updated_at: str


class YouTubeChannelItem(BaseModel):
    id: int
    channel_id: str
    name: str
    handle: str
    focus: str
    enabled: bool
    created_at: str


class YouTubeChannelCreate(BaseModel):
    query: str
    focus: str = "global"


class VideoAnalysisResponse(BaseModel):
    video_id: str
    title: str
    channel_name: str
    video_url: str
    executive_summary: str
    theaters_covered: List[str] = Field(default_factory=list)
    key_takeaways: List[str] = Field(default_factory=list)
    escalation_signals: List[str] = Field(default_factory=list)
    market_angles: List[str] = Field(default_factory=list)
    model: str = ""
    analyzed_at: str
    cached: bool = False


class SitRoomVideo(BaseModel):
    video_id: str
    title: str
    channel_id: str
    channel_name: str
    video_url: str
    thumbnail_url: Optional[str] = None
    published_at: Optional[str] = None
    theater: str
    analyzed: bool = False
    analysis: Optional[VideoAnalysisResponse] = None


class VideoAnalyzeRequest(BaseModel):
    url_or_id: str
    title: Optional[str] = None
    channel_name: Optional[str] = None
    force: bool = False


class YouTubeFeedResponse(BaseModel):
    videos: List[SitRoomVideo]
    channels: List[YouTubeChannelItem]
    has_gemini_key: bool = False
    updated_at: str


class GlobalBriefTheaterItem(BaseModel):
    theater: str
    status: str
    summary: str


class GlobalBriefUpdate(BaseModel):
    id: str
    generated_at: str
    headline: str
    overall_posture: str = "ELEVATED"
    posture_shifted: bool = False
    previous_posture: Optional[str] = None
    what_changed: List[str] = Field(default_factory=list)
    action_watch: List[str] = Field(default_factory=list)
    deltas_vs_baseline: Optional[Dict[str, Any]] = None
    model: str = ""


class GlobalBriefResponse(BaseModel):
    headline: str
    overall_posture: str
    executive_summary: str
    theater_bullets: List[GlobalBriefTheaterItem] = Field(default_factory=list)
    top_escalation_risks: List[str] = Field(default_factory=list)
    portfolio_action_notes: List[str] = Field(default_factory=list)
    watch_next_24h: List[str] = Field(default_factory=list)
    confidence_note: str = ""
    model: str = ""
    generated_at: str
    cached: bool = False
    baseline_snapshot: Optional[Dict[str, Any]] = None
    updates: List[GlobalBriefUpdate] = Field(default_factory=list)
    current_headline: Optional[str] = None
    current_posture: Optional[str] = None
    last_updated_at: Optional[str] = None


class GlobalBriefStatusResponse(BaseModel):
    brief: Optional[GlobalBriefResponse] = None
    has_gemini_key: bool = False


class WatchRuleItem(BaseModel):
    id: int
    keyword: str
    theater: str
    min_severity: str
    enabled: bool
    created_at: str


class WatchRuleCreate(BaseModel):
    keyword: str
    theater: str = "all"
    min_severity: str = "high"


class WatchRuleToggle(BaseModel):
    enabled: bool


class WatchMatchItem(BaseModel):
    rule_id: int
    keyword: str
    article_id: str
    title: str
    link: str
    publisher: str
    theater: str
    severity: str
    location_name: Optional[str] = None
    published_at: Optional[str] = None


class WatchAlertsResponse(BaseModel):
    rules: List[WatchRuleItem]
    matches: List[WatchMatchItem]
    total_matches: int


class SitRoomRefreshStatusResponse(BaseModel):
    running: bool
    stage: str = "idle"
    mode: str = "fast"
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    last_rss_at: Optional[str] = None
    last_market_at: Optional[str] = None
    last_polymarket_at: Optional[str] = None
    last_gdelt_at: Optional[str] = None
    feeds_total: int = 0
    feeds_ok: int = 0
    feeds_failed: int = 0
    articles_count: int = 0
    polymarket_count: int = 0
    gdelt_timelines_warmed: int = 0
    gdelt_geo_count: int = 0
    error: Optional[str] = None
    revision: int = 0


class LocalOsintCluster(BaseModel):
    headline: str
    theater: str = "global"
    severity: str = "elevated"
    escalation_score: int = 50
    actors: List[str] = Field(default_factory=list)
    locations: List[str] = Field(default_factory=list)
    source_count: int = 1
    summary: str = ""


class LocalWatchTriageItem(BaseModel):
    rule_keyword: str
    urgency: str = "elevated"
    rationale: str = ""


class LocalOsintTriageResponse(BaseModel):
    clusters: List[LocalOsintCluster] = Field(default_factory=list)
    watch_triage: List[LocalWatchTriageItem] = Field(default_factory=list)
    emerging_theaters: List[EmergingTheaterCandidate] = Field(default_factory=list)
    total_articles_scanned: int = 0
    deduped_count: int = 0
    model_used: str = ""
    generated_at: str
    cached: bool = False


class LocalOsintTriageStatusResponse(BaseModel):
    triage: Optional[LocalOsintTriageResponse] = None


class ThreatCrossCheckPillar(BaseModel):
    key: str
    label: str
    score: Optional[int] = None
    available: bool = True
    level: str = "WATCH"
    detail: str = ""


class ThreatExternalSourceItem(BaseModel):
    id: str
    name: str
    available: bool = True
    score: Optional[int] = None
    badge: str = ""
    summary: str = ""
    url: str = ""


class ThreatCrossCheckResponse(BaseModel):
    theater: str
    theater_name: str
    media_score: int
    media_level: str
    external_consensus_score: Optional[int] = None
    calibrated_score: int
    calibrated_level: str
    spread: Optional[int] = None
    verdict: str
    verdict_label: str
    verdict_summary: str
    pillars: List[ThreatCrossCheckPillar] = Field(default_factory=list)
    external_sources: List[ThreatExternalSourceItem] = Field(default_factory=list)
    degraded_sources: List[str] = Field(default_factory=list)
    updated_at: str


class TheaterCrossCheckCompact(BaseModel):
    theater: str
    media_score: int
    external_consensus_score: Optional[int] = None
    calibrated_score: int
    calibrated_level: str
    spread: Optional[int] = None
    verdict: str
    verdict_label: str


class ThreatCrossCheckOverviewResponse(BaseModel):
    global_check: ThreatCrossCheckResponse
    theaters: List[TheaterCrossCheckCompact] = Field(default_factory=list)
    updated_at: str


class SymbolExposureTheater(BaseModel):
    id: str
    name: str
    escalation_score: int = 0
    alert_level: str = "calm"
    calibrated_score: Optional[int] = None
    verdict: Optional[str] = None
    verdict_label: Optional[str] = None


class SymbolGeoExposureResponse(BaseModel):
    symbol: str
    exposed: bool
    channel: Optional[str] = None
    sensitivity: Optional[str] = None
    theaters: List[SymbolExposureTheater] = Field(default_factory=list)
    highest_theater: Optional[str] = None
    highest_score: int = 0
    highest_level: str = "calm"
    verdict: Optional[str] = None
    verdict_label: Optional[str] = None
    summary: Optional[str] = None


class TravelAdvisoryGdacsItem(BaseModel):
    title: str
    url: str = ""
    country: str = ""
    alert_level: str
    published_at: str = ""


class TravelAdvisoryResponse(BaseModel):
    destination: str
    matched: bool
    country: Optional[str] = None
    advisory_level: Optional[int] = None
    advisory_title: Optional[str] = None
    advisory_url: Optional[str] = None
    gdacs_alerts: List[TravelAdvisoryGdacsItem] = Field(default_factory=list)
    theater_id: Optional[str] = None
    severity: str = "normal"


class DomesticEventItem(BaseModel):
    id: str
    title: str
    category: str
    severity: str
    severity_score: int
    lat: float
    lng: float
    city: str
    state: str
    actors: List[str] = Field(default_factory=list)
    source: str
    url: str
    published_at: Optional[str] = None
    summary: str = ""
    peaceful: Optional[bool] = None


class DomesticCityStat(BaseModel):
    city: str
    state: str
    total: int
    peaceful: int
    intervention: int
    violent: int
    lat: float
    lng: float


class DomesticActorStat(BaseModel):
    actor: str
    count: int
    violent_count: int
    sources: List[str] = Field(default_factory=list)


class DomesticDailyPoint(BaseModel):
    date: str
    verified_events: int
    violent_events: int
    baseline_avg: float
    chatter_volume: int = 0


class SpaceWeatherAlertItem(BaseModel):
    product_id: str = ""
    issued_at: str = ""
    headline: str
    summary: str = ""


class SpaceWeatherStatus(BaseModel):
    kp_index: Optional[float] = None
    kp_max_24h: Optional[float] = None
    kp_time: Optional[str] = None
    storm_scale: str = "G0"
    storm_label: str = "Quiet"
    alerts: List[SpaceWeatherAlertItem] = Field(default_factory=list)
    updated_at: Optional[str] = None


class DomesticGroundTruthPayload(BaseModel):
    ground_truth_index: int
    alert_level: str = "WATCH"
    score_breakdown: List[AlertScoreComponent] = Field(default_factory=list)
    wire_syntheses: List["ClusterBriefResponse"] = Field(default_factory=list)
    infra_emergency_count: int = 0
    events_7d: int
    events_30d: int
    baseline_weekly_avg_90d: float
    vs_baseline_pct: float
    peaceful_count: int
    intervention_count: int
    violent_count: int
    peaceful_pct: float
    top_cities: List[DomesticCityStat] = Field(default_factory=list)
    top_actors: List[DomesticActorStat] = Field(default_factory=list)
    daily_series: List[DomesticDailyPoint] = Field(default_factory=list)
    fema_summary: dict = Field(default_factory=dict)
    ntas_status: dict = Field(default_factory=dict)
    cisa_ics_summary: dict = Field(default_factory=dict)
    acled_configured: bool = False
    sources_status: dict = Field(default_factory=dict)
    space_weather: Optional[SpaceWeatherStatus] = None
    events: List[DomesticEventItem] = Field(default_factory=list)
    updated_at: str


class CivilDirectiveItem(BaseModel):
    id: str
    title: str
    agency_or_source: str
    source_tier: str
    tier: str
    threat_vector: str
    published_at: Optional[str] = None
    url: str = ""
    summary: str = ""
    is_recycled_guidance: bool = False
    provenance_note: str = ""


class DirectiveAnalyzeRequest(BaseModel):
    directive_id: Optional[str] = ""
    title: str
    url: Optional[str] = ""
    source_tier: Optional[str] = ""
    summary: Optional[str] = ""
    force: bool = False


class DirectivePrimaryLink(BaseModel):
    title: str
    url: str
    agency: str = ""


class DirectiveDossierResponse(BaseModel):
    directive_key: str
    title: str
    tier: str
    source_tier: str
    origin_and_provenance: str
    why_now: str
    threat_vector_and_actors: str
    severity_vs_baseline: str
    what_to_expect: str
    primary_links: List[DirectivePrimaryLink] = Field(default_factory=list)
    confidence_note: str = ""
    model: str = ""
    generated_at: str
    cached: bool = False


class ChatterPostItem(BaseModel):
    id: str
    platform: str
    board_or_handle: str
    title_or_text: str
    url: str
    published_at: Optional[str] = None
    engagement: int = 0
    topic_key: str = ""


class ChatterTopicItem(BaseModel):
    topic: str
    post_count: int
    corroborated: bool
    corroboration_note: str = ""


class ChatterVsRealityPayload(BaseModel):
    chatter_index: int
    verdict: str
    verdict_label: str
    verdict_summary: str
    quarantined: bool = True
    top_chatter_topics: List[ChatterTopicItem] = Field(default_factory=list)
    posts: List[ChatterPostItem] = Field(default_factory=list)
    polymarket_markets: List[PredictionMarketItem] = Field(default_factory=list)
    sources_status: dict = Field(default_factory=dict)
    updated_at: str


class DomesticOverviewResponse(BaseModel):
    ground_truth: DomesticGroundTruthPayload
    directives: List[CivilDirectiveItem] = Field(default_factory=list)
    chatter: ChatterVsRealityPayload
    updated_at: str
    stale_refreshing: bool = False


class LocalAuthorityLink(BaseModel):
    title: str
    url: str


class LocalSafetyWatchConfig(BaseModel):
    state_code: str = ""
    locations: List[str] = Field(default_factory=list)
    authority_links: List[LocalAuthorityLink] = Field(default_factory=list)
    updated_at: Optional[str] = None


class LocalSafetyWatchConfigRequest(BaseModel):
    state_code: str = ""
    locations: List[str] = Field(default_factory=list)
    authority_links: List[LocalAuthorityLink] = Field(default_factory=list)


class LocalNwsAlertItem(BaseModel):
    id: str
    event: str
    category: str
    severity: str
    urgency: str
    headline: str
    area_desc: str
    sent_at: str
    expires_at: str = ""
    url: str


class LocalBreakingItem(BaseModel):
    id: str
    title: str
    source: str
    matched_location: str
    category: str
    severity: str
    published_at: str
    url: str
    summary: str = ""


class LocalSafetyWatchResponse(BaseModel):
    config: LocalSafetyWatchConfig
    nws_alerts: List[LocalNwsAlertItem] = Field(default_factory=list)
    breaking_items: List[LocalBreakingItem] = Field(default_factory=list)
    authority_links: List[LocalAuthorityLink] = Field(default_factory=list)
    active_critical_count: int = 0
    sources_status: dict = Field(default_factory=dict)
    updated_at: str
    stale_refreshing: bool = False


class AcledConfigRequest(BaseModel):
    email: str = ""
    api_key: str = ""
    password: str = ""
    regions: Optional[List[str]] = None
    auto_sync_enabled: Optional[bool] = None


class AcledRegionInfo(BaseModel):
    slug: str
    label: str
    url: str
    default_theater: str


class AcledConfigResponse(BaseModel):
    configured: bool
    auth_mode: str = "none"
    email_masked: str = ""
    has_password: bool = False
    has_api_key: bool = False
    regions: List[str] = Field(default_factory=list)
    auto_sync_enabled: bool = False
    row_count: int = 0
    latest_week: Optional[str] = None
    region_counts: dict = Field(default_factory=dict)
    last_sync_at: Optional[str] = None
    last_sync_status: Optional[str] = None
    last_sync_message: Optional[str] = None
    cooldown_until: Optional[str] = None
    available_regions: List[AcledRegionInfo] = Field(default_factory=list)
    updated_at: Optional[str] = None


class AcledSyncRequest(BaseModel):
    regions: Optional[List[str]] = None


class AcledRegionSyncResult(BaseModel):
    slug: str
    label: str
    status: str
    imported_rows: int = 0
    latest_week: Optional[str] = None
    message: str = ""


class AcledSyncResponse(BaseModel):
    status: str
    message: str
    imported_rows: int = 0
    latest_week: Optional[str] = None
    cooldown_until: Optional[str] = None
    regions: List[AcledRegionSyncResult] = Field(default_factory=list)


class AcledUploadResponse(BaseModel):
    imported_rows: int = 0
    weeks_covered: int = 0
    latest_week: Optional[str] = None
    countries_count: int = 0
    filename: str
    dataset_slug: str = "manual_upload"


class AcledMapPoint(BaseModel):
    id: str
    country: str
    admin1: str
    theater: str
    lat: float
    lng: float
    events: int
    fatalities: int
    violent_events: int
    demonstration_events: int
    max_population_exposure: int
    top_event_type: str
    latest_week: str
    weeks_covered: int
    trend_pct: Optional[float] = None


class AcledMapPointsResponse(BaseModel):
    theater: str
    weeks: int
    latest_week: Optional[str] = None
    total_events: int = 0
    total_fatalities: int = 0
    points: List[AcledMapPoint] = Field(default_factory=list)


class MilAirAircraft(BaseModel):
    hex: str
    callsign: str
    reg: str = ""
    aircraft_type: str = ""
    role: str = "other"
    lat: float
    lon: float
    alt_ft: Optional[int] = None
    speed_kt: Optional[float] = None
    heading: Optional[float] = None
    squawk: str = ""
    on_ground: bool = False
    theater: str = "global"
    nac_p: Optional[int] = None
    nic: Optional[int] = None
    sil: Optional[int] = None
    adsb_type: str = ""
    gps_degraded: bool = False


class GpsJammingZone(BaseModel):
    zone_id: str
    lat: float
    lon: float
    radius_km: int = 120
    degraded_count: int = 0
    total_count: int = 0
    degraded_pct: float = 0.0
    severity: str = "elevated"
    theater: str = "global"
    sample_callsigns: List[str] = Field(default_factory=list)


class MilAirResponse(BaseModel):
    aircraft: List[MilAirAircraft] = Field(default_factory=list)
    total: int = 0
    by_theater: Dict[str, int] = Field(default_factory=dict)
    by_role: Dict[str, int] = Field(default_factory=dict)
    gps_jamming_zones: List[GpsJammingZone] = Field(default_factory=list)
    gps_degraded_count: int = 0
    degraded: bool = False
    rate_limited: bool = False
    updated_at: str


class PhysicalHazardItem(BaseModel):
    id: str
    kind: str
    title: str
    category: str
    severity: str = "elevated"
    magnitude: Optional[float] = None
    depth_km: Optional[float] = None
    lat: float
    lon: float
    tsunami: bool = False
    fab_zone_risk: bool = False
    fab_zone_name: Optional[str] = None
    theater: str = "global"
    occurred_at: str
    url: str = ""


class PhysicalHazardsResponse(BaseModel):
    hazards: List[PhysicalHazardItem] = Field(default_factory=list)
    total: int = 0
    earthquake_count: int = 0
    eonet_count: int = 0
    fab_zone_alerts: List[PhysicalHazardItem] = Field(default_factory=list)
    space_weather: Optional[SpaceWeatherStatus] = None
    degraded: bool = False
    updated_at: str


class InternetOutageAlert(BaseModel):
    id: str
    country_code: str
    country_name: str
    theater: str = "global"
    datasource: str = "ioda"
    level: str = "warning"
    condition: str = ""
    value: Optional[float] = None
    history_value: Optional[float] = None
    detected_at: str
    url: str = ""


class InternetOutagesResponse(BaseModel):
    alerts: List[InternetOutageAlert] = Field(default_factory=list)
    total_active: int = 0
    by_theater: Dict[str, int] = Field(default_factory=dict)
    degraded: bool = False
    updated_at: str


class FederalRegisterDoc(BaseModel):
    document_number: str
    title: str
    doc_type: str = "Notice"
    category: str = "executive_order"
    agencies: List[str] = Field(default_factory=list)
    abstract: str = ""
    publication_date: str = ""
    url: str = ""


class FederalRegisterResponse(BaseModel):
    documents: List[FederalRegisterDoc] = Field(default_factory=list)
    total: int = 0
    degraded: bool = False
    updated_at: str


class TelemetryPulseResponse(BaseModel):
    hazards: List[PhysicalHazardItem] = Field(default_factory=list)
    fab_zone_alerts: List[PhysicalHazardItem] = Field(default_factory=list)
    space_weather: Optional[SpaceWeatherStatus] = None
    outages: List[InternetOutageAlert] = Field(default_factory=list)
    federal_register: List[FederalRegisterDoc] = Field(default_factory=list)
    mil_air_total: Optional[int] = None
    mil_air_by_theater: Dict[str, int] = Field(default_factory=dict)
    updated_at: str


class ConvergenceSignal(BaseModel):
    stream: str
    label: str
    current: float = 0.0
    baseline_mean: float = 0.0
    baseline_samples: int = 0
    z_score: Optional[float] = None
    is_cold_start: bool = True
    detail: str = ""


class ConvergenceAlert(BaseModel):
    theater: str
    theater_name: str
    level: str = "ELEVATED"
    stream_count: int = 0
    score: int = 0
    headline: str
    signals: List[ConvergenceSignal] = Field(default_factory=list)
    detected_at: str


class ConvergenceResponse(BaseModel):
    alerts: List[ConvergenceAlert] = Field(default_factory=list)
    baselines_tracked: int = 0
    streams_evaluated: int = 0
    updated_at: str


class ClusterBriefArticleInput(BaseModel):
    title: str
    publisher: str = ""
    summary: str = ""
    published_at: str = ""
    url: str = ""
    severity: str = "moderate"


class ClusterBriefRequest(BaseModel):
    cluster_key: str = ""
    theater: str = "global"
    articles: List[ClusterBriefArticleInput] = Field(default_factory=list)
    force: bool = False


class ClusterBriefResponse(BaseModel):
    cluster_key: str
    headline: str
    corroboration_grade: str = "LOW"
    source_count: int = 1
    what_happened: str
    confirmed_points: List[str] = Field(default_factory=list)
    disputed_or_unclear: List[str] = Field(default_factory=list)
    market_angle: str = ""
    theater: str = "global"
    category: str = "general"
    severity: str = "elevated"
    affected_states: List[str] = Field(default_factory=list)
    infra_emergency: bool = False
    local_state_match: bool = False
    auto_synthesized: bool = False
    lead_url: str = ""
    lead_published_at: str = ""
    publishers: List[str] = Field(default_factory=list)
    model_used: str = ""
    cached: bool = False
    generated_at: str


class CaseItemCreate(BaseModel):
    item_type: str = "article"
    title: str
    subtitle: str = ""
    url: str = ""
    source: str = ""
    theater: str = "global"
    severity: str = "moderate"
    occurred_at: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)
    analyst_note: str = ""


class CaseItemUpdate(BaseModel):
    analyst_note: str = ""


class CaseItemRecord(BaseModel):
    id: int
    case_id: int
    item_type: str = "article"
    title: str
    subtitle: str = ""
    url: str = ""
    source: str = ""
    theater: str = "global"
    severity: str = "moderate"
    occurred_at: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)
    analyst_note: str = ""
    created_at: str


class CaseCreate(BaseModel):
    title: str
    theater: str = "global"
    summary: str = ""
    notes: str = ""


class CaseUpdate(BaseModel):
    title: Optional[str] = None
    theater: Optional[str] = None
    status: Optional[str] = None
    summary: Optional[str] = None
    notes: Optional[str] = None


class CaseSummary(BaseModel):
    id: int
    title: str
    theater: str = "global"
    status: str = "active"
    summary: str = ""
    notes: str = ""
    item_count: int = 0
    has_ai_brief: bool = False
    ai_model: str = ""
    ai_generated_at: str = ""
    latest_item_at: str = ""
    created_at: str
    updated_at: str


class CaseAiBrief(BaseModel):
    executive_assessment: str = ""
    key_findings: List[str] = Field(default_factory=list)
    corroboration_gaps: List[str] = Field(default_factory=list)
    timeline: List[str] = Field(default_factory=list)
    market_implications: List[str] = Field(default_factory=list)
    next_questions: List[str] = Field(default_factory=list)
    model_used: str = ""
    generated_at: str = ""
    cached: bool = False


class CaseDetailResponse(BaseModel):
    case: CaseSummary
    items: List[CaseItemRecord] = Field(default_factory=list)
    ai_brief: Optional[CaseAiBrief] = None


class CaseSynthesizeRequest(BaseModel):
    force: bool = False
