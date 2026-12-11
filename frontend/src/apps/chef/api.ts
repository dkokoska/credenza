import { request } from "../../core/http";
import type {
  ChefEnrichResult,
  ChefLibraryStats,
  ChefOverview,
  ChefPhotoBatchStatus,
  ChefSettings,
  CollectionItem,
  CookLogItem,
  DatasetImportResponse,
  DatasetPreviewResponse,
  DiscoveryResponse,
  GroceryItem,
  MealPlanEntryItem,
  PolishRecipeDraft,
  RecipeDraft,
  RecipeItem,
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
    include_ai?: boolean;
    skip_vault?: boolean;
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
    plan_date: string;
    meal_slot?: string;
    recipe_id?: number | null;
    custom_title?: string;
    servings?: number;
    prep_reminder_time?: string;
    prep_reminder_text?: string;
    notes?: string;
  }) =>
    request<MealPlanEntryItem>("/api/chef/meal-plan", {
      method: "POST",
      body: JSON.stringify(payload),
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
    }>
  ) =>
    request<MealPlanEntryItem>(`/api/chef/meal-plan/${entryId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteMealPlanEntry: (entryId: number) =>
    request<{ deleted: number }>(`/api/chef/meal-plan/${entryId}`, { method: "DELETE" }),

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

  addRecipeToGroceries: (recipeId: number, servings?: number) =>
    request<{ added_count: number; items: GroceryItem[] }>(
      `/api/chef/groceries/from-recipe/${recipeId}`,
      {
        method: "POST",
        body: JSON.stringify({ servings: servings ?? null }),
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
};
