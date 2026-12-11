export type ChefTab =
  | "chef_tonight"
  | "chef_plan"
  | "chef_groceries"
  | "chef_vault"
  | "chef_import"
  | "chef_agent";

export interface IngredientItem {
  amount?: number | null;
  unit: string;
  item: string;
  prep: string;
  aisle: string;
  optional?: boolean;
}

export interface StepItem {
  step_num: number;
  instruction: string;
  duration_sec?: number | null;
  tip?: string;
}

export interface CookLogItem {
  id: number;
  recipe_id: number;
  cooked_at: string;
  rating?: number | null;
  notes: string;
  tweaks: string;
  photo_url: string;
}

export interface RecipeItem {
  id: number;
  title: string;
  subtitle: string;
  description: string;
  cuisine: string;
  category: string;
  servings: number;
  prep_minutes: number;
  cook_minutes: number;
  total_minutes: number;
  ingredients: IngredientItem[];
  steps: StepItem[];
  tags: string[];
  equipment: string[];
  calories?: number | null;
  protein_g?: number | null;
  carbs_g?: number | null;
  fat_g?: number | null;
  source_type: string;
  source_url: string;
  source_domain?: string;
  image_url: string;
  notes: string;
  favorite: boolean;
  rating?: number | null;
  cook_count: number;
  last_cooked_at?: string | null;
  created_at: string;
  updated_at: string;
  logs?: CookLogItem[];
}

export interface RecipeDraft {
  title: string;
  subtitle: string;
  description: string;
  cuisine: string;
  category: string;
  servings: number;
  prep_minutes: number;
  cook_minutes: number;
  ingredients: IngredientItem[];
  steps: StepItem[];
  tags: string[];
  equipment: string[];
  calories?: number | null;
  protein_g?: number | null;
  carbs_g?: number | null;
  fat_g?: number | null;
  source_type?: string;
  source_url?: string;
  image_url?: string;
  notes?: string;
  favorite?: boolean;
  rating?: number | null;
  model_used?: string;
}

export interface MealPlanEntryItem {
  id: number;
  plan_date: string;
  meal_slot: string;
  recipe_id?: number | null;
  custom_title: string;
  servings: number;
  prep_reminder_time: string;
  prep_reminder_text: string;
  notes: string;
  created_at: string;
  updated_at: string;
  recipe?: RecipeItem | null;
}

export interface GroceryItem {
  id: number;
  item_name: string;
  amount?: number | null;
  unit: string;
  aisle: string;
  checked: boolean;
  source_recipe_ids: number[];
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface ChefSettings {
  default_servings: number;
  dietary_notes: string;
  equipment: string[];
  pantry_staples?: string[];
  quick_add_ingredients?: string[];
  kaggle_username?: string;
  kaggle_key_configured?: boolean;
}

export interface ChefOverview {
  recipe_count: number;
  favorite_count: number;
  planned_this_week_count: number;
  unchecked_grocery_count: number;
  settings: ChefSettings;
  tonight_meals: MealPlanEntryItem[];
  recent_recipes: RecipeItem[];
}

export interface TonightVaultMatch {
  recipe: RecipeItem;
  match_pct: number;
  matched_count: number;
  matched_ingredients: string[];
  pantry_matched?: string[];
  missing_ingredients: string[];
  missing_count?: number;
}

export interface TonightAiSuggestion {
  title: string;
  tagline: string;
  cuisine: string;
  est_minutes: number;
  est_calories?: number | null;
  gear_used: string[];
  missing_ingredients: string[];
  why_it_works: string;
}

export interface TonightMatchResponse {
  vault_matches: TonightVaultMatch[];
  searched_count?: number;
  pantry_used?: boolean;
  ai_suggestions: TonightAiSuggestion[];
  model_used?: string | null;
  ai_error?: string | null;
}

export interface ChefLibraryStats {
  total_recipes: number;
  cookbook_count: number;
  library_count: number;
  with_calories_count: number;
  with_image_count: number;
  indexed_fts_count: number;
  indexed_ingredient_rows: number;
  editorial_count: number;
  top_cuisines: DatasetFacetCount[];
  top_sources: DatasetFacetCount[];
  categories: DatasetFacetCount[];
}

export interface ChefEnrichResult {
  recipes_scanned: number;
  nutrition_populated: number;
  taxonomy_cleaned: number;
  duplicates_removed: number;
  indexed_recipes: number;
  duration_ms: number;
}

export interface DiscoveryShelf {
  id: string;
  title: string;
  subtitle: string;
  recipes: RecipeItem[];
}

export interface DiscoveryResponse {
  shelves: DiscoveryShelf[];
}

export interface ZeroWastePerishable {
  ingredient: string;
  count: number;
  recipe_titles: string[];
}

export interface ZeroWastePlanResponse {
  entries: Array<{
    plan_date: string;
    meal_slot: string;
    recipe_id?: number | null;
    custom_title: string;
    servings: number;
    prep_reminder_time: string;
    prep_reminder_text: string;
    notes: string;
    recipe?: RecipeItem | null;
  }>;
  shared_perishables: ZeroWastePerishable[];
  estimated_unique_groceries: number;
  savings_summary: string;
}

export interface CollectionItem {
  id: number;
  name: string;
  description: string;
  color: string;
  recipe_count: number;
  created_at: string;
}

export interface PolishRecipeDraft extends RecipeDraft {
  pairing_note?: string;
}

export interface ChefPhotoBatchStatus {
  ready: boolean;
  diffusers_installed: boolean;
  cuda_available: boolean;
  gpu_name: string;
  vram_total_gb: number;
  vram_free_gb: number;
  model_id: string;
  model_cached: boolean;
  pipeline_loaded: boolean;
  running: boolean;
  tier: string;
  execution_mode?: string;
  gpu_batch_size?: number;
  scheduled_batch_size?: number;
  total_target: number;
  completed: number;
  failed: number;
  current_title: string;
  last_image_url: string;
  started_at: string;
  finished_at: string;
  avg_sec_per_image: number;
  error: string;
  stop_requested: boolean;
  missing_cookbook_count: number;
  missing_editorial_count: number;
  total_with_photos_count: number;
}

export interface DatasetFacetCount {
  value: string;
  count: number;
}

export interface DatasetPreviewItem {
  id_key: string;
  title: string;
  source: string;
  author: string;
  language: string;
  category: string;
  cuisine?: string;
  tags: string[];
  ingredient_count: number;
  step_count: number;
  total_minutes: number;
  source_url: string;
  already_in_vault: boolean;
}

export interface DatasetPreviewResponse {
  source_key: string;
  source_label: string;
  branch: string;
  total_in_dataset: number;
  filtered_count: number;
  already_in_vault_count?: number;
  remaining_count?: number;
  hide_in_vault?: boolean;
  languages: DatasetFacetCount[];
  top_sources: DatasetFacetCount[];
  categories: DatasetFacetCount[];
  top_cuisines?: DatasetFacetCount[];
  top_tags: DatasetFacetCount[];
  items: DatasetPreviewItem[];
}

export interface DatasetImportResponse {
  source_label: string;
  branch: string;
  total_matched: number;
  imported_count: number;
  skipped_duplicates: number;
  sample_titles: string[];
}
