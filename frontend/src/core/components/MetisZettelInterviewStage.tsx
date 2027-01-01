import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Brain,
  Check,
  GitBranch,
  Link2,
  Loader2,
  Plus,
  Send,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { metisApi } from "../metis/api";
import type { MetisController } from "../metis/useMetisController";
import type {
  ZettelInterviewDeck,
  ZettelInterviewDraft,
  ZettelInterviewSession,
} from "../metis/types";

interface Props {
  controller: MetisController;
  initialTopic?: string;
  initialDeck?: string;
  initialBridgeIds?: number[];
  onClose: () => void;
  onCommitted?: (savedCount: number, linksCreated: number) => void;
}

const DECK_ACCENTS: Record<string, { border: string; bg: string; text: string; pill: string }> = {
  amber: {
    border: "border-[#d4a853]/45 hover:border-[#d4a853]/80",
    bg: "bg-[#d4a853]/10",
    text: "text-[#d4a853]",
    pill: "border-[#d4a853]/35 bg-[#d4a853]/15 text-[#f3dca6]",
  },
  cyan: {
    border: "border-[#38bdf8]/45 hover:border-[#38bdf8]/80",
    bg: "bg-[#38bdf8]/10",
    text: "text-[#38bdf8]",
    pill: "border-[#38bdf8]/35 bg-[#38bdf8]/15 text-cyan-200",
  },
  emerald: {
    border: "border-emerald-500/45 hover:border-emerald-400/80",
    bg: "bg-emerald-500/10",
    text: "text-emerald-300",
    pill: "border-emerald-500/35 bg-emerald-500/15 text-emerald-200",
  },
  violet: {
    border: "border-violet-500/45 hover:border-violet-400/80",
    bg: "bg-violet-500/10",
    text: "text-violet-300",
    pill: "border-violet-500/35 bg-violet-500/15 text-violet-200",
  },
};

const REL_STYLE: Record<string, string> = {
  supports: "border-emerald-500/40 bg-emerald-500/15 text-emerald-200",
  tensions_with: "border-rose-500/40 bg-rose-500/15 text-rose-200",
  applies_to: "border-cyan-500/40 bg-cyan-500/15 text-cyan-200",
  analogy_to: "border-violet-500/40 bg-violet-500/15 text-violet-200",
  evolved_from: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  semantic: "border-slate-600/50 bg-slate-800/70 text-slate-300",
};

const CATEGORIES = [
  "investing_rule",
  "analysis_rule",
  "retirement",
  "project",
  "note",
  "gaming",
  "preference",
];

