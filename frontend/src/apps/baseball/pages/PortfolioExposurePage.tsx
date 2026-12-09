import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Briefcase,
  Check,
  Download,
  ExternalLink,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { baseballApi } from "../api";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type { PortfolioDraftCard, PortfolioExposureResponse } from "../types";

interface Props {
  source: string;
  dataVersion: number;
  activeDraftId?: number;
  onSelectDraftAndOpen: (draftId: number) => void;
  onSelectPlayer: (playerId: number) => void;
  onDataChanged: () => void;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
  onCreateDraft: (payload: {
    name: string;
    draft_slot: number;
    entry_fee?: number | null;
    notes?: string;
  }) => Promise<void>;
}

const THRESHOLD_STORAGE_KEY = "baseball_exposure_threshold";
const POS_FILTERS = ["ALL", "C", "1B", "2B", "3B", "SS", "OF", "MI", "CI", "SP", "RP"];

function statusBadgeCls(status: string): string {
  if (status === "completed") return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
  if (status === "archived") return "bg-slate-800 border-slate-700 text-slate-400";
  return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
}

export const PortfolioExposurePage: React.FC<Props> = ({
  source,
  dataVersion,
  activeDraftId,
  onSelectDraftAndOpen,
  onSelectPlayer,
  onDataChanged,
  onQuickTag,
  onCreateDraft,
}) => {
  const [data, setData] = useState<PortfolioExposureResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [includeArchived, setIncludeArchived] = useState(false);
  const [thresholdPct, setThresholdPct] = useState<number>(() => {
    const saved = localStorage.getItem(THRESHOLD_STORAGE_KEY);
    const n = saved ? Number(saved) : 40;
    return Number.isFinite(n) && n >= 10 && n <= 100 ? n : 40;
  });

  // Filters for exposure table
  const [search, setSearch] = useState("");
  const [poolFilter, setPoolFilter] = useState<"all" | "batter" | "pitcher">("all");
  const [posFilter, setPosFilter] = useState("ALL");
  const [tagFilter, setTagFilter] = useState<"all" | "target" | "sleeper" | "avoid">("all");
  const [overExposedOnly, setOverExposedOnly] = useState(false);

  // Inline edit draft card state
  const [editingDraftId, setEditingDraftId] = useState<number | null>(null);
  const [editName, setEditName] = useState("");
  const [editSlot, setEditSlot] = useState(8);
  const [editStatus, setEditStatus] = useState("active");
  const [editFee, setEditFee] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // New team quick modal
  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newSlot, setNewSlot] = useState(8);
  const [newFee, setNewFee] = useState("");
  const [newNotes, setNewNotes] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    baseballApi
      .getPortfolioExposure(source, includeArchived)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load DC portfolio");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [source, includeArchived, dataVersion]);

  const handleThresholdChange = (val: number) => {
    const clamped = Math.max(10, Math.min(100, val));
    setThresholdPct(clamped);
    localStorage.setItem(THRESHOLD_STORAGE_KEY, String(clamped));
  };

  const startEditDraft = (card: PortfolioDraftCard) => {
    setEditingDraftId(card.draft_id);
    setEditName(card.name);
    setEditSlot(card.draft_slot);
    setEditStatus(card.status);
    setEditFee(card.entry_fee !== null && card.entry_fee !== undefined ? String(card.entry_fee) : "");
    setEditNotes(card.notes || "");
  };

  const handleSaveEdit = async (draftId: number) => {
    setSavingEdit(true);
    setError(null);
    try {
      const feeNum = editFee.trim() !== "" ? Number(editFee) : null;
      await baseballApi.updateDraft(draftId, {
        name: editName.trim() || undefined,
        draft_slot: editSlot,
        status: editStatus,
        entry_fee: feeNum !== null && Number.isFinite(feeNum) ? feeNum : null,
        notes: editNotes,
      });
      setEditingDraftId(null);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update draft");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDeleteDraft = async (card: PortfolioDraftCard) => {
    if (!window.confirm(`Delete "${card.name}" and all its logged picks? (Global Scratch Pad tags are preserved.)`)) {
      return;
    }
    setError(null);
    try {
      await baseballApi.deleteDraft(card.draft_id);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete draft");
    }
  };

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      const feeNum = newFee.trim() !== "" ? Number(newFee) : null;
      await onCreateDraft({
        name: newName.trim() || `NFBC DC #${(data?.total_drafts ?? 0) + 1}`,
        draft_slot: Math.max(1, Math.min(15, Number(newSlot) || 8)),
        entry_fee: feeNum !== null && Number.isFinite(feeNum) ? feeNum : null,
        notes: newNotes.trim(),
      });
      setCreateOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create draft");
    } finally {
      setCreating(false);
    }
  };

  const overExposedCount = useMemo(() => {
    if (!data || data.total_drafts < 2) return 0;
    return data.exposures.filter((p) => p.exposure_pct >= thresholdPct).length;
  }, [data, thresholdPct]);

  const filteredExposures = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    return data.exposures.filter((p) => {
      if (poolFilter !== "all" && p.player_type !== poolFilter) return false;
      if (tagFilter !== "all" && p.tag !== tagFilter) return false;
      if (overExposedOnly && p.exposure_pct < thresholdPct) return false;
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
          p.positions.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [data, search, poolFilter, posFilter, tagFilter, overExposedOnly, thresholdPct]);

  const exportCsv = () => {
    const headers = [
      "Player",
      "Team",
      "Pos",
      "Owned",
      "TotalDrafts",
      "ExposurePct",
      "AvgPick",
      "MinPick",
      "MaxPick",
      "ADP",
      "AvgVsADP",
      "Dollars",
      "Teams",
    ];
    const rows = filteredExposures.map((p) => [
      `"${p.name.replace(/"/g, '""')}"`,
      p.team,
      `"${p.positions || p.primary_pos}"`,
      p.owned_count,
      p.total_drafts,
      p.exposure_pct,
      p.avg_pick ?? "",
      p.min_pick ?? "",
      p.max_pick ?? "",
      p.adp ?? "",
      p.avg_pick_vs_adp ?? "",
      p.dollars.toFixed(1),
      `"${p.draft_entries.map((e) => `${e.draft_name}${e.drafted_pick ? ` (#${e.drafted_pick})` : ""}`).join("; ")}"`,
    ]);
    const csv = [headers.join(","), ...rows.map((r) => r.join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "nfbc_dc_portfolio_exposure.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && !data) {
    return <div className="py-14 text-center text-sm text-slate-400">Loading DC Portfolio...</div>;
  }

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Briefcase className="w-5 h-5 text-cyan-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">NFBC Draft Champions Portfolio</h1>
            <p className="text-xs text-slate-400">
              Manage multiple 50-round DC squads side-by-side and track cross-team player exposure &amp; average draft cost
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0d1424] border border-slate-800 text-slate-300">
            <span className="text-[11px] text-slate-400">Alert ≥</span>
            <input
              type="number"
              min={10}
              max={100}
              step={5}
              value={thresholdPct}
              onChange={(e) => handleThresholdChange(Number(e.target.value))}
              className="w-12 bg-slate-950 border border-slate-700 rounded px-1.5 py-0.5 text-center font-bold text-amber-300"
            />
            <span className="text-[11px] text-slate-400">%</span>
          </label>

          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0d1424] border border-slate-800 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
              className="rounded border-slate-700"
            />
            <span>Include Archived</span>
          </label>

          <button
            type="button"
            onClick={exportCsv}
            disabled={filteredExposures.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold disabled:opacity-40"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </button>

          <button
            type="button"
            onClick={() => {
              setNewName(`NFBC DC #${(data?.total_drafts ?? 0) + 1}`);
              setNewSlot(8);
              setNewFee("");
              setNewNotes("");
              setCreateOpen(true);
            }}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold"
          >
            <Plus className="w-3.5 h-3.5" />
            New DC Team
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* KPI Strip */}
      {data && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
            <div className="text-[10px] uppercase text-slate-400">DC Teams Tracked</div>
            <div className="text-lg font-bold text-slate-100 tabular-nums mt-0.5">
              {data.total_drafts}{" "}
              <span className="text-xs font-normal text-slate-400">
                ({data.active_drafts} active · {data.completed_drafts} done)
              </span>
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
            <div className="text-[10px] uppercase text-slate-400">Total Picks Rostered</div>
            <div className="text-lg font-bold text-emerald-300 tabular-nums mt-0.5">
              {data.total_picks_made}
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
            <div className="text-[10px] uppercase text-slate-400">Unique Players Owned</div>
            <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">
              {data.unique_players_owned}
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
            <div className="text-[10px] uppercase text-slate-400">Over-Exposed (≥{thresholdPct}%)</div>
            <div className="text-lg font-bold text-amber-300 tabular-nums mt-0.5">
              {overExposedCount}
              {data.total_drafts < 2 && (
                <span className="text-[11px] font-normal text-slate-500 ml-1.5">
                  (needs 2+ drafts)
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      {/* My DC Teams Grid */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
            My Draft Champions Teams ({data?.drafts.length ?? 0})
          </h2>
          <span className="text-[11px] text-slate-500">
            Click &ldquo;Open Draft Room&rdquo; to switch the active war room &amp; rater
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {data?.drafts.map((card) => {
            const isActive = card.draft_id === activeDraftId;
            const isEditing = editingDraftId === card.draft_id;
            const depthWarnings = card.depth_checks.filter((dc) => dc.status !== "ok");

            return (
              <div
                key={card.draft_id}
                className={`bg-[#0d1424] border rounded-xl p-4 space-y-3 ${
                  isActive ? "border-amber-500/50 ring-1 ring-amber-500/20" : "border-slate-800"
                }`}
              >
                {isEditing ? (
                  <div className="space-y-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-amber-300">Edit Draft Metadata</span>
                      <button
                        type="button"
                        onClick={() => setEditingDraftId(null)}
                        className="p-1 rounded hover:bg-slate-800 text-slate-400"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <input
                        type="text"
                        value={editName}
                        onChange={(e) => setEditName(e.target.value)}
                        className="sm:col-span-2 px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                        placeholder="Draft name"
                      />
                      <select
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value)}
                        className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                      >
                        <option value="active">active</option>
                        <option value="completed">completed</option>
                        <option value="archived">archived</option>
                      </select>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <label className="block">
                        <span className="text-[10px] text-slate-400">Slot</span>
                        <input
                          type="number"
                          min={1}
                          max={15}
                          value={editSlot}
                          onChange={(e) => setEditSlot(Number(e.target.value))}
                          className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[10px] text-slate-400">Entry Fee ($)</span>
                        <input
                          type="number"
                          min={0}
                          value={editFee}
                          onChange={(e) => setEditFee(e.target.value)}
                          className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[10px] text-slate-400">Notes</span>
                        <input
                          type="text"
                          value={editNotes}
                          onChange={(e) => setEditNotes(e.target.value)}
                          className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                        />
                      </label>
                    </div>
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => void handleSaveEdit(card.draft_id)}
                        disabled={savingEdit}
                        className="inline-flex items-center gap-1 px-3 py-1 rounded bg-emerald-500 text-slate-950 font-bold"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Save
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-sm font-bold text-slate-100">{card.name}</h3>
                          <span
                            className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${statusBadgeCls(
                              card.status
                            )}`}
                          >
                            {card.status}
                          </span>
                          {isActive && (
                            <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-bold">
                              ACTIVE IN WORKSPACE
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5 flex flex-wrap gap-x-2">
                          <span>Slot #{card.draft_slot}</span>
                          <span>·</span>
                          <span>
                            Pick #{card.current_pick}/{card.total_picks} (Rd {card.current_round})
                          </span>
                          {card.entry_fee !== null && card.entry_fee !== undefined && (
                            <>
                              <span>·</span>
                              <span className="text-emerald-300">${card.entry_fee}</span>
                            </>
                          )}
                          {card.notes && (
                            <>
                              <span>·</span>
                              <span className="italic text-slate-500">{card.notes}</span>
                            </>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => startEditDraft(card)}
                          title="Edit draft name, slot, status, or fee"
                          className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteDraft(card)}
                          disabled={(data?.drafts.length ?? 0) <= 1}
                          title={
                            (data?.drafts.length ?? 0) <= 1
                              ? "Cannot delete the last remaining draft"
                              : "Delete this draft"
                          }
                          className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-700 text-slate-400 hover:text-rose-300 disabled:opacity-35"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onSelectDraftAndOpen(card.draft_id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-xs font-semibold"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          Open Draft Room
                        </button>
                      </div>
                    </div>

                    {/* Roster & IP summary row */}
                    <div className="grid grid-cols-4 gap-2 text-[11px] bg-slate-950/70 border border-slate-800/80 rounded-lg p-2 tabular-nums">
                      <div>
                        <div className="text-[10px] text-slate-500">Roster</div>
                        <div className="font-bold text-slate-200">
                          {card.filled_spots}/{card.draft_rounds}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500">Active / Bench</div>
                        <div className="font-bold text-cyan-300">
                          {card.active_filled}/{card.active_capacity} · {card.bench_filled}/{card.bench_capacity}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500">Bat / Pit</div>
                        <div className="font-bold text-slate-200">
                          {card.hitter_count}H / {card.pitcher_count}P
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500">Active IP</div>
                        <div
                          className={`font-bold ${
                            card.min_ip > 0 && card.active_ip < card.min_ip
                              ? "text-amber-300"
                              : "text-emerald-300"
                          }`}
                        >
                          {card.active_ip.toFixed(0)} / {card.min_ip}
                        </div>
                      </div>
                    </div>

                    {/* Compact 10-cat Active-23 progress */}
                    <div className="grid grid-cols-5 gap-1.5">
                      {card.category_standings.map((c) => {
                        const pct = Math.min(100, Math.max(0, c.pct_of_target));
                        return (
                          <div
                            key={`${card.draft_id}-${c.category}`}
                            className="bg-slate-950/60 border border-slate-800/70 rounded px-1.5 py-1 text-[10px]"
                          >
                            <div className="flex items-center justify-between tabular-nums">
                              <span className="font-bold text-slate-400">{c.category}</span>
                              <span className="text-slate-200 font-semibold">{c.team_value}</span>
                            </div>
                            <div className="h-1 rounded-full bg-slate-900 mt-1 overflow-hidden">
                              <div
                                className={`h-full rounded-full ${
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

                    {/* Depth alerts */}
                    {depthWarnings.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 text-[10px]">
                        {depthWarnings.map((dc) => (
                          <span
                            key={dc.label}
                            title={dc.note}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border ${
                              dc.status === "warn"
                                ? "bg-amber-500/10 border-amber-500/35 text-amber-300"
                                : "bg-slate-900 border-slate-700 text-slate-400"
                            }`}
                          >
                            <AlertTriangle className="w-3 h-3" />
                            {dc.label}: {dc.current} (goal {dc.target_min}–{dc.target_max})
                          </span>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Cross-Team Player Exposure Workbench */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2.5">
          <div>
            <h2 className="text-sm font-bold text-slate-100">
              Cross-Team Player Exposure ({filteredExposures.length})
            </h2>
            <p className="text-[11px] text-slate-400">
              Players highlighted when ownership meets or exceeds {thresholdPct}% across your non-archived drafts
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search player or team..."
                className="pl-7 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 w-44 focus:outline-none focus:border-cyan-400"
              />
            </div>

            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              {(["all", "batter", "pitcher"] as const).map((pt) => (
                <button
                  key={pt}
                  type="button"
                  onClick={() => setPoolFilter(pt)}
                  className={`px-2 py-1 rounded text-[11px] font-semibold capitalize ${
                    poolFilter === pt ? "bg-slate-800 text-slate-100" : "text-slate-400"
                  }`}
                >
                  {pt === "all" ? "All" : pt === "batter" ? "Hitters" : "Pitchers"}
                </button>
              ))}
            </div>

            <select
              value={posFilter}
              onChange={(e) => setPosFilter(e.target.value)}
              className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 text-xs"
            >
              {POS_FILTERS.map((pos) => (
                <option key={pos} value={pos}>
                  {pos === "ALL" ? "All Pos" : pos}
                </option>
              ))}
            </select>

            <select
              value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value as typeof tagFilter)}
              className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 text-xs"
            >
              <option value="all">All Tags</option>
              <option value="target">Targets</option>
              <option value="sleeper">Sleepers</option>
              <option value="avoid">Avoids</option>
            </select>

            <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={overExposedOnly}
                onChange={(e) => setOverExposedOnly(e.target.checked)}
                className="rounded border-slate-700"
              />
              <span>≥{thresholdPct}% Only</span>
            </label>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-400 bg-slate-950/50">
                <th className="py-2 px-3">Player</th>
                <th className="py-2 px-2">Pos</th>
                <th className="py-2 px-3">Exposure</th>
                <th className="py-2 px-2 text-right">Avg Pick</th>
                <th className="py-2 px-2 text-right">ADP</th>
                <th className="py-2 px-2 text-right">Avg vs ADP</th>
                <th className="py-2 px-2 text-right">Val $</th>
                <th className="py-2 px-3">Owned In Teams</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredExposures.map((p) => {
                const over = p.total_drafts >= 2 && p.exposure_pct >= thresholdPct;
                return (
                  <tr
                    key={p.player_id}
                    onClick={() => onSelectPlayer(p.player_id)}
                    className={`cursor-pointer hover:bg-slate-800/40 ${
                      over ? "bg-rose-500/[0.04]" : ""
                    }`}
                  >
                    <td className="py-2 px-3">
                      <div className="flex items-center gap-2">
                        <TagPillButton
                          tag={p.tag}
                          onChangeTag={(nextTag) => void onQuickTag?.(p.player_id, nextTag)}
                        />
                        <div>
                          <div className="font-semibold text-slate-100">{p.name}</div>
                          <div className="text-[10px] text-slate-500">
                            {p.team} · Rank #{p.overall_rank || "—"}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="py-2 px-2 text-slate-300">{p.positions || p.primary_pos}</td>
                    <td className="py-2 px-3 min-w-[140px]">
                      <div className="flex items-center justify-between gap-2 tabular-nums">
                        <span
                          className={`font-bold ${
                            over ? "text-rose-300" : "text-cyan-300"
                          }`}
                        >
                          {p.owned_count}/{p.total_drafts} ({p.exposure_pct.toFixed(0)}%)
                        </span>
                        {over && (
                          <span title={`Exceeds ${thresholdPct}% exposure cap`}>
                            <AlertTriangle className="w-3.5 h-3.5 text-rose-400" />
                          </span>
                        )}
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-900 mt-1 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            over ? "bg-rose-500" : "bg-cyan-400"
                          }`}
                          style={{ width: `${Math.min(100, p.exposure_pct)}%` }}
                        />
                      </div>
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums text-slate-200">
                      {p.avg_pick !== null && p.avg_pick !== undefined ? (
                        <div>
                          <div className="font-semibold">#{p.avg_pick.toFixed(1)}</div>
                          {p.min_pick !== p.max_pick && (
                            <div className="text-[10px] text-slate-500">
                              {p.min_pick}–{p.max_pick}
                            </div>
                          )}
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums text-slate-400">
                      {p.adp ? p.adp.toFixed(1) : "—"}
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums">
                      {p.avg_pick_vs_adp !== null && p.avg_pick_vs_adp !== undefined ? (
                        <span
                          className={`font-bold ${
                            p.avg_pick_vs_adp >= 0 ? "text-emerald-400" : "text-amber-300"
                          }`}
                        >
                          {p.avg_pick_vs_adp > 0 ? `+${p.avg_pick_vs_adp.toFixed(1)}` : p.avg_pick_vs_adp.toFixed(1)}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums font-semibold text-amber-300">
                      ${p.dollars.toFixed(1)}
                    </td>
                    <td className="py-2 px-3">
                      <div className="flex flex-wrap gap-1">
                        {p.draft_entries.map((entry) => (
                          <button
                            key={`${p.player_id}-${entry.draft_id}`}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectDraftAndOpen(entry.draft_id);
                            }}
                            className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[10px] text-slate-200 tabular-nums"
                          >
                            {entry.draft_name}
                            {entry.drafted_round ? ` · Rd ${entry.drafted_round}` : ""}
                            {entry.drafted_pick ? ` (#${entry.drafted_pick})` : ""}
                          </button>
                        ))}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {filteredExposures.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-500">
                    No rostered players match your filter yet. Draft players onto your teams in any DC Draft Room to track cross-team exposure here.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create Draft Modal */}
      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <form
            onSubmit={handleQuickCreate}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-slate-100">Create New NFBC DC Draft</h2>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="p-1 rounded-lg hover:bg-slate-800 text-slate-400"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                  Team / Draft Name
                </label>
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                  required
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                    KDS Draft Slot (1–15)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={15}
                    value={newSlot}
                    onChange={(e) => setNewSlot(Number(e.target.value))}
                    className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Entry Fee ($)
                  </label>
                  <input
                    type="number"
                    min={0}
                    value={newFee}
                    onChange={(e) => setNewFee(e.target.value)}
                    placeholder="150"
                    className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                  Notes
                </label>
                <input
                  type="text"
                  value={newNotes}
                  onChange={(e) => setNewNotes(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-xs font-semibold text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={creating}
                className="px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
              >
                {creating ? "Creating..." : "Create Draft"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
