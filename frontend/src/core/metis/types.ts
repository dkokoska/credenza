export interface MetisConfig {
  enabled: boolean;
  voice: "Aoede" | "Puck" | "Charon" | "Kore" | "Fenrir" | string;
  wake_word_default_on: boolean;
  auto_sleep_silence_sec: number;
  chime_enabled: boolean;
  spoken_desk_alerts: boolean;
  quiet_hours_enabled: boolean;
  quiet_hours_start: number;
  quiet_hours_end: number;
  quiet_hours_flash_mode?: "silent" | "audible" | "block";
  sleep_until?: string;
  sleep_prev_mood?: string;
  proactive_morning_brief: boolean;
  morning_brief_hour: number;
  proactive_nooner?: boolean;
  nooner_hour?: number;
  nooner_telegram_voice?: boolean;
  proactive_close_wrap: boolean;
  close_wrap_hour: number;
  proactive_prebuy_alerts: boolean;
  proactive_holding_alerts: boolean;
  proactive_sports_alerts: boolean;
  proactive_email_morning_digest: boolean;
  telegram_nudge_filter: "all" | "high_and_briefs" | "off" | string;
  reply_style?: MetisReplyStyle | string;
  web_search_enabled?: boolean;
  tts_engine?: "auto" | "orpheus" | "kokoro" | string;
  orpheus_url?: string;
  orpheus_voice?: string;
  tts_voice?: string;
  tts_speed?: number;
  tts_auto_speak?: boolean;
  auto_memory_enabled?: boolean;
  avatar_mode?: "3d" | "hybrid" | "orb" | "portrait" | string;
  ambient_mood?: MetisAmbientMood;
  gmail_enabled: boolean;
  gmail_auth_mode: "app_password" | "oauth2" | string;
  gmail_address: string;
  gmail_app_password_configured: boolean;
  gmail_app_password_masked: string;
  gmail_client_id: string;
  gmail_client_secret_configured: boolean;
  gmail_client_secret_masked: string;
  gmail_oauth_connected: boolean;
  telegram_enabled: boolean;
  telegram_bot_token_configured: boolean;
  telegram_bot_token_masked: string;
  telegram_bot_username: string;
  telegram_allowed_chat_id: string;
  telegram_chat_label: string;
}

export interface MetisConfigUpdate {
  enabled?: boolean;
  voice?: string;
  wake_word_default_on?: boolean;
  auto_sleep_silence_sec?: number;
  chime_enabled?: boolean;
  spoken_desk_alerts?: boolean;
  quiet_hours_enabled?: boolean;
  quiet_hours_start?: number;
  quiet_hours_end?: number;
  quiet_hours_flash_mode?: "silent" | "audible" | "block";
  sleep_until?: string;
  sleep_prev_mood?: string;
  proactive_morning_brief?: boolean;
  morning_brief_hour?: number;
  proactive_nooner?: boolean;
  nooner_hour?: number;
  nooner_telegram_voice?: boolean;
  proactive_close_wrap?: boolean;
  close_wrap_hour?: number;
  proactive_prebuy_alerts?: boolean;
  proactive_holding_alerts?: boolean;
  proactive_sports_alerts?: boolean;
  proactive_email_morning_digest?: boolean;
  telegram_nudge_filter?: string;
  reply_style?: MetisReplyStyle | string;
  web_search_enabled?: boolean;
  tts_engine?: "auto" | "orpheus" | "kokoro" | string;
  orpheus_url?: string;
  orpheus_voice?: string;
  tts_voice?: string;
  tts_speed?: number;
  tts_auto_speak?: boolean;
  auto_memory_enabled?: boolean;
  avatar_mode?: "3d" | "hybrid" | "orb" | "portrait" | string;
  ambient_mood?: MetisAmbientMood;
  gmail_enabled?: boolean;
  gmail_auth_mode?: string;
  gmail_address?: string;
  gmail_app_password?: string;
  clear_gmail_app_password?: boolean;
  gmail_client_id?: string;
  gmail_client_secret?: string;
  clear_gmail_client_secret?: boolean;
  telegram_enabled?: boolean;
  telegram_bot_token?: string;
  clear_telegram_bot_token?: boolean;
  telegram_allowed_chat_id?: string;
}

