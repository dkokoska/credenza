from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LeagueSettingsModel(BaseModel):
    name: str = "NFBC Draft Champions (15-Team, 50-Rd)"
    num_teams: int = 15
    draft_type: str = "snake"
    draft_rounds: int = 50
    draft_slot: int = 8
    current_pick: int = 1
    min_ip: int = 950
    bench_slots: int = 27
    budget: int = 260
    hitter_budget_pct: float = 68.0
    roster_slots: Dict[str, int] = Field(default_factory=dict)
    hitting_categories: List[str] = Field(default_factory=list)
    pitching_categories: List[str] = Field(default_factory=list)
    consensus_weights: Dict[str, float] = Field(default_factory=dict)
    active_season: int = 2026
    updated_at: str = ""


class LeagueSettingsUpdate(BaseModel):
    name: Optional[str] = None
    num_teams: Optional[int] = None
    draft_type: Optional[str] = None
    draft_rounds: Optional[int] = None
    draft_slot: Optional[int] = None
    current_pick: Optional[int] = None
    min_ip: Optional[int] = None
    bench_slots: Optional[int] = None
    budget: Optional[int] = None
    hitter_budget_pct: Optional[float] = None
    roster_slots: Optional[Dict[str, int]] = None
    hitting_categories: Optional[List[str]] = None
    pitching_categories: Optional[List[str]] = None
    consensus_weights: Optional[Dict[str, float]] = None
    active_season: Optional[int] = None


class PresetApplyRequest(BaseModel):
    preset_id: str


class MlbSyncRequest(BaseModel):
    season: Optional[int] = None


class MlbSyncResponse(BaseModel):
    season: int
    prev_season_synced: Optional[int] = None
    target_projection_season: int
    batters_synced: int
    pitchers_synced: int
    statcast_batters_matched: int
    statcast_pitchers_matched: int
    bat_tracking_matched: int = 0
    sprint_speed_matched: int = 0
    h2_splits_matched: int = 0
    marcel_projections_created: int
    rosters_synced: int = 0
    il_players_synced: int = 0
    warnings: List[str] = Field(default_factory=list)


class FanGraphsImportResponse(BaseModel):
    system_name: str
    season: int
    import_kind: str
    player_type: str
    imported_rows: int
    matched_existing: int
    created_players: int
    warnings: List[str] = Field(default_factory=list)


class ImportLogItem(BaseModel):
    id: int
    source_type: str
    system_name: str
    season: int
    player_type: str
    row_count: int
    status: str
    notes: str
    created_at: str


class ParkFactorModel(BaseModel):
    overall: int
    hr: int
    avg: int
    runs: int
    label: str
    tier: str


class SpringSyncResponse(BaseModel):
    season: int
    batters_synced: int
    pitchers_synced: int
    synced_at: str
    warnings: List[str] = Field(default_factory=list)


class PlayerRaterRow(BaseModel):
    player_id: int
    mlbam_id: Optional[int] = None
    fangraphs_id: Optional[str] = None
    name: str
    team: str = ""
    positions: str = ""
    primary_pos: str = ""
    player_type: str
    age: Optional[int] = None
    adp: Optional[float] = None
    adp_min: Optional[float] = None
    adp_max: Optional[float] = None
    adp_delta: Optional[float] = None
    park_factor: Optional[ParkFactorModel] = None
    overall_rank: int
    pos_rank: int
    dollars: float
    total_z: float
    var_z: float
    adp_surplus: Optional[float] = None
    rank_vs_adp: Optional[float] = None
    proj_spread_dollars: Optional[float] = None
    stats: Dict[str, Any] = Field(default_factory=dict)
    z_by_cat: Dict[str, float] = Field(default_factory=dict)
    m_by_cat: Dict[str, float] = Field(default_factory=dict)
    statcast: Dict[str, Any] = Field(default_factory=dict)
    draft_status: str = "available"
    drafted_price: Optional[float] = None
    drafted_round: Optional[int] = None
    drafted_pick: Optional[int] = None
    queue_order: Optional[int] = None
    roster_slot: str = ""
    tag: str = ""
    notes: str = ""
    exposure_count: int = 0
    exposure_total_drafts: int = 0
    exposure_pct: float = 0.0
    owned_draft_names: List[str] = Field(default_factory=list)
    breakout_score: Optional[float] = None
    breakout_signal: str = ""
    breakout_archetypes: List[str] = Field(default_factory=list)
    breakout_reasons: List[str] = Field(default_factory=list)
    roster_status: str = ""
    roster_status_desc: str = ""
    on_40_man: Optional[bool] = None
    depth_pos: str = ""
    depth_order: Optional[int] = None
    lineup_slot: Optional[int] = None
    derived_role: str = ""
    platoon_note: str = ""
    roster_source: str = ""


