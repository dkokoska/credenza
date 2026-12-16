import React from "react";
import { Check, Copy, Cpu, RefreshCw, Sparkles, StickyNote, Trash2 } from "lucide-react";
import type { LocalLlmProbeResponse, SystemSettingsResponse } from "../types";
import type { DeskTheme } from "./deskThemes";

import {
  BellRing as TaskBellIcon,
  Check as TaskCheckIcon,
  Clock as TaskClockIcon,
  ListTodo as TaskListIcon,
  Plus as TaskPlusIcon,
  Trash2 as TaskTrashIcon,
} from "lucide-react";
import type { MetisTask } from "../metis/types";

export interface DeskTasksContextValue {
  tasks: MetisTask[];
  openTaskCount: number;
  onCreateTask: (payload: { title: string; due_at?: string | null; source?: string }) => Promise<unknown>;
  onToggleTask: (task: MetisTask) => Promise<unknown>;
  onSnoozeTask: (taskId: number, presetOrDue?: string) => Promise<unknown>;
  onDeleteTask: (taskId: number) => Promise<unknown>;
}

export const DeskTasksContext = React.createContext<DeskTasksContextValue | null>(null);

interface DeskNotesAndAiCardProps {
  theme: DeskTheme;
  localProbe: LocalLlmProbeResponse | null;
  sysSettings: SystemSettingsResponse | null;
  scratchpad: string;
  copiedNote: boolean;
  padUpdatedByMetis?: boolean;
  onRefreshAiStatus: () => void;
  onChangeScratchpad: (val: string) => void;
  onCopyScratchpad: () => void;
  onClearScratchpad: () => void;
}

export const DeskNotesAndAiCard: React.FC<DeskNotesAndAiCardProps> = ({
  theme,
  localProbe,
  sysSettings,
  scratchpad,
  copiedNote,
  padUpdatedByMetis = false,
  onRefreshAiStatus,
  onChangeScratchpad,
  onCopyScratchpad,
  onClearScratchpad,
}) => {
  return (
    <section
      className={`lg:col-span-3 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-4 flex flex-col gap-3 min-h-0`}
    >
      <div className="flex items-center justify-between gap-2">
        <div className={`inline-flex items-center gap-2 text-base font-bold uppercase tracking-wider ${theme.posText}`}>
          <Cpu className="w-5 h-5" /> AI Stack &amp; Desk Pad
        </div>
        <button
          type="button"
          onClick={onRefreshAiStatus}
          className={`text-sm ${theme.textMuted} hover:opacity-100 inline-flex items-center gap-1`}
          title="Re-check local & cloud models"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Check
        </button>
      </div>

      <div className="grid grid-cols-2 gap-2 text-sm">
        <div className={`rounded-lg ${theme.subCardBg} border ${theme.borderCls} px-3 py-2 min-w-0`}>
          <div className="flex items-center gap-1.5">
            <span
              className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                localProbe?.reachable
                  ? "bg-emerald-400 shadow-[0_0_6px_rgba(52,211,153,0.8)]"
                  : sysSettings?.local_llm_enabled
                  ? "bg-rose-400"
                  : "bg-slate-500"
              }`}
            />
            <span className={`text-xs uppercase font-bold ${theme.textMuted}`}>Local LLM</span>
          </div>
          <div className={`truncate text-base font-semibold mt-0.5 ${theme.textPrimary}`}>
            {localProbe?.reachable
              ? (localProbe.loaded_model || localProbe.selected_model || "Online").replace(/^[^/]+\//, "")
              : sysSettings?.local_llm_enabled
              ? "Offline"
              : "Disabled"}
          </div>
        </div>

        <div className={`rounded-lg ${theme.subCardBg} border ${theme.borderCls} px-3 py-2 min-w-0`}>
          <div className="flex items-center gap-1.5">
            <span
              className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                sysSettings?.gemini_api_key_configured ? "bg-cyan-400" : "bg-slate-500"
              }`}
            />
            <Sparkles className={`w-3.5 h-3.5 shrink-0 ${theme.accentText}`} />
            <span className={`text-xs uppercase font-bold ${theme.textMuted}`}>Cloud</span>
          </div>
          <div className={`truncate text-base font-semibold mt-0.5 ${theme.textPrimary}`}>
            {sysSettings?.gemini_api_key_configured
              ? sysSettings.gemini_model || "Gemini Configured"
              : "No Key"}
          </div>
        </div>
      </div>

      <DeskPadOrTasksSection
        theme={theme}
        scratchpad={scratchpad}
        copiedNote={copiedNote}
        padUpdatedByMetis={padUpdatedByMetis}
        onChangeScratchpad={onChangeScratchpad}
        onCopyScratchpad={onCopyScratchpad}
        onClearScratchpad={onClearScratchpad}
      />
    </section>
  );
};

