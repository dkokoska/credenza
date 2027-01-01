export interface ReelStatusResponse {
  has_api_key: boolean;
  api_key_masked: string;
  api_key_source: string;
  has_oauth_client: boolean;
  oauth_client_id_masked: string;
  oauth_redirect_uri: string;
  oauth_connected: boolean;
  oauth_account_title?: string | null;
  oauth_account_handle?: string | null;
  oauth_account_id?: string | null;
  sponsorblock_enabled: boolean;
  sponsorblock_categories: string[];
  hide_shorts_default: boolean;
  include_credenza_channels: boolean;
  last_feed_sync_at?: string | null;
  last_oauth_sync_at?: string | null;
  quota_date: string;
  quota_used_today: number;
  quota_daily_limit: number;
  quota_remaining: number;
  folder_count: number;
  channel_count: number;
  video_count: number;
  unwatched_count: number;
  queue_count: number;
  brief_count: number;
}

export interface ReelSettingsUpdate {
  api_key?: string;
  clear_api_key?: boolean;
  oauth_client_id?: string;
  oauth_client_secret?: string;
  clear_oauth_client?: boolean;
  oauth_redirect_uri?: string;
  sponsorblock_enabled?: boolean;
  sponsorblock_categories?: string[];
  hide_shorts_default?: boolean;
  include_credenza_channels?: boolean;
  quota_daily_limit?: number;
}

export interface ReelFolderItem {
  id: number;
  name: string;
  color: string;
  sort_order: number;
  created_at: string;
  channel_count: number;
  unwatched_count?: number;
}

export interface ReelChannelItem {
  channel_id: string;
  title: string;
  handle?: string | null;
  thumbnail_url?: string | null;
  description?: string | null;
  folder_id?: number | null;
  folder_name?: string | null;
  folder_color?: string | null;
  source: string;
  oauth_subscription_id?: string | null;
  enabled: boolean;
  added_at: string;
  last_fetched_at?: string | null;
  video_count: number;
  is_credenza_virtual: boolean;
  credenza_apps?: string[] | null;
}

export interface ReelVideoItem {
  video_id: string;
  channel_id: string;
  channel_title: string;
  title: string;
  description?: string | null;
  thumbnail_url: string;
  published_at?: string | null;
  duration_sec?: number | null;
  is_short: boolean;
  live_status: string;
  view_count?: number | null;
  like_count?: number | null;
  enriched_at?: string | null;
  folder_id?: number | null;
  folder_name?: string | null;
  folder_color?: string | null;
  credenza_apps?: string[] | null;
  position_sec: number;
  watched: boolean;
  watched_at?: string | null;
  last_played_at?: string | null;
  rating: string;
  in_queue: boolean;
  has_brief: boolean;
}

export interface ReelFeedResponse {
  items: ReelVideoItem[];
  total: number;
  limit: number;
  offset: number;
  last_feed_sync_at?: string | null;
  enriched_count: number;
  sync_errors: string[];
}

export interface ReelVideoChapter {
  start_sec: number;
  time_label: string;
  title: string;
}

export interface ReelVideoDetailResponse extends ReelVideoItem {
  chapters: ReelVideoChapter[];
  is_subscribed: boolean;
  oauth_subscription_id?: string | null;
}

export interface ReelQueueItem {
  id: number;
  video_id: string;
  title: string;
  channel_id?: string | null;
  channel_title: string;
  thumbnail_url?: string | null;
  duration_sec?: number | null;
  position: number;
  added_at: string;
  position_sec: number;
  watched: boolean;
}

export interface ReelTranscriptSegment {
  start: number;
  duration: number;
  text: string;
}

export interface ReelTranscriptResponse {
  video_id: string;
  language?: string | null;
  segments: ReelTranscriptSegment[];
  chapters: ReelVideoChapter[];
  available: boolean;
  error?: string | null;
  cached: boolean;
}

export interface ReelSponsorSegment {
  uuid: string;
  category: string;
  action_type: string;
  start_sec: number;
  end_sec: number;
  video_duration?: number | null;
}

export interface ReelSponsorBlockResponse {
  video_id: string;
  segments: ReelSponsorSegment[];
  cached: boolean;
}

export interface ReelAiBriefChapter {
  time: string;
  title: string;
  note: string;
}

export interface ReelAiBriefResponse {
  video_id: string;
  title: string;
  channel_title: string;
  thumbnail_url?: string | null;
  duration_sec?: number | null;
  summary: string;
  takeaways: string[];
  chapters: ReelAiBriefChapter[];
  model_used: string;
  created_at: string;
  cached: boolean;
}

export interface ReelCommentItem {
  comment_id: string;
  author_name: string;
  author_avatar?: string | null;
  text: string;
  like_count: number;
  published_at?: string | null;
  reply_count: number;
}

export interface ReelCommentsResponse {
  video_id: string;
  items: ReelCommentItem[];
  disabled: boolean;
  requires_api_key: boolean;
  error?: string | null;
}

export interface ReelSearchItem {
  kind: "video" | "channel" | "playlist";
  id: string;
  title: string;
  description: string;
  channel_id?: string | null;
  channel_title: string;
  thumbnail_url: string;
  published_at?: string | null;
  duration_sec?: number | null;
  is_short: boolean;
  live_status: string;
  view_count?: number | null;
  is_subscribed: boolean;
  in_queue: boolean;
  watched: boolean;
}

