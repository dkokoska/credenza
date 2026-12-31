import type React from "react";

export type AppId =
  | "stocks"
  | "baseball"
  | "chef"
  | "photos"
  | "sitroom"
  | "watchroom"
  | "reel"
  | "trips"
  | "games"
  | "sidequest"
  | (string & {});

export type AppCategory = "command" | "home" | "play";
export type JobLane = "fast" | "batch_gpu";

export interface AppNavItem {
  id: string;
  label: string;
  hash: string;
  icon: React.ReactNode;
  section?: string;
}

export interface AppShellProps {
  activeTab: string;
  hash: string;
  onNavigateHash: (hash: string) => void;
}

export interface AppManifest {
  id: AppId;
  category: AppCategory;
  name: string;
  subtitle: string;
  pageTitle: string;
  badgeCls: string;
  activeNavCls: string;
  icon: React.ReactNode;
  defaultTab: string;
  defaultHash: string;
  navItems: AppNavItem[];
  matchHash: (cleanHash: string) => string | null;
  Component: React.LazyExoticComponent<React.ComponentType<AppShellProps>>;
}

export interface RegisteredAppMeta {
  id: string;
  name: string;
  subtitle: string;
  description: string;
  category?: AppCategory;
  default_enabled: boolean;
}

export interface RegisteredJobMeta {
  id: string;
  app_id: string;
  name: string;
  description: string;
  lane?: JobLane;
  default_enabled: boolean;
  requires_local_llm?: boolean;
  default_interval_sec?: number;
  min_interval_sec?: number;
  max_interval_sec?: number;
}

export interface MarketRefreshScheduleConfig {
  mode: "work_hours" | "rth_only" | "always_fast" | string;
  timezone: "America/New_York" | "local" | string;
  work_start_hour: number;
  work_end_hour: number;
  weekdays_only: boolean;
  active_interval_sec: number;
  offhours_mode: "23x5_crypto" | "throttled" | "paused" | string;
  offhours_interval_sec: number;
  offhours_full_refresh: "throttled" | "paused" | string;
  desk_extended_tickers: boolean;
}

export interface BackgroundJobRuntimeStatus {
  id: string;
  app_id: string;
  name: string;
  description: string;
  lane?: JobLane;
  requires_local_llm: boolean;
  enabled: boolean;
  parent_app_enabled: boolean;
  can_run: boolean;
  effective_state: string;
  state_label: string;
  execution_mode: string;
  configured_interval_sec: number;
  effective_interval_sec: number;
  running: boolean;
  last_run_at?: string | null;
  last_duration_ms?: number | null;
  last_status: string;
  last_summary: string;
  last_error: string;
  next_run_at?: string | null;
  run_count: number;
}

export interface BackgroundJobsStatusResponse {
  in_active_market_window: boolean;
  market_window_label: string;
  market_session: string;
  market_session_label: string;
  recommended_ticker_poll_sec: number;
  market_refresh_schedule: MarketRefreshScheduleConfig;
  local_llm_enabled: boolean;
  local_llm_interactive_busy: boolean;
  batch_gpu_lane_paused?: boolean;
  active_batch_gpu_job?: string | null;
  jobs: BackgroundJobRuntimeStatus[];
  generated_at: string;
}

export interface BackgroundJobRunResponse {
  ok: boolean;
  status: string;
  message: string;
  job: BackgroundJobRuntimeStatus;
}

export interface GeminiModelMeta {
  id: string;
  label: string;
  tier: string;
  description: string;
}

export interface LocalLlmModelMeta {
  id: string;
  status: string;
  modalities: string[];
  context_length?: number | null;
  vram_gb?: number | null;
}

export interface LocalLlmProbeResponse {
  reachable: boolean;
  url: string;
  models: LocalLlmModelMeta[];
  loaded_model: string;
  selected_model: string;
  test_ok?: boolean | null;
  test_latency_ms?: number | null;
  tokens_per_sec?: number | null;
  test_reply: string;
  error: string;
}

