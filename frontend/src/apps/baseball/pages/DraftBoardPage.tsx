import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Clock,
  Download,
  Eye,
  GitCompare,
  ListChecks,
  RotateCcw,
  Search,
  Sparkles,
  Target,
  Trash2,
  Undo2,
  UserPlus,
  Users,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { baseballApi } from "../api";
import { BreakoutBadge } from "../components/BreakoutBadge";
import { ExposureBadge } from "../components/ExposureBadge";
import { MockDraftSimulator } from "../components/MockDraftSimulator";
import { isPlayerIlStatus, RosterBadge } from "../components/RosterBadge";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type {
  BestAvailableRow,
  DraftBoardResponse,
  DraftRecommendationRow,
  PlayerRaterRow,
} from "../types";

interface Props {
  source: string;
  draftId?: number;
  dataVersion: number;
  onSelectPlayer: (playerId: number) => void;
  onDataChanged: () => void;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
  onOpenScratchPad?: () => void;
  onOpenTeamDepthChart?: (team: string) => void;
  compareIds?: number[];
  onToggleCompare?: (playerId: number) => void;
}

type DraftSubTab = "desk" | "roster" | "schedule" | "mock";

const POS_FILTERS = ["ALL", "C", "1B", "2B", "3B", "SS", "OF", "MI", "CI", "SP", "RP"];

function matchesPosition(p: PlayerRaterRow, filter: string): boolean {
  if (filter === "ALL") return true;
  const toks = (p.positions || p.primary_pos || "")
    .toUpperCase()
    .split("/")
    .map((x) => x.trim());
  if (filter === "MI") return toks.some((x) => x === "2B" || x === "SS" || x === "MI");
  if (filter === "CI") return toks.some((x) => x === "1B" || x === "3B" || x === "CI");
  return toks.includes(filter);
}

