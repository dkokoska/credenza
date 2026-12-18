export interface SidequestStageItem {
  step: number;
  title: string;
  summary: string;
  focus_categories: string[];
}

export interface SidequestCoordCalibration {
  enabled: boolean;
  mode: "two_point" | "auto_fit" | "direct" | string;
  p1_label: string;
  p1_world_x: number;
  p1_world_y: number;
  p1_map_x: number;
  p1_map_y: number;
  p2_label: string;
  p2_world_x: number;
  p2_world_y: number;
  p2_map_x: number;
  p2_map_y: number;
  scale_x: number;
  offset_x: number;
  scale_y: number;
  offset_y: number;
  swap_xy: boolean;
  flip_y: boolean;
  clamp_to_bounds: boolean;
}

export interface SidequestBaseCamp {
  id: string;
  label: string;
  x: number;
  y: number;
  map_layer: string;
  is_primary: boolean;
  color: string;
  notes?: string;
}

export interface SidequestSubMap {
  id: string;
  name: string;
  image_url: string;
  base_x: number;
  base_y: number;
}

export interface SidequestGameSummary {
  id: string;
  name: string;
  world_name: string;
  genre: string;
  accent: string;
  map_mode: "bellwright_svg" | "custom_image" | "grid" | "embed_url" | string;
  map_image_url: string;
  map_embed_url?: string;
  regions: string[];
  stages: SidequestStageItem[];
  coord_calibration?: SidequestCoordCalibration | null;
  bases?: SidequestBaseCamp[];
  sub_maps?: SidequestSubMap[];
  base_x: number;
  base_y: number;
  base_label: string;
  active_stage: number;
  pin_count: number;
  found_count: number;
  recipe_count: number;
  tech_total: number;
  tech_unlocked: number;
  quest_total: number;
  quest_done: number;
  has_compendium?: boolean;
  capabilities?: Record<string, boolean>;
  save_sync_provider?: string;
  live_position_provider?: string;
  saved_inventory_count?: number;
  last_save_sync?: SidequestSaveSyncResult | null;
  header_image_url?: string;
  cover_image_url?: string;
  hero_image_url?: string;
  updated_at: string;
}

export interface SidequestPinItem {
  id: string;
  game_id: string;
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
  is_custom: boolean;
  color?: string;
  map_layer?: string;
  icon_url?: string;
  created_at: string;
}

export interface SidequestNearestNode {
  pin_id: string;
  title: string;
  category: string;
  region: string;
  x: number;
  y: number;
  distance: number;
  direction: string;
  within_radius: boolean;
  found: boolean;
}

export interface SidequestResourceFinderGroup {
  category: string;
  total_count: number;
  within_radius_count: number;
  nearest: SidequestNearestNode[];
}

export interface SidequestResourceFinderResponse {
  base_x: number;
  base_y: number;
  radius: number;
  groups: SidequestResourceFinderGroup[];
}

export interface SidequestIngredient {
  item_name: string;
  qty: number;
}

export interface SidequestRecipeItem {
  id: string;
  game_id: string;
  name: string;
  category: string;
  station: string;
  skill_req: string;
  output_qty: number;
  craft_time_sec: number;
  ingredients: SidequestIngredient[];
  gather_sources: string[];
  notes: string;
  icon_url?: string;
  stats?: Record<string, number | string>;
}

export interface SidequestRawNeed {
  item_name: string;
  total_needed: number;
  owned: number;
  remaining: number;
  gather_sources: string[];
}

export interface SidequestCraftStep {
  recipe_id: string;
  item_name: string;
  station: string;
  skill_req: string;
  depth: number;
  needed_qty: number;
  owned: number;
  net_needed: number;
  batches: number;
  produced_qty: number;
  leftover_qty: number;
  step_time_sec: number;
}

export interface SidequestCraftCalcResponse {
  recipe: SidequestRecipeItem;
  quantity: number;
  total_time_sec: number;
  stations_needed: string[];
  raw_materials: SidequestRawNeed[];
  steps: SidequestCraftStep[];
}

export interface SidequestShoppingItem {
  id: number;
  game_id: string;
  recipe_id: string;
  item_name: string;
  quantity: number;
  completed: boolean;
  created_at: string;
}

