import React, { useState } from "react";
import { Briefcase, Layers, Plus, X } from "lucide-react";
import type { DraftSummary } from "../types";

interface Props {
  drafts: DraftSummary[];
  activeDraftId?: number;
  onSelectDraft: (draftId: number) => void;
  onCreateDraft: (payload: {
    name: string;
    draft_slot: number;
    entry_fee?: number | null;
    notes?: string;
  }) => Promise<void>;
  onOpenPortfolio: () => void;
  isPortfolioActive: boolean;
}

export const DraftSwitcherBar: React.FC<Props> = ({
  drafts,
  activeDraftId,
  onSelectDraft,
  onCreateDraft,
  onOpenPortfolio,
  isPortfolioActive,
}) => {
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [slot, setSlot] = useState(8);
  const [entryFee, setEntryFee] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const activeDraft = drafts.find((d) => d.id === activeDraftId) ?? drafts[0];
  const activeCount = drafts.filter((d) => d.status === "active").length;

  const handleOpenCreate = () => {
    setName(`NFBC DC #${drafts.length + 1}`);
    setSlot(activeDraft?.draft_slot ?? 8);
    setEntryFee("");
    setNotes("");
    setModalOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const feeNum = entryFee.trim() !== "" ? Number(entryFee) : null;
      await onCreateDraft({
        name: name.trim() || `NFBC DC #${drafts.length + 1}`,
        draft_slot: Math.max(1, Math.min(activeDraft?.num_teams ?? 15, Number(slot) || 8)),
        entry_fee: feeNum !== null && Number.isFinite(feeNum) ? feeNum : null,
        notes: notes.trim(),
      });
      setModalOpen(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="mb-4 px-3.5 py-2 rounded-xl bg-[#0d1424]/90 border border-slate-800 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-300">
            <Layers className="w-3.5 h-3.5" />
            <span>Active DC Draft</span>
          </div>

          <select
            value={activeDraft?.id ?? ""}
            onChange={(e) => {
              const id = Number(e.target.value);
              if (id > 0) onSelectDraft(id);
            }}
            className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs font-semibold text-slate-100 focus:outline-none focus:border-amber-400"
          >
            {drafts.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} · Slot #{d.draft_slot} · Rd {d.current_round} ({d.my_team_count}/{d.draft_rounds})
                {d.status !== "active" ? ` [${d.status}]` : ""}
              </option>
            ))}
          </select>

          {activeDraft && (
            <div className="hidden sm:flex items-center gap-1.5 text-[11px] tabular-nums">
              <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300">
                Slot <strong className="text-amber-300">#{activeDraft.draft_slot}</strong>
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300">
                Pick <strong className="text-cyan-300">#{activeDraft.current_pick}</strong> (Rd{" "}
                {activeDraft.current_round})
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300">
                Roster{" "}
                <strong className="text-emerald-300">
                  {activeDraft.my_team_count}/{activeDraft.draft_rounds}
                </strong>
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-400">
                {activeCount} active / {drafts.length} total
              </span>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleOpenCreate}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-xs font-semibold"
          >
            <Plus className="w-3.5 h-3.5" />
            New DC Team
          </button>
          <button
            type="button"
            onClick={onOpenPortfolio}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold ${
              isPortfolioActive
                ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
            }`}
          >
            <Briefcase className="w-3.5 h-3.5 text-cyan-400" />
            DC Portfolio ({drafts.length})
          </button>
        </div>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <form
            onSubmit={handleSubmit}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-slate-100">Create New NFBC DC Draft</h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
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
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g., NFBC DC #2 – Feb $150"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                    KDS Draft Slot (1–{activeDraft?.num_teams ?? 15})
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={activeDraft?.num_teams ?? 15}
                    value={slot}
                    onChange={(e) => setSlot(Number(e.target.value))}
                    className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Entry Fee ($) (optional)
                  </label>
                  <input
                    type="number"
                    min={0}
                    step="1"
                    value={entryFee}
                    onChange={(e) => setEntryFee(e.target.value)}
                    placeholder="150"
                    className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                  Notes (optional)
                </label>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Slow 4hr clock, KDS preference notes..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold disabled:opacity-50"
              >
                {saving ? "Creating..." : "Create Draft"}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
};
