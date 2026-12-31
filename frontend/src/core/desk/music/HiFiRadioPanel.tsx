import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ExternalLink,
  Headphones,
  Loader2,
  Play,
  Radio,
  RefreshCw,
  Square,
  Star,
  Users,
  Volume2,
  VolumeX,
} from "lucide-react";
import { coreApi } from "../../api";
import type { HiFiRadioNowPlayingMap } from "../../types";
import type { DeskSurfaceTheme } from "../deskThemes";
import {
  HIFI_RADIO_GENRES,
  HIFI_RADIO_STATIONS,
  type HiFiRadioFilter,
  type HiFiRadioStation,
} from "./hifiRadioStations";

const STATION_STORAGE_KEY = "credenza_hifi_radio_station";
const FAVS_STORAGE_KEY = "credenza_hifi_radio_favs";
const VOL_STORAGE_KEY = "credenza_hifi_radio_vol";
const DEFAULT_FAVS = ["rp-main", "somafm-groovesalad", "fip-jazz"];
const NOW_PLAYING_POLL_MS = 30_000;

export interface HiFiRadioPlaybackState {
  isPlaying: boolean;
  stationId: string;
  stationName: string;
  shortName: string;
  title: string;
  subtitle: string;
}

export interface HiFiRadioPanelProps {
  theme: DeskSurfaceTheme;
  isVisible: boolean;
  refreshToken?: number;
  pauseSignal?: number;
  duckAudio?: boolean;
  onPlaybackStart?: (info: { title: string; subtitle?: string }) => void;
  onPlaybackStateChange?: (state: HiFiRadioPlaybackState) => void;
}

function loadStoredStationId(): string {
  try {
    const raw = localStorage.getItem(STATION_STORAGE_KEY);
    if (raw && HIFI_RADIO_STATIONS.some((s) => s.id === raw)) return raw;
  } catch {
    // ignore storage errors
  }
  return "rp-main";
}

function loadStoredFavorites(): string[] {
  try {
    const raw = localStorage.getItem(FAVS_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.filter((id): id is string => typeof id === "string");
      }
    }
  } catch {
    // ignore storage errors
  }
  return [...DEFAULT_FAVS];
}

function loadStoredVolume(): number {
  try {
    const raw = localStorage.getItem(VOL_STORAGE_KEY);
    if (raw !== null) {
      const v = Number(raw);
      if (Number.isFinite(v)) return Math.max(0, Math.min(1, v));
    }
  } catch {
    // ignore storage errors
  }
  return 0.85;
}