export interface SidequestShoppingBomRaw {
  item_name: string;
  total_needed: number;
  gather_sources: string[];
  nearest_pin?: SidequestNearestNode | null;
}

export interface SidequestShoppingBomResponse {
  open_items_count: number;
  total_time_sec: number;
  stations_needed: string[];
  raw_materials: SidequestShoppingBomRaw[];
  map_categories: string[];
}

export interface SidequestTechItem {
  id: string;
  game_id: string;
  name: string;
  tier: string;
  category: string;
  prereq: string;
  materials_required: boolean;
  material_summary: string;
  description: string;
  unlocked: boolean;
  icon_url?: string;
}

export interface SidequestQuestStep {
  text: string;
  done: boolean;
}

export interface SidequestQuestItem {
  id: string;
  game_id: string;
  title: string;
  quest_type: string;
  act_or_group: string;
  region: string;
  giver: string;
  prereq: string;
  rewards: string;
  status: "not_started" | "active" | "completed" | string;
  steps: SidequestQuestStep[];
  notes: string;
  sort_order: number;
  video_url?: string;
  video_id?: string;
  video_title?: string;
}

export interface SidequestJournalItem {
  id: number;
  game_id: string;
  title: string;
  body: string;
  tags: string[];
  created_at: string;
}

export interface SidequestSearchHit {
  kind: "pin" | "recipe" | "tech" | "quest" | "journal" | string;
  id: string;
  title: string;
  subtitle: string;
  category: string;
}

export interface SidequestSearchResponse {
  query: string;
  hits: SidequestSearchHit[];
}

export interface SidequestAskResponse {
  answer: string;
  hints: string[];
  related_pins: string[];
  related_recipes: string[];
  spoiler_free: boolean;
  model_used: string;
  generated_at: string;
}

export interface SidequestImportCoordStats {
  count_with_coords: number;
  min_x: number | null;
  max_x: number | null;
  min_y: number | null;
  max_y: number | null;
  looks_like_world_coords: boolean;
}

export interface SidequestImportPreviewResponse {
  filename: string;
  detected_format: string;
  detected_kind: "pins" | "recipes" | "tech_nodes" | "quests" | "pack" | string;
  total_rows: number;
  available_fields: string[];
  suggested_mapping: Record<string, string>;
  coord_stats: SidequestImportCoordStats;
  sample_raw: Record<string, unknown>[];
  sample_mapped: Record<string, unknown>[];
  pack_sections: Record<string, number>;
  warnings: string[];
}

export interface SidequestImportCommitOptions {
  target_kind: "pins" | "recipes" | "tech_nodes" | "quests" | "pack" | string;
  mapping: Record<string, string>;
  coord_mode: "saved" | "auto_fit" | "direct" | string;
  flip_y: boolean;
  swap_xy: boolean;
  default_group: string;
  default_category: string;
  default_region: string;
  filter_field: string;
  filter_contains: string;
  replace_unmatched_imported: boolean;
}

export interface SidequestImportCommitResponse {
  target_kind: string;
  inserted: number;
  updated: number;
  skipped: number;
  deleted: number;
  total_processed: number;
  section_counts: Record<string, Record<string, number>>;
  warnings: string[];
}

export interface SidequestAiMapResponse {
  mapping: Record<string, string>;
  model_used: string;
}

export interface SidequestWorkspaceResponse {
  game: SidequestGameSummary;
  games: SidequestGameSummary[];
  pins: SidequestPinItem[];
  recipes: SidequestRecipeItem[];
  tech_nodes: SidequestTechItem[];
  quests: SidequestQuestItem[];
  journal: SidequestJournalItem[];
  shopping_list: SidequestShoppingItem[];
}

export interface SidequestPalEntry {
  id: string;
  name: string;
  zukan_index: number;
  zukan_suffix: string;
  zukan_label: string;
  icon_url: string;
  elements: string[];
  rarity: number;
  hp: number;
  attack: number;
  defense: number;
  work_suitability: Record<string, number>;
  partner_skill?: { name: string; description: string } | null;
  active_skills?: {
    level: number;
    id: string;
    name: string;
    element: string;
    power: number;
    description?: string;
  }[];
  combi_rank: number;
  combi_dup_priority: number;
  ignore_combi: boolean;
  nocturnal: boolean;
  food_amount: number;
  drops: string[];
  habitat_count: number;
}