class PositionalScarcityRow(BaseModel):
    position: str
    starter_demand: int
    dc_reserve_demand: int
    rep_z: float
    dc_reserve_z: float
    top_z: float
    elite_total: int = 0
    elite_left: int = 0
    startable_total: int = 0
    startable_left: int = 0
    pct_drafted: float = 0.0
    best_available_name: str = ""
    best_available_id: Optional[int] = None
    best_available_z: Optional[float] = None
    best_available_adp: Optional[float] = None
    next_turn_z: Optional[float] = None
    drop_to_next_turn_z: float = 0.0
    scarcity_tier: str = "normal"


class PlayerRaterResponse(BaseModel):
    draft_id: int = 1
    draft_name: str = "NFBC DC #1"
    source: str
    projection_season: int
    available_sources: List[str] = Field(default_factory=list)
    available_teams: List[str] = Field(default_factory=list)
    hitting_categories: List[str] = Field(default_factory=list)
    pitching_categories: List[str] = Field(default_factory=list)
    total_count: int = 0
    drafted_count: int = 0
    my_team_count: int = 0
    players: List[PlayerRaterRow] = Field(default_factory=list)
    positional_scarcity: List[PositionalScarcityRow] = Field(default_factory=list)


class PlayerProjectionEntry(BaseModel):
    system_name: str
    season: int
    player_type: str
    stats: Dict[str, Any] = Field(default_factory=dict)


class PlayerDetailResponse(BaseModel):
    player: PlayerRaterRow
    season_stats: Optional[Dict[str, Any]] = None
    season_year: Optional[int] = None
    spring_stats: Optional[Dict[str, Any]] = None
    spring_year: Optional[int] = None
    projections: List[PlayerProjectionEntry] = Field(default_factory=list)
    ai_scout: Optional["PlayerAiScoutResponse"] = None


class ConsensusVarianceItem(BaseModel):
    player_id: int
    name: str
    team: str = ""
    primary_pos: str = ""
    player_type: str
    consensus_dollars: float
    min_system_dollars: float
    max_system_dollars: float
    spread_dollars: float
    system_dollars: Dict[str, float] = Field(default_factory=dict)
    adp: Optional[float] = None
    adp_surplus: Optional[float] = None


class ConsensusSummaryResponse(BaseModel):
    projection_season: int
    systems: List[Dict[str, Any]] = Field(default_factory=list)
    consensus_weights: Dict[str, float] = Field(default_factory=dict)
    top_sleepers: List[PlayerRaterRow] = Field(default_factory=list)
    top_busts: List[PlayerRaterRow] = Field(default_factory=list)
    adp_risers: List[PlayerRaterRow] = Field(default_factory=list)
    adp_fallers: List[PlayerRaterRow] = Field(default_factory=list)
    high_variance: List[ConsensusVarianceItem] = Field(default_factory=list)


