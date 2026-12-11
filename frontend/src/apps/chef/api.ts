import { request } from "../../core/http";
import type {
  ChefOverview,
  ChefSettings,
  CookLogItem,
  DatasetImportResponse,
  DatasetPreviewResponse,
  GroceryItem,
  MealPlanEntryItem,
  RecipeDraft,
  RecipeItem,
  TonightMatchResponse,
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
    favorite_only?: boolean;
    max_minutes?: number | null;
    max_calories?: number | null;
    tag?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.category && params.category !== "all") qs.set("category", params.category);
    if (params?.favorite_only) qs.set("favorite_only", "true");
    if (params?.max_minutes) qs.set("max_minutes", String(params.max_minutes));
    if (params?.max_calories) qs.set("max_calories", String(params.max_calories));
    if (params?.tag) qs.set("tag", params.tag);
    if (params?.limit) qs.set("limit", String(params.limit));
    const tail = qs.toString();
    return request<RecipeItem[]>(`/api/chef/recipes${tail ? `?${tail}` : ""}`);
  },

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
    include_ai?: boolean;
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
