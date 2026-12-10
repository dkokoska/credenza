import { request } from "../../core/http";
import type {
  BaseballLeagueSettings,
  BaseballNewsArticle,
  BaseballNewsDigestResponse,
  BaseballNewsFeedItem,
  BaseballNewsResponse,
  BaseballYouTubeAnalysis,
  BaseballYouTubeChannel,
  BaseballYouTubeFeedResponse,
  BreakoutRadarResponse,
  ConsensusSummaryResponse,
  DepthChartsResponse,
  DraftBoardResponse,
  DraftSummary,
  FanGraphsImportResponse,
  ImportLogItem,
  LocalPlayerBadgesResponse,
  MlbSyncResponse,
  PlayerAiScoutResponse,
  PlayerDetailResponse,
  PlayerRaterResponse,
  PortfolioExposureResponse,
  RosterResourceImportResponse,
  RosterSyncResponse,
  ScratchPadResponse,
  SpringSyncResponse,
} from "./types";

export const baseballApi = {
  getSettings: () => request<BaseballLeagueSettings>("/api/baseball/settings"),
  saveSettings: (payload: Partial<BaseballLeagueSettings>) =>
    request<BaseballLeagueSettings>("/api/baseball/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  applyPreset: (preset_id: string) =>
    request<BaseballLeagueSettings>("/api/baseball/settings/preset", {
      method: "POST",
      body: JSON.stringify({ preset_id }),
    }),
  syncMlbStats: (season?: number) =>
    request<MlbSyncResponse>("/api/baseball/sync/mlb", {
      method: "POST",
      body: JSON.stringify(season ? { season } : {}),
    }),
  syncRosters: () =>
    request<RosterSyncResponse>("/api/baseball/sync/rosters", {
      method: "POST",
    }),
  syncSpringStats: (season?: number) =>
    request<SpringSyncResponse>("/api/baseball/sync/spring", {
      method: "POST",
      body: JSON.stringify(season ? { season } : {}),
    }),
  comparePlayers: (playerIds: number[], source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({
      player_ids: playerIds.join(","),
      source,
    });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<PlayerDetailResponse[]>(`/api/baseball/compare?${qs.toString()}`);
  },
  importRosterResource: (params: {
    file?: File;
    pasted_text?: string;
    team?: string;
  }) => {
    const form = new FormData();
    if (params.file) form.append("file", params.file);
    if (params.pasted_text) form.append("pasted_text", params.pasted_text);
    if (params.team && params.team !== "AUTO") form.append("team", params.team);
    return request<RosterResourceImportResponse>("/api/baseball/import/roster-resource", {
      method: "POST",
      body: form,
    });
  },
  getDepthCharts: (source = "consensus", draftId?: number, team?: string) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    if (team && team !== "ALL") qs.set("team", team);
    return request<DepthChartsResponse>(`/api/baseball/depth-charts?${qs.toString()}`);
  },
  importFanGraphsCsv: (params: {
    file: File;
    system_name: string;
    season: number;
    import_kind: string;
    player_type?: string;
  }) => {
    const form = new FormData();
    form.append("file", params.file);
    form.append("system_name", params.system_name);
    form.append("season", String(params.season));
    form.append("import_kind", params.import_kind);
    if (params.player_type) {
      form.append("player_type", params.player_type);
    }
    return request<FanGraphsImportResponse>("/api/baseball/import/fangraphs", {
      method: "POST",
      body: form,
    });
  },
  getImports: () => request<ImportLogItem[]>("/api/baseball/imports"),
  deleteProjectionSystem: (systemName: string) =>
    request<{ deleted_system: string; deleted_rows: number }>(
      `/api/baseball/projections/${encodeURIComponent(systemName)}`,
      { method: "DELETE" }
    ),
  getDrafts: () => request<DraftSummary[]>("/api/baseball/drafts"),
  createDraft: (payload: {
    name?: string;
    draft_slot?: number;
    num_teams?: number;
    draft_type?: string;
    draft_rounds?: number;
    entry_fee?: number | null;
    notes?: string;
  }) =>
    request<DraftSummary>("/api/baseball/drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDraft: (
    draftId: number,
    payload: {
      name?: string;
      draft_slot?: number;
      current_pick?: number;
      status?: string;
      entry_fee?: number | null;
      notes?: string;
    }
  ) =>
    request<DraftSummary>(`/api/baseball/drafts/${draftId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteDraft: (draftId: number) =>
    request<{ deleted_draft_id: number }>(`/api/baseball/drafts/${draftId}`, {
      method: "DELETE",
    }),
  getPortfolioExposure: (source = "consensus", includeArchived = false) =>
    request<PortfolioExposureResponse>(
      `/api/baseball/portfolio/exposure?source=${encodeURIComponent(source)}&include_archived=${
        includeArchived ? "true" : "false"
      }`
    ),
  getRater: (params?: {
    source?: string;
    draft_id?: number;
    pos_type?: string;
    pos?: string;
    team?: string;
    hide_drafted?: boolean;
    hide_il?: boolean;
    role?: string;
    tag?: string;
    radar?: string;
    q?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.source) qs.set("source", params.source);
    if (params?.draft_id) qs.set("draft_id", String(params.draft_id));
    if (params?.pos_type) qs.set("pos_type", params.pos_type);
    if (params?.pos) qs.set("pos", params.pos);
    if (params?.team) qs.set("team", params.team);
    if (params?.hide_drafted !== undefined) qs.set("hide_drafted", String(params.hide_drafted));
    if (params?.hide_il !== undefined) qs.set("hide_il", String(params.hide_il));
    if (params?.role && params.role !== "all") qs.set("role", params.role);
    if (params?.tag) qs.set("tag", params.tag);
    if (params?.radar && params.radar !== "all") qs.set("radar", params.radar);
    if (params?.q) qs.set("q", params.q);
    if (params?.limit) qs.set("limit", String(params.limit));
    return request<PlayerRaterResponse>(`/api/baseball/rater?${qs.toString()}`);
  },
  getPlayerDetail: (playerId: number, source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<PlayerDetailResponse>(`/api/baseball/players/${playerId}?${qs.toString()}`);
  },
  generateAiScout: (playerId: number, force = false) =>
    request<PlayerAiScoutResponse>(
      `/api/baseball/players/${playerId}/ai-scout?force=${force ? "true" : "false"}`,
      { method: "POST" }
    ),
  getConsensus: () => request<ConsensusSummaryResponse>("/api/baseball/consensus"),
  getRadar: (playerType: "batter" | "pitcher" = "batter", archetype = "all", draftId?: number) => {
    const qs = new URLSearchParams({ player_type: playerType, archetype });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<BreakoutRadarResponse>(`/api/baseball/radar?${qs.toString()}`);
  },
  getDraftBoard: (source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<DraftBoardResponse>(`/api/baseball/draft?${qs.toString()}`);
  },
  updateDraftClock: (
    payload: { draft_slot?: number; current_pick?: number },
    source = "consensus",
    draftId?: number
  ) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<DraftBoardResponse>(`/api/baseball/draft/clock?${qs.toString()}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
  undoLastPick: (source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<DraftBoardResponse>(`/api/baseball/draft/undo?${qs.toString()}`, {
      method: "POST",
    });
  },
  updateDraftState: (
    playerId: number,
    payload: {
      status?: string;
      drafted_price?: number | null;
      drafted_round?: number | null;
      drafted_pick?: number | null;
      roster_slot?: string;
      tag?: string;
      notes?: string;
      queue_order?: number | null;
      auto_advance?: boolean;
    },
    source = "consensus",
    draftId?: number
  ) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<DraftBoardResponse>(`/api/baseball/draft/${playerId}?${qs.toString()}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
  resetDraftBoard: (clearTags = false, source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({
      clear_tags: clearTags ? "true" : "false",
      source,
    });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<DraftBoardResponse>(`/api/baseball/draft/reset?${qs.toString()}`, {
      method: "POST",
    });
  },
  getScratchPad: (source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<ScratchPadResponse>(`/api/baseball/scratchpad?${qs.toString()}`);
  },
  reorderScratchPad: (playerIds: number[], source = "consensus", draftId?: number) => {
    const qs = new URLSearchParams({ source });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<ScratchPadResponse>(`/api/baseball/scratchpad/reorder?${qs.toString()}`, {
      method: "PUT",
      body: JSON.stringify({ player_ids: playerIds }),
    });
  },
  getNews: (params?: {
    draft_id?: number;
    category?: string;
    publisher?: string;
    topic?: string;
    only_tagged?: boolean;
    only_my_team?: boolean;
    q?: string;
    refresh?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.draft_id) qs.set("draft_id", String(params.draft_id));
    if (params?.category && params.category !== "All") qs.set("category", params.category);
    if (params?.publisher && params.publisher !== "All") qs.set("publisher", params.publisher);
    if (params?.topic && params.topic !== "all") qs.set("topic", params.topic);
    if (params?.only_tagged) qs.set("only_tagged", "true");
    if (params?.only_my_team) qs.set("only_my_team", "true");
    if (params?.q) qs.set("q", params.q);
    if (params?.refresh) qs.set("refresh", "true");
    return request<BaseballNewsResponse>(`/api/baseball/news?${qs.toString()}`);
  },
  getNewsFeeds: () => request<BaseballNewsFeedItem[]>("/api/baseball/news/feeds"),
  addNewsFeed: (payload: { publisher: string; url: string; category?: string }) =>
    request<BaseballNewsFeedItem>("/api/baseball/news/feeds", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteNewsFeed: (feedId: number) =>
    request<{ deleted_feed_id: number }>(`/api/baseball/news/feeds/${feedId}`, {
      method: "DELETE",
    }),
  generateNewsDigest: (draftId?: number, force = false) => {
    const qs = new URLSearchParams({ force: force ? "true" : "false" });
    if (draftId) qs.set("draft_id", String(draftId));
    return request<BaseballNewsDigestResponse>(`/api/baseball/news/digest?${qs.toString()}`, {
      method: "POST",
    });
  },
  getLocalPlayerBadges: () =>
    request<LocalPlayerBadgesResponse | null>("/api/baseball/news/local-badges"),
  runLocalPlayerBadges: (force = true) =>
    request<LocalPlayerBadgesResponse>(
      `/api/baseball/news/local-badges?force=${force ? "true" : "false"}`,
      { method: "POST" }
    ),
  getPlayerNews: (playerId: number, limit = 8) =>
    request<BaseballNewsArticle[]>(`/api/baseball/players/${playerId}/news?limit=${limit}`),
  getYouTubeFeed: (params?: {
    draft_id?: number;
    channel_id?: string;
    only_tagged?: boolean;
    only_my_team?: boolean;
    q?: string;
    refresh?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.draft_id) qs.set("draft_id", String(params.draft_id));
    if (params?.channel_id && params.channel_id !== "all") qs.set("channel_id", params.channel_id);
    if (params?.only_tagged) qs.set("only_tagged", "true");
    if (params?.only_my_team) qs.set("only_my_team", "true");
    if (params?.q) qs.set("q", params.q);
    if (params?.refresh) qs.set("refresh", "true");
    return request<BaseballYouTubeFeedResponse>(`/api/baseball/youtube?${qs.toString()}`);
  },
  addYouTubeChannel: (channel_input: string, category = "Strategy & Analysis") =>
    request<BaseballYouTubeChannel>("/api/baseball/youtube/channels", {
      method: "POST",
      body: JSON.stringify({ channel_input, category }),
    }),
  deleteYouTubeChannel: (channelId: string) =>
    request<{ deleted_channel_id: string }>(
      `/api/baseball/youtube/channels/${encodeURIComponent(channelId)}`,
      { method: "DELETE" }
    ),
  analyzeYouTubeVideo: (url_or_id: string, force_refresh = false) =>
    request<BaseballYouTubeAnalysis>("/api/baseball/youtube/analyze", {
      method: "POST",
      body: JSON.stringify({ url_or_id, force_refresh }),
    }),
};