export interface SystemSettingsResponse {
  standalone_app?: string | null;
  app_name?: string;
  gemini_api_key: string;
  gemini_api_key_configured?: boolean;
  gemini_api_key_masked?: string;
  gemini_model?: string;
  gemini_live_model?: string;
  available_gemini_models?: GeminiModelMeta[];
  available_gemini_live_models?: GeminiModelMeta[];
  local_llm_enabled?: boolean;
  local_llm_url?: string;
  local_llm_model?: string;
  local_llm_routing?: string;
  local_llm_app_routes?: Record<string, string>;
  tmdb_api_key?: string;
  tmdb_api_key_configured?: boolean;
  tmdb_api_key_masked?: string;
  google_places_api_key?: string;
  google_places_api_key_configured?: boolean;
  google_places_api_key_masked?: string;
  ticketmaster_api_key?: string;
  ticketmaster_api_key_configured?: boolean;
  ticketmaster_api_key_masked?: string;
  nps_api_key?: string;
  nps_api_key_configured?: boolean;
  nps_api_key_masked?: string;
  firecrawl_api_key?: string;
  firecrawl_api_key_configured?: boolean;
  firecrawl_api_key_masked?: string;
  finnhub_api_key?: string;
  finnhub_api_key_configured?: boolean;
  finnhub_api_key_masked?: string;
  home_city?: string;
  home_airport?: string;
  ui_theme?: string;
  enabled_apps: Record<string, boolean>;
  background_jobs: Record<string, boolean>;
  job_intervals_sec?: Record<string, number>;
  chef_flux_batch_size?: number;
  chef_flux_gpu_batch_size?: number;
  photos_vision_batch_size?: number;
  batch_gpu_lane_paused?: boolean;
  market_refresh_schedule?: MarketRefreshScheduleConfig;
  registered_apps: RegisteredAppMeta[];
  registered_jobs: RegisteredJobMeta[];
  job_statuses?: BackgroundJobRuntimeStatus[];
}

export interface SystemSettingsUpdate {
  gemini_api_key?: string;
  clear_gemini_api_key?: boolean;
  gemini_model?: string;
  gemini_live_model?: string;
  local_llm_enabled?: boolean;
  local_llm_url?: string;
  local_llm_model?: string;
  local_llm_routing?: string;
  local_llm_app_routes?: Record<string, string>;
  tmdb_api_key?: string;
  clear_tmdb_api_key?: boolean;
  google_places_api_key?: string;
  clear_google_places_api_key?: boolean;
  ticketmaster_api_key?: string;
  clear_ticketmaster_api_key?: boolean;
  nps_api_key?: string;
  clear_nps_api_key?: boolean;
  firecrawl_api_key?: string;
  clear_firecrawl_api_key?: boolean;
  finnhub_api_key?: string;
  clear_finnhub_api_key?: boolean;
  home_city?: string;
  home_airport?: string;
  ui_theme?: string;
  enabled_apps?: Record<string, boolean>;
  background_jobs?: Record<string, boolean>;
  job_intervals_sec?: Record<string, number>;
  chef_flux_batch_size?: number;
  chef_flux_gpu_batch_size?: number;
  photos_vision_batch_size?: number;
  batch_gpu_lane_paused?: boolean;
  market_refresh_schedule?: Partial<MarketRefreshScheduleConfig>;
}

export interface FinnhubStatusResponse {
  configured: boolean;
  masked?: string;
  ok: boolean | null;
  sample_symbol?: string | null;
  sample_price?: number | null;
  error?: string;
}

export interface FirecrawlStatusResponse {
  configured: boolean;
  masked?: string;
  ok: boolean | null;
  remaining_credits: number | null;
  plan_credits: number | null;
  billing_period_start: string | null;
  billing_period_end: string | null;
  cached_urls: number;
  error: string;
}

export interface FirecrawlScrapeResponse {
  url: string;
  title: string;
  description: string;
  markdown: string;
  source: "firecrawl" | "http_fallback" | string;
  cached: boolean;
  credits_used: number;
  fetched_at: string;
  warning?: string;
}

export interface DeskWeatherHour {
  time: string;
  temp_f?: number | null;
  precip_prob?: number | null;
  weather_code: number;
  condition: string;
}

export interface DeskWeatherDay {
  date: string;
  temp_max_f?: number | null;
  temp_min_f?: number | null;
  precip_prob?: number | null;
  weather_code: number;
  condition: string;
  sunrise?: string | null;
  sunset?: string | null;
  uv_index_max?: number | null;
  wind_max_mph?: number | null;
}

