export interface SubscriptionItem {
  service_id: string;
  name: string;
  short_name: string;
  enabled: boolean;
  monthly_cost?: number;
  accent: string;
  web_url: string;
  firetv_package: string;
}

export interface WatchWrappedResponse {
  total_titles: number;
  watched_count: number;
  watching_count: number;
  want_count: number;
  movies_count: number;
  series_count: number;
  total_episodes_watched: number;
  avg_user_rating: number | null;
  total_monthly_spend: number;
  by_service: Array<{
    service_id: string;
    name: string;
    enabled: boolean;
    monthly_cost: number;
    watched_count: number;
    active_count: number;
    want_count: number;
    cost_per_watched: number | null;
    underused: boolean;
  }>;
  top_rated: Array<{ id: number; title: string; media_type: string; rating: number; year?: string | null }>;
}

export interface TitleSummary {
  source: "tmdb" | "tvmaze" | string;
  media_type: "tv" | "movie" | string;
  external_id: string;
  title: string;
  overview?: string | null;
  poster_url?: string | null;
  backdrop_url?: string | null;
  year?: string | null;
  rating?: number | null;
  genres: string[];
  services: string[];
  network_name?: string | null;
  in_queue: boolean;
  queue_status?: string | null;
}

export interface CastMember {
  name: string;
  character?: string | null;
  profile_url?: string | null;
}

export interface EpisodeItem {
  id: string;
  season: number;
  number: number;
  name: string;
  airdate?: string | null;
  runtime?: number | null;
  summary?: string | null;
  still_url?: string | null;
}

export interface SeasonSummary {
  season_number: number;
  name: string;
  episode_count: number;
  air_date?: string | null;
}

export interface TrailerLinkItem {
  key: string;
  name: string;
  site: string;
  trailer_type: string;
  official: boolean;
}

export interface QueueItem {
  id: number;
  source: string;
  media_type: string;
  external_id: string;
  title: string;
  poster_url?: string | null;
  backdrop_url?: string | null;
  overview?: string | null;
  year?: string | null;
  rating?: number | null;
  services: string[];
  status: "want" | "watching" | "completed" | string;
  user_rating?: number | null;
  watched_episodes: string[];
  total_episodes: number;
  notes: string;
  updated_at: string;
}

export interface TitleDetailResponse {
  source: string;
  media_type: string;
  external_id: string;
  title: string;
  tagline?: string | null;
  overview?: string | null;
  poster_url?: string | null;
  backdrop_url?: string | null;
  year?: string | null;
  status_label?: string | null;
  runtime?: number | null;
  rating?: number | null;
  genres: string[];
  included_services: string[];
  other_providers: string[];
  trailer_key?: string | null;
  trailers: TrailerLinkItem[];
  cast: CastMember[];
  seasons: SeasonSummary[];
  episodes: EpisodeItem[];
  recommendations: TitleSummary[];
  queue_entry?: QueueItem | null;
  official_url?: string | null;
  direct_watch_urls?: Record<string, string>;
}

export interface AiringEpisodeItem {
  id: string;
  show_id: string;
  show_title: string;
  episode_name: string;
  season: number;
  number: number;
  airdate: string;
  airstamp?: string | null;
  runtime?: number | null;
  service?: string | null;
  network_name?: string | null;
  poster_url?: string | null;
  summary?: string | null;
}

export interface AiringScheduleResponse {
  episodes: AiringEpisodeItem[];
  total: number;
  updated_at: string;
}

export interface ComingSoonItem {
  source: string;
  media_type: "tv" | "movie" | string;
  external_id: string;
  title: string;
  release_date: string;
  release_kind:
    | "series_premiere"
    | "season_premiere"
    | "returning_episode"
    | "movie_release"
    | string;
  episode_label?: string | null;
  bucket: "this_week" | "next_week" | "later_this_month" | "coming_soon" | string;
  overview?: string | null;
  poster_url?: string | null;
  backdrop_url?: string | null;
  rating?: number | null;
  genres: string[];
  services: string[];
  network_name?: string | null;
  in_queue: boolean;
  queue_status?: string | null;
}

export interface ComingSoonGuideArticle {
  title: string;
  link: string;
  publisher: string;
  published_at?: string | null;
  services: string[];
}

export interface ComingSoonResponse {
  catalog_mode: "tmdb" | "tvmaze" | string;
  has_tmdb_key: boolean;
  days: number;
  items: ComingSoonItem[];
  guides: ComingSoonGuideArticle[];
  updated_at: string;
}

export interface TheaterMovieItem {
  source: string;
  media_type: string;
  external_id: string;
  title: string;
  release_date?: string | null;
  overview?: string | null;
  poster_url?: string | null;
  backdrop_url?: string | null;
  year?: string | null;
  rating?: number | null;
  genres: string[];
  services: string[];
  in_queue: boolean;
  queue_status?: string | null;
  showtimes_url: string;
  fandango_url: string;
}

export interface InTheatersResponse {
  has_tmdb_key: boolean;
  region: string;
  now_playing: TheaterMovieItem[];
  opening_soon: TheaterMovieItem[];
  updated_at: string;
}

export interface DiscoverResponse {
  catalog_mode: "tmdb" | "tvmaze" | string;
  has_tmdb_key: boolean;
  items: TitleSummary[];
  page: number;
  total_results: number;
  updated_at: string;
}

export interface SearchResponse {
  catalog_mode: string;
  query: string;
  items: TitleSummary[];
}

