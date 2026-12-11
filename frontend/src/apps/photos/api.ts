import { request } from "../../core/http";

const apiFetch = request;
const apiUrl = (path: string) => path;
import type {
  ParlorPhotoPackResponse,
  PhoneDropInfoResponse,
  PhotoAlbum,
  PhotoDuplicatesResponse,
  PhotoEditRecipe,
  PhotoFolderNode,
  PhotoItem,
  PhotoLibraryStats,
  PhotoListResponse,
  TimelineBucket,
  TripPhotoMatchesResponse,
} from "./types";

export const DEFAULT_RECIPE: PhotoEditRecipe = {
  preset: "original",
  exposure: 0,
  contrast: 0,
  highlights: 0,
  shadows: 0,
  warmth: 0,
  tint: 0,
  vibrance: 0,
  saturation: 0,
  sharpness: 0,
  vignette: 0,
  rotate_deg: 0,
  straighten_deg: 0,
  flip_h: false,
  crop: null,
};

export function photoThumbUrl(id: number, size: "sm" | "lg" = "sm", version = 1): string {
  return apiUrl(`/api/photos/items/${id}/thumb?size=${size}&v=${version}`);
}

export function photoMediaUrl(id: number): string {
  return apiUrl(`/api/photos/items/${id}/media`);
}

export interface PhotoQueryParams {
  q?: string;
  album_id?: number | null;
  folder?: string | null;
  year_month?: string | null;
  on_this_day?: boolean;
  favorites_only?: boolean;
  min_rating?: number;
  flag?: string;
  media_type?: string;
  has_gps?: boolean;
  has_edits?: boolean;
  creations_only?: boolean;
  parent_id?: number;
  trashed?: boolean;
  limit?: number;
  offset?: number;
}

