import React, { useEffect, useState } from "react";
import {
  Camera,
  CheckCircle2,
  Database,
  FilePenLine,
  Globe,
  Loader2,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  Youtube,
} from "lucide-react";
import { chefApi } from "../api";
import type {
  DatasetImportResponse,
  DatasetPreviewResponse,
  RecipeDraft,
} from "../types";
import { AISLE_ORDER } from "../utils";

interface Props {
  onSaved: (recipeId: number, openCook: boolean) => void;
  onOpenVault?: () => void;
}

type ImportMode = "url" | "photo" | "youtube" | "dataset" | "ai";

const DATASET_PRESETS = [
  {
    label: "Kaggle Extended 64k Dishes",
    source: "https://www.kaggle.com/datasets/wafaaelhusseini/extended-recipes-dataset-64k-dishes",
    badge: "Kaggle 64k+",
  },
  {
    label: "Kaggle 64k Dishes (Base)",
    source: "https://www.kaggle.com/datasets/prashantsingh001/recipes-dataset-64k-dishes",
    badge: "Kaggle 64k",
  },
  {
    label: "dpapathanasiou/recipes",
    source: "dpapathanasiou/recipes",
    badge: "GitHub JSON",
  },
  {
    label: "Salzburg BBC Good Food (1,600+)",
    source: "https://frosch.cosy.sbg.ac.at/datasets/json/recipes",
    badge: "GitLab JSON",
  },
];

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

