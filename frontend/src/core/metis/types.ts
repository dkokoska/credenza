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
  proactive_morning_brief: boolean;
  morning_brief_hour: number;
  proactive_close_wrap: boolean;
  close_wrap_hour: number;
  proactive_prebuy_alerts: boolean;
  proactive_holding_alerts: boolean;
  proactive_sports_alerts: boolean;
  proactive_email_morning_digest: boolean;
  telegram_nudge_filter: "all" | "high_and_briefs" | "off" | string;
  reply_style?: MetisReplyStyle | string;
  web_search_enabled?: boolean;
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
  proactive_morning_brief?: boolean;
  morning_brief_hour?: number;
  proactive_close_wrap?: boolean;
  close_wrap_hour?: number;
  proactive_prebuy_alerts?: boolean;
  proactive_holding_alerts?: boolean;
  proactive_sports_alerts?: boolean;
  proactive_email_morning_digest?: boolean;
  telegram_nudge_filter?: string;
  reply_style?: MetisReplyStyle | string;
  web_search_enabled?: boolean;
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

export interface MetisMemory {
  id: number;
  category: string;
  title: string;
  content: string;
  importance: number;
  pinned: boolean;
  source: string;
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
  type: "navigate_main" | "set_desk_mode" | "sidequest_map" | "desk_timer" | "desk_pad" | string;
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
  in_quiet_hours: boolean;
  timer?: MetisDeskTimerState;
  desk_pad?: MetisDeskPadState;
  pending_actions: MetisPendingAction[];
  pending_count: number;
  nudges: MetisNudge[];
  unread_nudge_count: number;
  memories: MetisMemory[];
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