export interface DeskWeatherResponse {
  location_label: string;
  city_query: string;
  latitude: number;
  longitude: number;
  timezone: string;
  temp_f: number;
  feels_like_f?: number | null;
  humidity_pct?: number | null;
  wind_mph?: number | null;
  wind_gusts_mph?: number | null;
  wind_dir?: string | null;
  dew_point_f?: number | null;
  cloud_cover_pct?: number | null;
  pressure_inhg?: number | null;
  uv_index?: number | null;
  precip_in?: number | null;
  sunrise?: string | null;
  sunset?: string | null;
  weather_code: number;
  condition: string;
  is_day: boolean;
  daily: DeskWeatherDay[];
  hourly?: DeskWeatherHour[];
  updated_at: string;
  source: string;
}

export interface DeskWindowDockRequest {
  title_hint?: string;
  monitor?: number;
  fullscreen?: boolean | null;
}

export interface DeskWindowDockResponse {
  ok: boolean;
  message: string;
  monitor_count: number;
  monitor_index: number;
  bounds?: { left: number; top: number; width: number; height: number } | null;
  fullscreen?: boolean | null;
}

export interface DeskLiveStreamPreset {
  id: string;
  title: string;
  channel_name: string;
  category: string;
  handle: string;
  url: string;
  fallback_channel_id?: string | null;
}

export interface DeskLiveStreamResolveRequest {
  preset_id?: string;
  url?: string;
  force?: boolean;
}

export interface DeskLiveStreamResolveResponse {
  title: string;
  channel_name: string;
  embed_url: string;
  watch_url: string;
  video_id?: string | null;
  channel_id?: string | null;
  is_live: boolean;
  source: string;
}

export interface SpotifyStatusResponse {
  configured: boolean;
  connected: boolean;
  client_id_masked: string;
  has_client_secret: boolean;
  redirect_uri: string;
  user_id: string;
  user_display_name: string;
  user_product: string;
  is_premium: boolean;
  user_image_url: string;
  scopes: string;
  can_modify_library?: boolean;
  updated_at: string;
}

export interface SpotifyConfigRequest {
  client_id: string;
  client_secret?: string;
  clear_client_secret?: boolean;
  redirect_uri?: string;
}

export interface SpotifyAuthUrlResponse {
  auth_url: string;
  redirect_uri: string;
  state: string;
}

export interface SpotifyDevice {
  id: string;
  name: string;
  type: string;
  is_active: boolean;
  is_restricted: boolean;
  volume_percent?: number | null;
}

export interface SpotifyTrackItem {
  id: string;
  uri: string;
  name: string;
  artists: string;
  album_name: string;
  album_art_url: string;
  duration_ms: number;
  external_url: string;
  item_type: string;
  played_at?: string;
}

export interface SpotifyPlaylistItem {
  id: string;
  uri: string;
  name: string;
  description: string;
  owner: string;
  track_count: number;
  image_url: string;
  external_url: string;
  pinned?: boolean;
}

export interface SpotifyArtistItem {
  id: string;
  uri: string;
  name: string;
  image_url: string;
  genres: string[];
  followers: number;
  external_url: string;
}

export interface SpotifyAlbumItem {
  id: string;
  uri: string;
  name: string;
  artists: string;
  release_date: string;
  total_tracks: number;
  image_url: string;
  external_url: string;
}

export interface SpotifyPlayerState {
  active: boolean;
  is_playing: boolean;
  progress_ms: number;
  duration_ms: number;
  shuffle_state: boolean;
  repeat_state: "off" | "context" | "track";
  timestamp_ms: number;
  device: SpotifyDevice | null;
  item: SpotifyTrackItem | null;
}

export interface SpotifyControlRequest {
  action: "play" | "pause" | "next" | "previous" | "seek" | "volume" | "shuffle" | "repeat" | "transfer";
  device_id?: string;
  position_ms?: number;
  volume_percent?: number;
  shuffle?: boolean;
  repeat?: "off" | "context" | "track";
  context_uri?: string;
  uris?: string[];
  offset_position?: number;
  play_on_transfer?: boolean;
}

