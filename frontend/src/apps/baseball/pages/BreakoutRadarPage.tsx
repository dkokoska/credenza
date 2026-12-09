import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BarChart2,
  GitCompare,
  LayoutGrid,
  List,
  Loader2,
  Radar,
  RefreshCw,
  Search,
  TrendingUp,
} from "lucide-react";
import {
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { baseballApi } from "../api";
import { ExposureBadge } from "../components/ExposureBadge";
import { isPlayerIlStatus, RosterBadge } from "../components/RosterBadge";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type { BreakoutRadarResponse, RadarCandidate } from "../types";

interface Props {
  dataVersion: number;
  draftId?: number;
  onSelectPlayer: (playerId: number) => void;
  taggedMap?: Record<number, string>;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
  onDataChanged?: () => void;
  onOpenTeamDepthChart?: (team: string) => void;
  compareIds?: number[];
  onToggleCompare?: (playerId: number) => void;
}

const ARCHETYPE_TABS = [
  { id: "all", label: "All Signals" },
  { id: "skill_jump", label: "Skill Changers (YoY & 2H)" },
  { id: "unlucky", label: "Statcast Unlucky" },
  { id: "tools_stuff", label: "Tools & Stuff+" },
  { id: "deep_stash", label: "NFBC DC Deep Stashes" },
] as const;

const ARCHETYPE_META: Record<string, { label: string; cls: string }> = {
  skill_jump: {
    label: "Skill Jump",
    cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
  },
  unlucky: {
    label: "Unlucky",
    cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
  },
  tools_stuff: {
    label: "Tools/Stuff",
    cls: "bg-amber-500/15 border-amber-500/35 text-amber-300",
  },
  deep_stash: {
    label: "DC Stash",
    cls: "bg-violet-500/15 border-violet-500/35 text-violet-300",
  },
};

const BAT_POS = ["ALL", "C", "1B", "2B", "3B", "SS", "MI", "CI", "OF", "UTIL"];
const PIT_POS = ["ALL", "SP", "RP"];

type SortKey = "score" | "adp" | "dollars" | "luck" | "primary" | "secondary" | "tertiary" | "h2";

function fmtSc(val: unknown, dec = 1, suffix = ""): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  if (dec === 3) return `${n.toFixed(3).replace(/^0(?=\.)/, "")}${suffix}`;
  return `${n.toFixed(dec)}${suffix}`;
}

function fmtDelta(val: unknown, dec = 1, suffix = "", invertGood = false): React.ReactNode {
  if (val === null || val === undefined || val === "") return null;
  const n = Number(val);
  if (!Number.isFinite(n) || n === 0) return null;
  const good = invertGood ? n < 0 : n > 0;
  const formatted = dec === 3 ? n.toFixed(3).replace(/^0(?=\.)/, "") : n.toFixed(dec);
  return (
    <span className={`text-[10px] font-semibold ${good ? "text-emerald-400" : "text-rose-400"}`}>
      {n > 0 ? "+" : ""}
      {formatted}
      {suffix}
    </span>
  );
}

function matchesPos(c: RadarCandidate, filter: string): boolean {
  if (filter === "ALL") return true;
  const toks = (c.positions || c.primary_pos || "")
    .toUpperCase()
    .split("/")
    .map((x) => x.trim());
  if (filter === "MI") return toks.some((t) => t === "2B" || t === "SS" || t === "MI");
  if (filter === "CI") return toks.some((t) => t === "1B" || t === "3B" || t === "CI");
  return toks.includes(filter);
}

