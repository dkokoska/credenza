import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Bookmark,
  BookmarkPlus,
  Check,
  Flame,
  Gavel,
  Globe,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  Scale,
  Send,
  ShieldAlert,
  Trash2,
  TrendingUp,
  Volume2,
  VolumeX,
} from "lucide-react";
import { metisApi } from "../metis/api";
import type { MetisController } from "../metis/useMetisController";
import type {
  DebateFoil,
  DebateLaunchersResponse,
  DebateMode,
  DebatePrefill,
  DebateStageState,
  DebateTurn,
  DebateVerdict,
  SavedDebateSummary,
} from "../metis/types";

interface Props {
  controller: MetisController;
  onBackToChat: () => void;
  onStageStateChange?: (state: DebateStageState | null) => void;
  externalAvatarStage?: boolean;
  isStage?: boolean;
  prefill?: DebatePrefill | null;
}

interface CachedAudio {
  buffer: ArrayBuffer;
  engine: "orpheus" | "kokoro" | null;
}

function foilAccent(accent?: string) {
  switch (accent) {
    case "amber":
      return {
        border: "border-amber-400/60",
        soft: "border-amber-500/35 bg-amber-500/10 text-amber-200",
        bubble: "border-amber-400/35 bg-amber-950/25",
        badge: "bg-amber-500/20 text-amber-200 border-amber-400/40",
        text: "text-amber-200",
        ring: "ring-2 ring-amber-400/60",
      };
    case "violet":
      return {
        border: "border-violet-400/60",
        soft: "border-violet-500/35 bg-violet-500/10 text-violet-200",
        bubble: "border-violet-400/35 bg-violet-950/25",
        badge: "bg-violet-500/20 text-violet-200 border-violet-400/40",
        text: "text-violet-200",
        ring: "ring-2 ring-violet-400/60",
      };
    default:
      return {
        border: "border-rose-400/60",
        soft: "border-rose-500/35 bg-rose-500/10 text-rose-200",
        bubble: "border-rose-400/35 bg-rose-950/25",
        badge: "bg-rose-500/20 text-rose-200 border-rose-400/40",
        text: "text-rose-200",
        ring: "ring-2 ring-rose-400/60",
      };
  }
}

function inferDefaultFoil(mode: DebateMode, topic: string): string {
  const t = topic.toLowerCase();
  if (mode === "briefcase") return "realist";
  if (mode === "stock") return "contrarian";
  if (/\b(war|iran|china|taiwan|ukraine|nato|oil|sanction|election|fed|tariff|russia|israel|korea)\b/.test(t)) {
    return "realist";
  }
  if (/\b(ai|robot|future|space|agi|model|quantum|fusion|biotech|open-weight|software|chip)\b/.test(t)) {
    return "futurist";
  }
  return "contrarian";
}

const QUICK_STEERS = [
  "Push on valuation/numbers",
  "What's the biggest blind spot?",
  "Steelman the other side",
];

