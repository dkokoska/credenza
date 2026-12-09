import React, { useEffect, useMemo, useState } from "react";
import { Download, FastForward, Loader2, Play, RotateCcw, Search } from "lucide-react";
import { baseballApi } from "../api";
import { RosterBadge, isPlayerIlStatus } from "./RosterBadge";
import type { PlayerRaterRow } from "../types";

interface Props {
  source: string;
  defaultSlot?: number;
  onSelectPlayer?: (playerId: number) => void;
}

interface MockPickEntry {
  overallPick: number;
  round: number;
  teamSlot: number;
  isMyTeam: boolean;
  player: PlayerRaterRow;
}

type VarianceMode = "tight" | "realistic" | "wild";

function snakeSlotForPick(overallPick: number, numTeams = 15): { round: number; slot: number } {
  const round = Math.floor((overallPick - 1) / numTeams) + 1;
  const posInRound = ((overallPick - 1) % numTeams) + 1;
  const slot = round % 2 === 1 ? posInRound : numTeams - posInRound + 1;
  return { round, slot };
}

function scoreBotCandidate(
  p: PlayerRaterRow,
  currentPick: number,
  botTeam: PlayerRaterRow[],
  variance: VarianceMode,
  round: number
): number {
  const adp = p.adp && p.adp > 0 ? p.adp : Math.max(p.overall_rank || 600, currentPick + 30);
  const spread = variance === "tight" ? 4 : variance === "realistic" ? 11 : 22;
  const jitter = ((Math.random() + Math.random()) / 2 - 0.5) * 2 * spread;
  let effectivePick = adp + jitter;

  const isC = (p.positions || p.primary_pos).split("/").some((t) => t.trim() === "C");
  const cCount = botTeam.filter((x) =>
    (x.positions || x.primary_pos).split("/").some((t) => t.trim() === "C")
  ).length;
  if (isC && cCount >= 3) effectivePick += 180;
  else if (isC && cCount === 2 && round < 20) effectivePick += 65;

  const isPit = p.player_type === "pitcher";
  const pCount = botTeam.filter((x) => x.player_type === "pitcher").length;
  const bCount = botTeam.length - pCount;
  if (round <= 23) {
    if (isPit && pCount >= 11) effectivePick += 40;
    if (!isPit && bCount >= 15) effectivePick += 40;
  }

  if (isPlayerIlStatus(p.roster_status)) effectivePick += 35;

  return effectivePick - currentPick;
}

