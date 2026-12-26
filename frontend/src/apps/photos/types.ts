export type PhotosTab =
  | "photos_timeline"
  | "photos_explore"
  | "photos_albums"
  | "photos_cull"
  | "photos_agent";

export interface PhotoCropRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PhotoEditRecipe {
  preset: string;
  exposure: number;
  contrast: number;
  highlights: number;
  shadows: number;
  warmth: number;
  tint: number;
  vibrance: number;
  saturation: number;
  sharpness: number;
  vignette: number;
  rotate_deg: number;
  straighten_deg: number;
  flip_h: boolean;
  crop?: PhotoCropRect | null;
}

export interface PhotoItem {
  id: number;
  rel_path: string;
  filename: string;
  ext: string;
  media_type: "photo" | "raw" | "video" | string;
  folder_rel: string;
  sha256: string;
  dhash: string;
  sharpness: number;
  file_size: number;
  width: number;
  height: number;
  duration_sec?: number | null;
  captured_at: string;
  captured_date: string;
  year_month: string;
  month_day: string;
  camera_make: string;
  camera_model: string;
  lens_model: string;
  focal_length_mm?: number | null;
  aperture?: number | null;
  shutter_speed: string;
  iso?: number | null;
  gps_lat?: number | null;
  gps_lon?: number | null;
  location_label: string;
  palette: string[];
  rating: number;
  flag: "unflagged" | "pick" | "reject" | string;
  favorite: boolean;
  user_tags: string[];
  people_names?: string[];
  notes: string;
  ai_caption: string;
  ai_tags: string[];
  ocr_text: string;
  ai_scene: string;
  ai_model: string;
  ai_analyzed_at?: string | null;
  has_edits: boolean;
  edit_recipe: Partial<PhotoEditRecipe>;
  parent_id?: number | null;
  ai_interaction_id: string;
  trashed: boolean;
  trash_reason?: string;
  auto_cull_exempt?: boolean;
  thumb_version: number;
  created_at: string;
  updated_at: string;
}

export interface PhotoListResponse {
  items: PhotoItem[];
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
}

export interface TimelineBucket {
  year_month: string;
  year: string;
  month: string;
  count: number;
}

export interface PhotoFolderNode {
  folder_rel: string;
  label: string;
  count: number;
}

export interface PhotoLibraryStats {
  configured_root: string;
  active_root: string;
  using_fallback_root: boolean;
  total_items: number;
  photo_count: number;
  raw_count: number;
  video_count: number;
  favorite_count: number;
  edited_count: number;
  creations_count: number;
  geotagged_count: number;
  analyzed_count: number;
  trashed_count: number;
  on_this_day_count: number;
  album_count: number;
  total_bytes: number;
  auto_trash_on_scan?: boolean;
}

export interface PhotoAlbum {
  id: number;
  name: string;
  description: string;
  cover_photo_id?: number | null;
  item_count: number;
  created_at: string;
  updated_at: string;
}

export interface PhotoDuplicateGroup {
  group_id: string;
  match_type: "exact_sha256" | "perceptual_burst" | string;
  recommended_keep_id: number;
  items: PhotoItem[];
}

export interface PhotoDuplicatesResponse {
  exact_groups: PhotoDuplicateGroup[];
  burst_groups: PhotoDuplicateGroup[];
  total_reclaimable_items: number;
}

export interface PhotoBurstAiPickResponse {
  winner_id: number;
  reason: string;
  model: string;
  notes: Record<string, string>;
}

export interface PhotoAutoTrashResponse {
  ok: boolean;
  dry_run: boolean;
  matched_count: number;
  trashed_count: number;
  counts_by_reason: Record<string, number>;
  sample_ids: number[];
}

export interface PhoneDropInfoResponse {
  lan_ip: string;
  port: number;
  upload_url: string;
  tv_url: string;
  upload_qr_svg: string;
  tv_qr_svg: string;
}

export interface TripPhotoMatchesResponse {
  trip_id: number;
  trip_name: string;
  destination_city: string;
  start_date: string;
  end_date: string;
  total_matches: number;
  items: PhotoItem[];
  by_day: Record<string, PhotoItem[]>;
}

export interface ParlorPhotoPackResponse {
  puzzle_id: number;
  game_type: string;
  title: string;
  item_count: number;
  launch_hash: string;
}

