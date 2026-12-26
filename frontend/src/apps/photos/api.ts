import { request } from "../../core/http";
import { getDemoFaceThumbUrl, getDemoPhotoUrl } from "../../demo/demoMedia";

const apiFetch = request;
const apiUrl = (path: string) => path;
import type {
  DarkroomTvDevice,
  DiscoveredTvDevice,
  DocumentClutterScanResponse,
  DocumentLocalVerifyResponse,
  FaceAutoTagBatchInfo,
  FaceAutoTagResponse,
  FaceScanProgressStatus,
  ImportProgressStatus,
  ParlorPhotoPackResponse,
  PhoneDropInfoResponse,
  PhotoAlbum,
  PhotoAutoTrashResponse,
  PhotoBurstAiPickResponse,
  PhotoDuplicatesResponse,
  PhotoEditRecipe,
  PhotoFacetsResponse,
  PhotoFaceTag,
  PhotoFolderNode,
  PhotoItem,
  PhotoLibraryStats,
  PhotoListResponse,
  PhotoMemoriesResponse,
  PhotoPeopleResponse,
  PhotoPerson,
  PhotoSortBy,
  PhotoSortDir,
  PlacesExploreResponse,
  ScanProgressStatus,
  SimilarPhotosResponse,
  SmartTopic,
  SubjectsExploreResponse,
  TimelineBucket,
  TripPhotoMatchesResponse,
  TvCastSessionState,
  VisualIndexStatusResponse,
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
  if (import.meta.env.VITE_DEMO_MODE === "true") {
    return getDemoPhotoUrl(id);
  }
  return apiUrl(`/api/photos/items/${id}/thumb?size=${size}&v=${version}`);
}

export function photoMediaUrl(id: number): string {
  if (import.meta.env.VITE_DEMO_MODE === "true") {
    return getDemoPhotoUrl(id);
  }
  return apiUrl(`/api/photos/items/${id}/media`);
}

export function photoTvImageUrl(id: number, version = 1): string {
  if (import.meta.env.VITE_DEMO_MODE === "true") {
    return getDemoPhotoUrl(id);
  }
  return apiUrl(`/api/photos/items/${id}/tv-image.jpg?v=${version}`);
}

export function faceThumbUrl(faceId: number): string {
  if (import.meta.env.VITE_DEMO_MODE === "true") {
    return getDemoFaceThumbUrl(faceId);
  }
  return apiUrl(`/api/photos/faces/${faceId}/thumb`);
}

export interface PhotoQueryParams {
  q?: string;
  album_id?: number | null;
  folder?: string | null;
  year_month?: string | null;
  anchor_year_month?: string | null;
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
  trash_reason_only?: boolean;
  camera_model?: string;
  location_label?: string;
  person_id?: number | null;
  scene?: string;
  tag?: string;
  date_from?: string;
  date_to?: string;
  no_camera_exif?: boolean;
  hide_rejects?: boolean;
  clean_showcase?: boolean;
  sort_by?: PhotoSortBy;
  sort_dir?: PhotoSortDir;
  random_seed?: number;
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