export interface SidequestHabitatPoint {
  x: number;
  y: number;
  map_layer: string;
  min_lv: number;
  max_lv: number;
  count: number;
}

export interface SidequestBreedingSpecial {
  parent_a: string;
  parent_b: string;
  child: string;
}

export interface SidequestItemDropSource {
  pal_id: string;
  pal_name: string;
  icon_url: string;
  rate: number;
  min: number;
  max: number;
}

export interface SidequestItemShopSource {
  shop_name: string;
  price: number;
}

export interface SidequestItemSchematicInfo {
  static_id: string;
  name: string;
  rarity: number;
  tier_label: string;
  sources: string[];
}

export interface SidequestItemSourceInfo {
  static_id: string;
  icon_url: string;
  price: number;
  dropped_by: SidequestItemDropSource[];
  sold_by: SidequestItemShopSource[];
  schematics?: SidequestItemSchematicInfo[];
}

export interface SidequestPassiveSkillEntry {
  id: string;
  name: string;
  description: string;
  rank: number;
  tier: string;
}

export interface SidequestLabResearchEntry {
  id: string;
  name: string;
  category: string;
  effect: string;
  prereq_id: string;
  work_amount: number;
  is_essential: boolean;
  materials: { item_name: string; qty: number; icon_url?: string }[];
}

export interface SidequestOwnedPalEntry {
  pal_id: string;
  is_alpha: boolean;
  level: number;
  rank: number;
  hp_iv?: number | null;
  atk_iv?: number | null;
  def_iv?: number | null;
  passives: string[];
}

export interface SidequestCompendiumResponse {
  game_id: string;
  pals: SidequestPalEntry[];
  breeding_specials: SidequestBreedingSpecial[];
  habitats: Record<string, SidequestHabitatPoint[]>;
  item_sources: Record<string, SidequestItemSourceInfo>;
  passives?: Record<string, SidequestPassiveSkillEntry>;
  lab_research?: SidequestLabResearchEntry[];
  pal_captures: Record<string, number>;
  owned_pals?: SidequestOwnedPalEntry[];
  saved_inventory: {
    by_name?: Record<string, number>;
    by_static_id?: Record<string, number>;
    updated_at?: string;
  };
  lab_research_done?: string[];
  entries?: SidequestCompendiumEntry[];
}

export interface SidequestCompendiumEntry {
  id: string;
  name: string;
  category: string;
  sub_category?: string;
  tier?: string;
  region?: string;
  description?: string;
  station?: string;
  ingredients?: { name?: string; qty?: number }[];
  gather_sources?: string[];
  pin_id?: string | null;
  recipe_id?: string | null;
  icon_url?: string;
  tags?: string[];
}

export interface SidequestSteamGameItem {
  name: string;
  folder_name: string;
  install_path: string;
  library_root: string;
  engine: "Unreal Engine" | "Unity" | "Godot" | "Other" | string;
  ue_pak_count: number;
  already_added: boolean;
  matched_game_id?: string | null;
}

export interface SidequestSteamScanResponse {
  libraries_checked: string[];
  games: SidequestSteamGameItem[];
}

export interface SidequestSteamProbeResponse {
  install_path: string;
  exists: boolean;
  engine: string;
  paks_dir: string;
  pak_count: number;
  utoc_count: number;
  ucas_count: number;
  total_pak_size_gb: number;
  encrypted: boolean | null;
  encryption_detail: string;
  pak_version: number | null;
  utoc_version: number | null;
  ue_version_hint: string;
  shipping_exe: string;
  usmap_exists: boolean;
  usmap_path: string;
  save_dirs_found: string[];
  save_file_count: number;
  readiness: "ready_unencrypted" | "needs_aes_key" | "unity_or_godot" | "manual" | string;
  summary: string;
  next_steps: string[];
}

