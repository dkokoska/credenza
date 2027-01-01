import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  FileText,
  Headphones,
  ListVideo,
  Loader2,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  RotateCw,
  SkipBack,
  SkipForward,
  Sparkles,
  Sun,
  Video,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { IS_DEMO_MODE } from "../../../demo/isDemo";
import { reelApi } from "../api";
import {
  REEL_POPOUT_CHANNEL,
  reelPlayerStore,
  useReelPlayerState,
  VOLUME_SLIDER_MAX,
  volumePctToSlider,
  volumeSliderToPct,
  type ReelPopoutMessage,
} from "../playerStore";
import {
  formatDuration,
  parseTimeLabelToSec,
  SPONSORBLOCK_COLORS,
  type ReelAiBriefResponse,
  type ReelQueueItem,
  type ReelSponsorSegment,
} from "../types";

interface YTPlayerInstance {
  loadVideoById: (opts: { videoId: string; startSeconds?: number } | string) => void;
  seekTo: (seconds: number, allowSeekAhead?: boolean) => void;
  getCurrentTime: () => number;
  getDuration: () => number;
  getPlayerState: () => number;
  playVideo: () => void;
  pauseVideo: () => void;
  setVolume: (v: number) => void;
  mute: () => void;
  unMute: () => void;
  destroy: () => void;
}

declare global {
  interface Window {
    YT?: {
      Player: new (
        el: HTMLElement | string,
        opts: {
          width?: string | number;
          height?: string | number;
          videoId?: string;
          playerVars?: Record<string, string | number>;
          events?: {
            onReady?: () => void;
            onStateChange?: (e: { data: number }) => void;
          };
        }
      ) => YTPlayerInstance;
    };
    onYouTubeIframeAPIReady?: () => void;
  }
}

let ytApiPromise: Promise<void> | null = null;
function loadYouTubeIframeApi(): Promise<void> {
  if (window.YT?.Player) return Promise.resolve();
  if (ytApiPromise) return ytApiPromise;
  ytApiPromise = new Promise<void>((resolve) => {
    const prev = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      prev?.();
      resolve();
    };
    if (!document.querySelector('script[src="https://www.youtube.com/iframe_api"]')) {
      const s = document.createElement("script");
      s.src = "https://www.youtube.com/iframe_api";
      s.async = true;
      document.head.appendChild(s);
    }
  });
  return ytApiPromise;
}

interface GlobalProps {
  activeAppId: string;
  activeTab: string;
  onNavigateHash: (hash: string) => void;
}

/**
 * Persistent Theater + Mini-Player + Screen-Off Audio Deck host.
 * Also maintains the main-window BroadcastChannel bridge for the optional desktop Popout window.
 */
