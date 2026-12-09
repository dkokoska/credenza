import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bookmark,
  Download,
  LayoutGrid,
  Search,
  Table2,
  Trash2,
  UserPlus,
} from "lucide-react";
import { baseballApi } from "../api";
import { BreakoutBadge } from "../components/BreakoutBadge";
import { ExposureBadge } from "../components/ExposureBadge";
import { RosterBadge } from "../components/RosterBadge";
import type { ScratchPadResponse, ScratchPadRow } from "../types";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";

interface Props {
  scratchPad: ScratchPadResponse | null;
  source: string;
  draftId?: number;
  onSelectPlayer: (playerId: number) => void;
  onDataChanged: () => void;
}

function fmt(val: unknown, dec = 0, suffix = ""): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  if (dec === 3) return `${n.toFixed(3).replace(/^0(?=\.)/, "")}${suffix}`;
  return `${n.toFixed(dec)}${suffix}`;
}

function diffText(val: unknown, dec = 3): React.ReactNode {
  if (val === null || val === undefined || val === "") return null;
  const n = Number(val);
  if (!Number.isFinite(n)) return null;
  const positive = n >= 0;
  const formatted = dec === 3 ? n.toFixed(3).replace(/^0(?=\.)/, "") : n.toFixed(dec);
  return (
    <span className={`text-[10px] font-semibold ${positive ? "text-emerald-400" : "text-rose-400"}`}>
      {positive ? "+" : ""}
      {formatted}
    </span>
  );
}

