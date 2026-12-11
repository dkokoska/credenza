from typing import List, Optional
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
    source: str
    source_type: str
    url: str
    published_at: Optional[str] = None
    mention_count: int = 1
    related_links: List[dict] = Field(default_factory=list)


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


class MarketImpactResponse(BaseModel):
    proxies: List[MarketProxyQuote]
    portfolio_exposures: List[PortfolioExposureItem]
    portfolio_total_exposed_value: float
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
