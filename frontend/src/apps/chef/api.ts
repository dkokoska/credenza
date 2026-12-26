import { request } from "../../core/http";
import type {
  BarcodeLookupResult,
  ChefEnrichResult,
  ChefGuideItem,
  ChefGuideMistake,
  ChefGuideStep,
  ChefLibraryStats,
  ChefOverview,
  ChefPhotoBatchStatus,
  ChefReferenceData,
  ChefSettings,
  ChefVideoItem,
  ChefVideosFeedResponse,
  ChefYouTubeChannel,
  CollectionItem,
  CookDeductPantryResponse,
  CookLogItem,
  DatasetImportResponse,
  DatasetPreviewResponse,
  DinnerHopperResponse,
  DiscoveryResponse,
  GroceryItem,
  HopperToGroceriesResponse,
  MealPlanEntryItem,
  PantryItem,
  PolishRecipeDraft,
  RecipeDraft,
  RecipeItem,
  RecipePantryCheckResponse,
  SimilarRecipesResponse,
  TonightMatchResponse,
  ZeroWastePlanResponse,
} from "./types";

export const chefApi = {
  getOverview: () => request<ChefOverview>("/api/chef/overview"),

  getSettings: () => request<ChefSettings>("/api/chef/settings"),

  updateSettings: (payload: Partial<ChefSettings> & { kaggle_key?: string }) =>
    request<ChefSettings>("/api/chef/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  listRecipes: (params?: {
    q?: string;
    category?: string;
    cuisine?: string;
    source_domain?: string;
    quality_tier?: string;
    scope?: string;
    collection_id?: number | null;
    favorite_only?: boolean;
    max_minutes?: number | null;
    max_calories?: number | null;
    min_protein?: number | null;
    pantry_ready?: boolean;
    max_missing?: number | null;
    tag?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.category && params.category !== "all") qs.set("category", params.category);
    if (params?.cuisine && params.cuisine !== "all") qs.set("cuisine", params.cuisine);
    if (params?.source_domain && params.source_domain !== "all") qs.set("source_domain", params.source_domain);
    if (params?.quality_tier && params.quality_tier !== "all") qs.set("quality_tier", params.quality_tier);
    if (params?.scope && params.scope !== "all") qs.set("scope", params.scope);
    if (params?.collection_id) qs.set("collection_id", String(params.collection_id));
    if (params?.favorite_only) qs.set("favorite_only", "true");
    if (params?.max_minutes) qs.set("max_minutes", String(params.max_minutes));
    if (params?.max_calories) qs.set("max_calories", String(params.max_calories));
    if (params?.min_protein) qs.set("min_protein", String(params.min_protein));
    if (params?.pantry_ready) qs.set("pantry_ready", "true");
    if (params?.max_missing != null) qs.set("max_missing", String(params.max_missing));
    if (params?.tag) qs.set("tag", params.tag);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    const tail = qs.toString();
    return request<RecipeItem[]>(`/api/chef/recipes${tail ? `?${tail}` : ""}`);
  },

  getLibraryStats: () => request<ChefLibraryStats>("/api/chef/library/stats"),

  enrichLibrary: (payload?: {
    compute_nutrition?: boolean;
    normalize_taxonomy?: boolean;
    deduplicate?: boolean;
    rebuild_index?: boolean;
  }) =>
    request<ChefEnrichResult>("/api/chef/library/enrich", {
      method: "POST",
      body: JSON.stringify(payload || {}),
      timeoutMs: 300_000,
    }),

  getDiscovery: () => request<DiscoveryResponse>("/api/chef/discover"),

  spinRoulette: (payload?: {
    category?: string;
    cuisine?: string;
    max_minutes?: number | null;
    max_calories?: number | null;
    quality_tier?: string;
    count?: number;
  }) =>
    request<{ recipes: RecipeItem[] }>("/api/chef/discover/roulette", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  generateRecipePhoto: (recipeId: number, provider = "auto") =>
    request<RecipeItem>(
      `/api/chef/recipes/${recipeId}/generate-photo?provider=${encodeURIComponent(provider)}`,
      {
        method: "POST",
        timeoutMs: 120_000,
      }
    ),

  getPhotoBatchStatus: () => request<ChefPhotoBatchStatus>("/api/chef/photos/status"),

  startPhotoBatch: (limit: number, tier = "priority", gpuBatchSize?: number) =>
    request<ChefPhotoBatchStatus>("/api/chef/photos/batch/start", {
      method: "POST",
      body: JSON.stringify({
        limit,
        tier,
        ...(gpuBatchSize !== undefined ? { gpu_batch_size: gpuBatchSize } : {}),
      }),
    }),

  stopPhotoBatch: () =>
    request<ChefPhotoBatchStatus>("/api/chef/photos/batch/stop", {
      method: "POST",
    }),

  polishRecipe: (recipeId: number) =>
    request<PolishRecipeDraft>(`/api/chef/recipes/${recipeId}/polish`, {
      method: "POST",
    }),

  listCollections: () => request<CollectionItem[]>("/api/chef/collections"),

  createCollection: (payload: { name: string; description?: string; color?: string }) =>
    request<CollectionItem>("/api/chef/collections", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteCollection: (collectionId: number) =>
    request<{ deleted: number }>(`/api/chef/collections/${collectionId}`, {
      method: "DELETE",
    }),

  addRecipeToCollection: (collectionId: number, recipeId: number) =>
    request<{ collection_ids: number[] }>(`/api/chef/collections/${collectionId}/recipes/${recipeId}`, {
      method: "POST",
    }),

  removeRecipeFromCollection: (collectionId: number, recipeId: number) =>
    request<{ collection_ids: number[] }>(`/api/chef/collections/${collectionId}/recipes/${recipeId}`, {
      method: "DELETE",
    }),

  getRecipeCollections: (recipeId: number) =>
    request<{ collection_ids: number[] }>(`/api/chef/recipes/${recipeId}/collections`),

  getRecipe: (id: number) => request<RecipeItem>(`/api/chef/recipes/${id}`),

  getSimilarRecipes: (id: number, limit = 8, includeStaples = true) =>
    request<SimilarRecipesResponse>(
      `/api/chef/recipes/${id}/similar?limit=${limit}${includeStaples ? "" : "&include_staples=false"}`
    ),

  getRecipePantryCheck: (id: number, includeStaples = true) =>
    request<RecipePantryCheckResponse>(
      `/api/chef/recipes/${id}/pantry-check${includeStaples ? "" : "?include_staples=false"}`
    ),

  createRecipe: (payload: RecipeDraft) =>
    request<RecipeItem>("/api/chef/recipes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateRecipe: (id: number, payload: Partial<RecipeDraft>) =>
    request<RecipeItem>(`/api/chef/recipes/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteRecipe: (id: number) =>
    request<{ deleted: number }>(`/api/chef/recipes/${id}`, { method: "DELETE" }),

  toggleFavorite: (id: number) =>
    request<RecipeItem>(`/api/chef/recipes/${id}/favorite`, { method: "POST" }),

  uploadRecipePhoto: (id: number, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<RecipeItem>(`/api/chef/recipes/${id}/photo`, {
      method: "POST",
      body: fd,
    });
  },

  addCookLog: (
    recipeId: number,
    payload: { rating?: number | null; notes: string; tweaks: string }
  ) =>
    request<CookLogItem>(`/api/chef/recipes/${recipeId}/logs`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteCookLog: (recipeId: number, logId: number) =>
    request<{ deleted: number }>(`/api/chef/recipes/${recipeId}/logs/${logId}`, {
      method: "DELETE",
    }),

  estimateNutrition: (recipeId: number) =>
    request<RecipeItem>(`/api/chef/recipes/${recipeId}/estimate-nutrition`, {
      method: "POST",
    }),

  remixRecipe: (recipeId: number, instruction: string) =>
    request<RecipeDraft>(`/api/chef/recipes/${recipeId}/remix`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),

  askChef: (recipeId: number, question: string, current_step?: number | null) =>
    request<{ answer: string; tip: string; model_used: string }>(
      `/api/chef/recipes/${recipeId}/ask`,
      {
        method: "POST",
        body: JSON.stringify({ question, current_step: current_step ?? null }),
      }
    ),

  importFromUrl: (url: string) =>
    request<RecipeDraft>("/api/chef/import/url", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),

  importFromYouTube: (url: string) =>
    request<RecipeDraft>("/api/chef/import/youtube", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),

  importFromPhoto: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<RecipeDraft>("/api/chef/import/photo", {
      method: "POST",
      body: fd,
    });
  },

  previewDataset: (payload: {
    source: string;
    branch?: string;
    query?: string;
    tag?: string;
    source_filter?: string;
    language?: string;
    category?: string;
    cuisine?: string;
    hide_in_vault?: boolean;
    limit?: number;
    offset?: number;
  }) =>
    request<DatasetPreviewResponse>("/api/chef/import/dataset/preview", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 240_000,
    }),

  uploadDatasetFile: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<DatasetPreviewResponse>("/api/chef/import/dataset/upload", {
      method: "POST",
      body: fd,
      timeoutMs: 240_000,
    });
  },

  importDataset: (payload: {
    source: string;
    branch?: string;
    id_keys?: string[];
    query?: string;
    tag?: string;
    source_filter?: string;
    language?: string;
    category?: string;
    cuisine?: string;
    limit?: number;
    skip_duplicates?: boolean;
  }) =>
    request<DatasetImportResponse>("/api/chef/import/dataset/import", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 600_000,
    }),

  scanFridgeIngredients: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ ingredients: string[]; model_used: string }>(
      "/api/chef/vision/ingredients",
      {
        method: "POST",
        body: fd,
      }
    );
  },

  matchTonight: (payload: {
    ingredients: string[];
    mood?: string;
    max_minutes?: number | null;
    max_calories?: number | null;
    min_protein?: number | null;
    cuisine?: string;
    scope?: string;
    favorite_only?: boolean;
    use_pantry?: boolean;
    include_staples?: boolean;
    pantry_first?: boolean;
    max_missing?: number | null;
    prioritize_expiring?: boolean;
    include_ai?: boolean;
    skip_vault?: boolean;
    include_curated_lists?: boolean;
    dinners_only?: boolean;
    shuffle?: boolean;
  }) =>
    request<TonightMatchResponse>("/api/chef/tonight", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateRecipe: (payload: {
    prompt: string;
    servings?: number | null;
    ingredients?: string[];
    max_minutes?: number | null;
    max_calories?: number | null;
  }) =>
    request<RecipeDraft>("/api/chef/ai/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listMealPlan: (start_date?: string, end_date?: string) => {
    const qs = new URLSearchParams();
    if (start_date) qs.set("start_date", start_date);
    if (end_date) qs.set("end_date", end_date);
    const tail = qs.toString();
    return request<MealPlanEntryItem[]>(`/api/chef/meal-plan${tail ? `?${tail}` : ""}`);
  },

  createMealPlanEntry: (payload: {
    plan_date?: string;
    meal_slot?: string;
    recipe_id?: number | null;
    custom_title?: string;
    servings?: number;
    prep_reminder_time?: string;
    prep_reminder_text?: string;
    notes?: string;
    use_first?: boolean;
  }) =>
    request<MealPlanEntryItem>("/api/chef/meal-plan", {
      method: "POST",
      body: JSON.stringify({ plan_date: "", ...payload }),
    }),

  updateMealPlanEntry: (
    entryId: number,
    payload: Partial<{
      plan_date: string;
      meal_slot: string;
      recipe_id: number | null;
      custom_title: string;
      servings: number;
      prep_reminder_time: string;
      prep_reminder_text: string;
      notes: string;
      status: string;
      use_first: boolean;
      groceries_synced_at: string | null;
      cooked_at: string | null;
    }>
  ) =>
    request<MealPlanEntryItem>(`/api/chef/meal-plan/${entryId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteMealPlanEntry: (entryId: number) =>
    request<{ deleted: number }>(`/api/chef/meal-plan/${entryId}`, { method: "DELETE" }),

  getHopper: () => request<DinnerHopperResponse>("/api/chef/hopper"),

  markHopperCooked: (entryId: number, log_cook = true) =>
    request<MealPlanEntryItem>(`/api/chef/hopper/${entryId}/cooked`, {
      method: "POST",
      body: JSON.stringify({ log_cook }),
    }),

  readdHopperEntry: (entryId: number) =>
    request<MealPlanEntryItem>(`/api/chef/hopper/${entryId}/readd`, {
      method: "POST",
    }),

  hopperToGroceries: (payload?: {
    entry_ids?: number[];
    force_all?: boolean;
    clear_checked_first?: boolean;
  }) =>
    request<HopperToGroceriesResponse>("/api/chef/hopper/to-groceries", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),

  sendHopperTelegram: () =>
    request<{ ok: boolean; message: string }>("/api/chef/hopper/send-telegram", {
      method: "POST",
    }),

  buildZeroWastePlan: (payload: {
    start_date: string;
    days?: number;
    max_minutes?: number | null;
    max_calories?: number | null;
    preferred_ingredients?: string[];
    scope?: string;
  }) =>
    request<ZeroWastePlanResponse>("/api/chef/meal-plan/zero-waste", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  autofillMealPlan: (start_date: string, days = 5, preferences = "") =>
    request<{
      entries: Array<{
        plan_date: string;
        meal_slot: string;
        recipe_id?: number | null;
        custom_title: string;
        servings: number;
        prep_reminder_time: string;
        prep_reminder_text: string;
        notes: string;
      }>;
      model_used: string;
    }>("/api/chef/meal-plan/autofill", {
      method: "POST",
      body: JSON.stringify({ start_date, days, preferences }),
    }),

  mealPlanToGroceries: (start_date: string, end_date: string, clear_checked_first = false) =>
    request<{ recipes_processed: number; ingredients_added: number; items: GroceryItem[] }>(
      "/api/chef/meal-plan/to-groceries",
      {
        method: "POST",
        body: JSON.stringify({ start_date, end_date, clear_checked_first }),
      }
    ),

  listGroceries: () => request<GroceryItem[]>("/api/chef/groceries"),

  addGroceryItem: (payload: {
    item_name: string;
    amount?: number | null;
    unit?: string;
    aisle?: string;
    notes?: string;
  }) =>
    request<GroceryItem>("/api/chef/groceries", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateGroceryItem: (
    itemId: number,
    payload: Partial<{
      item_name: string;
      amount: number | null;
      unit: string;
      aisle: string;
      checked: boolean;
      notes: string;
    }>
  ) =>
    request<GroceryItem>(`/api/chef/groceries/${itemId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteGroceryItem: (itemId: number) =>
    request<{ deleted: number }>(`/api/chef/groceries/${itemId}`, { method: "DELETE" }),

  addRecipeToGroceries: (
    recipeId: number,
    servings?: number,
    options?: { missing_only?: boolean }
  ) =>
    request<{ added_count: number; skipped_pantry_count?: number; items: GroceryItem[] }>(
      `/api/chef/groceries/from-recipe/${recipeId}`,
      {
        method: "POST",
        body: JSON.stringify({
          servings: servings ?? null,
          missing_only: Boolean(options?.missing_only),
        }),
      }
    ),

  clearCheckedGroceries: () =>
    request<{ removed: number; items: GroceryItem[] }>("/api/chef/groceries/clear-checked", {
      method: "POST",
    }),

  sendGroceriesTelegram: () =>
    request<{ ok: boolean; message: string }>("/api/chef/groceries/send-telegram", {
      method: "POST",
    }),

  syncMetisTimer: (minutes: number, label: string) =>
    request<{ ok: boolean }>("/api/metis/timer", {
      method: "POST",
      body: JSON.stringify({ action: "start", minutes, label, emit_ui_command: true }),
    }),

  // Kitchen School (Videos, Guides & Reference)
  getSchoolVideos: (params?: {
    style?: string;
    channel_id?: string;
    q?: string;
    saved_only?: boolean;
    force_refresh?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.style && params.style !== "all") qs.set("style", params.style);
    if (params?.channel_id && params.channel_id !== "all") qs.set("channel_id", params.channel_id);
    if (params?.q) qs.set("q", params.q);
    if (params?.saved_only) qs.set("saved_only", "true");
    if (params?.force_refresh) qs.set("force_refresh", "true");
    const tail = qs.toString();
    return request<ChefVideosFeedResponse>(`/api/chef/school/videos${tail ? `?${tail}` : ""}`);
  },

  addSchoolChannel: (payload: { channel_input: string; style?: string; description?: string }) =>
    request<ChefYouTubeChannel>("/api/chef/school/channels", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteSchoolChannel: (channelId: string) =>
    request<{ deleted: string }>(`/api/chef/school/channels/${encodeURIComponent(channelId)}`, {
      method: "DELETE",
    }),

  saveSchoolVideo: (payload: {
    video_url: string;
    title?: string;
    channel_name?: string;
    channel_id?: string;
    style?: string;
    thumbnail_url?: string;
    published_at?: string;
    notes?: string;
    recipe_id?: number | null;
  }) =>
    request<ChefVideoItem>("/api/chef/school/videos/save", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteSavedSchoolVideo: (videoId: string) =>
    request<{ deleted: string }>(`/api/chef/school/videos/save/${encodeURIComponent(videoId)}`, {
      method: "DELETE",
    }),

  extractRecipeFromVideo: (payload: { video_url: string; auto_save?: boolean; style?: string }) =>
    request<{ recipe: RecipeItem | null; draft: RecipeDraft; video_id: string }>(
      "/api/chef/school/videos/extract-recipe",
      {
        method: "POST",
        body: JSON.stringify({ auto_save: true, ...payload }),
        timeoutMs: 120_000,
      }
    ),

  listSchoolGuides: (params?: { track?: string; q?: string; favorite_only?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.track && params.track !== "all") qs.set("track", params.track);
    if (params?.q) qs.set("q", params.q);
    if (params?.favorite_only) qs.set("favorite_only", "true");
    const tail = qs.toString();
    return request<ChefGuideItem[]>(`/api/chef/school/guides${tail ? `?${tail}` : ""}`);
  },

  createSchoolGuide: (payload: {
    title: string;
    track?: string;
    difficulty?: string;
    read_minutes?: number;
    summary?: string;
    why_it_works?: string;
    steps?: ChefGuideStep[];
    mistakes?: ChefGuideMistake[];
    keywords?: string[];
    video_url?: string;
    video_title?: string;
    favorite?: boolean;
  }) =>
    request<ChefGuideItem>("/api/chef/school/guides", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateSchoolGuide: (
    guideId: number,
    payload: Partial<{
      title: string;
      track: string;
      difficulty: string;
      read_minutes: number;
      summary: string;
      why_it_works: string;
      steps: ChefGuideStep[];
      mistakes: ChefGuideMistake[];
      keywords: string[];
      video_url: string;
      video_title: string;
      favorite: boolean;
    }>
  ) =>
    request<ChefGuideItem>(`/api/chef/school/guides/${guideId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteSchoolGuide: (guideId: number) =>
    request<{ deleted: number }>(`/api/chef/school/guides/${guideId}`, {
      method: "DELETE",
    }),

  generateSchoolGuide: (payload: { topic: string; track?: string; video_url?: string }) =>
    request<ChefGuideItem>("/api/chef/school/guides/generate", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 90_000,
    }),

  getSchoolReference: () => request<ChefReferenceData>("/api/chef/school/reference"),

  // Fridge & Pantry Inventory
  listPantry: (params?: { location?: string; category?: string; expiring_within_days?: number | null }) => {
    const qs = new URLSearchParams();
    if (params?.location && params.location !== "all") qs.set("location", params.location);
    if (params?.category && params.category !== "all") qs.set("category", params.category);
    if (params?.expiring_within_days != null) {
      qs.set("expiring_within_days", String(params.expiring_within_days));
    }
    const tail = qs.toString();
    return request<PantryItem[]>(`/api/chef/pantry${tail ? `?${tail}` : ""}`);
  },

  addPantryItem: (payload: {
    item_name: string;
    amount?: number | null;
    unit?: string;
    location?: string;
    aisle?: string;
    category?: string;
    barcode?: string;
    serving_size?: string;
    calories?: number | null;
    protein_g?: number | null;
    carbs_g?: number | null;
    fat_g?: number | null;
    fiber_g?: number | null;
    sugar_g?: number | null;
    sodium_mg?: number | null;
    nutrition_source?: string;
    canonical_ingredient?: string;
    is_cooking_ingredient?: boolean;
    auto_nutrition?: boolean;
    expires_on?: string | null;
    notes?: string;
  }) =>
    request<PantryItem>("/api/chef/pantry", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePantryItem: (
    itemId: number,
    payload: Partial<{
      item_name: string;
      amount: number | null;
      unit: string;
      location: string;
      aisle: string;
      category: string;
      barcode: string;
      serving_size: string;
      calories: number | null;
      protein_g: number | null;
      carbs_g: number | null;
      fat_g: number | null;
      fiber_g: number | null;
      sugar_g: number | null;
      sodium_mg: number | null;
      nutrition_source: string;
      canonical_ingredient: string;
      is_cooking_ingredient: boolean;
      expires_on: string;
      notes: string;
    }>
  ) =>
    request<PantryItem>(`/api/chef/pantry/${itemId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  normalizePantry: (force = false) =>
    request<{
      processed: number;
      updated: number;
      cooking_count: number;
      excluded_count: number;
      items: PantryItem[];
    }>(`/api/chef/pantry/normalize${force ? "?force=true" : ""}`, { method: "POST" }),

  deletePantryItem: (itemId: number) =>
    request<{ deleted: number }>(`/api/chef/pantry/${itemId}`, { method: "DELETE" }),

  refreshPantryNutrition: (itemId: number) =>
    request<PantryItem>(`/api/chef/pantry/${itemId}/nutrition/refresh`, {
      method: "POST",
      timeoutMs: 25_000,
    }),

  backfillPantryNutrition: (force = false) =>
    request<{ processed: number; updated: number; skipped: number; items: PantryItem[] }>(
      `/api/chef/pantry/nutrition/backfill${force ? "?force=true" : ""}`,
      { method: "POST", timeoutMs: 60_000 }
    ),

  moveCheckedGroceriesToPantry: () =>
    request<{ moved_count: number; pantry_items: PantryItem[]; grocery_items: GroceryItem[] }>(
      "/api/chef/groceries/move-to-pantry",
      { method: "POST" }
    ),

  cookAndDeductPantry: (recipeId: number, payload?: { servings?: number; log_cook?: boolean }) =>
    request<CookDeductPantryResponse>(`/api/chef/recipes/${recipeId}/cook-deduct`, {
      method: "POST",
      body: JSON.stringify(payload || { log_cook: true }),
    }),

  lookupPantryBarcode: (barcode: string) =>
    request<BarcodeLookupResult>(`/api/chef/pantry/barcode/${encodeURIComponent(barcode)}`),

  stockPantryBarcode: (payload: {
    barcode?: string;
    item_name: string;
    brand?: string;
    amount?: number | null;
    unit?: string;
    location?: string;
    aisle?: string;
    category?: string;
    serving_size?: string;
    calories?: number | null;
    protein_g?: number | null;
    carbs_g?: number | null;
    fat_g?: number | null;
    fiber_g?: number | null;
    sugar_g?: number | null;
    sodium_mg?: number | null;
    nutrition_source?: string;
    expires_on?: string | null;
    notes?: string;
    remember_barcode?: boolean;
  }) =>
    request<{ pantry_item: PantryItem; cached: boolean }>("/api/chef/pantry/barcode/stock", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  scanBarcodePhoto: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<BarcodeLookupResult>("/api/chef/pantry/barcode/scan-photo", {
      method: "POST",
      body: fd,
    });
  },
};