export const DraftBoardPage: React.FC<Props> = ({
  source,
  draftId,
  dataVersion,
  onSelectPlayer,
  onDataChanged,
  onQuickTag,
  onOpenScratchPad,
  onOpenTeamDepthChart,
  compareIds,
  onToggleCompare,
}) => {
  const [board, setBoard] = useState<DraftBoardResponse | null>(null);
  const [fullAvailablePool, setFullAvailablePool] = useState<PlayerRaterRow[]>([]);
  const [subTab, setSubTab] = useState<DraftSubTab>("desk");

  const [search, setSearch] = useState("");
  const [posFilter, setPosFilter] = useState("ALL");
  const [targetsOnly, setTargetsOnly] = useState(false);
  const [hideIl, setHideIl] = useState(false);
  const [pickJumpInput, setPickJumpInput] = useState("1");
  const [whatIfPlayer, setWhatIfPlayer] = useState<BestAvailableRow | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (subTab !== "desk") return;
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tagName = target?.tagName?.toUpperCase() || "";
      if (tagName === "INPUT" || tagName === "TEXTAREA" || tagName === "SELECT" || target?.isContentEditable) {
        return;
      }
      e.preventDefault();
      searchInputRef.current?.focus();
      searchInputRef.current?.select();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [subTab]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      baseballApi.getDraftBoard(source, draftId),
      baseballApi.getRater({ source, draft_id: draftId, hide_drafted: true, limit: 800 }),
    ])
      .then(([b, r]) => {
        if (cancelled) return;
        setBoard(b);
        setPickJumpInput(String(b.current_pick));
        setFullAvailablePool(r.players);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load draft board");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [source, draftId, dataVersion]);

  const displayedAvailable: BestAvailableRow[] = useMemo(() => {
    if (!board) return [];
    const q = search.trim().toLowerCase();
    const baseIds = new Set(board.best_available.map((p) => p.player_id));

    let list: BestAvailableRow[] = [...board.best_available];
    // Include deep sleepers (#151-#800) whenever searching or filtering by position/tag
    if (q || posFilter !== "ALL" || targetsOnly) {
      const survivalPick =
        board.is_my_turn && board.next_my_picks.length > 1
          ? board.next_my_picks[1].pick
          : board.next_my_picks[0]?.pick ?? board.total_picks;
      for (const p of fullAvailablePool) {
        if (baseIds.has(p.player_id)) continue;
        list.push({
          ...p,
          fall_from_adp:
            p.adp && p.adp > 0 ? Math.round((board.current_pick - p.adp) * 10) / 10 : null,
          likely_gone_before_next: Boolean(p.adp && p.adp > 0 && p.adp < survivalPick),
        });
      }
    }

    return list
      .filter((p) => {
        if (!matchesPosition(p, posFilter)) return false;
        if (targetsOnly && p.tag !== "target" && p.tag !== "sleeper") return false;
        if (hideIl && isPlayerIlStatus(p.roster_status)) return false;
        if (q) {
          return (
            p.name.toLowerCase().includes(q) ||
            p.team.toLowerCase().includes(q) ||
            p.positions.toLowerCase().includes(q)
          );
        }
        return true;
      })
      .slice(0, 120);
  }, [board, fullAvailablePool, search, posFilter, targetsOnly, hideIl]);

  const whatIfDeltas = useMemo<Record<string, number> | null>(() => {
    if (!board || !whatIfPlayer) return null;
    const rec = board.recommendations?.find((r) => r.player_id === whatIfPlayer.player_id);
    if (rec && rec.category_deltas) return rec.category_deltas;

    const deltas: Record<string, number> = {};
    const benchIds = new Set(board.bench_players.map((p) => p.player_id));
    const activeRoster = board.my_team.filter((p) => !benchIds.has(p.player_id));

    const s = whatIfPlayer.stats || {};
    if (whatIfPlayer.player_type === "batter") {
      deltas.R = Math.round(Number(s.r ?? 0));
      deltas.HR = Math.round(Number(s.hr ?? 0));
      deltas.RBI = Math.round(Number(s.rbi ?? 0));
      deltas.SB = Math.round(Number(s.sb ?? 0));
      let ab = 0;
      let h = 0;
      for (const m of activeRoster) {
        if (m.player_type !== "batter") continue;
        const ms = m.stats || {};
        const mAb = Math.max(0, Number(ms.ab ?? Number(ms.pa ?? 0) * 0.88));
        ab += mAb;
        h += mAb * Number(ms.avg ?? 0);
      }
      const cAb = Math.max(0, Number(s.ab ?? Number(s.pa ?? 0) * 0.88));
      const cH = cAb * Number(s.avg ?? 0);
      const curAvg = ab > 0 ? h / ab : 0;
      const newAvg = ab + cAb > 0 ? (h + cH) / (ab + cAb) : curAvg;
      if (cAb > 0) deltas.AVG = Math.round((newAvg - curAvg) * 10000) / 10000;
    } else {
      deltas.W = Math.round(Number(s.w ?? 0));
      deltas.SV = Math.round(Number(s.sv ?? 0));
      deltas.K = Math.round(Number(s.k ?? s.so ?? 0));
      let ip = 0;
      let er = 0;
      let br = 0;
      for (const m of activeRoster) {
        if (m.player_type === "batter") continue;
        const ms = m.stats || {};
        const mIp = Math.max(0, Number(ms.ip ?? 0));
        ip += mIp;
        er += (mIp * Number(ms.era ?? 0)) / 9;
        br += mIp * Number(ms.whip ?? 0);
      }
      const cIp = Math.max(0, Number(s.ip ?? 0));
      if (cIp > 0) {
        const curEra = ip > 0 ? (er * 9) / ip : 0;
        const newEra = ip + cIp > 0 ? ((er + (cIp * Number(s.era ?? 0)) / 9) * 9) / (ip + cIp) : curEra;
        const curWhip = ip > 0 ? br / ip : 0;
        const newWhip = ip + cIp > 0 ? (br + cIp * Number(s.whip ?? 0)) / (ip + cIp) : curWhip;
        deltas.ERA = Math.round((newEra - curEra) * 1000) / 1000;
        deltas.WHIP = Math.round((newWhip - curWhip) * 1000) / 1000;
      }
    }
    return deltas;
  }, [board, whatIfPlayer]);

  const handleDraftPick = async (
    player: PlayerRaterRow,
    status: "my_team" | "drafted" | "available"
  ) => {
    setError(null);
    try {
      const updated = await baseballApi.updateDraftState(
        player.player_id,
        {
          status,
          auto_advance: status !== "available",
        },
        source,
        draftId
      );
      setBoard(updated);
      setPickJumpInput(String(updated.current_pick));
      if (whatIfPlayer?.player_id === player.player_id) {
        setWhatIfPlayer(null);
      }
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to log pick");
    }
  };

  const handleSetTag = async (playerId: number, nextTag: DraftTag) => {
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

  const handleClockChange = async (payload: { draft_slot?: number; current_pick?: number }) => {
    const updated = await baseballApi.updateDraftClock(payload, source, draftId);
    setBoard(updated);
    setPickJumpInput(String(updated.current_pick));
    onDataChanged();
  };

  const handleUndo = async () => {
    const updated = await baseballApi.undoLastPick(source, draftId);
    setBoard(updated);
    setPickJumpInput(String(updated.current_pick));
    onDataChanged();
  };

  const handleReset = async () => {
    if (
      board &&
      !window.confirm(
        `Reset all picks for "${board.draft_name}"? Only this draft's picks are cleared; global Scratch Pad tags remain.`
      )
    ) {
      return;
    }
    const updated = await baseballApi.resetDraftBoard(false, source, draftId);
    setBoard(updated);
    setPickJumpInput(String(updated.current_pick));
    onDataChanged();
  };

  const handleSwitchNfbcDc = async () => {
    await baseballApi.applyPreset("nfbc_dc");
    onDataChanged();
  };

  const handleExportCsv = () => {
    if (!board) return;
    const headers = ["Round", "Scheduled Pick", "Player", "Team", "Pos", "ADP", "Rank", "Total Z"];
    const rows = board.my_picks_by_round.map((r) => [
      r.round,
      r.scheduled_pick,
      r.player ? `"${r.player.name.replace(/"/g, '""')}"` : "",
      r.player?.team || "",
      r.player?.positions || "",
      r.player?.adp ?? "",
      r.player?.overall_rank ?? "",
      r.player?.total_z ?? "",
    ]);
    const csv = [headers.join(","), ...rows.map((row) => row.join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "nfbc_draft_champions_board.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && !board) {
    return <div className="py-14 text-center text-sm text-slate-400">Loading NFBC Draft Board...</div>;
  }

  const isNfbcDc =
    board && board.num_teams === 15 && board.draft_rounds === 50 && board.draft_type === "snake";

  return (
    <div className="space-y-4">
      {/* Header + Snake Clock Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <ListChecks className="w-5 h-5 text-amber-400" />
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-xl font-bold text-slate-100">
                {board?.draft_name || (isNfbcDc ? "NFBC Draft Champions War Room" : board?.league_name || "Draft Room")}
              </h1>
              <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[10px] font-bold text-amber-300">
                {board?.num_teams}-Team · {board?.draft_rounds}-Rd Snake · Active {board?.active_capacity} / Bench {board?.bench_capacity}
              </span>
            </div>
            <p className="text-xs text-slate-400">
              No FAAB / No Trades · 23 Active Starters (2C, 1B, 2B, SS, 3B, CI, MI, 5 OF, UT, 9 P) + 27 Reserves · 950 IP Floor
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!isNfbcDc && (
            <button
              type="button"
              onClick={() => void handleSwitchNfbcDc()}
              className="px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
            >
              Switch to NFBC DC (15-Team, 50-Rd)
            </button>
          )}
          <button
            type="button"
            disabled={!board || board.pick_log.length === 0}
            onClick={() => void handleUndo()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 disabled:opacity-40"
          >
            <Undo2 className="w-3.5 h-3.5" />
            Undo Pick
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-emerald-300"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={() => void handleReset()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300 hover:text-rose-300"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Reset
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {board && (
        <>
          {/* Snake Clock & KDS Turn Bar */}
          <div
            className={`rounded-xl border px-4 py-3 flex flex-wrap items-center justify-between gap-3 ${
              board.is_my_turn
                ? "bg-emerald-500/10 border-emerald-500/45"
                : "bg-[#0d1424] border-slate-800"
            }`}
          >
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="flex items-center gap-2">
                <span className="text-slate-400 font-semibold">My KDS Slot:</span>
                <select
                  value={board.draft_slot}
                  onChange={(e) => void handleClockChange({ draft_slot: Number(e.target.value) })}
                  className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-amber-300 font-bold"
                >
                  {Array.from({ length: board.num_teams }, (_, i) => i + 1).map((s) => (
                    <option key={s} value={s}>
                      Slot #{s}
                    </option>
                  ))}
                </select>
              </label>

              <div className="flex items-center gap-2">
                <Clock className="w-4 h-4 text-cyan-400" />
                <span className="text-slate-300">
                  Round <strong className="text-slate-100">{board.current_round}</strong> · Overall Pick
                </span>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const v = Number(pickJumpInput);
                    if (Number.isFinite(v) && v >= 1) {
                      void handleClockChange({ current_pick: Math.round(v) });
                    }
                  }}
                  className="inline-flex items-center gap-1"
                >
                  <input
                    type="number"
                    min={1}
                    max={board.total_picks}
                    value={pickJumpInput}
                    onChange={(e) => setPickJumpInput(e.target.value)}
                    className="w-16 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-center text-slate-100 font-bold tabular-nums"
                  />
                  <button
                    type="submit"
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200 font-medium"
                  >
                    Set
                  </button>
                </form>
                <span className="text-slate-400">
                  (Slot #{board.on_clock_slot} on clock)
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              {board.is_my_turn ? (
                <span className="px-2.5 py-1 rounded-full bg-emerald-500 text-slate-950 font-bold animate-pulse">
                  YOU ARE ON THE CLOCK!
                </span>
              ) : (
                <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-700 text-cyan-300 font-semibold tabular-nums">
                  {board.picks_until_my_turn} pick{board.picks_until_my_turn === 1 ? "" : "s"} until your turn
                </span>
              )}
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <span>Next:</span>
                {board.next_my_picks.slice(0, 3).map((np) => (
                  <span
                    key={np.pick}
                    className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-200 tabular-nums"
                  >
                    Rd {np.round} #{np.pick}
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* DC Health KPI Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                My Roster ({board.total_roster_spots})
              </div>
              <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
                {board.filled_spots}{" "}
                <span className="text-xs font-normal text-slate-400">
                  ({board.active_filled}/{board.active_capacity} Act · {board.bench_filled}/{board.bench_capacity} BN)
                </span>
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                Hitter / Pitcher Split
              </div>
              <div className="text-base font-bold text-amber-300 tabular-nums mt-0.5">
                {board.hitter_count} H{" "}
                <span className="text-slate-500">/</span>{" "}
                <span className="text-cyan-300">{board.pitcher_count} P</span>
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                Active IP vs {board.min_ip} Floor
              </div>
              <div
                className={`text-base font-bold tabular-nums mt-0.5 ${
                  board.min_ip > 0 && board.active_ip >= board.min_ip
                    ? "text-emerald-400"
                    : board.active_ip >= board.min_ip * 0.7
                    ? "text-amber-300"
                    : "text-rose-400"
                }`}
              >
                {board.active_ip.toFixed(0)} IP{" "}
                <span className="text-xs font-normal text-slate-400">
                  ({board.total_roster_ip.toFixed(0)} tot)
                </span>
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                Available Targets
              </div>
              <div className="text-base font-bold text-amber-300 tabular-nums mt-0.5">
                {board.targets.length} starred
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                Board Progress
              </div>
              <div className="text-base font-bold text-slate-200 tabular-nums mt-0.5">
                {board.pick_log.length} logged{" "}
                <span className="text-xs font-normal text-slate-400">/ {board.total_picks}</span>
              </div>
            </div>
          </div>

          {/* Workspace Sub-tabs */}
          <FolderTabShell
            accent="amber"
            ariaLabel="Draft Board sections"
            activeTab={subTab}
            onTabChange={(id) => setSubTab(id as DraftSubTab)}
            tabs={[
              { id: "desk", label: "Live Draft Desk" },
              {
                id: "roster",
                label: "My 50-Man Roster",
                badge: (
                  <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                    {board.filled_spots}/{board.total_roster_spots}
                  </span>
                ),
              },
              {
                id: "schedule",
                label: "50-Round Snake Grid & Log",
                badge: (
                  <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                    {board.pick_log.length}
                  </span>
                ),
              },
              { id: "mock", label: "Mock Draft Sim (14 Bots)" },
            ]}
          />

          {subTab === "desk" && (
            <div className="space-y-4">
              {board.positional_scarcity && board.positional_scarcity.length > 0 && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-bold uppercase tracking-wider text-amber-300">
                      Live Positional Scarcity &amp; Next-Turn Cliff
                    </span>
                    <span className="text-[10px] text-slate-500">
                      Click any position to filter Best Available · Drop = Best Avail vs. Expected Survivor at Next Turn
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
                    {board.positional_scarcity.map((row) => {
                      const active = posFilter === row.position;
                      const tierCls =
                        row.scarcity_tier === "critical"
                          ? "border-rose-500/45 bg-rose-500/[0.06]"
                          : row.scarcity_tier === "high"
                          ? "border-amber-500/40 bg-amber-500/[0.05]"
                          : "border-slate-800 bg-slate-950/60";
                      const pctLeft =
                        row.startable_total > 0
                          ? Math.round((row.startable_left / row.startable_total) * 100)
                          : 0;
                      return (
                        <button
                          key={row.position}
                          type="button"
                          onClick={() =>
                            setPosFilter(posFilter === row.position ? "ALL" : row.position)
                          }
                          title={`${row.position}: Rep Z ${row.rep_z.toFixed(1)} | DC Reserve Z ${row.dc_reserve_z.toFixed(1)} | Best Avail ${row.best_available_name || "—"} (${row.best_available_z ?? "—"}Z) | Next Turn ~${row.next_turn_z ?? "—"}Z`}
                          className={`text-left p-2 rounded-lg border transition ${tierCls} ${
                            active ? "ring-2 ring-amber-400" : "hover:border-slate-600"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-xs font-bold text-slate-100">{row.position}</span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase ${
                                row.scarcity_tier === "critical"
                                  ? "bg-rose-500/20 text-rose-300"
                                  : row.scarcity_tier === "high"
                                  ? "bg-amber-500/20 text-amber-300"
                                  : "bg-slate-800 text-slate-400"
                              }`}
                            >
                              {row.scarcity_tier === "critical"
                                ? "Cliff"
                                : row.scarcity_tier === "high"
                                ? "Tight"
                                : "Deep"}
                            </span>
                          </div>

                          <div className="mt-1 flex items-center justify-between text-[10px] tabular-nums">
                            <span className="text-slate-400">Next Drop</span>
                            <span
                              className={`font-bold ${
                                row.drop_to_next_turn_z >= 2.2
                                  ? "text-rose-400"
                                  : row.drop_to_next_turn_z >= 1.0
                                  ? "text-amber-300"
                                  : "text-slate-300"
                              }`}
                            >
                              {row.drop_to_next_turn_z >= 0.4
                                ? `-${row.drop_to_next_turn_z.toFixed(1)}Z`
                                : "Flat"}
                            </span>
                          </div>

                          <div className="mt-0.5 flex items-center justify-between text-[10px] tabular-nums">
                            <span className="text-slate-500">Left</span>
                            <span className="text-slate-200 font-semibold">
                              {row.startable_left}/{row.startable_total}
                              {row.elite_left > 0 && (
                                <span className="text-emerald-400 ml-1">({row.elite_left}★)</span>
                              )}
                            </span>
                          </div>

                          <div className="h-1 rounded-full bg-slate-900 mt-1 overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                row.scarcity_tier === "critical"
                                  ? "bg-rose-500"
                                  : row.scarcity_tier === "high"
                                  ? "bg-amber-400"
                                  : "bg-cyan-400"
                              }`}
                              style={{ width: `${Math.min(100, Math.max(0, pctLeft))}%` }}
                            />
                          </div>

                          {row.best_available_name && (
                            <div className="mt-1 text-[10px] text-slate-400 truncate">
                              Top: <span className="text-slate-200">{row.best_available_name}</span>
                            </div>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {board.recommendations && board.recommendations.length > 0 && (
                <div className="bg-[#0d1424] border border-amber-500/25 rounded-xl p-3.5 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Sparkles className="w-4 h-4 text-amber-400" />
                      <span className="text-xs font-bold uppercase tracking-wider text-amber-300">
                        On-the-Clock Co-Pilot: Top {board.recommendations.length} Fits
                      </span>
                      <span className="text-[11px] text-slate-400">
                        Ranked by Z-score, roster &amp; category need, and ADP survival odds
                      </span>
                    </div>
                    <span className="text-[10px] text-slate-500">
                      Press <kbd className="px-1 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">/</kbd> to search · <kbd className="px-1 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">↵</kbd> Taken · <kbd className="px-1 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">⇧↵</kbd> Mine
                    </span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-5 gap-2">
                    {board.recommendations.map((rec: DraftRecommendationRow, idx: number) => {
                      const isPreview = whatIfPlayer?.player_id === rec.player_id;
                      const isCmp = compareIds?.includes(rec.player_id) ?? false;
                      return (
                        <div
                          key={rec.player_id}
                          onClick={() => onSelectPlayer(rec.player_id)}
                          className={`rounded-lg border p-2.5 cursor-pointer transition flex flex-col justify-between gap-2 ${
                            isPreview
                              ? "bg-cyan-500/10 border-cyan-400/60"
                              : "bg-slate-950/75 border-slate-800 hover:border-amber-500/40"
                          }`}
                        >
                          <div className="space-y-1">
                            <div className="flex items-center justify-between gap-1 text-[10px]">
                              <span className="font-bold text-amber-300 tabular-nums">
                                #{idx + 1} Fit
                              </span>
                              <span className="text-cyan-300 font-semibold tabular-nums">
                                {rec.total_z >= 0 ? `+${rec.total_z.toFixed(1)}` : rec.total_z.toFixed(1)} Z
                              </span>
                            </div>
                            <div className="font-semibold text-xs text-slate-100 truncate">
                              {rec.name}
                            </div>
                            <div className="flex items-center gap-1.5 text-[10px] text-slate-400">
                              {rec.team && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onOpenTeamDepthChart?.(rec.team);
                                  }}
                                  className="hover:text-amber-300 underline decoration-dotted"
                                  title={`Open ${rec.team} depth chart`}
                                >
                                  {rec.team}
                                </button>
                              )}
                              <span>{rec.positions || rec.primary_pos}</span>
                              {rec.adp && <span className="tabular-nums">· ADP {rec.adp.toFixed(1)}</span>}
                            </div>
                            {rec.fit_reasons.length > 0 && (
                              <div className="flex flex-wrap gap-1 pt-0.5">
                                {rec.fit_reasons.slice(0, 2).map((reason) => (
                                  <span
                                    key={reason}
                                    className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[9px] text-slate-300 truncate max-w-full"
                                    title={reason}
                                  >
                                    {reason}
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                          <div className="flex items-center justify-between gap-1 pt-1 border-t border-slate-800/80" onClick={(e) => e.stopPropagation()}>
                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() => setWhatIfPlayer(isPreview ? null : rec)}
                                className={`p-1 rounded border text-[10px] transition ${
                                  isPreview
                                    ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-cyan-300"
                                }`}
                                title="Preview 5x5 category standings if drafted"
                              >
                                <Eye className="w-3 h-3" />
                              </button>
                              {onToggleCompare && (
                                <button
                                  type="button"
                                  onClick={() => onToggleCompare(rec.player_id)}
                                  className={`p-1 rounded border text-[10px] transition ${
                                    isCmp
                                      ? "bg-amber-500/20 border-amber-400 text-amber-200"
                                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-amber-300"
                                  }`}
                                  title="Add/remove from Compare"
                                >
                                  <GitCompare className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                            <button
                              type="button"
                              onClick={() => void handleDraftPick(rec, "my_team")}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 text-[10px] font-semibold"
                            >
                              <UserPlus className="w-2.5 h-2.5" /> Mine
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
              {/* Left (7 cols): Best Available Board */}
              <div className="xl:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                <div className="p-3 border-b border-slate-800 flex flex-wrap items-center gap-2 text-xs">
                  <div className="relative flex-1 min-w-[190px]">
                    <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      ref={searchInputRef}
                      type="text"
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Escape") {
                          setSearch("");
                          searchInputRef.current?.blur();
                          return;
                        }
                        if (e.key === "Enter" && displayedAvailable.length > 0) {
                          e.preventDefault();
                          const top = displayedAvailable[0];
                          void handleDraftPick(top, e.shiftKey ? "my_team" : "drafted").then(() =>
                            setSearch("")
                          );
                        }
                      }}
                      placeholder="Search best available... ( / focus, ↵ Taken, ⇧↵ Mine )"
                      className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400"
                    />
                  </div>
                  <select
                    value={posFilter}
                    onChange={(e) => setPosFilter(e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
                  >
                    {POS_FILTERS.map((pos) => (
                      <option key={pos} value={pos}>
                        {pos === "ALL" ? "All Pos" : pos}
                      </option>
                    ))}
                  </select>
                  <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer px-1">
                    <input
                      type="checkbox"
                      checked={targetsOnly}
                      onChange={(e) => setTargetsOnly(e.target.checked)}
                      className="accent-amber-400"
                    />
                    Targets Only
                  </label>
                  <label className="inline-flex items-center gap-1.5 text-rose-300 cursor-pointer px-1">
                    <input
                      type="checkbox"
                      checked={hideIl}
                      onChange={(e) => setHideIl(e.target.checked)}
                      className="accent-rose-400"
                    />
                    Hide IL
                  </label>
                </div>

                <div className="overflow-x-auto max-h-[680px] overflow-y-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="sticky top-0 bg-slate-950/95 backdrop-blur z-10">
                      <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                        <th className="py-2.5 px-3">Rk</th>
                        <th className="py-2.5 px-2">Player</th>
                        <th className="py-2.5 px-2">Pos</th>
                        <th className="py-2.5 px-2 text-right">ADP</th>
                        <th className="py-2.5 px-2 text-right">Fall±</th>
                        <th className="py-2.5 px-2 text-right">Z</th>
                        <th className="py-2.5 px-3 text-right">Log Pick</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {displayedAvailable.map((p) => (
                        <tr
                          key={p.player_id}
                          onClick={() => onSelectPlayer(p.player_id)}
                          className="cursor-pointer hover:bg-slate-800/45 transition"
                        >
                          <td className="py-2 px-3 tabular-nums text-slate-400">{p.overall_rank}</td>
                          <td className="py-2 px-2">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <TagPillButton
                                tag={p.tag}
                                onChangeTag={(nextTag) => void handleSetTag(p.player_id, nextTag)}
                              />
                              <span className="font-semibold text-slate-100">{p.name}</span>
                              {p.team && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onOpenTeamDepthChart?.(p.team);
                                  }}
                                  className="text-[10px] text-slate-400 hover:text-amber-300 underline decoration-dotted"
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
                              <ExposureBadge
                                exposureCount={p.exposure_count}
                                totalDrafts={p.exposure_total_drafts}
                                exposurePct={p.exposure_pct}
                                ownedDraftNames={p.owned_draft_names}
                              />
                              <BreakoutBadge
                                compact
                                score={p.breakout_score}
                                signal={p.breakout_signal}
                                archetypes={p.breakout_archetypes}
                                reasons={p.breakout_reasons}
                              />
                              {p.likely_gone_before_next && (
                                <span
                                  className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[9px] text-amber-300 font-semibold"
                                  title="ADP is earlier than your next scheduled snake turn"
                                >
                                  <AlertTriangle className="w-2.5 h-2.5" /> Likely Gone
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="py-2 px-2">
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
                              {p.positions || p.primary_pos}
                            </span>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                            {p.adp ? p.adp.toFixed(1) : "—"}
                            {p.adp_min && p.adp_max && (
                              <div className="text-[9px] text-slate-500">
                                {Math.round(p.adp_min)}–{Math.round(p.adp_max)}
                              </div>
                            )}
                          </td>
                          <td
                            className={`py-2 px-2 text-right tabular-nums font-semibold ${
                              p.fall_from_adp === null || p.fall_from_adp === undefined
                                ? "text-slate-600"
                                : p.fall_from_adp >= 3
                                ? "text-emerald-400"
                                : p.fall_from_adp <= -8
                                ? "text-slate-400"
                                : "text-slate-300"
                            }`}
                          >
                            {p.fall_from_adp !== null && p.fall_from_adp !== undefined
                              ? `${p.fall_from_adp >= 0 ? "+" : ""}${p.fall_from_adp.toFixed(1)}`
                              : "—"}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-cyan-300 font-semibold">
                            {p.total_z >= 0 ? `+${p.total_z.toFixed(1)}` : p.total_z.toFixed(1)}
                          </td>
                          <td className="py-2 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                            <div className="inline-flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() =>
                                  setWhatIfPlayer((prev) =>
                                    prev?.player_id === p.player_id ? null : p
                                  )
                                }
                                className={`p-1 rounded border text-[11px] transition ${
                                  whatIfPlayer?.player_id === p.player_id
                                    ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-cyan-300"
                                }`}
                                title="What-If: preview 5x5 standings impact"
                              >
                                <Eye className="w-3 h-3" />
                              </button>
                              {onToggleCompare && (
                                <button
                                  type="button"
                                  onClick={() => onToggleCompare(p.player_id)}
                                  className={`p-1 rounded border text-[11px] transition ${
                                    compareIds?.includes(p.player_id)
                                      ? "bg-amber-500/20 border-amber-400 text-amber-200"
                                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-amber-300"
                                  }`}
                                  title="Add/remove from Compare"
                                >
                                  <GitCompare className="w-3 h-3" />
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void handleDraftPick(p, "my_team")}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 text-[11px] font-semibold"
                              >
                                <UserPlus className="w-3 h-3" /> Mine
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleDraftPick(p, "drafted")}
                                className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px]"
                              >
                                Taken
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                      {displayedAvailable.length === 0 && (
                        <tr>
                          <td colSpan={7} className="py-10 text-center text-slate-500">
                            No available players match your filter. Sync MLB stats or import FanGraphs/NFBC CSVs in League &amp; Data Hub.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Right (5 cols): Active 23 Standings + DC Depth Guardrails + Targets */}
              <div className="xl:col-span-5 space-y-4">
                {/* Active-23 Standings */}
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                      Active-{board.active_capacity} Projected 5x5 Standings
                    </span>
                    {whatIfPlayer ? (
                      <button
                        type="button"
                        onClick={() => setWhatIfPlayer(null)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-[10px] text-cyan-200 hover:bg-cyan-500/25"
                      >
                        <Eye className="w-3 h-3" />
                        What-If: {whatIfPlayer.name} ×
                      </button>
                    ) : (
                      <span className="text-[10px] text-slate-500">Excludes bench reserves</span>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2.5">
                    {board.category_standings.map((c) => {
                      const pct = Math.min(100, Math.max(0, c.pct_of_target));
                      const delta = whatIfDeltas ? whatIfDeltas[c.category] : undefined;
                      const hasDelta = delta !== undefined && delta !== 0;
                      const nextVal = hasDelta ? c.team_value + delta : c.team_value;
                      const isPositiveChange =
                        hasDelta && (c.lower_is_better ? delta < 0 : delta > 0);
                      const nextPct =
                        hasDelta && c.target_value > 0
                          ? c.lower_is_better
                            ? nextVal > 0
                              ? Math.min(100, Math.max(0, (c.target_value / nextVal) * 100))
                              : 0
                            : Math.min(100, Math.max(0, (nextVal / c.target_value) * 100))
                          : pct;
                      const fmtDelta = () => {
                        if (!hasDelta) return "";
                        const sign = delta > 0 ? "+" : "";
                        return c.is_rate ? `${sign}${delta.toFixed(3)}` : `${sign}${Math.round(delta)}`;
                      };
                      return (
                        <div key={`${c.group}-${c.category}`} className="space-y-1 text-xs">
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-semibold text-slate-200">{c.category}</span>
                            <span className="tabular-nums text-slate-300">
                              <strong>{c.team_value}</strong>
                              {hasDelta && (
                                <span
                                  className={`ml-1 text-[10px] font-bold ${
                                    isPositiveChange ? "text-emerald-300" : "text-rose-300"
                                  }`}
                                >
                                  ({fmtDelta()})
                                </span>
                              )}{" "}
                              <span className="text-slate-500">/ {c.target_value}</span>
                            </span>
                          </div>
                          <div className="relative h-1.5 rounded-full bg-slate-900 overflow-hidden">
                            {hasDelta && nextPct > pct && (
                              <div
                                className="absolute inset-y-0 left-0 rounded-full bg-emerald-400/45 transition-all"
                                style={{ width: `${nextPct}%` }}
                              />
                            )}
                            <div
                              className={`relative h-full rounded-full transition-all ${
                                pct >= 90
                                  ? "bg-emerald-500"
                                  : pct >= 60
                                  ? "bg-cyan-400"
                                  : "bg-amber-400"
                              }`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* NFBC DC No-FAAB Depth Guardrails */}
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                      <Users className="w-3.5 h-3.5" />
                      Draft-and-Hold Depth Guardrails
                    </span>
                    <span className="text-[10px] text-slate-500">50-Rd DC targets</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    {board.depth_checks.map((dc) => (
                      <div
                        key={dc.label}
                        className={`px-2.5 py-2 rounded-lg border flex items-center justify-between gap-2 ${
                          dc.status === "ok"
                            ? "bg-emerald-500/10 border-emerald-500/30"
                            : dc.status === "warn"
                            ? "bg-amber-500/10 border-amber-500/30"
                            : "bg-slate-950/70 border-slate-800"
                        }`}
                        title={dc.note}
                      >
                        <div>
                          <div className="font-semibold text-slate-200">{dc.label}</div>
                          <div className="text-[10px] text-slate-500">
                            Goal {dc.target_min}–{dc.target_max}
                          </div>
                        </div>
                        <div
                          className={`text-sm font-bold tabular-nums ${
                            dc.status === "ok"
                              ? "text-emerald-400"
                              : dc.status === "warn"
                              ? "text-amber-300"
                              : "text-slate-300"
                          }`}
                        >
                          {dc.current}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Targets Queue */}
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-amber-300">
                      <Target className="w-3.5 h-3.5" />
                      Starred Targets ({board.targets.length})
                    </div>
                    {onOpenScratchPad && (
                      <button
                        type="button"
                        onClick={onOpenScratchPad}
                        className="text-[11px] font-semibold text-amber-400 hover:text-amber-300"
                      >
                        Open Full Pad →
                      </button>
                    )}
                  </div>
                  {board.targets.length === 0 ? (
                    <p className="text-xs text-slate-500">
                      Tag players as Target from any view to keep them queued here and in your Scratch Pad.
                    </p>
                  ) : (
                    <div className="divide-y divide-slate-800/70 max-h-48 overflow-y-auto">
                      {board.targets.slice(0, 12).map((p) => (
                        <div
                          key={p.player_id}
                          onClick={() => onSelectPlayer(p.player_id)}
                          className="py-1.5 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 px-1.5 rounded"
                        >
                          <div className="truncate">
                            <span className="font-semibold text-slate-100">{p.name}</span>{" "}
                            <span className="text-slate-400">
                              {p.primary_pos} · ADP {p.adp ? p.adp.toFixed(1) : "—"}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleDraftPick(p, "my_team");
                            }}
                            className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[11px] font-semibold shrink-0"
                          >
                            Draft
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
            </div>
          )}

          {subTab === "roster" && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              {/* Active 23 */}
              <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-emerald-400">
                    Active Starting Lineup ({board.active_filled} / {board.active_capacity})
                  </span>
                  <span className="text-[11px] text-slate-400">
                    Top Z-score players auto-assigned to starters
                  </span>
                </div>
                <div className="divide-y divide-slate-800/70">
                  {board.slots.map((slot) => (
                    <div key={slot.slot} className="py-2 flex items-start justify-between gap-3 text-xs">
                      <div className="w-16 shrink-0 font-bold text-amber-300">
                        {slot.slot}{" "}
                        <span className="text-[10px] text-slate-500 font-normal">
                          ({slot.filled}/{slot.capacity})
                        </span>
                      </div>
                      <div className="flex-1 flex flex-wrap gap-1.5">
                        {slot.players.length === 0 ? (
                          <span className="text-slate-600 italic">Open slot</span>
                        ) : (
                          slot.players.map((p) => (
                            <div
                              key={p.player_id}
                              onClick={() => onSelectPlayer(p.player_id)}
                              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 cursor-pointer hover:border-amber-400/50"
                            >
                              <span className="font-semibold text-slate-100">{p.name}</span>
                              <span className="text-[10px] text-slate-400">{p.primary_pos}</span>
                              <RosterBadge
                                compact
                                rosterStatus={p.roster_status}
                                rosterStatusDesc={p.roster_status_desc}
                                derivedRole={p.derived_role}
                              />
                              {p.drafted_pick && (
                                <span className="text-[10px] text-cyan-300 tabular-nums">
                                  Rd {p.drafted_round} (#{p.drafted_pick})
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleDraftPick(p, "available");
                                }}
                                title="Return to available pool"
                                className="text-slate-500 hover:text-rose-400 ml-0.5"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Bench 27 */}
              <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-amber-300">
                    Draft-and-Hold Bench Reserves ({board.bench_filled} / {board.bench_capacity})
                  </span>
                </div>
                {board.bench_players.length === 0 ? (
                  <p className="text-xs text-slate-500 py-6 text-center">
                    Bench slots fill once your {board.active_capacity} active starter positions are occupied (or for overflow positions).
                  </p>
                ) : (
                  <div className="divide-y divide-slate-800/70">
                    {board.bench_players.map((p, idx) => (
                      <div
                        key={p.player_id}
                        onClick={() => onSelectPlayer(p.player_id)}
                        className="py-2 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 px-2 rounded"
                      >
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-slate-500 tabular-nums">BN{idx + 1}</span>
                          <span className="font-semibold text-slate-100">{p.name}</span>
                          <span className="text-slate-400">
                            {p.team} · {p.positions}
                          </span>
                          <RosterBadge
                            compact
                            rosterStatus={p.roster_status}
                            rosterStatusDesc={p.roster_status_desc}
                            derivedRole={p.derived_role}
                          />
                        </div>
                        <div className="flex items-center gap-2">
                          {p.drafted_round && (
                            <span className="text-[11px] text-cyan-300 tabular-nums">
                              Rd {p.drafted_round}
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleDraftPick(p, "available");
                            }}
                            className="text-slate-500 hover:text-rose-400"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {subTab === "schedule" && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              {/* 50-Round Snake Pick Schedule */}
              <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                <div className="px-4 py-3 border-b border-slate-800 text-xs font-bold uppercase tracking-wider text-amber-300">
                  Slot #{board.draft_slot} — {board.draft_rounds}-Round Snake Schedule
                </div>
                <div className="max-h-[640px] overflow-y-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="sticky top-0 bg-slate-950/95">
                      <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                        <th className="py-2 px-3">Rd</th>
                        <th className="py-2 px-2">Pick #</th>
                        <th className="py-2 px-2">Player</th>
                        <th className="py-2 px-2">Pos</th>
                        <th className="py-2 px-3 text-right">ADP</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {board.my_picks_by_round.map((row) => (
                        <tr
                          key={row.round}
                          onClick={() => row.player && onSelectPlayer(row.player.player_id)}
                          className={`${
                            row.player
                              ? "bg-emerald-500/5 hover:bg-emerald-500/10 cursor-pointer"
                              : row.scheduled_pick === board.current_pick
                              ? "bg-amber-500/10"
                              : ""
                          }`}
                        >
                          <td className="py-1.5 px-3 font-semibold text-slate-400 tabular-nums">
                            {row.round}
                          </td>
                          <td className="py-1.5 px-2 tabular-nums text-cyan-300 font-semibold">
                            #{row.scheduled_pick}
                          </td>
                          <td className="py-1.5 px-2">
                            {row.player ? (
                              <span className="font-semibold text-slate-100">
                                {row.player.name}{" "}
                                <span className="text-[10px] text-slate-400 font-normal">
                                  {row.player.team}
                                </span>
                              </span>
                            ) : (
                              <span className="text-slate-600">—</span>
                            )}
                          </td>
                          <td className="py-1.5 px-2 text-slate-300">
                            {row.player ? row.player.primary_pos : ""}
                          </td>
                          <td className="py-1.5 px-3 text-right tabular-nums text-slate-400">
                            {row.player?.adp ? row.player.adp.toFixed(1) : ""}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Pick Log */}
              <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                <div className="px-4 py-3 border-b border-slate-800 text-xs font-bold uppercase tracking-wider text-cyan-300">
                  Draft Pick Log ({board.pick_log.length})
                </div>
                <div className="divide-y divide-slate-800/60 max-h-[640px] overflow-y-auto">
                  {board.pick_log.length === 0 ? (
                    <div className="py-10 text-center text-xs text-slate-500">
                      No picks logged yet. Use &ldquo;Mine&rdquo; or &ldquo;Taken&rdquo; in Live Draft Desk.
                    </div>
                  ) : (
                    board.pick_log.map((entry) => (
                      <div
                        key={`${entry.seq}-${entry.player_id}`}
                        onClick={() => onSelectPlayer(entry.player_id)}
                        className={`px-3 py-2 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-slate-800/40 ${
                          entry.status === "my_team" ? "bg-emerald-500/10" : ""
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] font-bold text-cyan-300 tabular-nums shrink-0">
                            {entry.round}.{String(entry.pick).padStart(2, "0")}
                          </span>
                          <span className="font-semibold text-slate-100 truncate">
                            {entry.name}
                          </span>
                          <span className="text-[10px] text-slate-400 shrink-0">
                            {entry.primary_pos}
                          </span>
                        </div>
                        <span
                          className={`text-[10px] font-bold uppercase shrink-0 ${
                            entry.status === "my_team" ? "text-emerald-400" : "text-slate-500"
                          }`}
                        >
                          {entry.status === "my_team" ? "MY PICK" : "TAKEN"}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}
          {subTab === "mock" && (
            <MockDraftSimulator
              source={source}
              defaultSlot={board.draft_slot}
              onSelectPlayer={onSelectPlayer}
            />
          )}
        </>
      )}
    </div>
  );
};
