import React, { useEffect, useState } from "react";
import {
  Calendar,
  Camera,
  ChefHat,
  Clock,
  Compass,
  Dices,
  Flame,
  Heart,
  Loader2,
  Plus,
  Settings2,
  Sparkles,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import type {
  ChefSettings,
  DiscoveryShelf,
  RecipeItem,
  TonightAiSuggestion,
  TonightVaultMatch,
} from "../types";
import { todayLocalYmd } from "../utils";

interface Props {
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
  onOpenCook,
  onOpenRecipe,
  onNavigateHash,
}) => {
  const [ingredients, setIngredients] = useState<string[]>([]);
  const [chipInput, setChipInput] = useState("");
  const [mood, setMood] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [maxMinutes, setMaxMinutes] = useState<string>("");
  const [maxCalories, setMaxCalories] = useState<string>("");
  const [minProtein, setMinProtein] = useState<string>("");
  const [usePantry, setUsePantry] = useState(true);
  const [searchedCount, setSearchedCount] = useState<number>(0);
  const [vaultMatches, setVaultMatches] = useState<TonightVaultMatch[]>([]);
  const [aiSuggestions, setAiSuggestions] = useState<TonightAiSuggestion[]>([]);
  const [modelUsed, setModelUsed] = useState<string | null>(null);
  const [aiError, setAiError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanningPhoto, setScanningPhoto] = useState(false);
  const [buildingTitle, setBuildingTitle] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [shelves, setShelves] = useState<DiscoveryShelf[]>([]);
  const [activeShelfId, setActiveShelfId] = useState<string>("weeknight_30");
  const [roulettePicks, setRoulettePicks] = useState<RecipeItem[]>([]);
  const [rouletteBusy, setRouletteBusy] = useState(false);

  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<ChefSettings>({
    default_servings: 4,
    dietary_notes: "",
    equipment: [],
    pantry_staples: [],
  });
  const [gearInput, setGearInput] = useState("");
  const [pantryInput, setPantryInput] = useState("");
  const [savingSettings, setSavingSettings] = useState(false);

  useEffect(() => {
    chefApi
      .getSettings()
      .then(setSettings)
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
  }, []);

  const addChip = (raw: string) => {
    const clean = raw.trim().toLowerCase();
    if (!clean) return;
    setIngredients((prev) => (prev.includes(clean) ? prev : [...prev, clean]));
  };

  const removeChip = (target: string) => {
    setIngredients((prev) => prev.filter((x) => x !== target));
  };

  const handleFindDinner = async (includeAi = true) => {
    setLoading(true);
    setAiError(null);
    setNotice(null);
    try {
      const res = await chefApi.matchTonight({
        ingredients,
        mood,
        cuisine: cuisine.trim(),
        max_minutes: maxMinutes ? Number(maxMinutes) : null,
        max_calories: maxCalories ? Number(maxCalories) : null,
        min_protein: minProtein ? Number(minProtein) : null,
        use_pantry: usePantry,
        include_ai: includeAi,
      });
      setVaultMatches(res.vault_matches);
      if (res.searched_count) setSearchedCount(res.searched_count);
      setAiSuggestions(res.ai_suggestions);
      setModelUsed(res.model_used || null);
      if (res.ai_error) setAiError(res.ai_error);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed to match recipes");
    } finally {
      setLoading(false);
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
      setNotice(`Saved "${saved.title}" to Vault!`);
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
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed to build full recipe");
    } finally {
      setBuildingTitle(null);
    }
  };

  const handlePlanTonight = async (recipeId: number, title: string) => {
    try {
      await chefApi.createMealPlanEntry({
        plan_date: todayLocalYmd(),
        meal_slot: "dinner",
        recipe_id: recipeId,
        servings: settings.default_servings,
      });
      setNotice(`Planned "${title}" for tonight!`);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not schedule meal");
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

        {/* Quick staple chips */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-slate-500 mr-1">Quick add:</span>
          {STAPLE_CHIPS.map((s) => {
            const active = ingredients.includes(s);
            return (
              <button
                key={s}
                type="button"
                onClick={() => (active ? removeChip(s) : addChip(s))}
                className={`px-2 py-0.5 rounded-md text-[11px] border transition ${
                  active
                    ? "bg-orange-500/20 border-orange-500/40 text-orange-200"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                }`}
              >
                {active ? `✓ ${s}` : `+ ${s}`}
              </button>
            );
          })}
        </div>

        {/* Craving / Constraints & Actions */}
        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 pt-1">
          <input
            type="text"
            placeholder="Mood or craving (e.g. cozy skillet pasta, crisp high-protein)..."
            value={mood}
            onChange={(e) => setMood(e.target.value)}
            className="sm:col-span-4 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500"
          />
          <input
            type="text"
            placeholder="Cuisine (Italian, Asian...)"
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            className="sm:col-span-2 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500"
          />
          <input
            type="number"
            min={5}
            placeholder="Max min"
            value={maxMinutes}
            onChange={(e) => setMaxMinutes(e.target.value)}
            className="sm:col-span-1 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500"
          />
          <input
            type="number"
            min={100}
            step={50}
            placeholder="Max kcal"
            value={maxCalories}
            onChange={(e) => setMaxCalories(e.target.value)}
            className="sm:col-span-1 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500"
          />
          <input
            type="number"
            min={5}
            step={5}
            placeholder="Min g prot"
            value={minProtein}
            onChange={(e) => setMinProtein(e.target.value)}
            className="sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500"
          />
          <button
            type="button"
            onClick={() => handleFindDinner(true)}
            disabled={loading}
            className="sm:col-span-2 px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-sm flex items-center justify-center gap-1.5 transition disabled:opacity-60"
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
            {loading ? "Thinking..." : "Pitch Dinners"}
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
              onClick={handleSpinRoulette}
              disabled={rouletteBusy}
              className="px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 font-semibold flex items-center gap-1.5"
            >
              {rouletteBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Dices className="w-3.5 h-3.5" />}
              Spin the Wheel
            </button>
          </div>
          <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={usePantry}
              onChange={(e) => setUsePantry(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 text-orange-500"
            />
            <span>Use Pantry Staples ({(settings.pantry_staples || []).length})</span>
          </label>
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
                className="bg-[#0d1424] border border-amber-500/30 rounded-2xl p-4 flex flex-col justify-between space-y-3"
              >
                <div className="space-y-1.5">
                  <button
                    type="button"
                    onClick={() => onOpenRecipe(r.id)}
                    className="text-left font-bold text-sm text-slate-100 hover:text-amber-300 leading-snug"
                  >
                    {r.title}
                  </button>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                    {r.cuisine && <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">{r.cuisine}</span>}
                    <span>{r.total_minutes}m</span>
                    {r.calories != null && <span>{r.calories} kcal</span>}
                    {r.protein_g != null && <span className="text-emerald-300">{r.protein_g}g P</span>}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onOpenCook(r.id)}
                    className="flex-1 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs"
                  >
                    Cook This
                  </button>
                  <button
                    type="button"
                    onClick={() => handlePlanTonight(r.id, r.title)}
                    className="px-2.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs"
                  >
                    <Calendar className="w-3.5 h-3.5" />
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
                className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/40 rounded-2xl p-4 flex flex-col justify-between space-y-3 transition"
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenRecipe(recipe.id)}
                      className="text-left font-bold text-sm text-slate-100 hover:text-orange-300 leading-snug"
                    >
                      {recipe.title}
                    </button>
                    {recipe.favorite && <Heart className="w-4 h-4 text-rose-400 fill-rose-400 shrink-0" />}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                    {ingredients.length > 0 && (
                      <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-semibold">
                        {match_pct}% match
                      </span>
                    )}
                    {recipe.cuisine && <span className="text-cyan-300/90">{recipe.cuisine}</span>}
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

                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => onOpenCook(recipe.id)}
                    className="flex-1 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs transition"
                  >
                    Cook Now
                  </button>
                  <button
                    type="button"
                    onClick={() => handlePlanTonight(recipe.id, recipe.title)}
                    className="px-2.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs transition"
                    title="Plan for tonight"
                  >
                    <Calendar className="w-3.5 h-3.5" />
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
                  className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/35 rounded-xl p-3.5 flex flex-col justify-between space-y-2.5"
                >
                  <div className="space-y-1">
                    <button
                      type="button"
                      onClick={() => onOpenRecipe(r.id)}
                      className="text-left font-semibold text-sm text-slate-100 hover:text-orange-300 leading-snug line-clamp-2"
                    >
                      {r.title}
                    </button>
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                      {r.source_domain && <span className="text-orange-300/90">{r.source_domain}</span>}
                      {r.cuisine && <span className="text-cyan-300/90">{r.cuisine}</span>}
                      <span>{r.total_minutes}m</span>
                      {r.calories != null && <span>{r.calories} kcal</span>}
                      {r.protein_g != null && <span className="text-emerald-300">{r.protein_g}g P</span>}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenCook(r.id)}
                      className="flex-1 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/35 text-orange-200 text-xs font-semibold"
                    >
                      Cook Now
                    </button>
                    <button
                      type="button"
                      onClick={() => handlePlanTonight(r.id, r.title)}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs"
                      title="Plan for tonight"
                    >
                      <Calendar className="w-3.5 h-3.5" />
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