export interface SpotifySearchResponse {
  artists: SpotifyArtistItem[];
  tracks: SpotifyTrackItem[];
  playlists: SpotifyPlaylistItem[];
  albums: SpotifyAlbumItem[];
}

export interface SpotifyQueueResponse {
  currently_playing: SpotifyTrackItem | null;
  queue: SpotifyTrackItem[];
}

export interface SpotifyAlbumTracksResponse {
  album: SpotifyAlbumItem | null;
  items: SpotifyTrackItem[];
}

export interface SpotifyLyricLine {
  time_ms: number;
  text: string;
}

export interface SpotifyLyricsResponse {
  found: boolean;
  instrumental: boolean;
  synced: boolean;
  synced_lines: SpotifyLyricLine[];
  plain_lyrics: string;
  track_name: string;
  artist_name: string;
  source: string;
}

export interface SpotifyMusicVideoCandidate {
  video_id: string;
  title: string;
  channel_name: string;
  embed_url: string;
  watch_url: string;
  thumbnail_url: string;
  embeddable?: boolean;
}

export interface SpotifyMusicVideoResponse {
  found: boolean;
  video_id: string;
  title: string;
  channel_name: string;
  embed_url: string;
  watch_url: string;
  thumbnail_url: string;
  embeddable?: boolean;
  candidates?: SpotifyMusicVideoCandidate[];
}

export interface ServerHealthResponse {
  status: string;
  pid: number;
  boot_id: string;
  started_at: string;
  uptime_sec: number;
}

export interface ServerLastActionMeta {
  action: "restart" | "rebuild" | "stop" | string;
  port: number;
  force: boolean;
  requested_at: string;
  previous_pid: number;
  previous_boot_id: string;
}

export interface ServerStatusResponse {
  status: string;
  pid: number;
  boot_id: string;
  started_at: string;
  uptime_sec: number;
  port: number;
  lan_url: string;
  python_version: string;
  platform: string;
  scheduler_running: boolean;
  active_jobs: string[];
  manage_script_available: boolean;
  supports_restart: boolean;
  last_control_action?: ServerLastActionMeta | null;
}

export interface ServerLogsResponse {
  stdout: string[];
  stderr: string[];
  control?: string[];
  stdout_path: string;
  stderr_path: string;
  control_path?: string;
}

export interface ServerActionResponse {
  ok: boolean;
  action: "restart" | "rebuild" | "stop" | string;
  port: number;
  previous_boot_id: string;
  previous_pid: number;
  message: string;
}

export interface SchedulerControlResponse {
  ok: boolean;
  action: "start" | "stop" | string;
  scheduler_running: boolean;
  message: string;
}

export interface AlphaLockStatus {
  enabled: boolean;
  unlocked: boolean;
}

export interface AlphaTrustedDevice {
  ip: string;
  label: string;
}

export interface AlphaLockSettingsResponse {
  enabled: boolean;
  bypass_localhost: boolean;
  trusted_ips?: AlphaTrustedDevice[];
  client_ip?: string;
}

export interface DailyBriefingEditorialNote {
  date_et: string;
  headline: string;
  deck: string;
  body: string;
  bullets: string[];
  generated_at: string;
  model: string;
  provider: string;
  alpha_locked: boolean;
  cached?: boolean;
}

