import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Camera,
  Check,
  ChefHat,
  Clock,
  Compass,
  Dices,
  Flame,
  Heart,
  Inbox,
  Loader2,
  Pencil,
  Pin,
  Plus,
  Settings2,
  Shuffle,
  Sparkles,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { getHashQueryParam } from "../../../core/navigation";
import { chefApi } from "../api";
import { RecipeVisualHeader } from "../components/RecipeVisualHeader";
import type {
  ChefSettings,
  DatasetFacetCount,
  DiscoveryShelf,
  MealPlanEntryItem,
  PantryItem,
  RecipeItem,
  TonightAiSuggestion,
  TonightVaultMatch,
} from "../types";

interface Props {
  hash?: string;
  onOpenCook: (recipeId: number) => void;
  onOpenRecipe: (recipeId: number) => void;
  onNavigateHash: (hash: string) => void;
  onReviewDraft?: (draftUrlHash?: string) => void;
}

const STAPLE_CHIPS = [
  "chicken thighs",
  "salmon",
  "shrimp",
  "beef short ribs",
  "garlic",
  "shallots",
  "lemon",
  "butter",
  "parmesan",
  "pasta",
  "heavy cream",
  "white wine",
  "broccolini",
  "mushrooms",
  "spinach",
];

export const TonightStudioPage: React.FC<Props> = ({
  hash,
  onOpenCook,
  onOpenRecipe,
  onNavigateHash,
}) => {
  const [ingredients, setIngredients] = useState<string[]>([]);
  const [expiringPantry, setExpiringPantry] = useState<PantryItem[]>([]);
  const [chipInput, setChipInput] = useState("");
  const [mood, setMood] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [maxMinutes, setMaxMinutes] = useState<string>("");
  const [maxCalories, setMaxCalories] = useState<string>("");
  const [minProtein, setMinProtein] = useState<string>("");
  const [favoriteOnly, setFavoriteOnly] = useState(false);
  const [usePantry, setUsePantry] = useState(true);
  const [includeCuratedLists, setIncludeCuratedLists] = useState(true);
  const [topCuisines, setTopCuisines] = useState<DatasetFacetCount[]>([]);
  const [searchedCount, setSearchedCount] = useState<number>(0);
  const [vaultMatches, setVaultMatches] = useState<TonightVaultMatch[]>([]);
  const [aiSuggestions, setAiSuggestions] = useState<TonightAiSuggestion[]>([]);
  const [modelUsed, setModelUsed] = useState<string | null>(null);
  const [aiError, setAiError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [scanningPhoto, setScanningPhoto] = useState(false);
  const [buildingTitle, setBuildingTitle] = useState<string | null>(null);
  const [generatingPhotoId, setGeneratingPhotoId] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [editingQuickAdd, setEditingQuickAdd] = useState(false);
  const [quickAddInput, setQuickAddInput] = useState("");

  const [shelves, setShelves] = useState<DiscoveryShelf[]>([]);
  const [activeShelfId, setActiveShelfId] = useState<string>("weeknight_30");
  const [roulettePicks, setRoulettePicks] = useState<RecipeItem[]>([]);
  const [rouletteBusy, setRouletteBusy] = useState(false);

  const [hopperActive, setHopperActive] = useState<MealPlanEntryItem[]>([]);
  const [pickedHopperId, setPickedHopperId] = useState<number | null>(null);
  const activeHopperRecipeIds = useMemo(
    () => new Set(hopperActive.map((e) => e.recipe_id).filter((id): id is number => id != null)),
    [hopperActive]
  );

  const loadHopper = useCallback(() => {
    chefApi
      .getHopper()
      .then((res) => setHopperActive(res.active || []))
      .catch(() => {});
  }, []);

  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<ChefSettings>({
    default_servings: 4,
    dietary_notes: "",
    equipment: [],
    pantry_staples: [],
    quick_add_ingredients: [],
  });
  const [gearInput, setGearInput] = useState("");
  const [pantryInput, setPantryInput] = useState("");
  const [savingSettings, setSavingSettings] = useState(false);

  useEffect(() => {
    loadHopper();
    chefApi
      .getSettings()
      .then(setSettings)
      .catch(() => {});
    chefApi
      .getLibraryStats()
      .then((st) => setTopCuisines(st.top_cuisines || []))
      .catch(() => {});
    chefApi
      .matchTonight({ ingredients: [], use_pantry: true, include_ai: false })
      .then((res) => {
        setVaultMatches(res.vault_matches);
        if (res.searched_count) setSearchedCount(res.searched_count);
      })
      .catch(() => {});
    chefApi
      .getDiscovery()
      .then((res) => {
        setShelves(res.shelves || []);
        if (res.shelves?.[0]) setActiveShelfId(res.shelves[0].id);
      })
      .catch(() => {});
    chefApi
      .listPantry({ expiring_within_days: 3 })
      .then((expItems) => {
        setExpiringPantry(expItems);
        const wantsExp = getHashQueryParam(hash ?? window.location.hash, "use_expiring") === "1";
        if (wantsExp && expItems.length > 0) {
          const picked = Array.from(
            new Set(expItems.map((it) => it.item_name.trim().toLowerCase()).filter(Boolean))
          );
          setIngredients(picked);
          void chefApi
            .matchTonight({ ingredients: picked, use_pantry: true, include_ai: false })
            .then((res) => {
              setVaultMatches(res.vault_matches);
              if (res.searched_count) setSearchedCount(res.searched_count);
            })
            .catch(() => {});
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hash, loadHopper]);

  const addChip = (raw: string) => {
    const clean = raw.trim().toLowerCase();
    if (!clean) return;
    setIngredients((prev) => (prev.includes(clean) ? prev : [...prev, clean]));
  };

  const removeChip = (target: string) => {
    setIngredients((prev) => prev.filter((x) => x !== target));
  };

  const quickAddChips =
    settings.quick_add_ingredients && settings.quick_add_ingredients.length > 0
      ? settings.quick_add_ingredients
      : STAPLE_CHIPS;

  const saveQuickAddList = async (nextList: string[]) => {
    setSettings((s) => ({ ...s, quick_add_ingredients: nextList }));
    try {
      const updated = await chefApi.updateSettings({ quick_add_ingredients: nextList });
      setSettings(updated);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed saving Quick Add list");
    }
  };

  const handleAddQuickChip = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = quickAddInput.trim().toLowerCase();
    if (!clean) return;
    setQuickAddInput("");
    if (quickAddChips.includes(clean)) return;
    await saveQuickAddList([...quickAddChips, clean]);
  };

  const handleRemoveQuickChip = async (target: string) => {
    const nextList = quickAddChips.filter((x) => x !== target);
    await saveQuickAddList(nextList);
  };

  const handleFindDinner = async (includeAi = true, overrideFavorite?: boolean) => {
    const favVal = overrideFavorite ?? favoriteOnly;
    const basePayload = {
      ingredients,
      mood,
      cuisine: cuisine.trim(),
      max_minutes: maxMinutes ? Number(maxMinutes) : null,
      max_calories: maxCalories ? Number(maxCalories) : null,
      min_protein: minProtein ? Number(minProtein) : null,
      favorite_only: favVal,
      use_pantry: usePantry,
      include_curated_lists: includeCuratedLists,
    };

    setLoading(true);
    setAiError(null);
    setNotice(null);

    if (!includeAi) {
      try {
        const res = await chefApi.matchTonight({ ...basePayload, include_ai: false });
        setVaultMatches(res.vault_matches);
        if (res.searched_count) setSearchedCount(res.searched_count);
      } catch (err) {
        setAiError(err instanceof Error ? err.message : "Failed to match recipes");
      } finally {
        setLoading(false);
      }
      return;
    }

    // Parallel execution: 83k library matches render immediately (~0.3s) while AI pitches run concurrently (~2s)
    setAiLoading(true);
    const vaultPromise = chefApi
      .matchTonight({ ...basePayload, include_ai: false })
      .then((res) => {
        setVaultMatches(res.vault_matches);
        if (res.searched_count) setSearchedCount(res.searched_count);
      })
      .catch((err) => {
        setAiError(err instanceof Error ? err.message : "Failed to match recipes");
      })
      .finally(() => setLoading(false));

    const aiPromise = chefApi
      .matchTonight({ ...basePayload, include_ai: true, skip_vault: true })
      .then((res) => {
        setAiSuggestions(res.ai_suggestions);
        setModelUsed(res.model_used || null);
        if (res.ai_error) setAiError(res.ai_error);
      })
      .catch((err) => {
        setAiError(err instanceof Error ? err.message : "AI dinner pitch failed");
      })
      .finally(() => setAiLoading(false));

    await Promise.all([vaultPromise, aiPromise]);
  };

  const updateRecipeAcrossSections = (updated: RecipeItem) => {
    setVaultMatches((prev) =>
      prev.map((m) => (m.recipe.id === updated.id ? { ...m, recipe: updated } : m))
    );
    setRoulettePicks((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    setShelves((prev) =>
      prev.map((sh) => ({
        ...sh,
        recipes: sh.recipes.map((r) => (r.id === updated.id ? updated : r)),
      }))
    );
  };

  const handleToggleFavorite = async (recipeId: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    try {
      const updated = await chefApi.toggleFavorite(recipeId);
      updateRecipeAcrossSections(updated);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed toggling favorite");
    }
  };

  const handleGeneratePhoto = async (recipeId: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setGeneratingPhotoId(recipeId);
    setAiError(null);
    try {
      const updated = await chefApi.generateRecipePhoto(recipeId);
      updateRecipeAcrossSections(updated);
      setNotice(`Generated dish photo for "${updated.title}".`);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed generating AI dish photo");
    } finally {
      setGeneratingPhotoId(null);
    }
  };

  const handleSpinRoulette = async () => {
    setRouletteBusy(true);
    setAiError(null);
    try {
      const res = await chefApi.spinRoulette({
        category: "Dinner",
        cuisine: cuisine.trim(),
        max_minutes: maxMinutes ? Number(maxMinutes) : null,
        max_calories: maxCalories ? Number(maxCalories) : null,
        count: 3,
      });
      setRoulettePicks(res.recipes || []);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Roulette spin failed");
    } finally {
      setRouletteBusy(false);
    }
  };

  const handleFridgePhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setScanningPhoto(true);
    setAiError(null);
    setNotice(null);
    try {
      const res = await chefApi.scanFridgeIngredients(file);
      if (res.ingredients.length === 0) {
        setNotice("No clear ingredients detected in that photo.");
      } else {
        setIngredients((prev) => {
          const next = new Set(prev);
          res.ingredients.forEach((x) => next.add(x.toLowerCase()));
          return Array.from(next);
        });
        setNotice(`Detected ${res.ingredients.length} ingredients via ${res.model_used}`);
      }
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Fridge vision scan failed");
    } finally {
      setScanningPhoto(false);
    }
  };

  const handleBuildAndSave = async (sug: TonightAiSuggestion) => {
    setBuildingTitle(sug.title);
    setAiError(null);
    try {
      const draft = await chefApi.generateRecipe({
        prompt: `${sug.title} (${sug.cuisine || ""} — ${sug.tagline})`,
        servings: settings.default_servings,
        ingredients,
        max_minutes: maxMinutes ? Number(maxMinutes) : sug.est_minutes,
        max_calories: maxCalories ? Number(maxCalories) : sug.est_calories ?? null,
      });
      const saved = await chefApi.createRecipe(draft);
      setNotice(`Saved "${saved.title}" to Vault — painting dish photo in background...`);
      setVaultMatches((prev) => [
        {
          recipe: saved,
          match_pct: 100,
          matched_count: ingredients.length,
          matched_ingredients: ingredients,
          missing_ingredients: sug.missing_ingredients,
        },
        ...prev,
      ]);
      // Fire background dish photo painting without blocking Save button
      chefApi
        .generateRecipePhoto(saved.id, "auto")
        .then((withPhoto) => {
          updateRecipeAcrossSections(withPhoto);
          setNotice(`Saved "${withPhoto.title}" with AI dish photo!`);
        })
        .catch(() => {});
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed to build full recipe");
    } finally {
      setBuildingTitle(null);
    }
  };

  const handleAddToHopper = async (recipeId: number, title: string, recipeServings?: number) => {
    try {
      await chefApi.createMealPlanEntry({
        plan_date: "",
        meal_slot: "dinner",
        recipe_id: recipeId,
        servings: recipeServings || settings.default_servings,
      });
      loadHopper();
      setNotice(`Added "${title}" to your Dinner Hopper!`);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not add dinner to Hopper");
    }
  };

  const handlePickRandomFromHopper = () => {
    if (hopperActive.length === 0) return;
    const pool: MealPlanEntryItem[] = [];
    for (const entry of hopperActive) {
      const weight = entry.use_first ? 3 : 1;
      for (let i = 0; i < weight; i++) pool.push(entry);
    }
    const candidates =
      hopperActive.length > 1 && pickedHopperId != null
        ? pool.filter((e) => e.id !== pickedHopperId)
        : pool;
    const chosen = candidates[Math.floor(Math.random() * candidates.length)] || hopperActive[0];
    setPickedHopperId(chosen.id);
    setNotice(`Tonight's Hopper Pick: ${chosen.recipe?.title || chosen.custom_title}!`);
  };

  const handleMarkHopperCooked = async (entry: MealPlanEntryItem) => {
    const title = entry.recipe?.title || entry.custom_title || "Dinner";
    try {
      await chefApi.markHopperCooked(entry.id, true);
      if (pickedHopperId === entry.id) setPickedHopperId(null);
      loadHopper();
      setNotice(`Marked "${title}" cooked!`);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not mark dinner cooked");
    }
  };

  const handleSaveSettings = async () => {
    setSavingSettings(true);
    try {
      const updated = await chefApi.updateSettings(settings);
      setSettings(updated);
      setNotice("Kitchen profile saved.");
      setSettingsOpen(false);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSavingSettings(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header & Kitchen Profile toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-100 flex items-center gap-2.5">
            <ChefHat className="w-6 h-6 text-orange-400" />
            What&apos;s For Dinner?
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            Snap your fridge, toss in ingredients on hand, or let AI Chef pitch 3 dinners calibrated for{" "}
            <span className="text-orange-300 font-medium">{settings.default_servings} servings</span> and your kitchen gear.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setSettingsOpen((v) => !v)}
          className="px-3 py-2 rounded-lg bg-slate-800/80 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 flex items-center gap-1.5 transition"
        >
          <Settings2 className="w-4 h-4 text-orange-400" />
          Kitchen Profile ({settings.default_servings} srv)
        </button>
      </div>

      {/* Collapsible Kitchen Profile */}
      {settingsOpen && (
        <div className="bg-[#0d1424] border border-orange-500/30 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm font-semibold text-orange-300">Household &amp; Equipment Profile</div>
            <div className="flex items-center gap-2">
              <label className="text-xs text-slate-400">Default Servings:</label>
              <input
                type="number"
                min={1}
                max={24}
                value={settings.default_servings}
                onChange={(e) =>
                  setSettings((s) => ({ ...s, default_servings: Math.max(1, Number(e.target.value) || 4) }))
                }
                className="w-16 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-sm text-slate-100"
              />
            </div>
          </div>

          <div>
            <div className="text-xs text-slate-400 mb-1.5">Available Specialty Gear</div>
            <div className="flex flex-wrap gap-1.5 mb-2">
              {settings.equipment.map((eq) => (
                <span
                  key={eq}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-slate-800 border border-slate-700 text-xs text-slate-200"
                >
                  {eq}
                  <button
                    type="button"
                    onClick={() =>
                      setSettings((s) => ({
                        ...s,
                        equipment: s.equipment.filter((x) => x !== eq),
                      }))
                    }
                    className="text-slate-400 hover:text-rose-400"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                placeholder="Add equipment (e.g. Pellet Smoker, Sous Vide, Pizza Oven)..."
                value={gearInput}
                onChange={(e) => setGearInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && gearInput.trim()) {
                    e.preventDefault();
                    const v = gearInput.trim();
                    setSettings((s) => ({
                      ...s,
                      equipment: s.equipment.includes(v) ? s.equipment : [...s.equipment, v],
                    }));
                    setGearInput("");
                  }
                }}
                className="flex-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
              />
            </div>
          </div>

          <div className="border-t border-slate-800/80 pt-3">
            <div className="text-xs text-slate-400 mb-1.5">
              Persistent Pantry Staples ({(settings.pantry_staples || []).length} — counted as already on hand)
            </div>
            <div className="flex flex-wrap gap-1.5 mb-2 max-h-24 overflow-y-auto">
              {(settings.pantry_staples || []).map((st) => (
                <span
                  key={st}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-[11px] text-emerald-200"
                >
                  {st}
                  <button
                    type="button"
                    onClick={() =>
                      setSettings((s) => ({
                        ...s,
                        pantry_staples: (s.pantry_staples || []).filter((x) => x !== st),
                      }))
                    }
                    className="text-emerald-400 hover:text-rose-400"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                placeholder="Add pantry staple (e.g. sesame oil, fish sauce, rice)..."
                value={pantryInput}
                onChange={(e) => setPantryInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && pantryInput.trim()) {
                    e.preventDefault();
                    const v = pantryInput.trim().toLowerCase();
                    setSettings((s) => {
                      const prev = s.pantry_staples || [];
                      return { ...s, pantry_staples: prev.includes(v) ? prev : [...prev, v] };
                    });
                    setPantryInput("");
                  }
                }}
                className="flex-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
              />
              <button
                type="button"
                onClick={handleSaveSettings}
                disabled={savingSettings}
                className="px-3.5 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 text-xs font-semibold transition"
              >
                {savingSettings ? "Saving..." : "Save Profile"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* In Your Hopper Shelf */}
      {hopperActive.length > 0 ? (
        <div className="bg-[#0d1424] border border-orange-500/25 rounded-2xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Inbox className="w-4 h-4 text-orange-400" />
              <span className="text-sm font-bold text-slate-100">
                In Your Hopper ({hopperActive.length})
              </span>
              {hopperActive.some((e) => e.use_first) && (
                <span className="text-[11px] text-amber-300/90 hidden sm:inline">
                  · Weighted toward Use First picks
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handlePickRandomFromHopper}
                className="px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-xs font-semibold flex items-center gap-1.5 transition"
              >
                <Dices className="w-3.5 h-3.5" />
                Pick One for Me
              </button>
              <button
                type="button"
                onClick={() => onNavigateHash("#/chef/plan")}
                className="text-xs text-orange-300 hover:text-orange-200 font-medium"
              >
                Manage Hopper →
              </button>
            </div>
          </div>

          <div className="flex gap-3 overflow-x-auto pb-1">
            {hopperActive.map((entry) => {
              const title = entry.recipe?.title || entry.custom_title || "Dinner";
              const isPicked = pickedHopperId === entry.id;
              return (
                <div
                  key={entry.id}
                  className={`min-w-[235px] max-w-[260px] shrink-0 rounded-xl p-3 flex flex-col justify-between gap-2.5 border transition ${
                    isPicked
                      ? "bg-amber-500/10 border-amber-400 shadow-[0_0_0_1px_rgba(251,191,36,0.35)]"
                      : entry.use_first
                      ? "bg-slate-900/80 border-amber-500/45"
                      : "bg-slate-900/80 border-slate-800"
                  }`}
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-1.5">
                      {isPicked ? (
                        <span className="px-2 py-0.5 rounded-full bg-amber-400 text-slate-950 text-[10px] font-extrabold uppercase tracking-wider">
                          Tonight&apos;s Pick
                        </span>
                      ) : entry.use_first ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/20 border border-amber-500/35 text-[10px] font-semibold text-amber-200">
                          <Flame className="w-3 h-3" /> Use First
                        </span>
                      ) : (
                        <span className="text-[10px] uppercase tracking-wider text-slate-500">Ready in Hopper</span>
                      )}
                      {entry.plan_date && (
                        <span className="inline-flex items-center gap-0.5 text-[10px] text-orange-300">
                          <Pin className="w-2.5 h-2.5" />
                          {entry.plan_date.slice(5)}
                        </span>
                      )}
                    </div>

                    {entry.recipe_id ? (
                      <button
                        type="button"
                        onClick={() => onOpenRecipe(entry.recipe_id!)}
                        className="text-left text-xs font-bold text-slate-100 hover:text-orange-300 line-clamp-2 leading-snug"
                      >
                        {title}
                      </button>
                    ) : (
                      <div className="text-xs font-bold text-slate-100 line-clamp-2 leading-snug">{title}</div>
                    )}

                    <div className="text-[11px] text-slate-400 flex items-center gap-2">
                      {entry.recipe?.total_minutes ? <span>{entry.recipe.total_minutes}m</span> : null}
                      {entry.recipe?.calories != null ? <span>{entry.recipe.calories} kcal</span> : null}
                      <span>{entry.servings} srv</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {entry.recipe_id ? (
                      <button
                        type="button"
                        onClick={() => onOpenCook(entry.recipe_id!)}
                        className="flex-1 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-[11px] transition"
                      >
                        Cook Tonight
                      </button>
                    ) : null}
                    <button
                      type="button"
                      onClick={() => handleMarkHopperCooked(entry)}
                      className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-[11px] font-semibold flex items-center gap-1 transition"
                      title="Mark cooked"
                    >
                      <Check className="w-3 h-3" />
                      Cooked
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-between px-3.5 py-2 rounded-xl bg-[#0d1424] border border-slate-800/80 text-xs text-slate-400">
          <span className="flex items-center gap-2">
            <Inbox className="w-3.5 h-3.5 text-slate-500" />
            Your Dinner Hopper is currently empty.
          </span>
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/plan")}
            className="text-orange-300 hover:text-orange-200 font-semibold"
          >
            Stock Hopper →
          </button>
        </div>
      )}

      {/* Use Expiring Soon Banner */}
      {expiringPantry.length > 0 && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-950/25 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5 text-xs">
            <div className="font-bold text-amber-200 flex items-center gap-1.5">
              <Clock className="w-4 h-4 text-amber-400" />
              Use Expiring Pantry Items ({expiringPantry.length} due within 3 days)
            </div>
            <div className="text-[11px] text-amber-100/80">
              {expiringPantry
                .slice(0, 6)
                .map((it) =>
                  it.days_until_expiry != null
                    ? `${it.item_name} (${it.days_until_expiry <= 0 ? "today" : `${it.days_until_expiry}d`})`
                    : it.item_name
                )
                .join(" · ")}
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              const picked = Array.from(
                new Set(expiringPantry.map((it) => it.item_name.trim().toLowerCase()).filter(Boolean))
              );
              setIngredients(picked);
              setLoading(true);
              void chefApi
                .matchTonight({ ingredients: picked, use_pantry: true, include_ai: false })
                .then((res) => {
                  setVaultMatches(res.vault_matches);
                  if (res.searched_count) setSearchedCount(res.searched_count);
                  setNotice(`Matched vault recipes using ${picked.length} expiring pantry item(s).`);
                })
                .catch(() => {})
                .finally(() => setLoading(false));
            }}
            className="px-3.5 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-extrabold transition shrink-0"
          >
            Match Expiring Ingredients
          </button>
        </div>
      )}

      {/* Main Ingredient & AI Input Panel */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-semibold text-slate-200">On-Hand Ingredients</span>
          <label className="cursor-pointer px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-orange-300 flex items-center gap-1.5 transition">
            {scanningPhoto ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Camera className="w-3.5 h-3.5" />
            )}
            {scanningPhoto ? "Scanning Fridge..." : "Scan Fridge / Counter Photo (Vision)"}
            <input
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handleFridgePhoto}
              className="hidden"
            />
          </label>
        </div>

        {/* Chip box */}
        <div className="flex flex-wrap items-center gap-1.5 p-2.5 rounded-xl bg-slate-950/70 border border-slate-800 min-h-[50px]">
          {ingredients.map((ing) => (
            <span
              key={ing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-orange-500/15 border border-orange-500/35 text-xs font-medium text-orange-200"
            >
              {ing}
              <button type="button" onClick={() => removeChip(ing)} className="hover:text-white">
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          ))}
          <input
            type="text"
            placeholder={
              ingredients.length === 0
                ? "Type an ingredient & press Enter (e.g. chicken thighs, shallots, white wine)..."
                : "Add another ingredient..."
            }
            value={chipInput}
            onChange={(e) => setChipInput(e.target.value)}
            onKeyDown={(e) => {
              if ((e.key === "Enter" || e.key === ",") && chipInput.trim()) {
                e.preventDefault();
                chipInput
                  .split(",")
                  .map((s) => s.trim())
                  .filter(Boolean)
                  .forEach(addChip);
                setChipInput("");
              }
            }}
            className="flex-1 min-w-[200px] bg-transparent text-sm text-slate-100 placeholder-slate-500 focus:outline-none px-1.5 py-1"
          />
        </div>

        {/* Quick staple chips (Editable) */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] text-slate-500 mr-1">Quick add:</span>
            {quickAddChips.map((s) => {
              const active = ingredients.includes(s);
              return (
                <span key={s} className="inline-flex items-center">
                  <button
                    type="button"
                    onClick={() => (editingQuickAdd ? handleRemoveQuickChip(s) : active ? removeChip(s) : addChip(s))}
                    className={`px-2 py-0.5 rounded-md text-[11px] border transition flex items-center gap-1 ${
                      editingQuickAdd
                        ? "bg-rose-500/10 border-rose-500/35 text-rose-200 hover:bg-rose-500/20"
                        : active
                        ? "bg-orange-500/20 border-orange-500/40 text-orange-200"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                    }`}
                  >
                    {editingQuickAdd ? (
                      <>
                        <span>{s}</span>
                        <X className="w-3 h-3 text-rose-400" />
                      </>
                    ) : active ? (
                      `✓ ${s}`
                    ) : (
                      `+ ${s}`
                    )}
                  </button>
                </span>
              );
            })}
            <button
              type="button"
              onClick={() => setEditingQuickAdd((v) => !v)}
              className={`ml-1 px-2 py-0.5 rounded-md text-[11px] border flex items-center gap-1 transition ${
                editingQuickAdd
                  ? "bg-orange-500 text-slate-950 border-orange-400 font-bold"
                  : "bg-slate-900 border-slate-700 text-slate-400 hover:text-orange-300"
              }`}
            >
              <Pencil className="w-2.5 h-2.5" />
              {editingQuickAdd ? "Done" : "Edit"}
            </button>
          </div>

          {editingQuickAdd && (
            <form onSubmit={handleAddQuickChip} className="flex items-center gap-2 max-w-sm">
              <input
                type="text"
                placeholder="Add new quick-add ingredient..."
                value={quickAddInput}
                onChange={(e) => setQuickAddInput(e.target.value)}
                className="flex-1 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
              />
              <button
                type="submit"
                className="px-2.5 py-1 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1"
              >
                <Plus className="w-3 h-3" /> Add
              </button>
            </form>
          )}
        </div>

        {expiringPantry.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs">
            <span className="font-semibold text-amber-300 mr-1">Use Soon from Fridge:</span>
            {expiringPantry.slice(0, 8).map((p) => {
              const norm = p.item_name.trim().toLowerCase();
              const active = ingredients.includes(norm);
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => (active ? removeChip(norm) : addChip(norm))}
                  className={`px-2.5 py-0.5 rounded-full border text-[11px] transition ${
                    active
                      ? "bg-amber-500 border-amber-400 text-slate-950 font-bold"
                      : "bg-slate-900/90 border-amber-500/35 text-amber-200 hover:bg-amber-500/20"
                  }`}
                >
                  + {p.item_name}
                </button>
              );
            })}
          </div>
        )}

        {/* Craving / Constraints & Actions */}
        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 pt-1">
          <input
            type="text"
            placeholder="Mood or craving (e.g. cozy skillet pasta, crisp high-protein)..."
            value={mood}
            onChange={(e) => setMood(e.target.value)}
            className="sm:col-span-4 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500"
          />
          <select
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            className="sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          >
            <option value="">All Cuisines</option>
            {topCuisines.map((c) => (
              <option key={c.value} value={c.value}>
                {c.value}
              </option>
            ))}
          </select>
          <select
            value={maxMinutes}
            onChange={(e) => setMaxMinutes(e.target.value)}
            className="sm:col-span-1 px-2 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          >
            <option value="">Any Time</option>
            <option value="20">≤ 20m</option>
            <option value="30">≤ 30m</option>
            <option value="45">≤ 45m</option>
            <option value="60">≤ 60m</option>
            <option value="90">≤ 90m</option>
          </select>
          <select
            value={maxCalories}
            onChange={(e) => setMaxCalories(e.target.value)}
            className="sm:col-span-1 px-2 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          >
            <option value="">Any Kcal</option>
            <option value="400">≤ 400</option>
            <option value="500">≤ 500</option>
            <option value="600">≤ 600</option>
            <option value="750">≤ 750</option>
            <option value="900">≤ 900</option>
          </select>
          <select
            value={minProtein}
            onChange={(e) => setMinProtein(e.target.value)}
            className="sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          >
            <option value="">Any Protein</option>
            <option value="20">20g+ Protein</option>
            <option value="30">30g+ Protein</option>
            <option value="40">40g+ Protein</option>
            <option value="50">50g+ Protein</option>
          </select>
          <button
            type="button"
            onClick={() => handleFindDinner(true)}
            disabled={loading || aiLoading}
            className="sm:col-span-2 px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-sm flex items-center justify-center gap-1.5 transition disabled:opacity-60"
          >
            {aiLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
            {aiLoading ? "Pitching..." : "Pitch Dinners"}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs pt-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleFindDinner(false)}
              disabled={loading}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium"
            >
              Match Library Only
            </button>
            <button
              type="button"
              onClick={() => handleFindDinner(false)}
              disabled={loading}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-orange-200 font-medium flex items-center gap-1.5"
            >
              <Shuffle className="w-3.5 h-3.5 text-orange-400" />
              Shuffle Ideas
            </button>
            <button
              type="button"
              onClick={handleSpinRoulette}
              disabled={rouletteBusy}
              className="px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 font-semibold flex items-center gap-1.5"
            >
              {rouletteBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Dices className="w-3.5 h-3.5" />}
              Spin the Wheel
            </button>
            <button
              type="button"
              onClick={() => {
                const nextFav = !favoriteOnly;
                setFavoriteOnly(nextFav);
                handleFindDinner(false, nextFav);
              }}
              className={`px-3 py-1.5 rounded-lg border font-medium flex items-center gap-1.5 transition ${
                favoriteOnly
                  ? "bg-rose-500/15 border-rose-500/45 text-rose-300"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Heart className={`w-3.5 h-3.5 ${favoriteOnly ? "fill-rose-400" : ""}`} />
              Favorites Only
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={usePantry}
                onChange={(e) => setUsePantry(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-orange-500"
              />
              <span>Use Pantry Staples ({(settings.pantry_staples || []).length})</span>
            </label>
            <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={includeCuratedLists}
                onChange={(e) => setIncludeCuratedLists(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-orange-500"
              />
              <span>Include Curated Lists</span>
            </label>
          </div>
        </div>

        {notice && (
          <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
            {notice}
          </div>
        )}
        {aiError && (
          <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {aiError}
          </div>
        )}
      </div>

      {/* AI Chef Suggestions */}
      {aiLoading && aiSuggestions.length === 0 && (
        <div className="space-y-3">
          <div className="flex items-center gap-2 text-sm text-orange-300">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Chef AI is pitching 3 dinner ideas via local model...</span>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {[0, 1, 2].map((idx) => (
              <div
                key={idx}
                className="h-44 rounded-2xl bg-[#0d1424] border border-orange-500/20 animate-pulse p-4"
              />
            ))}
          </div>
        </div>
      )}
      {aiSuggestions.length > 0 && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-orange-400" />
              AI Chef Dinner Pitches
            </h2>
            {modelUsed && (
              <span className="text-[11px] font-mono text-slate-400 bg-slate-900 px-2 py-0.5 rounded border border-slate-800">
                {modelUsed}
              </span>
            )}
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {aiSuggestions.map((sug) => (
              <div
                key={sug.title}
                className="bg-[#0d1424] border border-orange-500/25 rounded-2xl p-4 flex flex-col justify-between space-y-3"
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-base font-bold text-slate-100 leading-snug">{sug.title}</h3>
                    {sug.cuisine && (
                      <span className="px-2 py-0.5 rounded-full bg-orange-500/15 text-orange-300 text-[11px] shrink-0">
                        {sug.cuisine}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-300">{sug.tagline}</p>
                  <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-400">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-amber-400" />
                      {sug.est_minutes} min
                    </span>
                    {sug.est_calories && (
                      <span className="inline-flex items-center gap-1">
                        <Flame className="w-3.5 h-3.5 text-rose-400" />
                        {sug.est_calories} kcal/srv
                      </span>
                    )}
                  </div>
                  {sug.why_it_works && (
                    <p className="text-xs text-slate-400 italic">{sug.why_it_works}</p>
                  )}
                  {sug.missing_ingredients.length > 0 && (
                    <div className="text-[11px] text-amber-300/90">
                      May need: {sug.missing_ingredients.join(", ")}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => handleBuildAndSave(sug)}
                  disabled={buildingTitle === sug.title}
                  className="w-full py-2 rounded-xl bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/40 text-orange-200 text-xs font-semibold flex items-center justify-center gap-1.5 transition"
                >
                  {buildingTitle === sug.title ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Plus className="w-3.5 h-3.5" />
                  )}
                  {buildingTitle === sug.title ? "Writing Recipe..." : "Build Full Recipe & Save"}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Roulette Surprise Picks */}
      {roulettePicks.length > 0 && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-amber-200 flex items-center gap-2">
              <Dices className="w-4 h-4 text-amber-400" />
              Dinner Roulette Picks
            </h2>
            <button
              type="button"
              onClick={handleSpinRoulette}
              className="text-xs text-amber-300 hover:text-amber-200"
            >
              Re-spin 🎲
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {roulettePicks.map((r) => (
              <div
                key={r.id}
                onClick={() => onOpenRecipe(r.id)}
                className="bg-[#0d1424] border border-amber-500/30 hover:border-amber-400/60 rounded-2xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
              >
                <div>
                  <RecipeVisualHeader
                    recipe={r}
                    heightClass="h-32"
                    onToggleFavorite={handleToggleFavorite}
                    onGeneratePhoto={handleGeneratePhoto}
                    generatingPhoto={generatingPhotoId === r.id}
                  />
                  <div className="p-4 space-y-1.5">
                    <div className="font-bold text-sm text-slate-100 group-hover:text-amber-300 leading-snug">
                      {r.title}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                      <span>{r.total_minutes}m</span>
                      {r.calories != null && <span>{r.calories} kcal</span>}
                      {r.protein_g != null && <span className="text-emerald-300">{r.protein_g}g P</span>}
                    </div>
                  </div>
                </div>
                <div className="px-4 pb-4 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenCook(r.id);
                    }}
                    className="flex-1 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs"
                  >
                    Cook This
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleAddToHopper(r.id, r.title, r.servings);
                    }}
                    disabled={activeHopperRecipeIds.has(r.id)}
                    className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1 transition ${
                      activeHopperRecipeIds.has(r.id)
                        ? "bg-emerald-500/15 border border-emerald-500/35 text-emerald-200"
                        : "bg-slate-800 hover:bg-slate-700 text-slate-200"
                    }`}
                    title={activeHopperRecipeIds.has(r.id) ? "Already in Dinner Hopper" : "Add to Dinner Hopper"}
                  >
                    {activeHopperRecipeIds.has(r.id) ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                    {activeHopperRecipeIds.has(r.id) ? "In Hopper" : "Hopper"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Vault Matches */}
      <div className="space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <UtensilsCrossed className="w-4 h-4 text-amber-400" />
              {ingredients.length > 0 ? "Best Matches in Your Library" : "Ready From Your Recipe Library"}
            </h2>
            {searchedCount > 0 && (
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-300">
                Searched {searchedCount.toLocaleString()} recipes
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/vault")}
            className="text-xs text-orange-300 hover:text-orange-200"
          >
            View all recipes →
          </button>
        </div>

        {vaultMatches.length === 0 ? (
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center text-sm text-slate-400">
            No saved recipes matched those filters yet. Try pitching new AI dinners above or{" "}
            <button
              type="button"
              onClick={() => onNavigateHash("#/chef/import")}
              className="text-orange-300 underline"
            >
              import a recipe
            </button>
            .
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            {vaultMatches.map(({ recipe, match_pct, matched_ingredients, pantry_matched, missing_ingredients, missing_count }) => (
              <div
                key={recipe.id}
                onClick={() => onOpenRecipe(recipe.id)}
                className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/40 rounded-2xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
              >
                <div>
                  <RecipeVisualHeader
                    recipe={recipe}
                    heightClass="h-32"
                    badgeText={ingredients.length > 0 ? `${match_pct}% match` : undefined}
                    onToggleFavorite={handleToggleFavorite}
                    onGeneratePhoto={handleGeneratePhoto}
                    generatingPhoto={generatingPhotoId === recipe.id}
                  />
                  <div className="p-4 space-y-2">
                    <div className="font-bold text-sm text-slate-100 group-hover:text-orange-300 leading-snug line-clamp-2">
                      {recipe.title}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3.5 h-3.5 text-amber-400" />
                        {recipe.total_minutes}m
                      </span>
                      {recipe.calories != null && (
                        <span className="inline-flex items-center gap-1">
                          <Flame className="w-3.5 h-3.5 text-rose-400" />
                          {recipe.calories} kcal
                        </span>
                      )}
                      {recipe.protein_g != null && recipe.protein_g > 0 && (
                        <span className="text-emerald-300/90">{recipe.protein_g}g P</span>
                      )}
                    </div>
                    {matched_ingredients.length > 0 && (
                      <div className="text-[11px] text-emerald-300/90">
                        Have: {matched_ingredients.slice(0, 4).join(", ")}
                      </div>
                    )}
                    {pantry_matched && pantry_matched.length > 0 && (
                      <div className="text-[11px] text-slate-400">
                        Pantry: {pantry_matched.slice(0, 3).join(", ")}
                        {pantry_matched.length > 3 ? ` +${pantry_matched.length - 3}` : ""}
                      </div>
                    )}
                    {ingredients.length > 0 && (
                      missing_ingredients.length > 0 ? (
                        <div className="text-[11px] text-amber-300/90">
                          Missing {missing_count ?? missing_ingredients.length}: {missing_ingredients.slice(0, 4).join(", ")}
                          {missing_ingredients.length > 4 ? ` +${missing_ingredients.length - 4}` : ""}
                        </div>
                      ) : (
                        <div className="text-[11px] text-emerald-400 font-medium">All ingredients covered ✓</div>
                      )
                    )}
                  </div>
                </div>

                <div className="px-4 pb-4 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenCook(recipe.id);
                    }}
                    className="flex-1 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs transition"
                  >
                    Cook Now
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleAddToHopper(recipe.id, recipe.title, recipe.servings);
                    }}
                    disabled={activeHopperRecipeIds.has(recipe.id)}
                    className={`px-2.5 py-2 rounded-xl border text-xs font-semibold flex items-center gap-1 transition ${
                      activeHopperRecipeIds.has(recipe.id)
                        ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                        : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                    }`}
                    title={activeHopperRecipeIds.has(recipe.id) ? "Already in Dinner Hopper" : "Add to Dinner Hopper"}
                  >
                    {activeHopperRecipeIds.has(recipe.id) ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                    {activeHopperRecipeIds.has(recipe.id) ? "In Hopper" : "Hopper"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Discovery Shelves */}
      {shelves.length > 0 && (() => {
        const activeShelf = shelves.find((s) => s.id === activeShelfId) || shelves[0];
        return (
          <div className="space-y-3 border-t border-slate-800 pt-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                <Compass className="w-4 h-4 text-orange-400" />
                Discover From Your Library
              </h2>
              <div className="flex flex-wrap gap-1.5">
                {shelves.map((sh) => (
                  <button
                    key={sh.id}
                    type="button"
                    onClick={() => setActiveShelfId(sh.id)}
                    className={`px-2.5 py-1 rounded-lg text-xs border transition ${
                      sh.id === activeShelf.id
                        ? "bg-orange-500/20 border-orange-500/40 text-orange-200 font-semibold"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {sh.title}
                  </button>
                ))}
              </div>
            </div>
            <p className="text-xs text-slate-400">{activeShelf.subtitle}</p>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
              {activeShelf.recipes.map((r) => (
                <div
                  key={r.id}
                  onClick={() => onOpenRecipe(r.id)}
                  className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/35 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
                >
                  <div>
                    <RecipeVisualHeader
                      recipe={r}
                      heightClass="h-28"
                      onToggleFavorite={handleToggleFavorite}
                      onGeneratePhoto={handleGeneratePhoto}
                      generatingPhoto={generatingPhotoId === r.id}
                    />
                    <div className="p-3.5 space-y-1">
                      <div className="font-semibold text-sm text-slate-100 group-hover:text-orange-300 leading-snug line-clamp-2">
                        {r.title}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                        {r.source_domain && <span className="text-orange-300/90">{r.source_domain}</span>}
                        <span>{r.total_minutes}m</span>
                        {r.calories != null && <span>{r.calories} kcal</span>}
                        {r.protein_g != null && <span className="text-emerald-300">{r.protein_g}g P</span>}
                      </div>
                    </div>
                  </div>
                  <div className="px-3.5 pb-3.5 flex items-center gap-2">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onOpenCook(r.id);
                      }}
                      className="flex-1 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/35 text-orange-200 text-xs font-semibold"
                    >
                      Cook Now
                    </button>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleAddToHopper(r.id, r.title, r.servings);
                      }}
                      disabled={activeHopperRecipeIds.has(r.id)}
                      className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1 transition ${
                        activeHopperRecipeIds.has(r.id)
                          ? "bg-emerald-500/15 border border-emerald-500/35 text-emerald-200"
                          : "bg-slate-800 hover:bg-slate-700 text-slate-300"
                      }`}
                      title={activeHopperRecipeIds.has(r.id) ? "Already in Dinner Hopper" : "Add to Dinner Hopper"}
                    >
                      {activeHopperRecipeIds.has(r.id) ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                      {activeHopperRecipeIds.has(r.id) ? "In Hopper" : "Hopper"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      })()}
    </div>
  );
};
