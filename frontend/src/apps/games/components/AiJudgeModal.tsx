import React, { useState } from "react";
import { Award, Loader2, Plus, Scale, Trash2, X } from "lucide-react";
import { gamesApi } from "../api";
import type { AiJudgeEntry, AiJudgeResponse } from "../types";

interface Props {
  open: boolean;
  defaultPlayerName?: string;
  onClose: () => void;
}

export const AiJudgeModal: React.FC<Props> = ({ open, defaultPlayerName, onClose }) => {
  const [prompt, setPrompt] = useState("Best absurd excuse for showing up an hour late");
  const [entries, setEntries] = useState<AiJudgeEntry[]>([
    { player: defaultPlayerName?.trim() || "Player 1", answer: "" },
    { player: "Player 2", answer: "" },
  ]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<AiJudgeResponse | null>(null);

  if (!open) return null;

  const updateEntry = (idx: number, field: "player" | "answer", value: string) => {
    setEntries((prev) => prev.map((e, i) => (i === idx ? { ...e, [field]: value } : e)));
  };

  const addPlayer = () => {
    setEntries((prev) => [...prev, { player: `Player ${prev.length + 1}`, answer: "" }]);
  };

  const removePlayer = (idx: number) => {
    if (entries.length <= 2) return;
    setEntries((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleJudge = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setVerdict(null);
    const nonEmpty = entries.filter((item) => item.answer.trim());
    if (nonEmpty.length < 2) {
      setError("Enter at least 2 player answers to judge.");
      return;
    }
    setBusy(true);
    try {
      const res = await gamesApi.judgeRound({
        prompt: prompt.trim(),
        entries: nonEmpty.map((item, idx) => ({
          player: item.player.trim() || `Player ${idx + 1}`,
          answer: item.answer.trim(),
        })),
      });
      setVerdict(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local AI Judge failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-lg rounded-2xl bg-[#0d1424] border border-slate-700 p-5 space-y-4 max-h-[90vh] overflow-y-auto shadow-2xl">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Scale className="w-4 h-4 text-emerald-400" />
            <h2 className="text-sm font-bold text-slate-100">
              Local AI Couch Judge (Party Tiebreaker)
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-slate-400">
          Settling Scattergories, Balderdash, or creative couch prompts? Let your currently loaded
          local model score each answer (0–10) and crown a round winner.
        </p>

        <form onSubmit={handleJudge} className="space-y-3">
          <div>
            <label className="block text-[11px] font-semibold text-slate-300 mb-1">
              Category / Prompt
            </label>
            <input
              type="text"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="e.g., Weirdest item to bring to a deserted island"
              className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold text-slate-300">Player Answers</span>
              <button
                type="button"
                onClick={addPlayer}
                className="inline-flex items-center gap-1 text-[11px] text-emerald-300 hover:text-emerald-200 font-semibold"
              >
                <Plus className="w-3 h-3" /> Add Player
              </button>
            </div>
            {entries.map((entry, idx) => (
              <div key={idx} className="flex items-center gap-2">
                <input
                  type="text"
                  value={entry.player}
                  onChange={(e) => updateEntry(idx, "player", e.target.value)}
                  placeholder={`Player ${idx + 1}`}
                  className="w-28 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
                />
                <input
                  type="text"
                  value={entry.answer}
                  onChange={(e) => updateEntry(idx, "answer", e.target.value)}
                  placeholder="Type answer..."
                  className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
                />
                {entries.length > 2 && (
                  <button
                    type="button"
                    onClick={() => removePlayer(idx)}
                    className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400"
                    title="Remove player"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>

          {error && (
            <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/40 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-300"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
            >
              {busy ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" /> Judging...
                </>
              ) : (
                <>
                  <Scale className="w-3.5 h-3.5" /> Judge Round (Local)
                </>
              )}
            </button>
          </div>
        </form>

        {verdict && (
          <div className="rounded-xl bg-slate-950/90 border border-emerald-500/35 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-bold text-emerald-300">
                <Award className="w-4 h-4 text-amber-300" />
                <span>Winner: {verdict.winner}</span>
              </div>
              <span className="text-[10px] font-mono text-slate-400">{verdict.model_used}</span>
            </div>
            <p className="text-xs text-slate-200">{verdict.summary}</p>
            <div className="space-y-1.5">
              {verdict.scores.map((s) => (
                <div
                  key={s.player}
                  className="flex items-start justify-between gap-2 rounded-lg bg-slate-900/90 px-2.5 py-1.5 text-xs border border-slate-800"
                >
                  <div>
                    <span className="font-semibold text-slate-100">{s.player}:</span>{" "}
                    <span className="text-slate-300">{s.commentary}</span>
                  </div>
                  <span className="font-mono font-bold text-emerald-300 shrink-0">
                    {s.score}/10
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
