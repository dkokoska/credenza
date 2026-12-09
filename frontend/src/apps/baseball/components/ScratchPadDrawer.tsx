import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bookmark,
  ExternalLink,
  Trash2,
  UserPlus,
  X,
} from "lucide-react";
import { baseballApi } from "../api";
import type { ScratchPadResponse, ScratchPadRow } from "../types";
import { BreakoutBadge } from "./BreakoutBadge";
import { ExposureBadge } from "./ExposureBadge";
import { TagPillButton, type DraftTag } from "./TagPillButton";

interface Props {
  open: boolean;
  scratchPad: ScratchPadResponse | null;
  source: string;
  draftId?: number;
  onClose: () => void;
  onSelectPlayer: (playerId: number) => void;
  onOpenFullPage: () => void;
  onDataChanged: () => void;
}

function fmtNum(val: unknown, decimals = 0, suffix = ""): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  if (decimals === 3) return `${n.toFixed(3).replace(/^0(?=\.)/, "")}${suffix}`;
  return `${n.toFixed(decimals)}${suffix}`;
}

export const ScratchPadDrawer: React.FC<Props> = ({
  open,
  scratchPad,
  source,
  draftId,
  onClose,
  onSelectPlayer,
  onOpenFullPage,
  onDataChanged,
}) => {
  const [tagFilter, setTagFilter] = useState<"all" | "target" | "sleeper" | "avoid">("all");
  const [posFilter, setPosFilter] = useState("ALL");
  const [hideDrafted, setHideDrafted] = useState(false);
  const [noteDrafts, setNoteDrafts] = useState<Record<number, string>>({});

  const allPlayers = scratchPad?.players || [];

  const filtered = useMemo(() => {
    return allPlayers.filter((p) => {
      if (tagFilter !== "all" && p.tag !== tagFilter) return false;
      if (hideDrafted && p.draft_status !== "available") return false;
      if (posFilter !== "ALL") {
        const toks = (p.positions || p.primary_pos || "")
          .toUpperCase()
          .split("/")
          .map((x) => x.trim());
        if (posFilter === "MI") return toks.some((t) => t === "2B" || t === "SS" || t === "MI");
        if (posFilter === "CI") return toks.some((t) => t === "1B" || t === "3B" || t === "CI");
        return toks.includes(posFilter);
      }
      return true;
    });
  }, [allPlayers, tagFilter, posFilter, hideDrafted]);

  if (!open) return null;

  const movePlayer = async (playerId: number, dir: -1 | 1) => {
    const ids = allPlayers.map((p) => p.player_id);
    const idx = ids.indexOf(playerId);
    const swapIdx = idx + dir;
    if (idx < 0 || swapIdx < 0 || swapIdx >= ids.length) return;
    [ids[idx], ids[swapIdx]] = [ids[swapIdx], ids[idx]];
    await baseballApi.reorderScratchPad(ids, source, draftId);
    onDataChanged();
  };

  const handleSaveNote = async (p: ScratchPadRow) => {
    const draft = noteDrafts[p.player_id];
    if (draft === undefined || draft === (p.notes || "")) return;
    await baseballApi.updateDraftState(
      p.player_id,
      { notes: draft, auto_advance: false },
      source,
      draftId
    );
    onDataChanged();
  };

  const handleChangeTag = async (pid: number, nextTag: DraftTag) => {
    await baseballApi.updateDraftState(pid, { tag: nextTag, auto_advance: false }, source, draftId);
    onDataChanged();
  };

  const handleDraftPick = async (pid: number, status: "my_team" | "drafted") => {
    await baseballApi.updateDraftState(pid, { status, auto_advance: true }, source, draftId);
    onDataChanged();
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/55 backdrop-blur-xs">
      <div className="w-full max-w-xl bg-[#0b1120] border-l border-slate-800 h-full flex flex-col shadow-2xl">
        {/* Header */}
        <div className="px-5 py-4 border-b border-slate-800 bg-[#0d1424] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Bookmark className="w-5 h-5 text-amber-400" />
            <div>
              <h2 className="text-base font-bold text-slate-100">
                Draft Scratch Pad ({scratchPad?.total_tagged || 0})
              </h2>
              <p className="text-[11px] text-slate-400">
                {scratchPad?.draft_name ? `${scratchPad.draft_name} · ` : ""}Global queue · Statcast &amp; ADP snapshots
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenFullPage();
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/30 text-[11px] font-semibold text-amber-300"
            >
              Full Workbench <ExternalLink className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Filters */}
        <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-950/60 flex flex-wrap items-center gap-2 text-xs">
          {(["all", "target", "sleeper", "avoid"] as const).map((t) => {
            const count =
              t === "all"
                ? scratchPad?.total_tagged || 0
                : scratchPad?.counts_by_tag?.[t] || 0;
            return (
              <button
                key={t}
                type="button"
                onClick={() => setTagFilter(t)}
                className={`px-2.5 py-1 rounded-md font-semibold capitalize transition ${
                  tagFilter === t
                    ? "bg-amber-500/20 text-amber-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {t} ({count})
              </button>
            );
          })}

          <select
            value={posFilter}
            onChange={(e) => setPosFilter(e.target.value)}
            className="ml-auto px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
          >
            {["ALL", "C", "1B", "2B", "3B", "SS", "MI", "CI", "OF", "SP", "RP"].map((p) => (
              <option key={p} value={p}>
                {p === "ALL" ? "All Pos" : p}
              </option>
            ))}
          </select>

          <label className="inline-flex items-center gap-1 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={hideDrafted}
              onChange={(e) => setHideDrafted(e.target.checked)}
              className="accent-amber-400"
            />
            Hide Drafted
          </label>
        </div>

        {/* Queue List */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {filtered.length === 0 ? (
            <div className="py-16 text-center space-y-2">
              <div className="text-sm font-semibold text-slate-300">
                No tagged players match the current filter
              </div>
              <p className="text-xs text-slate-500 max-w-xs mx-auto">
                Click the star, S (Sleeper), or A (Avoid) buttons on any player in Player Rater, Projections Lab, Breakout Radar, or Draft Board to pin them here.
              </p>
            </div>
          ) : (
            filtered.map((p, idx) => {
              const sc = p.statcast || {};
              const isDrafted = p.draft_status !== "available";
              const noteVal = noteDrafts[p.player_id] ?? p.notes ?? "";
              return (
                <div
                  key={p.player_id}
                  className={`rounded-xl border p-3 space-y-2.5 transition ${
                    p.draft_status === "my_team"
                      ? "bg-emerald-500/10 border-emerald-500/35"
                      : isDrafted
                      ? "bg-slate-950/50 border-slate-800/70 opacity-60"
                      : "bg-[#0d1424] border-slate-800 hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-start gap-2 min-w-0">
                      <div className="flex flex-col items-center gap-0.5 pt-0.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => void movePlayer(p.player_id, -1)}
                          disabled={idx === 0}
                          className="p-0.5 rounded text-slate-500 hover:text-amber-300 disabled:opacity-25"
                          title="Move up priority"
                        >
                          <ArrowUp className="w-3 h-3" />
                        </button>
                        <span className="text-[10px] font-bold text-slate-500 tabular-nums">
                          #{idx + 1}
                        </span>
                        <button
                          type="button"
                          onClick={() => void movePlayer(p.player_id, 1)}
                          disabled={idx === filtered.length - 1}
                          className="p-0.5 rounded text-slate-500 hover:text-amber-300 disabled:opacity-25"
                          title="Move down priority"
                        >
                          <ArrowDown className="w-3 h-3" />
                        </button>
                      </div>

                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <button
                            type="button"
                            onClick={() => onSelectPlayer(p.player_id)}
                            className="text-sm font-bold text-slate-100 hover:text-amber-300 text-left"
                          >
                            {p.name}
                          </button>
                          <span className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-amber-300">
                            {p.positions || p.primary_pos}
                          </span>
                          {p.team && <span className="text-[11px] text-slate-400">{p.team}</span>}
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
                            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/30 text-[9px] font-bold text-amber-300">
                              <AlertTriangle className="w-2.5 h-2.5" /> Likely Gone
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 tabular-nums mt-0.5 flex flex-wrap gap-2.5">
                          <span>Rk #{p.overall_rank || "—"}</span>
                          <span>
                            ADP: {p.adp ? p.adp.toFixed(1) : "—"}
                            {p.estimated_round ? ` (~Rd ${p.estimated_round})` : ""}
                          </span>
                          <span className="text-cyan-300 font-semibold">
                            Z {p.total_z >= 0 ? `+${p.total_z.toFixed(1)}` : p.total_z.toFixed(1)}
                          </span>
                        </div>
                      </div>
                    </div>

                    <TagPillButton
                      tag={p.tag}
                      onChangeTag={(nt) => void handleChangeTag(p.player_id, nt)}
                    />
                  </div>

                  {/* Detailed Statcast Mini Grid */}
                  {p.player_type === "batter" ? (
                    <div className="grid grid-cols-5 gap-1.5 text-[10px] text-center tabular-nums">
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">xwOBA</div>
                        <div className="font-bold text-slate-200">{fmtNum(sc.xwoba, 3)}</div>
                        {sc.xwoba_diff !== null && sc.xwoba_diff !== undefined && (
                          <div className={sc.xwoba_diff >= 0 ? "text-emerald-400" : "text-rose-400"}>
                            {sc.xwoba_diff >= 0 ? "+" : ""}
                            {fmtNum(sc.xwoba_diff, 3)}
                          </div>
                        )}
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">xBA</div>
                        <div className="font-bold text-slate-200">{fmtNum(sc.xba, 3)}</div>
                        {sc.xba_diff !== null && sc.xba_diff !== undefined && (
                          <div className={sc.xba_diff >= 0 ? "text-emerald-400" : "text-rose-400"}>
                            {sc.xba_diff >= 0 ? "+" : ""}
                            {fmtNum(sc.xba_diff, 3)}
                          </div>
                        )}
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">Barrel%</div>
                        <div className="font-bold text-amber-300">{fmtNum(sc.barrel_pct, 1, "%")}</div>
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">HardHit%</div>
                        <div className="font-bold text-slate-200">{fmtNum(sc.hard_hit_pct, 1, "%")}</div>
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">Avg EV</div>
                        <div className="font-bold text-slate-200">{fmtNum(sc.avg_ev, 1)}</div>
                      </div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-5 gap-1.5 text-[10px] text-center tabular-nums">
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">xERA</div>
                        <div className="font-bold text-slate-200">{fmtNum(sc.xera, 2)}</div>
                        {sc.xera_diff !== null && sc.xera_diff !== undefined && (
                          <div className={sc.xera_diff >= 0 ? "text-emerald-400" : "text-rose-400"}>
                            {sc.xera_diff >= 0 ? "+" : ""}
                            {fmtNum(sc.xera_diff, 2)}
                          </div>
                        )}
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">FIP/xFIP</div>
                        <div className="font-bold text-slate-200">
                          {fmtNum(sc.fip, 2)}/{fmtNum(sc.xfip, 2)}
                        </div>
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">K-BB%</div>
                        <div className="font-bold text-cyan-300">{fmtNum(sc.k_bb_pct, 1, "%")}</div>
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">Barrel%</div>
                        <div className="font-bold text-slate-200">{fmtNum(sc.barrel_pct, 1, "%")}</div>
                      </div>
                      <div className="bg-slate-950/80 border border-slate-800/80 rounded px-1.5 py-1">
                        <div className="text-slate-500">Stuff+</div>
                        <div className="font-bold text-amber-300">{fmtNum(sc.stuff_plus, 0)}</div>
                      </div>
                    </div>
                  )}

                  {/* Inline Note + Quick Draft */}
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={noteVal}
                      onChange={(e) =>
                        setNoteDrafts((prev) => ({ ...prev, [p.player_id]: e.target.value }))
                      }
                      onBlur={() => void handleSaveNote(p)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                      }}
                      placeholder="Quick draft note (target round, role, injury)..."
                      className="flex-1 px-2.5 py-1 rounded bg-slate-950 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-amber-400"
                    />
                    {!isDrafted ? (
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => void handleDraftPick(p.player_id, "my_team")}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 text-[10px] font-semibold"
                        >
                          <UserPlus className="w-3 h-3" /> Mine
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDraftPick(p.player_id, "drafted")}
                          className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px]"
                        >
                          Taken
                        </button>
                      </div>
                    ) : (
                      <span className="text-[10px] font-bold uppercase text-slate-500 shrink-0">
                        {p.draft_status === "my_team" ? "ON MY TEAM" : "DRAFTED"}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleChangeTag(p.player_id, "")}
                      title="Remove from Scratch Pad"
                      className="p-1 rounded text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