export type PhotoSortBy =
  | "captured_at"
  | "imported_at"
  | "file_mtime"
  | "filename"
  | "folder"
  | "rating"
  | "sharpness"
  | "file_size"
  | "resolution"
  | "random";

export type PhotoSortDir = "asc" | "desc";
export type PhotoViewLayout = "grid" | "table";
export type PhotoGroupBy = "none" | "month" | "day" | "folder";
export type PhotoAspectMode = "justified" | "cover" | "contain";

export interface PhotoFacetBucket {
  value: string;
  label: string;
  count: number;
}

export interface PhotoFacetsResponse {
  cameras: PhotoFacetBucket[];
  locations: PhotoFacetBucket[];
  scenes?: PhotoFacetBucket[];
  people?: PhotoFacetBucket[];
  flags: Record<string, number>;
  media_types: Record<string, number>;
  no_gps_count: number;
  no_exif_camera_count: number;
  trashed_count: number;
}

export interface ScanProgressStatus {
  ok?: boolean;
  started?: boolean;
  already_running?: boolean;
  running: boolean;
  phase: string;
  total_candidates: number;
  processed: number;
  scanned: number;
  added: number;
  updated: number;
  moved: number;
  unchanged: number;
  removed: number;
  orphan_thumbs_removed: number;
  total: number;
  eta_sec: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  last_error?: string;
}

export interface ImportProgressStatus {
  ok?: boolean;
  started?: boolean;
  already_running?: boolean;
  running: boolean;
  kind: string;
  source_label: string;
  phase: string;
  total_files: number;
  processed: number;
  imported: number;
  duplicates: number;
  skipped: number;
  current_file: string;
  eta_sec: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  last_error?: string;
}

export type TvDeviceType = "firetv" | "googletv" | "androidtv" | "appletv" | "chromecast";

export interface DarkroomTvDevice {
  id: number;
  name: string;
  device_type: TvDeviceType | string;
  host: string;
  port: number;
  is_default: boolean;
  last_connected_at?: string | null;
  created_at: string;
  paired?: boolean | null;
}

export interface DiscoveredTvDevice {
  name: string;
  host: string;
  port: number;
  device_type: TvDeviceType | string;
  model: string;
  identifier: string;
  already_saved: boolean;
  saved_device_id?: number | null;
}

export interface TvCastItemBrief {
  id: number;
  filename: string;
  location_label: string;
  captured_date: string;
  media_type: string;
  thumb_version: number;
}

export interface TvCastSessionState {
  active: boolean;
  session_id: string;
  device_id?: number | null;
  device_name: string;
  device_type: string;
  source: string;
  total_items: number;
  current_index: number;
  playing: boolean;
  interval_sec: number;
  tv_url: string;
  qr_svg: string;
  last_error: string;
  current_item?: TvCastItemBrief | null;
  items: TvCastItemBrief[];
}

export interface PhotoPerson {
  id: number;
  name: string;
  cover_face_id?: number | null;
  hidden: boolean;
  photo_count: number;
  face_count: number;
  cover_photo_id?: number | null;
  created_at: string;
  updated_at: string;
}

export interface PersonFaceOption {
  face_id: number;
  photo_id: number;
  captured_at: string;
  confidence: number;
  favorite: boolean;
  camera_model: string;
  rel_path?: string;
}

export interface PersonFacesResponse {
  person_id: number;
  name: string;
  cover_face_id?: number | null;
  total: number;
  has_more: boolean;
  faces: PersonFaceOption[];
}

export interface PhotoPeopleResponse {
  people: PhotoPerson[];
  scanned_photos: number;
  unscanned_photos: number;
  total_faces: number;
  named_people: number;
  unnamed_clusters: number;
  engine_available: boolean;
}

export interface FaceScanProgressStatus {
  ok?: boolean;
  started?: boolean;
  already_running?: boolean;
  running: boolean;
  phase: string;
  total_candidates: number;
  processed: number;
  scanned: number;
  faces_found: number;
  new_people: number;
  remaining: number;
  photos_per_sec?: number;
  eta_sec: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  last_error?: string;
}

export interface PhotoFaceTag {
  face_id: number;
  photo_id: number;
  person_id?: number | null;
  person_name: string;
  person_hidden: boolean;
  bbox: number[];
  confidence: number;
}

