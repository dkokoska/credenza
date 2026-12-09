import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  FileUp,
  Layers,
  Loader2,
  Save,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { baseballApi } from "../api";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type { ConsensusSummaryResponse } from "../types";

interface Props {
  dataVersion: number;
  onSelectPlayer: (playerId: number) => void;
  onDataChanged: () => void;
  taggedMap?: Record<number, string>;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
}

const SYSTEM_PRESETS = ["ATC", "THE BAT X", "Steamer", "ZiPS", "OOPSY", "Depth Charts", "NFBC ADP", "Custom"];

export const ProjectionsLabPage: React.FC<Props> = ({
  dataVersion,
  onSelectPlayer,
  onDataChanged,
  taggedMap,
  onQuickTag,
}) => {
  const [summary, setSummary] = useState<ConsensusSummaryResponse | null>(null);
  const [weights, setWeights] = useState<Record<string, number>>({});
  const [savingWeights, setSavingWeights] = useState(false);
  const [savedWeightsMsg, setSavedWeightsMsg] = useState(false);

  const [systemPreset, setSystemPreset] = useState("ATC");
  const [customSystem, setCustomSystem] = useState("");
  const [season, setSeason] = useState(2027);
  const [importKind, setImportKind] = useState<"projection" | "leaderboard" | "nfbc_adp" | "adp">("projection");
  const [playerTypeOverride, setPlayerTypeOverride] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    baseballApi
      .getConsensus()
      .then((res) => {
        setSummary(res);
        setWeights(res.consensus_weights || {});
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load consensus"));
  }, [dataVersion]);

  const handleFileUpload = async (file: File) => {
    const sysName = systemPreset === "Custom" ? customSystem.trim() || "Custom" : systemPreset;
    setUploading(true);
    setError(null);
    setUploadResult(null);
    try {
      const res = await baseballApi.importFanGraphsCsv({
        file,
        system_name: sysName,
        season,
        import_kind: importKind,
        player_type: playerTypeOverride || undefined,
      });
      setUploadResult(
        `Imported ${res.imported_rows} ${res.player_type} rows into "${res.system_name}" (${res.matched_existing} matched, ${res.created_players} new players).`
      );
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const handleSaveWeights = async (overrideWeights?: Record<string, number>) => {
    const targetWeights = overrideWeights ?? weights;
    setSavingWeights(true);
    setSavedWeightsMsg(false);
    try {
      await baseballApi.saveSettings({ consensus_weights: targetWeights });
      if (overrideWeights) setWeights(overrideWeights);
      setSavedWeightsMsg(true);
      setTimeout(() => setSavedWeightsMsg(false), 2500);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save consensus weights");
    } finally {
      setSavingWeights(false);
    }
  };

  const hasMarcelAndOther =
    summary !== null &&
    (weights["Statcast-Marcel"] ?? summary.consensus_weights?.["Statcast-Marcel"] ?? 0) > 0 &&
    summary.systems.some(
      (s) => s.system_name !== "Statcast-Marcel" && (weights[s.system_name] ?? s.weight ?? 0) > 0
    );

  const handleZeroMarcel = () => {
    const next = { ...weights, "Statcast-Marcel": 0 };
    void handleSaveWeights(next);
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-2.5">
        <Layers className="w-5 h-5 text-amber-400" />
        <div>
          <h1 className="text-xl font-bold text-slate-100">Projections &amp; Consensus Lab</h1>
          <p className="text-xs text-slate-400">
            Import FanGraphs Membership CSVs (ATC, THE BAT X, Steamer, ZiPS, OOPSY), tune consensus blend weights, and spot ADP values
          </p>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}
      {uploadResult && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-xs text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {uploadResult}
        </div>
      )}

      {/* Upload + Consensus Weights */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            <FileUp className="w-4 h-4 text-amber-400" />
            Import FanGraphs CSV Export
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
            <label className="space-y-1">
              <span className="text-slate-400 block">System</span>
              <select
                value={systemPreset}
                onChange={(e) => setSystemPreset(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                {SYSTEM_PRESETS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block">Import Kind</span>
              <select
                value={importKind}
                onChange={(e) => {
                  const val = e.target.value as "projection" | "leaderboard" | "nfbc_adp" | "adp";
                  setImportKind(val);
                  if (val === "nfbc_adp") setSystemPreset("NFBC ADP");
                }}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                <option value="projection">FanGraphs Projection CSV</option>
                <option value="nfbc_adp">NFBC ADP Export (CSV/TSV)</option>
                <option value="leaderboard">Statcast / FG Leaderboard</option>
                <option value="adp">Generic ADP Only</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block">Season</span>
              <input
                type="number"
                value={season}
                onChange={(e) => setSeason(Number(e.target.value) || 2027)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block">Player Pool</span>
              <select
                value={playerTypeOverride}
                onChange={(e) => setPlayerTypeOverride(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                <option value="">Auto-Detect</option>
                <option value="batter">Batters</option>
                <option value="pitcher">Pitchers</option>
              </select>
            </label>
          </div>

          {systemPreset === "Custom" && (
            <input
              type="text"
              value={customSystem}
              onChange={(e) => setCustomSystem(e.target.value)}
              placeholder="Custom projection system name..."
              className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
            />
          )}

          <div
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              const f = e.dataTransfer.files?.[0];
              if (f) void handleFileUpload(f);
            }}
            className="border-2 border-dashed border-slate-700 hover:border-amber-400/70 rounded-xl p-6 text-center cursor-pointer transition bg-slate-950/40"
          >
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleFileUpload(f);
              }}
            />
            {uploading ? (
              <div className="flex items-center justify-center gap-2 text-xs text-amber-300">
                <Loader2 className="w-4 h-4 animate-spin" />
                Importing CSV / TSV...
              </div>
            ) : (
              <div className="space-y-1">
                <div className="text-xs font-semibold text-slate-200">
                  {importKind === "nfbc_adp"
                    ? "Drop an NFBC ADP .csv or .tsv export here (supports combined Hitters+Pitchers & Last, First names)"
                    : "Drop a FanGraphs .csv file here or click to browse"}
                </div>
                <div className="text-[11px] text-slate-500">
                  Matches players automatically by MLBAMID, FanGraphs PlayerId, or normalized name (with Min/Max pick ranges)
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Consensus Blend Weights */}
        <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">Consensus Blend Weights</h2>
            <div className="flex items-center gap-2">
              {hasMarcelAndOther && (
                <button
                  type="button"
                  onClick={handleZeroMarcel}
                  disabled={savingWeights}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold disabled:opacity-50"
                  title="Zero out Statcast-Marcel so consensus blends only your imported FanGraphs systems"
                >
                  FanGraphs Only (Marcel = 0)
                </button>
              )}
              <button
                type="button"
                onClick={() => void handleSaveWeights()}
                disabled={savingWeights}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                {savingWeights ? "Saving..." : "Apply Weights"}
              </button>
            </div>
          </div>

          {savedWeightsMsg && (
            <div className="text-xs text-emerald-400 font-medium">Consensus weights saved!</div>
          )}

          {summary && summary.systems.length > 0 ? (
            <div className="space-y-3">
              {summary.systems.map((sys) => {
                const w = weights[sys.system_name] ?? sys.weight ?? 1.0;
                return (
                  <div key={sys.system_name} className="space-y-1 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-200">
                        {sys.system_name}{" "}
                        <span className="text-[11px] font-normal text-slate-400">
                          ({sys.batters}B / {sys.pitchers}P)
                        </span>
                      </span>
                      <span className="font-bold text-amber-300 tabular-nums">{w.toFixed(1)}x</span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={5}
                      step={0.5}
                      value={w}
                      onChange={(e) =>
                        setWeights((prev) => ({
                          ...prev,
                          [sys.system_name]: Number(e.target.value),
                        }))
                      }
                      className="w-full accent-amber-400"
                    />
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              Sync MLB data or upload FanGraphs projection CSVs to configure consensus weights.
            </p>
          )}
        </div>
      </div>

      {/* Sleepers vs Busts */}
      {summary && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-400">
              <TrendingUp className="w-4 h-4" />
              Top ADP Value Sleepers
            </div>
            {summary.top_sleepers.length === 0 ? (
              <p className="text-xs text-slate-500 py-4">
                Import a CSV with an ADP column to reveal ADP value sleepers.
              </p>
            ) : (
              <div className="divide-y divide-slate-800/70">
                {summary.top_sleepers.map((p) => (
                  <div
                    key={p.player_id}
                    onClick={() => onSelectPlayer(p.player_id)}
                    className="py-2 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 px-2 rounded"
                  >
                    <div>
                      <span className="font-semibold text-slate-100">{p.name}</span>{" "}
                      <span className="text-[11px] text-slate-400">
                        {p.team} · {p.primary_pos} · ADP {p.adp?.toFixed(1)}
                      </span>
                    </div>
                    <div className="flex items-center gap-2.5 tabular-nums">
                      <TagPillButton
                        tag={taggedMap?.[p.player_id]}
                        onChangeTag={(nextTag) => void onQuickTag?.(p.player_id, nextTag)}
                      />
                      <span className="text-slate-300 font-semibold">${p.dollars.toFixed(1)}</span>
                      <span className="text-emerald-400 font-bold">
                        +${p.adp_surplus?.toFixed(1)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-rose-400">
              <TrendingDown className="w-4 h-4" />
              Overpriced vs ADP (Fade Candidates)
            </div>
            {summary.top_busts.length === 0 ? (
              <p className="text-xs text-slate-500 py-4">
                Import a CSV with an ADP column to spot overpriced ADP picks.
              </p>
            ) : (
              <div className="divide-y divide-slate-800/70">
                {summary.top_busts.map((p) => (
                  <div
                    key={p.player_id}
                    onClick={() => onSelectPlayer(p.player_id)}
                    className="py-2 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 px-2 rounded"
                  >
                    <div>
                      <span className="font-semibold text-slate-100">{p.name}</span>{" "}
                      <span className="text-[11px] text-slate-400">
                        {p.team} · {p.primary_pos} · ADP {p.adp?.toFixed(1)}
                      </span>
                    </div>
                    <div className="flex items-center gap-2.5 tabular-nums">
                      <TagPillButton
                        tag={taggedMap?.[p.player_id]}
                        onChangeTag={(nextTag) => void onQuickTag?.(p.player_id, nextTag)}
                      />
                      <span className="text-slate-300 font-semibold">${p.dollars.toFixed(1)}</span>
                      <span className="text-rose-400 font-bold">
                        -${Math.abs(p.adp_surplus ?? 0).toFixed(1)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* NFBC ADP Risers & Fallers (30d) */}
      {summary && (
        (summary.adp_risers && summary.adp_risers.length > 0) ||
        (summary.adp_fallers && summary.adp_fallers.length > 0) ? (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-400">
                  <TrendingUp className="w-4 h-4" />
                  NFBC ADP Risers (30d Steamers)
                </div>
                <span className="text-[10px] text-slate-500">Drafted earlier</span>
              </div>
              <div className="divide-y divide-slate-800/70">
                {(summary.adp_risers || []).map((p) => (
                  <div
                    key={p.player_id}
                    onClick={() => onSelectPlayer(p.player_id)}
                    className="py-2 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 px-2 rounded"
                  >
                    <div>
                      <span className="font-semibold text-slate-100">{p.name}</span>{" "}
                      <span className="text-[11px] text-slate-400">
                        {p.team} · {p.primary_pos} · Now {p.adp?.toFixed(1)}
                      </span>
                    </div>
                    <div className="flex items-center gap-2.5 tabular-nums">
                      <TagPillButton
                        tag={taggedMap?.[p.player_id]}
                        onChangeTag={(nextTag) => void onQuickTag?.(p.player_id, nextTag)}
                      />
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-bold">
                        ↑{Math.round(Math.abs(p.adp_delta ?? 0))} picks
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-rose-400">
                  <TrendingDown className="w-4 h-4" />
                  NFBC ADP Fallers (30d Fades)
                </div>
                <span className="text-[10px] text-slate-500">Dropping down boards</span>
              </div>
              <div className="divide-y divide-slate-800/70">
                {(summary.adp_fallers || []).map((p) => (
                  <div
                    key={p.player_id}
                    onClick={() => onSelectPlayer(p.player_id)}
                    className="py-2 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 px-2 rounded"
                  >
                    <div>
                      <span className="font-semibold text-slate-100">{p.name}</span>{" "}
                      <span className="text-[11px] text-slate-400">
                        {p.team} · {p.primary_pos} · Now {p.adp?.toFixed(1)}
                      </span>
                    </div>
                    <div className="flex items-center gap-2.5 tabular-nums">
                      <TagPillButton
                        tag={taggedMap?.[p.player_id]}
                        onChangeTag={(nextTag) => void onQuickTag?.(p.player_id, nextTag)}
                      />
                      <span className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 font-bold">
                        ↓{Math.round(Math.abs(p.adp_delta ?? 0))} picks
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-3 text-xs text-slate-400">
            <span className="font-semibold text-slate-300">NFBC ADP Movers (30d):</span>{" "}
            Import a fresh NFBC ADP CSV on a subsequent day to track 30-day draft risers and fallers automatically.
          </div>
        )
      )}

      {/* Inter-System Disagreement */}
      {summary && summary.high_variance.length > 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
            Highest System Disagreement (Dollar Spread Across Imported Projections)
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                  <th className="py-2 px-3">Player</th>
                  <th className="py-2 px-2">Pos</th>
                  <th className="py-2 px-2 text-right">Consensus $</th>
                  <th className="py-2 px-2 text-right">Spread</th>
                  <th className="py-2 px-3">By System ($)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {summary.high_variance.map((item) => (
                  <tr
                    key={item.player_id}
                    onClick={() => onSelectPlayer(item.player_id)}
                    className="cursor-pointer hover:bg-slate-800/45"
                  >
                    <td className="py-2 px-3 font-semibold text-slate-100">
                      <div className="flex items-center gap-2">
                        <TagPillButton
                          tag={taggedMap?.[item.player_id]}
                          onChangeTag={(nextTag) => void onQuickTag?.(item.player_id, nextTag)}
                        />
                        <span>
                          {item.name} <span className="text-slate-400 font-normal">{item.team}</span>
                        </span>
                      </div>
                    </td>
                    <td className="py-2 px-2 text-slate-300">{item.primary_pos}</td>
                    <td className="py-2 px-2 text-right font-bold text-amber-300 tabular-nums">
                      ${item.consensus_dollars.toFixed(1)}
                    </td>
                    <td className="py-2 px-2 text-right font-bold text-cyan-300 tabular-nums">
                      ±${item.spread_dollars.toFixed(1)}
                    </td>
                    <td className="py-2 px-3 flex flex-wrap gap-1.5">
                      {Object.entries(item.system_dollars).map(([sname, d]) => (
                        <span
                          key={sname}
                          className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[11px] tabular-nums text-slate-300"
                        >
                          {sname}: <strong className="text-slate-100">${d.toFixed(1)}</strong>
                        </span>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