export interface DailyBriefingResponse {
  meta: {
    generated_at: string;
    date_et?: string;
    date_label: string;
    greeting: string;
    alpha_locked: boolean;
    telegram_ready: boolean;
  };
  alpha: {
    enabled: boolean;
    locked: boolean;
    regime?: string;
    indices?: Array<{
      symbol: string;
      name: string;
      price: number | null;
      change_pct: number | null;
    }>;
    commodities?: Array<{
      symbol: string;
      name: string;
      price: number | null;
      change_pct: number | null;
    }>;
    tactical?: {
      composite_score?: number | null;
      regime?: string;
    } | null;
    portfolio?: {
      total_value: number;
      cash: number;
      day_pnl: number;
      day_pnl_pct: number | null;
      holding_count: number;
      top_movers: Array<{
        symbol: string;
        price: number | null;
        change_pct: number | null;
      }>;
    };
    playbook?: {
      holdings_count: number;
      max_holdings: number;
      holdings_cap_status: string;
      permanent_cash_buffer_usd: number;
      deployable_cash_usd: number;
      beta_band_status: string;
      breach_count: number;
      breaches: string[];
    } | null;
    macro?: {
      quadrant?: string | null;
      regime_label?: string | null;
      drift_label?: string | null;
      exposure_status?: string | null;
      tailwind_weight_pct?: number | null;
      headwind_weight_pct?: number | null;
    } | null;
    prebuy?: {
      in_buy_zone_count: number;
      in_buy_zone: Array<{
        symbol: string;
        current_price: number | null;
        target_price: number | null;
        distance_pct: number | null;
        planned_amount?: number | null;
      }>;
    };
  };
  briefcase: {
    enabled: boolean;
    global_brief: {
      headline: string;
      summary: string;
      alert_level: string;
      generated_at: string;
    } | null;
    osint_triage: {
      cluster_count: number;
      watch_alert_count: number;
      summary: string;
      generated_at: string;
    } | null;
    theater_deltas: Array<{
      theater: string;
      escalation_score: number;
      delta: number;
      high_crit_count: number;
      article_count: number;
      metric_date: string;
    }>;
    top_headlines?: Array<{
      title: string;
      source: string;
      theater: string;
      severity: string;
      url: string;
    }>;
    watch_rules_count: number;
    domestic_headline: string;
    domestic_updated_at: string | null;
  };
  chef: {
    enabled: boolean;
    today_meals: Array<{
      id: number;
      plan_date: string;
      meal_slot: string;
      recipe_id: number | null;
      title: string;
      servings: number;
      prep_reminder_time: string;
      prep_reminder_text: string;
    }>;
    tomorrow_meals: Array<{
      id: number;
      plan_date: string;
      meal_slot: string;
      recipe_id: number | null;
      title: string;
      servings: number;
      prep_reminder_time: string;
      prep_reminder_text: string;
    }>;
    expiring_pantry: Array<{
      id: number;
      name: string;
      location: string;
      quantity_text: string;
      expires_on: string | null;
      days_until_expiry: number | null;
      expiry_status: string;
    }>;
    hopper_active?: Array<{
      id: number;
      recipe_id: number | null;
      title: string;
      use_first: boolean;
      plan_date: string;
      servings: number;
      groceries_synced: boolean;
      total_minutes?: number | null;
    }>;
    hopper_count?: number;
    hopper_unsynced_count?: number;
    pantry_count: number;
    expiring_soon_count: number;
    unchecked_groceries_count: number;
  };
  watchroom: {
    enabled: boolean;
    favorite_teams_count: number;
    live_games: Array<{
      id: string;
      league: string;
      name: string;
      status_detail: string;
      broadcasts: string[];
    }>;
    upcoming_games: Array<{
      id: string;
      league: string;
      name: string;
      status_detail: string;
      broadcasts: string[];
    }>;
    queue_items: Array<{
      id: number;
      title: string;
      media_type: string;
      status: string;
      year: string | number | null;
      services: string[];
    }>;
    slate_loaded: boolean;
  };
  [extraSection: string]: unknown;
  trips?: {
    enabled: boolean;
    upcoming: Array<{
      id: number;
      name: string;
      destination_city: string;
      destination_state: string;
      start_date: string;
      end_date: string;
      days_until: number;
    }>;
    bucket_count?: number;
    bucket_next?: Array<{
      id: number;
      title: string;
      destination_city: string;
      destination_state: string;
      target_season: string;
      est_days: number;
      priority: string;
    }>;
    completed_count?: number;
  };
  photos?: {
    enabled: boolean;
    total_photos: number;
    on_this_day_count?: number;
    featured: {
      id: number;
      mode: "on_this_day" | "featured" | string;
      years_ago: number | null;
      filename: string;
      captured_date: string;
      location_label: string;
      ai_caption: string;
      favorite: boolean;
      thumb_url: string;
    } | null;
  };
  games?: {
    enabled: boolean;
    total_games: number;
    daily_streak: number;
    played_today: string[];
    recent_game: {
      game_type: string;
      title: string;
      outcome: string;
      completed_at: string;
    } | null;
    daily_puzzles: Array<{
      id: string;
      label: string;
      hash: string;
      played_today: boolean;
    }>;
  };
  editorial?: DailyBriefingEditorialNote | null;
  great_reads?: DailyBriefingGreatReads;
  suite: {
    nudges: Array<{
      id: number;
      category: string;
      severity: string;
      title: string;
      body: string;
      action_hash: string;
      created_at: string;
    }>;
    jobs: {
      total_jobs: number;
      enabled_jobs: number;
      running_jobs: string[];
      errored_jobs: Array<{ id: string; name: string; error: string }>;
      batch_gpu_lane_paused: boolean;
    };
    tasks?: {
      open_count: number;
      overdue_count: number;
      due_today_count: number;
      upcoming_count: number;
      todo_count: number;
      pinned_today_count?: number;
      pinned_today_items?: Array<{
        id: number;
        title: string;
        due_at: string | null;
        is_overdue?: boolean;
        priority?: number;
        app_tag?: string;
        recurrence?: string;
        pinned_today?: boolean;
      }>;
      top_three_items?: Array<{
        id: number;
        title: string;
        due_at: string | null;
        is_overdue?: boolean;
        priority?: number;
        app_tag?: string;
        recurrence?: string;
        pinned_today?: boolean;
      }>;
      overdue_items: Array<{
        id: number;
        title: string;
        due_at: string | null;
        is_overdue: boolean;
        priority?: number;
        app_tag?: string;
        pinned_today?: boolean;
      }>;
      due_today_items: Array<{
        id: number;
        title: string;
        due_at: string | null;
        is_overdue: boolean;
        priority?: number;
        app_tag?: string;
        pinned_today?: boolean;
      }>;
      upcoming_items: Array<{
        id: number;
        title: string;
        due_at: string | null;
        is_overdue: boolean;
        priority?: number;
        app_tag?: string;
        pinned_today?: boolean;
      }>;
      todos: Array<{
        id: number;
        title: string;
        due_at: string | null;
        priority?: number;
        app_tag?: string;
        pinned_today?: boolean;
      }>;
    };
  };
}

