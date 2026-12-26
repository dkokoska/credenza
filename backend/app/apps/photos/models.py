from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PhotoCropRect(BaseModel):
    x: float = Field(default=0.0, ge=0.0, le=1.0)
    y: float = Field(default=0.0, ge=0.0, le=1.0)
    w: float = Field(default=1.0, gt=0.01, le=1.0)
    h: float = Field(default=1.0, gt=0.01, le=1.0)


class PhotoEditRecipe(BaseModel):
    preset: str = "original"
    exposure: float = Field(default=0.0, ge=-2.0, le=2.0)
    contrast: float = Field(default=0.0, ge=-100.0, le=100.0)
    highlights: float = Field(default=0.0, ge=-100.0, le=100.0)
    shadows: float = Field(default=0.0, ge=-100.0, le=100.0)
    warmth: float = Field(default=0.0, ge=-100.0, le=100.0)
    tint: float = Field(default=0.0, ge=-100.0, le=100.0)
    vibrance: float = Field(default=0.0, ge=-100.0, le=100.0)
    saturation: float = Field(default=0.0, ge=-100.0, le=100.0)
    sharpness: float = Field(default=0.0, ge=0.0, le=100.0)
    vignette: float = Field(default=0.0, ge=0.0, le=100.0)
    rotate_deg: int = 0
    straighten_deg: float = Field(default=0.0, ge=-45.0, le=45.0)
    flip_h: bool = False
    crop: Optional[PhotoCropRect] = None


class PhotoItem(BaseModel):
    id: int
    rel_path: str
    filename: str
    ext: str
    media_type: str  # "photo" | "raw" | "video"
    folder_rel: str
    sha256: str
    dhash: str = ""
    sharpness: float = 0.0
    file_size: int
    width: int
    height: int
    duration_sec: Optional[float] = None
    captured_at: str
    captured_date: str
    year_month: str
    month_day: str
    camera_make: str = ""
    camera_model: str = ""
    lens_model: str = ""
    focal_length_mm: Optional[float] = None
    aperture: Optional[float] = None
    shutter_speed: str = ""
    iso: Optional[int] = None
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None
    location_label: str = ""
    palette: List[str] = Field(default_factory=list)
    rating: int = 0
    flag: str = "unflagged"  # "unflagged" | "pick" | "reject"
    favorite: bool = False
    user_tags: List[str] = Field(default_factory=list)
    people_names: List[str] = Field(default_factory=list)
    notes: str = ""
    ai_caption: str = ""
    ai_tags: List[str] = Field(default_factory=list)
    ocr_text: str = ""
    ai_scene: str = ""
    ai_model: str = ""
    ai_analyzed_at: Optional[str] = None
    has_edits: bool = False
    edit_recipe: Dict[str, Any] = Field(default_factory=dict)
    parent_id: Optional[int] = None
    ai_interaction_id: str = ""
    trashed: bool = False
    trash_reason: str = ""
    auto_cull_exempt: bool = False
    thumb_version: int = 1
    created_at: str
    updated_at: str


class PhotoListResponse(BaseModel):
    items: List[PhotoItem]
    total: int
    offset: int
    limit: int
    has_more: bool


class TimelineBucket(BaseModel):
    year_month: str
    year: str
    month: str
    count: int


class PhotoFolderNode(BaseModel):
    folder_rel: str
    label: str
    count: int


class PhotoLibraryStats(BaseModel):
    configured_root: str
    active_root: str
    using_fallback_root: bool
    total_items: int
    photo_count: int
    raw_count: int
    video_count: int
    favorite_count: int
    edited_count: int
    creations_count: int
    geotagged_count: int
    analyzed_count: int
    trashed_count: int
    on_this_day_count: int
    album_count: int
    total_bytes: int
    auto_trash_on_scan: bool = False


class PhotoAlbum(BaseModel):
    id: int
    name: str
    description: str = ""
    cover_photo_id: Optional[int] = None
    item_count: int = 0
    created_at: str
    updated_at: str


class PhotoAlbumCreate(BaseModel):
    name: str
    description: str = ""
    photo_ids: List[int] = Field(default_factory=list)


class PhotoAlbumUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    cover_photo_id: Optional[int] = None


class PhotoAlbumItemsModify(BaseModel):
    photo_ids: List[int] = Field(default_factory=list)
    action: str = "add"  # "add" | "remove"


class PhotoItemPatch(BaseModel):
    rating: Optional[int] = Field(default=None, ge=0, le=5)
    flag: Optional[str] = None  # "unflagged" | "pick" | "reject"
    favorite: Optional[bool] = None
    user_tags: Optional[List[str]] = None
    notes: Optional[str] = None
    location_label: Optional[str] = None
    captured_at: Optional[str] = None


