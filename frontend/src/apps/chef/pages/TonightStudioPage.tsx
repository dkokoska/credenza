import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Camera,
  Check,
  ChevronDown,
  Clock,
  Compass,
  Dices,
  Flame,
  Heart,
  Inbox,
  Layers,
  Loader2,
  Pin,
  Plus,
  Search,
  Settings2,
  ShoppingCart,
  Shuffle,
  Sparkles,
  UtensilsCrossed,
  Wrench,
  X,
} from "lucide-react";
import { getHashQueryParam } from "../../../core/navigation";
import { chefApi } from "../api";
import { PostCookPantryModal } from "../components/PostCookPantryModal";
import { RecipeVisualHeader } from "../components/RecipeVisualHeader";
import type {
  ChefSettings,
  DatasetFacetCount,
  DiscoveryShelf,
  MealPlanEntryItem,
  PantryItem,
  RecipeItem,
  SimilarRecipeMatch,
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

const PROTEIN_LANES: Array<{ id: string; label: string; ingredient: string }> = [
  { id: "all", label: "All", ingredient: "" },
  { id: "chicken", label: "Chicken", ingredient: "chicken" },
  { id: "ground_beef", label: "Ground Beef", ingredient: "ground beef" },
  { id: "beef", label: "Beef / Steak", ingredient: "beef" },
  { id: "pork", label: "Pork", ingredient: "pork" },
  { id: "seafood", label: "Seafood", ingredient: "salmon" },
  { id: "pasta", label: "Pasta", ingredient: "pasta" },
  { id: "vegetarian", label: "Vegetarian", ingredient: "" },
];

const VIBE_LANES: Array<{ id: string; label: string; mood: string; cuisine?: string }> = [
  { id: "comfort", label: "Comfort", mood: "comfort casserole roast" },
  { id: "skillet", label: "One-Pan / Skillet", mood: "skillet sheet pan" },
  { id: "tex_mex", label: "Tex-Mex", mood: "taco enchilada fajita", cuisine: "Mexican" },
  { id: "italian", label: "Italian", mood: "pasta italian parmesan", cuisine: "Italian" },
  { id: "asian", label: "Asian / Stir-Fry", mood: "stir fry teriyaki noodle", cuisine: "Asian" },
  { id: "soup", label: "Soup & Chili", mood: "soup chili stew" },
];

export const TonightStudioPage: React.FC<Props> = ({
  hash,
  onOpenCook,
  onOpenRecipe,
  onNavigateHash,
}) => {
  const [ingredients, setIngredients] = useState<string[]>([]);
  const [pantryItems, setPantryItems] = useState<PantryItem[]>([]);
  const [expiringPantry, setExpiringPantry] = useState<PantryItem[]>([]);
  const [maxMissing, setMaxMissing] = useState<string>("2");
  const [prioritizeExpiring, setPrioritizeExpiring] = useState(true);
  const [includeStaples, setIncludeStaples] = useState(true);
  const [pantryDrawerOpen, setPantryDrawerOpen] = useState(false);
  const [pantrySearch, setPantrySearch] = useState("");
  const [activeProtein, setActiveProtein] = useState<string>("all");
  const [activeVibe, setActiveVibe] = useState<string>("");
  const [toolsOpen, setToolsOpen] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);
  const similarShelfRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [listedRecipeIds, setListedRecipeIds] = useState<Set<number>>(new Set());
  const [postCookTarget, setPostCookTarget] = useState<{
    recipeId: number;
    title: string;
    servings: number;
  } | null>(null);

  const [queryText, setQueryText] = useState("");
  const [cuisine, setCuisine] = useState("");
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

  const [similarState, setSimilarState] = useState<{
    sourceId: number;
    sourceTitle: string;
    loading: boolean;
    items: SimilarRecipeMatch[];
  } | null>(null);

  const [shelves, setShelves] = useState<DiscoveryShelf[]>([]);
  const [activeShelfId, setActiveShelfId] = useState<string>("weeknight_comfort");
  const [roulettePicks, setRoulettePicks] = useState<RecipeItem[]>([]);
  const [rouletteBusy, setRouletteBusy] = useState(false);

  const [hopperActive, setHopperActive] = useState<MealPlanEntryItem[]>([]);
  const [pickedHopperId, setPickedHopperId] = useState<number | null>(null);
  const activeHopperRecipeIds = useMemo(
    () => new Set(hopperActive.map((e) => e.recipe_id).filter((id): id is number => id != null)),
    [hopperActive]
  );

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

  const cookingPantryItems = useMemo(
    () => pantryItems.filter((it) => it.is_cooking_ingredient !== false),
    [pantryItems]
  );

  const pantryQuickChips = useMemo(() => {
    const seen = new Set<string>();
    const out: Array<{ term: string; label: string; group: "expiring" | "fridge" | "pantry" }> = [];
    const sorted = [...cookingPantryItems].sort((a, b) => {
      const ae = a.expiry_status === "expired" || a.expiry_status === "soon" ? 0 : 1;
      const be = b.expiry_status === "expired" || b.expiry_status === "soon" ? 0 : 1;
      if (ae !== be) return ae - be;
      const al = a.location.toLowerCase() === "fridge" ? 0 : 1;
      const bl = b.location.toLowerCase() === "fridge" ? 0 : 1;
      if (al !== bl) return al - bl;
      return (a.canonical_ingredient || a.item_name).localeCompare(b.canonical_ingredient || b.item_name);
    });
    for (const it of sorted) {
      const term = (it.canonical_ingredient || it.item_name).trim().toLowerCase();
      if (!term || seen.has(term)) continue;
      seen.add(term);
      const isExp = it.expiry_status === "expired" || it.expiry_status === "soon";
      const isFridge = it.location.toLowerCase() === "fridge";
      out.push({
        term,
        label: term,
        group: isExp ? "expiring" : isFridge ? "fridge" : "pantry",
      });
    }
    return out;
  }, [cookingPantryItems]);

  const filteredPantryChips = useMemo(() => {
    const needle = pantrySearch.trim().toLowerCase();
    if (!needle) return pantryQuickChips;
    return pantryQuickChips.filter((c) => c.label.includes(needle));
  }, [pantryQuickChips, pantrySearch]);

  const loadHopper = useCallback(() => {
    chefApi
      .getHopper()
      .then((res) => setHopperActive(res.active || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!toolsOpen) return;
    const onDocDown = (e: MouseEvent) => {
      if (toolsRef.current && !toolsRef.current.contains(e.target as Node)) {
        setToolsOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setToolsOpen(false);
    };
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [toolsOpen]);

  useEffect(() => {
    const currentHash = hash ?? window.location.hash;
    const wantsExp = getHashQueryParam(currentHash, "use_expiring") === "1";
    const rawIngParam = getHashQueryParam(currentHash, "ingredients") || "";
    const paramIngs = Array.from(
      new Set(
        rawIngParam
          .split(",")
          .map((s) => s.trim().toLowerCase())
          .filter(Boolean)
      )
    );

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
      .getDiscovery()
      .then((res) => {
        setShelves(res.shelves || []);
        if (res.shelves?.[0]) setActiveShelfId(res.shelves[0].id);
      })
      .catch(() => {});

    if (paramIngs.length > 0) {
      setIngredients(paramIngs);
      setLoading(true);
      void chefApi
        .matchTonight({
          ingredients: paramIngs,
          use_pantry: true,
          include_staples: true,
          pantry_first: false,
          dinners_only: true,
          include_ai: false,
        })
        .then((res) => {
          setVaultMatches(res.vault_matches);
          if (res.searched_count) setSearchedCount(res.searched_count);
          setNotice(`Matched dinners using ${paramIngs.length} selected pantry item(s).`);
        })
        .catch(() => {})
        .finally(() => setLoading(false));
    } else if (!wantsExp) {
      setLoading(true);
      void chefApi
        .matchTonight({
          ingredients: [],
          use_pantry: true,
          include_staples: true,
          pantry_first: true,
          max_missing: 2,
          prioritize_expiring: true,
          dinners_only: true,
          include_ai: false,
        })
        .then((res) => {
          setVaultMatches(res.vault_matches);
          if (res.searched_count) setSearchedCount(res.searched_count);
        })
        .catch(() => {})
        .finally(() => setLoading(false));
    }

    chefApi
      .listPantry()
      .then((allItems) => {
        setPantryItems(allItems);
        const expItems = allItems.filter(
          (it) =>
            it.is_cooking_ingredient !== false &&
            (it.expiry_status === "soon" || it.expiry_status === "expired")
        );
        setExpiringPantry(expItems);
        if (wantsExp && expItems.length > 0 && paramIngs.length === 0) {
          const picked = Array.from(
            new Set(
              expItems
                .map((it) => (it.canonical_ingredient || it.item_name).trim().toLowerCase())
                .filter(Boolean)
            )
          );
          setIngredients(picked);
          void chefApi
            .matchTonight({
              ingredients: picked,
              use_pantry: true,
              include_staples: true,
              prioritize_expiring: true,
              dinners_only: true,
              include_ai: false,
            })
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

  const handleFindDinner = useCallback(
    async (
      includeAi = false,
      opts?: {
        ingredients?: string[];
        mood?: string;
        cuisine?: string;
        favoriteOnly?: boolean;
        maxMissing?: string;
        shuffle?: boolean;
      }
    ) => {
      const ingList = opts?.ingredients ?? ingredients;
      const moodVal = opts?.mood ?? queryText;
      const cuisineVal = opts?.cuisine ?? cuisine;
      const favVal = opts?.favoriteOnly ?? favoriteOnly;
      const mmVal = opts?.maxMissing ?? maxMissing;
      const doShuffle = Boolean(opts?.shuffle);
      const isPantryFirst = ingList.length === 0 && !moodVal.trim();

      const basePayload = {
        ingredients: ingList,
        mood: moodVal.trim(),
        cuisine: cuisineVal.trim(),
        favorite_only: favVal,
        use_pantry: usePantry,
        include_staples: includeStaples,
        pantry_first: isPantryFirst,
        max_missing: mmVal !== "" ? Number(mmVal) : null,
        prioritize_expiring: prioritizeExpiring,
        include_curated_lists: includeCuratedLists,
        dinners_only: true,
        shuffle: doShuffle,
      };

      setLoading(true);
      setAiError(null);
      setNotice(null);

      if (!includeAi) {
        try {
          const res = await chefApi.matchTonight({ ...basePayload, include_ai: false });
          setVaultMatches(res.vault_matches);
          if (res.searched_count) setSearchedCount(res.searched_count);
          if (doShuffle) {
            setNotice(`Shuffled fresh dinner ideas from ${res.searched_count?.toLocaleString() || "your"} recipes.`);
          }
        } catch (err) {
          setAiError(err instanceof Error ? err.message : "Failed to match dinners");
        } finally {
          setLoading(false);
        }
        return;
      }

      setAiLoading(true);
      const vaultPromise = chefApi
        .matchTonight({ ...basePayload, include_ai: false })
        .then((res) => {
          setVaultMatches(res.vault_matches);
          if (res.searched_count) setSearchedCount(res.searched_count);
        })
        .catch((err) => {
          setAiError(err instanceof Error ? err.message : "Failed to match dinners");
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
    },
    [
      ingredients,
      queryText,
      cuisine,
      favoriteOnly,
      maxMissing,
      usePantry,
      includeStaples,
      prioritizeExpiring,
      includeCuratedLists,
    ]
  );

  const handleSelectProtein = (lane: (typeof PROTEIN_LANES)[number]) => {
    setActiveProtein(lane.id);
    if (lane.id === "all") {
      const nextIngs = ingredients.filter(
        (x) => !PROTEIN_LANES.some((p) => p.ingredient && p.ingredient === x)
      );
      setIngredients(nextIngs);
      void handleFindDinner(false, { ingredients: nextIngs, mood: queryText });
    } else if (lane.id === "vegetarian") {
      const nextIngs = ingredients.filter(
        (x) => !PROTEIN_LANES.some((p) => p.ingredient && p.ingredient === x)
      );
      setIngredients(nextIngs);
      setQueryText("vegetarian");
      void handleFindDinner(false, { ingredients: nextIngs, mood: "vegetarian" });
    } else {
      const stripped = ingredients.filter(
        (x) => !PROTEIN_LANES.some((p) => p.ingredient && p.ingredient === x)
      );
      const nextIngs = [lane.ingredient, ...stripped];
      setIngredients(nextIngs);
      void handleFindDinner(false, { ingredients: nextIngs, maxMissing: maxMissing === "0" ? "2" : maxMissing });
    }
  };

  const handleSelectVibe = (lane: (typeof VIBE_LANES)[number]) => {
    if (activeVibe === lane.id) {
      setActiveVibe("");
      setQueryText("");
      if (lane.cuisine && cuisine === lane.cuisine) setCuisine("");
      void handleFindDinner(false, { mood: "", cuisine: lane.cuisine && cuisine === lane.cuisine ? "" : cuisine });
      return;
    }
    setActiveVibe(lane.id);
    setQueryText(lane.mood);
    const nextCuisine = lane.cuisine || cuisine;
    if (lane.cuisine) setCuisine(lane.cuisine);
    void handleFindDinner(false, { mood: lane.mood, cuisine: nextCuisine });
  };

  const handleFindSimilar = async (recipeId: number, title: string, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setSimilarState({ sourceId: recipeId, sourceTitle: title, loading: true, items: [] });
    window.setTimeout(() => {
      similarShelfRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 50);
    try {
      const res = await chefApi.getSimilarRecipes(recipeId, 8, includeStaples);
      setSimilarState({
        sourceId: recipeId,
        sourceTitle: res.source_title || title,
        loading: false,
        items: res.similar || [],
      });
    } catch (err) {
      setSimilarState(null);
      setAiError(err instanceof Error ? err.message : "Could not load similar recipes");
    }
  };

  const updateRecipeAcrossSections = (updated: RecipeItem) => {
    setVaultMatches((prev) =>
      prev.map((m) => (m.recipe.id === updated.id ? { ...m, recipe: updated } : m))
    );
    setRoulettePicks((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    setSimilarState((prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((it) =>
              it.recipe.id === updated.id ? { ...it, recipe: updated } : it
            ),
          }
        : null
    );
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
    setToolsOpen(false);
    setAiError(null);
    try {
      const res = await chefApi.spinRoulette({
        category: "Dinner",
        cuisine: cuisine.trim(),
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
    setToolsOpen(false);
    setScanningPhoto(true);
    setAiError(null);
    setNotice(null);
    try {
      const res = await chefApi.scanFridgeIngredients(file);
      if (res.ingredients.length === 0) {
        setNotice("No clear ingredients detected in that photo.");
      } else {
        const merged = Array.from(new Set([...ingredients, ...res.ingredients.map((x) => x.toLowerCase())]));
        setIngredients(merged);
        setNotice(`Detected ${res.ingredients.length} ingredients via ${res.model_used}`);
        void handleFindDinner(false, { ingredients: merged });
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
        max_minutes: sug.est_minutes,
        max_calories: sug.est_calories ?? null,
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
      if (entry.recipe_id) {
        setPostCookTarget({
          recipeId: entry.recipe_id,
          title,
          servings: entry.servings || settings.default_servings,
        });
      }
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not mark dinner cooked");
    }
  };

  const handleAddMissingToGroceries = async (
    recipeId: number,
    recipeTitle: string,
    recipeServings: number,
    e: React.MouseEvent
  ) => {
    e.stopPropagation();
    try {
      const res = await chefApi.addRecipeToGroceries(recipeId, recipeServings, {
        missing_only: true,
      });
      setListedRecipeIds((prev) => {
        const next = new Set(prev);
        next.add(recipeId);
        return next;
      });
      const skipped = res.skipped_pantry_count ?? 0;
      setNotice(
        `Added ${res.added_count} missing item(s) for "${recipeTitle}" to Groceries${
          skipped > 0 ? ` (skipped ${skipped} owned)` : ""
        }.`
      );
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not add missing ingredients");
    }
  };

  const handleSaveSettings = async () => {
    setSavingSettings(true);
    try {
      const updated = await chefApi.updateSettings(settings);
      setSettings(updated);
      setNotice("Kitchen profile & always-have staples saved.");
      setSettingsOpen(false);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSavingSettings(false);
    }
  };

  return (
    <div className="space-y-4">
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        onChange={handleFridgePhoto}
        className="hidden"
      />

      {/* Collapsible Kitchen Profile & Always-Have Staples */}
      {settingsOpen && (
        <div className="bg-[#0d1424] border border-orange-500/30 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm font-semibold text-orange-300">
              Kitchen Profile &amp; Always-Have Staples
            </div>
            <div className="flex items-center gap-2">
              <label className="text-xs text-slate-400">Default Servings:</label>
              <input
                type="number"
                min={1}
                max={24}
                value={settings.default_servings}
                onChange={(e) =>
                  setSettings((s) => ({
                    ...s,
                    default_servings: Math.max(1, Number(e.target.value) || 4),
                  }))
                }
                className="w-16 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-sm text-slate-100"
              />
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="p-1 text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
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
              className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
            />
          </div>

          <div className="border-t border-slate-800/80 pt-3">
            <div className="text-xs text-slate-400 mb-1.5">
              Always-Have Staples ({(settings.pantry_staples || []).length} — counted as already on hand)
            </div>
            <div className="flex flex-wrap gap-1.5 mb-2 max-h-28 overflow-y-auto">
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
                placeholder="Add always-have staple (e.g. sesame oil, fish sauce, rice)..."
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

      {/* Compact 2-Row Dinner Cockpit */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-3.5 sm:p-4 space-y-3">
        {/* Row 1: Unified Search / Craving / Cuisine / Actions / Tools */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleFindDinner(false);
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              placeholder="Craving, dish, or ingredient — e.g. creamy chicken pasta, tacos, skillet beef..."
              value={queryText}
              onChange={(e) => {
                setQueryText(e.target.value);
                if (activeVibe) setActiveVibe("");
              }}
              className="w-full pl-9 pr-8 py-2 rounded-xl bg-slate-950/80 border border-slate-800 focus:border-orange-500/60 focus:outline-none text-sm text-slate-100 placeholder-slate-500"
            />
            {queryText && (
              <button
                type="button"
                onClick={() => {
                  setQueryText("");
                  setActiveVibe("");
                  void handleFindDinner(false, { mood: "" });
                }}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-200"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <select
            value={cuisine}
            onChange={(e) => {
              const next = e.target.value;
              setCuisine(next);
              setActiveVibe("");
              void handleFindDinner(false, { cuisine: next });
            }}
            className="px-2.5 py-2 rounded-xl bg-slate-950/80 border border-slate-800 text-xs text-slate-200"
          >
            <option value="">All Cuisines</option>
            {topCuisines.map((c) => (
              <option key={c.value} value={c.value}>
                {c.value}
              </option>
            ))}
          </select>

          <button
            type="submit"
            disabled={loading}
            className="px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition disabled:opacity-60"
          >
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <UtensilsCrossed className="w-3.5 h-3.5" />}
            Find Dinners
          </button>

          <button
            type="button"
            onClick={() => void handleFindDinner(true)}
            disabled={loading || aiLoading}
            className="px-3.5 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition disabled:opacity-60"
          >
            {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
            {aiLoading ? "Pitching..." : "AI Pitch"}
          </button>

          <button
            type="button"
            onClick={() => void handleFindDinner(false, { shuffle: true })}
            disabled={loading}
            className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-orange-200 text-xs font-semibold flex items-center gap-1.5 transition disabled:opacity-60"
            title="Shuffle fresh dinner ideas"
          >
            <Shuffle className="w-3.5 h-3.5 text-orange-400" />
            <span className="hidden sm:inline">Shuffle</span>
          </button>

          <div className="relative" ref={toolsRef}>
            <button
              type="button"
              onClick={() => setToolsOpen((v) => !v)}
              aria-expanded={toolsOpen}
              className="px-2.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-300 flex items-center gap-1 transition"
            >
              <Wrench className="w-3.5 h-3.5 text-slate-400" />
              <span>Tools</span>
              <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
            </button>

            {toolsOpen && (
              <div className="absolute right-0 mt-1.5 w-64 z-30 rounded-xl border border-slate-700 bg-[#0b1220] shadow-2xl p-1.5 space-y-1 text-xs">
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={scanningPhoto}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-orange-200 hover:bg-slate-800/80 disabled:opacity-50"
                >
                  {scanningPhoto ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin text-orange-400" />
                  ) : (
                    <Camera className="w-3.5 h-3.5 text-orange-400" />
                  )}
                  Scan Fridge Photo (Vision)
                </button>
                <button
                  type="button"
                  onClick={() => void handleSpinRoulette()}
                  disabled={rouletteBusy}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-amber-200 hover:bg-slate-800/80 disabled:opacity-50"
                >
                  <Dices className="w-3.5 h-3.5 text-amber-400" />
                  Spin Dinner Roulette (3 picks)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const nextFav = !favoriteOnly;
                    setFavoriteOnly(nextFav);
                    setToolsOpen(false);
                    void handleFindDinner(false, { favoriteOnly: nextFav });
                  }}
                  className="w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80"
                >
                  <span className="inline-flex items-center gap-2">
                    <Heart
                      className={`w-3.5 h-3.5 ${
                        favoriteOnly ? "fill-rose-400 text-rose-400" : "text-slate-400"
                      }`}
                    />
                    Favorites Only
                  </span>
                  {favoriteOnly && <Check className="w-3.5 h-3.5 text-rose-400" />}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSettingsOpen((v) => !v);
                    setToolsOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80"
                >
                  <Settings2 className="w-3.5 h-3.5 text-slate-400" />
                  Kitchen Profile &amp; Staples ({(settings.pantry_staples || []).length})
                </button>

                <div className="border-t border-slate-800 my-1 pt-1.5 px-2.5 space-y-1.5 text-[11px] text-slate-300">
                  <label className="flex items-center justify-between gap-2 cursor-pointer py-0.5">
                    <span>Fridge &amp; Pantry ({cookingPantryItems.length})</span>
                    <input
                      type="checkbox"
                      checked={usePantry}
                      onChange={(e) => setUsePantry(e.target.checked)}
                      className="rounded border-slate-600 bg-slate-900 text-emerald-500"
                    />
                  </label>
                  <label className="flex items-center justify-between gap-2 cursor-pointer py-0.5">
                    <span>Always-Have Staples ({(settings.pantry_staples || []).length})</span>
                    <input
                      type="checkbox"
                      checked={includeStaples}
                      onChange={(e) => setIncludeStaples(e.target.checked)}
                      className="rounded border-slate-600 bg-slate-900 text-orange-500"
                    />
                  </label>
                  <label className="flex items-center justify-between gap-2 cursor-pointer py-0.5">
                    <span>Include Curated Lists</span>
                    <input
                      type="checkbox"
                      checked={includeCuratedLists}
                      onChange={(e) => setIncludeCuratedLists(e.target.checked)}
                      className="rounded border-slate-600 bg-slate-900 text-orange-500"
                    />
                  </label>
                </div>
              </div>
            )}
          </div>
        </form>

        {/* Active ingredient filter chips (only shown when selected) */}
        {ingredients.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">Using:</span>
            {ingredients.map((ing) => (
              <span
                key={ing}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-orange-500/15 border border-orange-500/35 text-orange-200 font-medium"
              >
                {ing}
                <button
                  type="button"
                  onClick={() => {
                    const next = ingredients.filter((x) => x !== ing);
                    setIngredients(next);
                    if (PROTEIN_LANES.some((p) => p.ingredient === ing)) setActiveProtein("all");
                    void handleFindDinner(false, { ingredients: next });
                  }}
                  className="hover:text-white"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
            <button
              type="button"
              onClick={() => {
                setIngredients([]);
                setActiveProtein("all");
                void handleFindDinner(false, { ingredients: [] });
              }}
              className="text-slate-400 hover:text-slate-200 underline ml-1"
            >
              Clear
            </button>
          </div>
        )}

        {/* Row 2: 1-Tap Protein + Vibe + Compact Pantry Controls */}
        <div className="space-y-2 pt-0.5">
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500 font-medium mr-0.5">Main:</span>
            {PROTEIN_LANES.map((lane) => {
              const active = activeProtein === lane.id;
              return (
                <button
                  key={lane.id}
                  type="button"
                  onClick={() => handleSelectProtein(lane)}
                  className={`px-2.5 py-1 rounded-full border font-semibold transition ${
                    active
                      ? "bg-orange-500/20 border-orange-400 text-orange-100"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                  }`}
                >
                  {lane.label}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-slate-500 font-medium mr-0.5">Vibe:</span>
              {VIBE_LANES.map((lane) => {
                const active = activeVibe === lane.id;
                return (
                  <button
                    key={lane.id}
                    type="button"
                    onClick={() => handleSelectVibe(lane)}
                    className={`px-2.5 py-1 rounded-full border font-medium transition ${
                      active
                        ? "bg-amber-500/20 border-amber-400/70 text-amber-100"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                    }`}
                  >
                    {lane.label}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-slate-500">Pantry:</span>
              {[
                { val: "2", label: "≤ 2 missing" },
                { val: "0", label: "Ready Now" },
                { val: "", label: "Any" },
              ].map((opt) => (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => {
                    setMaxMissing(opt.val);
                    void handleFindDinner(false, { maxMissing: opt.val });
                  }}
                  className={`px-2 py-1 rounded-full border font-semibold transition ${
                    maxMissing === opt.val
                      ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
              <button
                type="button"
                onClick={() => setPantryDrawerOpen((v) => !v)}
                className={`px-2.5 py-1 rounded-full border font-semibold inline-flex items-center gap-1 transition ${
                  pantryDrawerOpen
                    ? "bg-slate-700 border-slate-500 text-slate-100"
                    : "bg-slate-900 border-slate-700 text-emerald-300 hover:border-emerald-500/45"
                }`}
              >
                Pick From Pantry ({pantryQuickChips.length})
                <ChevronDown
                  className={`w-3 h-3 transition-transform ${pantryDrawerOpen ? "rotate-180" : ""}`}
                />
              </button>
            </div>
          </div>
        </div>

        {/* Collapsible Pantry Picker Drawer (tucked away by default) */}
        {pantryDrawerOpen && (
          <div className="border-t border-slate-800 pt-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <input
                type="text"
                value={pantrySearch}
                onChange={(e) => setPantrySearch(e.target.value)}
                placeholder="Filter fridge & pantry items..."
                className="w-full sm:w-64 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100"
              />
              {expiringPantry.length > 0 && (
                <label className="inline-flex items-center gap-1.5 text-[11px] text-amber-300 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={prioritizeExpiring}
                    onChange={(e) => setPrioritizeExpiring(e.target.checked)}
                    className="rounded border-amber-500/50 bg-slate-900 text-amber-500"
                  />
                  <span>Prioritize Expiring ({expiringPantry.length})</span>
                </label>
              )}
            </div>
            {filteredPantryChips.length > 0 ? (
              <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto pr-1">
                {filteredPantryChips.map((chip) => {
                  const active = ingredients.includes(chip.term);
                  const cls = active
                    ? "bg-orange-500/25 border-orange-400 text-orange-100 font-semibold"
                    : chip.group === "expiring"
                    ? "bg-amber-500/10 border-amber-500/40 text-amber-200 hover:bg-amber-500/20"
                    : chip.group === "fridge"
                    ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200 hover:bg-emerald-500/20"
                    : "bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-600";
                  return (
                    <button
                      key={chip.term}
                      type="button"
                      onClick={() => {
                        const next = active
                          ? ingredients.filter((x) => x !== chip.term)
                          : [...ingredients, chip.term];
                        if (active) removeChip(chip.term);
                        else addChip(chip.term);
                        void handleFindDinner(false, { ingredients: next });
                      }}
                      className={`px-2 py-0.5 rounded-md text-[11px] border transition ${cls}`}
                    >
                      {active ? `✓ ${chip.label}` : `+ ${chip.label}`}
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="text-xs text-slate-500">No matching pantry items.</div>
            )}
          </div>
        )}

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

      {/* In Your Hopper Shelf (compact, only when stocked) */}
      {hopperActive.length > 0 && (
        <div className="bg-[#0d1424] border border-orange-500/25 rounded-2xl p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Inbox className="w-4 h-4 text-orange-400" />
              <span className="text-sm font-bold text-slate-100">
                In Your Hopper ({hopperActive.length})
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handlePickRandomFromHopper}
                className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-[11px] font-semibold flex items-center gap-1"
              >
                <Dices className="w-3.5 h-3.5" />
                Pick One
              </button>
              <button
                type="button"
                onClick={() => onNavigateHash("#/chef/plan")}
                className="text-xs text-orange-300 hover:text-orange-200 font-medium"
              >
                Manage →
              </button>
            </div>
          </div>

          <div className="flex gap-2.5 overflow-x-auto pb-1">
            {hopperActive.map((entry) => {
              const title = entry.recipe?.title || entry.custom_title || "Dinner";
              const isPicked = pickedHopperId === entry.id;
              return (
                <div
                  key={entry.id}
                  className={`min-w-[220px] max-w-[245px] shrink-0 rounded-xl p-2.5 flex flex-col justify-between gap-2 border transition ${
                    isPicked
                      ? "bg-amber-500/10 border-amber-400"
                      : entry.use_first
                      ? "bg-slate-900/80 border-amber-500/45"
                      : "bg-slate-900/80 border-slate-800"
                  }`}
                >
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-1">
                      {isPicked ? (
                        <span className="px-1.5 py-0.5 rounded bg-amber-400 text-slate-950 text-[10px] font-extrabold uppercase">
                          Tonight&apos;s Pick
                        </span>
                      ) : entry.use_first ? (
                        <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-amber-300">
                          <Flame className="w-3 h-3" /> Use First
                        </span>
                      ) : (
                        <span className="text-[10px] uppercase tracking-wider text-slate-500">Hopper</span>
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
                        className="text-left text-xs font-bold text-slate-100 hover:text-orange-300 line-clamp-1"
                      >
                        {title}
                      </button>
                    ) : (
                      <div className="text-xs font-bold text-slate-100 line-clamp-1">{title}</div>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {entry.recipe_id && (
                      <button
                        type="button"
                        onClick={() => onOpenCook(entry.recipe_id!)}
                        className="flex-1 py-1 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-[11px]"
                      >
                        Cook
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => handleMarkHopperCooked(entry)}
                      className="px-2 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-[11px] font-semibold"
                    >
                      Done
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Compact Expiring Soon Strip */}
      {expiringPantry.length > 0 && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/25 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-amber-400 shrink-0" />
            <span className="font-bold text-amber-200">Expiring soon:</span>
            {expiringPantry.slice(0, 6).map((it) => {
              const term = (it.canonical_ingredient || it.item_name).trim().toLowerCase();
              const active = ingredients.includes(term);
              return (
                <button
                  key={it.id}
                  type="button"
                  onClick={() => {
                    const next = active
                      ? ingredients.filter((x) => x !== term)
                      : Array.from(new Set([...ingredients, term]));
                    setIngredients(next);
                    void handleFindDinner(false, { ingredients: next });
                  }}
                  className={`px-2 py-0.5 rounded-full border text-[11px] transition ${
                    active
                      ? "bg-amber-400 border-amber-300 text-slate-950 font-bold"
                      : "bg-slate-950/60 border-amber-500/35 text-amber-100 hover:bg-amber-500/20"
                  }`}
                >
                  {it.item_name}
                </button>
              );
            })}
          </div>
          <button
            type="button"
            onClick={() => {
              const picked = Array.from(
                new Set(
                  expiringPantry
                    .map((it) => (it.canonical_ingredient || it.item_name).trim().toLowerCase())
                    .filter(Boolean)
                )
              );
              setIngredients(picked);
              void handleFindDinner(false, { ingredients: picked });
            }}
            className="px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-[11px] font-bold shrink-0"
          >
            Use All Expiring
          </button>
        </div>
      )}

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
                className="h-40 rounded-2xl bg-[#0d1424] border border-orange-500/20 animate-pulse p-4"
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

      {/* Dismissible More Like / Similar Recipes Shelf */}
      {similarState && (
        <div
          ref={similarShelfRef}
          className="bg-[#0d1424] border border-amber-500/35 rounded-2xl p-4 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm sm:text-base font-semibold text-amber-200 flex items-center gap-2">
              <Layers className="w-4 h-4 text-amber-400" />
              More Like: <span className="text-slate-100">{similarState.sourceTitle}</span>
            </h2>
            <button
              type="button"
              onClick={() => setSimilarState(null)}
              className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 inline-flex items-center gap-1"
            >
              <X className="w-3.5 h-3.5" /> Dismiss
            </button>
          </div>

          {similarState.loading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
              {[0, 1, 2, 3].map((idx) => (
                <div
                  key={idx}
                  className="h-44 rounded-xl bg-slate-900/60 border border-slate-800 animate-pulse"
                />
              ))}
            </div>
          ) : similarState.items.length === 0 ? (
            <div className="text-xs text-slate-400">
              No close matches found for this recipe yet.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
              {similarState.items.map((sim) => {
                const { recipe, reason, match_pct, missing_count } = sim;
                const isListed = listedRecipeIds.has(recipe.id);
                return (
                  <div
                    key={recipe.id}
                    onClick={() => onOpenRecipe(recipe.id)}
                    className="bg-slate-950/70 border border-slate-800 hover:border-amber-400/55 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
                  >
                    <div>
                      <RecipeVisualHeader
                        recipe={recipe}
                        heightClass="h-28"
                        badgeText={
                          missing_count === 0
                            ? "Ready Now ✓"
                            : `${match_pct}% · Need ${missing_count}`
                        }
                        onToggleFavorite={handleToggleFavorite}
                        onGeneratePhoto={handleGeneratePhoto}
                        generatingPhoto={generatingPhotoId === recipe.id}
                      />
                      <div className="p-3 space-y-1">
                        <div className="font-bold text-sm text-slate-100 group-hover:text-amber-300 leading-snug line-clamp-2">
                          {recipe.title}
                        </div>
                        <div className="text-[11px] text-amber-200/85 line-clamp-2">{reason}</div>
                      </div>
                    </div>
                    <div className="px-3 pb-3 flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenCook(recipe.id);
                        }}
                        className="flex-1 min-w-[70px] py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-[11px]"
                      >
                        Cook Now
                      </button>
                      {missing_count > 0 && (
                        <button
                          type="button"
                          onClick={(e) =>
                            void handleAddMissingToGroceries(recipe.id, recipe.title, recipe.servings, e)
                          }
                          disabled={isListed}
                          className={`px-2 py-1.5 rounded-lg border text-[11px] font-semibold flex items-center gap-1 ${
                            isListed
                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                              : "bg-amber-500/15 hover:bg-amber-500/25 border-amber-500/35 text-amber-200"
                          }`}
                        >
                          {isListed ? <Check className="w-3 h-3" /> : <ShoppingCart className="w-3 h-3" />}
                          {isListed ? "Listed" : `+${missing_count}`}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={(e) => void handleFindSimilar(recipe.id, recipe.title, e)}
                        className="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px] font-medium flex items-center gap-1"
                        title="Find more like this"
                      >
                        <Layers className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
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
                      {r.cuisine && <span className="text-amber-300/90">{r.cuisine}</span>}
                      {r.source_domain && <span>{r.source_domain}</span>}
                    </div>
                  </div>
                </div>
                <div className="px-4 pb-4 flex items-center gap-1.5">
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
                    onClick={(e) => void handleFindSimilar(r.id, r.title, e)}
                    className="px-2.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium flex items-center gap-1"
                    title="Find similar recipes"
                  >
                    <Layers className="w-3.5 h-3.5" />
                    Similar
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
                  >
                    {activeHopperRecipeIds.has(r.id) ? (
                      <Check className="w-3.5 h-3.5" />
                    ) : (
                      <Plus className="w-3.5 h-3.5" />
                    )}
                    {activeHopperRecipeIds.has(r.id) ? "In Hopper" : "Hopper"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Vault Dinner Matches */}
      <div className="space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <UtensilsCrossed className="w-4 h-4 text-amber-400" />
              {ingredients.length > 0 || queryText.trim()
                ? "Dinner Matches"
                : "Tonight's Dinner Ideas"}
            </h2>
            {searchedCount > 0 && (
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-300">
                {searchedCount.toLocaleString()} indexed
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/vault")}
            className="text-xs text-orange-300 hover:text-orange-200"
          >
            Browse Vault →
          </button>
        </div>

        {loading && vaultMatches.length === 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            {[0, 1, 2, 3].map((idx) => (
              <div
                key={idx}
                className="h-56 rounded-2xl bg-[#0d1424] border border-slate-800 animate-pulse"
              />
            ))}
          </div>
        ) : vaultMatches.length === 0 ? (
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center text-sm text-slate-400 space-y-2">
            <div>No dinners matched those filters right now.</div>
            <div className="flex flex-wrap justify-center gap-2 pt-1">
              {maxMissing !== "" && (
                <button
                  type="button"
                  onClick={() => {
                    setMaxMissing("");
                    void handleFindDinner(false, { maxMissing: "" });
                  }}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 font-semibold"
                >
                  Show Any Missing Count
                </button>
              )}
              <button
                type="button"
                onClick={() => void handleFindDinner(true)}
                className="px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-xs text-slate-950 font-bold"
              >
                Ask AI Chef to Pitch
              </button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            {vaultMatches.map(
              ({
                recipe,
                match_pct,
                matched_ingredients,
                pantry_matched,
                staple_matched,
                expiring_matched,
                missing_ingredients,
                missing_count,
              }) => {
                const mCount = missing_count ?? missing_ingredients.length;
                const isListed = listedRecipeIds.has(recipe.id);
                const showMatchBadge = ingredients.length > 0 || usePantry || includeStaples;
                return (
                  <div
                    key={recipe.id}
                    onClick={() => onOpenRecipe(recipe.id)}
                    className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/40 rounded-2xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
                  >
                    <div>
                      <RecipeVisualHeader
                        recipe={recipe}
                        heightClass="h-32"
                        badgeText={
                          showMatchBadge
                            ? mCount === 0
                              ? "Ready Now ✓"
                              : `${match_pct}% · Need ${mCount}`
                            : undefined
                        }
                        onToggleFavorite={handleToggleFavorite}
                        onGeneratePhoto={handleGeneratePhoto}
                        generatingPhoto={generatingPhotoId === recipe.id}
                      />
                      <div className="p-4 space-y-1.5">
                        <div className="font-bold text-sm text-slate-100 group-hover:text-orange-300 leading-snug line-clamp-2">
                          {recipe.title}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                          {recipe.cuisine && (
                            <span className="text-orange-300/90">{recipe.cuisine}</span>
                          )}
                          {recipe.source_domain && (
                            <span className="truncate max-w-[140px]">{recipe.source_domain}</span>
                          )}
                        </div>
                        {expiring_matched && expiring_matched.length > 0 && (
                          <div className="text-[11px] text-amber-300 font-semibold">
                            Uses expiring: {expiring_matched.slice(0, 3).join(", ")}
                          </div>
                        )}
                        {matched_ingredients.length > 0 && (
                          <div className="text-[11px] text-emerald-300/90 line-clamp-1">
                            Uses: {matched_ingredients.slice(0, 4).join(", ")}
                          </div>
                        )}
                        {pantry_matched && pantry_matched.length > 0 && (
                          <div className="text-[11px] text-emerald-200/80 line-clamp-1">
                            Pantry: {pantry_matched.slice(0, 3).join(", ")}
                            {pantry_matched.length > 3 ? ` +${pantry_matched.length - 3}` : ""}
                          </div>
                        )}
                        {staple_matched && staple_matched.length > 0 && (
                          <div className="text-[11px] text-slate-500">
                            Staples: {staple_matched.length}
                          </div>
                        )}
                        {showMatchBadge &&
                          (mCount > 0 ? (
                            <div className="text-[11px] text-amber-300/90 line-clamp-2">
                              Need {mCount}: {missing_ingredients.slice(0, 4).join(", ")}
                              {missing_ingredients.length > 4
                                ? ` +${missing_ingredients.length - 4}`
                                : ""}
                            </div>
                          ) : (
                            <div className="text-[11px] text-emerald-400 font-medium">
                              All ingredients covered ✓
                            </div>
                          ))}
                      </div>
                    </div>

                    <div className="px-4 pb-4 flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenCook(recipe.id);
                        }}
                        className="flex-1 min-w-[76px] py-1.5 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs transition"
                      >
                        Cook Now
                      </button>
                      <button
                        type="button"
                        onClick={(e) => void handleFindSimilar(recipe.id, recipe.title, e)}
                        className="px-2 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px] font-medium flex items-center gap-1 transition"
                        title="Find similar recipes"
                      >
                        <Layers className="w-3 h-3" />
                        Similar
                      </button>
                      {mCount > 0 && (
                        <button
                          type="button"
                          onClick={(e) =>
                            void handleAddMissingToGroceries(
                              recipe.id,
                              recipe.title,
                              recipe.servings,
                              e
                            )
                          }
                          disabled={isListed}
                          className={`px-2 py-1.5 rounded-xl border text-[11px] font-semibold flex items-center gap-1 transition ${
                            isListed
                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                              : "bg-amber-500/15 hover:bg-amber-500/25 border-amber-500/35 text-amber-200"
                          }`}
                          title="Add only missing ingredients to Grocery List"
                        >
                          {isListed ? (
                            <Check className="w-3 h-3" />
                          ) : (
                            <ShoppingCart className="w-3 h-3" />
                          )}
                          {isListed ? "Listed" : `+${mCount}`}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleAddToHopper(recipe.id, recipe.title, recipe.servings);
                        }}
                        disabled={activeHopperRecipeIds.has(recipe.id)}
                        className={`px-2 py-1.5 rounded-xl border text-[11px] font-semibold flex items-center gap-1 transition ${
                          activeHopperRecipeIds.has(recipe.id)
                            ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                            : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                        }`}
                        title={
                          activeHopperRecipeIds.has(recipe.id)
                            ? "Already in Dinner Hopper"
                            : "Add to Dinner Hopper"
                        }
                      >
                        {activeHopperRecipeIds.has(recipe.id) ? (
                          <Check className="w-3 h-3" />
                        ) : (
                          <Plus className="w-3 h-3" />
                        )}
                      </button>
                    </div>
                  </div>
                );
              }
            )}
          </div>
        )}
      </div>

      {/* Discovery Shelves */}
      {shelves.length > 0 &&
        (() => {
          const activeShelf = shelves.find((s) => s.id === activeShelfId) || shelves[0];
          return (
            <div className="space-y-3 border-t border-slate-800 pt-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                  <Compass className="w-4 h-4 text-orange-400" />
                  Discover Dinners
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
                          {r.cuisine && <span className="text-orange-300/90">{r.cuisine}</span>}
                          {r.source_domain && <span>{r.source_domain}</span>}
                        </div>
                      </div>
                    </div>
                    <div className="px-3.5 pb-3.5 flex items-center gap-1.5">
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
                        onClick={(e) => void handleFindSimilar(r.id, r.title, e)}
                        className="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium flex items-center gap-1"
                        title="Find similar recipes"
                      >
                        <Layers className="w-3.5 h-3.5" />
                        Similar
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleAddToHopper(r.id, r.title, r.servings);
                        }}
                        disabled={activeHopperRecipeIds.has(r.id)}
                        className={`px-2 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1 transition ${
                          activeHopperRecipeIds.has(r.id)
                            ? "bg-emerald-500/15 border border-emerald-500/35 text-emerald-200"
                            : "bg-slate-800 hover:bg-slate-700 text-slate-300"
                        }`}
                        title={
                          activeHopperRecipeIds.has(r.id)
                            ? "Already in Dinner Hopper"
                            : "Add to Dinner Hopper"
                        }
                      >
                        {activeHopperRecipeIds.has(r.id) ? (
                          <Check className="w-3.5 h-3.5" />
                        ) : (
                          <Plus className="w-3.5 h-3.5" />
                        )}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          );
        })()}

      <PostCookPantryModal
        open={Boolean(postCookTarget)}
        recipeId={postCookTarget?.recipeId ?? null}
        recipeTitle={postCookTarget?.title ?? ""}
        servings={postCookTarget?.servings}
        onClose={() => setPostCookTarget(null)}
        onCompleted={(summary) => {
          setNotice(summary);
          chefApi.listPantry().then(setPantryItems).catch(() => {});
        }}
      />
    </div>
  );
};