export const ScratchPadPage: React.FC<Props> = ({
  scratchPad,
  source,
  draftId,
  onSelectPlayer,
  onDataChanged,
}) => {
  const [tagFilter, setTagFilter] = useState<"all" | "target" | "sleeper" | "avoid">("all");
  const [poolFilter, setPoolFilter] = useState<"all" | "batter" | "pitcher">("all");
  const [posFilter, setPosFilter] = useState("ALL");
  const [hideDrafted, setHideDrafted] = useState(false);
  const [search, setSearch] = useState("");
  const [viewMode, setViewMode] = useState<"table" | "cards">("table");
  const [noteDrafts, setNoteDrafts] = useState<Record<number, string>>({});

  const allPlayers = scratchPad?.players || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allPlayers.filter((p) => {
      if (tagFilter !== "all" && p.tag !== tagFilter) return false;
      if (poolFilter !== "all" && p.player_type !== poolFilter) return false;
      if (hideDrafted && p.draft_status !== "available") return false;
      if (posFilter !== "ALL") {
        const toks = (p.positions || p.primary_pos || "")
          .toUpperCase()
          .split("/")
          .map((x) => x.trim());
        if (posFilter === "MI" && !toks.some((t) => t === "2B" || t === "SS" || t === "MI")) return false;
        if (posFilter === "CI" && !toks.some((t) => t === "1B" || t === "3B" || t === "CI")) return false;
        if (posFilter !== "MI" && posFilter !== "CI" && !toks.includes(posFilter)) return false;
      }
      if (q) {
        return (
          p.name.toLowerCase().includes(q) ||
          p.team.toLowerCase().includes(q) ||
          p.positions.toLowerCase().includes(q) ||
          (p.notes || "").toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [allPlayers, tagFilter, poolFilter, posFilter, hideDrafted, search]);

  const batters = useMemo(() => filtered.filter((p) => p.player_type === "batter"), [filtered]);
  const pitchers = useMemo(() => filtered.filter((p) => p.player_type === "pitcher"), [filtered]);
  const availableCount = useMemo(
    () => allPlayers.filter((p) => p.draft_status === "available").length,
    [allPlayers]
  );

  const movePlayer = async (playerId: number, dir: -1 | 1) => {
    const ids = allPlayers.map((p) => p.player_id);
    const idx = ids.indexOf(playerId);
    const swapIdx = idx + dir;
    if (idx < 0 || swapIdx < 0 || swapIdx >= ids.length) return;
    [ids[idx], ids[swapIdx]] = [ids[swapIdx], ids[idx]];
    await baseballApi.reorderScratchPad(ids, source, draftId);
    onDataChanged();
  };

  const handleChangeTag = async (pid: number, nextTag: DraftTag) => {
    await baseballApi.updateDraftState(pid, { tag: nextTag, auto_advance: false }, source, draftId);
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

  const handleDraftPick = async (pid: number, status: "my_team" | "drafted") => {
    await baseballApi.updateDraftState(pid, { status, auto_advance: true }, source, draftId);
    onDataChanged();
  };

  const handleExportCsv = () => {
    if (filtered.length === 0) return;
    const headers = [
      "Priority",
      "Tag",
      "Name",
      "Team",
      "Pos",
      "Type",
      "Status",
      "ADP",
      "Est Rd",
      "Rank",
      "Total Z",
      "xBA",
      "xSLG",
      "xwOBA",
      "xwOBA Diff",
      "Barrel%",
      "HardHit%",
      "Avg EV",
      "xERA",
      "xERA Diff",
      "FIP",
      "xFIP",
      "SIERA",
      "K-BB%",
      "CSW%",
      "Stuff+",
      "Notes",
    ];
    const rows = filtered.map((p, idx) => {
      const sc = p.statcast || {};
      return [
        idx + 1,
        p.tag,
        `"${p.name.replace(/"/g, '""')}"`,
        p.team,
        p.positions,
        p.player_type,
        p.draft_status,
        p.adp ?? "",
        p.estimated_round ?? "",
        p.overall_rank || "",
        p.total_z,
        sc.xba ?? "",
        sc.xslg ?? "",
        sc.xwoba ?? "",
        sc.xwoba_diff ?? "",
        sc.barrel_pct ?? "",
        sc.hard_hit_pct ?? "",
        sc.avg_ev ?? "",
        sc.xera ?? "",
        sc.xera_diff ?? "",
        sc.fip ?? "",
        sc.xfip ?? "",
        sc.siera ?? "",
        sc.k_bb_pct ?? "",
        sc.csw_pct ?? "",
        sc.stuff_plus ?? "",
        `"${(p.notes || "").replace(/"/g, '""')}"`,
      ].join(",");
    });
    const csv = [headers.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "nfbc_scratch_pad_statcast.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const renderReorderControls = (pid: number) => {
    const globalIdx = allPlayers.findIndex((x) => x.player_id === pid);
    return (
      <div className="inline-flex items-center gap-1">
        <span className="text-[11px] font-bold text-slate-400 tabular-nums w-5">
          {globalIdx + 1}
        </span>
        <div className="flex flex-col">
          <button
            type="button"
            disabled={globalIdx <= 0}
            onClick={(e) => {
              e.stopPropagation();
              void movePlayer(pid, -1);
            }}
            className="text-slate-500 hover:text-amber-300 disabled:opacity-25"
          >
            <ArrowUp className="w-3 h-3" />
          </button>
          <button
            type="button"
            disabled={globalIdx >= allPlayers.length - 1}
            onClick={(e) => {
              e.stopPropagation();
              void movePlayer(pid, 1);
            }}
            className="text-slate-500 hover:text-amber-300 disabled:opacity-25"
          >
            <ArrowDown className="w-3 h-3" />
          </button>
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Bookmark className="w-5 h-5 text-amber-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">
              Draft Scratch Pad &amp; Statcast Workbench
            </h1>
            <p className="text-xs text-slate-400">
              Priority-ordered shortlist synced with Starred Targets · Compare expected Statcast quality (xwOBA, xBA, xSLG, xERA, Barrel%, Stuff+) side-by-side
            </p>
          </div>
        </div>

        <button
          type="button"
          disabled={filtered.length === 0}
          onClick={handleExportCsv}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-emerald-300 disabled:opacity-40"
        >
          <Download className="w-3.5 h-3.5" />
          Export Statcast Scratch Pad CSV
        </button>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
            Total Tagged
          </div>
          <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
            {scratchPad?.total_tagged || 0}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
            Targets
          </div>
          <div className="text-base font-bold text-amber-300 tabular-nums mt-0.5">
            {scratchPad?.counts_by_tag?.target || 0}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
            Sleepers
          </div>
          <div className="text-base font-bold text-cyan-300 tabular-nums mt-0.5">
            {scratchPad?.counts_by_tag?.sleeper || 0}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
            Avoids
          </div>
          <div className="text-base font-bold text-rose-400 tabular-nums mt-0.5">
            {scratchPad?.counts_by_tag?.avoid || 0}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
            Still Available
          </div>
          <div className="text-base font-bold text-emerald-400 tabular-nums mt-0.5">
            {availableCount} players
          </div>
        </div>
      </div>

      {/* Controls Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-2.5 text-xs">
        <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
          {(["all", "target", "sleeper", "avoid"] as const).map((t) => (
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
              {t}
            </button>
          ))}
        </div>

        <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
          {(
            [
              { id: "all", label: "All" },
              { id: "batter", label: "Batters" },
              { id: "pitcher", label: "Pitchers" },
            ] as const
          ).map((pt) => (
            <button
              key={pt.id}
              type="button"
              onClick={() => setPoolFilter(pt.id)}
              className={`px-2.5 py-1 rounded-md font-semibold transition ${
                poolFilter === pt.id
                  ? "bg-cyan-500/20 text-cyan-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {pt.label}
            </button>
          ))}
        </div>

        <select
          value={posFilter}
          onChange={(e) => setPosFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
        >
          {["ALL", "C", "1B", "2B", "3B", "SS", "MI", "CI", "OF", "SP", "RP"].map((p) => (
            <option key={p} value={p}>
              {p === "ALL" ? "All Positions" : p}
            </option>
          ))}
        </select>

        <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer px-1">
          <input
            type="checkbox"
            checked={hideDrafted}
            onChange={(e) => setHideDrafted(e.target.checked)}
            className="accent-amber-400"
          />
          Hide Drafted
        </label>

        <div className="relative flex-1 min-w-[180px]">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search player, team, notes..."
            className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400"
          />
        </div>

        <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
          <button
            type="button"
            onClick={() => setViewMode("table")}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md font-semibold transition ${
              viewMode === "table" ? "bg-amber-500/20 text-amber-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Table2 className="w-3.5 h-3.5" />
            Statcast Tables
          </button>
          <button
            type="button"
            onClick={() => setViewMode("cards")}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md font-semibold transition ${
              viewMode === "cards" ? "bg-amber-500/20 text-amber-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <LayoutGrid className="w-3.5 h-3.5" />
            Queue Cards
          </button>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-12 text-center space-y-2">
          <div className="text-base font-semibold text-slate-200">
            Your Draft Scratch Pad is empty
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Use the ★ Target, S (Sleeper), or A (Avoid) buttons on any player in Player Rater, Projections Lab, Breakout Radar, or Draft Board to save players here with full Statcast comparisons.
          </p>
        </div>
      ) : viewMode === "cards" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {filtered.map((p) => {
            const sc = p.statcast || {};
            const noteVal = noteDrafts[p.player_id] ?? p.notes ?? "";
            const isDrafted = p.draft_status !== "available";
            return (
              <div
                key={p.player_id}
                className={`rounded-xl border p-4 space-y-3 ${
                  p.draft_status === "my_team"
                    ? "bg-emerald-500/10 border-emerald-500/35"
                    : isDrafted
                    ? "bg-slate-950/60 border-slate-800 opacity-60"
                    : "bg-[#0d1424] border-slate-800"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2.5">
                    {renderReorderControls(p.player_id)}
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <button
                          type="button"
                          onClick={() => onSelectPlayer(p.player_id)}
                          className="text-sm font-bold text-slate-100 hover:text-amber-300"
                        >
                          {p.name}
                        </button>
                        <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-amber-300">
                          {p.positions || p.primary_pos}
                        </span>
                        {p.team && <span className="text-xs text-slate-400">{p.team}</span>}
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
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-amber-500/15 text-[9px] font-bold text-amber-300">
                            <AlertTriangle className="w-2.5 h-2.5" /> Likely Gone
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400 tabular-nums mt-0.5 flex flex-wrap gap-3">
                        <span>ADP: {p.adp ? p.adp.toFixed(1) : "—"}</span>
                        {p.estimated_round && <span>~Rd {p.estimated_round}</span>}
                        <span className="text-cyan-300 font-semibold">
                          Z {p.total_z >= 0 ? `+${p.total_z.toFixed(1)}` : p.total_z.toFixed(1)}
                        </span>
                      </div>
                    </div>
                  </div>
                  <TagPillButton
                    tag={p.tag}
                    showLabels
                    onChangeTag={(nt) => void handleChangeTag(p.player_id, nt)}
                  />
                </div>

                {p.player_type === "batter" ? (
                  <div className="grid grid-cols-4 sm:grid-cols-8 gap-1.5 text-[10px] text-center tabular-nums">
                    {[
                      { k: "xBA", v: fmt(sc.xba, 3), d: diffText(sc.xba_diff, 3) },
                      { k: "xSLG", v: fmt(sc.xslg, 3), d: diffText(sc.xslg_diff, 3) },
                      { k: "xwOBA", v: fmt(sc.xwoba, 3), d: diffText(sc.xwoba_diff, 3) },
                      { k: "Barrel%", v: fmt(sc.barrel_pct, 1, "%") },
                      { k: "HardHit%", v: fmt(sc.hard_hit_pct, 1, "%") },
                      { k: "Avg EV", v: fmt(sc.avg_ev, 1) },
                      { k: "SwSp%", v: fmt(sc.sweet_spot_pct, 1, "%") },
                      { k: "Sprint", v: fmt(sc.sprint_speed, 1) },
                    ].map((m) => (
                      <div key={m.k} className="bg-slate-950 border border-slate-800 rounded p-1.5">
                        <div className="text-slate-500">{m.k}</div>
                        <div className="font-bold text-slate-200">{m.v}</div>
                        {m.d}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="grid grid-cols-4 sm:grid-cols-8 gap-1.5 text-[10px] text-center tabular-nums">
                    {[
                      { k: "xERA", v: fmt(sc.xera, 2), d: diffText(sc.xera_diff, 2) },
                      { k: "FIP", v: fmt(sc.fip, 2) },
                      { k: "xFIP", v: fmt(sc.xfip, 2) },
                      { k: "SIERA", v: fmt(sc.siera, 2) },
                      { k: "K-BB%", v: fmt(sc.k_bb_pct, 1, "%") },
                      { k: "Barrel%", v: fmt(sc.barrel_pct, 1, "%") },
                      { k: "CSW%", v: fmt(sc.csw_pct, 1, "%") },
                      { k: "Stuff+", v: fmt(sc.stuff_plus, 0) },
                    ].map((m) => (
                      <div key={m.k} className="bg-slate-950 border border-slate-800 rounded p-1.5">
                        <div className="text-slate-500">{m.k}</div>
                        <div className="font-bold text-slate-200">{m.v}</div>
                        {m.d}
                      </div>
                    ))}
                  </div>
                )}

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
                    placeholder="Add draft notes..."
                    className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-amber-400"
                  />
                  {!isDrafted && (
                    <>
                      <button
                        type="button"
                        onClick={() => void handleDraftPick(p.player_id, "my_team")}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 text-xs font-semibold"
                      >
                        <UserPlus className="w-3.5 h-3.5" /> Mine
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDraftPick(p.player_id, "drafted")}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs"
                      >
                        Taken
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="space-y-5">
          {/* Batters Statcast Table */}
          {batters.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-4 py-2.5 border-b border-slate-800 text-xs font-bold uppercase tracking-wider text-amber-300">
                Batters — Statcast Quality &amp; Draft Queue ({batters.length})
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                      <th className="py-2.5 px-3">Pri</th>
                      <th className="py-2.5 px-2">Player</th>
                      <th className="py-2.5 px-2">Tag</th>
                      <th className="py-2.5 px-2 text-right">ADP (~Rd)</th>
                      <th className="py-2.5 px-2 text-right">Proj HR/SB</th>
                      <th className="py-2.5 px-2 text-right">Z</th>
                      <th className="py-2.5 px-2 text-right">xBA (Δ)</th>
                      <th className="py-2.5 px-2 text-right">xSLG (Δ)</th>
                      <th className="py-2.5 px-2 text-right">xwOBA (Δ)</th>
                      <th className="py-2.5 px-2 text-right">Barrel%</th>
                      <th className="py-2.5 px-2 text-right">HardHit%</th>
                      <th className="py-2.5 px-2 text-right">Avg EV</th>
                      <th className="py-2.5 px-2 text-right">SwSp%</th>
                      <th className="py-2.5 px-2 text-right">Sprint</th>
                      <th className="py-2.5 px-2">Notes</th>
                      <th className="py-2.5 px-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {batters.map((p) => {
                      const sc = p.statcast || {};
                      const noteVal = noteDrafts[p.player_id] ?? p.notes ?? "";
                      const isDrafted = p.draft_status !== "available";
                      return (
                        <tr
                          key={p.player_id}
                          onClick={() => onSelectPlayer(p.player_id)}
                          className={`cursor-pointer hover:bg-slate-800/45 ${
                            isDrafted ? "opacity-55" : ""
                          }`}
                        >
                          <td className="py-2 px-3">{renderReorderControls(p.player_id)}</td>
                          <td className="py-2 px-2">
                            <div className="font-semibold text-slate-100 flex items-center gap-1.5 flex-wrap">
                              <span>{p.name}</span>
                              <RosterBadge
                                compact
                                rosterStatus={p.roster_status}
                                rosterStatusDesc={p.roster_status_desc}
                                derivedRole={p.derived_role}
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
                                <span title="Likely gone before next pick">
                                  <AlertTriangle className="w-3 h-3 text-amber-400" />
                                </span>
                              )}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              {p.team} · {p.positions || p.primary_pos}
                            </div>
                          </td>
                          <td className="py-2 px-2">
                            <TagPillButton
                              tag={p.tag}
                              onChangeTag={(nt) => void handleChangeTag(p.player_id, nt)}
                            />
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300 whitespace-nowrap">
                            {p.adp ? p.adp.toFixed(1) : "—"}
                            {p.estimated_round && (
                              <div className="text-[10px] text-slate-500">Rd {p.estimated_round}</div>
                            )}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-200 whitespace-nowrap">
                            {fmt(p.stats.hr)} / {fmt(p.stats.sb)}
                            <div className="text-[10px] text-slate-400">{fmt(p.stats.avg, 3)}</div>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums font-bold text-cyan-300">
                            {p.total_z >= 0 ? `+${p.total_z.toFixed(1)}` : p.total_z.toFixed(1)}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums">
                            <div className="text-slate-200">{fmt(sc.xba, 3)}</div>
                            <div>{diffText(sc.xba_diff, 3)}</div>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums">
                            <div className="text-slate-200">{fmt(sc.xslg, 3)}</div>
                            <div>{diffText(sc.xslg_diff, 3)}</div>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums">
                            <div className="text-slate-200 font-semibold">{fmt(sc.xwoba, 3)}</div>
                            <div>{diffText(sc.xwoba_diff, 3)}</div>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums font-semibold text-amber-300">
                            {fmt(sc.barrel_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-200">
                            {fmt(sc.hard_hit_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                            {fmt(sc.avg_ev, 1)}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                            {fmt(sc.sweet_spot_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                            {fmt(sc.sprint_speed, 1)}
                          </td>
                          <td className="py-2 px-2 min-w-[150px]" onClick={(e) => e.stopPropagation()}>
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
                              placeholder="Note..."
                              className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-amber-400"
                            />
                          </td>
                          <td className="py-2 px-3 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                            <div className="inline-flex items-center gap-1">
                              {!isDrafted && (
                                <button
                                  type="button"
                                  onClick={() => void handleDraftPick(p.player_id, "my_team")}
                                  className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 text-[10px] font-semibold"
                                >
                                  Mine
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void handleChangeTag(p.player_id, "")}
                                className="p-1 rounded text-slate-500 hover:text-rose-400"
                                title="Remove from Scratch Pad"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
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

          {/* Pitchers Statcast Table */}
          {pitchers.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-4 py-2.5 border-b border-slate-800 text-xs font-bold uppercase tracking-wider text-cyan-300">
                Pitchers — Statcast Stuff, Command &amp; Draft Queue ({pitchers.length})
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                      <th className="py-2.5 px-3">Pri</th>
                      <th className="py-2.5 px-2">Player</th>
                      <th className="py-2.5 px-2">Tag</th>
                      <th className="py-2.5 px-2 text-right">ADP (~Rd)</th>
                      <th className="py-2.5 px-2 text-right">Proj IP / SO</th>
                      <th className="py-2.5 px-2 text-right">Z</th>
                      <th className="py-2.5 px-2 text-right">xERA (Δ)</th>
                      <th className="py-2.5 px-2 text-right">FIP</th>
                      <th className="py-2.5 px-2 text-right">xFIP</th>
                      <th className="py-2.5 px-2 text-right">SIERA</th>
                      <th className="py-2.5 px-2 text-right">K-BB%</th>
                      <th className="py-2.5 px-2 text-right">Barrel%</th>
                      <th className="py-2.5 px-2 text-right">HardHit%</th>
                      <th className="py-2.5 px-2 text-right">CSW%</th>
                      <th className="py-2.5 px-2 text-right">Stuff+</th>
                      <th className="py-2.5 px-2">Notes</th>
                      <th className="py-2.5 px-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {pitchers.map((p) => {
                      const sc = p.statcast || {};
                      const noteVal = noteDrafts[p.player_id] ?? p.notes ?? "";
                      const isDrafted = p.draft_status !== "available";
                      return (
                        <tr
                          key={p.player_id}
                          onClick={() => onSelectPlayer(p.player_id)}
                          className={`cursor-pointer hover:bg-slate-800/45 ${
                            isDrafted ? "opacity-55" : ""
                          }`}
                        >
                          <td className="py-2 px-3">{renderReorderControls(p.player_id)}</td>
                          <td className="py-2 px-2">
                            <div className="font-semibold text-slate-100 flex items-center gap-1.5 flex-wrap">
                              <span>{p.name}</span>
                              <RosterBadge
                                compact
                                rosterStatus={p.roster_status}
                                rosterStatusDesc={p.roster_status_desc}
                                derivedRole={p.derived_role}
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
                                <span title="Likely gone before next pick">
                                  <AlertTriangle className="w-3 h-3 text-amber-400" />
                                </span>
                              )}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              {p.team} · {p.positions || p.primary_pos}
                            </div>
                          </td>
                          <td className="py-2 px-2">
                            <TagPillButton
                              tag={p.tag}
                              onChangeTag={(nt) => void handleChangeTag(p.player_id, nt)}
                            />
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300 whitespace-nowrap">
                            {p.adp ? p.adp.toFixed(1) : "—"}
                            {p.estimated_round && (
                              <div className="text-[10px] text-slate-500">Rd {p.estimated_round}</div>
                            )}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-200 whitespace-nowrap">
                            {fmt(p.stats.ip, 0)} / {fmt(p.stats.k)}
                            <div className="text-[10px] text-slate-400">ERA {fmt(p.stats.era, 2)}</div>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums font-bold text-cyan-300">
                            {p.total_z >= 0 ? `+${p.total_z.toFixed(1)}` : p.total_z.toFixed(1)}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums">
                            <div className="text-slate-200 font-semibold">{fmt(sc.xera, 2)}</div>
                            <div>{diffText(sc.xera_diff, 2)}</div>
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-200">{fmt(sc.fip, 2)}</td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-200">{fmt(sc.xfip, 2)}</td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">{fmt(sc.siera, 2)}</td>
                          <td className="py-2 px-2 text-right tabular-nums font-semibold text-cyan-300">
                            {fmt(sc.k_bb_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-200">
                            {fmt(sc.barrel_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                            {fmt(sc.hard_hit_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                            {fmt(sc.csw_pct, 1, "%")}
                          </td>
                          <td className="py-2 px-2 text-right tabular-nums font-semibold text-amber-300">
                            {fmt(sc.stuff_plus, 0)}
                          </td>
                          <td className="py-2 px-2 min-w-[150px]" onClick={(e) => e.stopPropagation()}>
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
                              placeholder="Note..."
                              className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-amber-400"
                            />
                          </td>
                          <td className="py-2 px-3 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                            <div className="inline-flex items-center gap-1">
                              {!isDrafted && (
                                <button
                                  type="button"
                                  onClick={() => void handleDraftPick(p.player_id, "my_team")}
                                  className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 text-[10px] font-semibold"
                                >
                                  Mine
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void handleChangeTag(p.player_id, "")}
                                className="p-1 rounded text-slate-500 hover:text-rose-400"
                                title="Remove from Scratch Pad"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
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
      )}
    </div>
  );
};
