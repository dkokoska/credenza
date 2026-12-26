import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  Camera,
  Check,
  Clock,
  Database,
  Flame,
  FolderPlus,
  GraduationCap,
  Heart,
  Layers,
  Link2,
  Loader2,
  Minus,
  Play,
  Plus,
  Search,
  ShoppingCart,
  Sparkles,
  Star,
  Trash2,
  Video,
  Wand2,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import { CuratedListsPanel } from "../../../core/components/CuratedListsPanel";
import type { CuratedListItem } from "../../../core/curatedListsApi";
import { GuideDrawerModal } from "../components/GuideDrawerModal";
import {
  getHashQueryParam,
  setHashQueryParam,
  useBackClose,
} from "../../../core/navigation";
import { RecipeVisualHeader } from "../components/RecipeVisualHeader";
import type {
  ChefEnrichResult,
  ChefGuideItem,
  ChefLibraryStats,
  ChefPhotoBatchStatus,
  CollectionItem,
  PolishRecipeDraft,
  RecipeDraft,
  RecipeItem,
  RecipePantryCheckResponse,
  SimilarRecipeMatch,
} from "../types";
import {
  buildYouTubeEmbedUrl,
  extractYouTubeVideoId,
  formatDurationCompact,
  formatKitchenAmount,
  formatVideoTimestamp,
  matchGuidesInText,
  scaleIngredientAmount,
} from "../utils";

interface Props {
  hash?: string;
  initialRecipeId?: number | null;
  onClearInitialRecipe?: () => void;
  onOpenCook: (recipeId: number) => void;
  onNavigateHash: (hash: string) => void;
}

const CATEGORIES = ["all", "Dinner", "Lunch", "Breakfast", "Side", "Sauce", "Dessert"];
const VAULT_PAGE_STEP = 48;

