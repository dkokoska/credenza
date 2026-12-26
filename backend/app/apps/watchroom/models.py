from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class SubscriptionItem(BaseModel):
    service_id: str
    name: str
    short_name: str
    enabled: bool
    monthly_cost: float = 0.0
    accent: str
    web_url: str
    firetv_package: str


class SubscriptionToggle(BaseModel):
    enabled: Optional[bool] = None
    monthly_cost: Optional[float] = None


class TitleSummary(BaseModel):
    source: str
    media_type: str  # "tv" | "movie"
    external_id: str
    title: str
    overview: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    year: Optional[str] = None
    rating: Optional[float] = None
    genres: List[str] = Field(default_factory=list)
    services: List[str] = Field(default_factory=list)
    network_name: Optional[str] = None
    in_queue: bool = False
    queue_status: Optional[str] = None


class CastMember(BaseModel):
    name: str
    character: Optional[str] = None
    profile_url: Optional[str] = None


class EpisodeItem(BaseModel):
    id: str
    season: int
    number: int
    name: str
    airdate: Optional[str] = None
    runtime: Optional[int] = None
    summary: Optional[str] = None
    still_url: Optional[str] = None


class SeasonSummary(BaseModel):
    season_number: int
    name: str
    episode_count: int = 0
    air_date: Optional[str] = None


class TrailerLinkItem(BaseModel):
    key: str
    name: str
    site: str = "YouTube"
    trailer_type: str = "Trailer"
    official: bool = True


class QueueItem(BaseModel):
    id: int
    source: str
    media_type: str
    external_id: str
    title: str
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    overview: Optional[str] = None
    year: Optional[str] = None
    rating: Optional[float] = None
    services: List[str] = Field(default_factory=list)
    status: str = "want"
    user_rating: Optional[int] = None
    watched_episodes: List[str] = Field(default_factory=list)
    total_episodes: int = 0
    notes: str = ""
    updated_at: str


class TitleDetailResponse(BaseModel):
    source: str
    media_type: str
    external_id: str
    title: str
    tagline: Optional[str] = None
    overview: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    year: Optional[str] = None
    status_label: Optional[str] = None
    runtime: Optional[int] = None
    rating: Optional[float] = None
    genres: List[str] = Field(default_factory=list)
    included_services: List[str] = Field(default_factory=list)
    other_providers: List[str] = Field(default_factory=list)
    trailer_key: Optional[str] = None
    trailers: List[TrailerLinkItem] = Field(default_factory=list)
    cast: List[CastMember] = Field(default_factory=list)
    seasons: List[SeasonSummary] = Field(default_factory=list)
    episodes: List[EpisodeItem] = Field(default_factory=list)
    recommendations: List[TitleSummary] = Field(default_factory=list)
    queue_entry: Optional[QueueItem] = None
    official_url: Optional[str] = None
    direct_watch_urls: Dict[str, str] = Field(default_factory=dict)


class AiringEpisodeItem(BaseModel):
    id: str
    show_id: str
    show_title: str
    episode_name: str
    season: int
    number: int
    airdate: str
    airstamp: Optional[str] = None
    runtime: Optional[int] = None
    service: Optional[str] = None
    network_name: Optional[str] = None
    poster_url: Optional[str] = None
    summary: Optional[str] = None


class AiringScheduleResponse(BaseModel):
    episodes: List[AiringEpisodeItem]
    total: int
    updated_at: str


class ComingSoonItem(BaseModel):
    source: str
    media_type: str  # "tv" | "movie"
    external_id: str
    title: str
    release_date: str
    release_kind: str  # "series_premiere" | "season_premiere" | "returning_episode" | "movie_release"
    episode_label: Optional[str] = None
    bucket: str  # "this_week" | "next_week" | "later_this_month" | "coming_soon"
    overview: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    rating: Optional[float] = None
    genres: List[str] = Field(default_factory=list)
    services: List[str] = Field(default_factory=list)
    network_name: Optional[str] = None
    in_queue: bool = False
    queue_status: Optional[str] = None


class ComingSoonGuideArticle(BaseModel):
    title: str
    link: str
    publisher: str
    published_at: Optional[str] = None
    services: List[str] = Field(default_factory=list)


class ComingSoonResponse(BaseModel):
    catalog_mode: str  # "tmdb" | "tvmaze"
    has_tmdb_key: bool
    days: int
    items: List[ComingSoonItem] = Field(default_factory=list)
    guides: List[ComingSoonGuideArticle] = Field(default_factory=list)
    updated_at: str