export const BreakoutRadarPage: React.FC<Props> = ({
  dataVersion,
  draftId,
  onSelectPlayer,
  taggedMap,
  onQuickTag,
  onDataChanged,
  onOpenTeamDepthChart,
  compareIds,
  onToggleCompare,
}) => {
  const [playerType, setPlayerType] = useState<"batter" | "pitcher">("batter");
  const [archetype, setArchetype] = useState<string>("all");
  const [listMode, setListMode] = useState<"buy_low" | "sell_high">("buy_low");
  const [viewMode, setViewMode] = useState<"list" | "cards">("list");
  const [showChart, setShowChart] = useState(false);

  const [posFilter, setPosFilter] = useState("ALL");
  const [hideDrafted, setHideDrafted] = useState(false);
  const [hideIl, setHideIl] = useState(false);
  const [deepAdpOnly, setDeepAdpOnly] = useState(false);
  const [search, setSearch] = useState("");

  const [sortKey, setSortKey] = useState<SortKey>("score");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [syncing, setSyncing] = useState(false);
  const [data, setData] = useState<BreakoutRadarResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    baseballApi
      .getRadar(playerType, archetype, draftId)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load radar");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [playerType, archetype, draftId, dataVersion]);

  const handlePlayerTypeSwitch = (pt: "batter" | "pitcher") => {
    setPlayerType(pt);
    setPosFilter("ALL");
  };

  const handleListModeSwitch = (mode: "buy_low" | "sell_high") => {
    setListMode(mode);
    setSortKey("score");
    setSortDir(mode === "sell_high" ? "asc" : "desc");
  };

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortKey(key);
      setSortDir(key === "adp" || (key === "h2" && playerType === "pitcher") ? "asc" : "desc");
    }
  };

  const sortIcon = (key: SortKey) => {
    if (sortKey !== key) return <ArrowUpDown className="w-3 h-3 opacity-35" />;
    return sortDir === "asc" ? (
      <ArrowUp className="w-3 h-3 text-emerald-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-emerald-400" />
    );
  };

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await baseballApi.syncMlbStats();
      onDataChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "MLB + Statcast sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const filterList = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (list: RadarCandidate[]) =>
      list.filter((c) => {
        if (hideDrafted && c.draft_status && c.draft_status !== "available") return false;
        if (hideIl && isPlayerIlStatus(c.roster_status)) return false;
        if (!matchesPos(c, posFilter)) return false;
        if (deepAdpOnly && c.adp !== null && c.adp !== undefined && c.adp < 200) return false;
        if (q) {
          return (
            c.name.toLowerCase().includes(q) ||
            c.team.toLowerCase().includes(q) ||
            (c.positions || c.primary_pos).toLowerCase().includes(q) ||
            c.reasons.some((r) => r.toLowerCase().includes(q))
          );
        }
        return true;
      });
  }, [search, deepAdpOnly, posFilter, hideDrafted, hideIl]);

  const filteredBuyLow = useMemo(() => filterList(data?.buy_low || []), [data, filterList]);
  const filteredSellHigh = useMemo(() => filterList(data?.sell_high || []), [data, filterList]);

  const activeRows = useMemo(() => {
    const base = listMode === "buy_low" ? [...filteredBuyLow] : [...filteredSellHigh];
    const getSortVal = (c: RadarCandidate): number => {
      const sc = c.statcast || {};
      switch (sortKey) {
        case "score":
          return c.breakout_score ?? 0;
        case "adp":
          return c.adp !== null && c.adp !== undefined ? c.adp : 9999;
        case "dollars":
          return c.dollars ?? 0;
        case "luck":
          return c.luck_diff !== null && c.luck_diff !== undefined ? c.luck_diff : -9999;
        case "primary":
          return Number((playerType === "batter" ? sc.barrel_pct : sc.k_bb_pct) ?? -9999);
        case "secondary":
          return Number((playerType === "batter" ? sc.bat_speed : sc.fb_velo) ?? -9999);
        case "tertiary":
          return Number((playerType === "batter" ? sc.sprint_speed : sc.whiff_pct) ?? -9999);
        case "h2":
          return Number((playerType === "batter" ? sc.h2_ops : sc.h2_era) ?? (playerType === "batter" ? -9999 : 9999));
        default:
          return c.breakout_score ?? 0;
      }
    };
    base.sort((a, b) => {
      const diff = getSortVal(a) - getSortVal(b);
      return sortDir === "asc" ? diff : -diff;
    });
    return base;
  }, [filteredBuyLow, filteredSellHigh, listMode, sortKey, sortDir, playerType]);

  const scatterData = useMemo(
    () =>
      filterList(data?.scatter_points || [])
        .filter((p) => p.actual_metric !== null && p.expected_metric !== null)
        .map((p) => ({
          ...p,
          x: p.actual_metric as number,
          y: p.expected_metric as number,
        })),
    [data, filterList]
  );

  const renderCard = (c: RadarCandidate, tone: "buy" | "sell") => {
    const sc = c.statcast || {};
    const metrics =
      playerType === "batter"
        ? [
            { k: "xwOBA", v: fmtSc(sc.xwoba, 3) },
            { k: "Barrel%", v: fmtSc(sc.barrel_pct, 1, "%") },
            { k: "Bat Spd", v: fmtSc(sc.bat_speed, 1) },
            { k: "Sprint", v: fmtSc(sc.sprint_speed, 1) },
            { k: "2H OPS", v: fmtSc(sc.h2_ops, 3) },
          ]
        : [
            { k: "xERA", v: fmtSc(sc.xera, 2) },
            { k: "K-BB%", v: fmtSc(sc.k_bb_pct, 1, "%") },
            { k: "FB Velo", v: fmtSc(sc.fb_velo, 1) },
            { k: "Whiff%", v: fmtSc(sc.whiff_pct, 1, "%") },
            { k: "2H ERA", v: fmtSc(sc.h2_era, 2) },
          ];

    return (
      <div
        key={c.player_id}
        onClick={() => onSelectPlayer(c.player_id)}
        className={`p-3 rounded-xl border cursor-pointer transition space-y-2 ${
          tone === "buy"
            ? "bg-emerald-500/5 border-emerald-500/25 hover:border-emerald-400/60"
            : "bg-rose-500/5 border-rose-500/25 hover:border-rose-400/60"
        }`}
      >
        <div className="flex items-start justify-between gap-2">
          <div className="space-y-1 min-w-0">
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-sm font-bold text-slate-100">{c.name}</span>
              <span className="text-xs text-slate-400">
                {c.team ? (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenTeamDepthChart?.(c.team);
                    }}
                    className="hover:text-amber-300 underline decoration-dotted"
                    title={`Open ${c.team} depth chart`}
                  >
                    {c.team}
                  </button>
                ) : (
                  c.team
                )}{" "}
                · {c.positions || c.primary_pos}
                {c.age ? ` · Age ${c.age}` : ""}
              </span>
              <RosterBadge
                compact
                rosterStatus={c.roster_status}
                rosterStatusDesc={c.roster_status_desc}
                derivedRole={c.derived_role}
                platoonNote={c.platoon_note}
              />
              {c.draft_status === "my_team" && (
                <span className="px-1.5 py-0.2 rounded bg-emerald-500/20 border border-emerald-500/40 text-[9px] font-bold text-emerald-300">
                  MY TEAM
                </span>
              )}
              {c.draft_status === "drafted" && (
                <span className="px-1.5 py-0.2 rounded bg-rose-500/15 border border-rose-500/35 text-[9px] font-bold text-rose-300">
                  TAKEN
                </span>
              )}
              <ExposureBadge
                exposureCount={c.exposure_count}
                totalDrafts={c.exposure_total_drafts}
                exposurePct={c.exposure_pct}
                ownedDraftNames={c.owned_draft_names}
              />
              {c.adp !== null && c.adp !== undefined && (
                <span className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300 tabular-nums">
                  ADP {c.adp.toFixed(1)}
                  {c.rank_vs_adp !== null && c.rank_vs_adp !== undefined && (
                    <span className={`ml-1 font-semibold ${c.rank_vs_adp >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      ({c.rank_vs_adp >= 0 ? `+${Math.round(c.rank_vs_adp)}` : Math.round(c.rank_vs_adp)})
                    </span>
                  )}
                  {c.adp_delta !== null && c.adp_delta !== undefined && Math.abs(c.adp_delta) >= 0.5 && (
                    <span
                      className={`ml-1 font-semibold ${c.adp_delta > 0 ? "text-emerald-300" : "text-rose-300"}`}
                      title="30d ADP movement"
                    >
                      {c.adp_delta > 0 ? `↑${Math.round(c.adp_delta)}` : `↓${Math.round(Math.abs(c.adp_delta))}`}
                    </span>
                  )}
                </span>
              )}
            </div>
            {c.archetypes && c.archetypes.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {c.archetypes.map((arch) => {
                  const meta = ARCHETYPE_META[arch];
                  if (!meta) return null;
                  return (
                    <span
                      key={arch}
                      className={`px-1.5 py-0.2 rounded border text-[9px] font-bold uppercase ${meta.cls}`}
                    >
                      {meta.label}
                    </span>
                  );
                })}
              </div>
            )}
          </div>
          <div className="flex items-center gap-2 text-xs tabular-nums shrink-0" onClick={(e) => e.stopPropagation()}>
            {onToggleCompare && (
              <button
                type="button"
                onClick={() => onToggleCompare(c.player_id)}
                className={`p-1 rounded border transition ${
                  compareIds?.includes(c.player_id)
                    ? "bg-amber-500/20 border-amber-400 text-amber-200"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-amber-300"
                }`}
                title="Add/remove from Compare"
              >
                <GitCompare className="w-3.5 h-3.5" />
              </button>
            )}
            <TagPillButton
              tag={taggedMap?.[c.player_id]}
              onChangeTag={(nextTag) => void onQuickTag?.(c.player_id, nextTag)}
            />
            <span className="text-amber-300 font-semibold">${c.dollars.toFixed(1)}</span>
            <span
              className={`px-2 py-0.5 rounded font-bold ${
                tone === "buy" ? "bg-emerald-500/20 text-emerald-300" : "bg-rose-500/20 text-rose-300"
              }`}
            >
              {c.breakout_score > 0 ? `+${c.breakout_score}` : c.breakout_score}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-5 gap-1.5 text-[10px] text-center tabular-nums">
          {metrics.map((m) => (
            <div key={m.k} className="bg-slate-950/75 border border-slate-800/80 rounded px-1.5 py-1">
              <div className="text-slate-500">{m.k}</div>
              <div className="font-bold text-slate-200">{m.v}</div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap gap-1.5 text-[11px]">
          {c.reasons.map((r, i) => (
            <span
              key={i}
              className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300"
            >
              {r}
            </span>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Radar className="w-5 h-5 text-emerald-400" />
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-xl font-bold text-slate-100">Statcast Breakout &amp; Regression Radar</h1>
              {data && (
                <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-300">
                  {data.season} Season
                  {data.prev_season ? ` + ${data.prev_season} YoY Deltas` : ""}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400">
              Combines expected luck gaps (xwOBA, xERA), YoY Bat Speed / Velo / K-BB% jumps, 2nd-Half surges, and Sprint Speed
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowChart((s) => !s)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold ${
              showChart
                ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-300"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
            }`}
          >
            <BarChart2 className="w-3.5 h-3.5" />
            {showChart ? "Hide Chart" : "Scatter Chart"}
          </button>

          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleSync()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-xs font-semibold text-emerald-300 disabled:opacity-50"
          >
            {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            {syncing ? "Syncing..." : "Sync MLB + Statcast"}
          </button>

          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-xs">
            {(["batter", "pitcher"] as const).map((pt) => (
              <button
                key={pt}
                type="button"
                onClick={() => handlePlayerTypeSwitch(pt)}
                className={`px-3.5 py-1.5 rounded-md font-semibold capitalize transition ${
                  playerType === pt
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {pt === "batter" ? "Batters" : "Pitchers"}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Archetype & Filter Strip */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-2.5 space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-1.5">
            {ARCHETYPE_TABS.map((tab) => {
              const cnt = data?.archetype_counts?.[tab.id] ?? 0;
              const active = archetype === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => {
                    setArchetype(tab.id);
                    if (tab.id !== "all") setListMode("buy_low");
                  }}
                  className={`px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                    active
                      ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
                      : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {tab.label}
                  {data && <span className="ml-1.5 opacity-75 tabular-nums">({cnt})</span>}
                </button>
              );
            })}
          </div>

          {/* Buy-Low vs Sell-High + List/Cards Toggle */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              <button
                type="button"
                onClick={() => handleListModeSwitch("buy_low")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded font-semibold ${
                  listMode === "buy_low"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <TrendingUp className="w-3.5 h-3.5" />
                Buy Low ({filteredBuyLow.length})
              </button>
              <button
                type="button"
                onClick={() => handleListModeSwitch("sell_high")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded font-semibold ${
                  listMode === "sell_high"
                    ? "bg-rose-500/20 text-rose-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <AlertTriangle className="w-3.5 h-3.5" />
                Sell High ({filteredSellHigh.length})
              </button>
            </div>

            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              <button
                type="button"
                onClick={() => setViewMode("list")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded font-semibold ${
                  viewMode === "list"
                    ? "bg-amber-500/20 text-amber-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <List className="w-3.5 h-3.5" />
                List
              </button>
              <button
                type="button"
                onClick={() => setViewMode("cards")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded font-semibold ${
                  viewMode === "cards"
                    ? "bg-amber-500/20 text-amber-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                Cards
              </button>
            </div>
          </div>
        </div>

        {/* Search + Pos + Hide Drafted + ADP 200+ */}
        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-slate-800/70">
          <div className="relative flex-1 min-w-[180px] max-w-xs">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search player, team, or signal..."
              className="w-full pl-7 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-400"
            />
          </div>

          <select
            value={posFilter}
            onChange={(e) => setPosFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
          >
            {(playerType === "batter" ? BAT_POS : PIT_POS).map((pos) => (
              <option key={pos} value={pos}>
                {pos === "ALL" ? "All Positions" : pos}
              </option>
            ))}
          </select>

          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={hideDrafted}
              onChange={(e) => setHideDrafted(e.target.checked)}
              className="accent-emerald-400"
            />
            <span>Hide Drafted</span>
          </label>

          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={deepAdpOnly}
              onChange={(e) => setDeepAdpOnly(e.target.checked)}
              className="accent-emerald-400"
            />
            <span>ADP 200+ Only</span>
          </label>

          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-rose-300 cursor-pointer">
            <input
              type="checkbox"
              checked={hideIl}
              onChange={(e) => setHideIl(e.target.checked)}
              className="accent-rose-400"
            />
            <span>Hide IL</span>
          </label>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-12 text-center text-sm text-slate-400">Analyzing Statcast signals...</div>
      ) : (
        <>
          {showChart && scatterData.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                {playerType === "batter"
                  ? "Actual wOBA vs Expected xwOBA (Above diagonal = Buy Low)"
                  : "Actual ERA vs Expected xERA (Right/Below = Unlucky Buy Low)"}
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis
                      type="number"
                      dataKey="x"
                      name={playerType === "batter" ? "wOBA" : "ERA"}
                      domain={["auto", "auto"]}
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                    />
                    <YAxis
                      type="number"
                      dataKey="y"
                      name={playerType === "batter" ? "xwOBA" : "xERA"}
                      domain={["auto", "auto"]}
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                    />
                    <Tooltip
                      cursor={{ strokeDasharray: "3 3" }}
                      contentStyle={{
                        backgroundColor: "#0b1120",
                        borderColor: "#334155",
                        fontSize: "12px",
                        color: "#f1f5f9",
                      }}
                      formatter={(val: unknown, name: string) => [
                        typeof val === "number"
                          ? playerType === "batter"
                            ? val.toFixed(3)
                            : val.toFixed(2)
                          : String(val),
                        name,
                      ]}
                      labelFormatter={(_label, payload) =>
                        payload?.[0]?.payload
                          ? `${payload[0].payload.name} (${payload[0].payload.signal})`
                          : ""
                      }
                    />
                    <Scatter
                      data={scatterData.filter((d) => d.signal === "Buy Low")}
                      fill="#34d399"
                      name="Buy Low"
                    />
                    <Scatter
                      data={scatterData.filter((d) => d.signal === "Neutral")}
                      fill="#94a3b8"
                      name="Neutral"
                    />
                    <Scatter
                      data={scatterData.filter((d) => d.signal === "Sell High")}
                      fill="#fb7185"
                      name="Sell High"
                    />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {viewMode === "list" ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400 bg-slate-950/60">
                      <th className="py-2.5 px-3 w-8">#</th>
                      <th className="py-2.5 px-3">Player &amp; Archetypes</th>
                      <th className="py-2.5 px-2">Pos</th>
                      <th
                        onClick={() => handleSort("adp")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">ADP {sortIcon("adp")}</span>
                      </th>
                      <th
                        onClick={() => handleSort("dollars")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">Val $ {sortIcon("dollars")}</span>
                      </th>
                      <th className="py-2.5 px-2 text-right whitespace-nowrap">Proj 5x5</th>
                      <th
                        onClick={() => handleSort("score")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">Score {sortIcon("score")}</span>
                      </th>
                      <th
                        onClick={() => handleSort("luck")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">
                          {playerType === "batter" ? "wOBA / xwOBA" : "ERA / xERA"} {sortIcon("luck")}
                        </span>
                      </th>
                      <th
                        onClick={() => handleSort("primary")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">
                          {playerType === "batter" ? "Barrel%" : "K-BB%"} {sortIcon("primary")}
                        </span>
                      </th>
                      <th
                        onClick={() => handleSort("secondary")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">
                          {playerType === "batter" ? "Bat Spd" : "FB Velo"} {sortIcon("secondary")}
                        </span>
                      </th>
                      <th
                        onClick={() => handleSort("tertiary")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">
                          {playerType === "batter" ? "Sprint" : "Whiff%"} {sortIcon("tertiary")}
                        </span>
                      </th>
                      <th
                        onClick={() => handleSort("h2")}
                        className="py-2.5 px-2 text-right cursor-pointer hover:text-slate-200 whitespace-nowrap"
                      >
                        <span className="inline-flex items-center gap-1">
                          {playerType === "batter" ? "2H OPS" : "2H ERA"} {sortIcon("h2")}
                        </span>
                      </th>
                      <th className="py-2.5 px-3">Signals</th>
                      <th className="py-2.5 px-3 text-right">Tag</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {activeRows.map((c, idx) => {
                      const sc = c.statcast || {};
                      const dl = c.deltas || {};
                      const isTaken = c.draft_status === "drafted";
                      const isMine = c.draft_status === "my_team";
                      return (
                        <tr
                          key={c.player_id}
                          onClick={() => onSelectPlayer(c.player_id)}
                          className={`cursor-pointer transition ${
                            isMine
                              ? "bg-emerald-500/10 hover:bg-emerald-500/15"
                              : isTaken
                              ? "bg-rose-500/[0.05] opacity-70 hover:bg-rose-500/10"
                              : "hover:bg-slate-800/45"
                          }`}
                        >
                          <td className="py-2.5 px-3 tabular-nums text-slate-500">{idx + 1}</td>
                          <td className="py-2.5 px-3 min-w-[210px]">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span
                                className={`font-semibold ${
                                  isTaken ? "line-through text-slate-400" : "text-slate-100"
                                }`}
                              >
                                {c.name}
                              </span>
                              <span className="text-[10px] text-slate-400">
                                {c.team ? (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      onOpenTeamDepthChart?.(c.team);
                                    }}
                                    className="hover:text-amber-300 underline decoration-dotted"
                                    title={`Open ${c.team} depth chart`}
                                  >
                                    {c.team}
                                  </button>
                                ) : (
                                  c.team
                                )}
                                {c.age ? ` · ${c.age}y` : ""}
                              </span>
                              <RosterBadge
                                compact
                                rosterStatus={c.roster_status}
                                rosterStatusDesc={c.roster_status_desc}
                                derivedRole={c.derived_role}
                                platoonNote={c.platoon_note}
                              />
                              {isMine && (
                                <span className="px-1.5 py-0.2 rounded bg-emerald-500/20 border border-emerald-500/40 text-[9px] font-bold text-emerald-300">
                                  MY TEAM
                                </span>
                              )}
                              {isTaken && (
                                <span className="px-1.5 py-0.2 rounded bg-rose-500/15 border border-rose-500/35 text-[9px] font-bold text-rose-300">
                                  TAKEN
                                </span>
                              )}
                              <ExposureBadge
                                exposureCount={c.exposure_count}
                                totalDrafts={c.exposure_total_drafts}
                                exposurePct={c.exposure_pct}
                                ownedDraftNames={c.owned_draft_names}
                              />
                            </div>
                            {c.archetypes && c.archetypes.length > 0 && (
                              <div className="flex flex-wrap gap-1 mt-1">
                                {c.archetypes.map((arch) => {
                                  const meta = ARCHETYPE_META[arch];
                                  if (!meta) return null;
                                  return (
                                    <span
                                      key={arch}
                                      className={`px-1.5 py-0.2 rounded border text-[9px] font-bold uppercase ${meta.cls}`}
                                    >
                                      {meta.label}
                                    </span>
                                  );
                                })}
                              </div>
                            )}
                          </td>
                          <td className="py-2.5 px-2">
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
                              {c.positions || c.primary_pos}
                            </span>
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-slate-300">
                            <div>{c.adp !== null && c.adp !== undefined ? c.adp.toFixed(1) : "—"}</div>
                            {c.rank_vs_adp !== null && c.rank_vs_adp !== undefined && (
                              <div
                                className={`text-[10px] font-semibold ${
                                  c.rank_vs_adp >= 8
                                    ? "text-emerald-400"
                                    : c.rank_vs_adp <= -8
                                    ? "text-rose-400"
                                    : "text-slate-500"
                                }`}
                                title={`Overall Rk #${c.overall_rank || "—"} vs ADP ${c.adp?.toFixed(1)}`}
                              >
                                {c.rank_vs_adp >= 0 ? `+${Math.round(c.rank_vs_adp)}` : Math.round(c.rank_vs_adp)} Rk±
                              </div>
                            )}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums font-semibold text-amber-300">
                            ${c.dollars.toFixed(1)}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">
                            {(() => {
                              const ps = c.proj_stats || {};
                              const hasProj = Object.keys(ps).length > 0;
                              if (!hasProj) return <span className="text-slate-600">—</span>;
                              if (playerType === "batter") {
                                return (
                                  <>
                                    <div className="text-slate-200 font-medium">
                                      {fmtSc(ps.hr, 0)} HR · {fmtSc(ps.sb, 0)} SB
                                    </div>
                                    <div className="text-[10px] text-slate-400">
                                      {fmtSc(ps.avg, 3)} · {fmtSc(ps.r, 0)} R
                                    </div>
                                  </>
                                );
                              }
                              const isCloser = Number(ps.sv || 0) >= 5;
                              return (
                                <>
                                  <div className="text-slate-200 font-medium">
                                    {isCloser ? `${fmtSc(ps.sv, 0)} SV` : `${fmtSc(ps.w, 0)} W`} · {fmtSc(ps.k, 0)} K
                                  </div>
                                  <div className="text-[10px] text-slate-400">
                                    {fmtSc(ps.era, 2)} · {fmtSc(ps.whip, 2)}
                                  </div>
                                </>
                              );
                            })()}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums">
                            <span
                              className={`px-2 py-0.5 rounded font-bold ${
                                listMode === "buy_low"
                                  ? "bg-emerald-500/20 text-emerald-300"
                                  : "bg-rose-500/20 text-rose-300"
                              }`}
                            >
                              {c.breakout_score > 0 ? `+${c.breakout_score}` : c.breakout_score}
                            </span>
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">
                            {playerType === "batter" ? (
                              <>
                                <div className="text-slate-200">
                                  {fmtSc(c.actual_metric, 3)} /{" "}
                                  <span className="text-emerald-300 font-semibold">
                                    {fmtSc(c.expected_metric, 3)}
                                  </span>
                                </div>
                                <div>{fmtDelta(c.luck_diff, 3)}</div>
                              </>
                            ) : (
                              <>
                                <div className="text-slate-200">
                                  {fmtSc(c.actual_metric, 2)} /{" "}
                                  <span className="text-emerald-300 font-semibold">
                                    {fmtSc(c.expected_metric, 2)}
                                  </span>
                                </div>
                                <div>{fmtDelta(c.luck_diff, 2)}</div>
                              </>
                            )}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">
                            {playerType === "batter" ? (
                              <>
                                <div className="text-slate-200 font-semibold">
                                  {fmtSc(sc.barrel_pct, 1, "%")}
                                </div>
                                <div>{fmtDelta(dl.yoy_barrel, 1, "%")}</div>
                              </>
                            ) : (
                              <>
                                <div className="text-slate-200 font-semibold">
                                  {fmtSc(sc.k_bb_pct, 1, "%")}
                                </div>
                                <div>{fmtDelta(dl.yoy_k_bb, 1, "%")}</div>
                              </>
                            )}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">
                            {playerType === "batter" ? (
                              <>
                                <div className="text-slate-200">{fmtSc(sc.bat_speed, 1)}</div>
                                <div>{fmtDelta(dl.yoy_bat_speed, 1, " mph")}</div>
                              </>
                            ) : (
                              <>
                                <div className="text-slate-200">{fmtSc(sc.fb_velo, 1)}</div>
                                <div>{fmtDelta(dl.yoy_velo, 1, " mph")}</div>
                              </>
                            )}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-slate-200 whitespace-nowrap">
                            {playerType === "batter"
                              ? fmtSc(sc.sprint_speed, 1)
                              : fmtSc(sc.whiff_pct, 1, "%")}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">
                            {playerType === "batter" ? (
                              <>
                                <div className="text-slate-200">{fmtSc(sc.h2_ops, 3)}</div>
                                <div>{fmtDelta(dl.h2_ops_delta, 3)}</div>
                              </>
                            ) : (
                              <>
                                <div className="text-slate-200">{fmtSc(sc.h2_era, 2)}</div>
                                <div>{fmtDelta(dl.h2_era_delta, 2)}</div>
                              </>
                            )}
                          </td>
                          <td className="py-2.5 px-3 min-w-[220px]">
                            <div className="flex flex-wrap gap-1">
                              {c.reasons.map((r, i) => (
                                <span
                                  key={i}
                                  className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300"
                                >
                                  {r}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="py-2.5 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                            <div className="inline-flex items-center gap-1.5">
                              {onToggleCompare && (
                                <button
                                  type="button"
                                  onClick={() => onToggleCompare(c.player_id)}
                                  className={`p-1 rounded border transition ${
                                    compareIds?.includes(c.player_id)
                                      ? "bg-amber-500/20 border-amber-400 text-amber-200"
                                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-amber-300"
                                  }`}
                                  title="Add/remove from Compare"
                                >
                                  <GitCompare className="w-3.5 h-3.5" />
                                </button>
                              )}
                              <TagPillButton
                                tag={taggedMap?.[c.player_id]}
                                onChangeTag={(nextTag) => void onQuickTag?.(c.player_id, nextTag)}
                              />
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {activeRows.length === 0 && (
                      <tr>
                        <td colSpan={14} className="py-12 text-center text-slate-500">
                          No candidates match the selected archetype/filter. Sync MLB + Statcast data or adjust filters above.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {activeRows.length ? (
                activeRows.map((c) => renderCard(c, listMode === "buy_low" ? "buy" : "sell"))
              ) : (
                <div className="lg:col-span-2 bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-500">
                  No candidates match the selected archetype/filter. Sync MLB + Statcast data or adjust filters above.
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
