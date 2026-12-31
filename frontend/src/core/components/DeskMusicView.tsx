import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Disc3, Loader2, Radio } from "lucide-react";
import { coreApi } from "../api";
import type {
  SpotifyAlbumItem,
  SpotifyArtistItem,
  SpotifyDevice,
  SpotifyLyricsResponse,
  SpotifyMusicVideoResponse,
  SpotifyPlayerState,
  SpotifyPlaylistItem,
  SpotifyStatusResponse,
  SpotifyTrackItem,
} from "../types";
import type { DeskSurfaceTheme } from "../desk/deskThemes";
import { SpotifyBrowseRail } from "../desk/music/SpotifyBrowseRail";
import { SpotifyCenterStage } from "../desk/music/SpotifyCenterStage";
import { SpotifyLeftRail } from "../desk/music/SpotifyLeftRail";
import { SpotifyPlayerPanel, SpotifyTopStrip } from "../desk/music/SpotifyPlayerPanel";
import { SpotifySetupCard } from "../desk/music/SpotifySetupCard";
import { HiFiRadioPanel, type HiFiRadioPlaybackState } from "../desk/music/HiFiRadioPanel";
import {
  type CenterPanelTab,
  type LibraryCollection,
  findDefaultPreferredDevice,
} from "../desk/music/musicUtils";

const MUSIC_SOURCE_STORAGE_KEY = "credenza_desk_music_source";
type DeskMusicSource = "spotify" | "radio";

export interface DeskMusicViewProps {
  theme: DeskSurfaceTheme;
  isVisible: boolean;
  refreshToken?: number;
  pauseSignal?: number;
  duckAudio?: boolean;
  onPlaybackStart?: (info: { title: string; subtitle?: string }) => void;
  onPlaybackStateChange?: (state: {
    connected: boolean;
    isPlaying: boolean;
    title: string;
    subtitle: string;
  }) => void;
}