export const ReelGlobalPlayer: React.FC<GlobalProps> = ({ activeAppId, activeTab, onNavigateHash }) => {
  const ps = useReelPlayerState();
  const mountRef = useRef<HTMLDivElement | null>(null);
  const playerRef = useRef<YTPlayerInstance | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const lastLoadedRef = useRef<string | null>(null);
  const lastAudioLoadedRef = useRef<string | null>(null);
  const audioPendingSeekRef = useRef<number>(0);
  const skippedUuidsRef = useRef<Set<string>>(new Set());
  const lastSaveRef = useRef<number>(0);

  const [ready, setReady] = useState(false);
  const [rect, setRect] = useState<{ top: number; left: number; width: number; height: number } | null>(null);
  const [skipToast, setSkipToast] = useState<{ label: string; fromSec: number } | null>(null);

  const stateRef = useRef(ps);
  stateRef.current = ps;
  const navRef = useRef(onNavigateHash);
  navRef.current = onNavigateHash;

  const isTheater = activeAppId === "reel" && activeTab === "reel_watch";
  const isPlayingInPopout = Boolean(
    ps.videoId && ps.popoutAlive && ps.popoutVideoId === ps.videoId && !ps.inlineOverride
  );
  const activeInline = Boolean(ps.videoId && ps.miniPlayerVisible && !isPlayingInPopout);
  const isVideoMode = activeInline && ps.playbackMode === "video";
  const isAudioMode = activeInline && ps.playbackMode === "audio";
  const dockInTheater = Boolean(activeInline && isTheater && ps.theaterSlotEl && rect);
  const showVideoMini = Boolean(isVideoMode && !dockInTheater);
  const showAudioMini = Boolean(isAudioMode && !dockInTheater);
  const demoMode = IS_DEMO_MODE;

  const saveVideoProgress = useCallback((vid: string, cur: number, dur: number, watched = false) => {
    if (!vid) return;
    if (!watched && cur < 2) return;
    void reelApi
      .updateVideoState(vid, {
        position_sec: Math.max(0, cur),
        duration_sec: dur > 0 ? Math.round(dur) : undefined,
        ...(watched ? { watched: true } : { touch_played: true }),
      })
      .catch(() => {});
  }, []);

  const advanceAfterEnded = useCallback(
    (finishedVid: string | null, dur: number, mode: "video" | "audio") => {
      const cur = stateRef.current;
      if (finishedVid) {
        saveVideoProgress(finishedVid, dur, dur, true);
        if (cur.queue.some((q) => q.video_id === finishedVid)) {
          reelPlayerStore.setQueue(
            cur.queue.filter((q) => q.video_id !== finishedVid),
            true
          );
          void reelApi.removeFromQueue(finishedVid).catch(() => {});
        }
      }
      const { next } = reelPlayerStore.getAdjacentVideos();
      if (next) {
        reelPlayerStore.openVideo(next.video_id, {
          title: next.title,
          channelId: next.channel_id || "",
          channelTitle: next.channel_title,
          thumbnailUrl: `https://i.ytimg.com/vi/${next.video_id}/hqdefault.jpg`,
          startSeconds: next.position_sec || 0,
          playbackMode: mode,
          inlineOverride: true,
        });
        if (activeAppId === "reel" && activeTab === "reel_watch") {
          navRef.current(`#/reel/watch/${encodeURIComponent(next.video_id)}${mode === "audio" ? "?audio=1" : ""}`);
        }
      } else {
        reelPlayerStore.setPlaybackProgress(dur, dur, false);
      }
    },
    [activeAppId, activeTab, saveVideoProgress]
  );

  // Main-window BroadcastChannel listener for Popout window sync
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    let bc: BroadcastChannel | null = null;
    try {
      bc = new BroadcastChannel(REEL_POPOUT_CHANNEL);
      bc.onmessage = (ev: MessageEvent) => {
        const msg = ev.data as ReelPopoutMessage | null;
        if (!msg || typeof msg !== "object") return;
        if (msg.type === "popout_state") {
          reelPlayerStore.setPopoutState(msg.alive, msg.videoId, msg.title);
        } else if (msg.type === "open_details") {
          reelPlayerStore.openVideo(msg.videoId, { inlineOverride: false });
          navRef.current(`#/reel/watch/${encodeURIComponent(msg.videoId)}`);
          try {
            window.focus();
          } catch {
            // ignore
          }
        } else if (msg.type === "queue_updated") {
          reelApi
            .getQueue()
            .then((q) => reelPlayerStore.setQueue(q, false))
            .catch(() => {});
        }
      };
      bc.postMessage({ type: "ping" } satisfies ReelPopoutMessage);
    } catch {
      // ignore BroadcastChannel failures
    }
    return () => {
      try {
        bc?.close();
      } catch {
        // ignore
      }
    };
  }, []);

  // Register imperative player controls for whichever engine is currently active
  useEffect(() => {
    reelPlayerStore.registerHandle({
      seekTo: (sec) => {
        const target = Math.max(0, sec);
        if (stateRef.current.playbackMode === "audio" && audioRef.current) {
          try {
            audioRef.current.currentTime = target;
            reelPlayerStore.setPlaybackProgress(
              target,
              audioRef.current.duration || stateRef.current.duration,
              !audioRef.current.paused
            );
          } catch {
            // ignore
          }
          return;
        }
        try {
          playerRef.current?.seekTo(target, true);
        } catch {
          // ignore
        }
      },
      getCurrentTime: () => {
        if (stateRef.current.playbackMode === "audio" && audioRef.current) {
          return Number.isFinite(audioRef.current.currentTime) ? audioRef.current.currentTime : 0;
        }
        try {
          return playerRef.current?.getCurrentTime() ?? 0;
        } catch {
          return 0;
        }
      },
      getDuration: () => {
        if (stateRef.current.playbackMode === "audio" && audioRef.current) {
          return Number.isFinite(audioRef.current.duration) ? audioRef.current.duration : 0;
        }
        try {
          return playerRef.current?.getDuration() ?? 0;
        } catch {
          return 0;
        }
      },
      togglePlayPause: () => {
        if (stateRef.current.playbackMode === "audio" && audioRef.current) {
          const a = audioRef.current;
          if (a.paused) {
            void a.play().catch(() => {});
          } else {
            a.pause();
          }
          return;
        }
        try {
          const p = playerRef.current;
          if (!p) return;
          if (p.getPlayerState() === 1) p.pauseVideo();
          else p.playVideo();
        } catch {
          // ignore
        }
      },
      pause: () => {
        if (audioRef.current) {
          try {
            audioRef.current.pause();
          } catch {
            // ignore
          }
        }
        try {
          playerRef.current?.pauseVideo();
        } catch {
          // ignore
        }
      },
      setVolume: (v) => {
        const clamped = Math.max(0, Math.min(100, Math.round(v)));
        if (audioRef.current) {
          audioRef.current.volume = clamped / 100;
        }
        try {
          playerRef.current?.setVolume(clamped);
        } catch {
          // ignore
        }
      },
      setMuted: (m) => {
        if (audioRef.current) {
          audioRef.current.muted = Boolean(m);
        }
        try {
          if (m) playerRef.current?.mute();
          else playerRef.current?.unMute();
        } catch {
          // ignore
        }
      },
      startAudioFromGesture: (videoId, startSeconds) => {
        if (demoMode) return;
        const a = audioRef.current;
        if (!a) return;
        lastAudioLoadedRef.current = videoId;
        skippedUuidsRef.current = new Set();
        setSkipToast(null);
        audioPendingSeekRef.current = startSeconds > 3 ? startSeconds : 0;
        reelPlayerStore.setAudioStatus(true, null);
        a.volume = Math.max(0, Math.min(1, stateRef.current.volume / 100));
        a.muted = Boolean(stateRef.current.muted);
        a.playbackRate = stateRef.current.playbackRate || 1;
        a.src = reelApi.getAudioStreamUrl(videoId);
        a.load();
        void a.play().catch((err) => {
          if (err && typeof err === "object" && "name" in err && (err as { name: string }).name === "NotAllowedError") {
            reelPlayerStore.setAudioStatus(false, null);
          }
        });
      },
    });
    return () => reelPlayerStore.registerHandle(null);
  }, [demoMode]);

  // Track theater slot bounds cleanly without reparenting the iframe
  useEffect(() => {
    if (!activeInline || !isTheater || !ps.theaterSlotEl) {
      setRect(null);
      return;
    }
    const slot = ps.theaterSlotEl;
    const update = () => {
      const r = slot.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        setRect({ top: r.top, left: r.left, width: r.width, height: r.height });
      }
    };
    update();
    const ro = new ResizeObserver(update);
    ro.observe(slot);
    window.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    return () => {
      ro.disconnect();
      window.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
    };
  }, [activeInline, isTheater, ps.theaterSlotEl]);

  // Destroy YT.Player when leaving Video Mode (switch to Audio, Popout, or Close) — prevents ghost double-audio
  useEffect(() => {
    if (isVideoMode || !playerRef.current) return;
    const p = playerRef.current;
    const curVid = lastLoadedRef.current || stateRef.current.videoId;
    try {
      const cur = p.getCurrentTime() || 0;
      const dur = Math.round(p.getDuration() || 0);
      if (curVid && cur >= 2) {
        saveVideoProgress(curVid, cur, dur, false);
      }
    } catch {
      // ignore
    }
    try {
      p.destroy();
    } catch {
      // ignore
    }
    playerRef.current = null;
    lastLoadedRef.current = null;
    setReady(false);
    setSkipToast(null);
  }, [isVideoMode, saveVideoProgress]);

  // Stop & clear native <audio> when leaving Audio Mode — prevents ghost double-audio
  useEffect(() => {
    if (isAudioMode || !audioRef.current) return;
    const a = audioRef.current;
    const curVid = lastAudioLoadedRef.current;
    if (curVid && Number.isFinite(a.currentTime) && a.currentTime >= 2) {
      saveVideoProgress(curVid, a.currentTime, Number.isFinite(a.duration) ? Math.round(a.duration) : 0, false);
    }
    try {
      a.pause();
      a.removeAttribute("src");
      a.load();
    } catch {
      // ignore
    }
    lastAudioLoadedRef.current = null;
    reelPlayerStore.setAudioStatus(false, null);
  }, [isAudioMode, saveVideoProgress]);

  // Initialize YT.Player in Video Mode (persists when navigating across Credenza apps!)
  useEffect(() => {
    if (!isVideoMode || demoMode || !mountRef.current || playerRef.current) return;
    let cancelled = false;
    loadYouTubeIframeApi().then(() => {
      if (cancelled || !mountRef.current || !window.YT?.Player || playerRef.current) return;
      const inner = document.createElement("div");
      mountRef.current.innerHTML = "";
      mountRef.current.appendChild(inner);
      const startSec = stateRef.current.startSeconds;
      const initialVid = stateRef.current.videoId;
      if (!initialVid) return;
      const player = new window.YT.Player(inner, {
        width: "100%",
        height: "100%",
        videoId: initialVid,
        playerVars: {
          autoplay: 1,
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          start: startSec > 3 ? Math.floor(startSec) : 0,
          origin: window.location.origin,
        },
        events: {
          onReady: () => {
            if (!cancelled) {
              try {
                player.setVolume(stateRef.current.volume);
                if (stateRef.current.muted) player.mute();
                else player.unMute();
              } catch {
                // ignore
              }
              lastLoadedRef.current = initialVid;
              setReady(true);
            }
          },
          onStateChange: (e: { data: number }) => {
            const cur = stateRef.current;
            if (e.data === 1) {
              const ct = playerRef.current?.getCurrentTime() || 0;
              const d = playerRef.current?.getDuration() || 0;
              reelPlayerStore.setPlaybackProgress(ct, d, true);
            } else if (e.data === 2) {
              const ct = playerRef.current?.getCurrentTime() || 0;
              const d = Math.round(playerRef.current?.getDuration() || 0);
              reelPlayerStore.setPlaybackProgress(ct, d, false);
              if (cur.videoId) saveVideoProgress(cur.videoId, ct, d, false);
            } else if (e.data === 0) {
              const finishedVid = cur.videoId;
              const dur = Math.round(playerRef.current?.getDuration() || 0);
              advanceAfterEnded(finishedVid, dur, "video");
            }
          },
        },
      });
      playerRef.current = player;
    });
    return () => {
      cancelled = true;
    };
  }, [isVideoMode, ps.videoId, demoMode, saveVideoProgress, advanceAfterEnded]);

  // Load new videos into persistent YT.Player
  useEffect(() => {
    if (!isVideoMode || !ps.videoId || !ready || !playerRef.current || demoMode) return;
    if (lastLoadedRef.current === ps.videoId) return;
    skippedUuidsRef.current = new Set();
    setSkipToast(null);
    lastLoadedRef.current = ps.videoId;
    try {
      playerRef.current.loadVideoById({
        videoId: ps.videoId,
        startSeconds: ps.startSeconds > 3 ? Math.floor(ps.startSeconds) : 0,
      });
    } catch {
      // ignore
    }
  }, [isVideoMode, ps.videoId, ps.startSeconds, ready, demoMode]);

  // Poll Video Mode for SponsorBlock auto-skip, live progress store sync & 10s DB saves
  useEffect(() => {
    if (!isVideoMode || !ps.videoId || !ready || demoMode) return;
    const timer = window.setInterval(() => {
      const p = playerRef.current;
      const curState = stateRef.current;
      if (!p || !curState.videoId) return;
      let st = -1;
      let cur = 0;
      let dur = 0;
      try {
        st = p.getPlayerState();
        cur = p.getCurrentTime() || 0;
        dur = p.getDuration() || 0;
      } catch {
        return;
      }
      reelPlayerStore.setPlaybackProgress(cur, dur, st === 1);
      if (st !== 1) return;

      if (curState.sponsorBlockEnabled && curState.sponsorSegments.length > 0) {
        for (const seg of curState.sponsorSegments) {
          if (
            seg.action_type === "skip" &&
            !skippedUuidsRef.current.has(seg.uuid) &&
            cur >= seg.start_sec &&
            cur < seg.end_sec - 0.5
          ) {
            skippedUuidsRef.current.add(seg.uuid);
            p.seekTo(seg.end_sec, true);
            const meta = SPONSORBLOCK_COLORS[seg.category];
            setSkipToast({ label: meta?.label || seg.category, fromSec: seg.start_sec });
            window.setTimeout(() => setSkipToast(null), 4500);
            break;
          }
        }
      }

      const now = Date.now();
      if (now - lastSaveRef.current >= 10000 && cur >= 2) {
        lastSaveRef.current = now;
        saveVideoProgress(curState.videoId, cur, Math.round(dur), false);
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [isVideoMode, ps.videoId, ready, demoMode, saveVideoProgress]);

  // Load audio stream when in Audio / Screen-Off Mode
  useEffect(() => {
    if (!isAudioMode || !ps.videoId || demoMode) return;
    const a = audioRef.current;
    if (!a) return;
    if (lastAudioLoadedRef.current === ps.videoId) return;

    lastAudioLoadedRef.current = ps.videoId;
    skippedUuidsRef.current = new Set();
    setSkipToast(null);
    audioPendingSeekRef.current = ps.startSeconds > 3 ? ps.startSeconds : 0;
    reelPlayerStore.setAudioStatus(true, null);

    a.volume = Math.max(0, Math.min(1, ps.volume / 100));
    a.muted = Boolean(ps.muted);
    a.playbackRate = ps.playbackRate || 1;
    a.src = reelApi.getAudioStreamUrl(ps.videoId);
    a.load();
    void a.play().catch((err) => {
      // Autoplay might be blocked before first tap on some browsers; keep UI ready to play
      if (err && typeof err === "object" && "name" in err && (err as { name: string }).name === "NotAllowedError") {
        reelPlayerStore.setAudioStatus(false, null);
      }
    });
  }, [isAudioMode, ps.videoId, ps.startSeconds, ps.volume, ps.muted, ps.playbackRate, demoMode]);

  // Keep <audio> volume / mute / speed in sync
  useEffect(() => {
    const a = audioRef.current;
    if (!a) return;
    a.volume = Math.max(0, Math.min(1, ps.volume / 100));
    a.muted = Boolean(ps.muted);
    a.playbackRate = ps.playbackRate || 1;
  }, [ps.volume, ps.muted, ps.playbackRate]);

  // Media Session API for screen-off lock-screen controls (iOS Safari + Android Chrome)
  useEffect(() => {
    if (!isAudioMode || !ps.videoId || typeof navigator === "undefined" || !("mediaSession" in navigator)) return;
    const ms = navigator.mediaSession;
    const thumb = ps.thumbnailUrl || `https://i.ytimg.com/vi/${ps.videoId}/hqdefault.jpg`;
    try {
      ms.metadata = new MediaMetadata({
        title: ps.title || ps.videoId,
        artist: ps.channelTitle || "YouTube",
        album: "Credenza Reel",
        artwork: [
          { src: thumb, sizes: "480x360", type: "image/jpeg" },
          { src: `https://i.ytimg.com/vi/${ps.videoId}/maxresdefault.jpg`, sizes: "1280x720", type: "image/jpeg" },
        ],
      });
    } catch {
      // ignore unsupported MediaMetadata options
    }

    const safeHandler = (action: MediaSessionAction, handler: MediaSessionActionHandler | null) => {
      try {
        ms.setActionHandler(action, handler);
      } catch {
        // ignore unsupported action
      }
    };

    safeHandler("play", () => {
      void audioRef.current?.play().catch(() => {});
    });
    safeHandler("pause", () => {
      audioRef.current?.pause();
    });
    safeHandler("seekbackward", (details) => {
      const a = audioRef.current;
      if (!a) return;
      const offset = details.seekOffset ?? 15;
      a.currentTime = Math.max(0, a.currentTime - offset);
    });
    safeHandler("seekforward", (details) => {
      const a = audioRef.current;
      if (!a) return;
      const offset = details.seekOffset ?? 15;
      const maxDur = Number.isFinite(a.duration) ? a.duration : Infinity;
      a.currentTime = Math.min(maxDur, a.currentTime + offset);
    });
    safeHandler("seekto", (details) => {
      const a = audioRef.current;
      if (!a || typeof details.seekTime !== "number") return;
      a.currentTime = Math.max(0, details.seekTime);
    });
    safeHandler("previoustrack", () => {
      const { prev } = reelPlayerStore.getAdjacentVideos();
      if (prev) {
        reelPlayerStore.openVideo(prev.video_id, {
          title: prev.title,
          channelId: prev.channel_id || "",
          channelTitle: prev.channel_title,
          startSeconds: prev.position_sec || 0,
          playbackMode: "audio",
        });
      }
    });
    safeHandler("nexttrack", () => {
      const { next } = reelPlayerStore.getAdjacentVideos();
      if (next) {
        reelPlayerStore.openVideo(next.video_id, {
          title: next.title,
          channelId: next.channel_id || "",
          channelTitle: next.channel_title,
          startSeconds: next.position_sec || 0,
          playbackMode: "audio",
        });
      }
    });

    return () => {
      safeHandler("play", null);
      safeHandler("pause", null);
      safeHandler("seekbackward", null);
      safeHandler("seekforward", null);
      safeHandler("seekto", null);
      safeHandler("previoustrack", null);
      safeHandler("nexttrack", null);
    };
  }, [isAudioMode, ps.videoId, ps.title, ps.channelTitle, ps.thumbnailUrl]);

  const handleAudioTimeUpdate = () => {
    const a = audioRef.current;
    const curState = stateRef.current;
    if (!a || !curState.videoId) return;
    const cur = Number.isFinite(a.currentTime) ? a.currentTime : 0;
    const dur = Number.isFinite(a.duration) ? a.duration : 0;
    reelPlayerStore.setPlaybackProgress(cur, dur, !a.paused);

    if (
      typeof navigator !== "undefined" &&
      "mediaSession" in navigator &&
      typeof navigator.mediaSession.setPositionState === "function" &&
      dur > 0 &&
      Number.isFinite(dur) &&
      cur <= dur
    ) {
      try {
        navigator.mediaSession.setPositionState({
          duration: dur,
          playbackRate: a.playbackRate || 1,
          position: cur,
        });
      } catch {
        // ignore
      }
    }

    if (!a.paused && curState.sponsorBlockEnabled && curState.sponsorSegments.length > 0) {
      for (const seg of curState.sponsorSegments) {
        if (
          seg.action_type === "skip" &&
          !skippedUuidsRef.current.has(seg.uuid) &&
          cur >= seg.start_sec &&
          cur < seg.end_sec - 0.5
        ) {
          skippedUuidsRef.current.add(seg.uuid);
          a.currentTime = seg.end_sec;
          const meta = SPONSORBLOCK_COLORS[seg.category];
          setSkipToast({ label: meta?.label || seg.category, fromSec: seg.start_sec });
          window.setTimeout(() => setSkipToast(null), 4500);
          break;
        }
      }
    }

    const now = Date.now();
    if (!a.paused && now - lastSaveRef.current >= 10000 && cur >= 2) {
      lastSaveRef.current = now;
      saveVideoProgress(curState.videoId, cur, Math.round(dur), false);
    }
  };

  const brightnessFilter = ps.brightness !== 100 ? `brightness(${ps.brightness}%)` : undefined;
  const thumb = ps.thumbnailUrl || (ps.videoId ? `https://i.ytimg.com/vi/${ps.videoId}/hqdefault.jpg` : "");
  const progressPct = ps.duration > 0 ? Math.min(100, (ps.currentTime / ps.duration) * 100) : 0;
  const { prev, next } = reelPlayerStore.getAdjacentVideos();
  const SPEED_STEPS = [1, 1.25, 1.5, 2];

  return (
    <>
      {/* Single stable, always-mounted <audio> element (no display:none so mobile OS keeps it alive on lock) */}
      <audio
        ref={audioRef}
        playsInline
        preload="auto"
        style={{
          position: "fixed",
          width: 1,
          height: 1,
          opacity: 0,
          pointerEvents: "none",
          left: -9999,
          top: -9999,
        }}
        onLoadedMetadata={() => {
          const a = audioRef.current;
          if (!a) return;
          if (audioPendingSeekRef.current > 3 && Number.isFinite(a.duration) && audioPendingSeekRef.current < a.duration - 2) {
            try {
              a.currentTime = audioPendingSeekRef.current;
            } catch {
              // ignore
            }
          }
          audioPendingSeekRef.current = 0;
          reelPlayerStore.setAudioStatus(false, null);
          reelPlayerStore.setPlaybackProgress(a.currentTime || 0, a.duration || 0, !a.paused);
        }}
        onCanPlay={() => reelPlayerStore.setAudioStatus(false, null)}
        onPlay={() => {
          const a = audioRef.current;
          if (typeof navigator !== "undefined" && "mediaSession" in navigator) {
            try {
              navigator.mediaSession.playbackState = "playing";
            } catch {
              // ignore
            }
          }
          reelPlayerStore.setPlaybackProgress(a?.currentTime || 0, a?.duration || 0, true);
        }}
        onPause={() => {
          const a = audioRef.current;
          const ct = a?.currentTime || 0;
          const dur = Number.isFinite(a?.duration) ? Math.round(a!.duration) : 0;
          if (typeof navigator !== "undefined" && "mediaSession" in navigator) {
            try {
              navigator.mediaSession.playbackState = "paused";
            } catch {
              // ignore
            }
          }
          reelPlayerStore.setPlaybackProgress(ct, dur, false);
          if (stateRef.current.videoId) saveVideoProgress(stateRef.current.videoId, ct, dur, false);
        }}
        onTimeUpdate={handleAudioTimeUpdate}
        onEnded={() => {
          const a = audioRef.current;
          const dur = Number.isFinite(a?.duration) ? Math.round(a!.duration) : 0;
          if (typeof navigator !== "undefined" && "mediaSession" in navigator) {
            try {
              navigator.mediaSession.playbackState = "paused";
            } catch {
              // ignore
            }
          }
          advanceAfterEnded(stateRef.current.videoId, dur, "audio");
        }}
        onError={() => {
          if (stateRef.current.playbackMode === "audio" && stateRef.current.videoId) {
            reelPlayerStore.setAudioStatus(false, "Could not load audio stream for this video.");
          }
        }}
      />

      {activeInline && (
      <>
      {/* VIDEO MODE: Exact same mounted iframe container smoothly docks in Theater or floats as Mini-Player */}
      {isVideoMode && (
        <div
          style={
            dockInTheater && rect
              ? {
                  position: "fixed",
                  top: rect.top,
                  left: rect.left,
                  width: rect.width,
                  height: rect.height,
                  zIndex: 25,
                }
              : undefined
          }
          className={
            dockInTheater
              ? "bg-black overflow-hidden rounded-xl border border-slate-800"
              : "fixed bottom-16 md:bottom-4 right-2 sm:right-4 z-40 w-[230px] sm:w-[320px] rounded-xl bg-slate-950/95 backdrop-blur-md border border-slate-700/90 shadow-2xl overflow-hidden flex flex-col"
          }
        >
          {showVideoMini && (
            <div className="flex items-center gap-1 px-2 py-1.5 border-b border-slate-800 bg-slate-900/95 text-[11px]">
              <button
                type="button"
                onClick={() => onNavigateHash(`#/reel/watch/${encodeURIComponent(ps.videoId || "")}`)}
                className="flex-1 min-w-0 text-left font-semibold text-slate-100 hover:text-rose-300 truncate"
                title="Return to Theater"
              >
                {ps.title || ps.videoId}
              </button>
              <button
                type="button"
                onClick={() => reelPlayerStore.setPlaybackMode("audio")}
                title="Switch to Screen-Off Audio Mode"
                className="p-1 rounded hover:bg-emerald-500/20 text-emerald-300 shrink-0"
              >
                <Headphones className="w-3.5 h-3.5" />
              </button>
              {next && (
                <button
                  type="button"
                  onClick={() =>
                    reelPlayerStore.openVideo(next.video_id, {
                      title: next.title,
                      channelId: next.channel_id || "",
                      channelTitle: next.channel_title,
                      startSeconds: next.position_sec || 0,
                    })
                  }
                  title={`Next: ${next.title}`}
                  className="p-1 rounded hover:bg-slate-800 text-slate-300 shrink-0"
                >
                  <SkipForward className="w-3.5 h-3.5" />
                </button>
              )}
              <button
                type="button"
                onClick={() => reelPlayerStore.closePlayer()}
                title="Close player"
                className="p-1 rounded hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 shrink-0"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          <div className={dockInTheater ? "relative w-full h-full" : "relative aspect-video w-full bg-black"}>
            <div className="w-full h-full" style={{ filter: brightnessFilter }}>
              {demoMode ? (
                <div className="w-full h-full flex flex-col items-center justify-center bg-gradient-to-br from-slate-900 via-slate-950 to-rose-950/40 text-center p-4">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-rose-400 mb-1">
                    Demo Player Preview
                  </div>
                  <div className="text-xs font-semibold text-slate-100 line-clamp-2 max-w-md">{ps.title}</div>
                  <div className="text-[10.5px] text-slate-400 mt-0.5">{ps.channelTitle}</div>
                </div>
              ) : (
                <div ref={mountRef} className="w-full h-full [&>iframe]:w-full [&>iframe]:h-full" />
              )}
            </div>

            {skipToast && (
              <div className="absolute bottom-3 left-3 z-20 inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-950/90 border border-emerald-500/40 text-[11px] text-emerald-200 shadow-lg">
                <span>Skipped {skipToast.label}</span>
                <button
                  type="button"
                  onClick={() => {
                    reelPlayerStore.seekTo(skipToast.fromSec);
                    setSkipToast(null);
                  }}
                  className="underline text-emerald-300 hover:text-white font-semibold"
                >
                  Undo
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* AUDIO / SCREEN-OFF STUDIO DECK (in Theater) */}
      {isAudioMode && dockInTheater && rect && (
        <div
          style={{
            position: "fixed",
            top: rect.top,
            left: rect.left,
            width: rect.width,
            height: rect.height,
            zIndex: 25,
          }}
          className="rounded-xl border border-emerald-500/35 bg-[#060a14] overflow-hidden relative flex flex-col justify-between p-3 sm:p-5"
        >
          {thumb && (
            <img
              src={thumb}
              alt=""
              aria-hidden="true"
              className="absolute inset-0 w-full h-full object-cover opacity-20 blur-2xl scale-110 pointer-events-none"
            />
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-[#060a14]/95 via-[#060a14]/75 to-[#060a14]/65 pointer-events-none" />

          {/* Top Bar */}
          <div className="relative z-10 flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-[10.5px] font-bold">
              <Headphones className="w-3 h-3" />
              Screen-Off Ready
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  const idx = SPEED_STEPS.indexOf(ps.playbackRate);
                  reelPlayerStore.setPlaybackRate(SPEED_STEPS[(idx + 1) % SPEED_STEPS.length]);
                }}
                className="px-2 py-1 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-[11px] font-mono text-slate-200"
              >
                {ps.playbackRate}x
              </button>
              <button
                type="button"
                onClick={() => reelPlayerStore.setPlaybackMode("video")}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-slate-100"
              >
                <Video className="w-3 h-3 text-rose-400" />
                Video
              </button>
            </div>
          </div>

          {/* Center Artwork + Title */}
          <div className="relative z-10 flex items-center gap-3 sm:gap-5 my-auto">
            <img
              src={thumb}
              alt={ps.title}
              className="w-20 sm:w-36 aspect-video rounded-xl object-cover border border-slate-700/80 shadow-xl shrink-0"
            />
            <div className="min-w-0 flex-1 space-y-1">
              <div className="text-sm sm:text-lg font-bold text-slate-50 line-clamp-2 leading-snug">
                {ps.title || ps.videoId}
              </div>
              <div className="text-xs text-slate-300 truncate">{ps.channelTitle || "YouTube"}</div>
              {ps.audioError && <div className="text-[11px] text-rose-300">{ps.audioError}</div>}
              {ps.audioLoading && (
                <div className="inline-flex items-center gap-1.5 text-[11px] text-emerald-300">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Connecting audio stream…
                </div>
              )}
            </div>
          </div>

          {/* Scrub Bar + Transport */}
          <div className="relative z-10 space-y-2.5">
            <div className="space-y-1">
              <div
                role="slider"
                tabIndex={0}
                aria-label="Audio seek position"
                aria-valuemin={0}
                aria-valuemax={Math.round(ps.duration || 0)}
                aria-valuenow={Math.round(ps.currentTime || 0)}
                onClick={(e) => {
                  if (!ps.duration) return;
                  const b = e.currentTarget.getBoundingClientRect();
                  const ratio = Math.max(0, Math.min(1, (e.clientX - b.left) / b.width));
                  reelPlayerStore.seekTo(ratio * ps.duration);
                }}
                className="relative h-2.5 rounded-full bg-slate-800/90 cursor-pointer overflow-hidden"
              >
                {ps.duration > 0 &&
                  ps.sponsorBlockEnabled &&
                  ps.sponsorSegments.map((seg) => {
                    const leftPct = Math.max(0, Math.min(100, (seg.start_sec / ps.duration) * 100));
                    const widthPct = Math.max(0.5, ((seg.end_sec - seg.start_sec) / ps.duration) * 100);
                    return (
                      <div
                        key={seg.uuid}
                        className={`absolute top-0 bottom-0 opacity-75 ${SPONSORBLOCK_COLORS[seg.category]?.barCls || "bg-amber-400"}`}
                        style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                      />
                    );
                  })}
                <div
                  className="absolute top-0 bottom-0 left-0 bg-emerald-400"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[10.5px] font-mono text-slate-300 tabular-nums">
                <span>{formatDuration(ps.currentTime)}</span>
                <span>{ps.duration > 0 ? formatDuration(ps.duration) : "--:--"}</span>
              </div>
            </div>

            <div className="flex items-center justify-center gap-3 sm:gap-4">
              <button
                type="button"
                disabled={!prev}
                onClick={() =>
                  prev &&
                  reelPlayerStore.openVideo(prev.video_id, {
                    title: prev.title,
                    channelId: prev.channel_id || "",
                    channelTitle: prev.channel_title,
                    startSeconds: prev.position_sec || 0,
                    playbackMode: "audio",
                  })
                }
                className="p-2 rounded-full bg-slate-900/80 hover:bg-slate-800 text-slate-200 disabled:opacity-30"
              >
                <SkipBack className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => reelPlayerStore.seekTo(Math.max(0, ps.currentTime - 15))}
                title="Back 15s"
                className="inline-flex items-center gap-0.5 px-2.5 py-1.5 rounded-full bg-slate-900/80 hover:bg-slate-800 text-slate-200 text-[11px] font-mono"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                15
              </button>
              <button
                type="button"
                onClick={() => reelPlayerStore.togglePlayPause()}
                className="w-12 h-12 rounded-full bg-emerald-400 hover:bg-emerald-300 text-slate-950 flex items-center justify-center shadow-lg touch-manipulation active:scale-95 transition"
              >
                {ps.audioLoading ? (
                  <Loader2 className="w-5 h-5 animate-spin" />
                ) : ps.isPlaying ? (
                  <Pause className="w-5 h-5 fill-current" />
                ) : (
                  <Play className="w-5 h-5 fill-current ml-0.5" />
                )}
              </button>
              <button
                type="button"
                onClick={() => reelPlayerStore.seekTo(ps.currentTime + 15)}
                title="Forward 15s"
                className="inline-flex items-center gap-0.5 px-2.5 py-1.5 rounded-full bg-slate-900/80 hover:bg-slate-800 text-slate-200 text-[11px] font-mono"
              >
                15
                <RotateCw className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                disabled={!next}
                onClick={() =>
                  next &&
                  reelPlayerStore.openVideo(next.video_id, {
                    title: next.title,
                    channelId: next.channel_id || "",
                    channelTitle: next.channel_title,
                    startSeconds: next.position_sec || 0,
                    playbackMode: "audio",
                  })
                }
                className="p-2 rounded-full bg-slate-900/80 hover:bg-slate-800 text-slate-200 disabled:opacity-30"
              >
                <SkipForward className="w-4 h-4" />
              </button>
            </div>
          </div>

          {skipToast && (
            <div className="absolute bottom-3 left-3 z-20 inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-950/90 border border-emerald-500/40 text-[11px] text-emerald-200 shadow-lg">
              <span>Skipped {skipToast.label}</span>
              <button
                type="button"
                onClick={() => {
                  reelPlayerStore.seekTo(skipToast.fromSec);
                  setSkipToast(null);
                }}
                className="underline text-emerald-300 hover:text-white font-semibold"
              >
                Undo
              </button>
            </div>
          )}
        </div>
      )}

      {/* AUDIO MINI-BAR (persistent across ALL Credenza apps) */}
      {showAudioMini && (
        <div className="fixed bottom-16 md:bottom-3 left-2 right-2 md:left-auto md:right-4 md:w-[420px] z-40 rounded-xl bg-slate-950/95 backdrop-blur-md border border-emerald-500/40 shadow-2xl overflow-hidden">
          <div className="h-0.5 w-full bg-slate-800">
            <div className="h-full bg-emerald-400 transition-all" style={{ width: `${progressPct}%` }} />
          </div>
          <div className="px-2.5 py-2 flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => onNavigateHash(`#/reel/watch/${encodeURIComponent(ps.videoId || "")}?audio=1`)}
              className="relative w-11 h-8 rounded-md overflow-hidden bg-slate-900 shrink-0"
              title="Open Audio Deck"
            >
              <img src={thumb} alt={ps.title} className="w-full h-full object-cover" />
              <span className="absolute inset-0 bg-black/30 flex items-center justify-center">
                <Headphones className="w-3.5 h-3.5 text-emerald-300" />
              </span>
            </button>

            <button
              type="button"
              onClick={() => onNavigateHash(`#/reel/watch/${encodeURIComponent(ps.videoId || "")}?audio=1`)}
              className="min-w-0 flex-1 text-left"
            >
              <div className="text-xs font-semibold text-slate-100 truncate">{ps.title || ps.videoId}</div>
              <div className="text-[10.5px] text-slate-400 truncate">
                {ps.channelTitle || "YouTube"} · {formatDuration(ps.currentTime)}
                {ps.duration > 0 ? ` / ${formatDuration(ps.duration)}` : ""}
              </div>
            </button>

            <button
              type="button"
              onClick={() => reelPlayerStore.togglePlayPause()}
              className="w-9 h-9 rounded-full bg-emerald-400 hover:bg-emerald-300 text-slate-950 flex items-center justify-center shrink-0 touch-manipulation"
              aria-label={ps.isPlaying ? "Pause audio" : "Play audio"}
            >
              {ps.audioLoading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : ps.isPlaying ? (
                <Pause className="w-4 h-4 fill-current" />
              ) : (
                <Play className="w-4 h-4 fill-current ml-0.5" />
              )}
            </button>

            {next && (
              <button
                type="button"
                onClick={() =>
                  reelPlayerStore.openVideo(next.video_id, {
                    title: next.title,
                    channelId: next.channel_id || "",
                    channelTitle: next.channel_title,
                    startSeconds: next.position_sec || 0,
                    playbackMode: "audio",
                  })
                }
                title={`Next: ${next.title}`}
                className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300 shrink-0"
              >
                <SkipForward className="w-4 h-4" />
              </button>
            )}

            <button
              type="button"
              onClick={() => reelPlayerStore.closePlayer()}
              title="Close audio player"
              className="p-1.5 rounded-lg hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 shrink-0"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
      </>
      )}
    </>
  );
};

// Standalone chromeless popout player for ?popout=1 browser windows (entry player on desktop)
export const ReelPopoutPlayer: React.FC<{ videoId: string; startSeconds?: number }> = ({
  videoId,
  startSeconds = 0,
}) => {
  const ps = useReelPlayerState();
  const mountRef = useRef<HTMLDivElement | null>(null);
  const playerRef = useRef<YTPlayerInstance | null>(null);
  const readyRef = useRef(false);
  const lastLoadedVidRef = useRef<string | null>(null);
  const skippedUuidsRef = useRef<Set<string>>(new Set());
  const lastSaveRef = useRef<number>(0);
  const skipToastTimerRef = useRef<number | null>(null);
  const resizeTimerRef = useRef<number | null>(null);
  const bcRef = useRef<BroadcastChannel | null>(null);

  const [activeVideoId, setActiveVideoId] = useState(videoId);
  const [title, setTitle] = useState("");
  const [hasBrief, setHasBrief] = useState(false);
  const [queue, setQueue] = useState<ReelQueueItem[]>([]);
  const [trayOpen, setTrayOpen] = useState(false);
  const [trayTab, setTrayTab] = useState<"queue" | "brief">("queue");
  const [queueLoading, setQueueLoading] = useState(false);
  const [brief, setBrief] = useState<ReelAiBriefResponse | null>(null);
  const [briefLoading, setBriefLoading] = useState(false);
  const [briefError, setBriefError] = useState<string | null>(null);
  const [sponsorEnabled, setSponsorEnabled] = useState(true);
  const [sponsorSegments, setSponsorSegments] = useState<ReelSponsorSegment[]>([]);
  const [skipToast, setSkipToast] = useState<{ label: string; fromSec: number } | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const demoMode = IS_DEMO_MODE;

  useEffect(() => {
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const toggleFullscreen = useCallback(() => {
    if (document.fullscreenElement) {
      void document.exitFullscreen().catch(() => undefined);
    } else {
      void document.documentElement.requestFullscreen().catch(() => undefined);
    }
  }, []);

  const activeVideoIdRef = useRef(activeVideoId);
  activeVideoIdRef.current = activeVideoId;
  const titleRef = useRef(title);
  titleRef.current = title;
  const queueRef = useRef(queue);
  queueRef.current = queue;
  const psRef = useRef(ps);
  psRef.current = ps;
  const startSecRef = useRef(startSeconds);
  startSecRef.current = startSeconds;
  const sponsorEnabledRef = useRef(sponsorEnabled);
  sponsorEnabledRef.current = sponsorEnabled;
  const sponsorSegmentsRef = useRef(sponsorSegments);
  sponsorSegmentsRef.current = sponsorSegments;

  const postMsg = useCallback((msg: ReelPopoutMessage) => {
    try {
      bcRef.current?.postMessage(msg);
    } catch {
      // ignore
    }
  }, []);

  const saveProgress = useCallback((targetVid?: string | null) => {
    const vid = targetVid ?? activeVideoIdRef.current;
    const p = playerRef.current;
    if (!vid || !p) return;
    try {
      const cur = p.getCurrentTime() || 0;
      const dur = Math.round(p.getDuration() || 0);
      if (cur >= 2) {
        void reelApi
          .updateVideoState(vid, {
            position_sec: cur,
            duration_sec: dur > 0 ? dur : undefined,
            touch_played: true,
          })
          .catch(() => {});
      }
    } catch {
      // ignore
    }
  }, []);

  const fetchQueue = useCallback(() => {
    setQueueLoading(true);
    reelApi
      .getQueue()
      .then((items) => setQueue(items))
      .catch(() => {})
      .finally(() => setQueueLoading(false));
  }, []);

  const switchToVideo = useCallback(
    (nextVid: string, opts?: { title?: string; startSeconds?: number }) => {
      const prevVid = activeVideoIdRef.current;
      if (prevVid && prevVid !== nextVid) {
        saveProgress(prevVid);
      }
      skippedUuidsRef.current = new Set();
      setSkipToast(null);
      setSponsorSegments([]);
      setBrief(null);
      setBriefError(null);
      setHasBrief(false);
      setActiveVideoId(nextVid);
      if (opts?.title) setTitle(opts.title);
      lastLoadedVidRef.current = nextVid;
      const startSec = opts?.startSeconds && opts.startSeconds > 3 ? Math.floor(opts.startSeconds) : 0;
      try {
        playerRef.current?.loadVideoById({ videoId: nextVid, startSeconds: startSec });
      } catch {
        // ignore
      }
      postMsg({
        type: "popout_state",
        alive: true,
        videoId: nextVid,
        title: opts?.title,
      });
    },
    [postMsg, saveProgress]
  );

  const playQueueItem = useCallback(
    (item: ReelQueueItem) => {
      switchToVideo(item.video_id, {
        title: item.title || item.video_id,
        startSeconds: item.position_sec || 0,
      });
    },
    [switchToVideo]
  );

  const handleRemoveQueueItem = useCallback(
    (e: React.MouseEvent, targetId: string) => {
      e.stopPropagation();
      reelApi
        .removeFromQueue(targetId)
        .then(() => {
          setQueue((prev) => prev.filter((it) => it.video_id !== targetId));
          postMsg({ type: "queue_updated" });
        })
        .catch(() => {});
    },
    [postMsg]
  );

  const handleGenerateBrief = useCallback(
    async (force = false) => {
      const vid = activeVideoIdRef.current;
      if (!vid) return;
      setBriefLoading(true);
      setBriefError(null);
      try {
        const res = await reelApi.generateAiBrief(vid, force);
        if (activeVideoIdRef.current === vid) {
          setBrief(res);
          setHasBrief(true);
        }
      } catch (e) {
        if (activeVideoIdRef.current === vid) {
          setBriefError(e instanceof Error ? e.message : "Failed to generate AI Brief.");
        }
      } finally {
        setBriefLoading(false);
      }
    },
    []
  );

  const handleOpenDetails = useCallback(() => {
    const vid = activeVideoIdRef.current;
    if (!vid) return;
    postMsg({ type: "open_details", videoId: vid });
    try {
      if (window.opener && !window.opener.closed) {
        window.opener.focus();
        return;
      }
    } catch {
      // ignore
    }
    window.open(`${window.location.pathname}#/reel/watch/${encodeURIComponent(vid)}`, "_blank");
  }, [postMsg]);

  // Persist popout window dimensions on resize (debounced 300ms)
  useEffect(() => {
    const onResize = () => {
      if (resizeTimerRef.current !== null) window.clearTimeout(resizeTimerRef.current);
      resizeTimerRef.current = window.setTimeout(() => {
        reelPlayerStore.savePopoutSize(window.outerWidth, window.outerHeight);
      }, 300);
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      if (resizeTimerRef.current !== null) window.clearTimeout(resizeTimerRef.current);
    };
  }, []);

  // Load SponsorBlock setting once on mount
  useEffect(() => {
    reelApi
      .getStatus()
      .then((st) => setSponsorEnabled(Boolean(st.sponsorblock_enabled ?? true)))
      .catch(() => {});
  }, []);

  // BroadcastChannel setup & unload announcements
  useEffect(() => {
    if (typeof BroadcastChannel !== "undefined") {
      try {
        const bc = new BroadcastChannel(REEL_POPOUT_CHANNEL);
        bcRef.current = bc;
        bc.onmessage = (ev: MessageEvent) => {
          const msg = ev.data as ReelPopoutMessage | null;
          if (!msg || typeof msg !== "object") return;
          if (msg.type === "ping") {
            postMsg({
              type: "popout_state",
              alive: true,
              videoId: activeVideoIdRef.current,
              title: titleRef.current,
            });
          } else if (msg.type === "play_video") {
            switchToVideo(msg.videoId, {
              title: msg.title,
              startSeconds: msg.startSeconds,
            });
          } else if (msg.type === "seek_to") {
            if (!msg.videoId || msg.videoId === activeVideoIdRef.current) {
              try {
                playerRef.current?.seekTo(Math.max(0, msg.seconds), true);
                playerRef.current?.playVideo();
              } catch {
                // ignore
              }
            }
          } else if (msg.type === "pause") {
            try {
              playerRef.current?.pauseVideo();
            } catch {
              // ignore
            }
          } else if (msg.type === "queue_updated") {
            fetchQueue();
          }
        };
      } catch {
        // ignore
      }
    }

    const onUnload = () => {
      saveProgress(activeVideoIdRef.current);
      postMsg({ type: "popout_state", alive: false, videoId: null });
    };
    window.addEventListener("beforeunload", onUnload);
    window.addEventListener("pagehide", onUnload);
    return () => {
      window.removeEventListener("beforeunload", onUnload);
      window.removeEventListener("pagehide", onUnload);
      try {
        bcRef.current?.postMessage({
          type: "popout_state",
          alive: false,
          videoId: null,
        } satisfies ReelPopoutMessage);
        bcRef.current?.close();
      } catch {
        // ignore
      }
      bcRef.current = null;
    };
  }, [fetchQueue, postMsg, saveProgress, switchToVideo]);

  // Announce active state whenever activeVideoId or title changes
  useEffect(() => {
    postMsg({
      type: "popout_state",
      alive: true,
      videoId: activeVideoId,
      title,
    });
  }, [activeVideoId, title, postMsg]);

  // Sync if prop videoId changes externally
  useEffect(() => {
    if (videoId === activeVideoIdRef.current) return;
    switchToVideo(videoId, { startSeconds });
  }, [videoId, startSeconds, switchToVideo]);

  // Fetch metadata & SponsorBlock segments whenever active video changes
  useEffect(() => {
    let cancelled = false;
    skippedUuidsRef.current = new Set();
    setSkipToast(null);
    setBrief(null);
    setBriefError(null);
    setHasBrief(false);

    reelApi
      .getVideoDetail(activeVideoId)
      .then((d) => {
        if (cancelled) return;
        setTitle(d.title);
        setHasBrief(Boolean(d.has_brief));
      })
      .catch(() => {});

    if (sponsorEnabled) {
      reelApi
        .getSponsorBlock(activeVideoId)
        .then((res) => {
          if (!cancelled) setSponsorSegments(res.segments || []);
        })
        .catch(() => {
          if (!cancelled) setSponsorSegments([]);
        });
    } else {
      setSponsorSegments([]);
    }

    return () => {
      cancelled = true;
    };
  }, [activeVideoId, sponsorEnabled]);

  // Auto-load cached AI brief when opening Brief tab
  useEffect(() => {
    if (!trayOpen || trayTab !== "brief" || brief || briefLoading || !hasBrief) return;
    void handleGenerateBrief(false);
  }, [trayOpen, trayTab, brief, briefLoading, hasBrief, handleGenerateBrief]);

  // Load queue on mount and refresh whenever popout regains focus
  useEffect(() => {
    fetchQueue();
    const onFocus = () => fetchQueue();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [fetchQueue]);

  // Live-sync volume/mute into the popout YT player
  useEffect(() => {
    if (!readyRef.current || !playerRef.current) return;
    try {
      playerRef.current.setVolume(ps.volume);
      if (ps.muted) playerRef.current.mute();
      else playerRef.current.unMute();
    } catch {
      // ignore
    }
  }, [ps.volume, ps.muted]);

  // Create YT.Player once for the popout window lifetime
  useEffect(() => {
    if (demoMode || !mountRef.current || playerRef.current) return;
    let cancelled = false;
    loadYouTubeIframeApi().then(() => {
      if (cancelled || !mountRef.current || !window.YT?.Player || playerRef.current) return;
      const inner = document.createElement("div");
      mountRef.current.innerHTML = "";
      mountRef.current.appendChild(inner);
      const initVid = activeVideoIdRef.current;
      const initStart = startSecRef.current;
      const player = new window.YT.Player(inner, {
        width: "100%",
        height: "100%",
        videoId: initVid,
        playerVars: {
          autoplay: 1,
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          start: initStart > 3 ? Math.floor(initStart) : 0,
          origin: window.location.origin,
        },
        events: {
          onReady: () => {
            if (cancelled) return;
            readyRef.current = true;
            lastLoadedVidRef.current = initVid;
            try {
              player.setVolume(psRef.current.volume);
              if (psRef.current.muted) player.mute();
              else player.unMute();
            } catch {
              // ignore
            }
          },
          onStateChange: (e: { data: number }) => {
            if (e.data === 2) {
              saveProgress(activeVideoIdRef.current);
            } else if (e.data === 0) {
              const curVid = activeVideoIdRef.current;
              const dur = Math.round(playerRef.current?.getDuration() || 0);
              if (curVid) {
                void reelApi
                  .updateVideoState(curVid, {
                    position_sec: dur,
                    duration_sec: dur || undefined,
                    watched: true,
                  })
                  .catch(() => {});
              }
              const q = queueRef.current;
              const idx = q.findIndex((it) => it.video_id === curVid);
              const nextItem =
                idx >= 0 ? q[idx + 1] : q.find((it) => it.video_id !== curVid);
              if (curVid && idx >= 0) {
                setQueue((prev) => prev.filter((it) => it.video_id !== curVid));
                void reelApi
                  .removeFromQueue(curVid)
                  .then(() => postMsg({ type: "queue_updated" }))
                  .catch(() => {});
              }
              if (nextItem) {
                playQueueItem(nextItem);
              }
            }
          },
        },
      });
      playerRef.current = player;
    });
    return () => {
      cancelled = true;
      readyRef.current = false;
      try {
        playerRef.current?.destroy();
      } catch {
        // ignore
      }
      playerRef.current = null;
    };
  }, [demoMode, playQueueItem, postMsg, saveProgress]);

  // 1s poll for SponsorBlock auto-skip & 10s progress saves
  useEffect(() => {
    if (demoMode) return;
    const timer = window.setInterval(() => {
      const p = playerRef.current;
      const curVid = activeVideoIdRef.current;
      if (!p || !readyRef.current || !curVid) return;
      let st = -1;
      let cur = 0;
      let dur = 0;
      try {
        st = p.getPlayerState();
        cur = p.getCurrentTime() || 0;
        dur = p.getDuration() || 0;
      } catch {
        return;
      }
      if (st !== 1) return;

      const segs = sponsorSegmentsRef.current;
      if (sponsorEnabledRef.current && segs.length > 0) {
        for (const seg of segs) {
          if (
            seg.action_type === "skip" &&
            !skippedUuidsRef.current.has(seg.uuid) &&
            cur >= seg.start_sec &&
            cur < seg.end_sec - 0.5
          ) {
            skippedUuidsRef.current.add(seg.uuid);
            p.seekTo(seg.end_sec, true);
            const meta = SPONSORBLOCK_COLORS[seg.category];
            setSkipToast({ label: meta?.label || seg.category, fromSec: seg.start_sec });
            if (skipToastTimerRef.current !== null) window.clearTimeout(skipToastTimerRef.current);
            skipToastTimerRef.current = window.setTimeout(() => setSkipToast(null), 4500);
            break;
          }
        }
      }

      const now = Date.now();
      if (now - lastSaveRef.current >= 10000 && cur >= 2) {
        lastSaveRef.current = now;
        void reelApi
          .updateVideoState(curVid, {
            position_sec: cur,
            duration_sec: dur > 0 ? Math.round(dur) : undefined,
            touch_played: true,
          })
          .catch(() => {});
      }
    }, 1000);
    return () => {
      window.clearInterval(timer);
      if (skipToastTimerRef.current !== null) window.clearTimeout(skipToastTimerRef.current);
    };
  }, [demoMode]);

  const curQueueIdx = queue.findIndex((it) => it.video_id === activeVideoId);
  const nextQueueItem =
    curQueueIdx >= 0
      ? queue[curQueueIdx + 1] ?? null
      : queue.find((it) => it.video_id !== activeVideoId) ?? null;

  return (
    <div className="h-screen w-screen bg-black flex flex-col overflow-hidden">
      <div className="app-wco-drag-strip shrink-0 w-full bg-[#060a14] border-b border-slate-800/70 app-drag-region items-center px-3 text-[10.5px] font-semibold text-slate-400 truncate">
        {title || "Reel Player"}
      </div>
      <div
        className="flex-1 min-h-0 relative"
        style={{ filter: ps.brightness !== 100 ? `brightness(${ps.brightness}%)` : undefined }}
      >
        {demoMode ? (
          <div className="w-full h-full flex items-center justify-center text-slate-300 text-sm">
            Demo Popout Preview: {title || activeVideoId}
          </div>
        ) : (
          <div ref={mountRef} className="w-full h-full [&>iframe]:w-full [&>iframe]:h-full" />
        )}

        {skipToast && (
          <div className="absolute bottom-3 left-3 z-20 inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-950/90 border border-emerald-500/40 text-[11px] text-emerald-200 shadow-lg">
            <span>Skipped {skipToast.label}</span>
            <button
              type="button"
              onClick={() => {
                try {
                  playerRef.current?.seekTo(Math.max(0, skipToast.fromSec), true);
                } catch {
                  // ignore
                }
                setSkipToast(null);
              }}
              className="underline text-emerald-300 hover:text-white font-semibold"
            >
              Undo
            </button>
          </div>
        )}
      </div>

      {trayOpen && (
        <div className="max-h-52 overflow-y-auto bg-[#0b1120] border-t border-slate-800 shrink-0">
          <div className="sticky top-0 z-10 px-3 py-1 bg-[#0b1120]/95 border-b border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
            <div className="inline-flex items-center gap-1 bg-slate-900/90 border border-slate-800 rounded-md p-0.5">
              <button
                type="button"
                onClick={() => setTrayTab("queue")}
                className={`px-2 py-0.5 rounded text-[10.5px] font-semibold transition ${
                  trayTab === "queue"
                    ? "bg-rose-500/25 text-rose-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Up Next ({queue.length})
              </button>
              <button
                type="button"
                onClick={() => setTrayTab("brief")}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10.5px] font-semibold transition ${
                  trayTab === "brief"
                    ? "bg-rose-500/25 text-rose-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Sparkles className="w-3 h-3" />
                AI Brief
              </button>
            </div>

            {trayTab === "queue" ? (
              <button
                type="button"
                onClick={fetchQueue}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded hover:bg-slate-800 text-slate-300"
                title="Refresh queue"
              >
                <RefreshCw className={`w-3 h-3 ${queueLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleGenerateBrief(Boolean(brief))}
                disabled={briefLoading}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-slate-950 text-[10.5px] font-bold"
              >
                <Sparkles className="w-3 h-3" />
                {briefLoading ? "Summarizing…" : brief ? "Regenerate" : "Summarize"}
              </button>
            )}
          </div>

          {trayTab === "queue" ? (
            queue.length === 0 ? (
              <div className="px-3 py-4 text-center text-[11px] text-slate-500">
                Your queue is empty. Add videos from Reel to see them here.
              </div>
            ) : (
              <div className="divide-y divide-slate-800/60">
                {queue.map((item) => {
                  const isActive = item.video_id === activeVideoId;
                  return (
                    <div
                      key={item.video_id}
                      role="button"
                      tabIndex={0}
                      onClick={() => playQueueItem(item)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          playQueueItem(item);
                        }
                      }}
                      className={`px-3 py-1.5 flex items-center gap-2.5 cursor-pointer transition-colors ${
                        isActive ? "bg-rose-500/15" : "hover:bg-slate-800/70"
                      }`}
                    >
                      <div className="relative w-16 h-9 rounded overflow-hidden bg-slate-900 shrink-0">
                        {item.thumbnail_url ? (
                          <img
                            src={item.thumbnail_url}
                            alt=""
                            className="w-full h-full object-cover"
                          />
                        ) : null}
                        {item.duration_sec ? (
                          <span className="absolute bottom-0.5 right-0.5 px-1 rounded bg-black/80 text-[9px] font-mono text-slate-200 leading-tight">
                            {formatDuration(item.duration_sec)}
                          </span>
                        ) : null}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div
                          className={`text-[11px] font-medium truncate ${
                            isActive ? "text-rose-200" : "text-slate-200"
                          }`}
                        >
                          {item.title || item.video_id}
                        </div>
                        <div className="text-[10px] text-slate-400 truncate">
                          {item.channel_title}
                          {isActive ? " · Playing" : ""}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={(e) => handleRemoveQueueItem(e, item.video_id)}
                        className="p-1 rounded hover:bg-slate-700 text-slate-500 hover:text-rose-300 shrink-0"
                        title="Remove from queue"
                        aria-label="Remove from queue"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )
          ) : (
            <div className="p-3 space-y-2.5 text-[11.5px]">
              {briefError && (
                <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-2.5 py-1.5 text-rose-200">
                  {briefError}
                </div>
              )}
              {!brief && !briefLoading && !briefError && (
                <div className="text-center text-slate-400 py-3">
                  No AI Brief yet for this video. Click <span className="text-rose-300 font-semibold">Summarize</span> to generate takeaways and chapter highlights.
                </div>
              )}
              {briefLoading && !brief && (
                <div className="text-center text-slate-400 py-3">Generating AI Brief…</div>
              )}
              {brief && (
                <>
                  <p className="text-slate-200 leading-relaxed">{brief.summary}</p>
                  {brief.takeaways.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-rose-300">
                        Key Takeaways
                      </div>
                      <ul className="space-y-0.5 list-disc list-inside text-slate-300 leading-snug">
                        {brief.takeaways.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {brief.chapters.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Highlights
                      </div>
                      <div className="space-y-1">
                        {brief.chapters.map((ch, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => {
                              try {
                                playerRef.current?.seekTo(parseTimeLabelToSec(ch.time), true);
                                playerRef.current?.playVideo();
                              } catch {
                                // ignore
                              }
                            }}
                            className="w-full text-left px-2 py-1 rounded bg-slate-900/80 hover:bg-slate-800 border border-slate-800 transition flex items-start gap-2"
                          >
                            <span className="font-mono text-[10px] text-rose-400 shrink-0 tabular-nums pt-0.5">
                              {ch.time}
                            </span>
                            <span className="text-slate-200 font-medium leading-snug">
                              {ch.title}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      )}

      <div className="px-3 py-1.5 bg-[#0d1424] border-t border-slate-800 flex items-center gap-2 text-xs shrink-0">
        <div className="min-w-0 flex-1 truncate font-semibold text-slate-200">
          {title || activeVideoId}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => {
              if (trayOpen && trayTab === "queue") {
                setTrayOpen(false);
              } else {
                setTrayTab("queue");
                setTrayOpen(true);
              }
            }}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] transition-colors ${
              trayOpen && trayTab === "queue"
                ? "bg-rose-500/25 text-rose-200 border border-rose-500/40"
                : "bg-slate-800 hover:bg-slate-700 text-slate-200 border border-transparent"
            }`}
            title="Toggle Up Next queue"
          >
            <ListVideo className="w-3.5 h-3.5" />
            Queue ({queue.length})
          </button>
          {nextQueueItem && (
            <button
              type="button"
              onClick={() => playQueueItem(nextQueueItem)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
              title={`Next: ${nextQueueItem.title}`}
            >
              <SkipForward className="w-3.5 h-3.5" />
              Next
            </button>
          )}
          <button
            type="button"
            onClick={handleOpenDetails}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300 text-[11px]"
            title="Open Transcript, AI Brief & Comments in Credenza"
          >
            <FileText className="w-3.5 h-3.5" />
            Details
          </button>
        </div>

        <div
          className="flex items-center gap-1.5 shrink-0"
          onWheel={(e) => {
            e.preventDefault();
            reelPlayerStore.nudgeVolume(e.deltaY < 0 ? 1 : -1);
          }}
          title="Expanded low-volume taper (0–20% in 1% steps). Scroll wheel nudges ±1%."
        >
          <button
            type="button"
            onClick={() => reelPlayerStore.toggleMute()}
            className="text-slate-300 hover:text-white inline-flex items-center gap-1 text-[11px] font-mono tabular-nums min-w-[44px]"
            title={ps.muted || ps.volume === 0 ? "Unmute" : "Mute"}
            aria-label={ps.muted || ps.volume === 0 ? "Unmute" : "Mute"}
          >
            {ps.muted || ps.volume === 0 ? (
              <VolumeX className="w-3.5 h-3.5 text-rose-400" />
            ) : (
              <Volume2 className="w-3.5 h-3.5 text-cyan-300" />
            )}
            <span className={ps.muted || ps.volume === 0 ? "text-rose-300" : "text-cyan-300"}>
              {ps.muted ? 0 : ps.volume}%
            </span>
          </button>
          <input
            type="range"
            min={0}
            max={VOLUME_SLIDER_MAX}
            step={1}
            value={ps.muted ? 0 : volumePctToSlider(ps.volume)}
            onChange={(e) => reelPlayerStore.setVolume(volumeSliderToPct(Number(e.target.value)))}
            className="w-28 accent-cyan-400 cursor-pointer"
            aria-label="Volume"
          />
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => reelPlayerStore.setBrightness(100)}
            className="inline-flex items-center gap-1 text-amber-300 hover:text-amber-200 text-[11px] font-mono tabular-nums"
            title="Reset brightness to 100%"
          >
            <Sun className="w-3.5 h-3.5" />
            {ps.brightness}%
          </button>
          <input
            type="range"
            min={30}
            max={150}
            step={5}
            value={ps.brightness}
            onChange={(e) => reelPlayerStore.setBrightness(Number(e.target.value))}
            className="w-20 accent-amber-400 cursor-pointer"
            aria-label="Video brightness"
          />
        </div>

        <button
          type="button"
          onClick={toggleFullscreen}
          className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 shrink-0 transition"
          title={isFullscreen ? "Exit Fullscreen" : "Fullscreen (zero title bar)"}
          aria-label={isFullscreen ? "Exit Fullscreen" : "Fullscreen"}
        >
          {isFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
        </button>

        <button
          type="button"
          onClick={() => {
            try {
              if (window.top && window.top !== window) window.top.close();
              else window.close();
            } catch {
              window.close();
            }
          }}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] shrink-0"
        >
          Close
        </button>
      </div>
    </div>
  );
};
