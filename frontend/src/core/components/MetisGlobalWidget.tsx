import React, { useEffect, useState } from "react";
import { Droplets, Pause, RotateCcw, SlidersHorizontal, Timer as TimerIcon, X } from "lucide-react";

const METIS_GLASS_OPACITY_KEY = "credenza_metis_glass_opacity";
const METIS_GLASS_LAST_FROSTED_KEY = "credenza_metis_glass_last_frosted";
const MIN_GLASS_OPACITY = 15;
const MAX_GLASS_OPACITY = 65;
const DEFAULT_GLASS_OPACITY = 45;

function clampFrostedOpacity(val: number): number {
  return Math.min(MAX_GLASS_OPACITY, Math.max(MIN_GLASS_OPACITY, Math.round(val)));
}

function loadGlassOpacity(): number {
  try {
    const raw = localStorage.getItem(METIS_GLASS_OPACITY_KEY);
    if (raw != null) {
      const n = Number(raw);
      if (Number.isFinite(n)) {
        if (Math.round(n) >= 100) return 100;
        return clampFrostedOpacity(n);
      }
    }
  } catch {
    // ignore storage errors
  }
  return DEFAULT_GLASS_OPACITY;
}

function loadLastFrostedOpacity(): number {
  try {
    const raw = localStorage.getItem(METIS_GLASS_LAST_FROSTED_KEY);
    if (raw != null) {
      const n = Number(raw);
      if (Number.isFinite(n) && n < 100) return clampFrostedOpacity(n);
    }
  } catch {
    // ignore storage errors
  }
  return DEFAULT_GLASS_OPACITY;
}
import { metisApi } from "../metis/api";
import { useMetisController } from "../metis/useMetisController";
import { MetisMobileStatusSheet } from "./MetisMobileStatusSheet";
import { openQuickTodoSheet } from "./QuickTodoSheet";
import { MetisQuickBar } from "./MetisQuickBar";
import { type MetisTab, MetisWorkspacePanel } from "./MetisWorkspacePanel";