export interface SubjectCard {
  scene: string;
  label: string;
  count: number;
  cover_photo_id?: number | null;
  cover_thumb_version: number;
  sample_photo_ids: number[];
}

export interface TagChip {
  tag: string;
  label: string;
  count: number;
  source: "ai" | "user" | "both" | string;
  cover_photo_id?: number | null;
  cover_thumb_version: number;
}

export interface SmartTopic {
  id: number;
  name: string;
  query: {
    scene?: string;
    tag?: string;
    location_label?: string;
    person_id?: number;
    q?: string;
    favorites_only?: boolean;
    date_from?: string;
    date_to?: string;
  };
  count: number;
  cover_photo_id?: number | null;
  cover_thumb_version: number;
  created_at: string;
}

export interface SubjectsExploreResponse {
  scenes: SubjectCard[];
  tags: TagChip[];
  topics: SmartTopic[];
  total_photos: number;
  analyzed_count: number;
  unanalyzed_count: number;
}

export interface PlaceCard {
  location_label: string;
  city: string;
  region: string;
  country: string;
  count: number;
  avg_lat?: number | null;
  avg_lon?: number | null;
  date_min: string;
  date_max: string;
  cover_photo_id?: number | null;
  cover_thumb_version: number;
}

export interface AutoTripCard {
  trip_key: string;
  title: string;
  primary_location: string;
  locations: string[];
  start_date: string;
  end_date: string;
  day_span: number;
  count: number;
  cover_photo_id?: number | null;
  cover_thumb_version: number;
  photo_ids: number[];
}

export interface PlacesExploreResponse {
  places: PlaceCard[];
  regions: { label: string; count: number }[];
  trips: AutoTripCard[];
  geotagged_count: number;
}

export interface CastFilterPreset {
  person_id?: number | null;
  person_name?: string;
  location_label?: string;
  scene?: string;
  tag?: string;
  date_from?: string;
  date_to?: string;
  favorites_only?: boolean;
}

export interface FaceAutoTagPersonSummary {
  person_id: number;
  name: string;
  count: number;
  sample_face_ids: number[];
}

export interface FaceAutoTagResponse {
  dry_run: boolean;
  threshold: number;
  matched_faces: number;
  affected_clusters: number;
  matches_by_person: FaceAutoTagPersonSummary[];
  batch_id?: number | null;
}

export interface FaceAutoTagBatchInfo {
  batch_id: number;
  threshold: number;
  matched_faces: number;
  created_at: string;
}

export interface VisualIndexProgress {
  running: boolean;
  phase: string;
  total_candidates: number;
  processed: number;
  indexed: number;
  remaining: number;
  photos_per_sec: number;
  eta_sec?: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  last_error?: string;
}

export interface VisualIndexStatusResponse {
  available: boolean;
  model: string;
  indexed: number;
  total: number;
  progress: VisualIndexProgress;
}

export interface SimilarPhotoHit {
  item: PhotoItem;
  score: number;
  match_pct: number;
  reasons: string[];
}

export interface SimilarPhotosResponse {
  anchor: PhotoItem;
  mode: "hybrid" | "visual" | "people" | string;
  visual_index: VisualIndexStatusResponse;
  results: SimilarPhotoHit[];
}

export interface DocumentClutterCandidate {
  item: PhotoItem;
  category: "receipt" | "financial_statement" | "paper_doc_screenshot" | string;
  confidence: number;
  reason: string;
  needs_local_verify: boolean;
}

export interface DocumentClutterScanResponse {
  total_scanned: number;
  unanalyzed_photo_count: number;
  counts_by_category: Record<string, number>;
  candidates: DocumentClutterCandidate[];
}

export interface DocumentLocalVerifyResponse {
  verified: number;
  results: Array<{
    photo_id: number;
    category: string;
    reason: string;
    model: string;
  }>;
  errors: string[];
}

export interface PhotoMemoryCard {
  id: string;
  kind: "on_this_day" | "year_best" | "trip" | "person" | "favorites" | "place" | string;
  title: string;
  subtitle: string;
  badge: string;
  count: number;
  cover_photo_id?: number | null;
  cover_thumb_version: number;
  filter: CastFilterPreset & { on_this_day?: boolean };
  items: PhotoItem[];
}

export interface PhotoMemoriesResponse {
  memories: PhotoMemoryCard[];
}