class RadarCandidate(BaseModel):
    player_id: int
    name: str
    team: str = ""
    positions: str = ""
    primary_pos: str = ""
    player_type: str
    age: Optional[int] = None
    signal: str
    breakout_score: float
    dollars: float
    adp: Optional[float] = None
    adp_delta: Optional[float] = None
    actual_metric: Optional[float] = None
    expected_metric: Optional[float] = None
    luck_diff: Optional[float] = None
    overall_rank: int = 0
    rank_vs_adp: Optional[float] = None
    proj_stats: Dict[str, Any] = Field(default_factory=dict)
    draft_status: str = "available"
    exposure_count: int = 0
    exposure_total_drafts: int = 0
    exposure_pct: float = 0.0
    owned_draft_names: List[str] = Field(default_factory=list)
    breakout_score: Optional[float] = None
    breakout_signal: str = ""
    breakout_archetypes: List[str] = Field(default_factory=list)
    breakout_reasons: List[str] = Field(default_factory=list)
    roster_status: str = ""
    roster_status_desc: str = ""
    on_40_man: Optional[bool] = None
    depth_pos: str = ""
    depth_order: Optional[int] = None
    lineup_slot: Optional[int] = None
    derived_role: str = ""
    platoon_note: str = ""
    roster_source: str = ""
    statcast: Dict[str, Any] = Field(default_factory=dict)
    actual_stats: Dict[str, Any] = Field(default_factory=dict)
    reasons: List[str] = Field(default_factory=list)
    archetypes: List[str] = Field(default_factory=list)
    deltas: Dict[str, Any] = Field(default_factory=dict)


class BreakoutRadarResponse(BaseModel):
    season: int
    prev_season: Optional[int] = None
    player_type: str
    archetype_counts: Dict[str, int] = Field(default_factory=dict)
    buy_low: List[RadarCandidate] = Field(default_factory=list)
    sell_high: List[RadarCandidate] = Field(default_factory=list)
    scatter_points: List[RadarCandidate] = Field(default_factory=list)


class DraftUpdateRequest(BaseModel):
    status: Optional[str] = None
    drafted_price: Optional[float] = None
    drafted_round: Optional[int] = None
    drafted_pick: Optional[int] = None
    roster_slot: Optional[str] = None
    tag: Optional[str] = None
    notes: Optional[str] = None
    queue_order: Optional[int] = None
    auto_advance: bool = True


class DraftClockUpdate(BaseModel):
    draft_slot: Optional[int] = None
    current_pick: Optional[int] = None


class DraftSlotStatus(BaseModel):
    slot: str
    capacity: int
    filled: int
    players: List[PlayerRaterRow] = Field(default_factory=list)


class DraftCategoryStanding(BaseModel):
    category: str
    group: str
    team_value: float
    target_value: float
    pct_of_target: float
    is_rate: bool = False
    lower_is_better: bool = False


class UpcomingPick(BaseModel):
    round: int
    pick: int
    picks_away: int


class DraftDepthCheck(BaseModel):
    label: str
    current: int
    target_min: int
    target_max: int
    status: str  # "ok" | "warn" | "low"
    note: str = ""


class DraftPickLogEntry(BaseModel):
    seq: int
    round: int
    pick: int
    player_id: int
    name: str
    team: str = ""
    primary_pos: str = ""
    player_type: str
    status: str
    adp: Optional[float] = None
    overall_rank: int = 0


class BestAvailableRow(PlayerRaterRow):
    fall_from_adp: Optional[float] = None
    likely_gone_before_next: bool = False


class DraftRecommendationRow(BestAvailableRow):
    rec_score: float = 0.0
    fit_reasons: List[str] = Field(default_factory=list)
    category_deltas: Dict[str, float] = Field(default_factory=dict)


class DraftRoundPickSlot(BaseModel):
    round: int
    scheduled_pick: int
    player: Optional[PlayerRaterRow] = None


