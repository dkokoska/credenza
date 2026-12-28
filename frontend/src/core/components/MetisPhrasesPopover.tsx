import React, { useMemo, useState } from "react";
import { Pencil, Plus, Send, Trash2, X, Zap } from "lucide-react";
import { TASK_APP_TAGS } from "../metis/shortcuts";
import type { MetisController } from "../metis/useMetisController";
import type { MetisPhrase } from "../metis/types";

interface Props {
  open: boolean;
  onClose: () => void;
  controller: MetisController;
  onSelectPhrase: (prompt: string) => void;
  activeApp?: string;
}

export const MetisPhrasesPopover: React.FC<Props> = ({
  open,
  onClose,
  controller,
  onSelectPhrase,
  activeApp = "",
}) => {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [label, setLabel] = useState("");
  const [prompt, setPrompt] = useState("");
  const [scope, setScope] = useState("all");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const normalizedApp = useMemo(() => {
    const raw = activeApp.trim().toLowerCase();
    return raw === "stocks" ? "alpha" : raw === "sitroom" ? "briefcase" : raw;
  }, [activeApp]);

  const sortedPhrases = useMemo(() => {
    const isAlphaOnly = import.meta.env.VITE_ALPHA_STANDALONE === "true";
    const isBriefcaseOnly = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
    const visible = controller.phrases.filter((p) => {
      const sc = (p.app_scope || "all").toLowerCase();
      if (isBriefcaseOnly) return sc === "all" || sc === "briefcase" || !sc;
      if (isAlphaOnly) return sc === "all" || sc === "alpha" || !sc;
      return true;
    });
    return [...visible].sort((a, b) => {
      const aMatch = normalizedApp && a.app_scope === normalizedApp ? 0 : a.app_scope === "all" ? 1 : 2;
      const bMatch = normalizedApp && b.app_scope === normalizedApp ? 0 : b.app_scope === "all" ? 1 : 2;
      if (aMatch !== bMatch) return aMatch - bMatch;
      return a.sort_order - b.sort_order || a.id - b.id;
    });
  }, [controller.phrases, normalizedApp]);

  if (!open) return null;

  const startCreate = () => {
    setEditingId(null);
    setLabel("");
    setPrompt("");
    setScope(normalizedApp || "all");
    setErr(null);
    setShowAdd(true);
  };

  const startEdit = (p: MetisPhrase) => {
    setShowAdd(true);
    setEditingId(p.id);
    setLabel(p.label);
    setPrompt(p.prompt);
    setScope(p.app_scope || "all");
    setErr(null);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!label.trim() || !prompt.trim() || busy) return;
    setBusy(true);
    setErr(null);
    try {
      if (editingId !== null) {
        await controller.updatePhrase(editingId, {
          label: label.trim(),
          prompt,
          app_scope: scope,
        });
      } else {
        await controller.createPhrase({
          label: label.trim(),
          prompt,
          app_scope: scope,
        });
      }
      setShowAdd(false);
      setEditingId(null);
      setLabel("");
      setPrompt("");
    } catch (exc) {
      setErr(exc instanceof Error ? exc.message : "Failed to save phrase");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="absolute bottom-full left-0 mb-2 z-30 w-[min(90vw,390px)] rounded-xl border border-slate-700 bg-[#0d1424] shadow-2xl p-3 space-y-2.5">
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-1.5">
        <div className="flex items-center gap-1.5 text-xs font-bold text-amber-200">
          <Zap className="w-3.5 h-3.5 text-amber-400" />
          Saved Canned Phrases ({sortedPhrases.length})
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={startCreate}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border border-cyan-500/40 bg-cyan-500/15 text-cyan-200 text-[10.5px] font-semibold hover:bg-cyan-500/25"
          >
            <Plus className="w-3 h-3" />
            New
          </button>
          <button
            type="button"
            onClick={onClose}
            className="p-0.5 text-slate-400 hover:text-slate-100"
            title="Close phrases"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {showAdd && (
        <form onSubmit={handleSave} className="rounded-lg border border-slate-800 bg-slate-950/75 p-2 space-y-1.5">
          <div className="grid grid-cols-3 gap-1.5">
            <input
              type="text"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="Button label"
              className="col-span-2 px-2 py-1 rounded border border-slate-700 bg-slate-900 text-[11px] text-slate-100 focus:outline-none"
            />
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value)}
              className="px-1.5 py-1 rounded border border-slate-700 bg-slate-900 text-[11px] text-slate-200"
            >
              <option value="all">All Apps</option>
              {TASK_APP_TAGS.filter((t) => t.id).map((t) => (
                <option key={t.id} value={t.id}>
                  #{t.label}
                </option>
              ))}
            </select>
          </div>
          <input
            type="text"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Prompt text (end with space to prefill instead of auto-sending)"
            className="w-full px-2 py-1 rounded border border-slate-700 bg-slate-900 text-[11px] text-slate-100 focus:outline-none"
          />
          {err && <div className="text-[10.5px] text-rose-400">{err}</div>}
          <div className="flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => {
                setShowAdd(false);
                setEditingId(null);
              }}
              className="px-2 py-0.5 rounded border border-slate-700 text-[10.5px] text-slate-400 hover:text-slate-200"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy || !label.trim() || !prompt.trim()}
              className="px-2.5 py-0.5 rounded bg-violet-500 text-slate-950 font-bold text-[10.5px] disabled:opacity-45"
            >
              {editingId !== null ? "Save" : "Add Phrase"}
            </button>
          </div>
        </form>
      )}

      <div className="max-h-56 overflow-y-auto space-y-1 pr-0.5">
        {sortedPhrases.map((p) => {
          const isPrefill = /\s$/.test(p.prompt);
          return (
            <div
              key={p.id}
              className="flex items-center justify-between gap-2 rounded-lg border border-slate-800/90 bg-slate-950/60 px-2.5 py-1.5 hover:border-slate-700 transition"
            >
              <button
                type="button"
                onClick={() => {
                  onSelectPhrase(p.prompt);
                  onClose();
                }}
                className="min-w-0 flex-1 text-left group"
                title={isPrefill ? "Insert into composer" : "Send immediately"}
              >
                <div className="flex items-center gap-1.5">
                  <span className="text-[11.5px] font-semibold text-slate-100 group-hover:text-cyan-200 truncate">
                    {p.label}
                  </span>
                  {p.app_scope !== "all" && (
                    <span className="px-1 py-0 rounded bg-slate-900 border border-slate-700 text-[9.5px] text-slate-400 shrink-0">
                      #{p.app_scope}
                    </span>
                  )}
                </div>
                <div className="text-[10.5px] text-slate-400 truncate">{p.prompt}</div>
              </button>
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    onSelectPhrase(p.prompt);
                    onClose();
                  }}
                  title={isPrefill ? "Insert" : "Send"}
                  className="p-1 text-cyan-400 hover:text-cyan-200"
                >
                  <Send className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => startEdit(p)}
                  title="Edit phrase"
                  className="p-1 text-slate-500 hover:text-slate-200"
                >
                  <Pencil className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => void controller.deletePhrase(p.id)}
                  title="Delete phrase"
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