export const ImportRecipePage: React.FC<Props> = ({ onSaved, onOpenVault }) => {
  const [mode, setMode] = useState<ImportMode>("url");
  const [urlInput, setUrlInput] = useState("");
  const [ytInput, setYtInput] = useState("");
  const [aiPrompt, setAiPrompt] = useState("");
  const [draft, setDraft] = useState<RecipeDraft | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Bulk GitHub / Kaggle / Dataset state
  const [datasetInput, setDatasetInput] = useState("dpapathanasiou/recipes");
  const [datasetPreview, setDatasetPreview] = useState<DatasetPreviewResponse | null>(null);
  const [dsQuery, setDsQuery] = useState("");
  const [dsSourceFilter, setDsSourceFilter] = useState("");
  const [dsCategory, setDsCategory] = useState("");
  const [dsCuisine, setDsCuisine] = useState("");
  const [dsTag, setDsTag] = useState("");
  const [dsLanguage, setDsLanguage] = useState("");
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set());
  const [hideInVault, setHideInVault] = useState(true);
  const [dsOffset, setDsOffset] = useState(0);
  const [dsBusy, setDsBusy] = useState<string | null>(null);
  const [dsImportLabel, setDsImportLabel] = useState("");
  const [dsImportRes, setDsImportRes] = useState<DatasetImportResponse | null>(null);

  // Kaggle API credentials state
  const [kaggleOpen, setKaggleOpen] = useState(false);
  const [kaggleUsername, setKaggleUsername] = useState("");
  const [kaggleKey, setKaggleKey] = useState("");
  const [kaggleConfigured, setKaggleConfigured] = useState(false);
  const [kaggleNotice, setKaggleNotice] = useState<string | null>(null);

  useEffect(() => {
    chefApi
      .getSettings()
      .then((s) => {
        setKaggleUsername(s.kaggle_username || "");
        setKaggleConfigured(Boolean(s.kaggle_key_configured));
      })
      .catch(() => {});
    try {
      const prefill = sessionStorage.getItem("credenza_chef_import_url");
      if (prefill) {
        sessionStorage.removeItem("credenza_chef_import_url");
        setUrlInput(prefill);
      }
    } catch {
      // ignore storage errors
    }
  }, []);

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

  const runDatasetPreview = async (
    overrideSource?: string,
    resetFilters = false,
    overrideOffset = 0,
    overrideHideInVault?: boolean
  ) => {
    const src = (overrideSource ?? (datasetPreview?.source_key.startsWith("upload:") ? datasetPreview.source_key : datasetInput)).trim();
    if (!src) return;
    const effectiveHide = overrideHideInVault ?? hideInVault;
    setDsBusy("preview");
    setError(null);
    setDsImportRes(null);
    if (resetFilters) {
      setDsQuery("");
      setDsSourceFilter("");
      setDsCategory("");
      setDsCuisine("");
      setDsTag("");
      setDsLanguage("");
    }
    try {
      const res = await chefApi.previewDataset({
        source: src,
        query: resetFilters ? "" : dsQuery,
        source_filter: resetFilters ? "" : dsSourceFilter,
        category: resetFilters ? "" : dsCategory,
        cuisine: resetFilters ? "" : dsCuisine,
        tag: resetFilters ? "" : dsTag,
        language: resetFilters ? "" : dsLanguage,
        hide_in_vault: effectiveHide,
        limit: 60,
        offset: overrideOffset,
      });
      setDatasetPreview(res);
      setDsOffset(overrideOffset);
      setSelectedKeys(new Set());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed scanning repository/dataset");
    } finally {
      setDsBusy(null);
    }
  };

  const handleSaveKaggleCreds = async (e: React.FormEvent) => {
    e.preventDefault();
    setKaggleNotice(null);
    setError(null);
    try {
      const updated = await chefApi.updateSettings({
        kaggle_username: kaggleUsername.trim(),
        ...(kaggleKey.trim() ? { kaggle_key: kaggleKey.trim() } : {}),
      });
      setKaggleConfigured(Boolean(updated.kaggle_key_configured));
      setKaggleKey("");
      setKaggleNotice("Kaggle credentials saved.");
      setKaggleOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed saving Kaggle credentials");
    }
  };

  const handleUploadDatasetFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setDsBusy("upload");
    setError(null);
    setDsImportRes(null);
    try {
      const res = await chefApi.uploadDatasetFile(file);
      setDatasetPreview(res);
      setDatasetInput(file.name);
      setDsOffset(0);
      setSelectedKeys(new Set());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed reading dataset file");
    } finally {
      setDsBusy(null);
    }
  };

  const handleBulkImportDataset = async (limit: number, onlySelected = false) => {
    if (!datasetPreview) return;
    setDsBusy("import");
    setDsImportLabel(
      onlySelected
        ? `Importing ${selectedKeys.size.toLocaleString()} selected recipes...`
        : limit === 0
        ? "Importing all remaining recipes..."
        : `Importing next ${limit.toLocaleString()} recipes...`
    );
    setError(null);
    setDsImportRes(null);
    try {
      const res = await chefApi.importDataset({
        source: datasetPreview.source_key,
        branch: datasetPreview.branch,
        id_keys: onlySelected ? Array.from(selectedKeys) : [],
        query: onlySelected ? "" : dsQuery,
        source_filter: onlySelected ? "" : dsSourceFilter,
        category: onlySelected ? "" : dsCategory,
        cuisine: onlySelected ? "" : dsCuisine,
        tag: onlySelected ? "" : dsTag,
        language: onlySelected ? "" : dsLanguage,
        limit,
        skip_duplicates: true,
      });
      setDsImportRes(res);
      setSelectedKeys(new Set());
      // Refresh preview so loaded recipes drop off immediately and next batch slides to the top
      const refreshed = await chefApi.previewDataset({
        source: datasetPreview.source_key,
        branch: datasetPreview.branch,
        query: dsQuery,
        source_filter: dsSourceFilter,
        category: dsCategory,
        cuisine: dsCuisine,
        tag: dsTag,
        language: dsLanguage,
        hide_in_vault: hideInVault,
        limit: 60,
        offset: 0,
      });
      setDatasetPreview(refreshed);
      setDsOffset(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bulk import failed");
    } finally {
      setDsBusy(null);
      setDsImportLabel("");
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
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
        {[
          { id: "url" as const, label: "Web URL", icon: <Globe className="w-4 h-4" /> },
          { id: "photo" as const, label: "Photo / OCR", icon: <Camera className="w-4 h-4" /> },
          { id: "youtube" as const, label: "YouTube Video", icon: <Youtube className="w-4 h-4" /> },
          { id: "dataset" as const, label: "GitHub / Datasets", icon: <Database className="w-4 h-4" /> },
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

        {mode === "dataset" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs text-slate-300">
                Scan public GitHub/GitLab recipe repos, Kaggle datasets, raw <span className="font-mono text-orange-300">.json/.csv/.zip</span> URLs, or upload a local file.
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setKaggleOpen((v) => !v)}
                  className={`px-3 py-1.5 rounded-lg border text-xs font-medium flex items-center gap-1.5 transition ${
                    kaggleConfigured
                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                  }`}
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  {kaggleConfigured ? "Kaggle Key Ready" : "Kaggle API Token"}
                </button>
                <label className="cursor-pointer px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 flex items-center gap-1.5">
                  {dsBusy === "upload" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5 text-orange-400" />}
                  Upload .json / .csv / .zip
                  <input
                    type="file"
                    accept=".json,.jsonl,.ndjson,.csv,.zip"
                    onChange={handleUploadDatasetFile}
                    className="hidden"
                  />
                </label>
              </div>
            </div>

            {kaggleOpen && (
              <form
                onSubmit={handleSaveKaggleCreds}
                className="bg-slate-950/70 border border-slate-800 rounded-xl p-3 space-y-2"
              >
                <div className="text-[11px] text-slate-400">
                  Optional for gated Kaggle downloads (from <span className="text-slate-200">kaggle.com → Settings → Create New API Token</span>):
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                  <input
                    type="text"
                    placeholder="Kaggle Username"
                    value={kaggleUsername}
                    onChange={(e) => setKaggleUsername(e.target.value)}
                    className="sm:col-span-4 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <input
                    type="password"
                    placeholder={kaggleConfigured ? "API Key saved (enter new key to replace)" : "Kaggle API Key"}
                    value={kaggleKey}
                    onChange={(e) => setKaggleKey(e.target.value)}
                    className="sm:col-span-6 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <button
                    type="submit"
                    className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs"
                  >
                    Save Token
                  </button>
                </div>
              </form>
            )}
            {kaggleNotice && (
              <div className="px-3 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
                {kaggleNotice}
              </div>
            )}

            {/* Quick Presets */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] text-slate-500">Presets:</span>
              {DATASET_PRESETS.map((p) => (
                <button
                  key={p.source}
                  type="button"
                  onClick={() => {
                    setDatasetInput(p.source);
                    runDatasetPreview(p.source, true);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-orange-200 flex items-center gap-1.5 transition"
                >
                  <Database className="w-3 h-3 text-orange-400" />
                  {p.label}
                  <span className="text-[10px] text-slate-400">({p.badge})</span>
                </button>
              ))}
            </div>

            {/* Source Input */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runDatasetPreview(datasetInput, true);
              }}
              className="flex flex-wrap gap-2"
            >
              <input
                type="text"
                placeholder="owner/repo, https://www.kaggle.com/datasets/..., https://frosch.cosy.sbg.ac.at/datasets/json/recipes, or raw .csv/.json URL"
                value={datasetInput}
                onChange={(e) => setDatasetInput(e.target.value)}
                className="flex-1 min-w-[260px] px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
              />
              <button
                type="submit"
                disabled={Boolean(dsBusy)}
                className="px-5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
              >
                {dsBusy === "preview" ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
                {dsBusy === "preview" ? "Scanning Archive..." : "Scan Dataset"}
              </button>
            </form>

            {dsImportRes && (
              <div className="px-3.5 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-xs text-emerald-200 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>
                    Imported <strong>{dsImportRes.imported_count}</strong> recipe(s) into Vault
                    {dsImportRes.skipped_duplicates > 0 ? ` (${dsImportRes.skipped_duplicates} duplicates skipped)` : ""}.
                  </span>
                </div>
                {onOpenVault && (
                  <button
                    type="button"
                    onClick={onOpenVault}
                    className="px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 font-semibold text-emerald-200"
                  >
                    Open Recipe Vault →
                  </button>
                )}
              </div>
            )}

            {/* Preview & Filter Workbench */}
            {datasetPreview && (() => {
              const remainingCount = datasetPreview.remaining_count ?? datasetPreview.filtered_count;
              const inVaultCount = datasetPreview.already_in_vault_count ?? 0;
              const activePoolCount = hideInVault ? remainingCount : datasetPreview.filtered_count;
              return (
              <div className="space-y-3 border-t border-slate-800 pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="text-slate-300">
                    <span className="font-bold text-orange-300">{datasetPreview.source_label}</span>{" "}
                    <span className="text-slate-500">({datasetPreview.branch})</span> ·{" "}
                    <strong>{datasetPreview.total_in_dataset.toLocaleString()}</strong> total ·{" "}
                    <strong>{remainingCount.toLocaleString()}</strong> remaining to import
                    {inVaultCount > 0 && (
                      <span className="text-emerald-300/90"> ({inVaultCount.toLocaleString()} already in Vault)</span>
                    )}
                  </div>
                  <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={hideInVault}
                      onChange={(e) => {
                        const nextVal = e.target.checked;
                        setHideInVault(nextVal);
                        runDatasetPreview(undefined, false, 0, nextVal);
                      }}
                      className="rounded border-slate-600 bg-slate-900 text-orange-500"
                    />
                    <span>Hide already in Vault</span>
                  </label>
                </div>

                {/* Filters */}
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                  <input
                    type="text"
                    placeholder="Filter by title or ingredient..."
                    value={dsQuery}
                    onChange={(e) => setDsQuery(e.target.value)}
                    className="sm:col-span-3 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100"
                  />
                  <select
                    value={dsCuisine}
                    onChange={(e) => setDsCuisine(e.target.value)}
                    className="sm:col-span-2 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                  >
                    <option value="">All Cuisines</option>
                    {(datasetPreview.top_cuisines || []).map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.value} ({c.count})
                      </option>
                    ))}
                  </select>
                  <select
                    value={dsCategory}
                    onChange={(e) => setDsCategory(e.target.value)}
                    className="sm:col-span-2 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                  >
                    <option value="">All Categories</option>
                    {datasetPreview.categories.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.value} ({c.count})
                      </option>
                    ))}
                  </select>
                  <select
                    value={dsSourceFilter}
                    onChange={(e) => setDsSourceFilter(e.target.value)}
                    className="sm:col-span-2 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                  >
                    <option value="">All Sources</option>
                    {datasetPreview.top_sources.map((s) => (
                      <option key={s.value} value={s.value}>
                        {s.value} ({s.count})
                      </option>
                    ))}
                  </select>
                  <select
                    value={dsTag}
                    onChange={(e) => setDsTag(e.target.value)}
                    className="sm:col-span-1 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                  >
                    <option value="">Tags</option>
                    {datasetPreview.top_tags.map((t) => (
                      <option key={t.value} value={t.value}>
                        {t.value} ({t.count})
                      </option>
                    ))}
                  </select>
                  <select
                    value={dsLanguage}
                    onChange={(e) => setDsLanguage(e.target.value)}
                    className="sm:col-span-1 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                  >
                    <option value="">Lang</option>
                    {datasetPreview.languages.map((l) => (
                      <option key={l.value} value={l.value}>
                        {l.value} ({l.count})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() => runDatasetPreview(undefined, false, 0)}
                    disabled={Boolean(dsBusy)}
                    className="sm:col-span-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-orange-300"
                  >
                    Filter
                  </button>
                </div>

                {/* Bulk Import Actions */}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {selectedKeys.size > 0 && (
                    <button
                      type="button"
                      onClick={() => handleBulkImportDataset(selectedKeys.size, true)}
                      disabled={dsBusy === "import"}
                      className="px-3.5 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
                    >
                      {dsBusy === "import" && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                      Import Selected ({selectedKeys.size})
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleBulkImportDataset(100, false)}
                    disabled={dsBusy === "import" || remainingCount === 0}
                    className="px-3 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 disabled:opacity-40 border border-orange-500/40 text-orange-200 text-xs font-semibold"
                  >
                    Import Next 100
                  </button>
                  <button
                    type="button"
                    onClick={() => handleBulkImportDataset(500, false)}
                    disabled={dsBusy === "import" || remainingCount === 0}
                    className="px-3 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 disabled:opacity-40 border border-orange-500/40 text-orange-200 text-xs font-semibold"
                  >
                    Import Next 500
                  </button>
                  <button
                    type="button"
                    onClick={() => handleBulkImportDataset(2000, false)}
                    disabled={dsBusy === "import" || remainingCount === 0}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-slate-200 text-xs font-semibold"
                  >
                    Import Next 2,000
                  </button>
                  <button
                    type="button"
                    onClick={() => handleBulkImportDataset(0, false)}
                    disabled={dsBusy === "import" || remainingCount === 0}
                    className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 disabled:opacity-40 border border-emerald-500/40 text-emerald-200 text-xs font-bold"
                  >
                    Import All Remaining ({remainingCount.toLocaleString()})
                  </button>
                  {dsBusy === "import" && (
                    <span className="inline-flex items-center gap-1.5 text-xs text-orange-300 ml-1">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      {dsImportLabel || "Importing recipes..."}
                    </span>
                  )}
                </div>

                {/* Preview List */}
                <div className="max-h-96 overflow-y-auto divide-y divide-slate-800/80 border border-slate-800 rounded-xl bg-slate-950/60">
                  {datasetPreview.items.length === 0 ? (
                    <div className="px-4 py-6 text-center text-xs text-slate-400">
                      {inVaultCount > 0 && hideInVault
                        ? "All matching recipes are already in your Vault! Clear filters or uncheck 'Hide already in Vault' to view them."
                        : "No recipes match the current filters."}
                    </div>
                  ) : (
                    datasetPreview.items.map((item) => {
                      const checked = selectedKeys.has(item.id_key);
                      return (
                        <label
                          key={item.id_key}
                          className="px-3.5 py-2.5 flex items-center justify-between gap-3 hover:bg-slate-900/50 cursor-pointer text-xs"
                        >
                          <div className="flex items-center gap-3 min-w-0">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => {
                                setSelectedKeys((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(item.id_key)) next.delete(item.id_key);
                                  else next.add(item.id_key);
                                  return next;
                                });
                              }}
                              className="rounded border-slate-600 bg-slate-900 text-orange-500"
                            />
                            <div className="min-w-0">
                              <div className="font-semibold text-slate-100 truncate">{item.title}</div>
                              <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-2">
                                {item.source && <span className="text-orange-300/90">{item.source}</span>}
                                {item.cuisine && <span className="text-cyan-300/90">{item.cuisine}</span>}
                                <span>{item.category}</span>
                                <span>{item.ingredient_count} ing</span>
                                <span>{item.step_count} steps</span>
                                {item.language && <span className="text-slate-500">{item.language}</span>}
                              </div>
                            </div>
                          </div>
                          {item.already_in_vault && (
                            <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[10px] shrink-0">
                              In Vault
                            </span>
                          )}
                        </label>
                      );
                    })
                  )}
                </div>

                {/* Pagination */}
                {activePoolCount > 60 && (
                  <div className="flex items-center justify-between text-xs text-slate-400 pt-1">
                    <button
                      type="button"
                      disabled={dsOffset === 0 || Boolean(dsBusy)}
                      onClick={() => runDatasetPreview(undefined, false, Math.max(0, dsOffset - 60))}
                      className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-200"
                    >
                      Prev 60
                    </button>
                    <span>
                      Showing {(dsOffset + 1).toLocaleString()}–
                      {Math.min(dsOffset + datasetPreview.items.length, activePoolCount).toLocaleString()} of{" "}
                      {activePoolCount.toLocaleString()}
                    </span>
                    <button
                      type="button"
                      disabled={dsOffset + 60 >= activePoolCount || Boolean(dsBusy)}
                      onClick={() => runDatasetPreview(undefined, false, dsOffset + 60)}
                      className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-200"
                    >
                      Next 60
                    </button>
                  </div>
                )}
              </div>
              );
            })()}
          </div>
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
