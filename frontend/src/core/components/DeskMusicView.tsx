import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  Clock,
  Copy,
  Disc3,
  ExternalLink,
  FileText,
  Film,
  Heart,
  Laptop,
  ListMusic,
  Loader2,
  LogOut,
  Music,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Repeat,
  Repeat1,
  Search,
  Shuffle,
  SkipBack,
  SkipForward,
  Smartphone,
  Speaker,
  Sparkles,
  Unplug,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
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
import type { DeskVideoTheme } from "./DeskVideoView";

export interface DeskMusicViewProps {
  theme: DeskVideoTheme;
  isVisible: boolean;
  refreshToken?: number;
  pauseSignal?: number;
  onPlaybackStart?: (info: { title: string; subtitle?: string }) => void;
  onPlaybackStateChange?: (state: {
    connected: boolean;
    isPlaying: boolean;
    title: string;
    subtitle: string;
  }) => void;
}

type LibraryCollection = "made_for_you" | "liked" | "recent" | "albums" | "search";
type CenterPanelTab = "lyrics" | "video" | "queue";

function formatMs(ms?: number | null): string {
  const safe = Math.max(0, Math.floor((ms || 0) / 1000));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function DeviceIcon({ type }: { type?: string }) {
  const norm = (type || "").toLowerCase();
  if (norm.includes("phone") || norm.includes("tablet")) {
    return <Smartphone className="w-4 h-4 shrink-0" />;
  }
  if (norm.includes("speaker") || norm.includes("cast") || norm.includes("avr") || norm.includes("tv")) {
    return <Speaker className="w-4 h-4 shrink-0" />;
  }
  return <Laptop className="w-4 h-4 shrink-0" />;
}

export const DeskMusicView: React.FC<DeskMusicViewProps> = ({
  theme,
  isVisible,
  refreshToken = 0,
  pauseSignal = 0,
  onPlaybackStart,
  onPlaybackStateChange,
}) => {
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
  const redirectUri = status?.redirect_uri || "http://127.0.0.1:8080/api/system/spotify/callback";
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
    onPlaybackStateChange?.({
      connected,
      isPlaying: Boolean(player?.is_playing),
      title: player?.item?.name || "",
      subtitle: player?.item?.artists || player?.device?.name || "",
    });
  }, [connected, player?.is_playing, player?.item?.name, player?.item?.artists, player?.device?.name, onPlaybackStateChange]);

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

  // Fetch Official Music Video lazily when Video tab is active (never cancel on 3s player poll!)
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

  // Mutual exclusion: pause Spotify (and silence unmuted music video) when Desk Video starts playing
  useEffect(() => {
    if (pauseSignal === prevPauseSignalRef.current) return;
    prevPauseSignalRef.current = pauseSignal;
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

  const resolvePreferredDeviceId = useCallback((): string | undefined => {
    if (player?.device?.id) return player.device.id;
    const active = devices.find((d) => d.is_active && d.id);
    if (active?.id) return active.id;
    const first = devices.find((d) => !d.is_restricted && d.id);
    return first?.id || undefined;
  }, [player?.device?.id, devices]);

  const sendControl = async (
    payload: Parameters<typeof coreApi.spotifyPlayerControl>[0],
    options?: { startingPlayback?: boolean; notifyTitle?: string; notifySubtitle?: string }
  ) => {
    setPlayerError(null);
    setControlBusy(true);
    if (options?.startingPlayback) {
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

  if (statusLoading) {
    return (
      <div className="flex-1 min-h-0 flex items-center justify-center gap-3 text-base">
        <Loader2 className={`w-6 h-6 animate-spin ${theme.accentText}`} />
        <span className={theme.textSecondary}>Checking Spotify connection...</span>
      </div>
    );
  }

  // ==================== OAUTH SETUP SCREEN ====================
  if (!connected) {
    return (
      <div className="flex-1 min-h-0 overflow-y-auto p-5 flex items-center justify-center">
        <div className="w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* LEFT: 3-STEP DEVELOPER GUIDE */}
          <section
            className={`lg:col-span-6 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-6 flex flex-col justify-between gap-4`}
          >
            <div className="space-y-3">
              <div className="flex items-center gap-2.5">
                <span className="p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-300">
                  <Music className="w-6 h-6" />
                </span>
                <div>
                  <h2 className={`text-xl font-bold ${theme.textPrimary}`}>Connect Spotify via OAuth</h2>
                  <p className={`text-sm ${theme.textMuted}`}>
                    1-minute PKCE setup — keeps playing when you switch Desk, Map, or other tabs
                  </p>
                </div>
              </div>

              <ol className={`space-y-3 text-sm pt-2 ${theme.textSecondary}`}>
                <li className="flex gap-3">
                  <span className="w-6 h-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
                    1
                  </span>
                  <div>
                    Open the{" "}
                    <a
                      href="https://developer.spotify.com/dashboard"
                      target="_blank"
                      rel="noreferrer"
                      className="text-emerald-400 font-semibold hover:underline inline-flex items-center gap-1"
                    >
                      Spotify Developer Dashboard <ExternalLink className="w-3.5 h-3.5" />
                    </a>{" "}
                    and click <span className={`font-semibold ${theme.textPrimary}`}>Create app</span>.
                  </div>
                </li>
                <li className="flex gap-3">
                  <span className="w-6 h-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
                    2
                  </span>
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div>
                      Add this exact <span className={`font-semibold ${theme.textPrimary}`}>Redirect URI</span> (Spotify requires{" "}
                      <code className="text-emerald-300">127.0.0.1</code>) and check{" "}
                      <span className={`font-semibold ${theme.textPrimary}`}>Web API</span>:
                    </div>
                    <div className={`flex items-center gap-2 p-2 rounded-lg border ${theme.subCardBg} ${theme.borderCls}`}>
                      <code className="text-xs text-emerald-300 truncate flex-1 select-all">{redirectUri}</code>
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard?.writeText(redirectUri);
                          setCopiedUri(true);
                          window.setTimeout(() => setCopiedUri(false), 1600);
                        }}
                        className={`px-2.5 py-1 rounded border text-xs font-semibold inline-flex items-center gap-1 shrink-0 ${theme.badgeCls}`}
                      >
                        {copiedUri ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                        {copiedUri ? "Copied" : "Copy"}
                      </button>
                    </div>
                  </div>
                </li>
                <li className="flex gap-3">
                  <span className="w-6 h-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
                    3
                  </span>
                  <div>
                    Copy your <span className={`font-semibold ${theme.textPrimary}`}>Client ID</span> from App Settings, paste it on the right, and click{" "}
                    <span className="text-emerald-300 font-semibold">Connect with Spotify</span>.
                  </div>
                </li>
              </ol>
            </div>

            <div className={`text-xs pt-3 border-t ${theme.dividerCls} ${theme.textMuted}`}>
              Tip: Lossless streaming quality is configured inside Spotify Desktop → Settings → Audio Quality and applies automatically when controlling playback here.
            </div>
          </section>

          {/* RIGHT: CREDENTIALS & CONNECT ACTION */}
          <section
            className={`lg:col-span-6 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-6 flex flex-col justify-between gap-4`}
          >
            <form onSubmit={(e) => void handleSaveAndConnect(e)} className="space-y-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className={`text-lg font-bold ${theme.textPrimary}`}>Spotify App Credentials</h3>
                {status?.configured && (
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-500/15 border border-emerald-500/40 text-emerald-300">
                    Client ID saved ({status.client_id_masked})
                  </span>
                )}
              </div>

              <div className="space-y-1.5">
                <label className={`block text-sm font-semibold ${theme.textSecondary}`}>
                  Spotify Client ID
                </label>
                <input
                  type="text"
                  value={clientIdInput}
                  onChange={(e) => setClientIdInput(e.target.value)}
                  placeholder={
                    status?.configured
                      ? `Saved (${status.client_id_masked}) — leave blank to keep`
                      : "e.g. 8f3a91c2b0e44..."
                  }
                  className={`w-full px-3.5 py-2.5 rounded-xl border text-base focus:outline-none select-text ${theme.inputBg}`}
                />
              </div>

              <div>
                <button
                  type="button"
                  onClick={() => setShowAdvancedSecret((v) => !v)}
                  className={`text-xs font-semibold hover:underline ${theme.textMuted}`}
                >
                  {showAdvancedSecret ? "Hide optional Client Secret" : "+ Optional Client Secret (not needed for PKCE)"}
                </button>
                {showAdvancedSecret && (
                  <div className="mt-2 space-y-1">
                    <input
                      type="password"
                      value={clientSecretInput}
                      onChange={(e) => setClientSecretInput(e.target.value)}
                      placeholder={status?.has_client_secret ? "Saved — enter new secret to replace" : "Optional Client Secret"}
                      className={`w-full px-3.5 py-2 rounded-xl border text-sm focus:outline-none select-text ${theme.inputBg}`}
                    />
                  </div>
                )}
              </div>

              {setupError && (
                <div className="p-3 rounded-xl border border-rose-500/40 bg-rose-500/15 text-rose-200 text-sm">
                  {setupError}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="submit"
                  disabled={authBusy}
                  className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-extrabold text-base transition disabled:opacity-60"
                >
                  {authBusy ? <Loader2 className="w-5 h-5 animate-spin" /> : <Music className="w-5 h-5" />}
                  {status?.configured && !clientIdInput.trim() ? "Connect with Spotify" : "Save & Connect with Spotify"}
                </button>
                {status?.configured && (
                  <button
                    type="button"
                    onClick={() => void handleDisconnect(true)}
                    className={`px-3.5 py-3 rounded-xl border text-sm font-semibold hover:text-rose-300 ${theme.badgeCls}`}
                    title="Clear saved Client ID"
                  >
                    Reset
                  </button>
                )}
              </div>
            </form>

            <div className={`text-xs ${theme.textMuted}`}>
              Tokens stay stored locally in Credenza SQLite (`stockpicker.db`) and refresh automatically.
            </div>
          </section>
        </div>
      </div>
    );
  }

  // ==================== CONNECTED SPOTIFY COCKPIT ====================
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
    <div className="flex-1 min-h-0 flex overflow-hidden">
      {/* 1. LEFT RAIL: UNIFIED NAVIGATION + MADE FOR YOU */}
      <aside
        className={`w-[300px] xl:w-[350px] 2xl:w-[410px] shrink-0 border-r ${theme.borderCls} ${theme.cardBg} flex flex-col min-h-0`}
      >
        <div className={`p-3.5 border-b ${theme.dividerCls} space-y-2.5`}>
          <form onSubmit={(e) => void handleSearch(e)} className="flex items-center gap-2">
            <div className="relative flex-1 min-w-0">
              <Search className={`w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 ${theme.textMuted}`} />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search Spotify..."
                className={`w-full pl-9 pr-3 py-2 rounded-xl border text-base focus:outline-none select-text ${theme.inputBg}`}
              />
            </div>
            <button
              type="submit"
              className="px-3.5 py-2 rounded-xl bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 text-sm font-bold hover:bg-emerald-500/30"
            >
              Go
            </button>
          </form>

          {/* UNIFIED VERTICAL NAV LIST */}
          <nav className="space-y-1.5">
            <button
              type="button"
              onClick={() => {
                setSelectedAlbum(null);
                setCollection("liked");
              }}
              className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
                collection === "liked"
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
              }`}
            >
              <span className="inline-flex items-center gap-2.5">
                <Heart className={`w-5 h-5 ${collection === "liked" ? "text-emerald-300 fill-emerald-300" : "text-rose-400"}`} />
                Liked Songs
              </span>
              <span className={`text-sm tabular-nums ${theme.textMuted}`}>{likedTracks.length}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setSelectedAlbum(null);
                setCollection("recent");
              }}
              className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
                collection === "recent"
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
              }`}
            >
              <span className="inline-flex items-center gap-2.5">
                <Clock className="w-5 h-5 text-sky-400" />
                Recently Played
              </span>
              <span className={`text-sm tabular-nums ${theme.textMuted}`}>{recentTracks.length}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setSelectedAlbum(null);
                setCollection("albums");
              }}
              className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
                collection === "albums"
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
              }`}
            >
              <span className="inline-flex items-center gap-2.5">
                <Disc3 className="w-5 h-5 text-violet-400" />
                Saved Albums
              </span>
              <span className={`text-sm tabular-nums ${theme.textMuted}`}>{savedAlbums.length}</span>
            </button>

            {submittedSearchQuery && (
              <button
                type="button"
                onClick={() => {
                  setSelectedAlbum(null);
                  setCollection("search");
                }}
                className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
                  collection === "search"
                    ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                    : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
                }`}
              >
                <span className="inline-flex items-center gap-2.5 min-w-0">
                  <Search className="w-5 h-5 text-emerald-400 shrink-0" />
                  <span className="truncate">"{submittedSearchQuery}"</span>
                </span>
                <span className={`text-sm tabular-nums ${theme.textMuted}`}>
                  {searchResults.artists.length + searchResults.albums.length + searchResults.tracks.length}
                </span>
              </button>
            )}
          </nav>
        </div>

        {/* MADE FOR YOU HEADER + PIN MIX DRAWER + LIST */}
        <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex items-center justify-between gap-1`}>
          <span className={`inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider ${theme.textMuted}`}>
            <Sparkles className="w-4 h-4 text-emerald-400" />
            Made For You ({madeForYou.length})
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                setPinMixError(null);
                setShowPinMixForm((v) => !v);
              }}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-xs font-bold ${
                showPinMixForm ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200" : theme.badgeCls
              }`}
              title="Pin your Discover Weekly / Daily Mix / Daylist Spotify URL"
            >
              <Plus className="w-3.5 h-3.5" /> Pin
            </button>
            <button
              type="button"
              onClick={() => void loadLibrary(true)}
              disabled={libraryLoading}
              className={`p-1.5 rounded-lg border ${theme.badgeCls}`}
              title="Refresh Made For You & library"
            >
              <RefreshCw className={`w-4 h-4 ${libraryLoading ? "animate-spin text-emerald-400" : ""}`} />
            </button>
          </div>
        </div>

        {showPinMixForm && (
          <form onSubmit={(e) => void handlePinMix(e)} className={`p-2.5 border-b ${theme.dividerCls} space-y-1.5`}>
            <div className="flex items-center gap-1.5">
              <input
                type="text"
                value={pinMixUrlInput}
                onChange={(e) => setPinMixUrlInput(e.target.value)}
                placeholder="Paste Spotify mix URL or URI..."
                className={`flex-1 min-w-0 px-2.5 py-1.5 rounded-lg border text-sm focus:outline-none select-text ${theme.inputBg}`}
              />
              <button
                type="submit"
                disabled={pinMixBusy || !pinMixUrlInput.trim()}
                className="px-3 py-1.5 rounded-lg bg-emerald-500 text-slate-950 text-xs font-extrabold disabled:opacity-50 shrink-0"
              >
                {pinMixBusy ? "..." : "Add"}
              </button>
            </div>
            {pinMixError && <div className="text-xs text-rose-300">{pinMixError}</div>}
          </form>
        )}

        <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1.5">
          {madeForYou.length === 0 ? (
            <div className={`text-sm text-center py-5 px-3 space-y-2 ${theme.textMuted}`}>
              <p>
                {libraryLoading
                  ? "Checking your Spotify library for Made For You mixes..."
                  : "Only your own Spotify mixes show here."}
              </p>
              {!libraryLoading && (
                <p className="text-xs opacity-85 leading-relaxed">
                  Click <span className="font-semibold text-emerald-300">+</span> on Discover Weekly / Daily Mix in Spotify, or hit <span className="font-semibold text-emerald-300">+ Pin</span> above and paste its link.
                </p>
              )}
            </div>
          ) : (
            madeForYou.map((mix) => {
              const selected = collection === "made_for_you" && selectedMix?.id === mix.id;
              return (
                <div
                  key={mix.id}
                  className={`group flex items-center gap-2 p-2 rounded-xl border transition ${
                    selected
                      ? "bg-emerald-500/15 border-emerald-500/45"
                      : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => void loadMixTracks(mix)}
                    className="flex-1 min-w-0 flex items-center gap-2.5 text-left"
                  >
                    {mix.image_url ? (
                      <img src={mix.image_url} alt={mix.name} className="w-11 h-11 rounded-lg object-cover shrink-0" />
                    ) : (
                      <div className={`w-11 h-11 rounded-lg border flex items-center justify-center shrink-0 ${theme.badgeCls}`}>
                        <Sparkles className="w-5 h-5 text-emerald-400" />
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className={`text-base font-bold truncate ${selected ? "text-emerald-200" : theme.textPrimary}`}>
                        {mix.name}
                      </div>
                      <div className={`text-xs truncate ${theme.textMuted}`}>
                        {mix.track_count > 0 ? `${mix.track_count} tracks` : mix.pinned ? "Pinned Mix" : mix.owner || "Made For You"}
                      </div>
                    </div>
                  </button>
                  {mix.pinned && (
                    <button
                      type="button"
                      onClick={() => void handleUnpinMix(mix.id)}
                      className={`p-1.5 rounded-lg border opacity-0 group-hover:opacity-100 hover:text-rose-300 transition shrink-0 ${theme.badgeCls}`}
                      title={`Unpin ${mix.name}`}
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handlePlayContext(mix.uri, mix.name, "Made For You")}
                    className="p-2 rounded-lg bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 opacity-75 group-hover:opacity-100 hover:bg-emerald-500 hover:text-slate-950 transition shrink-0"
                    title={`Play ${mix.name}`}
                  >
                    <Play className="w-4 h-4 fill-current" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </aside>

      {/* 2. CENTER STAGE: TOP STRIP + DUAL-PANE (PLAYER | LYRICS / VIDEO / QUEUE) */}
      <section className="flex-1 min-w-0 flex flex-col p-3.5 2xl:p-4 overflow-hidden">
        {/* TOP ACCOUNT, QUALITY INFO & DEVICE STRIP */}
        <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <span className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 text-sm font-bold">
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
              {status?.user_display_name || "Spotify Connected"}
              {status?.is_premium ? " · Premium" : status?.user_product ? ` · ${status.user_product}` : ""}
            </span>

            <div className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-sm ${theme.badgeCls}`}>
              <DeviceIcon type={activeDevice?.type} />
              <select
                value={activeDevice?.id || ""}
                onFocus={() => {
                  if (Date.now() - lastDevicesFetchAtRef.current > 10_000) {
                    void loadDevices(false);
                  }
                }}
                onChange={(e) => {
                  const devId = e.target.value;
                  if (devId) {
                    void sendControl({ action: "transfer", device_id: devId, play_on_transfer: Boolean(player?.is_playing) });
                  }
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
                onClick={() => void loadDevices(true)}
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
              onClick={() => void handleReconnect()}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold hover:brightness-125 ${theme.badgeCls}`}
              title="Re-authorize Spotify OAuth"
            >
              <Unplug className="w-4 h-4" /> Reconnect
            </button>
            <button
              type="button"
              onClick={() => void handleDisconnect(false)}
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
            <button type="button" onClick={() => setPlayerError(null)} className="font-bold hover:underline shrink-0">
              Dismiss
            </button>
          </div>
        )}

        {/* DUAL-PANE MAIN BODY */}
        <div className="flex-1 min-h-0 grid grid-cols-1 xl:grid-cols-12 gap-3.5 pt-3 overflow-hidden">
          {/* CENTER-LEFT PANE: FULL-BLEED TRANSLUCENT ARTWORK + LARGE TEXT & CONTROLS */}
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
              {/* TOP BADGE + LIKE + OPEN ROW */}
              <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
                <span className="px-3 py-1 rounded-full text-xs 2xl:text-sm font-extrabold uppercase tracking-wide bg-emerald-500/25 border border-emerald-400/50 text-emerald-200 backdrop-blur-sm">
                  {player?.is_playing ? "Playing on Spotify" : activeTrack ? "Paused" : "Ready"}
                </span>

                <div className="flex items-center gap-2">
                  {activeTrack && activeTrack.uri.startsWith("spotify:track:") && (
                    <button
                      type="button"
                      onClick={() => void handleToggleLike(activeTrack)}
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
                        className={`w-4 h-4 ${
                          likedMap[activeTrack.uri] ? "fill-rose-400 text-rose-400" : ""
                        }`}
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
                    (devices.length > 0 ? `Ready on ${devices[0].name}` : "Open Spotify app on any device")}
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
                      const nextMs = Math.round(pct * player.duration_ms);
                      setLocalProgressMs(nextMs);
                      void sendControl({ action: "seek", position_ms: nextMs });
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
                      onClick={() => void sendControl({ action: "shuffle", shuffle: !player?.shuffle_state })}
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
                      onClick={() =>
                        void sendControl(
                          { action: "previous" },
                          { startingPlayback: true, notifyTitle: "Spotify", notifySubtitle: "Previous track" }
                        )
                      }
                      disabled={controlBusy}
                      className="p-3 rounded-xl border border-white/20 bg-slate-900/60 text-slate-100 hover:bg-slate-800/80 backdrop-blur-sm transition"
                      title="Previous track"
                    >
                      <SkipBack className="w-5 h-5" />
                    </button>
                    <button
                      type="button"
                      onClick={handleTogglePlayPause}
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
                      onClick={() =>
                        void sendControl(
                          { action: "next" },
                          { startingPlayback: true, notifyTitle: "Spotify", notifySubtitle: "Next track" }
                        )
                      }
                      disabled={controlBusy}
                      className="p-3 rounded-xl border border-white/20 bg-slate-900/60 text-slate-100 hover:bg-slate-800/80 backdrop-blur-sm transition"
                      title="Next track"
                    >
                      <SkipForward className="w-5 h-5" />
                    </button>
                    <button
                      type="button"
                      onClick={cycleRepeat}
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
                      onClick={() => handleVolumeChange(currentVolume > 0 ? 0 : 60)}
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
                      onChange={(e) => handleVolumeChange(Number(e.target.value))}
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

          {/* CENTER-RIGHT PANE: LYRICS | MUSIC VIDEO (MUTED DEFAULT) | QUEUE */}
          <div
            className={`xl:col-span-7 ${theme.subCardBg} border ${theme.borderCls} rounded-2xl flex flex-col min-h-0 overflow-hidden`}
          >
            {/* PANEL TAB BAR */}
            <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex items-center justify-between gap-2 shrink-0`}>
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setCenterPanel("lyrics")}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl border text-sm 2xl:text-base font-bold transition ${
                    centerPanel === "lyrics"
                      ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                      : `${theme.badgeCls} opacity-80 hover:opacity-100`
                  }`}
                >
                  <FileText className="w-4 h-4" /> Lyrics
                </button>
                <button
                  type="button"
                  onClick={() => setCenterPanel("video")}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl border text-sm 2xl:text-base font-bold transition ${
                    centerPanel === "video"
                      ? "bg-violet-500/20 border-violet-500/45 text-violet-200"
                      : `${theme.badgeCls} opacity-80 hover:opacity-100`
                  }`}
                >
                  <Film className="w-4 h-4" /> Music Video
                </button>
                <button
                  type="button"
                  onClick={() => setCenterPanel("queue")}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl border text-sm 2xl:text-base font-bold transition ${
                    centerPanel === "queue"
                      ? "bg-sky-500/20 border-sky-500/45 text-sky-200"
                      : `${theme.badgeCls} opacity-80 hover:opacity-100`
                  }`}
                >
                  <ListMusic className="w-4 h-4" /> Up Next ({queueTracks.length})
                </button>
              </div>

              {centerPanel === "lyrics" && lyricsData?.synced && (
                <button
                  type="button"
                  onClick={() => setAutoScrollLyrics((v) => !v)}
                  className={`px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold transition ${
                    autoScrollLyrics ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300" : theme.badgeCls
                  }`}
                  title="Toggle auto-scrolling with track playback"
                >
                  {autoScrollLyrics ? "Sync Scroll: ON" : "Sync Scroll: OFF"}
                </button>
              )}

              {centerPanel === "queue" && (
                <button
                  type="button"
                  onClick={() => void loadQueue()}
                  disabled={queueLoading}
                  className={`p-2 rounded-xl border ${theme.badgeCls}`}
                  title="Refresh Spotify queue"
                >
                  <RefreshCw className={`w-4 h-4 ${queueLoading ? "animate-spin text-sky-400" : ""}`} />
                </button>
              )}
            </div>

            {/* PANEL BODY */}
            {centerPanel === "lyrics" ? (
              <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-2">
                {!activeTrack ? (
                  <div className={`h-full flex items-center justify-center text-base ${theme.textMuted}`}>
                    Play a track on Spotify to view live synced lyrics.
                  </div>
                ) : lyricsLoading ? (
                  <div className={`h-full flex items-center justify-center gap-2.5 text-base ${theme.textMuted}`}>
                    <Loader2 className="w-5 h-5 animate-spin text-emerald-400" />
                    Finding lyrics for {activeTrack.name}...
                  </div>
                ) : !lyricsData?.found ? (
                  <div className={`h-full flex flex-col items-center justify-center text-center gap-2 px-4 ${theme.textMuted}`}>
                    <FileText className="w-10 h-10 opacity-40" />
                    <div className="text-base font-semibold">No lyrics found for "{activeTrack.name}"</div>
                  </div>
                ) : lyricsData.instrumental ? (
                  <div className={`h-full flex flex-col items-center justify-center text-center gap-2 ${theme.textMuted}`}>
                    <Music className="w-10 h-10 opacity-50 text-emerald-400" />
                    <div className="text-base font-semibold">Instrumental Track</div>
                  </div>
                ) : lyricsData.synced && lyricsData.synced_lines.length > 0 ? (
                  <div className="space-y-2 py-2">
                    <div className={`text-xs font-bold uppercase tracking-wider pb-2 ${theme.textMuted}`}>
                      Synced Lyrics · Click any line to seek
                    </div>
                    {lyricsData.synced_lines.map((line, idx) => {
                      const isActive = idx === activeLyricIdx;
                      const isPast = activeLyricIdx >= 0 && idx < activeLyricIdx;
                      return (
                        <button
                          key={`${line.time_ms}-${idx}`}
                          ref={(el) => {
                            lyricLineRefs.current[idx] = el;
                          }}
                          type="button"
                          onClick={() => {
                            setLocalProgressMs(line.time_ms);
                            void sendControl({ action: "seek", position_ms: line.time_ms });
                          }}
                          className={`w-full text-left px-3.5 py-2 rounded-xl transition block ${
                            isActive
                              ? "bg-emerald-500/15 text-emerald-200 text-2xl 2xl:text-3xl font-black"
                              : isPast
                              ? `${theme.textMuted} text-base 2xl:text-lg opacity-60 hover:opacity-100`
                              : `${theme.textSecondary} text-base 2xl:text-lg font-medium hover:brightness-125`
                          }`}
                        >
                          {line.text || "♪"}
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    <span className={`inline-block px-2.5 py-0.5 rounded text-xs font-bold uppercase ${theme.tagCls}`}>
                      Unsynced Lyrics
                    </span>
                    <pre className={`whitespace-pre-wrap font-sans text-base 2xl:text-lg leading-relaxed ${theme.textSecondary}`}>
                      {lyricsData.plain_lyrics}
                    </pre>
                  </div>
                )}
              </div>
            ) : centerPanel === "video" ? (
              <div className="flex-1 min-h-0 flex flex-col">
                <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex flex-wrap items-center justify-between gap-2 shrink-0`}>
                  <div className="min-w-0 flex-1">
                    <div className={`text-sm 2xl:text-base font-bold truncate ${theme.textPrimary}`}>
                      {activeVideo ? activeVideo.title : activeTrack ? `Music Video · ${activeTrack.name}` : "Music Video"}
                    </div>
                    {activeVideo?.channel_name && (
                      <div className={`text-xs 2xl:text-sm truncate ${theme.textMuted}`}>{activeVideo.channel_name}</div>
                    )}
                  </div>

                  {activeVideo && (
                    <div className="flex items-center gap-2 shrink-0">
                      {videoCandidates.length > 1 && (
                        <button
                          type="button"
                          onClick={() => {
                            setVideoCandidateIdx((i) => (i + 1) % videoCandidates.length);
                            setVideoReloadKey((k) => k + 1);
                          }}
                          className={`px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold hover:brightness-125 ${theme.badgeCls}`}
                          title="Try alternate YouTube music video match"
                        >
                          Next ({(videoCandidateIdx % videoCandidates.length) + 1}/{videoCandidates.length})
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={handleSyncVideoToTrack}
                        className={`px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold hover:brightness-125 ${theme.badgeCls}`}
                        title={`Jump video to ${formatMs(localProgressMs)}`}
                      >
                        Sync {formatMs(localProgressMs)}
                      </button>
                      <button
                        type="button"
                        onClick={handleToggleVideoAudio}
                        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold transition ${
                          videoMuted
                            ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                            : "bg-violet-500/20 border-violet-500/45 text-violet-200"
                        }`}
                        title={
                          videoMuted
                            ? "Video is muted so Spotify Lossless audio plays. Click to switch to Video Audio (pauses Spotify)."
                            : "Playing YouTube video audio. Click to mute video & resume Spotify."
                        }
                      >
                        {videoMuted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
                        {videoMuted ? "Muted (Spotify Audio)" : "Video Audio"}
                      </button>
                      {activeVideo.watch_url && (
                        <a
                          href={activeVideo.watch_url}
                          target="_blank"
                          rel="noreferrer"
                          className={`p-2 rounded-xl border hover:brightness-125 ${theme.badgeCls}`}
                          title="Open on YouTube"
                        >
                          <ExternalLink className="w-4 h-4" />
                        </a>
                      )}
                    </div>
                  )}
                </div>

                <div className="flex-1 min-h-0 bg-black flex items-center justify-center relative">
                  {!activeTrack ? (
                    <div className={`text-base ${theme.textMuted}`}>
                      Play a track on Spotify to watch its Official Music Video.
                    </div>
                  ) : videoLoading ? (
                    <div className="flex items-center gap-2.5 text-base text-slate-300">
                      <Loader2 className="w-6 h-6 animate-spin text-violet-400" />
                      Finding official music video...
                    </div>
                  ) : videoError ? (
                    <div className="text-center px-6 space-y-2 text-rose-300">
                      <Film className="w-10 h-10 mx-auto opacity-75" />
                      <div className="text-base font-semibold">{videoError}</div>
                    </div>
                  ) : allVideosBlocked && activeVideo ? (
                    <div className="w-full h-full relative flex items-center justify-center p-5">
                      {activeVideo.thumbnail_url && (
                        <img
                          src={activeVideo.thumbnail_url}
                          alt={activeVideo.title}
                          className="absolute inset-0 w-full h-full object-cover opacity-25 blur-sm"
                        />
                      )}
                      <div className="relative z-10 max-w-md rounded-2xl border border-white/15 bg-slate-950/85 p-5 text-center space-y-3 shadow-2xl">
                        <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
                          YouTube Embed Restricted
                        </div>
                        <div className="text-base font-bold text-slate-100 line-clamp-2">{activeVideo.title}</div>
                        <p className="text-sm text-slate-400">
                          The label restricted embedded playback for the matched YouTube videos on this track.
                        </p>
                        <div className="flex items-center justify-center gap-2">
                          <a
                            href={activeVideo.watch_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-500 hover:bg-rose-400 text-white text-sm font-bold"
                          >
                            <ExternalLink className="w-4 h-4" /> Watch on YouTube
                          </a>
                          <button
                            type="button"
                            onClick={() => {
                              setBlockedVideoIds([]);
                              setVideoCandidateIdx(0);
                              setVideoReloadKey((k) => k + 1);
                            }}
                            className={`px-3.5 py-2 rounded-xl border text-sm font-bold ${theme.badgeCls}`}
                          >
                            Retry Embed
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : videoEmbedUrl ? (
                    <iframe
                      ref={videoIframeRef}
                      key={`${videoEmbedUrl}-${videoReloadKey}`}
                      src={videoEmbedUrl}
                      title={activeVideo?.title || "Music Video"}
                      className="w-full h-full border-0"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share; fullscreen"
                      allowFullScreen
                      referrerPolicy="strict-origin-when-cross-origin"
                      onLoad={() => {
                        try {
                          videoIframeRef.current?.contentWindow?.postMessage(
                            JSON.stringify({ event: "listening", id: 1, channel: "widget" }),
                            "*"
                          );
                        } catch {
                          // Ignore cross-origin postMessage restrictions
                        }
                      }}
                    />
                  ) : (
                    <div className={`text-center px-6 space-y-2 ${theme.textMuted}`}>
                      <Film className="w-10 h-10 mx-auto opacity-45" />
                      <div className="text-base font-semibold">No matching music video found</div>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              /* UP NEXT QUEUE TAB */
              <div className="flex-1 min-h-0 overflow-y-auto p-3.5 space-y-2">
                {queueLoading && queueTracks.length === 0 ? (
                  <div className={`h-full flex items-center justify-center gap-2.5 text-base ${theme.textMuted}`}>
                    <Loader2 className="w-5 h-5 animate-spin text-sky-400" /> Loading Spotify queue...
                  </div>
                ) : queueTracks.length === 0 ? (
                  <div className={`h-full flex items-center justify-center text-base text-center px-4 ${theme.textMuted}`}>
                    Queue is empty or no Spotify Connect device is active yet.
                  </div>
                ) : (
                  queueTracks.map((tr, idx) => {
                    const trLiked = Boolean(likedMap[tr.uri]);
                    return (
                      <div
                        key={`q-${tr.uri}-${idx}`}
                        className={`group w-full flex items-center gap-2.5 p-2.5 rounded-xl border hover:brightness-110 transition ${theme.cardBg} ${theme.borderCls}`}
                      >
                        <button
                          type="button"
                          onClick={() =>
                            handlePlayTrack(
                              tr,
                              idx,
                              undefined,
                              queueTracks.slice(idx, Math.min(queueTracks.length, idx + 40)).map((x) => x.uri)
                            )
                          }
                          className="flex-1 min-w-0 flex items-center gap-3 text-left"
                        >
                          <span className={`w-6 text-sm font-bold tabular-nums text-center shrink-0 ${theme.textMuted}`}>
                            {idx + 1}
                          </span>
                          {tr.album_art_url ? (
                            <img src={tr.album_art_url} alt={tr.name} className="w-12 h-12 rounded-lg object-cover shrink-0" />
                          ) : (
                            <div className={`w-12 h-12 rounded-lg border flex items-center justify-center shrink-0 ${theme.badgeCls}`}>
                              <Music className="w-5 h-5" />
                            </div>
                          )}
                          <div className="min-w-0 flex-1">
                            <div className={`text-base font-bold truncate ${theme.textPrimary}`}>{tr.name}</div>
                            <div className={`text-sm truncate ${theme.textMuted}`}>{tr.artists}</div>
                          </div>
                        </button>
                        {tr.uri.startsWith("spotify:track:") && (
                          <button
                            type="button"
                            onClick={() => void handleToggleLike(tr)}
                            disabled={likeBusyUri === tr.uri}
                            className={`p-2 rounded-lg transition shrink-0 ${
                              trLiked
                                ? "text-rose-400"
                                : `${theme.textMuted} opacity-40 group-hover:opacity-100 hover:text-rose-300`
                            }`}
                            title={trLiked ? "Remove from Liked Songs" : "Save to Liked Songs"}
                          >
                            <Heart className={`w-4 h-4 ${trLiked ? "fill-rose-400" : ""}`} />
                          </button>
                        )}
                        <span className={`text-sm tabular-nums shrink-0 ${theme.textMuted}`}>
                          {formatMs(tr.duration_ms)}
                        </span>
                      </div>
                    );
                  })
                )}
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 3. RIGHT RAIL: ACTIVE BROWSE VIEW */}
      <aside
        className={`w-[340px] xl:w-[400px] 2xl:w-[460px] shrink-0 border-l ${theme.borderCls} ${theme.cardBg} flex flex-col min-h-0`}
      >
        <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex items-center justify-between gap-2`}>
          <div className="min-w-0 flex items-center gap-2">
            {collection === "albums" && selectedAlbum && (
              <button
                type="button"
                onClick={() => setSelectedAlbum(null)}
                className={`p-1.5 rounded-lg border hover:brightness-125 shrink-0 ${theme.badgeCls}`}
                title="Back to Saved Albums"
              >
                <ArrowLeft className="w-4 h-4" />
              </button>
            )}
            <div className="min-w-0">
              <div className={`text-base font-bold truncate ${theme.textPrimary}`}>
                {collection === "liked"
                  ? "Liked Songs"
                  : collection === "recent"
                  ? "Recently Played"
                  : collection === "albums"
                  ? selectedAlbum?.name || "Saved Albums"
                  : collection === "search"
                  ? `Search: "${submittedSearchQuery}"`
                  : selectedMix?.name || "Made For You"}
              </div>
              <div className={`text-xs ${theme.textMuted}`}>
                {collection === "albums" && !selectedAlbum
                  ? `${savedAlbums.length} albums`
                  : collection === "search"
                  ? `${searchResults.artists.length} artists · ${searchResults.albums.length} albums · ${activeTracks.length} tracks`
                  : collection === "made_for_you" && mixTracksRestricted && activeTracks.length === 0
                  ? selectedMix?.owner || "Spotify Mix"
                  : `${activeTracks.length} tracks`}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {collection === "made_for_you" && selectedMix && (
              <button
                type="button"
                onClick={() =>
                  handlePlayContext(
                    selectedMix.uri,
                    selectedMix.name,
                    selectedMix.owner || "Made For You"
                  )
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold"
              >
                <Play className="w-3.5 h-3.5 fill-current" /> Play Mix
              </button>
            )}
            {collection === "albums" && selectedAlbum && (
              <button
                type="button"
                onClick={() => handlePlayContext(selectedAlbum.uri, selectedAlbum.name, selectedAlbum.artists)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold"
              >
                <Play className="w-3.5 h-3.5 fill-current" /> Play Album
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadLibrary(true)}
              disabled={libraryLoading}
              className={`p-1.5 rounded-lg border ${theme.badgeCls}`}
              title="Refresh Spotify library"
            >
              <RefreshCw className={`w-4 h-4 ${libraryLoading ? "animate-spin text-emerald-400" : ""}`} />
            </button>
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1.5">
          {collection === "albums" && !selectedAlbum ? (
            savedAlbums.length === 0 ? (
              <div className={`text-sm text-center py-12 ${theme.textMuted}`}>
                {libraryLoading ? "Loading saved albums..." : "No saved albums yet."}
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2.5">
                {savedAlbums.map((al) => (
                  <div
                    key={al.id}
                    className={`group rounded-xl border p-2.5 flex flex-col gap-2 transition hover:brightness-110 ${theme.subCardBg} ${theme.borderCls}`}
                  >
                    <div className="relative aspect-square rounded-lg overflow-hidden bg-black/40">
                      <button
                        type="button"
                        onClick={() => void openAlbum(al)}
                        className="w-full h-full block text-left"
                        title={`Open ${al.name}`}
                      >
                        {al.image_url ? (
                          <img src={al.image_url} alt={al.name} className="w-full h-full object-cover" />
                        ) : (
                          <div className="w-full h-full flex items-center justify-center">
                            <Disc3 className={`w-10 h-10 ${theme.textMuted}`} />
                          </div>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => handlePlayContext(al.uri, al.name, al.artists)}
                        className="absolute bottom-2 right-2 w-8 h-8 rounded-full bg-emerald-500 text-slate-950 flex items-center justify-center shadow-lg opacity-0 group-hover:opacity-100 transition"
                        title={`Play ${al.name}`}
                      >
                        <Play className="w-4 h-4 fill-current ml-0.5" />
                      </button>
                    </div>
                    <button
                      type="button"
                      onClick={() => void openAlbum(al)}
                      className="text-left min-w-0"
                    >
                      <div className={`text-sm font-bold truncate ${theme.textPrimary}`}>{al.name}</div>
                      <div className={`text-xs truncate ${theme.textMuted}`}>{al.artists}</div>
                    </button>
                  </div>
                ))}
              </div>
            )
          ) : (
            <>
              {collection === "search" && searchError && (
                <div className="p-3 rounded-xl border border-rose-500/40 bg-rose-500/15 text-rose-200 text-xs">
                  {searchError}
                </div>
              )}

              {collection === "search" && searchResults.artists.length > 0 && (
                <div className="pb-2 mb-2 border-b border-white/10 space-y-1.5">
                  <div className={`text-xs font-bold uppercase tracking-wider px-1 ${theme.textMuted}`}>Artists</div>
                  <div className="flex gap-2 overflow-x-auto pb-1">
                    {searchResults.artists.slice(0, 8).map((ar) => (
                      <button
                        key={ar.id}
                        type="button"
                        onClick={() => handlePlayContext(ar.uri, ar.name, "Artist")}
                        className={`w-28 shrink-0 p-2 rounded-xl border text-center hover:brightness-110 transition ${theme.subCardBg} ${theme.borderCls}`}
                        title={`Play ${ar.name} on Spotify`}
                      >
                        {ar.image_url ? (
                          <img
                            src={ar.image_url}
                            alt={ar.name}
                            className="w-16 h-16 mx-auto rounded-full object-cover mb-1.5 border border-white/10"
                          />
                        ) : (
                          <div className={`w-16 h-16 mx-auto rounded-full border flex items-center justify-center mb-1.5 ${theme.badgeCls}`}>
                            <Music className="w-6 h-6" />
                          </div>
                        )}
                        <div className={`text-xs font-bold truncate ${theme.textPrimary}`}>{ar.name}</div>
                        <div className="text-[10px] font-semibold text-emerald-400">Play Artist</div>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {collection === "search" && searchResults.albums.length > 0 && (
                <div className="pb-2 mb-2 border-b border-white/10 space-y-1.5">
                  <div className={`text-xs font-bold uppercase tracking-wider px-1 ${theme.textMuted}`}>Albums</div>
                  <div className="flex gap-2 overflow-x-auto pb-1">
                    {searchResults.albums.slice(0, 10).map((al) => (
                      <div
                        key={al.id}
                        className={`group w-32 shrink-0 p-2 rounded-xl border hover:brightness-110 ${theme.subCardBg} ${theme.borderCls}`}
                      >
                        <div className="relative aspect-square rounded-lg overflow-hidden bg-black/40 mb-1.5">
                          <button
                            type="button"
                            onClick={() => void openAlbum(al)}
                            className="w-full h-full block"
                            title={`Open ${al.name}`}
                          >
                            {al.image_url ? (
                              <img src={al.image_url} alt={al.name} className="w-full h-full object-cover" />
                            ) : (
                              <div className="w-full h-full flex items-center justify-center">
                                <Disc3 className={`w-8 h-8 ${theme.textMuted}`} />
                              </div>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => handlePlayContext(al.uri, al.name, al.artists)}
                            className="absolute bottom-1.5 right-1.5 w-7 h-7 rounded-full bg-emerald-500 text-slate-950 flex items-center justify-center shadow opacity-0 group-hover:opacity-100 transition"
                            title={`Play ${al.name}`}
                          >
                            <Play className="w-3.5 h-3.5 fill-current ml-0.5" />
                          </button>
                        </div>
                        <button
                          type="button"
                          onClick={() => void openAlbum(al)}
                          className="w-full text-left"
                        >
                          <div className={`text-xs font-bold truncate ${theme.textPrimary}`}>{al.name}</div>
                          <div className={`text-[11px] truncate ${theme.textMuted}`}>{al.artists}</div>
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {libraryLoading && activeTracks.length === 0 ? (
                <div className={`flex items-center justify-center gap-2 py-12 text-sm ${theme.textMuted}`}>
                  <Loader2 className="w-4 h-4 animate-spin" /> Loading tracks...
                </div>
              ) : collection === "made_for_you" && selectedMix && mixTracksRestricted && activeTracks.length === 0 ? (
                <div className="p-4 flex flex-col items-center text-center space-y-3">
                  {selectedMix.image_url ? (
                    <img
                      src={selectedMix.image_url}
                      alt={selectedMix.name}
                      className="w-36 h-36 rounded-2xl object-cover shadow-xl border border-white/10"
                    />
                  ) : (
                    <div className={`w-36 h-36 rounded-2xl border flex items-center justify-center ${theme.badgeCls}`}>
                      <Sparkles className="w-12 h-12 text-emerald-400" />
                    </div>
                  )}
                  <div className="space-y-1">
                    <h4 className={`text-lg font-extrabold ${theme.textPrimary}`}>{selectedMix.name}</h4>
                    {selectedMix.description && (
                      <p className={`text-xs leading-relaxed ${theme.textMuted}`}>{selectedMix.description}</p>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => handlePlayContext(selectedMix.uri, selectedMix.name, "Made For You")}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-extrabold shadow-lg transition"
                  >
                    <Play className="w-4 h-4 fill-current" /> Play Mix on Spotify
                  </button>
                  <p className={`text-[11px] leading-relaxed ${theme.textMuted}`}>
                    Hit Play to launch this Spotify mix directly — upcoming tracks appear live in Up Next.
                  </p>
                </div>
              ) : activeTracks.length === 0 ? (
                <div className={`text-sm text-center py-12 ${theme.textMuted}`}>
                  {collection === "search" ? "No matching tracks found." : "No tracks in this view yet."}
                </div>
              ) : (
                activeTracks.map((track, idx) => {
                  const isCurrent = Boolean(activeTrack?.uri && activeTrack.uri === track.uri);
                  const contextUri =
                    collection === "made_for_you"
                      ? selectedMix?.uri
                      : collection === "albums"
                      ? selectedAlbum?.uri
                      : undefined;
                  const urisSlice = !contextUri
                    ? activeTracks.slice(Math.max(0, idx), Math.min(activeTracks.length, idx + 40)).map((t) => t.uri)
                    : undefined;

                  const trLiked = Boolean(likedMap[track.uri]);
                  return (
                    <div
                      key={`${track.uri}-${idx}`}
                      className={`group w-full flex items-center gap-2 p-2 rounded-xl border transition ${
                        isCurrent
                          ? "bg-emerald-500/15 border-emerald-500/45"
                          : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => handlePlayTrack(track, idx, contextUri, urisSlice)}
                        className="flex-1 min-w-0 flex items-center gap-3 text-left"
                      >
                        {track.album_art_url ? (
                          <img src={track.album_art_url} alt={track.name} className="w-10 h-10 rounded-lg object-cover shrink-0" />
                        ) : (
                          <div className={`w-10 h-10 rounded-lg border flex items-center justify-center shrink-0 ${theme.badgeCls}`}>
                            <Music className="w-4 h-4" />
                          </div>
                        )}
                        <div className="min-w-0 flex-1">
                          <div className={`text-sm font-bold truncate ${isCurrent ? "text-emerald-300" : theme.textPrimary}`}>
                            {track.name}
                          </div>
                          <div className={`text-xs truncate ${theme.textMuted}`}>
                            {track.artists}
                            {track.album_name ? ` · ${track.album_name}` : ""}
                          </div>
                        </div>
                      </button>
                      {track.uri.startsWith("spotify:track:") && (
                        <button
                          type="button"
                          onClick={() => void handleToggleLike(track)}
                          disabled={likeBusyUri === track.uri}
                          className={`p-1.5 rounded-lg transition shrink-0 ${
                            trLiked
                              ? "text-rose-400"
                              : `${theme.textMuted} opacity-40 group-hover:opacity-100 hover:text-rose-300`
                          }`}
                          title={trLiked ? "Remove from Spotify Liked Songs" : "Save to Spotify Liked Songs"}
                        >
                          <Heart className={`w-4 h-4 ${trLiked ? "fill-rose-400" : ""}`} />
                        </button>
                      )}
                      <div className={`text-xs tabular-nums shrink-0 ${theme.textMuted}`}>
                        {formatMs(track.duration_ms)}
                      </div>
                    </div>
                  );
                })
              )}
            </>
          )}
        </div>
      </aside>
    </div>
  );
};