class DraftBoardResponse(BaseModel):
    draft_id: int = 1
    draft_name: str = "NFBC DC #1"
    draft_status: str = "active"
    league_name: str
    num_teams: int
    draft_type: str = "snake"
    draft_rounds: int = 50
    draft_slot: int = 8
    current_pick: int = 1
    current_round: int = 1
    total_picks: int = 750
    on_clock_slot: int = 1
    is_my_turn: bool = False
    picks_until_my_turn: int = 0
    next_my_picks: List[UpcomingPick] = Field(default_factory=list)
    budget: int
    spent: float
    remaining_budget: float
    total_roster_spots: int
    filled_spots: int
    open_spots: int
    active_capacity: int = 23
    active_filled: int = 0
    bench_capacity: int = 27
    bench_filled: int = 0
    min_ip: int = 950
    active_ip: float = 0.0
    total_roster_ip: float = 0.0
    hitter_count: int = 0
    pitcher_count: int = 0
    max_bid: float
    my_team: List[PlayerRaterRow] = Field(default_factory=list)
    bench_players: List[PlayerRaterRow] = Field(default_factory=list)
    drafted_others: List[PlayerRaterRow] = Field(default_factory=list)
    targets: List[PlayerRaterRow] = Field(default_factory=list)
    slots: List[DraftSlotStatus] = Field(default_factory=list)
    category_standings: List[DraftCategoryStanding] = Field(default_factory=list)
    depth_checks: List[DraftDepthCheck] = Field(default_factory=list)
    best_available: List[BestAvailableRow] = Field(default_factory=list)
    recommendations: List[DraftRecommendationRow] = Field(default_factory=list)
    pick_log: List[DraftPickLogEntry] = Field(default_factory=list)
    my_picks_by_round: List[DraftRoundPickSlot] = Field(default_factory=list)
    positional_scarcity: List[PositionalScarcityRow] = Field(default_factory=list)


class ScratchPadRow(PlayerRaterRow):
    estimated_round: Optional[int] = None
    fall_from_adp: Optional[float] = None
    likely_gone_before_next: bool = False


class ScratchPadResponse(BaseModel):
    draft_id: int = 1
    draft_name: str = "NFBC DC #1"
    source: str
    total_tagged: int = 0
    counts_by_tag: Dict[str, int] = Field(default_factory=dict)
    num_teams: int = 15
    draft_slot: int = 8
    current_pick: int = 1
    next_my_pick: Optional[int] = None
    players: List[ScratchPadRow] = Field(default_factory=list)


class ScratchPadReorderRequest(BaseModel):
    player_ids: List[int] = Field(default_factory=list)


class DraftSummaryModel(BaseModel):
    id: int
    name: str
    num_teams: int
    draft_type: str
    draft_rounds: int
    draft_slot: int
    current_pick: int
    current_round: int
    total_picks: int
    status: str = "active"
    entry_fee: Optional[float] = None
    notes: str = ""
    my_team_count: int = 0
    total_drafted_count: int = 0
    created_at: str = ""
    updated_at: str = ""


class DraftCreateRequest(BaseModel):
    name: str = ""
    draft_slot: int = 8
    num_teams: Optional[int] = None
    draft_type: Optional[str] = None
    draft_rounds: Optional[int] = None
    entry_fee: Optional[float] = None
    notes: str = ""


class DraftUpdateMetaRequest(BaseModel):
    name: Optional[str] = None
    draft_slot: Optional[int] = None
    current_pick: Optional[int] = None
    num_teams: Optional[int] = None
    draft_type: Optional[str] = None
    draft_rounds: Optional[int] = None
    status: Optional[str] = None
    entry_fee: Optional[float] = None
    notes: Optional[str] = None


class PortfolioDraftCard(BaseModel):
    draft_id: int
    name: str
    status: str
    draft_slot: int
    current_pick: int
    current_round: int
    total_picks: int
    draft_rounds: int
    entry_fee: Optional[float] = None
    notes: str = ""
    filled_spots: int = 0
    active_filled: int = 0
    bench_filled: int = 0
    active_capacity: int = 23
    bench_capacity: int = 27
    hitter_count: int = 0
    pitcher_count: int = 0
    active_ip: float = 0.0
    total_roster_ip: float = 0.0
    min_ip: int = 950
    category_standings: List[DraftCategoryStanding] = Field(default_factory=list)
    depth_checks: List[DraftDepthCheck] = Field(default_factory=list)


class ExposureDraftEntry(BaseModel):
    draft_id: int
    draft_name: str
    draft_slot: int
    drafted_round: Optional[int] = None
    drafted_pick: Optional[int] = None