function fmtDockDue(dueAt: string | null): string {
  if (!dueAt) return "";
  try {
    const d = new Date(dueAt);
    if (Number.isNaN(d.getTime())) return String(dueAt);
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return String(dueAt);
  }
}

interface DeskPadOrTasksSectionProps {
  theme: DeskTheme;
  scratchpad: string;
  copiedNote: boolean;
  padUpdatedByMetis?: boolean;
  onChangeScratchpad: (val: string) => void;
  onCopyScratchpad: () => void;
  onClearScratchpad: () => void;
}

function DeskPadOrTasksSection({
  theme,
  scratchpad,
  copiedNote,
  padUpdatedByMetis,
  onChangeScratchpad,
  onCopyScratchpad,
  onClearScratchpad,
}: DeskPadOrTasksSectionProps) {
  const tasksCtx = React.useContext(DeskTasksContext);
  const [paneMode, setPaneMode] = React.useState<"pad" | "tasks">("pad");
  const [titleInput, setTitleInput] = React.useState("");
  const [dueInput, setDueInput] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  const openTasks = React.useMemo(
    () => (tasksCtx?.tasks || []).filter((t) => t.status === "open"),
    [tasksCtx?.tasks]
  );
  const doneTasks = React.useMemo(
    () => (tasksCtx?.tasks || []).filter((t) => t.status === "done").slice(0, 4),
    [tasksCtx?.tasks]
  );

  const handleAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tasksCtx || busy) return;
    const raw = titleInput.trim();
    if (!raw) return;
    setBusy(true);
    try {
      const cleaned = raw
        .replace(/^(?:new\s+reminder|reminder|new\s+to-?do|to-?do|new\s+task|task)\s*(?::|-+|—)\s*/i, "")
        .replace(/^["'\u201c]+|["'\u201d]+$/g, "")
        .trim();
      await tasksCtx.onCreateTask({
        title: cleaned || raw,
        due_at: dueInput.trim() || null,
        source: "companion",
      });
      setTitleInput("");
      setDueInput("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-1.5">
      <div className="flex items-center justify-between text-base gap-2 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          {tasksCtx ? (
            <div className="inline-flex items-center rounded-lg border border-slate-700/70 bg-slate-950/50 p-0.5 text-sm">
              <button
                type="button"
                onClick={() => setPaneMode("pad")}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold transition ${
                  paneMode === "pad" ? "bg-amber-500/20 text-amber-200" : `${theme.textMuted} hover:text-white`
                }`}
              >
                <StickyNote className="w-3.5 h-3.5 text-amber-400 shrink-0" /> Pad
              </button>
              <button
                type="button"
                onClick={() => setPaneMode("tasks")}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold transition ${
                  paneMode === "tasks" ? "bg-cyan-500/20 text-cyan-200" : `${theme.textMuted} hover:text-white`
                }`}
              >
                <TaskListIcon className="w-3.5 h-3.5 text-cyan-400 shrink-0" /> Tasks ({tasksCtx.openTaskCount})
              </button>
            </div>
          ) : (
            <span className={`inline-flex items-center gap-1.5 font-semibold truncate ${theme.textMuted}`}>
              <StickyNote className="w-4 h-4 text-amber-400 shrink-0" /> Scratchpad (auto-saved)
            </span>
          )}
          {paneMode === "pad" && padUpdatedByMetis && (
            <span className="px-2 py-0.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 text-emerald-300 text-xs font-semibold shrink-0 animate-pulse">
              Updated by Metis
            </span>
          )}
        </div>

        {paneMode === "pad" ? (
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onCopyScratchpad}
              className={`${theme.accentText} hover:underline inline-flex items-center gap-1`}
            >
              {copiedNote ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
              {copiedNote ? "Copied" : "Copy"}
            </button>
            {scratchpad && (
              <button
                type="button"
                onClick={onClearScratchpad}
                className={`${theme.textMuted} hover:text-rose-400 inline-flex items-center gap-1`}
              >
                <Trash2 className="w-4 h-4" /> Clear
              </button>
            )}
          </div>
        ) : (
          <span className={`text-xs ${theme.textMuted}`}>Synced with Metis</span>
        )}
      </div>

      {paneMode === "pad" || !tasksCtx ? (
        <textarea
          value={scratchpad}
          onChange={(e) => onChangeScratchpad(e.target.value)}
          placeholder="Quick phone numbers, watch tickers, quest coordinates, meeting notes..."
          className={`flex-1 min-h-[78px] w-full resize-none rounded-xl border p-3 text-xl focus:outline-none select-text ${theme.inputBg}`}
        />
      ) : (
        <div className="flex-1 min-h-0 flex flex-col gap-2">
          <form onSubmit={handleAddTask} className="flex items-center gap-1.5">
            <input
              type="text"
              value={titleInput}
              onChange={(e) => setTitleInput(e.target.value)}
              placeholder="New reminder or to-do..."
              className={`flex-1 min-w-0 px-2.5 py-1.5 rounded-lg border text-sm select-text ${theme.inputBg}`}
            />
            <input
              type="text"
              value={dueInput}
              onChange={(e) => setDueInput(e.target.value)}
              placeholder="Due (2h, 5pm)"
              className={`w-28 px-2 py-1.5 rounded-lg border text-sm select-text ${theme.inputBg}`}
            />
            <button
              type="submit"
              disabled={busy || !titleInput.trim()}
              title="Add task"
              className={`px-2.5 py-1.5 rounded-lg border font-semibold text-sm disabled:opacity-45 ${theme.badgeCls}`}
            >
              <TaskPlusIcon className="w-4 h-4" />
            </button>
          </form>

          <div className="flex-1 min-h-0 overflow-y-auto space-y-1.5 pr-0.5">
            {openTasks.length === 0 && doneTasks.length === 0 ? (
              <div className={`text-sm py-3 text-center ${theme.textMuted}`}>
                No reminders or to-dos yet.
              </div>
            ) : (
              <>
                {openTasks.map((t) => (
                  <div
                    key={t.id}
                    className="flex items-start justify-between gap-2 rounded-lg border border-slate-700/70 bg-slate-950/45 px-2.5 py-1.5"
                  >
                    <button
                      type="button"
                      onClick={() => void tasksCtx.onToggleTask(t)}
                      className="mt-0.5 w-4 h-4 rounded border border-slate-500 hover:border-cyan-400 flex items-center justify-center shrink-0 text-transparent hover:text-cyan-300"
                      title="Mark complete"
                    >
                      <TaskCheckIcon className="w-3 h-3" />
                    </button>
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-medium text-slate-100 break-words leading-snug">{t.title}</div>
                      {t.due_at && (
                        <div
                          className={`inline-flex items-center gap-1 mt-0.5 text-[11px] ${
                            t.is_overdue ? "text-rose-300 font-semibold" : "text-cyan-300"
                          }`}
                        >
                          {t.is_overdue ? <TaskBellIcon className="w-3 h-3" /> : <TaskClockIcon className="w-3 h-3" />}
                          {t.is_overdue ? `Overdue · ${fmtDockDue(t.due_at)}` : fmtDockDue(t.due_at)}
                        </div>
                      )}
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => void tasksCtx.onSnoozeTask(t.id, "1h")}
                        title="Snooze 1h"
                        className="px-1.5 py-0.5 rounded border border-slate-700 text-[10.5px] text-slate-300 hover:text-amber-200"
                      >
                        1h
                      </button>
                      <button
                        type="button"
                        onClick={() => void tasksCtx.onDeleteTask(t.id)}
                        title="Delete"
                        className="p-0.5 text-slate-500 hover:text-rose-400"
                      >
                        <TaskTrashIcon className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
                {doneTasks.map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-slate-800/60 bg-slate-950/25 px-2.5 py-1 opacity-70"
                  >
                    <button
                      type="button"
                      onClick={() => void tasksCtx.onToggleTask(t)}
                      className="w-4 h-4 rounded border border-emerald-500/70 bg-emerald-500/20 text-emerald-300 flex items-center justify-center shrink-0"
                      title="Reopen"
                    >
                      <TaskCheckIcon className="w-3 h-3" />
                    </button>
                    <span className="flex-1 min-w-0 truncate text-xs line-through text-slate-400">{t.title}</span>
                    <button
                      type="button"
                      onClick={() => void tasksCtx.onDeleteTask(t.id)}
                      title="Delete"
                      className="p-0.5 text-slate-500 hover:text-rose-400"
                    >
                      <TaskTrashIcon className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
