export interface BaseballLeagueSettings {
  name: string;
  num_teams: number;
  draft_type: "snake" | "auction" | string;
  draft_rounds: number;
  draft_slot: number;
  current_pick: number;
  min_ip: number;
  bench_slots: number;
  budget: number;
  hitter_budget_pct: number;
  roster_slots: Record<string, number>;
  hitting_categories: string[];
  pitching_categories: string[];
  consensus_weights: Record<string, number>;
  active_season: number;
  updated_at: string;
}

export interface MlbSyncResponse {
  season: number;
  prev_season_synced?: number | null;
  target_projection_season: number;
  batters_synced: number;
  pitchers_synced: number;
  statcast_batters_matched: number;
  statcast_pitchers_matched: number;
  bat_tracking_matched?: number;
  sprint_speed_matched?: number;
  h2_splits_matched?: number;
  marcel_projections_created: number;
  rosters_synced?: number;
  il_players_synced?: number;
  warnings: string[];
}

export interface FanGraphsImportResponse {
  system_name: string;
  season: number;
  import_kind: string;
  player_type: string;
  imported_rows: number;
  matched_existing: number;
  created_players: number;
  warnings: string[];
}

export interface ImportLogItem {
  id: number;
  source_type: string;
  system_name: string;
  season: number;
  player_type: string;
  row_count: number;
  status: string;
  notes: string;
  created_at: string;
}

export interface ParkFactor {
  overall: number;
  hr: number;
  avg: number;
  runs: number;
  label: string;
  tier: "hitter" | "pitcher" | "neutral" | string;
}

export interface SpringSyncResponse {
  season: number;
  batters_synced: number;
  pitchers_synced: number;
  synced_at: string;
  warnings: string[];
}

export interface PlayerRaterRow {
  player_id: number;
  mlbam_id?: number | null;
  fangraphs_id?: string | null;
  name: string;
  team: string;
  positions: string;
  primary_pos: string;
  player_type: "batter" | "pitcher" | string;
  age?: number | null;
  adp?: number | null;
  adp_min?: number | null;
  adp_max?: number | null;
  adp_delta?: number | null;
  park_factor?: ParkFactor | null;
  overall_rank: number;
  pos_rank: number;
  dollars: number;
  total_z: number;
  var_z: number;
  adp_surplus?: number | null;
  rank_vs_adp?: number | null;
  proj_spread_dollars?: number | null;
  stats: Record<string, number | null | undefined>;
  z_by_cat: Record<string, number>;
  m_by_cat: Record<string, number>;
  statcast: Record<string, number | null | undefined>;
  draft_status: "available" | "my_team" | "drafted" | string;
  drafted_price?: number | null;
  drafted_round?: number | null;
  drafted_pick?: number | null;
  queue_order?: number | null;
  roster_slot: string;
  tag: "" | "target" | "sleeper" | "avoid" | string;
  notes: string;
  exposure_count?: number;
  exposure_total_drafts?: number;
  exposure_pct?: number;
  owned_draft_names?: string[];
  breakout_score?: number | null;
  breakout_signal?: string;
  breakout_archetypes?: string[];
  breakout_reasons?: string[];
  roster_status?: string;
  roster_status_desc?: string;
  on_40_man?: boolean | null;
  depth_pos?: string;
  depth_order?: number | null;
  lineup_slot?: number | null;
  derived_role?: string;
  platoon_note?: string;
  roster_source?: string;
}

export interface PositionalScarcityRow {
  position: string;
  starter_demand: number;
  dc_reserve_demand: number;
  rep_z: number;
  dc_reserve_z: number;
  top_z: number;
  elite_total: number;
  elite_left: number;
  startable_total: number;
  startable_left: number;
  pct_drafted: number;
  best_available_name: string;
  best_available_id?: number | null;
  best_available_z?: number | null;
  best_available_adp?: number | null;
  next_turn_z?: number | null;
  drop_to_next_turn_z: number;
  scarcity_tier: "critical" | "high" | "normal" | string;
}

export interface PlayerRaterResponse {
  draft_id: number;
  draft_name: string;
  source: string;
  projection_season: number;
  available_sources: string[];
  available_teams: string[];
  hitting_categories: string[];
  pitching_categories: string[];
  total_count: intOrNum;
  drafted_count: number;
  my_team_count: number;
  players: PlayerRaterRow[];
  positional_scarcity?: PositionalScarcityRow[];
}

type intOrNum = number;

export interface PlayerProjectionEntry {
  system_name: string;
  season: number;
  player_type: string;
  stats: Record<string, number | string | null | undefined>;
}