export const photosApi = {
  getStatus: (): Promise<PhotoLibraryStats> => apiFetch("/api/photos/status"),

  updateRootSetting: (photos_library_root: string): Promise<PhotoLibraryStats> =>
    apiFetch("/api/photos/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photos_library_root }),
    }),

  scanLibrary: (
    forceRehash = false
  ): Promise<{
    ok: boolean;
    scanned: number;
    added: number;
    updated: number;
    unchanged?: number;
    removed: number;
    orphan_thumbs_removed?: number;
    total: number;
  }> => apiFetch(`/api/photos/scan?force_rehash=${forceRehash ? "true" : "false"}`, { method: "POST" }),

  getTimelineBuckets: (params?: { media_type?: string; favorites_only?: boolean }): Promise<TimelineBucket[]> => {
    const sp = new URLSearchParams();
    if (params?.media_type) sp.set("media_type", params.media_type);
    if (params?.favorites_only) sp.set("favorites_only", "true");
    const qs = sp.toString();
    return apiFetch(`/api/photos/timeline-buckets${qs ? `?${qs}` : ""}`);
  },

  getFolders: (): Promise<PhotoFolderNode[]> => apiFetch("/api/photos/folders"),

  listItems: (params: PhotoQueryParams = {}): Promise<PhotoListResponse> => {
    const sp = new URLSearchParams();
    if (params.q) sp.set("q", params.q);
    if (params.album_id != null) sp.set("album_id", String(params.album_id));
    if (params.folder != null && params.folder !== "") sp.set("folder", params.folder);
    if (params.year_month) sp.set("year_month", params.year_month);
    if (params.on_this_day) sp.set("on_this_day", "true");
    if (params.favorites_only) sp.set("favorites_only", "true");
    if (params.min_rating && params.min_rating > 0) sp.set("min_rating", String(params.min_rating));
    if (params.flag) sp.set("flag", params.flag);
    if (params.media_type) sp.set("media_type", params.media_type);
    if (params.has_gps !== undefined) sp.set("has_gps", params.has_gps ? "true" : "false");
    if (params.has_edits) sp.set("has_edits", "true");
    if (params.creations_only) sp.set("creations_only", "true");
    if (params.parent_id != null) sp.set("parent_id", String(params.parent_id));
    if (params.trashed) sp.set("trashed", "true");
    if (params.limit != null) sp.set("limit", String(params.limit));
    if (params.offset != null) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return apiFetch(`/api/photos/items${qs ? `?${qs}` : ""}`);
  },

  getItem: (id: number): Promise<PhotoItem> => apiFetch(`/api/photos/items/${id}`),

  patchItem: (
    id: number,
    patch: Partial<{
      rating: number;
      flag: string;
      favorite: boolean;
      user_tags: string[];
      notes: string;
      location_label: string;
    }>
  ): Promise<PhotoItem> =>
    apiFetch(`/api/photos/items/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),

  batchUpdate: (payload: {
    photo_ids: number[];
    rating?: number;
    flag?: string;
    favorite?: boolean;
    add_tag?: string;
    album_id?: number;
    action?: "update" | "trash" | "restore" | "permanent_delete";
  }): Promise<{ ok: boolean; action: string; affected: number }> =>
    apiFetch("/api/photos/items/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  saveRecipe: (id: number, recipe: PhotoEditRecipe): Promise<PhotoItem> =>
    apiFetch(`/api/photos/items/${id}/recipe`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(recipe),
    }),

  exportItem: (
    id: number,
    payload: { format: "jpeg" | "png" | "webp"; quality: number; save_to_creations: boolean }
  ): Promise<{ ok: boolean; item: PhotoItem }> =>
    apiFetch(`/api/photos/items/${id}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  uploadFiles: async (
    files: File[],
    albumId?: number | null
  ): Promise<{
    ok: boolean;
    imported_count: number;
    duplicate_count: number;
    items: PhotoItem[];
    errors: string[];
  }> => {
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    if (albumId != null) fd.append("album_id", String(albumId));
    const res = await fetch(apiUrl("/api/photos/upload"), { method: "POST", body: fd });
    const text = await res.text();
    const data = text ? JSON.parse(text) : {};
    if (!res.ok) throw new Error(data.detail || `Upload failed (${res.status})`);
    return data;
  },

  importTakeoutZip: async (
    file: File
  ): Promise<{ ok: boolean; imported: number; duplicates: number; skipped: number }> => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(apiUrl("/api/photos/import-takeout"), { method: "POST", body: fd });
    const text = await res.text();
    const data = text ? JSON.parse(text) : {};
    if (!res.ok) throw new Error(data.detail || `Takeout import failed (${res.status})`);
    return data;
  },

  importTakeoutDir: (
    source_dir: string
  ): Promise<{ ok: boolean; imported: number; duplicates: number; skipped: number }> =>
    apiFetch("/api/photos/import-takeout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_dir }),
    }),

  getPhoneDropInfo: (port = 8080): Promise<PhoneDropInfoResponse> =>
    apiFetch(`/api/photos/phone-drop-info?port=${port}`),

  getDuplicates: (): Promise<PhotoDuplicatesResponse> => apiFetch("/api/photos/duplicates"),

  resolveDuplicate: (payload: {
    keep_id: number;
    remove_ids: number[];
    mode: "trash" | "reject";
  }): Promise<{ ok: boolean; keep_id: number; removed: number }> =>
    apiFetch("/api/photos/duplicates/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  emptyTrash: (): Promise<{ ok: boolean; deleted: number }> =>
    apiFetch("/api/photos/trash/empty", { method: "POST" }),

  listAlbums: (): Promise<PhotoAlbum[]> => apiFetch("/api/photos/albums"),

  createAlbum: (payload: { name: string; description?: string; photo_ids?: number[] }): Promise<PhotoAlbum> =>
    apiFetch("/api/photos/albums", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  updateAlbum: (
    albumId: number,
    payload: Partial<{ name: string; description: string; cover_photo_id: number }>
  ): Promise<PhotoAlbum> =>
    apiFetch(`/api/photos/albums/${albumId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteAlbum: (albumId: number): Promise<{ ok: boolean }> =>
    apiFetch(`/api/photos/albums/${albumId}`, { method: "DELETE" }),

  modifyAlbumItems: (albumId: number, photo_ids: number[], action: "add" | "remove" = "add") =>
    apiFetch(`/api/photos/albums/${albumId}/items`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photo_ids, action }),
    }),

  runVision: (
    photo_ids: number[],
    provider: "auto" | "local" | "gemini" = "auto"
  ): Promise<{ analyzed: number; items: PhotoItem[]; errors: string[] }> =>
    apiFetch("/api/photos/ai/vision", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photo_ids, provider }),
    }),

  runAiGenerate: (payload: {
    photo_id: number;
    prompt: string;
    preset: string;
    model: string;
    aspect_ratio?: string | null;
    use_previous_interaction?: boolean;
  }): Promise<{ ok: boolean; interaction_id: string; model: string; item: PhotoItem }> =>
    apiFetch("/api/photos/ai/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getTripMatches: (tripId: number): Promise<TripPhotoMatchesResponse> =>
    apiFetch(`/api/photos/trip-matches/${tripId}`),

  createTripAlbum: (
    tripId: number
  ): Promise<{ ok: boolean; album_id: number; name: string; matched: number }> =>
    apiFetch(`/api/photos/trip-matches/${tripId}/create-album`, { method: "POST" }),

  buildParlorPack: (payload: {
    game_type: "trivia" | "crossword";
    title: string;
    album_id?: number | null;
    photo_ids?: number[];
    use_gemini?: boolean;
  }): Promise<ParlorPhotoPackResponse> =>
    apiFetch("/api/photos/parlor-pack", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  castToTv: (payload: {
    device_id: number;
    source: string;
    port?: number;
  }): Promise<{ ok: boolean; message: string; tv_url: string }> =>
    apiFetch("/api/photos/cast-tv", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
