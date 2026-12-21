from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class SidequestStageItem(BaseModel):
    step: int
    title: str
    summary: str
    focus_categories: List[str] = Field(default_factory=list)


class SidequestCoordCalibration(BaseModel):
    enabled: bool = False
    mode: str = "two_point"  # "two_point" | "auto_fit" | "direct"
    p1_label: str = "Landmark 1"
    p1_world_x: float = 0.0
    p1_world_y: float = 0.0
    p1_map_x: float = 250.0
    p1_map_y: float = 250.0
    p2_label: str = "Landmark 2"
    p2_world_x: float = 1000.0
    p2_world_y: float = 1000.0
    p2_map_x: float = 750.0
    p2_map_y: float = 750.0
    scale_x: float = 1.0
    offset_x: float = 0.0
    scale_y: float = 1.0
    offset_y: float = 0.0
    swap_xy: bool = False
    flip_y: bool = False
    clamp_to_bounds: bool = True


class SidequestBaseCamp(BaseModel):
    id: str
    label: str = "Main Base"
    x: float = Field(default=500.0, ge=0.0, le=1000.0)
    y: float = Field(default=500.0, ge=0.0, le=1000.0)
    map_layer: str = "main"
    is_primary: bool = False
    color: str = "amber"
    notes: str = ""


class SidequestSubMap(BaseModel):
    id: str
    name: str
    image_url: str = ""
    base_x: float = 500.0
    base_y: float = 500.0


class SidequestGameSummary(BaseModel):
    id: str
    name: str
    world_name: str
    genre: str = "Survival RPG"
    accent: str = "amber"
    map_mode: str = "grid"
    map_image_url: str = ""
    map_embed_url: str = ""
    regions: List[str] = Field(default_factory=list)
    stages: List[SidequestStageItem] = Field(default_factory=list)
    coord_calibration: Optional[SidequestCoordCalibration] = None
    bases: List[SidequestBaseCamp] = Field(default_factory=list)
    sub_maps: List[SidequestSubMap] = Field(default_factory=list)
    base_x: float = 500.0
    base_y: float = 500.0
    base_label: str = "Main Base"
    active_stage: int = 1
    pin_count: int = 0
    found_count: int = 0
    recipe_count: int = 0
    tech_total: int = 0
    tech_unlocked: int = 0
    quest_total: int = 0
    quest_done: int = 0
    has_compendium: bool = False
    capabilities: Dict[str, bool] = Field(default_factory=dict)
    save_sync_provider: str = ""
    live_position_provider: str = ""
    saved_inventory_count: int = 0
    last_save_sync: Optional[Dict[str, Any]] = None
    updated_at: str = ""


class SidequestGameCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    world_name: str = Field(default="Overworld", max_length=100)
    genre: str = Field(default="Open-World Survival", max_length=80)
    accent: str = Field(default="amber", max_length=24)
    map_mode: str = Field(default="grid", max_length=32)
    map_image_url: str = ""
    map_embed_url: str = ""
    regions: List[str] = Field(default_factory=list)


class SidequestGameUpdate(BaseModel):
    name: Optional[str] = None
    world_name: Optional[str] = None
    genre: Optional[str] = None
    map_mode: Optional[str] = None
    map_image_url: Optional[str] = None
    map_embed_url: Optional[str] = None
    regions: Optional[List[str]] = None
    coord_calibration: Optional[SidequestCoordCalibration] = None
    bases: Optional[List[SidequestBaseCamp]] = None
    sub_maps: Optional[List[SidequestSubMap]] = None
    base_x: Optional[float] = None
    base_y: Optional[float] = None
    base_label: Optional[str] = None
    active_stage: Optional[int] = None
    capabilities: Optional[Dict[str, bool]] = None


class SidequestAiGenerateRequest(BaseModel):
    game_name: str = Field(..., min_length=1, max_length=100)
    genre: str = Field(default="", max_length=100)
    focus_notes: str = Field(default="", max_length=400)
    guide_url: str = Field(default="", max_length=600)
    local_only: bool = False


class SidequestPinItem(BaseModel):
    id: str
    game_id: str
    title: str
    group_name: str
    category: str
    region: str = ""
    x: float
    y: float
    description: str = ""
    difficulty: str = ""
    notes: str = ""
    found: bool = False
    is_custom: bool = False
    color: str = ""
    map_layer: str = "main"
    icon_url: str = ""
    created_at: str = ""


class SidequestPinCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    group_name: str = Field(default="Settlements & POIs", max_length=80)
    category: str = Field(default="Point of Interest", max_length=80)
    region: str = Field(default="", max_length=80)
    x: float = Field(..., ge=0.0, le=1000.0)
    y: float = Field(..., ge=0.0, le=1000.0)
    description: str = Field(default="", max_length=500)
    difficulty: str = Field(default="", max_length=40)
    notes: str = Field(default="", max_length=500)
    color: str = Field(default="", max_length=24)
    map_layer: str = Field(default="main", max_length=40)


class SidequestPinUpdate(BaseModel):
    title: Optional[str] = None
    group_name: Optional[str] = None
    category: Optional[str] = None
    region: Optional[str] = None
    x: Optional[float] = Field(default=None, ge=0.0, le=1000.0)
    y: Optional[float] = Field(default=None, ge=0.0, le=1000.0)
    description: Optional[str] = None
    difficulty: Optional[str] = None
    notes: Optional[str] = None
    found: Optional[bool] = None
    color: Optional[str] = None
    map_layer: Optional[str] = None


class SidequestResourceFinderRequest(BaseModel):
    base_x: float = Field(..., ge=0.0, le=1000.0)
    base_y: float = Field(..., ge=0.0, le=1000.0)
    categories: List[str] = Field(default_factory=list)
    radius: float = Field(default=250.0, ge=10.0, le=1500.0)
    include_found: bool = True
    map_layer: str = Field(default="", max_length=40)


class SidequestNearestNode(BaseModel):
    pin_id: str
    title: str
    category: str
    region: str
    x: float
    y: float
    distance: float
    direction: str
    within_radius: bool
    found: bool = False


class SidequestResourceFinderGroup(BaseModel):
    category: str
    total_count: int
    within_radius_count: int
    nearest: List[SidequestNearestNode] = Field(default_factory=list)


class SidequestResourceFinderResponse(BaseModel):
    base_x: float
    base_y: float
    radius: float
    groups: List[SidequestResourceFinderGroup] = Field(default_factory=list)


class SidequestIngredient(BaseModel):
    item_name: str
    qty: float


class SidequestRecipeItem(BaseModel):
    id: str
    game_id: str
    name: str
    category: str
    station: str
    skill_req: str = ""
    output_qty: float = 1.0
    craft_time_sec: int = 10
    ingredients: List[SidequestIngredient] = Field(default_factory=list)
    gather_sources: List[str] = Field(default_factory=list)
    notes: str = ""
    icon_url: str = ""
    stats: Dict[str, Any] = Field(default_factory=dict)


class SidequestRecipeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="Materials", max_length=80)
    station: str = Field(default="Workbench", max_length=80)
    skill_req: str = Field(default="", max_length=80)
    output_qty: float = Field(default=1.0, gt=0.0, le=1000.0)
    craft_time_sec: int = Field(default=10, ge=0, le=36000)
    ingredients: List[SidequestIngredient] = Field(default_factory=list)
    gather_sources: List[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=400)


class SidequestCraftCalcRequest(BaseModel):
    recipe_id: str
    quantity: int = Field(default=1, ge=1, le=999)
    owned_raw: Dict[str, float] = Field(default_factory=dict)
    owned_intermediate: Dict[str, float] = Field(default_factory=dict)


class SidequestRawNeed(BaseModel):
    item_name: str
    total_needed: float
    owned: float
    remaining: float
    gather_sources: List[str] = Field(default_factory=list)


class SidequestCraftStep(BaseModel):
    recipe_id: str
    item_name: str
    station: str
    skill_req: str = ""
    depth: int
    needed_qty: float
    owned: float
    net_needed: float
    batches: int
    produced_qty: float
    leftover_qty: float
    step_time_sec: int


class SidequestCraftCalcResponse(BaseModel):
    recipe: SidequestRecipeItem
    quantity: int
    total_time_sec: int
    stations_needed: List[str] = Field(default_factory=list)
    raw_materials: List[SidequestRawNeed] = Field(default_factory=list)
    steps: List[SidequestCraftStep] = Field(default_factory=list)


class SidequestShoppingItem(BaseModel):
    id: int
    game_id: str
    recipe_id: str = ""
    item_name: str
    quantity: int = 1
    completed: bool = False
    created_at: str = ""


class SidequestShoppingCreate(BaseModel):
    recipe_id: str = ""
    item_name: str = Field(..., min_length=1, max_length=120)
    quantity: int = Field(default=1, ge=1, le=999)


class SidequestShoppingUpdate(BaseModel):
    quantity: Optional[int] = Field(default=None, ge=1, le=999)
    completed: Optional[bool] = None


