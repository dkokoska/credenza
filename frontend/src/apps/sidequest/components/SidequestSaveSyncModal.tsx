import React, { useEffect, useState } from "react";
import { Check, HardDrive, Loader2, RefreshCw, ShieldCheck, Sparkles, X } from "lucide-react";
import { sidequestApi } from "../api";
import type { SidequestSaveSyncResult, SidequestSaveWorldInfo } from "../types";

interface Props {
  open: boolean;
  gameId: string;
  gameName: string;
  onClose: () => void;
  onSynced: () => Promise<void> | void;
}

export const SidequestSaveSyncModal: React.FC<Props> = ({
  open,
  gameId,
  gameName,
  onClose,
  onSynced,
}) => {
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveRoot, setSaveRoot] = useState("");
  const [worlds, setWorlds] = useState<SidequestSaveWorldInfo[]>([]);
  const [selectedPath, setSelectedPath] = useState<string>("");
  const [result, setResult] = useState<SidequestSaveSyncResult | null>(null);

  const [syncTech, setSyncTech] = useState(true);
  const [syncFastTravels, setSyncFastTravels] = useState(true);
  const [syncBosses, setSyncBosses] = useState(true);
  const [syncBases, setSyncBases] = useState(true);
  const [syncPaldex, setSyncPaldex] = useState(true);
  const [syncInventory, setSyncInventory] = useState(true);

  const loadWorlds = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await sidequestApi.discoverSaves(gameId);
      setSaveRoot(res.save_root || "");
      setWorlds(res.worlds || []);
      if (res.worlds?.length && !selectedPath) {
        setSelectedPath(res.worlds[0].world_path);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to scan local save folders.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    setResult(null);
    void loadWorlds();
  }, [open, gameId]);

  if (!open) return null;

  const handleSync = async () => {
    if (!selectedPath) return;
    setSyncing(true);
    setError(null);
    setResult(null);
    try {
      const res = await sidequestApi.syncSave(gameId, {
        world_path: selectedPath,
        sync_tech: syncTech,
        sync_fast_travels: syncFastTravels,
        sync_bosses: syncBosses,
        sync_bases: syncBases,
        sync_paldex: syncPaldex,
        sync_inventory: syncInventory,
      });
      setResult(res);
      await onSynced();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save synchronization failed.");
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="w-full max-w-2xl bg-[#0d1424] border border-sky-500/40 rounded-2xl shadow-2xl overflow-hidden text-xs">
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between bg-slate-900/60">
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-sky-500/20 border border-sky-500/40 text-sky-300 flex items-center justify-center">
              <HardDrive className="w-4 h-4" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-100">
                Live Save-File Sync — {gameName}
              </div>
              <div className="text-[10px] text-slate-400 truncate max-w-md">
                {saveRoot || "Scanning configured local save directories..."}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void loadWorlds()}
              disabled={loading || syncing}
              className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
              title="Rescan local saves"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-200">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-5 space-y-4 max-h-[80vh] overflow-y-auto">
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-[11px]">
            <ShieldCheck className="w-4 h-4 shrink-0 text-emerald-400" />
            <span>
              <strong>Strictly read-only:</strong> Sidequest opens your <code>.sav</code> files in read-only mode and never modifies game saves.
            </span>
          </div>

          {error && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/40 text-rose-300">
              {error}
            </div>
          )}

          {result && (
            <div className="p-3.5 rounded-xl bg-sky-500/10 border border-sky-500/40 space-y-2">
              <div className="flex items-center gap-2 text-sky-200 font-bold">
                <Sparkles className="w-4 h-4 text-sky-400" />
                Synced &ldquo;{result.world_name}&rdquo;
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-[11px] tabular-nums">
                <div className="bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                  <span className="text-slate-400">Tech Unlocked:</span>{" "}
                  <strong className="text-cyan-300">+{result.tech_unlocked}</strong>
                </div>
                <div className="bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                  <span className="text-slate-400">Fast Travels:</span>{" "}
                  <strong className="text-sky-300">+{result.fast_travels_completed}</strong>
                </div>
                <div className="bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                  <span className="text-slate-400">Bosses Cleared:</span>{" "}
                  <strong className="text-rose-300">+{result.bosses_completed}</strong>
                </div>
                <div className="bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                  <span className="text-slate-400">Base Camps:</span>{" "}
                  <strong className="text-amber-300">{result.bases_synced}</strong>
                </div>
                <div className="bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                  <span className="text-slate-400">Creatures Captured:</span>{" "}
                  <strong className="text-emerald-300">{result.pals_captured}</strong>
                </div>
                <div className="bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                  <span className="text-slate-400">Stored Item Types:</span>{" "}
                  <strong className="text-indigo-300">{result.inventory_items_synced}</strong>
                </div>
              </div>
            </div>
          )}

          {/* Discovered World List */}
          <div className="space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
              Select Local Save World ({worlds.length})
            </div>
            {loading ? (
              <div className="py-8 flex items-center justify-center gap-2 text-slate-400">
                <Loader2 className="w-4 h-4 animate-spin text-sky-400" /> Reading SaveGames metadata...
              </div>
            ) : worlds.length === 0 ? (
              <div className="p-4 rounded-xl bg-slate-900/70 border border-slate-800 text-slate-400">
                No {gameName} save folders found under <code>{saveRoot || "the configured save directory"}</code>.
              </div>
            ) : (
              <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                {worlds.map((w) => {
                  const selected = selectedPath === w.world_path;
                  return (
                    <button
                      key={w.world_path}
                      type="button"
                      onClick={() => setSelectedPath(w.world_path)}
                      className={`w-full text-left p-3 rounded-xl border transition flex items-center justify-between gap-3 ${
                        selected
                          ? "bg-sky-500/15 border-sky-400/60 text-slate-100"
                          : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-sm text-slate-100 truncate">
                            {w.world_name || w.world_id}
                          </span>
                          <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-[10px] font-mono text-sky-300">
                            {w.compression}
                          </span>
                          {w.host_level != null && (
                            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] text-amber-200 font-semibold">
                              Lv {w.host_level}
                            </span>
                          )}
                          {w.in_game_day != null && (
                            <span className="text-[10px] text-slate-400">Day {w.in_game_day}</span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          {w.host_name ? `Host: ${w.host_name} · ` : ""}
                          {w.player_count} player{w.player_count === 1 ? "" : "s"} · {w.level_size_mb} MB · Updated{" "}
                          {new Date(w.modified_at).toLocaleString()}
                        </div>
                      </div>
                      <span
                        className={`w-5 h-5 rounded-full border flex items-center justify-center shrink-0 ${
                          selected
                            ? "bg-sky-400 border-sky-200 text-slate-950"
                            : "border-slate-600"
                        }`}
                      >
                        {selected && <Check className="w-3 h-3" />}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Sync Checkboxes */}
          <div className="space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
              Data to Import into Sidequest
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {[
                { label: "Unlocked Tech Tree", checked: syncTech, set: setSyncTech },
                { label: "Discovered Fast Travels & Towers", checked: syncFastTravels, set: setSyncFastTravels },
                { label: "Defeated Alpha & Tower Bosses", checked: syncBosses, set: setSyncBosses },
                { label: "Base Camp Locations", checked: syncBases, set: setSyncBases },
                { label: "Compendium Capture Counts", checked: syncPaldex, set: setSyncPaldex },
                { label: "Base & Bag Storage Inventory", checked: syncInventory, set: setSyncInventory },
              ].map((opt) => (
                <label
                  key={opt.label}
                  className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 cursor-pointer hover:border-slate-700"
                >
                  <input
                    type="checkbox"
                    checked={opt.checked}
                    onChange={(e) => opt.set(e.target.checked)}
                    className="rounded border-slate-600 bg-slate-950 text-sky-400"
                  />
                  <span className="text-slate-200">{opt.label}</span>
                </label>
              ))}
            </div>
          </div>
        </div>

        <div className="px-5 py-3.5 border-t border-slate-800 bg-slate-900/50 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 font-semibold"
          >
            Close
          </button>
          <button
            type="button"
            disabled={!selectedPath || syncing || loading}
            onClick={() => void handleSync()}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold disabled:opacity-50"
          >
            {syncing ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" /> Syncing Save...
              </>
            ) : (
              <>
                <HardDrive className="w-3.5 h-3.5" /> Sync Selected Save
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
};