export interface TrailerItem {
  video_id: string;
  title: string;
  channel_id: string;
  channel_name: string;
  service: string;
  video_url: string;
  thumbnail_url?: string | null;
  published_at?: string | null;
}

export interface TrailerChannelItem {
  id: number;
  channel_id: string;
  name: string;
  handle: string;
  service: string;
  enabled: boolean;
  created_at: string;
}

export interface TrailersResponse {
  trailers: TrailerItem[];
  channels: TrailerChannelItem[];
  updated_at: string;
}

export interface EntertainmentArticle {
  id: string;
  title: string;
  link: string;
  summary?: string | null;
  published_at?: string | null;
  publisher: string;
  category: string;
  services: string[];
  watchlist_matches: string[];
}

export interface NewsFeedItem {
  id: number;
  name: string;
  url: string;
  category: string;
  enabled: boolean;
  created_at: string;
}

export interface EntertainmentNewsResponse {
  articles: EntertainmentArticle[];
  feeds: NewsFeedItem[];
  total: number;
  updated_at: string;
}

export interface TvDeviceItem {
  id: number;
  name: string;
  device_type: string;
  host: string;
  port: number;
  is_default: boolean;
  last_connected_at?: string | null;
  created_at: string;
}

export interface TvActionResponse {
  ok: boolean;
  message: string;
  model?: string | null;
  current_app?: string | null;
  output?: string | null;
}

export interface TitleBriefResponse {
  cache_key: string;
  title: string;
  one_line_hook: string;
  spoiler_free_pitch: string;
  vibe_tags: string[];
  watch_if: string[];
  skip_if: string[];
  binge_profile: string;
  similar_vibes: string[];
  model: string;
  generated_at: string;
  cached: boolean;
}

export interface TonightPickItem {
  title: string;
  media_type: string;
  service: string;
  pitch: string;
  why_it_fits: string;
  time_commitment: string;
}

export interface TonightResponse {
  mood_summary: string;
  picks: TonightPickItem[];
  model: string;
  generated_at: string;
}

export interface SportsLeagueInfo {
  id: string;
  name: string;
  short_name: string;
  sport: string;
  mode: "team" | "national" | "racing" | string;
}

export interface SportsFavoriteItem {
  id: number;
  league: string;
  league_name: string;
  team_id: string;
  team_name: string;
  team_abbr: string;
  logo_url?: string | null;
  created_at: string;
}

export interface SportsTeamOption {
  league: string;
  team_id: string;
  team_name: string;
  team_abbr: string;
  logo_url?: string | null;
}

export interface SportsCompetitor {
  team_id: string;
  name: string;
  short_name: string;
  abbr: string;
  logo_url?: string | null;
  score?: string | null;
  record?: string | null;
  rank?: number | null;
  home_away?: string | null;
  winner: boolean;
  is_favorite: boolean;
}

export interface SportsEventItem {
  id: string;
  league: string;
  league_name: string;
  name: string;
  short_name: string;
  start_time: string;
  state: "live" | "upcoming" | "final" | string;
  status_detail: string;
  venue?: string | null;
  is_racing: boolean;
  is_favorite: boolean;
  favorite_teams: string[];
  home?: SportsCompetitor | null;
  away?: SportsCompetitor | null;
  leaders: string[];
  broadcasts: string[];
  matched_services: string[];
  primary_service?: string | null;
  watch_url?: string | null;
  gamecast_url?: string | null;
}

export interface SportsTeamCard {
  favorite_id: number;
  league: string;
  league_name: string;
  team_id: string;
  team_name: string;
  team_abbr: string;
  logo_url?: string | null;
  record?: string | null;
  next_game?: SportsEventItem | null;
  last_game?: SportsEventItem | null;
}

export interface SportsMyTeamsResponse {
  live_games: SportsEventItem[];
  upcoming_games: SportsEventItem[];
  recent_results: SportsEventItem[];
  team_cards: SportsTeamCard[];
  favorites: SportsFavoriteItem[];
  errors: string[];
  updated_at: string;
}

export interface SportsScoreboardResponse {
  league: string;
  date: string;
  events: SportsEventItem[];
  errors: string[];
  updated_at: string;
}

export interface SportsHighlightItem {
  id: string;
  title: string;
  description: string;
  duration_sec?: number | null;
  thumbnail_url?: string | null;
  video_url: string;
  web_url?: string | null;
}

export interface SportsScoringPlay {
  id: string;
  period: string;
  clock: string;
  team_abbr?: string | null;
  team_logo?: string | null;
  text: string;
  score_text?: string | null;
}

export interface SportsStatRow {
  label: string;
  away_value: string;
  home_value: string;
}

export interface SportsLeaderItem {
  category: string;
  team_abbr?: string | null;
  athlete_name: string;
  display_value: string;
  headshot_url?: string | null;
}

export interface SportsGameCenterResponse {
  event_id: string;
  league: string;
  league_name: string;
  name: string;
  short_name: string;
  start_time: string;
  state: "live" | "upcoming" | "final" | string;
  status_detail: string;
  venue?: string | null;
  home?: SportsCompetitor | null;
  away?: SportsCompetitor | null;
  broadcasts: string[];
  matched_services: string[];
  primary_service?: string | null;
  watch_url?: string | null;
  gamecast_url?: string | null;
  win_prob_home?: number | null;
  win_prob_away?: number | null;
  highlights: SportsHighlightItem[];
  scoring_plays: SportsScoringPlay[];
  team_stats: SportsStatRow[];
  leaders: SportsLeaderItem[];
  updated_at: string;
}
