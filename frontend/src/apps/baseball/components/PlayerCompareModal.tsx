import React, { useEffect, useState } from "react";
import { GitCompare, Loader2, X } from "lucide-react";
import { baseballApi } from "../api";
import type { PlayerDetailResponse } from "../types";
import { BreakoutBadge } from "./BreakoutBadge";
import { ExposureBadge } from "./ExposureBadge";
import { RosterBadge } from "./RosterBadge";
import { TagPillButton, type DraftTag } from "./TagPillButton";

interface Props {
  open: boolean;
  playerIds: number[];
  source: string;
  draftId?: number;
  onClose: () => void;
  onRemovePlayer: (playerId: number) => void;
  onSelectPlayer: (playerId: number) => void;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
  onOpenTeamDepthChart?: (team: string) => void;
}

function fmtVal(val: unknown, dec = 0, suffix = ""): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  if (dec === 3) return `${n.toFixed(3).replace(/^0(?=\.)/, "")}${suffix}`;
  return `${n.toFixed(dec)}${suffix}`;
}

function bestIndexes(
  values: (number | null | undefined)[],
  lowerIsBetter = false
): Set<number> {
  const valid = values
    .map((v, idx) => ({ v: v === null || v === undefined ? NaN : Number(v), idx }))
    .filter((x) => Number.isFinite(x.v));
  if (valid.length < 2) return new Set();
  const target = lowerIsBetter
    ? Math.min(...valid.map((x) => x.v))
    : Math.max(...valid.map((x) => x.v));
  return new Set(valid.filter((x) => Math.abs(x.v - target) < 1e-6).map((x) => x.idx));
}

