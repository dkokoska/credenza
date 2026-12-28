import React, { useEffect, useRef, useState } from "react";
import {
  Bell,
  BellOff,
  Check,
  Copy,
  Cpu,
  Pause,
  Play,
  RefreshCw,
  Repeat,
  RotateCcw,
  Scale,
  Star,
  StickyNote,
  Timer as TimerIcon,
  Trash2,
} from "lucide-react";
import type { DebateStageState } from "../metis/types";
import type { SystemVitalsResponse } from "../types";
import type { DeskTheme } from "./deskThemes";
import { formatTimerMs } from "./deskUtils";
import { DebateOpponentStage, type AudioEnergySample } from "./DebateOpponentStage";
import { DeskSystemVitalsPane } from "./DeskSystemVitalsPane";
import type { DeskVitalsHistory } from "./useDeskVitals";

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
  onTogglePin?: (task: MetisTask) => Promise<unknown>;
  onSnoozeTask: (taskId: number, presetOrDue?: string) => Promise<unknown>;
  onDeleteTask: (taskId: number) => Promise<unknown>;
}

export const DeskTasksContext = React.createContext<DeskTasksContextValue | null>(null);

export type DeskRightPaneMode = "pad" | "tasks" | "timer" | "sys" | "debate";

const TIMER_PRESETS_MIN = [5, 10, 15, 25, 45, 60];

const DeskClockHeader: React.FC<{
  use24h: boolean;
  onToggle24h: () => void;
  theme: DeskTheme;
}> = ({ use24h, onToggle24h, theme }) => {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const timeFormatted = now.toLocaleTimeString("en-US", {
    hour: use24h ? "2-digit" : "numeric",
    minute: "2-digit",
    second: "2-digit",
    hour12: !use24h,
  });
  const dateFormatted = now.toLocaleDateString("en-US", {
    weekday: "long",
    month: "short",
    day: "numeric",
    year: "numeric",
  });

  return (
    <div className={`text-center space-y-1 pb-2.5 border-b ${theme.dividerCls}`}>
      <div
        onClick={onToggle24h}
        title="Click to toggle 12h / 24h clock"
        className={`text-4xl 2xl:text-5xl font-black tracking-tight tabular-nums leading-none cursor-pointer select-none ${theme.textPrimary}`}
      >
        {timeFormatted}
      </div>
      <div className={`text-sm 2xl:text-base font-medium ${theme.textMuted}`}>{dateFormatted}</div>
    </div>
  );
};

interface DeskNotesAndAiCardProps {
  theme: DeskTheme;
  use24h: boolean;
  onToggle24h: () => void;
  scratchpad: string;
  copiedNote: boolean;
  padUpdatedByMetis?: boolean;
  onChangeScratchpad: (val: string) => void;
  onCopyScratchpad: () => void;
  onClearScratchpad: () => void;
  paneMode?: DeskRightPaneMode;
  onChangePaneMode?: (mode: DeskRightPaneMode) => void;
  vitals?: SystemVitalsResponse | null;
  vitalsHistory?: DeskVitalsHistory;
  vitalsLoading?: boolean;
  vitalsError?: string | null;
  onRefreshVitals?: () => void;
  remainingMs: number;
  timerRunning: boolean;
  timerDone: boolean;
  timerMuted: boolean;
  timerLabel: string;
  timerDurationSec: number;
  onToggleMute: () => void;
  onScrubTimerMinutes: (minutes: number) => void;
  onToggleTimerRun: () => void;
  onResetTimer: () => void;
  debateState?: DebateStageState | null;
  getAudioEnergy?: () => AudioEnergySample;
  onFocusDebateDeck?: () => void;
  onExitDebatePane?: () => void;
}

