import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bell,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Flame,
  Loader2,
  Play,
  Plus,
  Search,
  ShoppingCart,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import type { MealPlanEntryItem, RecipeItem, ZeroWastePlanResponse } from "../types";
import { addDaysYmd, todayLocalYmd } from "../utils";

interface Props {
  onOpenCook: (recipeId: number) => void;
  onNavigateHash: (hash: string) => void;
}

function getWeekMonday(ymd: string): string {
  const [y, m, d] = ymd.split("-").map(Number);
  const dt = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
  const day = dt.getUTCDay(); // 0=Sun .. 6=Sat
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

export const MealPlanPage: React.FC<Props> = ({ onOpenCook, onNavigateHash }) => {
  const [weekStart, setWeekStart] = useState<string>(() => getWeekMonday(todayLocalYmd()));
  const [entries, setEntries] = useState<MealPlanEntryItem[]>([]);
  const [recipes, setRecipes] = useState<RecipeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [prefsPrompt, setPrefsPrompt] = useState("");
  const [zeroWastePreview, setZeroWastePreview] = useState<ZeroWastePlanResponse | null>(null);

  // Add meal modal state (fast async search across 83k recipes)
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
      const [planRows, recs] = await Promise.all([
        chefApi.listMealPlan(weekStart, weekEnd),
        chefApi.listRecipes({ limit: 25 }),
      ]);
      setEntries(planRows);
      setRecipes(recs);
      setPickerResults(recs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load meal plan");
    } finally {
      setLoading(false);
    }
  }, [weekStart, weekEnd]);

  useEffect(() => {
    loadData();
  }, [loadData]);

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
    for (const e of entries) {
      (map[e.plan_date] ||= []).push(e);
    }
    return map;
  }, [entries, weekDays]);

  const handleOpenAdd = (dateStr: string) => {
    setAddingDate(dateStr);
    setPickerQuery("");
    setPickerResults(recipes);
    setSelectedRecipeId("");
    setSelectedRecipeTitle("");
    setCustomTitle("");
    setMealSlot("dinner");
    setServings(4);
    setRemTime("");
    setRemText("");
  };

  const handleCreateEntry = async (e: React.FormEvent) => {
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

  const handleDeleteEntry = async (id: number) => {
    await chefApi.deleteMealPlanEntry(id);
    setEntries((prev) => prev.filter((x) => x.id !== id));
  };

  const handleBuildGroceries = async () => {
    setBusyAction("groceries");
    setError(null);
    setNotice(null);
    try {
      const res = await chefApi.mealPlanToGroceries(weekStart, weekEnd, false);
      setNotice(
        `Consolidated ${res.recipes_processed} recipe(s) (${res.ingredients_added} ingredient lines) into Grocery List.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sync groceries");
    } finally {
      setBusyAction(null);
    }
  };

  const handleAutofill = async () => {
    setBusyAction("autofill");
    setError(null);
    setNotice(null);
    try {
      const res = await chefApi.autofillMealPlan(weekStart, 5, prefsPrompt);
      for (const item of res.entries) {
        await chefApi.createMealPlanEntry(item);
      }
      setNotice(`AI scheduled ${res.entries.length} dinners (${res.model_used}).`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI autofill failed");
    } finally {
      setBusyAction(null);
    }
  };

  const handleZeroWastePreview = async () => {
    setBusyAction("zerowaste");
    setError(null);
    setNotice(null);
    try {
      const preferred = prefsPrompt
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await chefApi.buildZeroWastePlan({
        start_date: weekStart,
        days: 5,
        preferred_ingredients: preferred,
      });
      setZeroWastePreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Zero-waste planner failed");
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
          plan_date: item.plan_date,
          meal_slot: item.meal_slot,
          recipe_id: item.recipe_id,
          custom_title: item.custom_title,
          servings: item.servings,
          prep_reminder_time: item.prep_reminder_time,
          prep_reminder_text: item.prep_reminder_text,
          notes: item.notes,
        });
      }
      const msg = zeroWastePreview.savings_summary;
      setZeroWastePreview(null);
      setNotice(msg);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed applying zero-waste week");
    } finally {
      setBusyAction(null);
    }
  };

  const today = todayLocalYmd();

  return (
    <div className="space-y-5">
      {/* Header & Week Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-100 flex items-center gap-2.5">
            <Calendar className="w-6 h-6 text-orange-400" />
            Weekly Meal Plan
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            Schedule dinners, attach Metis thaw/prep reminders, and push the whole week into your aisle-grouped Grocery List.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <button
              type="button"
              onClick={() => setWeekStart((w) => addDaysYmd(w, -7))}
              className="p-2 hover:bg-slate-800 text-slate-300"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setWeekStart(getWeekMonday(todayLocalYmd()))}
              className="px-3 py-1.5 text-xs font-medium text-slate-200 hover:text-orange-300"
            >
              {weekStart} → {weekEnd}
            </button>
            <button
              type="button"
              onClick={() => setWeekStart((w) => addDaysYmd(w, 7))}
              className="p-2 hover:bg-slate-800 text-slate-300"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={handleBuildGroceries}
            disabled={busyAction === "groceries"}
            className="px-3.5 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition"
          >
            {busyAction === "groceries" ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <ShoppingCart className="w-4 h-4" />
            )}
            Build Grocery List from Week
          </button>
        </div>
      </div>

      {/* AI Autofill strip */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-2">
        <Sparkles className="w-4 h-4 text-orange-400 shrink-0" />
        <input
          type="text"
          placeholder="Optional week theme (e.g. fast Mon-Wed, cozy Dutch oven Friday, keep under 650 kcal)..."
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
          {busyAction === "autofill" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
          Auto-Fill Mon–Fri (AI)
        </button>
        <button
          type="button"
          onClick={handleZeroWastePreview}
          disabled={Boolean(busyAction)}
          className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-xs font-semibold flex items-center gap-1.5"
        >
          {busyAction === "zerowaste" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
          Zero-Waste Week (Shared Perishables)
        </button>
        <button
          type="button"
          onClick={() => onNavigateHash("#/chef/groceries")}
          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
        >
          Open Grocery List →
        </button>
      </div>

      {/* Zero-Waste Preview Banner */}
      {zeroWastePreview && (
        <div className="bg-[#0d1424] border border-emerald-500/35 rounded-2xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-bold text-emerald-300">Zero-Waste Dinner Lineup Preview</div>
              <div className="text-xs text-slate-300">{zeroWastePreview.savings_summary}</div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleApplyZeroWaste}
                disabled={busyAction === "apply_zw"}
                className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs"
              >
                {busyAction === "apply_zw" ? "Applying..." : "Apply Whole Week"}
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
            {zeroWastePreview.entries.map((ent) => (
              <div key={ent.plan_date} className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-1">
                <div className="text-[10px] font-mono text-slate-400">{ent.plan_date}</div>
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

      {notice && (
        <div className="px-3.5 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center justify-between gap-2">
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/groceries")}
            className="font-semibold underline text-emerald-200"
          >
            View Groceries
          </button>
        </div>
      )}
      {error && (
        <div className="px-3.5 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* 7-Day Grid */}
      {loading ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading meal plan...</div>
      ) : (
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
                    <div className="py-6 text-center text-[11px] text-slate-600">No meals planned</div>
                  ) : (
                    <div className="space-y-2">
                      {dayItems.map((item) => {
                        const title = item.recipe ? item.recipe.title : item.custom_title || "Meal";
                        return (
                          <div
                            key={item.id}
                            className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-1.5"
                          >
                            <div className="flex items-start justify-between gap-1.5">
                              <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-slate-800 text-orange-300">
                                {item.meal_slot}
                              </span>
                              <button
                                type="button"
                                onClick={() => handleDeleteEntry(item.id)}
                                className="text-slate-500 hover:text-rose-400"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                            {item.recipe?.image_url && !item.recipe.image_url.toLowerCase().includes("og-default") && (
                              <div className="-mx-2.5 -mt-1 mb-1 h-20 overflow-hidden rounded-lg bg-slate-950 relative">
                                <img
                                  src={item.recipe.image_url}
                                  alt={title}
                                  loading="lazy"
                                  onError={(e) => {
                                    (e.currentTarget.parentElement as HTMLElement | null)?.classList.add("hidden");
                                  }}
                                  className="w-full h-full object-cover"
                                />
                              </div>
                            )}
                            <div className="text-xs font-semibold text-slate-100 leading-snug">
                              {title}
                            </div>
                            <div className="text-[11px] text-slate-400">
                              {item.servings} servings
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
                            {item.recipe && (
                              <button
                                type="button"
                                onClick={() => onOpenCook(item.recipe!.id)}
                                className="w-full mt-1 py-1 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 text-orange-200 text-[11px] font-semibold flex items-center justify-center gap-1"
                              >
                                <Play className="w-3 h-3" /> Cook Mode
                              </button>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => handleOpenAdd(ymd)}
                  className="w-full py-1.5 rounded-xl border border-dashed border-slate-700 hover:border-orange-500/50 text-xs text-slate-400 hover:text-orange-300 flex items-center justify-center gap-1 transition"
                >
                  <Plus className="w-3.5 h-3.5" /> Add Meal
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Add Meal Modal */}
      {addingDate && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateEntry}
            className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-md w-full p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-100">
                Schedule Meal · {addingDate}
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
                <label className="block text-xs text-slate-400">Search 83k+ Library or Custom Meal</label>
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
                Save to Plan
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
