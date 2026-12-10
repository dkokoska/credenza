import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Check,
  Database,
  GitCompare,
  Layers,
  Loader2,
  RefreshCw,
  Search,
  Trophy,
  UserPlus,
  UserX,
} from "lucide-react";
import { baseballApi } from "../api";
import { BreakoutBadge } from "../components/BreakoutBadge";
import { ExposureBadge } from "../components/ExposureBadge";
import { RosterBadge } from "../components/RosterBadge";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type { LocalPlayerBadge, PlayerRaterResponse, PlayerRaterRow } from "../types";

interface Props {
  source: string;
  draftId?: number;
  onChangeSource: (src: string) => void;
  dataVersion: number;
  onSelectPlayer: (playerId: number) => void;
  onDataChanged: () => void;
  onNavigateHash: (hash: string) => void;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
  onOpenTeamDepthChart?: (team: string) => void;
  compareIds?: number[];
  onToggleCompare?: (playerId: number) => void;
}

type PosTypeFilter = "bat" | "pit" | "all";
type DisplayMode = "stats" | "dollars" | "z";
type UpsideTilt = "off" | "mild" | "aggressive";

const UPSIDE_TILT_STORAGE_KEY = "baseball_upside_tilt";

function getTiltedValues(
  p: PlayerRaterRow,
  tilt: UpsideTilt
): { z: number; dollars: number; deltaZ: number; deltaDollars: number } {
  if (tilt === "off" || p.breakout_score === null || p.breakout_score === undefined) {
    return { z: p.total_z, dollars: p.dollars, deltaZ: 0, deltaDollars: 0 };
  }
  const s = Math.max(-30, Math.min(30, p.breakout_score));
  const zMult = tilt === "aggressive" ? 1.2 : 0.6;
  const dMult = tilt === "aggressive" ? 5.0 : 2.5;
  const deltaZ = Number(((s / 20) * zMult).toFixed(2));
  const deltaDollars = Number(((s / 20) * dMult).toFixed(1));
  return {
    z: Number((p.total_z + deltaZ).toFixed(2)),
    dollars: Number((p.dollars + deltaDollars).toFixed(1)),
    deltaZ,
    deltaDollars,
  };
}

const BAT_POSITIONS = ["ALL", "C", "1B", "2B", "3B", "SS", "OF", "DH", "MI", "CI", "IF"];
const PIT_POSITIONS = ["ALL", "SP", "RP"];

function fmtStatCell(cat: string, stats: Record<string, number | null | undefined>): string {
  const c = cat.toUpperCase();
  const key =
    c === "SO" || c === "K"
      ? stats.k !== undefined
        ? "k"
        : "so"
      : c === "SV+HLD"
      ? "sv_hld"
      : c === "K/9"
      ? "k9"
      : c === "K-BB%"
      ? "k_bb_pct"
      : c.toLowerCase();
  const val = stats[key];
  if (val === null || val === undefined) return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  if (c === "AVG" || c === "OBP" || c === "SLG" || c === "OPS" || c === "WOBA") {
    return n.toFixed(3).replace(/^0(?=\.)/, "");
  }
  if (c === "ERA" || c === "WHIP" || c === "K9" || c === "K/9" || c === "FIP") {
    return n.toFixed(2);
  }
  if (c === "K-BB%") return `${n.toFixed(1)}%`;
  return Math.round(n).toString();
}

