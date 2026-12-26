import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChefHat,
  Flame,
  GraduationCap,
  Loader2,
  Mic,
  MicOff,
  Minus,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Sparkles,
  Timer,
  Video,
  Volume2,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import { GuideDrawerModal } from "../components/GuideDrawerModal";
import { PostCookPantryModal } from "../components/PostCookPantryModal";
import type { ChefGuideItem, RecipeItem } from "../types";
import {
  buildYouTubeEmbedUrl,
  extractYouTubeVideoId,
  formatDurationCompact,
  formatKitchenAmount,
  formatVideoTimestamp,
  matchGuidesInText,
  parseTimersFromText,
  scaleIngredientAmount,
} from "../utils";

interface Props {
  recipeId: number;
  onExit: () => void;
  onNavigateHash: (hash: string) => void;
}

interface ActiveTimer {
  id: string;
  label: string;
  totalSec: number;
  remainingSec: number;
  running: boolean;
  doneNotified: boolean;
}

interface SpeechRecognitionAlt {
  transcript: string;
}

interface SpeechRecognitionEvt {
  results: ArrayLike<{
    isFinal: boolean;
    0: SpeechRecognitionAlt;
  }>;
}

interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: SpeechRecognitionEvt) => void) | null;
  onend: (() => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  start: () => void;
  stop: () => void;
}

interface WakeLockSentinelLike {
  release: () => Promise<void>;
}

function playKitchenChime(): void {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    [880, 1174.66, 1318.5].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.001, ctx.currentTime + i * 0.16);
      gain.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + i * 0.16 + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.16 + 0.45);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.16);
      osc.stop(ctx.currentTime + i * 0.16 + 0.46);
    });
  } catch {
    // ignore Web Audio failures
  }
}