export interface SidequestLivePositionResponse {
  game_id: string;
  supported: boolean;
  active: boolean;
  mode?: "save_file" | "telemetry_push" | string;
  provider_label?: string;
  source?: string;
  world_name?: string;
  x?: number;
  y?: number;
  map_layer?: string;
  world_x?: number;
  world_y?: number;
  world_z?: number;
  heading?: number | null;
  player_file?: string;
  modified_at?: string;
  error?: string;
}

export interface SidequestLivePositionPushPayload {
  x?: number;
  y?: number;
  world_x?: number;
  world_y?: number;
  world_z?: number;
  map_layer?: string;
  heading?: number;
  world_name?: string;
  source?: string;
}

export interface SidequestSaveWorldInfo {
  world_id: string;
  steam_id: string;
  world_path: string;
  world_name: string;
  host_name: string;
  host_level: number | null;
  in_game_day: number | null;
  compression: string;
  player_count: number;
  level_size_mb: number;
  modified_at: string;
}

export interface SidequestSaveDiscoverResponse {
  game_id: string;
  supported: boolean;
  save_root: string;
  worlds: SidequestSaveWorldInfo[];
}

export interface SidequestSaveSyncRequest {
  world_path: string;
  player_id?: string | null;
  sync_tech?: boolean;
  sync_fast_travels?: boolean;
  sync_bosses?: boolean;
  sync_bases?: boolean;
  sync_inventory?: boolean;
  sync_paldex?: boolean;
}

export interface SidequestSaveSyncResult {
  world_id: string;
  world_name: string;
  synced_at: string;
  tech_unlocked: number;
  fast_travels_completed: number;
  bosses_completed: number;
  bases_synced: number;
  pals_captured: number;
  inventory_items_synced: number;
  inventory_total_units: number;
}

export interface SidequestInventoryResponse {
  game_id: string;
  by_name: Record<string, number>;
  count: number;
  updated_at: string;
}

export type SidequestLibraryStatus =
  | "playing"
  | "next_up"
  | "backlog"
  | "completed"
  | "endless"
  | "shelved";

export interface SidequestSteamSettings {
  has_steam_api_key: boolean;
  steam_id: string;
  extra_steam_paths: string;
  last_library_sync_at: string;
  last_wishlist_sync_at: string;
  has_igdb_credentials?: boolean;
  last_igdb_sync_at?: string;
}

export interface SidequestLibraryGameItem {
  id: number;
  steam_appid: number | null;
  title: string;
  platform: string;
  playtime_forever_min: number;
  playtime_hours: number;
  playtime_2weeks_min: number;
  last_played_at: string;
  installed: boolean;
  install_path: string;
  engine: string;
  ue_pak_count: number;
  disk_size_bytes: number;
  disk_size_gb: number;
  header_image_url: string;
  cover_image_url: string;
  hero_image_url?: string;
  genres: string[];
  tags: string[];
  collections: string[];
  release_date: string;
  review_summary: string;
  review_pct: number | null;
  short_description: string;
  developers: string[];
  game_modes: string[];
  steam_deck_compat: string;
  achievements_unlocked: number | null;
  achievements_total: number | null;
  achievements_pct: number | null;
  igdb_id: number | null;
  critic_score: number | null;
  franchise: string;
  ttb_hastily_hr: number | null;
  ttb_normally_hr: number | null;
  ttb_completely_hr: number | null;
  igdb_enriched_at: string;
  mapgenie_url?: string;
  mechanics?: string[];
  taste_stance?: "" | "loved" | "bounced" | string;
  status: SidequestLibraryStatus;
  priority: number;
  user_rating: number | null;
  notes: string;
  hidden: boolean;
  companion_game_id: string;
  enriched_at: string;
  created_at: string;
  updated_at: string;
}

export interface SidequestHubOverviewResponse {
  owned_count: number;
  installed_count: number;
  playing_count: number;
  next_up_count: number;
  unplayed_count: number;
  completed_count: number;
  shelved_count: number;
  companion_count: number;
  total_hours: number;
  wishlist_count: number;
  wishlist_on_sale_count: number;
  now_playing: SidequestLibraryGameItem[];
  companion_games: SidequestGameSummary[];
  collections: string[];
  genres: string[];
  franchises?: string[];
  settings: SidequestSteamSettings;
}

