import { request } from "../../core/http";
import type {
  ReelAiBriefResponse,
  ReelAudioInfoResponse,
  ReelAutoCategorizeAssignment,
  ReelAutoCategorizeProposal,
  ReelChannelItem,
  ReelCommentsResponse,
  ReelContinueWatchingResponse,
  ReelFeedResponse,
  ReelFolderItem,
  ReelLocalSearchResponse,
  ReelPlaylistItem,
  ReelPlaylistItemsResponse,
  ReelQueueItem,
  ReelResolveUrlResponse,
  ReelSaveZettelResponse,
  ReelSavedQueryItem,
  ReelSearchResponse,
  ReelSettingsUpdate,
  ReelSponsorBlockResponse,
  ReelStatusResponse,
  ReelTopicHubsResponse,
  ReelTranscriptResponse,
  ReelVideoDetailResponse,
  ReelVideoItem,
} from "./types";

export const reelApi = {
  getStatus: () => request<ReelStatusResponse>("/api/reel/status"),

  saveSettings: (payload: ReelSettingsUpdate) =>
    request<ReelStatusResponse>("/api/reel/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getOAuthUrl: (redirectUri?: string) => {
    const q = redirectUri ? `?redirect_uri=${encodeURIComponent(redirectUri)}` : "";
    return request<{ auth_url: string; redirect_uri: string; state: string }>(`/api/reel/oauth/url${q}`);
  },

  exchangeOAuthCode: (codeOrUrl: string, redirectUri?: string) =>
    request<{ connected: boolean; account_title?: string; account_handle?: string; status: ReelStatusResponse }>(
      "/api/reel/oauth/exchange",
      {
        method: "POST",
        body: JSON.stringify({ code_or_url: codeOrUrl, redirect_uri: redirectUri }),
      }
    ),

  disconnectOAuth: () =>
    request<ReelStatusResponse>("/api/reel/oauth/disconnect", { method: "POST" }),

  getFolders: () => request<ReelFolderItem[]>("/api/reel/folders"),

  createFolder: (name: string, color = "rose") =>
    request<ReelFolderItem>("/api/reel/folders", {
      method: "POST",
      body: JSON.stringify({ name, color }),
    }),

  updateFolder: (folderId: number, payload: { name?: string; color?: string; sort_order?: number }) =>
    request<ReelFolderItem>(`/api/reel/folders/${folderId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteFolder: (folderId: number) =>
    request<{ deleted: number }>(`/api/reel/folders/${folderId}`, { method: "DELETE" }),

  getChannels: (includeCredenza = false) =>
    request<ReelChannelItem[]>(`/api/reel/channels?include_credenza=${includeCredenza ? "true" : "false"}`),

  addChannel: (channelInput: string, folderId?: number | null, subscribeOnYouTube = false) =>
    request<ReelChannelItem>("/api/reel/channels", {
      method: "POST",
      body: JSON.stringify({
        channel_input: channelInput,
        folder_id: folderId ?? null,
        subscribe_on_youtube: subscribeOnYouTube,
      }),
    }),

  updateChannel: (channelId: string, payload: { folder_id?: number | null; clear_folder?: boolean; enabled?: boolean }) =>
    request<ReelChannelItem>(`/api/reel/channels/${encodeURIComponent(channelId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteChannel: (channelId: string, unsubscribeOnYouTube = false) =>
    request<{ deleted: string; unsubscribed: boolean }>(
      `/api/reel/channels/${encodeURIComponent(channelId)}?unsubscribe_on_youtube=${unsubscribeOnYouTube ? "true" : "false"}`,
      { method: "DELETE" }
    ),

  syncOAuthChannels: () =>
    request<{ synced_count: number; unique_channels: number; synced_at: string }>(
      "/api/reel/channels/sync-oauth",
      { method: "POST", timeoutMs: 60000 }
    ),

  importCsvChannels: (csvText: string, folderId?: number | null) =>
    request<{ imported_count: number; skipped_count: number }>("/api/reel/channels/import-csv", {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText, folder_id: folderId ?? null }),
    }),

  getFeed: (params: {
    folderId?: string;
    channelId?: string;
    unwatchedOnly?: boolean;
    hideShorts?: boolean;
    includeCredenza?: boolean;
    q?: string;
    durationBucket?: string;
    recencyDays?: number | null;
    sortBy?: string;
    limit?: number;
    offset?: number;
    refresh?: boolean;
  }) => {
    const sp = new URLSearchParams();
    if (params.folderId) sp.set("folder_id", params.folderId);
    if (params.channelId) sp.set("channel_id", params.channelId);
    if (params.unwatchedOnly) sp.set("unwatched_only", "true");
    if (params.hideShorts !== undefined) sp.set("hide_shorts", params.hideShorts ? "true" : "false");
    if (params.includeCredenza !== undefined) sp.set("include_credenza", params.includeCredenza ? "true" : "false");
    if (params.q) sp.set("q", params.q);
    if (params.durationBucket && params.durationBucket !== "all") sp.set("duration_bucket", params.durationBucket);
    if (params.recencyDays && params.recencyDays > 0) sp.set("recency_days", String(params.recencyDays));
    if (params.sortBy && params.sortBy !== "newest") sp.set("sort_by", params.sortBy);
    if (params.limit) sp.set("limit", String(params.limit));
    if (params.offset) sp.set("offset", String(params.offset));
    if (params.refresh) sp.set("refresh", "true");
    return request<ReelFeedResponse>(`/api/reel/feed?${sp.toString()}`, { timeoutMs: 90000 });
  },

  getHubs: (params: { unwatchedOnly?: boolean; hideShorts?: boolean; includeCredenza?: boolean; perFolder?: number }) => {
    const sp = new URLSearchParams();
    if (params.unwatchedOnly !== undefined) sp.set("unwatched_only", params.unwatchedOnly ? "true" : "false");
    if (params.hideShorts !== undefined) sp.set("hide_shorts", params.hideShorts ? "true" : "false");
    if (params.includeCredenza !== undefined) sp.set("include_credenza", params.includeCredenza ? "true" : "false");
    if (params.perFolder) sp.set("per_folder", String(params.perFolder));
    return request<ReelTopicHubsResponse>(`/api/reel/hubs?${sp.toString()}`);
  },

  localSearch: (q: string, limit = 30) =>
    request<ReelLocalSearchResponse>(`/api/reel/local-search?q=${encodeURIComponent(q)}&limit=${limit}`),

  getSavedQueries: () => request<ReelSavedQueryItem[]>("/api/reel/saved-queries"),

  createSavedQuery: (query: string, label?: string) =>
    request<ReelSavedQueryItem>("/api/reel/saved-queries", {
      method: "POST",
      body: JSON.stringify({ query, label: label || query }),
    }),

  deleteSavedQuery: (id: number) =>
    request<{ deleted: number }>(`/api/reel/saved-queries/${id}`, { method: "DELETE" }),

  autoCategorizeChannels: (onlyUnfiled = true, includeCredenza?: boolean) =>
    request<ReelAutoCategorizeProposal>("/api/reel/channels/auto-categorize", {
      method: "POST",
      body: JSON.stringify({
        only_unfiled: onlyUnfiled,
        ...(includeCredenza !== undefined ? { include_credenza: includeCredenza } : {}),
      }),
      timeoutMs: 180000,
    }),

  applyChannelCategories: (assignments: ReelAutoCategorizeAssignment[]) =>
    request<{ created_folders: number; updated_channels: number; folders: ReelFolderItem[] }>(
      "/api/reel/channels/apply-categorization",
      {
        method: "POST",
        body: JSON.stringify({ assignments }),
      }
    ),

  refreshFeed: (includeCredenza?: boolean) => {
    const q = includeCredenza !== undefined ? `?include_credenza=${includeCredenza ? "true" : "false"}` : "";
    return request<{ fetched_count: number; enriched_count: number; sync_errors: string[]; synced_at: string }>(
      `/api/reel/feed/refresh${q}`,
      { method: "POST", timeoutMs: 60000 }
    );
  },

  search: (params: {
    q: string;
    type?: string;
    order?: string;
    duration?: string;
    publishedAfter?: string;
    channelId?: string;
    pageToken?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params.q) sp.set("q", params.q);
    if (params.type) sp.set("type", params.type);
    if (params.order) sp.set("order", params.order);
    if (params.duration) sp.set("duration", params.duration);
    if (params.publishedAfter) sp.set("published_after", params.publishedAfter);
    if (params.channelId) sp.set("channel_id", params.channelId);
    if (params.pageToken) sp.set("page_token", params.pageToken);
    return request<ReelSearchResponse>(`/api/reel/search?${sp.toString()}`);
  },

  resolveUrl: (url: string) =>
    request<ReelResolveUrlResponse>("/api/reel/resolve-url", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),

  getVideoDetail: (videoId: string, refresh = false) =>
    request<ReelVideoDetailResponse>(
      `/api/reel/videos/${encodeURIComponent(videoId)}${refresh ? "?refresh=true" : ""}`
    ),

  updateVideoState: (
    videoId: string,
    payload: { position_sec?: number; duration_sec?: number; watched?: boolean; touch_played?: boolean }
  ) =>
    request<{ video_id: string; position_sec: number; duration_sec?: number; watched: boolean; rating: string }>(
      `/api/reel/videos/${encodeURIComponent(videoId)}/state`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),

  rateVideo: (videoId: string, rating: "like" | "dislike" | "none") =>
    request<{ video_id: string; rating: string; synced_to_youtube: boolean }>(
      `/api/reel/videos/${encodeURIComponent(videoId)}/rate`,
      { method: "POST", body: JSON.stringify({ rating }) }
    ),

  getTranscript: (videoId: string) =>
    request<ReelTranscriptResponse>(`/api/reel/videos/${encodeURIComponent(videoId)}/transcript`, {
      timeoutMs: 30000,
    }),

  getSponsorBlock: (videoId: string, force = false) =>
    request<ReelSponsorBlockResponse>(
      `/api/reel/videos/${encodeURIComponent(videoId)}/sponsorblock${force ? "?force=true" : ""}`
    ),

  getComments: (videoId: string, order: "relevance" | "time" = "relevance", force = false) =>
    request<ReelCommentsResponse>(
      `/api/reel/videos/${encodeURIComponent(videoId)}/comments?order=${order}${force ? "&force=true" : ""}`
    ),

  generateAiBrief: (videoId: string, force = false) =>
    request<ReelAiBriefResponse>(`/api/reel/videos/${encodeURIComponent(videoId)}/ai-brief`, {
      method: "POST",
      body: JSON.stringify({ force }),
      timeoutMs: 180000,
    }),

  getQueue: () => request<ReelQueueItem[]>("/api/reel/queue"),

  addToQueue: (item: {
    video_id: string;
    title?: string;
    channel_id?: string | null;
    channel_title?: string;
    thumbnail_url?: string;
    duration_sec?: number | null;
  }) =>
    request<ReelQueueItem>("/api/reel/queue", {
      method: "POST",
      body: JSON.stringify(item),
    }),

  removeFromQueue: (videoId: string) =>
    request<{ removed: string }>(`/api/reel/queue/${encodeURIComponent(videoId)}`, { method: "DELETE" }),

  reorderQueue: (videoIds: string[]) =>
    request<ReelQueueItem[]>("/api/reel/queue/reorder", {
      method: "POST",
      body: JSON.stringify({ video_ids: videoIds }),
    }),

  clearQueue: () => request<{ cleared: number }>("/api/reel/queue", { method: "DELETE" }),

  getPlaylists: (force = false) =>
    request<ReelPlaylistItem[]>(`/api/reel/playlists${force ? "?force=true" : ""}`),

  getPlaylistItems: (playlistId: string, pageToken?: string) => {
    const q = pageToken ? `?page_token=${encodeURIComponent(pageToken)}` : "";
    return request<ReelPlaylistItemsResponse>(
      `/api/reel/playlists/${encodeURIComponent(playlistId)}/items${q}`
    );
  },

  addToPlaylist: (playlistId: string, videoId: string) =>
    request<{ playlist_item_id: string; playlist_id: string; video_id: string }>(
      `/api/reel/playlists/${encodeURIComponent(playlistId)}/items`,
      { method: "POST", body: JSON.stringify({ video_id: videoId }) }
    ),

  removePlaylistItem: (playlistId: string, playlistItemId: string) =>
    request<{ removed: string }>(
      `/api/reel/playlists/${encodeURIComponent(playlistId)}/items/${encodeURIComponent(playlistItemId)}`,
      { method: "DELETE" }
    ),

  getLikedVideos: (pageToken?: string) => {
    const q = pageToken ? `?page_token=${encodeURIComponent(pageToken)}` : "";
    return request<{ items: ReelVideoItem[]; next_page_token?: string | null }>(`/api/reel/library/liked${q}`);
  },

  getWatchHistory: (limit = 80) =>
    request<{ items: ReelVideoItem[] }>(`/api/reel/library/history?limit=${limit}`),

  getSavedBriefs: (limit = 80) =>
    request<ReelAiBriefResponse[]>(`/api/reel/library/briefs?limit=${limit}`),

  getContinueWatching: (limit = 12) =>
    request<ReelContinueWatchingResponse>(`/api/reel/continue-watching?limit=${limit}`),

  getAudioInfo: (videoId: string, force = false) =>
    request<ReelAudioInfoResponse>(
      `/api/reel/videos/${encodeURIComponent(videoId)}/audio-info${force ? "?force=true" : ""}`,
      { timeoutMs: 30000 }
    ),

  getAudioStreamUrl: (videoId: string) =>
    `/api/reel/videos/${encodeURIComponent(videoId)}/audio-stream`,

  saveToZettelkasten: (videoId: string, generateBrief = true) =>
    request<ReelSaveZettelResponse>(
      `/api/reel/videos/${encodeURIComponent(videoId)}/save-zettel`,
      {
        method: "POST",
        body: JSON.stringify({ generate_brief: generateBrief }),
        timeoutMs: 180000,
      }
    ),
};
