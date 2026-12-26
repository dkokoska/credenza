import { request } from "../../core/http";
import type {
  SidequestAiMapResponse,
  SidequestAiOrganizeResponse,
  SidequestAskResponse,
  SidequestBaseCamp,
  SidequestCompendiumResponse,
  SidequestCoordCalibration,
  SidequestCraftCalcResponse,
  SidequestEnrichJobStatus,
  SidequestGameIntelResponse,
  SidequestGameSummary,
  SidequestGameVideosResponse,
  SidequestHubOverviewResponse,
  SidequestImportCommitOptions,
  SidequestImportCommitResponse,
  SidequestImportPreviewResponse,
  SidequestIngredient,
  SidequestInventoryResponse,
  SidequestJournalItem,
  SidequestLibraryGameItem,
  SidequestLibraryListResponse,
  SidequestLivePositionPushPayload,
  SidequestLivePositionResponse,
  SidequestMapgenieSweepResponse,
  SidequestNewsItem,
  SidequestPinItem,
  SidequestPlayTonightResponse,
  SidequestQuestItem,
  SidequestQuestStep,
  SidequestQuestVideosResponse,
  SidequestRecipeItem,
  SidequestReconResponse,
  SidequestResourceFinderResponse,
  SidequestSaveDiscoverResponse,
  SidequestSaveSyncRequest,
  SidequestSaveSyncResult,
  SidequestSearchResponse,
  SidequestShoppingBomResponse,
  SidequestShoppingItem,
  SidequestSteamProbeResponse,
  SidequestSteamScanResponse,
  SidequestSteamSettings,
  SidequestSteamSyncResponse,
  SidequestSubMap,
  SidequestTasteDiscoverResponse,
  SidequestTasteProfileResponse,
  SidequestTechItem,
  SidequestVideoChannel,
  SidequestVideoFeedResponse,
  SidequestVideoItem,
  SidequestWishlistItem,
  SidequestWishlistListResponse,
  SidequestWorkspaceResponse,
} from "./types";

