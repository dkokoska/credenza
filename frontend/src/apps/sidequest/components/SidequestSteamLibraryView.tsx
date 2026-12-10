import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Copy,
  FileSearch,
  FolderSearch,
  HardDrive,
  Lock,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Unlock,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import type {
  SidequestSteamGameItem,
  SidequestSteamProbeResponse,
  SidequestSteamScanResponse,
} from "../types";

interface Props {
  onOpenGame: (gameId: string) => void;
  onGameAdded: () => void;
  onAiBuildGame: (steamGame: SidequestSteamGameItem) => void;
}

const EXTRA_PATHS_STORAGE_KEY = "sidequest_steam_extra_paths";
const ENGINE_FILTERS = ["All", "Unreal Engine", "Unity", "Godot", "Other"] as const;

type SortMode = "az" | "za" | "unreal" | "not_added" | "added";

export const SidequestSteamLibraryView: React.FC<Props> = ({
  onOpenGame,
  onGameAdded,
  onAiBuildGame,
}) => {
  const [extraPaths, setExtraPaths] = useState<string>(() => {
    try {
      return window.localStorage.getItem(EXTRA_PATHS_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  });
  const [scanResult, setScanResult] = useState<SidequestSteamScanResponse | null>(null);
  const [scanning, setScanning] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortMode>("az");
  const [engineFilter, setEngineFilter] = useState<string>("All");
  const [hideAdded, setHideAdded] = useState(false);
  const [addingPath, setAddingPath] = useState<string | null>(null);
  const [probesByPath, setProbesByPath] = useState<Record<string, SidequestSteamProbeResponse>>({});
  const [probingPath, setProbingPath] = useState<string | null>(null);
  const [copiedPath, setCopiedPath] = useState<string | null>(null);

  const runScan = useCallback(async (pathsOverride?: string) => {
    const rawPaths = pathsOverride !== undefined ? pathsOverride : extraPaths;
    try {
      window.localStorage.setItem(EXTRA_PATHS_STORAGE_KEY, rawPaths);
    } catch {
      // Ignore storage failures
    }
    setScanning(true);
    setErrMsg(null);
    try {
      const res = await sidequestApi.scanSteamGames(rawPaths);
      setScanResult(res);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to scan Steam libraries");
    } finally {
      setScanning(false);
    }
  }, [extraPaths]);

  useEffect(() => {
    void runScan();
  }, []);

  const { engineCounts, addedCount } = useMemo(() => {
    const games = scanResult?.games ?? [];
    const counts: Record<string, number> = {
      All: games.length,
      "Unreal Engine": 0,
      Unity: 0,
      Godot: 0,
      Other: 0,
    };
    let added = 0;
    for (const sg of games) {
      if (sg.engine in counts) {
        counts[sg.engine] += 1;
      } else {
        counts.Other += 1;
      }
      if (sg.already_added) added += 1;
    }
    return { engineCounts: counts, addedCount: added };
  }, [scanResult]);

  const filteredGames = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (scanResult?.games ?? []).filter((sg) => {
      if (hideAdded && sg.already_added) return false;
      if (engineFilter !== "All" && sg.engine !== engineFilter) return false;
      if (
        q &&
        !sg.name.toLowerCase().includes(q) &&
        !sg.folder_name.toLowerCase().includes(q) &&
        !sg.install_path.toLowerCase().includes(q) &&
        !sg.library_root.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });

    return [...list].sort((a, b) => {
      if (sortBy === "za") return b.name.localeCompare(a.name);
      if (sortBy === "unreal") {
        const ra = a.engine === "Unreal Engine" ? 0 : 1;
        const rb = b.engine === "Unreal Engine" ? 0 : 1;
        if (ra !== rb) return ra - rb;
      } else if (sortBy === "not_added") {
        const ra = a.already_added ? 1 : 0;
        const rb = b.already_added ? 1 : 0;
        if (ra !== rb) return ra - rb;
      } else if (sortBy === "added") {
        const ra = a.already_added ? 0 : 1;
        const rb = b.already_added ? 0 : 1;
        if (ra !== rb) return ra - rb;
      }
      return a.name.localeCompare(b.name);
    });
  }, [scanResult, search, sortBy, engineFilter, hideAdded]);

  const handleQuickAdd = async (sg: SidequestSteamGameItem) => {
    setAddingPath(sg.install_path);
    setErrMsg(null);
    try {
      await sidequestApi.createGame({
        name: sg.name,
        world_name: "Overworld",
        genre: sg.engine === "Unreal Engine" ? "Open-World / Unreal" : "PC Game",
      });
      onGameAdded();
      await runScan();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : `Failed to add ${sg.name}`);
    } finally {
      setAddingPath(null);
    }
  };

  const handleProbeGame = async (sg: SidequestSteamGameItem) => {
    setProbingPath(sg.install_path);
    setErrMsg(null);
    try {
      const res = await sidequestApi.probeSteamGame(sg.install_path, sg.name);
      setProbesByPath((prev) => ({ ...prev, [sg.install_path]: res }));
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : `Failed to probe ${sg.name}`);
    } finally {
      setProbingPath(null);
    }
  };

  const handleCopyExtractPrompt = async (sg: SidequestSteamGameItem, probe: SidequestSteamProbeResponse) => {
    const prompt = [
      `Extract game files for "${sg.name}" into Sidequest using the sidequest-ue5-extract workflow.`,
      `Install path: ${sg.install_path}`,
      probe.paks_dir ? `Paks dir: ${probe.paks_dir}` : "",
      probe.shipping_exe ? `Exe: ${probe.shipping_exe}` : "",
      probe.encrypted ? "Note: Archive is AES-encrypted (find community AES key first)." : "",
    ]
      .filter(Boolean)
      .join("\n");
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedPath(sg.install_path);
      window.setTimeout(() => setCopiedPath((cur) => (cur === sg.install_path ? null : cur)), 2000);
    } catch {
      // Ignore clipboard permission failures
    }
  };

  return (
    <div className="space-y-4 text-xs">
      {/* Header Banner */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 flex items-center justify-center shrink-0">
            <HardDrive className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-slate-100">Steam Library Scanner</h2>
              {scanResult && (
                <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-[11px] font-semibold text-slate-300 tabular-nums">
                  {scanResult.games.length} installed · {addedCount} in Sidequest
                </span>
              )}
            </div>
            <p className="text-slate-400 mt-0.5 max-w-2xl">
              Full-window scanner across your Steam libraries. Automatically detects Unreal Engine (FModel{" "}
              <code className="text-emerald-300">.pak</code> ready), Unity, and Godot titles so you can launch AI Companion packs or quick-add workspaces.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void runScan()}
          disabled={scanning}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-bold disabled:opacity-60"
        >
          <RefreshCw className={`w-4 h-4 ${scanning ? "animate-spin" : ""}`} />
          {scanning ? "Scanning Libraries..." : "Rescan Steam"}
        </button>
      </div>

      {/* Extra Custom Folder Paths + Detected Roots */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runScan(extraPaths);
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <div className="relative flex-1 min-w-[260px]">
            <FolderSearch className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={extraPaths}
              onChange={(e) => setExtraPaths(e.target.value)}
              placeholder="Optional extra Steam common paths (; separated), e.g. F:\Games\SteamLibrary\steamapps\common"
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-500"
            />
          </div>
          <button
            type="submit"
            disabled={scanning}
            className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 font-semibold disabled:opacity-60"
          >
            Scan Paths
          </button>
        </form>

        {scanResult && scanResult.libraries_checked.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400">
            <span className="font-semibold text-slate-300">Checked Libraries:</span>
            {scanResult.libraries_checked.map((lib) => (
              <span
                key={lib}
                className="px-2 py-0.5 rounded-md bg-slate-950 border border-slate-800 text-slate-300 font-mono text-[10px]"
              >
                {lib}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Error Alert */}
      {errMsg && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-300 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errMsg}</span>
          </div>
          <button
            type="button"
            onClick={() => void runScan()}
            className="px-3 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 font-semibold shrink-0"
          >
            Retry Scan
          </button>
        </div>
      )}

      {/* Search, Sort & Engine Filters */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search installed games, folder names, or drive paths..."
              className="w-full pl-9 pr-8 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-500"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                title="Clear search"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-200"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortMode)}
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 font-semibold focus:outline-none focus:border-emerald-500"
            >
              <option value="az">Sort: Name A → Z</option>
              <option value="za">Sort: Name Z → A</option>
              <option value="unreal">Sort: Unreal Engine First</option>
              <option value="not_added">Sort: Not Added First</option>
              <option value="added">Sort: Added First</option>
            </select>

            <button
              type="button"
              onClick={() => setHideAdded((v) => !v)}
              className={`px-3 py-2 rounded-lg border font-semibold transition ${
                hideAdded
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                  : "bg-slate-950 border-slate-700 text-slate-300 hover:border-slate-600"
              }`}
            >
              {hideAdded ? "Hiding Added" : "Hide Added"}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {ENGINE_FILTERS.map((eng) => (
              <button
                key={eng}
                type="button"
                onClick={() => setEngineFilter(eng)}
                className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
                  engineFilter === eng
                    ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {eng} ({engineCounts[eng] ?? 0})
              </button>
            ))}
          </div>

          {scanResult && (
            <div className="text-[11px] text-slate-400 tabular-nums">
              Showing {filteredGames.length} of {scanResult.games.length} detected games
            </div>
          )}
        </div>
      </div>

      {/* Results Grid */}
      {scanning && !scanResult ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-10 text-center text-slate-400 space-y-2">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto text-emerald-400" />
          <div className="text-sm font-semibold text-slate-200">Scanning installed Steam libraries...</div>
          <div className="text-xs text-slate-400">Checking libraryfolders.vdf and game folders for Unreal, Unity, and Godot titles.</div>
        </div>
      ) : filteredGames.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-10 text-center text-slate-400 space-y-2">
          <HardDrive className="w-6 h-6 mx-auto text-slate-500" />
          <div className="text-sm font-semibold text-slate-200">
            {scanResult && scanResult.games.length > 0
              ? "No Steam games match the current filters"
              : "No Steam games detected yet"}
          </div>
          <div className="text-xs text-slate-400 max-w-md mx-auto">
            {scanResult && scanResult.games.length > 0
              ? "Clear your search query, switch the engine filter back to All, or turn off Hide Added."
              : "Add your custom Steam steamapps\\common folder above and click Scan Paths."}
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {filteredGames.map((sg) => {
            const probe = probesByPath[sg.install_path];
            const isProbing = probingPath === sg.install_path;
            return (
              <div
                key={sg.install_path}
                className="p-4 rounded-2xl bg-[#0d1424] border border-slate-800 hover:border-slate-700 flex flex-col justify-between gap-3 transition"
              >
                <div className="space-y-1.5 min-w-0">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-sm font-bold text-slate-100 truncate" title={sg.name}>
                      {sg.name}
                    </h3>
                    {sg.ue_pak_count > 0 && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[10px] font-bold shrink-0">
                        FModel Ready
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span
                      className={`px-2 py-0.5 rounded-md border font-semibold ${
                        sg.engine === "Unreal Engine"
                          ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                          : sg.engine === "Unity"
                          ? "bg-sky-500/15 border-sky-500/40 text-sky-200"
                          : sg.engine === "Godot"
                          ? "bg-violet-500/15 border-violet-500/40 text-violet-200"
                          : "bg-slate-800 border-slate-700 text-slate-300"
                      }`}
                    >
                      {sg.engine}
                      {sg.ue_pak_count > 0 ? ` (${sg.ue_pak_count} paks)` : ""}
                    </span>
                    <button
                      type="button"
                      disabled={isProbing}
                      onClick={() => void handleProbeGame(sg)}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 font-semibold disabled:opacity-50"
                      title="Inspect UE version, PAK/UTOC encryption, .usmap, and local save files"
                    >
                      <FileSearch className={`w-3 h-3 ${isProbing ? "animate-pulse" : ""}`} />
                      {isProbing ? "Probing..." : probe ? "Re-Probe" : "Probe Files"}
                    </button>
                  </div>

                  <div className="text-[11px] text-slate-400 font-mono truncate" title={sg.install_path}>
                    {sg.install_path}
                  </div>

                  {probe && (
                    <div className="mt-2 p-2.5 rounded-xl bg-slate-950/90 border border-slate-800 space-y-1.5 text-[11px]">
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`inline-flex items-center gap-1 font-bold ${
                            probe.readiness === "ready_unencrypted"
                              ? "text-emerald-300"
                              : probe.readiness === "needs_aes_key"
                              ? "text-amber-300"
                              : "text-sky-300"
                          }`}
                        >
                          {probe.encrypted === true ? (
                            <Lock className="w-3 h-3" />
                          ) : probe.encrypted === false ? (
                            <Unlock className="w-3 h-3" />
                          ) : null}
                          {probe.readiness === "ready_unencrypted"
                            ? "Ready (Unencrypted)"
                            : probe.readiness === "needs_aes_key"
                            ? "Encrypted · Needs AES Key"
                            : probe.engine}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setProbesByPath((prev) => {
                              const next = { ...prev };
                              delete next[sg.install_path];
                              return next;
                            })
                          }
                          className="text-slate-500 hover:text-slate-200"
                          title="Close probe details"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      <div className="text-[10px] text-slate-300">{probe.summary}</div>

                      <div className="flex flex-wrap gap-1 text-[10px]">
                        {probe.ue_version_hint && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
                            {probe.ue_version_hint}
                          </span>
                        )}
                        {probe.engine === "Unreal Engine" && (
                          <span
                            className={`px-1.5 py-0.5 rounded border ${
                              probe.usmap_exists
                                ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                                : "bg-slate-900 border-slate-800 text-slate-400"
                            }`}
                          >
                            {probe.usmap_exists ? ".usmap cached" : ".usmap needed"}
                          </span>
                        )}
                        {probe.save_dirs_found.length > 0 && (
                          <span
                            className="px-1.5 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 text-sky-300"
                            title={probe.save_dirs_found.join("\n")}
                          >
                            {probe.save_file_count} saves found
                          </span>
                        )}
                      </div>

                      {probe.shipping_exe && (
                        <div className="text-[10px] text-slate-400 font-mono truncate" title={probe.shipping_exe}>
                          EXE: {probe.shipping_exe.split(/[\\/]/).pop()}
                        </div>
                      )}

                      {probe.engine === "Unreal Engine" && (
                        <div className="pt-1 flex justify-end">
                          <button
                            type="button"
                            onClick={() => void handleCopyExtractPrompt(sg, probe)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[10px] font-semibold"
                          >
                            {copiedPath === sg.install_path ? (
                              <>
                                <Check className="w-3 h-3 text-emerald-400" /> Copied Prompt
                              </>
                            ) : (
                              <>
                                <Copy className="w-3 h-3" /> Copy Extract Prompt
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2">
                  {sg.already_added ? (
                    <>
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-300">
                        <CheckCircle2 className="w-3.5 h-3.5" /> In Sidequest
                      </span>
                      {sg.matched_game_id && (
                        <button
                          type="button"
                          onClick={() => onOpenGame(sg.matched_game_id!)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 font-semibold text-[11px]"
                        >
                          Open Game <ArrowUpRight className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => onAiBuildGame(sg)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-amber-500/40 text-amber-200 font-semibold text-[11px]"
                        title="Open AI Auto-Build pre-filled for this game"
                      >
                        <Sparkles className="w-3.5 h-3.5 text-amber-300" /> AI Build
                      </button>
                      <button
                        type="button"
                        disabled={addingPath === sg.install_path}
                        onClick={() => void handleQuickAdd(sg)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-[11px] disabled:opacity-50"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        {addingPath === sg.install_path ? "Adding..." : "Quick Add"}
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
