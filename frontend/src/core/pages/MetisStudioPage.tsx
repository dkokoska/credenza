import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  Bookmark,
  Check,
  ExternalLink,
  ListTodo,
  MessageSquare,
  Plus,
  Scale,
  ShieldCheck,
  Sparkles,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import { MetisWorkspacePanel, type MetisTab } from "../components/MetisWorkspacePanel";
import { MetisMoodBar } from "../components/MetisMoodBar";
import { MetisAstrolabeOrb, MetisPortraitStage, type MetisMood } from "../components/MetisPresence";
import { DebateOpponentStage } from "../desk/DebateOpponentStage";
import { DESK_THEMES } from "../desk/deskThemes";
import { metisApi } from "../metis/api";
import { parseDebatePrefillFromHash } from "../metis/debateHash";
import { useMetisController } from "../metis/useMetisController";
import { useMetisMoodEngine } from "../metis/useMetisMoodEngine";
import type {
  DebatePrefill,
  DebateStageState,
  MetisNoonerLatestResponse,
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

function parseStudioQuery(rawHash: string): {
  queryKey: string;
  tab: MetisTab | null;
  debatePrefill: Omit<DebatePrefill, "seq"> | null;
} {
  const qIdx = (rawHash || "").indexOf("?");
  if (qIdx < 0) return { queryKey: "", tab: null, debatePrefill: null };
  const qs = rawHash.slice(qIdx + 1);
  const params = new URLSearchParams(qs);
  const rawTab = (params.get("tab") || "").trim().toLowerCase() as MetisTab;
  const tab = VALID_TABS.has(rawTab) ? rawTab : null;
  const debatePrefill = parseDebatePrefillFromHash(rawHash);

  return { queryKey: qs, tab: debatePrefill ? "debate" : tab, debatePrefill };
}

function fmtDuration(sec?: number): string {
  const s = Math.max(0, Math.round(sec || 0));
  if (s <= 0) return "~2m";
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export const MetisStudioPage: React.FC<Props> = ({ hash, onNavigateHash }) => {
  const theme = DESK_THEMES.midnight;
  const [studioTab, setStudioTab] = useState<MetisTab>("chat");
  const [requestedTab, setRequestedTab] = useState<{ tab: MetisTab; seq: number } | null>(null);
  const [debatePrefill, setDebatePrefill] = useState<DebatePrefill | null>(null);
  const [debateStageState, setDebateStageState] = useState<DebateStageState | null>(null);
  const [rightRailOverride, setRightRailOverride] = useState(false);
  const [contextTab, setContextTab] = useState<"pulse" | "tasks">("pulse");
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [addingTask, setAddingTask] = useState(false);
  const [noonerLatest, setNoonerLatest] = useState<MetisNoonerLatestResponse | null>(null);

  const [avatarMode, setAvatarMode] = useState<"3d" | "portrait" | "orb" | "hybrid">("3d");
  const [vrmVersion, setVrmVersion] = useState(0);

  const activeContext = useMemo(
    () => ({ active_app: "metis", view_mode: "studio", tab: studioTab }),
    [studioTab]
  );

  const controller = useMetisController({
    surface: "main",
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
    if (parsed.debatePrefill) {
      setDebatePrefill({ seq, ...parsed.debatePrefill });
      setRightRailOverride(false);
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
      controller.wakeListening ||
      controller.tabListenActive
    ? "listening"
    : controller.chatLoading || Boolean(controller.streamStatus)
    ? "thinking"
    : controller.inQuietHours
    ? "sleeping"
    : "idle";

  const statusLabel = metisIsSpeaking
    ? "Speaking"
    : opponentIsSpeaking
    ? "Listening"
    : controller.liveStatus === "listening"
    ? "Live Mic"
    : controller.tabListenActive
    ? "Listening"
    : controller.chatLoading || Boolean(controller.streamStatus)
    ? "Thinking…"
    : controller.wakeListening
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
  const pinnedMemories = useMemo(() => {
    const pinned = controller.memories.filter((m) => m.pinned);
    const rest = controller.memories.filter((m) => !m.pinned);
    return [...pinned, ...rest].slice(0, 6);
  }, [controller.memories]);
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

  return (
    <div className="h-[calc(100vh-3rem)] md:h-screen w-full overflow-y-auto lg:overflow-hidden bg-[#060a14] grid grid-cols-1 lg:grid-cols-12 gap-3 p-3">
      {/* LEFT COLUMN: Full-Height Metis 3D Stage + Mode Switcher */}
      <section className="lg:col-span-3 rounded-2xl border border-slate-800/90 bg-[#060a14] p-0 flex flex-col min-h-[340px] lg:min-h-0 overflow-hidden">
        <div className="shrink-0 flex items-center justify-between gap-2 px-3 py-2 border-b border-slate-800/80 bg-[#09101d]/80">
          <div className="inline-flex items-center gap-1.5 text-xs font-bold tracking-wide text-amber-200">
            <Sparkles className="w-3.5 h-3.5 text-amber-400" />
            Metis Studio
          </div>
          <span
            className={`rounded-full border px-2 py-0.5 text-[10.5px] font-semibold whitespace-nowrap ${
              currentMood === "speaking"
                ? "bg-amber-500/20 border-amber-500/45 text-amber-200 animate-pulse"
                : currentMood === "listening"
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                : currentMood === "thinking"
                ? "bg-violet-500/20 border-violet-500/40 text-violet-200"
                : "border-slate-700/80 bg-slate-900/70 text-slate-400"
            }`}
          >
            {statusLabel}
          </span>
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
        <div className="shrink-0 grid grid-cols-5 gap-1 p-2 border-t border-slate-800/80 bg-[#09101d]/85">
          {(
            [
              { id: "chat" as const, label: "Chat", icon: MessageSquare, accent: "text-cyan-300" },
              { id: "debate" as const, label: "Debate", icon: Scale, accent: "text-rose-300" },
              { id: "nooner" as const, label: "Nooner", icon: Sun, accent: "text-amber-300" },
              { id: "memory" as const, label: "Memory", icon: Bell, accent: "text-amber-200" },
              { id: "tasks" as const, label: "Tasks", icon: ListTodo, accent: "text-emerald-300" },
            ]
          ).map((item) => {
            const Icon = item.icon;
            const active = studioTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => openTab(item.id)}
                className={`flex flex-col items-center justify-center gap-0.5 rounded-lg border py-1.5 text-[10px] font-bold transition ${
                  active
                    ? "border-amber-400/50 bg-amber-500/15 text-amber-100"
                    : "border-transparent bg-slate-900/40 text-slate-400 hover:bg-slate-800/70 hover:text-slate-100"
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${active ? item.accent : ""}`} />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </div>
      </section>

      {/* CENTER COLUMN: Wide Metis Workspace Panel */}
      <section
        className={`lg:col-span-6 relative ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-0 flex flex-col min-h-[520px] lg:min-h-0 overflow-hidden`}
      >
        <MetisWorkspacePanel
          controller={controller}
          variant="stage"
          theme={theme}
          onNavigateMain={onNavigateHash}
          requestedTab={requestedTab}
          externalAvatarStage
          onActiveTabChange={setStudioTab}
          onDebateStageChange={setDebateStageState}
          debatePrefill={debatePrefill}
        />
      </section>

      {/* RIGHT COLUMN: Context-Adaptive Rail */}
      <section className="lg:col-span-3 rounded-2xl border border-slate-800/90 bg-[#09101d]/90 flex flex-col min-h-[320px] lg:min-h-0 overflow-hidden">
        {showDebateRightRail ? (
          <DebateOpponentStage
            theme={theme}
            debateState={debateStageState}
            getAudioEnergy={controller.getAudioEnergy}
            onOpenDebate={() => openTab("debate")}
            onBack={() => setRightRailOverride(true)}
          />
        ) : studioTab === "nooner" ? (
          <div className="flex-1 min-h-0 flex flex-col p-3.5 gap-3 overflow-y-auto">
            <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
              <div className="inline-flex items-center gap-1.5 text-xs font-black uppercase tracking-wider text-amber-300">
                <Sun className="w-3.5 h-3.5" />
                Broadcast Rundown
              </div>
              {noonerLatest?.edition && (
                <span className="text-[11px] font-semibold tabular-nums text-slate-400">
                  {fmtDuration(noonerLatest.edition.audio_duration_sec)}
                </span>
              )}
            </div>

            {!noonerLatest?.edition ? (
              <div className="text-xs text-slate-400 py-8 text-center">
                No Nooner edition loaded yet. Generate today&apos;s broadcast in the center deck.
              </div>
            ) : (
              <>
                <div className="space-y-1">
                  <div className="text-sm font-bold text-slate-100 leading-snug">
                    {noonerLatest.edition.title}
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    {noonerLatest.edition.headline}
                  </p>
                </div>

                <div className="space-y-2">
                  {(noonerLatest.edition.chapters || []).map((ch, idx) => (
                    <div
                      key={ch.id || idx}
                      className="rounded-xl border border-slate-800 bg-[#060a14]/75 p-2.5 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-slate-100 truncate">{ch.title}</span>
                        <span className="text-[9.5px] uppercase font-bold text-amber-300/90 shrink-0">
                          {ch.kicker}
                        </span>
                      </div>
                      {(ch.metrics || []).length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {ch.metrics.slice(0, 3).map((m, mi) => (
                            <span
                              key={mi}
                              className="rounded border border-slate-700/80 bg-slate-900/70 px-1.5 py-0.5 text-[10px] text-slate-300 tabular-nums"
                            >
                              {m.label}: <span className="font-semibold text-white">{m.value}</span>
                            </span>
                          ))}
                        </div>
                      )}
                      {(ch.links || []).length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-0.5">
                          {ch.links.slice(0, 3).map((lk, li) =>
                            lk.external ? (
                              <a
                                key={li}
                                href={lk.href}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-[10px] text-cyan-300 hover:underline"
                              >
                                <ExternalLink className="w-2.5 h-2.5" />
                                {lk.label}
                              </a>
                            ) : (
                              <button
                                key={li}
                                type="button"
                                onClick={() => onNavigateHash(lk.href)}
                                className="inline-flex items-center gap-1 text-[10px] text-amber-300 hover:underline"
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
        ) : (
          <div className="flex-1 min-h-0 flex flex-col p-3 gap-2.5 overflow-hidden">
            <div className="shrink-0 flex items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
              <div className="inline-flex items-center rounded-lg border border-slate-700/80 bg-[#060a14] p-0.5 text-[11px] font-bold">
                <button
                  type="button"
                  onClick={() => setContextTab("pulse")}
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition ${
                    contextTab === "pulse" ? "bg-amber-500/20 text-amber-200" : "text-slate-400 hover:text-white"
                  }`}
                >
                  <Bell className="w-3 h-3" />
                  Pulse
                  {unreadNudges.length > 0 && (
                    <span className="rounded-full bg-cyan-500/20 text-cyan-200 px-1 text-[9.5px] tabular-nums">
                      {unreadNudges.length}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setContextTab("tasks")}
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition ${
                    contextTab === "tasks" ? "bg-emerald-500/20 text-emerald-200" : "text-slate-400 hover:text-white"
                  }`}
                >
                  <ListTodo className="w-3 h-3" />
                  Tasks
                  {controller.openTaskCount > 0 && (
                    <span className="rounded-full bg-emerald-500/20 text-emerald-200 px-1 text-[9.5px] tabular-nums">
                      {controller.openTaskCount}
                    </span>
                  )}
                </button>
              </div>

              {debateStageState?.active && (
                <button
                  type="button"
                  onClick={() => setRightRailOverride(false)}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-400/45 bg-rose-500/15 hover:bg-rose-500/25 px-2 py-1 text-[10px] font-bold text-rose-200 transition"
                >
                  <Scale className="w-3 h-3" />
                  Stage
                </button>
              )}
            </div>

            {contextTab === "pulse" ? (
              <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-0.5">
                {controller.pendingActions.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-300">
                      <ShieldCheck className="w-3 h-3" />
                      Pending Approvals ({controller.pendingActions.length})
                    </div>
                    {controller.pendingActions.slice(0, 3).map((pa) => (
                      <div
                        key={pa.id}
                        className="rounded-xl border border-amber-500/35 bg-amber-950/20 p-2 space-y-1.5 text-xs"
                      >
                        <div className="font-semibold text-amber-100 leading-snug">{pa.title}</div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void controller.resolvePendingAction(pa.id, true)}
                            className="px-2 py-0.5 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-[10.5px] font-bold"
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => void controller.resolvePendingAction(pa.id, false)}
                            className="px-2 py-0.5 rounded border border-slate-700 text-slate-300 hover:text-rose-200 text-[10.5px]"
                          >
                            Reject
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <div className="space-y-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                    Recent Nudges
                  </div>
                  {unreadNudges.length === 0 ? (
                    <div className="rounded-xl border border-slate-800/80 bg-[#060a14]/60 px-2.5 py-2 text-[11px] text-slate-500">
                      All caught up — no unread nudges.
                    </div>
                  ) : (
                    unreadNudges.map((n) => (
                      <div
                        key={n.id}
                        className="rounded-xl border border-slate-800 bg-[#060a14]/75 p-2 space-y-1 hover:border-cyan-500/35 transition"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              if (n.action_hash) onNavigateHash(n.action_hash);
                              void controller.dismissNudge(n.id);
                            }}
                            className="text-left text-xs font-semibold text-slate-100 hover:text-cyan-200 leading-snug"
                          >
                            {n.title}
                          </button>
                          <button
                            type="button"
                            onClick={() => void controller.dismissNudge(n.id)}
                            title="Dismiss nudge"
                            className="text-slate-500 hover:text-slate-200 shrink-0"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        </div>
                        <p className="text-[11px] text-slate-400 line-clamp-2 leading-snug">{n.body}</p>
                      </div>
                    ))
                  )}
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-slate-500">
                    <span className="inline-flex items-center gap-1">
                      <Bookmark className="w-3 h-3 text-amber-400" />
                      Active Memories
                    </span>
                    <button
                      type="button"
                      onClick={() => openTab("memory")}
                      className="text-amber-300 hover:underline normal-case font-semibold"
                    >
                      Manage
                    </button>
                  </div>
                  {pinnedMemories.length === 0 ? (
                    <div className="rounded-xl border border-slate-800/80 bg-[#060a14]/60 px-2.5 py-2 text-[11px] text-slate-500">
                      No saved memories yet.
                    </div>
                  ) : (
                    pinnedMemories.map((m) => (
                      <div
                        key={m.id}
                        className="rounded-xl border border-slate-800 bg-[#060a14]/75 p-2 space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-100 truncate">{m.title}</span>
                          <span className="text-[9.5px] uppercase text-slate-500 shrink-0">{m.category}</span>
                        </div>
                        <p className="text-[11px] text-slate-400 line-clamp-2 leading-snug">{m.content}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            ) : (
              <div className="flex-1 min-h-0 flex flex-col gap-2 overflow-hidden">
                <form onSubmit={handleQuickAddTask} className="flex items-center gap-1.5 shrink-0">
                  <input
                    type="text"
                    value={newTaskTitle}
                    onChange={(e) => setNewTaskTitle(e.target.value)}
                    placeholder="Quick task…"
                    className="flex-1 min-w-0 rounded-lg border border-slate-700/80 bg-[#060a14] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-400/60"
                  />
                  <button
                    type="submit"
                    disabled={addingTask || !newTaskTitle.trim()}
                    className="p-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-45 text-slate-950"
                    title="Add task"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                </form>

                <div className="flex-1 min-h-0 overflow-y-auto space-y-1.5 pr-0.5">
                  {openTasks.length === 0 ? (
                    <div className="rounded-xl border border-slate-800/80 bg-[#060a14]/60 px-2.5 py-3 text-[11px] text-slate-500 text-center">
                      No open tasks.
                    </div>
                  ) : (
                    openTasks.map((t: MetisTask) => (
                      <div
                        key={t.id}
                        className="flex items-start justify-between gap-2 rounded-xl border border-slate-800 bg-[#060a14]/75 p-2"
                      >
                        <button
                          type="button"
                          onClick={() => void controller.toggleTaskDone(t)}
                          className="flex items-start gap-2 text-left min-w-0 flex-1 group"
                        >
                          <span className="mt-0.5 w-4 h-4 rounded border border-slate-600 group-hover:border-emerald-400 flex items-center justify-center shrink-0">
                            <Check className="w-2.5 h-2.5 text-transparent group-hover:text-emerald-400" />
                          </span>
                          <span className="text-xs text-slate-200 leading-snug break-words">{t.title}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void controller.deleteTask(t.id)}
                          className="text-slate-600 hover:text-rose-300 shrink-0"
                          title="Delete task"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
};
