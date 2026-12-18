import React, { useMemo, useState } from "react";
import {
  BellRing,
  Check,
  Clock,
  ListTodo,
  Pencil,
  Plus,
  Repeat,
  Star,
  Trash2,
} from "lucide-react";
import { DUE_PRESET_CHIPS, TASK_APP_TAGS } from "../metis/shortcuts";
import type { MetisController } from "../metis/useMetisController";
import type { MetisTask } from "../metis/types";

interface Props {
  controller: MetisController;
  isStage?: boolean;
  cls: {
    sub: string;
    input: string;
    border: string;
    accentBtn: string;
    textMuted: string;
  };
}

type TaskFilterKey = "today" | "open" | "upcoming" | "backlog" | "done";

function fmtTaskDue(dueAt: string | null | undefined): string {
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

function isDueTodayOrOverdue(task: MetisTask): boolean {
  if (task.status !== "open") return false;
  if (task.is_overdue || task.pinned_today) return true;
  if (!task.due_at) return false;
  const due = new Date(task.due_at);
  if (Number.isNaN(due.getTime())) return false;
  const now = new Date();
  return (
    due.getFullYear() === now.getFullYear() &&
    due.getMonth() === now.getMonth() &&
    due.getDate() === now.getDate()
  );
}

function priorityBadgeCls(prio?: number): string {
  if (prio === 1) return "border-rose-500/50 bg-rose-500/15 text-rose-200";
  if (prio === 3) return "border-slate-700 bg-slate-900/70 text-slate-400";
  return "border-cyan-500/35 bg-cyan-500/10 text-cyan-200";
}

function recurrenceLabel(rec?: string): string {
  if (rec === "daily") return "Daily";
  if (rec === "weekdays") return "Weekdays";
  if (rec === "weekly") return "Weekly";
  return "";
}

export const MetisTasksTab: React.FC<Props> = ({ controller, isStage = false, cls }) => {
  const [taskInput, setTaskInput] = useState("");
  const [taskDueInput, setTaskDueInput] = useState("");
  const [taskPrio, setTaskPrio] = useState<number>(2);
  const [taskTag, setTaskTag] = useState<string>("");
  const [taskRecurrence, setTaskRecurrence] = useState<string>("");
  const [taskPinTop3, setTaskPinTop3] = useState<boolean>(false);
  const [taskBusy, setTaskBusy] = useState(false);
  const [taskError, setTaskError] = useState<string | null>(null);
  const [filterKey, setFilterKey] = useState<TaskFilterKey>("today");
  const [tagFilter, setTagFilter] = useState<string>("");
  const [bulkBusy, setBulkBusy] = useState<"defer" | "clear" | null>(null);

  // Inline task editing
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editDue, setEditDue] = useState("");
  const [editClearDue, setEditClearDue] = useState(false);
  const [editPrio, setEditPrio] = useState<number>(2);
  const [editTag, setEditTag] = useState("");
  const [editRec, setEditRec] = useState("");
  const [editBusy, setEditBusy] = useState(false);

  const openTasks = useMemo(
    () => controller.tasks.filter((t) => t.status === "open"),
    [controller.tasks]
  );

  const pinnedTop3 = useMemo(
    () => openTasks.filter((t) => t.pinned_today).slice(0, 3),
    [openTasks]
  );

  const availableTags = useMemo(() => {
    const s = new Set<string>();
    for (const t of controller.tasks) {
      if (t.app_tag) s.add(t.app_tag);
    }
    return Array.from(s).sort();
  }, [controller.tasks]);

  const counts = useMemo(() => {
    let todayCnt = 0;
    let overdueCnt = 0;
    let upcomingCnt = 0;
    let backlogCnt = 0;
    let doneCnt = 0;
    for (const t of controller.tasks) {
      if (t.status === "done") {
        doneCnt++;
        continue;
      }
      if (t.is_overdue) overdueCnt++;
      if (isDueTodayOrOverdue(t)) todayCnt++;
      if (t.due_at && !isDueTodayOrOverdue(t)) upcomingCnt++;
      if (!t.due_at) backlogCnt++;
    }
    return {
      today: todayCnt,
      overdue: overdueCnt,
      open: openTasks.length,
      upcoming: upcomingCnt,
      backlog: backlogCnt,
      done: doneCnt,
    };
  }, [controller.tasks, openTasks.length]);

  const filteredTasks = useMemo(() => {
    return controller.tasks.filter((t) => {
      if (tagFilter && t.app_tag !== tagFilter) return false;
      if (filterKey === "done") return t.status === "done";
      if (t.status !== "open") return false;
      if (filterKey === "today") return isDueTodayOrOverdue(t);
      if (filterKey === "upcoming") return Boolean(t.due_at) && !isDueTodayOrOverdue(t);
      if (filterKey === "backlog") return !t.due_at;
      return true;
    });
  }, [controller.tasks, filterKey, tagFilter]);

  const handleQuickAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = taskInput.trim();
    if (!raw || taskBusy) return;
    setTaskBusy(true);
    setTaskError(null);
    try {
      const cleanedTitle = raw
        .replace(/^(?:new\s+reminder|reminder|new\s+to-?do|to-?do|new\s+task|task)\s*(?::|-+|—)\s*/i, "")
        .replace(/^["'\u201c]+|["'\u201d]+$/g, "")
        .trim();
      await controller.createTask({
        title: cleanedTitle || raw,
        due_at: taskDueInput.trim() || null,
        priority: taskPrio,
        app_tag: taskTag,
        recurrence: taskRecurrence,
        pinned_today: taskPinTop3,
        source: "user",
      });
      setTaskInput("");
      setTaskDueInput("");
      setTaskPinTop3(false);
      setTaskRecurrence("");
      if (filterKey === "done") setFilterKey("open");
    } catch (exc) {
      setTaskError(exc instanceof Error ? exc.message : "Could not add task");
    } finally {
      setTaskBusy(false);
    }
  };

  const cyclePriority = (t: MetisTask) => {
    const cur = t.priority ?? 2;
    const next = cur === 1 ? 2 : cur === 2 ? 3 : 1;
    void controller.updateTask(t.id, { priority: next });
  };

  const startEditTask = (t: MetisTask) => {
    setEditingId(t.id);
    setEditTitle(t.title);
    setEditNotes(t.notes || "");
    setEditDue(t.due_at ? fmtTaskDue(t.due_at) : "");
    setEditClearDue(false);
    setEditPrio(t.priority ?? 2);
    setEditTag(t.app_tag || "");
    setEditRec(t.recurrence || "");
  };

  const handleSaveEdit = async (e: React.FormEvent, t: MetisTask) => {
    e.preventDefault();
    if (!editTitle.trim() || editBusy) return;
    setEditBusy(true);
    setTaskError(null);
    try {
      const payload: {
        title: string;
        notes: string;
        priority: number;
        app_tag: string;
        recurrence: string;
        due_at?: string | null;
        clear_due_at?: boolean;
      } = {
        title: editTitle.trim(),
        notes: editNotes.trim(),
        priority: editPrio,
        app_tag: editTag,
        recurrence: editRec,
      };
      if (editClearDue) {
        payload.clear_due_at = true;
      } else {
        const origDisp = t.due_at ? fmtTaskDue(t.due_at) : "";
        if (editDue.trim() && editDue.trim() !== origDisp) {
          payload.due_at = editDue.trim();
        }
      }
      await controller.updateTask(t.id, payload);
      setEditingId(null);
    } catch (exc) {
      setTaskError(exc instanceof Error ? exc.message : "Could not update task");
    } finally {
      setEditBusy(false);
    }
  };

  const handleBulkTriage = async (action: "defer_overdue" | "clear_done") => {
    if (bulkBusy) return;
    setBulkBusy(action === "defer_overdue" ? "defer" : "clear");
    setTaskError(null);
    try {
      await controller.bulkTriageTasks(action);
    } catch (exc) {
      setTaskError(exc instanceof Error ? exc.message : "Bulk triage failed");
    } finally {
      setBulkBusy(null);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
      {/* Today's Top 3 Focus Strip */}
      <div className="rounded-xl border border-amber-500/35 bg-gradient-to-br from-amber-500/10 via-slate-950/60 to-cyan-500/10 p-3 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className={`${isStage ? "text-sm" : "text-xs"} font-bold text-amber-200 flex items-center gap-1.5`}>
            <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
            Today&apos;s Top 3 Focus ({pinnedTop3.length}/3)
          </div>
          <span className={`${isStage ? "text-xs" : "text-[10px]"} text-slate-400`}>
            Synced with Companion Deck &amp; Chronicle
          </span>
        </div>
        {pinnedTop3.length === 0 ? (
          <div className={`${isStage ? "text-xs" : "text-[11px]"} text-slate-400`}>
            Star up to 3 open tasks below (or add with <code className="text-amber-300">*</code> in <code className="text-cyan-300">/todo</code>) to lock your top priorities for today.
          </div>
        ) : (
          <div className="space-y-1.5">
            {pinnedTop3.map((t) => (
              <div
                key={`top3-${t.id}`}
                className="flex items-center justify-between gap-2 rounded-lg border border-amber-500/30 bg-slate-950/75 px-2.5 py-1.5"
              >
                <div className="flex items-center gap-2 min-w-0 flex-1">
                  <button
                    type="button"
                    onClick={() => void controller.toggleTaskDone(t)}
                    title="Complete task"
                    className="w-4 h-4 rounded border border-amber-400/70 hover:bg-emerald-500/25 hover:border-emerald-400 flex items-center justify-center shrink-0 text-transparent hover:text-emerald-300 transition"
                  >
                    <Check className="w-3 h-3" />
                  </button>
                  <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold shrink-0 ${priorityBadgeCls(t.priority)}`}>
                    P{t.priority ?? 2}
                  </span>
                  <span className={`${isStage ? "text-sm" : "text-xs"} font-semibold text-slate-100 truncate`}>
                    {t.title}
                  </span>
                  {t.app_tag && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[9.5px] text-slate-300 shrink-0">
                      #{t.app_tag}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {t.due_at && (
                    <span className={`text-[10px] ${t.is_overdue ? "text-rose-300 font-semibold" : "text-amber-200"}`}>
                      {fmtTaskDue(t.due_at)}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => void controller.toggleTaskPin(t)}
                    title="Unpin from Today's Top 3"
                    className="p-0.5 text-amber-400 hover:text-slate-400"
                  >
                    <Star className="w-3.5 h-3.5 fill-amber-400" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Quick-Add Composer with One-Tap Due Chips */}
      <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2.5`}>
        <form onSubmit={handleQuickAdd} className="space-y-2">
          <div className={`flex flex-col sm:flex-row gap-2 ${isStage ? "text-sm" : "text-xs"}`}>
            <input
              type="text"
              value={taskInput}
              onChange={(e) => setTaskInput(e.target.value)}
              placeholder='Quick add reminder or to-do (e.g. "Check NVDA entry assumptions")'
              className={`flex-1 min-w-0 px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
            />
            <input
              type="text"
              value={taskDueInput}
              onChange={(e) => setTaskDueInput(e.target.value)}
              placeholder="Due (optional: 2h, Fri 3pm)"
              className={`sm:w-44 px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
            />
            <button
              type="submit"
              disabled={taskBusy || !taskInput.trim()}
              className={`inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg font-bold disabled:opacity-45 shrink-0 ${cls.accentBtn}`}
            >
              <Plus className="w-3.5 h-3.5" />
              Add
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1">
              {DUE_PRESET_CHIPS.map((chip) => {
                const active = taskDueInput.trim().toLowerCase() === chip.value;
                return (
                  <button
                    key={chip.label}
                    type="button"
                    onClick={() => setTaskDueInput(chip.value)}
                    className={`px-2 py-0.5 rounded-md border text-[10.5px] font-medium transition ${
                      active
                        ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-200"
                        : "border-slate-800 bg-slate-950/70 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                    }`}
                  >
                    {chip.label}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <div className="inline-flex rounded-md border border-slate-800 bg-slate-950/80 p-0.5">
                {[1, 2, 3].map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setTaskPrio(p)}
                    className={`px-1.5 py-0.5 rounded text-[10px] font-bold transition ${
                      taskPrio === p ? priorityBadgeCls(p) : "text-slate-500 hover:text-slate-200"
                    }`}
                    title={`Priority P${p}`}
                  >
                    P{p}
                  </button>
                ))}
              </div>

              <select
                value={taskTag}
                onChange={(e) => setTaskTag(e.target.value)}
                title="App tag"
                className={`px-2 py-0.5 rounded-md border text-[10.5px] ${cls.input}`}
              >
                {TASK_APP_TAGS.map((tag) => (
                  <option key={tag.id || "general"} value={tag.id}>
                    {tag.id ? `#${tag.label}` : "No App Tag"}
                  </option>
                ))}
              </select>

              <select
                value={taskRecurrence}
                onChange={(e) => setTaskRecurrence(e.target.value)}
                title="Recurrence schedule"
                className={`px-2 py-0.5 rounded-md border text-[10.5px] ${cls.input}`}
              >
                <option value="">Once</option>
                <option value="daily">Daily</option>
                <option value="weekdays">Weekdays</option>
                <option value="weekly">Weekly</option>
              </select>

              <button
                type="button"
                onClick={() => setTaskPinTop3((v) => !v)}
                title="Pin to Today's Top 3"
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[10.5px] font-semibold transition ${
                  taskPinTop3
                    ? "border-amber-400/60 bg-amber-500/20 text-amber-200"
                    : "border-slate-800 bg-slate-950/70 text-slate-400 hover:text-amber-200"
                }`}
              >
                <Star className={`w-3 h-3 ${taskPinTop3 ? "fill-amber-400 text-amber-400" : ""}`} />
                Top 3
              </button>
            </div>
          </div>
        </form>
        {taskError && (
          <div className={`${isStage ? "text-xs" : "text-[11px]"} text-rose-400`}>{taskError}</div>
        )}
      </div>

      {/* Filter Pills + Task List */}
      <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2.5`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1 rounded-lg border border-slate-800 bg-slate-950/65 p-0.5">
            {(
              [
                { key: "today", label: `Today (${counts.today})` },
                { key: "open", label: `All Open (${counts.open})` },
                { key: "upcoming", label: `Upcoming (${counts.upcoming})` },
                { key: "backlog", label: `Backlog (${counts.backlog})` },
                { key: "done", label: `Done (${counts.done})` },
              ] as const
            ).map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => setFilterKey(f.key)}
                className={`px-2 py-0.5 rounded ${isStage ? "text-xs" : "text-[10.5px]"} font-semibold transition ${
                  filterKey === f.key
                    ? f.key === "done"
                      ? "bg-emerald-500/20 text-emerald-200"
                      : "bg-cyan-500/20 text-cyan-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {counts.overdue > 0 && (
              <button
                type="button"
                disabled={bulkBusy !== null}
                onClick={() => void handleBulkTriage("defer_overdue")}
                title="Move all overdue open tasks to tomorrow 9am"
                className="px-2 py-0.5 rounded-md border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 text-[10.5px] font-semibold text-amber-200 disabled:opacity-50"
              >
                {bulkBusy === "defer" ? "Deferring..." : `Defer ${counts.overdue} Overdue → Tmrw`}
              </button>
            )}
            {counts.done > 0 && (
              <button
                type="button"
                disabled={bulkBusy !== null}
                onClick={() => void handleBulkTriage("clear_done")}
                title="Delete all completed tasks"
                className="px-2 py-0.5 rounded-md border border-slate-700 bg-slate-900 hover:border-rose-500/40 hover:text-rose-200 text-[10.5px] font-semibold text-slate-300 disabled:opacity-50"
              >
                {bulkBusy === "clear" ? "Clearing..." : `Clear Done (${counts.done})`}
              </button>
            )}
            {availableTags.length > 0 && (
              <select
                value={tagFilter}
                onChange={(e) => setTagFilter(e.target.value)}
                className={`px-2 py-0.5 rounded-md border text-[10.5px] ${cls.input}`}
                title="Filter by app tag"
              >
                <option value="">All Tags</option>
                {availableTags.map((tag) => (
                  <option key={tag} value={tag}>
                    #{tag}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        {filteredTasks.length === 0 ? (
          <div className={`py-4 text-center ${isStage ? "text-sm" : "text-[11px]"} ${cls.textMuted} flex flex-col items-center gap-1.5`}>
            <ListTodo className="w-5 h-5 text-slate-600" />
            <span>
              {filterKey === "today"
                ? "Nothing overdue, due today, or pinned. Check All Open or add a task above."
                : filterKey === "done"
                ? "No completed tasks yet."
                : "No tasks in this view. Try `/todo <title>` from anywhere or Ctrl+K."}
            </span>
          </div>
        ) : (
          <div className="space-y-1.5">
            {filteredTasks.map((t) => {
              const recLbl = recurrenceLabel(t.recurrence);
              return (
                <div
                  key={t.id}
                  className={`flex items-start justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 ${isStage ? "text-sm" : "text-xs"}`}
                >
                  <div className="flex items-start gap-2.5 min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => void controller.toggleTaskDone(t)}
                      title={t.status === "done" ? "Reopen" : "Mark done"}
                      className={`mt-0.5 w-4 h-4 rounded border flex items-center justify-center shrink-0 transition ${
                        t.status === "done"
                          ? "border-emerald-500 bg-emerald-500/20 text-emerald-300"
                          : "border-slate-600 hover:border-cyan-400 text-transparent hover:text-cyan-300"
                      }`}
                    >
                      <Check className="w-3 h-3" />
                    </button>
                    <div className="min-w-0 flex-1">
                      {editingId === t.id ? (
                        <form onSubmit={(e) => void handleSaveEdit(e, t)} className="space-y-1.5">
                          <input
                            type="text"
                            required
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            className={`w-full px-2 py-1 rounded border text-xs select-text ${cls.input}`}
                          />
                          <input
                            type="text"
                            value={editNotes}
                            onChange={(e) => setEditNotes(e.target.value)}
                            placeholder="Optional notes..."
                            className={`w-full px-2 py-1 rounded border text-[11px] select-text ${cls.input}`}
                          />
                          <div className="flex flex-wrap items-center gap-1.5">
                            <input
                              type="text"
                              value={editClearDue ? "" : editDue}
                              onChange={(e) => {
                                setEditClearDue(false);
                                setEditDue(e.target.value);
                              }}
                              placeholder="Due (e.g. tomorrow 9am, 2h)"
                              className={`flex-1 min-w-[130px] px-2 py-1 rounded border text-[11px] select-text ${cls.input}`}
                            />
                            <button
                              type="button"
                              onClick={() => {
                                setEditClearDue(true);
                                setEditDue("");
                              }}
                              className="px-1.5 py-1 rounded border border-slate-700 text-[10px] text-slate-300 hover:text-rose-200"
                            >
                              Clear Due
                            </button>
                            <select
                              value={editPrio}
                              onChange={(e) => setEditPrio(Number(e.target.value))}
                              className={`px-1.5 py-1 rounded border text-[10.5px] ${cls.input}`}
                            >
                              <option value={1}>P1</option>
                              <option value={2}>P2</option>
                              <option value={3}>P3</option>
                            </select>
                            <select
                              value={editTag}
                              onChange={(e) => setEditTag(e.target.value)}
                              className={`px-1.5 py-1 rounded border text-[10.5px] ${cls.input}`}
                            >
                              {TASK_APP_TAGS.map((tag) => (
                                <option key={tag.id || "general"} value={tag.id}>
                                  {tag.id ? `#${tag.label}` : "General"}
                                </option>
                              ))}
                            </select>
                            <select
                              value={editRec}
                              onChange={(e) => setEditRec(e.target.value)}
                              className={`px-1.5 py-1 rounded border text-[10.5px] ${cls.input}`}
                            >
                              <option value="">Once</option>
                              <option value="daily">Daily</option>
                              <option value="weekdays">Weekdays</option>
                              <option value="weekly">Weekly</option>
                            </select>
                          </div>
                          <div className="flex items-center gap-1.5 pt-0.5">
                            <button
                              type="submit"
                              disabled={editBusy || !editTitle.trim()}
                              className={`px-2.5 py-0.5 rounded font-bold text-[11px] disabled:opacity-45 ${cls.accentBtn}`}
                            >
                              {editBusy ? "Saving..." : "Save"}
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingId(null)}
                              className="px-2 py-0.5 rounded border border-slate-700 text-[11px] text-slate-300 hover:text-slate-100"
                            >
                              Cancel
                            </button>
                          </div>
                        </form>
                      ) : (
                        <>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {t.status === "open" && (
                              <button
                                type="button"
                                onClick={() => cyclePriority(t)}
                                title="Click to cycle priority (P1 → P2 → P3)"
                                className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold shrink-0 hover:brightness-125 ${priorityBadgeCls(t.priority)}`}
                              >
                                P{t.priority ?? 2}
                              </button>
                            )}
                            <span className={`font-medium break-words ${t.status === "done" ? "line-through text-slate-500" : "text-slate-100"}`}>
                              {t.title}
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 mt-1">
                            {t.due_at ? (
                              <span
                                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border ${
                                  isStage ? "text-[11px]" : "text-[10px]"
                                } ${
                                  t.is_overdue
                                    ? "border-rose-500/45 bg-rose-500/15 text-rose-200 font-semibold"
                                    : "border-cyan-500/35 bg-cyan-500/10 text-cyan-200"
                                }`}
                              >
                                {t.is_overdue ? <BellRing className="w-3 h-3" /> : <Clock className="w-3 h-3" />}
                                {t.is_overdue ? `Overdue · ${fmtTaskDue(t.due_at)}` : fmtTaskDue(t.due_at)}
                              </span>
                            ) : (
                              <span className={`px-1.5 py-0.5 rounded border border-slate-700/80 bg-slate-900 text-slate-400 ${isStage ? "text-[11px]" : "text-[10px]"}`}>
                                To-Do
                              </span>
                            )}
                            {t.app_tag && (
                              <span className="px-1.5 py-0.5 rounded border border-slate-700/80 bg-slate-900/90 text-slate-300 text-[10px]">
                                #{t.app_tag}
                              </span>
                            )}
                            {recLbl && (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-violet-500/35 bg-violet-500/10 text-violet-200 text-[10px]">
                                <Repeat className="w-2.5 h-2.5" />
                                {recLbl}
                              </span>
                            )}
                            {t.notes && (
                              <span className={`${isStage ? "text-xs" : "text-[10.5px]"} text-slate-400 truncate max-w-[240px]`}>
                                {t.notes}
                              </span>
                            )}
                          </div>
                        </>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {t.status === "open" && (
                      <>
                        <button
                          type="button"
                          onClick={() => void controller.toggleTaskPin(t)}
                          title={t.pinned_today ? "Unpin from Today's Top 3" : "Pin to Today's Top 3"}
                          className={`p-1 rounded transition ${
                            t.pinned_today ? "text-amber-400" : "text-slate-600 hover:text-amber-300"
                          }`}
                        >
                          <Star className={`w-3.5 h-3.5 ${t.pinned_today ? "fill-amber-400" : ""}`} />
                        </button>
                        <button
                          type="button"
                          onClick={() => void controller.snoozeTask(t.id, "1h")}
                          title="Snooze 1 hour"
                          className="px-1.5 py-0.5 rounded border border-slate-700/80 text-slate-300 hover:border-amber-500/40 hover:text-amber-200 text-[10px]"
                        >
                          1h
                        </button>
                        <button
                          type="button"
                          onClick={() => void controller.snoozeTask(t.id, "tomorrow")}
                          title="Snooze to tomorrow 9am"
                          className="px-1.5 py-0.5 rounded border border-slate-700/80 text-slate-300 hover:border-amber-500/40 hover:text-amber-200 text-[10px]"
                        >
                          Tmrw
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => (editingId === t.id ? setEditingId(null) : startEditTask(t))}
                      title="Edit task"
                      className={`p-1 transition ${editingId === t.id ? "text-cyan-300" : "text-slate-500 hover:text-cyan-300"}`}
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void controller.deleteTask(t.id)}
                      title="Delete task"
                      className="p-1 text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