export const RecipeVaultPage: React.FC<Props> = ({
  hash,
  initialRecipeId,
  onClearInitialRecipe,
  onOpenCook,
  onNavigateHash,
}) => {
  const [recipes, setRecipes] = useState<RecipeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);

  const [scope, setScope] = useState<"all" | "cookbook" | "library" | "lists">("all");
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [category, setCategory] = useState("all");
  const [cuisine, setCuisine] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [favoriteOnly, setFavoriteOnly] = useState(false);
  const [pantryReady, setPantryReady] = useState(false);
  const [maxMissing, setMaxMissing] = useState<string>("2");

  // Stats, Enrichment, FLUX Batch & Collections
  const [libraryStats, setLibraryStats] = useState<ChefLibraryStats | null>(null);
  const [healthOpen, setHealthOpen] = useState(false);
  const [enrichBusy, setEnrichBusy] = useState(false);
  const [dedupeCheck, setDedupeCheck] = useState(false);
  const [enrichRes, setEnrichRes] = useState<ChefEnrichResult | null>(null);
  const [photoStatus, setPhotoStatus] = useState<ChefPhotoBatchStatus | null>(null);
  const [photoTier, setPhotoTier] = useState("priority");
  const [photoBatchLimit, setPhotoBatchLimit] = useState<number>(24);
  const [photoGpuBatch, setPhotoGpuBatch] = useState<number>(2);
  const photoDefaultsHydratedRef = useRef(false);
  const [collections, setCollections] = useState<CollectionItem[]>([]);
  const [activeCollectionId, setActiveCollectionId] = useState<number | null>(null);
  const [newCollectionName, setNewCollectionName] = useState("");
  const [addingCollection, setAddingCollection] = useState(false);

  // Detail modal
  const [activeRecipe, setActiveRecipe] = useState<RecipeItem | null>(null);
  const [pantryCheck, setPantryCheck] = useState<RecipePantryCheckResponse | null>(null);
  const [similarRecipes, setSimilarRecipes] = useState<SimilarRecipeMatch[]>([]);
  const [similarLoading, setSimilarLoading] = useState(false);
  const similarSectionRef = useRef<HTMLDivElement | null>(null);
  const scrollToSimilarPendingRef = useRef(false);
  const [recipeCollectionIds, setRecipeCollectionIds] = useState<number[]>([]);
  const [detailServings, setDetailServings] = useState(4);
  const [remixPrompt, setRemixPrompt] = useState("");
  const [remixDraft, setRemixDraft] = useState<RecipeDraft | null>(null);
  const [polishDraft, setPolishDraft] = useState<PolishRecipeDraft | null>(null);
  const [generatingPhotoId, setGeneratingPhotoId] = useState<number | null>(null);
  const [busyDetail, setBusyDetail] = useState<string | null>(null);
  const [detailNotice, setDetailNotice] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [hopperRecipeIds, setHopperRecipeIds] = useState<Set<number>>(new Set());

  // Kitchen School integration (video attach/playback + technique chips)
  const [schoolGuides, setSchoolGuides] = useState<ChefGuideItem[]>([]);
  const [activeGuide, setActiveGuide] = useState<ChefGuideItem | null>(null);
  const [showRecipeVideo, setShowRecipeVideo] = useState(false);
  const [videoStartSec, setVideoStartSec] = useState<number | null>(null);
  const [showAttachVideo, setShowAttachVideo] = useState(false);
  const [attachVideoInput, setAttachVideoInput] = useState("");

  // Cook log form
  const [logRating, setLogRating] = useState(5);
  const [logNotes, setLogNotes] = useState("");
  const [logTweaks, setLogTweaks] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQ(q.trim()), 200);
    return () => clearTimeout(timer);
  }, [q]);

  const loadMeta = useCallback(async () => {
    try {
      const [stats, colls, pStat, guidesList, hopperRes] = await Promise.all([
        chefApi.getLibraryStats(),
        chefApi.listCollections(),
        chefApi.getPhotoBatchStatus().catch(() => null),
        chefApi.listSchoolGuides().catch(() => []),
        chefApi.getHopper().catch(() => null),
      ]);
      setLibraryStats(stats);
      setCollections(colls);
      setSchoolGuides(guidesList);
      if (hopperRes) {
        setHopperRecipeIds(
          new Set(hopperRes.active.map((e) => e.recipe_id).filter((id): id is number => id != null))
        );
      }
      if (pStat) {
        setPhotoStatus(pStat);
        if (!photoDefaultsHydratedRef.current) {
          if (typeof pStat.scheduled_batch_size === "number" && pStat.scheduled_batch_size > 0) {
            setPhotoBatchLimit(pStat.scheduled_batch_size);
          }
          if (typeof pStat.gpu_batch_size === "number" && pStat.gpu_batch_size >= 1) {
            setPhotoGpuBatch(pStat.gpu_batch_size);
          }
          photoDefaultsHydratedRef.current = true;
        }
      }
    } catch {
      // ignore initial metadata errors
    }
  }, []);

  useEffect(() => {
    loadMeta();
  }, [loadMeta]);

  const buildFilterParams = useCallback(
    (offsetVal: number) => {
      const isEditorialTier = sourceFilter === "__editorial__";
      return {
        q: debouncedQ,
        scope: activeCollectionId ? "all" : scope,
        collection_id: activeCollectionId,
        category,
        cuisine: cuisine === "all" ? "" : cuisine,
        quality_tier: isEditorialTier ? "editorial" : "all",
        source_domain: !isEditorialTier && sourceFilter !== "all" ? sourceFilter : "",
        favorite_only: favoriteOnly,
        pantry_ready: pantryReady,
        max_missing: pantryReady ? Number(maxMissing) : null,
        limit: VAULT_PAGE_STEP,
        offset: offsetVal,
      };
    },
    [
      debouncedQ,
      activeCollectionId,
      scope,
      category,
      cuisine,
      sourceFilter,
      favoriteOnly,
      pantryReady,
      maxMissing,
    ]
  );

  const loadRecipes = useCallback(async () => {
    if (scope === "lists" && activeCollectionId === null) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const list = await chefApi.listRecipes(buildFilterParams(0));
      setRecipes(list);
      setHasMore(list.length >= VAULT_PAGE_STEP);
    } finally {
      setLoading(false);
    }
  }, [buildFilterParams, scope, activeCollectionId]);

  const handleLoadMore = async () => {
    setLoadingMore(true);
    try {
      const more = await chefApi.listRecipes(buildFilterParams(recipes.length));
      setRecipes((prev) => [...prev, ...more]);
      setHasMore(more.length >= VAULT_PAGE_STEP);
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    loadRecipes();
  }, [loadRecipes]);

  useEffect(() => {
    if (!photoStatus?.running) return;
    const id = setInterval(async () => {
      try {
        const next = await chefApi.getPhotoBatchStatus();
        setPhotoStatus(next);
        if (!next.running) {
          loadMeta();
          loadRecipes();
        }
      } catch {
        // ignore transient poll error
      }
    }, 2000);
    return () => clearInterval(id);
  }, [photoStatus?.running, loadMeta, loadRecipes]);

  const openedFromListRef = useRef(false);

  const openDetail = useCallback(async (id: number) => {
    setDetailNotice(null);
    setDetailError(null);
    setRemixDraft(null);
    setPolishDraft(null);
    setPantryCheck(null);
    setSimilarRecipes([]);
    setSimilarLoading(true);
    setVideoStartSec(null);
    setShowAttachVideo(false);
    const [full, cIds, pCheck] = await Promise.all([
      chefApi.getRecipe(id),
      chefApi.getRecipeCollections(id).catch(() => ({ collection_ids: [] })),
      chefApi.getRecipePantryCheck(id).catch(() => null),
    ]);
    setActiveRecipe(full);
    setPantryCheck(pCheck);
    setRecipeCollectionIds(cIds.collection_ids || []);
    setDetailServings(full.servings || 4);
    const hasVid = Boolean(extractYouTubeVideoId(full.video_url || full.source_url));
    setShowRecipeVideo(hasVid);
    setAttachVideoInput(full.video_url || "");
    chefApi
      .getSimilarRecipes(id, 6)
      .then((res) => {
        setSimilarRecipes(res.similar || []);
      })
      .catch(() => {
        setSimilarRecipes([]);
      })
      .finally(() => {
        setSimilarLoading(false);
        if (scrollToSimilarPendingRef.current) {
          scrollToSimilarPendingRef.current = false;
          window.setTimeout(() => {
            similarSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
          }, 60);
        }
      });
  }, []);

  const urlRecipeId = useMemo(() => {
    const raw = getHashQueryParam(hash ?? window.location.hash, "recipe");
    if (!raw) return null;
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  }, [hash]);

  useEffect(() => {
    if (urlRecipeId) {
      if (activeRecipe?.id !== urlRecipeId) {
        void openDetail(urlRecipeId);
      }
    } else if (activeRecipe !== null) {
      openedFromListRef.current = false;
      setActiveRecipe(null);
    }
  }, [urlRecipeId, activeRecipe?.id, openDetail]);

  const handleSaveRecipeVideo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeRecipe) return;
    setBusyDetail("video");
    setDetailError(null);
    setDetailNotice(null);
    try {
      const updated = await chefApi.updateRecipe(activeRecipe.id, {
        video_url: attachVideoInput.trim(),
      });
      setActiveRecipe(updated);
      setRecipes((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      const hasVid = Boolean(extractYouTubeVideoId(updated.video_url || updated.source_url));
      setShowRecipeVideo(hasVid);
      setShowAttachVideo(false);
      setDetailNotice(hasVid ? "YouTube video attached to recipe." : "Recipe video removed.");
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Invalid YouTube video URL");
    } finally {
      setBusyDetail(null);
    }
  };

  useEffect(() => {
    if (initialRecipeId) {
      openedFromListRef.current = false;
      onNavigateHash(setHashQueryParam("#/chef/vault", { recipe: String(initialRecipeId) }));
      onClearInitialRecipe?.();
    }
  }, [initialRecipeId, onNavigateHash, onClearInitialRecipe]);

  const closeRecipeModal = useCallback(() => {
    if (urlRecipeId) {
      if (openedFromListRef.current) {
        openedFromListRef.current = false;
        window.history.back();
      } else {
        onNavigateHash("#/chef/vault");
      }
    } else {
      setActiveRecipe(null);
    }
  }, [urlRecipeId, onNavigateHash]);

  useBackClose(Boolean(activeGuide), () => setActiveGuide(null), "chef-vault-guide");

  const handleEnrichLibrary = async () => {
    setEnrichBusy(true);
    setEnrichRes(null);
    try {
      const res = await chefApi.enrichLibrary({
        compute_nutrition: true,
        normalize_taxonomy: true,
        deduplicate: dedupeCheck,
        rebuild_index: true,
      });
      setEnrichRes(res);
      await Promise.all([loadMeta(), loadRecipes()]);
    } finally {
      setEnrichBusy(false);
    }
  };

  const handleCreateCollection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCollectionName.trim()) return;
    const created = await chefApi.createCollection({ name: newCollectionName.trim() });
    setNewCollectionName("");
    setAddingCollection(false);
    setCollections((prev) => [...prev.filter((c) => c.id !== created.id), created]);
    setActiveCollectionId(created.id);
  };

  const handleToggleRecipeCollection = async (collectionId: number) => {
    if (!activeRecipe) return;
    const hasIt = recipeCollectionIds.includes(collectionId);
    const res = hasIt
      ? await chefApi.removeRecipeFromCollection(collectionId, activeRecipe.id)
      : await chefApi.addRecipeToCollection(collectionId, activeRecipe.id);
    setRecipeCollectionIds(res.collection_ids);
    loadMeta();
  };

  const handlePolish = async () => {
    if (!activeRecipe) return;
    setBusyDetail("polish");
    setDetailError(null);
    try {
      const draft = await chefApi.polishRecipe(activeRecipe.id);
      setPolishDraft(draft);
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "AI polish failed");
    } finally {
      setBusyDetail(null);
    }
  };

  const handleApplyPolishInPlace = async () => {
    if (!activeRecipe || !polishDraft) return;
    const updated = await chefApi.updateRecipe(activeRecipe.id, {
      subtitle: polishDraft.subtitle,
      description: polishDraft.description,
      prep_minutes: polishDraft.prep_minutes,
      cook_minutes: polishDraft.cook_minutes,
      steps: polishDraft.steps,
      equipment: polishDraft.equipment,
      notes: polishDraft.pairing_note
        ? `${activeRecipe.notes ? activeRecipe.notes + "\n" : ""}Pairing: ${polishDraft.pairing_note}`
        : activeRecipe.notes,
    });
    setPolishDraft(null);
    setActiveRecipe(updated);
    setRecipes((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    setDetailNotice("Updated recipe with polished Cook Mode steps, timers, and gear pairing!");
  };

  const handleSavePolishAsNew = async () => {
    if (!polishDraft) return;
    const saved = await chefApi.createRecipe({
      ...polishDraft,
      title: `${polishDraft.title} (Chef Polished)`,
      notes: polishDraft.pairing_note ? `Pairing: ${polishDraft.pairing_note}` : polishDraft.notes,
    });
    setPolishDraft(null);
    await loadRecipes();
    setActiveRecipe(saved);
    setDetailNotice(`Saved polished variation "${saved.title}"!`);
  };

  const handleToggleFav = async (id: number, ev?: React.MouseEvent) => {
    ev?.stopPropagation();
    const updated = await chefApi.toggleFavorite(id);
    setRecipes((prev) => prev.map((r) => (r.id === id ? updated : r)));
    if (activeRecipe?.id === id) setActiveRecipe({ ...updated, logs: activeRecipe.logs });
  };

  const handleGeneratePhoto = async (id: number, ev?: React.MouseEvent) => {
    ev?.stopPropagation();
    setGeneratingPhotoId(id);
    setDetailError(null);
    try {
      const updated = await chefApi.generateRecipePhoto(id);
      setRecipes((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      if (activeRecipe?.id === updated.id) {
        setActiveRecipe({ ...updated, logs: activeRecipe.logs });
        setDetailNotice("Generated AI dish photo.");
      }
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "AI photo generation failed");
    } finally {
      setGeneratingPhotoId(null);
    }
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

  const handleAddToGroceries = async (missingOnly = true) => {
    if (!activeRecipe) return;
    setBusyDetail("groceries");
    setDetailError(null);
    try {
      const res = await chefApi.addRecipeToGroceries(activeRecipe.id, detailServings, {
        missing_only: missingOnly,
      });
      if (missingOnly) {
        const skipped = res.skipped_pantry_count ?? 0;
        setDetailNotice(
          skipped > 0
            ? `Added ${res.added_count} missing ingredient(s) to Grocery List (skipped ${skipped} already in Pantry/Staples).`
            : `Added ${res.added_count} ingredient(s) (${detailServings} servings) to Grocery List.`
        );
      } else {
        setDetailNotice(`Added all ${res.added_count} ingredients (${detailServings} servings) to Grocery List.`);
      }
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Failed adding groceries");
    } finally {
      setBusyDetail(null);
    }
  };

  const handleAddToHopper = async (recipeId?: number, recipeServings?: number) => {
    const rid = recipeId ?? activeRecipe?.id;
    if (!rid) return;
    const srv = recipeServings ?? detailServings;
    await chefApi.createMealPlanEntry({
      plan_date: "",
      meal_slot: "dinner",
      recipe_id: rid,
      servings: srv,
    });
    setHopperRecipeIds((prev) => {
      const next = new Set(prev);
      next.add(rid);
      return next;
    });
    if (activeRecipe?.id === rid) {
      setDetailNotice("Added to Dinner Hopper!");
    }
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
            Recipe Vault &amp; Culinary Library
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            {libraryStats
              ? `${libraryStats.total_recipes.toLocaleString()} indexed recipes (${libraryStats.cookbook_count.toLocaleString()} in My Cookbook · ${libraryStats.with_calories_count.toLocaleString()} with nutrition)`
              : `${recipes.length} recipes loaded`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setHealthOpen((v) => !v)}
            className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold flex items-center gap-1.5"
          >
            <Database className="w-3.5 h-3.5 text-orange-400" />
            Library Health &amp; Index
          </button>
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/import")}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            Add / Import Recipe
          </button>
        </div>
      </div>

      {/* Library Health & Offline Enrichment */}
      {healthOpen && libraryStats && (
        <div className="bg-[#0d1424] border border-orange-500/30 rounded-2xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex flex-wrap items-center gap-4 text-slate-300">
              <span>Total: <strong className="text-slate-100">{libraryStats.total_recipes.toLocaleString()}</strong></span>
              <span>With Calories: <strong className="text-rose-300">{libraryStats.with_calories_count.toLocaleString()}</strong></span>
              <span>FTS5 Indexed: <strong className="text-emerald-300">{libraryStats.indexed_fts_count.toLocaleString()}</strong></span>
              <span>Editorial Classics: <strong className="text-amber-300">{libraryStats.editorial_count.toLocaleString()}</strong></span>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex items-center gap-1.5 text-slate-400 cursor-pointer">
                <input
                  type="checkbox"
                  checked={dedupeCheck}
                  onChange={(e) => setDedupeCheck(e.target.checked)}
                  className="rounded border-slate-600 bg-slate-900 text-orange-500"
                />
                <span>Merge duplicate titles</span>
              </label>
              <button
                type="button"
                onClick={handleEnrichLibrary}
                disabled={enrichBusy}
                className="px-3.5 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 disabled:opacity-60 text-slate-950 font-bold text-xs flex items-center gap-1.5"
              >
                {enrichBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                {enrichBusy ? "Enriching Library..." : "Compute Offline Calories & Index All"}
              </button>
            </div>
          </div>
          {enrichRes && (
            <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
              Scanned {enrichRes.recipes_scanned.toLocaleString()} recipes in {(enrichRes.duration_ms / 1000).toFixed(1)}s:
              populated {enrichRes.nutrition_populated.toLocaleString()} calories/macros, normalized{" "}
              {enrichRes.taxonomy_cleaned.toLocaleString()} taxonomy/source fields
              {enrichRes.duplicates_removed > 0 ? `, merged ${enrichRes.duplicates_removed.toLocaleString()} duplicates` : ""},
              and indexed {enrichRes.indexed_recipes.toLocaleString()} entries.
            </div>
          )}

          {/* Local FLUX.1-schnell Batch Dish Photo Studio */}
          {photoStatus && (
            <div className="border-t border-slate-800 pt-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="font-bold text-orange-300">Local FLUX.1-schnell Photo Studio</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                      photoStatus.ready
                        ? "bg-emerald-500/15 border border-emerald-500/35 text-emerald-300"
                        : "bg-slate-800 border border-slate-700 text-slate-400"
                    }`}
                  >
                    {photoStatus.ready
                      ? `${photoStatus.gpu_name || "CUDA GPU"} · ${photoStatus.vram_free_gb} GB free`
                      : "CUDA FLUX unavailable"}
                  </span>
                  <span className="text-slate-400">
                    Missing Cookbook: <strong className="text-slate-200">{photoStatus.missing_cookbook_count}</strong> ·
                    Editorial: <strong className="text-slate-200">{photoStatus.missing_editorial_count.toLocaleString()}</strong>
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={photoTier}
                    onChange={(e) => setPhotoTier(e.target.value)}
                    disabled={photoStatus.running}
                    className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200"
                  >
                    <option value="priority">Priority (Cookbook → Editorial)</option>
                    <option value="cookbook">Cookbook &amp; Favorites Only</option>
                    <option value="editorial">Editorial Classics</option>
                  </select>
                  {photoStatus.running ? (
                    <button
                      type="button"
                      onClick={async () => {
                        const s = await chefApi.stopPhotoBatch();
                        setPhotoStatus(s);
                      }}
                      className="px-3 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold text-xs"
                    >
                      Stop Batch
                    </button>
                  ) : (
                    <>
                      <select
                        aria-label="FLUX manual batch size"
                        value={photoBatchLimit}
                        onChange={(e) => setPhotoBatchLimit(Number(e.target.value))}
                        className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200"
                      >
                        {![10, 24, 50, 100, 250].includes(photoBatchLimit) && (
                          <option value={photoBatchLimit}>{photoBatchLimit} dishes</option>
                        )}
                        {[10, 24, 50, 100, 250].map((n) => (
                          <option key={n} value={n}>
                            {n} dishes
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="FLUX GPU micro-batch"
                        value={photoGpuBatch}
                        onChange={(e) => setPhotoGpuBatch(Number(e.target.value))}
                        className="px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200"
                      >
                        {[1, 2, 3, 4].map((g) => (
                          <option key={g} value={g}>
                            {g}× GPU
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={!photoStatus.ready}
                        onClick={async () => {
                          const s = await chefApi.startPhotoBatch(photoBatchLimit, photoTier, photoGpuBatch);
                          setPhotoStatus(s);
                        }}
                        className="px-3 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 disabled:opacity-40 text-slate-950 font-bold text-xs"
                      >
                        Paint {photoBatchLimit}
                      </button>
                    </>
                  )}
                </div>
              </div>

              {(photoStatus.running || photoStatus.completed > 0) && (
                <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-2.5 flex items-center gap-3 text-xs">
                  {photoStatus.last_image_url && (
                    <img
                      src={photoStatus.last_image_url}
                      alt="Latest FLUX dish"
                      className="w-16 h-10 rounded-lg object-cover shrink-0 border border-slate-700"
                    />
                  )}
                  <div className="flex-1 min-w-0 space-y-1">
                    <div className="flex items-center justify-between gap-2 text-slate-300">
                      <span className="truncate">
                        {photoStatus.running
                          ? `Painting: ${photoStatus.current_title || "starting..."}`
                          : "Batch finished"}
                      </span>
                      <span className="font-mono text-orange-300 shrink-0">
                        {photoStatus.completed} / {photoStatus.total_target}
                        {photoStatus.execution_mode === "gpu_pinned"
                          ? ` · GPU-pinned${photoStatus.gpu_batch_size && photoStatus.gpu_batch_size > 1 ? ` ${photoStatus.gpu_batch_size}×` : ""}`
                          : photoStatus.execution_mode === "cpu_offload"
                          ? " · CPU-offload"
                          : ""}
                        {photoStatus.avg_sec_per_image > 0 ? ` · ${photoStatus.avg_sec_per_image}s/img` : ""}
                      </span>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-orange-500 to-amber-400 transition-all duration-300"
                        style={{
                          width: `${
                            photoStatus.total_target > 0
                              ? Math.min(100, Math.round((photoStatus.completed / photoStatus.total_target) * 100))
                              : 0
                          }%`,
                        }}
                      />
                    </div>
                  </div>
                </div>
              )}
              {photoStatus.error && (
                <div className="text-[11px] text-rose-300">{photoStatus.error}</div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Two-Tier Scope + Custom Collections */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl bg-[#0d1424] border border-slate-800 p-1 text-xs">
          {[
            { id: "cookbook", label: `My Cookbook (${libraryStats?.cookbook_count.toLocaleString() ?? "—"})` },
            { id: "library", label: `Reference Library (${libraryStats?.library_count.toLocaleString() ?? "—"})` },
            { id: "all", label: `All (${libraryStats?.total_recipes.toLocaleString() ?? "—"})` },
            { id: "lists", label: "Curated Lists" },
          ].map((tabItem) => (
            <button
              key={tabItem.id}
              type="button"
              onClick={() => {
                setScope(tabItem.id as "all" | "cookbook" | "library" | "lists");
                setActiveCollectionId(null);
              }}
              className={`px-3 py-1.5 rounded-lg font-semibold transition ${
                scope === tabItem.id && activeCollectionId === null
                  ? "bg-orange-500 text-slate-950"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {tabItem.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {collections.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setActiveCollectionId(activeCollectionId === c.id ? null : c.id)}
              className={`px-2.5 py-1 rounded-lg border transition ${
                activeCollectionId === c.id
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                  : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {c.name} ({c.recipe_count})
            </button>
          ))}
          {addingCollection ? (
            <form onSubmit={handleCreateCollection} className="inline-flex items-center gap-1">
              <input
                type="text"
                placeholder="Collection name..."
                value={newCollectionName}
                onChange={(e) => setNewCollectionName(e.target.value)}
                className="w-32 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
              />
              <button type="submit" className="px-2 py-1 rounded-lg bg-orange-500 text-slate-950 font-bold text-xs">
                Add
              </button>
              <button type="button" onClick={() => setAddingCollection(false)} className="text-slate-400 px-1">
                <X className="w-3.5 h-3.5" />
              </button>
            </form>
          ) : (
            <button
              type="button"
              onClick={() => setAddingCollection(true)}
              className="px-2.5 py-1 rounded-lg bg-slate-900 border border-dashed border-slate-700 text-slate-400 hover:text-orange-300 flex items-center gap-1"
            >
              <FolderPlus className="w-3.5 h-3.5" />
              New Folder
            </button>
          )}
        </div>
      </div>

      {scope === "lists" && activeCollectionId === null ? (
        <CuratedListsPanel
          appId="chef"
          accent="orange"
          refreshKey={recipes.length}
          labels={{
            doneLabel: "Cooked",
            activeLabel: "In Vault",
            availableLabel: "Pantry Ready",
            itemUnit: "dishes",
            primaryActionLabel: "Cook Tonight",
          }}
          onPrimaryAction={() => {
            onNavigateHash("#/chef/tonight");
          }}
          onOpenMatched={(it: CuratedListItem) => {
            if (it.matched_local_id) {
              openedFromListRef.current = true;
              onNavigateHash(
                setHashQueryParam("#/chef/vault", { recipe: String(it.matched_local_id) })
              );
            }
          }}
        />
      ) : (
        <>
          {/* Filters */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="FTS5 instant search across all recipes, ingredients, cuisines, or sources..."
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

          <button
            type="button"
            onClick={() => setPantryReady((v) => !v)}
            className={`px-2.5 py-1.5 rounded-xl text-xs border flex items-center gap-1 transition ${
              pantryReady
                ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-300 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            <Check className="w-3.5 h-3.5" />
            Pantry Ready
          </button>

          {pantryReady && (
            <select
              value={maxMissing}
              onChange={(e) => setMaxMissing(e.target.value)}
              className="px-2 py-1.5 rounded-xl bg-emerald-950/50 border border-emerald-500/35 text-xs text-emerald-200"
            >
              <option value="0">0 missing</option>
              <option value="2">≤ 2 missing</option>
              <option value="4">≤ 4 missing</option>
            </select>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            className="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          >
            <option value="all">All Cuisines</option>
            {(libraryStats?.top_cuisines || []).map((c) => (
              <option key={c.value} value={c.value}>
                {c.value} ({c.count.toLocaleString()})
              </option>
            ))}
          </select>

          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          >
            <option value="all">All Sources</option>
            <option value="__editorial__">★ Editorial Classics Only</option>
            {(libraryStats?.top_sources || []).map((s) => (
              <option key={s.value} value={s.value}>
                {s.value} ({s.count.toLocaleString()})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Grid */}
      {loading ? (
        <div className="py-12 text-center text-sm text-slate-400">Searching recipes...</div>
      ) : recipes.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center text-sm text-slate-400">
          No recipes matched your search filters.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {recipes.map((r) => (
            <div
              key={r.id}
              onClick={() => {
                openedFromListRef.current = true;
                onNavigateHash(setHashQueryParam("#/chef/vault", { recipe: String(r.id) }));
              }}
              className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/45 rounded-2xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
            >
              <div>
                <RecipeVisualHeader
                  recipe={r}
                  heightClass="h-40"
                  badgeText={
                    r.pantry_match_pct != null
                      ? r.pantry_missing_count === 0
                        ? "Ready Now ✓"
                        : `${r.pantry_match_pct}% · Need ${r.pantry_missing_count}`
                      : undefined
                  }
                  onToggleFavorite={handleToggleFav}
                  onGeneratePhoto={handleGeneratePhoto}
                  generatingPhoto={generatingPhotoId === r.id}
                />

                <div className="p-4 space-y-2">
                  <div>
                    <h3 className="text-base font-bold text-slate-100 group-hover:text-orange-300 transition leading-snug">
                      {r.title}
                    </h3>
                    {r.subtitle && <p className="text-xs text-slate-400 mt-0.5 line-clamp-2">{r.subtitle}</p>}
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
                    {r.protein_g != null && r.protein_g > 0 && (
                      <span className="text-emerald-300/90">{r.protein_g}g P</span>
                    )}
                    {r.source_domain && <span className="text-orange-300/80">{r.source_domain}</span>}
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
                  {r.servings} srv · Cooked {r.cook_count}×
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      openedFromListRef.current = true;
                      scrollToSimilarPendingRef.current = true;
                      onNavigateHash(setHashQueryParam("#/chef/vault", { recipe: String(r.id) }));
                    }}
                    className="px-2 py-1.5 rounded-lg bg-slate-800/90 hover:bg-slate-700 border border-slate-700 text-slate-300 hover:text-orange-200 text-xs font-medium flex items-center gap-1 transition"
                    title="Find similar recipes"
                  >
                    <Layers className="w-3.5 h-3.5" />
                    Similar
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleAddToHopper(r.id, r.servings);
                    }}
                    disabled={hopperRecipeIds.has(r.id)}
                    className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1 transition ${
                      hopperRecipeIds.has(r.id)
                        ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                        : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                    }`}
                    title={hopperRecipeIds.has(r.id) ? "Already in Dinner Hopper" : "Add to Dinner Hopper"}
                  >
                    {hopperRecipeIds.has(r.id) ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                    {hopperRecipeIds.has(r.id) ? "Hopper" : "Hopper"}
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenCook(r.id);
                    }}
                    className="px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1"
                  >
                    <Play className="w-3.5 h-3.5" /> Cook
                  </button>
                </div>
              </div>
            </div>
          ))}
          </div>
          {hasMore && (
            <div className="flex justify-center pt-2">
              <button
                type="button"
                onClick={handleLoadMore}
                disabled={loadingMore}
                className="px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition flex items-center gap-1.5"
              >
                {loadingMore && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                {loadingMore ? "Loading..." : `Load Next ${VAULT_PAGE_STEP} Recipes`}
              </button>
            </div>
          )}
        </>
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
                  onClick={closeRecipeModal}
                  className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="rounded-xl overflow-hidden">
              <RecipeVisualHeader
                recipe={activeRecipe}
                heightClass="h-56"
                onToggleFavorite={handleToggleFav}
                onGeneratePhoto={handleGeneratePhoto}
                generatingPhoto={generatingPhotoId === activeRecipe.id}
              />
            </div>

            {/* Collections Toggle Bar */}
            {collections.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-slate-400">Folders:</span>
                {collections.map((c) => {
                  const active = recipeCollectionIds.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => handleToggleRecipeCollection(c.id)}
                      className={`px-2.5 py-1 rounded-full border transition ${
                        active
                          ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                          : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {active ? `✓ ${c.name}` : `+ ${c.name}`}
                    </button>
                  );
                })}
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
                {pantryCheck ? (
                  <div className="inline-flex items-center rounded-lg overflow-hidden border border-slate-700">
                    <button
                      type="button"
                      onClick={() => void handleAddToGroceries(true)}
                      disabled={busyDetail === "groceries" || pantryCheck.missing_count === 0}
                      className={`px-3 py-1.5 text-xs flex items-center gap-1 font-semibold transition ${
                        pantryCheck.missing_count === 0
                          ? "bg-emerald-500/15 text-emerald-300 cursor-default"
                          : "bg-slate-800 hover:bg-slate-700 text-slate-100"
                      }`}
                    >
                      <ShoppingCart className="w-3.5 h-3.5 text-orange-400" />
                      {pantryCheck.missing_count === 0
                        ? "All in Kitchen ✓"
                        : `Add Missing (${pantryCheck.missing_count})`}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleAddToGroceries(false)}
                      disabled={busyDetail === "groceries"}
                      className="px-2 py-1.5 bg-slate-900 hover:bg-slate-800 border-l border-slate-700 text-[11px] text-slate-400 hover:text-slate-200"
                      title="Add all recipe ingredients (including items already in Pantry/Staples)"
                    >
                      All
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => void handleAddToGroceries(true)}
                    disabled={busyDetail === "groceries"}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                  >
                    <ShoppingCart className="w-3.5 h-3.5 text-orange-400" /> Add Missing
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => handleAddToHopper()}
                  disabled={hopperRecipeIds.has(activeRecipe.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs flex items-center gap-1 transition ${
                    hopperRecipeIds.has(activeRecipe.id)
                      ? "bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 font-semibold"
                      : "bg-slate-800 hover:bg-slate-700 text-slate-200"
                  }`}
                >
                  {hopperRecipeIds.has(activeRecipe.id) ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-400" /> In Dinner Hopper
                    </>
                  ) : (
                    <>
                      <Plus className="w-3.5 h-3.5 text-amber-400" /> Add to Hopper
                    </>
                  )}
                </button>
                <label className="cursor-pointer px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1">
                  <Camera className="w-3.5 h-3.5 text-cyan-400" />
                  {busyDetail === "photo" ? "Uploading..." : "Upload Photo"}
                  <input type="file" accept="image/*" onChange={handleUploadPhoto} className="hidden" />
                </label>
                <button
                  type="button"
                  onClick={(e) => handleGeneratePhoto(activeRecipe.id, e)}
                  disabled={generatingPhotoId === activeRecipe.id}
                  className="px-3 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/35 text-xs text-orange-200 flex items-center gap-1"
                >
                  {generatingPhotoId === activeRecipe.id ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  {generatingPhotoId === activeRecipe.id ? "Generating..." : "AI Dish Photo"}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    similarSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })
                  }
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                >
                  <Layers className="w-3.5 h-3.5 text-amber-400" /> Similar
                </button>
                <button
                  type="button"
                  onClick={() => setShowAttachVideo((v) => !v)}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                >
                  <Video className="w-3.5 h-3.5 text-rose-400" />
                  {extractYouTubeVideoId(activeRecipe.video_url || activeRecipe.source_url)
                    ? "Edit Video"
                    : "Attach Video"}
                </button>
                <button
                  type="button"
                  onClick={handleDeleteRecipe}
                  className="px-2.5 py-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 text-xs flex items-center gap-1"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {showAttachVideo && (
              <form
                onSubmit={handleSaveRecipeVideo}
                className="flex flex-wrap items-center gap-2 p-3 rounded-xl bg-slate-900/80 border border-slate-800 text-xs"
              >
                <Link2 className="w-4 h-4 text-orange-400 shrink-0" />
                <input
                  type="text"
                  value={attachVideoInput}
                  onChange={(e) => setAttachVideoInput(e.target.value)}
                  placeholder="Paste YouTube video URL or 11-char ID (leave empty to remove)..."
                  className="flex-1 min-w-[240px] px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <button
                  type="submit"
                  disabled={busyDetail === "video"}
                  className="px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold"
                >
                  {busyDetail === "video" ? "Saving..." : "Save Video"}
                </button>
                {activeRecipe.video_url && (
                  <button
                    type="button"
                    onClick={() => setAttachVideoInput("")}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                  >
                    Clear Field
                  </button>
                )}
              </form>
            )}

            {(() => {
              const vid = extractYouTubeVideoId(activeRecipe.video_url || activeRecipe.source_url);
              if (!vid) return null;
              return (
                <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3 space-y-2.5">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-orange-300 flex items-center gap-1.5">
                      <Video className="w-4 h-4" /> Recipe Video
                      {videoStartSec != null && videoStartSec > 0 && (
                        <span className="font-mono text-amber-300">
                          (from {formatVideoTimestamp(videoStartSec)})
                        </span>
                      )}
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowRecipeVideo((s) => !s)}
                      className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                    >
                      {showRecipeVideo ? "Hide Player" : "Show Video Player"}
                    </button>
                  </div>
                  {showRecipeVideo && (
                    <div className="aspect-video w-full rounded-xl overflow-hidden bg-black border border-slate-800">
                      <iframe
                        key={`${vid}-${videoStartSec ?? 0}`}
                        src={buildYouTubeEmbedUrl(vid, videoStartSec, videoStartSec != null)}
                        title={activeRecipe.title}
                        className="w-full h-full"
                        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                        allowFullScreen
                      />
                    </div>
                  )}
                </div>
              );
            })()}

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
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold uppercase tracking-wider text-orange-300">
                    Ingredients ({detailServings} srv)
                  </h3>
                  {pantryCheck && pantryCheck.total_required > 0 && (
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                        pantryCheck.missing_count === 0
                          ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                          : "bg-amber-500/15 border-amber-500/35 text-amber-200"
                      }`}
                    >
                      {pantryCheck.missing_count === 0
                        ? `All ${pantryCheck.total_required} on hand ✓`
                        : `Have ${pantryCheck.have_count}/${pantryCheck.total_required} · ${pantryCheck.missing_count} to buy`}
                    </span>
                  )}
                </div>
                <ul className="space-y-1.5 bg-slate-950/60 border border-slate-800 rounded-xl p-3.5 text-sm">
                  {activeRecipe.ingredients.map((ing, idx) => {
                    const scaled = scaleIngredientAmount(
                      ing.amount,
                      activeRecipe.servings,
                      detailServings
                    );
                    const amtStr = formatKitchenAmount(scaled);
                    const checkRow = pantryCheck?.ingredients?.[idx];
                    const isOwned = checkRow?.status === "pantry" || checkRow?.status === "staple";
                    const locLabel =
                      checkRow?.status === "pantry"
                        ? checkRow.matched_location || "Pantry"
                        : checkRow?.status === "staple"
                        ? "Staple"
                        : "";
                    return (
                      <li key={idx} className="flex items-start justify-between gap-2 text-slate-200">
                        <span className="flex items-start gap-1.5 min-w-0">
                          {checkRow && (
                            isOwned ? (
                              <Check
                                className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-1"
                              />
                            ) : (
                              <span
                                className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0 mt-2 ml-1 mr-1"
                                title="Not in Pantry"
                              />
                            )
                          )}
                          <span>
                            {(amtStr || ing.unit) && (
                              <span className="font-semibold text-orange-300 mr-1.5">
                                {[amtStr, ing.unit].filter(Boolean).join(" ")}
                              </span>
                            )}
                            {ing.item}
                            {ing.prep && <span className="text-slate-400">, {ing.prep}</span>}
                          </span>
                        </span>
                        {checkRow && (
                          isOwned ? (
                            <span
                              title={checkRow.matched_item_name ? `Matched: ${checkRow.matched_item_name}` : locLabel}
                              className="px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/25 text-[10px] text-emerald-300 shrink-0"
                            >
                              {locLabel}
                            </span>
                          ) : !ing.optional ? (
                            <span className="px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/25 text-[10px] text-amber-300 shrink-0">
                              Buy
                            </span>
                          ) : null
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>

              <div className="md:col-span-7 space-y-2">
                <h3 className="text-sm font-bold uppercase tracking-wider text-orange-300">Steps</h3>
                <ol className="space-y-2.5">
                  {activeRecipe.steps.map((st) => {
                    const matchedGuides = matchGuidesInText(st.instruction, schoolGuides, 3);
                    const vid = extractYouTubeVideoId(activeRecipe.video_url || activeRecipe.source_url);
                    return (
                      <li
                        key={st.step_num}
                        className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 text-sm text-slate-200 space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs font-bold text-orange-400">Step {st.step_num}</span>
                          <div className="flex items-center gap-1.5">
                            {vid && st.video_timestamp_sec != null && (
                              <button
                                type="button"
                                onClick={() => {
                                  setVideoStartSec(st.video_timestamp_sec ?? 0);
                                  setShowRecipeVideo(true);
                                }}
                                className="text-[11px] font-mono px-2 py-0.5 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-rose-200 inline-flex items-center gap-1"
                              >
                                <Play className="w-2.5 h-2.5 fill-rose-300" />
                                {formatVideoTimestamp(st.video_timestamp_sec)}
                              </button>
                            )}
                            {st.duration_sec && (
                              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300">
                                ⏱ {formatDurationCompact(st.duration_sec)}
                              </span>
                            )}
                          </div>
                        </div>
                        <p className="leading-relaxed">{st.instruction}</p>
                        {st.tip && <p className="text-xs text-slate-400 italic">Tip: {st.tip}</p>}
                        {matchedGuides.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1.5 pt-1">
                            {matchedGuides.map((g) => (
                              <button
                                key={g.id}
                                type="button"
                                onClick={() => setActiveGuide(g)}
                                className="px-2 py-0.5 rounded-full bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 text-[11px] text-cyan-200 inline-flex items-center gap-1 transition"
                              >
                                <GraduationCap className="w-3 h-3 text-cyan-300" />
                                How-to: {g.title}
                              </button>
                            ))}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ol>
              </div>
            </div>

            {/* Similar Recipes */}
            <div ref={similarSectionRef} className="border-t border-slate-800 pt-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                  <Layers className="w-4 h-4" /> Similar Dishes You Might Like
                </h3>
                {similarLoading && (
                  <span className="text-[11px] text-slate-400 inline-flex items-center gap-1">
                    <Loader2 className="w-3 h-3 animate-spin" /> Finding matches...
                  </span>
                )}
              </div>
              {similarLoading && similarRecipes.length === 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {[0, 1, 2].map((idx) => (
                    <div
                      key={idx}
                      className="h-36 rounded-xl bg-slate-900/60 border border-slate-800 animate-pulse"
                    />
                  ))}
                </div>
              ) : similarRecipes.length === 0 ? (
                <div className="text-xs text-slate-500">
                  No close matches found in your library yet.
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {similarRecipes.map((sim) => (
                    <button
                      key={sim.recipe.id}
                      type="button"
                      onClick={() =>
                        onNavigateHash(
                          setHashQueryParam("#/chef/vault", { recipe: String(sim.recipe.id) })
                        )
                      }
                      className="text-left rounded-xl overflow-hidden bg-slate-950/70 border border-slate-800 hover:border-orange-500/45 transition group flex flex-col"
                    >
                      <RecipeVisualHeader
                        recipe={sim.recipe}
                        heightClass="h-24"
                        badgeText={
                          sim.missing_count === 0
                            ? "Ready Now ✓"
                            : `Need ${sim.missing_count}`
                        }
                      />
                      <div className="p-2.5 space-y-1 flex-1 flex flex-col justify-between">
                        <div className="text-xs font-bold text-slate-100 group-hover:text-orange-300 line-clamp-2 leading-snug">
                          {sim.recipe.title}
                        </div>
                        <div className="text-[11px] text-amber-200/85 line-clamp-1">
                          {sim.reason}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* AI Polish & Remix Bar */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-semibold text-orange-300 flex items-center gap-1.5">
                  <Wand2 className="w-3.5 h-3.5" /> Polish &amp; Remix With AI Chef
                </div>
                <button
                  type="button"
                  onClick={handlePolish}
                  disabled={busyDetail === "polish"}
                  className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-xs font-semibold flex items-center gap-1.5"
                >
                  {busyDetail === "polish" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                  {busyDetail === "polish" ? "Polishing..." : "Polish With AI (Gear + Timers + Pairing)"}
                </button>
              </div>
              {polishDraft && (
                <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 space-y-2 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-bold text-slate-100">Polished Cook Mode Draft ({polishDraft.steps.length} timed steps)</div>
                      {polishDraft.pairing_note && (
                        <div className="text-emerald-200 mt-0.5">🍷 Pairing: {polishDraft.pairing_note}</div>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={handleApplyPolishInPlace}
                        className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
                      >
                        Update This Recipe
                      </button>
                      <button
                        type="button"
                        onClick={handleSavePolishAsNew}
                        className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold"
                      >
                        Save as New Variation
                      </button>
                    </div>
                  </div>
                </div>
              )}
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

      <GuideDrawerModal
        guide={activeGuide}
        onClose={() => setActiveGuide(null)}
        onUpdated={(updated) => {
          setActiveGuide(updated);
          setSchoolGuides((prev) => prev.map((g) => (g.id === updated.id ? updated : g)));
        }}
        onDeleted={(gid) => {
          setSchoolGuides((prev) => prev.filter((g) => g.id !== gid));
        }}
      />
    </div>
  );
};