export interface ReelSearchResponse {
  query: string;
  items: ReelSearchItem[];
  next_page_token?: string | null;
  total_results?: number | null;
  requires_api_key: boolean;
}

export interface ReelPlaylistItem {
  playlist_id: string;
  title: string;
  description: string;
  thumbnail_url: string;
  item_count: number;
  privacy_status: string;
  channel_title: string;
  updated_at?: string | null;
}

export interface ReelPlaylistVideoItem {
  playlist_item_id: string;
  video_id: string;
  title: string;
  channel_id: string;
  channel_title: string;
  thumbnail_url: string;
  published_at?: string | null;
  duration_sec?: number | null;
  is_short: boolean;
  view_count?: number | null;
  position: number;
  in_queue: boolean;
  watched: boolean;
}

export interface ReelPlaylistItemsResponse {
  playlist_id: string;
  items: ReelPlaylistVideoItem[];
  next_page_token?: string | null;
}

export interface ReelResolveUrlResponse {
  kind: "video" | "playlist" | "channel";
  id: string;
  title: string;
  channel_id?: string | null;
  channel_title?: string | null;
  thumbnail_url?: string | null;
  duration_sec?: number | null;
  handle?: string | null;
  raw_url: string;
}

export interface ReelSavedQueryItem {
  id: number;
  label: string;
  query: string;
  created_at: string;
}

export interface ReelAudioInfoResponse {
  video_id: string;
  available: boolean;
  content_type?: string;
  content_length?: number | null;
  duration_sec?: number | null;
  title?: string;
  channel_title?: string;
  thumbnail_url?: string;
  stream_url?: string;
  error?: string;
}

export interface ReelSaveZettelResponse {
  ok: boolean;
  memory_id: number;
  title: string;
  used_brief: boolean;
  target_hash: string;
}

export interface ReelContinueWatchingResponse {
  items: ReelVideoItem[];
}

export interface ReelTranscriptSearchHit {
  video_id: string;
  title: string;
  channel_title: string;
  thumbnail_url: string;
  start_sec: number;
  time_label: string;
  snippet: string;
}

export interface ReelLocalSearchResponse {
  query: string;
  videos: ReelVideoItem[];
  channels: ReelChannelItem[];
  briefs: ReelAiBriefResponse[];
  transcript_hits: ReelTranscriptSearchHit[];
}

export interface ReelTopicHubShelf {
  folder_id: string;
  name: string;
  color: string;
  unwatched_count: number;
  total: number;
  videos: ReelVideoItem[];
}

export interface ReelTopicHubsResponse {
  shelves: ReelTopicHubShelf[];
}

export interface ReelAutoCategorizeFolderSummary {
  name: string;
  color: string;
  count: number;
}

export interface ReelAutoCategorizeAssignment {
  channel_id: string;
  channel_title: string;
  folder: string;
}

export interface ReelAutoCategorizeProposal {
  folders: ReelAutoCategorizeFolderSummary[];
  assignments: ReelAutoCategorizeAssignment[];
  model_used: string;
  total_channels: number;
}

export function formatDuration(seconds?: number | null): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds <= 0) return "";
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function formatViews(views?: number | null): string {
  if (views == null || !Number.isFinite(views)) return "";
  if (views >= 1_000_000) return `${(views / 1_000_000).toFixed(views >= 10_000_000 ? 0 : 1)}M views`;
  if (views >= 1_000) return `${(views / 1_000).toFixed(views >= 10_000 ? 0 : 1)}K views`;
  return `${views} views`;
}

export function formatRelativeDate(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const diffSec = Math.floor((Date.now() - dt.getTime()) / 1000);
  if (diffSec < 60) return "just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days}d ago`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months}mo ago`;
  return `${Math.floor(months / 12)}y ago`;
}

export function parseTimeLabelToSec(label: string): number {
  const parts = (label || "").trim().split(":").map((p) => Number(p));
  if (parts.some((n) => !Number.isFinite(n))) return 0;
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  return 0;
}

export const SPONSORBLOCK_COLORS: Record<string, { label: string; barCls: string; badgeCls: string }> = {
  sponsor: { label: "Sponsor", barCls: "bg-emerald-400", badgeCls: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40" },
  selfpromo: { label: "Self-Promo", barCls: "bg-amber-400", badgeCls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  interaction: { label: "Reminder", barCls: "bg-fuchsia-400", badgeCls: "bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/40" },
  intro: { label: "Intro", barCls: "bg-cyan-400", badgeCls: "bg-cyan-500/20 text-cyan-300 border-cyan-500/40" },
  outro: { label: "Outro", barCls: "bg-sky-400", badgeCls: "bg-sky-500/20 text-sky-300 border-sky-500/40" },
  preview: { label: "Preview", barCls: "bg-indigo-400", badgeCls: "bg-indigo-500/20 text-indigo-300 border-indigo-500/40" },
  filler: { label: "Filler", barCls: "bg-violet-400", badgeCls: "bg-violet-500/20 text-violet-300 border-violet-500/40" },
};