export interface PlayerAiScoutResponse {
  player_id: number;
  name: string;
  headline: string;
  draft_verdict: "Target" | "Fair Value" | "Fade" | "Sleeper" | string;
  fair_auction_range: string;
  summary: string;
  strengths: string[];
  risks: string[];
  statcast_takeaway: string;
  draft_strategy: string;
  model_used: string;
  cached: boolean;
  generated_at: string;
}

export interface PlayerDetailResponse {
  player: PlayerRaterRow;
  season_stats?: Record<string, number | string | null | undefined> | null;
  season_year?: number | null;
  spring_stats?: Record<string, number | string | null | undefined> | null;
  spring_year?: number | null;
  projections: PlayerProjectionEntry[];
  ai_scout?: PlayerAiScoutResponse | null;
}

export interface ConsensusSystemMeta {
  system_name: string;
  season: number;
  batters: number;
  pitchers: number;
  weight: number;
  updated_at: string;
}

export interface ConsensusVarianceItem {
  player_id: number;
  name: string;
  team: string;
  primary_pos: string;
  player_type: string;
  consensus_dollars: number;
  min_system_dollars: number;
  max_system_dollars: number;
  spread_dollars: number;
  system_dollars: Record<string, number>;
  adp?: number | null;
  adp_surplus?: number | null;
}

export interface ConsensusSummaryResponse {
  projection_season: number;
  systems: ConsensusSystemMeta[];
  consensus_weights: Record<string, number>;
  top_sleepers: PlayerRaterRow[];
  top_busts: PlayerRaterRow[];
  adp_risers?: PlayerRaterRow[];
  adp_fallers?: PlayerRaterRow[];
  high_variance: ConsensusVarianceItem[];
}

export interface RadarCandidate {
  player_id: number;
  name: string;
  team: string;
  positions?: string;
  primary_pos: string;
  player_type: string;
  age?: number | null;
  signal: "Buy Low" | "Sell High" | "Neutral" | string;
  breakout_score: number;
  dollars: number;
  adp?: number | null;
  adp_delta?: number | null;
  roster_status?: string;
  roster_status_desc?: string;
  derived_role?: string;
  platoon_note?: string;
  actual_metric?: number | null;
  expected_metric?: number | null;
  luck_diff?: number | null;
  overall_rank?: number;
  rank_vs_adp?: number | null;
  proj_stats?: Record<string, number | null | undefined>;
  draft_status?: string;
  exposure_count?: number;
  exposure_total_drafts?: number;
  exposure_pct?: number;
  owned_draft_names?: string[];
  statcast: Record<string, number | null | undefined>;
  actual_stats: Record<string, number | null | undefined>;
  reasons: string[];
  archetypes?: string[];
  deltas?: Record<string, number | null | undefined>;
}

export interface BreakoutRadarResponse {
  season: number;
  prev_season?: number | null;
  player_type: "batter" | "pitcher" | string;
  archetype_counts?: Record<string, number>;
  buy_low: RadarCandidate[];
  sell_high: RadarCandidate[];
  scatter_points: RadarCandidate[];
}

export interface DraftSlotStatus {
  slot: string;
  capacity: number;
  filled: number;
  players: PlayerRaterRow[];
}

export interface DraftCategoryStanding {
  category: string;
  group: string;
  team_value: number;
  target_value: number;
  pct_of_target: number;
  is_rate: boolean;
  lower_is_better: boolean;
}

export interface UpcomingPick {
  round: number;
  pick: number;
  picks_away: number;
}

export interface DraftDepthCheck {
  label: string;
  current: number;
  target_min: number;
  target_max: number;
  status: "ok" | "warn" | "low" | string;
  note: string;
}

export interface DraftPickLogEntry {
  seq: number;
  round: number;
  pick: number;
  player_id: number;
  name: string;
  team: string;
  primary_pos: string;
  player_type: string;
  status: string;
  adp?: number | null;
  overall_rank: number;
}

export interface BestAvailableRow extends PlayerRaterRow {
  fall_from_adp?: number | null;
  likely_gone_before_next: boolean;
}

export interface DraftRecommendationRow extends BestAvailableRow {
  rec_score: number;
  fit_reasons: string[];
  category_deltas: Record<string, number>;
}

export interface DraftRoundPickSlot {
  round: number;
  scheduled_pick: number;
  player?: PlayerRaterRow | null;
}