class TheaterMovieItem(BaseModel):
    source: str = "tmdb"
    media_type: str = "movie"
    external_id: str
    title: str
    release_date: Optional[str] = None
    overview: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    year: Optional[str] = None
    rating: Optional[float] = None
    genres: List[str] = Field(default_factory=list)
    services: List[str] = Field(default_factory=list)
    in_queue: bool = False
    queue_status: Optional[str] = None
    showtimes_url: str = ""
    fandango_url: str = ""


class InTheatersResponse(BaseModel):
    has_tmdb_key: bool
    region: str = "US"
    now_playing: List[TheaterMovieItem] = Field(default_factory=list)
    opening_soon: List[TheaterMovieItem] = Field(default_factory=list)
    updated_at: str


class DiscoverResponse(BaseModel):
    catalog_mode: str  # "tmdb" | "tvmaze"
    has_tmdb_key: bool
    items: List[TitleSummary]
    page: int
    total_results: int
    updated_at: str


class SearchResponse(BaseModel):
    catalog_mode: str
    query: str
    items: List[TitleSummary]


class QueueUpsertRequest(BaseModel):
    source: str
    media_type: str
    external_id: str
    title: str
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    overview: Optional[str] = None
    year: Optional[str] = None
    rating: Optional[float] = None
    services: List[str] = Field(default_factory=list)
    status: str = "want"
    total_episodes: int = 0
    notes: str = ""


class QueueUpdateRequest(BaseModel):
    status: Optional[str] = None
    user_rating: Optional[int] = None
    watched_episodes: Optional[List[str]] = None
    total_episodes: Optional[int] = None
    notes: Optional[str] = None


class TrailerItem(BaseModel):
    video_id: str
    title: str
    channel_id: str
    channel_name: str
    service: str
    video_url: str
    thumbnail_url: Optional[str] = None
    published_at: Optional[str] = None


class TrailerChannelItem(BaseModel):
    id: int
    channel_id: str
    name: str
    handle: str
    service: str
    enabled: bool
    created_at: str


class TrailerChannelCreate(BaseModel):
    query: str
    service: str = "all"


class TrailersResponse(BaseModel):
    trailers: List[TrailerItem]
    channels: List[TrailerChannelItem]
    updated_at: str


class EntertainmentArticle(BaseModel):
    id: str
    title: str
    link: str
    summary: Optional[str] = None
    published_at: Optional[str] = None
    publisher: str
    category: str
    services: List[str] = Field(default_factory=list)
    watchlist_matches: List[str] = Field(default_factory=list)


class NewsFeedItem(BaseModel):
    id: int
    name: str
    url: str
    category: str
    enabled: bool
    created_at: str


class NewsFeedCreate(BaseModel):
    name: str
    url: str
    category: str = "entertainment"


class NewsFeedToggle(BaseModel):
    enabled: bool


class EntertainmentNewsResponse(BaseModel):
    articles: List[EntertainmentArticle]
    feeds: List[NewsFeedItem]
    total: int
    updated_at: str


class TvDeviceItem(BaseModel):
    id: int
    name: str
    device_type: str
    host: str
    port: int
    is_default: bool
    last_connected_at: Optional[str] = None
    created_at: str


class TvDeviceCreate(BaseModel):
    name: str
    host: str
    port: int = 5555
    device_type: str = "firetv"
    is_default: bool = True


class TvActionResponse(BaseModel):
    ok: bool
    message: str
    model: Optional[str] = None
    current_app: Optional[str] = None
    output: Optional[str] = None


class TvKeyRequest(BaseModel):
    key: str


class TvLaunchAppRequest(BaseModel):
    service_id: str


class TvPlayTrailerRequest(BaseModel):
    video_id: str


class TvTextRequest(BaseModel):
    text: str


class TvPairFinishRequest(BaseModel):
    code: str