export interface GreatReadArticle {
  id: string;
  title: string;
  deck: string;
  url: string;
  source: string;
  kicker: string;
  topic?: string;
  author: string;
  published_at: string;
  image_url: string;
  read_minutes: number;
  saved?: boolean;
  read?: boolean;
  saved_at?: string;
}

export interface GreatReadReaderBlock {
  type: "h2" | "h3" | "p" | "blockquote" | string;
  text: string;
}

export interface GreatReadTldr {
  headline_takeaway: string;
  bullets: string[];
  why_it_matters: string;
  model?: string;
  provider?: string;
  generated_at?: string;
  cached?: boolean;
}

export interface GreatReadReaderResponse {
  id: string;
  title: string;
  deck: string;
  url: string;
  source: string;
  kicker: string;
  topic: string;
  author: string;
  published_at: string;
  lead_image: string;
  read_minutes: number;
  word_count: number;
  blocks: GreatReadReaderBlock[];
  tldr?: GreatReadTldr | null;
  cached?: boolean;
}

export interface DailyBriefingGreatReads {
  featured: GreatReadArticle | null;
  more_reads: GreatReadArticle[];
  articles?: GreatReadArticle[];
  saved_articles?: GreatReadArticle[];
  saved_count?: number;
  read_count?: number;
  pool_count: number;
  cursor: number;
  fetched_at: string | null;
  stale: boolean;
}

export interface DailyBriefingSpokenScriptResponse {
  date_et: string;
  alpha_locked: boolean;
  script: string;
}

export interface DailyBriefingTelegramResponse {
  ok: boolean;
  skipped: string;
  sent_chunks: number;
  preview: string;
}

export interface SystemCpuVitals {
  percent: number;
  freq_ghz: number | null;
  cores_logical: number | null;
}

export interface SystemMemoryVitals {
  used_gb: number;
  total_gb: number;
  percent: number;
}

export interface SystemGpuVitals {
  name: string;
  short_name: string;
  util_pct: number;
  temp_c: number | null;
  vram_used_gb: number;
  vram_total_gb: number;
  vram_pct: number;
  power_w: number | null;
  power_limit_w: number | null;
}

