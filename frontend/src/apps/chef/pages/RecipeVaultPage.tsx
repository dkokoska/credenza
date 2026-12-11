import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Calendar,
  Camera,
  Clock,
  Flame,
  Heart,
  Loader2,
  Minus,
  Play,
  Plus,
  Search,
  ShoppingCart,
  Sparkles,
  Star,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import type { RecipeDraft, RecipeItem } from "../types";
import {
  formatDurationCompact,
  formatKitchenAmount,
  scaleIngredientAmount,
  todayLocalYmd,
} from "../utils";

interface Props {
  initialRecipeId?: number | null;
  onClearInitialRecipe?: () => void;
  onOpenCook: (recipeId: number) => void;
  onNavigateHash: (hash: string) => void;
}

const CATEGORIES = ["all", "Dinner", "Lunch", "Breakfast", "Side", "Sauce", "Dessert"];
const VAULT_PAGE_STEP = 48;

export const RecipeVaultPage: React.FC<Props> = ({
  initialRecipeId,
  onClearInitialRecipe,
  onOpenCook,
  onNavigateHash,
}) => {
  const [recipes, setRecipes] = useState<RecipeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("all");
  const [favoriteOnly, setFavoriteOnly] = useState(false);
  const [maxMinutes, setMaxMinutes] = useState("");
  const [maxCalories, setMaxCalories] = useState("");
  const [visibleLimit, setVisibleLimit] = useState(VAULT_PAGE_STEP);

  // Detail modal
  const [activeRecipe, setActiveRecipe] = useState<RecipeItem | null>(null);
  const [detailServings, setDetailServings] = useState(4);
  const [remixPrompt, setRemixPrompt] = useState("");
  const [remixDraft, setRemixDraft] = useState<RecipeDraft | null>(null);
  const [busyDetail, setBusyDetail] = useState<string | null>(null);
  const [detailNotice, setDetailNotice] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  // Cook log form
  const [logRating, setLogRating] = useState(5);
  const [logNotes, setLogNotes] = useState("");
  const [logTweaks, setLogTweaks] = useState("");

  const loadRecipes = useCallback(async () => {
    setLoading(true);
    try {
      const list = await chefApi.listRecipes({
        q,
        category,
        favorite_only: favoriteOnly,
        max_minutes: maxMinutes ? Number(maxMinutes) : null,
        max_calories: maxCalories ? Number(maxCalories) : null,
        limit: 2000,
      });
      setRecipes(list);
      setVisibleLimit(VAULT_PAGE_STEP);
    } finally {
      setLoading(false);
    }
  }, [q, category, favoriteOnly, maxMinutes, maxCalories]);

  useEffect(() => {
    loadRecipes();
  }, [loadRecipes]);

  const openDetail = useCallback(async (id: number) => {
    setDetailNotice(null);
    setDetailError(null);
    setRemixDraft(null);
    const full = await chefApi.getRecipe(id);
    setActiveRecipe(full);
    setDetailServings(full.servings || 4);
  }, []);

  useEffect(() => {
    if (initialRecipeId) {
      openDetail(initialRecipeId).finally(() => onClearInitialRecipe?.());
    }
  }, [initialRecipeId, openDetail, onClearInitialRecipe]);

  const handleToggleFav = async (id: number, ev?: React.MouseEvent) => {
    ev?.stopPropagation();
    const updated = await chefApi.toggleFavorite(id);
    setRecipes((prev) => prev.map((r) => (r.id === id ? updated : r)));
    if (activeRecipe?.id === id) setActiveRecipe({ ...updated, logs: activeRecipe.logs });
  };

  const handleUploadPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !activeRecipe) return;
    setBusyDetail("photo");
    setDetailError(null);
    try {
      const updated = await chefApi.uploadRecipePhoto(activeRecipe.id, file);
      setActiveRecipe(updated);
      setRecipes((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setDetailNotice("Dish photo updated.");
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Photo upload failed");
    } finally {
      setBusyDetail(null);
    }
  };

  const handleEstimateCalories = async () => {
    if (!activeRecipe) return;
    setBusyDetail("calories");
    setDetailError(null);
    try {
      const updated = await chefApi.estimateNutrition(activeRecipe.id);
      setActiveRecipe(updated);
      setRecipes((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setDetailNotice("Estimated calories & macros.");
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Nutrition estimation failed");
    } finally {
      setBusyDetail(null);
    }
  };

  const handleAddToGroceries = async () => {
    if (!activeRecipe) return;
    setBusyDetail("groceries");
    setDetailError(null);
    try {
      const res = await chefApi.addRecipeToGroceries(activeRecipe.id, detailServings);
      setDetailNotice(`Added ${res.added_count} ingredients (${detailServings} servings) to Grocery List.`);
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Failed adding groceries");
    } finally {
      setBusyDetail(null);
    }
  };

  const handlePlanTonight = async () => {
    if (!activeRecipe) return;
    await chefApi.createMealPlanEntry({
      plan_date: todayLocalYmd(),
      meal_slot: "dinner",
      recipe_id: activeRecipe.id,
      servings: detailServings,
    });
    setDetailNotice("Scheduled for tonight's dinner plan!");
  };

  const handleRemix = async () => {
    if (!activeRecipe || !remixPrompt.trim()) return;
    setBusyDetail("remix");
    setDetailError(null);
    try {
      const draft = await chefApi.remixRecipe(activeRecipe.id, remixPrompt);
      setRemixDraft(draft);
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Remix failed");
    } finally {
      setBusyDetail(null);
    }
  };

  const handleSaveRemixAsNew = async () => {
    if (!remixDraft) return;
    const saved = await chefApi.createRecipe(remixDraft);
    setRemixDraft(null);
    setRemixPrompt("");
    await loadRecipes();
    setActiveRecipe(saved);
    setDetailNotice(`Saved remixed variation "${saved.title}"!`);
  };

  const handleAddCookLog = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeRecipe) return;
    await chefApi.addCookLog(activeRecipe.id, {
      rating: logRating,
      notes: logNotes,
      tweaks: logTweaks,
    });
    setLogNotes("");
    setLogTweaks("");
    const refreshed = await chefApi.getRecipe(activeRecipe.id);
    setActiveRecipe(refreshed);
    await loadRecipes();
    setDetailNotice("Logged cook iteration.");
  };

  const handleDeleteRecipe = async () => {
    if (!activeRecipe) return;
    await chefApi.deleteRecipe(activeRecipe.id);
    setActiveRecipe(null);
    await loadRecipes();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-100 flex items-center gap-2.5">
            <BookOpen className="w-6 h-6 text-orange-400" />
            Recipe Vault &amp; Iteration Journal
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            {recipes.length} saved recipes with auto-scaled servings, per-serving calories, cook history, and AI remixing.
          </p>
        </div>
        <button
          type="button"
          onClick={() => onNavigateHash("#/chef/import")}
          className="px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
        >
          <Plus className="w-4 h-4" />
          Add / Import Recipe
        </button>
      </div>

      {/* Filters */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-3.5 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search recipes, ingredients, cuisine..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
          />
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {CATEGORIES.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setCategory(c)}
              className={`px-2.5 py-1 rounded-lg text-xs capitalize transition ${
                category === c
                  ? "bg-orange-500/20 border border-orange-500/40 text-orange-200 font-semibold"
                  : "bg-slate-900 border border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {c}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => setFavoriteOnly((v) => !v)}
          className={`px-2.5 py-1.5 rounded-xl text-xs border flex items-center gap-1 transition ${
            favoriteOnly
              ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
              : "bg-slate-900 border-slate-800 text-slate-400"
          }`}
        >
          <Heart className={`w-3.5 h-3.5 ${favoriteOnly ? "fill-rose-400" : ""}`} />
          Favorites
        </button>

        <input
          type="number"
          placeholder="Max min"
          value={maxMinutes}
          onChange={(e) => setMaxMinutes(e.target.value)}
          className="w-24 px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
        />
        <input
          type="number"
          step={50}
          placeholder="Max kcal"
          value={maxCalories}
          onChange={(e) => setMaxCalories(e.target.value)}
          className="w-24 px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
        />
      </div>

      {/* Grid */}
      {loading ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading recipes...</div>
      ) : recipes.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center text-sm text-slate-400">
          No recipes matched your search filters.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {recipes.slice(0, visibleLimit).map((r) => (
            <div
              key={r.id}
              onClick={() => openDetail(r.id)}
              className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/45 rounded-2xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
            >
              <div>
                {r.image_url ? (
                  <div className="aspect-[16/9] bg-slate-950 overflow-hidden relative">
                    <img
                      src={r.image_url}
                      alt={r.title}
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    />
                  </div>
                ) : (
                  <div className="h-2 bg-gradient-to-r from-orange-500/70 to-amber-500/70" />
                )}

                <div className="p-4 space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-base font-bold text-slate-100 group-hover:text-orange-300 transition leading-snug">
                        {r.title}
                      </h3>
                      {r.subtitle && <p className="text-xs text-slate-400 mt-0.5 line-clamp-2">{r.subtitle}</p>}
                    </div>
                    <button
                      type="button"
                      onClick={(e) => handleToggleFav(r.id, e)}
                      className="p-1 text-slate-400 hover:text-rose-400 shrink-0"
                    >
                      <Heart className={`w-4 h-4 ${r.favorite ? "fill-rose-400 text-rose-400" : ""}`} />
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-400">
                    {r.cuisine && (
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">{r.cuisine}</span>
                    )}
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-amber-400" />
                      {r.total_minutes} min
                    </span>
                    {r.calories != null && (
                      <span className="inline-flex items-center gap-1">
                        <Flame className="w-3.5 h-3.5 text-rose-400" />
                        {r.calories} kcal
                      </span>
                    )}
                    {r.rating != null && (
                      <span className="inline-flex items-center gap-0.5 text-amber-300">
                        <Star className="w-3.5 h-3.5 fill-amber-400" />
                        {r.rating}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <div className="px-4 pb-4 flex items-center justify-between gap-2">
                <span className="text-[11px] text-slate-500">
                  {r.servings} servings · Cooked {r.cook_count}×
                </span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onOpenCook(r.id);
                  }}
                  className="px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1"
                >
                  <Play className="w-3.5 h-3.5" /> Cook Mode
                </button>
              </div>
            </div>
          ))}
          </div>
          {recipes.length > visibleLimit && (
            <div className="flex justify-center pt-2">
              <button
                type="button"
                onClick={() => setVisibleLimit((v) => v + VAULT_PAGE_STEP)}
                className="px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition"
              >
                Show More ({recipes.length - visibleLimit} remaining)
              </button>
            </div>
          )}
        </>
      )}

      {/* Recipe Detail & Iteration Journal Modal */}
      {activeRecipe && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-6">
          <div className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-4xl w-full max-h-[92vh] overflow-y-auto p-5 sm:p-6 space-y-5 shadow-2xl">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
              <div className="space-y-1 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-orange-500/15 text-orange-300 text-xs font-medium">
                    {activeRecipe.category}
                  </span>
                  {activeRecipe.cuisine && (
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-xs">
                      {activeRecipe.cuisine}
                    </span>
                  )}
                  <span className="text-xs text-slate-500 uppercase">{activeRecipe.source_type}</span>
                </div>
                <h2 className="text-xl sm:text-2xl font-bold text-slate-100">{activeRecipe.title}</h2>
                {activeRecipe.description && (
                  <p className="text-xs sm:text-sm text-slate-400">{activeRecipe.description}</p>
                )}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleToggleFav(activeRecipe.id)}
                  className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                >
                  <Heart className={`w-4 h-4 ${activeRecipe.favorite ? "fill-rose-400 text-rose-400" : ""}`} />
                </button>
                <button
                  type="button"
                  onClick={() => onOpenCook(activeRecipe.id)}
                  className="px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 text-slate-950 font-bold text-xs flex items-center gap-1.5"
                >
                  <Play className="w-4 h-4" /> Start Cook Mode
                </button>
                <button
                  type="button"
                  onClick={() => setActiveRecipe(null)}
                  className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {activeRecipe.image_url && (
              <div className="rounded-xl overflow-hidden max-h-64 bg-slate-950">
                <img
                  src={activeRecipe.image_url}
                  alt={activeRecipe.title}
                  className="w-full h-64 object-cover"
                />
              </div>
            )}

            {/* Quick Action Strip + Nutrition */}
            <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-900/70 border border-slate-800 rounded-xl p-3">
              <div className="flex flex-wrap items-center gap-4 text-xs">
                <div className="flex items-center gap-1.5">
                  <span className="text-slate-400">Servings:</span>
                  <button
                    type="button"
                    onClick={() => setDetailServings((s) => Math.max(1, s - 1))}
                    className="p-1 rounded bg-slate-800 hover:bg-slate-700"
                  >
                    <Minus className="w-3 h-3" />
                  </button>
                  <span className="font-bold text-orange-300 w-5 text-center">{detailServings}</span>
                  <button
                    type="button"
                    onClick={() => setDetailServings((s) => Math.min(48, s + 1))}
                    className="p-1 rounded bg-slate-800 hover:bg-slate-700"
                  >
                    <Plus className="w-3 h-3" />
                  </button>
                </div>

                <span className="text-slate-300">
                  Prep {activeRecipe.prep_minutes}m · Cook {activeRecipe.cook_minutes}m
                </span>

                {activeRecipe.calories != null ? (
                  <span className="text-rose-300 font-medium">
                    {activeRecipe.calories} kcal/srv
                    {activeRecipe.protein_g != null ? ` · ${activeRecipe.protein_g}g P` : ""}
                    {activeRecipe.carbs_g != null ? ` / ${activeRecipe.carbs_g}g C` : ""}
                    {activeRecipe.fat_g != null ? ` / ${activeRecipe.fat_g}g F` : ""}
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={handleEstimateCalories}
                    disabled={busyDetail === "calories"}
                    className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-rose-300 flex items-center gap-1"
                  >
                    <Flame className="w-3.5 h-3.5" />
                    {busyDetail === "calories" ? "Estimating..." : "Estimate Calories (AI)"}
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleAddToGroceries}
                  disabled={busyDetail === "groceries"}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                >
                  <ShoppingCart className="w-3.5 h-3.5 text-orange-400" /> Add to Groceries
                </button>
                <button
                  type="button"
                  onClick={handlePlanTonight}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                >
                  <Calendar className="w-3.5 h-3.5 text-amber-400" /> Plan Tonight
                </button>
                <label className="cursor-pointer px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1">
                  <Camera className="w-3.5 h-3.5 text-cyan-400" />
                  {busyDetail === "photo" ? "Uploading..." : "Dish Photo"}
                  <input type="file" accept="image/*" onChange={handleUploadPhoto} className="hidden" />
                </label>
                <button
                  type="button"
                  onClick={handleDeleteRecipe}
                  className="px-2.5 py-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 text-xs flex items-center gap-1"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {detailNotice && (
              <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
                {detailNotice}
              </div>
            )}
            {detailError && (
              <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                {detailError}
              </div>
            )}

            {/* Two columns: Ingredients & Steps */}
            <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
              <div className="md:col-span-5 space-y-2">
                <h3 className="text-sm font-bold uppercase tracking-wider text-orange-300">
                  Ingredients ({detailServings} srv)
                </h3>
                <ul className="space-y-1.5 bg-slate-950/60 border border-slate-800 rounded-xl p-3.5 text-sm">
                  {activeRecipe.ingredients.map((ing, idx) => {
                    const scaled = scaleIngredientAmount(
                      ing.amount,
                      activeRecipe.servings,
                      detailServings
                    );
                    const amtStr = formatKitchenAmount(scaled);
                    return (
                      <li key={idx} className="flex items-start justify-between gap-2 text-slate-200">
                        <span>
                          {(amtStr || ing.unit) && (
                            <span className="font-semibold text-orange-300 mr-1.5">
                              {[amtStr, ing.unit].filter(Boolean).join(" ")}
                            </span>
                          )}
                          {ing.item}
                          {ing.prep && <span className="text-slate-400">, {ing.prep}</span>}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </div>

              <div className="md:col-span-7 space-y-2">
                <h3 className="text-sm font-bold uppercase tracking-wider text-orange-300">Steps</h3>
                <ol className="space-y-2.5">
                  {activeRecipe.steps.map((st) => (
                    <li
                      key={st.step_num}
                      className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 text-sm text-slate-200 space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-orange-400">Step {st.step_num}</span>
                        {st.duration_sec && (
                          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300">
                            ⏱ {formatDurationCompact(st.duration_sec)}
                          </span>
                        )}
                      </div>
                      <p className="leading-relaxed">{st.instruction}</p>
                      {st.tip && <p className="text-xs text-slate-400 italic">Tip: {st.tip}</p>}
                    </li>
                  ))}
                </ol>
              </div>
            </div>

            {/* AI Remix Bar */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-3">
              <div className="text-xs font-semibold text-orange-300 flex items-center gap-1.5">
                <Wand2 className="w-3.5 h-3.5" /> Remix With AI Chef
              </div>
              <div className="flex flex-wrap gap-2">
                <input
                  type="text"
                  placeholder="e.g. Adapt for cast iron skillet in 25 min, or spice it up with Calabrian chili..."
                  value={remixPrompt}
                  onChange={(e) => setRemixPrompt(e.target.value)}
                  className="flex-1 min-w-[220px] px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100"
                />
                <button
                  type="button"
                  onClick={handleRemix}
                  disabled={busyDetail === "remix"}
                  className="px-3.5 py-1.5 rounded-lg bg-orange-500/20 hover:bg-orange-500/30 border border-orange-500/40 text-orange-200 text-xs font-semibold flex items-center gap-1.5"
                >
                  {busyDetail === "remix" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                  Remix Recipe
                </button>
              </div>
              {remixDraft && (
                <div className="p-3 rounded-xl bg-orange-500/10 border border-orange-500/30 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-bold text-slate-100">{remixDraft.title}</div>
                    <div className="text-[11px] text-slate-400">
                      {remixDraft.prep_minutes + remixDraft.cook_minutes}m · {remixDraft.calories || "—"} kcal/srv · {remixDraft.steps.length} steps
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={handleSaveRemixAsNew}
                    className="px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs"
                  >
                    Save Variation to Vault
                  </button>
                </div>
              )}
            </div>

            {/* Iteration Journal / Cook Logs */}
            <div className="border-t border-slate-800 pt-4 space-y-3">
              <h3 className="text-sm font-bold uppercase tracking-wider text-slate-300">
                Cook Log &amp; Tweaks ({activeRecipe.logs?.length || 0})
              </h3>
              <form onSubmit={handleAddCookLog} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                <select
                  value={logRating}
                  onChange={(e) => setLogRating(Number(e.target.value))}
                  className="sm:col-span-2 px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-amber-300"
                >
                  {[5, 4, 3, 2, 1].map((n) => (
                    <option key={n} value={n}>
                      {"★".repeat(n)} ({n})
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  placeholder="How did it turn out?"
                  value={logNotes}
                  onChange={(e) => setLogNotes(e.target.value)}
                  className="sm:col-span-4 px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                />
                <input
                  type="text"
                  placeholder="Tweaks for next time (e.g. +2 min broil)..."
                  value={logTweaks}
                  onChange={(e) => setLogTweaks(e.target.value)}
                  className="sm:col-span-4 px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                />
                <button
                  type="submit"
                  className="sm:col-span-2 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100"
                >
                  Log Cook
                </button>
              </form>

              {activeRecipe.logs && activeRecipe.logs.length > 0 && (
                <div className="space-y-2">
                  {activeRecipe.logs.map((lg) => (
                    <div
                      key={lg.id}
                      className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-800 text-xs flex flex-wrap items-center justify-between gap-2"
                    >
                      <div className="space-y-0.5">
                        <div className="flex items-center gap-2">
                          <span className="text-slate-400">
                            {new Date(lg.cooked_at).toLocaleDateString()}
                          </span>
                          {lg.rating && <span className="text-amber-300">{"★".repeat(lg.rating)}</span>}
                        </div>
                        {lg.notes && <div className="text-slate-200">{lg.notes}</div>}
                        {lg.tweaks && <div className="text-orange-300">Next time: {lg.tweaks}</div>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