class PhotoFacetBucket(BaseModel):
    value: str
    label: str
    count: int


class PhotoFacetsResponse(BaseModel):
    cameras: List[PhotoFacetBucket] = Field(default_factory=list)
    locations: List[PhotoFacetBucket] = Field(default_factory=list)
    scenes: List[PhotoFacetBucket] = Field(default_factory=list)
    people: List[PhotoFacetBucket] = Field(default_factory=list)
    flags: Dict[str, int] = Field(default_factory=dict)
    media_types: Dict[str, int] = Field(default_factory=dict)
    no_gps_count: int = 0
    no_exif_camera_count: int = 0
    trashed_count: int = 0


class PhotoDateRepairRequest(BaseModel):
    photo_ids: List[int] = Field(default_factory=list)
    mode: str = "infer_from_path"  # "infer_from_path" | "set_date" | "shift_hours"
    captured_at: Optional[str] = None
    shift_hours: Optional[float] = None
    location_label: Optional[str] = None


class PhotoBatchUpdateRequest(BaseModel):
    photo_ids: List[int] = Field(default_factory=list)
    rating: Optional[int] = Field(default=None, ge=0, le=5)
    flag: Optional[str] = None
    favorite: Optional[bool] = None
    add_tag: Optional[str] = None
    album_id: Optional[int] = None
    action: str = "update"  # "update" | "trash" | "restore" | "permanent_delete" | "exempt_cull"
    trash_reason: Optional[str] = None


class PhotoDuplicateGroup(BaseModel):
    group_id: str
    match_type: str  # "exact_sha256" | "perceptual_burst"
    recommended_keep_id: int
    items: List[PhotoItem]


class PhotoDuplicatesResponse(BaseModel):
    exact_groups: List[PhotoDuplicateGroup]
    burst_groups: List[PhotoDuplicateGroup]
    total_reclaimable_items: int


class PhotoDuplicateResolveRequest(BaseModel):
    keep_id: int
    remove_ids: List[int] = Field(default_factory=list)
    mode: str = "trash"  # "trash" | "reject"


class PhotoBurstAiPickRequest(BaseModel):
    photo_ids: List[int] = Field(default_factory=list)


class PhotoBurstAiPickResponse(BaseModel):
    winner_id: int
    reason: str
    model: str
    notes: Dict[str, str] = Field(default_factory=dict)


class PhotoVisionAnalyzeRequest(BaseModel):
    photo_ids: List[int] = Field(default_factory=list)
    provider: str = "auto"  # "auto" | "local" | "gemini"


class PhotoAiGenerateRequest(BaseModel):
    photo_id: int
    prompt: str
    preset: str = "custom"
    model: str = "gemini-nano-banana-2.1"
    aspect_ratio: Optional[str] = None
    use_previous_interaction: bool = False


class PhotoExportRequest(BaseModel):
    format: str = "jpeg"  # "jpeg" | "png" | "webp"
    quality: int = Field(default=92, ge=50, le=100)
    save_to_creations: bool = True


class TakeoutImportRequest(BaseModel):
    source_dir: str


class PhoneDropInfoResponse(BaseModel):
    lan_ip: str
    port: int
    upload_url: str
    tv_url: str
    upload_qr_svg: str
    tv_qr_svg: str


class TripPhotoMatchesResponse(BaseModel):
    trip_id: int
    trip_name: str
    destination_city: str
    start_date: str
    end_date: str
    total_matches: int
    items: List[PhotoItem]
    by_day: Dict[str, List[PhotoItem]]


class ParlorPhotoPackRequest(BaseModel):
    game_type: str = "trivia"  # "trivia" | "crossword"
    title: str = "Family Photo Pack"
    album_id: Optional[int] = None
    photo_ids: List[int] = Field(default_factory=list)
    use_gemini: bool = False


class ParlorPhotoPackResponse(BaseModel):
    puzzle_id: int
    game_type: str
    title: str
    item_count: int
    launch_hash: str


class TvCastPhotosRequest(BaseModel):
    device_id: int
    source: str = "favorites"  # "favorites" | "on_this_day" | "all" | "album:<id>"
    port: int = 8080


class TvCastPhotosResponse(BaseModel):
    ok: bool
    message: str
    tv_url: str


class TvDeviceCreateRequest(BaseModel):
    name: str
    host: str
    port: Optional[int] = None
    device_type: str = "firetv"  # "firetv" | "googletv" | "androidtv" | "appletv" | "chromecast"
    is_default: bool = True


class TvPinPairRequest(BaseModel):
    pin: str


