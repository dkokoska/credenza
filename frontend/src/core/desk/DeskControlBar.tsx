import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  Check,
  ChevronDown,
  Clock,
  Compass,
  Cpu,
  Image as ImageIcon,
  LayoutGrid,
  Link2,
  Maximize2,
  Minimize2,
  Music,
  Palette,
  Pause,
  Pin,
  RefreshCw,
  RotateCcw,
  Square,
  Timer as TimerIcon,
  Tv,
  X,
} from "lucide-react";
import type { SystemVitalsResponse } from "../types";
import { DESK_THEMES, type DeskTheme, type DeskThemeId } from "./deskThemes";
import { formatTimerMs, type DeskViewMode } from "./deskUtils";

const ControlBarClock: React.FC<{
  use24h: boolean;
  onToggle24h: () => void;
  theme: DeskTheme;
}> = ({ use24h, onToggle24h, theme }) => {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    setNow(new Date());
    const id = window.setInterval(() => setNow(new Date()), 15_000);
    return () => window.clearInterval(id);
  }, [use24h]);

  const timeShortFormatted = now.toLocaleTimeString("en-US", {
    hour: use24h ? "2-digit" : "numeric",
    minute: "2-digit",
    hour12: !use24h,
  });

  return (
    <button
      type="button"
      onClick={onToggle24h}
      title="Current time (click to toggle 12h / 24h)"
      className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border text-lg font-black tabular-nums tracking-tight hover:brightness-125 transition ${theme.badgeCls}`}
    >
      <Clock className={`w-4 h-4 ${theme.accentText}`} />
      <span>{timeShortFormatted}</span>
    </button>
  );
};

interface DeskControlBarProps {
  theme: DeskTheme;
  themeId: DeskThemeId;
  onSelectTheme: (id: DeskThemeId) => void;
  viewMode: DeskViewMode;
  onSelectViewMode: (mode: DeskViewMode) => void;
  videoNowPlaying: { isPlaying: boolean; title: string; subtitle: string };
  musicNowPlaying: { connected: boolean; isPlaying: boolean; title: string; subtitle: string };
  onPauseMusic: () => void;
  onStopVideo: () => void;
  alphaLocked: boolean;
  showMarketsTicker: boolean;
  onShowMarketsTicker: () => void;
  timerRunning: boolean;
  timerDone: boolean;
  remainingMs: number;
  timerDurationSec: number;
  timerLabel: string;
  onToggleTimerRun: () => void;
  onResetTimer: () => void;
  use24h: boolean;
  onToggle24h: () => void;
  fullscreenNotice: string | null;
  autoFollow: boolean;
  onToggleAutoFollow: () => void;
  refreshingFeeds: boolean;
  onManualRefreshAll: () => void;
  isFullscreen: boolean;
  onToggleFullscreen: () => void;
  onCloseWindow: () => void;
  vitals?: SystemVitalsResponse | null;
  sysTabActive?: boolean;
  onOpenSysVitals?: () => void;
  timerTabActive?: boolean;
  onOpenTimerTab?: () => void;
}

export const DeskControlBar: React.FC<DeskControlBarProps> = ({
  theme,
  themeId,
  onSelectTheme,
  viewMode,
  onSelectViewMode,
  videoNowPlaying,
  musicNowPlaying,
  onPauseMusic,
  onStopVideo,
  alphaLocked,
  showMarketsTicker,
  onShowMarketsTicker,
  timerRunning,
  timerDone,
  remainingMs,
  timerDurationSec,
  timerLabel,
  onToggleTimerRun,
  onResetTimer,
  use24h,
  onToggle24h,
  fullscreenNotice,
  autoFollow,
  onToggleAutoFollow,
  refreshingFeeds,
  onManualRefreshAll,
  isFullscreen,
  onToggleFullscreen,
  onCloseWindow,
  vitals = null,
  sysTabActive = false,
  onOpenSysVitals,
  timerTabActive = false,
  onOpenTimerTab,
}) => {
  const [themeMenuOpen, setThemeMenuOpen] = useState(false);
  const themeMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!themeMenuOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (themeMenuRef.current && !themeMenuRef.current.contains(e.target as Node)) {
        setThemeMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setThemeMenuOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [themeMenuOpen]);

  return (
    <div
      onDoubleClick={(e) => {
        if ((e.target as HTMLElement).closest("button,input,select,a")) return;
        onToggleFullscreen();
      }}
      className={`h-12 shrink-0 px-3.5 ${theme.controlBarBg} border-b ${theme.borderCls} flex items-center justify-between gap-2 text-sm`}
    >
      <div className="flex items-center gap-2.5 min-w-0">
        <div className={`inline-flex rounded-lg border p-0.5 text-sm ${theme.subCardBg} ${theme.borderCls}`}>
          <button
            type="button"
            onClick={() => onSelectViewMode("desk")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
              viewMode === "desk"
                ? `border ${theme.accentSoft}`
                : `${theme.textMuted} hover:opacity-100`
            }`}
          >
            <LayoutGrid className="w-4 h-4" /> Desk
          </button>
          <button
            type="button"
            onClick={() => onSelectViewMode("video")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
              viewMode === "video"
                ? "bg-violet-500/20 text-violet-200 border border-violet-500/40"
                : `${theme.textMuted} hover:opacity-100`
            }`}
          >
            <Tv className="w-4 h-4" />
            <span>Video</span>
            {videoNowPlaying.isPlaying && viewMode !== "video" && (
              <span className="w-2 h-2 rounded-full bg-violet-400 animate-pulse" title="Playing in background" />
            )}
          </button>
          <button
            type="button"
            onClick={() => onSelectViewMode("music")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
              viewMode === "music"
                ? "bg-emerald-500/20 text-emerald-200 border border-emerald-500/40"
                : `${theme.textMuted} hover:opacity-100`
            }`}
          >
            <Music className="w-4 h-4" />
            <span>Music</span>
            {musicNowPlaying.isPlaying && viewMode !== "music" && (
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" title="Playing in background" />
            )}
          </button>
          <button
            type="button"
            onClick={() => onSelectViewMode("frame")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
              viewMode === "frame"
                ? "bg-indigo-500/20 text-indigo-200 border border-indigo-500/40"
                : `${theme.textMuted} hover:opacity-100`
            }`}
          >
            <ImageIcon className="w-4 h-4" /> Frame
          </button>
          <button
            type="button"
            onClick={() => onSelectViewMode("sidequest")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
              viewMode === "sidequest"
                ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                : `${theme.textMuted} hover:opacity-100`
            }`}
          >
            <Compass className="w-4 h-4" /> Sidequest Map
          </button>
        </div>

        {musicNowPlaying.isPlaying && viewMode !== "music" && (
          <div className="hidden md:inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 rounded-lg border border-emerald-500/35 bg-emerald-500/15 text-emerald-200 text-xs font-semibold max-w-[260px]">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse shrink-0" />
            <button
              type="button"
              onClick={() => onSelectViewMode("music")}
              className="truncate hover:underline text-left"
              title={`Spotify: ${musicNowPlaying.title}${musicNowPlaying.subtitle ? ` — ${musicNowPlaying.subtitle}` : ""}`}
            >
              {musicNowPlaying.title || "Spotify Playing"}
            </button>
            <button
              type="button"
              onClick={onPauseMusic}
              className="p-1 rounded hover:bg-emerald-500/25 shrink-0"
              title="Pause Spotify"
            >
              <Pause className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {videoNowPlaying.isPlaying && viewMode !== "video" && (
          <div className="hidden md:inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 rounded-lg border border-violet-500/35 bg-violet-500/15 text-violet-200 text-xs font-semibold max-w-[260px]">
            <span className="w-2 h-2 rounded-full bg-violet-400 animate-pulse shrink-0" />
            <button
              type="button"
              onClick={() => onSelectViewMode("video")}
              className="truncate hover:underline text-left"
              title={`Video: ${videoNowPlaying.title}`}
            >
              {videoNowPlaying.title || "Video Playing"}
            </button>
            <button
              type="button"
              onClick={onStopVideo}
              className="p-1 rounded hover:bg-violet-500/25 shrink-0"
              title="Stop Video"
            >
              <Square className="w-3 h-3 fill-current" />
            </button>
          </div>
        )}

        {!alphaLocked && !showMarketsTicker && (
          <button
            type="button"
            onClick={onShowMarketsTicker}
            title="Show Markets ticker"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold hover:brightness-125 transition ${theme.badgeCls}`}
          >
            <Activity className="w-4 h-4 text-emerald-400" /> Show Markets
          </button>
        )}
      </div>

      <div className="flex items-center gap-2">
        {!timerTabActive &&
          (timerRunning || timerDone || (remainingMs > 0 && remainingMs < timerDurationSec * 1000)) && (
            <div
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-black tabular-nums tracking-tight transition ${
                viewMode !== "desk" ? "text-lg" : "text-xs"
              } ${
                timerDone
                  ? "bg-amber-500/20 border-amber-400/50 text-amber-200 animate-pulse"
                  : timerRunning
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                  : theme.badgeCls
              }`}
            >
              <button
                type="button"
                onClick={() => {
                  if (viewMode === "desk" && onOpenTimerTab) {
                    onOpenTimerTab();
                  } else if (timerDone) {
                    onResetTimer();
                  } else {
                    onToggleTimerRun();
                  }
                }}
                title={
                  viewMode === "desk"
                    ? "Open Timer tab"
                    : timerDone
                    ? "Timer finished — click to dismiss & reset"
                    : timerRunning
                    ? "Timer running — click to pause"
                    : "Timer paused — click to resume"
                }
                className="inline-flex items-center gap-1.5 hover:brightness-125"
              >
                {timerRunning || timerDone ? (
                  <TimerIcon className={viewMode !== "desk" ? "w-4 h-4 shrink-0" : "w-3.5 h-3.5 shrink-0"} />
                ) : (
                  <Pause className={viewMode !== "desk" ? "w-4 h-4 shrink-0 opacity-80" : "w-3.5 h-3.5 shrink-0 opacity-80"} />
                )}
                <span>
                  {timerDone
                    ? timerLabel
                      ? `${timerLabel}: Time's Up!`
                      : "Time's Up!"
                    : `${timerLabel ? `${timerLabel} · ` : ""}${formatTimerMs(remainingMs)}`}
                </span>
              </button>
              {viewMode === "desk" && !timerDone && (
                <button
                  type="button"
                  onClick={onToggleTimerRun}
                  title={timerRunning ? "Pause timer" : "Resume timer"}
                  className="ml-0.5 p-0.5 rounded hover:bg-black/20 opacity-80 hover:opacity-100"
                >
                  {timerRunning ? <Pause className="w-3 h-3" /> : <TimerIcon className="w-3 h-3" />}
                </button>
              )}
              {(!timerRunning || timerDone) && (
                <button
                  type="button"
                  onClick={onResetTimer}
                  title="Reset timer"
                  className="ml-0.5 p-0.5 rounded hover:bg-black/20 opacity-80 hover:opacity-100"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}
        {viewMode !== "desk" && (
          <ControlBarClock use24h={use24h} onToggle24h={onToggle24h} theme={theme} />
        )}

        {fullscreenNotice && (
          <span className="hidden lg:inline-flex items-center px-2.5 py-1 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 text-xs font-semibold">
            {fullscreenNotice}
          </span>
        )}

        {vitals && onOpenSysVitals && (
          <button
            type="button"
            onClick={onOpenSysVitals}
            title="Open live System Vitals (Sys tab)"
            className={`hidden lg:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold tabular-nums whitespace-nowrap shrink-0 transition hover:brightness-125 ${
              sysTabActive
                ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-200"
                : theme.badgeCls
            }`}
          >
            <Cpu className={`w-3.5 h-3.5 shrink-0 ${sysTabActive ? "text-emerald-300" : theme.accentText}`} />
            <span>CPU {Math.round(vitals.cpu.percent)}%</span>
            <span className="opacity-45">·</span>
            <span>RAM {Math.round(vitals.memory.percent)}%</span>
            {vitals.gpu && vitals.gpu.temp_c != null && (
              <>
                <span className="opacity-45">·</span>
                <span
                  className={
                    vitals.gpu.temp_c >= 78
                      ? "text-rose-300"
                      : vitals.gpu.temp_c >= 60
                      ? "text-amber-300"
                      : "text-emerald-300"
                  }
                >
                  {vitals.gpu.short_name.replace(/^RTX\s+/i, "")} {Math.round(vitals.gpu.temp_c)}°C
                </span>
              </>
            )}
          </button>
        )}

        <div ref={themeMenuRef} className="relative hidden sm:inline-flex">
          <button
            type="button"
            onClick={() => setThemeMenuOpen((v) => !v)}
            title={`Theme: ${theme.name}`}
            aria-expanded={themeMenuOpen}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold whitespace-nowrap shrink-0 transition hover:brightness-125 ${
              themeMenuOpen ? theme.accentSoft : theme.badgeCls
            }`}
          >
            <Palette className={`w-3.5 h-3.5 shrink-0 ${theme.accentText}`} />
            <span className={`w-3 h-3 rounded-full border border-white/70 shrink-0 ${theme.swatchCls}`} />
            <span className="hidden xl:inline">{theme.name}</span>
            <ChevronDown className={`w-3.5 h-3.5 opacity-70 transition-transform ${themeMenuOpen ? "rotate-180" : ""}`} />
          </button>

          {themeMenuOpen && (
            <div
              className={`absolute right-0 top-full mt-1.5 z-50 w-80 rounded-xl border ${theme.borderCls} bg-[#0b1220]/95 backdrop-blur-md shadow-2xl p-2`}
            >
              <div className="px-1.5 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                Dock Theme
              </div>
              <div className="grid grid-cols-2 gap-1">
                {(Object.values(DESK_THEMES) as DeskTheme[]).map((t) => {
                  const active = t.id === themeId;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => {
                        onSelectTheme(t.id);
                        setThemeMenuOpen(false);
                      }}
                      className={`flex items-center justify-between gap-1.5 px-2 py-1.5 rounded-lg border text-xs font-medium transition text-left ${
                        active
                          ? theme.accentSoft
                          : "border-transparent text-slate-300 hover:bg-slate-800/80 hover:text-white"
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5 min-w-0">
                        <span className={`w-3 h-3 rounded-full border shrink-0 ${t.swatchCls} ${active ? "border-white" : "border-slate-500"}`} />
                        <span className="truncate">{t.name}</span>
                      </span>
                      {active && <Check className="w-3 h-3 shrink-0" />}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {viewMode === "sidequest" && (
          <button
            type="button"
            onClick={onToggleAutoFollow}
            title={
              autoFollow
                ? "Auto-Follow ON: switches automatically to Sidequest Map when Sidequest is active in Credenza"
                : "Pinned: stays on Sidequest Map regardless of main Credenza window"
            }
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold transition ${
              autoFollow
                ? theme.accentSoft
                : "bg-amber-500/15 border-amber-500/40 text-amber-200"
            }`}
          >
            {autoFollow ? <Link2 className="w-4 h-4" /> : <Pin className="w-4 h-4" />}
            {autoFollow ? "Auto-Follow" : "Pinned"}
          </button>
        )}

        <button
          type="button"
          onClick={onManualRefreshAll}
          title="Refresh tickers, sports, weather & AI status"
          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-sm font-semibold ${theme.badgeCls}`}
        >
          <RefreshCw className={`w-4 h-4 ${refreshingFeeds ? `animate-spin ${theme.accentText}` : ""}`} />
        </button>

        <button
          type="button"
          onClick={onToggleFullscreen}
          title={isFullscreen ? "Exit borderless fullscreen (Esc / F11)" : "Hide Chrome title bar & URL bar (Fullscreen / F11)"}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-sm font-semibold whitespace-nowrap shrink-0 transition ${
            isFullscreen ? theme.accentSoft : theme.badgeCls
          }`}
        >
          {isFullscreen ? <Minimize2 className="w-4 h-4 shrink-0" /> : <Maximize2 className="w-4 h-4 shrink-0" />}
          <span className="hidden md:inline">{isFullscreen ? "Exit Fullscreen" : "Fullscreen"}</span>
        </button>

        <button
          type="button"
          onClick={onCloseWindow}
          title="Close Desk Companion window"
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold bg-rose-500/15 hover:bg-rose-500/25 border-rose-500/40 text-rose-200"
        >
          <X className="w-4 h-4" /> Close
        </button>
      </div>
    </div>
  );
};