export interface SystemDiskVitals {
  label: string;
  mountpoint: string;
  used_gb: number;
  total_gb: number;
  free_gb: number;
  percent: number;
}

export interface SystemDiskIoVitals {
  read_mb_s: number | null;
  write_mb_s: number | null;
}

export interface SystemNetworkVitals {
  name: string;
  send_kbps: number;
  recv_kbps: number;
}

export interface SystemOllamaModelVitals {
  name: string;
  vram_gb: number | null;
  gpu_pct: number | null;
  context_length: number | null;
  expires_at: string | null;
}

export interface SystemOllamaNodeVitals {
  enabled: boolean;
  url: string;
  host_label: string;
  reachable: boolean;
  configured_model: string;
  loaded_models: SystemOllamaModelVitals[];
}

export interface SystemVitalsResponse {
  sampled_at: string;
  cpu: SystemCpuVitals;
  memory: SystemMemoryVitals;
  gpu: SystemGpuVitals | null;
  disks: SystemDiskVitals[];
  disk_io: SystemDiskIoVitals | null;
  network: SystemNetworkVitals | null;
  ollama: SystemOllamaNodeVitals | null;
}

export interface OmnisearchResultItem {
  id: string;
  kind: string;
  app_id: string;
  title: string;
  subtitle: string;
  badge: string;
  hash: string;
  action?: string;
  meta?: Record<string, unknown>;
}

export interface OmnisearchResponse {
  query: string;
  alpha_unlocked: boolean;
  results: OmnisearchResultItem[];
  counts: Record<string, number>;
}

export interface QuickActionResponse {
  ok: boolean;
  action: string;
  message: string;
  [key: string]: unknown;
}

export interface ClipItem {
  id: number;
  url: string;
  domain: string;
  title: string;
  excerpt: string;
  image_url: string;
  note: string;
  clip_type: string;
  suggested_app: string;
  tags: string[];
  routed_to: string;
  routed_ref: string;
  archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface ClipRouteResponse {
  clip: ClipItem;
  navigate_hash: string;
  prefill_url?: string;
  prefill_query?: string;
  message: string;
}

export interface BackupVaultConfig {
  enabled: boolean;
  backup_dir: string;
  daily_keep: number;
  weekly_keep: number;
  include_catalogs: boolean;
  rsync_target: string;
  interval_hours: number;
  last_run_at: string;
  last_status: string;
  last_error: string;
  last_snapshot_id: string;
  last_rsync_status: string;
}

export interface BackupDatabaseInfo {
  name: string;
  path: string;
  size_bytes: number;
  tier: "active" | "catalog" | string;
}

export interface BackupSnapshotFile {
  name: string;
  tier: string;
  raw_bytes: number;
  gz_bytes: number;
  sha256: string;
  integrity: string;
}

export interface BackupSnapshotSummary {
  snapshot_id: string;
  created_at: string;
  include_catalogs: boolean;
  total_raw_bytes: number;
  total_gz_bytes: number;
  integrity_ok: boolean;
  files: BackupSnapshotFile[];
  pruned?: string[];
  rsync_status?: string;
}

export interface BackupVaultStatusResponse {
  config: BackupVaultConfig;
  databases: BackupDatabaseInfo[];
  active_db_bytes: number;
  catalog_db_bytes: number;
  snapshots: BackupSnapshotSummary[];
  external_atlas_timer_active?: boolean;
}

export interface AtlasScraperHealthResponse {
  configured: boolean;
  url: string;
  reachable: boolean;
  chrome_available: boolean;
  searxng_reachable: boolean;
  rsshub_reachable: boolean;
}

export interface BackupVerifyResponse {
  snapshot_id: string;
  ok: boolean;
  checked_at: string;
  files: Array<{ name: string; ok: boolean; integrity?: string; sha256_ok?: boolean; error?: string }>;
}

export interface McpConfigResponse {
  python_path: string;
  script_path: string;
  read_only_config: Record<string, unknown>;
  read_write_config: Record<string, unknown>;
  read_only_tools: string[];
  write_tools: string[];
}

export interface HiFiRadioNowPlayingItem {
  artist: string;
  title: string;
  album?: string;
  listeners?: number;
}

export type HiFiRadioNowPlayingMap = Record<string, HiFiRadioNowPlayingItem>;