class TitleBriefResponse(BaseModel):
    cache_key: str
    title: str
    one_line_hook: str
    spoiler_free_pitch: str
    vibe_tags: List[str] = Field(default_factory=list)
    watch_if: List[str] = Field(default_factory=list)
    skip_if: List[str] = Field(default_factory=list)
    binge_profile: str
    similar_vibes: List[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str
    cached: bool = False


class TonightRequest(BaseModel):
    mood: str = ""
    max_runtime_min: Optional[int] = None
    media_type: str = "all"
    service: str = "all"
    include_curated_lists: bool = True


class TonightPickItem(BaseModel):
    title: str
    media_type: str
    service: str
    pitch: str
    why_it_fits: str
    time_commitment: str


class TonightResponse(BaseModel):
    mood_summary: str
    picks: List[TonightPickItem] = Field(default_factory=list)
    model: str = ""
    generated_at: str


class SportsLeagueInfo(BaseModel):
    id: str
    name: str
    short_name: str
    sport: str
    mode: str  # "team" | "national" | "racing"


class SportsFavoriteItem(BaseModel):
    id: int
    league: str
    league_name: str
    team_id: str
    team_name: str
    team_abbr: str = ""
    logo_url: Optional[str] = None
    created_at: str


class SportsFavoriteCreate(BaseModel):
    league: str
    team_id: str
    team_name: str
    team_abbr: str = ""
    logo_url: Optional[str] = None


class SportsTeamOption(BaseModel):
    league: str
    team_id: str
    team_name: str
    team_abbr: str = ""
    logo_url: Optional[str] = None


class SportsCompetitor(BaseModel):
    team_id: str
    name: str
    short_name: str
    abbr: str = ""
    logo_url: Optional[str] = None
    score: Optional[str] = None
    record: Optional[str] = None
    rank: Optional[int] = None
    home_away: Optional[str] = None
    winner: bool = False
    is_favorite: bool = False


class SportsEventItem(BaseModel):
    id: str
    league: str
    league_name: str
    name: str
    short_name: str
    start_time: str
    state: str  # "live" | "upcoming" | "final"
    status_detail: str = ""
    venue: Optional[str] = None
    is_racing: bool = False
    is_favorite: bool = False
    favorite_teams: List[str] = Field(default_factory=list)
    home: Optional[SportsCompetitor] = None
    away: Optional[SportsCompetitor] = None
    leaders: List[str] = Field(default_factory=list)
    broadcasts: List[str] = Field(default_factory=list)
    matched_services: List[str] = Field(default_factory=list)
    primary_service: Optional[str] = None
    watch_url: Optional[str] = None
    gamecast_url: Optional[str] = None


class SportsTeamCard(BaseModel):
    favorite_id: int
    league: str
    league_name: str
    team_id: str
    team_name: str
    team_abbr: str = ""
    logo_url: Optional[str] = None
    record: Optional[str] = None
    next_game: Optional[SportsEventItem] = None
    last_game: Optional[SportsEventItem] = None


class SportsMyTeamsResponse(BaseModel):
    live_games: List[SportsEventItem] = Field(default_factory=list)
    upcoming_games: List[SportsEventItem] = Field(default_factory=list)
    recent_results: List[SportsEventItem] = Field(default_factory=list)
    team_cards: List[SportsTeamCard] = Field(default_factory=list)
    favorites: List[SportsFavoriteItem] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    updated_at: str


class SportsScoreboardResponse(BaseModel):
    league: str
    date: str
    events: List[SportsEventItem] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    updated_at: str


class SportsHighlightItem(BaseModel):
    id: str
    title: str
    description: str = ""
    duration_sec: Optional[int] = None
    thumbnail_url: Optional[str] = None
    video_url: str
    web_url: Optional[str] = None


class SportsScoringPlay(BaseModel):
    id: str
    period: str = ""
    clock: str = ""
    team_abbr: Optional[str] = None
    team_logo: Optional[str] = None
    text: str
    score_text: Optional[str] = None


class SportsStatRow(BaseModel):
    label: str
    away_value: str
    home_value: str


class SportsLeaderItem(BaseModel):
    category: str
    team_abbr: Optional[str] = None
    athlete_name: str
    display_value: str
    headshot_url: Optional[str] = None


class SportsGameCenterResponse(BaseModel):
    event_id: str
    league: str
    league_name: str
    name: str
    short_name: str
    start_time: str
    state: str
    status_detail: str = ""
    venue: Optional[str] = None
    home: Optional[SportsCompetitor] = None
    away: Optional[SportsCompetitor] = None
    broadcasts: List[str] = Field(default_factory=list)
    matched_services: List[str] = Field(default_factory=list)
    primary_service: Optional[str] = None
    watch_url: Optional[str] = None
    gamecast_url: Optional[str] = None
    win_prob_home: Optional[float] = None
    win_prob_away: Optional[float] = None
    highlights: List[SportsHighlightItem] = Field(default_factory=list)
    scoring_plays: List[SportsScoringPlay] = Field(default_factory=list)
    team_stats: List[SportsStatRow] = Field(default_factory=list)
    leaders: List[SportsLeaderItem] = Field(default_factory=list)
    updated_at: str