export const DeskMusicView: React.FC<DeskMusicViewProps> = ({
  theme,
  isVisible,
  refreshToken = 0,
  pauseSignal = 0,
  duckAudio = false,
  onPlaybackStart,
  onPlaybackStateChange,
}) => {
  const [musicSource, setMusicSource] = useState<DeskMusicSource>(() => {
    try {
      const saved = localStorage.getItem(MUSIC_SOURCE_STORAGE_KEY);
      return saved === "radio" ? "radio" : "spotify";
    } catch {
      return "spotify";
    }
  });
  const [radioPauseSignal, setRadioPauseSignal] = useState(0);
  const [radioPlayback, setRadioPlayback] = useState<HiFiRadioPlaybackState>({
    isPlaying: false,
    stationId: "rp-main",
    stationName: "Radio Paradise — Main Mix",
    shortName: "RP Main",
    title: "",
    subtitle: "",
  });

  useEffect(() => {
    try {
      localStorage.setItem(MUSIC_SOURCE_STORAGE_KEY, musicSource);
    } catch {
      // ignore storage errors
    }
  }, [musicSource]);

  const [status, setStatus] = useState<SpotifyStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [authBusy, setAuthBusy] = useState(false);
  const [setupError, setSetupError] = useState<string | null>(null);
  const [copiedUri, setCopiedUri] = useState(false);

  const [clientIdInput, setClientIdInput] = useState("");
  const [clientSecretInput, setClientSecretInput] = useState("");
  const [showAdvancedSecret, setShowAdvancedSecret] = useState(false);

  const [player, setPlayer] = useState<SpotifyPlayerState | null>(null);
  const [localProgressMs, setLocalProgressMs] = useState(0);
  const [devices, setDevices] = useState<SpotifyDevice[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [playerError, setPlayerError] = useState<string | null>(null);
  const [controlBusy, setControlBusy] = useState(false);
  const [volumeDraft, setVolumeDraft] = useState<number | null>(null);

  // Navigation & Right Browse Pane State
  const [collection, setCollection] = useState<LibraryCollection>("made_for_you");
  const [madeForYou, setMadeForYou] = useState<SpotifyPlaylistItem[]>([]);
  const [selectedMix, setSelectedMix] = useState<SpotifyPlaylistItem | null>(null);
  const [mixTracks, setMixTracks] = useState<SpotifyTrackItem[]>([]);
  const [mixTracksRestricted, setMixTracksRestricted] = useState(false);
  const [likedTracks, setLikedTracks] = useState<SpotifyTrackItem[]>([]);
  const [recentTracks, setRecentTracks] = useState<SpotifyTrackItem[]>([]);
  const [savedAlbums, setSavedAlbums] = useState<SpotifyAlbumItem[]>([]);
  const [selectedAlbum, setSelectedAlbum] = useState<SpotifyAlbumItem | null>(null);
  const [albumTracks, setAlbumTracks] = useState<SpotifyTrackItem[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [submittedSearchQuery, setSubmittedSearchQuery] = useState("");
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchResults, setSearchResults] = useState<{
    artists: SpotifyArtistItem[];
    tracks: SpotifyTrackItem[];
    playlists: SpotifyPlaylistItem[];
    albums: SpotifyAlbumItem[];
  }>({ artists: [], tracks: [], playlists: [], albums: [] });
  const [libraryLoading, setLibraryLoading] = useState(false);

  const [showPinMixForm, setShowPinMixForm] = useState(false);
  const [pinMixUrlInput, setPinMixUrlInput] = useState("");
  const [pinMixBusy, setPinMixBusy] = useState(false);
  const [pinMixError, setPinMixError] = useState<string | null>(null);

  // Dual-Pane Center Companion State: Lyrics | Video | Queue
  const [centerPanel, setCenterPanel] = useState<CenterPanelTab>("lyrics");
  const [lyricsData, setLyricsData] = useState<SpotifyLyricsResponse | null>(null);
  const [lyricsLoading, setLyricsLoading] = useState(false);
  const [autoScrollLyrics, setAutoScrollLyrics] = useState(true);

  const [videoData, setVideoData] = useState<SpotifyMusicVideoResponse | null>(null);
  const [videoLoading, setVideoLoading] = useState(false);
  const [videoError, setVideoError] = useState<string | null>(null);
  const [videoCandidateIdx, setVideoCandidateIdx] = useState(0);
  const [blockedVideoIds, setBlockedVideoIds] = useState<string[]>([]);
  const [videoMuted, setVideoMuted] = useState(true);
  const [videoStartSec, setVideoStartSec] = useState(0);
  const [videoReloadKey, setVideoReloadKey] = useState(0);
  const videoIframeRef = useRef<HTMLIFrameElement | null>(null);

  const [queueTracks, setQueueTracks] = useState<SpotifyTrackItem[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);

  const [likedMap, setLikedMap] = useState<Record<string, boolean>>({});
  const [likeBusyUri, setLikeBusyUri] = useState<string | null>(null);
  const likedMapRef = useRef<Record<string, boolean>>({});
  likedMapRef.current = likedMap;

  const isPlayingRef = useRef(false);
  const wasPlayingRef = useRef(false);
  const prevPauseSignalRef = useRef(pauseSignal);
  const suppressStartDetectUntilRef = useRef(0);
  const volumeTimerRef = useRef<number | null>(null);
  const isVisibleRef = useRef(isVisible);
  isVisibleRef.current = isVisible;
  const lastDevicesFetchAtRef = useRef<number>(0);
  const prevVisibleRef = useRef<boolean>(isVisible);
  const videoMutedRef = useRef(videoMuted);
  videoMutedRef.current = videoMuted;
  const localProgressMsRef = useRef(localProgressMs);
  localProgressMsRef.current = localProgressMs;
  const selectedMixRef = useRef<SpotifyPlaylistItem | null>(null);
  selectedMixRef.current = selectedMix;

  const lyricsCacheRef = useRef<Record<string, SpotifyLyricsResponse>>({});
  const videoCacheRef = useRef<Record<string, SpotifyMusicVideoResponse>>({});
  const lyricLineRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const lastTrackUriRef = useRef("");

  const connected = Boolean(status?.connected);
  const fallbackRedirectUri =
    typeof window !== "undefined"
      ? `${window.location.origin.replace("://localhost", "://127.0.0.1")}/api/system/spotify/callback`
      : "http://127.0.0.1:8000/api/system/spotify/callback";
  const redirectUri = status?.redirect_uri || fallbackRedirectUri;
  const activeTrack = player?.item ?? null;
  const activeDevice = player?.device ?? null;
  const activeTrackUri = activeTrack?.uri || "";
  const activeTrackName = activeTrack?.name || "";
  const activeTrackArtists = activeTrack?.artists || "";
  const activeTrackAlbum = activeTrack?.album_name || "";
  const activeTrackDurationMs = activeTrack?.duration_ms || 0;

  useEffect(() => {
    isPlayingRef.current = Boolean(player?.is_playing);
  }, [player?.is_playing]);

  useEffect(() => {
    if (radioPlayback.isPlaying) {
      onPlaybackStateChange?.({
        connected: true,
        isPlaying: true,
        title: radioPlayback.title || radioPlayback.stationName,
        subtitle: radioPlayback.subtitle || radioPlayback.shortName,
      });
      return;
    }
    onPlaybackStateChange?.({
      connected,
      isPlaying: Boolean(player?.is_playing),
      title: player?.item?.name || "",
      subtitle: player?.item?.artists || player?.device?.name || "",
    });
  }, [
    radioPlayback.isPlaying,
    radioPlayback.title,
    radioPlayback.stationName,
    radioPlayback.subtitle,
    radioPlayback.shortName,
    connected,
    player?.is_playing,
    player?.item?.name,
    player?.item?.artists,
    player?.device?.name,
    onPlaybackStateChange,
  ]);

  const loadPlayerState = useCallback(async (force = false) => {
    try {
      const state = await coreApi.getSpotifyPlayer(force);
      setPlayer(state);
      setLocalProgressMs(state.progress_ms || 0);
      setPlayerError(null);

      const nowPlaying = Boolean(state.is_playing);
      if (
        nowPlaying &&
        !wasPlayingRef.current &&
        Date.now() > suppressStartDetectUntilRef.current
      ) {
        setRadioPauseSignal((n) => n + 1);
        onPlaybackStart?.({
          title: state.item?.name || "Spotify",
          subtitle: state.item?.artists || state.device?.name || "",
        });
      }
      wasPlayingRef.current = nowPlaying;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not reach Spotify player";
      if (msg.includes("401") || msg.toLowerCase().includes("not connected") || msg.toLowerCase().includes("expired")) {
        setStatus((prev) => (prev ? { ...prev, connected: false } : prev));
        setPlayer(null);
      } else {
        setPlayerError(msg);
      }
    }
  }, [onPlaybackStart]);

  const loadDevices = useCallback(async (force = false) => {
    try {
      const res = await coreApi.getSpotifyDevices(force);
      setDevices(res.devices || []);
      lastDevicesFetchAtRef.current = Date.now();
    } catch {
      // Non-fatal
    }
  }, []);

  const loadQueue = useCallback(async () => {
    if (!connected) return;
    setQueueLoading(true);
    try {
      const res = await coreApi.getSpotifyQueue();
      setQueueTracks(res.queue || []);
    } catch {
      // Non-fatal if device is inactive
    } finally {
      setQueueLoading(false);
    }
  }, [connected]);

  const loadMixTracks = useCallback(async (mix: SpotifyPlaylistItem) => {
    setSelectedMix(mix);
    setSelectedAlbum(null);
    setCollection("made_for_you");
    setMixTracksRestricted(false);
    setLibraryLoading(true);
    try {
      const res = await coreApi.getSpotifyPlaylistTracks(mix.id, 50);
      const items = res.items || [];
      setMixTracks(items);
      if (items.length === 0) {
        setMixTracksRestricted(true);
      }
    } catch {
      setMixTracks([]);
      setMixTracksRestricted(true);
    } finally {
      setLibraryLoading(false);
    }
  }, []);

  const openAlbum = useCallback(async (album: SpotifyAlbumItem) => {
    setSelectedAlbum(album);
    setCollection("albums");
    setLibraryLoading(true);
    try {
      const res = await coreApi.getSpotifyAlbumTracks(album.id, 50);
      setAlbumTracks(res.items || []);
    } catch (err) {
      setPlayerError(err instanceof Error ? err.message : "Failed to load album tracks");
    } finally {
      setLibraryLoading(false);
    }
  }, []);

  const loadLibrary = useCallback(async (force = false) => {
    setLibraryLoading(true);
    try {
      const [mixRes, likedRes, recentRes, albumsRes] = await Promise.allSettled([
        coreApi.getSpotifyMadeForYou(force),
        coreApi.getSpotifyLikedTracks(50),
        coreApi.getSpotifyRecentTracks(30),
        coreApi.getSpotifySavedAlbums(40),
      ]);
      if (mixRes.status === "fulfilled") {
        const list = mixRes.value.items || [];
        setMadeForYou(list);
        if (list.length > 0 && !selectedMixRef.current) {
          setSelectedMix(list[0]);
          setMixTracksRestricted(false);
          const trRes = await coreApi.getSpotifyPlaylistTracks(list[0].id, 50).catch(() => null);
          if (trRes && (trRes.items || []).length > 0) {
            setMixTracks(trRes.items);
          } else {
            setMixTracks([]);
            setMixTracksRestricted(true);
          }
        }
      }
      if (likedRes.status === "fulfilled") {
        setLikedTracks(likedRes.value.items || []);
      }
      if (recentRes.status === "fulfilled") {
        setRecentTracks(recentRes.value.items || []);
      }
      if (albumsRes.status === "fulfilled") {
        setSavedAlbums(albumsRes.value.items || []);
      }
    } finally {
      setLibraryLoading(false);
    }
  }, []);

  const loadStatusAndSync = useCallback(async () => {
    try {
      const st = await coreApi.getSpotifyStatus();
      setStatus(st);
      if (st.connected) {
        await Promise.allSettled([loadPlayerState(), loadDevices()]);
      } else {
        setPlayer(null);
        wasPlayingRef.current = false;
      }
    } catch (err) {
      setSetupError(err instanceof Error ? err.message : "Failed to check Spotify status");
    } finally {
      setStatusLoading(false);
    }
  }, [loadDevices, loadPlayerState]);

  useEffect(() => {
    void loadStatusAndSync();
  }, [loadStatusAndSync]);

  // Load library once connected
  const loadedLibraryRef = useRef(false);
  useEffect(() => {
    if (!connected) {
      loadedLibraryRef.current = false;
      return;
    }
    if (!loadedLibraryRef.current && (isVisible || madeForYou.length === 0)) {
      loadedLibraryRef.current = true;
      void loadLibrary(false);
    }
  }, [connected, isVisible, madeForYou.length, loadLibrary]);

  // Listen for OAuth popup completion
  useEffect(() => {
    const handleAuthPayload = (data: unknown) => {
      if (!data || typeof data !== "object") return;
      const msg = data as { type?: string; ok?: boolean; error?: string };
      if (msg.type !== "credenza_spotify_auth") return;
      setAuthBusy(false);
      if (msg.ok) {
        setSetupError(null);
        loadedLibraryRef.current = false;
        void loadStatusAndSync();
      } else if (msg.error) {
        setSetupError(msg.error);
      }
    };

    const onWindowMessage = (ev: MessageEvent) => handleAuthPayload(ev.data);
    window.addEventListener("message", onWindowMessage);

    let ch: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      ch = new BroadcastChannel("credenza-spotify");
      ch.onmessage = (ev: MessageEvent) => handleAuthPayload(ev.data);
    }

    return () => {
      window.removeEventListener("message", onWindowMessage);
      if (ch) ch.close();
    };
  }, [loadStatusAndSync]);

  // Adaptive player poll: fast when visible & playing, calm when idle or hidden
  useEffect(() => {
    if (!connected) return;
    const isPlaying = Boolean(player?.is_playing);
    const intervalMs = isVisible
      ? isPlaying
        ? 5000
        : 12000
      : isPlaying
      ? 10000
      : 20000;
    const id = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void loadPlayerState(false);
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [connected, isVisible, Boolean(player?.is_playing), loadPlayerState]);

  // Calm device poll only while Music view is active
  useEffect(() => {
    if (!connected || !isVisible) return;
    const id = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void loadDevices(false);
    }, 45000);
    return () => window.clearInterval(id);
  }, [connected, isVisible, loadDevices]);

  // Immediate sync when returning to the Music view or browser tab
  useEffect(() => {
    const becameVisible = isVisible && !prevVisibleRef.current;
    prevVisibleRef.current = isVisible;
    if (becameVisible && connected) {
      void loadPlayerState(false);
      if (Date.now() - lastDevicesFetchAtRef.current > 20_000) {
        void loadDevices(false);
      }
    }
  }, [isVisible, connected, loadPlayerState, loadDevices]);

  useEffect(() => {
    if (!connected || typeof document === "undefined") return;
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void loadPlayerState(false);
        if (isVisibleRef.current && Date.now() - lastDevicesFetchAtRef.current > 30_000) {
          void loadDevices(false);
        }
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => document.removeEventListener("visibilitychange", onVisibilityChange);
  }, [connected, loadPlayerState, loadDevices]);

  // Smooth 250ms progress ticker while playing so synced lyrics highlight accurately
  useEffect(() => {
    if (!player?.is_playing || !player.duration_ms) return;
    const id = window.setInterval(() => {
      setLocalProgressMs((prev) => Math.min(player.duration_ms, prev + 250));
    }, 250);
    return () => window.clearInterval(id);
  }, [player?.is_playing, player?.duration_ms]);

  // Fetch Synced Lyrics when track changes
  useEffect(() => {
    if (!connected || !activeTrackUri || !activeTrackName) {
      setLyricsData(null);
      return;
    }
    const trackChanged = lastTrackUriRef.current !== activeTrackUri;
    if (trackChanged) {
      lastTrackUriRef.current = activeTrackUri;
      setAutoScrollLyrics(true);
      setVideoStartSec(0);
      setVideoCandidateIdx(0);
      setVideoReloadKey((k) => k + 1);
      lyricLineRefs.current = [];
    }

    const cached = lyricsCacheRef.current[activeTrackUri];
    if (cached) {
      setLyricsData(cached);
      return;
    }

    let cancelled = false;
    setLyricsLoading(true);
    void coreApi
      .getSpotifyLyrics({
        artist: activeTrackArtists || "Unknown Artist",
        track: activeTrackName,
        album: activeTrackAlbum,
        duration_sec: activeTrackDurationMs ? Math.round(activeTrackDurationMs / 1000) : undefined,
      })
      .then((res) => {
        lyricsCacheRef.current[activeTrackUri] = res;
        if (!cancelled) setLyricsData(res);
      })
      .catch(() => {
        if (!cancelled) setLyricsData(null);
      })
      .finally(() => {
        if (!cancelled) setLyricsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [connected, activeTrackUri, activeTrackName, activeTrackArtists, activeTrackAlbum, activeTrackDurationMs]);

  // Fetch Official Music Video lazily when Video tab is active
  useEffect(() => {
    if (!connected || centerPanel !== "video" || !activeTrackUri || !activeTrackName) {
      return;
    }
    setVideoError(null);
    setBlockedVideoIds([]);
    const cached = videoCacheRef.current[activeTrackUri];
    if (cached) {
      setVideoData(cached);
      setVideoCandidateIdx(0);
      setVideoLoading(false);
      return;
    }

    let cancelled = false;
    setVideoData(null);
    setVideoCandidateIdx(0);
    setVideoLoading(true);
    void coreApi
      .getSpotifyMusicVideo({
        artist: activeTrackArtists || "Unknown Artist",
        track: activeTrackName,
      })
      .then((res) => {
        if (res.found) {
          videoCacheRef.current[activeTrackUri] = res;
        }
        if (!cancelled) {
          setVideoData(res);
          setVideoCandidateIdx(0);
          setVideoStartSec(Math.floor(localProgressMsRef.current / 1000));
          setVideoReloadKey((k) => k + 1);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setVideoData(null);
          setVideoError(err instanceof Error ? err.message : "Failed to look up YouTube music video");
        }
      })
      .finally(() => {
        if (!cancelled) setVideoLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [connected, centerPanel, activeTrackUri, activeTrackName, activeTrackArtists]);

  // Listen for YouTube embed postMessage errors (100/101/150/153) and auto-failover to next candidate
  useEffect(() => {
    if (centerPanel !== "video") return;
    const onMessage = (ev: MessageEvent) => {
      if (!String(ev.origin || "").includes("youtube")) return;
      let parsed: { event?: string; info?: unknown } | null = null;
      if (typeof ev.data === "string") {
        try {
          parsed = JSON.parse(ev.data) as { event?: string; info?: unknown };
        } catch {
          return;
        }
      } else if (ev.data && typeof ev.data === "object") {
        parsed = ev.data as { event?: string; info?: unknown };
      }
      if (!parsed || parsed.event !== "onError") return;
      const errCode = Number(parsed.info);
      if (![100, 101, 150, 153].includes(errCode)) return;

      const list =
        videoData?.candidates && videoData.candidates.length > 0
          ? videoData.candidates
          : videoData?.found
          ? [
              {
                video_id: videoData.video_id,
                title: videoData.title,
                channel_name: videoData.channel_name,
                embed_url: videoData.embed_url,
                watch_url: videoData.watch_url,
                thumbnail_url: videoData.thumbnail_url,
              },
            ]
          : [];
      const curVid = list[videoCandidateIdx]?.video_id;
      if (!curVid) return;

      setBlockedVideoIds((prev) => {
        const nextBlocked = prev.includes(curVid) ? prev : [...prev, curVid];
        const nextIdx = list.findIndex((c, idx) => idx > videoCandidateIdx && !nextBlocked.includes(c.video_id));
        if (nextIdx >= 0) {
          setVideoCandidateIdx(nextIdx);
          setVideoReloadKey((k) => k + 1);
        }
        return nextBlocked;
      });
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [centerPanel, videoData, videoCandidateIdx]);

  // Load Up Next Queue when Queue tab is open or track changes
  useEffect(() => {
    if (!connected || centerPanel !== "queue") return;
    void loadQueue();
  }, [connected, centerPanel, activeTrackUri, loadQueue]);

  // Compute active synced lyric line index
  const activeLyricIdx = useMemo(() => {
    if (!lyricsData?.synced || !lyricsData.synced_lines.length) return -1;
    const lines = lyricsData.synced_lines;
    const targetMs = localProgressMs + 350;
    let found = -1;
    for (let i = 0; i < lines.length; i += 1) {
      if (lines[i].time_ms <= targetMs) {
        found = i;
      } else {
        break;
      }
    }
    return found;
  }, [lyricsData, localProgressMs]);

  useEffect(() => {
    if (centerPanel !== "lyrics" || !autoScrollLyrics || activeLyricIdx < 0) return;
    const el = lyricLineRefs.current[activeLyricIdx];
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [centerPanel, autoScrollLyrics, activeLyricIdx]);

  // Manual top-bar refresh
  useEffect(() => {
    if (refreshToken > 0 && connected) {
      void Promise.allSettled([loadPlayerState(true), loadDevices(true), loadLibrary(), loadQueue()]);
    }
  }, [refreshToken, connected, loadPlayerState, loadDevices, loadLibrary, loadQueue]);

  // Mutual exclusion: pause Spotify, silence unmuted music video, and pause Hi-Fi Radio when Desk Video starts or Control Bar pauses
  useEffect(() => {
    if (pauseSignal === prevPauseSignalRef.current) return;
    prevPauseSignalRef.current = pauseSignal;
    setRadioPauseSignal((n) => n + 1);
    if (!videoMutedRef.current) {
      setVideoMuted(true);
      setCenterPanel("lyrics");
    }
    if (!connected || !isPlayingRef.current) return;

    suppressStartDetectUntilRef.current = Date.now() + 4500;
    wasPlayingRef.current = false;
    setPlayer((prev) => (prev ? { ...prev, is_playing: false } : prev));
    void coreApi
      .spotifyPlayerControl({ action: "pause" })
      .then(() => {
        window.setTimeout(() => void loadPlayerState(true), 400);
      })
      .catch(() => {
        // Non-fatal if device went idle
      });
  }, [pauseSignal, connected, loadPlayerState]);

  const handleRadioPlaybackStart = useCallback(
    (info: { title: string; subtitle?: string }) => {
      if (!videoMutedRef.current) {
        setVideoMuted(true);
        setCenterPanel("lyrics");
      }
      if (connected && isPlayingRef.current) {
        suppressStartDetectUntilRef.current = Date.now() + 4500;
        wasPlayingRef.current = false;
        setPlayer((prev) => (prev ? { ...prev, is_playing: false } : prev));
        void coreApi
          .spotifyPlayerControl({ action: "pause" })
          .then(() => {
            window.setTimeout(() => void loadPlayerState(true), 400);
          })
          .catch(() => {
            // Non-fatal if device went idle
          });
      }
      onPlaybackStart?.(info);
    },
    [connected, loadPlayerState, onPlaybackStart]
  );

  const handleRadioPlaybackStateChange = useCallback((st: HiFiRadioPlaybackState) => {
    setRadioPlayback(st);
  }, []);

  const handleSaveAndConnect = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setSetupError(null);
    setAuthBusy(true);
    try {
      const trimmedId = clientIdInput.trim();
      if (trimmedId) {
        const updated = await coreApi.saveSpotifyConfig({
          client_id: trimmedId,
          client_secret: clientSecretInput.trim() || undefined,
        });
        setStatus(updated);
      } else if (!status?.configured) {
        setSetupError("Paste your Spotify Client ID from developer.spotify.com/dashboard first.");
        setAuthBusy(false);
        return;
      }

      const authRes = await coreApi.getSpotifyAuthUrl(true);
      const w = 520;
      const h = 720;
      const left = Math.max(0, Math.round(window.screenX + (window.outerWidth - w) / 2));
      const top = Math.max(0, Math.round(window.screenY + (window.outerHeight - h) / 2));
      const popup = window.open(
        authRes.auth_url,
        "credenza-spotify-oauth",
        `popup=yes,width=${w},height=${h},left=${left},top=${top},resizable=yes,scrollbars=yes`
      );
      if (!popup) {
        setSetupError("Popup was blocked by your browser. Allow popups for Credenza or try again.");
        setAuthBusy(false);
      }
    } catch (err) {
      setSetupError(err instanceof Error ? err.message : "Could not initiate Spotify OAuth");
      setAuthBusy(false);
    }
  };

  const handleReconnect = async () => {
    setSetupError(null);
    setAuthBusy(true);
    try {
      const authRes = await coreApi.getSpotifyAuthUrl(true);
      const popup = window.open(
        authRes.auth_url,
        "credenza-spotify-oauth",
        "popup=yes,width=520,height=720,resizable=yes,scrollbars=yes"
      );
      if (!popup) {
        setSetupError("Popup blocked — allow popups for Credenza.");
        setAuthBusy(false);
      }
    } catch (err) {
      setSetupError(err instanceof Error ? err.message : "Could not open Spotify authorization");
      setAuthBusy(false);
    }
  };

  const handleDisconnect = async (clearConfig = false) => {
    try {
      const next = await coreApi.disconnectSpotify(clearConfig);
      setStatus(next);
      setPlayer(null);
      setMadeForYou([]);
      setSelectedMix(null);
      setMixTracks([]);
      setMixTracksRestricted(false);
      setLikedTracks([]);
      setRecentTracks([]);
      setSavedAlbums([]);
      setSelectedAlbum(null);
      setAlbumTracks([]);
      setQueueTracks([]);
      wasPlayingRef.current = false;
      if (clearConfig) {
        setClientIdInput("");
        setClientSecretInput("");
      }
    } catch (err) {
      setPlayerError(err instanceof Error ? err.message : "Failed to disconnect Spotify");
    }
  };

  const preferredDefaultDevice = useMemo(() => findDefaultPreferredDevice(devices), [devices]);

  const resolvePreferredDeviceId = useCallback((): string | undefined => {
    if (selectedDeviceId) {
      const explicit = devices.find((d) => !d.is_restricted && d.id === selectedDeviceId);
      if (explicit?.id) return explicit.id;
    }
    if (player?.is_playing && player?.device?.id) return player.device.id;
    if (preferredDefaultDevice?.id) return preferredDefaultDevice.id;
    if (player?.device?.id) return player.device.id;
    const active = devices.find((d) => d.is_active && d.id);
    if (active?.id) return active.id;
    const first = devices.find((d) => !d.is_restricted && d.id);
    return first?.id || undefined;
  }, [selectedDeviceId, player?.is_playing, player?.device?.id, preferredDefaultDevice, devices]);

  const sendControl = async (
    payload: Parameters<typeof coreApi.spotifyPlayerControl>[0],
    options?: { startingPlayback?: boolean; notifyTitle?: string; notifySubtitle?: string }
  ) => {
    setPlayerError(null);
    setControlBusy(true);
    if (options?.startingPlayback) {
      setRadioPauseSignal((n) => n + 1);
      if (!videoMutedRef.current) {
        setVideoMuted(true);
        setVideoReloadKey((k) => k + 1);
      }
      wasPlayingRef.current = true;
      onPlaybackStart?.({
        title: options.notifyTitle || player?.item?.name || "Spotify",
        subtitle: options.notifySubtitle || player?.item?.artists || player?.device?.name || "",
      });
    }
    try {
      const targetPayload = { ...payload };
      if (!targetPayload.device_id && targetPayload.action === "play") {
        const pref = resolvePreferredDeviceId();
        if (pref) targetPayload.device_id = pref;
      }
      await coreApi.spotifyPlayerControl(targetPayload);
      window.setTimeout(() => void loadPlayerState(true), 350);
      if (targetPayload.action === "transfer") {
        window.setTimeout(() => void loadDevices(true), 450);
      }
    } catch (err) {
      setPlayerError(err instanceof Error ? err.message : "Spotify playback command failed");
    } finally {
      setControlBusy(false);
    }
  };

  const handleTogglePlayPause = () => {
    if (player?.is_playing) {
      suppressStartDetectUntilRef.current = Date.now() + 2500;
      wasPlayingRef.current = false;
      setPlayer((prev) => (prev ? { ...prev, is_playing: false } : prev));
      void sendControl({ action: "pause" });
    } else {
      void sendControl(
        { action: "play" },
        {
          startingPlayback: true,
          notifyTitle: player?.item?.name || "Spotify",
          notifySubtitle: player?.item?.artists || "",
        }
      );
    }
  };

  const handlePlayTrack = (
    track: SpotifyTrackItem,
    index: number,
    contextUri?: string,
    siblingUris?: string[]
  ) => {
    const devId = resolvePreferredDeviceId();
    if (contextUri) {
      void sendControl(
        {
          action: "play",
          device_id: devId,
          context_uri: contextUri,
          offset_position: index,
        },
        { startingPlayback: true, notifyTitle: track.name, notifySubtitle: track.artists }
      );
      return;
    }
    const uris = siblingUris && siblingUris.length > 0 ? siblingUris : [track.uri];
    const startIdx = siblingUris ? Math.max(0, siblingUris.indexOf(track.uri)) : 0;
    void sendControl(
      {
        action: "play",
        device_id: devId,
        uris,
        offset_position: startIdx,
      },
      { startingPlayback: true, notifyTitle: track.name, notifySubtitle: track.artists }
    );
  };

  const handlePlayContext = (uri: string, title: string, subtitle?: string) => {
    const devId = resolvePreferredDeviceId();
    void sendControl(
      { action: "play", device_id: devId, context_uri: uri },
      { startingPlayback: true, notifyTitle: title, notifySubtitle: subtitle }
    );
  };

  const handleVolumeChange = (nextVol: number) => {
    const clamped = Math.max(0, Math.min(100, Math.round(nextVol)));
    setVolumeDraft(clamped);
    if (volumeTimerRef.current) window.clearTimeout(volumeTimerRef.current);
    volumeTimerRef.current = window.setTimeout(() => {
      setVolumeDraft(null);
      void sendControl({ action: "volume", volume_percent: clamped });
    }, 180);
  };

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;
    setSubmittedSearchQuery(q);
    setSearchError(null);
    setSelectedAlbum(null);
    setCollection("search");
    setLibraryLoading(true);
    try {
      const res = await coreApi.searchSpotify(q, 10);
      setSearchResults({
        artists: res.artists || [],
        tracks: res.tracks || [],
        playlists: res.playlists || [],
        albums: res.albums || [],
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Spotify search failed";
      setSearchError(msg);
      setSearchResults({ artists: [], tracks: [], playlists: [], albums: [] });
    } finally {
      setLibraryLoading(false);
    }
  };

  const handlePinMix = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const raw = pinMixUrlInput.trim();
    if (!raw) return;
    setPinMixError(null);
    setPinMixBusy(true);
    try {
      const added = await coreApi.pinSpotifyMix({ url_or_uri: raw });
      setPinMixUrlInput("");
      setShowPinMixForm(false);
      await loadLibrary(true);
      await loadMixTracks(added);
    } catch (err) {
      setPinMixError(err instanceof Error ? err.message : "Could not pin Spotify mix");
    } finally {
      setPinMixBusy(false);
    }
  };

  const handleUnpinMix = async (mixId: string) => {
    try {
      await coreApi.unpinSpotifyMix(mixId);
      if (selectedMix?.id === mixId) {
        setSelectedMix(null);
        setMixTracks([]);
      }
      await loadLibrary(true);
    } catch (err) {
      setPlayerError(err instanceof Error ? err.message : "Could not unpin mix");
    }
  };

  const cycleRepeat = () => {
    const cur = player?.repeat_state || "off";
    const next: "off" | "context" | "track" =
      cur === "off" ? "context" : cur === "context" ? "track" : "off";
    void sendControl({ action: "repeat", repeat: next });
  };

  const handleToggleVideoAudio = () => {
    const nextMuted = !videoMuted;
    setVideoStartSec(Math.floor(localProgressMs / 1000));
    setVideoMuted(nextMuted);
    setVideoReloadKey((k) => k + 1);

    if (!nextMuted && player?.is_playing) {
      suppressStartDetectUntilRef.current = Date.now() + 2500;
      wasPlayingRef.current = false;
      setPlayer((prev) => (prev ? { ...prev, is_playing: false } : prev));
      void coreApi.spotifyPlayerControl({ action: "pause" }).catch(() => {});
    } else if (nextMuted && !player?.is_playing) {
      void sendControl(
        { action: "play" },
        { startingPlayback: true, notifyTitle: activeTrack?.name || "Spotify", notifySubtitle: activeTrack?.artists }
      );
    }
  };

  const handleSyncVideoToTrack = () => {
    setVideoStartSec(Math.floor(localProgressMs / 1000));
    setVideoReloadKey((k) => k + 1);
  };

  const activeTracks = useMemo<SpotifyTrackItem[]>(() => {
    if (collection === "liked") return likedTracks;
    if (collection === "recent") return recentTracks;
    if (collection === "albums") return selectedAlbum ? albumTracks : [];
    if (collection === "search") return searchResults.tracks;
    return mixTracks;
  }, [collection, likedTracks, recentTracks, selectedAlbum, albumTracks, searchResults.tracks, mixTracks]);

  // Seed likedMap from Liked Songs list
  useEffect(() => {
    if (!likedTracks.length) return;
    setLikedMap((prev) => {
      const next = { ...prev };
      let changed = false;
      for (const t of likedTracks) {
        if (t.uri && next[t.uri] !== true) {
          next[t.uri] = true;
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [likedTracks]);

  // Check liked status whenever Now Playing track changes
  useEffect(() => {
    if (!connected || !activeTrackUri || !activeTrackUri.startsWith("spotify:track:")) return;
    if (activeTrackUri in likedMapRef.current) return;
    let cancelled = false;
    void coreApi
      .checkSpotifyLiked([activeTrackUri])
      .then((res) => {
        if (!cancelled && res.liked) {
          setLikedMap((prev) => ({ ...prev, ...res.liked }));
        }
      })
      .catch(() => {
        // Non-fatal
      });
    return () => {
      cancelled = true;
    };
  }, [connected, activeTrackUri]);

  // Batch-check liked status for visible tracklist / queue items not yet cached
  useEffect(() => {
    if (!connected) return;
    const pool = centerPanel === "queue" ? [...activeTracks, ...queueTracks] : activeTracks;
    const missing = pool
      .map((t) => t.uri)
      .filter((u, i, arr) => u.startsWith("spotify:track:") && !(u in likedMapRef.current) && arr.indexOf(u) === i)
      .slice(0, 40);
    if (missing.length === 0) return;

    let cancelled = false;
    void coreApi
      .checkSpotifyLiked(missing)
      .then((res) => {
        if (!cancelled && res.liked) {
          setLikedMap((prev) => ({ ...prev, ...res.liked }));
        }
      })
      .catch(() => {
        // Non-fatal
      });
    return () => {
      cancelled = true;
    };
  }, [connected, centerPanel, activeTracks, queueTracks]);

  const handleToggleLike = async (track: SpotifyTrackItem) => {
    if (!track.uri || !track.uri.startsWith("spotify:track:")) return;
    if (status && status.can_modify_library === false) {
      setPlayerError("Click Reconnect above once to approve Spotify's Like/Save permission.");
      return;
    }
    const prevLiked = Boolean(likedMapRef.current[track.uri]);
    const nextLiked = !prevLiked;

    setLikeBusyUri(track.uri);
    setLikedMap((prev) => ({ ...prev, [track.uri]: nextLiked }));
    if (nextLiked) {
      setLikedTracks((prev) => (prev.some((t) => t.uri === track.uri) ? prev : [track, ...prev]));
    } else {
      setLikedTracks((prev) => prev.filter((t) => t.uri !== track.uri));
    }

    try {
      await coreApi.setSpotifyTrackLiked(track.uri, nextLiked);
      void coreApi
        .getSpotifyLikedTracks(50)
        .then((res) => {
          if (Array.isArray(res.items)) setLikedTracks(res.items);
        })
        .catch(() => {});
    } catch (err) {
      setLikedMap((prev) => ({ ...prev, [track.uri]: prevLiked }));
      if (prevLiked) {
        setLikedTracks((prev) => (prev.some((t) => t.uri === track.uri) ? prev : [track, ...prev]));
      } else {
        setLikedTracks((prev) => prev.filter((t) => t.uri !== track.uri));
      }
      setPlayerError(err instanceof Error ? err.message : "Could not update Spotify Liked Songs");
    } finally {
      setLikeBusyUri(null);
    }
  };

  const currentVolume = volumeDraft ?? player?.device?.volume_percent ?? 60;
  const progressPct =
    player?.duration_ms && player.duration_ms > 0
      ? Math.min(100, Math.max(0, (localProgressMs / player.duration_ms) * 100))
      : 0;

  const spotifyPlaying = Boolean(connected && player?.is_playing);
  const videoCandidates = videoData?.candidates && videoData.candidates.length > 0 ? videoData.candidates : [];
  const activeVideo =
    videoCandidates.length > 0
      ? videoCandidates[videoCandidateIdx % videoCandidates.length]
      : videoData?.found
      ? {
          video_id: videoData.video_id,
          title: videoData.title,
          channel_name: videoData.channel_name,
          embed_url: videoData.embed_url,
          watch_url: videoData.watch_url,
          thumbnail_url: videoData.thumbnail_url,
        }
      : null;
  const allVideosBlocked =
    Boolean(activeVideo) &&
    (videoCandidates.length > 0
      ? videoCandidates.every((c) => blockedVideoIds.includes(c.video_id))
      : Boolean(activeVideo && blockedVideoIds.includes(activeVideo.video_id)));
  const videoEmbedUrl = activeVideo?.embed_url
    ? `${activeVideo.embed_url}?autoplay=1&mute=${videoMuted ? 1 : 0}&start=${Math.max(
        0,
        videoStartSec
      )}&rel=0&modestbranding=1&playsinline=1&enablejsapi=1`
    : "";

  return (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
      {/* Unified Source Switcher: Spotify | Hi-Fi Radio */}
      <div className={`shrink-0 flex items-center justify-between gap-3 px-3.5 py-2 border-b ${theme.borderCls} ${theme.cardBg}`}>
        <div className={`inline-flex items-center p-0.5 rounded-xl border ${theme.borderCls} ${theme.subCardBg}`}>
          <button
            type="button"
            onClick={() => setMusicSource("spotify")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
              musicSource === "spotify"
                ? `${theme.accentSoft} border`
                : `${theme.textMuted} border border-transparent hover:${theme.textPrimary}`
            }`}
          >
            <Disc3 className={`w-3.5 h-3.5 ${spotifyPlaying ? "animate-spin [animation-duration:4s]" : ""}`} />
            <span>Spotify</span>
            {spotifyPlaying && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />}
          </button>

          <button
            type="button"
            onClick={() => setMusicSource("radio")}
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
              musicSource === "radio"
                ? `${theme.accentSoft} border`
                : `${theme.textMuted} border border-transparent hover:${theme.textPrimary}`
            }`}
          >
            <Radio className="w-3.5 h-3.5" />
            <span>Hi-Fi Radio</span>
            {radioPlayback.isPlaying && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />}
            {radioPlayback.isPlaying && (
              <span className={`hidden sm:inline text-[10px] font-medium opacity-85`}>
                · {radioPlayback.shortName}
              </span>
            )}
          </button>
        </div>

        <div className={`text-xs truncate ${theme.textMuted}`}>
          {musicSource === "spotify" && radioPlayback.isPlaying ? (
            <button
              type="button"
              onClick={() => setMusicSource("radio")}
              className={`hover:underline cursor-pointer ${theme.accentText}`}
            >
              Live: {radioPlayback.shortName} — {radioPlayback.title || "Streaming"}
            </button>
          ) : musicSource === "radio" && spotifyPlaying ? (
            <button
              type="button"
              onClick={() => setMusicSource("spotify")}
              className={`hover:underline cursor-pointer ${theme.accentText}`}
            >
              Spotify playing: {activeTrackName || "Track"}
            </button>
          ) : musicSource === "radio" ? (
            <span>15 ad-free audiophile streams · FLAC / 320k AAC</span>
          ) : !connected && !statusLoading ? (
            <span>No Spotify? Switch to Hi-Fi Radio for instant ad-free audio</span>
          ) : null}
        </div>
      </div>

      {/* Persistent Hi-Fi Radio panel (stays mounted so audio continues across sub-tab switches) */}
      <div className={musicSource === "radio" ? "flex-1 min-h-0 flex flex-col overflow-hidden" : "hidden"}>
        <HiFiRadioPanel
          theme={theme}
          isVisible={isVisible && musicSource === "radio"}
          refreshToken={refreshToken}
          pauseSignal={radioPauseSignal}
          duckAudio={duckAudio}
          onPlaybackStart={handleRadioPlaybackStart}
          onPlaybackStateChange={handleRadioPlaybackStateChange}
        />
      </div>

      {/* Spotify workspace / setup branch */}
      <div className={musicSource === "spotify" ? "flex-1 min-h-0 flex overflow-hidden" : "hidden"}>
        {statusLoading ? (
          <div className="flex-1 min-h-0 flex items-center justify-center gap-3 text-base">
            <Loader2 className={`w-6 h-6 animate-spin ${theme.accentText}`} />
            <span className={theme.textSecondary}>Checking Spotify connection...</span>
          </div>
        ) : !connected ? (
          <SpotifySetupCard
            theme={theme}
            status={status}
            redirectUri={redirectUri}
            copiedUri={copiedUri}
            onCopyUri={() => {
              navigator.clipboard?.writeText(redirectUri);
              setCopiedUri(true);
              window.setTimeout(() => setCopiedUri(false), 1600);
            }}
            clientIdInput={clientIdInput}
            onChangeClientId={setClientIdInput}
            clientSecretInput={clientSecretInput}
            onChangeClientSecret={setClientSecretInput}
            showAdvancedSecret={showAdvancedSecret}
            onToggleAdvancedSecret={() => setShowAdvancedSecret((v) => !v)}
            setupError={setupError}
            authBusy={authBusy}
            onSaveAndConnect={(e) => void handleSaveAndConnect(e)}
            onResetConfig={() => void handleDisconnect(true)}
          />
        ) : (
          <div className="flex-1 min-h-0 flex overflow-hidden">
      <SpotifyLeftRail
        theme={theme}
        searchQuery={searchQuery}
        onChangeSearchQuery={setSearchQuery}
        onSubmitSearch={(e) => void handleSearch(e)}
        submittedSearchQuery={submittedSearchQuery}
        searchResultTotalCount={
          searchResults.artists.length + searchResults.albums.length + searchResults.tracks.length
        }
        collection={collection}
        onSelectCollection={(col) => {
          setSelectedAlbum(null);
          setCollection(col);
        }}
        likedCount={likedTracks.length}
        recentCount={recentTracks.length}
        savedAlbumsCount={savedAlbums.length}
        madeForYou={madeForYou}
        selectedMix={selectedMix}
        libraryLoading={libraryLoading}
        showPinMixForm={showPinMixForm}
        onTogglePinMixForm={() => {
          setPinMixError(null);
          setShowPinMixForm((v) => !v);
        }}
        pinMixUrlInput={pinMixUrlInput}
        onChangePinMixUrlInput={setPinMixUrlInput}
        pinMixBusy={pinMixBusy}
        pinMixError={pinMixError}
        onSubmitPinMix={(e) => void handlePinMix(e)}
        onRefreshLibrary={() => void loadLibrary(true)}
        onLoadMixTracks={(mix) => void loadMixTracks(mix)}
        onUnpinMix={(mixId) => void handleUnpinMix(mixId)}
        onPlayContext={handlePlayContext}
      />

      <section className="flex-1 min-w-0 flex flex-col p-3.5 2xl:p-4 overflow-hidden">
        <SpotifyTopStrip
          theme={theme}
          status={status}
          player={player}
          activeDevice={activeDevice}
          devices={devices}
          selectedDeviceId={selectedDeviceId}
          preferredDefaultDevice={preferredDefaultDevice}
          playerError={playerError}
          onDismissPlayerError={() => setPlayerError(null)}
          onFocusDevices={() => {
            if (Date.now() - lastDevicesFetchAtRef.current > 10_000) {
              void loadDevices(false);
            }
          }}
          onSelectDevice={(devId) => {
            setSelectedDeviceId(devId);
            void sendControl({
              action: "transfer",
              device_id: devId,
              play_on_transfer: Boolean(player?.is_playing),
            });
          }}
          onRefreshDevices={() => void loadDevices(true)}
          onReconnect={() => void handleReconnect()}
          onDisconnect={() => void handleDisconnect(false)}
        />

        <div className="flex-1 min-h-0 grid grid-cols-1 xl:grid-cols-12 gap-3.5 pt-3 overflow-hidden">
          <SpotifyPlayerPanel
            theme={theme}
            player={player}
            activeTrack={activeTrack}
            devices={devices}
            preferredDefaultDevice={preferredDefaultDevice}
            localProgressMs={localProgressMs}
            progressPct={progressPct}
            currentVolume={currentVolume}
            controlBusy={controlBusy}
            likedMap={likedMap}
            likeBusyUri={likeBusyUri}
            onToggleLike={(tr) => void handleToggleLike(tr)}
            onSeekMs={(nextMs) => {
              setLocalProgressMs(nextMs);
              void sendControl({ action: "seek", position_ms: nextMs });
            }}
            onToggleShuffle={() => void sendControl({ action: "shuffle", shuffle: !player?.shuffle_state })}
            onPrevious={() =>
              void sendControl(
                { action: "previous" },
                { startingPlayback: true, notifyTitle: "Spotify", notifySubtitle: "Previous track" }
              )
            }
            onTogglePlayPause={handleTogglePlayPause}
            onNext={() =>
              void sendControl(
                { action: "next" },
                { startingPlayback: true, notifyTitle: "Spotify", notifySubtitle: "Next track" }
              )
            }
            onCycleRepeat={cycleRepeat}
            onChangeVolume={handleVolumeChange}
          />

          <SpotifyCenterStage
            theme={theme}
            centerPanel={centerPanel}
            onSelectCenterPanel={setCenterPanel}
            activeTrack={activeTrack}
            lyricsData={lyricsData}
            lyricsLoading={lyricsLoading}
            autoScrollLyrics={autoScrollLyrics}
            onToggleAutoScrollLyrics={() => setAutoScrollLyrics((v) => !v)}
            activeLyricIdx={activeLyricIdx}
            lyricLineRefs={lyricLineRefs}
            onSeekMs={(ms) => {
              setLocalProgressMs(ms);
              void sendControl({ action: "seek", position_ms: ms });
            }}
            activeVideo={activeVideo}
            videoCandidates={videoCandidates}
            videoCandidateIdx={videoCandidateIdx}
            videoLoading={videoLoading}
            videoError={videoError}
            allVideosBlocked={allVideosBlocked}
            videoEmbedUrl={videoEmbedUrl}
            videoReloadKey={videoReloadKey}
            videoMuted={videoMuted}
            localProgressMs={localProgressMs}
            videoIframeRef={videoIframeRef}
            onNextVideoCandidate={() => {
              setVideoCandidateIdx((i) => (i + 1) % videoCandidates.length);
              setVideoReloadKey((k) => k + 1);
            }}
            onSyncVideoToTrack={handleSyncVideoToTrack}
            onToggleVideoAudio={handleToggleVideoAudio}
            onRetryVideoEmbed={() => {
              setBlockedVideoIds([]);
              setVideoCandidateIdx(0);
              setVideoReloadKey((k) => k + 1);
            }}
            queueTracks={queueTracks}
            queueLoading={queueLoading}
            onRefreshQueue={() => void loadQueue()}
            likedMap={likedMap}
            likeBusyUri={likeBusyUri}
            onToggleLike={(tr) => void handleToggleLike(tr)}
            onPlayTrack={handlePlayTrack}
          />
        </div>
      </section>

      <SpotifyBrowseRail
        theme={theme}
        collection={collection}
        selectedMix={selectedMix}
        mixTracksRestricted={mixTracksRestricted}
        selectedAlbum={selectedAlbum}
        onClearSelectedAlbum={() => setSelectedAlbum(null)}
        savedAlbums={savedAlbums}
        onOpenAlbum={(al) => void openAlbum(al)}
        submittedSearchQuery={submittedSearchQuery}
        searchError={searchError}
        searchResults={searchResults}
        activeTracks={activeTracks}
        activeTrackUri={activeTrackUri}
        libraryLoading={libraryLoading}
        onRefreshLibrary={() => void loadLibrary(true)}
        onPlayContext={handlePlayContext}
        onPlayTrack={handlePlayTrack}
        likedMap={likedMap}
        likeBusyUri={likeBusyUri}
        onToggleLike={(tr) => void handleToggleLike(tr)}
      />
          </div>
        )}
      </div>
    </div>
  );
};
