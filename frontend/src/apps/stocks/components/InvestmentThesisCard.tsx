import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, ClipboardList, Edit3, Plus, Sparkles } from "lucide-react";
import { api } from "../api";
import type { InvestmentThesisResponse } from "../types";
import { fmtPrice } from "../utils/format";

interface Props {
  symbol: string;
}

function statusBadgeCls(status: string, isSkeleton: boolean): string {
  if (isSkeleton) return "bg-slate-800 border-slate-700 text-slate-400";
  if (status === "broken") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  if (status === "watch") return "bg-amber-500/15 border-amber-500/40 text-amber-200";
  return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
}

export const InvestmentThesisCard: React.FC<Props> = ({ symbol }) => {
  const [thesis, setThesis] = useState<InvestmentThesisResponse | null>(null);
  const [editing, setEditing] = useState(false);
  const [cpOpen, setCpOpen] = useState(false);
  const [summaryInput, setSummaryInput] = useState("");
  const [assumptionsInput, setAssumptionsInput] = useState("");
  const [invalInput, setInvalInput] = useState("");
  const [cpHorizon, setCpHorizon] = useState("1M");
  const [cpVerdict, setCpVerdict] = useState("Intact");
  const [cpNotes, setCpNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.getSymbolThesis(symbol);
      setThesis(res);
      setSummaryInput(res.thesis_summary || "");
      setAssumptionsInput((res.assumptions || []).join("\n"));
      setInvalInput(res.invalidation_rule || "");
      if (res.next_due_checkpoint && ["1M", "3M", "6M"].includes(res.next_due_checkpoint)) {
        setCpHorizon(res.next_due_checkpoint);
      }
    } catch {
      // non-fatal
    }
  }, [symbol]);

  useEffect(() => {
    setEditing(false);
    setCpOpen(false);
    setError(null);
    void load();
  }, [symbol, load]);

  const handleSave = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.saveSymbolThesis(symbol, {
        thesis_summary: summaryInput.trim(),
        assumptions: assumptionsInput
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        invalidation_rule: invalInput.trim(),
        status: thesis?.status || "active",
      });
      setThesis(res);
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save thesis");
    } finally {
      setBusy(false);
    }
  };

  const handleSeedFromMemo = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.seedThesisFromMemo(symbol);
      setThesis(res);
      setSummaryInput(res.thesis_summary || "");
      setAssumptionsInput((res.assumptions || []).join("\n"));
      setInvalInput(res.invalidation_rule || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "No cached AI memo yet");
    } finally {
      setBusy(false);
    }
  };

  const handleLogCheckpoint = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.addThesisCheckpoint(symbol, {
        horizon: cpHorizon,
        verdict: cpVerdict,
        notes: cpNotes.trim(),
      });
      setThesis(res);
      setCpNotes("");
      setCpOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to log checkpoint");
    } finally {
      setBusy(false);
    }
  };

  if (!thesis) return null;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <ClipboardList className="w-4 h-4 text-emerald-400 shrink-0" />
          <span className="font-bold uppercase tracking-wider text-slate-200">
            Living Investment Thesis · {symbol}
          </span>
          <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold capitalize ${statusBadgeCls(thesis.status, thesis.is_skeleton)}`}>
            {thesis.is_skeleton ? "Skeleton Draft" : thesis.status}
          </span>
          {thesis.review_due && thesis.next_due_checkpoint && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-200 text-[10px] font-bold">
              <AlertCircle className="w-3 h-3" />
              {thesis.next_due_checkpoint} Review Due
            </span>
          )}
          {thesis.entry_price != null && (
            <span className="text-[11px] text-slate-400 tabular-nums">
              Entry {fmtPrice(thesis.entry_price)}
              {thesis.return_since_entry_pct != null && (
                <span className={thesis.return_since_entry_pct >= 0 ? "text-emerald-400 ml-1" : "text-rose-400 ml-1"}>
                  ({thesis.return_since_entry_pct >= 0 ? "+" : ""}{thesis.return_since_entry_pct.toFixed(1)}%)
                </span>
              )}
              {" · "}{thesis.days_open}d open
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSeedFromMemo()}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/35 text-cyan-200 text-[11px] font-semibold disabled:opacity-50"
            title="Copy executive summary, bull points & top risk from your cached AI Memo (0 LLM cost)"
          >
            <Sparkles className="w-3 h-3" />
            Seed from AI Memo
          </button>
          <button
            type="button"
            onClick={() => setCpOpen((v) => !v)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-[11px] font-semibold"
          >
            <Plus className="w-3 h-3" />
            Log Review
          </button>
          <button
            type="button"
            onClick={() => setEditing((v) => !v)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px] font-semibold"
          >
            <Edit3 className="w-3 h-3" />
            {editing ? "Cancel" : "Edit"}
          </button>
        </div>
      </div>

      {error && <div className="text-rose-400 text-[11px]">{error}</div>}

      {editing ? (
        <div className="space-y-2.5 bg-slate-950/60 border border-slate-800 rounded-lg p-3">
          <div>
            <label className="text-[10px] uppercase text-slate-400 font-semibold">Core Thesis Summary</label>
            <textarea
              rows={2}
              value={summaryInput}
              onChange={(e) => setSummaryInput(e.target.value)}
              placeholder="Why do we own this business?"
              className="w-full mt-1 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
          </div>
          <div>
            <label className="text-[10px] uppercase text-slate-400 font-semibold">Key Assumptions (1 per line)</label>
            <textarea
              rows={3}
              value={assumptionsInput}
              onChange={(e) => setAssumptionsInput(e.target.value)}
              placeholder="Revenue compounds >15% annually&#10;Gross margins hold above 60%"
              className="w-full mt-1 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
          </div>
          <div>
            <label className="text-[10px] uppercase text-slate-400 font-semibold">Invalidation Trigger</label>
            <input
              type="text"
              value={invalInput}
              onChange={(e) => setInvalInput(e.target.value)}
              placeholder="What breaks the thesis and forces an exit?"
              className="w-full mt-1 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSave()}
              className="px-3 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
            >
              Save Thesis
            </button>
          </div>
        </div>
      ) : thesis.is_skeleton ? (
        <div className="text-slate-400 text-[11px] bg-slate-950/50 border border-dashed border-slate-800 rounded-lg p-3">
          Skeleton thesis auto-created for {symbol}. Click <strong>Seed from AI Memo</strong> or <strong>Edit</strong> to record your core assumptions and invalidation trigger.
        </div>
      ) : (
        <div className="space-y-2">
          {thesis.thesis_summary && <p className="text-slate-200 leading-relaxed">{thesis.thesis_summary}</p>}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {thesis.assumptions.length > 0 && (
              <div className="rounded-lg bg-slate-950/60 border border-slate-800 p-2.5 space-y-1">
                <div className="text-[10px] font-bold uppercase text-emerald-400">Core Assumptions</div>
                <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-slate-300">
                  {thesis.assumptions.map((a, i) => <li key={i}>{a}</li>)}
                </ul>
              </div>
            )}
            {thesis.invalidation_rule && (
              <div className="rounded-lg bg-slate-950/60 border border-slate-800 p-2.5 space-y-1">
                <div className="text-[10px] font-bold uppercase text-rose-400">Invalidation Rule</div>
                <p className="text-[11px] text-slate-300">{thesis.invalidation_rule}</p>
              </div>
            )}
          </div>
        </div>
      )}

      {cpOpen && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-950/80 border border-slate-700 p-2.5">
          <select value={cpHorizon} onChange={(e) => setCpHorizon(e.target.value)} className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200">
            <option value="1M">1M</option>
            <option value="3M">3M</option>
            <option value="6M">6M</option>
            <option value="Ad-hoc">Ad-hoc</option>
          </select>
          <select value={cpVerdict} onChange={(e) => setCpVerdict(e.target.value)} className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200">
            <option value="Intact">Intact</option>
            <option value="Watch">Watch</option>
            <option value="Broken">Broken</option>
          </select>
          <input
            type="text"
            value={cpNotes}
            onChange={(e) => setCpNotes(e.target.value)}
            placeholder="Checkpoint notes..."
            className="flex-1 min-w-[180px] px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleLogCheckpoint()}
            className="px-3 py-1 rounded bg-emerald-500 text-slate-950 font-bold disabled:opacity-50"
          >
            Save Checkpoint
          </button>
        </div>
      )}

      {thesis.checkpoints.length > 0 && (
        <div className="flex flex-wrap gap-2 pt-1 border-t border-slate-800/70">
          {thesis.checkpoints.map((cp) => (
            <div
              key={cp.id}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/70 border border-slate-800 text-[10.5px]"
              title={cp.notes || undefined}
            >
              <CheckCircle2 className={`w-3 h-3 ${cp.verdict === "Broken" ? "text-rose-400" : cp.verdict === "Watch" ? "text-amber-400" : "text-emerald-400"}`} />
              <span className="font-bold text-slate-200">{cp.horizon}</span>
              <span className="text-slate-400">{cp.review_date}</span>
              <span className="font-semibold text-slate-200">{cp.verdict}</span>
              {cp.return_since_entry_pct != null && (
                <span className={`tabular-nums ${cp.return_since_entry_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  ({cp.return_since_entry_pct >= 0 ? "+" : ""}{cp.return_since_entry_pct.toFixed(1)}%)
                </span>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