export const PlayerRaterPage: React.FC<Props> = ({
  source,
  draftId,
  onChangeSource,
  dataVersion,
  onSelectPlayer,
  onDataChanged,
  onNavigateHash,
  onQuickTag,
  onOpenTeamDepthChart,
  compareIds,
  onToggleCompare,
}) => {
  const [data, setData] = useState<PlayerRaterResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [posType, setPosType] = useState<PosTypeFilter>("bat");
  const [posFilter, setPosFilter] = useState("ALL");
  const [teamFilter, setTeamFilter] = useState("ALL");
  const [displayMode, setDisplayMode] = useState<DisplayMode>("stats");
  const [hideDrafted, setHideDrafted] = useState(false);
  const [hideIl, setHideIl] = useState(false);
  const [roleFilter, setRoleFilter] = useState("all");
  const [tagFilter, setTagFilter] = useState("ALL");
  const [radarFilter, setRadarFilter] = useState("all");
  const [showScarcity, setShowScarcity] = useState(false);
  const [upsideTilt, setUpsideTilt] = useState<UpsideTilt>(() => {
    const saved = localStorage.getItem(UPSIDE_TILT_STORAGE_KEY);
    return saved === "mild" || saved === "aggressive" ? saved : "off";
  });
  const [search, setSearch] = useState("");

  const [sortKey, setSortKey] = useState<string>("dollars");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [localBadgeMap, setLocalBadgeMap] = useState<Record<number, LocalPlayerBadge>>({});

  useEffect(() => {
    baseballApi
      .getLocalPlayerBadges()
      .then((res) => {
        if (!res?.badges) return;
        const map: Record<number, LocalPlayerBadge> = {};
        for (const b of res.badges) {
          if (b.player_id != null && !map[b.player_id]) {
            map[b.player_id] = b;
          }
        }
        setLocalBadgeMap(map);
      })
      .catch(() => {});
  }, [dataVersion]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    baseballApi
      .getRater({
        source,
        draft_id: draftId,
        pos_type: posType,
        pos: posFilter,
        team: teamFilter,
        hide_drafted: hideDrafted,
        hide_il: hideIl,
        role: roleFilter,
        tag: tagFilter,
        radar: radarFilter,
        q: search,
        limit: 400,
      })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load player rater");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [source, draftId, posType, posFilter, teamFilter, hideDrafted, hideIl, roleFilter, tagFilter, radarFilter, search, dataVersion]);

  const activeCategories = useMemo(() => {
    if (!data) return [];
    if (posType === "bat") return data.hitting_categories;
    if (posType === "pit") return data.pitching_categories;
    return [];
  }, [data, posType]);

  const posOptions = posType === "bat" ? BAT_POSITIONS : posType === "pit" ? PIT_POSITIONS : ["ALL"];

  const toggleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      const lowerBetter =
        key === "overall_rank" ||
        key === "adp" ||
        (displayMode === "stats" && (key === "cat:ERA" || key === "cat:WHIP" || key === "cat:FIP"));
      setSortDir(lowerBetter || key === "name" ? "asc" : "desc");
    }
  };

  const sortedPlayers = useMemo(() => {
    if (!data) return [];
    const arr = [...data.players];
    const getSortVal = (p: PlayerRaterRow, k: string): number | string => {
      if (k === "overall_rank") return p.overall_rank || 9999;
      if (k === "name") return p.name.toLowerCase();
      if (k === "adp") return p.adp ?? 9999;
      if (k === "rank_vs_adp") return p.rank_vs_adp ?? -9999;
      if (k === "adp_surplus") return p.adp_surplus ?? -9999;
      if (k === "breakout_score") return p.breakout_score ?? -9999;
      if (k === "total_z") return getTiltedValues(p, upsideTilt).z;
      if (k === "dollars") return getTiltedValues(p, upsideTilt).dollars;
      if (k === "volume") return Number(p.player_type === "batter" ? p.stats.pa ?? 0 : p.stats.ip ?? 0);
      if (k.startsWith("cat:")) {
        const cat = k.slice(4);
        if (displayMode === "dollars") return p.m_by_cat[cat] ?? -999;
        if (displayMode === "z") return p.z_by_cat[cat] ?? -999;
        const c = cat.toUpperCase();
        const key =
          c === "SO" || c === "K"
            ? p.stats.k !== undefined
              ? "k"
              : "so"
            : c === "SV+HLD"
            ? "sv_hld"
            : c === "K/9"
            ? "k9"
            : c === "K-BB%"
            ? "k_bb_pct"
            : c.toLowerCase();
        return Number(p.stats[key] ?? -999);
      }
      return p.dollars;
    };
    arr.sort((a, b) => {
      const va = getSortVal(a, sortKey);
      const vb = getSortVal(b, sortKey);
      let cmp = 0;
      if (typeof va === "string" && typeof vb === "string") {
        cmp = va.localeCompare(vb);
      } else {
        cmp = Number(va) - Number(vb);
      }
      return sortDir === "asc" ? cmp : -cmp;
    });
    return arr;
  }, [data, sortKey, sortDir, displayMode, upsideTilt]);

  const sortIcon = (key: string) => {
    if (sortKey !== key) return <ArrowUpDown className="w-3 h-3 opacity-35" />;
    return sortDir === "asc" ? (
      <ArrowUp className="w-3 h-3 text-amber-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-amber-400" />
    );
  };

  const handleQuickTag = async (playerId: number, nextTag: DraftTag) => {
    if (onQuickTag) {
      await onQuickTag(playerId, nextTag);
      return;
    }
    await baseballApi.updateDraftState(
      playerId,
      { tag: nextTag, auto_advance: false },
      source,
      draftId
    );
    onDataChanged();
  };

  const handleQuickDraft = async (p: PlayerRaterRow, e: React.MouseEvent) => {
    e.stopPropagation();
    const nextStatus = p.draft_status === "my_team" ? "available" : "my_team";
    const price =
      nextStatus === "my_team" ? Math.max(1, Math.round(p.dollars)) : null;
    await baseballApi.updateDraftState(
      p.player_id,
      { status: nextStatus, drafted_price: price },
      source,
      draftId
    );
    onDataChanged();
  };

  const handleQuickTaken = async (p: PlayerRaterRow, e: React.MouseEvent) => {
    e.stopPropagation();
    const nextStatus = p.draft_status === "drafted" ? "available" : "drafted";
    await baseballApi.updateDraftState(
      p.player_id,
      { status: nextStatus },
      source,
      draftId
    );
    onDataChanged();
  };

  const handleOneClickSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await baseballApi.syncMlbStats();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "MLB sync failed");
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Trophy className="w-5 h-5 text-amber-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Preseason Roto Player Rater</h1>
            <p className="text-xs text-slate-400">
              Custom category Z-scores, positional replacement auction dollars, and ADP surplus across MLB + FanGraphs projections
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleOneClickSync()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-emerald-300 disabled:opacity-50"
          >
            {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            {syncing ? "Syncing MLB + Statcast..." : "Sync MLB + Statcast"}
          </button>
          <button
            type="button"
            onClick={() => onNavigateHash("#/baseball/projections")}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold"
          >
            <Database className="w-3.5 h-3.5" />
            Import FanGraphs CSV
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* KPI Strip */}
      {data && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Active Pool
            </div>
            <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
              {data.total_count} players
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Projection Source
            </div>
            <div className="text-sm font-bold text-amber-300 mt-0.5 truncate">
              {data.source === "consensus" ? "Blended Consensus" : data.source}{" "}
              <span className="text-xs font-normal text-slate-400">({data.projection_season})</span>
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Scoring Categories
            </div>
            <div className="text-xs font-semibold text-cyan-300 mt-1 truncate">
              {data.hitting_categories.length}x{data.pitching_categories.length} Roto
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Draft Progress
            </div>
            <div className="text-sm font-bold text-emerald-400 tabular-nums mt-0.5">
              {data.my_team_count} mine ·{" "}
              <span className="text-slate-400 font-normal">{data.drafted_count} total drafted</span>
            </div>
          </div>
        </div>
      )}

      {/* Controls Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-2.5 text-xs">
        <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
          {(
            [
              { id: "bat", label: "Batters" },
              { id: "pit", label: "Pitchers" },
              { id: "all", label: "Bat + Pit" },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setPosType(t.id);
                setPosFilter("ALL");
              }}
              className={`px-3 py-1.5 rounded-md font-semibold transition ${
                posType === t.id
                  ? "bg-amber-500/20 text-amber-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <select
          value={posFilter}
          onChange={(e) => setPosFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
        >
          {posOptions.map((p) => (
            <option key={p} value={p}>
              {p === "ALL" ? "All Positions" : p}
            </option>
          ))}
        </select>

        <select
          value={teamFilter}
          onChange={(e) => setTeamFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
        >
          <option value="ALL">All Teams</option>
          {(data?.available_teams || []).map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>

        <select
          value={source}
          onChange={(e) => onChangeSource(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-amber-300 font-medium"
        >
          {(data?.available_sources || ["consensus"]).map((s) => (
            <option key={s} value={s}>
              {s === "consensus" ? "Consensus Blend" : s === "actual" ? "Actual Season Stats" : s}
            </option>
          ))}
        </select>

        {posType !== "all" && (
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
            {(
              [
                { id: "stats", label: "Stats" },
                { id: "dollars", label: "Dollars ($)" },
                { id: "z", label: "Z-Scores" },
              ] as const
            ).map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setDisplayMode(m.id)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  displayMode === m.id
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>
        )}

        <select
          value={tagFilter}
          onChange={(e) => setTagFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
        >
          <option value="ALL">All Tags</option>
          <option value="target">Targets</option>
          <option value="sleeper">Sleepers</option>
          <option value="avoid">Avoid</option>
        </select>

        <select
          value={radarFilter}
          onChange={(e) => setRadarFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-emerald-300 font-medium"
        >
          <option value="all">Radar: All</option>
          <option value="buy_low">Radar: Buy Low</option>
          <option value="sell_high">Radar: Sell High</option>
          <option value="skill_jump">Skill Changers (YoY &amp; 2H)</option>
          <option value="unlucky">Statcast Unlucky</option>
          <option value="tools_stuff">Tools &amp; Stuff+</option>
          <option value="deep_stash">DC Deep Stashes</option>
        </select>

        <div
          className="inline-flex items-center gap-1 rounded-lg bg-slate-950 border border-slate-800 p-0.5"
          title="Nudge projected Z and $ up for high-conviction Buy-Low breakouts and down for Sell-High risks (pure projections remain intact when Off)"
        >
          <span className="px-1.5 text-[10px] font-bold uppercase text-slate-500">Tilt</span>
          {(["off", "mild", "aggressive"] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => {
                setUpsideTilt(t);
                localStorage.setItem(UPSIDE_TILT_STORAGE_KEY, t);
              }}
              className={`px-2 py-1 rounded text-[11px] font-semibold capitalize transition ${
                upsideTilt === t
                  ? t === "off"
                    ? "bg-slate-800 text-slate-200"
                    : "bg-emerald-500/20 text-emerald-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {t}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => setShowScarcity((s) => !s)}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
            showScarcity
              ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-300"
              : "bg-slate-950 border-slate-700 text-slate-300 hover:text-slate-100"
          }`}
        >
          <Layers className="w-3.5 h-3.5" />
          Scarcity
        </button>

        <select
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-cyan-300 font-medium"
        >
          <option value="all">Role: All</option>
          <option value="closer">Closers (CL / COMM)</option>
          <option value="sp">Rotation (SP1–SP5)</option>
          <option value="starter">Projected Starters</option>
          <option value="platoon">Platoon Bats</option>
          <option value="il">Injured (IL / Susp)</option>
          <option value="minors">Minors / Non-40</option>
        </select>

        <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer select-none px-1">
          <input
            type="checkbox"
            checked={hideDrafted}
            onChange={(e) => setHideDrafted(e.target.checked)}
            className="accent-amber-400"
          />
          Hide Drafted
        </label>

        <label className="inline-flex items-center gap-1.5 text-rose-300 cursor-pointer select-none px-1">
          <input
            type="checkbox"
            checked={hideIl}
            onChange={(e) => setHideIl(e.target.checked)}
            className="accent-rose-400"
          />
          Hide IL
        </label>

        <div className="relative flex-1 min-w-[180px]">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search player, team, position..."
            className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400"
          />
        </div>
      </div>

      {/* Collapsible Positional Scarcity Breakdown */}
      {showScarcity && data?.positional_scarcity && data.positional_scarcity.length > 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
              Positional Scarcity &amp; Replacement Cliffs (Lower Rep Z = Scarcer Pool)
            </span>
            <span className="text-[11px] text-slate-500">
              Click any position to filter the Rater table below
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                  <th className="py-1.5 px-2">Pos</th>
                  <th className="py-1.5 px-2 text-right">Starter Rep Z</th>
                  <th className="py-1.5 px-2 text-right">DC Reserve Z</th>
                  <th className="py-1.5 px-2 text-right">Top Z</th>
                  <th className="py-1.5 px-2 text-right">Elite Left (Z≥3)</th>
                  <th className="py-1.5 px-2 text-right">Startable Left</th>
                  <th className="py-1.5 px-2 text-right">% Gone</th>
                  <th className="py-1.5 px-2 text-right">Next-Turn Cliff</th>
                  <th className="py-1.5 px-2">Top Available</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 tabular-nums">
                {[...data.positional_scarcity]
                  .sort((a, b) => a.rep_z - b.rep_z)
                  .map((row) => (
                    <tr
                      key={row.position}
                      onClick={() => {
                        setPosType(row.position === "SP" || row.position === "RP" ? "pit" : "bat");
                        setPosFilter(row.position);
                      }}
                      className="cursor-pointer hover:bg-slate-800/40"
                    >
                      <td className="py-1.5 px-2 font-bold text-amber-300">{row.position}</td>
                      <td className="py-1.5 px-2 text-right font-semibold text-slate-200">
                        {row.rep_z >= 0 ? `+${row.rep_z.toFixed(1)}` : row.rep_z.toFixed(1)}
                      </td>
                      <td className="py-1.5 px-2 text-right text-slate-400">
                        {row.dc_reserve_z >= 0 ? `+${row.dc_reserve_z.toFixed(1)}` : row.dc_reserve_z.toFixed(1)}
                      </td>
                      <td className="py-1.5 px-2 text-right text-cyan-300">
                        +{row.top_z.toFixed(1)}
                      </td>
                      <td className="py-1.5 px-2 text-right text-emerald-300">
                        {row.elite_left}/{row.elite_total}
                      </td>
                      <td className="py-1.5 px-2 text-right text-slate-200">
                        {row.startable_left}/{row.startable_total}
                      </td>
                      <td className="py-1.5 px-2 text-right text-slate-400">
                        {row.pct_drafted.toFixed(0)}%
                      </td>
                      <td className="py-1.5 px-2 text-right">
                        <span
                          className={`font-bold ${
                            row.drop_to_next_turn_z >= 2.2
                              ? "text-rose-400"
                              : row.drop_to_next_turn_z >= 1.2
                              ? "text-amber-300"
                              : "text-slate-300"
                          }`}
                        >
                          {row.drop_to_next_turn_z >= 0.4
                            ? `-${row.drop_to_next_turn_z.toFixed(1)}Z`
                            : "Flat"}
                        </span>
                      </td>
                      <td className="py-1.5 px-2 text-slate-200">
                        {row.best_available_name || "—"}
                        {row.best_available_z !== null && row.best_available_z !== undefined && (
                          <span className="text-slate-500 ml-1">
                            ({row.best_available_z >= 0 ? `+${row.best_available_z.toFixed(1)}` : row.best_available_z.toFixed(1)}Z)
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Empty State or Table */}
      {loading && !data ? (
        <div className="py-16 text-center text-sm text-slate-400">
          Loading Fantasy Baseball valuations...
        </div>
      ) : sortedPlayers.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center space-y-4">
          <div className="text-base font-semibold text-slate-200">
            No player stats or projections loaded yet
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Sync live MLB Stats API + Baseball Savant Statcast data in one click to generate baseline projections, or drop in your FanGraphs Membership CSV exports (ATC, THE BAT X, Steamer, ZiPS).
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2.5">
            <button
              type="button"
              disabled={syncing}
              onClick={() => void handleOneClickSync()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
            >
              {syncing ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
              Sync Live MLB &amp; Statcast
            </button>
            <button
              type="button"
              onClick={() => onNavigateHash("#/baseball/projections")}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold"
            >
              Upload FanGraphs CSV
            </button>
          </div>
        </div>
      ) : (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400 select-none">
                  <th onClick={() => toggleSort("overall_rank")} className="py-3 px-3 cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center gap-1"># {sortIcon("overall_rank")}</span>
                  </th>
                  <th onClick={() => toggleSort("name")} className="py-3 px-3 cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center gap-1">Player {sortIcon("name")}</span>
                  </th>
                  <th className="py-3 px-2">Pos</th>
                  <th onClick={() => toggleSort("adp")} className="py-3 px-2 text-right cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center justify-end gap-1">ADP {sortIcon("adp")}</span>
                  </th>
                  <th onClick={() => toggleSort("rank_vs_adp")} className="py-3 px-2 text-right cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center justify-end gap-1">Rank± {sortIcon("rank_vs_adp")}</span>
                  </th>
                  <th onClick={() => toggleSort("volume")} className="py-3 px-2 text-right cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center justify-end gap-1">
                      {posType === "pit" ? "IP" : posType === "bat" ? "PA" : "PA/IP"} {sortIcon("volume")}
                    </span>
                  </th>
                  {activeCategories.map((cat) => (
                    <th
                      key={cat}
                      onClick={() => toggleSort(`cat:${cat}`)}
                      className="py-3 px-2 text-right cursor-pointer hover:text-slate-200"
                    >
                      <span className="inline-flex items-center justify-end gap-1">
                        {displayMode === "dollars" ? `m${cat}` : displayMode === "z" ? `z${cat}` : cat}{" "}
                        {sortIcon(`cat:${cat}`)}
                      </span>
                    </th>
                  ))}
                  <th onClick={() => toggleSort("breakout_score")} className="py-3 px-2 text-right cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center justify-end gap-1">Radar {sortIcon("breakout_score")}</span>
                  </th>
                  <th onClick={() => toggleSort("total_z")} className="py-3 px-2 text-right cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center justify-end gap-1">
                      {upsideTilt !== "off" ? "Z*" : "Z"} {sortIcon("total_z")}
                    </span>
                  </th>
                  <th onClick={() => toggleSort("dollars")} className="py-3 px-3 text-right cursor-pointer hover:text-slate-200">
                    <span className="inline-flex items-center justify-end gap-1">
                      {upsideTilt !== "off" ? "Dollars*" : "Dollars"} {sortIcon("dollars")}
                    </span>
                  </th>
                  <th className="py-3 px-3 text-right">Quick</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {sortedPlayers.map((p) => {
                  const isTaken = p.draft_status === "drafted";
                  return (
                    <tr
                      key={p.player_id}
                      onClick={() => onSelectPlayer(p.player_id)}
                      className={`cursor-pointer transition ${
                        p.draft_status === "my_team"
                          ? "bg-emerald-500/10 hover:bg-emerald-500/15"
                          : isTaken
                          ? "bg-rose-500/[0.06] opacity-70 hover:bg-rose-500/10"
                          : "hover:bg-slate-800/45"
                      }`}
                    >
                      <td className="py-2 px-3 tabular-nums text-slate-400 font-medium">
                        {p.overall_rank}
                      </td>
                      <td className="py-2 px-3">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span
                            className={`font-semibold ${
                              isTaken ? "line-through text-slate-400" : "text-slate-100"
                            }`}
                          >
                            {p.name}
                          </span>
                          {p.team && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onOpenTeamDepthChart?.(p.team);
                              }}
                              className="text-[10px] text-slate-400 hover:text-amber-300 underline decoration-dotted font-medium"
                              title={`Open ${p.team} depth chart`}
                            >
                              {p.team}
                            </button>
                          )}
                          <RosterBadge
                            compact
                            rosterStatus={p.roster_status}
                            rosterStatusDesc={p.roster_status_desc}
                            derivedRole={p.derived_role}
                            on40Man={p.on_40_man}
                            depthPos={p.depth_pos}
                            depthOrder={p.depth_order}
                            lineupSlot={p.lineup_slot}
                            platoonNote={p.platoon_note}
                          />
                          {p.draft_status === "my_team" && (
                            <span className="px-1.5 py-0.2 rounded bg-emerald-500/20 border border-emerald-500/40 text-[9px] font-bold uppercase text-emerald-300 tabular-nums">
                              MY TEAM{p.drafted_pick ? ` · #${p.drafted_pick}` : ""}
                            </span>
                          )}
                          {localBadgeMap[p.player_id] && (
                            <span
                              title={`Local AI: ${localBadgeMap[p.player_id].note}`}
                              className={`px-1.5 py-0.2 rounded border text-[9px] font-semibold ${
                                localBadgeMap[p.player_id].severity === "high"
                                  ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                  : localBadgeMap[p.player_id].severity === "positive"
                                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                  : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                              }`}
                            >
                              {localBadgeMap[p.player_id].tag_type}
                            </span>
                          )}
                          {isTaken && (
                            <span className="px-1.5 py-0.2 rounded bg-rose-500/15 border border-rose-500/35 text-[9px] font-bold uppercase text-rose-300 tabular-nums">
                              TAKEN{p.drafted_pick ? ` · #${p.drafted_pick}` : ""}
                            </span>
                          )}
                          <ExposureBadge
                            exposureCount={p.exposure_count}
                            totalDrafts={p.exposure_total_drafts}
                            exposurePct={p.exposure_pct}
                            ownedDraftNames={p.owned_draft_names}
                          />
                          {p.tag && (
                            <span
                              className={`px-1.5 py-0.2 rounded text-[9px] font-bold uppercase ${
                                p.tag === "target"
                                  ? "bg-amber-500/20 text-amber-300"
                                  : p.tag === "sleeper"
                                  ? "bg-cyan-500/20 text-cyan-300"
                                  : "bg-rose-500/20 text-rose-300"
                              }`}
                            >
                              {p.tag}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-2 px-2">
                        <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
                          {p.positions || p.primary_pos}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-right tabular-nums text-slate-400">
                        <div className="inline-flex items-center justify-end gap-1">
                          <span>{p.adp !== null && p.adp !== undefined ? p.adp.toFixed(1) : "—"}</span>
                          {p.adp_delta !== null && p.adp_delta !== undefined && Math.abs(p.adp_delta) >= 0.5 && (
                            <span
                              className={`text-[9px] font-bold px-1 rounded ${
                                p.adp_delta > 0
                                  ? "bg-emerald-500/15 text-emerald-300"
                                  : "bg-rose-500/15 text-rose-300"
                              }`}
                              title="30d NFBC ADP trend"
                            >
                              {p.adp_delta > 0 ? `↑${Math.round(p.adp_delta)}` : `↓${Math.round(Math.abs(p.adp_delta))}`}
                            </span>
                          )}
                        </div>
                        {p.adp_min && p.adp_max && (
                          <div className="text-[9px] text-slate-500">
                            {Math.round(p.adp_min)}–{Math.round(p.adp_max)}
                          </div>
                        )}
                      </td>
                      <td
                        className={`py-2 px-2 text-right tabular-nums font-semibold ${
                          p.rank_vs_adp === null || p.rank_vs_adp === undefined
                            ? "text-slate-600"
                            : p.rank_vs_adp >= 8
                            ? "text-emerald-400"
                            : p.rank_vs_adp <= -8
                            ? "text-rose-400"
                            : "text-slate-400"
                        }`}
                        title={
                          p.adp_surplus !== null && p.adp_surplus !== undefined
                            ? `Auction Surplus: ${p.adp_surplus >= 0 ? "+" : ""}$${p.adp_surplus.toFixed(1)}`
                            : undefined
                        }
                      >
                        {p.rank_vs_adp !== null && p.rank_vs_adp !== undefined
                          ? `${p.rank_vs_adp >= 0 ? "+" : ""}${Math.round(p.rank_vs_adp)}`
                          : "—"}
                      </td>
                      <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                        {p.player_type === "batter"
                          ? Math.round(Number(p.stats.pa ?? 0))
                          : Number(p.stats.ip ?? 0).toFixed(1)}
                      </td>
                      {activeCategories.map((cat) => {
                        if (displayMode === "dollars") {
                          const mv = p.m_by_cat[cat] ?? 0;
                          return (
                            <td
                              key={cat}
                              className={`py-2 px-2 text-right tabular-nums ${
                                mv >= 4 ? "text-emerald-400 font-semibold" : mv < 0 ? "text-rose-400/80" : "text-slate-300"
                              }`}
                            >
                              {mv >= 0 ? `$${mv.toFixed(1)}` : `-$${Math.abs(mv).toFixed(1)}`}
                            </td>
                          );
                        }
                        if (displayMode === "z") {
                          const zv = p.z_by_cat[cat] ?? 0;
                          return (
                            <td
                              key={cat}
                              className={`py-2 px-2 text-right tabular-nums ${
                                zv >= 1 ? "text-emerald-400 font-semibold" : zv <= -1 ? "text-rose-400" : "text-slate-300"
                              }`}
                            >
                              {zv >= 0 ? `+${zv.toFixed(2)}` : zv.toFixed(2)}
                            </td>
                          );
                        }
                        return (
                          <td key={cat} className="py-2 px-2 text-right tabular-nums text-slate-200">
                            {fmtStatCell(cat, p.stats)}
                          </td>
                        );
                      })}
                      <td className="py-2 px-2 text-right whitespace-nowrap">
                        <BreakoutBadge
                          score={p.breakout_score}
                          signal={p.breakout_signal}
                          archetypes={p.breakout_archetypes}
                          reasons={p.breakout_reasons}
                          showNeutral
                        />
                      </td>
                      {(() => {
                        const tv = getTiltedValues(p, upsideTilt);
                        return (
                          <>
                            <td
                              className="py-2 px-2 text-right tabular-nums text-cyan-300 font-medium"
                              title={
                                upsideTilt !== "off"
                                  ? `Base Z: ${p.total_z.toFixed(2)} | VAR: ${p.var_z >= 0 ? `+${p.var_z.toFixed(1)}` : p.var_z.toFixed(1)}`
                                  : `Positional Replacement Bonus (VAR Z): ${p.var_z >= 0 ? `+${p.var_z.toFixed(1)}` : p.var_z.toFixed(1)}`
                              }
                            >
                              <div>{tv.z >= 0 ? `+${tv.z.toFixed(1)}` : tv.z.toFixed(1)}</div>
                              {upsideTilt !== "off" && tv.deltaZ !== 0 ? (
                                <div
                                  className={`text-[9px] font-semibold ${
                                    tv.deltaZ > 0 ? "text-emerald-400" : "text-rose-400"
                                  }`}
                                >
                                  {tv.deltaZ > 0 ? `+${tv.deltaZ.toFixed(1)}` : tv.deltaZ.toFixed(1)}
                                </div>
                              ) : (
                                <div className="text-[9px] text-slate-500">
                                  VAR {p.var_z >= 0 ? `+${p.var_z.toFixed(1)}` : p.var_z.toFixed(1)}
                                </div>
                              )}
                            </td>
                            <td
                              title={upsideTilt !== "off" ? `Base $${p.dollars.toFixed(1)}` : undefined}
                              className={`py-2 px-3 text-right tabular-nums font-bold ${
                                tv.dollars >= 20
                                  ? "text-emerald-400"
                                  : tv.dollars >= 8
                                  ? "text-amber-300"
                                  : tv.dollars >= 1
                                  ? "text-slate-200"
                                  : "text-slate-500"
                              }`}
                            >
                              <div>${tv.dollars.toFixed(1)}</div>
                              {upsideTilt !== "off" && tv.deltaDollars !== 0 && (
                                <div
                                  className={`text-[9px] font-semibold ${
                                    tv.deltaDollars > 0 ? "text-emerald-400" : "text-rose-400"
                                  }`}
                                >
                                  {tv.deltaDollars > 0
                                    ? `+$${tv.deltaDollars.toFixed(1)}`
                                    : `-$${Math.abs(tv.deltaDollars).toFixed(1)}`}
                                </div>
                              )}
                            </td>
                          </>
                        );
                      })()}
                      <td className="py-2 px-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {onToggleCompare && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onToggleCompare(p.player_id);
                              }}
                              title="Add/remove from Compare"
                              className={`p-1 rounded border transition ${
                                compareIds?.includes(p.player_id)
                                  ? "bg-amber-500/20 border-amber-400 text-amber-200"
                                  : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-amber-300"
                              }`}
                            >
                              <GitCompare className="w-3.5 h-3.5" />
                            </button>
                          )}
                          <TagPillButton
                            tag={p.tag}
                            onChangeTag={(nextTag) => void handleQuickTag(p.player_id, nextTag)}
                          />
                          <button
                            type="button"
                            onClick={(e) => void handleQuickDraft(p, e)}
                            title={p.draft_status === "my_team" ? "Remove from My Team" : "Draft to My Team"}
                            className={`p-1 rounded hover:bg-slate-800 ${
                              p.draft_status === "my_team"
                                ? "text-emerald-400"
                                : "text-slate-500 hover:text-emerald-300"
                            }`}
                          >
                            {p.draft_status === "my_team" ? (
                              <Check className="w-3.5 h-3.5" />
                            ) : (
                              <UserPlus className="w-3.5 h-3.5" />
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={(e) => void handleQuickTaken(p, e)}
                            title={
                              p.draft_status === "drafted"
                                ? "Mark Available again"
                                : "Mark Taken by another team"
                            }
                            className={`p-1 rounded hover:bg-slate-800 ${
                              p.draft_status === "drafted"
                                ? "text-rose-400"
                                : "text-slate-500 hover:text-rose-300"
                            }`}
                          >
                            <UserX className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
