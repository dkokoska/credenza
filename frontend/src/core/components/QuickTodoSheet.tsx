import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, Calendar, Check, ListTodo, Plus, X } from "lucide-react";
import { metisApi } from "../metis/api";

type DuePreset = "none" | "today" | "tomorrow" | "next_week";

function computeDueIso(preset: DuePreset): string | null {
  if (preset === "none") return null;
  const d = new Date();
  if (preset === "today") {
    d.setHours(18, 0, 0, 0);
    if (d.getTime() < Date.now() + 15 * 60_000) {
      d.setTime(Date.now() + 60 * 60_000);
    }
    return d.toISOString();
  }
  if (preset === "tomorrow") {
    d.setDate(d.getDate() + 1);
    d.setHours(9, 0, 0, 0);
    return d.toISOString();
  }
  d.setDate(d.getDate() + 7);
  d.setHours(9, 0, 0, 0);
  return d.toISOString();
}

export function openQuickTodoSheet(): void {
  window.dispatchEvent(new CustomEvent("credenza:open-quick-todo"));
}

interface Props {
  onNavigateHash: (hash: string) => void;
}

export const QuickTodoSheet: React.FC<Props> = ({ onNavigateHash }) => {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [duePreset, setDuePreset] = useState<DuePreset>("none");
  const [priority, setPriority] = useState<1 | 2 | 3>(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedTitle, setSavedTitle] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onOpen = () => {
      setError(null);
      setSavedTitle(null);
      setOpen(true);
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setOpen(false);
    };
    window.addEventListener("credenza:open-quick-todo", onOpen);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("credenza:open-quick-todo", onOpen);
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => inputRef.current?.focus(), 60);
    return () => clearTimeout(t);
  }, [open]);

  if (!open) return null;

  const broadcastChanged = () => {
    window.dispatchEvent(new CustomEvent("credenza:tasks-changed"));
    if (typeof BroadcastChannel !== "undefined") {
      try {
        const ch = new BroadcastChannel("credenza-companion");
        ch.postMessage({ type: "tasks_changed" });
        ch.close();
      } catch {
        // ignore
      }
    }
  };

  const handleSubmit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    const clean = title.trim();
    if (!clean || busy) return;
    setBusy(true);
    setError(null);
    try {
      await metisApi.createTask({
        title: clean,
        priority,
        due_at: computeDueIso(duePreset),
        source: "quick_todo",
      });
      broadcastChanged();
      setSavedTitle(clean);
      setTitle("");
      setDuePreset("none");
      setPriority(2);
      setTimeout(() => {
        setSavedTitle(null);
        setOpen(false);
      }, 650);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save to-do");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[80] flex items-end sm:items-center justify-center bg-black/65 backdrop-blur-sm"
      onClick={() => setOpen(false)}
      role="dialog"
      aria-modal="true"
      aria-label="Quick add to-do"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{ paddingBottom: "calc(env(safe-area-inset-bottom) + 1rem)" }}
        className="w-full sm:max-w-md rounded-t-2xl sm:rounded-2xl border border-slate-700/90 bg-[#0d1424] shadow-2xl p-4 space-y-3"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-300">
            <ListTodo className="w-4 h-4" />
            <span>Quick To-Do</span>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            aria-label="Close quick to-do"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3">
          <input
            ref={inputRef}
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="What needs to get done?"
            disabled={busy}
            className="w-full rounded-xl bg-slate-950 border border-slate-700 focus:border-emerald-400/70 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500 outline-none"
          />

          {/* 1-tap Due Date Chips */}
          <div className="space-y-1.5">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1">
              <Calendar className="w-3 h-3 text-cyan-400" />
              Due
            </div>
            <div className="grid grid-cols-4 gap-1.5 text-[11px]">
              {(
                [
                  { id: "none", label: "No Due" },
                  { id: "today", label: "Today" },
                  { id: "tomorrow", label: "Tomorrow" },
                  { id: "next_week", label: "Next Wk" },
                ] as const
              ).map((chip) => (
                <button
                  key={chip.id}
                  type="button"
                  onClick={() => setDuePreset(chip.id)}
                  className={`py-1.5 rounded-lg border font-semibold transition touch-manipulation ${
                    duePreset === chip.id
                      ? "bg-cyan-500/20 border-cyan-400/60 text-cyan-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {chip.label}
                </button>
              ))}
            </div>
          </div>

          {/* Priority Pills */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-[11px]">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mr-1">
                Priority
              </span>
              {(
                [
                  { id: 1, label: "High", cls: "bg-rose-500/20 border-rose-400/60 text-rose-200" },
                  { id: 2, label: "Normal", cls: "bg-amber-500/20 border-amber-400/50 text-amber-200" },
                  { id: 3, label: "Low", cls: "bg-slate-700/60 border-slate-500 text-slate-200" },
                ] as const
              ).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => setPriority(p.id)}
                  className={`px-2.5 py-1 rounded-lg border font-semibold transition touch-manipulation ${
                    priority === p.id
                      ? p.cls
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {error && <div className="text-xs text-rose-300">{error}</div>}
          {savedTitle && (
            <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
              <Check className="w-3.5 h-3.5" />
              Added: {savedTitle}
            </div>
          )}

          <div className="flex items-center justify-between gap-2 pt-1">
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onNavigateHash("#/metis?tab=tasks");
              }}
              className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:text-cyan-200"
            >
              <span>View all tasks</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>

            <button
              type="submit"
              disabled={busy || !title.trim()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-gradient-to-r from-emerald-500 to-cyan-500 hover:from-emerald-400 hover:to-cyan-400 text-slate-950 text-xs font-bold disabled:opacity-40 transition touch-manipulation"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>{busy ? "Saving..." : "Add To-Do"}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
