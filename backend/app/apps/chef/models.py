from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class IngredientItem(BaseModel):
    amount: Optional[float] = None
    unit: str = ""
    item: str
    prep: str = ""
    aisle: str = "Other"
    optional: bool = False


class StepItem(BaseModel):
    step_num: int = 1
    instruction: str
    duration_sec: Optional[int] = None
    tip: str = ""
    video_timestamp_sec: Optional[int] = Field(default=None, ge=0)


class NutritionInfo(BaseModel):
    calories: Optional[int] = None
    protein_g: Optional[int] = None
    carbs_g: Optional[int] = None
    fat_g: Optional[int] = None


class CookLogCreate(BaseModel):
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    notes: str = ""
    tweaks: str = ""
    photo_url: str = ""


class CookLogItem(BaseModel):
    id: int
    recipe_id: int
    cooked_at: str
    rating: Optional[int] = None
    notes: str = ""
    tweaks: str = ""
    photo_url: str = ""


class RecipeCreate(BaseModel):
    title: str
    subtitle: str = ""
    description: str = ""
    cuisine: str = ""
    category: str = "Dinner"
    servings: int = Field(default=4, ge=1, le=48)
    prep_minutes: int = Field(default=15, ge=0, le=1440)
    cook_minutes: int = Field(default=25, ge=0, le=1440)
    ingredients: List[IngredientItem] = Field(default_factory=list)
    steps: List[StepItem] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    equipment: List[str] = Field(default_factory=list)
    calories: Optional[int] = None
    protein_g: Optional[int] = None
    carbs_g: Optional[int] = None
    fat_g: Optional[int] = None
    source_type: str = "manual"
    source_url: str = ""
    source_domain: str = ""
    video_url: str = ""
    image_url: str = ""
    notes: str = ""
    favorite: bool = False
    rating: Optional[int] = Field(default=None, ge=1, le=5)


