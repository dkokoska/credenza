import React, { useState } from "react";
import {
  Camera,
  FilePenLine,
  Globe,
  Loader2,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  Youtube,
} from "lucide-react";
import { chefApi } from "../api";
import type { RecipeDraft } from "../types";
import { AISLE_ORDER } from "../utils";

interface Props {
  onSaved: (recipeId: number, openCook: boolean) => void;
}

type ImportMode = "url" | "photo" | "youtube" | "ai";

function emptyDraft(): RecipeDraft {
  return {
    title: "",
    subtitle: "",
    description: "",
    cuisine: "",
    category: "Dinner",
    servings: 4,
    prep_minutes: 15,
    cook_minutes: 25,
    ingredients: [{ amount: 1, unit: "tbsp", item: "olive oil", prep: "", aisle: "Spices & Oils" }],
    steps: [{ step_num: 1, instruction: "", duration_sec: null, tip: "" }],
    tags: [],
    equipment: [],
    calories: null,
    protein_g: null,
    carbs_g: null,
    fat_g: null,
    source_type: "manual",
    source_url: "",
    image_url: "",
    notes: "",
  };
}

export const ImportRecipePage: React.FC<Props> = ({ onSaved }) => {
  const [mode, setMode] = useState<ImportMode>("url");
  const [urlInput, setUrlInput] = useState("");
  const [ytInput, setYtInput] = useState("");
  const [aiPrompt, setAiPrompt] = useState("");
  const [draft, setDraft] = useState<RecipeDraft | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleExtractUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!urlInput.trim()) return;
    setExtracting(true);
    setError(null);
    try {
      const res = await chefApi.importFromUrl(urlInput.trim());
      setDraft(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed importing URL");
    } finally {
      setExtracting(false);
    }
  };

  const handleExtractYouTube = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ytInput.trim()) return;
    setExtracting(true);
    setError(null);
    try {
      const res = await chefApi.importFromYouTube(ytInput.trim());
      setDraft(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed importing YouTube recipe");
    } finally {
      setExtracting(false);
    }
  };

  const handleExtractPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setExtracting(true);
    setError(null);
    try {
      const res = await chefApi.importFromPhoto(file);
      setDraft(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed OCR scanning photo");
    } finally {
      setExtracting(false);
    }
  };

  const handleAiGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aiPrompt.trim()) return;
    setExtracting(true);
    setError(null);
    try {
      const res = await chefApi.generateRecipe({ prompt: aiPrompt.trim() });
      setDraft(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed generating AI recipe");
    } finally {
      setExtracting(false);
    }
  };

  const handleSave = async (openCook: boolean) => {
    if (!draft || !draft.title.trim()) {
      setError("Recipe title is required.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const cleanPayload: RecipeDraft = {
        ...draft,
        ingredients: draft.ingredients.filter((i) => i.item.trim()),
        steps: draft.steps
          .filter((s) => s.instruction.trim())
          .map((s, idx) => ({ ...s, step_num: idx + 1 })),
      };
      const saved = await chefApi.createRecipe(cleanPayload);
      onSaved(saved.id, openCook);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save recipe");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-100 flex items-center gap-2.5">
          <Upload className="w-6 h-6 text-orange-400" />
          Add &amp; Import Recipe
        </h1>
        <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
          Pull clean recipes from any website (no life stories), snap a cookbook page with Gemma 4 Vision, extract from YouTube, or generate from scratch.
        </p>
      </div>

      {/* Mode Switcher */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {[
          { id: "url" as const, label: "Web URL", icon: <Globe className="w-4 h-4" /> },
          { id: "photo" as const, label: "Photo / Cookbook OCR", icon: <Camera className="w-4 h-4" /> },
          { id: "youtube" as const, label: "YouTube Video", icon: <Youtube className="w-4 h-4" /> },
          { id: "ai" as const, label: "AI Chef / Manual", icon: <Sparkles className="w-4 h-4" /> },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => {
              setMode(t.id);
              setError(null);
            }}
            className={`px-3 py-2.5 rounded-xl border text-xs font-semibold flex items-center justify-center gap-2 transition ${
              mode === t.id
                ? "bg-orange-500/15 border-orange-500/45 text-orange-200"
                : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            {t.icon}
            {t.label}
          </button>
        ))}
      </div>

      {/* Importer Forms */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
        {mode === "url" && (
          <form onSubmit={handleExtractUrl} className="space-y-3">
            <label className="block text-xs font-medium text-slate-300">
              Recipe Webpage URL (strips blog fluff via Schema.org JSON-LD + AI cleanup)
            </label>
            <div className="flex flex-wrap gap-2">
              <input
                type="url"
                required
                placeholder="https://www.seriouseats.com/..."
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                className="flex-1 min-w-[240px] px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
              />
              <button
                type="submit"
                disabled={extracting}
                className="px-5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
              >
                {extracting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Globe className="w-4 h-4" />}
                {extracting ? "Extracting..." : "Extract Recipe"}
              </button>
            </div>
          </form>
        )}

        {mode === "photo" && (
          <div className="space-y-3">
            <p className="text-xs text-slate-300">
              Snap or upload a photo of a cookbook page, handwritten recipe card, or magazine clipping. Runs local Gemma 4 Vision OCR first when enabled.
            </p>
            <label className="cursor-pointer border-2 border-dashed border-slate-700 hover:border-orange-500/50 rounded-2xl p-8 flex flex-col items-center justify-center gap-2 text-center transition">
              {extracting ? (
                <Loader2 className="w-8 h-8 text-orange-400 animate-spin" />
              ) : (
                <Camera className="w-8 h-8 text-orange-400" />
              )}
              <span className="text-sm font-semibold text-slate-200">
                {extracting ? "Reading recipe from photo..." : "Click to upload or take photo"}
              </span>
              <span className="text-xs text-slate-500">JPEG, PNG, WebP, or HEIC</span>
              <input
                type="file"
                accept="image/*"
                capture="environment"
                onChange={handleExtractPhoto}
                className="hidden"
              />
            </label>
          </div>
        )}

        {mode === "youtube" && (
          <form onSubmit={handleExtractYouTube} className="space-y-3">
            <label className="block text-xs font-medium text-slate-300">
              YouTube Cooking Video URL or ID (turns video transcript into structured ingredients + timed steps)
            </label>
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                required
                placeholder="https://www.youtube.com/watch?v=..."
                value={ytInput}
                onChange={(e) => setYtInput(e.target.value)}
                className="flex-1 min-w-[240px] px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
              />
              <button
                type="submit"
                disabled={extracting}
                className="px-5 py-2.5 rounded-xl bg-rose-500 hover:bg-rose-400 text-white font-bold text-xs flex items-center gap-1.5"
              >
                {extracting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Youtube className="w-4 h-4" />}
                {extracting ? "Transcribing..." : "Extract from Video"}
              </button>
            </div>
          </form>
        )}

        {mode === "ai" && (
          <div className="space-y-3">
            <form onSubmit={handleAiGenerate} className="space-y-2.5">
              <label className="block text-xs font-medium text-slate-300">
                Describe any dish to create from scratch (calibrated for 4 servings &amp; high-end kitchen gear)
              </label>
              <div className="flex flex-wrap gap-2">
                <input
                  type="text"
                  placeholder="e.g. Cast-iron crispy pork chops with apple cider sage glaze in 30 min..."
                  value={aiPrompt}
                  onChange={(e) => setAiPrompt(e.target.value)}
                  className="flex-1 min-w-[240px] px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
                />
                <button
                  type="submit"
                  disabled={extracting}
                  className="px-5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
                >
                  {extracting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                  {extracting ? "Creating..." : "Draft With AI"}
                </button>
              </div>
            </form>
            <div className="pt-1 flex justify-end">
              <button
                type="button"
                onClick={() => setDraft(emptyDraft())}
                className="text-xs text-slate-400 hover:text-orange-300 flex items-center gap-1"
              >
                <FilePenLine className="w-3.5 h-3.5" /> Start blank manual form instead
              </button>
            </div>
          </div>
        )}

        {error && (
          <div className="px-3.5 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Editable Review Form */}
      {draft && (
        <div className="bg-[#0d1424] border border-orange-500/30 rounded-2xl p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div>
              <h2 className="text-base font-bold text-orange-300">Review &amp; Save Recipe</h2>
              {draft.model_used && (
                <span className="text-[11px] font-mono text-slate-400">Extracted via {draft.model_used}</span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handleSave(false)}
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100"
              >
                {saving ? "Saving..." : "Save to Vault"}
              </button>
              <button
                type="button"
                onClick={() => handleSave(true)}
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 text-slate-950 text-xs font-bold"
              >
                Save &amp; Cook Now
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
            <div className="sm:col-span-6">
              <label className="block text-[11px] text-slate-400 mb-1">Title</label>
              <input
                type="text"
                value={draft.title}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-sm text-slate-100 font-semibold"
              />
            </div>
            <div className="sm:col-span-3">
              <label className="block text-[11px] text-slate-400 mb-1">Cuisine</label>
              <input
                type="text"
                value={draft.cuisine}
                onChange={(e) => setDraft({ ...draft, cuisine: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div className="sm:col-span-3">
              <label className="block text-[11px] text-slate-400 mb-1">Category</label>
              <select
                value={draft.category}
                onChange={(e) => setDraft({ ...draft, category: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              >
                {["Dinner", "Lunch", "Breakfast", "Side", "Sauce", "Dessert"].map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-7 gap-2.5">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Servings</label>
              <input
                type="number"
                value={draft.servings}
                onChange={(e) => setDraft({ ...draft, servings: Math.max(1, Number(e.target.value) || 4) })}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Prep (m)</label>
              <input
                type="number"
                value={draft.prep_minutes}
                onChange={(e) => setDraft({ ...draft, prep_minutes: Number(e.target.value) || 0 })}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Cook (m)</label>
              <input
                type="number"
                value={draft.cook_minutes}
                onChange={(e) => setDraft({ ...draft, cook_minutes: Number(e.target.value) || 0 })}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Calories</label>
              <input
                type="number"
                value={draft.calories ?? ""}
                onChange={(e) =>
                  setDraft({ ...draft, calories: e.target.value ? Number(e.target.value) : null })
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Protein (g)</label>
              <input
                type="number"
                value={draft.protein_g ?? ""}
                onChange={(e) =>
                  setDraft({ ...draft, protein_g: e.target.value ? Number(e.target.value) : null })
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Carbs (g)</label>
              <input
                type="number"
                value={draft.carbs_g ?? ""}
                onChange={(e) =>
                  setDraft({ ...draft, carbs_g: e.target.value ? Number(e.target.value) : null })
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Fat (g)</label>
              <input
                type="number"
                value={draft.fat_g ?? ""}
                onChange={(e) =>
                  setDraft({ ...draft, fat_g: e.target.value ? Number(e.target.value) : null })
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
              />
            </div>
          </div>

          {/* Ingredients Editor */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-orange-300">
                Ingredients ({draft.ingredients.length})
              </span>
              <button
                type="button"
                onClick={() =>
                  setDraft({
                    ...draft,
                    ingredients: [
                      ...draft.ingredients,
                      { amount: null, unit: "", item: "", prep: "", aisle: "Other" },
                    ],
                  })
                }
                className="text-xs text-orange-300 flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" /> Add Ingredient
              </button>
            </div>
            <div className="space-y-1.5">
              {draft.ingredients.map((ing, idx) => (
                <div key={idx} className="grid grid-cols-12 gap-1.5 items-center">
                  <input
                    type="number"
                    step="any"
                    placeholder="Qty"
                    value={ing.amount ?? ""}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, amount: e.target.value ? Number(e.target.value) : null };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-2 px-2 py-1.5 rounded bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <input
                    type="text"
                    placeholder="Unit"
                    value={ing.unit}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, unit: e.target.value };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-2 px-2 py-1.5 rounded bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <input
                    type="text"
                    placeholder="Ingredient name"
                    value={ing.item}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, item: e.target.value };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-4 px-2 py-1.5 rounded bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <select
                    value={ing.aisle}
                    onChange={(e) => {
                      const next = [...draft.ingredients];
                      next[idx] = { ...ing, aisle: e.target.value };
                      setDraft({ ...draft, ingredients: next });
                    }}
                    className="col-span-3 px-2 py-1.5 rounded bg-slate-900 border border-slate-800 text-xs text-slate-200"
                  >
                    {AISLE_ORDER.map((a) => (
                      <option key={a} value={a}>
                        {a}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        ingredients: draft.ingredients.filter((_, i) => i !== idx),
                      })
                    }
                    className="col-span-1 flex justify-center text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Steps Editor */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-orange-300">
                Steps ({draft.steps.length})
              </span>
              <button
                type="button"
                onClick={() =>
                  setDraft({
                    ...draft,
                    steps: [
                      ...draft.steps,
                      { step_num: draft.steps.length + 1, instruction: "", duration_sec: null, tip: "" },
                    ],
                  })
                }
                className="text-xs text-orange-300 flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" /> Add Step
              </button>
            </div>
            <div className="space-y-2">
              {draft.steps.map((st, idx) => (
                <div key={idx} className="flex items-start gap-2">
                  <span className="text-xs font-bold text-orange-400 pt-2 w-6 shrink-0">
                    {idx + 1}.
                  </span>
                  <textarea
                    rows={2}
                    value={st.instruction}
                    onChange={(e) => {
                      const next = [...draft.steps];
                      next[idx] = { ...st, instruction: e.target.value };
                      setDraft({ ...draft, steps: next });
                    }}
                    className="flex-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <input
                    type="number"
                    placeholder="Sec"
                    title="Optional timer duration in seconds"
                    value={st.duration_sec ?? ""}
                    onChange={(e) => {
                      const next = [...draft.steps];
                      next[idx] = {
                        ...st,
                        duration_sec: e.target.value ? Number(e.target.value) : null,
                      };
                      setDraft({ ...draft, steps: next });
                    }}
                    className="w-20 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        steps: draft.steps.filter((_, i) => i !== idx),
                      })
                    }
                    className="pt-2 text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