export interface SidequestLibraryListResponse {
  games: SidequestLibraryGameItem[];
  collections: string[];
  genres: string[];
  franchises?: string[];
  settings: SidequestSteamSettings;
}

export interface SidequestSteamSyncResponse extends SidequestLibraryListResponse {
  added: number;
  updated: number;
  installed_detected: number;
  total_owned: number;
  web_api_synced: boolean;
  steam_id: string;
}

export interface SidequestWishlistItem {
  steam_appid: number;
  title: string;
  priority: number;
  date_added: string;
  release_date: string;
  is_coming_soon: boolean;
  price_formatted: string;
  discount_pct: number;
  review_summary: string;
  review_pct: number | null;
  genres: string[];
  tags: string[];
  header_image_url: string;
  notes: string;
  updated_at: string;
}

export interface SidequestWishlistListResponse {
  items: SidequestWishlistItem[];
  settings: SidequestSteamSettings;
}

export interface SidequestPlayTonightPick {
  library_id: number;
  steam_appid: number | null;
  title: string;
  installed: boolean;
  playtime_hours: number;
  status: string;
  companion_game_id: string;
  header_image_url: string;
  reason: string;
  session_fit: string;
}

export interface SidequestPlayTonightResponse {
  mood_summary: string;
  model_used: string;
  picks: SidequestPlayTonightPick[];
}

export interface SidequestAiOrganizeShelf {
  name: string;
  description: string;
  game_ids: number[];
  titles: string[];
}

export interface SidequestAiOrganizeStatusSuggestion {
  library_id: number;
  title: string;
  suggested_status: SidequestLibraryStatus;
  reason: string;
}

export interface SidequestAiOrganizeResponse {
  summary: string;
  model_used: string;
  shelves: SidequestAiOrganizeShelf[];
  status_suggestions: SidequestAiOrganizeStatusSuggestion[];
}

export interface SidequestNewsItem {
  gid: string;
  title: string;
  url: string;
  feedlabel: string;
  date_iso: string;
  excerpt: string;
  library_id?: number;
  steam_appid?: number;
  game_title?: string;
  header_image_url?: string;
  companion_game_id?: string;
}

export interface SidequestAchievementUnlockedItem {
  apiname: string;
  name: string;
  description: string;
  unlock_time: string;
  global_pct: number | null;
}

export interface SidequestAchievementsIntel {
  unlocked: number;
  total: number;
  pct: number;
  rarest_unlocked: SidequestAchievementUnlockedItem[];
}

export interface SidequestPcgwIntel {
  page_name?: string;
  wiki_url: string;
  engines?: string[];
  developers?: string[];
}

export interface SidequestGameIntelResponse {
  library_item: SidequestLibraryGameItem;
  current_players: number | null;
  news: SidequestNewsItem[];
  achievements: SidequestAchievementsIntel | null;
  pcgw: SidequestPcgwIntel | null;
  screenshots?: string[];
  links: {
    hltb_search_url: string;
    steam_store_url?: string;
    steamdb_url?: string;
    pcgw_url?: string;
  };
}

export interface SidequestEnrichJobStatus {
  running: boolean;
  phase: string;
  stop_requested: boolean;
  last_message: string;
  error: string;
  started_at: string;
  finished_at: string;
  steam_done: number;
  steam_total: number;
  igdb_done: number;
  igdb_total: number;
  ach_done: number;
  ach_total: number;
}

export interface SidequestVideoChannel {
  id: number;
  channel_id: string;
  name: string;
  handle: string;
  category: string;
  enabled: boolean;
  created_at: string;
}

export type SidequestVideoSource = "youtube" | "steam_trailer" | "twitch_stream" | "twitch_clip";
export type SidequestVideoEmbedKind = "youtube" | "hls" | "mp4" | "twitch_stream" | "twitch_clip";

export interface SidequestVideoItem {
  video_key: string;
  source: SidequestVideoSource | string;
  title: string;
  channel_id?: string;
  channel_name: string;
  category?: string;
  thumbnail_url: string;
  watch_url: string;
  embed_kind: SidequestVideoEmbedKind | string;
  embed_target: string;
  fallback_mp4_url: string;
  published_at: string;
  viewer_count?: number | null;
  duration_sec?: number | null;
  is_live?: boolean;
  matched_game_title: string;
  matched_library_id?: number | null;
  matched_steam_appid?: number | null;
  matched_companion_game_id: string;
  matched_status: string;
  in_watch_later: boolean;
  notes?: string;
  added_at?: string;
  meta?: Record<string, unknown>;
}