class ExposurePlayerRow(BaseModel):
    player_id: int
    name: str
    team: str = ""
    positions: str = ""
    primary_pos: str = ""
    player_type: str
    adp: Optional[float] = None
    dollars: float = 0.0
    overall_rank: int = 0
    tag: str = ""
    owned_count: int
    total_drafts: int
    exposure_pct: float
    avg_pick: Optional[float] = None
    min_pick: Optional[int] = None
    max_pick: Optional[int] = None
    avg_pick_vs_adp: Optional[float] = None
    draft_entries: List[ExposureDraftEntry] = Field(default_factory=list)


class PortfolioExposureResponse(BaseModel):
    source: str
    total_drafts: int = 0
    active_drafts: int = 0
    completed_drafts: int = 0
    unique_players_owned: int = 0
    total_picks_made: int = 0
    drafts: List[PortfolioDraftCard] = Field(default_factory=list)
    exposures: List[ExposurePlayerRow] = Field(default_factory=list)


class PlayerAiScoutResponse(BaseModel):
    player_id: int
    name: str
    headline: str
    draft_verdict: str
    fair_auction_range: str
    summary: str
    strengths: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    statcast_takeaway: str = ""
    draft_strategy: str = ""
    model_used: str = ""
    cached: bool = False
    generated_at: str


class RosterSyncResponse(BaseModel):
    teams_synced: int
    players_matched: int
    players_created: int
    il_count: int
    synced_at: str
    warnings: List[str] = Field(default_factory=list)


class RosterResourceImportResponse(BaseModel):
    imported_rows: int
    matched_existing: int
    created_players: int
    teams_touched: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class DepthChartPlayer(BaseModel):
    player_id: int
    mlbam_id: Optional[int] = None
    name: str
    team: str = ""
    positions: str = ""
    primary_pos: str = ""
    player_type: str = "batter"
    age: Optional[int] = None
    adp: Optional[float] = None
    overall_rank: int = 0
    dollars: float = 0.0
    total_z: float = 0.0
    roster_status: str = ""
    roster_status_desc: str = ""
    on_40_man: Optional[bool] = None
    depth_pos: str = ""
    depth_order: Optional[int] = None
    lineup_slot: Optional[int] = None
    derived_role: str = ""
    platoon_note: str = ""
    roster_source: str = ""
    draft_status: str = "available"
    tag: str = ""
    exposure_count: int = 0
    exposure_total_drafts: int = 0
    exposure_pct: float = 0.0
    owned_draft_names: List[str] = Field(default_factory=list)
    breakout_score: Optional[float] = None
    breakout_signal: str = ""
    proj_pa: Optional[float] = None
    proj_hr: Optional[float] = None
    proj_sb: Optional[float] = None
    proj_avg: Optional[float] = None
    proj_gs: Optional[float] = None
    proj_ip: Optional[float] = None
    proj_sv: Optional[float] = None
    proj_hld: Optional[float] = None
    proj_era: Optional[float] = None


class TeamDepthChart(BaseModel):
    team: str
    team_name: str
    league: str
    division: str
    park_factor: Optional[ParkFactorModel] = None
    closer_summary: str = ""
    il_count: int = 0
    total_players: int = 0
    lineup: List[DepthChartPlayer] = Field(default_factory=list)
    bench: List[DepthChartPlayer] = Field(default_factory=list)
    rotation: List[DepthChartPlayer] = Field(default_factory=list)
    bullpen: List[DepthChartPlayer] = Field(default_factory=list)
    injured_list: List[DepthChartPlayer] = Field(default_factory=list)
    minors_nri: List[DepthChartPlayer] = Field(default_factory=list)


class DepthChartsResponse(BaseModel):
    draft_id: int
    draft_name: str
    source: str
    roster_last_synced: Optional[str] = None
    roster_resource_imported_at: Optional[str] = None
    synced_teams_count: int = 0
    total_il_players: int = 0
    closer_committee_count: int = 0
    teams: List[TeamDepthChart] = Field(default_factory=list)
    all_il_players: List[DepthChartPlayer] = Field(default_factory=list)