function formatCompactTimerMs(ms: number): string {
  const totalSec = Math.max(0, Math.ceil(Math.max(0, ms) / 1000));
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

interface Props {
  activeAppId: string;
  activeTab: string;
  hash: string;
  onNavigateHash: (hash: string) => void;
}

export const MetisGlobalWidget: React.FC<Props> = ({
  activeAppId,
  activeTab,
  hash,
  onNavigateHash,
}) => {
  const [open, setOpen] = useState(false);
  const [quickBarOpen, setQuickBarOpen] = useState(false);
  const [statusSheetOpen, setStatusSheetOpen] = useState(false);
  const [requestedTab, setRequestedTab] = useState<{ tab: MetisTab; seq: number } | null>(null);
  const [, setTickNow] = useState(() => Date.now());
  const [glassOpacity, setGlassOpacity] = useState<number>(() => loadGlassOpacity());
  const [lastFrosted, setLastFrosted] = useState<number>(() => loadLastFrostedOpacity());

  const updateGlassOpacity = (nextRaw: number) => {
    if (nextRaw >= 100) {
      setGlassOpacity(100);
      try {
        localStorage.setItem(METIS_GLASS_OPACITY_KEY, "100");
      } catch {
        // ignore storage errors
      }
      return;
    }
    const clamped = clampFrostedOpacity(nextRaw);
    setGlassOpacity(clamped);
    setLastFrosted(clamped);
    try {
      localStorage.setItem(METIS_GLASS_OPACITY_KEY, String(clamped));
      localStorage.setItem(METIS_GLASS_LAST_FROSTED_KEY, String(clamped));
    } catch {
      // ignore storage errors
    }
  };

  const toggleGlassMode = () => {
    if (glassOpacity < 100) {
      updateGlassOpacity(100);
    } else {
      updateGlassOpacity(lastFrosted);
    }
  };

  const isFrosted = glassOpacity < 100;
  const glassCardAlpha = isFrosted ? Math.min(82, glassOpacity + 15) : 100;
  const glassStyle = {
    "--metis-glass-alpha": `${glassOpacity}%`,
    "--metis-glass-card-alpha": `${glassCardAlpha}%`,
    "--metis-glass-blur": isFrosted ? "22px" : "0px",
  } as React.CSSProperties;

  const controller = useMetisController({
    surface: "main",
    audioSurface: "widget",
    activeContext: { active_app: activeAppId, active_tab: activeTab, hash },
    onNavigateMain: onNavigateHash,
  });

  useEffect(() => {
    if (controller.deskTimer?.status !== "running") return;
    const id = window.setInterval(() => setTickNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [controller.deskTimer?.status]);

  useEffect(() => {
    const onToggle = () => setOpen((v) => !v);
    const onOpenDrawer = (ev: Event) => {
      const detail = (ev as CustomEvent<{ tab?: MetisTab }>).detail;
      if (detail?.tab) {
        setRequestedTab((prev) => ({ tab: detail.tab!, seq: (prev?.seq ?? 0) + 1 }));
      }
      setQuickBarOpen(false);
      setOpen(true);
    };
    const onOpenQuickBar = () => {
      setOpen(false);
      setQuickBarOpen(true);
    };
    const onOpenStatusSheet = () => {
      setStatusSheetOpen(true);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && e.shiftKey && !e.altKey) {
        e.preventDefault();
        setQuickBarOpen((v) => !v);
      }
    };
    const onAskMetis = (ev: Event) => {
      const prompt = String((ev as CustomEvent<{ prompt?: string }>).detail?.prompt || "").trim();
      setQuickBarOpen(false);
      setRequestedTab((prev) => ({ tab: "chat", seq: (prev?.seq ?? 0) + 1 }));
      setOpen(true);
      if (prompt) {
        void controller.sendChat(prompt);
      }
    };
    window.addEventListener("metis:toggle-drawer", onToggle);
    window.addEventListener("metis:open-drawer", onOpenDrawer);
    window.addEventListener("metis:open-quickbar", onOpenQuickBar);
    window.addEventListener("credenza:open-metis-status", onOpenStatusSheet);
    window.addEventListener("credenza:ask-metis", onAskMetis);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("metis:toggle-drawer", onToggle);
      window.removeEventListener("metis:open-drawer", onOpenDrawer);
      window.removeEventListener("metis:open-quickbar", onOpenQuickBar);
      window.removeEventListener("credenza:open-metis-status", onOpenStatusSheet);
      window.removeEventListener("credenza:ask-metis", onAskMetis);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [controller.sendChat]);

  // Broadcast unread nudge count / duty status for Sidebar indicator
  useEffect(() => {
    window.dispatchEvent(
      new CustomEvent("metis:status-update", {
        detail: {
          open,
          liveStatus: controller.liveStatus,
          wakeListening: controller.wakeListening,
          unreadCount: controller.unreadNudgeCount + controller.pendingActions.length,
        },
      })
    );
  }, [
    open,
    controller.liveStatus,
    controller.wakeListening,
    controller.unreadNudgeCount,
    controller.pendingActions.length,
  ]);

  const dt = controller.deskTimer;
  const dtRemainingMs =
    dt?.status === "running" && dt.ends_at_epoch_ms
      ? Math.max(0, dt.ends_at_epoch_ms - Date.now())
      : dt?.remaining_ms ?? 0;
  const dtDone = dt?.status === "done" || (dt?.status === "running" && dtRemainingMs === 0);
  const showTimerPill = Boolean(
    dt &&
      (dt.status === "running" ||
        dtDone ||
        (dt.status === "paused" && dt.remaining_ms > 0 && dt.remaining_ms < dt.duration_sec * 1000))
  );

  const handleQuickTimerClick = () => {
    if (!dt) return;
    const act = dtDone ? "reset" : dt.status === "running" ? "pause" : "resume";
    void metisApi.controlTimer({ action: act, emit_ui_command: true }).then((res) => {
      if (res?.timer) controller.setDeskTimer(res.timer);
      void controller.refreshState();
    });
  };

  const handleQuickTimerReset = () => {
    void metisApi.controlTimer({ action: "reset", emit_ui_command: true }).then((res) => {
      if (res?.timer) controller.setDeskTimer(res.timer);
      void controller.refreshState();
    });
  };

  const isStandaloneAlpha = import.meta.env.VITE_ALPHA_STANDALONE === "true";
  const isStandaloneBriefcase = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const isStandaloneApp = isStandaloneAlpha || isStandaloneBriefcase;

  return (
    <>
      {/* Active Desk Timer Pill (when running/paused/finished) */}
      {!isStandaloneApp && !open && showTimerPill && dt && (
        <div className="fixed bottom-[4.75rem] md:bottom-5 right-4 md:right-5 z-40 flex items-center gap-2">
          <div
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-full border shadow-2xl backdrop-blur-md text-xs font-bold tabular-nums transition ${
              dtDone
                ? "bg-amber-500/20 border-amber-400/60 text-amber-200 animate-pulse"
                : dt.status === "running"
                ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-200"
                : "bg-[#0d1424]/95 border-slate-700 text-slate-200"
            }`}
          >
            <button
              type="button"
              onClick={handleQuickTimerClick}
              title={
                dtDone
                  ? "Timer finished — click to reset"
                  : dt.status === "running"
                  ? "Desk timer running — click to pause"
                  : "Desk timer paused — click to resume"
              }
              className="inline-flex items-center gap-1.5 hover:brightness-125"
            >
              {dt.status === "running" || dtDone ? (
                <TimerIcon className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <Pause className="w-3.5 h-3.5 shrink-0 opacity-80" />
              )}
              <span>
                {dtDone
                  ? dt.label
                    ? `${dt.label}: Time's Up!`
                    : "Time's Up!"
                  : `${dt.label ? `${dt.label} · ` : ""}${formatCompactTimerMs(dtRemainingMs)}`}
              </span>
            </button>
            {(dt.status !== "running" || dtDone) && (
              <button
                type="button"
                onClick={handleQuickTimerReset}
                title="Reset Desk Timer"
                className="p-0.5 rounded-full hover:bg-black/25 opacity-80 hover:opacity-100"
              >
                <RotateCcw className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>
      )}

      {/* Global Ctrl+K Metis Quick-Bar */}
      <MetisQuickBar
        open={quickBarOpen}
        onClose={() => setQuickBarOpen(false)}
        onOpenDrawer={(tab) => {
          setQuickBarOpen(false);
          if (tab) {
            setRequestedTab((prev) => ({ tab, seq: (prev?.seq ?? 0) + 1 }));
          }
          setOpen(true);
        }}
        controller={controller}
        onNavigateMain={onNavigateHash}
        glassOpacity={glassOpacity}
      />

      {/* Slide-out Metis Drawer */}
      {open && (
        <div
          style={glassStyle}
          data-metis-glass={isFrosted ? "on" : "off"}
          className="metis-glass-surface fixed inset-1.5 sm:inset-2 md:inset-y-3 md:left-auto md:right-3 max-h-[calc(100dvh-0.75rem)] md:max-h-none z-50 md:w-[min(94vw,520px)] rounded-2xl border border-white/15 flex flex-col p-3 sm:p-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] transition-[background-color,backdrop-filter] duration-200"
        >
          <div className="flex items-center justify-between gap-2 pb-2 mb-1 border-b border-slate-800/80 shrink-0">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 truncate">
              {isStandaloneAlpha
                ? "Alpha AI Mentor"
                : isStandaloneBriefcase
                ? "Briefcase AI Assistant"
                : "Credenza Mentor"}
              <span className="hidden sm:inline"> · Ctrl+Shift+K Quick-Bar</span>
            </span>
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => openQuickTodoSheet()}
                title="Quick-add a To-Do"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 text-[10.5px] font-bold transition touch-manipulation"
              >
                <span className="text-xs leading-none">+</span>
                <span>Todo</span>
              </button>
              <button
                type="button"
                onClick={() => setStatusSheetOpen(true)}
                title="Open Metis Status, Mood & Sleep controls"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-amber-500/40 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 text-[10.5px] font-bold transition touch-manipulation"
              >
                <SlidersHorizontal className="w-3 h-3" />
                <span>Status</span>
              </button>
              <div
                className="inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded-lg border border-slate-700/70 bg-slate-900/60"
                title={isFrosted ? `Frosted glass (${glassOpacity}%) — click icon for Solid` : "Solid surface — click icon for Frosted Glass"}
              >
                <button
                  type="button"
                  onClick={toggleGlassMode}
                  aria-label={isFrosted ? "Switch Metis to solid surface" : "Switch Metis to frosted glass"}
                  className={`p-0.5 rounded transition ${
                    isFrosted
                      ? "text-cyan-300 hover:text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Droplets className="w-3.5 h-3.5" />
                </button>
                <input
                  type="range"
                  min={MIN_GLASS_OPACITY}
                  max={MAX_GLASS_OPACITY}
                  step={1}
                  value={isFrosted ? glassOpacity : lastFrosted}
                  onChange={(e) => updateGlassOpacity(Number(e.target.value))}
                  aria-label="Metis background opacity"
                  className="w-14 sm:w-16 h-1 accent-violet-400 cursor-pointer"
                />
                <span className="font-mono text-[10px] text-slate-300 tabular-nums w-7 text-right">
                  {isFrosted ? `${glassOpacity}%` : "Solid"}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                title="Minimize Metis drawer"
                className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>
          <div className="flex-1 min-h-0">
            <MetisWorkspacePanel
              controller={controller}
              variant="drawer"
              onNavigateMain={onNavigateHash}
              requestedTab={requestedTab}
            />
          </div>
        </div>
      )}
      {/* Mobile-Friendly Metis Status / Mood / Sleep Bottom Sheet */}
      <MetisMobileStatusSheet
        open={statusSheetOpen}
        onClose={() => setStatusSheetOpen(false)}
        onNavigateHash={onNavigateHash}
      />
    </>
  );
};
