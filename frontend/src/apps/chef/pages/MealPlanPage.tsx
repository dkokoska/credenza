import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Flame,
  History,
  Inbox,
  Loader2,
  Pin,
  PinOff,
  Play,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShoppingCart,
  Sparkles,
  Star,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import { PostCookPantryModal } from "../components/PostCookPantryModal";
import { RecipeVisualHeader } from "../components/RecipeVisualHeader";
import type {
  DinnerHopperResponse,
  MealPlanEntryItem,
  RecipeItem,
  ZeroWastePlanResponse,
} from "../types";
import { addDaysYmd, todayLocalYmd } from "../utils";

interface Props {
  onOpenCook: (recipeId: number) => void;
  onNavigateHash: (hash: string) => void;
}

function getWeekMonday(ymd: string): string {
  const [y, m, d] = ymd.split("-").map(Number);
  const dt = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
  const day = dt.getUTCDay();
  const diff = day === 0 ? -6 : 1 - day;
  dt.setUTCDate(dt.getUTCDate() + diff);
  return dt.toISOString().slice(0, 10);
}

function formatDayLabel(ymd: string): { weekday: string; shortDate: string } {
  const [y, m, d] = ymd.split("-").map(Number);
  const dt = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
  return {
    weekday: dt.toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" }),
    shortDate: dt.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" }),
  };
}

