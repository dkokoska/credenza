import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Database,
  Loader2,
  RefreshCw,
  Save,
  Sliders,
  Trash2,
} from "lucide-react";
import { baseballApi } from "../api";
import type {
  BaseballLeagueSettings,
  ImportLogItem,
  MlbSyncResponse,
  RosterSyncResponse,
  SpringSyncResponse,
} from "../types";

interface Props {
  dataVersion: number;
  onDataChanged: () => void;
}

const ALL_HITTING_CATS = ["R", "HR", "RBI", "SB", "AVG", "OBP", "SLG", "OPS", "H", "BB"];
const ALL_PITCHING_CATS = ["W", "QS", "SV", "HLD", "SV+HLD", "SO", "ERA", "WHIP", "K9", "FIP"];
const SLOT_KEYS = ["C", "1B", "2B", "3B", "SS", "MI", "CI", "OF", "UTIL", "SP", "RP", "P"];

const PRESET_BUTTONS = [
  { id: "nfbc_dc", label: "NFBC Draft Champions (15-Team, 50-Rd)" },
  { id: "15_5x5", label: "15-Team 5x5 Main Event" },
  { id: "12_5x5", label: "12-Team 5x5 Auction" },
  { id: "12_6x6", label: "12-Team 6x6 OBP + QS/SV+HLD" },
  { id: "10_5x5", label: "10-Team 5x5 Standard" },
];