export interface MetisNoonerMetric {
  label: string;
  value: string;
  tone: "pos" | "neg" | "warn" | "info" | "neutral" | string;
}

export interface MetisNoonerLink {
  label: string;
  href: string;
  external: boolean;
}

export interface MetisNoonerChapter {
  id: "markets" | "youtube" | "briefcase" | "desk" | string;
  title: string;
  accent: string;
  kicker: string;
  spoken_text: string;
  bullets: string[];
  metrics: MetisNoonerMetric[];
  links: MetisNoonerLink[];
  sources?: string[];
}

export interface MetisNoonerEdition {
  id: number;
  edition_date: string;
  is_weekend: boolean;
  title: string;
  headline: string;
  summary_md: string;
  spoken_script: string;
  chapters: MetisNoonerChapter[];
  sources: {
    youtube_count?: number;
    watch_count?: number;
    headline_count?: number;
    task_open_count?: number;
  };
  model_used: string;
  audio_duration_sec: number;
  audio_engine: string;
  has_audio: boolean;
  has_ogg: boolean;
  telegram_text_sent: boolean;
  telegram_voice_sent: boolean;
  played_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MetisNoonerSummaryItem {
  edition_date: string;
  is_weekend: boolean;
  title: string;
  headline: string;
  audio_duration_sec: number;
  played_at: string | null;
  created_at: string;
}

export interface MetisNoonerLatestResponse {
  edition: MetisNoonerEdition | null;
  today_date: string;
  has_today: boolean;
  ready_unplayed: boolean;
  recent: MetisNoonerSummaryItem[];
}

export interface MetisListenTranscriptChunk {
  id: string;
  ts: string;
  text: string;
  durationMs: number;
}

export interface MetisListenPin {
  id: number;
  edition_date: string;
  title: string;
  source_label: string;
  transcript: string;
  created_at: string;
}

export interface MetisTtsVoice {
  id: string;
  label: string;
  accent: string;
  lang: string;
}

export interface MetisTtsStatus {
  available: boolean;
  engine: string;
  engines?: string[];
  model?: string | null;
  precision?: string | null;
  default_voice: string;
  voices: MetisTtsVoice[];
  orpheus_voices?: MetisTtsVoice[];
  default_orpheus_voice?: string;
  default_orpheus_url?: string;
  device: string;
}

export interface MetisOrpheusProbeResponse {
  reachable: boolean;
  url: string;
  latency_ms: number;
  detail: string;
}

export interface MetisVrmStatus {
  has_custom_vrm: boolean;
  size_bytes: number;
  url: string | null;
}

export interface MetisMemory {
  id: number;
  category: string;
  title: string;
  content: string;
  importance: number;
  pinned: boolean;
  source: string;
  status?: "active" | "pending" | "dismissed" | string;
  entity_tags?: string;
  review_at?: string | null;
  reviewed_at?: string | null;
  recall_count?: number;
  last_recalled_at?: string | null;
  contradicts_id?: number | null;
  created_at: string;
  updated_at: string;
}

export interface MetisPendingAction {
  id: number;
  action_type: "send_external_email" | "portfolio_trade" | "portfolio_cash" | string;
  title: string;
  summary: string;
  payload: Record<string, unknown>;
  status: "pending" | "approved" | "rejected" | string;
  source_channel: string;
  result_text: string;
  created_at: string;
  resolved_at?: string | null;
}

export interface MetisNudge {
  id: number;
  dedup_key?: string | null;
  category: string;
  severity: string;
  title: string;
  body: string;
  action_hash: string;
  read: boolean;
  spoken: boolean;
  dismissed?: boolean;
  thread_id?: number | null;
  delivered_channels: string;
  user_rating?: number | null;
  created_at: string;
}

export interface MetisArcadeSession {
  id: number;
  mode: "trivia_duel" | "twenty_questions" | "tactical_riddle" | "parlor_hint" | string;
  topic: string;
  status: string;
  score_user: number;
  score_metis: number;
  round_num: number;
  prompt_text: string;
  choices: string[];
  last_feedback: string;
  hints_used: number;
  updated_at: string;
}

export interface MetisDeskTimerState {
  status: "idle" | "running" | "paused" | "done" | string;
  duration_sec: number;
  remaining_ms: number;
  remaining_formatted: string;
  ends_at_epoch_ms?: number | null;
  label: string;
  muted: boolean;
  run_id: number;
  notified_done: boolean;
  version: number;
  updated_at: string;
}

export interface MetisDeskPadState {
  content: string;
  version: number;
  updated_at: string;
  updated_by: string;
  char_count?: number;
  line_count?: number;
}

export interface MetisUiCommand {
  seq?: number;
  created_at?: string;
  type:
    | "navigate_main"
    | "set_desk_mode"
    | "sidequest_map"
    | "desk_timer"
    | "desk_pad"
    | "mood_changed"
    | "mood_drop"
    | string;
  hash?: string;
  target_screen?: string;
  mode?: "desk" | "video" | "music" | "frame" | "sidequest" | string;
  video_preset?: string;
  frame_source?: string;
  action?: string;
  gameId?: string;
  pinId?: string;
  label?: string;
  categories?: string[];
  openFinder?: boolean;
  timer?: MetisDeskTimerState;
  pad?: MetisDeskPadState;
  mood?: MetisAmbientMood;
  latest?: MetisMoodDrop | null;
  drop?: MetisMoodDrop | null;
  task?: MetisTask | null;
  deleted_id?: number;
  title?: string;
  body?: string;
  chime?: boolean;
}

export interface MetisTask {
  id: number;
  title: string;
  notes: string;
  status: "open" | "done" | string;
  kind: "reminder" | "todo" | string;
  due_at: string | null;
  is_overdue: boolean;
  priority?: number;
  app_tag?: string;
  recurrence?: string;
  pinned_today?: boolean;
  next_task?: MetisTask | null;
  notified_at: string | null;
  completed_at: string | null;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface MetisTaskRollupSummary {
  open_count: number;
  overdue_count: number;
  due_today_count: number;
  upcoming_count: number;
  todo_count: number;
  pinned_today_count?: number;
  pinned_today_items?: MetisTask[];
  top_three_items?: MetisTask[];
  overdue_items: MetisTask[];
  due_today_items: MetisTask[];
  upcoming_items: MetisTask[];
  todos: MetisTask[];
}

export interface MetisActionCard {
  id: string;
  title: string;
  subtitle?: string;
  badge?: string;
  meta?: string;
  url?: string;
  action_hash?: string;
  kind?: "task" | string;
  task_id?: number;
  task?: MetisTask;
}

export interface MetisPhrase {
  id: number;
  label: string;
  prompt: string;
  app_scope: string;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export type MetisReplyStyle = "crisp" | "detailed";

export interface MetisToolStep {
  call_id?: string;
  tool: string;
  status: "ok" | "error" | "running" | string;
  summary: string;
  duration_ms?: number;
}

export type MetisSpeedMode = "fast" | "web" | "deep";

export interface MetisTurnTimings {
  total_ms: number;
  llm_ms: number;
  tools_ms: number;
  llm_calls: number;
  tools_count: number;
  tools_offered: number;
  speed_mode: MetisSpeedMode | string;
  streamed: boolean;
}

export interface MetisStreamEvent {
  event: "status" | "tool_done" | "delta" | "done" | "error";
  data: unknown;
}

export interface MetisThreadMessage {
  id: number;
  thread_id: number;
  role: "user" | "assistant";
  content: string;
  tool_steps: MetisToolStep[];
  cards: MetisActionCard[];
  quick_replies?: string[];
  model: string;
  created_at: string;
  timings?: MetisTurnTimings;
}

export interface MetisThreadSummary {
  id: number;
  app_id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface MetisStateResponse {
  config: MetisConfig;
  ambient_mood?: MetisAmbientMood;
  latest_mood_drop?: MetisMoodDrop | null;
  in_quiet_hours: boolean;
  manual_sleeping?: boolean;
  sleep_until?: string;
  timer?: MetisDeskTimerState;
  desk_pad?: MetisDeskPadState;
  pending_actions: MetisPendingAction[];
  pending_count: number;
  nudges: MetisNudge[];
  unread_nudge_count: number;
  memories: MetisMemory[];
  pending_memories?: MetisMemory[];
  pending_memory_count?: number;
  due_decisions?: MetisMemory[];
  tts_status?: MetisTtsStatus;
  tasks?: MetisTask[];
  task_summary?: MetisTaskRollupSummary;
  open_task_count?: number;
  phrases?: MetisPhrase[];
  active_game: MetisArcadeSession | null;
  cmd_seq: number;
  commands: MetisUiCommand[];
}

export interface MetisChatResponse {
  reply: string;
  quick_replies?: string[];
  model: string;
  thread_id: number;
  thread: MetisThreadSummary;
  message: MetisThreadMessage;
  tool_steps: MetisToolStep[];
  cards: MetisActionCard[];
  ui_commands: MetisUiCommand[];
  pending_actions: MetisPendingAction[];
  active_game: MetisArcadeSession | null;
  timings?: MetisTurnTimings;
}

export interface MetisArcadeResponse {
  status: string;
  correct?: boolean;
  message: string;
  game: MetisArcadeSession | null;
}

export interface MetisLocalAudioResponse {
  mode: "chat" | "memo";
  transcript: string;
  audio_model: string;
  chat?: MetisChatResponse;
  memory?: MetisMemory;
}

export interface MetisCaptureResponse {
  ok: boolean;
  target: "memory" | "stock_notes";
  memory?: MetisMemory;
  symbol?: string;
  notes?: string;
}

export type DebateMode = "stock" | "briefcase" | "open";
export type DebateSpeaker = "metis" | "opponent" | "user";

export interface DebateFoil {
  id: "contrarian" | "realist" | "futurist" | string;
  name: string;
  subtitle: string;
  accent: "rose" | "amber" | "violet" | string;
  kokoro_voice: string;
  orpheus_voice: string;
  avatar_url: string;
  default_stance: string;
}

export interface DebateStockLauncher {
  symbol: string;
  name: string;
  price: number | null;
  change_pct: number | null;
  composite_score: number | null;
  signal_tier: string;
  is_holding: boolean;
}

export interface DebateTheaterLauncher {
  theater: string;
  name: string;
  headline: string;
  threat_level: string;
}

export interface DebateLaunchersResponse {
  foils: DebateFoil[];
  stocks: DebateStockLauncher[];
  theaters: DebateTheaterLauncher[];
  alpha_unlocked: boolean;
}

export interface DebateTurn {
  id: string;
  turn_index: number;
  speaker: DebateSpeaker;
  speaker_name: string;
  text: string;
  key_point?: string;
}

export interface DebateVerdict {
  headline: string;
  metis_takeaway: string;
  opponent_takeaway: string;
  key_watchpoint: string;
}

export interface DebateStartResponse {
  title: string;
  mode: DebateMode;
  topic: string;
  foil: DebateFoil;
  metis_stance: string;
  opponent_stance: string;
  turns: DebateTurn[];
  context_summary: string;
  sources: string[];
  model_used: string;
}

export interface DebateContinueResponse {
  turns: DebateTurn[];
  model_used: string;
}

export interface DebateVerdictResponse {
  turns: DebateTurn[];
  verdict: DebateVerdict;
  model_used: string;
}

export interface DebateStageState {
  active: boolean;
  foil: DebateFoil | null;
  topic: string;
  title: string;
  metisStance: string;
  opponentStance: string;
  activeSpeaker: "metis" | "opponent" | null;
  isGenerating: boolean;
  currentPoint: string;
  statusLabel: string;
}

export interface SavedDebateSummary {
  id: number;
  title: string;
  mode: DebateMode;
  topic: string;
  symbol: string;
  theater: string;
  foil_id: string;
  foil: DebateFoil;
  metis_stance: string;
  opponent_stance: string;
  turn_count: number;
  has_verdict: boolean;
  verdict_headline: string;
  memory_saved: boolean;
  telegram_sent: boolean;
  model_used: string;
  created_at: string;
  updated_at: string;
}

export interface SavedDebateDetail extends SavedDebateSummary {
  turns: DebateTurn[];
  verdict: DebateVerdict | null;
  context_summary: string;
  sources: string[];
}

export interface DebatePrefill {
  seq: number;
  mode: DebateMode;
  topic?: string;
  symbol?: string;
  theater?: string;
  foil_id?: string;
}

export type MetisAmbientMood = "lively" | "calm" | "war_room" | "socratic" | "radio_dj" | "silent";

export interface MetisMoodInfo {
  id: MetisAmbientMood;
  label: string;
  tagline: string;
  accent: string;
  cooldown_minutes: number;
  tts_speed_mult: number;
  auto_speak: boolean;
}

export interface MetisMoodDrop {
  id: number;
  mood: MetisAmbientMood | string;
  kind: string;
  headline: string;
  spoken_text: string;
  dedup_key: string;
  action_hash: string;
  debate_hash: string;
  thumbnail_url?: string;
  chime_kind: string;
  speak_allowed: boolean;
  created_at: string;
}

export interface MetisMoodStateResponse {
  mood: MetisAmbientMood;
  catalog: MetisMoodInfo[];
  latest: MetisMoodDrop | null;
  recent: MetisMoodDrop[];
}

export interface MetisMoodHeartbeatResponse extends MetisMoodStateResponse {
  dropped: boolean;
  drop?: MetisMoodDrop;
  reason?: string;
  next_eligible_sec?: number;
}

export type MetisBroadcastShowId = "nooner" | "nightcap" | "roundtable" | "collector";

export interface MetisShowCatalogItem {
  id: Exclude<MetisBroadcastShowId, "nooner">;
  label: string;
  schedule: string;
  accent: string;
  tts_speed_mult: number;
  two_voice: boolean;
  description: string;
}

export interface MetisShowDialogueTurn {
  speaker: "metis" | "opponent";
  name: string;
  text: string;
}

export interface MetisShowChapter extends MetisNoonerChapter {
  dialogue?: MetisShowDialogueTurn[];
}

export interface MetisShowEdition extends Omit<MetisNoonerEdition, "is_weekend" | "chapters"> {
  show_id: Exclude<MetisBroadcastShowId, "nooner">;
  is_weekend?: boolean;
  foil_id?: string;
  foil?: {
    id: string;
    name: string;
    subtitle: string;
    accent: string;
    avatar_url: string;
    kokoro_voice: string;
    orpheus_voice: string;
  };
  chapters: MetisShowChapter[];
}

export interface MetisShowLatestResponse {
  show: MetisShowCatalogItem;
  edition: MetisShowEdition | null;
  today_date: string;
  has_today: boolean;
  ready_unplayed: boolean;
  recent: MetisNoonerSummaryItem[];
}

export interface MetisCoWatchFootnote {
  id: string;
  dedup_key: string;
  kind: "ticker" | "theater" | "claim" | "fact" | string;
  title: string;
  body: string;
  spoken_text: string;
  badge: string;
  action_hash: string;
  debate_hash: string;
  created_at: string;
}

export interface MetisCoWatchAnalyzeResponse {
  footnotes: MetisCoWatchFootnote[];
  matched_tickers: string[];
  matched_theaters: string[];
}
