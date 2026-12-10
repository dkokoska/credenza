import { request } from "../../core/http";
import type {
  SidequestAiMapResponse,
  SidequestAskResponse,
  SidequestBaseCamp,
  SidequestCompendiumResponse,
  SidequestCoordCalibration,
  SidequestCraftCalcResponse,
  SidequestGameSummary,
  SidequestImportCommitOptions,
  SidequestImportCommitResponse,
  SidequestImportPreviewResponse,
  SidequestIngredient,
  SidequestInventoryResponse,
  SidequestJournalItem,
  SidequestLivePositionPushPayload,
  SidequestLivePositionResponse,
  SidequestPinItem,
  SidequestQuestItem,
  SidequestQuestStep,
  SidequestRecipeItem,
  SidequestResourceFinderResponse,
  SidequestSaveDiscoverResponse,
  SidequestSaveSyncRequest,
  SidequestSaveSyncResult,
  SidequestSearchResponse,
  SidequestShoppingBomResponse,
  SidequestShoppingItem,
  SidequestSteamProbeResponse,
  SidequestSteamScanResponse,
  SidequestSubMap,
  SidequestTechItem,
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
    patch: { status?: string; steps?: SidequestQuestStep[]; notes?: string }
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
};