export const MetisZettelInterviewStage: React.FC<Props> = ({
  controller,
  initialTopic = "",
  initialDeck = "",
  initialBridgeIds,
  onClose,
  onCommitted,
}) => {
  const [decks, setDecks] = useState<ZettelInterviewDeck[]>([]);
  const [loadingDecks, setLoadingDecks] = useState(true);
  const [selectedDeck, setSelectedDeck] = useState<string>(initialDeck || (initialBridgeIds?.length ? "bridge" : "holdings"));
  const [customTopic, setCustomTopic] = useState(initialTopic);
  const [bridgeIds, setBridgeIds] = useState<number[] | undefined>(initialBridgeIds);

  const [session, setSession] = useState<ZettelInterviewSession | null>(null);
  const [drafts, setDrafts] = useState<ZettelInterviewDraft[]>([]);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savedSummary, setSavedSummary] = useState<{ count: number; links: number } | null>(null);

  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [isSpeakingLocal, setIsSpeakingLocal] = useState(false);
  const [blink, setBlink] = useState(false);

  const answerRef = useRef<HTMLTextAreaElement | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);
  const spokenKeysRef = useRef<Set<string>>(new Set());
  const autoStartedRef = useRef(false);

  // Subtle ambient blink for Metis portrait
  useEffect(() => {
    const id = window.setInterval(() => {
      setBlink(true);
      window.setTimeout(() => setBlink(false), 160);
    }, 5200);
    return () => window.clearInterval(id);
  }, []);

  // Load decks on mount
  useEffect(() => {
    let alive = true;
    setLoadingDecks(true);
    void metisApi
      .getZettelInterviewDecks()
      .then((res) => {
        if (!alive) return;
        setDecks(res.decks || []);
      })
      .catch((err) => {
        if (!alive) return;
        setError(err instanceof Error ? err.message : "Could not load interview decks.");
      })
      .finally(() => {
        if (alive) setLoadingDecks(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const speakQuestion = useCallback(
    async (text: string, key: string) => {
      if (!voiceEnabled || !text.trim() || spokenKeysRef.current.has(key)) return;
      spokenKeysRef.current.add(key);
      setIsSpeakingLocal(true);
      try {
        await controller.speakText(text, { messageId: `zettel-${key}` });
      } catch {
        // Non-blocking TTS
      } finally {
        setIsSpeakingLocal(false);
      }
    },
    [controller, voiceEnabled]
  );

  const handleStopVoice = useCallback(() => {
    try {
      controller.stopTts();
    } catch {
      // ignore
    }
    setIsSpeakingLocal(false);
  }, [controller]);

  const handleStart = useCallback(
    async (deckId: string, topic: string, bIds?: number[]) => {
      setBusy("starting");
      setError(null);
      setSavedSummary(null);
      spokenKeysRef.current.clear();
      try {
        const res = await metisApi.startZettelInterview({
          deck: deckId,
          topic: topic.trim(),
          bridge_ids: bIds,
        });
        const iv = res.interview;
        setSession(iv);
        setDrafts(iv.drafts || []);
        setAnswer("");
        const lastMetis = [...iv.turns].reverse().find((t) => t.role === "metis");
        if (lastMetis) {
          void speakQuestion(lastMetis.text, `${iv.id}-r${lastMetis.round}`);
        }
        window.setTimeout(() => answerRef.current?.focus(), 80);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to start interview.");
      } finally {
        setBusy(null);
      }
    },
    [speakQuestion]
  );

  // Auto-start when opened directly from a Bridge node or /seed <topic>
  useEffect(() => {
    if (autoStartedRef.current || loadingDecks) return;
    if (initialBridgeIds && initialBridgeIds.length >= 2) {
      autoStartedRef.current = true;
      void handleStart("bridge", initialTopic, initialBridgeIds);
    } else if (initialDeck && initialTopic) {
      autoStartedRef.current = true;
      void handleStart(initialDeck, initialTopic);
    }
  }, [handleStart, initialBridgeIds, initialDeck, initialTopic, loadingDecks]);

  // Scroll transcript to latest turn
  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [session?.turns.length]);

  const handleSendAnswer = useCallback(
    async (addRound = false) => {
      if (!session || session.status !== "active") return;
      const trimmed = answer.trim();
      if (!trimmed && !addRound) return;
      setBusy(addRound ? "round" : "reply");
      setError(null);
      handleStopVoice();
      try {
        const res = await metisApi.replyZettelInterview(session.id, {
          answer: trimmed,
          add_round: addRound,
        });
        const iv = res.interview;
        setSession(iv);
        setAnswer("");
        if (iv.status === "review") {
          setDrafts(iv.drafts || []);
        } else {
          const lastMetis = [...iv.turns].reverse().find((t) => t.role === "metis");
          if (lastMetis) {
            void speakQuestion(lastMetis.text, `${iv.id}-r${lastMetis.round}-${iv.turns.length}`);
          }
          window.setTimeout(() => answerRef.current?.focus(), 80);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Reply failed.");
      } finally {
        setBusy(null);
      }
    },
    [answer, handleStopVoice, session, speakQuestion]
  );

  const handleExtractEarly = useCallback(async () => {
    if (!session) return;
    setBusy("extract");
    setError(null);
    handleStopVoice();
    try {
      const res = await metisApi.extractZettelInterview(session.id);
      setSession(res.interview);
      setDrafts(res.interview.drafts || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not extract atomic slips.");
    } finally {
      setBusy(null);
    }
  }, [handleStopVoice, session]);

  const handleCommit = useCallback(async () => {
    if (!session) return;
    const selected = drafts.filter((d) => d.include && d.title.trim() && d.content.trim());
    if (selected.length === 0) {
      setError("Select at least one slip with a title and content.");
      return;
    }
    setBusy("commit");
    setError(null);
    try {
      const res = await metisApi.commitZettelDrafts(session.id, drafts);
      setSession(res.interview);
      setSavedSummary({ count: res.saved_memories.length, links: res.links_created });
      await controller.refreshState();
      onCommitted?.(res.saved_memories.length, res.links_created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save Zettels.");
    } finally {
      setBusy(null);
    }
  }, [controller, drafts, onCommitted, session]);

  const activeDeckObj = useMemo(
    () => decks.find((d) => d.id === (session?.deck || selectedDeck)) || decks[0],
    [decks, selectedDeck, session?.deck]
  );

  const latestMetisQuestion = useMemo(() => {
    if (!session) return "";
    const last = [...session.turns].reverse().find((t) => t.role === "metis");
    return last?.text || "";
  }, [session]);

  const portraitSrc = isSpeakingLocal
    ? "/metis/metis-speak.png"
    : blink
      ? "/metis/metis-blink.png"
      : "/metis/metis-idle.png";

  const updateDraft = (idx: number, patch: Partial<ZettelInterviewDraft>) => {
    setDrafts((prev) => prev.map((d, i) => (i === idx ? { ...d, ...patch } : d)));
  };

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-[#060a14]/96 backdrop-blur-md text-slate-100">
      {/* Top Observatory Header */}
      <header className="shrink-0 flex flex-wrap items-center justify-between gap-3 px-4 md:px-6 py-3 border-b border-[#d4a853]/25 bg-[#09101d]/90">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => {
              handleStopVoice();
              onClose();
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/80 hover:border-[#d4a853]/60 hover:text-white px-3 py-1.5 text-xs font-semibold text-slate-200 transition"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Studio
          </button>
          <div className="flex items-center gap-2">
            <Brain className="w-4 h-4 text-[#d4a853]" />
            <span className="text-sm font-black tracking-wide text-[#f3dca6] uppercase">
              Zettel Interview
            </span>
            {session && (
              <span className="rounded-full border border-[#38bdf8]/40 bg-[#38bdf8]/15 px-2.5 py-0.5 text-[11px] font-bold text-cyan-200">
                {activeDeckObj?.name || session.deck} ·{" "}
                {session.status === "active"
                  ? `Round ${session.round_num} / ${session.max_rounds}`
                  : session.status === "review"
                    ? "Slip Review"
                    : "Saved"}
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isSpeakingLocal && (
            <button
              type="button"
              onClick={handleStopVoice}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-500/45 bg-rose-500/15 px-2.5 py-1.5 text-xs font-semibold text-rose-200"
            >
              <Square className="w-3 h-3 fill-current" />
              Stop Voice
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              if (voiceEnabled) handleStopVoice();
              setVoiceEnabled((v) => !v);
            }}
            title="Toggle Metis voice readout"
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
              voiceEnabled
                ? "border-[#d4a853]/45 bg-[#d4a853]/15 text-[#f3dca6]"
                : "border-slate-700 bg-slate-900/70 text-slate-400"
            }`}
          >
            {voiceEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
            Voice {voiceEnabled ? "On" : "Off"}
          </button>
          {session && session.status === "active" && (
            <>
              <button
                type="button"
                disabled={busy !== null || session.max_rounds >= 6}
                onClick={() => void handleSendAnswer(true)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900/80 hover:border-cyan-500/50 px-2.5 py-1.5 text-xs font-semibold text-slate-200 disabled:opacity-40"
              >
                <Plus className="w-3.5 h-3.5" />
                +1 Round
              </button>
              <button
                type="button"
                disabled={busy !== null || session.turns.filter((t) => t.role === "user").length === 0}
                onClick={() => void handleExtractEarly()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#d4a853]/50 bg-[#d4a853]/20 hover:bg-[#d4a853]/30 px-3 py-1.5 text-xs font-bold text-[#f3dca6] disabled:opacity-40"
              >
                {busy === "extract" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                Finish &amp; Extract
              </button>
            </>
          )}
        </div>
      </header>

      {error && (
        <div className="shrink-0 mx-4 md:mx-6 mt-3 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* Main Split Stage */}
      <div className="flex-1 min-h-0 overflow-hidden grid grid-cols-1 lg:grid-cols-12 gap-4 p-4 md:p-6">
        {/* LEFT: Metis Breathing Portrait & Prompt Card */}
        <div className="lg:col-span-5 flex flex-col items-center justify-center gap-5 rounded-2xl border border-slate-800/90 bg-[#09101d]/80 p-6 min-h-0 overflow-y-auto">
          <div
            className={`relative rounded-full p-2 border transition-all duration-700 ${
              isSpeakingLocal
                ? "border-[#38bdf8] shadow-[0_0_45px_rgba(56,189,248,0.45)]"
                : "border-[#d4a853]/45 shadow-[0_0_32px_rgba(212,168,83,0.18)]"
            }`}
          >
            <div className="w-44 h-44 md:w-56 md:h-56 rounded-full overflow-hidden bg-[#060a14] border border-slate-800">
              <img
                src={portraitSrc}
                alt="Metis"
                className="w-full h-full object-cover transition-transform duration-[4500ms] ease-in-out animate-pulse"
                style={{ animationDuration: "6.5s" }}
              />
            </div>
            <span
              className={`absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full border px-3 py-0.5 text-[10px] font-bold uppercase tracking-wider whitespace-nowrap ${
                busy
                  ? "border-amber-400/50 bg-[#060a14]/90 text-amber-200"
                  : isSpeakingLocal
                    ? "border-[#38bdf8]/60 bg-[#060a14]/90 text-[#38bdf8]"
                    : "border-[#d4a853]/45 bg-[#060a14]/90 text-[#f3dca6]"
              }`}
            >
              {busy === "starting"
                ? "Drawing Prompt..."
                : busy === "reply" || busy === "round"
                  ? "Thinking..."
                  : busy === "extract"
                    ? "Distilling Slips..."
                    : isSpeakingLocal
                      ? "Speaking"
                      : "Ready to Listen"}
            </span>
          </div>

          {!session ? (
            <div className="text-center max-w-md space-y-2">
              <h2 className="text-xl font-bold text-[#f3dca6]">
                Turn sharp instincts into lasting Zettels.
              </h2>
              <p className="text-sm text-slate-300 leading-relaxed">
                Pick a deck on the right. I&apos;ll ask 3 crisp, grounded questions — then distill
                1–3 atomic slips and wire typed links straight into your graph and Obsidian vault.
              </p>
            </div>
          ) : session.status === "active" ? (
            <div className="w-full max-w-lg rounded-xl border border-[#d4a853]/35 bg-[#060a14]/85 p-4 space-y-2">
              <div className="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-[#d4a853]">
                <span>Round {session.round_num} Prompt</span>
                <span className="text-slate-400 truncate max-w-[60%]">{session.topic}</span>
              </div>
              <p className="text-sm md:text-base font-medium text-slate-100 leading-relaxed">
                {latestMetisQuestion}
              </p>
              {session.seed_context?.snippets && session.seed_context.snippets.length > 0 && (
                <div className="pt-2 border-t border-slate-800/80 space-y-1">
                  {session.seed_context.snippets.map((sn, i) => (
                    <div key={i} className="text-[10.5px] font-mono text-cyan-300/85 truncate">
                      · {sn}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : session.status === "review" ? (
            <div className="text-center max-w-md space-y-2">
              <h2 className="text-lg font-bold text-[#f3dca6]">Review Your Atomic Slips</h2>
              <p className="text-xs text-slate-300 leading-relaxed">
                Tweak any title, category, or wording on the right. Checked slips save directly as
                active memories with their typed links preserved.
              </p>
            </div>
          ) : (
            <div className="text-center max-w-md space-y-3">
              <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-bold text-emerald-200">
                <Check className="w-3.5 h-3.5" />
                Saved {savedSummary?.count ?? session.saved_ids.length} Zettel(s) · {savedSummary?.links ?? 0} Typed Link(s)
              </div>
              <p className="text-xs text-slate-300">
                Synced to SQLite, CPU vector index, and <code className="text-cyan-300">~/mnemosyne-vault/zettel/</code>.
              </p>
              <button
                type="button"
                onClick={() => {
                  setSession(null);
                  setDrafts([]);
                  setSavedSummary(null);
                  setCustomTopic("");
                  setBridgeIds(undefined);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#d4a853]/50 bg-[#d4a853]/20 hover:bg-[#d4a853]/30 px-4 py-2 text-xs font-bold text-[#f3dca6]"
              >
                <Sparkles className="w-3.5 h-3.5" />
                Play Another Round
              </button>
            </div>
          )}
        </div>

        {/* RIGHT: Launcher Decks | Q&A Transcript | Atomic Slip Cards */}
        <div className="lg:col-span-7 flex flex-col rounded-2xl border border-slate-800/90 bg-[#09101d]/80 min-h-0 overflow-hidden">
          {!session ? (
            <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4">
              {loadingDecks ? (
                <div className="flex items-center justify-center py-16 text-xs text-slate-400 gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-[#38bdf8]" />
                  Loading live decks &amp; structural-hole bridges...
                </div>
              ) : (
                <>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {decks.map((d) => {
                      const acc = DECK_ACCENTS[d.accent] || DECK_ACCENTS.cyan;
                      const isSel = selectedDeck === d.id;
                      return (
                        <div
                          key={d.id}
                          onClick={() => {
                            setSelectedDeck(d.id);
                            setBridgeIds(undefined);
                          }}
                          className={`cursor-pointer rounded-xl border p-3.5 space-y-2.5 transition ${
                            isSel ? `${acc.border} ${acc.bg}` : "border-slate-800 bg-[#060a14]/70 hover:border-slate-600"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className={`text-sm font-bold ${isSel ? acc.text : "text-slate-100"}`}>
                              {d.name}
                            </span>
                            {isSel && <Check className={`w-3.5 h-3.5 ${acc.text}`} />}
                          </div>
                          <p className="text-[11px] text-slate-400 leading-snug">{d.tagline}</p>
                          <div className="flex flex-wrap gap-1.5 pt-1">
                            {d.suggestions.map((sg, i) => (
                              <button
                                key={i}
                                type="button"
                                disabled={busy !== null}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setSelectedDeck(d.id);
                                  setCustomTopic(sg.topic);
                                  setBridgeIds(sg.bridge_ids);
                                  void handleStart(d.id, sg.topic, sg.bridge_ids);
                                }}
                                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold transition hover:brightness-125 ${acc.pill}`}
                              >
                                {sg.label}
                              </button>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="rounded-xl border border-slate-800 bg-[#060a14]/80 p-4 space-y-3">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      Or Enter a Custom Topic
                    </div>
                    <div className="flex flex-col sm:flex-row gap-2">
                      <input
                        value={customTopic}
                        onChange={(e) => setCustomTopic(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !busy) {
                            void handleStart(selectedDeck, customTopic, bridgeIds);
                          }
                        }}
                        placeholder="e.g., NVDA thesis, Tailscale Serve vs Funnel, Sizing discipline..."
                        className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-[#d4a853]/70 focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => void handleStart(selectedDeck, customTopic, bridgeIds)}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#d4a853]/60 bg-[#d4a853]/20 hover:bg-[#d4a853]/30 px-4 py-2 text-xs font-bold text-[#f3dca6] disabled:opacity-50"
                      >
                        {busy === "starting" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                        Start Interview
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          ) : session.status === "active" ? (
            <>
              <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-3">
                {session.turns.map((t, i) => (
                  <div
                    key={i}
                    className={`flex ${t.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-xl border px-3.5 py-2.5 text-xs md:text-sm leading-relaxed ${
                        t.role === "user"
                          ? "border-[#38bdf8]/40 bg-[#38bdf8]/15 text-slate-100"
                          : "border-[#d4a853]/30 bg-[#060a14]/90 text-slate-100"
                      }`}
                    >
                      <div className="text-[9.5px] font-bold uppercase tracking-wider mb-1 text-slate-400">
                        {t.role === "user" ? `You · Round ${t.round}` : `Metis · Round ${t.round}`}
                      </div>
                      <div className="whitespace-pre-wrap">{t.text}</div>
                    </div>
                  </div>
                ))}
                <div ref={transcriptEndRef} />
              </div>

              <div className="shrink-0 p-4 border-t border-slate-800/80 bg-[#060a14]/90 flex gap-2 items-end">
                <textarea
                  ref={answerRef}
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void handleSendAnswer(false);
                    }
                  }}
                  rows={2}
                  disabled={busy !== null}
                  placeholder="Type your answer... (Enter to send, Shift+Enter for newline)"
                  className="flex-1 resize-none rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs md:text-sm text-slate-100 placeholder:text-slate-500 focus:border-[#38bdf8]/70 focus:outline-none"
                />
                <button
                  type="button"
                  disabled={busy !== null || !answer.trim()}
                  onClick={() => void handleSendAnswer(false)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[#38bdf8]/50 bg-[#38bdf8]/20 hover:bg-[#38bdf8]/30 px-4 py-2.5 text-xs font-bold text-cyan-100 disabled:opacity-40"
                >
                  {busy === "reply" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                  {session.round_num >= session.max_rounds ? "Extract" : "Next"}
                </button>
              </div>
            </>
          ) : (
            <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-3">
              {drafts.map((d, idx) => (
                <div
                  key={d.temp_id || idx}
                  className={`rounded-xl border p-4 space-y-2.5 transition ${
                    d.include
                      ? "border-[#d4a853]/45 bg-[#060a14]/85"
                      : "border-slate-800 bg-slate-950/40 opacity-60"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label className="inline-flex items-center gap-2 text-xs font-bold text-[#f3dca6] cursor-pointer">
                      <input
                        type="checkbox"
                        checked={d.include}
                        disabled={session.status === "completed"}
                        onChange={(e) => updateDraft(idx, { include: e.target.checked })}
                        className="accent-[#d4a853]"
                      />
                      Atomic Slip #{idx + 1}
                    </label>
                    <select
                      value={d.category}
                      disabled={session.status === "completed"}
                      onChange={(e) => updateDraft(idx, { category: e.target.value })}
                      className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10.5px] font-semibold text-cyan-200"
                    >
                      {CATEGORIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <input
                    value={d.title}
                    disabled={session.status === "completed"}
                    onChange={(e) => updateDraft(idx, { title: e.target.value })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs font-semibold text-slate-100"
                  />
                  <textarea
                    value={d.content}
                    disabled={session.status === "completed"}
                    onChange={(e) => updateDraft(idx, { content: e.target.value })}
                    rows={3}
                    className="w-full resize-none rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
                  />
                  <input
                    value={d.entity_tags}
                    disabled={session.status === "completed"}
                    onChange={(e) => updateDraft(idx, { entity_tags: e.target.value })}
                    placeholder="tags: ticker:nvda,topic:ai"
                    className="w-full rounded border border-slate-800 bg-slate-950/70 px-2 py-1 text-[10.5px] font-mono text-slate-300"
                  />
                  {d.suggested_links && d.suggested_links.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        <Link2 className="w-3 h-3" /> Links:
                      </span>
                      {d.suggested_links.map((ln, li) => (
                        <span
                          key={li}
                          title={ln.rationale}
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                            REL_STYLE[ln.relation] || REL_STYLE.semantic
                          }`}
                        >
                          {ln.relation} → #{ln.target_id} {ln.target_title.slice(0, 26)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}

              {session.status === "review" && (
                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void handleCommit()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/55 bg-emerald-500/20 hover:bg-emerald-500/30 px-4 py-2 text-xs font-bold text-emerald-100 disabled:opacity-40"
                  >
                    {busy === "commit" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <GitBranch className="w-3.5 h-3.5" />}
                    Save &amp; Link Selected
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