class TvSessionStartRequest(BaseModel):
    device_id: Optional[int] = None
    source: str = "favorites"  # "favorites" | "on_this_day" | "recent" | "album:<id>" | "photo:<id>" | "filter"
    photo_ids: List[int] = Field(default_factory=list)
    person_id: Optional[int] = None
    location_label: Optional[str] = None
    scene: Optional[str] = None
    tag: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    favorites_only: bool = False
    interval_sec: int = Field(default=12, ge=0, le=3600)
    shuffle: bool = False
    port: int = 8080


class SmartTopicCreateRequest(BaseModel):
    name: str
    query: Dict[str, Any] = Field(default_factory=dict)


class PersonUpdateRequest(BaseModel):
    name: Optional[str] = None
    hidden: Optional[bool] = None
    cover_face_id: Optional[int] = None


class PersonMergeRequest(BaseModel):
    source_ids: List[int] = Field(default_factory=list)
    target_id: int


class FaceScanRequest(BaseModel):
    limit: int = Field(default=250, ge=0, le=5000)
    rescan: bool = False
    background: bool = True


class TvSessionControlRequest(BaseModel):
    action: str  # "next" | "prev" | "pause" | "resume" | "stop" | "goto" | "set_interval"
    index: Optional[int] = None
    interval_sec: Optional[int] = None


class PhotosSettingsUpdate(BaseModel):
    photos_library_root: Optional[str] = None
    auto_trash_on_scan: Optional[bool] = None


class PhotoAutoTrashRequest(BaseModel):
    dry_run: bool = False
    include_ai_blur: bool = True
    severe_blur_threshold: float = Field(default=25.0, ge=5.0, le=100.0)
    ai_blur_max_sharpness: float = Field(default=180.0, ge=30.0, le=400.0)


class PhotoAutoTrashResponse(BaseModel):
    ok: bool = True
    dry_run: bool = False
    matched_count: int = 0
    trashed_count: int = 0
    counts_by_reason: Dict[str, int] = Field(default_factory=dict)
    sample_ids: List[int] = Field(default_factory=list)


class FaceAutoTagRequest(BaseModel):
    threshold: float = Field(default=0.62, ge=0.45, le=0.90)
    dry_run: bool = False


class FaceAutoTagPersonSummary(BaseModel):
    person_id: int
    name: str
    count: int
    sample_face_ids: List[int] = Field(default_factory=list)


class FaceAutoTagResponse(BaseModel):
    dry_run: bool = False
    threshold: float = 0.62
    matched_faces: int = 0
    affected_clusters: int = 0
    matches_by_person: List[FaceAutoTagPersonSummary] = Field(default_factory=list)
    batch_id: Optional[int] = None


class FaceAutoTagUndoRequest(BaseModel):
    batch_id: Optional[int] = None


class FaceReassignRequest(BaseModel):
    person_id: Optional[int] = None
    unassign: bool = False


class VisualIndexStartRequest(BaseModel):
    limit: int = Field(default=2000, ge=1, le=20000)
    recompute: bool = False
    background: bool = True


class SimilarPhotoHit(BaseModel):
    item: PhotoItem
    score: float
    match_pct: int
    reasons: List[str] = Field(default_factory=list)


class SimilarPhotosResponse(BaseModel):
    anchor: PhotoItem
    mode: str = "hybrid"
    visual_index: Dict[str, Any] = Field(default_factory=dict)
    results: List[SimilarPhotoHit] = Field(default_factory=list)


class DocumentClutterScanRequest(BaseModel):
    categories: List[str] = Field(default_factory=list)
    include_visual_heuristic: bool = True
    limit: int = Field(default=200, ge=1, le=500)


class DocumentClutterCandidate(BaseModel):
    item: PhotoItem
    category: str
    confidence: float
    reason: str
    needs_local_verify: bool = False


class DocumentClutterScanResponse(BaseModel):
    total_scanned: int = 0
    unanalyzed_photo_count: int = 0
    counts_by_category: Dict[str, int] = Field(default_factory=dict)
    candidates: List[DocumentClutterCandidate] = Field(default_factory=list)


class DocumentLocalVerifyRequest(BaseModel):
    photo_ids: List[int] = Field(default_factory=list)


class PhotoMemoryCard(BaseModel):
    id: str
    kind: str
    title: str
    subtitle: str = ""
    badge: str = ""
    count: int = 0
    cover_photo_id: Optional[int] = None
    cover_thumb_version: int = 1
    filter: Dict[str, Any] = Field(default_factory=dict)
    items: List[PhotoItem] = Field(default_factory=list)


class PhotoMemoriesResponse(BaseModel):
    memories: List[PhotoMemoryCard] = Field(default_factory=list)
