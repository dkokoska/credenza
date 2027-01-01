import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api as stocksApi } from "../../apps/stocks/api";
import { coreApi } from "../api";
import { DeskFrameView } from "../components/DeskFrameView";
import { DeskMusicView } from "../components/DeskMusicView";
import { DeskVideoView } from "../components/DeskVideoView";
import { MetisWorkspacePanel, type MetisTab } from "../components/MetisWorkspacePanel";
import { parseDebatePrefillFromHash } from "../metis/debateHash";
import { useMetisMoodEngine } from "../metis/useMetisMoodEngine";
import type { DebatePrefill, DebateStageState } from "../metis/types";
import { DeskClockWeatherCard, type DeskLeftPaneMode } from "../desk/DeskClockWeatherCard";
import { DeskControlBar } from "../desk/DeskControlBar";
import { DeskNotesAndAiCard, DeskTasksContext, type DeskRightPaneMode } from "../desk/DeskNotesAndAiCard";
import { useDeskVitals } from "../desk/useDeskVitals";
import { DeskMarketsTicker } from "../desk/DeskTickerBar";
import {
  CLOCK_24H_STORAGE_KEY,
  DESK_EXT_TICKER_KEY,
  DESK_THEMES,
  HIDE_MARKETS_TICKER_KEY,
  PINNED_MODE_STORAGE_KEY,
  SCRATCHPAD_STORAGE_KEY,
  THEME_STORAGE_KEY,
  type DeskThemeId,
} from "../desk/deskThemes";
import {
  type DeskViewMode,
  type PortfolioDayPnlSummary,
  type TickerItem,
  playTimerChime,
} from "../desk/deskUtils";
import { consumePendingDeskVideo, type DeskRequestedVideo } from "../desk/deskVideoBridge";
import { metisApi } from "../metis/api";
import type { MetisDeskPadState, MetisDeskTimerState, MetisUiCommand } from "../metis/types";
import { useMetisController } from "../metis/useMetisController";
import type {
  DeskWeatherResponse,
  SystemSettingsResponse,
} from "../types";

const SidequestApp = React.lazy(() =>
  import("../../apps/sidequest/SidequestApp").then((m) => ({ default: m.SidequestApp }))
);

interface Props {
  hash: string;
  onNavigateHash: (hash: string) => void;
}