class SidequestShoppingBomRaw(BaseModel):
    item_name: str
    total_needed: float
    gather_sources: List[str] = Field(default_factory=list)
    nearest_pin: Optional[SidequestNearestNode] = None


class SidequestShoppingBomResponse(BaseModel):
    open_items_count: int = 0
    total_time_sec: int = 0
    stations_needed: List[str] = Field(default_factory=list)
    raw_materials: List[SidequestShoppingBomRaw] = Field(default_factory=list)
    map_categories: List[str] = Field(default_factory=list)


class SidequestTechItem(BaseModel):
    id: str
    game_id: str
    name: str
    tier: str
    category: str
    prereq: str = ""
    materials_required: bool = True
    material_summary: str = ""
    description: str = ""
    unlocked: bool = False
    icon_url: str = ""


class SidequestTechCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    tier: str = Field(default="Age 1", max_length=40)
    category: str = Field(default="Buildings", max_length=60)
    prereq: str = Field(default="", max_length=120)
    materials_required: bool = True
    material_summary: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=400)


class SidequestTechUpdate(BaseModel):
    unlocked: Optional[bool] = None


class SidequestQuestStep(BaseModel):
    text: str
    done: bool = False


class SidequestQuestItem(BaseModel):
    id: str
    game_id: str
    title: str
    quest_type: str
    act_or_group: str
    region: str = ""
    giver: str = ""
    prereq: str = ""
    rewards: str = ""
    status: str = "not_started"
    steps: List[SidequestQuestStep] = Field(default_factory=list)
    notes: str = ""
    sort_order: int = 0
    video_url: str = ""
    video_id: str = ""
    video_title: str = ""


class SidequestQuestCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=140)
    quest_type: str = Field(default="side", max_length=32)
    act_or_group: str = Field(default="Side Quest", max_length=80)
    region: str = Field(default="", max_length=80)
    giver: str = Field(default="", max_length=80)
    prereq: str = Field(default="", max_length=140)
    rewards: str = Field(default="", max_length=200)
    steps: List[SidequestQuestStep] = Field(default_factory=list)
    notes: str = Field(default="", max_length=500)


class SidequestQuestUpdate(BaseModel):
    status: Optional[str] = None
    steps: Optional[List[SidequestQuestStep]] = None
    notes: Optional[str] = None
    video_url: Optional[str] = None
    video_id: Optional[str] = None
    video_title: Optional[str] = None


class SidequestJournalItem(BaseModel):
    id: int
    game_id: str
    title: str
    body: str
    tags: List[str] = Field(default_factory=list)
    created_at: str


class SidequestJournalCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=140)
    body: str = Field(..., min_length=1, max_length=4000)
    tags: List[str] = Field(default_factory=list)


class SidequestSearchHit(BaseModel):
    kind: str  # pin | recipe | tech | quest | journal
    id: str
    title: str
    subtitle: str
    category: str = ""


class SidequestSearchResponse(BaseModel):
    query: str
    hits: List[SidequestSearchHit] = Field(default_factory=list)


class SidequestAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    spoiler_free: bool = True
    local_only: bool = False


class SidequestAskResponse(BaseModel):
    answer: str
    hints: List[str] = Field(default_factory=list)
    related_pins: List[str] = Field(default_factory=list)
    related_recipes: List[str] = Field(default_factory=list)
    spoiler_free: bool = True
    model_used: str = ""
    generated_at: str = ""


class SidequestImportCoordStats(BaseModel):
    count_with_coords: int = 0
    min_x: Optional[float] = None
    max_x: Optional[float] = None
    min_y: Optional[float] = None
    max_y: Optional[float] = None
    looks_like_world_coords: bool = False


class SidequestImportPreviewResponse(BaseModel):
    filename: str
    detected_format: str
    detected_kind: str
    total_rows: int
    available_fields: List[str] = Field(default_factory=list)
    suggested_mapping: Dict[str, str] = Field(default_factory=dict)
    coord_stats: SidequestImportCoordStats = Field(default_factory=SidequestImportCoordStats)
    sample_raw: List[Dict[str, Any]] = Field(default_factory=list)
    sample_mapped: List[Dict[str, Any]] = Field(default_factory=list)
    pack_sections: Dict[str, int] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)


class SidequestImportCommitOptions(BaseModel):
    target_kind: str = "pins"  # "pins" | "recipes" | "tech_nodes" | "quests" | "pack"
    mapping: Dict[str, str] = Field(default_factory=dict)
    coord_mode: str = "saved"  # "saved" | "auto_fit" | "direct"
    flip_y: bool = False
    swap_xy: bool = False
    default_group: str = "Settlements & POIs"
    default_category: str = "Point of Interest"
    default_region: str = ""
    filter_field: str = ""
    filter_contains: str = ""
    replace_unmatched_imported: bool = False