class MatchedPlayerRef(BaseModel):
    player_id: int
    name: str
    team: str = ""
    primary_pos: str = ""
    tag: str = ""
    draft_status: str = "available"
    roster_status: str = ""


class BaseballNewsFeedItem(BaseModel):
    id: int
    publisher: str
    category: str
    url: str
    enabled: bool = True
    added_at: str


class BaseballNewsFeedCreateRequest(BaseModel):
    publisher: str
    url: str
    category: str = "Fantasy"


class BaseballNewsArticle(BaseModel):
    title: str
    url: str = ""
    publisher: str
    category: str
    published_at: Optional[str] = None
    summary: Optional[str] = None
    topics: List[str] = Field(default_factory=list)
    matched_players: List[MatchedPlayerRef] = Field(default_factory=list)
    mentions_tagged: bool = False
    mentions_my_team: bool = False


class BaseballNewsResponse(BaseModel):
    articles: List[BaseballNewsArticle] = Field(default_factory=list)
    feeds: List[BaseballNewsFeedItem] = Field(default_factory=list)
    categories: List[str] = Field(default_factory=list)
    publishers: List[str] = Field(default_factory=list)
    updated_at: str
    has_gemini_key: bool = False


class BaseballNewsDigestResponse(BaseModel):
    headline: str
    injury_alerts: List[str] = Field(default_factory=list)
    role_and_closer_shifts: List[str] = Field(default_factory=list)
    breakout_and_stash_buzz: List[str] = Field(default_factory=list)
    my_players_watch: List[str] = Field(default_factory=list)
    model_used: str = ""
    cached: bool = False
    generated_at: str


class LocalPlayerBadge(BaseModel):
    player_id: Optional[int] = None
    player_name: str
    team: str = ""
    tag_type: str = "Role Change"
    severity: str = "medium"
    note: str = ""
    source_title: str = ""


class LocalPlayerBadgesResponse(BaseModel):
    badges: List[LocalPlayerBadge] = Field(default_factory=list)
    articles_scanned: int = 0
    model_used: str = ""
    generated_at: str
    cached: bool = False


class BaseballYouTubeChannel(BaseModel):
    channel_id: str
    name: str
    handle: str = ""
    category: str = "Strategy & Analysis"
    added_at: str = ""


class BaseballYouTubeChannelCreateRequest(BaseModel):
    channel_input: str
    category: str = "Strategy & Analysis"


class YouTubePlayerMention(BaseModel):
    name: str
    verdict: str = "Watch"
    note: str = ""
    player_id: Optional[int] = None
    team: str = ""
    primary_pos: str = ""
    tag: str = ""


class BaseballYouTubeAnalysis(BaseModel):
    video_id: str
    title: str
    channel_name: str = ""
    published_at: Optional[str] = None
    thumbnail_url: str = ""
    video_url: str = ""
    summary: str = ""
    takeaways: List[str] = Field(default_factory=list)
    player_mentions: List[YouTubePlayerMention] = Field(default_factory=list)
    injury_role_alerts: List[str] = Field(default_factory=list)
    transcript_excerpt: Optional[str] = None
    model_used: Optional[str] = None
    analyzed_at: str


class BaseballYouTubeVideo(BaseModel):
    video_id: str
    title: str
    channel_id: str
    channel_name: str
    category: str = "Strategy & Analysis"
    published_at: Optional[str] = None
    thumbnail_url: str = ""
    video_url: str = ""
    description: Optional[str] = None
    matched_players: List[MatchedPlayerRef] = Field(default_factory=list)
    mentions_tagged: bool = False
    mentions_my_team: bool = False
    analysis: Optional[BaseballYouTubeAnalysis] = None


class BaseballYouTubeFeedResponse(BaseModel):
    channels: List[BaseballYouTubeChannel] = Field(default_factory=list)
    videos: List[BaseballYouTubeVideo] = Field(default_factory=list)
    updated_at: str
    has_gemini_key: bool = False


class BaseballYouTubeAnalyzeRequest(BaseModel):
    url_or_id: str
    force_refresh: bool = False