export interface DraftBoardResponse {
  draft_id: number;
  draft_name: string;
  draft_status: string;
  league_name: string;
  num_teams: number;
  draft_type: "snake" | "auction" | string;
  draft_rounds: number;
  draft_slot: number;
  current_pick: number;
  current_round: number;
  total_picks: number;
  on_clock_slot: number;
  is_my_turn: boolean;
  picks_until_my_turn: number;
  next_my_picks: UpcomingPick[];
  budget: number;
  spent: number;
  remaining_budget: number;
  total_roster_spots: number;
  filled_spots: number;
  open_spots: number;
  active_capacity: number;
  active_filled: number;
  bench_capacity: number;
  bench_filled: number;
  min_ip: number;
  active_ip: number;
  total_roster_ip: number;
  hitter_count: number;
  pitcher_count: number;
  max_bid: number;
  my_team: PlayerRaterRow[];
  bench_players: PlayerRaterRow[];
  drafted_others: PlayerRaterRow[];
  targets: PlayerRaterRow[];
  slots: DraftSlotStatus[];
  category_standings: DraftCategoryStanding[];
  depth_checks: DraftDepthCheck[];
  best_available: BestAvailableRow[];
  recommendations?: DraftRecommendationRow[];
  pick_log: DraftPickLogEntry[];
  my_picks_by_round: DraftRoundPickSlot[];
  positional_scarcity?: PositionalScarcityRow[];
}

export interface ScratchPadRow extends PlayerRaterRow {
  estimated_round?: number | null;
  fall_from_adp?: number | null;
  likely_gone_before_next: boolean;
}

export interface ScratchPadResponse {
  draft_id: number;
  draft_name: string;
  source: string;
  total_tagged: number;
  counts_by_tag: Record<string, number>;
  num_teams: number;
  draft_slot: number;
  current_pick: number;
  next_my_pick?: number | null;
  players: ScratchPadRow[];
}

export interface DraftSummary {
  id: number;
  name: string;
  num_teams: number;
  draft_type: string;
  draft_rounds: number;
  draft_slot: number;
  current_pick: number;
  current_round: number;
  total_picks: number;
  status: "active" | "completed" | "archived" | string;
  entry_fee?: number | null;
  notes: string;
  my_team_count: number;
  total_drafted_count: number;
  created_at: string;
  updated_at: string;
}

export interface PortfolioDraftCard {
  draft_id: number;
  name: string;
  status: "active" | "completed" | "archived" | string;
  draft_slot: number;
  current_pick: number;
  current_round: number;
  total_picks: number;
  draft_rounds: number;
  entry_fee?: number | null;
  notes: string;
  filled_spots: number;
  active_filled: number;
  bench_filled: number;
  active_capacity: number;
  bench_capacity: number;
  hitter_count: number;
  pitcher_count: number;
  active_ip: number;
  total_roster_ip: number;
  min_ip: number;
  category_standings: DraftCategoryStanding[];
  depth_checks: DraftDepthCheck[];
}

export interface ExposureDraftEntry {
  draft_id: number;
  draft_name: string;
  draft_slot: number;
  drafted_round?: number | null;
  drafted_pick?: number | null;
}

export interface ExposurePlayerRow {
  player_id: number;
  name: string;
  team: string;
  positions: string;
  primary_pos: string;
  player_type: string;
  adp?: number | null;
  dollars: number;
  overall_rank: number;
  tag: string;
  owned_count: number;
  total_drafts: number;
  exposure_pct: number;
  avg_pick?: number | null;
  min_pick?: number | null;
  max_pick?: number | null;
  avg_pick_vs_adp?: number | null;
  draft_entries: ExposureDraftEntry[];
}

export interface PortfolioExposureResponse {
  source: string;
  total_drafts: number;
  active_drafts: number;
  completed_drafts: number;
  unique_players_owned: number;
  total_picks_made: number;
  drafts: PortfolioDraftCard[];
  exposures: ExposurePlayerRow[];
}

export interface RosterSyncResponse {
  teams_synced: number;
  players_matched: number;
  players_created: number;
  il_count: number;
  synced_at: string;
  warnings: string[];
}

export interface RosterResourceImportResponse {
  imported_rows: number;
  matched_existing: number;
  created_players: number;
  teams_touched: string[];
  warnings: string[];
}