export interface SidequestVideoFeedResponse {
  tab: string;
  twitch_configured: boolean;
  channels: SidequestVideoChannel[];
  watch_later_count: number;
  counts: {
    youtube: number;
    trailers: number;
    twitch: number;
    watch_later: number;
  };
  items: SidequestVideoItem[];
}

export interface SidequestGameVideosResponse {
  title: string;
  steam_appid?: number | null;
  twitch_configured: boolean;
  trailers: SidequestVideoItem[];
  youtube: SidequestVideoItem[];
  twitch: SidequestVideoItem[];
  saved: SidequestVideoItem[];
}

export interface SidequestMapgenieSweepResponse {
  total_library: number;
  matched_library: number;
  updated_library: number;
  updated_companions: number;
  catalog_size: number;
  sample_matches: { title: string; url: string; embed_url: string }[];
}

export interface SidequestReconResponse {
  game_name: string;
  install_path: string;
  verdict_badge: string;
  verdict_summary: string;
  what_you_can_grab: string[];
  disk_probe: SidequestSteamProbeResponse | null;
  ue_peek: {
    available: boolean;
    ok?: boolean;
    total_lines?: number;
    counts?: Record<string, number>;
    note?: string;
  } | null;
  mapgenie: {
    found: boolean;
    source: string;
    title: string;
    url: string;
    embed_url: string;
  };
  wiki: {
    found: boolean;
    best: { host: string; url: string; article_count: number } | null;
    sources: { host: string; url: string; article_count: number }[];
  };
}

export interface SidequestQuestWalkthroughVideo {
  video_key: string;
  video_id: string;
  source: string;
  title: string;
  channel_name: string;
  duration_text?: string;
  view_count_text?: string;
  published_text?: string;
  thumbnail_url: string;
  watch_url: string;
  embed_kind: string;
  embed_target: string;
  from_subscribed?: boolean;
}

export interface SidequestQuestVideosResponse {
  quest_id: string;
  game_id: string;
  query: string;
  cached: boolean;
  pinned: { video_id: string; video_url: string; video_title: string } | null;
  videos: SidequestQuestWalkthroughVideo[];
  error?: string;
}

export interface SidequestMechanicDef {
  id: string;
  label: string;
  bucket: string;
  short_desc: string;
}

export interface SidequestTasteDnaItem {
  id: string;
  label: string;
  bucket: string;
  score: number;
  game_count: number;
  total_hours: number;
}

export interface SidequestTasteResultItem {
  source: "backlog" | "wishlist" | "igdb" | string;
  id?: number;
  igdb_id?: number | null;
  steam_appid?: number | null;
  title: string;
  cover_image_url: string;
  header_image_url?: string;
  status?: string;
  installed?: boolean;
  playtime_hours?: number;
  user_rating?: number | null;
  taste_stance?: string;
  critic_score?: number | null;
  ttb_normally_hr?: number | null;
  release_year?: string;
  match_pct: number;
  score: number;
  mechanics: string[];
  matched_mechanics: string[];
  excluded_hits?: string[];
  similar_to: string[];
  summary?: string;
  steam_search_url?: string;
  companion_game_id?: string;
}

export interface SidequestTasteProfileResponse {
  buckets: { id: string; label: string }[];
  mechanics: SidequestMechanicDef[];
  coverage: {
    total: number;
    with_mechanics: number;
    with_igdb_keywords: number;
    with_steam_tags: number;
    rated_count: number;
    loved_count: number;
    bounced_count: number;
  };
  dna_ranking: SidequestTasteDnaItem[];
  top_backlog_gems: SidequestTasteResultItem[];
}

export interface SidequestTasteDiscoverResponse {
  results: SidequestTasteResultItem[];
  counts: Record<string, number>;
  igdb_live_used: boolean;
  igdb_error?: string;
}