class SidequestImportCommitResponse(BaseModel):
    target_kind: str
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    deleted: int = 0
    total_processed: int = 0
    section_counts: Dict[str, Dict[str, int]] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)


class SidequestAiMapRequest(BaseModel):
    target_kind: str = "pins"
    available_fields: List[str] = Field(default_factory=list)
    sample_rows: List[Dict[str, Any]] = Field(default_factory=list)
    local_only: bool = False


class SidequestAiMapResponse(BaseModel):
    mapping: Dict[str, str] = Field(default_factory=dict)
    model_used: str = ""


class SidequestWorkspaceResponse(BaseModel):
    game: SidequestGameSummary
    games: List[SidequestGameSummary] = Field(default_factory=list)
    pins: List[SidequestPinItem] = Field(default_factory=list)
    recipes: List[SidequestRecipeItem] = Field(default_factory=list)
    tech_nodes: List[SidequestTechItem] = Field(default_factory=list)
    quests: List[SidequestQuestItem] = Field(default_factory=list)
    journal: List[SidequestJournalItem] = Field(default_factory=list)
    shopping_list: List[SidequestShoppingItem] = Field(default_factory=list)


class SidequestSaveSyncRequest(BaseModel):
    world_path: str = Field(..., min_length=1, max_length=600)
    player_id: Optional[str] = None
    sync_tech: bool = True
    sync_fast_travels: bool = True
    sync_bosses: bool = True
    sync_bases: bool = True
    sync_inventory: bool = True
    sync_paldex: bool = True


class SidequestSaveSyncResponse(BaseModel):
    world_id: str
    world_name: str
    synced_at: str
    tech_unlocked: int = 0
    fast_travels_completed: int = 0
    bosses_completed: int = 0
    bases_synced: int = 0
    pals_captured: int = 0
    inventory_items_synced: int = 0
    inventory_total_units: int = 0


class SidequestInventoryPayload(BaseModel):
    by_name: Dict[str, int] = Field(default_factory=dict)


class SidequestLivePositionPushRequest(BaseModel):
    x: Optional[float] = None
    y: Optional[float] = None
    world_x: Optional[float] = None
    world_y: Optional[float] = None
    world_z: Optional[float] = None
    map_layer: str = "main"
    heading: Optional[float] = None
    world_name: str = ""
    source: str = "telemetry_push"


class SidequestSteamGameItem(BaseModel):
    name: str
    folder_name: str
    install_path: str
    library_root: str
    engine: str = "Other"
    ue_pak_count: int = 0
    already_added: bool = False
    matched_game_id: Optional[str] = None


class SidequestSteamScanResponse(BaseModel):
    libraries_checked: List[str] = Field(default_factory=list)
    games: List[SidequestSteamGameItem] = Field(default_factory=list)


class SidequestSteamProbeRequest(BaseModel):
    install_path: str = Field(..., min_length=1, max_length=500)
    game_name: str = ""


class SidequestSteamProbeResponse(BaseModel):
    install_path: str
    exists: bool = False
    engine: str = "Other"
    paks_dir: str = ""
    pak_count: int = 0
    utoc_count: int = 0
    ucas_count: int = 0
    total_pak_size_gb: float = 0.0
    encrypted: Optional[bool] = None
    encryption_detail: str = ""
    pak_version: Optional[int] = None
    utoc_version: Optional[int] = None
    ue_version_hint: str = ""
    shipping_exe: str = ""
    usmap_exists: bool = False
    usmap_path: str = ""
    save_dirs_found: List[str] = Field(default_factory=list)
    save_file_count: int = 0
    readiness: str = "manual"
    summary: str = ""
    next_steps: List[str] = Field(default_factory=list)


class SidequestCompendiumEntry(BaseModel):
    id: str
    name: str
    category: str
    sub_category: str = ""
    tier: str = ""
    region: str = ""
    description: str = ""
    station: str = ""
    ingredients: List[Dict[str, Any]] = Field(default_factory=list)
    gather_sources: List[str] = Field(default_factory=list)
    pin_id: Optional[str] = None
    recipe_id: Optional[str] = None
    icon_url: str = ""
    tags: List[str] = Field(default_factory=list)


class SidequestSteamSettingsSaveRequest(BaseModel):
    steam_api_key: Optional[str] = None
    steam_id: Optional[str] = None
    extra_steam_paths: Optional[str] = None
    clear_api_key: bool = False
    igdb_client_id: Optional[str] = None
    igdb_client_secret: Optional[str] = None
    clear_igdb: bool = False


