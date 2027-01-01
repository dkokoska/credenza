import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  Brain,
  Check,
  ExternalLink,
  Headphones,
  ListTodo,
  Mail,
  MessageSquare,
  PictureInPicture2,
  Plus,
  Scale,
  ShieldCheck,
  Sparkles,
  Square,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import { MetisWorkspacePanel, type MetisTab } from "../components/MetisWorkspacePanel";
import { MetisZettelInterviewStage } from "../components/MetisZettelInterviewStage";
import { DeskPadEditor } from "../components/DeskPadEditor";
import { MetisCoWatchRail } from "../components/MetisCoWatchRail";
import { MetisMoodBar, MetisMoodDropdown } from "../components/MetisMoodBar";
import { MetisAstrolabeOrb, MetisPortraitStage, type MetisMood } from "../components/MetisPresence";
import { DebateOpponentStage } from "../desk/DebateOpponentStage";
import { useActiveDeskTheme } from "../desk/useActiveDeskTheme";
import { metisApi } from "../metis/api";
import { parseDebatePrefillFromHash } from "../metis/debateHash";
import { useMetisCoWatch } from "../metis/useMetisCoWatch";
import { useMetisController } from "../metis/useMetisController";
import { useMetisMoodEngine } from "../metis/useMetisMoodEngine";
import type {
  DebatePrefill,
  DebateStageState,
  MetisBroadcastShowId,
  MetisNoonerEdition,
  MetisNoonerLatestResponse,
  MetisShowEdition,
  MetisTask,
} from "../metis/types";

const Metis3DStage = React.lazy(() =>
  import("../components/Metis3DStage").then((m) => ({ default: m.Metis3DStage }))
);

interface Props {
  hash: string;
  onNavigateHash: (hash: string) => void;
}

const VALID_TABS = new Set<MetisTab>(["chat", "nooner", "debate", "tasks", "arcade", "memory", "comms"]);
const VALID_SHOWS = new Set<MetisBroadcastShowId>(["nooner", "nightcap", "roundtable", "collector"]);

function parseStudioQuery(rawHash: string): {
  queryKey: string;
  tab: MetisTab | null;
  showId: MetisBroadcastShowId | null;
  debatePrefill: Omit<DebatePrefill, "seq"> | null;
  seedTopic: string | null;
} {
  const qIdx = (rawHash || "").indexOf("?");
  if (qIdx < 0) return { queryKey: "", tab: null, showId: null, debatePrefill: null, seedTopic: null };
  const qs = rawHash.slice(qIdx + 1);
  const params = new URLSearchParams(qs);
  const rawTab = (params.get("tab") || "").trim().toLowerCase() as MetisTab;
  const tab = VALID_TABS.has(rawTab) ? rawTab : null;
  const rawShow = (params.get("show") || "").trim().toLowerCase() as MetisBroadcastShowId;
  const showId = VALID_SHOWS.has(rawShow) ? rawShow : null;
  const debatePrefill = parseDebatePrefillFromHash(rawHash);
  const rawSeed = params.get("seed");
  const seedTopic = rawSeed !== null ? (rawSeed === "1" ? "" : rawSeed.trim()) : null;

  return { queryKey: qs, tab: debatePrefill ? "debate" : showId ? "nooner" : tab, showId, debatePrefill, seedTopic };
}

const DESK_PAD_HEIGHT_KEY = "metis_studio_deskpad_height_v1";
const DESK_PAD_DEFAULT_HEIGHT = 220;
const DESK_PAD_MIN_HEIGHT = 120;
const DESK_PAD_MAX_HEIGHT = 480;

function clampDeskPadHeight(val: number): number {
  if (!Number.isFinite(val)) return DESK_PAD_DEFAULT_HEIGHT;
  return Math.max(DESK_PAD_MIN_HEIGHT, Math.min(DESK_PAD_MAX_HEIGHT, Math.round(val)));
}