function fmtSavedAgo(iso?: string): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const mins = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export const MetisDebateDeck: React.FC<Props> = ({
  controller,
  onBackToChat,
  onStageStateChange,
  externalAvatarStage = false,
  isStage = false,
  prefill = null,
}) => {
  // Setup & library state
  const [setupView, setSetupView] = useState<"new" | "saved">("new");
  const [savedList, setSavedList] = useState<SavedDebateSummary[]>([]);
  const [loadingSaved, setLoadingSaved] = useState(false);
  const [openingSavedId, setOpeningSavedId] = useState<number | null>(null);
  const [deletingSavedId, setDeletingSavedId] = useState<number | null>(null);
  const [launchers, setLaunchers] = useState<DebateLaunchersResponse | null>(null);
  const [loadingLaunchers, setLoadingLaunchers] = useState(false);
  const [mode, setMode] = useState<DebateMode>("stock");
  const [topic, setTopic] = useState("");
  const [selectedSymbol, setSelectedSymbol] = useState<string>("");
  const [selectedTheater, setSelectedTheater] = useState<string>("");
  const [selectedFoilId, setSelectedFoilId] = useState<string>("contrarian");
  const [foilLockedByUser, setFoilLockedByUser] = useState(false);
  const [useWebSearch, setUseWebSearch] = useState(false);

  // Active session state (ephemeral until Save is clicked, auto-updated once saved)
  const [sessionActive, setSessionActive] = useState(false);
  const [savedDebateId, setSavedDebateId] = useState<number | null>(null);
  const [savingDebate, setSavingDebate] = useState(false);
  const [memorySaved, setMemorySaved] = useState(false);
  const [savingMemory, setSavingMemory] = useState(false);
  const [telegramSent, setTelegramSent] = useState(false);
  const [sendingTelegram, setSendingTelegram] = useState(false);
  const [actionNotice, setActionNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [title, setTitle] = useState("");
  const [foil, setFoil] = useState<DebateFoil | null>(null);
  const [metisStance, setMetisStance] = useState("");
  const [opponentStance, setOpponentStance] = useState("");
  const [contextSummary, setContextSummary] = useState("");
  const [sources, setSources] = useState<string[]>([]);
  const [modelUsed, setModelUsed] = useState("");
  const [turns, setTurns] = useState<DebateTurn[]>([]);
  const [verdict, setVerdict] = useState<DebateVerdict | null>(null);

  // Flow, audio & moderator state
  const [isGenerating, setIsGenerating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [steerInput, setSteerInput] = useState("");
  const [muted, setMuted] = useState(false);
  const [queuePlaying, setQueuePlaying] = useState(false);
  const [playingTurnId, setPlayingTurnId] = useState<string | null>(null);
  const [activeSpeaker, setActiveSpeaker] = useState<"metis" | "opponent" | null>(null);
  const [currentPoint, setCurrentPoint] = useState("");

  // Ephemeral in-memory audio cache & cancellation refs
  const audioCacheRef = useRef<Map<string, CachedAudio>>(new Map());
  const inflightSynthRef = useRef<Map<string, Promise<CachedAudio>>>(new Map());
  const playGenRef = useRef(0);
  const mutedRef = useRef(muted);
  mutedRef.current = muted;
  const foilRef = useRef<DebateFoil | null>(foil);
  foilRef.current = foil;
  const scrollEndRef = useRef<HTMLDivElement | null>(null);
  const lastPrefillSeqRef = useRef(0);

  // Apply external 1-click Debate prefill (e.g. from Alpha Stock Detail or Briefcase Theater)
  useEffect(() => {
    if (!prefill || prefill.seq === lastPrefillSeqRef.current) return;
    lastPrefillSeqRef.current = prefill.seq;
    playGenRef.current += 1;
    setQueuePlaying(false);
    setPlayingTurnId(null);
    setActiveSpeaker(null);
    controller.stopTts();
    audioCacheRef.current.clear();
    inflightSynthRef.current.clear();

    setSessionActive(false);
    setSetupView("new");
    setSavedDebateId(null);
    setVerdict(null);
    setTurns([]);
    setErrorMsg(null);
    setActionNotice(null);
    setMode(prefill.mode);
    setSelectedSymbol(prefill.mode === "stock" ? (prefill.symbol || "").toUpperCase() : "");
    setSelectedTheater(prefill.mode === "briefcase" ? prefill.theater || "" : "");

    const defaultTopic =
      prefill.topic?.trim() ||
      (prefill.mode === "stock" && prefill.symbol
        ? `Bull vs. Bear case on ${prefill.symbol.toUpperCase()}`
        : prefill.mode === "briefcase" && prefill.theater
        ? `${prefill.theater.replace(/_/g, " ")}: Outlook & key risks`
        : "");
    setTopic(defaultTopic);

    if (prefill.foil_id) {
      setSelectedFoilId(prefill.foil_id);
      setFoilLockedByUser(true);
    } else {
      setFoilLockedByUser(false);
      setSelectedFoilId(inferDefaultFoil(prefill.mode, defaultTopic));
    }
    onStageStateChange?.(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefill]);

  const refreshSavedList = useCallback(async () => {
    setLoadingSaved(true);
    try {
      const res = await metisApi.listSavedDebates(30);
      setSavedList(res.debates || []);
    } catch {
      // non-fatal
    } finally {
      setLoadingSaved(false);
    }
  }, []);

  // Load 1-click launchers & saved debates list once when opening setup
  useEffect(() => {
    let active = true;
    setLoadingLaunchers(true);
    void metisApi
      .getDebateLaunchers()
      .then((res) => {
        if (!active) return;
        setLaunchers(res);
      })
      .catch(() => {
        // non-fatal; freeform still works
      })
      .finally(() => {
        if (active) setLoadingLaunchers(false);
      });
    void refreshSavedList();
    return () => {
      active = false;
    };
  }, [refreshSavedList]);

  // Auto-match foil unless user explicitly clicked one
  useEffect(() => {
    if (!sessionActive && !foilLockedByUser) {
      setSelectedFoilId(inferDefaultFoil(mode, topic));
    }
  }, [foilLockedByUser, mode, sessionActive, topic]);

  // Auto-scroll transcript as turns arrive
  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, verdict, isGenerating]);

  // Publish live stage state upward to Companion Desk
  useEffect(() => {
    if (!onStageStateChange) return;
    if (!sessionActive || !foil) {
      onStageStateChange(null);
      return;
    }
    const statusLabel = isGenerating
      ? "Preparing…"
      : activeSpeaker === "opponent"
      ? "Speaking"
      : activeSpeaker === "metis"
      ? "Listening to Metis"
      : verdict
      ? "Verdict"
      : "At the Floor";
    onStageStateChange({
      active: true,
      foil,
      topic,
      title,
      metisStance,
      opponentStance,
      activeSpeaker,
      isGenerating,
      currentPoint,
      statusLabel,
    });
  }, [
    activeSpeaker,
    currentPoint,
    foil,
    isGenerating,
    metisStance,
    onStageStateChange,
    opponentStance,
    sessionActive,
    title,
    topic,
    verdict,
  ]);

  // Cleanup audio queue & stage state on unmount
  useEffect(() => {
    return () => {
      playGenRef.current += 1;
      controller.stopTts();
      onStageStateChange?.(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const stopQueue = useCallback(() => {
    playGenRef.current += 1;
    setQueuePlaying(false);
    setPlayingTurnId(null);
    setActiveSpeaker(null);
    controller.stopTts();
  }, [controller]);

  const fetchTurnAudio = useCallback(
    async (turn: DebateTurn, targetFoil: DebateFoil): Promise<CachedAudio> => {
      const cached = audioCacheRef.current.get(turn.id);
      if (cached) return cached;
      const inflight = inflightSynthRef.current.get(turn.id);
      if (inflight) return inflight;

      const req = (async () => {
        const res =
          turn.speaker === "opponent"
            ? await metisApi.synthesizeTts({
                text: turn.text,
                voice: targetFoil.kokoro_voice,
                orpheus_voice: targetFoil.orpheus_voice,
              })
            : await metisApi.synthesizeTts({
                text: turn.text,
              });
        const entry: CachedAudio = { buffer: res.buffer, engine: res.engine };
        audioCacheRef.current.set(turn.id, entry);
        return entry;
      })();

      inflightSynthRef.current.set(turn.id, req);
      try {
        return await req;
      } finally {
        inflightSynthRef.current.delete(turn.id);
      }
    },
    []
  );

  const playTurnSequence = useCallback(
    async (sequence: DebateTurn[], targetFoil: DebateFoil, startIdx = 0) => {
      const spokenTurns = sequence.filter((t) => t.speaker === "metis" || t.speaker === "opponent");
      if (spokenTurns.length === 0 || mutedRef.current) return;

      const myGen = playGenRef.current + 1;
      playGenRef.current = myGen;
      setQueuePlaying(true);
      setErrorMsg(null);

      const step = async (idx: number) => {
        if (playGenRef.current !== myGen || mutedRef.current) {
          if (playGenRef.current === myGen) {
            setQueuePlaying(false);
            setPlayingTurnId(null);
            setActiveSpeaker(null);
          }
          return;
        }
        if (idx >= spokenTurns.length) {
          setQueuePlaying(false);
          setPlayingTurnId(null);
          setActiveSpeaker(null);
          return;
        }

        const turn = spokenTurns[idx];
        const speakerRole: "metis" | "opponent" = turn.speaker === "opponent" ? "opponent" : "metis";

        // Prefetch the very next turn while synthesizing/playing current turn
        const nextTurn = spokenTurns[idx + 1];
        if (nextTurn) {
          void fetchTurnAudio(nextTurn, targetFoil).catch(() => undefined);
        }

        try {
          setPlayingTurnId(turn.id);
          setActiveSpeaker(speakerRole);
          if (speakerRole === "opponent") {
            setCurrentPoint(turn.key_point || turn.text);
          }
          const audio = await fetchTurnAudio(turn, targetFoil);
          if (playGenRef.current !== myGen || mutedRef.current) return;

          await controller.playAudioBlob(audio.buffer, {
            messageId: `debate-${turn.id}`,
            speaker: speakerRole,
            engine: audio.engine,
            onEnded: () => {
              if (playGenRef.current === myGen) {
                void step(idx + 1);
              }
            },
          });
        } catch (exc) {
          if (playGenRef.current === myGen) {
            setErrorMsg(exc instanceof Error ? `Voice error: ${exc.message}` : "Audio synthesis failed.");
            setQueuePlaying(false);
            setPlayingTurnId(null);
            setActiveSpeaker(null);
          }
        }
      };

      await step(Math.max(0, startIdx));
    },
    [controller, fetchTurnAudio]
  );

  const handleReplayTurn = async (turn: DebateTurn) => {
    if (!foil || (turn.speaker !== "metis" && turn.speaker !== "opponent")) return;
    if (playingTurnId === turn.id && queuePlaying) {
      stopQueue();
      return;
    }
    const prevMuted = mutedRef.current;
    if (prevMuted) setMuted(false);
    mutedRef.current = false;
    await playTurnSequence([turn], foil, 0);
  };

  const handleStart = async () => {
    const cleanTopic =
      topic.trim() ||
      (mode === "stock" && selectedSymbol
        ? `Bull vs. Bear case on ${selectedSymbol}`
        : mode === "briefcase" && selectedTheater
        ? `Outlook & risks in ${selectedTheater.replace(/_/g, " ")}`
        : "");
    if (!cleanTopic) {
      setErrorMsg("Enter a topic or pick a Stock / Briefcase launcher first.");
      return;
    }

    stopQueue();
    audioCacheRef.current.clear();
    inflightSynthRef.current.clear();
    setErrorMsg(null);
    setActionNotice(null);
    setSavedDebateId(null);
    setMemorySaved(false);
    setTelegramSent(false);
    setIsGenerating(true);
    setVerdict(null);

    try {
      const res = await metisApi.startDebate({
        mode,
        topic: cleanTopic,
        symbol: mode === "stock" ? selectedSymbol || undefined : undefined,
        theater: mode === "briefcase" ? selectedTheater || undefined : undefined,
        foil_id: selectedFoilId,
        use_web_search: mode === "open" ? useWebSearch : false,
      });
      setTitle(res.title);
      setTopic(res.topic);
      setFoil(res.foil);
      setMetisStance(res.metis_stance);
      setOpponentStance(res.opponent_stance);
      setContextSummary(res.context_summary || "");
      setSources(res.sources || []);
      setModelUsed(res.model_used || "");
      setTurns(res.turns || []);
      setCurrentPoint(res.turns.find((t) => t.speaker === "opponent")?.key_point || res.topic);
      setSessionActive(true);
      setIsGenerating(false);

      if (!mutedRef.current && res.turns?.length) {
        void playTurnSequence(res.turns, res.foil, 0);
      }
    } catch (exc) {
      setIsGenerating(false);
      setErrorMsg(exc instanceof Error ? exc.message : "Could not start debate.");
    }
  };

  const handleContinue = async (userSteerText?: string) => {
    if (!foil || isGenerating) return;
    const steer = (userSteerText ?? "").trim();
    stopQueue();
    setErrorMsg(null);
    setIsGenerating(true);

    const historySnapshot = steer
      ? [
          ...turns,
          {
            id: `u-${Date.now()}`,
            turn_index: turns.length,
            speaker: "user" as const,
            speaker_name: "David",
            text: steer,
          },
        ]
      : turns;

    if (steer) {
      setTurns(historySnapshot);
      setSteerInput("");
    }

    try {
      const res = await metisApi.continueDebate({
        topic,
        mode,
        foil_id: foil.id,
        metis_stance: metisStance,
        opponent_stance: opponentStance,
        context_summary: contextSummary,
        history: historySnapshot,
        user_steer: steer,
      });
      const added = res.turns || [];
      const nextTurns = [...historySnapshot, ...added];
      setTurns(nextTurns);
      if (res.model_used) setModelUsed(res.model_used);
      const lastOpp = [...added].reverse().find((t) => t.speaker === "opponent");
      if (lastOpp?.key_point) setCurrentPoint(lastOpp.key_point);
      setIsGenerating(false);

      if (savedDebateId !== null) {
        void metisApi
          .saveDebate({
            debate_id: savedDebateId,
            title: title || topic,
            mode,
            topic,
            symbol: mode === "stock" ? selectedSymbol : "",
            theater: mode === "briefcase" ? selectedTheater : "",
            foil_id: foil.id,
            metis_stance: metisStance,
            opponent_stance: opponentStance,
            turns: nextTurns,
            verdict,
            context_summary: contextSummary,
            sources,
            model_used: res.model_used || modelUsed,
          })
          .then(() => void refreshSavedList())
          .catch(() => undefined);
      }

      if (!mutedRef.current && added.length) {
        void playTurnSequence(added, foil, 0);
      }
    } catch (exc) {
      setIsGenerating(false);
      setErrorMsg(exc instanceof Error ? exc.message : "Could not continue debate.");
    }
  };

  const handleVerdict = async () => {
    if (!foil || isGenerating) return;
    stopQueue();
    setErrorMsg(null);
    setIsGenerating(true);

    try {
      const res = await metisApi.verdictDebate({
        topic,
        mode,
        foil_id: foil.id,
        metis_stance: metisStance,
        opponent_stance: opponentStance,
        context_summary: contextSummary,
        history: turns,
      });
      const added = res.turns || [];
      const nextTurns = [...turns, ...added];
      setTurns(nextTurns);
      setVerdict(res.verdict);
      if (res.model_used) setModelUsed(res.model_used);
      const lastOpp = [...added].reverse().find((t) => t.speaker === "opponent");
      if (lastOpp?.key_point) setCurrentPoint(lastOpp.key_point);
      setIsGenerating(false);

      if (savedDebateId !== null) {
        void metisApi
          .saveDebate({
            debate_id: savedDebateId,
            title: title || topic,
            mode,
            topic,
            symbol: mode === "stock" ? selectedSymbol : "",
            theater: mode === "briefcase" ? selectedTheater : "",
            foil_id: foil.id,
            metis_stance: metisStance,
            opponent_stance: opponentStance,
            turns: nextTurns,
            verdict: res.verdict,
            context_summary: contextSummary,
            sources,
            model_used: res.model_used || modelUsed,
          })
          .then(() => void refreshSavedList())
          .catch(() => undefined);
      }

      if (!mutedRef.current && added.length) {
        void playTurnSequence(added, foil, 0);
      }
    } catch (exc) {
      setIsGenerating(false);
      setErrorMsg(exc instanceof Error ? exc.message : "Could not generate verdict.");
    }
  };

  const handleSaveDebate = async () => {
    if (!foil || savingDebate || turns.length === 0) return;
    setSavingDebate(true);
    setActionNotice(null);
    try {
      const res = await metisApi.saveDebate({
        debate_id: savedDebateId,
        title: title || topic,
        mode,
        topic,
        symbol: mode === "stock" ? selectedSymbol : "",
        theater: mode === "briefcase" ? selectedTheater : "",
        foil_id: foil.id,
        metis_stance: metisStance,
        opponent_stance: opponentStance,
        turns,
        verdict,
        context_summary: contextSummary,
        sources,
        model_used: modelUsed,
      });
      setSavedDebateId(res.debate.id);
      setActionNotice({ ok: true, text: savedDebateId ? "Saved debate updated." : "Saved to Debate library." });
      void refreshSavedList();
    } catch (exc) {
      setActionNotice({ ok: false, text: exc instanceof Error ? exc.message : "Could not save debate." });
    } finally {
      setSavingDebate(false);
    }
  };

  const handleOpenSaved = async (summary: SavedDebateSummary) => {
    if (openingSavedId !== null) return;
    stopQueue();
    audioCacheRef.current.clear();
    inflightSynthRef.current.clear();
    setOpeningSavedId(summary.id);
    setErrorMsg(null);
    setActionNotice(null);
    try {
      const full = await metisApi.getSavedDebate(summary.id);
      setSavedDebateId(full.id);
      setMode(full.mode);
      setTitle(full.title);
      setTopic(full.topic);
      setSelectedSymbol(full.symbol || "");
      setSelectedTheater(full.theater || "");
      setFoil(full.foil);
      setSelectedFoilId(full.foil.id);
      setMetisStance(full.metis_stance);
      setOpponentStance(full.opponent_stance);
      setTurns(full.turns || []);
      setVerdict(full.verdict || null);
      setContextSummary(full.context_summary || "");
      setSources(full.sources || []);
      setModelUsed(full.model_used || "");
      setMemorySaved(Boolean(full.memory_saved));
      setTelegramSent(Boolean(full.telegram_sent));
      const lastOpp = [...(full.turns || [])].reverse().find((t) => t.speaker === "opponent");
      setCurrentPoint(lastOpp?.key_point || full.topic);
      setSessionActive(true);
    } catch (exc) {
      setErrorMsg(exc instanceof Error ? exc.message : "Could not open saved debate.");
    } finally {
      setOpeningSavedId(null);
    }
  };

  const handleDeleteSaved = async (id: number, e: React.MouseEvent) => {
    e.stopPropagation();
    setDeletingSavedId(id);
    try {
      await metisApi.deleteSavedDebate(id);
      setSavedList((prev) => prev.filter((item) => item.id !== id));
      if (savedDebateId === id) setSavedDebateId(null);
    } catch {
      // ignore
    } finally {
      setDeletingSavedId(null);
    }
  };

  const handleSaveVerdictMemory = async () => {
    if (!verdict || !foil || savingMemory) return;
    setSavingMemory(true);
    setActionNotice(null);
    try {
      await metisApi.saveDebateVerdictToMemory({
        debate_id: savedDebateId,
        title: title || topic,
        topic,
        mode,
        foil_name: foil.name,
        verdict,
      });
      setMemorySaved(true);
      setActionNotice({ ok: true, text: "Saved verdict to Metis Memory." });
      void controller.refreshState();
      if (savedDebateId !== null) void refreshSavedList();
    } catch (exc) {
      setActionNotice({ ok: false, text: exc instanceof Error ? exc.message : "Failed to save memory." });
    } finally {
      setSavingMemory(false);
    }
  };

  const handleSendVerdictTelegram = async () => {
    if (!verdict || !foil || sendingTelegram) return;
    setSendingTelegram(true);
    setActionNotice(null);
    try {
      await metisApi.sendDebateVerdictToTelegram({
        debate_id: savedDebateId,
        title: title || topic,
        topic,
        foil_name: foil.name,
        metis_stance: metisStance,
        opponent_stance: opponentStance,
        verdict,
      });
      setTelegramSent(true);
      setActionNotice({ ok: true, text: "Sent verdict digest to Telegram." });
      if (savedDebateId !== null) void refreshSavedList();
    } catch (exc) {
      setActionNotice({ ok: false, text: exc instanceof Error ? exc.message : "Could not send to Telegram." });
    } finally {
      setSendingTelegram(false);
    }
  };

  const handleReset = () => {
    stopQueue();
    audioCacheRef.current.clear();
    inflightSynthRef.current.clear();
    setSessionActive(false);
    setSavedDebateId(null);
    setMemorySaved(false);
    setTelegramSent(false);
    setActionNotice(null);
    setTitle("");
    setFoil(null);
    setTurns([]);
    setVerdict(null);
    setSources([]);
    setContextSummary("");
    setCurrentPoint("");
    setErrorMsg(null);
    onStageStateChange?.(null);
    void refreshSavedList();
  };

  const togglePlayPause = () => {
    if (queuePlaying) {
      stopQueue();
    } else if (foil && turns.length > 0) {
      const spoken = turns.filter((t) => t.speaker === "metis" || t.speaker === "opponent");
      const lastIdx = playingTurnId ? spoken.findIndex((t) => t.id === playingTurnId) : -1;
      void playTurnSequence(turns, foil, lastIdx >= 0 ? lastIdx : Math.max(0, spoken.length - 2));
    }
  };

  const foilList = launchers?.foils ?? [
    {
      id: "contrarian",
      name: "The Contrarian",
      subtitle: "Sharp Skeptic · Bear Case",
      accent: "rose",
      kokoro_voice: "bm_george",
      orpheus_voice: "dan",
      avatar_url: "/metis/debate-contrarian.png?v=2",
      default_stance: "Skeptical Bear Case",
    },
    {
      id: "realist",
      name: "The Realist",
      subtitle: "Macro & Geopolitics Pragmatist",
      accent: "amber",
      kokoro_voice: "am_fenrir",
      orpheus_voice: "leo",
      avatar_url: "/metis/debate-realist.png?v=2",
      default_stance: "Hard-Nosed Realist Case",
    },
    {
      id: "futurist",
      name: "The Futurist",
      subtitle: "Bold Optimist · Long Horizon",
      accent: "violet",
      kokoro_voice: "am_puck",
      orpheus_voice: "zac",
      avatar_url: "/metis/debate-futurist.png?v=2",
      default_stance: "Bold Long-Horizon Case",
    },
  ];

  // SETUP SCREEN
  if (!sessionActive) {
    return (
      <div className="flex-1 min-h-0 flex flex-col gap-3 overflow-y-auto pr-0.5">
        <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-slate-800/80 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={onBackToChat}
              className="p-1.5 rounded-lg border border-slate-700/70 bg-slate-900/70 text-slate-300 hover:text-white transition"
              title="Back to Chat"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
            </button>
            <div className="min-w-0">
              <div className={`font-black text-amber-200 flex items-center gap-1.5 ${isStage ? "text-base" : "text-sm"}`}>
                <Scale className="w-4 h-4 text-amber-400 shrink-0" />
                Two-Voice Debate Desk
              </div>
              <div className="text-[11px] text-slate-400 truncate">
                4-turn opening clash, then you steer by typing from the moderator floor.
              </div>
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <div className="inline-flex items-center rounded-lg border border-slate-700/80 bg-[#060a14] p-0.5 text-[11px] font-bold">
              <button
                type="button"
                onClick={() => setSetupView("new")}
                className={`px-2 py-1 rounded-md transition ${
                  setupView === "new" ? "bg-amber-500/20 text-amber-200" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                New
              </button>
              <button
                type="button"
                onClick={() => {
                  setSetupView("saved");
                  void refreshSavedList();
                }}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition ${
                  setupView === "saved" ? "bg-amber-500/20 text-amber-200" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Saved
                {savedList.length > 0 && (
                  <span className="rounded-full bg-slate-800 px-1.5 text-[10px] tabular-nums text-slate-200">
                    {savedList.length}
                  </span>
                )}
              </button>
            </div>
            {muted && (
              <button
                type="button"
                onClick={() => setMuted(false)}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-700/70 text-[11px] text-slate-300"
              >
                <VolumeX className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        {setupView === "saved" ? (
          <div className="flex-1 min-h-0 flex flex-col gap-2 overflow-y-auto pr-0.5">
            {loadingSaved && savedList.length === 0 ? (
              <div className="flex items-center justify-center gap-2 py-10 text-xs text-slate-400">
                <Loader2 className="w-4 h-4 animate-spin text-amber-400" />
                Loading saved debates…
              </div>
            ) : savedList.length === 0 ? (
              <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
                <Bookmark className="w-7 h-7 text-slate-600" />
                <div className="text-sm font-bold text-slate-300">No saved debates yet</div>
                <p className="text-xs text-slate-500 max-w-[260px]">
                  Click <span className="text-amber-300 font-semibold">Save</span> during any debate to archive its transcript, stances, and verdict here.
                </p>
              </div>
            ) : (
              savedList.map((item) => {
                const acc = foilAccent(item.foil?.accent);
                return (
                  <div
                    key={item.id}
                    onClick={() => void handleOpenSaved(item)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") void handleOpenSaved(item);
                    }}
                    className={`flex items-center justify-between gap-2.5 rounded-xl border border-slate-800 bg-[#081020]/75 hover:border-amber-400/45 p-2.5 text-left transition cursor-pointer ${
                      openingSavedId === item.id ? "opacity-60" : ""
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0 flex-1">
                      <img
                        src={item.foil?.avatar_url || `/metis/debate-${item.foil_id}.png?v=2`}
                        alt={item.foil?.name || item.foil_id}
                        className={`w-10 h-10 rounded-full object-cover border shrink-0 bg-[#060a14] ${acc.border}`}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="text-xs font-bold text-slate-100 truncate">{item.title}</span>
                          {item.has_verdict && (
                            <span className="shrink-0 rounded border border-amber-400/40 bg-amber-500/15 px-1.5 text-[9px] font-bold uppercase text-amber-200">
                              Verdict
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-slate-400 mt-0.5">
                          <span className={acc.text}>{item.foil?.name || item.foil_id}</span>
                          <span>{item.turn_count} turns</span>
                          <span className="uppercase">{item.mode}</span>
                          <span>{fmtSavedAgo(item.updated_at)}</span>
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={deletingSavedId === item.id}
                      onClick={(e) => void handleDeleteSaved(item.id, e)}
                      title="Delete saved debate"
                      className="p-1.5 rounded-lg text-slate-500 hover:text-rose-300 hover:bg-rose-500/15 transition shrink-0"
                    >
                      {deletingSavedId === item.id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="w-3.5 h-3.5" />
                      )}
                    </button>
                  </div>
                );
              })
            )}
            {errorMsg && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
                {errorMsg}
              </div>
            )}
          </div>
        ) : (
          <>

        {/* Mode Selector */}
        <div className="grid grid-cols-3 gap-1.5 shrink-0">
          {(
            [
              { id: "stock" as const, label: "Stock Bull/Bear", icon: TrendingUp },
              { id: "briefcase" as const, label: "Flashpoint", icon: ShieldAlert },
              { id: "open" as const, label: "Open Topic", icon: Globe },
            ]
          ).map((item) => {
            const Icon = item.icon;
            const active = mode === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setMode(item.id);
                  setErrorMsg(null);
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-xl border px-2 py-2 text-xs font-bold transition ${
                  active
                    ? "border-amber-400/60 bg-amber-500/20 text-amber-100"
                    : "border-slate-800 bg-[#081020]/70 text-slate-400 hover:text-slate-100 hover:border-slate-600"
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </div>

        {/* 1-Click Suite Launchers */}
        {mode === "stock" && (
          <div className="space-y-1.5 shrink-0">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span className="font-semibold uppercase tracking-wider">Quick Tickers</span>
              {loadingLaunchers ? (
                <Loader2 className="w-3 h-3 animate-spin" />
              ) : (
                <span>{launchers?.alpha_unlocked ? "Alpha unlocked · holdings included" : "Public watchlist (Alpha locked)"}</span>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(launchers?.stocks || []).map((st) => {
                const active = selectedSymbol === st.symbol;
                const chg = st.change_pct;
                return (
                  <button
                    key={st.symbol}
                    type="button"
                    onClick={() => {
                      setSelectedSymbol(st.symbol);
                      setTopic(`Bull vs. Bear case on ${st.symbol} (${st.name})`);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                      active
                        ? "border-emerald-400/70 bg-emerald-500/20 text-emerald-100"
                        : "border-slate-700/80 bg-slate-900/60 text-slate-200 hover:border-slate-500"
                    }`}
                  >
                    <span>{st.symbol}</span>
                    {st.is_holding && <span className="w-1.5 h-1.5 rounded-full bg-amber-400" title="Held" />}
                    {chg != null && (
                      <span className={`text-[10px] tabular-nums ${chg >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                        {chg >= 0 ? "+" : ""}
                        {chg.toFixed(1)}%
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {mode === "briefcase" && (
          <div className="space-y-1.5 shrink-0">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span className="font-semibold uppercase tracking-wider">Active Theaters</span>
              {loadingLaunchers && <Loader2 className="w-3 h-3 animate-spin" />}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(launchers?.theaters || []).map((th) => {
                const active = selectedTheater === th.theater;
                return (
                  <button
                    key={th.theater}
                    type="button"
                    onClick={() => {
                      setSelectedTheater(th.theater);
                      setTopic(`${th.name}: ${th.headline || "What happens next over the next 90 days?"}`);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                      active
                        ? "border-amber-400/70 bg-amber-500/20 text-amber-100"
                        : "border-slate-700/80 bg-slate-900/60 text-slate-200 hover:border-slate-500"
                    }`}
                  >
                    <span className="truncate max-w-[180px]">{th.name}</span>
                    {th.threat_level && (
                      <span className="text-[10px] uppercase text-rose-300">{th.threat_level}</span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Topic Input */}
        <div className="space-y-1.5 shrink-0">
          <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Debate Prompt
          </label>
          <input
            type="text"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !isGenerating) void handleStart();
            }}
            placeholder={
              mode === "stock"
                ? "e.g. Bull vs. Bear case on NVDA at current valuation"
                : mode === "briefcase"
                ? "e.g. Will escalation in the Middle East disrupt energy shipping?"
                : "e.g. Will local open-weight models replace cloud APIs for solo builders?"
            }
            className="w-full rounded-xl border border-slate-700/80 bg-[#060a14]/90 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
          />
          {mode === "open" && (
            <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer pt-0.5">
              <input
                type="checkbox"
                checked={useWebSearch}
                onChange={(e) => setUseWebSearch(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-amber-400 focus:ring-0"
              />
              Ground with public SearXNG web search
            </label>
          )}
        </div>

        {/* Foil Roster */}
        <div className="space-y-1.5 shrink-0">
          <div className="flex items-center justify-between text-[11px] text-slate-400">
            <span className="font-semibold uppercase tracking-wider">Choose Opponent</span>
            <span className="text-[10px]">{foilLockedByUser ? "Manual pick" : "Auto-matched to topic"}</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {foilList.map((item) => {
              const active = selectedFoilId === item.id;
              const acc = foilAccent(item.accent);
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setSelectedFoilId(item.id);
                    setFoilLockedByUser(true);
                  }}
                  className={`flex items-center gap-2.5 rounded-xl border p-2 text-left transition ${
                    active
                      ? `${acc.border} bg-[#0b1326] shadow-lg`
                      : "border-slate-800 bg-[#060a14]/70 hover:border-slate-600"
                  }`}
                >
                  <div className={`w-11 h-11 rounded-full overflow-hidden border shrink-0 bg-[#060a14] ${active ? acc.border : "border-slate-700"}`}>
                    <img src={item.avatar_url} alt={item.name} className="w-full h-full object-cover" />
                  </div>
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-slate-100 truncate">{item.name}</div>
                    <div className="text-[10px] text-slate-400 leading-tight">{item.subtitle}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {errorMsg && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
            {errorMsg}
          </div>
        )}

        <div className="pt-1 mt-auto shrink-0">
          <button
            type="button"
            disabled={isGenerating}
            onClick={() => void handleStart()}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-60 px-4 py-2.5 text-sm font-black text-slate-950 shadow-lg transition"
          >
            {isGenerating ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Scripting Opening Clash…
              </>
            ) : (
              <>
                <Flame className="w-4 h-4" />
                Start Debate
              </>
            )}
          </button>
        </div>
          </>
        )}
      </div>
    );
  }

  const acc = foilAccent(foil?.accent);

  // ACTIVE DEBATE SCREEN
  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      {/* Top Matchup Header */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 min-w-0">
            <Scale className="w-3.5 h-3.5 text-amber-400 shrink-0" />
            <span className="font-black text-sm text-slate-50 truncate">{title || topic}</span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 pt-1">
            <span className="rounded-full border border-cyan-400/40 bg-cyan-500/15 px-2 py-0.5 text-[10px] font-bold text-cyan-200">
              Metis · {metisStance}
            </span>
            <span className="text-[10px] text-slate-500 font-bold">vs</span>
            <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${acc.badge}`}>
              {foil?.name} · {opponentStance}
            </span>
            {modelUsed && (
              <span className="text-[10px] text-slate-500 truncate max-w-[140px]">{modelUsed}</span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            disabled={savingDebate}
            onClick={() => void handleSaveDebate()}
            className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-bold transition ${
              savedDebateId !== null
                ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25"
                : "border-amber-400/50 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20"
            }`}
            title={savedDebateId !== null ? "Update saved debate (auto-updates after each round)" : "Save debate transcript & verdict"}
          >
            {savingDebate ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : savedDebateId !== null ? (
              <Check className="w-3.5 h-3.5" />
            ) : (
              <Bookmark className="w-3.5 h-3.5" />
            )}
            {savedDebateId !== null ? "Saved" : "Save"}
          </button>
          <button
            type="button"
            onClick={togglePlayPause}
            className="inline-flex items-center gap-1 rounded-lg border border-amber-400/50 bg-amber-500/15 hover:bg-amber-500/25 px-2 py-1 text-[11px] font-bold text-amber-200 transition"
            title={queuePlaying ? "Pause audio" : "Play/resume audio"}
          >
            {queuePlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            {queuePlaying ? "Pause" : "Play"}
          </button>
          <button
            type="button"
            onClick={() => {
              const next = !muted;
              setMuted(next);
              if (next) stopQueue();
            }}
            className="p-1.5 rounded-lg border border-slate-700/80 bg-slate-900/70 text-slate-300 hover:text-white transition"
            title={muted ? "Unmute debate audio" : "Mute debate audio"}
          >
            {muted ? <VolumeX className="w-3.5 h-3.5 text-rose-300" /> : <Volume2 className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-900/70 hover:text-white px-2 py-1 text-[11px] font-semibold text-slate-300 transition"
            title="New debate"
          >
            <RotateCcw className="w-3 h-3" /> New
          </button>
        </div>
      </div>

      {/* Compact Dual-Portrait Mini-Bar when outside Companion Desk */}
      {!externalAvatarStage && foil && (
        <div className="shrink-0 grid grid-cols-2 gap-2 rounded-xl border border-slate-800/90 bg-[#060a14]/70 p-1.5">
          <div
            className={`flex items-center gap-2 rounded-lg px-2 py-1 transition ${
              activeSpeaker === "metis" ? "bg-cyan-500/15 ring-1 ring-cyan-400/50" : "opacity-65"
            }`}
          >
            <img
              src="/metis/metis-idle.png?v=3"
              alt="Metis"
              className="w-8 h-8 rounded-full object-cover border border-cyan-400/50"
            />
            <div className="min-w-0">
              <div className="text-[11px] font-bold text-cyan-200 leading-none">Metis</div>
              <div className="text-[10px] text-slate-400 truncate mt-0.5">{activeSpeaker === "metis" ? "Speaking…" : metisStance}</div>
            </div>
          </div>
          <div
            className={`flex items-center justify-end gap-2 rounded-lg px-2 py-1 text-right transition ${
              activeSpeaker === "opponent" ? `${acc.soft} ${acc.ring}` : "opacity-65"
            }`}
          >
            <div className="min-w-0">
              <div className={`text-[11px] font-bold leading-none ${acc.text}`}>{foil.name}</div>
              <div className="text-[10px] text-slate-400 truncate mt-0.5">
                {activeSpeaker === "opponent" ? "Speaking…" : opponentStance}
              </div>
            </div>
            <img
              src={foil.avatar_url}
              alt={foil.name}
              className={`w-8 h-8 rounded-full object-cover border ${acc.border}`}
            />
          </div>
        </div>
      )}

      {/* Sources strip */}
      {sources.length > 0 && (
        <div className="shrink-0 flex flex-wrap gap-1">
          {sources.map((src) => (
            <span
              key={src}
              className="rounded border border-slate-700/70 bg-slate-900/60 px-1.5 py-0.5 text-[10px] text-slate-400"
            >
              {src}
            </span>
          ))}
        </div>
      )}

      {/* Transcript Feed */}
      <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
        {turns.map((turn) => {
          if (turn.speaker === "user") {
            return (
              <div key={turn.id} className="flex justify-center py-0.5">
                <div className="rounded-full border border-amber-400/40 bg-amber-500/15 px-3 py-1 text-xs text-amber-100 max-w-[92%]">
                  <span className="font-bold text-amber-300 mr-1">You steered:</span>
                  {turn.text}
                </div>
              </div>
            );
          }

          const isMetis = turn.speaker === "metis";
          const isPlayingThis = playingTurnId === turn.id && queuePlaying;
          return (
            <div key={turn.id} className={`flex ${isMetis ? "justify-start" : "justify-end"}`}>
              <button
                type="button"
                onClick={() => void handleReplayTurn(turn)}
                title="Click to replay this turn"
                className={`text-left max-w-[88%] rounded-2xl border px-3 py-2 transition hover:brightness-110 ${
                  isMetis
                    ? `border-cyan-400/35 bg-cyan-950/25 ${isPlayingThis ? "ring-2 ring-cyan-400/70" : ""}`
                    : `${acc.bubble} ${isPlayingThis ? acc.ring : ""}`
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className={`text-[10px] font-black uppercase tracking-wider ${isMetis ? "text-cyan-300" : acc.text}`}>
                    {isMetis ? "Metis" : foil?.name || turn.speaker_name}
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10px] text-slate-400">
                    {isPlayingThis ? <Volume2 className="w-3 h-3 text-amber-300 animate-pulse" /> : <Play className="w-2.5 h-2.5" />}
                  </span>
                </div>
                <p className="text-[13px] leading-relaxed text-slate-100">{turn.text}</p>
                {turn.key_point && (
                  <div className="mt-1.5 text-[10px] font-semibold text-slate-400 border-t border-white/5 pt-1">
                    {turn.key_point}
                  </div>
                )}
              </button>
            </div>
          );
        })}

        {isGenerating && (
          <div className="flex justify-center py-2">
            <span className="inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-900/80 px-3 py-1 text-xs text-slate-300">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" />
              Debaters preparing their next exchange…
            </span>
          </div>
        )}

        {verdict && (
          <div className="rounded-2xl border border-amber-400/50 bg-gradient-to-br from-amber-950/35 via-[#09101d] to-cyan-950/25 p-3 space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-black text-amber-300 uppercase tracking-wider">
              <Gavel className="w-4 h-4" />
              Closing Verdict
            </div>
            <div className="text-sm font-bold text-slate-50 leading-snug">{verdict.headline}</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 p-2">
                <div className="text-[10px] font-bold text-cyan-300 uppercase mb-0.5">Metis&apos;s Strongest Case</div>
                <div className="text-slate-200 leading-snug">{verdict.metis_takeaway}</div>
              </div>
              <div className={`rounded-xl border p-2 ${acc.bubble}`}>
                <div className={`text-[10px] font-bold uppercase mb-0.5 ${acc.text}`}>{foil?.name}&apos;s Strongest Case</div>
                <div className="text-slate-200 leading-snug">{verdict.opponent_takeaway}</div>
              </div>
            </div>
            <div className="rounded-lg border border-amber-400/30 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-100">
              <span className="font-bold text-amber-300 mr-1">Watchpoint:</span>
              {verdict.key_watchpoint}
            </div>
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <button
                type="button"
                disabled={savingMemory}
                onClick={() => void handleSaveVerdictMemory()}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-bold transition ${
                  memorySaved
                    ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-200"
                    : "border-cyan-400/45 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200"
                }`}
              >
                {savingMemory ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : memorySaved ? (
                  <Check className="w-3 h-3" />
                ) : (
                  <BookmarkPlus className="w-3 h-3" />
                )}
                {memorySaved ? "Saved to Memory" : "Save to Memory"}
              </button>
              <button
                type="button"
                disabled={sendingTelegram}
                onClick={() => void handleSendVerdictTelegram()}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-bold transition ${
                  telegramSent
                    ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-200"
                    : "border-amber-400/45 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200"
                }`}
              >
                {sendingTelegram ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : telegramSent ? (
                  <Check className="w-3 h-3" />
                ) : (
                  <Send className="w-3 h-3" />
                )}
                {telegramSent ? "Sent to Telegram" : "Send to Telegram"}
              </button>
            </div>
          </div>
        )}

        <div ref={scrollEndRef} />
      </div>

      {actionNotice && (
        <div
          className={`shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] ${
            actionNotice.ok
              ? "border-emerald-500/40 bg-emerald-950/30 text-emerald-200"
              : "border-rose-500/40 bg-rose-950/30 text-rose-200"
          }`}
        >
          {actionNotice.text}
        </div>
      )}

      {errorMsg && (
        <div className="shrink-0 rounded-lg border border-rose-500/40 bg-rose-950/30 px-2.5 py-1.5 text-[11px] text-rose-200">
          {errorMsg}
        </div>
      )}

      {/* Typing-First Moderator Floor Bar */}
      <div className="shrink-0 space-y-1.5 pt-1.5 border-t border-slate-800/80">
        {!verdict && (
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="flex flex-wrap items-center gap-1">
              <button
                type="button"
                disabled={isGenerating}
                onClick={() => void handleContinue("")}
                className="inline-flex items-center gap-1 rounded-lg border border-amber-400/50 bg-amber-500/15 hover:bg-amber-500/25 disabled:opacity-50 px-2.5 py-1 text-[11px] font-bold text-amber-200 transition"
              >
                <Flame className="w-3 h-3" /> Keep Sparring (+2)
              </button>
              <button
                type="button"
                disabled={isGenerating}
                onClick={() => void handleVerdict()}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-600/80 bg-slate-800/80 hover:border-cyan-400/50 hover:text-cyan-100 disabled:opacity-50 px-2.5 py-1 text-[11px] font-bold text-slate-200 transition"
              >
                <Gavel className="w-3 h-3" /> Closing Verdict
              </button>
            </div>
            <div className="flex flex-wrap gap-1">
              {QUICK_STEERS.map((q) => (
                <button
                  key={q}
                  type="button"
                  disabled={isGenerating}
                  onClick={() => void handleContinue(q)}
                  className="rounded-full border border-slate-700/80 bg-slate-900/70 hover:border-amber-400/40 hover:text-amber-200 px-2 py-0.5 text-[10px] text-slate-400 transition"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (steerInput.trim() && !isGenerating) {
              void handleContinue(steerInput);
            }
          }}
          className="flex items-center gap-1.5"
        >
          <input
            type="text"
            value={steerInput}
            onChange={(e) => setSteerInput(e.target.value)}
            placeholder={
              verdict
                ? "Type a follow-up angle to reopen the floor…"
                : "Type a moderator steer or question (Enter to jump in)…"
            }
            className="flex-1 min-w-0 rounded-xl border border-slate-700/80 bg-[#060a14]/90 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
          />
          <button
            type="submit"
            disabled={isGenerating || !steerInput.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-45 px-3 py-2 text-xs font-black text-slate-950 shrink-0 transition"
            title="Send moderator steer"
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </form>
      </div>
    </div>
  );
};