class SidequestAchievementsSyncRequest(BaseModel):
    limit: int = Field(default=20, ge=1, le=50)


class SidequestIgdbEnrichRequest(BaseModel):
    limit: int = Field(default=40, ge=1, le=120)
    igdb_client_id: Optional[str] = None
    igdb_client_secret: Optional[str] = None
    appids: Optional[List[int]] = None


class SidequestEnrichJobStartRequest(BaseModel):
    include_steam: bool = True
    include_igdb: bool = True
    include_achievements: bool = True


class SidequestSteamSyncRequest(BaseModel):
    steam_api_key: Optional[str] = None
    steam_id: Optional[str] = None
    extra_steam_paths: Optional[str] = None


class SidequestEnrichRequest(BaseModel):
    limit: int = Field(default=40, ge=1, le=120)
    appids: Optional[List[int]] = None


class SidequestLibraryCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    platform: str = "pc"
    steam_appid: Optional[int] = None
    status: str = "backlog"
    genres: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    collections: List[str] = Field(default_factory=list)
    installed: bool = False
    notes: str = ""


class SidequestLibraryUpdateRequest(BaseModel):
    status: Optional[str] = None
    priority: Optional[int] = None
    user_rating: Optional[int] = Field(default=None, ge=0, le=5)
    tags: Optional[List[str]] = None
    collections: Optional[List[str]] = None
    notes: Optional[str] = None
    hidden: Optional[bool] = None
    mapgenie_url: Optional[str] = None
    taste_stance: Optional[str] = None


class SidequestReconRequest(BaseModel):
    library_id: Optional[int] = None
    game_name: str = ""
    install_path: str = ""
    deep_ue_peek: bool = False


class SidequestQuestVideosToggleRequest(BaseModel):
    enabled: bool


class SidequestTasteHydrateRequest(BaseModel):
    include_igdb: bool = True
    include_steamspy: bool = False
    steamspy_limit: int = Field(default=25, ge=1, le=60)
    force: bool = False


class SidequestTasteDiscoverRequest(BaseModel):
    want_mechanics: List[str] = Field(default_factory=list)
    exclude_mechanics: List[str] = Field(default_factory=list)
    scope: str = "all"  # backlog | wishlist | igdb | all
    unplayed_only: bool = False
    installed_only: bool = False
    max_ttb_hr: Optional[float] = None
    min_rating: int = Field(default=0, ge=0, le=100)
    use_dna_boost: bool = True
    limit: int = Field(default=30, ge=1, le=80)


class SidequestLibraryBulkRequest(BaseModel):
    item_ids: List[int] = Field(..., min_length=1)
    status: Optional[str] = None
    add_collection: str = ""
    remove_collection: str = ""
    add_tag: str = ""
    hidden: Optional[bool] = None


class SidequestPromoteRequest(BaseModel):
    mode: str = "manual"
    focus_notes: str = ""
    guide_url: str = ""
    local_only: bool = False


class SidequestWishlistCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    steam_appid: Optional[int] = None
    release_date: str = ""
    is_coming_soon: bool = False
    price_formatted: str = ""
    discount_pct: int = 0
    notes: str = ""
    priority: int = 1


class SidequestWishlistUpdateRequest(BaseModel):
    notes: Optional[str] = None
    priority: Optional[int] = None


class SidequestPlayTonightRequest(BaseModel):
    mood: str = ""
    installed_only: bool = False
    unplayed_only: bool = False
    include_curated_lists: bool = True
    local_only: bool = False


class SidequestOrganizeRequest(BaseModel):
    scope: str = "unorganized"
    limit: int = Field(default=60, ge=5, le=90)
    local_only: bool = False


class SidequestVideoChannelCreate(BaseModel):
    query: str = Field(..., min_length=1, max_length=240)
    category: str = "Creators"


class SidequestVideoChannelUpdate(BaseModel):
    enabled: Optional[bool] = None
    category: Optional[str] = None


class SidequestWatchLaterCreate(BaseModel):
    video_key: str = Field(..., min_length=1, max_length=240)
    source: str = "youtube"
    title: str = Field(..., min_length=1, max_length=240)
    channel_name: str = ""
    thumbnail_url: str = ""
    watch_url: str = ""
    embed_kind: str = ""
    embed_target: str = ""
    fallback_mp4_url: str = ""
    published_at: str = ""
    matched_game_title: str = ""
    matched_library_id: Optional[int] = None
    matched_steam_appid: Optional[int] = None
    matched_companion_game_id: str = ""
    matched_status: str = ""
    notes: str = ""