function fmtDuration(sec?: number): string {
  const s = Math.max(0, Math.round(sec || 0));
  if (s <= 0) return "~2m";
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export const MetisStudioPage: React.FC<Props> = ({ hash, onNavigateHash }) => {
  const theme = useActiveDeskTheme();
  const [studioTab, setStudioTab] = useState<MetisTab>("chat");
  const [requestedTab, setRequestedTab] = useState<{ tab: MetisTab; seq: number } | null>(null);
  const [requestedShow, setRequestedShow] = useState<{ showId: MetisBroadcastShowId; seq: number } | null>(null);
  const [activeBroadcast, setActiveBroadcast] = useState<{
    showId: MetisBroadcastShowId;
    showLabel: string;
    edition: MetisShowEdition | MetisNoonerEdition | null;
  } | null>(null);
  const [debatePrefill, setDebatePrefill] = useState<DebatePrefill | null>(null);
  const [debateStageState, setDebateStageState] = useState<DebateStageState | null>(null);
  const [zettelInterviewOpts, setZettelInterviewOpts] = useState<{
    topic?: string;
    deck?: string;
    bridgeIds?: number[];
  } | null>(null);
  const [rightRailOverride, setRightRailOverride] = useState(false);
  const [contextTab, setContextTab] = useState<"pulse" | "tasks" | "cowatch">("tasks");
  const [deskPadHeight, setDeskPadHeight] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem(DESK_PAD_HEIGHT_KEY));
      return Number.isFinite(saved) && saved > 0 ? clampDeskPadHeight(saved) : DESK_PAD_DEFAULT_HEIGHT;
    } catch {
      return DESK_PAD_DEFAULT_HEIGHT;
    }
  });
  const deskPadHeightRef = useRef<number>(deskPadHeight);
  deskPadHeightRef.current = deskPadHeight;
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [addingTask, setAddingTask] = useState(false);
  const [noonerLatest, setNoonerLatest] = useState<MetisNoonerLatestResponse | null>(null);
  const [padDraft, setPadDraft] = useState("");
  const [padDirty, setPadDirty] = useState(false);
  const [padSaving, setPadSaving] = useState(false);
  const [padSavedToast, setPadSavedToast] = useState(false);
  const [memBusyId, setMemBusyId] = useState<number | null>(null);

  const startDeskPadResize = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startY = e.clientY;
    const startHeight = deskPadHeightRef.current;
    const prevCursor = document.body.style.cursor;
    const prevSelect = document.body.style.userSelect;
    document.body.style.cursor = "row-resize";
    document.body.style.userSelect = "none";
    const onMove = (ev: PointerEvent) => {
      const next = clampDeskPadHeight(startHeight + (startY - ev.clientY));
      deskPadHeightRef.current = next;
      setDeskPadHeight(next);
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      document.body.style.cursor = prevCursor;
      document.body.style.userSelect = prevSelect;
      try {
        localStorage.setItem(DESK_PAD_HEIGHT_KEY, String(deskPadHeightRef.current));
      } catch {
        // ignore storage errors
      }
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const [avatarMode, setAvatarMode] = useState<"3d" | "portrait" | "orb" | "hybrid">("3d");
  const [vrmVersion, setVrmVersion] = useState(0);
  const [isCompactViewport, setIsCompactViewport] = useState<boolean>(() =>
    typeof window !== "undefined" ? window.matchMedia("(max-width: 1023px)").matches : false
  );
  const [mobileAvatarExpanded, setMobileAvatarExpanded] = useState(false);
  const [mobileShowRail, setMobileShowRail] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mq = window.matchMedia("(max-width: 1023px)");
    const onChange = () => setIsCompactViewport(mq.matches);
    onChange();
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);

  const activeContext = useMemo(
    () => ({ active_app: "metis", view_mode: "studio", tab: studioTab }),
    [studioTab]
  );

  const controller = useMetisController({
    surface: "main",
    audioSurface: "studio",
    activeContext,
    onNavigateMain: onNavigateHash,
  });

  const moodEngine = useMetisMoodEngine({
    surface: "studio",
    controller,
    isBusy:
      Boolean(debateStageState?.active) ||
      studioTab === "nooner" ||
      controller.ttsSpeaking ||
      controller.liveStatus !== "idle" ||
      controller.chatLoading,
  });

  const cowatch = useMetisCoWatch({
    controller,
    isBusy:
      Boolean(debateStageState?.active) ||
      controller.liveStatus !== "idle",
  });

  // Auto-switch right rail to Co-Watch when tab listening starts
  const prevTabListenRef = useRef(false);
  useEffect(() => {
    if (controller.tabListenActive && !prevTabListenRef.current) {
      setContextTab("cowatch");
      setRightRailOverride(true);
    }
    prevTabListenRef.current = controller.tabListenActive;
  }, [controller.tabListenActive]);

  // Sync avatar mode with System Settings
  useEffect(() => {
    let active = true;
    const syncConfig = () => {
      void metisApi
        .getConfig()
        .then((cfg) => {
          if (!active) return;
          const m = cfg?.avatar_mode;
          if (m === "3d" || m === "portrait" || m === "orb" || m === "hybrid") {
            setAvatarMode(m);
          } else {
            setAvatarMode("3d");
          }
        })
        .catch(() => undefined);
    };
    syncConfig();
    const onConfigUpdated = () => syncConfig();
    const onVrmUpdated = () => setVrmVersion((v) => v + 1);
    window.addEventListener("metis-config-updated", onConfigUpdated);
    window.addEventListener("metis-vrm-updated", onVrmUpdated);
    return () => {
      active = false;
      window.removeEventListener("metis-config-updated", onConfigUpdated);
      window.removeEventListener("metis-vrm-updated", onVrmUpdated);
    };
  }, []);

  // Apply deep-link hash query params (e.g. from Alpha Stock Detail / Briefcase Theater)
  const lastQueryKeyRef = useRef<string | null>(null);
  useEffect(() => {
    const parsed = parseStudioQuery(hash);
    if (!parsed.queryKey || parsed.queryKey === lastQueryKeyRef.current) return;
    lastQueryKeyRef.current = parsed.queryKey;
    const seq = Date.now();
    if (parsed.tab) {
      setRequestedTab({ tab: parsed.tab, seq });
      if (parsed.tab === "debate") setRightRailOverride(false);
    }
    if (parsed.showId) {
      setRequestedShow({ showId: parsed.showId, seq });
    }
    if (parsed.debatePrefill) {
      setDebatePrefill({ seq, ...parsed.debatePrefill });
      setRightRailOverride(false);
    }
    if (parsed.seedTopic !== null) {
      setZettelInterviewOpts({ topic: parsed.seedTopic });
    }
  }, [hash]);

  // Reset right-rail override when a debate starts (false -> true)
  const prevDebateActiveRef = useRef(false);
  useEffect(() => {
    const nowActive = Boolean(debateStageState?.active);
    if (nowActive && !prevDebateActiveRef.current) {
      setRightRailOverride(false);
    }
    prevDebateActiveRef.current = nowActive;
  }, [debateStageState?.active]);

  // Fetch Nooner overview when Nooner tab is active
  useEffect(() => {
    if (studioTab !== "nooner") return;
    let active = true;
    void metisApi
      .getNoonerLatest()
      .then((res) => {
        if (active) setNoonerLatest(res);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [studioTab]);

  // Speaker-isolated Metis mood (she visibly listens during opponent speech!)
  const metisIsSpeaking =
    controller.liveStatus === "speaking" ||
    (controller.ttsSpeaking && controller.activeAudioSpeaker !== "opponent");
  const opponentIsSpeaking =
    controller.ttsSpeaking && controller.activeAudioSpeaker === "opponent";

  const currentMood: MetisMood = metisIsSpeaking
    ? "speaking"
    : opponentIsSpeaking ||
      controller.liveStatus === "listening" ||
      controller.wakeCommandArmed ||
      controller.tabListenActive
    ? "listening"
    : controller.chatLoading || Boolean(controller.streamStatus)
    ? "thinking"
    : controller.inQuietHours
    ? "sleeping"
    : "idle";

  const isOnDuty = controller.wakeListening || (controller.onDuty && controller.wakeSupported);
  const statusLabel = metisIsSpeaking
    ? "Speaking"
    : opponentIsSpeaking
    ? "Listening"
    : controller.liveStatus === "listening"
    ? "Live Mic"
    : controller.wakeCommandArmed
    ? "Listening…"
    : controller.tabListenActive
    ? "Listening"
    : controller.chatLoading || Boolean(controller.streamStatus)
    ? "Thinking…"
    : isOnDuty
    ? "On Duty"
    : controller.inQuietHours
    ? "Quiet"
    : "Standby";

  const use3dAvatar = avatarMode === "3d" || avatarMode === "hybrid";
  const showDebateRightRail =
    (studioTab === "debate" || Boolean(debateStageState?.active)) && !rightRailOverride;

  const openTab = (tab: MetisTab) => {
    setRequestedTab({ tab, seq: Date.now() });
    if (tab === "debate") setRightRailOverride(false);
  };

  const unreadNudges = useMemo(
    () => controller.nudges.filter((n) => !n.read && !n.dismissed).slice(0, 6),
    [controller.nudges]
  );
  const openTasks = useMemo(
    () => controller.tasks.filter((t) => t.status === "open").slice(0, 12),
    [controller.tasks]
  );

  const handleQuickAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = newTaskTitle.trim();
    if (!title || addingTask) return;
    setAddingTask(true);
    try {
      await controller.createTask({ title, source: "metis_studio" });
      setNewTaskTitle("");
    } finally {
      setAddingTask(false);
    }
  };

  useEffect(() => {
    if (!padDirty && controller.deskPad?.content !== undefined) {
      setPadDraft(controller.deskPad.content);
    }
  }, [controller.deskPad?.content, padDirty]);

  const handleSavePad = async (overrideContent?: string) => {
    if (padSaving) return;
    const targetContent = overrideContent !== undefined ? overrideContent : padDraft;
    const current = controller.deskPad?.content ?? "";
    if (overrideContent === undefined && !padDirty && targetContent === current) return;
    setPadSaving(true);
    try {
      const res = await metisApi.manageDeskPad({
        action: "replace",
        content: targetContent,
        updated_by: "user",
        emit_ui_command: true,
      });
      if (res?.pad) {
        controller.setDeskPad(res.pad);
        if (typeof BroadcastChannel !== "undefined") {
          try {
            const ch = new BroadcastChannel("credenza-companion");
            ch.postMessage({ type: "desk_pad", pad: res.pad });
            ch.close();
          } catch {
            // ignore
          }
        }
      }
      setPadDirty(false);
      setPadSavedToast(true);
      window.setTimeout(() => setPadSavedToast(false), 1800);
    } catch {
      // ignore transient error
    } finally {
      setPadSaving(false);
    }
  };

  const pendingMemoriesCount = controller.pendingMemories.length;
  const pulseAlertCount =
    unreadNudges.length + pendingMemoriesCount + controller.pendingActions.length;

  return (
    <div className={`h-[calc(100dvh-3rem)] md:h-dvh w-full overflow-hidden ${theme.shellBg} flex flex-col lg:grid lg:grid-cols-12 gap-2 lg:gap-3 p-2 lg:p-3`}>
      {/* COMPACT MOBILE HEADER (skips heavy 3D WebGL on phone) */}
      {isCompactViewport && (
        <section className={`lg:hidden shrink-0 rounded-2xl border ${theme.borderCls} ${theme.cardBg} overflow-hidden`}>
          <div className="flex items-center justify-between gap-2 px-2.5 py-2">
            <button
              type="button"
              onClick={() => setMobileAvatarExpanded((v) => !v)}
              className="flex items-center gap-2 min-w-0 flex-1 text-left touch-manipulation"
              title="Toggle Metis portrait preview"
            >
              <div className="w-9 h-9 rounded-full overflow-hidden border border-amber-400/40 bg-[#060a14] shrink-0">
                <MetisPortraitStage
                  mood={currentMood}
                  ambientMood={moodEngine.mood}
                  backdropMode
                  getAudioEnergy={controller.getAudioEnergy}
                  className="h-full w-full"
                />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="text-xs font-bold text-amber-200 truncate">Metis Studio</span>
                  <span className="text-[10px] px-1.5 py-0.2 rounded-full border border-slate-700 bg-slate-900/70 text-slate-300 shrink-0">
                    {statusLabel}
                  </span>
                </div>
                <p className="text-[10.5px] text-slate-400 italic truncate">
                  {moodEngine.latestDrop?.headline || `${moodEngine.mood.replace("_", " ")} mode · tap portrait`}
                </p>
              </div>
            </button>
            <div className="flex items-center gap-1.5 shrink-0">
              {(controller.ttsSpeaking || controller.chatLoading || controller.liveStatus !== "idle" || controller.wakeCommandArmed) && (
                <button
                  type="button"
                  onClick={() => controller.stopAllSpeechAndCancel()}
                  aria-label="Stop Metis"
                  className="min-h-[38px] px-2.5 rounded-xl bg-rose-500/90 hover:bg-rose-400 text-slate-950 text-[11px] font-bold inline-flex items-center gap-1 touch-manipulation"
                >
                  <Square className="w-3 h-3 fill-current" />
                  Stop
                </button>
              )}
              <button
                type="button"
                onClick={() => window.dispatchEvent(new CustomEvent("credenza:open-metis-status"))}
                className="min-h-[38px] px-2.5 rounded-xl border border-amber-400/50 bg-amber-500/15 text-amber-200 text-[11px] font-bold inline-flex items-center gap-1 touch-manipulation"
              >
                <Sparkles className="w-3.5 h-3.5" />
                Status
              </button>
            </div>
          </div>

          {mobileAvatarExpanded && (
            <div className={`border-t ${theme.dividerCls} bg-[#060a14]`}>
              <div className="h-44 w-full overflow-hidden">
                <MetisPortraitStage
                  mood={currentMood}
                  ambientMood={moodEngine.mood}
                  backdropMode
                  statusLabel={controller.streamStatus || undefined}
                  getAudioEnergy={controller.getAudioEnergy}
                  className="h-full w-full"
                />
              </div>
              <MetisMoodBar
                hideMoodSelector
                compact
                theme={theme}
                engine={moodEngine}
                onNavigateHash={onNavigateHash}
                onOpenDebateHash={(dh) => {
                  const parsed = parseDebatePrefillFromHash(dh);
                  const seq = Date.now();
                  if (parsed) setDebatePrefill({ seq, ...parsed });
                  setRequestedTab({ tab: "debate", seq });
                  setMobileShowRail(false);
                  setRightRailOverride(false);
                }}
              />
            </div>
          )}

          {/* Mobile Single-View Mode Switcher */}
          <div className={`grid grid-cols-6 gap-1 p-1.5 border-t ${theme.dividerCls} ${theme.subCardBg}`}>
            {(
              [
                { id: "chat" as const, label: "Chat", icon: MessageSquare, accent: "text-cyan-300" },
                { id: "debate" as const, label: "Debate", icon: Scale, accent: "text-rose-300" },
                { id: "nooner" as const, label: "Shows", icon: Sun, accent: "text-amber-300" },
                { id: "memory" as const, label: "Mnem", icon: Brain, accent: "text-amber-200", badge: pendingMemoriesCount },
                { id: "comms" as const, label: "Comms", icon: Mail, accent: "text-sky-300" },
              ]
            ).map((item) => {
              const Icon = item.icon;
              const active = !mobileShowRail && studioTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setMobileShowRail(false);
                    openTab(item.id);
                  }}
                  className={`relative min-h-[40px] flex flex-col items-center justify-center gap-0.5 rounded-lg border text-[10px] font-bold touch-manipulation transition ${
                    active
                      ? "border-amber-400/50 bg-amber-500/15 text-amber-100"
                      : "border-transparent bg-slate-900/40 text-slate-400"
                  }`}
                >
                  <Icon className={`w-3.5 h-3.5 ${active ? item.accent : ""}`} />
                  <span>{item.label}</span>
                  {item.badge && item.badge > 0 ? (
                    <span className="absolute top-0.5 right-0.5 rounded-full bg-amber-500/25 border border-amber-400/50 text-amber-200 px-1 text-[8px] leading-tight tabular-nums font-bold">
                      {item.badge}
                    </span>
                  ) : null}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => setMobileShowRail(true)}
              className={`relative min-h-[40px] flex flex-col items-center justify-center gap-0.5 rounded-lg border text-[10px] font-bold touch-manipulation transition ${
                mobileShowRail
                  ? "border-cyan-400/50 bg-cyan-500/15 text-cyan-100"
                  : "border-transparent bg-slate-900/40 text-slate-400"
              }`}
            >
              <ListTodo className={`w-3.5 h-3.5 ${mobileShowRail ? "text-cyan-300" : ""}`} />
              <span>Radar</span>
              {pulseAlertCount > 0 ? (
                <span className="absolute top-0.5 right-0.5 rounded-full bg-cyan-500/25 border border-cyan-400/50 text-cyan-200 px-1 text-[8px] leading-tight tabular-nums font-bold">
                  {pulseAlertCount}
                </span>
              ) : null}
            </button>
          </div>
        </section>
      )}

      {/* LEFT COLUMN (Desktop Only): Full-Height Metis 3D Stage + Mode Switcher */}
      {!isCompactViewport && (
      <section className={`lg:col-span-3 rounded-2xl border ${theme.borderCls} ${theme.cardBg} p-0 flex flex-col min-h-0 overflow-visible`}>
        <div className={`shrink-0 flex flex-col gap-2 px-3 py-2.5 border-b ${theme.dividerCls} ${theme.subCardBg}`}>
          <div className="flex items-center justify-between gap-2">
            <div className="inline-flex items-center gap-1.5 text-sm font-bold tracking-wide text-amber-200 whitespace-nowrap">
              <Sparkles className="w-4 h-4 text-amber-400 shrink-0" />
              Metis Studio
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {(controller.ttsSpeaking || controller.chatLoading || controller.liveStatus !== "idle" || controller.wakeCommandArmed) && (
                <button
                  type="button"
                  onClick={() => controller.stopAllSpeechAndCancel()}
                  title='Stop Metis (Esc or say "Metis, stop")'
                  className="inline-flex items-center gap-1 rounded-full bg-rose-500/90 hover:bg-rose-400 text-slate-950 px-2.5 py-0.5 text-xs font-bold transition"
                >
                  <Square className="w-3 h-3 fill-current" />
                  Stop
                </button>
              )}
              <span
                className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ${
                  currentMood === "speaking"
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200 animate-pulse"
                    : currentMood === "listening"
                    ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                    : currentMood === "thinking"
                    ? "bg-violet-500/20 border-violet-500/40 text-violet-200"
                    : isOnDuty
                    ? "bg-cyan-500/10 border-cyan-500/30 text-cyan-300/90"
                    : `${theme.badgeCls} ${theme.textMuted}`
                }`}
              >
                {statusLabel}
              </span>
            </div>
          </div>
          <div className="flex items-center justify-between gap-2">
            <MetisMoodDropdown engine={moodEngine} theme={theme} align="left" size="studio" />
            <button
              type="button"
              onClick={() => {
                const url = `${window.location.origin}${window.location.pathname}#/metis-totem`;
                window.open(url, "metis-totem", "width=420,height=740,menubar=no,toolbar=no,location=no,status=no");
              }}
              title="Pop out minimalist Desk Totem window"
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-700/80 bg-slate-900/70 px-2.5 py-0.5 text-xs font-semibold text-slate-300 hover:border-amber-400/50 hover:text-amber-200 transition shrink-0"
            >
              <PictureInPicture2 className="w-3.5 h-3.5" />
              <span>Totem</span>
            </button>
          </div>
        </div>

        <div
          className={`relative flex-1 min-h-0 w-full overflow-hidden bg-[#060a14] transition-shadow duration-500 ${
            currentMood === "speaking"
              ? "shadow-[inset_0_0_52px_rgba(212,168,83,0.18)]"
              : currentMood === "listening"
              ? "shadow-[inset_0_0_48px_rgba(56,189,248,0.16)]"
              : currentMood === "thinking"
              ? "shadow-[inset_0_0_44px_rgba(139,92,246,0.14)]"
              : ""
          }`}
        >
          {avatarMode === "orb" ? (
            <div className="h-full w-full flex items-center justify-center">
              <MetisAstrolabeOrb
                mood={currentMood}
                size={210}
                getAudioEnergy={controller.getAudioEnergy}
              />
            </div>
          ) : use3dAvatar ? (
            <Suspense
              fallback={
                <MetisPortraitStage
                  mood={currentMood}
                  ambientMood={moodEngine.mood}
                  backdropMode
                  statusLabel={controller.streamStatus || undefined}
                  getAudioEnergy={controller.getAudioEnergy}
                  className="h-full w-full"
                />
              }
            >
              <Metis3DStage
                mood={currentMood}
                ambientMood={moodEngine.mood}
                backdropMode
                vrmVersion={vrmVersion}
                statusLabel={controller.streamStatus || undefined}
                getAudioEnergy={controller.getAudioEnergy}
                activeTtsEngine={controller.lastTtsEngine}
                className="h-full w-full"
              />
            </Suspense>
          ) : (
            <MetisPortraitStage
              mood={currentMood}
              ambientMood={moodEngine.mood}
              backdropMode
              statusLabel={controller.streamStatus || undefined}
              getAudioEnergy={controller.getAudioEnergy}
              className="h-full w-full"
            />
          )}
        </div>

        <MetisMoodBar
          hideMoodSelector
          comfortable
          theme={theme}
          engine={moodEngine}
          onNavigateHash={onNavigateHash}
          onOpenDebateHash={(dh) => {
            const parsed = parseDebatePrefillFromHash(dh);
            const seq = Date.now();
            if (parsed) {
              setDebatePrefill({ seq, ...parsed });
            }
            setRequestedTab({ tab: "debate", seq });
            setRightRailOverride(false);
          }}
        />

        {/* Bottom Studio Mode Switcher */}
        <div className={`shrink-0 grid grid-cols-5 gap-1 p-2 border-t ${theme.dividerCls} ${theme.subCardBg}`}>
          {(
            [
              { id: "chat" as const, label: "Chat", icon: MessageSquare, accent: "text-cyan-300" },
              { id: "debate" as const, label: "Debate", icon: Scale, accent: "text-rose-300" },
              { id: "nooner" as const, label: "Shows", icon: Sun, accent: "text-amber-300" },
              { id: "memory" as const, label: "Mnemosyne", icon: Brain, accent: "text-amber-200", badge: pendingMemoriesCount },
              { id: "comms" as const, label: "Comms", icon: Mail, accent: "text-sky-300" },
            ]
          ).map((item) => {
            const Icon = item.icon;
            const active = studioTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => openTab(item.id)}
                className={`relative flex flex-col items-center justify-center gap-1 rounded-lg border py-2 px-0.5 text-xs font-semibold transition ${
                  active
                    ? "border-amber-400/50 bg-amber-500/15 text-amber-100"
                    : "border-transparent bg-slate-900/40 text-slate-400 hover:bg-slate-800/70 hover:text-slate-100"
                }`}
              >
                <Icon className={`w-4 h-4 ${active ? item.accent : ""}`} />
                <span className="truncate max-w-full">{item.label}</span>
                {item.badge && item.badge > 0 ? (
                  <span className="absolute top-0.5 right-1 rounded-full bg-amber-500/25 border border-amber-400/50 text-amber-200 px-1 text-[10px] leading-tight tabular-nums font-bold">
                    {item.badge}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      </section>
      )}

      {/* CENTER COLUMN: Wide Metis Workspace Panel */}
      <section
        className={`${isCompactViewport && mobileShowRail ? "hidden" : "flex"} flex-1 lg:flex-none lg:col-span-6 relative ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-0 flex-col min-h-0 overflow-hidden`}
      >
        <MetisWorkspacePanel
          controller={controller}
          variant="stage"
          theme={theme}
          onNavigateMain={onNavigateHash}
          requestedTab={requestedTab}
          requestedShow={requestedShow}
          onBroadcastEditionChange={setActiveBroadcast}
          externalAvatarStage
          onActiveTabChange={setStudioTab}
          onDebateStageChange={setDebateStageState}
          onOpenZettelInterview={(opts) => setZettelInterviewOpts(opts || {})}
          debatePrefill={debatePrefill}
        />
      </section>

      {/* RIGHT COLUMN: Context-Adaptive Rail */}
      <section className={`${isCompactViewport && !mobileShowRail ? "hidden" : "flex"} flex-1 lg:flex-none lg:col-span-3 rounded-2xl border ${theme.borderCls} ${theme.cardBg} flex-col min-h-0 overflow-hidden`}>
        {showDebateRightRail ? (
          <DebateOpponentStage
            theme={theme}
            debateState={debateStageState}
            getAudioEnergy={controller.getAudioEnergy}
            onOpenDebate={() => openTab("debate")}
            onBack={() => setRightRailOverride(true)}
          />
        ) : studioTab === "nooner" ? (
          (() => {
            const rundownEdition = activeBroadcast?.edition ?? noonerLatest?.edition ?? null;
            const rundownLabel = activeBroadcast?.showLabel || "Broadcast Rundown";
            return (
              <div className="flex-1 min-h-0 flex flex-col p-3.5 gap-3 overflow-y-auto">
                <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
                  <div className="inline-flex items-center gap-1.5 text-xs font-black uppercase tracking-wider text-amber-300 truncate">
                    <Sun className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{rundownLabel}</span>
                  </div>
                  {rundownEdition && (
                    <span className="text-[11px] font-semibold tabular-nums text-slate-400 shrink-0">
                      {fmtDuration(rundownEdition.audio_duration_sec)}
                    </span>
                  )}
                </div>

                {!rundownEdition ? (
                  <div className="text-xs text-slate-400 py-8 text-center">
                    No edition loaded yet. Generate this broadcast in the center deck.
                  </div>
                ) : (
                  <>
                    <div className="space-y-1">
                      <div className="text-sm font-bold text-slate-100 leading-snug">
                        {rundownEdition.title}
                      </div>
                      <p className="text-xs text-slate-400 leading-relaxed">
                        {rundownEdition.headline}
                      </p>
                    </div>

                    <div className="space-y-2">
                      {(rundownEdition.chapters || []).map((ch, idx) => (
                        <div
                          key={ch.id || idx}
                          className="rounded-xl border border-slate-800 bg-[#060a14]/75 p-2.5 space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-sm font-bold text-slate-100 truncate">{ch.title}</span>
                            <span className="text-[11px] uppercase font-bold text-amber-300/90 shrink-0">
                              {ch.kicker}
                            </span>
                          </div>
                          {(ch.metrics || []).length > 0 && (
                            <div className="flex flex-wrap gap-1.5">
                              {ch.metrics.slice(0, 3).map((m, mi) => (
                                <span
                                  key={mi}
                                  className="rounded border border-slate-700/80 bg-slate-900/70 px-1.5 py-0.5 text-[11px] text-slate-300 tabular-nums"
                                >
                                  {m.label}: <span className="font-semibold text-white">{m.value}</span>
                                </span>
                              ))}
                            </div>
                          )}
                          {(ch.links || []).length > 0 && (
                            <div className="flex flex-wrap gap-2 pt-0.5">
                              {ch.links.slice(0, 3).map((lk, li) =>
                                lk.external ? (
                                  <a
                                    key={li}
                                    href={lk.href}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 text-xs text-cyan-300 hover:underline"
                                  >
                                    <ExternalLink className="w-3 h-3" />
                                    {lk.label}
                                  </a>
                                ) : (
                                  <button
                                    key={li}
                                    type="button"
                                    onClick={() => onNavigateHash(lk.href)}
                                    className="inline-flex items-center gap-1 text-xs text-amber-300 hover:underline"
                                  >
                                    {lk.label}
                                  </button>
                                )
                              )}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            );
          })()
        ) : (
          <div className="flex-1 min-h-0 flex flex-col p-3 gap-2 overflow-hidden">
            <div className="shrink-0 flex items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
              <div className="inline-flex items-center rounded-lg border border-slate-700/80 bg-[#060a14] p-0.5 text-xs font-bold">
                <button
                  type="button"
                  onClick={() => setContextTab("tasks")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md transition ${
                    contextTab === "tasks" ? "bg-emerald-500/20 text-emerald-200" : "text-slate-400 hover:text-white"
                  }`}
                >
                  <ListTodo className="w-3.5 h-3.5" />
                  Tasks
                  {controller.openTaskCount > 0 && (
                    <span className="rounded-full bg-emerald-500/20 text-emerald-200 px-1.5 text-[11px] tabular-nums">
                      {controller.openTaskCount}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setContextTab("pulse")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md transition ${
                    contextTab === "pulse" ? "bg-amber-500/20 text-amber-200" : "text-slate-400 hover:text-white"
                  }`}
                >
                  <Bell className="w-3.5 h-3.5" />
                  Pulse
                  {pulseAlertCount > 0 && (
                    <span className="rounded-full bg-amber-500/25 text-amber-200 px-1.5 text-[11px] tabular-nums">
                      {pulseAlertCount}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setContextTab("cowatch")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md transition ${
                    contextTab === "cowatch" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-white"
                  }`}
                >
                  {controller.tabListenActive ? (
                    <span className="h-2 w-2 rounded-full bg-cyan-400 animate-pulse" />
                  ) : (
                    <Headphones className="w-3.5 h-3.5" />
                  )}
                  Co-Watch
                  {cowatch.footnotes.length > 0 && (
                    <span className="rounded-full bg-cyan-500/20 text-cyan-200 px-1.5 text-[11px] tabular-nums">
                      {cowatch.footnotes.length}
                    </span>
                  )}
                </button>
              </div>

              {debateStageState?.active && (
                <button
                  type="button"
                  onClick={() => setRightRailOverride(false)}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-400/45 bg-rose-500/15 hover:bg-rose-500/25 px-2 py-1 text-xs font-bold text-rose-200 transition"
                >
                  <Scale className="w-3.5 h-3.5" />
                  Stage
                </button>
              )}
            </div>

            {contextTab === "cowatch" ? (
              <MetisCoWatchRail
                controller={controller}
                cowatch={cowatch}
                theme={theme}
                onNavigateHash={onNavigateHash}
                onOpenDebateHash={(dh) => {
                  const parsed = parseDebatePrefillFromHash(dh);
                  const seq = Date.now();
                  if (parsed) setDebatePrefill({ seq, ...parsed });
                  setRequestedTab({ tab: "debate", seq });
                  setRightRailOverride(false);
                }}
                onAskMetis={(prompt) => {
                  openTab("chat");
                  void controller.sendChat(prompt);
                }}
              />
            ) : (
              <>
                <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
                  {contextTab === "pulse" ? (
                    <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-0.5">
                      {controller.pendingActions.length > 0 && (
                        <div className="space-y-1.5">
                          <div className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-300">
                            <ShieldCheck className="w-3.5 h-3.5" />
                            Pending Approvals ({controller.pendingActions.length})
                          </div>
                          {controller.pendingActions.slice(0, 3).map((pa) => (
                            <div
                              key={pa.id}
                              className="rounded-xl border border-amber-500/35 bg-amber-950/20 p-2.5 space-y-2"
                            >
                              <div className="text-sm font-semibold text-amber-100 leading-snug">{pa.title}</div>
                              <div className="flex items-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => void controller.resolvePendingAction(pa.id, true)}
                                  className="px-2.5 py-1 rounded-md bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void controller.resolvePendingAction(pa.id, false)}
                                  className="px-2.5 py-1 rounded-md border border-slate-700 text-slate-300 hover:text-rose-200 text-xs font-semibold"
                                >
                                  Reject
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {controller.pendingMemories.length > 0 && (
                        <div className="space-y-1.5">
                          <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-wider text-amber-300">
                            <span className="inline-flex items-center gap-1.5">
                              <Sparkles className="w-3.5 h-3.5" />
                              Pending Memories ({controller.pendingMemories.length})
                            </span>
                            <button
                              type="button"
                              onClick={() => openTab("memory")}
                              className="text-amber-200/80 hover:text-amber-100 hover:underline normal-case text-xs font-semibold"
                            >
                              Review all
                            </button>
                          </div>
                          {controller.pendingMemories.slice(0, 4).map((pm) => (
                            <div
                              key={pm.id}
                              className="rounded-xl border border-amber-500/35 bg-amber-950/20 p-2.5 space-y-2"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="text-sm font-semibold text-amber-100 truncate">{pm.title}</span>
                                <span className="text-[11px] uppercase text-amber-300/75 shrink-0">{pm.category}</span>
                              </div>
                              <p className="text-xs text-slate-300/90 line-clamp-2 leading-snug">{pm.content}</p>
                              <div className="flex items-center gap-2">
                                <button
                                  type="button"
                                  disabled={memBusyId === pm.id}
                                  onClick={() => {
                                    setMemBusyId(pm.id);
                                    void controller.approvePendingMemory(pm.id).finally(() => setMemBusyId(null));
                                  }}
                                  className="px-2.5 py-1 rounded-md bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  disabled={memBusyId === pm.id}
                                  onClick={() => {
                                    setMemBusyId(pm.id);
                                    void controller.dismissPendingMemory(pm.id).finally(() => setMemBusyId(null));
                                  }}
                                  className="px-2.5 py-1 rounded-md border border-slate-700 text-slate-300 hover:text-rose-200 disabled:opacity-50 text-xs font-semibold"
                                >
                                  Dismiss
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="space-y-1.5">
                        <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                          Recent Nudges
                        </div>
                        {unreadNudges.length === 0 ? (
                          <div className="text-xs text-slate-500 px-1 py-0.5">
                            No unread nudges
                          </div>
                        ) : (
                          unreadNudges.map((n) => (
                            <div
                              key={n.id}
                              className="rounded-xl border border-slate-800 bg-[#060a14]/75 p-2.5 space-y-1 hover:border-cyan-500/35 transition"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (n.action_hash && !n.action_hash.startsWith("task:")) {
                                      onNavigateHash(n.action_hash);
                                    }
                                    void controller.dismissNudge(n.id);
                                  }}
                                  className="text-left text-sm font-semibold text-slate-100 hover:text-cyan-200 leading-snug"
                                >
                                  {n.title}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void controller.dismissNudge(n.id)}
                                  title="Dismiss nudge"
                                  className="text-slate-500 hover:text-slate-200 shrink-0"
                                >
                                  <X className="w-3.5 h-3.5" />
                                </button>
                              </div>
                              <p className="text-xs text-slate-300 line-clamp-2 leading-snug">{n.body}</p>
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="flex-1 min-h-0 flex flex-col gap-2.5 overflow-hidden">
                      <form onSubmit={handleQuickAddTask} className="flex items-center gap-1.5 shrink-0">
                        <input
                          type="text"
                          value={newTaskTitle}
                          onChange={(e) => setNewTaskTitle(e.target.value)}
                          placeholder="Quick task…"
                          className="flex-1 min-w-0 rounded-lg border border-slate-700/80 bg-[#060a14] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-400/60"
                        />
                        <button
                          type="submit"
                          disabled={addingTask || !newTaskTitle.trim()}
                          className="p-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-45 text-slate-950"
                          title="Add task"
                        >
                          <Plus className="w-4 h-4" />
                        </button>
                      </form>

                      <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-0.5">
                        {openTasks.length === 0 ? (
                          <div className="rounded-xl border border-slate-800/80 bg-[#060a14]/60 px-3 py-4 text-xs text-slate-500 text-center">
                            No open tasks.
                          </div>
                        ) : (
                          openTasks.map((t: MetisTask) => (
                            <div
                              key={t.id}
                              className="flex items-start justify-between gap-2 rounded-xl border border-slate-800 bg-[#060a14]/75 p-2.5"
                            >
                              <button
                                type="button"
                                onClick={() => void controller.toggleTaskDone(t)}
                                className="flex items-start gap-2.5 text-left min-w-0 flex-1 group"
                              >
                                <span className="mt-0.5 w-4 h-4 rounded border border-slate-600 group-hover:border-emerald-400 flex items-center justify-center shrink-0">
                                  <Check className="w-3 h-3 text-transparent group-hover:text-emerald-400" />
                                </span>
                                <span className="text-sm text-slate-100 leading-snug break-words">{t.title}</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => void controller.deleteTask(t.id)}
                                className="text-slate-600 hover:text-rose-300 shrink-0 p-0.5"
                                title="Delete task"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  )}
                </div>

                {/* Persistent Resizable Desk Pad Split */}
                <div
                  role="separator"
                  aria-orientation="horizontal"
                  title="Drag to resize Desk Pad (double-click to reset)"
                  onPointerDown={startDeskPadResize}
                  onDoubleClick={() => {
                    deskPadHeightRef.current = DESK_PAD_DEFAULT_HEIGHT;
                    setDeskPadHeight(DESK_PAD_DEFAULT_HEIGHT);
                    try {
                      localStorage.setItem(DESK_PAD_HEIGHT_KEY, String(DESK_PAD_DEFAULT_HEIGHT));
                    } catch {
                      // ignore storage errors
                    }
                  }}
                  className="shrink-0 h-3 -mx-1 cursor-row-resize flex items-center justify-center group select-none"
                >
                  <span className="w-10 h-1 rounded-full bg-slate-700/80 group-hover:bg-cyan-400/75 transition" />
                </div>
                <div
                  className={`shrink-0 flex flex-col ${isCompactViewport ? "max-h-[45%]" : ""}`}
                  style={{ height: `${deskPadHeight}px` }}
                >
                  <DeskPadEditor
                    value={padDraft}
                    onChange={(next) => {
                      setPadDraft(next);
                      setPadDirty(true);
                    }}
                    onSaveLive={(override) => void handleSavePad(override)}
                    onClear={() => {
                      setPadDraft("");
                      setPadDirty(false);
                      void handleSavePad("");
                    }}
                    onNavigateHash={onNavigateHash}
                    dirty={padDirty}
                    saving={padSaving}
                    savedToast={padSavedToast}
                    showTitle
                    theme={theme}
                    placeholder="Scratch note synced with Desk Companion… (Markdown supported)"
                    className="flex-1 min-h-0"
                  />
                </div>
              </>
            )}
          </div>
        )}
      </section>
      {zettelInterviewOpts && (
        <MetisZettelInterviewStage
          controller={controller}
          initialTopic={zettelInterviewOpts.topic}
          initialDeck={zettelInterviewOpts.deck}
          initialBridgeIds={zettelInterviewOpts.bridgeIds}
          onClose={() => setZettelInterviewOpts(null)}
        />
      )}
    </div>
  );
};