export const HiFiRadioPanel: React.FC<HiFiRadioPanelProps> = ({
  theme,
  isVisible,
  refreshToken = 0,
  pauseSignal = 0,
  duckAudio = false,
  onPlaybackStart,
  onPlaybackStateChange,
}) => {
  const [stationId, setStationId] = useState<string>(loadStoredStationId);
  const [favorites, setFavorites] = useState<string[]>(loadStoredFavorites);
  const [genreFilter, setGenreFilter] = useState<HiFiRadioFilter>("All");
  const [volume, setVolume] = useState<number>(loadStoredVolume);
  const [muted, setMuted] = useState<boolean>(false);

  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isBuffering, setIsBuffering] = useState<boolean>(false);
  const [usingFallback, setUsingFallback] = useState<boolean>(false);
  const [streamError, setStreamError] = useState<string | null>(null);

  const [nowPlaying, setNowPlaying] = useState<HiFiRadioNowPlayingMap>({});
  const [metaRefreshing, setMetaRefreshing] = useState<boolean>(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const prevPauseSignalRef = useRef<number>(pauseSignal);
  const activeStationRef = useRef<HiFiRadioStation>(HIFI_RADIO_STATIONS[0]);
  const usingFallbackRef = useRef<boolean>(false);
  const wantsPlayRef = useRef<boolean>(false);
  const volumeRampRafRef = useRef<number | null>(null);
  const appliedVolumeRef = useRef<number>(loadStoredVolume());

  const activeStation = useMemo(
    () => HIFI_RADIO_STATIONS.find((s) => s.id === stationId) ?? HIFI_RADIO_STATIONS[0],
    [stationId]
  );
  activeStationRef.current = activeStation;
  usingFallbackRef.current = usingFallback;

  const activeNow = nowPlaying[activeStation.id];

  // Persist user preferences
  useEffect(() => {
    try {
      localStorage.setItem(STATION_STORAGE_KEY, stationId);
    } catch {
      // ignore
    }
  }, [stationId]);

  useEffect(() => {
    try {
      localStorage.setItem(FAVS_STORAGE_KEY, JSON.stringify(favorites));
    } catch {
      // ignore
    }
  }, [favorites]);

  useEffect(() => {
    try {
      localStorage.setItem(VOL_STORAGE_KEY, String(volume));
    } catch {
      // ignore
    }
  }, [volume]);

  // Smooth volume + Metis speech ducking
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const target = muted
      ? 0
      : duckAudio
      ? Math.min(volume, Math.max(0.08, volume * 0.22))
      : volume;

    if (volumeRampRafRef.current !== null) {
      cancelAnimationFrame(volumeRampRafRef.current);
      volumeRampRafRef.current = null;
    }

    const startVol = Number.isFinite(audio.volume) ? audio.volume : appliedVolumeRef.current;
    if (Math.abs(target - startVol) < 0.02) {
      audio.volume = target;
      appliedVolumeRef.current = target;
      return;
    }

    const startTime = performance.now();
    const durationMs = duckAudio ? 180 : 320;
    const step = (now: number) => {
      const t = Math.min(1, (now - startTime) / durationMs);
      const next = Math.max(0, Math.min(1, startVol + (target - startVol) * t));
      if (audioRef.current) {
        audioRef.current.volume = next;
        appliedVolumeRef.current = next;
      }
      if (t < 1) {
        volumeRampRafRef.current = requestAnimationFrame(step);
      } else {
        volumeRampRafRef.current = null;
      }
    };
    volumeRampRafRef.current = requestAnimationFrame(step);

    return () => {
      if (volumeRampRafRef.current !== null) {
        cancelAnimationFrame(volumeRampRafRef.current);
        volumeRampRafRef.current = null;
      }
    };
  }, [volume, muted, duckAudio]);

  // Metadata fetcher
  const fetchNowPlaying = useCallback(async (force = false) => {
    if (force) setMetaRefreshing(true);
    try {
      const data = await coreApi.getHiFiRadioNowPlaying(force);
      if (data && typeof data === "object") {
        setNowPlaying(data);
      }
    } catch {
      // Non-fatal: keep last known metadata
    } finally {
      if (force) setMetaRefreshing(false);
    }
  }, []);

  useEffect(() => {
    if (!isVisible && !isPlaying) return;
    void fetchNowPlaying(false);
    const timer = window.setInterval(() => {
      void fetchNowPlaying(false);
    }, NOW_PLAYING_POLL_MS);
    return () => window.clearInterval(timer);
  }, [isVisible, isPlaying, fetchNowPlaying]);

  useEffect(() => {
    if (refreshToken > 0 && isVisible) {
      void fetchNowPlaying(true);
    }
  }, [refreshToken, isVisible, fetchNowPlaying]);

  // Report live playback state up to DeskMusicView -> DeskControlBar
  useEffect(() => {
    const liveTitle = activeNow?.title || activeStation.name;
    const liveSubtitle = activeNow?.artist
      ? `${activeStation.shortName} · ${activeNow.artist}`
      : `${activeStation.bitrateLabel} · ${activeStation.genre}`;
    onPlaybackStateChange?.({
      isPlaying,
      stationId: activeStation.id,
      stationName: activeStation.name,
      shortName: activeStation.shortName,
      title: liveTitle,
      subtitle: liveSubtitle,
    });
  }, [isPlaying, activeStation, activeNow?.title, activeNow?.artist, onPlaybackStateChange]);

  const stopPlayback = useCallback(() => {
    wantsPlayRef.current = false;
    const audio = audioRef.current;
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    setIsPlaying(false);
    setIsBuffering(false);
  }, []);

  const startStation = useCallback(
    (station: HiFiRadioStation, useFallbackUrl = false) => {
      const audio = audioRef.current;
      if (!audio) return;

      const targetUrl = useFallbackUrl && station.fallbackUrl ? station.fallbackUrl : station.streamUrl;
      wantsPlayRef.current = true;
      setStationId(station.id);
      setUsingFallback(useFallbackUrl && Boolean(station.fallbackUrl));
      setStreamError(null);
      setIsBuffering(true);

      const meta = nowPlaying[station.id];
      onPlaybackStart?.({
        title: meta?.title || station.name,
        subtitle: meta?.artist ? `${station.shortName} · ${meta.artist}` : station.genre,
      });

      const effectiveVol = muted
        ? 0
        : duckAudio
        ? Math.min(volume, Math.max(0.08, volume * 0.22))
        : volume;
      audio.volume = effectiveVol;
      appliedVolumeRef.current = effectiveVol;

      if (audio.src !== targetUrl) {
        audio.src = targetUrl;
      }
      audio.load();
      const playPromise = audio.play();
      if (playPromise && typeof playPromise.catch === "function") {
        playPromise.catch((err: unknown) => {
          if (!wantsPlayRef.current) return;
          // Auto-fallback on rejected FLAC playback before surfacing error
          if (!useFallbackUrl && station.fallbackUrl && activeStationRef.current.id === station.id) {
            startStation(station, true);
            return;
          }
          setIsBuffering(false);
          setIsPlaying(false);
          const msg = err instanceof Error ? err.message : "Could not start stream.";
          setStreamError(`Stream unavailable: ${msg}`);
        });
      }
    },
    [nowPlaying, onPlaybackStart, muted, duckAudio, volume]
  );

  // Incoming pauseSignal (from Desk Video, Control Bar Pause, or Spotify starting)
  useEffect(() => {
    if (pauseSignal === prevPauseSignalRef.current) return;
    prevPauseSignalRef.current = pauseSignal;
    if (!wantsPlayRef.current && !isPlaying && !isBuffering) return;
    stopPlayback();
  }, [pauseSignal, isPlaying, isBuffering, stopPlayback]);

  // Clean up audio element on unmount
  useEffect(() => {
    const audio = audioRef.current;
    return () => {
      wantsPlayRef.current = false;
      if (audio) {
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
      }
    };
  }, []);

  const handleTogglePlay = () => {
    if (isPlaying || isBuffering) {
      stopPlayback();
    } else {
      startStation(activeStation, false);
    }
  };

  const handleStationCardClick = (station: HiFiRadioStation) => {
    if (station.id === activeStation.id && (isPlaying || isBuffering)) {
      stopPlayback();
    } else {
      startStation(station, false);
    }
  };

  const toggleFavorite = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setFavorites((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleAudioError = () => {
    if (!wantsPlayRef.current) return;
    const st = activeStationRef.current;
    if (!usingFallbackRef.current && st.fallbackUrl) {
      startStation(st, true);
      return;
    }
    setIsBuffering(false);
    setIsPlaying(false);
    setStreamError(`Unable to connect to ${st.shortName}. The stream may be temporarily offline.`);
  };

  const filteredStations = useMemo(() => {
    if (genreFilter === "All") return HIFI_RADIO_STATIONS;
    if (genreFilter === "Favorites") {
      return HIFI_RADIO_STATIONS.filter((s) => favorites.includes(s.id));
    }
    return HIFI_RADIO_STATIONS.filter((s) => s.genre === genreFilter);
  }, [genreFilter, favorites]);

  const activeBitrateBadge =
    usingFallback && activeStation.fallbackLabel
      ? `${activeStation.fallbackLabel} (fallback)`
      : activeStation.bitrateLabel;

  const isActiveFav = favorites.includes(activeStation.id);

  return (
    <div className="flex-1 min-h-0 flex flex-col p-3.5 2xl:p-4 gap-3 overflow-hidden">
      {/* Persistent HTML5 audio stream element */}
      <audio
        ref={audioRef}
        preload="none"
        onPlaying={() => {
          setIsPlaying(true);
          setIsBuffering(false);
          setStreamError(null);
        }}
        onWaiting={() => {
          if (wantsPlayRef.current) setIsBuffering(true);
        }}
        onPause={() => {
          if (!wantsPlayRef.current) {
            setIsPlaying(false);
            setIsBuffering(false);
          }
        }}
        onError={handleAudioError}
      />

      {/* Now Playing Stage */}
      <div className={`shrink-0 rounded-2xl border ${theme.borderCls} ${theme.cardBg} p-3.5 sm:p-4 flex flex-col gap-3`}>
        <div className="flex flex-wrap items-center gap-3.5">
          {/* Play / Stop Button */}
          <button
            type="button"
            onClick={handleTogglePlay}
            aria-label={isPlaying || isBuffering ? "Stop radio" : `Play ${activeStation.name}`}
            className={`w-12 h-12 shrink-0 rounded-xl flex items-center justify-center transition-all shadow-sm cursor-pointer ${theme.accentBtn}`}
          >
            {isBuffering ? (
              <Loader2 className="w-5 h-5 animate-spin" />
            ) : isPlaying ? (
              <Square className="w-5 h-5 fill-current" />
            ) : (
              <Play className="w-5 h-5 fill-current ml-0.5" />
            )}
          </button>

          {/* Active Station & Track Metadata */}
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`inline-flex items-center gap-1.5 text-sm sm:text-base font-bold truncate ${theme.textPrimary}`}>
                <Radio className={`w-4 h-4 shrink-0 ${isPlaying ? theme.accentText : theme.textMuted}`} />
                <span className="truncate">{activeStation.name}</span>
              </span>
              <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${theme.badgeCls}`}>
                {activeBitrateBadge}
              </span>
              {isPlaying && (
                <span
                  className={`inline-flex items-end gap-[2px] h-3.5 px-1.5 rounded ${theme.accentSoft} border`}
                  aria-label="Live playing"
                >
                  <span className="w-[2.5px] h-2 bg-current rounded-full animate-pulse" />
                  <span className="w-[2.5px] h-3 bg-current rounded-full animate-pulse [animation-delay:150ms]" />
                  <span className="w-[2.5px] h-1.5 bg-current rounded-full animate-pulse [animation-delay:300ms]" />
                </span>
              )}
              {duckAudio && isPlaying && (
                <span className={`inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full border ${theme.tagCls}`}>
                  <Headphones className="w-3 h-3" />
                  Ducking for Metis
                </span>
              )}
            </div>

            <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-sm">
              {activeNow ? (
                <>
                  <span className={`font-semibold truncate max-w-full ${theme.textPrimary}`}>
                    {activeNow.title}
                  </span>
                  <span className={theme.textMuted}>—</span>
                  <span className={`truncate ${theme.textSecondary}`}>{activeNow.artist}</span>
                  {activeNow.album && (
                    <span className={`text-xs truncate ${theme.textMuted}`}>({activeNow.album})</span>
                  )}
                  {typeof activeNow.listeners === "number" && (
                    <span className={`inline-flex items-center gap-1 text-xs ${theme.textMuted}`}>
                      <Users className="w-3 h-3" />
                      {activeNow.listeners.toLocaleString()}
                    </span>
                  )}
                </>
              ) : (
                <span className={`text-xs sm:text-sm ${theme.textSecondary}`}>
                  {activeStation.description}
                </span>
              )}
            </div>
          </div>

          {/* Right Controls: Fav, External Link, Volume */}
          <div className="flex items-center gap-2 shrink-0 ml-auto">
            <button
              type="button"
              onClick={(e) => toggleFavorite(activeStation.id, e)}
              title={isActiveFav ? "Remove from favorites" : "Add to favorites"}
              className={`p-2 rounded-lg border transition-colors cursor-pointer ${
                isActiveFav
                  ? `${theme.accentSoft} ${theme.accentText}`
                  : `${theme.borderCls} ${theme.textMuted} hover:${theme.textPrimary}`
              }`}
            >
              <Star className={`w-4 h-4 ${isActiveFav ? "fill-current" : ""}`} />
            </button>

            <a
              href={activeStation.website}
              target="_blank"
              rel="noreferrer"
              title={`Open ${activeStation.shortName} website`}
              className={`p-2 rounded-lg border ${theme.borderCls} ${theme.textMuted} hover:${theme.textPrimary} transition-colors`}
            >
              <ExternalLink className="w-4 h-4" />
            </a>

            <div className={`flex items-center gap-2 pl-2 pr-3 py-1.5 rounded-lg border ${theme.borderCls} ${theme.subCardBg}`}>
              <button
                type="button"
                onClick={() => setMuted((m) => !m)}
                title={muted ? "Unmute" : "Mute"}
                className={`${theme.textSecondary} hover:${theme.textPrimary} cursor-pointer`}
              >
                {muted || volume === 0 ? (
                  <VolumeX className="w-4 h-4" />
                ) : (
                  <Volume2 className="w-4 h-4" />
                )}
              </button>
              <input
                type="range"
                min={0}
                max={100}
                value={muted ? 0 : Math.round(volume * 100)}
                onChange={(e) => {
                  const next = Number(e.target.value) / 100;
                  setVolume(next);
                  if (muted && next > 0) setMuted(false);
                }}
                aria-label="Radio volume"
                className="w-20 sm:w-24 accent-cyan-400 cursor-pointer"
              />
              <span className={`text-[11px] tabular-nums w-8 text-right ${theme.textMuted}`}>
                {muted ? "0%" : `${Math.round(volume * 100)}%`}
              </span>
            </div>
          </div>
        </div>

        {/* Stream Error Banner */}
        {streamError && (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            <span className="flex items-center gap-2 min-w-0">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span className="truncate">{streamError}</span>
            </span>
            <button
              type="button"
              onClick={() => startStation(activeStation, false)}
              className="shrink-0 px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 font-semibold transition-colors cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}
      </div>

      {/* Genre Filter Strip */}
      <div className="shrink-0 flex items-center gap-1.5 overflow-x-auto pb-0.5">
        {HIFI_RADIO_GENRES.map((genre) => {
          const active = genreFilter === genre;
          const label = genre === "Favorites" ? `Favorites (${favorites.length})` : genre;
          return (
            <button
              key={genre}
              type="button"
              onClick={() => setGenreFilter(genre)}
              className={`shrink-0 px-2.5 py-1 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                active
                  ? theme.accentSoft
                  : `${theme.borderCls} ${theme.subCardBg} ${theme.textMuted} hover:${theme.textPrimary}`
              }`}
            >
              {label}
            </button>
          );
        })}

        <button
          type="button"
          onClick={() => void fetchNowPlaying(true)}
          disabled={metaRefreshing}
          title="Refresh live Now Playing metadata"
          className={`ml-auto shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${theme.borderCls} ${theme.subCardBg} ${theme.textSecondary} hover:${theme.textPrimary} transition-colors cursor-pointer disabled:opacity-60`}
        >
          <RefreshCw className={`w-3.5 h-3.5 ${metaRefreshing ? "animate-spin" : ""}`} />
          <span className="hidden sm:inline">Live Feed</span>
        </button>
      </div>

      {/* Station Cards Grid */}
      <div className="flex-1 min-h-0 overflow-y-auto pr-1">
        {filteredStations.length === 0 ? (
          <div className={`h-40 flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed ${theme.borderCls} ${theme.textMuted} text-sm`}>
            <Star className="w-5 h-5 opacity-60" />
            <span>No stations starred yet. Click the star on any station card to pin it here.</span>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2.5 pb-2">
            {filteredStations.map((station) => {
              const selected = station.id === activeStation.id;
              const stationPlaying = selected && isPlaying;
              const stationBuffering = selected && isBuffering;
              const fav = favorites.includes(station.id);
              const meta = nowPlaying[station.id];

              return (
                <div
                  key={station.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => handleStationCardClick(station)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      handleStationCardClick(station);
                    }
                  }}
                  className={`group rounded-xl border p-3 flex flex-col gap-2 transition-all text-left cursor-pointer ${
                    selected
                      ? `${theme.accentSoft} ring-1 ring-current/25`
                      : `${theme.borderCls} ${theme.subCardBg} hover:border-slate-600/80`
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        {stationBuffering ? (
                          <Loader2 className={`w-3.5 h-3.5 shrink-0 animate-spin ${theme.accentText}`} />
                        ) : stationPlaying ? (
                          <span className={`inline-flex items-end gap-[1.5px] h-3 shrink-0 ${theme.accentText}`}>
                            <span className="w-[2px] h-2 bg-current rounded-full animate-pulse" />
                            <span className="w-[2px] h-3 bg-current rounded-full animate-pulse [animation-delay:140ms]" />
                            <span className="w-[2px] h-1.5 bg-current rounded-full animate-pulse [animation-delay:280ms]" />
                          </span>
                        ) : (
                          <Play className={`w-3.5 h-3.5 shrink-0 opacity-70 group-hover:opacity-100 ${selected ? theme.accentText : theme.textMuted}`} />
                        )}
                        <span className={`text-sm font-bold truncate ${theme.textPrimary}`}>
                          {station.shortName}
                        </span>
                      </div>
                      <div className={`text-[11px] truncate mt-0.5 ${theme.textMuted}`}>
                        {station.name}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={(e) => toggleFavorite(station.id, e)}
                      aria-label={fav ? `Unstar ${station.shortName}` : `Star ${station.shortName}`}
                      className={`p-1 rounded-md transition-colors cursor-pointer shrink-0 ${
                        fav
                          ? theme.accentText
                          : `${theme.textMuted} opacity-60 hover:opacity-100`
                      }`}
                    >
                      <Star className={`w-3.5 h-3.5 ${fav ? "fill-current" : ""}`} />
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${theme.tagCls}`}>
                      {station.genre}
                    </span>
                    <span className={`text-[10px] font-medium px-1.5 py-0.5 rounded border ${theme.badgeCls}`}>
                      {station.bitrateLabel}
                    </span>
                  </div>

                  {meta ? (
                    <div className={`text-xs rounded-lg px-2 py-1.5 border ${theme.borderCls} bg-black/20 min-w-0`}>
                      <div className={`font-semibold truncate ${theme.textPrimary}`}>{meta.title}</div>
                      <div className={`text-[11px] truncate flex items-center justify-between gap-2 ${theme.textMuted}`}>
                        <span className="truncate">{meta.artist}</span>
                        {typeof meta.listeners === "number" && (
                          <span className="shrink-0 tabular-nums">{meta.listeners}</span>
                        )}
                      </div>
                    </div>
                  ) : (
                    <p className={`text-xs line-clamp-2 ${theme.textSecondary}`}>
                      {station.description}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