function formatShortIsoTimestamp(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export const MealPlanPage: React.FC<Props> = ({ onOpenCook, onNavigateHash }) => {
  const [viewMode, setViewMode] = useState<"hopper" | "calendar">("hopper");
  const [hopper, setHopper] = useState<DinnerHopperResponse>({
    active: [],
    cooked_recent: [],
    rotation: [],
    unsynced_count: 0,
    pinned_count: 0,
  });
  const [weekStart, setWeekStart] = useState<string>(() => getWeekMonday(todayLocalYmd()));
  const [calendarEntries, setCalendarEntries] = useState<MealPlanEntryItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [postCookTarget, setPostCookTarget] = useState<{
    recipeId: number;
    title: string;
    servings: number;
  } | null>(null);

  // Tools popover & AI / Zero-Waste fill drawer
  const [toolsOpen, setToolsOpen] = useState(false);
  const [fillDrawerOpen, setFillDrawerOpen] = useState(false);
  const [prefsPrompt, setPrefsPrompt] = useState("");
  const [zeroWastePreview, setZeroWastePreview] = useState<ZeroWastePlanResponse | null>(null);
  const [cookedOpen, setCookedOpen] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);

  // Quick-add Dinner Hopper search + free-text bar
  const [quickQuery, setQuickQuery] = useState("");
  const [quickResults, setQuickResults] = useState<RecipeItem[]>([]);
  const [quickLoading, setQuickLoading] = useState(false);
  const [quickDropdownOpen, setQuickDropdownOpen] = useState(false);
  const quickBoxRef = useRef<HTMLDivElement | null>(null);

  // Pin Date + Metis reminder modal (from Hopper card)
  const [pinningEntry, setPinningEntry] = useState<MealPlanEntryItem | null>(null);
  const [pinDate, setPinDate] = useState("");
  const [pinRemTime, setPinRemTime] = useState("");
  const [pinRemText, setPinRemText] = useState("");
  const [pinServings, setPinServings] = useState(4);

  // Calendar "Add Meal" modal (when adding directly to a day in Pinned Dates view)
  const [addingDate, setAddingDate] = useState<string | null>(null);
  const [pickerQuery, setPickerQuery] = useState("");
  const [pickerResults, setPickerResults] = useState<RecipeItem[]>([]);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [selectedRecipeId, setSelectedRecipeId] = useState<string>("");
  const [selectedRecipeTitle, setSelectedRecipeTitle] = useState<string>("");
  const [customTitle, setCustomTitle] = useState("");
  const [mealSlot, setMealSlot] = useState("dinner");
  const [servings, setServings] = useState(4);
  const [remTime, setRemTime] = useState("");
  const [remText, setRemText] = useState("");

  const weekEnd = useMemo(() => addDaysYmd(weekStart, 6), [weekStart]);
  const weekDays = useMemo(
    () => Array.from({ length: 7 }, (_, idx) => addDaysYmd(weekStart, idx)),
    [weekStart]
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [hopperRes, calRes] = await Promise.all([
        chefApi.getHopper(),
        chefApi.listMealPlan(weekStart, weekEnd),
      ]);
      setHopper(hopperRes);
      setCalendarEntries(calRes.filter((e) => (e.status ?? "active") === "active"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dinner hopper");
    } finally {
      setLoading(false);
    }
  }, [weekStart, weekEnd]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    const onDocClick = (ev: MouseEvent) => {
      if (toolsRef.current && !toolsRef.current.contains(ev.target as Node)) {
        setToolsOpen(false);
      }
      if (quickBoxRef.current && !quickBoxRef.current.contains(ev.target as Node)) {
        setQuickDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  // Debounced quick-add search across recipe library
  useEffect(() => {
    const q = quickQuery.trim();
    if (!q) {
      setQuickResults([]);
      setQuickLoading(false);
      return;
    }
    const timer = setTimeout(async () => {
      setQuickLoading(true);
      try {
        const list = await chefApi.listRecipes({ q, limit: 8 });
        setQuickResults(list);
        setQuickDropdownOpen(true);
      } catch {
        setQuickResults([]);
      } finally {
        setQuickLoading(false);
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [quickQuery]);

  // Debounced search for calendar Add Meal modal
  useEffect(() => {
    if (!addingDate) return;
    const timer = setTimeout(async () => {
      setPickerLoading(true);
      try {
        const list = await chefApi.listRecipes({ q: pickerQuery.trim(), limit: 20 });
        setPickerResults(list);
      } finally {
        setPickerLoading(false);
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [addingDate, pickerQuery]);

  const entriesByDate = useMemo(() => {
    const map: Record<string, MealPlanEntryItem[]> = {};
    for (const d of weekDays) map[d] = [];
    for (const e of calendarEntries) {
      if (e.plan_date) {
        (map[e.plan_date] ||= []).push(e);
      }
    }
    return map;
  }, [calendarEntries, weekDays]);

  const activeCount = hopper.active.length;
  const unsyncedCount = hopper.unsynced_count;
  const pinnedCount = hopper.pinned_count;

  const handleQuickAddRecipe = async (rec: RecipeItem) => {
    setError(null);
    setQuickDropdownOpen(false);
    setQuickQuery("");
    try {
      await chefApi.createMealPlanEntry({
        plan_date: "",
        meal_slot: "dinner",
        recipe_id: rec.id,
        servings: rec.servings || 4,
      });
      setNotice(`Added "${rec.title}" to your Dinner Hopper.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add dinner");
    }
  };

  const handleQuickAddFreeText = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = quickQuery.trim();
    if (!title) return;
    setError(null);
    setQuickDropdownOpen(false);
    setQuickQuery("");
    try {
      await chefApi.createMealPlanEntry({
        plan_date: "",
        meal_slot: "dinner",
        recipe_id: null,
        custom_title: title,
        servings: 4,
      });
      setNotice(`Added "${title}" to your Dinner Hopper.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add dinner");
    }
  };

  const handleToggleUseFirst = async (entry: MealPlanEntryItem) => {
    try {
      await chefApi.updateMealPlanEntry(entry.id, { use_first: !entry.use_first });
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed updating priority");
    }
  };

  const handleMarkCooked = async (entry: MealPlanEntryItem) => {
    const title = entry.recipe?.title || entry.custom_title || "Dinner";
    setBusyAction(`cook-${entry.id}`);
    try {
      await chefApi.markHopperCooked(entry.id, true);
      setNotice(`Marked "${title}" cooked and moved it to Cooked Recently.`);
      if (entry.recipe_id) {
        setPostCookTarget({
          recipeId: entry.recipe_id,
          title,
          servings: entry.servings || 4,
        });
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed marking dinner cooked");
    } finally {
      setBusyAction(null);
    }
  };

  const handleSendTelegram = async () => {
    setBusyAction("telegram");
    setToolsOpen(false);
    setError(null);
    setNotice(null);
    try {
      await chefApi.sendHopperTelegram();
      setNotice("Sent Dinner Hopper lineup to your Telegram via Metis!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Telegram send failed");
    } finally {
      setBusyAction(null);
    }
  };

  const handleReaddCooked = async (entry: MealPlanEntryItem) => {
    const title = entry.recipe?.title || entry.custom_title || "Dinner";
    setBusyAction(`readd-${entry.id}`);
    try {
      await chefApi.readdHopperEntry(entry.id);
      setNotice(`Tossed "${title}" back into your active Dinner Hopper.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed re-adding dinner");
    } finally {
      setBusyAction(null);
    }
  };

  const handleDeleteEntry = async (id: number) => {
    await chefApi.deleteMealPlanEntry(id);
    await loadData();
  };

  const handleBuildGroceries = async (opts?: { entry_ids?: number[]; force_all?: boolean }) => {
    setBusyAction("groceries");
    setToolsOpen(false);
    setError(null);
    setNotice(null);
    try {
      const res = await chefApi.hopperToGroceries(opts);
      if (res.entries_synced === 0) {
        if (res.skipped_already_synced > 0) {
          setNotice("All recipe dinners in your Hopper are already on the Grocery List.");
        } else {
          setNotice("No unsynced recipe dinners needed ingredients pushed.");
        }
      } else {
        setNotice(
          `Synced ${res.entries_synced} dinner(s) (${res.ingredients_added} ingredient lines) to Grocery List.`
        );
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed syncing groceries");
    } finally {
      setBusyAction(null);
    }
  };

  const handleAutofill = async () => {
    setBusyAction("autofill");
    setError(null);
    setNotice(null);
    try {
      const res = await chefApi.autofillMealPlan(todayLocalYmd(), 5, prefsPrompt);
      for (const item of res.entries) {
        await chefApi.createMealPlanEntry({
          plan_date: "",
          meal_slot: item.meal_slot || "dinner",
          recipe_id: item.recipe_id ?? null,
          custom_title: item.custom_title || "",
          servings: item.servings || 4,
          prep_reminder_time: "",
          prep_reminder_text: "",
          notes: item.notes || "",
        });
      }
      setNotice(`AI stocked ${res.entries.length} dinners in your Hopper (${res.model_used}).`);
      setFillDrawerOpen(false);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI fill failed");
    } finally {
      setBusyAction(null);
    }
  };

  const handleZeroWastePreview = async () => {
    setBusyAction("zerowaste");
    setFillDrawerOpen(true);
    setToolsOpen(false);
    setError(null);
    setNotice(null);
    try {
      const preferred = prefsPrompt
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await chefApi.buildZeroWastePlan({
        start_date: todayLocalYmd(),
        days: 5,
        preferred_ingredients: preferred,
      });
      setZeroWastePreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Zero-waste fill failed");
    } finally {
      setBusyAction(null);
    }
  };

  const handleApplyZeroWaste = async () => {
    if (!zeroWastePreview) return;
    setBusyAction("apply_zw");
    setError(null);
    try {
      for (const item of zeroWastePreview.entries) {
        await chefApi.createMealPlanEntry({
          plan_date: "",
          meal_slot: item.meal_slot || "dinner",
          recipe_id: item.recipe_id ?? null,
          custom_title: item.custom_title || "",
          servings: item.servings || 4,
          prep_reminder_time: "",
          prep_reminder_text: "",
          notes: item.notes || "",
        });
      }
      const msg = zeroWastePreview.savings_summary;
      setZeroWastePreview(null);
      setFillDrawerOpen(false);
      setNotice(`Added ${zeroWastePreview.entries.length} zero-waste dinners to Hopper. ${msg}`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed adding zero-waste dinners");
    } finally {
      setBusyAction(null);
    }
  };

  const openPinModal = (entry: MealPlanEntryItem) => {
    setPinningEntry(entry);
    setPinDate(entry.plan_date || todayLocalYmd());
    setPinRemTime(entry.prep_reminder_time || "");
    setPinRemText(entry.prep_reminder_text || "");
    setPinServings(entry.servings || 4);
  };

  const handleSavePinModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pinningEntry) return;
    setError(null);
    try {
      await chefApi.updateMealPlanEntry(pinningEntry.id, {
        plan_date: pinDate.trim(),
        prep_reminder_time: pinRemTime.trim(),
        prep_reminder_text: pinRemText.trim(),
        servings: pinServings,
      });
      setPinningEntry(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed saving pinned date");
    }
  };

  const handleUnpinEntry = async (entryId: number) => {
    try {
      await chefApi.updateMealPlanEntry(entryId, {
        plan_date: "",
        prep_reminder_time: "",
        prep_reminder_text: "",
      });
      if (pinningEntry?.id === entryId) setPinningEntry(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed unpinning dinner");
    }
  };

  const handleOpenAddCalendar = (dateStr: string) => {
    setAddingDate(dateStr);
    setPickerQuery("");
    setSelectedRecipeId("");
    setSelectedRecipeTitle("");
    setCustomTitle("");
    setMealSlot("dinner");
    setServings(4);
    setRemTime("");
    setRemText("");
  };

  const handleCreateCalendarEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!addingDate) return;
    setError(null);
    try {
      await chefApi.createMealPlanEntry({
        plan_date: addingDate,
        meal_slot: mealSlot,
        recipe_id: selectedRecipeId ? Number(selectedRecipeId) : null,
        custom_title: customTitle.trim(),
        servings,
        prep_reminder_time: remTime.trim(),
        prep_reminder_text: remText.trim(),
      });
      setAddingDate(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add meal");
    }
  };

  const today = todayLocalYmd();

  return (
    <div className="space-y-4">
      {/* Slim Top Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setViewMode("hopper")}
            className={`px-3 py-2 sm:py-1.5 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition touch-manipulation ${
              viewMode === "hopper"
                ? "bg-orange-500/20 border-orange-500/45 text-orange-200"
                : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            <Inbox className="w-3.5 h-3.5" />
            Dinner Hopper
            <span className="px-1.5 py-0.2 rounded-full bg-slate-900/90 text-[10px] text-slate-200">
              {activeCount}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setViewMode("calendar")}
            className={`px-3 py-2 sm:py-1.5 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition touch-manipulation ${
              viewMode === "calendar"
                ? "bg-orange-500/20 border-orange-500/45 text-orange-200"
                : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            <Calendar className="w-3.5 h-3.5" />
            Pinned Dates
            {pinnedCount > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-slate-900/90 text-[10px] text-amber-300">
                {pinnedCount}
              </span>
            )}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
          {viewMode === "calendar" && (
            <div className="flex items-center bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <button
                type="button"
                onClick={() => setWeekStart((w) => addDaysYmd(w, -7))}
                className="p-1.5 hover:bg-slate-800 text-slate-300"
                title="Previous week"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setWeekStart(getWeekMonday(todayLocalYmd()))}
                className="px-2.5 py-1 text-xs font-medium text-slate-200 hover:text-orange-300"
              >
                {weekStart} → {weekEnd}
              </button>
              <button
                type="button"
                onClick={() => setWeekStart((w) => addDaysYmd(w, 7))}
                className="p-1.5 hover:bg-slate-800 text-slate-300"
                title="Next week"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          )}

          {unsyncedCount > 0 ? (
            <button
              type="button"
              onClick={() => handleBuildGroceries()}
              disabled={busyAction === "groceries"}
              className="px-3.5 py-2 sm:py-1.5 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition touch-manipulation"
            >
              {busyAction === "groceries" ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <ShoppingCart className="w-3.5 h-3.5" />
              )}
              Build Grocery List ({unsyncedCount} unsynced)
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onNavigateHash("#/chef/groceries")}
              className="px-3 py-2 sm:py-1.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 font-semibold text-xs flex items-center gap-1.5 transition touch-manipulation"
            >
              <Check className="w-3.5 h-3.5" />
              Groceries Synced
            </button>
          )}

          <div className="relative" ref={toolsRef}>
            <button
              type="button"
              onClick={() => setToolsOpen((v) => !v)}
              className="px-3 py-2 sm:py-1.5 rounded-xl bg-[#0d1424] hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 flex items-center gap-1.5 transition touch-manipulation"
            >
              <Wrench className="w-3.5 h-3.5 text-orange-400" />
              Tools
              <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
            </button>

            {toolsOpen && (
              <div className="absolute right-0 mt-1.5 w-64 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl py-1.5 z-30">
                <button
                  type="button"
                  onClick={() => {
                    setFillDrawerOpen((v) => !v);
                    setToolsOpen(false);
                  }}
                  className="w-full text-left px-3 py-2 text-xs text-slate-200 hover:bg-slate-800/80 flex items-center gap-2"
                >
                  <Sparkles className="w-3.5 h-3.5 text-orange-400" />
                  AI Fill Hopper
                </button>
                <button
                  type="button"
                  onClick={handleZeroWastePreview}
                  className="w-full text-left px-3 py-2 text-xs text-slate-200 hover:bg-slate-800/80 flex items-center gap-2"
                >
                  <Sparkles className="w-3.5 h-3.5 text-emerald-400" />
                  Zero-Waste Fill (Shared Perishables)
                </button>
                <button
                  type="button"
                  onClick={() => handleBuildGroceries({ force_all: true })}
                  disabled={activeCount === 0}
                  className="w-full text-left px-3 py-2 text-xs text-slate-200 hover:bg-slate-800/80 disabled:opacity-40 flex items-center gap-2"
                >
                  <RefreshCw className="w-3.5 h-3.5 text-amber-400" />
                  Re-sync All Hopper Groceries
                </button>
                <button
                  type="button"
                  onClick={handleSendTelegram}
                  disabled={activeCount === 0 || busyAction === "telegram"}
                  className="w-full text-left px-3 py-2 text-xs text-slate-200 hover:bg-slate-800/80 disabled:opacity-40 flex items-center gap-2"
                >
                  <Send className="w-3.5 h-3.5 text-sky-400" />
                  {busyAction === "telegram" ? "Sending..." : "Send Hopper to Telegram"}
                </button>
                <div className="my-1 border-t border-slate-800" />
                <button
                  type="button"
                  onClick={() => {
                    setToolsOpen(false);
                    onNavigateHash("#/chef/groceries");
                  }}
                  className="w-full text-left px-3 py-2 text-xs text-slate-300 hover:bg-slate-800/80 flex items-center gap-2"
                >
                  <ShoppingCart className="w-3.5 h-3.5 text-slate-400" />
                  Open Grocery List →
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Collapsible AI / Zero-Waste Fill Drawer */}
      {(fillDrawerOpen || (!loading && activeCount === 0 && viewMode === "hopper")) && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Sparkles className="w-4 h-4 text-orange-400 shrink-0" />
            <input
              type="text"
              placeholder="Optional theme or ingredients (e.g. fast weeknight, cozy Friday, chicken, broccoli)..."
              value={prefsPrompt}
              onChange={(e) => setPrefsPrompt(e.target.value)}
              className="flex-1 min-w-[220px] px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
            />
            <button
              type="button"
              onClick={handleAutofill}
              disabled={Boolean(busyAction)}
              className="px-3 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/35 text-orange-200 text-xs font-semibold flex items-center gap-1.5"
            >
              {busyAction === "autofill" ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              AI Fill Hopper (5)
            </button>
            <button
              type="button"
              onClick={handleZeroWastePreview}
              disabled={Boolean(busyAction)}
              className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-xs font-semibold flex items-center gap-1.5"
            >
              {busyAction === "zerowaste" ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              Zero-Waste Fill (Shared Perishables)
            </button>
            {fillDrawerOpen && (
              <button
                type="button"
                onClick={() => setFillDrawerOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200"
                title="Close"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {zeroWastePreview && (
            <div className="bg-slate-950/60 border border-emerald-500/35 rounded-xl p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-bold text-emerald-300">Zero-Waste Hopper Preview</div>
                  <div className="text-[11px] text-slate-300">{zeroWastePreview.savings_summary}</div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleApplyZeroWaste}
                    disabled={busyAction === "apply_zw"}
                    className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs"
                  >
                    {busyAction === "apply_zw" ? "Adding..." : "Add All to Hopper"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setZeroWastePreview(null)}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 text-xs text-slate-300"
                  >
                    Dismiss
                  </button>
                </div>
              </div>

              {zeroWastePreview.shared_perishables.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="text-slate-400 mr-1">Shared perishables:</span>
                  {zeroWastePreview.shared_perishables.map((sp) => (
                    <span
                      key={sp.ingredient}
                      className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-200"
                      title={sp.recipe_titles.join(" · ")}
                    >
                      {sp.ingredient} ({sp.count}×)
                    </span>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
                {zeroWastePreview.entries.map((ent, idx) => (
                  <div
                    key={`${ent.custom_title}-${idx}`}
                    className="p-2 rounded-lg bg-slate-900/90 border border-slate-800 space-y-1"
                  >
                    <div className="text-xs font-semibold text-slate-100 line-clamp-2">
                      {ent.recipe?.title || ent.custom_title}
                    </div>
                    {ent.recipe && (
                      <div className="text-[11px] text-slate-400">
                        {ent.recipe.total_minutes}m
                        {ent.recipe.calories ? ` · ${ent.recipe.calories} kcal` : ""}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {notice && (
        <div className="px-3.5 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center justify-between gap-2">
          <span>{notice}</span>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => onNavigateHash("#/chef/groceries")}
              className="font-semibold underline text-emerald-200"
            >
              View Groceries
            </button>
            <button type="button" onClick={() => setNotice(null)} className="text-emerald-400 hover:text-white">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}
      {error && (
        <div className="px-3.5 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} className="text-rose-400 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Primary View: Dinner Hopper */}
      {viewMode === "hopper" ? (
        <div className="space-y-5">
          {/* Quick-Add Dinner Bar */}
          <div className="relative" ref={quickBoxRef}>
            <form onSubmit={handleQuickAddFreeText} className="flex items-center gap-2">
              <div className="relative flex-1 min-w-0">
                <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  placeholder="+ Add dinner (type meal + Enter, or search vault)..."
                  value={quickQuery}
                  onFocus={() => {
                    if (quickQuery.trim()) setQuickDropdownOpen(true);
                  }}
                  onChange={(e) => {
                    setQuickQuery(e.target.value);
                    if (!e.target.value.trim()) setQuickDropdownOpen(false);
                  }}
                  className="w-full pl-9 pr-9 py-2.5 rounded-xl bg-[#0d1424] border border-slate-800 focus:border-orange-500/60 focus:outline-none text-xs sm:text-sm text-slate-100 placeholder-slate-500"
                />
                {quickLoading && (
                  <Loader2 className="w-4 h-4 text-orange-400 animate-spin absolute right-3 top-1/2 -translate-y-1/2" />
                )}
              </div>
              <button
                type="submit"
                disabled={!quickQuery.trim()}
                className="px-3 sm:px-3.5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-400 disabled:opacity-40 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition shrink-0 touch-manipulation"
              >
                <Plus className="w-4 h-4" />
                <span className="hidden sm:inline">Add Dinner</span>
                <span className="sm:hidden">Add</span>
              </button>
            </form>

            {quickDropdownOpen && quickQuery.trim() && (
              <div className="absolute left-0 right-0 mt-1.5 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl overflow-hidden z-20 max-h-80 overflow-y-auto divide-y divide-slate-800/80">
                <button
                  type="button"
                  onClick={(e) => handleQuickAddFreeText(e as unknown as React.FormEvent)}
                  className="w-full text-left px-3.5 py-2.5 text-xs hover:bg-slate-800/70 text-orange-300 font-semibold flex items-center justify-between"
                >
                  <span>Add &ldquo;{quickQuery.trim()}&rdquo; as free-text dinner</span>
                  <span className="text-[10px] text-slate-400 font-mono">Enter ↵</span>
                </button>
                {quickResults.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => handleQuickAddRecipe(r)}
                    className="w-full text-left px-3.5 py-2 hover:bg-slate-800/80 flex items-center justify-between gap-3 transition"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-slate-100 truncate">{r.title}</div>
                      <div className="text-[11px] text-slate-400">
                        {r.cuisine ? `${r.cuisine} · ` : ""}
                        {r.total_minutes}m
                        {r.calories ? ` · ${r.calories} kcal` : ""}
                      </div>
                    </div>
                    <span className="px-2 py-1 rounded-lg bg-orange-500/15 border border-orange-500/35 text-orange-200 text-[11px] font-semibold shrink-0">
                      + Hopper
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Active Hopper Grid */}
          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">Loading dinner hopper...</div>
          ) : hopper.active.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center space-y-2">
              <div className="text-sm font-semibold text-slate-200">Your Dinner Hopper is empty</div>
              <p className="text-xs text-slate-400 max-w-md mx-auto">
                Toss 4–7 dinners into the Hopper above, pick from your Go-To Rotation below, or add directly from Recipe Vault.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {hopper.active.map((entry) => {
                const rec = entry.recipe;
                const title = rec?.title || entry.custom_title || "Dinner";
                const isPinned = Boolean(entry.plan_date);
                const isSynced = Boolean(entry.groceries_synced_at);
                const pinLabel = isPinned ? formatDayLabel(entry.plan_date) : null;

                return (
                  <div
                    key={entry.id}
                    className={`bg-[#0d1424] rounded-2xl overflow-hidden flex flex-col justify-between transition border ${
                      entry.use_first
                        ? "border-amber-500/60 shadow-[0_0_0_1px_rgba(245,158,11,0.18)]"
                        : "border-slate-800 hover:border-slate-700"
                    }`}
                  >
                    <div>
                      {rec ? (
                        <div
                          onClick={() => onNavigateHash(`#/chef/vault?recipe=${rec.id}`)}
                          className="cursor-pointer"
                        >
                          <RecipeVisualHeader
                            recipe={rec}
                            heightClass="h-32"
                            badgeText={entry.use_first ? "USE FIRST" : undefined}
                          />
                        </div>
                      ) : (
                        <div className="px-4 pt-3 pb-1 flex items-center justify-between border-b border-slate-800/60 bg-slate-900/50">
                          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                            Quick Dinner Note
                          </span>
                          {entry.use_first && (
                            <span className="px-2 py-0.5 rounded-full bg-amber-500/20 border border-amber-500/40 text-[10px] font-bold text-amber-300">
                              USE FIRST
                            </span>
                          )}
                        </div>
                      )}

                      <div className="p-4 space-y-2">
                        <div className="flex items-start justify-between gap-2">
                          {rec ? (
                            <button
                              type="button"
                              onClick={() => onNavigateHash(`#/chef/vault?recipe=${rec.id}`)}
                              className="text-left text-sm font-bold text-slate-100 hover:text-orange-300 leading-snug line-clamp-2 transition"
                            >
                              {title}
                            </button>
                          ) : (
                            <div className="text-sm font-bold text-slate-100 leading-snug">{title}</div>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-400">
                          {rec?.total_minutes ? (
                            <span className="inline-flex items-center gap-1">
                              <Clock className="w-3.5 h-3.5 text-amber-400" />
                              {rec.total_minutes}m
                            </span>
                          ) : null}
                          {rec?.calories != null ? (
                            <span className="inline-flex items-center gap-1">
                              <Flame className="w-3.5 h-3.5 text-rose-400" />
                              {rec.calories} kcal
                            </span>
                          ) : null}
                          <span>{entry.servings} srv</span>
                        </div>

                        {/* Optional Pinned Date + Grocery Sync status pills */}
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          {pinLabel && (
                            <span
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-orange-500/15 border border-orange-500/35 text-[11px] font-medium text-orange-200"
                              title={
                                entry.prep_reminder_text
                                  ? `Metis reminder ${entry.prep_reminder_time || ""}: ${entry.prep_reminder_text}`
                                  : `Pinned to ${entry.plan_date}`
                              }
                            >
                              <Pin className="w-3 h-3" />
                              {pinLabel.weekday}, {pinLabel.shortDate}
                              {entry.prep_reminder_text && <Bell className="w-3 h-3 text-amber-300 ml-0.5" />}
                            </span>
                          )}

                          {entry.recipe_id != null &&
                            (isSynced ? (
                              <button
                                type="button"
                                onClick={() => handleBuildGroceries({ entry_ids: [entry.id] })}
                                title="Already on Grocery List — click to re-sync"
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/12 border border-emerald-500/30 text-[11px] text-emerald-300 hover:bg-emerald-500/20 transition"
                              >
                                <Check className="w-3 h-3" />
                                On Grocery List
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => handleBuildGroceries({ entry_ids: [entry.id] })}
                                title="Push this dinner's ingredients to Grocery List"
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-800/90 border border-slate-700 text-[11px] text-slate-300 hover:border-orange-500/40 hover:text-orange-200 transition"
                              >
                                <ShoppingCart className="w-3 h-3" />
                                Push Groceries
                              </button>
                            ))}
                        </div>
                      </div>
                    </div>

                    {/* Card Footer Actions */}
                    <div className="px-4 pb-3.5 pt-2 border-t border-slate-800/70 flex flex-wrap items-center gap-1.5">
                      {rec && (
                        <button
                          type="button"
                          onClick={() => onOpenCook(rec.id)}
                          className="px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1 transition"
                        >
                          <Play className="w-3 h-3" />
                          Cook Tonight
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => handleMarkCooked(entry)}
                        disabled={busyAction === `cook-${entry.id}`}
                        className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-xs font-semibold flex items-center gap-1 transition"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Cooked
                      </button>

                      <button
                        type="button"
                        onClick={() => handleToggleUseFirst(entry)}
                        title={entry.use_first ? "Remove Use First priority" : "Float to top (Use First)"}
                        className={`px-2 py-1.5 rounded-lg border text-xs flex items-center gap-1 transition ${
                          entry.use_first
                            ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                            : "bg-slate-900 border-slate-800 text-slate-400 hover:text-amber-300"
                        }`}
                      >
                        <Flame className="w-3.5 h-3.5" />
                        Use First
                      </button>

                      <button
                        type="button"
                        onClick={() => openPinModal(entry)}
                        title={isPinned ? "Edit pinned date / Metis reminder" : "Pin to a specific date"}
                        className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 text-xs flex items-center gap-1 transition"
                      >
                        <Pin className="w-3.5 h-3.5 text-slate-400" />
                        {isPinned ? "Date" : "Pin"}
                      </button>

                      <button
                        type="button"
                        onClick={() => handleDeleteEntry(entry.id)}
                        title="Remove from Hopper"
                        className="ml-auto p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800/70 transition"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* 1-Click Go-To Rotation Shelf */}
          {hopper.rotation.length > 0 && (
            <div className="space-y-2.5 pt-2 border-t border-slate-800/80">
              <div className="flex items-center justify-between">
                <div className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                  <Star className="w-3.5 h-3.5 text-amber-400 fill-amber-400" />
                  1-Click Go-To Rotation
                </div>
                <span className="text-[11px] text-slate-500">
                  Favorites &amp; most cooked not yet in Hopper
                </span>
              </div>
              <div className="flex gap-2.5 overflow-x-auto pb-1">
                {hopper.rotation.map((r) => (
                  <div
                    key={r.id}
                    className="min-w-[215px] max-w-[235px] shrink-0 bg-[#0d1424] border border-slate-800 hover:border-orange-500/40 rounded-xl p-3 flex flex-col justify-between gap-2 transition"
                  >
                    <div
                      onClick={() => onNavigateHash(`#/chef/vault?recipe=${r.id}`)}
                      className="cursor-pointer space-y-1"
                    >
                      <div className="text-xs font-bold text-slate-100 hover:text-orange-300 line-clamp-2 leading-snug">
                        {r.title}
                      </div>
                      <div className="text-[11px] text-slate-400 flex items-center gap-2">
                        <span>{r.total_minutes}m</span>
                        {r.cook_count > 0 && <span>· {r.cook_count}× cooked</span>}
                        {r.favorite && <Star className="w-3 h-3 text-amber-400 fill-amber-400" />}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleQuickAddRecipe(r)}
                      className="w-full py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/35 text-orange-200 text-xs font-semibold flex items-center justify-center gap-1 transition"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Hopper
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Collapsible Cooked Recently Strip */}
          {hopper.cooked_recent.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <button
                type="button"
                onClick={() => setCookedOpen((v) => !v)}
                className="w-full px-4 py-2.5 flex items-center justify-between text-xs font-semibold text-slate-300 hover:bg-slate-900/60 transition"
              >
                <span className="flex items-center gap-2">
                  <History className="w-3.5 h-3.5 text-emerald-400" />
                  Cooked Recently ({hopper.cooked_recent.length})
                </span>
                <ChevronDown
                  className={`w-4 h-4 text-slate-400 transition-transform ${cookedOpen ? "rotate-180" : ""}`}
                />
              </button>

              {cookedOpen && (
                <div className="border-t border-slate-800 divide-y divide-slate-800/70">
                  {hopper.cooked_recent.map((item) => {
                    const title = item.recipe?.title || item.custom_title || "Dinner";
                    return (
                      <div
                        key={item.id}
                        className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
                      >
                        <div className="min-w-0">
                          <span className="font-semibold text-slate-200">{title}</span>
                          {item.cooked_at && (
                            <span className="ml-2 text-[11px] text-slate-500">
                              Cooked {formatShortIsoTimestamp(item.cooked_at)}
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => handleReaddCooked(item)}
                          disabled={busyAction === `readd-${item.id}`}
                          className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-orange-200 text-[11px] font-semibold flex items-center gap-1 transition"
                        >
                          <Plus className="w-3 h-3" />
                          Re-add to Hopper
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        /* Toggleable Pinned Dates / Calendar View */
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-7 gap-3">
          {weekDays.map((ymd) => {
            const { weekday, shortDate } = formatDayLabel(ymd);
            const dayItems = entriesByDate[ymd] || [];
            const isToday = ymd === today;
            const totalCal = dayItems.reduce((acc, it) => acc + (it.recipe?.calories || 0), 0);
            return (
              <div
                key={ymd}
                className={`rounded-2xl border p-3 flex flex-col justify-between min-h-[220px] space-y-3 ${
                  isToday
                    ? "bg-orange-500/[0.06] border-orange-500/50"
                    : "bg-[#0d1424] border-slate-800"
                }`}
              >
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
                    <div>
                      <div className="text-xs font-bold uppercase tracking-wider text-slate-300">
                        {weekday} {isToday && <span className="text-orange-400">· Today</span>}
                      </div>
                      <div className="text-[11px] text-slate-500">{shortDate}</div>
                    </div>
                    {totalCal > 0 && (
                      <span className="text-[11px] text-rose-300 flex items-center gap-0.5">
                        <Flame className="w-3 h-3" />
                        {totalCal}
                      </span>
                    )}
                  </div>

                  {dayItems.length === 0 ? (
                    <div className="py-6 text-center text-[11px] text-slate-600">No pinned dinners</div>
                  ) : (
                    <div className="space-y-2">
                      {dayItems.map((item) => {
                        const title = item.recipe ? item.recipe.title : item.custom_title || "Dinner";
                        return (
                          <div
                            key={item.id}
                            className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-1.5"
                          >
                            <div className="flex items-start justify-between gap-1.5">
                              <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-slate-800 text-orange-300">
                                {item.meal_slot}
                              </span>
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => handleUnpinEntry(item.id)}
                                  title="Unpin back to Hopper"
                                  className="text-slate-500 hover:text-amber-300"
                                >
                                  <PinOff className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteEntry(item.id)}
                                  title="Remove"
                                  className="text-slate-500 hover:text-rose-400"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                            <div className="text-xs font-semibold text-slate-100 leading-snug">
                              {title}
                            </div>
                            <div className="text-[11px] text-slate-400">
                              {item.servings} srv
                              {item.recipe?.total_minutes ? ` · ${item.recipe.total_minutes}m` : ""}
                            </div>
                            {item.prep_reminder_text && (
                              <div className="text-[11px] text-amber-300 bg-amber-500/10 border border-amber-500/25 rounded px-1.5 py-1 flex items-start gap-1">
                                <Bell className="w-3 h-3 shrink-0 mt-0.5" />
                                <span>
                                  {item.prep_reminder_time ? `${item.prep_reminder_time} ` : ""}
                                  {item.prep_reminder_text}
                                </span>
                              </div>
                            )}
                            <div className="flex items-center gap-1 pt-0.5">
                              {item.recipe && (
                                <button
                                  type="button"
                                  onClick={() => onOpenCook(item.recipe!.id)}
                                  className="flex-1 py-1 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 text-orange-200 text-[11px] font-semibold flex items-center justify-center gap-1"
                                >
                                  <Play className="w-3 h-3" /> Cook
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => handleMarkCooked(item)}
                                className="px-2 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 text-[11px] font-semibold"
                                title="Mark cooked"
                              >
                                ✓
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => handleOpenAddCalendar(ymd)}
                  className="w-full py-1.5 rounded-xl border border-dashed border-slate-700 hover:border-orange-500/50 text-xs text-slate-400 hover:text-orange-300 flex items-center justify-center gap-1 transition"
                >
                  <Plus className="w-3.5 h-3.5" /> Pin Dinner
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Pin Date + Metis Reminder Modal */}
      {pinningEntry && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleSavePinModal}
            className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-md w-full p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-100 truncate pr-2">
                Pin Date · {pinningEntry.recipe?.title || pinningEntry.custom_title}
              </h3>
              <button type="button" onClick={() => setPinningEntry(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Target Date</label>
                <input
                  type="date"
                  value={pinDate}
                  onChange={(e) => setPinDate(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Servings</label>
                <input
                  type="number"
                  min={1}
                  max={48}
                  value={pinServings}
                  onChange={(e) => setPinServings(Math.max(1, Number(e.target.value) || 4))}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
            </div>

            <div className="border-t border-slate-800 pt-3 space-y-2">
              <div className="text-xs font-semibold text-amber-300 flex items-center gap-1.5">
                <Bell className="w-3.5 h-3.5" />
                Metis Prep / Thaw Nudge (Optional)
              </div>
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="time"
                  value={pinRemTime}
                  onChange={(e) => setPinRemTime(e.target.value)}
                  className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
                <input
                  type="text"
                  placeholder="e.g. Pull short ribs to thaw"
                  value={pinRemText}
                  onChange={(e) => setPinRemText(e.target.value)}
                  className="col-span-2 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              {pinningEntry.plan_date ? (
                <button
                  type="button"
                  onClick={() => handleUnpinEntry(pinningEntry.id)}
                  className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-amber-300 flex items-center gap-1"
                >
                  <PinOff className="w-3.5 h-3.5" />
                  Unpin Date
                </button>
              ) : (
                <span />
              )}
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPinningEntry(null)}
                  className="px-3.5 py-2 rounded-lg bg-slate-800 text-xs text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs"
                >
                  Save Pin
                </button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* Calendar View Add Meal Modal */}
      {addingDate && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateCalendarEntry}
            className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-md w-full p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-100">
                Pin Dinner · {addingDate}
              </h3>
              <button type="button" onClick={() => setAddingDate(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Slot</label>
                <select
                  value={mealSlot}
                  onChange={(e) => setMealSlot(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                >
                  <option value="dinner">Dinner</option>
                  <option value="lunch">Lunch</option>
                  <option value="breakfast">Breakfast</option>
                  <option value="prep">Weekend Prep</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Servings</label>
                <input
                  type="number"
                  min={1}
                  max={24}
                  value={servings}
                  onChange={(e) => setServings(Math.max(1, Number(e.target.value) || 4))}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="block text-xs text-slate-400">Search Recipe Vault or Custom Meal</label>
                {selectedRecipeId && (
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedRecipeId("");
                      setSelectedRecipeTitle("");
                    }}
                    className="text-[11px] text-orange-300 hover:underline"
                  >
                    Switch to Custom Meal
                  </button>
                )}
              </div>
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Type dish, ingredient, or cuisine..."
                  value={pickerQuery}
                  onChange={(e) => setPickerQuery(e.target.value)}
                  className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
              {selectedRecipeId && (
                <div className="px-2.5 py-1.5 rounded-lg bg-orange-500/15 border border-orange-500/35 text-xs text-orange-200 font-medium truncate">
                  Selected: {selectedRecipeTitle}
                </div>
              )}
              <div className="max-h-40 overflow-y-auto divide-y divide-slate-800/80 rounded-lg border border-slate-800 bg-slate-950/70">
                {pickerLoading ? (
                  <div className="p-3 text-center text-[11px] text-slate-400">Searching recipes...</div>
                ) : pickerResults.length === 0 ? (
                  <div className="p-3 text-center text-[11px] text-slate-500">No matches — enter a custom meal below.</div>
                ) : (
                  pickerResults.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => {
                        setSelectedRecipeId(String(r.id));
                        setSelectedRecipeTitle(r.title);
                      }}
                      className={`w-full text-left px-2.5 py-1.5 text-xs flex items-center justify-between gap-2 transition ${
                        selectedRecipeId === String(r.id)
                          ? "bg-orange-500/20 text-orange-200"
                          : "hover:bg-slate-900 text-slate-200"
                      }`}
                    >
                      <span className="truncate font-medium">{r.title}</span>
                      <span className="text-[10px] text-slate-400 shrink-0">
                        {r.total_minutes}m{r.calories ? ` · ${r.calories} kcal` : ""}
                      </span>
                    </button>
                  ))
                )}
              </div>
            </div>

            {!selectedRecipeId && (
              <div>
                <label className="block text-xs text-slate-400 mb-1">Custom Meal Title</label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Grilled Ribeyes & Baked Potatoes"
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
            )}

            <div className="border-t border-slate-800 pt-3 space-y-2">
              <div className="text-xs font-semibold text-amber-300 flex items-center gap-1.5">
                <Bell className="w-3.5 h-3.5" />
                Metis Prep / Thaw Nudge (Optional)
              </div>
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="time"
                  value={remTime}
                  onChange={(e) => setRemTime(e.target.value)}
                  className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
                <input
                  type="text"
                  placeholder="e.g. Pull short ribs from fridge"
                  value={remText}
                  onChange={(e) => setRemText(e.target.value)}
                  className="col-span-2 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setAddingDate(null)}
                className="px-3.5 py-2 rounded-lg bg-slate-800 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs"
              >
                Pin to Date
              </button>
            </div>
          </form>
        </div>
      )}

      <PostCookPantryModal
        open={Boolean(postCookTarget)}
        recipeId={postCookTarget?.recipeId ?? null}
        recipeTitle={postCookTarget?.title ?? ""}
        servings={postCookTarget?.servings}
        onClose={() => setPostCookTarget(null)}
        onCompleted={(summary) => setNotice(summary)}
      />
    </div>
  );
};
