import type React from "react";

export type AppId = "stocks" | "essays" | "baseball" | "chef" | "photos" | "sitroom" | "watchroom" | "trips" | "games" | "sidequest";

export interface AppNavItem {
  id: string;
  label: string;
  hash: string;
  icon: React.ReactNode;
}

export interface AppShellProps {
  activeTab: string;
  hash: string;
  onNavigateHash: (hash: string) => void;
}

export interface AppManifest {
  id: AppId;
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
  default_enabled: boolean;
}

export interface RegisteredJobMeta {
  id: string;
  app_id: string;
  name: string;
  description: string;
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
  home_city?: string;
  home_airport?: string;
  enabled_apps: Record<string, boolean>;
  background_jobs: Record<string, boolean>;
  job_intervals_sec?: Record<string, number>;
  chef_flux_batch_size?: number;
  chef_flux_gpu_batch_size?: number;
  photos_vision_batch_size?: number;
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
  home_city?: string;
  home_airport?: string;
  enabled_apps?: Record<string, boolean>;
  background_jobs?: Record<string, boolean>;
  job_intervals_sec?: Record<string, number>;
  chef_flux_batch_size?: number;
  chef_flux_gpu_batch_size?: number;
  photos_vision_batch_size?: number;
  market_refresh_schedule?: Partial<MarketRefreshScheduleConfig>;
}

export interface DeskWeatherDay {
  date: string;
  temp_max_f?: number | null;
  temp_min_f?: number | null;
  precip_prob?: number | null;
  weather_code: number;
  condition: string;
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
  weather_code: number;
  condition: string;
  is_day: boolean;
  daily: DeskWeatherDay[];
  updated_at: string;
  source: string;
}

export interface DeskAskMessage {
  role: "user" | "assistant";
  text: string;
  model_used?: string;
}

export interface DeskAskRequest {
  question: string;
  history?: { role: "user" | "assistant"; text: string }[];
  provider?: "auto" | "local" | "cloud";
}

export interface DeskAskResponse {
  answer: string;
  model_used: string;
  provider_used: string;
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
  stdout_path: string;
  stderr_path: string;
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
