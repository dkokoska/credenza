import React from "react";
import {
  Disc3,
  ExternalLink,
  Heart,
  LogOut,
  Pause,
  Play,
  RefreshCw,
  Repeat,
  Repeat1,
  Shuffle,
  SkipBack,
  SkipForward,
  Sparkles,
  Unplug,
  Volume2,
  VolumeX,
} from "lucide-react";
import type {
  SpotifyDevice,
  SpotifyPlayerState,
  SpotifyStatusResponse,
  SpotifyTrackItem,
} from "../../types";
import type { DeskSurfaceTheme } from "../deskThemes";
import { DeviceIcon, formatMs } from "./musicUtils";

interface SpotifyTopStripProps {
  theme: DeskSurfaceTheme;
  status: SpotifyStatusResponse | null;
  player: SpotifyPlayerState | null;
  activeDevice: SpotifyDevice | null;
  devices: SpotifyDevice[];
  selectedDeviceId: string | null;
  preferredDefaultDevice: SpotifyDevice | undefined;
  playerError: string | null;
  onDismissPlayerError: () => void;
  onFocusDevices: () => void;
  onSelectDevice: (deviceId: string) => void;
  onRefreshDevices: () => void;
  onReconnect: () => void;
  onDisconnect: () => void;
}

export const SpotifyTopStrip: React.FC<SpotifyTopStripProps> = ({
  theme,
  status,
  player,
  activeDevice,
  devices,
  selectedDeviceId,
  preferredDefaultDevice,
  playerError,
  onDismissPlayerError,
  onFocusDevices,
  onSelectDevice,
  onRefreshDevices,
  onReconnect,
  onDisconnect,
}) => {
  const displayedDevice =
    (activeDevice?.id ? activeDevice : null) ||
    (selectedDeviceId ? devices.find((d) => d.id === selectedDeviceId) : null) ||
    preferredDefaultDevice ||
    null;

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <span className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 text-sm font-bold">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
            {status?.user_display_name || "Spotify Connected"}
            {status?.is_premium ? " · Premium" : status?.user_product ? ` · ${status.user_product}` : ""}
          </span>

          <div className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-sm ${theme.badgeCls}`}>
            <DeviceIcon type={displayedDevice?.type} />
            <select
              value={displayedDevice?.id || ""}
              onFocus={onFocusDevices}
              onChange={(e) => {
                const devId = e.target.value;
                if (devId) onSelectDevice(devId);
              }}
              aria-label="Spotify playback device"
              className="bg-transparent text-sm font-semibold focus:outline-none cursor-pointer"
            >
              <option value="" className="bg-slate-900 text-slate-100">
                {devices.length === 0 ? "No Spotify devices active" : "Select device..."}
              </option>
              {devices.map((d) => (
                <option key={d.id || d.name} value={d.id} className="bg-slate-900 text-slate-100">
                  {d.name} ({d.type}){d.is_active ? " · Active" : ""}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={onRefreshDevices}
              title="Refresh Spotify devices"
              className="hover:opacity-100 opacity-75"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>

          <span
            className={`hidden xl:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold ${theme.badgeCls}`}
            title="Audio quality (Lossless / Very High) is controlled in Spotify Desktop → Settings → Audio Quality and applies automatically to Credenza playback."
          >
            <Sparkles className="w-4 h-4 text-emerald-400" />
            Quality: App Setting (Lossless)
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onReconnect}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold hover:brightness-125 ${theme.badgeCls}`}
            title="Re-authorize Spotify OAuth"
          >
            <Unplug className="w-4 h-4" /> Reconnect
          </button>
          <button
            type="button"
            onClick={onDisconnect}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold hover:text-rose-300 ${theme.badgeCls}`}
            title="Disconnect Spotify account"
          >
            <LogOut className="w-4 h-4" /> Disconnect
          </button>
        </div>
      </div>

      {playerError && (
        <div className="mt-2 px-3.5 py-2 rounded-xl border border-amber-500/40 bg-amber-500/15 text-amber-200 text-sm flex items-center justify-between gap-2 shrink-0">
          <span className="truncate">{playerError}</span>
          <button type="button" onClick={onDismissPlayerError} className="font-bold hover:underline shrink-0">
            Dismiss
          </button>
        </div>
      )}
    </>
  );
};

interface SpotifyPlayerPanelProps {
  theme: DeskSurfaceTheme;
  player: SpotifyPlayerState | null;
  activeTrack: SpotifyTrackItem | null;
  devices: SpotifyDevice[];
  preferredDefaultDevice: SpotifyDevice | undefined;
  localProgressMs: number;
  progressPct: number;
  currentVolume: number;
  controlBusy: boolean;
  likedMap: Record<string, boolean>;
  likeBusyUri: string | null;
  onToggleLike: (track: SpotifyTrackItem) => void;
  onSeekMs: (positionMs: number) => void;
  onToggleShuffle: () => void;
  onPrevious: () => void;
  onTogglePlayPause: () => void;
  onNext: () => void;
  onCycleRepeat: () => void;
  onChangeVolume: (vol: number) => void;
}

export const SpotifyPlayerPanel: React.FC<SpotifyPlayerPanelProps> = ({
  theme,
  player,
  activeTrack,
  devices,
  preferredDefaultDevice,
  localProgressMs,
  progressPct,
  currentVolume,
  controlBusy,
  likedMap,
  likeBusyUri,
  onToggleLike,
  onSeekMs,
  onToggleShuffle,
  onPrevious,
  onTogglePlayPause,
  onNext,
  onCycleRepeat,
  onChangeVolume,
}) => {
  return (
    <div
      className={`xl:col-span-5 ${theme.subCardBg} border ${theme.borderCls} rounded-2xl p-5 2xl:p-6 flex flex-col justify-between min-h-0 relative overflow-hidden`}
    >
      {/* FULL-BLEED TRANSLUCENT ALBUM ART BACKDROP */}
      {activeTrack?.album_art_url ? (
        <img
          src={activeTrack.album_art_url}
          alt={activeTrack.album_name || activeTrack.name}
          className="absolute inset-0 w-full h-full object-cover opacity-45 scale-105 pointer-events-none select-none"
        />
      ) : (
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
          <Disc3 className={`w-36 h-36 opacity-20 ${player?.is_playing ? "animate-spin text-emerald-400" : theme.textMuted}`} />
        </div>
      )}
      <div className="absolute inset-0 bg-gradient-to-t from-slate-950/95 via-slate-950/55 to-slate-950/35 pointer-events-none" />

      {/* FOREGROUND LAYER */}
      <div className="relative z-10 flex-1 min-h-0 flex flex-col justify-between gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
          <span className="px-3 py-1 rounded-full text-xs 2xl:text-sm font-extrabold uppercase tracking-wide bg-emerald-500/25 border border-emerald-400/50 text-emerald-200 backdrop-blur-sm">
            {player?.is_playing ? "Playing on Spotify" : activeTrack ? "Paused" : "Ready"}
          </span>

          <div className="flex items-center gap-2">
            {activeTrack && activeTrack.uri.startsWith("spotify:track:") && (
              <button
                type="button"
                onClick={() => onToggleLike(activeTrack)}
                disabled={likeBusyUri === activeTrack.uri}
                className={`inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full border text-xs 2xl:text-sm font-bold backdrop-blur-sm transition ${
                  likedMap[activeTrack.uri]
                    ? "bg-rose-500/25 border-rose-400/60 text-rose-100"
                    : "bg-slate-900/60 border-white/25 text-slate-100 hover:border-rose-400/60 hover:text-rose-200"
                }`}
                title={
                  likedMap[activeTrack.uri]
                    ? "Remove from Spotify Liked Songs"
                    : "Save to Spotify Liked Songs"
                }
              >
                <Heart
                  className={`w-4 h-4 ${likedMap[activeTrack.uri] ? "fill-rose-400 text-rose-400" : ""}`}
                />
                {likedMap[activeTrack.uri] ? "Liked" : "Like"}
              </button>
            )}
            {activeTrack?.external_url && (
              <a
                href={activeTrack.external_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-white/20 bg-slate-900/55 text-slate-200 text-xs 2xl:text-sm font-semibold hover:bg-slate-900/80 backdrop-blur-sm"
              >
                Open <ExternalLink className="w-3.5 h-3.5" />
              </a>
            )}
          </div>
        </div>

        {/* TRACK METADATA OVER ARTWORK */}
        <div className="my-auto space-y-1.5 min-w-0">
          <h2
            className="text-2xl xl:text-3xl 2xl:text-4xl font-black text-white leading-tight line-clamp-2 drop-shadow-[0_2px_10px_rgba(0,0,0,0.85)]"
            title={activeTrack?.name}
          >
            {activeTrack?.name || "Pick a mix, album, or track"}
          </h2>
          <p className="text-lg 2xl:text-xl font-bold text-slate-100 truncate drop-shadow-[0_2px_8px_rgba(0,0,0,0.85)]">
            {activeTrack?.artists ||
              (devices.length > 0
                ? `Ready on ${(preferredDefaultDevice || devices[0]).name}`
                : "Open Spotify app on any device")}
          </p>
          {activeTrack?.album_name && (
            <p className="text-sm 2xl:text-base font-medium text-slate-300 truncate drop-shadow">
              {activeTrack.album_name}
            </p>
          )}
        </div>

        {/* SEEK BAR + LARGE TRANSPORT + VOLUME */}
        <div className="space-y-3.5 pt-1 shrink-0">
          <div className="space-y-1.5">
            <div
              role="slider"
              aria-label="Track progress"
              aria-valuemin={0}
              aria-valuemax={player?.duration_ms || 0}
              aria-valuenow={localProgressMs}
              tabIndex={0}
              onClick={(e) => {
                if (!player?.duration_ms) return;
                const rect = e.currentTarget.getBoundingClientRect();
                const pct = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
                onSeekMs(Math.round(pct * player.duration_ms));
              }}
              className="h-3.5 rounded-full bg-white/25 overflow-hidden cursor-pointer relative backdrop-blur-sm"
            >
              <div
                className="h-full bg-emerald-400 rounded-full transition-all duration-200"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-sm font-bold tabular-nums text-slate-200 drop-shadow">
              <span>{formatMs(localProgressMs)}</span>
              <span>{formatMs(player?.duration_ms)}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onToggleShuffle}
                disabled={controlBusy}
                className={`p-3 rounded-xl border backdrop-blur-sm transition ${
                  player?.shuffle_state
                    ? "bg-emerald-500/25 border-emerald-400/55 text-emerald-200"
                    : "bg-slate-900/60 border-white/20 text-slate-100 hover:bg-slate-800/80"
                }`}
                title="Toggle shuffle"
              >
                <Shuffle className="w-5 h-5" />
              </button>
              <button
                type="button"
                onClick={onPrevious}
                disabled={controlBusy}
                className="p-3 rounded-xl border border-white/20 bg-slate-900/60 text-slate-100 hover:bg-slate-800/80 backdrop-blur-sm transition"
                title="Previous track"
              >
                <SkipBack className="w-5 h-5" />
              </button>
              <button
                type="button"
                onClick={onTogglePlayPause}
                disabled={controlBusy}
                className="w-14 h-14 rounded-full bg-emerald-500 hover:bg-emerald-400 text-slate-950 flex items-center justify-center shadow-xl transition disabled:opacity-60"
                title={player?.is_playing ? "Pause Spotify" : "Play Spotify"}
              >
                {player?.is_playing ? (
                  <Pause className="w-7 h-7 fill-current" />
                ) : (
                  <Play className="w-7 h-7 fill-current ml-0.5" />
                )}
              </button>
              <button
                type="button"
                onClick={onNext}
                disabled={controlBusy}
                className="p-3 rounded-xl border border-white/20 bg-slate-900/60 text-slate-100 hover:bg-slate-800/80 backdrop-blur-sm transition"
                title="Next track"
              >
                <SkipForward className="w-5 h-5" />
              </button>
              <button
                type="button"
                onClick={onCycleRepeat}
                disabled={controlBusy}
                className={`p-3 rounded-xl border backdrop-blur-sm transition ${
                  player?.repeat_state && player.repeat_state !== "off"
                    ? "bg-emerald-500/25 border-emerald-400/55 text-emerald-200"
                    : "bg-slate-900/60 border-white/20 text-slate-100 hover:bg-slate-800/80"
                }`}
                title={`Repeat: ${player?.repeat_state || "off"}`}
              >
                {player?.repeat_state === "track" ? <Repeat1 className="w-5 h-5" /> : <Repeat className="w-5 h-5" />}
              </button>
            </div>

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => onChangeVolume(currentVolume > 0 ? 0 : 60)}
                className="p-2.5 rounded-xl border border-white/20 bg-slate-900/60 text-slate-100 hover:bg-slate-800/80 backdrop-blur-sm"
                title={currentVolume === 0 ? "Unmute" : "Mute"}
              >
                {currentVolume === 0 ? <VolumeX className="w-5 h-5" /> : <Volume2 className="w-5 h-5" />}
              </button>
              <input
                type="range"
                min={0}
                max={100}
                value={currentVolume}
                onChange={(e) => onChangeVolume(Number(e.target.value))}
                aria-label="Spotify volume"
                className="w-28 2xl:w-36 accent-emerald-400 cursor-pointer"
              />
              <span className="w-10 text-sm font-bold tabular-nums text-right text-slate-200">
                {currentVolume}%
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