export const LeagueDataHubPage: React.FC<Props> = ({ dataVersion, onDataChanged }) => {
  const [settings, setSettings] = useState<BaseballLeagueSettings | null>(null);
  const [imports, setImports] = useState<ImportLogItem[]>([]);
  const [syncSeason, setSyncSeason] = useState<number>(2026);
  const [syncing, setSyncing] = useState(false);
  const [syncingRosters, setSyncingRosters] = useState(false);
  const [syncingSpring, setSyncingSpring] = useState(false);
  const [syncSummary, setSyncSummary] = useState<MlbSyncResponse | null>(null);
  const [rosterSummary, setRosterSummary] = useState<RosterSyncResponse | null>(null);
  const [springSummary, setSpringSummary] = useState<SpringSyncResponse | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([baseballApi.getSettings(), baseballApi.getImports()])
      .then(([s, imps]) => {
        setSettings(s);
        setSyncSeason(s.active_season || 2026);
        setImports(imps);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load league hub"));
  }, [dataVersion]);

  const handleSyncMlb = async () => {
    setSyncing(true);
    setError(null);
    setSyncSummary(null);
    try {
      const res = await baseballApi.syncMlbStats(syncSeason);
      setSyncSummary(res);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "MLB + Statcast sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleSyncRosters = async () => {
    setSyncingRosters(true);
    setError(null);
    setRosterSummary(null);
    try {
      const res = await baseballApi.syncRosters();
      setRosterSummary(res);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "MLB roster & IL sync failed");
    } finally {
      setSyncingRosters(false);
    }
  };

  const handleSyncSpring = async () => {
    setSyncingSpring(true);
    setError(null);
    setSpringSummary(null);
    try {
      const res = await baseballApi.syncSpringStats(syncSeason);
      setSpringSummary(res);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Spring Training stats sync failed");
    } finally {
      setSyncingSpring(false);
    }
  };

  const handleApplyPreset = async (presetId: string) => {
    setSaving(true);
    setError(null);
    try {
      const updated = await baseballApi.applyPreset(presetId);
      setSettings(updated);
      setSavedMsg(true);
      setTimeout(() => setSavedMsg(false), 2500);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply preset");
    } finally {
      setSaving(false);
    }
  };

  const handleSave = async () => {
    if (!settings) return;
    setSaving(true);
    setSavedMsg(false);
    setError(null);
    try {
      const updated = await baseballApi.saveSettings(settings);
      setSettings(updated);
      setSavedMsg(true);
      setTimeout(() => setSavedMsg(false), 2500);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save league configuration");
    } finally {
      setSaving(false);
    }
  };

  const toggleCategory = (group: "hitting" | "pitching", cat: string) => {
    if (!settings) return;
    const key = group === "hitting" ? "hitting_categories" : "pitching_categories";
    const cur = settings[key];
    const next = cur.includes(cat) ? cur.filter((c) => c !== cat) : [...cur, cat];
    if (next.length === 0) return;
    setSettings({ ...settings, [key]: next });
  };

  const handleDeleteSystem = async (sysName: string) => {
    await baseballApi.deleteProjectionSystem(sysName);
    onDataChanged();
  };

  if (!settings) {
    return <div className="py-12 text-center text-sm text-slate-400">Loading league hub...</div>;
  }

  return (
    <div className="max-w-5xl space-y-6">
      <div className="flex items-center gap-2.5">
        <Database className="w-5 h-5 text-amber-400" />
        <div>
          <h1 className="text-xl font-bold text-slate-100">League Configuration &amp; Data Hub</h1>
          <p className="text-xs text-slate-400">
            Sync live MLB Stats API &amp; Baseball Savant Statcast data, customize Roto scoring categories &amp; roster slots, and manage imports
          </p>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* 1. MLB & Statcast Sync */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-100">
              Live MLB Stats API &amp; Baseball Savant Statcast Sync
            </h2>
            <p className="text-xs text-slate-400">
              Pulls full season hitting &amp; pitching stats, expected Statcast metrics (xBA, xSLG, xwOBA, xERA, Barrel%, HardHit%), and generates Statcast-Marcel preseason projections.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={syncSeason}
              onChange={(e) => setSyncSeason(Number(e.target.value))}
              className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
            >
              <option value={2026}>2026 Season</option>
              <option value={2025}>2025 Season</option>
              <option value={2024}>2024 Season</option>
            </select>
            <button
              type="button"
              disabled={syncing}
              onClick={() => void handleSyncMlb()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
            >
              {syncing ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
              {syncing ? "Syncing..." : "Sync MLB & Statcast"}
            </button>
            <button
              type="button"
              disabled={syncingRosters}
              onClick={() => void handleSyncRosters()}
              className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-emerald-500/40 text-emerald-300 text-xs font-semibold disabled:opacity-50"
            >
              {syncingRosters ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
              {syncingRosters ? "Syncing Rosters..." : "Sync Rosters & IL"}
            </button>
            <button
              type="button"
              disabled={syncingSpring}
              onClick={() => void handleSyncSpring()}
              className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-amber-500/40 text-amber-300 text-xs font-semibold disabled:opacity-50"
            >
              {syncingSpring ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
              {syncingSpring ? "Syncing Spring..." : "Sync Spring Stats"}
            </button>
          </div>
        </div>

        {syncSummary && (
          <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 space-y-1">
            <div className="font-semibold flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4" />
              Synced {syncSummary.season} MLB Season -&gt; {syncSummary.target_projection_season} Statcast-Marcel Projections
            </div>
            <div className="text-slate-300">
              Batters: {syncSummary.batters_synced} (Statcast matched: {syncSummary.statcast_batters_matched}) · Pitchers:{" "}
              {syncSummary.pitchers_synced} (Statcast matched: {syncSummary.statcast_pitchers_matched}) · Marcel rows:{" "}
              {syncSummary.marcel_projections_created}
            </div>
            <div className="text-slate-400 text-[11px]">
              Bat Tracking: {syncSummary.bat_tracking_matched ?? 0} · Sprint Speed:{" "}
              {syncSummary.sprint_speed_matched ?? 0} · 2H Splits: {syncSummary.h2_splits_matched ?? 0} ·{" "}
              Rosters: {syncSummary.rosters_synced ?? 0} ({syncSummary.il_players_synced ?? 0} IL)
              {syncSummary.prev_season_synced
                ? ` · Prior Year YoY Synced: ${syncSummary.prev_season_synced}`
                : ""}
            </div>
            {syncSummary.warnings.length > 0 && (
              <div className="text-amber-300 text-[11px]">
                Warnings: {syncSummary.warnings.join(" | ")}
              </div>
            )}
          </div>
        )}

        {rosterSummary && (
          <div className="p-3 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-xs text-cyan-200 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-cyan-300" />
            Synced {rosterSummary.teams_synced} MLB 40-Man &amp; Depth Chart rosters ·{" "}
            {rosterSummary.players_matched} matched · {rosterSummary.players_created} added ·{" "}
            {rosterSummary.il_count} players on IL/Suspended.
          </div>
        )}

        {springSummary && (
          <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-amber-300" />
            Synced {springSummary.season} Spring Training stats · {springSummary.batters_synced} batters &amp;{" "}
            {springSummary.pitchers_synced} pitchers matched ({springSummary.batters_synced + springSummary.pitchers_synced} total).
          </div>
        )}
      </div>

      {/* 2. Roto League Settings */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Sliders className="w-4 h-4 text-amber-400" />
            <h2 className="text-base font-semibold text-slate-100">Roto League Scoring &amp; Roster Rules</h2>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {PRESET_BUTTONS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => void handleApplyPreset(p.id)}
                className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <label className="space-y-1 col-span-2">
            <span className="text-slate-400 block">League Name</span>
            <input
              type="text"
              value={settings.name}
              onChange={(e) => setSettings({ ...settings, name: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Draft Format</span>
            <select
              value={settings.draft_type || "snake"}
              onChange={(e) => setSettings({ ...settings, draft_type: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            >
              <option value="snake">Snake (Draft Champions)</option>
              <option value="auction">Auction ($)</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Teams</span>
            <input
              type="number"
              min={4}
              max={30}
              value={settings.num_teams}
              onChange={(e) => setSettings({ ...settings, num_teams: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Draft Rounds</span>
            <input
              type="number"
              min={10}
              max={60}
              value={settings.draft_rounds}
              onChange={(e) => setSettings({ ...settings, draft_rounds: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">My KDS Draft Slot</span>
            <input
              type="number"
              min={1}
              max={settings.num_teams}
              value={settings.draft_slot}
              onChange={(e) => setSettings({ ...settings, draft_slot: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Bench / Reserve Slots</span>
            <input
              type="number"
              min={0}
              max={40}
              value={settings.bench_slots}
              onChange={(e) => setSettings({ ...settings, bench_slots: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Innings Min Floor (IP)</span>
            <input
              type="number"
              min={0}
              max={2000}
              value={settings.min_ip}
              onChange={(e) => setSettings({ ...settings, min_ip: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Auction Budget ($)</span>
            <input
              type="number"
              min={50}
              max={2000}
              value={settings.budget}
              onChange={(e) => setSettings({ ...settings, budget: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
        </div>

        {/* Hitter / Pitcher Budget Split */}
        <div className="space-y-1 text-xs">
          <div className="flex justify-between">
            <span className="text-slate-300">
              Hitter / Pitcher Dollar Split:{" "}
              <strong className="text-amber-300">{settings.hitter_budget_pct.toFixed(0)}% Hitters</strong> /{" "}
              <strong className="text-cyan-300">{(100 - settings.hitter_budget_pct).toFixed(0)}% Pitchers</strong>
            </span>
          </div>
          <input
            type="range"
            min={50}
            max={80}
            step={1}
            value={settings.hitter_budget_pct}
            onChange={(e) => setSettings({ ...settings, hitter_budget_pct: Number(e.target.value) })}
            className="w-full accent-amber-400"
          />
        </div>

        {/* Roster Slots */}
        <div className="space-y-2 text-xs">
          <div className="text-slate-300 font-semibold">Starting Roster Slots per Team</div>
          <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-12 gap-2">
            {SLOT_KEYS.map((slot) => (
              <label key={slot} className="space-y-1 text-center">
                <span className="text-[11px] font-bold text-slate-400 block">{slot}</span>
                <input
                  type="number"
                  min={0}
                  max={15}
                  value={settings.roster_slots[slot] ?? 0}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      roster_slots: {
                        ...settings.roster_slots,
                        [slot]: Math.max(0, Number(e.target.value)),
                      },
                    })
                  }
                  className="w-full px-1.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-center text-slate-100 tabular-nums"
                />
              </label>
            ))}
          </div>
        </div>

        {/* Categories */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="space-y-2">
            <div className="text-slate-300 font-semibold">Hitting Roto Categories</div>
            <div className="flex flex-wrap gap-1.5">
              {ALL_HITTING_CATS.map((cat) => {
                const active = settings.hitting_categories.includes(cat);
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => toggleCategory("hitting", cat)}
                    className={`px-2.5 py-1 rounded-md border font-semibold transition ${
                      active
                        ? "bg-amber-500/20 border-amber-400/50 text-amber-300"
                        : "bg-slate-950 border-slate-800 text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    {cat}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-2">
            <div className="text-slate-300 font-semibold">Pitching Roto Categories</div>
            <div className="flex flex-wrap gap-1.5">
              {ALL_PITCHING_CATS.map((cat) => {
                const active = settings.pitching_categories.includes(cat);
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => toggleCategory("pitching", cat)}
                    className={`px-2.5 py-1 rounded-md border font-semibold transition ${
                      active
                        ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-300"
                        : "bg-slate-950 border-slate-800 text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    {cat}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSave()}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {saving ? "Saving..." : "Save Roto League Rules"}
          </button>
          {savedMsg && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
              <CheckCircle2 className="w-4 h-4" /> Saved!
            </span>
          )}
        </div>
      </div>

      {/* 3. Import Log */}
      {imports.length > 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
            Recent Syncs &amp; FanGraphs CSV Imports
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-500">
                  <th className="py-2 px-2">System</th>
                  <th className="py-2 px-2">Source</th>
                  <th className="py-2 px-2">Season</th>
                  <th className="py-2 px-2 text-right">Rows</th>
                  <th className="py-2 px-2">Notes</th>
                  <th className="py-2 px-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {imports.map((imp) => (
                  <tr key={imp.id}>
                    <td className="py-2 px-2 font-semibold text-slate-100">{imp.system_name}</td>
                    <td className="py-2 px-2 text-slate-400">{imp.source_type}</td>
                    <td className="py-2 px-2 tabular-nums text-slate-300">{imp.season}</td>
                    <td className="py-2 px-2 text-right tabular-nums text-emerald-400 font-semibold">
                      {imp.row_count}
                    </td>
                    <td className="py-2 px-2 text-slate-400 truncate max-w-xs">{imp.notes}</td>
                    <td className="py-2 px-2 text-right">
                      {imp.source_type === "fangraphs_csv" && (
                        <button
                          type="button"
                          onClick={() => void handleDeleteSystem(imp.system_name)}
                          className="p-1 rounded text-slate-500 hover:text-rose-400 hover:bg-slate-800"
                          title={`Remove ${imp.system_name} projections`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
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