export const CookModePage: React.FC<Props> = ({ recipeId, onExit }) => {
  const [recipe, setRecipe] = useState<RecipeItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [stepIdx, setStepIdx] = useState(0);
  const [servings, setServings] = useState(4);
  const [checkedIngredients, setCheckedIngredients] = useState<Record<number, boolean>>({});
  const [timers, setTimers] = useState<ActiveTimer[]>([]);
  const [wakeLocked, setWakeLocked] = useState(false);
  const [voiceActive, setVoiceActive] = useState(false);
  const [lastVoiceHeard, setLastVoiceHeard] = useState("");
  const [showIngredientsMobile, setShowIngredientsMobile] = useState(false);

  // Ask Chef drawer
  const [askQuestion, setAskQuestion] = useState("");
  const [askReply, setAskReply] = useState<{ answer: string; tip: string } | null>(null);
  const [askBusy, setAskBusy] = useState(false);
  const [syncNotice, setSyncNotice] = useState<string | null>(null);
  const [deductingPantry, setDeductingPantry] = useState(false);
  const [postCookOpen, setPostCookOpen] = useState(false);

  // Kitchen School video & guide integration
  const [schoolGuides, setSchoolGuides] = useState<ChefGuideItem[]>([]);
  const [activeGuide, setActiveGuide] = useState<ChefGuideItem | null>(null);
  const [showVideoDrawer, setShowVideoDrawer] = useState(false);
  const [videoStartSec, setVideoStartSec] = useState<number | null>(null);

  const wakeLockRef = useRef<WakeLockSentinelLike | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const voiceActiveRef = useRef(false);

  useEffect(() => {
    setLoading(true);
    chefApi
      .getRecipe(recipeId)
      .then((rec) => {
        setRecipe(rec);
        setServings(rec.servings || 4);
        setStepIdx(0);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load recipe"))
      .finally(() => setLoading(false));
  }, [recipeId]);

  useEffect(() => {
    chefApi
      .listSchoolGuides()
      .then(setSchoolGuides)
      .catch(() => {});
  }, []);

  // Screen Wake Lock
  const acquireWakeLock = useCallback(async () => {
    try {
      const nav = navigator as unknown as {
        wakeLock?: { request: (type: "screen") => Promise<WakeLockSentinelLike> };
      };
      if (!nav.wakeLock) return;
      const sentinel = await nav.wakeLock.request("screen");
      wakeLockRef.current = sentinel;
      setWakeLocked(true);
    } catch {
      setWakeLocked(false);
    }
  }, []);

  const releaseWakeLock = useCallback(async () => {
    try {
      await wakeLockRef.current?.release();
    } catch {
      // ignore
    }
    wakeLockRef.current = null;
    setWakeLocked(false);
  }, []);

  useEffect(() => {
    acquireWakeLock();
    const onVis = () => {
      if (document.visibilityState === "visible" && wakeLockRef.current === null) {
        acquireWakeLock();
      }
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      releaseWakeLock();
    };
  }, [acquireWakeLock, releaseWakeLock]);

  const speakText = useCallback((text: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utt = new SpeechSynthesisUtterance(text);
      utt.rate = 1.0;
      window.speechSynthesis.speak(utt);
    } catch {
      // ignore TTS failure
    }
  }, []);

  // Multi-timer 1s tick
  useEffect(() => {
    const iv = window.setInterval(() => {
      setTimers((prev) =>
        prev.map((t) => {
          if (!t.running || t.remainingSec <= 0) return t;
          const next = t.remainingSec - 1;
          if (next === 0 && !t.doneNotified) {
            playKitchenChime();
            speakText(`${t.label} timer is finished.`);
            return { ...t, remainingSec: 0, running: false, doneNotified: true };
          }
          return { ...t, remainingSec: next };
        })
      );
    }, 1000);
    return () => window.clearInterval(iv);
  }, [speakText]);

  const startNewTimer = useCallback(
    (label: string, seconds: number, alsoSyncDock = false) => {
      const cleanSec = Math.max(5, Math.round(seconds));
      const newTimer: ActiveTimer = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        label,
        totalSec: cleanSec,
        remainingSec: cleanSec,
        running: true,
        doneNotified: false,
      };
      setTimers((prev) => [...prev, newTimer]);
      if (alsoSyncDock) {
        chefApi
          .syncMetisTimer(Math.max(0.1, Number((cleanSec / 60).toFixed(2))), label)
          .then(() => setSyncNotice(`Synced "${label}" to Companion Dock`))
          .catch(() => {});
      }
    },
    []
  );

  const steps = recipe?.steps || [];
  const currentStep = steps[stepIdx] || null;

  const stepTimers = useMemo(() => {
    if (!currentStep) return [];
    const parsed = parseTimersFromText(currentStep.instruction);
    if (currentStep.duration_sec && parsed.length === 0) {
      return [
        {
          label: formatDurationCompact(currentStep.duration_sec),
          seconds: currentStep.duration_sec,
        },
      ];
    }
    return parsed;
  }, [currentStep]);

  const handleAskChef = useCallback(
    async (questionText: string, speakAnswer = false) => {
      if (!recipe || !questionText.trim()) return;
      setAskBusy(true);
      try {
        const res = await chefApi.askChef(recipe.id, questionText.trim(), stepIdx + 1);
        setAskReply({ answer: res.answer, tip: res.tip });
        if (speakAnswer && res.answer) {
          speakText(res.answer);
        }
      } catch (err) {
        setAskReply({
          answer: err instanceof Error ? err.message : "Chef could not answer right now.",
          tip: "",
        });
      } finally {
        setAskBusy(false);
      }
    },
    [recipe, stepIdx, speakText]
  );

  const handleVoiceCommand = useCallback(
    (rawTranscript: string) => {
      const cmd = rawTranscript.trim().toLowerCase();
      if (!cmd) return;
      setLastVoiceHeard(rawTranscript.trim());

      if (/\b(next step|next|forward|continue)\b/.test(cmd)) {
        setStepIdx((idx) => {
          const nxt = Math.min(steps.length - 1, idx + 1);
          if (steps[nxt]) speakText(`Step ${nxt + 1}. ${steps[nxt].instruction}`);
          return nxt;
        });
        return;
      }
      if (/\b(previous|back|go back|last step)\b/.test(cmd)) {
        setStepIdx((idx) => {
          const prev = Math.max(0, idx - 1);
          if (steps[prev]) speakText(`Step ${prev + 1}. ${steps[prev].instruction}`);
          return prev;
        });
        return;
      }
      if (/\b(repeat|read step|read again)\b/.test(cmd)) {
        if (currentStep) speakText(`Step ${stepIdx + 1}. ${currentStep.instruction}`);
        return;
      }
      if (/\b(ingredients|list ingredients)\b/.test(cmd)) {
        setShowIngredientsMobile((v) => !v);
        if (recipe) {
          const topList = recipe.ingredients
            .slice(0, 8)
            .map((i) => i.item)
            .join(", ");
          speakText(`Main ingredients include: ${topList}`);
        }
        return;
      }
      const timerMatch = cmd.match(/(?:start|set)\s+(?:a\s+)?(\d+)\s*(minute|min|second|sec)/i);
      if (timerMatch) {
        const n = Number(timerMatch[1]);
        const secs = timerMatch[2].startsWith("min") ? n * 60 : n;
        startNewTimer(`Voice ${n}${timerMatch[2][0]}`, secs, true);
        speakText(`Started a ${n} ${timerMatch[2]} timer.`);
        return;
      }
      if (/\bstart timer\b/.test(cmd)) {
        const firstTimer = stepTimers[0];
        if (firstTimer) {
          startNewTimer(`Step ${stepIdx + 1}`, firstTimer.seconds, true);
          speakText(`Started ${firstTimer.label} timer for step ${stepIdx + 1}.`);
        }
        return;
      }
      const askMatch = cmd.match(/(?:ask chef|hey chef|chef)\s+(.+)/i);
      if (askMatch && askMatch[1]) {
        setAskQuestion(askMatch[1]);
        handleAskChef(askMatch[1], true);
      }
    },
    [steps, currentStep, stepIdx, recipe, stepTimers, startNewTimer, speakText, handleAskChef]
  );

  // Latest command handler ref so continuous listener never goes stale
  const cmdHandlerRef = useRef(handleVoiceCommand);
  useEffect(() => {
    cmdHandlerRef.current = handleVoiceCommand;
  }, [handleVoiceCommand]);

  const toggleVoice = () => {
    if (voiceActiveRef.current) {
      voiceActiveRef.current = false;
      setVoiceActive(false);
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      return;
    }

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const SR = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SR) {
      setSyncNotice("Browser speech recognition is unavailable on this device.");
      return;
    }
    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = false;
    rec.lang = "en-US";
    rec.onresult = (ev) => {
      for (let i = 0; i < ev.results.length; i++) {
        const res = ev.results[i];
        if (res.isFinal && res[0]?.transcript) {
          cmdHandlerRef.current(res[0].transcript);
        }
      }
    };
    rec.onend = () => {
      if (voiceActiveRef.current) {
        try {
          rec.start();
        } catch {
          voiceActiveRef.current = false;
          setVoiceActive(false);
        }
      }
    };
    rec.onerror = () => {
      // let onend handle restart or clean exit
    };
    recognitionRef.current = rec;
    voiceActiveRef.current = true;
    setVoiceActive(true);
    rec.start();
    speakText("Hands-free voice mode ready.");
  };

  useEffect(() => {
    return () => {
      voiceActiveRef.current = false;
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
    };
  }, []);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#060912] text-slate-200 flex items-center justify-center">
        <Loader2 className="w-8 h-8 animate-spin text-orange-400" />
      </div>
    );
  }

  if (error || !recipe) {
    return (
      <div className="min-h-screen bg-[#060912] text-slate-200 flex flex-col items-center justify-center p-6 space-y-4">
        <div className="text-lg font-semibold text-rose-300">{error || "Recipe not found"}</div>
        <button
          type="button"
          onClick={onExit}
          className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm"
        >
          Back to Chef
        </button>
      </div>
    );
  }

  return (
    <div className="min-h-screen w-full bg-[#060912] text-slate-100 flex flex-col justify-between select-none">
      {/* Top Tablet Cook Bar */}
      <header className="px-4 sm:px-6 py-3 bg-[#0b1120] border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onExit}
            className="p-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 shrink-0"
            title="Exit Cook Mode"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <div className="min-w-0">
            <h1 className="text-base sm:text-xl font-bold text-slate-100 truncate flex items-center gap-2">
              <ChefHat className="w-5 h-5 text-orange-400 shrink-0" />
              {recipe.title}
            </h1>
            <div className="text-xs text-slate-400 flex flex-wrap items-center gap-3">
              <span>{recipe.total_minutes} min total</span>
              {recipe.calories != null && (
                <span className="inline-flex items-center gap-1 text-rose-300">
                  <Flame className="w-3.5 h-3.5" />
                  {recipe.calories} kcal/srv
                </span>
              )}
              {wakeLocked && <span className="text-emerald-400">Screen Awake</span>}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Serving Scaler */}
          <div className="flex items-center gap-1.5 bg-slate-900 border border-slate-700 rounded-xl px-2.5 py-1.5">
            <button
              type="button"
              onClick={() => setServings((s) => Math.max(1, s - 1))}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700"
            >
              <Minus className="w-4 h-4" />
            </button>
            <span className="text-sm font-bold text-orange-300 px-2">{servings} srv</span>
            <button
              type="button"
              onClick={() => setServings((s) => Math.min(48, s + 1))}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700"
            >
              <Plus className="w-4 h-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowIngredientsMobile((v) => !v)}
            className="lg:hidden px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-xs font-semibold"
          >
            Ingredients
          </button>

          {extractYouTubeVideoId(recipe.video_url || recipe.source_url) && (
            <button
              type="button"
              onClick={() => setShowVideoDrawer((v) => !v)}
              className={`px-3.5 py-2 rounded-xl border text-xs sm:text-sm font-semibold flex items-center gap-1.5 transition ${
                showVideoDrawer
                  ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                  : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
              }`}
            >
              <Video className="w-4 h-4 text-rose-400" />
              Video
            </button>
          )}

          <button
            type="button"
            disabled={deductingPantry}
            onClick={() => {
              setDeductingPantry(true);
              void chefApi
                .addCookLog(recipe.id, {
                  notes: `Cooked ${servings} serving(s) from Cook Mode`,
                  tweaks: "",
                })
                .then(() => {
                  setSyncNotice(`Logged cook (${servings} servings) — review used pantry items below.`);
                  setPostCookOpen(true);
                })
                .catch((err) => {
                  setSyncNotice(err instanceof Error ? err.message : "Failed logging cook");
                })
                .finally(() => setDeductingPantry(false));
            }}
            className={`px-3.5 py-2 rounded-xl border text-xs sm:text-sm font-bold flex items-center gap-1.5 transition ${
              stepIdx >= steps.length - 1
                ? "bg-emerald-500 border-emerald-400 text-slate-950 hover:bg-emerald-400"
                : "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/45 text-emerald-200"
            } disabled:opacity-50`}
          >
            {deductingPantry ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
            Finish &amp; Update Pantry
          </button>

          <button
            type="button"
            onClick={toggleVoice}
            className={`px-3.5 py-2 rounded-xl border text-xs sm:text-sm font-semibold flex items-center gap-1.5 transition ${
              voiceActive
                ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-300 animate-pulse"
                : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
            }`}
          >
            {voiceActive ? <Mic className="w-4 h-4" /> : <MicOff className="w-4 h-4" />}
            {voiceActive ? "Hands-Free ON" : "Voice Control"}
          </button>
        </div>
      </header>

      {(syncNotice || lastVoiceHeard) && (
        <div className="px-6 py-1.5 bg-slate-900/90 border-b border-slate-800 text-xs text-slate-300 flex items-center justify-between">
          <span>
            {lastVoiceHeard ? `Heard: "${lastVoiceHeard}"` : ""}
            {lastVoiceHeard && syncNotice ? " · " : ""}
            {syncNotice || ""}
          </span>
          <button
            type="button"
            onClick={() => {
              setSyncNotice(null);
              setLastVoiceHeard("");
            }}
            className="text-slate-500 hover:text-slate-200"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Collapsible Video Drawer */}
      {showVideoDrawer && (() => {
        const vid = extractYouTubeVideoId(recipe.video_url || recipe.source_url);
        if (!vid) return null;
        return (
          <div className="px-4 sm:px-6 pt-4 max-w-[1600px] w-full mx-auto">
            <div className="bg-[#0d1424] border border-rose-500/35 rounded-2xl p-3 sm:p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-bold text-rose-200 flex items-center gap-1.5">
                  <Video className="w-4 h-4 text-rose-400" />
                  Recipe Video Reference
                  {videoStartSec != null && videoStartSec > 0 && (
                    <span className="font-mono text-amber-300">
                      (at {formatVideoTimestamp(videoStartSec)})
                    </span>
                  )}
                </span>
                <div className="flex items-center gap-2">
                  {currentStep?.video_timestamp_sec != null && (
                    <button
                      type="button"
                      onClick={() => setVideoStartSec(currentStep.video_timestamp_sec ?? 0)}
                      className="px-2.5 py-1 rounded-lg bg-orange-500/20 hover:bg-orange-500/30 border border-orange-500/40 text-orange-200 font-semibold"
                    >
                      Jump to Step {stepIdx + 1} ({formatVideoTimestamp(currentStep.video_timestamp_sec)})
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setShowVideoDrawer(false)}
                    className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
              <div className="max-w-2xl mx-auto aspect-video rounded-xl overflow-hidden bg-black border border-slate-800">
                <iframe
                  key={`${vid}-${videoStartSec ?? 0}`}
                  src={buildYouTubeEmbedUrl(vid, videoStartSec, videoStartSec != null)}
                  title={recipe.title}
                  className="w-full h-full"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              </div>
            </div>
          </div>
        );
      })()}

      {/* Main Split Workspace */}
      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-5 p-4 sm:p-6 max-w-[1600px] w-full mx-auto">
        {/* Left: Mise en Place Ingredients */}
        <aside
          className={`lg:col-span-4 bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 flex flex-col justify-between ${
            showIngredientsMobile ? "block" : "hidden lg:flex"
          }`}
        >
          <div className="space-y-3">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-sm font-bold uppercase tracking-wider text-orange-300">
                Mise en Place ({servings} servings)
              </h2>
              <button
                type="button"
                onClick={() => setCheckedIngredients({})}
                className="text-xs text-slate-500 hover:text-slate-300"
              >
                Reset
              </button>
            </div>
            <ul className="space-y-2 max-h-[58vh] overflow-y-auto pr-1">
              {recipe.ingredients.map((ing, idx) => {
                const done = Boolean(checkedIngredients[idx]);
                const scaled = scaleIngredientAmount(ing.amount, recipe.servings, servings);
                const qty = formatKitchenAmount(scaled);
                return (
                  <li key={idx}>
                    <button
                      type="button"
                      onClick={() =>
                        setCheckedIngredients((prev) => ({ ...prev, [idx]: !done }))
                      }
                      className={`w-full text-left p-2.5 rounded-xl border flex items-start gap-3 transition ${
                        done
                          ? "bg-slate-900/40 border-slate-800/50 opacity-50 line-through"
                          : "bg-slate-900/80 border-slate-800 hover:border-orange-500/40"
                      }`}
                    >
                      <span
                        className={`mt-0.5 w-5 h-5 rounded-md border flex items-center justify-center shrink-0 ${
                          done
                            ? "bg-emerald-500/20 border-emerald-500 text-emerald-300"
                            : "border-slate-600"
                        }`}
                      >
                        {done && <Check className="w-3.5 h-3.5" />}
                      </span>
                      <span className="text-sm sm:text-base text-slate-100 leading-snug">
                        {(qty || ing.unit) && (
                          <span className="font-bold text-orange-300 mr-1.5">
                            {[qty, ing.unit].filter(Boolean).join(" ")}
                          </span>
                        )}
                        {ing.item}
                        {ing.prep && <span className="text-slate-400">, {ing.prep}</span>}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </aside>

        {/* Right: Giant Active Step + Voice / Ask Chef */}
        <section className="lg:col-span-8 flex flex-col justify-between gap-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-3xl p-6 sm:p-8 flex-1 flex flex-col justify-between space-y-6">
            {/* Step Progress Dots */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                {steps.map((s, idx) => (
                  <button
                    key={s.step_num}
                    type="button"
                    onClick={() => setStepIdx(idx)}
                    className={`h-3 rounded-full transition-all ${
                      idx === stepIdx
                        ? "w-10 bg-orange-400"
                        : idx < stepIdx
                        ? "w-3 bg-emerald-500/70"
                        : "w-3 bg-slate-700"
                    }`}
                    title={`Step ${idx + 1}`}
                  />
                ))}
              </div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold text-orange-300">
                  Step {stepIdx + 1} of {steps.length}
                </span>
                {currentStep && (
                  <button
                    type="button"
                    onClick={() => speakText(`Step ${stepIdx + 1}. ${currentStep.instruction}`)}
                    className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200"
                    title="Read step aloud"
                  >
                    <Volume2 className="w-4 h-4" />
                  </button>
                )}
              </div>
            </div>

            {/* Active Instruction Text (Tablet-sized!) */}
            {currentStep ? (
              <div className="space-y-5 my-auto py-4">
                <p className="text-2xl sm:text-3xl lg:text-4xl font-semibold text-slate-50 leading-snug tracking-tight">
                  {currentStep.instruction}
                </p>

                {currentStep.tip && (
                  <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-sm sm:text-base text-amber-200">
                    <span className="font-bold">Chef Tip:</span> {currentStep.tip}
                  </div>
                )}

                {(stepTimers.length > 0 ||
                  (extractYouTubeVideoId(recipe.video_url || recipe.source_url) &&
                    currentStep.video_timestamp_sec != null)) && (
                  <div className="flex flex-wrap items-center gap-3 pt-2">
                    {stepTimers.map((t, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() =>
                          startNewTimer(`Step ${stepIdx + 1} (${t.label})`, t.seconds, true)
                        }
                        className="px-5 py-3 rounded-2xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 text-slate-950 font-bold text-base flex items-center gap-2 shadow-lg transition"
                      >
                        <Timer className="w-5 h-5" />
                        Start {t.label} Timer
                      </button>
                    ))}
                    {extractYouTubeVideoId(recipe.video_url || recipe.source_url) &&
                      currentStep.video_timestamp_sec != null && (
                        <button
                          type="button"
                          onClick={() => {
                            setVideoStartSec(currentStep.video_timestamp_sec ?? 0);
                            setShowVideoDrawer(true);
                          }}
                          className="px-4 py-3 rounded-2xl bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 font-bold text-sm sm:text-base flex items-center gap-2 transition"
                        >
                          <Video className="w-5 h-5 text-rose-400" />
                          Watch Step ({formatVideoTimestamp(currentStep.video_timestamp_sec)})
                        </button>
                      )}
                  </div>
                )}

                {(() => {
                  const matched = matchGuidesInText(currentStep.instruction, schoolGuides, 3);
                  if (!matched.length) return null;
                  return (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {matched.map((g) => (
                        <button
                          key={g.id}
                          type="button"
                          onClick={() => setActiveGuide(g)}
                          className="px-3 py-1.5 rounded-full bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/35 text-xs sm:text-sm text-cyan-200 inline-flex items-center gap-1.5 transition"
                        >
                          <GraduationCap className="w-4 h-4 text-cyan-300" />
                          Technique: {g.title}
                        </button>
                      ))}
                    </div>
                  );
                })()}
              </div>
            ) : (
              <div className="py-12 text-center text-slate-400">No steps listed for this recipe.</div>
            )}

            {/* Giant Prev / Next Controls */}
            <div className="grid grid-cols-2 gap-4 pt-2">
              <button
                type="button"
                disabled={stepIdx === 0}
                onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
                className="py-4 sm:py-5 rounded-2xl bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-100 font-bold text-base sm:text-lg flex items-center justify-center gap-2 transition"
              >
                <ArrowLeft className="w-5 h-5" /> Previous
              </button>
              <button
                type="button"
                disabled={stepIdx >= steps.length - 1}
                onClick={() => setStepIdx((i) => Math.min(steps.length - 1, i + 1))}
                className="py-4 sm:py-5 rounded-2xl bg-orange-500 hover:bg-orange-400 disabled:opacity-40 text-slate-950 font-bold text-base sm:text-lg flex items-center justify-center gap-2 transition"
              >
                Next Step <ArrowRight className="w-5 h-5" />
              </button>
            </div>
          </div>

          {/* Ask Chef Inline Assistant */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleAskChef(askQuestion, voiceActive);
              }}
              className="flex flex-wrap gap-2"
            >
              <input
                type="text"
                placeholder='Ask Chef hands-free ("can I sub dry sherry for white wine?", "what internal temp?")...'
                value={askQuestion}
                onChange={(e) => setAskQuestion(e.target.value)}
                className="flex-1 min-w-[220px] px-4 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
              />
              <button
                type="submit"
                disabled={askBusy}
                className="px-4 py-2.5 rounded-xl bg-orange-500/20 hover:bg-orange-500/30 border border-orange-500/40 text-orange-200 text-xs sm:text-sm font-semibold flex items-center gap-1.5"
              >
                {askBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                Ask Chef
              </button>
            </form>
            {askReply && (
              <div className="p-3 rounded-xl bg-slate-900/90 border border-orange-500/30 text-sm text-slate-100 space-y-1">
                <div>{askReply.answer}</div>
                {askReply.tip && <div className="text-xs text-amber-300">Tip: {askReply.tip}</div>}
              </div>
            )}
          </div>
        </section>
      </main>

      {/* Bottom Live Multi-Timer Dock */}
      <footer className="px-4 sm:px-6 py-3 bg-[#0b1120] border-t border-slate-800 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5 mr-1">
            <Timer className="w-4 h-4 text-orange-400" />
            Timers
          </span>
          {[
            { label: "2m", sec: 120 },
            { label: "5m", sec: 300 },
            { label: "10m", sec: 600 },
          ].map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => startNewTimer(`Quick ${preset.label}`, preset.sec, false)}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
            >
              +{preset.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {timers.map((t) => (
            <div
              key={t.id}
              className={`px-3 py-1.5 rounded-xl border flex items-center gap-2.5 ${
                t.remainingSec === 0
                  ? "bg-rose-500/20 border-rose-500 text-rose-200 animate-pulse"
                  : "bg-slate-900 border-slate-700 text-slate-100"
              }`}
            >
              <span className="text-xs text-slate-300 font-medium">{t.label}</span>
              <span className="text-base font-mono font-bold text-orange-300 tabular-nums">
                {formatDurationCompact(t.remainingSec)}
              </span>
              <button
                type="button"
                onClick={() =>
                  setTimers((prev) =>
                    prev.map((x) => (x.id === t.id ? { ...x, running: !x.running } : x))
                  )
                }
                className="p-1 rounded bg-slate-800 hover:bg-slate-700"
              >
                {t.running ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              </button>
              <button
                type="button"
                onClick={() =>
                  setTimers((prev) =>
                    prev.map((x) =>
                      x.id === t.id
                        ? { ...x, remainingSec: x.remainingSec + 60, doneNotified: false }
                        : x
                    )
                  )
                }
                className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px]"
              >
                +1m
              </button>
              <button
                type="button"
                onClick={() =>
                  setTimers((prev) =>
                    prev.map((x) =>
                      x.id === t.id
                        ? { ...x, remainingSec: x.totalSec, running: false, doneNotified: false }
                        : x
                    )
                  )
                }
                className="p-1 rounded bg-slate-800 hover:bg-slate-700"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setTimers((prev) => prev.filter((x) => x.id !== t.id))}
                className="p-1 text-slate-500 hover:text-rose-400"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </footer>

      <GuideDrawerModal
        guide={activeGuide}
        onClose={() => setActiveGuide(null)}
        onUpdated={(updated) => {
          setActiveGuide(updated);
          setSchoolGuides((prev) => prev.map((g) => (g.id === updated.id ? updated : g)));
        }}
        onDeleted={(gid) => {
          setSchoolGuides((prev) => prev.filter((g) => g.id !== gid));
        }}
      />

      <PostCookPantryModal
        open={postCookOpen}
        recipeId={recipe.id}
        recipeTitle={recipe.title}
        servings={servings}
        onClose={() => setPostCookOpen(false)}
        onCompleted={(summary) => setSyncNotice(summary)}
      />
    </div>
  );
};
