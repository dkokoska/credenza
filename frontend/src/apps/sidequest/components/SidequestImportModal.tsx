import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Compass,
  Cpu,
  Crosshair,
  Database,
  Download,
  FileJson,
  Image as ImageIcon,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import type {
  SidequestCoordCalibration,
  SidequestGameSummary,
  SidequestImportCommitResponse,
  SidequestImportPreviewResponse,
} from "../types";

interface Props {
  open: boolean;
  game: SidequestGameSummary;
  initialTab?: "import" | "calibrate" | "guide";
  pickedCalibrationPoint?: { slot: 1 | 2; x: number; y: number } | null;
  onRequestMapPick: (slot: 1 | 2) => void;
  onClose: () => void;
  onGameUpdated: (g: SidequestGameSummary) => void;
  onImportComplete: () => void;
  onOpenMapUpload: () => void;
}

const TARGET_FIELDS: Record<string, { key: string; label: string }[]> = {
  pins: [
    { key: "title", label: "Pin Title" },
    { key: "x", label: "X Coord" },
    { key: "y", label: "Y Coord" },
    { key: "category", label: "Category" },
    { key: "group_name", label: "Layer Group" },
    { key: "region", label: "Region" },
    { key: "description", label: "Description" },
    { key: "difficulty", label: "Difficulty / Tier" },
    { key: "source_key", label: "Stable Source ID" },
  ],
  recipes: [
    { key: "name", label: "Recipe / Item Name" },
    { key: "category", label: "Category" },
    { key: "station", label: "Crafting Station" },
    { key: "skill_req", label: "Skill / Tech Req" },
    { key: "output_qty", label: "Output Qty" },
    { key: "craft_time_sec", label: "Craft Time (s)" },
    { key: "ingredients", label: "Ingredients" },
    { key: "gather_sources", label: "Gather Sources" },
    { key: "notes", label: "Notes" },
    { key: "source_key", label: "Stable Source ID" },
  ],
  tech_nodes: [
    { key: "name", label: "Tech / Unlock Name" },
    { key: "tier", label: "Tier / Age" },
    { key: "category", label: "Category" },
    { key: "prereq", label: "Prerequisite" },
    { key: "material_summary", label: "Material Cost" },
    { key: "description", label: "Description" },
    { key: "source_key", label: "Stable Source ID" },
  ],
  quests: [
    { key: "title", label: "Quest Title" },
    { key: "quest_type", label: "Type (main/side)" },
    { key: "act_or_group", label: "Act / Group" },
    { key: "region", label: "Region" },
    { key: "giver", label: "Quest Giver" },
    { key: "prereq", label: "Prerequisite" },
    { key: "rewards", label: "Rewards" },
    { key: "steps", label: "Steps / Objectives" },
    { key: "notes", label: "Notes" },
    { key: "source_key", label: "Stable Source ID" },
  ],
};

function defaultCalibration(game: SidequestGameSummary): SidequestCoordCalibration {
  if (game.coord_calibration) return game.coord_calibration;
  return {
    enabled: false,
    mode: "two_point",
    p1_label: "Landmark 1",
    p1_world_x: 0,
    p1_world_y: 0,
    p1_map_x: 250,
    p1_map_y: 250,
    p2_label: "Landmark 2",
    p2_world_x: 100000,
    p2_world_y: 100000,
    p2_map_x: 750,
    p2_map_y: 750,
    scale_x: 1,
    offset_x: 0,
    scale_y: 1,
    offset_y: 0,
    swap_xy: false,
    flip_y: false,
    clamp_to_bounds: true,
  };
}

