import React from "react";
import {
  Activity,
  Bell,
  Clock,
  Compass,
  Cpu,
  Image as ImageIcon,
  LayoutGrid,
  Link2,
  Monitor,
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
import type { AppManifest, SystemVitalsResponse } from "../types";
import { DESK_THEMES, type DeskTheme, type DeskThemeId } from "./deskThemes";
import { formatTimerMs, type DeskViewMode } from "./deskUtils";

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
  sitroomWatchCount: number;
  sitroomTopMatchKey: string;
  sitroomTopTitle: string;
  sitroomDismissedKey: string;
  onDismissSitroomAlert: (key: string) => void;
  onNavigateMain: (targetHash: string) => void;
  mainAppManifest?: AppManifest;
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
  timeShortFormatted: string;
  onToggle24h: () => void;
  fullscreenNotice: string | null;
  autoFollow: boolean;
  onToggleAutoFollow: () => void;
  refreshingFeeds: boolean;
  onManualRefreshAll: () => void;
  isPopout: boolean;
  dockingMonitor: boolean;
  onDockMonitor2: () => void;
  onCloseWindow: () => void;
  vitals?: SystemVitalsResponse | null;
  sysTabActive?: boolean;
  onOpenSysVitals?: () => void;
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
  sitroomWatchCount,
  sitroomTopMatchKey,
  sitroomTopTitle,
  sitroomDismissedKey,
  onDismissSitroomAlert,
  onNavigateMain,
  mainAppManifest,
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
  timeShortFormatted,
  onToggle24h,
  fullscreenNotice,
  autoFollow,
  onToggleAutoFollow,
  refreshingFeeds,
  onManualRefreshAll,
  isPopout,
  dockingMonitor,
  onDockMonitor2,
  onCloseWindow,
  vitals = null,
  sysTabActive = false,
  onOpenSysVitals,
}) => {
  return (
    <div
      className={`h-12 shrink-0 px-3.5 ${theme.controlBarBg} border-b ${theme.borderCls} flex items-center justify-between gap-2 text-sm`}
    >
      <div className="flex items-center gap-2.5 min-w-0">
        <div
          className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-md border text-sm font-bold ${theme.accentSoft}`}
        >
          <Monitor className="w-4 h-4" />
          Credenza Desk
        </div>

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

        {sitroomWatchCount > 0 && sitroomTopMatchKey && sitroomDismissedKey !== sitroomTopMatchKey && (
          <div className="hidden sm:inline-flex items-center gap-1.5 pl-2.5 pr-1 py-1 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 text-xs font-semibold max-w-[240px]">
            <button
              type="button"
              onClick={() => onNavigateMain("#/sitroom/map")}
              title={sitroomTopTitle || `${sitroomWatchCount} active Briefcase watch alert(s)`}
              className="inline-flex items-center gap-1 truncate hover:underline text-left"
            >
              <Bell className="w-3.5 h-3.5 text-amber-300 shrink-0" />
              <span className="truncate">Briefcase ({sitroomWatchCount})</span>
            </button>
            <button
              type="button"
              onClick={() => onDismissSitroomAlert(sitroomTopMatchKey)}
              title="Dismiss alert chip"
              className="p-0.5 rounded hover:bg-amber-500/25 shrink-0"
            >
              <X className="w-3 h-3" />
            </button>
          </div>
        )}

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

        {mainAppManifest && (
          <span
            className={`hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-sm ${theme.badgeCls}`}
          >
            <span className={theme.textMuted}>Main:</span>
            <span className="font-semibold">{mainAppManifest.name}</span>
          </span>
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
        {viewMode !== "desk" && (
          <>
            {(timerRunning || timerDone || (remainingMs > 0 && remainingMs < timerDurationSec * 1000)) && (
              <div
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border text-lg font-black tabular-nums tracking-tight transition ${
                  timerDone
                    ? "bg-amber-500/20 border-amber-400/50 text-amber-200 animate-pulse"
                    : timerRunning
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                    : theme.badgeCls
                }`}
              >
                <button
                  type="button"
                  onClick={() => (timerDone ? onResetTimer() : onToggleTimerRun())}
                  title={
                    timerDone
                      ? "Timer finished — click to dismiss & reset"
                      : timerRunning
                      ? "Timer running — click to pause"
                      : "Timer paused — click to resume"
                  }
                  className="inline-flex items-center gap-1.5 hover:brightness-125"
                >
                  {timerRunning || timerDone ? (
                    <TimerIcon className="w-4 h-4 shrink-0" />
                  ) : (
                    <Pause className="w-4 h-4 shrink-0 opacity-80" />
                  )}
                  <span>
                    {timerDone
                      ? timerLabel
                        ? `${timerLabel}: Time's Up!`
                        : "Time's Up!"
                      : `${timerLabel ? `${timerLabel} · ` : ""}${formatTimerMs(remainingMs)}`}
                  </span>
                </button>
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
            <button
              type="button"
              onClick={onToggle24h}
              title="Current time (click to toggle 12h / 24h)"
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border text-lg font-black tabular-nums tracking-tight hover:brightness-125 transition ${theme.badgeCls}`}
            >
              <Clock className={`w-4 h-4 ${theme.accentText}`} />
              <span>{timeShortFormatted}</span>
            </button>
          </>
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
            className={`hidden xl:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold tabular-nums transition hover:brightness-125 ${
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

        <div
          className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border ${theme.badgeCls}`}
          title={`Theme: ${theme.name}`}
        >
          <Palette className={`w-4 h-4 ${theme.accentText}`} />
          {(Object.values(DESK_THEMES) as DeskTheme[]).map((t) => {
            const active = t.id === themeId;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => onSelectTheme(t.id)}
                title={`${t.name} theme`}
                className={`w-4 h-4 rounded-full border transition ${t.swatchCls} ${
                  active
                    ? "ring-2 ring-white scale-110 border-white"
                    : "opacity-65 hover:opacity-100 border-slate-500"
                }`}
              />
            );
          })}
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

        {isPopout && (
          <button
            type="button"
            onClick={onDockMonitor2}
            disabled={dockingMonitor}
            title="Move Desk Companion to Monitor 2 & snap borderless fullscreen"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-sm font-semibold hover:brightness-125 transition ${theme.badgeCls}`}
          >
            <Monitor className={`w-4 h-4 ${theme.accentText}`} />
            {dockingMonitor ? "Docking..." : "Mon 2"}
          </button>
        )}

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