export const DeskNotesAndAiCard: React.FC<DeskNotesAndAiCardProps> = ({
  theme,
  use24h,
  onToggle24h,
  scratchpad,
  copiedNote,
  padUpdatedByMetis = false,
  onChangeScratchpad,
  onCopyScratchpad,
  onClearScratchpad,
  paneMode,
  onChangePaneMode,
  vitals = null,
  vitalsHistory,
  vitalsLoading = false,
  vitalsError = null,
  onRefreshVitals,
  remainingMs,
  timerRunning,
  timerDone,
  timerMuted,
  timerLabel,
  timerDurationSec,
  onToggleMute,
  onScrubTimerMinutes,
  onToggleTimerRun,
  onResetTimer,
  debateState = null,
  getAudioEnergy,
  onFocusDebateDeck,
  onExitDebatePane,
}) => {
  const isFullDebatePane = paneMode === "debate";

  return (
    <section
      className={`lg:col-span-3 ${theme.cardBg} border ${
        timerDone
          ? "border-amber-400 shadow-[0_0_24px_rgba(251,191,36,0.2)]"
          : theme.borderCls
      } rounded-2xl ${isFullDebatePane ? "p-0 overflow-hidden" : "p-3.5 gap-3"} flex flex-col min-h-0`}
    >
      {isFullDebatePane ? (
        <DebateOpponentStage
          theme={theme}
          debateState={debateState}
          getAudioEnergy={getAudioEnergy}
          onOpenDebate={onFocusDebateDeck}
          onBack={onExitDebatePane ?? (() => onChangePaneMode?.("pad"))}
          use24h={use24h}
          onToggle24h={onToggle24h}
        />
      ) : (
        <>
          <DeskClockHeader use24h={use24h} onToggle24h={onToggle24h} theme={theme} />

          <DeskPadOrTasksSection
            theme={theme}
            scratchpad={scratchpad}
            copiedNote={copiedNote}
            padUpdatedByMetis={padUpdatedByMetis}
            onChangeScratchpad={onChangeScratchpad}
            onCopyScratchpad={onCopyScratchpad}
            onClearScratchpad={onClearScratchpad}
            controlledPaneMode={paneMode}
            onChangePaneMode={onChangePaneMode}
            vitals={vitals}
            vitalsHistory={vitalsHistory}
            vitalsLoading={vitalsLoading}
            vitalsError={vitalsError}
            onRefreshVitals={onRefreshVitals}
            remainingMs={remainingMs}
            timerRunning={timerRunning}
            timerDone={timerDone}
            timerMuted={timerMuted}
            timerLabel={timerLabel}
            timerDurationSec={timerDurationSec}
            onToggleMute={onToggleMute}
            onScrubTimerMinutes={onScrubTimerMinutes}
            onToggleTimerRun={onToggleTimerRun}
            onResetTimer={onResetTimer}
            debateState={debateState}
            getAudioEnergy={getAudioEnergy}
            onFocusDebateDeck={onFocusDebateDeck}
          />
        </>
      )}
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

const EMPTY_VITALS_HISTORY: DeskVitalsHistory = {
  cpu: [],
  memory: [],
  gpu: [],
  netRecv: [],
  netSend: [],
};

interface DeskPadOrTasksSectionProps {
  theme: DeskTheme;
  scratchpad: string;
  copiedNote: boolean;
  padUpdatedByMetis?: boolean;
  onChangeScratchpad: (val: string) => void;
  onCopyScratchpad: () => void;
  onClearScratchpad: () => void;
  controlledPaneMode?: DeskRightPaneMode;
  onChangePaneMode?: (mode: DeskRightPaneMode) => void;
  vitals?: SystemVitalsResponse | null;
  vitalsHistory?: DeskVitalsHistory;
  vitalsLoading?: boolean;
  vitalsError?: string | null;
  onRefreshVitals?: () => void;
  remainingMs: number;
  timerRunning: boolean;
  timerDone: boolean;
  timerMuted: boolean;
  timerLabel: string;
  timerDurationSec: number;
  onToggleMute: () => void;
  onScrubTimerMinutes: (minutes: number) => void;
  onToggleTimerRun: () => void;
  onResetTimer: () => void;
  debateState?: DebateStageState | null;
  getAudioEnergy?: () => AudioEnergySample;
  onFocusDebateDeck?: () => void;
}

function DeskPadOrTasksSection({
  theme,
  scratchpad,
  copiedNote,
  padUpdatedByMetis,
  onChangeScratchpad,
  onCopyScratchpad,
  onClearScratchpad,
  controlledPaneMode,
  onChangePaneMode,
  vitals = null,
  vitalsHistory,
  vitalsLoading = false,
  vitalsError = null,
  onRefreshVitals,
  remainingMs,
  timerRunning,
  timerDone,
  timerMuted,
  timerLabel,
  timerDurationSec,
  onToggleMute,
  onScrubTimerMinutes,
  onToggleTimerRun,
  onResetTimer,
  debateState = null,
  getAudioEnergy,
  onFocusDebateDeck,
}: DeskPadOrTasksSectionProps) {
  const tasksCtx = React.useContext(DeskTasksContext);
  const [internalPaneMode, setInternalPaneMode] = React.useState<DeskRightPaneMode>("pad");
  const paneMode = controlledPaneMode ?? internalPaneMode;
  const setPaneMode = React.useCallback(
    (next: DeskRightPaneMode) => {
      if (onChangePaneMode) onChangePaneMode(next);
      else setInternalPaneMode(next);
    },
    [onChangePaneMode]
  );
  const [titleInput, setTitleInput] = React.useState("");
  const [dueInput, setDueInput] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  const [dragMin, setDragMin] = useState<number | null>(null);
  const dragMinRef = useRef<number | null>(null);
  const dragMaxRef = useRef<number | null>(null);
  const pointerActiveRef = useRef<boolean>(false);

  const currentMin = Math.max(remainingMs / 60_000, timerDurationSec / 60);
  const computedMaxMin = Math.min(999, Math.max(60, Math.ceil((currentMin + 1) / 30) * 30));
  const activeMaxMin = dragMaxRef.current ?? computedMaxMin;
  const displayMs = dragMin !== null ? dragMin * 60_000 : remainingMs;
  const sliderValueMin =
    dragMin !== null ? dragMin : Math.min(activeMaxMin, Math.max(0, Math.round(remainingMs / 60_000)));
  const barFillPct =
    activeMaxMin > 0
      ? Math.min(
          100,
          Math.max(0, ((dragMin !== null ? dragMin : remainingMs / 60_000) / activeMaxMin) * 100)
        )
      : 0;

  const commitDrag = () => {
    if (!pointerActiveRef.current) return;
    pointerActiveRef.current = false;
    const finalMin = dragMinRef.current;
    dragMinRef.current = null;
    dragMaxRef.current = null;
    setDragMin(null);
    if (finalMin !== null) {
      onScrubTimerMinutes(finalMin);
    }
  };

  const scaleTicks =
    activeMaxMin === 60
      ? [1, 15, 30, 45, 60]
      : [
          1,
          Math.round(activeMaxMin * 0.25),
          Math.round(activeMaxMin * 0.5),
          Math.round(activeMaxMin * 0.75),
          activeMaxMin,
        ];

  const extendTimerMinutes = (addMin: number) => {
    const baseMin = Math.max(1, Math.ceil(remainingMs / 60_000));
    onScrubTimerMinutes(Math.min(999, baseMin + addMin));
  };

  const openTasks = React.useMemo(
    () => (tasksCtx?.tasks || []).filter((t) => t.status === "open"),
    [tasksCtx?.tasks]
  );
  const pinnedTop3 = React.useMemo(
    () => openTasks.filter((t) => t.pinned_today).slice(0, 3),
    [openTasks]
  );
  const otherOpenTasks = React.useMemo(() => {
    const pinIds = new Set(pinnedTop3.map((t) => t.id));
    return openTasks.filter((t) => !pinIds.has(t.id));
  }, [openTasks, pinnedTop3]);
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
          <div className="inline-flex items-center rounded-lg border border-slate-700/70 bg-slate-950/50 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setPaneMode("pad")}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-md font-semibold transition ${
                paneMode === "pad" ? "bg-amber-500/20 text-amber-200" : `${theme.textMuted} hover:text-white`
              }`}
            >
              <StickyNote className="w-3.5 h-3.5 text-amber-400 shrink-0" /> Pad
            </button>
            {tasksCtx && (
              <button
                type="button"
                onClick={() => setPaneMode("tasks")}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md font-semibold transition ${
                  paneMode === "tasks" ? "bg-cyan-500/20 text-cyan-200" : `${theme.textMuted} hover:text-white`
                }`}
              >
                <TaskListIcon className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                Tasks
                {tasksCtx.openTaskCount > 0 && (
                  <span className="px-1 rounded-full bg-cyan-500/20 text-cyan-200 text-[10px] tabular-nums">
                    {tasksCtx.openTaskCount}
                  </span>
                )}
              </button>
            )}
            <button
              type="button"
              onClick={() => setPaneMode("timer")}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-md font-semibold transition ${
                paneMode === "timer" ? "bg-amber-500/20 text-amber-200" : `${theme.textMuted} hover:text-white`
              }`}
            >
              <TimerIcon className={`w-3.5 h-3.5 shrink-0 ${timerDone ? "text-amber-300 animate-pulse" : timerRunning ? "text-emerald-400" : "text-amber-400"}`} />
              Timer
              {(timerRunning || timerDone) && (
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    timerDone ? "bg-amber-400 animate-ping" : "bg-emerald-400 animate-pulse"
                  }`}
                />
              )}
            </button>
            <button
              type="button"
              onClick={() => setPaneMode("sys")}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-md font-semibold transition ${
                paneMode === "sys" ? "bg-emerald-500/20 text-emerald-200" : `${theme.textMuted} hover:text-white`
              }`}
            >
              <Cpu className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> Sys
            </button>
            <button
              type="button"
              onClick={() => setPaneMode("debate")}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-md font-semibold transition ${
                paneMode === "debate" ? "bg-rose-500/20 text-rose-200" : `${theme.textMuted} hover:text-white`
              }`}
              title="Debate Desk opponent stage"
            >
              <Scale className="w-3.5 h-3.5 text-rose-400 shrink-0" /> Debate
              {debateState?.active && (
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    debateState.activeSpeaker === "opponent"
                      ? "bg-rose-400 animate-ping"
                      : "bg-amber-400 animate-pulse"
                  }`}
                />
              )}
            </button>
          </div>
          {paneMode === "pad" && padUpdatedByMetis && (
            <span className="px-2 py-0.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 text-emerald-300 text-xs font-semibold shrink-0 animate-pulse">
              Updated by Metis
            </span>
          )}
        </div>

        {paneMode === "pad" ? (
          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={onCopyScratchpad}
              className={`${theme.accentText} hover:underline inline-flex items-center gap-1`}
            >
              {copiedNote ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copiedNote ? "Copied" : "Copy"}
            </button>
            {scratchpad && (
              <button
                type="button"
                onClick={onClearScratchpad}
                className={`${theme.textMuted} hover:text-rose-400 inline-flex items-center gap-1`}
              >
                <Trash2 className="w-3.5 h-3.5" /> Clear
              </button>
            )}
          </div>
        ) : paneMode === "timer" ? (
          <button
            type="button"
            onClick={onToggleMute}
            className={`p-1 rounded border ${
              timerMuted ? `${theme.badgeCls} ${theme.textMuted}` : `${theme.badgeCls} text-amber-400`
            }`}
            title={timerMuted ? "Unmute completion chime" : "Mute completion chime"}
          >
            {timerMuted ? <BellOff className="w-3.5 h-3.5" /> : <Bell className="w-3.5 h-3.5" />}
          </button>
        ) : paneMode === "sys" ? (
          <div className="flex items-center gap-1.5 text-xs">
            <span className="inline-flex items-center gap-1 text-emerald-300/90 font-medium">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              Live · 2.5s
            </span>
            {onRefreshVitals && (
              <button
                type="button"
                onClick={onRefreshVitals}
                title="Refresh system vitals"
                className={`p-0.5 rounded hover:text-white ${theme.textMuted}`}
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        ) : paneMode === "debate" ? (
          <span className={`text-[11px] font-medium ${debateState?.active ? "text-amber-300" : theme.textMuted}`}>
            {debateState?.active ? "Live" : "Standby"}
          </span>
        ) : (
          <span className={`text-[11px] ${theme.textMuted}`}>Synced</span>
        )}
      </div>

      {paneMode === "timer" ? (
        <div className="flex-1 min-h-0 flex flex-col justify-center gap-8 py-4 px-1">
          <div className="text-center space-y-2">
            <div className="min-h-[22px] flex items-center justify-center gap-1.5">
              {timerLabel && (
                <span className={`px-2 py-0.5 rounded-md border text-xs font-semibold truncate max-w-[200px] ${theme.badgeCls}`}>
                  {timerLabel}
                </span>
              )}
              {timerDone && (
                <span className="px-2 py-0.5 rounded border text-xs font-bold animate-pulse bg-amber-500/20 border-amber-400/50 text-amber-200">
                  Time&apos;s Up!
                </span>
              )}
            </div>

            <div
              className={`text-5xl 2xl:text-6xl font-black tracking-tight tabular-nums leading-none ${
                timerDone && dragMin === null
                  ? "text-amber-300 animate-pulse"
                  : timerRunning
                  ? theme.posText
                  : theme.textPrimary
              }`}
            >
              {formatTimerMs(displayMs)}
            </div>

            <div className="flex items-center justify-center gap-2 pt-2">
              <button
                type="button"
                onClick={onToggleTimerRun}
                className={`inline-flex items-center gap-1.5 px-5 py-2 rounded-xl text-sm font-bold shadow transition ${
                  timerRunning
                    ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
                    : "bg-emerald-500 hover:bg-emerald-400 text-slate-950"
                }`}
              >
                {timerRunning ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                {timerRunning ? "Pause" : timerDone ? "Restart" : "Start"}
              </button>
              <button
                type="button"
                onClick={onResetTimer}
                title="Reset timer"
                className={`inline-flex items-center gap-1 px-3 py-2 rounded-xl border text-sm font-semibold ${theme.badgeCls} hover:brightness-125`}
              >
                <RotateCcw className="w-4 h-4" />
                Reset
              </button>
            </div>
          </div>

          <div className="space-y-3">
            <div className="space-y-1">
              <div
                className="relative h-5 flex items-center group cursor-ew-resize select-none"
                title="Drag or click bar to set or extend timer minutes"
              >
                <div className="w-full h-2.5 rounded-full bg-slate-950/90 border border-slate-800/80 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${dragMin === null ? "transition-all duration-150" : "transition-none"} ${
                      timerDone && dragMin === null
                        ? "bg-amber-400"
                        : timerRunning
                        ? "bg-emerald-400"
                        : "bg-cyan-400"
                    }`}
                    style={{ width: `${barFillPct}%` }}
                  />
                </div>
                <div
                  className={`pointer-events-none absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-4 h-4 rounded-full border-2 border-slate-950 shadow-lg transition-transform ${
                    dragMin !== null ? "scale-125" : "group-hover:scale-110"
                  } ${
                    timerDone && dragMin === null
                      ? "bg-amber-400"
                      : timerRunning
                      ? "bg-emerald-400"
                      : "bg-cyan-400"
                  }`}
                  style={{ left: `${barFillPct}%` }}
                />
                <input
                  type="range"
                  min={1}
                  max={activeMaxMin}
                  step={1}
                  value={Math.max(1, sliderValueMin)}
                  aria-label="Adjust timer minutes"
                  onPointerDown={() => {
                    pointerActiveRef.current = true;
                    dragMaxRef.current = computedMaxMin;
                    dragMinRef.current = null;
                  }}
                  onChange={(e) => {
                    const val = Math.max(1, Math.min(999, Math.round(Number(e.target.value))));
                    if (pointerActiveRef.current) {
                      dragMinRef.current = val;
                      setDragMin(val);
                    } else {
                      onScrubTimerMinutes(val);
                    }
                  }}
                  onPointerUp={commitDrag}
                  onPointerCancel={commitDrag}
                  onBlur={commitDrag}
                  className="absolute inset-0 w-full h-full opacity-0 cursor-ew-resize"
                />
              </div>
              <div className={`flex items-center justify-between text-[11px] font-semibold tabular-nums px-0.5 ${theme.textSecondary}`}>
                {scaleTicks.map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => onScrubTimerMinutes(m)}
                    title={`Set timer to ${m}m`}
                    className="hover:text-cyan-300 transition"
                  >
                    {m}m
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <div className={`text-[10.5px] font-bold uppercase tracking-wider ${theme.textMuted}`}>Presets</div>
              <div className="grid grid-cols-3 gap-1.5">
                {TIMER_PRESETS_MIN.map((m) => {
                  const active = !timerRunning && !timerDone && Math.round(timerDurationSec / 60) === m;
                  return (
                    <button
                      key={m}
                      type="button"
                      onClick={() => onScrubTimerMinutes(m)}
                      className={`py-1.5 rounded-lg border text-xs font-bold tabular-nums transition ${
                        active ? theme.accentSoft : `${theme.badgeCls} hover:brightness-125`
                      }`}
                    >
                      {m}m
                    </button>
                  );
                })}
              </div>
              <div className="grid grid-cols-2 gap-1.5 pt-0.5">
                <button
                  type="button"
                  onClick={() => extendTimerMinutes(1)}
                  className={`py-1.5 rounded-lg border text-xs font-semibold ${theme.badgeCls} hover:text-cyan-300`}
                >
                  +1 min
                </button>
                <button
                  type="button"
                  onClick={() => extendTimerMinutes(5)}
                  className={`py-1.5 rounded-lg border text-xs font-semibold ${theme.badgeCls} hover:text-cyan-300`}
                >
                  +5 min
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : paneMode === "sys" ? (
        <DeskSystemVitalsPane
          theme={theme}
          vitals={vitals}
          history={vitalsHistory ?? EMPTY_VITALS_HISTORY}
          loading={vitalsLoading}
          error={vitalsError}
        />
      ) : paneMode === "debate" ? (
        <DebateOpponentStage
          theme={theme}
          debateState={debateState}
          getAudioEnergy={getAudioEnergy}
          onOpenDebate={onFocusDebateDeck}
        />
      ) : paneMode === "pad" || !tasksCtx ? (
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
                {pinnedTop3.length > 0 && (
                  <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 p-2 space-y-1">
                    <div className="flex items-center gap-1 text-[10.5px] font-bold uppercase tracking-wider text-amber-200">
                      <Star className="w-3 h-3 fill-amber-400 text-amber-400" />
                      Today&apos;s Top {pinnedTop3.length}
                    </div>
                    {pinnedTop3.map((t) => (
                      <div
                        key={`dock-top3-${t.id}`}
                        className="flex items-center justify-between gap-2 rounded border border-amber-500/25 bg-slate-950/65 px-2 py-1"
                      >
                        <div className="flex items-center gap-2 min-w-0 flex-1">
                          <button
                            type="button"
                            onClick={() => void tasksCtx.onToggleTask(t)}
                            className="w-4 h-4 rounded border border-amber-400/70 hover:bg-emerald-500/20 flex items-center justify-center shrink-0 text-transparent hover:text-emerald-300"
                            title="Mark complete"
                          >
                            <TaskCheckIcon className="w-3 h-3" />
                          </button>
                          <span className="text-xs font-semibold text-slate-100 truncate">{t.title}</span>
                          {t.app_tag && (
                            <span className="text-[10px] text-slate-400 shrink-0">#{t.app_tag}</span>
                          )}
                        </div>
                        {tasksCtx.onTogglePin && (
                          <button
                            type="button"
                            onClick={() => void tasksCtx.onTogglePin!(t)}
                            title="Unpin from Today's Top 3"
                            className="p-0.5 text-amber-400 hover:text-slate-400 shrink-0"
                          >
                            <Star className="w-3.5 h-3.5 fill-amber-400" />
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {otherOpenTasks.map((t) => (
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
                      <div className="flex items-center gap-1.5">
                        {t.priority === 1 && (
                          <span className="px-1 rounded border border-rose-500/45 bg-rose-500/15 text-rose-200 text-[9.5px] font-bold shrink-0">
                            P1
                          </span>
                        )}
                        <span className="text-sm font-medium text-slate-100 break-words leading-snug">{t.title}</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                        {t.due_at && (
                          <span
                            className={`inline-flex items-center gap-1 text-[11px] ${
                              t.is_overdue ? "text-rose-300 font-semibold" : "text-cyan-300"
                            }`}
                          >
                            {t.is_overdue ? <TaskBellIcon className="w-3 h-3" /> : <TaskClockIcon className="w-3 h-3" />}
                            {t.is_overdue ? `Overdue · ${fmtDockDue(t.due_at)}` : fmtDockDue(t.due_at)}
                          </span>
                        )}
                        {t.app_tag && (
                          <span className="text-[10px] text-slate-400">#{t.app_tag}</span>
                        )}
                        {t.recurrence && (
                          <span className="inline-flex items-center gap-0.5 text-[10px] text-violet-300">
                            <Repeat className="w-2.5 h-2.5" />
                            {t.recurrence}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      {tasksCtx.onTogglePin && (
                        <button
                          type="button"
                          onClick={() => void tasksCtx.onTogglePin!(t)}
                          title="Pin to Today's Top 3"
                          className="p-0.5 text-slate-600 hover:text-amber-300"
                        >
                          <Star className="w-3.5 h-3.5" />
                        </button>
                      )}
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