export const MockDraftSimulator: React.FC<Props> = ({
  source,
  defaultSlot = 8,
  onSelectPlayer,
}) => {
  const [pool, setPool] = useState<PlayerRaterRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [mySlot, setMySlot] = useState<number>(defaultSlot || 8);
  const [numRounds, setNumRounds] = useState<number>(30);
  const [variance, setVariance] = useState<VarianceMode>("realistic");

  const [started, setStarted] = useState(false);
  const [currentPick, setCurrentPick] = useState(1);
  const [picks, setPicks] = useState<MockPickEntry[]>([]);
  const [search, setSearch] = useState("");
  const [posFilter, setPosFilter] = useState("ALL");
  const [hideIl, setHideIl] = useState(false);

  const numTeams = 15;
  const totalPicks = numTeams * numRounds;

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    baseballApi
      .getRater({ source, limit: 850 })
      .then((res) => {
        if (!cancelled) setPool(res.players);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load player pool for mock draft");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [source]);

  const draftedIds = useMemo(() => new Set(picks.map((pk) => pk.player.player_id)), [picks]);
  const available = useMemo(
    () => pool.filter((p) => !draftedIds.has(p.player_id)),
    [pool, draftedIds]
  );

  const advanceBots = (
    startPick: number,
    existingPicks: MockPickEntry[],
    stopAtMyTurn: boolean
  ): { nextPick: number; nextPicks: MockPickEntry[] } => {
    const used = new Set(existingPicks.map((x) => x.player.player_id));
    const rem = pool.filter((p) => !used.has(p.player_id));
    const teamRosters: Record<number, PlayerRaterRow[]> = {};
    for (let s = 1; s <= numTeams; s++) teamRosters[s] = [];
    for (const pk of existingPicks) teamRosters[pk.teamSlot].push(pk.player);

    const outPicks = [...existingPicks];
    let pkNum = startPick;

    while (pkNum <= totalPicks && rem.length > 0) {
      const { round, slot } = snakeSlotForPick(pkNum, numTeams);
      if (stopAtMyTurn && slot === mySlot) {
        break;
      }

      // Evaluate top 40 sorted by ADP/rank for realistic speed
      const windowSlice = [...rem]
        .sort((a, b) => (a.adp ?? a.overall_rank ?? 999) - (b.adp ?? b.overall_rank ?? 999))
        .slice(0, 40);

      let chosen = windowSlice[0];
      if (slot !== mySlot) {
        let bestVal = Infinity;
        for (const cand of windowSlice) {
          const val = scoreBotCandidate(cand, pkNum, teamRosters[slot], variance, round);
          if (val < bestVal) {
            bestVal = val;
            chosen = cand;
          }
        }
      } else {
        // Sim Rest BPA for user if simulating entire draft
        chosen = [...windowSlice].sort((a, b) => b.total_z - a.total_z)[0];
      }

      const idx = rem.findIndex((r) => r.player_id === chosen.player_id);
      if (idx >= 0) rem.splice(idx, 1);
      teamRosters[slot].push(chosen);
      outPicks.push({
        overallPick: pkNum,
        round,
        teamSlot: slot,
        isMyTeam: slot === mySlot,
        player: chosen,
      });
      pkNum += 1;
    }

    return { nextPick: pkNum, nextPicks: outPicks };
  };

  const handleStartMock = () => {
    setStarted(true);
    const { nextPick, nextPicks } = advanceBots(1, [], true);
    setPicks(nextPicks);
    setCurrentPick(nextPick);
  };

  const handleResetMock = () => {
    setStarted(false);
    setPicks([]);
    setCurrentPick(1);
  };

  const handleUserPick = (player: PlayerRaterRow) => {
    if (!started || currentPick > totalPicks) return;
    const { round, slot } = snakeSlotForPick(currentPick, numTeams);
    if (slot !== mySlot) return;

    const updatedPicks: MockPickEntry[] = [
      ...picks,
      {
        overallPick: currentPick,
        round,
        teamSlot: mySlot,
        isMyTeam: true,
        player,
      },
    ];
    const { nextPick, nextPicks } = advanceBots(currentPick + 1, updatedPicks, true);
    setPicks(nextPicks);
    setCurrentPick(nextPick);
  };

  const handleSimToEnd = () => {
    if (!started || currentPick > totalPicks) return;
    const { nextPick, nextPicks } = advanceBots(currentPick, picks, false);
    setPicks(nextPicks);
    setCurrentPick(nextPick);
  };

  const myRoster = useMemo(
    () => picks.filter((pk) => pk.isMyTeam),
    [picks]
  );

  const myTotals = useMemo(() => {
    const bats = myRoster.filter((x) => x.player.player_type === "batter").map((x) => x.player);
    const pits = myRoster.filter((x) => x.player.player_type === "pitcher").map((x) => x.player);
    const r = Math.round(bats.reduce((s, p) => s + Number(p.stats.r ?? 0), 0));
    const hr = Math.round(bats.reduce((s, p) => s + Number(p.stats.hr ?? 0), 0));
    const rbi = Math.round(bats.reduce((s, p) => s + Number(p.stats.rbi ?? 0), 0));
    const sb = Math.round(bats.reduce((s, p) => s + Number(p.stats.sb ?? 0), 0));
    const ab = bats.reduce((s, p) => s + Number(p.stats.ab ?? 0), 0);
    const h = bats.reduce((s, p) => s + Number(p.stats.h ?? 0), 0);
    const avg = ab > 0 ? h / ab : 0;

    const ip = pits.reduce((s, p) => s + Number(p.stats.ip ?? 0), 0);
    const w = Math.round(pits.reduce((s, p) => s + Number(p.stats.w ?? 0), 0));
    const sv = Math.round(pits.reduce((s, p) => s + Number(p.stats.sv ?? 0), 0));
    const k = Math.round(pits.reduce((s, p) => s + Number(p.stats.k ?? p.stats.so ?? 0), 0));
    const er = pits.reduce((s, p) => s + Number(p.stats.er ?? 0), 0);
    const br = pits.reduce(
      (s, p) => s + Number(p.stats.hits_allowed ?? 0) + Number(p.stats.bb_allowed ?? 0),
      0
    );
    const era = ip > 0 ? (er * 9) / ip : 0;
    const whip = ip > 0 ? br / ip : 0;
    return {
      batCount: bats.length,
      pitCount: pits.length,
      r,
      hr,
      rbi,
      sb,
      avg,
      w,
      sv,
      k,
      ip: Math.round(ip),
      era,
      whip,
    };
  }, [myRoster]);

  const displayedPool = useMemo(() => {
    const q = search.trim().toLowerCase();
    return available
      .filter((p) => {
        if (hideIl && isPlayerIlStatus(p.roster_status)) return false;
        if (posFilter !== "ALL") {
          const toks = (p.positions || p.primary_pos).toUpperCase().split("/").map((x) => x.trim());
          if (posFilter === "MI" && !toks.some((t) => t === "2B" || t === "SS" || t === "MI")) return false;
          if (posFilter === "CI" && !toks.some((t) => t === "1B" || t === "3B" || t === "CI")) return false;
          if (posFilter !== "MI" && posFilter !== "CI" && !toks.includes(posFilter)) return false;
        }
        if (q) {
          return (
            p.name.toLowerCase().includes(q) ||
            p.team.toLowerCase().includes(q) ||
            p.positions.toLowerCase().includes(q)
          );
        }
        return true;
      })
      .slice(0, 100);
  }, [available, hideIl, posFilter, search]);

  const handleExportMock = () => {
    const headers = ["Round", "Pick", "Player", "Team", "Pos", "ADP", "Total Z"];
    const rows = myRoster.map((entry) => [
      entry.round,
      entry.overallPick,
      `"${entry.player.name.replace(/"/g, '""')}"`,
      entry.player.team,
      entry.player.positions,
      entry.player.adp ?? "",
      entry.player.total_z,
    ]);
    const csv = [headers.join(","), ...rows.map((r) => r.join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `nfbc_mock_slot${mySlot}_${numRounds}rd.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="py-12 text-center text-sm text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-amber-400" />
        Loading player pool for mock simulator...
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
        {error}
      </div>
    );
  }

  const clock = snakeSlotForPick(Math.min(totalPicks, currentPick), numTeams);
  const isComplete = started && currentPick > totalPicks;
  const isMyTurn = started && !isComplete && clock.slot === mySlot;

  return (
    <div className="space-y-4">
      {/* Controls Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1.5">
            <span className="text-slate-400">KDS Slot:</span>
            <select
              disabled={started}
              value={mySlot}
              onChange={(e) => setMySlot(Number(e.target.value))}
              className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-amber-300 font-bold disabled:opacity-50"
            >
              {Array.from({ length: 15 }, (_, i) => i + 1).map((s) => (
                <option key={s} value={s}>
                  Slot #{s}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-slate-400">Rounds:</span>
            <select
              disabled={started}
              value={numRounds}
              onChange={(e) => setNumRounds(Number(e.target.value))}
              className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 disabled:opacity-50"
            >
              <option value={15}>15 Rounds (Sprint)</option>
              <option value={30}>30 Rounds (Main Event)</option>
              <option value={50}>50 Rounds (Draft Champions)</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-slate-400">Bot ADP Noise:</span>
            <select
              disabled={started}
              value={variance}
              onChange={(e) => setVariance(e.target.value as VarianceMode)}
              className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 disabled:opacity-50"
            >
              <option value="tight">Tight (±4)</option>
              <option value="realistic">Realistic (±11)</option>
              <option value="wild">Wild (±22)</option>
            </select>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!started ? (
            <button
              type="button"
              onClick={handleStartMock}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
            >
              <Play className="w-3.5 h-3.5" />
              Start 15-Team Mock
            </button>
          ) : (
            <>
              {!isComplete && (
                <button
                  type="button"
                  onClick={handleSimToEnd}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 font-semibold"
                >
                  <FastForward className="w-3.5 h-3.5" />
                  Sim Rest of Draft
                </button>
              )}
              {myRoster.length > 0 && (
                <button
                  type="button"
                  onClick={handleExportMock}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-emerald-300 font-semibold"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export Mock CSV
                </button>
              )}
              <button
                type="button"
                onClick={handleResetMock}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-rose-300 font-semibold"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Reset Mock
              </button>
            </>
          )}
        </div>
      </div>

      {/* Live Status Banner */}
      {started && (
        <div
          className={`rounded-xl px-4 py-3 border flex flex-wrap items-center justify-between gap-2 text-xs ${
            isComplete
              ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200"
              : isMyTurn
              ? "bg-amber-500/15 border-amber-400/50 text-amber-200"
              : "bg-[#0d1424] border-slate-800 text-slate-300"
          }`}
        >
          <div className="font-bold">
            {isComplete
              ? `Mock Draft Complete! (${myRoster.length} players drafted from Slot #${mySlot})`
              : isMyTurn
              ? `YOU ARE ON THE CLOCK — Round ${clock.round}, Pick #${currentPick}`
              : `Simulating Round ${clock.round}, Pick #${currentPick}...`}
          </div>
          <div className="flex flex-wrap gap-2 text-[11px] tabular-nums">
            <span>
              My Team: <strong>{myRoster.length}</strong> / {numRounds}
            </span>
            <span>·</span>
            <span>
              Hitters: <strong>{myTotals.batCount}</strong> / Pitchers: <strong>{myTotals.pitCount}</strong>
            </span>
            <span>·</span>
            <span className={myTotals.ip >= 950 ? "text-emerald-300 font-bold" : "text-amber-300 font-bold"}>
              IP: {myTotals.ip} / 950
            </span>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Best Available Pool */}
        <div className="xl:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="p-3 border-b border-slate-800 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search mock pool..."
                className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
              />
            </div>
            <select
              value={posFilter}
              onChange={(e) => setPosFilter(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            >
              {["ALL", "C", "1B", "2B", "3B", "SS", "OF", "MI", "CI", "SP", "RP"].map((pos) => (
                <option key={pos} value={pos}>
                  {pos === "ALL" ? "All Pos" : pos}
                </option>
              ))}
            </select>
            <label className="inline-flex items-center gap-1.5 text-rose-300 cursor-pointer">
              <input
                type="checkbox"
                checked={hideIl}
                onChange={(e) => setHideIl(e.target.checked)}
                className="accent-rose-400"
              />
              Hide IL
            </label>
          </div>

          <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
            <table className="w-full text-xs text-left">
              <thead className="sticky top-0 bg-slate-950/95 z-10 border-b border-slate-800 text-[10px] uppercase text-slate-400">
                <tr>
                  <th className="py-2 px-3">Rk</th>
                  <th className="py-2 px-2">Player</th>
                  <th className="py-2 px-2">Pos</th>
                  <th className="py-2 px-2 text-right">ADP</th>
                  <th className="py-2 px-2 text-right">Z</th>
                  <th className="py-2 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {displayedPool.map((p) => (
                  <tr
                    key={p.player_id}
                    onClick={() => onSelectPlayer?.(p.player_id)}
                    className="hover:bg-slate-800/45 cursor-pointer"
                  >
                    <td className="py-2 px-3 tabular-nums text-slate-400">{p.overall_rank}</td>
                    <td className="py-2 px-2">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-semibold text-slate-100">{p.name}</span>
                        {p.team && <span className="text-[10px] text-slate-400">{p.team}</span>}
                        <RosterBadge
                          compact
                          rosterStatus={p.roster_status}
                          derivedRole={p.derived_role}
                        />
                      </div>
                    </td>
                    <td className="py-2 px-2">
                      <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
                        {p.positions || p.primary_pos}
                      </span>
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                      {p.adp ? p.adp.toFixed(1) : "—"}
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums font-bold text-cyan-300">
                      {p.total_z >= 0 ? `+${p.total_z.toFixed(1)}` : p.total_z.toFixed(1)}
                    </td>
                    <td className="py-2 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        disabled={!isMyTurn}
                        onClick={() => handleUserPick(p)}
                        className="px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/40 text-emerald-300 font-semibold disabled:opacity-30"
                      >
                        Draft
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Right: My Mock 5x5 Totals + My Team + Bot Ticker */}
        <div className="xl:col-span-5 space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
            <div className="font-bold uppercase tracking-wider text-slate-300 text-[11px]">
              Mock 5×5 Roster Totals
            </div>
            <div className="grid grid-cols-5 gap-1.5 text-center tabular-nums">
              {[
                { k: "R", v: myTotals.r },
                { k: "HR", v: myTotals.hr },
                { k: "RBI", v: myTotals.rbi },
                { k: "SB", v: myTotals.sb },
                { k: "AVG", v: myTotals.avg ? myTotals.avg.toFixed(3).replace(/^0/, "") : ".000" },
              ].map((m) => (
                <div key={m.k} className="bg-slate-950 border border-slate-800 rounded p-1.5">
                  <div className="text-[10px] text-amber-300 font-bold">{m.k}</div>
                  <div className="font-bold text-slate-100">{m.v}</div>
                </div>
              ))}
            </div>
            <div className="grid grid-cols-5 gap-1.5 text-center tabular-nums">
              {[
                { k: "W", v: myTotals.w },
                { k: "SV", v: myTotals.sv },
                { k: "SO", v: myTotals.k },
                { k: "ERA", v: myTotals.era ? myTotals.era.toFixed(2) : "0.00" },
                { k: "WHIP", v: myTotals.whip ? myTotals.whip.toFixed(2) : "0.00" },
              ].map((m) => (
                <div key={m.k} className="bg-slate-950 border border-slate-800 rounded p-1.5">
                  <div className="text-[10px] text-cyan-300 font-bold">{m.k}</div>
                  <div className="font-bold text-slate-100">{m.v}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
            <div className="font-bold uppercase tracking-wider text-emerald-300 text-[11px]">
              My Mock Roster ({myRoster.length})
            </div>
            <div className="max-h-52 overflow-y-auto divide-y divide-slate-800/70">
              {myRoster.length === 0 ? (
                <div className="py-4 text-center text-slate-500">Click Start 15-Team Mock to begin drafting.</div>
              ) : (
                myRoster.map((pk) => (
                  <div
                    key={pk.overallPick}
                    onClick={() => onSelectPlayer?.(pk.player.player_id)}
                    className="py-1.5 flex items-center justify-between gap-2 cursor-pointer hover:bg-slate-800/40 px-1 rounded"
                  >
                    <span className="truncate">
                      <span className="text-slate-500 tabular-nums mr-1.5">
                        Rd {pk.round} (#{pk.overallPick})
                      </span>
                      <span className="font-semibold text-slate-100">{pk.player.name}</span>
                    </span>
                    <span className="text-[10px] text-amber-300 shrink-0">{pk.player.primary_pos}</span>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
            <div className="font-bold uppercase tracking-wider text-slate-400 text-[11px]">
              Recent Bot Picks
            </div>
            <div className="max-h-44 overflow-y-auto divide-y divide-slate-800/70">
              {picks.slice(-14).reverse().map((pk) => (
                <div key={pk.overallPick} className="py-1 flex items-center justify-between gap-2 text-[11px]">
                  <span className="truncate">
                    <span className="text-slate-500 tabular-nums mr-1.5">#{pk.overallPick}</span>
                    <span className={pk.isMyTeam ? "text-emerald-300 font-bold" : "text-slate-400"}>
                      T{pk.teamSlot}
                    </span>
                    <span className="text-slate-200 ml-1.5 font-medium">{pk.player.name}</span>
                  </span>
                  <span className="text-slate-500 shrink-0">{pk.player.primary_pos}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
