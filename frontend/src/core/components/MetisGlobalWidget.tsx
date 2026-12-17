import React, { useEffect, useState } from "react";
import { Pause, RotateCcw, Timer as TimerIcon, X } from "lucide-react";
import { metisApi } from "../metis/api";
import { useMetisController } from "../metis/useMetisController";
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
  const [requestedTab, setRequestedTab] = useState<{ tab: MetisTab; seq: number } | null>(null);
  const [, setTickNow] = useState(() => Date.now());

  const controller = useMetisController({
    surface: "main",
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
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && !e.shiftKey && !e.altKey) {
        e.preventDefault();
        setQuickBarOpen((v) => !v);
      }
    };
    window.addEventListener("metis:toggle-drawer", onToggle);
    window.addEventListener("metis:open-drawer", onOpenDrawer);
    window.addEventListener("metis:open-quickbar", onOpenQuickBar);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("metis:toggle-drawer", onToggle);
      window.removeEventListener("metis:open-drawer", onOpenDrawer);
      window.removeEventListener("metis:open-quickbar", onOpenQuickBar);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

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

  return (
    <>
      {/* Active Desk Timer Pill (when running/paused/finished) */}
      {!open && showTimerPill && dt && (
        <div className="fixed bottom-5 right-5 z-40 flex items-center gap-2">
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
      />

      {/* Slide-out Metis Drawer */}
      {open && (
        <div className="fixed inset-y-3 right-3 z-50 w-[min(94vw,520px)] rounded-2xl bg-[#0b1120]/98 border border-slate-700/80 shadow-2xl backdrop-blur-xl flex flex-col p-4">
          <div className="flex items-center justify-between pb-2 mb-1 border-b border-slate-800/80 shrink-0">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Credenza Suite Mentor · Ctrl+K Quick-Bar
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              title="Minimize Metis drawer"
              className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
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
    </>
  );
};