export const sidequestApi = {
  getWorkspace: (gameId?: string) =>
    request<SidequestWorkspaceResponse>(
      `/api/sidequest${gameId ? `?game_id=${encodeURIComponent(gameId)}` : ""}`
    ),

  createGame: (payload: {
    name: string;
    world_name?: string;
    genre?: string;
    map_image_url?: string;
    map_embed_url?: string;
    regions?: string[];
  }) =>
    request<SidequestWorkspaceResponse>("/api/sidequest/games", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  aiGenerateGame: (payload: {
    game_name: string;
    genre?: string;
    focus_notes?: string;
    guide_url?: string;
    local_only?: boolean;
  }) =>
    request<SidequestWorkspaceResponse>("/api/sidequest/games/ai-generate", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 165_000,
    }),

  updateGame: (
    gameId: string,
    patch: {
      name?: string;
      world_name?: string;
      genre?: string;
      map_mode?: string;
      map_image_url?: string;
      map_embed_url?: string;
      coord_calibration?: SidequestCoordCalibration;
      bases?: SidequestBaseCamp[];
      sub_maps?: SidequestSubMap[];
      base_x?: number;
      base_y?: number;
      base_label?: string;
      active_stage?: number;
      capabilities?: Record<string, boolean>;
    }
  ) =>
    request<SidequestGameSummary>(`/api/sidequest/games/${encodeURIComponent(gameId)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  deleteGame: (gameId: string) =>
    request<{ deleted: boolean }>(`/api/sidequest/games/${encodeURIComponent(gameId)}`, {
      method: "DELETE",
    }),

  uploadMapImage: (gameId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<SidequestGameSummary>(`/api/sidequest/games/${encodeURIComponent(gameId)}/map-upload`, {
      method: "POST",
      body: fd,
    });
  },

  previewImport: (gameId: string, file: File, targetKind = "auto") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("target_kind", targetKind);
    return request<SidequestImportPreviewResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/import/preview`,
      { method: "POST", body: fd }
    );
  },

  aiSuggestMapping: (
    gameId: string,
    payload: {
      target_kind: string;
      available_fields: string[];
      sample_rows: Record<string, unknown>[];
      local_only?: boolean;
    }
  ) =>
    request<SidequestAiMapResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/import/ai-map`,
      { method: "POST", body: JSON.stringify(payload), timeoutMs: 95_000 }
    ),

  commitImport: (gameId: string, file: File, options: Partial<SidequestImportCommitOptions>) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("options_json", JSON.stringify(options));
    return request<SidequestImportCommitResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/import/commit`,
      { method: "POST", body: fd }
    );
  },

  createPin: (
    gameId: string,
    payload: {
      title: string;
      group_name: string;
      category: string;
      region?: string;
      x: number;
      y: number;
      description?: string;
      difficulty?: string;
      notes?: string;
      color?: string;
      map_layer?: string;
    }
  ) =>
    request<SidequestPinItem>(`/api/sidequest/games/${encodeURIComponent(gameId)}/pins`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePin: (
    pinId: string,
    patch: Partial<{
      title: string;
      group_name: string;
      category: string;
      region: string;
      x: number;
      y: number;
      description: string;
      difficulty: string;
      notes: string;
      found: boolean;
      color: string;
      map_layer: string;
    }>
  ) =>
    request<SidequestPinItem>(`/api/sidequest/pins/${encodeURIComponent(pinId)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  deletePin: (pinId: string) =>
    request<{ deleted: boolean }>(`/api/sidequest/pins/${encodeURIComponent(pinId)}`, {
      method: "DELETE",
    }),

  runResourceFinder: (
    gameId: string,
    payload: {
      base_x: number;
      base_y: number;
      categories: string[];
      radius: number;
      include_found?: boolean;
      map_layer?: string;
    }
  ) =>
    request<SidequestResourceFinderResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/resource-finder`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  createRecipe: (
    gameId: string,
    payload: {
      name: string;
      category: string;
      station: string;
      skill_req?: string;
      output_qty?: number;
      craft_time_sec?: number;
      ingredients: SidequestIngredient[];
      gather_sources?: string[];
      notes?: string;
    }
  ) =>
    request<SidequestRecipeItem>(`/api/sidequest/games/${encodeURIComponent(gameId)}/recipes`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  calcCraft: (
    gameId: string,
    payload: {
      recipe_id: string;
      quantity: number;
      owned_raw?: Record<string, number>;
      owned_intermediate?: Record<string, number>;
    }
  ) =>
    request<SidequestCraftCalcResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/craft-calc`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  addShoppingItem: (
    gameId: string,
    payload: { recipe_id?: string; item_name: string; quantity?: number }
  ) =>
    request<SidequestShoppingItem>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/shopping-list`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getShoppingBom: (gameId: string) =>
    request<SidequestShoppingBomResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/shopping-bom`
    ),

  updateShoppingItem: (itemId: number, patch: { quantity?: number; completed?: boolean }) =>
    request<SidequestShoppingItem>(`/api/sidequest/shopping-list/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  deleteShoppingItem: (itemId: number) =>
    request<{ deleted: boolean }>(`/api/sidequest/shopping-list/${itemId}`, {
      method: "DELETE",
    }),

  createTech: (
    gameId: string,
    payload: {
      name: string;
      tier: string;
      category: string;
      prereq?: string;
      materials_required?: boolean;
      material_summary?: string;
      description?: string;
    }
  ) =>
    request<SidequestTechItem>(`/api/sidequest/games/${encodeURIComponent(gameId)}/tech`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  toggleTech: (techId: string, unlocked: boolean) =>
    request<SidequestTechItem>(`/api/sidequest/tech/${encodeURIComponent(techId)}`, {
      method: "PATCH",
      body: JSON.stringify({ unlocked }),
    }),

  createQuest: (
    gameId: string,
    payload: {
      title: string;
      quest_type: string;
      act_or_group: string;
      region?: string;
      giver?: string;
      prereq?: string;
      rewards?: string;
      steps?: SidequestQuestStep[];
      notes?: string;
    }
  ) =>
    request<SidequestQuestItem>(`/api/sidequest/games/${encodeURIComponent(gameId)}/quests`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateQuest: (
    questId: string,
    patch: {
      status?: string;
      steps?: SidequestQuestStep[];
      notes?: string;
      video_url?: string;
      video_id?: string;
      video_title?: string;
    }
  ) =>
    request<SidequestQuestItem>(`/api/sidequest/quests/${encodeURIComponent(questId)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  addJournal: (
    gameId: string,
    payload: { title: string; body: string; tags?: string[] }
  ) =>
    request<SidequestJournalItem>(`/api/sidequest/games/${encodeURIComponent(gameId)}/journal`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteJournal: (entryId: number) =>
    request<{ deleted: boolean }>(`/api/sidequest/journal/${entryId}`, {
      method: "DELETE",
    }),

  searchGame: (gameId: string, query: string) =>
    request<SidequestSearchResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/search?q=${encodeURIComponent(query)}`
    ),

  askCompanion: (
    gameId: string,
    payload: { question: string; spoiler_free: boolean; local_only?: boolean }
  ) =>
    request<SidequestAskResponse>(`/api/sidequest/games/${encodeURIComponent(gameId)}/ask`, {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 150_000,
    }),

  getCompendium: (gameId: string) =>
    request<SidequestCompendiumResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/compendium`
    ),

  getInventory: (gameId: string) =>
    request<SidequestInventoryResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/inventory`
    ),

  setInventory: (gameId: string, by_name: Record<string, number>) =>
    request<SidequestInventoryResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/inventory`,
      {
        method: "POST",
        body: JSON.stringify({ by_name }),
      }
    ),

  discoverSaves: (gameId: string) =>
    request<SidequestSaveDiscoverResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/saves/discover`
    ),

  syncSave: (gameId: string, payload: SidequestSaveSyncRequest) =>
    request<SidequestSaveSyncResult>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/saves/sync`,
      {
        method: "POST",
        body: JSON.stringify(payload),
        timeoutMs: 120_000,
      }
    ),

  getLivePosition: (gameId: string, worldPath?: string) =>
    request<SidequestLivePositionResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/live-position${
        worldPath ? `?world_path=${encodeURIComponent(worldPath)}` : ""
      }`
    ),

  pushLivePosition: (gameId: string, payload: SidequestLivePositionPushPayload) =>
    request<SidequestLivePositionResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/live-position`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  clearLivePosition: (gameId: string) =>
    request<{ ok: boolean; cleared: boolean }>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/live-position`,
      { method: "DELETE" }
    ),

  toggleLabResearch: (gameId: string, researchId: string, completed: boolean) =>
    request<{ game_id: string; lab_research_done: string[] }>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/lab-research`,
      {
        method: "POST",
        body: JSON.stringify({ research_id: researchId, completed }),
      }
    ),

  exportGamePack: (gameId: string) =>
    request<Record<string, unknown>>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/export`
    ),

  scanSteamGames: (extraPaths = "") =>
    request<SidequestSteamScanResponse>(
      `/api/sidequest/steam-games${
        extraPaths.trim() ? `?extra_paths=${encodeURIComponent(extraPaths.trim())}` : ""
      }`
    ),

  probeSteamGame: (installPath: string, gameName = "") =>
    request<SidequestSteamProbeResponse>("/api/sidequest/steam-games/probe", {
      method: "POST",
      body: JSON.stringify({ install_path: installPath, game_name: gameName }),
    }),

  getHubOverview: () => request<SidequestHubOverviewResponse>("/api/sidequest/hub/overview"),

  getLibrary: (includeHidden = false) =>
    request<SidequestLibraryListResponse>(
      `/api/sidequest/library${includeHidden ? "?include_hidden=true" : ""}`
    ),

  saveSteamSettings: (payload: {
    steam_api_key?: string;
    steam_id?: string;
    extra_steam_paths?: string;
    clear_api_key?: boolean;
    igdb_client_id?: string;
    igdb_client_secret?: string;
    clear_igdb?: boolean;
  }) =>
    request<SidequestSteamSettings>("/api/sidequest/library/settings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  syncSteamLibrary: (payload: {
    steam_api_key?: string;
    steam_id?: string;
    extra_steam_paths?: string;
  }) =>
    request<SidequestSteamSyncResponse>("/api/sidequest/library/sync-steam", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 60_000,
    }),

  syncLocalLibrary: (extraSteamPaths?: string) =>
    request<SidequestSteamSyncResponse>("/api/sidequest/library/sync-local", {
      method: "POST",
      body: JSON.stringify({ extra_steam_paths: extraSteamPaths }),
    }),

  enrichLibraryMetadata: (limit = 40, appids?: number[]) =>
    request<{ enriched_count: number; remaining_unenriched: number }>(
      "/api/sidequest/library/enrich",
      {
        method: "POST",
        body: JSON.stringify({ limit, appids }),
        timeoutMs: 60_000,
      }
    ),

  addManualLibraryGame: (payload: {
    title: string;
    platform?: string;
    steam_appid?: number | null;
    status?: string;
    genres?: string[];
    collections?: string[];
    installed?: boolean;
    notes?: string;
  }) =>
    request<SidequestLibraryGameItem>("/api/sidequest/library", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateLibraryGame: (
    itemId: number,
    patch: Partial<{
      status: string;
      priority: number;
      user_rating: number | null;
      tags: string[];
      collections: string[];
      notes: string;
      hidden: boolean;
      mapgenie_url: string;
      taste_stance: "" | "loved" | "bounced";
    }>
  ) =>
    request<SidequestLibraryGameItem>(`/api/sidequest/library/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  bulkUpdateLibrary: (payload: {
    item_ids: number[];
    status?: string;
    add_collection?: string;
    remove_collection?: string;
    add_tag?: string;
    hidden?: boolean;
  }) =>
    request<{ updated_count: number }>("/api/sidequest/library/bulk", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteLibraryGame: (itemId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/sidequest/library/${itemId}`, {
      method: "DELETE",
    }),

  promoteLibraryGame: (
    itemId: number,
    payload: { mode?: "manual" | "ai"; focus_notes?: string; guide_url?: string; local_only?: boolean }
  ) =>
    request<{
      game_id: string;
      library_item: SidequestLibraryGameItem;
      workspace: SidequestWorkspaceResponse;
    }>(`/api/sidequest/library/${itemId}/promote`, {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 165_000,
    }),

  getWishlist: () => request<SidequestWishlistListResponse>("/api/sidequest/wishlist"),

  syncWishlist: (payload?: { steam_api_key?: string; steam_id?: string }) =>
    request<{ synced_count: number; items: SidequestWishlistItem[]; settings: SidequestSteamSettings }>(
      "/api/sidequest/wishlist/sync",
      {
        method: "POST",
        body: JSON.stringify(payload || {}),
        timeoutMs: 60_000,
      }
    ),

  addManualWishlistItem: (payload: {
    title: string;
    steam_appid?: number | null;
    release_date?: string;
    is_coming_soon?: boolean;
    price_formatted?: string;
    discount_pct?: number;
    notes?: string;
    priority?: number;
  }) =>
    request<SidequestWishlistItem>("/api/sidequest/wishlist", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateWishlistItem: (steamAppid: number, patch: { notes?: string; priority?: number }) =>
    request<SidequestWishlistItem>(`/api/sidequest/wishlist/${steamAppid}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  deleteWishlistItem: (steamAppid: number) =>
    request<{ deleted: boolean; steam_appid: number }>(`/api/sidequest/wishlist/${steamAppid}`, {
      method: "DELETE",
    }),

  recommendPlayTonight: (payload: {
    mood?: string;
    installed_only?: boolean;
    unplayed_only?: boolean;
    include_curated_lists?: boolean;
    local_only?: boolean;
  }) =>
    request<SidequestPlayTonightResponse>("/api/sidequest/ai/tonight", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 110_000,
    }),

  suggestBacklogOrganization: (payload: {
    scope?: "unorganized" | "unplayed" | "all";
    limit?: number;
    local_only?: boolean;
  }) =>
    request<SidequestAiOrganizeResponse>("/api/sidequest/ai/organize", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 110_000,
    }),

  getHubNews: (limitGames = 6, force = false) =>
    request<{ items: SidequestNewsItem[] }>(
      `/api/sidequest/hub/news?limit_games=${limitGames}${force ? "&force=true" : ""}`
    ),

  getGameIntel: (itemId: number, force = false) =>
    request<SidequestGameIntelResponse>(
      `/api/sidequest/library/${itemId}/intel${force ? "?force=true" : ""}`
    ),

  syncAchievements: (limit = 20) =>
    request<{ synced_count: number; checked_count: number }>(
      "/api/sidequest/library/sync-achievements",
      {
        method: "POST",
        body: JSON.stringify({ limit }),
        timeoutMs: 60_000,
      }
    ),

  enrichIgdb: (payload: {
    limit?: number;
    igdb_client_id?: string;
    igdb_client_secret?: string;
    appids?: number[];
  }) =>
    request<{
      checked_count: number;
      matched_count: number;
      remaining_unenriched: number;
      settings: SidequestSteamSettings;
    }>("/api/sidequest/library/enrich-igdb", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 90_000,
    }),

  getEnrichJobStatus: () =>
    request<SidequestEnrichJobStatus>("/api/sidequest/library/enrich-job"),

  startEnrichJob: (payload?: {
    include_steam?: boolean;
    include_igdb?: boolean;
    include_achievements?: boolean;
  }) =>
    request<SidequestEnrichJobStatus>("/api/sidequest/library/enrich-job/start", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  stopEnrichJob: () =>
    request<SidequestEnrichJobStatus>("/api/sidequest/library/enrich-job/stop", {
      method: "POST",
    }),

  getVideoFeed: (params?: {
    tab?: string;
    my_games_only?: boolean;
    trailer_scope?: string;
    channel_id?: string;
    force?: boolean;
  }) => {
    const q = new URLSearchParams();
    if (params?.tab) q.set("tab", params.tab);
    if (params?.my_games_only) q.set("my_games_only", "true");
    if (params?.trailer_scope) q.set("trailer_scope", params.trailer_scope);
    if (params?.channel_id) q.set("channel_id", params.channel_id);
    if (params?.force) q.set("force", "true");
    const qs = q.toString();
    return request<SidequestVideoFeedResponse>(
      `/api/sidequest/videos/feed${qs ? `?${qs}` : ""}`
    );
  },

  getGameVideos: (params: {
    steam_appid?: number | null;
    title?: string;
    library_id?: number | null;
    force?: boolean;
  }) => {
    const q = new URLSearchParams();
    if (params.steam_appid) q.set("steam_appid", String(params.steam_appid));
    if (params.title) q.set("title", params.title);
    if (params.library_id) q.set("library_id", String(params.library_id));
    if (params.force) q.set("force", "true");
    return request<SidequestGameVideosResponse>(`/api/sidequest/videos/game?${q.toString()}`);
  },

  getVideoChannels: () =>
    request<{ channels: SidequestVideoChannel[] }>("/api/sidequest/videos/channels"),

  addVideoChannel: (query: string, category = "Creators") =>
    request<SidequestVideoChannel>("/api/sidequest/videos/channels", {
      method: "POST",
      body: JSON.stringify({ query, category }),
    }),

  updateVideoChannel: (
    channelId: string,
    patch: { enabled?: boolean; category?: string }
  ) =>
    request<SidequestVideoChannel>(
      `/api/sidequest/videos/channels/${encodeURIComponent(channelId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(patch),
      }
    ),

  deleteVideoChannel: (channelId: string) =>
    request<{ deleted: boolean; channel_id: string }>(
      `/api/sidequest/videos/channels/${encodeURIComponent(channelId)}`,
      { method: "DELETE" }
    ),

  getWatchLater: () =>
    request<{ items: SidequestVideoItem[] }>("/api/sidequest/videos/watch-later"),

  addWatchLater: (item: SidequestVideoItem) =>
    request<SidequestVideoItem>("/api/sidequest/videos/watch-later", {
      method: "POST",
      body: JSON.stringify({
        video_key: item.video_key,
        source: item.source,
        title: item.title,
        channel_name: item.channel_name,
        thumbnail_url: item.thumbnail_url,
        watch_url: item.watch_url,
        embed_kind: item.embed_kind,
        embed_target: item.embed_target,
        fallback_mp4_url: item.fallback_mp4_url,
        published_at: item.published_at,
        matched_game_title: item.matched_game_title,
        matched_library_id: item.matched_library_id ?? null,
        matched_steam_appid: item.matched_steam_appid ?? null,
        matched_companion_game_id: item.matched_companion_game_id,
        matched_status: item.matched_status,
        notes: item.notes || "",
      }),
    }),

  removeWatchLater: (videoKey: string) =>
    request<{ deleted: boolean; video_key: string }>(
      `/api/sidequest/videos/watch-later/${encodeURIComponent(videoKey)}`,
      { method: "DELETE" }
    ),

  sweepMapgenie: (overwrite = false) =>
    request<SidequestMapgenieSweepResponse>(
      `/api/sidequest/library/mapgenie-sweep${overwrite ? "?overwrite=true" : ""}`,
      { method: "POST" }
    ),

  runRecon: (payload: {
    library_id?: number;
    game_name?: string;
    install_path?: string;
    deep_ue_peek?: boolean;
  }) =>
    request<SidequestReconResponse>("/api/sidequest/recon", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 35_000,
    }),

  getQuestVideosSettings: (gameId: string) =>
    request<{ game_id: string; enabled: boolean }>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/quest-videos/settings`
    ),

  setQuestVideosSettings: (gameId: string, enabled: boolean) =>
    request<{ game_id: string; enabled: boolean }>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/quest-videos/settings`,
      {
        method: "PUT",
        body: JSON.stringify({ enabled }),
      }
    ),

  getQuestWalkthroughVideos: (gameId: string, questId: string, force = false) =>
    request<SidequestQuestVideosResponse>(
      `/api/sidequest/games/${encodeURIComponent(gameId)}/quests/${encodeURIComponent(questId)}/videos${
        force ? "?force=true" : ""
      }`,
      { timeoutMs: 25_000 }
    ),

  getTasteProfile: () =>
    request<SidequestTasteProfileResponse>("/api/sidequest/taste/profile"),

  hydrateTasteMechanics: (payload: {
    include_igdb?: boolean;
    include_steamspy?: boolean;
    steamspy_limit?: number;
    force?: boolean;
  }) =>
    request<{
      igdb_updated: number;
      steamspy_updated: number;
      mechanics_recomputed: number;
      errors: string[];
    }>("/api/sidequest/taste/hydrate", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  discoverByMechanics: (payload: {
    want_mechanics: string[];
    exclude_mechanics: string[];
    scope: string;
    unplayed_only?: boolean;
    installed_only?: boolean;
    max_ttb_hr?: number | null;
    min_rating?: number;
    use_dna_boost?: boolean;
    limit?: number;
  }) =>
    request<SidequestTasteDiscoverResponse>("/api/sidequest/taste/discover", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    }),

  importExternalLibrary: (payload: {
    platform: string;
    format?: "auto" | "csv" | "json" | "text";
    content?: string;
    items?: Array<{ title: string; playtime_hours?: number; status?: string; notes?: string }>;
  }) =>
    request<{
      platform: string;
      imported: number;
      updated: number;
      duplicates_found: Array<{ title: string; imported_on: string; also_on: string[] }>;
      wishlist_overlaps: Array<{ title: string; owned_on: string; wishlist_title: string; price_formatted: string }>;
    }>("/api/sidequest/library/import-external", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getLibraryWrapped: () =>
    request<{
      total_games: number;
      total_hours: number;
      played_games_count: number;
      median_played_hours: number;
      completion_rate_pct: number;
      by_platform: Record<string, number>;
      by_status: Record<string, number>;
      top_genres: Array<{ genre: string; hours: number }>;
      top_played: Array<{ id: number; title: string; platform: string; hours: number; status: string }>;
      achievement_leaders: Array<{ id: number; title: string; achievements_pct: number; hours: number }>;
      hidden_gems: Array<{ id: number; title: string; critic_score: number; platform: string }>;
      cross_store_duplicates: Array<{ title: string; platforms: string[] }>;
      wishlist_overlaps: Array<{ title: string; owned_on: string[]; price_formatted: string }>;
    }>("/api/sidequest/library/wrapped"),
};