export interface DepthChartPlayer {
  player_id: number;
  mlbam_id?: number | null;
  name: string;
  team: string;
  positions: string;
  primary_pos: string;
  player_type: string;
  age?: number | null;
  adp?: number | null;
  overall_rank: number;
  dollars: number;
  total_z: number;
  roster_status: string;
  roster_status_desc: string;
  on_40_man?: boolean | null;
  depth_pos: string;
  depth_order?: number | null;
  lineup_slot?: number | null;
  derived_role: string;
  platoon_note: string;
  roster_source: string;
  draft_status: string;
  tag: string;
  exposure_count: number;
  exposure_total_drafts: number;
  exposure_pct: number;
  owned_draft_names: string[];
  breakout_score?: number | null;
  breakout_signal: string;
  proj_pa?: number | null;
  proj_hr?: number | null;
  proj_sb?: number | null;
  proj_avg?: number | null;
  proj_gs?: number | null;
  proj_ip?: number | null;
  proj_sv?: number | null;
  proj_hld?: number | null;
  proj_era?: number | null;
}

export interface TeamDepthChart {
  team: string;
  team_name: string;
  league: string;
  division: string;
  park_factor?: ParkFactor | null;
  closer_summary: string;
  il_count: number;
  total_players: number;
  lineup: DepthChartPlayer[];
  bench: DepthChartPlayer[];
  rotation: DepthChartPlayer[];
  bullpen: DepthChartPlayer[];
  injured_list: DepthChartPlayer[];
  minors_nri: DepthChartPlayer[];
}

export interface DepthChartsResponse {
  draft_id: number;
  draft_name: string;
  source: string;
  roster_last_synced?: string | null;
  roster_resource_imported_at?: string | null;
  synced_teams_count: number;
  total_il_players: number;
  closer_committee_count: number;
  teams: TeamDepthChart[];
  all_il_players: DepthChartPlayer[];
}

export interface MatchedPlayerRef {
  player_id: number;
  name: string;
  team: string;
  primary_pos: string;
  tag: string;
  draft_status: string;
  roster_status: string;
}

export interface BaseballNewsFeedItem {
  id: number;
  publisher: string;
  category: string;
  url: string;
  enabled: boolean;
  added_at: string;
}

export interface BaseballNewsArticle {
  title: string;
  url: string;
  publisher: string;
  category: string;
  published_at?: string | null;
  summary?: string | null;
  topics: string[];
  matched_players: MatchedPlayerRef[];
  mentions_tagged: boolean;
  mentions_my_team: boolean;
}

export interface BaseballNewsResponse {
  articles: BaseballNewsArticle[];
  feeds: BaseballNewsFeedItem[];
  categories: string[];
  publishers: string[];
  updated_at: string;
  has_gemini_key: boolean;
}

export interface BaseballNewsDigestResponse {
  headline: string;
  injury_alerts: string[];
  role_and_closer_shifts: string[];
  breakout_and_stash_buzz: string[];
  my_players_watch: string[];
  model_used: string;
  cached: boolean;
  generated_at: string;
}

export interface LocalPlayerBadge {
  player_id?: number | null;
  player_name: string;
  team: string;
  tag_type: string;
  severity: "high" | "medium" | "positive" | string;
  note: string;
  source_title: string;
}

export interface LocalPlayerBadgesResponse {
  badges: LocalPlayerBadge[];
  articles_scanned: number;
  model_used: string;
  generated_at: string;
  cached: boolean;
}

export interface BaseballYouTubeChannel {
  channel_id: string;
  name: string;
  handle: string;
  category: string;
  added_at: string;
}

export interface YouTubePlayerMention {
  name: string;
  verdict: "Target" | "Sleeper" | "Fade" | "Injury" | "Watch" | string;
  note: string;
  player_id?: number | null;
  team: string;
  primary_pos: string;
  tag: string;
}

export interface BaseballYouTubeAnalysis {
  video_id: string;
  title: string;
  channel_name: string;
  published_at?: string | null;
  thumbnail_url: string;
  video_url: string;
  summary: string;
  takeaways: string[];
  player_mentions: YouTubePlayerMention[];
  injury_role_alerts: string[];
  transcript_excerpt?: string | null;
  model_used?: string | null;
  analyzed_at: string;
}

export interface BaseballYouTubeVideo {
  video_id: string;
  title: string;
  channel_id: string;
  channel_name: string;
  category: string;
  published_at?: string | null;
  thumbnail_url: string;
  video_url: string;
  description?: string | null;
  matched_players: MatchedPlayerRef[];
  mentions_tagged: boolean;
  mentions_my_team: boolean;
  analysis?: BaseballYouTubeAnalysis | null;
}

export interface BaseballYouTubeFeedResponse {
  channels: BaseballYouTubeChannel[];
  videos: BaseballYouTubeVideo[];
  updated_at: string;
  has_gemini_key: boolean;
}