class RecipeUpdate(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    description: Optional[str] = None
    cuisine: Optional[str] = None
    category: Optional[str] = None
    servings: Optional[int] = Field(default=None, ge=1, le=48)
    prep_minutes: Optional[int] = Field(default=None, ge=0, le=1440)
    cook_minutes: Optional[int] = Field(default=None, ge=0, le=1440)
    ingredients: Optional[List[IngredientItem]] = None
    steps: Optional[List[StepItem]] = None
    tags: Optional[List[str]] = None
    equipment: Optional[List[str]] = None
    calories: Optional[int] = None
    protein_g: Optional[int] = None
    carbs_g: Optional[int] = None
    fat_g: Optional[int] = None
    source_type: Optional[str] = None
    source_url: Optional[str] = None
    video_url: Optional[str] = None
    image_url: Optional[str] = None
    notes: Optional[str] = None
    favorite: Optional[bool] = None
    rating: Optional[int] = Field(default=None, ge=1, le=5)


class RecipeItem(BaseModel):
    id: int
    title: str
    subtitle: str = ""
    description: str = ""
    cuisine: str = ""
    category: str = "Dinner"
    servings: int = 4
    prep_minutes: int = 15
    cook_minutes: int = 25
    total_minutes: int = 40
    ingredients: List[IngredientItem] = Field(default_factory=list)
    steps: List[StepItem] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    equipment: List[str] = Field(default_factory=list)
    calories: Optional[int] = None
    protein_g: Optional[int] = None
    carbs_g: Optional[int] = None
    fat_g: Optional[int] = None
    source_type: str = "manual"
    source_url: str = ""
    source_domain: str = ""
    video_url: str = ""
    image_url: str = ""
    notes: str = ""
    favorite: bool = False
    rating: Optional[int] = None
    cook_count: int = 0
    last_cooked_at: Optional[str] = None
    pantry_match_pct: Optional[int] = None
    pantry_missing_count: Optional[int] = None
    created_at: str
    updated_at: str
    logs: List[CookLogItem] = Field(default_factory=list)


class MealPlanEntryCreate(BaseModel):
    plan_date: str = ""
    meal_slot: str = "dinner"
    recipe_id: Optional[int] = None
    custom_title: str = ""
    servings: int = Field(default=4, ge=1, le=48)
    prep_reminder_time: str = ""
    prep_reminder_text: str = ""
    notes: str = ""
    use_first: bool = False


class MealPlanEntryUpdate(BaseModel):
    plan_date: Optional[str] = None
    meal_slot: Optional[str] = None
    recipe_id: Optional[int] = None
    custom_title: Optional[str] = None
    servings: Optional[int] = Field(default=None, ge=1, le=48)
    prep_reminder_time: Optional[str] = None
    prep_reminder_text: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    use_first: Optional[bool] = None
    groceries_synced_at: Optional[str] = None
    cooked_at: Optional[str] = None


class MealPlanEntryItem(BaseModel):
    id: int
    plan_date: str = ""
    meal_slot: str = "dinner"
    recipe_id: Optional[int] = None
    custom_title: str = ""
    servings: int = 4
    prep_reminder_time: str = ""
    prep_reminder_text: str = ""
    notes: str = ""
    status: str = "active"
    use_first: bool = False
    groceries_synced_at: Optional[str] = None
    cooked_at: Optional[str] = None
    created_at: str
    updated_at: str
    recipe: Optional[RecipeItem] = None


class HopperResponse(BaseModel):
    active: List[MealPlanEntryItem] = Field(default_factory=list)
    cooked_recent: List[MealPlanEntryItem] = Field(default_factory=list)
    rotation: List[RecipeItem] = Field(default_factory=list)
    unsynced_count: int = 0
    pinned_count: int = 0


class HopperCookedRequest(BaseModel):
    log_cook: bool = True


class HopperToGroceriesRequest(BaseModel):
    entry_ids: Optional[List[int]] = None
    force_all: bool = False
    clear_checked_first: bool = False


class GroceryItemCreate(BaseModel):
    item_name: str
    amount: Optional[float] = None
    unit: str = ""
    aisle: Optional[str] = None
    notes: str = ""


class GroceryItemUpdate(BaseModel):
    item_name: Optional[str] = None
    amount: Optional[float] = None
    unit: Optional[str] = None
    aisle: Optional[str] = None
    checked: Optional[bool] = None
    notes: Optional[str] = None


class GroceryItem(BaseModel):
    id: int
    item_name: str
    amount: Optional[float] = None
    unit: str = ""
    aisle: str = "Other"
    checked: bool = False
    source_recipe_ids: List[int] = Field(default_factory=list)
    notes: str = ""
    created_at: str
    updated_at: str


class ChefSettingsUpdate(BaseModel):
    default_servings: Optional[int] = Field(default=None, ge=1, le=24)
    dietary_notes: Optional[str] = None
    equipment: Optional[List[str]] = None
    pantry_staples: Optional[List[str]] = None
    quick_add_ingredients: Optional[List[str]] = None
    kaggle_username: Optional[str] = None
    kaggle_key: Optional[str] = None


class ChefSettingsResponse(BaseModel):
    default_servings: int = 4
    dietary_notes: str = ""
    equipment: List[str] = Field(default_factory=list)
    pantry_staples: List[str] = Field(default_factory=list)
    quick_add_ingredients: List[str] = Field(default_factory=list)
    kaggle_username: str = ""
    kaggle_key_configured: bool = False


class ChefOverviewResponse(BaseModel):
    recipe_count: int = 0
    favorite_count: int = 0
    planned_this_week_count: int = 0
    unchecked_grocery_count: int = 0
    pantry_count: int = 0
    expiring_soon_count: int = 0
    settings: ChefSettingsResponse
    tonight_meals: List[MealPlanEntryItem] = Field(default_factory=list)
    recent_recipes: List[RecipeItem] = Field(default_factory=list)


class ImportUrlRequest(BaseModel):
    url: str


class ImportYouTubeRequest(BaseModel):
    url: str


class TonightMatchRequest(BaseModel):
    ingredients: List[str] = Field(default_factory=list)
    mood: str = ""
    max_minutes: Optional[int] = None
    max_calories: Optional[int] = None
    min_protein: Optional[int] = None
    cuisine: str = ""
    scope: str = "all"
    favorite_only: bool = False
    use_pantry: bool = True
    include_staples: bool = True
    pantry_first: bool = False
    max_missing: Optional[int] = Field(default=None, ge=0, le=20)
    prioritize_expiring: bool = False
    include_ai: bool = True
    skip_vault: bool = False
    include_curated_lists: bool = True
    dinners_only: bool = True
    shuffle: bool = False


class PhotoBatchStartRequest(BaseModel):
    limit: int = Field(default=24, ge=1, le=500)
    tier: str = "priority"
    gpu_batch_size: Optional[int] = Field(default=None, ge=1, le=4)


class LibraryEnrichRequest(BaseModel):
    compute_nutrition: bool = True
    normalize_taxonomy: bool = True
    deduplicate: bool = False
    rebuild_index: bool = True


class RouletteRequest(BaseModel):
    category: str = ""
    cuisine: str = ""
    max_minutes: Optional[int] = None
    max_calories: Optional[int] = None
    quality_tier: str = "all"
    count: int = Field(default=3, ge=1, le=12)


class ZeroWastePlanRequest(BaseModel):
    start_date: str
    days: int = Field(default=5, ge=1, le=14)
    max_minutes: Optional[int] = None
    max_calories: Optional[int] = None
    preferred_ingredients: List[str] = Field(default_factory=list)
    scope: str = "all"


class CollectionCreate(BaseModel):
    name: str
    description: str = ""
    color: str = "orange"


class AiGenerateRecipeRequest(BaseModel):
    prompt: str
    servings: Optional[int] = Field(default=None, ge=1, le=24)
    ingredients: List[str] = Field(default_factory=list)
    max_minutes: Optional[int] = None
    max_calories: Optional[int] = None


class RemixRecipeRequest(BaseModel):
    instruction: str


class AskChefRequest(BaseModel):
    question: str
    current_step: Optional[int] = None


class AutofillMealPlanRequest(BaseModel):
    start_date: str
    days: int = Field(default=5, ge=1, le=14)
    preferences: str = ""


class MealPlanToGroceriesRequest(BaseModel):
    start_date: str
    end_date: str
    clear_checked_first: bool = False


class AddRecipeGroceriesRequest(BaseModel):
    servings: Optional[int] = Field(default=None, ge=1, le=48)
    missing_only: bool = False


class DatasetPreviewRequest(BaseModel):
    source: str
    branch: str = ""
    query: str = ""
    tag: str = ""
    source_filter: str = ""
    language: str = ""
    category: str = ""
    cuisine: str = ""
    hide_in_vault: bool = True
    limit: int = Field(default=60, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class DatasetImportRequest(BaseModel):
    source: str
    branch: str = ""
    id_keys: List[str] = Field(default_factory=list)
    query: str = ""
    tag: str = ""
    source_filter: str = ""
    language: str = ""
    category: str = ""
    cuisine: str = ""
    limit: int = Field(default=100, ge=0, le=100000)
    skip_duplicates: bool = True


class ChefChannelCreate(BaseModel):
    channel_input: str
    style: str = "General"
    description: str = ""


class ChefVideoSaveRequest(BaseModel):
    video_url: str
    title: str = ""
    channel_name: str = ""
    channel_id: str = ""
    style: str = "General"
    thumbnail_url: str = ""
    published_at: str = ""
    notes: str = ""
    recipe_id: Optional[int] = None


class ChefVideoExtractRequest(BaseModel):
    video_url: str
    auto_save: bool = True
    style: str = "General"


class ChefGuideStep(BaseModel):
    step_num: int = 1
    title: str = ""
    detail: str
    sensory_cue: str = ""


class ChefGuideMistake(BaseModel):
    mistake: str
    fix: str


class ChefGuideCreate(BaseModel):
    title: str
    track: str = "Heat & Methods"
    difficulty: str = "Foundation"
    read_minutes: int = Field(default=4, ge=1, le=60)
    summary: str = ""
    why_it_works: str = ""
    steps: List[ChefGuideStep] = Field(default_factory=list)
    mistakes: List[ChefGuideMistake] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    video_url: str = ""
    video_title: str = ""
    favorite: bool = False


class ChefGuideUpdate(BaseModel):
    title: Optional[str] = None
    track: Optional[str] = None
    difficulty: Optional[str] = None
    read_minutes: Optional[int] = Field(default=None, ge=1, le=60)
    summary: Optional[str] = None
    why_it_works: Optional[str] = None
    steps: Optional[List[ChefGuideStep]] = None
    mistakes: Optional[List[ChefGuideMistake]] = None
    keywords: Optional[List[str]] = None
    video_url: Optional[str] = None
    video_title: Optional[str] = None
    favorite: Optional[bool] = None


class ChefGuideGenerateRequest(BaseModel):
    topic: str
    track: str = ""
    video_url: str = ""


class PantryItemCreate(BaseModel):
    item_name: str
    amount: Optional[float] = None
    unit: str = ""
    location: Optional[str] = None
    aisle: Optional[str] = None
    category: Optional[str] = None
    barcode: str = ""
    serving_size: str = ""
    calories: Optional[float] = None
    protein_g: Optional[float] = None
    carbs_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    sugar_g: Optional[float] = None
    sodium_mg: Optional[float] = None
    nutrition_source: str = ""
    canonical_ingredient: Optional[str] = None
    is_cooking_ingredient: Optional[bool] = None
    auto_nutrition: bool = True
    expires_on: Optional[str] = None
    notes: str = ""


class PantryItemUpdate(BaseModel):
    item_name: Optional[str] = None
    amount: Optional[float] = None
    unit: Optional[str] = None
    location: Optional[str] = None
    aisle: Optional[str] = None
    category: Optional[str] = None
    barcode: Optional[str] = None
    serving_size: Optional[str] = None
    calories: Optional[float] = None
    protein_g: Optional[float] = None
    carbs_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    sugar_g: Optional[float] = None
    sodium_mg: Optional[float] = None
    nutrition_source: Optional[str] = None
    canonical_ingredient: Optional[str] = None
    is_cooking_ingredient: Optional[bool] = None
    expires_on: Optional[str] = None
    notes: Optional[str] = None


class PantryItem(BaseModel):
    id: int
    item_name: str
    amount: Optional[float] = None
    unit: str = ""
    location: str = "Fridge"
    aisle: str = "Other"
    category: str = "Other"
    barcode: str = ""
    serving_size: str = ""
    calories: Optional[float] = None
    protein_g: Optional[float] = None
    carbs_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    sugar_g: Optional[float] = None
    sodium_mg: Optional[float] = None
    nutrition_source: str = ""
    canonical_ingredient: str = ""
    is_cooking_ingredient: bool = True
    expires_on: str = ""
    days_until_expiry: Optional[int] = None
    expiry_status: str = "none"
    notes: str = ""
    created_at: str
    updated_at: str


class CookDeductRequest(BaseModel):
    servings: Optional[int] = Field(default=None, ge=1, le=48)
    log_cook: bool = True


class BarcodeLookupResponse(BaseModel):
    found: bool = False
    cached: bool = False
    barcode: str = ""
    item_name: str = ""
    brand: str = ""
    amount: Optional[float] = 1.0
    unit: str = ""
    aisle: str = "Other"
    category: str = "Other"
    location: str = "Pantry"
    image_url: str = ""
    source: str = ""
    model_used: str = ""
    serving_size: str = ""
    calories: Optional[float] = None
    protein_g: Optional[float] = None
    carbs_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    sugar_g: Optional[float] = None
    sodium_mg: Optional[float] = None
    nutrition_source: str = ""


class BarcodeStockRequest(BaseModel):
    barcode: str = ""
    item_name: str
    brand: str = ""
    amount: Optional[float] = 1.0
    unit: str = ""
    location: Optional[str] = None
    aisle: Optional[str] = None
    category: Optional[str] = None
    serving_size: str = ""
    calories: Optional[float] = None
    protein_g: Optional[float] = None
    carbs_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    sugar_g: Optional[float] = None
    sodium_mg: Optional[float] = None
    nutrition_source: str = ""
    canonical_ingredient: Optional[str] = None
    is_cooking_ingredient: Optional[bool] = None
    expires_on: Optional[str] = None
    notes: str = ""
    remember_barcode: bool = True