export const SidequestImportModal: React.FC<Props> = ({
  open,
  game,
  initialTab = "import",
  pickedCalibrationPoint,
  onRequestMapPick,
  onClose,
  onGameUpdated,
  onImportComplete,
  onOpenMapUpload,
}) => {
  const [tab, setTab] = useState<"import" | "calibrate" | "guide">(initialTab);
  const [exportingBackup, setExportingBackup] = useState(false);

  // Import Tab State
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<SidequestImportPreviewResponse | null>(null);
  const [targetKind, setTargetKind] = useState<string>("auto");
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [coordMode, setCoordMode] = useState<"saved" | "auto_fit" | "direct">("saved");
  const [flipY, setFlipY] = useState(false);
  const [swapXY, setSwapXY] = useState(false);
  const [defaultGroup, setDefaultGroup] = useState("Settlements & POIs");
  const [defaultCategory, setDefaultCategory] = useState("Point of Interest");
  const [defaultRegion, setDefaultRegion] = useState("");
  const [filterField, setFilterField] = useState("");
  const [filterContains, setFilterContains] = useState("");
  const [replaceUnmatched, setReplaceUnmatched] = useState(false);
  const [localAiMap, setLocalAiMap] = useState(false);

  const [previewing, setPreviewing] = useState(false);
  const [aiMappingBusy, setAiMappingBusy] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [commitResult, setCommitResult] = useState<SidequestImportCommitResponse | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  // Calibration Tab State
  const [calDraft, setCalDraft] = useState<SidequestCoordCalibration>(() => defaultCalibration(game));
  const [savingCal, setSavingCal] = useState(false);
  const [calSavedMsg, setCalSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab, open]);

  const handleExportPack = async () => {
    setExportingBackup(true);
    setErrMsg(null);
    try {
      const pack = await sidequestApi.exportGamePack(game.id);
      const blob = new Blob([JSON.stringify(pack, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${game.id}_sidequest_backup.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to export backup");
    } finally {
      setExportingBackup(false);
    }
  };

  useEffect(() => {
    setCalDraft(defaultCalibration(game));
    setCalSavedMsg(null);
  }, [game.id, game.coord_calibration]);

  useEffect(() => {
    if (!pickedCalibrationPoint) return;
    setTab("calibrate");
    setCalSavedMsg(null);
    setCalDraft((prev) =>
      pickedCalibrationPoint.slot === 1
        ? { ...prev, p1_map_x: pickedCalibrationPoint.x, p1_map_y: pickedCalibrationPoint.y }
        : { ...prev, p2_map_x: pickedCalibrationPoint.x, p2_map_y: pickedCalibrationPoint.y }
    );
  }, [pickedCalibrationPoint]);

  if (!open) return null;

  const runPreview = async (file: File, kind: string) => {
    setPreviewing(true);
    setErrMsg(null);
    setCommitResult(null);
    try {
      const res = await sidequestApi.previewImport(game.id, file, kind);
      setPreview(res);
      setTargetKind(res.detected_kind);
      setMapping(res.suggested_mapping || {});
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to parse import file");
      setPreview(null);
    } finally {
      setPreviewing(false);
    }
  };

  const handleFilePicked = (file: File | undefined) => {
    if (!file) return;
    setSelectedFile(file);
    void runPreview(file, "auto");
  };

  const handleTargetKindChange = (nextKind: string) => {
    setTargetKind(nextKind);
    if (selectedFile && nextKind !== "pack") {
      void runPreview(selectedFile, nextKind);
    }
  };

  const handleAiMap = async () => {
    if (!preview || targetKind === "pack") return;
    setAiMappingBusy(true);
    setErrMsg(null);
    try {
      const res = await sidequestApi.aiSuggestMapping(game.id, {
        target_kind: targetKind,
        available_fields: preview.available_fields,
        sample_rows: preview.sample_raw.slice(0, 3),
        local_only: localAiMap,
      });
      setMapping((prev) => ({ ...prev, ...res.mapping }));
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "AI Auto-Map failed");
    } finally {
      setAiMappingBusy(false);
    }
  };

  const handleCommit = async () => {
    if (!selectedFile) return;
    setCommitting(true);
    setErrMsg(null);
    try {
      const res = await sidequestApi.commitImport(game.id, selectedFile, {
        target_kind: targetKind,
        mapping,
        coord_mode: coordMode,
        flip_y: flipY,
        swap_xy: swapXY,
        default_group: defaultGroup,
        default_category: defaultCategory,
        default_region: defaultRegion,
        filter_field: filterField,
        filter_contains: filterContains,
        replace_unmatched_imported: replaceUnmatched,
      });
      setCommitResult(res);
      onImportComplete();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Import failed");
    } finally {
      setCommitting(false);
    }
  };

  const handleSaveCalibration = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingCal(true);
    setErrMsg(null);
    setCalSavedMsg(null);
    try {
      const updated = await sidequestApi.updateGame(game.id, {
        coord_calibration: { ...calDraft, enabled: true, mode: "two_point" },
      });
      onGameUpdated(updated);
      setCalSavedMsg("2-Point World Calibration saved! All world imports will convert cleanly.");
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to save calibration");
    } finally {
      setSavingCal(false);
    }
  };

  const activeFields = TARGET_FIELDS[targetKind] || TARGET_FIELDS.pins;

  return (
    <div className="fixed inset-0 z-[60] bg-slate-950/80 flex items-center justify-center p-4">
      <div className="w-full max-w-4xl max-h-[90vh] bg-[#0d1424] border border-amber-500/40 rounded-2xl shadow-2xl flex flex-col overflow-hidden text-xs">
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-amber-500/20 border border-amber-500/40 text-amber-300 flex items-center justify-center">
              <Database className="w-4 h-4" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-100">
                Game Data Pack &amp; FModel Importer · {game.name}
              </div>
              <div className="text-[11px] text-slate-400">
                Import UE5 DataTables, Level Actors JSON, CSV, or Sidequest Packs with progress-safe merge
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Mode Tabs */}
        <div className="px-5 pt-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2.5">
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => {
                setTab("import");
                setErrMsg(null);
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold ${
                tab === "import" ? "bg-amber-500/20 text-amber-200" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <FileJson className="w-3.5 h-3.5" /> Import JSON / CSV
            </button>
            <button
              type="button"
              onClick={() => {
                setTab("calibrate");
                setErrMsg(null);
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold ${
                tab === "calibrate" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Compass className="w-3.5 h-3.5" /> 2-Point World Calibration
              {game.coord_calibration?.enabled && (
                <span className="w-2 h-2 rounded-full bg-emerald-400" title="Calibration active" />
              )}
            </button>
            <button
              type="button"
              onClick={() => {
                setTab("guide");
                setErrMsg(null);
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold ${
                tab === "guide" ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" /> FModel Quick Guide
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleExportPack()}
              disabled={exportingBackup}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-emerald-200 font-semibold text-[11px]"
              title="Download full JSON backup of pins, recipes, tech, quests & progress"
            >
              <Download className="w-3.5 h-3.5" />
              {exportingBackup ? "Exporting..." : "Export Backup"}
            </button>
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenMapUpload();
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-amber-200 font-semibold text-[11px]"
            >
              <ImageIcon className="w-3.5 h-3.5" /> Upload Map PNG (up to 32 MB)
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {errMsg && (
            <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200 text-xs flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{errMsg}</span>
            </div>
          )}

          {/* TAB 1: IMPORT JSON / CSV */}
          {tab === "import" && (
            <div className="space-y-4">
              <label className="flex flex-col items-center justify-center gap-1.5 px-4 py-4 rounded-xl border border-dashed border-amber-500/45 bg-amber-500/5 hover:bg-amber-500/10 cursor-pointer text-center">
                <Upload className="w-5 h-5 text-amber-300" />
                <div className="font-semibold text-amber-100">
                  {selectedFile ? selectedFile.name : "Choose FModel .json (UDataTable / Level) or .csv file"}
                </div>
                <div className="text-[11px] text-slate-400">
                  Max 25 MB · Your found pins, unlocked tech, quest steps &amp; custom markers are preserved
                </div>
                <input
                  type="file"
                  accept=".json,.csv,.tsv,application/json,text/csv"
                  className="hidden"
                  onChange={(e) => handleFilePicked(e.target.files?.[0])}
                />
              </label>

              {previewing && (
                <div className="text-center text-slate-400 py-4">Parsing and inspecting file structure...</div>
              )}

              {preview && (
                <div className="space-y-4">
                  {/* Summary Strip */}
                  <div className="bg-slate-900/75 border border-slate-800 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-200 font-bold uppercase text-[10px]">
                        {preview.detected_format.replace("_", " ")}
                      </span>
                      <span className="font-bold text-slate-100 tabular-nums">
                        {preview.total_rows.toLocaleString()} rows detected
                      </span>
                      {preview.coord_stats.count_with_coords > 0 && (
                        <span className="text-[11px] text-slate-400 tabular-nums">
                          X [{preview.coord_stats.min_x} .. {preview.coord_stats.max_x}] · Y [{preview.coord_stats.min_y} .. {preview.coord_stats.max_y}]
                        </span>
                      )}
                    </div>

                    {preview.detected_format !== "sidequest_pack" && (
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] text-slate-400">Import Into:</span>
                        <select
                          value={targetKind}
                          onChange={(e) => handleTargetKindChange(e.target.value)}
                          className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-semibold"
                        >
                          <option value="pins">Map Pins</option>
                          <option value="recipes">Crafting Recipes</option>
                          <option value="tech_nodes">Tech Tree</option>
                          <option value="quests">Quests</option>
                        </select>
                      </div>
                    )}
                  </div>

                  {preview.warnings.length > 0 && (
                    <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px] space-y-1">
                      {preview.warnings.map((w, i) => (
                        <div key={i}>• {w}</div>
                      ))}
                    </div>
                  )}

                  {preview.detected_format === "sidequest_pack" ? (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {Object.entries(preview.pack_sections).map(([sec, cnt]) => (
                        <div key={sec} className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5">
                          <div className="text-[10px] uppercase text-slate-400">{sec}</div>
                          <div className="text-base font-bold text-amber-300 tabular-nums">{cnt}</div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <>
                      {/* Field Mapping Grid */}
                      <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-bold uppercase tracking-wider text-[10px] text-amber-300">
                            Column / Property Mapping
                          </span>
                          <div className="flex items-center gap-3">
                            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={localAiMap}
                                onChange={(e) => setLocalAiMap(e.target.checked)}
                                className="rounded border-slate-600 bg-slate-950"
                              />
                              <Cpu className="w-3 h-3 text-emerald-400" /> Local LLM
                            </label>
                            <button
                              type="button"
                              disabled={aiMappingBusy}
                              onClick={() => void handleAiMap()}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/45 text-amber-200 font-semibold text-[11px] disabled:opacity-50"
                            >
                              <Sparkles className="w-3 h-3" />
                              {aiMappingBusy ? "Mapping..." : "AI Auto-Map"}
                            </button>
                          </div>
                        </div>

                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                          {activeFields.map((f) => (
                            <div key={f.key} className="space-y-0.5">
                              <label className="text-[10px] text-slate-400">{f.label}</label>
                              <select
                                value={mapping[f.key] || ""}
                                onChange={(e) =>
                                  setMapping((prev) => ({ ...prev, [f.key]: e.target.value }))
                                }
                                className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-100"
                              >
                                <option value="">— Auto / Default —</option>
                                {preview.available_fields.map((af) => (
                                  <option key={af} value={af}>
                                    {af}
                                  </option>
                                ))}
                              </select>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Pin Transform + Filters */}
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {targetKind === "pins" && (
                          <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-2">
                            <div className="flex items-center justify-between">
                              <span className="font-bold uppercase tracking-wider text-[10px] text-cyan-300">
                                Coordinate Transform
                              </span>
                              <button
                                type="button"
                                onClick={() => setTab("calibrate")}
                                className="text-[10px] text-cyan-300 hover:underline"
                              >
                                Configure 2-Point Calibration &rarr;
                              </button>
                            </div>
                            <select
                              value={coordMode}
                              onChange={(e) => setCoordMode(e.target.value as "saved" | "auto_fit" | "direct")}
                              className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                            >
                              <option value="saved">
                                {game.coord_calibration?.enabled
                                  ? "Saved 2-Point Calibration (Active)"
                                  : "Smart Auto (Saved Calibration or Auto-Fit World Coords)"}
                              </option>
                              <option value="auto_fit">Auto-Fit Bounds to Map (30..970)</option>
                              <option value="direct">Direct 0..1000 Coordinates</option>
                            </select>
                            <div className="flex flex-wrap gap-3 text-[11px] text-slate-300">
                              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={flipY}
                                  onChange={(e) => setFlipY(e.target.checked)}
                                />
                                Flip Y Axis
                              </label>
                              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={swapXY}
                                  onChange={(e) => setSwapXY(e.target.checked)}
                                />
                                Swap X / Y
                              </label>
                              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={replaceUnmatched}
                                  onChange={(e) => setReplaceUnmatched(e.target.checked)}
                                />
                                Prune stale unfound pins
                              </label>
                            </div>
                            <div className="grid grid-cols-2 gap-2 pt-1">
                              <input
                                value={defaultGroup}
                                onChange={(e) => setDefaultGroup(e.target.value)}
                                placeholder="Default Group"
                                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px]"
                              />
                              <input
                                value={defaultCategory}
                                onChange={(e) => setDefaultCategory(e.target.value)}
                                placeholder="Default Category"
                                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px]"
                              />
                            </div>
                          </div>
                        )}

                        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-2">
                          <div className="font-bold uppercase tracking-wider text-[10px] text-slate-400">
                            Optional Row Filter (e.g. extract only Ore/Bandits from huge Level JSON)
                          </div>
                          <select
                            value={filterField}
                            onChange={(e) => setFilterField(e.target.value)}
                            className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          >
                            <option value="">Search Any Field</option>
                            {preview.available_fields.map((af) => (
                              <option key={af} value={af}>
                                {af}
                              </option>
                            ))}
                          </select>
                          <input
                            value={filterContains}
                            onChange={(e) => setFilterContains(e.target.value)}
                            placeholder="Comma-separated keywords (e.g. Copper, Tin, Iron, Bandit)"
                            className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <input
                            value={defaultRegion}
                            onChange={(e) => setDefaultRegion(e.target.value)}
                            placeholder="Fallback Region (optional)"
                            className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                        </div>
                      </div>
                    </>
                  )}

                  {/* Preview Table */}
                  {preview.sample_mapped.length > 0 && (
                    <div className="bg-slate-950 border border-slate-800 rounded-xl overflow-x-auto">
                      <table className="w-full text-left text-[11px]">
                        <thead className="bg-slate-900 text-slate-400 uppercase text-[10px]">
                          <tr>
                            {Object.keys(preview.sample_mapped[0])
                              .slice(0, 7)
                              .map((col) => (
                                <th key={col} className="px-2.5 py-1.5 font-semibold whitespace-nowrap">
                                  {col}
                                </th>
                              ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/70">
                          {preview.sample_mapped.slice(0, 6).map((row, rIdx) => (
                            <tr key={rIdx} className="text-slate-200">
                              {Object.keys(preview.sample_mapped[0])
                                .slice(0, 7)
                                .map((col) => (
                                  <td key={col} className="px-2.5 py-1.5 max-w-[180px] truncate">
                                    {String(row[col] ?? "")}
                                  </td>
                                ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {commitResult && (
                    <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 font-semibold">
                        <CheckCircle2 className="w-4 h-4" />
                        <span>
                          Import complete: {commitResult.inserted} inserted, {commitResult.updated} updated
                          {commitResult.deleted > 0 ? `, ${commitResult.deleted} pruned` : ""},{" "}
                          {commitResult.skipped} skipped.
                        </span>
                      </div>
                    </div>
                  )}

                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={onClose}
                      className="px-3.5 py-2 rounded-lg bg-slate-800 text-slate-200 font-semibold"
                    >
                      Close
                    </button>
                    <button
                      type="button"
                      disabled={committing}
                      onClick={() => void handleCommit()}
                      className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold disabled:opacity-50"
                    >
                      {committing ? "Importing..." : "Progress-Safe Merge Import"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 2: 2-POINT WORLD CALIBRATION */}
          {tab === "calibrate" && (
            <form onSubmit={handleSaveCalibration} className="space-y-4">
              <div className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 text-[11px] text-slate-300 leading-relaxed">
                Unreal Engine world coordinates are large numbers (like <code className="text-cyan-300">-124500, 88200</code>). Pick <strong>two known landmarks</strong> on opposite sides of {game.world_name}, enter their world X/Y from your DataTable or FModel export, and click <strong>Pick on Map</strong> to align every imported node automatically.
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {/* Landmark 1 */}
                <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-amber-300">Landmark 1</span>
                    <button
                      type="button"
                      onClick={() => onRequestMapPick(1)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 font-semibold text-[11px]"
                    >
                      <Crosshair className="w-3 h-3" /> Pick on Map
                    </button>
                  </div>
                  <input
                    value={calDraft.p1_label}
                    onChange={(e) => setCalDraft({ ...calDraft, p1_label: e.target.value })}
                    placeholder="Landmark Name"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="text-[10px] text-slate-400">UE World X</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p1_world_x}
                        onChange={(e) => setCalDraft({ ...calDraft, p1_world_x: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-400">UE World Y</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p1_world_y}
                        onChange={(e) => setCalDraft({ ...calDraft, p1_world_y: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-400">Map X (0..1000)</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p1_map_x}
                        onChange={(e) => setCalDraft({ ...calDraft, p1_map_x: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-cyan-200 tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-400">Map Y (0..1000)</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p1_map_y}
                        onChange={(e) => setCalDraft({ ...calDraft, p1_map_y: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-cyan-200 tabular-nums"
                      />
                    </div>
                  </div>
                </div>

                {/* Landmark 2 */}
                <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-amber-300">Landmark 2</span>
                    <button
                      type="button"
                      onClick={() => onRequestMapPick(2)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 font-semibold text-[11px]"
                    >
                      <Crosshair className="w-3 h-3" /> Pick on Map
                    </button>
                  </div>
                  <input
                    value={calDraft.p2_label}
                    onChange={(e) => setCalDraft({ ...calDraft, p2_label: e.target.value })}
                    placeholder="Landmark Name"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="text-[10px] text-slate-400">UE World X</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p2_world_x}
                        onChange={(e) => setCalDraft({ ...calDraft, p2_world_x: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-400">UE World Y</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p2_world_y}
                        onChange={(e) => setCalDraft({ ...calDraft, p2_world_y: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-400">Map X (0..1000)</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p2_map_x}
                        onChange={(e) => setCalDraft({ ...calDraft, p2_map_x: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-cyan-200 tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-400">Map Y (0..1000)</label>
                      <input
                        type="number"
                        step="any"
                        value={calDraft.p2_map_y}
                        onChange={(e) => setCalDraft({ ...calDraft, p2_map_y: Number(e.target.value) })}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-cyan-200 tabular-nums"
                      />
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={calDraft.swap_xy}
                    onChange={(e) => setCalDraft({ ...calDraft, swap_xy: e.target.checked })}
                  />
                  Swap World X &amp; Y Axes (common when Unreal North = +X)
                </label>
                {game.coord_calibration?.enabled && (
                  <span className="text-[11px] text-emerald-300 font-mono">
                    scale=({game.coord_calibration.scale_x.toExponential(2)},{" "}
                    {game.coord_calibration.scale_y.toExponential(2)})
                  </span>
                )}
              </div>

              {calSavedMsg && (
                <div className="p-2.5 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-xs">
                  {calSavedMsg}
                </div>
              )}

              <div className="flex justify-end gap-2">
                <button
                  type="submit"
                  disabled={savingCal}
                  className="px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold"
                >
                  {savingCal ? "Saving..." : "Save 2-Point Calibration"}
                </button>
              </div>
            </form>
          )}

          {/* TAB 3: FMODEL QUICK GUIDE */}
          {tab === "guide" && (
            <div className="space-y-3 text-xs text-slate-300 leading-relaxed">
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                <div className="font-bold text-amber-300">1. Install &amp; Point FModel at {game.name}</div>
                <p>
                  Download <strong>FModel</strong> from GitHub (<code className="text-cyan-300">4sval/FModel</code>), open{" "}
                  <strong>Directory &rarr; Selector</strong>, and point it to{" "}
                  <code className="text-slate-200">Steam\steamapps\common\&lt;Game&gt;\&lt;Game&gt;\Content\Paks</code> with the game&apos;s matching Unreal Engine preset (and community <code className="text-cyan-300">.usmap</code> / AES key if prompted).
                </p>
              </div>
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                <div className="font-bold text-amber-300">2. Export the {game.world_name} Map Texture (.png / .webp)</div>
                <p>
                  Search FModel for <code className="text-cyan-300">Map</code> / <code className="text-cyan-300">Minimap</code> textures inside{" "}
                  <code className="text-slate-200">Content/UI/</code>, preview to verify it matches {game.world_name}, then right-click &rarr;{" "}
                  <strong>Save Texture</strong>. Upload it via <strong>Map Art &amp; Embed URL</strong> (up to 32 MB).
                </p>
              </div>
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                <div className="font-bold text-amber-300">3. Export DataTables &amp; Level Pins (.json)</div>
                <p>
                  Look for crafting, tech, settlement, and quest DataTables (<code className="text-cyan-300">DT_*</code>) plus the main {game.world_name} level/POI{" "}
                  <code className="text-cyan-300">.umap</code> asset. Right-click &rarr; <strong>Save Properties (.json)</strong>. Drop those JSON files directly into{" "}
                  <strong>Import JSON / CSV</strong>!
                </p>
              </div>
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                <div className="font-bold text-amber-300">4. Calibrate Once, Merge Forever</div>
                <p>
                  Use <strong>2-Point World Calibration</strong> once on your {game.world_name} map using two opposite landmarks, then bulk-import nodes, camps, recipes, and quests. Re-importing after game patches preserves all your <em>Found</em> checkmarks, unlocked tech, and custom notes.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