  updateAutoTrashSetting: (auto_trash_on_scan: boolean): Promise<PhotoLibraryStats> =>
    apiFetch("/api/photos/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ auto_trash_on_scan }),
    }),

  scanLibrary: (
    forceRehash = false,
    background = false
  ): Promise<ScanProgressStatus> =>
    apiFetch(
      `/api/photos/update-vault?force_rehash=${forceRehash ? "true" : "false"}&background=${
        background ? "true" : "false"
      }`,
      { method: "POST" }
    ),

  getScanStatus: (): Promise<ScanProgressStatus> => apiFetch("/api/photos/scan/status"),

  getFacets: (): Promise<PhotoFacetsResponse> => apiFetch("/api/photos/facets"),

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
    if (params.anchor_year_month) sp.set("anchor_year_month", params.anchor_year_month);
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
    if (params.trash_reason_only) sp.set("trash_reason_only", "true");
    if (params.camera_model) sp.set("camera_model", params.camera_model);
    if (params.location_label) sp.set("location_label", params.location_label);
    if (params.person_id != null) sp.set("person_id", String(params.person_id));
    if (params.scene) sp.set("scene", params.scene);
    if (params.tag) sp.set("tag", params.tag);
    if (params.date_from) sp.set("date_from", params.date_from);
    if (params.date_to) sp.set("date_to", params.date_to);
    if (params.no_camera_exif) sp.set("no_camera_exif", "true");
    if (params.hide_rejects) sp.set("hide_rejects", "true");
    if (params.clean_showcase) sp.set("clean_showcase", "true");
    if (params.sort_by) sp.set("sort_by", params.sort_by);
    if (params.sort_dir) sp.set("sort_dir", params.sort_dir);
    if (params.random_seed != null) sp.set("random_seed", String(params.random_seed));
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
      captured_at: string;
    }>
  ): Promise<PhotoItem> =>
    apiFetch(`/api/photos/items/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),

  repairDates: (payload: {
    photo_ids: number[];
    mode: "infer_from_path" | "set_date" | "shift_hours";
    captured_at?: string;
    shift_hours?: number;
    location_label?: string;
  }): Promise<{ ok: boolean; mode: string; updated: number; skipped: number }> =>
    apiFetch("/api/photos/items/repair-dates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  batchUpdate: (payload: {
    photo_ids: number[];
    rating?: number;
    flag?: string;
    favorite?: boolean;
    add_tag?: string;
    album_id?: number;
    action?: "update" | "trash" | "restore" | "permanent_delete" | "exempt_cull";
    trash_reason?: string;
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
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      throw new Error("Uploading files requires a local Credenza server.");
    }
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
    file: File,
    background = false
  ): Promise<ImportProgressStatus> => {
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      throw new Error("Takeout ZIP import requires a local Credenza server.");
    }
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(
      apiUrl(`/api/photos/import-takeout?background=${background ? "true" : "false"}`),
      { method: "POST", body: fd }
    );
    const text = await res.text();
    const data = text ? JSON.parse(text) : {};
    if (!res.ok) throw new Error(data.detail || `Takeout import failed (${res.status})`);
    return data;
  },

  importTakeoutDir: (
    source_dir: string,
    background = false
  ): Promise<ImportProgressStatus> =>
    apiFetch(`/api/photos/import-takeout?background=${background ? "true" : "false"}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_dir }),
    }),

  getImportStatus: (): Promise<ImportProgressStatus> => apiFetch("/api/photos/import-status"),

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

  aiPickBurstWinner: (photo_ids: number[]): Promise<PhotoBurstAiPickResponse> =>
    apiFetch("/api/photos/duplicates/ai-pick", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photo_ids }),
      timeoutMs: 95_000,
    }),

  autoTrashBlurryBlank: (
    payload: {
      dry_run?: boolean;
      include_ai_blur?: boolean;
      severe_blur_threshold?: number;
      ai_blur_max_sharpness?: number;
    } = {}
  ): Promise<PhotoAutoTrashResponse> =>
    apiFetch("/api/photos/cull/auto-trash", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dry_run: false, include_ai_blur: true, ...payload }),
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

  getTvDevices: (): Promise<{
    devices: DarkroomTvDevice[];
    chromecast_available: boolean;
    airplay_available: boolean;
  }> => apiFetch("/api/photos/tv/devices"),

  discoverTvDevices: (timeoutS = 3.5): Promise<{ devices: DiscoveredTvDevice[] }> =>
    apiFetch(`/api/photos/tv/discover?timeout_s=${timeoutS}`, { method: "POST" }),

  addTvDevice: (payload: {
    name: string;
    host: string;
    port?: number | null;
    device_type: string;
    is_default?: boolean;
  }): Promise<DarkroomTvDevice> =>
    apiFetch("/api/photos/tv/devices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteTvDevice: (deviceId: number): Promise<{ ok: boolean }> =>
    apiFetch(`/api/photos/tv/devices/${deviceId}`, { method: "DELETE" }),

  startAppleTvPair: (deviceId: number): Promise<{ ok: boolean; message: string }> =>
    apiFetch(`/api/photos/tv/appletv/${deviceId}/pair/start`, { method: "POST" }),

  finishAppleTvPair: (deviceId: number, pin: string): Promise<{ ok: boolean; message: string }> =>
    apiFetch(`/api/photos/tv/appletv/${deviceId}/pair/finish`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    }),

  startTvCast: (payload: {
    device_id?: number | null;
    source?: string;
    photo_ids?: number[];
    person_id?: number | null;
    location_label?: string;
    scene?: string;
    tag?: string;
    date_from?: string;
    date_to?: string;
    favorites_only?: boolean;
    interval_sec?: number;
    shuffle?: boolean;
    port?: number;
  }): Promise<TvCastSessionState> =>
    apiFetch("/api/photos/tv/cast", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getTvSession: (): Promise<TvCastSessionState> => apiFetch("/api/photos/tv/session"),

  controlTvSession: (payload: {
    action: "next" | "prev" | "pause" | "resume" | "stop" | "goto" | "set_interval";
    index?: number;
    interval_sec?: number;
  }): Promise<TvCastSessionState> =>
    apiFetch("/api/photos/tv/session/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getExploreSubjects: (): Promise<SubjectsExploreResponse> =>
    apiFetch("/api/photos/explore/subjects"),

  createSmartTopic: (payload: {
    name: string;
    query: Record<string, unknown>;
  }): Promise<SmartTopic> =>
    apiFetch("/api/photos/explore/topics", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteSmartTopic: (topicId: number): Promise<{ ok: boolean }> =>
    apiFetch(`/api/photos/explore/topics/${topicId}`, { method: "DELETE" }),

  getExplorePlaces: (): Promise<PlacesExploreResponse> =>
    apiFetch("/api/photos/explore/places"),

  getMemories: (limit = 6): Promise<PhotoMemoriesResponse> =>
    apiFetch(`/api/photos/memories?limit=${limit}`),

  listPeople: (includeHidden = false): Promise<PhotoPeopleResponse> =>
    apiFetch(`/api/photos/people?include_hidden=${includeHidden ? "true" : "false"}`),

  scanFaces: (payload: {
    limit?: number;
    rescan?: boolean;
    background?: boolean;
  }): Promise<FaceScanProgressStatus> =>
    apiFetch("/api/photos/people/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getFaceScanStatus: (): Promise<FaceScanProgressStatus> =>
    apiFetch("/api/photos/people/scan/status"),

  updatePerson: (
    personId: number,
    payload: { name?: string; hidden?: boolean; cover_face_id?: number }
  ): Promise<PhotoPerson> =>
    apiFetch(`/api/photos/people/${personId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listPersonFaces: (
    personId: number,
    limit = 48,
    offset = 0
  ): Promise<import("./types").PersonFacesResponse> =>
    apiFetch(
      `/api/photos/people/${personId}/faces?limit=${limit}&offset=${offset}`
    ),

  mergePeople: (source_ids: number[], target_id: number): Promise<PhotoPerson> =>
    apiFetch("/api/photos/people/merge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_ids, target_id }),
    }),

  consolidateDuplicatePeople: (): Promise<{
    ok: boolean;
    merged_groups: number;
    merged_clusters: number;
    names_merged: string[];
  }> =>
    apiFetch("/api/photos/people/consolidate-names", {
      method: "POST",
    }),

  getPhotoFaces: (photoId: number): Promise<{ faces: PhotoFaceTag[] }> =>
    apiFetch(`/api/photos/items/${photoId}/faces`),

  autoTagFaces: (payload: {
    threshold?: number;
    dry_run?: boolean;
  }): Promise<FaceAutoTagResponse> =>
    apiFetch("/api/photos/people/auto-tag", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getLastAutoTag: (): Promise<{ last_batch: FaceAutoTagBatchInfo | null }> =>
    apiFetch("/api/photos/people/auto-tag/last"),

  undoAutoTagFaces: (batch_id?: number): Promise<{ ok: boolean; batch_id: number; restored_faces: number }> =>
    apiFetch("/api/photos/people/auto-tag/undo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(batch_id != null ? { batch_id } : {}),
    }),

  reassignFace: (
    faceId: number,
    payload: { person_id?: number; unassign?: boolean }
  ): Promise<{ face_id: number; photo_id: number; person_id: number; faces: PhotoFaceTag[] }> =>
    apiFetch(`/api/photos/faces/${faceId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  findSimilarPhotos: (
    photoId: number,
    opts?: { mode?: "hybrid" | "visual" | "people"; limit?: number; min_score?: number }
  ): Promise<SimilarPhotosResponse> => {
    const sp = new URLSearchParams();
    if (opts?.mode) sp.set("mode", opts.mode);
    if (opts?.limit != null) sp.set("limit", String(opts.limit));
    if (opts?.min_score != null) sp.set("min_score", String(opts.min_score));
    const q = sp.toString();
    return apiFetch(`/api/photos/items/${photoId}/similar${q ? `?${q}` : ""}`);
  },

  getVisualIndexStatus: (): Promise<VisualIndexStatusResponse> =>
    apiFetch("/api/photos/similarity/status"),

  startVisualIndex: (payload?: {
    limit?: number;
    recompute?: boolean;
    background?: boolean;
  }): Promise<VisualIndexStatusResponse> =>
    apiFetch("/api/photos/similarity/index", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? { limit: 2000, background: true }),
    }),

  scanDocumentClutter: (payload?: {
    categories?: string[];
    include_visual_heuristic?: boolean;
    limit?: number;
  }): Promise<DocumentClutterScanResponse> =>
    apiFetch("/api/photos/cull/documents/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? {}),
    }),

  verifyDocumentClutterLocal: (photo_ids: number[]): Promise<DocumentLocalVerifyResponse> =>
    apiFetch("/api/photos/cull/documents/verify-local", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photo_ids }),
      timeoutMs: 180_000,
    }),

  semanticSearch: (
    q: string,
    limit = 48
  ): Promise<{
    query: string;
    model: string;
    visual_ready: boolean;
    indexed: number;
    total: number;
    results: Array<{ item: PhotoItem; score: number; match_pct: number; reasons: string[] }>;
  }> =>
    apiFetch(`/api/photos/semantic-search?q=${encodeURIComponent(q)}&limit=${limit}`),

  listAlbumShares: (
    albumId: number
  ): Promise<{
    shares: Array<{
      token: string;
      album_id: number;
      label: string;
      expires_at: string;
      created_at: string;
      revoked: boolean;
      share_hash: string;
    }>;
  }> => apiFetch(`/api/photos/albums/${albumId}/shares`),

  createAlbumShare: (
    albumId: number,
    payload: { label?: string; expires_in_days?: number | null }
  ): Promise<{
    token: string;
    album_id: number;
    label: string;
    expires_at: string;
    created_at: string;
    revoked: boolean;
    share_hash: string;
  }> =>
    apiFetch(`/api/photos/albums/${albumId}/shares`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  revokeAlbumShare: (albumId: number, token: string): Promise<{ ok: boolean }> =>
    apiFetch(`/api/photos/albums/${albumId}/shares/${encodeURIComponent(token)}`, {
      method: "DELETE",
    }),

  getSharedAlbum: (
    token: string
  ): Promise<{
    album: {
      id: number;
      name: string;
      description: string;
      label: string;
      photo_count: number;
      expires_at: string;
    };
    photos: PhotoItem[];
  }> => apiFetch(`/api/photos/shared/${encodeURIComponent(token)}`),
};