export const CredenzaCompanionDeck: React.FC<Props> = ({ hash, onNavigateHash }) => {
  const { initialAppParam } = useMemo(() => {
    const qIdx = hash.indexOf("?");
    if (qIdx < 0) return { initialAppParam: "" };
    const params = new URLSearchParams(hash.slice(qIdx + 1));
    return {
      initialAppParam: params.get("app") || "",
    };
  }, [hash]);

  const [mainAppId, setMainAppId] = useState<string>(initialAppParam || "stocks");
  const [autoFollow, setAutoFollow] = useState<boolean>(() => {
    try {
      return localStorage.getItem(PINNED_MODE_STORAGE_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const autoFollowRef = useRef<boolean>(autoFollow);
  useEffect(() => {
    autoFollowRef.current = autoFollow;
  }, [autoFollow]);

  const [requestedVideo, setRequestedVideo] = useState<DeskRequestedVideo | null>(() =>
    consumePendingDeskVideo()
  );

  const [viewMode, setViewMode] = useState<DeskViewMode>(() => {
    if (requestedVideo) return "video";
    if (initialAppParam === "sidequest") return "sidequest";
    if (initialAppParam === "watchroom") return "video";
    if (initialAppParam === "photos") return "frame";
    return "desk";
  });
  const viewModeRef = useRef<DeskViewMode>(viewMode);
  useEffect(() => {
    viewModeRef.current = viewMode;
  }, [viewMode]);

  const [videoMounted, setVideoMounted] = useState(
    () => initialAppParam === "watchroom" || Boolean(requestedVideo)
  );
  useEffect(() => {
    if (viewMode === "video") {
      setVideoMounted(true);
    }
  }, [viewMode]);

  const [videoRefreshToken, setVideoRefreshToken] = useState(0);
  const [requestedVideoPreset, setRequestedVideoPreset] = useState<{ presetId: string; nonce: number } | null>(null);
  const [requestedFrameSource, setRequestedFrameSource] = useState<{ source: string; nonce: number } | null>(null);
  const [musicRefreshToken, setMusicRefreshToken] = useState(0);
  const [stopVideoSignal, setStopVideoSignal] = useState(0);
  const [pauseMusicSignal, setPauseMusicSignal] = useState(0);
  const [videoNowPlaying, setVideoNowPlaying] = useState<{
    isPlaying: boolean;
    title: string;
    subtitle: string;
  }>({ isPlaying: false, title: "", subtitle: "" });
  const [musicNowPlaying, setMusicNowPlaying] = useState<{
    connected: boolean;
    isPlaying: boolean;
    title: string;
    subtitle: string;
  }>({ connected: false, isPlaying: false, title: "", subtitle: "" });

  const handleVideoPlaybackStart = useCallback((info: { title: string; subtitle?: string }) => {
    setVideoNowPlaying({
      isPlaying: true,
      title: info.title,
      subtitle: info.subtitle || "",
    });
    setPauseMusicSignal((n) => n + 1);
  }, []);

  const handleVideoPlaybackStop = useCallback(() => {
    setVideoNowPlaying((prev) => (prev.isPlaying ? { ...prev, isPlaying: false } : prev));
  }, []);

  const handleMusicPlaybackStart = useCallback((info: { title: string; subtitle?: string }) => {
    setMusicNowPlaying((prev) => ({
      ...prev,
      connected: true,
      isPlaying: true,
      title: info.title || prev.title,
      subtitle: info.subtitle || prev.subtitle,
    }));
    setStopVideoSignal((n) => n + 1);
    setVideoNowPlaying((prev) => (prev.isPlaying ? { ...prev, isPlaying: false } : prev));
  }, []);

  const handleMusicStateChange = useCallback(
    (st: { connected: boolean; isPlaying: boolean; title: string; subtitle: string }) => {
      setMusicNowPlaying(st);
    },
    []
  );

  const [showMarketsTicker, setShowMarketsTicker] = useState<boolean>(() => {
    try {
      return localStorage.getItem(HIDE_MARKETS_TICKER_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const [themeId, setThemeId] = useState<DeskThemeId>(() => {
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY) as DeskThemeId | null;
      return saved && saved in DESK_THEMES ? saved : "midnight";
    } catch {
      return "midnight";
    }
  });
  const [leftPaneMode, setLeftPaneMode] = useState<DeskLeftPaneMode>(() => {
    try {
      const saved = localStorage.getItem("credenza_desk_left_pane_v1");
      return saved === "weather" || saved === "metis" ? saved : "metis";
    } catch {
      return "metis";
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem("credenza_desk_left_pane_v1", leftPaneMode);
    } catch {
      // Ignore
    }
  }, [leftPaneMode]);
  const [rightPaneMode, setRightPaneMode] = useState<DeskRightPaneMode>(() => {
    try {
      const saved = localStorage.getItem("credenza_desk_right_pane_v1");
      return saved === "tasks" || saved === "timer" || saved === "sys" || saved === "debate" || saved === "pad"
        ? saved
        : "pad";
    } catch {
      return "pad";
    }
  });
  const lastNonDebateRightPaneRef = useRef<DeskRightPaneMode>("pad");
  useEffect(() => {
    if (rightPaneMode !== "debate") {
      lastNonDebateRightPaneRef.current = rightPaneMode;
    }
  }, [rightPaneMode]);
  const [debateStageState, setDebateStageState] = useState<DebateStageState | null>(null);
  const [debatePrefill, setDebatePrefill] = useState<DebatePrefill | null>(null);
  const [requestedMetisTab, setRequestedMetisTab] = useState<{ tab: MetisTab; seq: number } | null>(null);
  const prevDebateActiveRef = useRef(false);
  useEffect(() => {
    const nowActive = Boolean(debateStageState?.active);
    if (nowActive && !prevDebateActiveRef.current) {
      setLeftPaneMode("metis");
      setRightPaneMode("debate");
    }
    prevDebateActiveRef.current = nowActive;
  }, [debateStageState?.active]);
  useEffect(() => {
    try {
      localStorage.setItem("credenza_desk_right_pane_v1", rightPaneMode);
    } catch {
      // Ignore
    }
  }, [rightPaneMode]);
  const {
    vitals,
    history: vitalsHistory,
    loading: vitalsLoading,
    error: vitalsError,
    refresh: refreshVitals,
  } = useDeskVitals({ fastMode: viewMode === "desk" && rightPaneMode === "sys" });
  const theme = DESK_THEMES[themeId];

  useEffect(() => {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, themeId);
    } catch {
      // Ignore
    }
  }, [themeId]);

  const rootRef = useRef<HTMLDivElement | null>(null);
  const checkDomFullscreen = () =>
    typeof document !== "undefined" &&
    Boolean(
      document.fullscreenElement ||
        (document as unknown as { webkitFullscreenElement?: Element | null }).webkitFullscreenElement
    );
  const checkBrowserFullscreen = () =>
    typeof window !== "undefined" &&
    Math.abs(window.innerWidth - window.screen.width) <= 2 &&
    Math.abs(window.innerHeight - window.screen.height) <= 2;

  const [isDomFullscreen, setIsDomFullscreen] = useState<boolean>(checkDomFullscreen);
  const [isBrowserFullscreen, setIsBrowserFullscreen] = useState<boolean>(checkBrowserFullscreen);
  const [fullscreenNotice, setFullscreenNotice] = useState<string | null>(null);
  const isFullscreen = isDomFullscreen || isBrowserFullscreen;

  const showFsNotice = useCallback((msg: string) => {
    setFullscreenNotice(msg);
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const prevTitle = document.title;
    document.title = "Credenza Desk Companion";
    return () => {
      document.title = prevTitle;
    };
  }, []);

  const companionClosingRef = useRef(false);

  // Broadcast live Desk Companion presence so the main Sidebar stays shaded while open
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    let ch: BroadcastChannel | null = null;
    try {
      ch = new BroadcastChannel("credenza-companion");
      const announceOpen = () => {
        if (companionClosingRef.current) return;
        try {
          ch?.postMessage({ type: "companion_presence", open: true });
        } catch {
          // ignore
        }
      };
      const announceClosed = () => {
        try {
          ch?.postMessage({ type: "companion_presence", open: false });
        } catch {
          // ignore
        }
      };
      ch.onmessage = (ev: MessageEvent) => {
        if (ev.data?.type === "companion_ping") {
          announceOpen();
        }
      };
      announceOpen();
      const heartbeat = window.setInterval(announceOpen, 5000);
      window.addEventListener("beforeunload", announceClosed);
      window.addEventListener("pagehide", announceClosed);
      return () => {
        window.clearInterval(heartbeat);
        window.removeEventListener("beforeunload", announceClosed);
        window.removeEventListener("pagehide", announceClosed);
        announceClosed();
        ch?.close();
      };
    } catch {
      return undefined;
    }
  }, []);

  useEffect(() => {
    if (!fullscreenNotice) return;
    const t = window.setTimeout(() => setFullscreenNotice(null), 3500);
    return () => window.clearTimeout(t);
  }, [fullscreenNotice]);

  useEffect(() => {
    if (typeof document === "undefined" || typeof window === "undefined") return;
    const syncFsState = () => {
      setIsDomFullscreen(checkDomFullscreen());
      setIsBrowserFullscreen(checkBrowserFullscreen());
    };
    const onFsError = () => {
      showFsNotice("Fullscreen blocked — press F11");
    };
    document.addEventListener("fullscreenchange", syncFsState);
    document.addEventListener("webkitfullscreenchange", syncFsState);
    document.addEventListener("fullscreenerror", onFsError);
    window.addEventListener("resize", syncFsState);
    return () => {
      document.removeEventListener("fullscreenchange", syncFsState);
      document.removeEventListener("webkitfullscreenchange", syncFsState);
      document.removeEventListener("fullscreenerror", onFsError);
      window.removeEventListener("resize", syncFsState);
    };
  }, [showFsNotice]);

  const toggleFullscreen = () => {
    if (typeof document === "undefined") return;
    const docAny = document as unknown as {
      webkitFullscreenElement?: Element | null;
      webkitExitFullscreen?: () => Promise<void> | void;
    };
    try {
      if (document.fullscreenElement || docAny.webkitFullscreenElement) {
        setFullscreenNotice(null);
        if (document.exitFullscreen) {
          void Promise.resolve(document.exitFullscreen()).catch(() => {
            showFsNotice("Press Esc or F11 to exit fullscreen");
          });
        } else if (docAny.webkitExitFullscreen) {
          void Promise.resolve(docAny.webkitExitFullscreen()).catch(() => {
            showFsNotice("Press Esc or F11 to exit fullscreen");
          });
        }
        return;
      }
      if (checkBrowserFullscreen()) {
        showFsNotice("Press F11 to exit browser fullscreen");
        return;
      }
      const target = (rootRef.current || document.documentElement) as HTMLElement & {
        webkitRequestFullscreen?: () => Promise<void> | void;
      };
      if (target.requestFullscreen) {
        setFullscreenNotice(null);
        try {
          void Promise.resolve(target.requestFullscreen({ navigationUI: "hide" })).catch(() => {
            void Promise.resolve(target.requestFullscreen()).catch(() => {
              showFsNotice("Fullscreen blocked — press F11");
            });
          });
        } catch {
          void Promise.resolve(target.requestFullscreen()).catch(() => {
            showFsNotice("Fullscreen blocked — press F11");
          });
        }
      } else if (target.webkitRequestFullscreen) {
        setFullscreenNotice(null);
        void Promise.resolve(target.webkitRequestFullscreen()).catch(() => {
          showFsNotice("Fullscreen blocked — press F11");
        });
      } else {
        showFsNotice("Fullscreen unsupported — press F11");
      }
    } catch {
      showFsNotice("Fullscreen blocked — press F11");
    }
  };

  // ==================== EDITABLE QUICK TIMER (0-999 MIN) ====================
  const [timerDurationSec, setTimerDurationSec] = useState(25 * 60);
  const [remainingMs, setRemainingMs] = useState(25 * 60 * 1000);
  const [timerRunning, setTimerRunning] = useState(false);
  const [timerDone, setTimerDone] = useState(false);
  const [timerMuted, setTimerMuted] = useState(false);
  const [timerLabel, setTimerLabel] = useState("");
  const endTimeRef = useRef<number | null>(null);
  const timerVersionRef = useRef<number>(0);
  const timerHydratedRef = useRef<boolean>(false);

  const broadcastTimerSnapshot = useCallback((t: MetisDeskTimerState) => {
    if (typeof BroadcastChannel === "undefined") return;
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "desk_timer", timer: t });
      ch.close();
    } catch {
      // ignore
    }
  }, []);

  const syncTimerBackend = useCallback(
    (payload: {
      action: string;
      minutes?: number;
      seconds?: number;
      label?: string;
      muted?: boolean;
      emit_ui_command?: boolean;
    }) => {
      void metisApi
        .controlTimer({ emit_ui_command: true, ...payload })
        .then((res) => {
          if (res?.timer) {
            if (res.timer.version > timerVersionRef.current) {
              timerVersionRef.current = res.timer.version;
            }
            timerHydratedRef.current = true;
            broadcastTimerSnapshot(res.timer);
          }
        })
        .catch(() => {
          // keep local responsiveness if offline
        });
    },
    [broadcastTimerSnapshot]
  );

  const applyRemoteTimer = useCallback((t: MetisDeskTimerState) => {
    if (timerHydratedRef.current && t.version <= timerVersionRef.current) {
      return;
    }
    timerHydratedRef.current = true;
    timerVersionRef.current = t.version;
    const durSec = Math.max(0, Number(t.duration_sec || 0));
    setTimerDurationSec(durSec);
    setTimerLabel(t.label || "");
    setTimerMuted(Boolean(t.muted));

    if (t.status === "running") {
      const endMs =
        typeof t.ends_at_epoch_ms === "number" && t.ends_at_epoch_ms > 0
          ? t.ends_at_epoch_ms
          : Date.now() + Math.max(0, Number(t.remaining_ms || 0));
      const left = Math.max(0, endMs - Date.now());
      endTimeRef.current = endMs;
      setRemainingMs(left);
      setTimerDone(left === 0);
      setTimerRunning(left > 0);
    } else if (t.status === "done") {
      endTimeRef.current = null;
      setRemainingMs(0);
      setTimerRunning(false);
      setTimerDone(true);
    } else {
      endTimeRef.current = null;
      setRemainingMs(Math.max(0, Number(t.remaining_ms || 0)));
      setTimerRunning(false);
      setTimerDone(false);
    }
  }, []);

  // ==================== DESK PAD STATE & METIS SYNC ====================
  const [scratchpad, setScratchpad] = useState<string>(() => {
    try {
      return localStorage.getItem(SCRATCHPAD_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  });
  const [copiedNote, setCopiedNote] = useState(false);
  const [padUpdatedByMetis, setPadUpdatedByMetis] = useState(false);
  const scratchpadRef = useRef<string>(scratchpad);
  scratchpadRef.current = scratchpad;
  const padVersionRef = useRef<number>(0);
  const padHydratedRef = useRef<boolean>(false);
  const padDirtyRef = useRef<boolean>(false);
  const padSaveTimerRef = useRef<number | null>(null);
  const metisUpdatedTimerRef = useRef<number | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(SCRATCHPAD_STORAGE_KEY, scratchpad);
    } catch {
      // Ignore
    }
  }, [scratchpad]);

  useEffect(() => {
    return () => {
      if (padSaveTimerRef.current !== null) window.clearTimeout(padSaveTimerRef.current);
      if (metisUpdatedTimerRef.current !== null) window.clearTimeout(metisUpdatedTimerRef.current);
    };
  }, []);

  const broadcastDeskPadSnapshot = useCallback((pad: MetisDeskPadState) => {
    if (typeof BroadcastChannel === "undefined") return;
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "desk_pad", pad });
      ch.close();
    } catch {
      // ignore
    }
  }, []);

  const syncDeskPadBackend = useCallback(
    (payload: {
      action: "read" | "replace" | "append" | "prepend" | "clear";
      content?: string;
      updated_by?: string;
      emit_ui_command?: boolean;
    }) => {
      void metisApi
        .manageDeskPad({ emit_ui_command: true, updated_by: "user", ...payload })
        .then((res) => {
          if (res?.pad) {
            if (res.pad.version > padVersionRef.current) {
              padVersionRef.current = res.pad.version;
            }
            padHydratedRef.current = true;
            padDirtyRef.current = false;
            broadcastDeskPadSnapshot(res.pad);
          }
        })
        .catch(() => {
          // keep local responsiveness if offline
        });
    },
    [broadcastDeskPadSnapshot]
  );

  const applyRemoteDeskPad = useCallback(
    (pad: MetisDeskPadState) => {
      if (!padHydratedRef.current) {
        padHydratedRef.current = true;
        if (pad.version === 0 && !pad.content && scratchpadRef.current) {
          syncDeskPadBackend({ action: "replace", content: scratchpadRef.current });
          return;
        }
        padVersionRef.current = pad.version;
        setScratchpad(pad.content || "");
        return;
      }

      if (pad.version <= padVersionRef.current) {
        return;
      }

      if (pad.updated_by === "metis") {
        if (padSaveTimerRef.current !== null) {
          window.clearTimeout(padSaveTimerRef.current);
          padSaveTimerRef.current = null;
        }
        padDirtyRef.current = false;
        padVersionRef.current = pad.version;
        setScratchpad(pad.content || "");
        setPadUpdatedByMetis(true);
        if (metisUpdatedTimerRef.current !== null) {
          window.clearTimeout(metisUpdatedTimerRef.current);
        }
        metisUpdatedTimerRef.current = window.setTimeout(() => {
          setPadUpdatedByMetis(false);
        }, 4000);
      } else if (!padDirtyRef.current) {
        padVersionRef.current = pad.version;
        setScratchpad(pad.content || "");
      }
    },
    [syncDeskPadBackend]
  );

  const handleScratchpadChange = useCallback(
    (val: string) => {
      setScratchpad(val);
      padDirtyRef.current = true;
      setPadUpdatedByMetis(false);
      if (padSaveTimerRef.current !== null) {
        window.clearTimeout(padSaveTimerRef.current);
      }
      padSaveTimerRef.current = window.setTimeout(() => {
        padSaveTimerRef.current = null;
        syncDeskPadBackend({ action: "replace", content: val });
      }, 650);
    },
    [syncDeskPadBackend]
  );

  const handleClearScratchpad = useCallback(() => {
    if (padSaveTimerRef.current !== null) {
      window.clearTimeout(padSaveTimerRef.current);
      padSaveTimerRef.current = null;
    }
    padDirtyRef.current = false;
    setScratchpad("");
    setPadUpdatedByMetis(false);
    syncDeskPadBackend({ action: "clear" });
  }, [syncDeskPadBackend]);

  const closeCompanionWindow = useCallback(async () => {
    companionClosingRef.current = true;
    if (typeof BroadcastChannel !== "undefined") {
      try {
        const ch = new BroadcastChannel("credenza-companion");
        ch.postMessage({ type: "companion_presence", open: false });
        ch.close();
      } catch {
        // ignore
      }
    }
    const docAny = typeof document !== "undefined"
      ? (document as unknown as {
          webkitFullscreenElement?: Element | null;
          webkitExitFullscreen?: () => Promise<void> | void;
        })
      : null;
    if (typeof document !== "undefined") {
      if (document.fullscreenElement) {
        await document.exitFullscreen().catch(() => {});
      } else if (docAny?.webkitFullscreenElement && docAny.webkitExitFullscreen) {
        await Promise.resolve(docAny.webkitExitFullscreen()).catch(() => {});
      }
    }
    window.close();
  }, []);

  // Listen to main Credenza window app changes over BroadcastChannel
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel("credenza-companion");
    ch.onmessage = (ev: MessageEvent) => {
      const msg = ev.data as Record<string, unknown> | null;
      if (!msg) return;
      if (msg.type === "close_companion") {
        void closeCompanionWindow();
        return;
      }
      if (msg.type === "desk_timer" && msg.timer && typeof msg.timer === "object") {
        applyRemoteTimer(msg.timer as MetisDeskTimerState);
        return;
      }
      if (msg.type === "desk_pad" && msg.pad && typeof msg.pad === "object") {
        applyRemoteDeskPad(msg.pad as MetisDeskPadState);
        return;
      }
      if (msg.type === "play_video" && msg.video && typeof msg.video === "object") {
        const v = msg.video as Partial<DeskRequestedVideo>;
        if (typeof v.url === "string" && v.url.trim()) {
          setViewMode("video");
          setVideoMounted(true);
          setRequestedVideo({
            url: v.url.trim(),
            title: typeof v.title === "string" && v.title.trim() ? v.title : "Video",
            channel_name: typeof v.channel_name === "string" ? v.channel_name : undefined,
            source: typeof v.source === "string" ? v.source : "Sidequest",
            thumbnail_url: v.thumbnail_url ?? null,
            nonce: Date.now(),
          });
          try {
            window.focus();
          } catch {
            // ignore
          }
        }
        return;
      }
      if (msg.type === "set_desk_mode") {
        const mode = typeof msg.mode === "string" ? msg.mode.trim() : "";
        if (mode === "desk" || mode === "video" || mode === "music" || mode === "frame" || mode === "sidequest") {
          setViewMode(mode);
        }
        const presetId = typeof msg.video_preset === "string" ? msg.video_preset.trim() : "";
        if (presetId) {
          setViewMode("video");
          setVideoMounted(true);
          setRequestedVideoPreset((prev) => ({ presetId, nonce: (prev?.nonce ?? 0) + 1 }));
        }
        const frameSource = typeof msg.frame_source === "string" ? msg.frame_source.trim() : "";
        if (frameSource) {
          setViewMode("frame");
          setRequestedFrameSource((prev) => ({ source: frameSource, nonce: (prev?.nonce ?? 0) + 1 }));
        }
        return;
      }
      if (msg.type !== "active_app" || typeof msg.appId !== "string") return;
      const appId = msg.appId;
      setMainAppId(appId);
      if (!autoFollowRef.current || viewModeRef.current === "video" || viewModeRef.current === "music" || viewModeRef.current === "frame") {
        return;
      }
      if (appId === "sidequest") {
        setViewMode("sidequest");
      } else if (appId === "watchroom") {
        setViewMode("video");
      } else if (appId === "photos") {
        setViewMode("frame");
      } else if (viewModeRef.current === "sidequest") {
        setViewMode("desk");
      }
    };
    return () => ch.close();
  }, [applyRemoteTimer, applyRemoteDeskPad, closeCompanionWindow]);

  useEffect(() => {
    try {
      localStorage.setItem(PINNED_MODE_STORAGE_KEY, autoFollow ? "0" : "1");
    } catch {
      // Ignore storage failures
    }
  }, [autoFollow]);

  useEffect(() => {
    try {
      localStorage.setItem(HIDE_MARKETS_TICKER_KEY, showMarketsTicker ? "0" : "1");
    } catch {
      // Ignore storage failures
    }
  }, [showMarketsTicker]);

  // ==================== CLOCK STATE ====================
  const [use24h, setUse24h] = useState<boolean>(() => {
    try {
      return localStorage.getItem(CLOCK_24H_STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(CLOCK_24H_STORAGE_KEY, use24h ? "1" : "0");
    } catch {
      // Ignore
    }
  }, [use24h]);

  // ==================== CURRENT-LOCATION WEATHER STATE ====================
  const [weather, setWeather] = useState<DeskWeatherResponse | null>(null);
  const [weatherLoading, setWeatherLoading] = useState(false);
  const [weatherError, setWeatherError] = useState<string | null>(null);
  const coordsRef = useRef<{ lat: number; lon: number } | null>(null);

  const loadCurrentLocationWeather = useCallback(async (force = false) => {
    setWeatherLoading(true);
    setWeatherError(null);

    const resolveBrowserCoords = (): Promise<{ lat: number; lon: number } | null> =>
      new Promise((resolve) => {
        if (coordsRef.current && !force) {
          resolve(coordsRef.current);
          return;
        }
        if (typeof navigator === "undefined" || !navigator.geolocation) {
          resolve(null);
          return;
        }
        navigator.geolocation.getCurrentPosition(
          (pos) => {
            const c = {
              lat: Number(pos.coords.latitude.toFixed(4)),
              lon: Number(pos.coords.longitude.toFixed(4)),
            };
            coordsRef.current = c;
            resolve(c);
          },
          () => resolve(coordsRef.current),
          { timeout: 4000, maximumAge: 600_000 }
        );
      });

    try {
      const geo = await resolveBrowserCoords();
      const res = geo
        ? await coreApi.getDeskWeather({ lat: geo.lat, lon: geo.lon, force })
        : await coreApi.getDeskWeather({ autoLocation: true, force });
      setWeather(res);
    } catch (err) {
      setWeatherError(err instanceof Error ? err.message : "Weather unavailable");
    } finally {
      setWeatherLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCurrentLocationWeather(false);
    const id = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadCurrentLocationWeather(false);
    }, 15 * 60_000);
    return () => window.clearInterval(id);
  }, [loadCurrentLocationWeather]);

  useEffect(() => {
    if (!timerRunning || endTimeRef.current === null) return;
    const id = window.setInterval(() => {
      if (endTimeRef.current === null) return;
      const left = Math.max(0, endTimeRef.current - Date.now());
      setRemainingMs(left);
      if (left === 0) {
        endTimeRef.current = null;
        setTimerRunning(false);
        setTimerDone(true);
        if (!timerMuted) playTimerChime();
        syncTimerBackend({ action: "complete", emit_ui_command: true });
      }
    }, 250);
    return () => window.clearInterval(id);
  }, [timerRunning, timerMuted, syncTimerBackend]);

  const scrubTimerMinutes = (minutesRaw: number) => {
    const clamped = Math.max(1, Math.min(999, Math.round(minutesRaw)));
    const secs = clamped * 60;
    const ms = secs * 1000;
    setTimerDurationSec(secs);
    setRemainingMs(ms);
    setTimerDone(false);
    if (timerRunning) {
      endTimeRef.current = Date.now() + ms;
      syncTimerBackend({ action: "start", minutes: clamped });
    } else {
      endTimeRef.current = null;
      setTimerRunning(false);
      syncTimerBackend({ action: "set", minutes: clamped });
    }
  };

  const toggleTimerRun = () => {
    if (timerRunning) {
      const left = endTimeRef.current !== null ? Math.max(0, endTimeRef.current - Date.now()) : remainingMs;
      endTimeRef.current = null;
      setRemainingMs(left);
      setTimerRunning(false);
      syncTimerBackend({ action: "pause" });
    } else {
      const startMs = remainingMs > 0 ? remainingMs : timerDurationSec * 1000;
      if (startMs <= 0) return;
      const startingFresh = timerDone || remainingMs <= 0 || remainingMs === timerDurationSec * 1000;
      setTimerDone(false);
      setRemainingMs(startMs);
      endTimeRef.current = Date.now() + startMs;
      setTimerRunning(true);
      syncTimerBackend(
        startingFresh
          ? { action: "start", seconds: Math.max(1, Math.round(startMs / 1000)) }
          : { action: "resume" }
      );
    }
  };

  const resetTimer = () => {
    endTimeRef.current = null;
    setTimerRunning(false);
    setTimerDone(false);
    setRemainingMs(timerDurationSec * 1000);
    syncTimerBackend({ action: "reset" });
  };

  // ==================== TICKERS & AI/SETTINGS ====================
  const [tickers, setTickers] = useState<TickerItem[]>([]);
  const [portfolioDayPnl, setPortfolioDayPnl] = useState<PortfolioDayPnlSummary | null>(null);
  const [tickerPollMs, setTickerPollMs] = useState(60_000);
  const [deskExtOverride, setDeskExtOverride] = useState<boolean | null>(() => {
    try {
      const saved = localStorage.getItem(DESK_EXT_TICKER_KEY);
      if (saved === "1") return true;
      if (saved === "0") return false;
      return null;
    } catch {
      return null;
    }
  });
  const [sysSettings, setSysSettings] = useState<SystemSettingsResponse | null>(null);
  const [alphaLocked, setAlphaLocked] = useState<boolean>(true);
  const [alphaLockChecked, setAlphaLockChecked] = useState<boolean>(false);
  const [refreshingFeeds, setRefreshingFeeds] = useState(false);

  const effectiveExtTickers =
    deskExtOverride ?? (sysSettings?.market_refresh_schedule?.desk_extended_tickers ?? true);

  const toggleDeskExtTickers = (e: React.MouseEvent) => {
    e.stopPropagation();
    const next = !effectiveExtTickers;
    setDeskExtOverride(next);
    try {
      localStorage.setItem(DESK_EXT_TICKER_KEY, next ? "1" : "0");
    } catch {
      // Ignore storage errors
    }
  };

  useEffect(() => {
    const syncAlphaLock = () => {
      coreApi
        .getAlphaLockStatus()
        .then((st) => {
          setAlphaLocked(Boolean(st.enabled && !st.unlocked));
          setAlphaLockChecked(true);
        })
        .catch(() => {
          setAlphaLocked(false);
          setAlphaLockChecked(true);
        });
    };
    syncAlphaLock();

    const onLockEvent = () => syncAlphaLock();
    window.addEventListener("alpha:lock-changed", onLockEvent);

    let ch: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      try {
        ch = new BroadcastChannel("credenza-companion");
        ch.onmessage = (ev: MessageEvent) => {
          const msg = ev.data as { type?: string } | null;
          if (msg?.type === "alpha_lock_changed") {
            syncAlphaLock();
          }
        };
      } catch {
        // ignore
      }
    }

    return () => {
      window.removeEventListener("alpha:lock-changed", onLockEvent);
      ch?.close();
    };
  }, []);

  const loadTickers = useCallback(async () => {
    if (!alphaLockChecked) return;
    if (alphaLocked || !showMarketsTicker) {
      setTickers([]);
      setPortfolioDayPnl(null);
      return;
    }
    const mktRes = await stocksApi.getMarketsOverview(false).then(
      (value) => ({ status: "fulfilled" as const, value }),
      (reason) => ({ status: "rejected" as const, reason })
    );

    const sessionKey =
      mktRes.status === "fulfilled"
        ? (mktRes.value.opening_tape?.session || "").toLowerCase()
        : "";
    const useExtQuotes = Boolean(effectiveExtTickers && sessionKey !== "regular");

    const portRes = await stocksApi.getPortfolio(useExtQuotes).then(
      (value) => ({ status: "fulfilled" as const, value }),
      (reason) => ({ status: "rejected" as const, reason })
    );

    const items: TickerItem[] = [];
    const seen = new Set<string>();

    if (useExtQuotes && mktRes.status === "fulfilled") {
      const futures = mktRes.value.futures || [];
      for (const futTarget of [
        { raw: "ES=F", disp: "ES" },
        { raw: "NQ=F", disp: "NQ" },
      ]) {
        const fut = futures.find(
          (f) => f.symbol?.toUpperCase() === futTarget.raw || f.display_symbol?.toUpperCase() === futTarget.disp
        );
        if (fut && typeof fut.price === "number" && !seen.has(futTarget.disp)) {
          seen.add(futTarget.raw);
          seen.add(futTarget.disp);
          items.push({
            key: `fut-${futTarget.disp}`,
            symbol: futTarget.disp,
            label: fut.name || futTarget.disp,
            price: fut.price,
            changePct: typeof fut.change_pct === "number" ? fut.change_pct * 100 : null,
            group: "Futures",
            format: "points",
          });
        }
      }
    }

    if (portRes.status === "fulfilled") {
      const p = portRes.value;
      if (p.holdings.length > 0 || p.total_value > 0) {
        setPortfolioDayPnl({
          dayPnl: p.day_pnl,
          dayPnlPct: typeof p.day_pnl_pct === "number" ? p.day_pnl_pct * 100 : null,
          totalValue: p.total_value,
          extPnl: useExtQuotes && typeof p.extended_pnl === "number" ? p.extended_pnl : null,
          extPnlPct:
            useExtQuotes && typeof p.extended_pnl_pct === "number" ? p.extended_pnl_pct * 100 : null,
          extSession: useExtQuotes ? p.extended_session ?? null : null,
        });
      } else {
        setPortfolioDayPnl(null);
      }
      for (const h of p.holdings) {
        const sym = h.symbol.toUpperCase();
        const showExt = useExtQuotes && typeof h.ext_price === "number" && h.ext_price > 0;
        const displayPx = showExt ? h.ext_price : h.price;
        const rawChgPct = showExt ? (h.ext_change_pct ?? h.change_pct) : h.change_pct;
        if (typeof displayPx === "number" && !seen.has(sym)) {
          seen.add(sym);
          if (sym === "BTC-USD") seen.add("BTC");
          if (sym === "BTC") seen.add("BTC-USD");
          items.push({
            key: `port-${sym}`,
            symbol: sym,
            label: h.name || sym,
            price: displayPx,
            changePct: typeof rawChgPct === "number" ? rawChgPct * 100 : null,
            group: "Portfolio",
            format: "currency",
            extBadge: showExt
              ? h.ext_session === "pre"
                ? "PRE"
                : h.ext_session === "post"
                ? "POST"
                : undefined
              : undefined,
          });
        }
      }
    }

    if (mktRes.status === "fulfilled") {
      const m = mktRes.value;
      const pool = [...(m.indices || []), ...(m.fx_rates || []), ...(m.crypto || [])];
      const targets: Array<{
        displaySymbol: string;
        aliases: string[];
        group: TickerItem["group"];
        format: TickerItem["format"];
      }> = [
        { displaySymbol: "DJI", aliases: ["^DJI", "DJI"], group: "Index", format: "points" },
        { displaySymbol: "IXIC", aliases: ["^IXIC", "IXIC"], group: "Index", format: "points" },
        { displaySymbol: "VIX", aliases: ["^VIX", "VIX"], group: "Index", format: "points" },
        { displaySymbol: "US10YR", aliases: ["^TNX", "US10Y", "US10YR"], group: "Rate", format: "percent" },
        { displaySymbol: "BTC-USD", aliases: ["BTC-USD", "BTC"], group: "Crypto", format: "currency" },
      ];

      for (const target of targets) {
        if (target.aliases.some((alias) => seen.has(alias))) continue;
        const match = pool.find((asset) => {
          const raw = (asset.symbol || "").toUpperCase();
          const disp = (asset.display_symbol || "").toUpperCase();
          return target.aliases.includes(raw) || target.aliases.includes(disp);
        });
        if (match && typeof match.price === "number") {
          for (const alias of target.aliases) seen.add(alias);
          seen.add(target.displaySymbol);
          items.push({
            key: `mkt-${target.displaySymbol}`,
            symbol: target.displaySymbol,
            label: match.name || target.displaySymbol,
            price: match.price,
            changePct: typeof match.change_pct === "number" ? match.change_pct * 100 : null,
            group: target.group,
            format: target.format,
          });
        }
      }
    }

    setTickers(items);
  }, [alphaLockChecked, alphaLocked, showMarketsTicker, effectiveExtTickers]);

  const syncPollSchedule = useCallback(async () => {
    try {
      const jobsSnap = await coreApi.getSystemJobs();
      const sec = jobsSnap.recommended_ticker_poll_sec;
      if (typeof sec === "number" && Number.isFinite(sec)) {
        setTickerPollMs(Math.max(30_000, Math.min(300_000, Math.round(sec * 1000))));
      }
    } catch {
      // Non-fatal
    }
  }, []);

  const loadSysSettings = useCallback(async () => {
    try {
      const settings = await coreApi.getSystemSettings();
      setSysSettings(settings);
    } catch {
      // Non-fatal
    }
  }, []);

  useEffect(() => {
    if (alphaLocked || !showMarketsTicker) {
      setTickers([]);
      setPortfolioDayPnl(null);
      return;
    }
    void loadTickers();
    const idStocks = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadTickers();
    }, tickerPollMs);
    return () => window.clearInterval(idStocks);
  }, [loadTickers, tickerPollMs, alphaLocked, showMarketsTicker]);

  useEffect(() => {
    void loadSysSettings();
    void syncPollSchedule();
    const idAi = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadSysSettings();
      void syncPollSchedule();
    }, 300_000);
    return () => window.clearInterval(idAi);
  }, [loadSysSettings, syncPollSchedule]);

  const handleManualRefreshAll = async () => {
    setRefreshingFeeds(true);
    if (viewMode === "video") {
      setVideoRefreshToken((v) => v + 1);
    }
    if (viewMode === "music") {
      setMusicRefreshToken((v) => v + 1);
    }
    await Promise.allSettled([
      loadTickers(),
      loadCurrentLocationWeather(true),
      loadSysSettings(),
      syncPollSchedule(),
    ]);
    setRefreshingFeeds(false);
  };

  // Metis Suite-Wide Mentor Stage Controller (Monitor 2)
  const handleMetisDeskCommand = useCallback(
    (cmd: MetisUiCommand) => {
      if (cmd.type === "desk_timer" && cmd.timer) {
        applyRemoteTimer(cmd.timer);
        return;
      }
      if (cmd.type === "desk_pad" && cmd.pad) {
        applyRemoteDeskPad(cmd.pad);
        return;
      }
      if (cmd.type === "set_desk_mode") {
        const mode = String(cmd.mode || "").trim();
        if (mode === "desk" || mode === "video" || mode === "music" || mode === "frame" || mode === "sidequest") {
          setViewMode(mode);
        }
        const presetId = typeof cmd.video_preset === "string" ? cmd.video_preset.trim() : "";
        if (presetId) {
          setViewMode("video");
          setVideoMounted(true);
          setRequestedVideoPreset((prev) => ({ presetId, nonce: (prev?.nonce ?? 0) + 1 }));
        }
        const frameSource = typeof cmd.frame_source === "string" ? cmd.frame_source.trim() : "";
        if (frameSource) {
          setViewMode("frame");
          setRequestedFrameSource((prev) => ({ source: frameSource, nonce: (prev?.nonce ?? 0) + 1 }));
        }
      }
    },
    [applyRemoteTimer, applyRemoteDeskPad]
  );

  const handleNavigateMainFromCompanion = useCallback((targetHash: string) => {
    if (typeof BroadcastChannel === "undefined") return;
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "navigate_main", hash: targetHash });
      ch.close();
    } catch {
      // ignore
    }
  }, []);

  const metisActiveContext = useMemo(
    () => ({ active_app: mainAppId, view_mode: viewMode, monitor: "companion" }),
    [mainAppId, viewMode]
  );

  const metisController = useMetisController({
    surface: "companion",
    audioSurface: "companion",
    activeContext: metisActiveContext,
    onNavigateMain: handleNavigateMainFromCompanion,
    onDeskCommand: handleMetisDeskCommand,
  });

  const moodEngine = useMetisMoodEngine({
    surface: "companion",
    controller: metisController,
    isBusy:
      Boolean(debateStageState?.active) ||
      metisController.ttsSpeaking ||
      metisController.liveStatus !== "idle" ||
      metisController.chatLoading,
  });

  const metisEngaged =
    metisController.ttsSpeaking ||
    metisController.liveStatus === "speaking" ||
    metisController.liveStatus === "listening" ||
    metisController.liveStatus === "connecting" ||
    metisController.tabListenActive;
  const prevMetisEngagedRef = useRef(metisEngaged);
  useEffect(() => {
    if (metisEngaged && !prevMetisEngagedRef.current) {
      setLeftPaneMode("metis");
    }
    prevMetisEngagedRef.current = metisEngaged;
  }, [metisEngaged]);

  useEffect(() => {
    if (metisController.deskTimer) {
      applyRemoteTimer(metisController.deskTimer);
    }
  }, [metisController.deskTimer, applyRemoteTimer]);

  useEffect(() => {
    if (metisController.deskPad) {
      applyRemoteDeskPad(metisController.deskPad);
    }
  }, [metisController.deskPad, applyRemoteDeskPad]);

  return (
    <div
      ref={rootRef}
      className={`h-dvh w-screen overflow-hidden flex flex-col select-none transition-colors ${theme.shellBg}`}
    >
      {!alphaLocked && showMarketsTicker && (
        <DeskMarketsTicker
          theme={theme}
          tickers={tickers}
          portfolioDayPnl={portfolioDayPnl}
          effectiveExtTickers={effectiveExtTickers}
          onToggleExtTickers={toggleDeskExtTickers}
          onHide={() => setShowMarketsTicker(false)}
        />
      )}

      <DeskControlBar
        theme={theme}
        themeId={themeId}
        onSelectTheme={setThemeId}
        viewMode={viewMode}
        onSelectViewMode={setViewMode}
        videoNowPlaying={videoNowPlaying}
        musicNowPlaying={musicNowPlaying}
        onPauseMusic={() => setPauseMusicSignal((n) => n + 1)}
        onStopVideo={() => setStopVideoSignal((n) => n + 1)}
        alphaLocked={alphaLocked}
        showMarketsTicker={showMarketsTicker}
        onShowMarketsTicker={() => setShowMarketsTicker(true)}
        timerRunning={timerRunning}
        timerDone={timerDone}
        remainingMs={remainingMs}
        timerDurationSec={timerDurationSec}
        timerLabel={timerLabel}
        onToggleTimerRun={toggleTimerRun}
        onResetTimer={resetTimer}
        use24h={use24h}
        onToggle24h={() => setUse24h((v) => !v)}
        fullscreenNotice={fullscreenNotice}
        autoFollow={autoFollow}
        onToggleAutoFollow={() => setAutoFollow((v) => !v)}
        refreshingFeeds={refreshingFeeds}
        onManualRefreshAll={() => void handleManualRefreshAll()}
        isFullscreen={isFullscreen}
        onToggleFullscreen={() => void toggleFullscreen()}
        onCloseWindow={() => void closeCompanionWindow()}
        vitals={vitals}
        sysTabActive={viewMode === "desk" && rightPaneMode === "sys"}
        onOpenSysVitals={() => {
          setViewMode("desk");
          setRightPaneMode("sys");
        }}
        timerTabActive={viewMode === "desk" && rightPaneMode === "timer"}
        onOpenTimerTab={() => {
          setViewMode("desk");
          setRightPaneMode("timer");
        }}
      />

      {/* CENTER COCKPIT AREA (Persistent Media Mount + Active View) */}
      <div className="flex-1 min-h-0 flex flex-col overflow-hidden relative">
        {videoMounted && (
          <div
            className={
              viewMode === "video"
                ? "relative z-10 flex-1 min-h-0 flex flex-col h-full"
                : "absolute inset-0 invisible pointer-events-none opacity-0 -z-10 flex flex-col"
            }
          >
            <DeskVideoView
              theme={theme}
              refreshToken={videoRefreshToken}
              stopSignal={stopVideoSignal}
              onPlaybackStart={handleVideoPlaybackStart}
              onPlaybackStop={handleVideoPlaybackStop}
              requestedPreset={requestedVideoPreset}
              requestedVideo={requestedVideo}
            />
          </div>
        )}

        <div
          className={
            viewMode === "music"
              ? "relative z-10 flex-1 min-h-0 flex flex-col h-full"
              : "hidden"
          }
        >
          <DeskMusicView
            theme={theme}
            isVisible={viewMode === "music"}
            refreshToken={musicRefreshToken}
            pauseSignal={pauseMusicSignal}
            duckAudio={
              metisController.ttsSpeaking ||
              metisController.liveStatus === "speaking" ||
              metisController.liveStatus === "listening"
            }
            onPlaybackStart={handleMusicPlaybackStart}
            onPlaybackStateChange={handleMusicStateChange}
          />
        </div>

        {viewMode === "frame" && (
          <div className={`relative z-10 flex-1 min-h-0 flex flex-col h-full overflow-hidden ${theme.shellBg}`}>
            <DeskFrameView
              requestedSource={requestedFrameSource}
              onNavigateMain={handleNavigateMainFromCompanion}
            />
          </div>
        )}

        {viewMode === "sidequest" && (
          <div className={`relative z-10 flex-1 min-h-0 flex flex-col h-full ${theme.shellBg}`}>
            <Suspense
              fallback={
                <div className={`flex-1 flex items-center justify-center text-base ${theme.textMuted}`}>
                  Loading Sidequest Live Map...
                </div>
              }
            >
              <SidequestApp
                activeTab="sidequest_map"
                hash="#/sidequest/map?popout=1&embedded=1"
                onNavigateHash={onNavigateHash}
              />
            </Suspense>
          </div>
        )}

        {viewMode === "desk" && (
          <div className={`relative z-10 flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-3 p-3 overflow-y-auto lg:overflow-hidden ${theme.shellBg}`}>
            <DeskClockWeatherCard
              theme={theme}
              paneMode={leftPaneMode}
              onChangePaneMode={setLeftPaneMode}
              metisController={metisController}
              weather={weather}
              weatherLoading={weatherLoading}
              weatherError={weatherError}
              onRefreshWeather={() => void loadCurrentLocationWeather(true)}
              moodEngine={moodEngine}
              onNavigateHash={handleNavigateMainFromCompanion}
              onOpenDebateHash={(dh) => {
                const parsed = parseDebatePrefillFromHash(dh);
                const seq = Date.now();
                if (parsed) {
                  setDebatePrefill({ seq, ...parsed });
                }
                setRequestedMetisTab({ tab: "debate", seq });
              }}
            />

            <section
              className={`lg:col-span-6 relative ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-0 flex flex-col min-h-0 overflow-hidden`}
            >
              <MetisWorkspacePanel
                controller={metisController}
                variant="stage"
                theme={theme}
                onNavigateMain={handleNavigateMainFromCompanion}
                requestedTab={requestedMetisTab}
                externalAvatarStage
                onFocusAvatarStage={() => setLeftPaneMode("metis")}
                onDebateStageChange={setDebateStageState}
                debatePrefill={debatePrefill}
                hideNudgeBanner
              />
            </section>

            <DeskTasksContext.Provider
              value={{
                tasks: metisController.tasks,
                openTaskCount: metisController.openTaskCount,
                onCreateTask: metisController.createTask,
                onToggleTask: metisController.toggleTaskDone,
                onTogglePin: metisController.toggleTaskPin,
                onSnoozeTask: metisController.snoozeTask,
                onDeleteTask: metisController.deleteTask,
              }}
            >
              <DeskNotesAndAiCard
                theme={theme}
                use24h={use24h}
                onToggle24h={() => setUse24h((v) => !v)}
                scratchpad={scratchpad}
                copiedNote={copiedNote}
                padUpdatedByMetis={padUpdatedByMetis}
                onChangeScratchpad={handleScratchpadChange}
                onCopyScratchpad={() => {
                  navigator.clipboard?.writeText(scratchpad);
                  setCopiedNote(true);
                  window.setTimeout(() => setCopiedNote(false), 1500);
                }}
                onClearScratchpad={handleClearScratchpad}
                paneMode={rightPaneMode}
                onChangePaneMode={setRightPaneMode}
                vitals={vitals}
                vitalsHistory={vitalsHistory}
                vitalsLoading={vitalsLoading}
                vitalsError={vitalsError}
                onRefreshVitals={() => void refreshVitals()}
                remainingMs={remainingMs}
                timerRunning={timerRunning}
                timerDone={timerDone}
                timerMuted={timerMuted}
                timerLabel={timerLabel}
                timerDurationSec={timerDurationSec}
                onToggleMute={() => {
                  const nextMuted = !timerMuted;
                  setTimerMuted(nextMuted);
                  syncTimerBackend({ action: nextMuted ? "mute" : "unmute" });
                }}
                onScrubTimerMinutes={scrubTimerMinutes}
                onToggleTimerRun={toggleTimerRun}
                onResetTimer={resetTimer}
                debateState={debateStageState}
                getAudioEnergy={metisController.getAudioEnergy}
                onFocusDebateDeck={() => setRequestedMetisTab({ tab: "debate", seq: Date.now() })}
                onExitDebatePane={() => setRightPaneMode(lastNonDebateRightPaneRef.current || "pad")}
              />
            </DeskTasksContext.Provider>
          </div>
        )}
      </div>
    </div>
  );
};