export const PlayerCompareModal: React.FC<Props> = ({
  open,
  playerIds,
  source,
  draftId,
  onClose,
  onRemovePlayer,
  onSelectPlayer,
  onQuickTag,
  onOpenTeamDepthChart,
}) => {
  const [items, setItems] = useState<PlayerDetailResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || playerIds.length === 0) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    baseballApi
      .comparePlayers(playerIds, source, draftId)
      .then((res) => {
        if (!cancelled) setItems(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load player comparison");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, playerIds, source, draftId]);

  if (!open || playerIds.length === 0) return null;

  const isAllBatters = items.length > 0 && items.every((d) => d.player.player_type === "batter");
  const isAllPitchers = items.length > 0 && items.every((d) => d.player.player_type === "pitcher");

  const coreRows: Array<{
    label: string;
    vals: (number | null | undefined)[];
    lowerIsBetter?: boolean;
    dec?: number;
    prefix?: string;
    suffix?: string;
  }> = [
    { label: "Overall Rank", vals: items.map((d) => d.player.overall_rank || null), lowerIsBetter: true, prefix: "#" },
    { label: "Total Z", vals: items.map((d) => d.player.total_z), dec: 2 },
    { label: "VAR Z", vals: items.map((d) => d.player.var_z), dec: 1 },
    { label: "Auction $", vals: items.map((d) => d.player.dollars), dec: 1, prefix: "$" },
    { label: "ADP", vals: items.map((d) => d.player.adp), lowerIsBetter: true, dec: 1 },
    { label: "Rk vs ADP", vals: items.map((d) => d.player.rank_vs_adp), dec: 0 },
    { label: "Breakout Score", vals: items.map((d) => d.player.breakout_score), dec: 1 },
  ];

  const projRows = isAllBatters
    ? [
        { label: "PA", vals: items.map((d) => d.player.stats.pa), dec: 0 },
        { label: "R", vals: items.map((d) => d.player.stats.r), dec: 0 },
        { label: "HR", vals: items.map((d) => d.player.stats.hr), dec: 0 },
        { label: "RBI", vals: items.map((d) => d.player.stats.rbi), dec: 0 },
        { label: "SB", vals: items.map((d) => d.player.stats.sb), dec: 0 },
        { label: "AVG", vals: items.map((d) => d.player.stats.avg), dec: 3 },
        { label: "OBP", vals: items.map((d) => d.player.stats.obp), dec: 3 },
        { label: "OPS", vals: items.map((d) => d.player.stats.ops), dec: 3 },
      ]
    : isAllPitchers
    ? [
        { label: "GS", vals: items.map((d) => d.player.stats.gs), dec: 0 },
        { label: "IP", vals: items.map((d) => d.player.stats.ip), dec: 0 },
        { label: "W", vals: items.map((d) => d.player.stats.w), dec: 0 },
        { label: "SV", vals: items.map((d) => d.player.stats.sv), dec: 0 },
        { label: "SO", vals: items.map((d) => d.player.stats.k ?? d.player.stats.so), dec: 0 },
        { label: "ERA", vals: items.map((d) => d.player.stats.era), dec: 2, lowerIsBetter: true },
        { label: "WHIP", vals: items.map((d) => d.player.stats.whip), dec: 2, lowerIsBetter: true },
        { label: "FIP", vals: items.map((d) => d.player.stats.fip), dec: 2, lowerIsBetter: true },
      ]
    : [];

  const statcastRows = isAllBatters
    ? [
        { label: "xBA", vals: items.map((d) => d.player.statcast.xba), dec: 3 },
        { label: "xSLG", vals: items.map((d) => d.player.statcast.xslg), dec: 3 },
        { label: "xwOBA", vals: items.map((d) => d.player.statcast.xwoba), dec: 3 },
        { label: "Barrel%", vals: items.map((d) => d.player.statcast.barrel_pct), dec: 1, suffix: "%" },
        { label: "HardHit%", vals: items.map((d) => d.player.statcast.hard_hit_pct), dec: 1, suffix: "%" },
        { label: "Bat Speed", vals: items.map((d) => d.player.statcast.bat_speed), dec: 1 },
        { label: "Sprint Spd", vals: items.map((d) => d.player.statcast.sprint_speed), dec: 1 },
        { label: "2H OPS", vals: items.map((d) => d.player.statcast.h2_ops), dec: 3 },
      ]
    : isAllPitchers
    ? [
        { label: "xERA", vals: items.map((d) => d.player.statcast.xera), dec: 2, lowerIsBetter: true },
        { label: "FIP", vals: items.map((d) => d.player.statcast.fip), dec: 2, lowerIsBetter: true },
        { label: "K-BB%", vals: items.map((d) => d.player.statcast.k_bb_pct), dec: 1, suffix: "%" },
        { label: "FB Velo", vals: items.map((d) => d.player.statcast.fb_velo), dec: 1 },
        { label: "Whiff%", vals: items.map((d) => d.player.statcast.whiff_pct), dec: 1, suffix: "%" },
        { label: "CSW%", vals: items.map((d) => d.player.statcast.csw_pct), dec: 1, suffix: "%" },
        { label: "Stuff+", vals: items.map((d) => d.player.statcast.stuff_plus), dec: 0 },
        { label: "2H ERA", vals: items.map((d) => d.player.statcast.h2_era), dec: 2, lowerIsBetter: true },
      ]
    : [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-xs p-4">
      <div className="w-full max-w-5xl max-h-[90vh] bg-[#0b1120] border border-slate-700 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
        <div className="px-5 py-3.5 bg-[#0d1424] border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-cyan-400" />
            <h2 className="text-sm font-bold text-slate-100">
              Side-by-Side Player Comparison ({items.length})
            </h2>
            <span className="text-[11px] text-slate-400">Green cells = best in row</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {error}
            </div>
          )}

          {loading ? (
            <div className="py-16 text-center text-sm text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-cyan-400" />
              Comparing players...
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-800 align-top">
                    <th className="py-2 pr-3 w-36 text-[10px] uppercase tracking-wider text-slate-500">
                      Player
                    </th>
                    {items.map((d) => {
                      const p = d.player;
                      const pf = p.park_factor;
                      return (
                        <th key={p.player_id} className="py-2 px-3 min-w-[180px]">
                          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-1.5 font-normal">
                            <div className="flex items-start justify-between gap-2">
                              <button
                                type="button"
                                onClick={() => {
                                  onClose();
                                  onSelectPlayer(p.player_id);
                                }}
                                className="font-bold text-sm text-slate-100 hover:text-amber-300 text-left"
                              >
                                {p.name}
                              </button>
                              <button
                                type="button"
                                onClick={() => onRemovePlayer(p.player_id)}
                                className="text-slate-500 hover:text-rose-400"
                                title="Remove from compare"
                              >
                                <X className="w-3.5 h-3.5" />
                              </button>
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-semibold text-amber-300">
                                {p.positions || p.primary_pos}
                              </span>
                              {p.team && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (onOpenTeamDepthChart) {
                                      onClose();
                                      onOpenTeamDepthChart(p.team);
                                    }
                                  }}
                                  className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-300 hover:border-amber-400/50"
                                >
                                  {p.team}
                                </button>
                              )}
                              {pf && (
                                <span
                                  className={`px-1.5 py-0.5 rounded text-[9px] font-bold ${
                                    pf.tier === "hitter"
                                      ? "bg-amber-500/15 text-amber-300"
                                      : pf.tier === "pitcher"
                                      ? "bg-cyan-500/15 text-cyan-300"
                                      : "bg-slate-800 text-slate-400"
                                  }`}
                                  title={`${pf.label} (Overall ${pf.overall}, HR ${pf.hr})`}
                                >
                                  PF {pf.overall}
                                </span>
                              )}
                              <RosterBadge
                                compact
                                rosterStatus={p.roster_status}
                                derivedRole={p.derived_role}
                              />
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <BreakoutBadge
                                compact
                                score={p.breakout_score}
                                signal={p.breakout_signal}
                              />
                              <ExposureBadge
                                exposureCount={p.exposure_count}
                                totalDrafts={p.exposure_total_drafts}
                                exposurePct={p.exposure_pct}
                              />
                              {onQuickTag && (
                                <TagPillButton
                                  tag={p.tag}
                                  onChangeTag={(nt) => void onQuickTag(p.player_id, nt)}
                                />
                              )}
                            </div>
                          </div>
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 tabular-nums">
                  {coreRows.map((row) => {
                    const best = bestIndexes(row.vals, Boolean(row.lowerIsBetter));
                    return (
                      <tr key={row.label} className="hover:bg-slate-900/40">
                        <td className="py-2 pr-3 font-semibold text-slate-400">{row.label}</td>
                        {row.vals.map((v, i) => (
                          <td
                            key={i}
                            className={`py-2 px-3 font-semibold ${
                              best.has(i) ? "text-emerald-300 bg-emerald-500/[0.06]" : "text-slate-200"
                            }`}
                          >
                            {v === null || v === undefined
                              ? "—"
                              : `${row.prefix || ""}${fmtVal(v, row.dec ?? 0, row.suffix || "")}`}
                          </td>
                        ))}
                      </tr>
                    );
                  })}

                  {projRows.length > 0 && (
                    <tr>
                      <td
                        colSpan={items.length + 1}
                        className="pt-4 pb-1 text-[10px] font-bold uppercase tracking-wider text-amber-300"
                      >
                        Projected Stats ({source})
                      </td>
                    </tr>
                  )}
                  {projRows.map((row) => {
                    const best = bestIndexes(row.vals, Boolean(row.lowerIsBetter));
                    return (
                      <tr key={row.label} className="hover:bg-slate-900/40">
                        <td className="py-1.5 pr-3 font-semibold text-slate-400">{row.label}</td>
                        {row.vals.map((v, i) => (
                          <td
                            key={i}
                            className={`py-1.5 px-3 font-semibold ${
                              best.has(i) ? "text-emerald-300 bg-emerald-500/[0.06]" : "text-slate-200"
                            }`}
                          >
                            {fmtVal(v, row.dec)}
                          </td>
                        ))}
                      </tr>
                    );
                  })}

                  {statcastRows.length > 0 && (
                    <tr>
                      <td
                        colSpan={items.length + 1}
                        className="pt-4 pb-1 text-[10px] font-bold uppercase tracking-wider text-cyan-300"
                      >
                        Statcast Profile
                      </td>
                    </tr>
                  )}
                  {statcastRows.map((row) => {
                    const best = bestIndexes(row.vals, Boolean(row.lowerIsBetter));
                    return (
                      <tr key={row.label} className="hover:bg-slate-900/40">
                        <td className="py-1.5 pr-3 font-semibold text-slate-400">{row.label}</td>
                        {row.vals.map((v, i) => (
                          <td
                            key={i}
                            className={`py-1.5 px-3 font-semibold ${
                              best.has(i) ? "text-emerald-300 bg-emerald-500/[0.06]" : "text-slate-200"
                            }`}
                          >
                            {fmtVal(v, row.dec, row.suffix || "")}
                          </td>
                        ))}
                      </tr>
                    );
                  })}

                  {items.some((d) => d.spring_stats) && (
                    <tr className="hover:bg-slate-900/40">
                      <td className="py-2 pr-3 font-semibold text-emerald-300">Spring Training</td>
                      {items.map((d, i) => {
                        const sp = d.spring_stats;
                        if (!sp) {
                          return (
                            <td key={i} className="py-2 px-3 text-slate-500">
                              —
                            </td>
                          );
                        }
                        return (
                          <td key={i} className="py-2 px-3 text-slate-200">
                            {d.player.player_type === "batter"
                              ? `${sp.pa ?? 0} PA · ${sp.hr ?? 0} HR · ${sp.sb ?? 0} SB · ${fmtVal(sp.ops, 3)} OPS`
                              : `${fmtVal(sp.ip, 1)} IP · ${sp.k ?? 0} K · ${fmtVal(sp.era, 2)} ERA`}
                          </td>
                        );
                      })}
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
