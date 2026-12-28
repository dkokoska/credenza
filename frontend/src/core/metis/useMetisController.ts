import { useCallback, useEffect, useRef, useState } from "react";
import { metisApi } from "./api";
import {
  startLocalWavRecorder,
  startTabAudioChunkRecorder,
  type LocalAudioRecorderSession,
  type TabAudioChunkSession,
} from "./localAudioRecorder";
import type {
  MetisActionCard,
  MetisAmbientMood,
  MetisArcadeSession,
  MetisConfig,
  MetisDeskPadState,
  MetisDeskTimerState,
  MetisListenPin,
  MetisListenTranscriptChunk,
  MetisLocalAudioResponse,
  MetisMemory,
  MetisMoodDrop,
  MetisNudge,
  MetisPendingAction,
  MetisPhrase,
  MetisReplyStyle,
  MetisSpeedMode,
  MetisTask,
  MetisThreadMessage,
  MetisThreadSummary,
  MetisToolStep,
  MetisTtsStatus,
  MetisUiCommand,
} from "./types";

export interface LiveTranscriptItem {
  id: string;
  role: "user" | "assistant";
  text: string;
}

export interface UseMetisControllerOptions {
  surface: "main" | "companion";
  activeContext?: Record<string, unknown>;
  onNavigateMain?: (hash: string) => void;
  onDeskCommand?: (cmd: MetisUiCommand) => void;
}

interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>; resultIndex: number }) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

function arrayBufferToBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

function base64ToUint8Array(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

function downsampleTo16kPcm16(input: Float32Array, inputRate: number): ArrayBuffer {
  if (inputRate <= 16000) {
    const buf = new ArrayBuffer(input.length * 2);
    const view = new DataView(buf);
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]));
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return buf;
  }
  const ratio = inputRate / 16000;
  const outLen = Math.max(1, Math.floor(input.length / ratio));
  const buf = new ArrayBuffer(outLen * 2);
  const view = new DataView(buf);
  for (let i = 0; i < outLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count++;
    }
    const avg = count > 0 ? sum / count : input[start] ?? 0;
    const s = Math.max(-1, Math.min(1, avg));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return buf;
}

export type MetisChimeKind =
  | "wake"
  | "nudge"
  | "sleep"
  | "mood_lively"
  | "mood_calm"
  | "mood_war_room"
  | "mood_socratic"
  | "mood_radio_dj";

function playMetisChime(kind: MetisChimeKind) {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const spec: Record<MetisChimeKind, { freqs: number[]; gain: number; step: number; dur: number }> = {
      wake: { freqs: [587.33, 880], gain: 0.11, step: 0.09, dur: 0.25 },
      nudge: { freqs: [659.25, 987.77], gain: 0.11, step: 0.09, dur: 0.25 },
      sleep: { freqs: [523.25, 392.0], gain: 0.1, step: 0.09, dur: 0.25 },
      mood_lively: { freqs: [698.46, 1046.5], gain: 0.065, step: 0.075, dur: 0.2 },
      mood_calm: { freqs: [440, 554.37], gain: 0.055, step: 0.1, dur: 0.26 },
      mood_war_room: { freqs: [523.25, 493.88, 659.25], gain: 0.07, step: 0.065, dur: 0.18 },
      mood_socratic: { freqs: [493.88, 739.99], gain: 0.06, step: 0.095, dur: 0.24 },
      mood_radio_dj: { freqs: [392.0, 493.88, 587.33], gain: 0.065, step: 0.075, dur: 0.22 },
    };
    const s = spec[kind] || spec.mood_calm;
    s.freqs.forEach((f, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = f;
      const t0 = ctx.currentTime + idx * s.step;
      gain.gain.setValueAtTime(0.001, t0);
      gain.gain.exponentialRampToValueAtTime(s.gain, t0 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, t0 + s.dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t0);
      osc.stop(t0 + s.dur + 0.02);
    });
    window.setTimeout(() => void ctx.close().catch(() => undefined), 1000);
  } catch {
    // ignore WebAudio restrictions
  }
}

interface StreamTtsQueueItem {
  bufferPromise: Promise<AudioBuffer | null>;
}

interface StreamTtsSession {
  seq: number;
  messageId: string;
  rawBuf: string;
  pendingTexts: string[];
  queue: StreamTtsQueueItem[];
  inFlight: number;
  finishedInput: boolean;
  playing: boolean;
  anyQueued: boolean;
}

function cleanTextForTts(raw: string): string {
  return (raw || "")
    .replace(/\[\[\s*REPLIES\s*:[\s\S]*?\]\]/gi, "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, "$1")
    .replace(/[*_`#>~]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function splitLongTtsChunk(text: string, maxLen = 260): string[] {
  const out: string[] = [];
  let rem = text.trim();
  while (rem.length > maxLen) {
    let cut = rem.lastIndexOf(" ", maxLen);
    if (cut < 60) cut = maxLen;
    out.push(rem.slice(0, cut).trim());
    rem = rem.slice(cut).trim();
  }
  if (rem) out.push(rem);
  return out;
}

function extractReadyTtsSentences(buf: string, flush: boolean): { sentences: string[]; rest: string } {
  const sentences: string[] = [];
  let rest = buf;
  while (rest) {
    const m = /[.!?](?:\s+|\n+)|\n{2,}/.exec(rest);
    if (m && m.index !== undefined) {
      const end = m.index + m[0].length;
      const cand = rest.slice(0, end);
      const cleaned = cleanTextForTts(cand);
      if (cleaned.length >= 28 || flush) {
        if (cleaned) sentences.push(...splitLongTtsChunk(cleaned));
        rest = rest.slice(end);
        continue;
      }
      // Very short sentence (e.g. "Hi." or "Sure.") — wait for next sentence unless flushing
      const nextM = /[.!?](?:\s+|\n+)|\n{2,}/.exec(rest.slice(end));
      if (nextM && nextM.index !== undefined) {
        const end2 = end + nextM.index + nextM[0].length;
        const cleaned2 = cleanTextForTts(rest.slice(0, end2));
        if (cleaned2) sentences.push(...splitLongTtsChunk(cleaned2));
        rest = rest.slice(end2);
        continue;
      }
      break;
    }
    if (!flush && rest.length > 240) {
      let cut = rest.lastIndexOf(" ", 220);
      if (cut < 80) cut = 220;
      const cleaned = cleanTextForTts(rest.slice(0, cut));
      if (cleaned) sentences.push(cleaned);
      rest = rest.slice(cut).trimStart();
      continue;
    }
    break;
  }
  if (flush && rest.trim()) {
    const cleaned = cleanTextForTts(rest);
    if (cleaned) sentences.push(...splitLongTtsChunk(cleaned));
    rest = "";
  }
  return { sentences, rest };
}

export function useMetisController({
  surface,
  activeContext,
  onNavigateMain,
  onDeskCommand,
}: UseMetisControllerOptions) {
  const [config, setConfig] = useState<MetisConfig | null>(null);
  const [inQuietHours, setInQuietHours] = useState(false);
  const inQuietHoursRef = useRef(inQuietHours);
  inQuietHoursRef.current = inQuietHours;
  const [pendingActions, setPendingActions] = useState<MetisPendingAction[]>([]);
  const [nudges, setNudges] = useState<MetisNudge[]>([]);
  const [unreadNudgeCount, setUnreadNudgeCount] = useState(0);
  const [memories, setMemories] = useState<MetisMemory[]>([]);
  const [pendingMemories, setPendingMemories] = useState<MetisMemory[]>([]);
  const [dueDecisions, setDueDecisions] = useState<MetisMemory[]>([]);
  const [ttsStatus, setTtsStatus] = useState<MetisTtsStatus | null>(null);
  const [ttsSpeaking, setTtsSpeaking] = useState(false);
  const [activeAudioSpeaker, setActiveAudioSpeaker] = useState<"metis" | "opponent" | null>(null);
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const [ttsError, setTtsError] = useState<string | null>(null);
  const [lastTtsEngine, setLastTtsEngine] = useState<"orpheus" | "kokoro" | null>(null);
  const [tasks, setTasks] = useState<MetisTask[]>([]);
  const [openTaskCount, setOpenTaskCount] = useState(0);
  const [phrases, setPhrases] = useState<MetisPhrase[]>([]);
  const [activeGame, setActiveGame] = useState<MetisArcadeSession | null>(null);
  const [deskTimer, setDeskTimer] = useState<MetisDeskTimerState | null>(null);
  const [deskPad, setDeskPad] = useState<MetisDeskPadState | null>(null);
  const [ambientMood, setAmbientMood] = useState<MetisAmbientMood | null>(null);
  const [latestMoodDrop, setLatestMoodDrop] = useState<MetisMoodDrop | null>(null);

  // Chat state
  const [threadId, setThreadId] = useState<number | null>(null);
  const [messages, setMessages] = useState<MetisThreadMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [replyStyle, setReplyStyleState] = useState<MetisReplyStyle>(() => {
    try {
      const saved = window.localStorage.getItem("credenza_metis_reply_style");
      return saved === "detailed" ? "detailed" : "crisp";
    } catch {
      return "crisp";
    }
  });
  const setReplyStyle = useCallback((style: MetisReplyStyle) => {
    setReplyStyleState(style);
    try {
      window.localStorage.setItem("credenza_metis_reply_style", style);
    } catch {
      // ignore storage failure
    }
  }, []);
  const [speedMode, setSpeedModeState] = useState<MetisSpeedMode>(() => {
    try {
      const saved = window.localStorage.getItem("credenza_metis_speed_mode");
      return saved === "deep" || saved === "web" ? saved : "fast";
    } catch {
      return "fast";
    }
  });
  const setSpeedMode = useCallback((mode: MetisSpeedMode) => {
    setSpeedModeState(mode);
    try {
      window.localStorage.setItem("credenza_metis_speed_mode", mode);
    } catch {
      // ignore storage failure
    }
  }, []);
  useEffect(() => {
    if (config?.web_search_enabled === false && speedMode === "web") {
      setSpeedMode("fast");
    }
  }, [config?.web_search_enabled, speedMode, setSpeedMode]);
  const [streamStatus, setStreamStatus] = useState<string | null>(null);
  const [streamText, setStreamText] = useState("");
  const [streamTools, setStreamTools] = useState<MetisToolStep[]>([]);

  // Live Voice + Wake-word + Screen Peek state
  const [onDuty, setOnDuty] = useState(false);
  const [wakeSupported, setWakeSupported] = useState(false);
  const [wakeListening, setWakeListening] = useState(false);
  const [liveStatus, setLiveStatus] = useState<"idle" | "connecting" | "listening" | "speaking">("idle");
  const [liveMuted, setLiveMuted] = useState(false);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveTurns, setLiveTurns] = useState<LiveTranscriptItem[]>([]);
  const [liveTools, setLiveTools] = useState<MetisToolStep[]>([]);
  const [liveCards, setLiveCards] = useState<MetisActionCard[]>([]);
  const [screenPeekActive, setScreenPeekActive] = useState(false);
  const [screenPreviewUrl, setScreenPreviewUrl] = useState<string | null>(null);
  const [threads, setThreads] = useState<MetisThreadSummary[]>([]);
  const [localAudioState, setLocalAudioState] = useState<
    "idle" | "recording_chat" | "recording_memo" | "processing"
  >("idle");
  const [localAudioError, setLocalAudioError] = useState<string | null>(null);
  const localRecRef = useRef<LocalAudioRecorderSession | null>(null);
  const localAudioStateRef = useRef(localAudioState);
  localAudioStateRef.current = localAudioState;

  const cmdSeqRef = useRef(0);
  const executedSeqsRef = useRef<Set<number>>(new Set());
  const prevUnreadNudgeIdsRef = useRef<Set<number> | null>(null);
  const threadIdRef = useRef<number | null>(threadId);
  threadIdRef.current = threadId;
  const liveTurnsRef = useRef<LiveTranscriptItem[]>(liveTurns);
  liveTurnsRef.current = liveTurns;
  const liveToolsRef = useRef<MetisToolStep[]>(liveTools);
  liveToolsRef.current = liveTools;
  const liveCardsRef = useRef<MetisActionCard[]>(liveCards);
  liveCardsRef.current = liveCards;
  const liveModelRef = useRef<string>("");
  const peerVoiceActiveRef = useRef(false);
  const activeContextRef = useRef(activeContext);
  activeContextRef.current = activeContext;
  const configRef = useRef<MetisConfig | null>(null);
  configRef.current = config;
  const onDutyRef = useRef(false);
  onDutyRef.current = onDuty;
  const liveStatusRef = useRef(liveStatus);
  liveStatusRef.current = liveStatus;
  const liveMutedRef = useRef(false);
  liveMutedRef.current = liveMuted;
  const speedModeRef = useRef<MetisSpeedMode>(speedMode);
  speedModeRef.current = speedMode;

  const onNavigateMainRef = useRef(onNavigateMain);
  onNavigateMainRef.current = onNavigateMain;
  const onDeskCommandRef = useRef(onDeskCommand);
  onDeskCommandRef.current = onDeskCommand;

  const wsRef = useRef<WebSocket | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const capCtxRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const playCtxRef = useRef<AudioContext | null>(null);
  const playAnalyserRef = useRef<AnalyserNode | null>(null);
  const micAnalyserRef = useRef<AnalyserNode | null>(null);
  const ttsSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const playBinsRef = useRef<Uint8Array<ArrayBuffer> | null>(null);
  const micBinsRef = useRef<Uint8Array<ArrayBuffer> | null>(null);
  const nextPlayTimeRef = useRef(0);
  const activeSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const lastActivityRef = useRef<number>(Date.now());
  const wakeRecRef = useRef<SpeechRecognitionLike | null>(null);
  const wakeInitializedRef = useRef(false);

  const screenStreamRef = useRef<MediaStream | null>(null);
  const screenVideoRef = useRef<HTMLVideoElement | null>(null);
  const screenCanvasRef = useRef<HTMLCanvasElement | null>(null);

  const ttsPlaySeqRef = useRef(0);
  const ttsEndResolveRef = useRef<(() => void) | null>(null);
  const streamTtsSessionRef = useRef<StreamTtsSession | null>(null);

  const ensurePlaybackContext = useCallback((sampleRate?: number) => {
    let ctx = playCtxRef.current;
    if (!ctx || ctx.state === "closed") {
      playAnalyserRef.current = null;
      playBinsRef.current = null;
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) throw new Error("Web Audio API not supported.");
      ctx = sampleRate ? new AudioCtx({ sampleRate }) : new AudioCtx();
      playCtxRef.current = ctx;
    }
    if (!playAnalyserRef.current || playAnalyserRef.current.context !== ctx) {
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.72;
      analyser.connect(ctx.destination);
      playAnalyserRef.current = analyser;
      playBinsRef.current = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
    }
    return { ctx, analyser: playAnalyserRef.current };
  }, []);

  const stopTts = useCallback(() => {
    ttsPlaySeqRef.current += 1;
    streamTtsSessionRef.current = null;
    const prev = ttsSourceRef.current;
    ttsSourceRef.current = null;
    if (prev) {
      try {
        prev.onended = null;
        prev.stop();
        prev.disconnect();
      } catch {
        // ignore
      }
    }
    if (ttsEndResolveRef.current) {
      const done = ttsEndResolveRef.current;
      ttsEndResolveRef.current = null;
      done();
    }
    setTtsSpeaking(false);
    setActiveAudioSpeaker(null);
    setSpeakingMessageId(null);
  }, []);

  const pumpStreamTts = useCallback(
    (sess: StreamTtsSession) => {
      if (streamTtsSessionRef.current !== sess || sess.seq !== ttsPlaySeqRef.current) return;

      // Launch up to 2 concurrent Kokoro/Orpheus synth requests ahead of playback
      while (sess.inFlight < 2 && sess.pendingTexts.length > 0) {
        const sentence = sess.pendingTexts.shift()!;
        sess.inFlight += 1;
        const seq = sess.seq;
        const bufferPromise = (async (): Promise<AudioBuffer | null> => {
          try {
            const { buffer: wavBuf, engine: usedEngine } = await metisApi.synthesizeTts({
              text: sentence,
              voice: configRef.current?.tts_voice || "blend_transatlantic",
              speed: configRef.current?.tts_speed ?? 1.0,
              engine: configRef.current?.tts_engine,
              orpheus_url: configRef.current?.orpheus_url,
              orpheus_voice: configRef.current?.orpheus_voice,
            });
            if (seq !== ttsPlaySeqRef.current || streamTtsSessionRef.current !== sess) return null;
            if (usedEngine) setLastTtsEngine(usedEngine);
            const { ctx } = ensurePlaybackContext();
            if (ctx.state === "suspended") {
              await ctx.resume().catch(() => undefined);
            }
            const decoded = await ctx.decodeAudioData(wavBuf.slice(0));
            if (seq !== ttsPlaySeqRef.current || streamTtsSessionRef.current !== sess) return null;
            return decoded;
          } catch {
            return null;
          } finally {
            sess.inFlight = Math.max(0, sess.inFlight - 1);
            if (streamTtsSessionRef.current === sess && sess.seq === ttsPlaySeqRef.current) {
              pumpStreamTts(sess);
            }
          }
        })();
        sess.queue.push({ bufferPromise });
      }

      // Single sequential playback loop consuming FIFO queue
      if (sess.playing) return;
      if (sess.queue.length === 0) {
        if (sess.finishedInput && sess.pendingTexts.length === 0 && sess.inFlight === 0) {
          streamTtsSessionRef.current = null;
          setTtsSpeaking(false);
          setActiveAudioSpeaker(null);
          setSpeakingMessageId(null);
        }
        return;
      }

      sess.playing = true;
      void (async () => {
        try {
          while (
            streamTtsSessionRef.current === sess &&
            sess.seq === ttsPlaySeqRef.current &&
            sess.queue.length > 0
          ) {
            const item = sess.queue.shift()!;
            const decoded = await item.bufferPromise;
            if (streamTtsSessionRef.current !== sess || sess.seq !== ttsPlaySeqRef.current) return;
            if (!decoded) continue;

            const ready = ensurePlaybackContext();
            if (ready.ctx.state === "suspended") {
              await ready.ctx.resume().catch(() => undefined);
            }
            const src = ready.ctx.createBufferSource();
            src.buffer = decoded;
            src.connect(ready.analyser);
            ttsSourceRef.current = src;
            setTtsSpeaking(true);
            setActiveAudioSpeaker("metis");
            setSpeakingMessageId(sess.messageId);

            await new Promise<void>((resolve) => {
              let done = false;
              const finish = () => {
                if (done) return;
                done = true;
                window.clearTimeout(guard);
                if (ttsEndResolveRef.current === finish) ttsEndResolveRef.current = null;
                if (ttsSourceRef.current === src) ttsSourceRef.current = null;
                resolve();
              };
              const guardMs = Math.max(4_000, Math.min(40_000, Math.round(decoded.duration * 1000) + 1_500));
              const guard = window.setTimeout(finish, guardMs);
              ttsEndResolveRef.current = finish;
              src.onended = finish;
              src.start(0);
            });
          }
        } finally {
          sess.playing = false;
          if (streamTtsSessionRef.current === sess && sess.seq === ttsPlaySeqRef.current) {
            if (sess.queue.length > 0 || sess.pendingTexts.length > 0) {
              pumpStreamTts(sess);
            } else if (sess.finishedInput && sess.inFlight === 0) {
              streamTtsSessionRef.current = null;
              setTtsSpeaking(false);
              setActiveAudioSpeaker(null);
              setSpeakingMessageId(null);
            }
          }
        }
      })();
    },
    [ensurePlaybackContext]
  );

  const startStreamingTts = useCallback(
    (tempMessageId: string) => {
      stopTts();
      try {
        const ready = ensurePlaybackContext();
        if (ready.ctx.state === "suspended") {
          void ready.ctx.resume().catch(() => undefined);
        }
      } catch {
        return;
      }
      const sess: StreamTtsSession = {
        seq: ttsPlaySeqRef.current,
        messageId: tempMessageId,
        rawBuf: "",
        pendingTexts: [],
        queue: [],
        inFlight: 0,
        finishedInput: false,
        playing: false,
        anyQueued: false,
      };
      streamTtsSessionRef.current = sess;
    },
    [ensurePlaybackContext, stopTts]
  );

  const pushStreamingTtsDelta = useCallback(
    (chunk: string) => {
      const sess = streamTtsSessionRef.current;
      if (!sess || sess.seq !== ttsPlaySeqRef.current || !chunk) return;
      sess.rawBuf += chunk;
      const { sentences, rest } = extractReadyTtsSentences(sess.rawBuf, false);
      sess.rawBuf = rest;
      if (sentences.length > 0) {
        sess.pendingTexts.push(...sentences);
        sess.anyQueued = true;
        pumpStreamTts(sess);
      }
    },
    [pumpStreamTts]
  );

  const finishStreamingTts = useCallback(
    (fullReply: string, finalMessageId: string) => {
      const sess = streamTtsSessionRef.current;
      if (!sess || sess.seq !== ttsPlaySeqRef.current) return;
      sess.messageId = finalMessageId || sess.messageId;
      if (ttsSourceRef.current) {
        setSpeakingMessageId(sess.messageId);
      }
      if (!sess.anyQueued && fullReply.trim()) {
        sess.rawBuf = fullReply;
      }
      const { sentences, rest } = extractReadyTtsSentences(sess.rawBuf, true);
      sess.rawBuf = rest;
      if (sentences.length > 0) {
        sess.pendingTexts.push(...sentences);
        sess.anyQueued = true;
      }
      sess.finishedInput = true;
      pumpStreamTts(sess);
    },
    [pumpStreamTts]
  );

  const [tabListenActive, setTabListenActive] = useState(false);
  const [tabListenBusy, setTabListenBusy] = useState(false);
  const [tabListenSource, setTabListenSource] = useState("");
  const [tabListenError, setTabListenError] = useState<string | null>(null);
  const [liveTranscriptChunks, setLiveTranscriptChunks] = useState<MetisListenTranscriptChunk[]>([]);
  const tabListenRef = useRef<TabAudioChunkSession | null>(null);
  const tabQueueRef = useRef<Promise<void>>(Promise.resolve());
  const liveTranscriptRef = useRef<MetisListenTranscriptChunk[]>([]);
  liveTranscriptRef.current = liveTranscriptChunks;
  const tabSourceRef = useRef("");
  tabSourceRef.current = tabListenSource;
  const tabOwnsAnalyserRef = useRef(false);

  const stopTabListen = useCallback(async () => {
    const sess = tabListenRef.current;
    tabListenRef.current = null;
    if (tabOwnsAnalyserRef.current) {
      micAnalyserRef.current = null;
      micBinsRef.current = null;
      tabOwnsAnalyserRef.current = false;
    }
    setTabListenActive(false);
    if (sess) {
      await sess.stop().catch(() => undefined);
    }
  }, []);

  const startTabListen = useCallback(async () => {
    stopTts();
    setTabListenError(null);
    if (tabListenRef.current) {
      await stopTabListen();
      return false;
    }
    try {
      const sess = await startTabAudioChunkRecorder({
        chunkMs: 6000,
        silenceRmsThreshold: 0.004,
        onAnalyserReady: (analyser, bins) => {
          if (liveStatusRef.current === "idle") {
            micAnalyserRef.current = analyser;
            micBinsRef.current = bins;
            tabOwnsAnalyserRef.current = true;
          }
        },
        onEnded: () => {
          tabListenRef.current = null;
          if (tabOwnsAnalyserRef.current) {
            micAnalyserRef.current = null;
            micBinsRef.current = null;
            tabOwnsAnalyserRef.current = false;
          }
          setTabListenActive(false);
        },
        onChunk: (wav) => {
          if (!wav.wavBase64) return;
          tabQueueRef.current = tabQueueRef.current
            .then(async () => {
              setTabListenBusy(true);
              try {
                const res = await metisApi.transcribeListenChunk(wav.wavBase64);
                const cleanTxt = (res.text || "").trim();
                if (cleanTxt) {
                  const ts = new Date().toLocaleTimeString([], {
                    hour: "numeric",
                    minute: "2-digit",
                    second: "2-digit",
                  });
                  setLiveTranscriptChunks((prev) => [
                    ...prev.slice(-59),
                    {
                      id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
                      ts,
                      text: cleanTxt,
                      durationMs: res.duration_ms || 0,
                    },
                  ]);
                }
              } catch (err) {
                setTabListenError(
                  err instanceof Error ? err.message : "Local transcription failed."
                );
              } finally {
                setTabListenBusy(false);
              }
            })
            .catch(() => undefined);
        },
      });
      tabListenRef.current = sess;
      setTabListenSource(sess.sourceLabel);
      setTabListenActive(true);
      return true;
    } catch (err) {
      setTabListenError(err instanceof Error ? err.message : "Tab audio permission canceled.");
      setTabListenActive(false);
      return false;
    }
  }, [stopTabListen, stopTts]);

  const toggleTabListen = useCallback(async () => {
    if (tabListenRef.current) {
      await stopTabListen();
      return false;
    }
    return startTabListen();
  }, [startTabListen, stopTabListen]);

  const clearLiveTranscript = useCallback(() => {
    setLiveTranscriptChunks([]);
    setTabListenError(null);
  }, []);

  const pinCurrentTranscriptToNooner = useCallback(
    async (title?: string): Promise<MetisListenPin> => {
      const joined = liveTranscriptRef.current.map((c) => c.text).join(" ").trim();
      if (!joined) throw new Error("No live transcript captured yet.");
      const src = tabSourceRef.current || "Tab Audio";
      return metisApi.pinLiveTranscript({
        title: title?.trim() || `Live Audio · ${src}`.slice(0, 100),
        source_label: src,
        transcript: joined,
      });
    },
    []
  );

  const liveTranscriptText = liveTranscriptChunks.map((c) => c.text).join(" ");

  useEffect(() => {
    const winAny = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    setWakeSupported(Boolean(winAny.SpeechRecognition || winAny.webkitSpeechRecognition));
  }, []);

  const dispatchUiCommands = useCallback(
    (commands: MetisUiCommand[] | undefined | null) => {
      if (!Array.isArray(commands) || commands.length === 0) return;
      for (const cmd of commands) {
        if (typeof cmd.seq === "number") {
          if (executedSeqsRef.current.has(cmd.seq)) continue;
          executedSeqsRef.current.add(cmd.seq);
          if (cmd.seq > cmdSeqRef.current) cmdSeqRef.current = cmd.seq;
        }

        if (cmd.type === "navigate_main" && cmd.hash) {
          if (surface === "main" && onNavigateMainRef.current) {
            onNavigateMainRef.current(cmd.hash);
          } else if (typeof BroadcastChannel !== "undefined") {
            try {
              const ch = new BroadcastChannel("credenza-companion");
              ch.postMessage({ type: "navigate_main", hash: cmd.hash });
              ch.close();
            } catch {
              // ignore
            }
          }
        } else if (cmd.type === "set_desk_mode") {
          if (surface === "companion" && onDeskCommandRef.current) {
            onDeskCommandRef.current(cmd);
          } else if (typeof BroadcastChannel !== "undefined") {
            try {
              const ch = new BroadcastChannel("credenza-companion");
              ch.postMessage({
                type: "set_desk_mode",
                mode: cmd.mode || "desk",
                video_preset: cmd.video_preset || "",
                frame_source: cmd.frame_source || "",
              });
              ch.close();
            } catch {
              // ignore
            }
          }
        } else if (cmd.type === "desk_timer" && cmd.timer) {
          setDeskTimer((prev) => (!prev || cmd.timer!.version >= prev.version ? cmd.timer! : prev));
          if (surface === "companion" && onDeskCommandRef.current) {
            onDeskCommandRef.current(cmd);
          } else if (typeof BroadcastChannel !== "undefined") {
            try {
              const ch = new BroadcastChannel("credenza-companion");
              ch.postMessage({ type: "desk_timer", timer: cmd.timer });
              ch.close();
            } catch {
              // ignore
            }
          }
        } else if (cmd.type === "desk_pad" && cmd.pad) {
          setDeskPad((prev) => (!prev || cmd.pad!.version >= prev.version ? cmd.pad! : prev));
          if (surface === "companion" && onDeskCommandRef.current) {
            onDeskCommandRef.current(cmd);
          } else if (typeof BroadcastChannel !== "undefined") {
            try {
              const ch = new BroadcastChannel("credenza-companion");
              ch.postMessage({ type: "desk_pad", pad: cmd.pad });
              ch.close();
            } catch {
              // ignore
            }
          }
        } else if (cmd.type === "sidequest_map") {
          try {
            window.dispatchEvent(new CustomEvent("sidequest:metis-command", { detail: cmd }));
          } catch {
            // ignore
          }
          if (typeof BroadcastChannel !== "undefined") {
            try {
              const ch = new BroadcastChannel("sidequest-companion");
              ch.postMessage({ ...cmd, source: "metis" });
              ch.close();
            } catch {
              // ignore
            }
          }
        } else if (cmd.type === "mood_changed" && cmd.mood) {
          setAmbientMood(cmd.mood as MetisAmbientMood);
          if (cmd.latest && typeof cmd.latest === "object") {
            const incoming = cmd.latest as MetisMoodDrop;
            setLatestMoodDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
          }
        } else if (cmd.type === "mood_drop" && cmd.drop && typeof cmd.drop === "object") {
          if (cmd.mood) {
            setAmbientMood(cmd.mood as MetisAmbientMood);
          }
          const incoming = cmd.drop as MetisMoodDrop;
          setLatestMoodDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
        } else if (String(cmd.type) === "tasks_changed" || String(cmd.type) === "task_due") {
          if (String(cmd.type) === "task_due" && cmd.chime) {
            playMetisChime("nudge");
          }
          void metisApi.listTasks("all", 80).then((res) => {
            setTasks(res.tasks || []);
            setOpenTaskCount((res.tasks || []).filter((t) => t.status === "open").length);
          }).catch(() => undefined);
        }
      }
    },
    [surface]
  );

  const refreshState = useCallback(async () => {
    try {
      const st = await metisApi.getState(cmdSeqRef.current);
      setConfig(st.config);
      setInQuietHours(Boolean(st.in_quiet_hours));
      setPendingActions(st.pending_actions || []);
      setNudges(st.nudges || []);
      setUnreadNudgeCount(st.unread_nudge_count || 0);
      setMemories(st.memories || []);
      setPendingMemories(st.pending_memories || []);
      setDueDecisions(st.due_decisions || []);
      if (st.tts_status) {
        setTtsStatus(st.tts_status);
      }
      if (Array.isArray(st.phrases)) {
        setPhrases(st.phrases);
      }
      if (Array.isArray(st.tasks)) {
        setTasks(st.tasks);
      }
      if (typeof st.open_task_count === "number") {
        setOpenTaskCount(st.open_task_count);
      } else if (Array.isArray(st.tasks)) {
        setOpenTaskCount(st.tasks.filter((t) => t.status === "open").length);
      }
      setActiveGame(st.active_game || null);
      if (st.timer) {
        setDeskTimer((prev) => (!prev || st.timer!.version >= prev.version ? st.timer! : prev));
      }
      if (st.desk_pad) {
        setDeskPad((prev) => (!prev || st.desk_pad!.version >= prev.version ? st.desk_pad! : prev));
      }
      const polledMood = st.ambient_mood || st.config?.ambient_mood;
      if (polledMood) {
        setAmbientMood(polledMood);
      }
      if (st.latest_mood_drop) {
        const incoming = st.latest_mood_drop;
        setLatestMoodDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
      }

      if (typeof st.cmd_seq === "number") {
        if (st.cmd_seq < cmdSeqRef.current) {
          // Backend restarted and reset its in-memory UI command sequence counter
          executedSeqsRef.current.clear();
          cmdSeqRef.current = st.cmd_seq;
        } else if (st.cmd_seq > cmdSeqRef.current) {
          cmdSeqRef.current = st.cmd_seq;
        }
      }
      if (!wakeInitializedRef.current) {
        wakeInitializedRef.current = true;
        if (st.config?.wake_word_default_on) {
          setOnDuty(true);
        }
      }

      // First load populates seen nudge IDs silently; later polls announce newly arrived unread nudges
      const curUnread = (st.nudges || []).filter((n) => !n.read);
      if (prevUnreadNudgeIdsRef.current === null) {
        prevUnreadNudgeIdsRef.current = new Set(curUnread.map((n) => n.id));
      } else {
        const fresh = curUnread.filter((n) => !prevUnreadNudgeIdsRef.current!.has(n.id));
        for (const n of fresh) prevUnreadNudgeIdsRef.current.add(n.id);
        if (fresh.length > 0 && !st.in_quiet_hours) {
          const onlyTimerNudges = fresh.every((n) => n.category === "timer");
          if (st.config?.chime_enabled && !(surface === "companion" && onlyTimerNudges)) {
            playMetisChime("nudge");
          }
          if (
            st.config?.spoken_desk_alerts &&
            liveStatusRef.current === "idle" &&
            typeof window !== "undefined" &&
            "speechSynthesis" in window
          ) {
            try {
              const utt = new SpeechSynthesisUtterance(`${fresh[0].title}. ${fresh[0].body}`);
              utt.rate = 1.04;
              window.speechSynthesis.speak(utt);
            } catch {
              // ignore TTS errors
            }
          }
        }
      }

      if (st.commands && st.commands.length > 0) {
        dispatchUiCommands(st.commands);
      }
    } catch {
      // non-fatal background sync
    }
  }, [dispatchUiCommands, surface]);

  const broadcastVoiceLock = useCallback(
    (active: boolean) => {
      if (typeof BroadcastChannel === "undefined") return;
      try {
        const ch = new BroadcastChannel("credenza-companion");
        ch.postMessage({ type: "metis_voice_lock", surface, active });
        ch.close();
      } catch {
        // ignore
      }
    },
    [surface]
  );

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel("credenza-companion");
    ch.onmessage = (ev: MessageEvent) => {
      const msg = ev.data as Record<string, unknown> | null;
      if (!msg) return;
      if (msg.type === "metis_voice_lock" && msg.surface !== surface) {
        peerVoiceActiveRef.current = Boolean(msg.active);
      } else if (msg.type === "desk_timer" && msg.timer && typeof msg.timer === "object") {
        const incoming = msg.timer as MetisDeskTimerState;
        setDeskTimer((prev) => (!prev || incoming.version >= prev.version ? incoming : prev));
      } else if (msg.type === "desk_pad" && msg.pad && typeof msg.pad === "object") {
        const incoming = msg.pad as MetisDeskPadState;
        setDeskPad((prev) => (!prev || incoming.version >= prev.version ? incoming : prev));
      } else if (msg.type === "alpha_lock_changed" || msg.type === "tasks_changed") {
        void refreshState();
      }
    };
    const onAlphaLockChanged = () => {
      void refreshState();
    };
    window.addEventListener("alpha:lock-changed", onAlphaLockChanged);
    return () => {
      window.removeEventListener("alpha:lock-changed", onAlphaLockChanged);
      ch.close();
    };
  }, [refreshState, surface]);

  const refreshThreads = useCallback(async () => {
    try {
      const res = await metisApi.listThreads();
      setThreads(res.threads || []);
    } catch {
      // non-fatal thread list load
    }
  }, []);

  useEffect(() => {
    void refreshThreads();
  }, [refreshThreads]);

  const selectThread = useCallback(async (tid: number) => {
    setChatError(null);
    try {
      const det = await metisApi.getThread(tid);
      setThreadId(det.thread.id);
      setMessages(det.messages || []);
    } catch (exc) {
      setChatError(exc instanceof Error ? exc.message : "Failed to load thread");
    }
  }, []);

  const deleteThread = useCallback(
    async (tid: number) => {
      try {
        await metisApi.deleteThread(tid);
        if (threadIdRef.current === tid) {
          setThreadId(null);
          setMessages([]);
        }
        await refreshThreads();
      } catch (exc) {
        setChatError(exc instanceof Error ? exc.message : "Failed to delete thread");
      }
    },
    [refreshThreads]
  );

  useEffect(() => {
    void refreshState();
    const onCfgUpdated = () => {
      void refreshState();
    };
    window.addEventListener("metis-config-updated", onCfgUpdated);
    const id = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void refreshState();
    }, 8000);
    return () => {
      window.removeEventListener("metis-config-updated", onCfgUpdated);
      window.clearInterval(id);
    };
  }, [refreshState]);

  const captureScreenSnapshot = useCallback((): string | null => {
    const video = screenVideoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
      return null;
    }
    let canvas = screenCanvasRef.current;
    if (!canvas) {
      canvas = document.createElement("canvas");
      screenCanvasRef.current = canvas;
    }
    const maxW = 1280;
    const scale = video.videoWidth > maxW ? maxW / video.videoWidth : 1;
    const w = Math.max(160, Math.round(video.videoWidth * scale));
    const h = Math.max(90, Math.round(video.videoHeight * scale));
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(video, 0, 0, w, h);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.72);
    setScreenPreviewUrl(dataUrl);
    const commaIdx = dataUrl.indexOf(",");
    return commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : dataUrl;
  }, []);

  const stopScreenPeek = useCallback(() => {
    if (screenStreamRef.current) {
      screenStreamRef.current.getTracks().forEach((t) => t.stop());
      screenStreamRef.current = null;
    }
    if (screenVideoRef.current) {
      screenVideoRef.current.srcObject = null;
      screenVideoRef.current = null;
    }
    setScreenPeekActive(false);
    setScreenPreviewUrl(null);
  }, []);

  const startScreenPeek = useCallback(async () => {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      setLiveError("Screen sharing is unavailable in this browser.");
      return false;
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 2 },
        audio: false,
      });
      screenStreamRef.current = stream;
      const vid = document.createElement("video");
      vid.muted = true;
      vid.playsInline = true;
      vid.srcObject = stream;
      await vid.play();
      screenVideoRef.current = vid;
      const track = stream.getVideoTracks()[0];
      if (track) {
        track.onended = () => {
          stopScreenPeek();
        };
      }
      setScreenPeekActive(true);
      window.setTimeout(() => captureScreenSnapshot(), 250);
      return true;
    } catch (exc) {
      setLiveError(exc instanceof Error ? exc.message : "Screen peek permission canceled");
      return false;
    }
  }, [captureScreenSnapshot, stopScreenPeek]);

  const stopPlayback = useCallback(() => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // ignore
      }
    }
    activeSourcesRef.current.clear();
    nextPlayTimeRef.current = 0;
  }, []);

  const stopLiveVoice = useCallback((silent = false) => {
    broadcastVoiceLock(false);
    try {
      processorRef.current?.disconnect();
    } catch {
      // ignore
    }
    processorRef.current = null;

    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    if (capCtxRef.current) {
      void capCtxRef.current.close().catch(() => undefined);
      capCtxRef.current = null;
    }
    stopTts();
    stopPlayback();
    if (playCtxRef.current) {
      void playCtxRef.current.close().catch(() => undefined);
      playCtxRef.current = null;
    }
    playAnalyserRef.current = null;
    playBinsRef.current = null;
    if (wsRef.current) {
      const ws = wsRef.current;
      wsRef.current = null;
      try {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "audio_end" }));
        }
        ws.close();
      } catch {
        // ignore
      }
    }
    if (!silent && configRef.current?.chime_enabled && liveStatusRef.current !== "idle") {
      playMetisChime("sleep");
    }
    setLiveStatus("idle");

    // Persist live voice turns cleanly into thread history (synchronous ref clear avoids duplicate save on ws.onclose)
    const turnsSnap = liveTurnsRef.current;
    if (turnsSnap.length > 0) {
      const toolsSnap = [...liveToolsRef.current];
      const cardsSnap = [...liveCardsRef.current];
      const curTid = threadIdRef.current;
      const curModel = liveModelRef.current;
      liveTurnsRef.current = [];
      liveToolsRef.current = [];
      liveCardsRef.current = [];
      setLiveTurns([]);
      setLiveTools([]);
      setLiveCards([]);
      void (async () => {
        try {
          const saved = await metisApi.saveLiveTranscript({
            thread_id: curTid,
            model: curModel,
            turns: turnsSnap.map((t) => ({ role: t.role, text: t.text })),
            tool_steps: toolsSnap,
            cards: cardsSnap,
          });
          const det = await metisApi.getThread(saved.thread_id);
          setThreadId(det.thread.id);
          setMessages(det.messages || []);
          await refreshThreads();
        } catch {
          // non-fatal live transcript save error
        }
      })();
    }
  }, [broadcastVoiceLock, refreshThreads, stopPlayback, stopTts]);

  const queueAudioChunk = useCallback((b64: string) => {
    let ctx: AudioContext;
    let analyser: AnalyserNode;
    try {
      const ready = ensurePlaybackContext(24000);
      ctx = ready.ctx;
      analyser = ready.analyser;
    } catch {
      return;
    }
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => undefined);
    }
    const bytes = base64ToUint8Array(b64);
    const sampleCount = Math.floor(bytes.byteLength / 2);
    if (sampleCount <= 0) return;

    const buffer = ctx.createBuffer(1, sampleCount, 24000);
    const channelData = buffer.getChannelData(0);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for (let i = 0; i < sampleCount; i++) {
      channelData[i] = view.getInt16(i * 2, true) / 32768;
    }

    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(analyser);
    const startAt = Math.max(ctx.currentTime + 0.02, nextPlayTimeRef.current);
    nextPlayTimeRef.current = startAt + buffer.duration;
    activeSourcesRef.current.add(src);
    src.onended = () => {
      activeSourcesRef.current.delete(src);
      if (activeSourcesRef.current.size === 0 && wsRef.current?.readyState === WebSocket.OPEN) {
        setLiveStatus("listening");
      }
    };
    src.start(startAt);
    lastActivityRef.current = Date.now();
    setLiveStatus("speaking");
  }, []);

  const appendLiveTranscript = useCallback((role: "user" | "assistant", chunk: string) => {
    const txt = chunk.trim();
    if (!txt) return;
    lastActivityRef.current = Date.now();
    setLiveTurns((prev) => {
      if (prev.length > 0 && prev[prev.length - 1].role === role) {
        const last = prev[prev.length - 1];
        return [...prev.slice(0, -1), { ...last, text: `${last.text} ${txt}`.trim() }];
      }
      return [...prev.slice(-30), { id: `${Date.now()}-${Math.random()}`, role, text: txt }];
    });
  }, []);

  const startLiveVoice = useCallback(
    async (initialSpokenText?: string) => {
      if (liveStatusRef.current !== "idle" || peerVoiceActiveRef.current) return;
      if (import.meta.env.VITE_DEMO_MODE === "true") {
        setLiveError("Live Voice streaming requires a local Credenza server with Gemini Live API.");
        return;
      }
      stopTts();
      broadcastVoiceLock(true);
      setLiveError(null);
      setLiveStatus("connecting");
      lastActivityRef.current = Date.now();

      try {
        if (wakeRecRef.current) {
          try {
            wakeRecRef.current.stop();
          } catch {
            // ignore
          }
          wakeRecRef.current = null;
          setWakeListening(false);
        }

        if (configRef.current?.chime_enabled) {
          playMetisChime("wake");
        }

        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            channelCount: 1,
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        mediaStreamRef.current = stream;

        const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
        const qs = new URLSearchParams({
          app: "metis",
          voice: configRef.current?.voice || "Aoede",
        });
        const ws = new WebSocket(`${proto}//${window.location.host}/api/live/ws?${qs.toString()}`);
        wsRef.current = ws;

        ws.onmessage = (ev) => {
          try {
            const msg = JSON.parse(String(ev.data)) as Record<string, unknown>;
            const mtype = String(msg.type || "");
            if (mtype === "ready") {
              lastActivityRef.current = Date.now();
              liveModelRef.current = typeof msg.model === "string" ? msg.model : "";
              setLiveStatus("listening");
              if (initialSpokenText && initialSpokenText.trim()) {
                appendLiveTranscript("user", initialSpokenText.trim());
                ws.send(JSON.stringify({ type: "text", text: initialSpokenText.trim() }));
              }
            } else if (mtype === "audio" && typeof msg.data === "string") {
              queueAudioChunk(msg.data);
            } else if (mtype === "input_transcript" && typeof msg.text === "string") {
              appendLiveTranscript("user", msg.text);
            } else if (mtype === "output_transcript" && typeof msg.text === "string") {
              appendLiveTranscript("assistant", msg.text);
            } else if (mtype === "interrupted") {
              stopPlayback();
              setLiveStatus("listening");
            } else if (mtype === "turn_complete") {
              lastActivityRef.current = Date.now();
              if (activeSourcesRef.current.size === 0) {
                setLiveStatus("listening");
              }
            } else if (mtype === "tool_start") {
              lastActivityRef.current = Date.now();
              const callId = typeof msg.call_id === "string" ? msg.call_id : undefined;
              setLiveTools((prev) => [
                ...prev.slice(-14),
                { call_id: callId, tool: String(msg.tool || ""), status: "running", summary: "Running..." },
              ]);
            } else if (mtype === "tool_done") {
              lastActivityRef.current = Date.now();
              const callId = typeof msg.call_id === "string" ? msg.call_id : undefined;
              const doneStep: MetisToolStep = {
                call_id: callId,
                tool: String(msg.tool || ""),
                status: String(msg.status || "ok"),
                summary: String(msg.summary || ""),
                duration_ms: typeof msg.duration_ms === "number" ? msg.duration_ms : undefined,
              };
              setLiveTools((prev) => {
                let idx = callId ? prev.findIndex((t) => t.call_id === callId) : -1;
                if (idx < 0) {
                  for (let i = prev.length - 1; i >= 0; i--) {
                    if (prev[i].tool === doneStep.tool && prev[i].status === "running") {
                      idx = i;
                      break;
                    }
                  }
                }
                if (idx >= 0) {
                  const next = [...prev];
                  next[idx] = doneStep;
                  return next;
                }
                return [...prev.slice(-14), doneStep];
              });
              if (Array.isArray(msg.cards)) {
                setLiveCards(msg.cards as MetisActionCard[]);
              }
              if (Array.isArray(msg.ui_commands)) {
                dispatchUiCommands(msg.ui_commands as MetisUiCommand[]);
              }
              if (msg.mutated || (Array.isArray(msg.pending_actions) && msg.pending_actions.length > 0)) {
                void refreshState();
              }
            } else if (mtype === "error" && typeof msg.message === "string") {
              setLiveError(msg.message);
              stopLiveVoice(true);
            }
          } catch {
            // ignore malformed frame
          }
        };

        ws.onerror = () => {
          setLiveError("Live voice connection failed. Check Gemini API key in System Settings.");
          stopLiveVoice(true);
        };

        ws.onclose = () => {
          if (wsRef.current === ws) {
            stopLiveVoice(true);
          }
        };

        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        const capCtx = new AudioCtx();
        capCtxRef.current = capCtx;
        const srcNode = capCtx.createMediaStreamSource(stream);
        const micAnalyser = capCtx.createAnalyser();
        micAnalyser.fftSize = 128;
        micAnalyser.smoothingTimeConstant = 0.7;
        micAnalyserRef.current = micAnalyser;
        micBinsRef.current = new Uint8Array(new ArrayBuffer(micAnalyser.frequencyBinCount));
        srcNode.connect(micAnalyser);
        const proc = capCtx.createScriptProcessor(4096, 1, 1);
        processorRef.current = proc;

        proc.onaudioprocess = (e) => {
          if (liveMutedRef.current) return;
          if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
          const samples = e.inputBuffer.getChannelData(0);
          let sq = 0;
          for (let i = 0; i < samples.length; i += 8) {
            sq += samples[i] * samples[i];
          }
          const rms = Math.sqrt(sq / Math.max(1, samples.length / 8));
          if (rms > 0.015) {
            lastActivityRef.current = Date.now();
          }
          const pcm = downsampleTo16kPcm16(samples, capCtx.sampleRate);
          wsRef.current.send(JSON.stringify({ type: "audio", data: arrayBufferToBase64(pcm) }));
        };

        srcNode.connect(proc);
        proc.connect(capCtx.destination);
      } catch (exc) {
        setLiveError(exc instanceof Error ? exc.message : "Microphone access failed");
        stopLiveVoice(true);
      }
    },
    [appendLiveTranscript, broadcastVoiceLock, dispatchUiCommands, queueAudioChunk, refreshState, stopLiveVoice, stopPlayback, stopTts]
  );

  const speakText = useCallback(
    async (
      text: string,
      opts?: {
        voice?: string;
        speed?: number;
        engine?: string;
        orpheus_url?: string;
        orpheus_voice?: string;
        messageId?: string;
        waitForEnd?: boolean;
      }
    ) => {
      const clean = (text || "").trim();
      if (!clean) return;
      stopTts();
      const seq = ttsPlaySeqRef.current;
      setTtsError(null);
      try {
        const initReady = ensurePlaybackContext();
        if (initReady.ctx.state === "suspended") {
          await initReady.ctx.resume().catch(() => undefined);
        }

        const { buffer: wavBuf, engine: usedEngine } = await metisApi.synthesizeTts({
          text: clean,
          voice: opts?.voice || configRef.current?.tts_voice || "blend_transatlantic",
          speed: opts?.speed ?? configRef.current?.tts_speed ?? 1.0,
          engine: opts?.engine ?? configRef.current?.tts_engine,
          orpheus_url: opts?.orpheus_url ?? configRef.current?.orpheus_url,
          orpheus_voice: opts?.orpheus_voice ?? configRef.current?.orpheus_voice,
        });
        if (seq !== ttsPlaySeqRef.current) return;
        if (usedEngine) setLastTtsEngine(usedEngine);
        const { ctx, analyser } = ensurePlaybackContext();
        if (ctx.state === "suspended") {
          await ctx.resume().catch(() => undefined);
        }
        const decoded = await ctx.decodeAudioData(wavBuf.slice(0));
        if (seq !== ttsPlaySeqRef.current) return;
        const readyAfterDecode = ensurePlaybackContext();
        const src = readyAfterDecode.ctx.createBufferSource();
        src.buffer = decoded;
        src.connect(readyAfterDecode.analyser || analyser);
        ttsSourceRef.current = src;
        setTtsSpeaking(true);
        setActiveAudioSpeaker("metis");
        setSpeakingMessageId(opts?.messageId ?? "__custom__");

        const endPromise = opts?.waitForEnd
          ? new Promise<void>((resolve) => {
              let settled = false;
              const finish = () => {
                if (settled) return;
                settled = true;
                window.clearTimeout(safetyTimer);
                if (ttsEndResolveRef.current === finish) ttsEndResolveRef.current = null;
                resolve();
              };
              const safetyMs = Math.max(4_000, Math.min(35_000, Math.round(decoded.duration * 1000) + 1_500));
              const safetyTimer = window.setTimeout(finish, safetyMs);
              ttsEndResolveRef.current = finish;
            })
          : null;

        src.onended = () => {
          if (ttsSourceRef.current === src) {
            ttsSourceRef.current = null;
            setTtsSpeaking(false);
            setActiveAudioSpeaker(null);
            setSpeakingMessageId(null);
          }
          if (ttsEndResolveRef.current) {
            const done = ttsEndResolveRef.current;
            ttsEndResolveRef.current = null;
            done();
          }
        };
        src.start(0);
        if (endPromise) {
          await endPromise;
        }
      } catch (exc) {
        if (seq !== ttsPlaySeqRef.current) return;
        if (ttsEndResolveRef.current) {
          const done = ttsEndResolveRef.current;
          ttsEndResolveRef.current = null;
          done();
        }
        setTtsError(exc instanceof Error ? exc.message : "Local TTS playback failed.");
        setTtsSpeaking(false);
        setActiveAudioSpeaker(null);
        setSpeakingMessageId(null);
      }
    },
    [ensurePlaybackContext, stopTts]
  );

  const playAudioUrl = useCallback(
    async (
      url: string,
      opts?: { messageId?: string; speaker?: "metis" | "opponent"; onEnded?: () => void }
    ) => {
      const cleanUrl = (url || "").trim();
      if (!cleanUrl) return;
      stopTts();
      const seq = ttsPlaySeqRef.current;
      setTtsError(null);
      try {
        const initReady = ensurePlaybackContext();
        if (initReady.ctx.state === "suspended") {
          await initReady.ctx.resume().catch(() => undefined);
        }
        const resp = await fetch(cleanUrl, { credentials: "same-origin" });
        if (seq !== ttsPlaySeqRef.current) return;
        if (!resp.ok) {
          const txt = await resp.text().catch(() => "");
          throw new Error(txt.slice(0, 180) || `Audio request failed (HTTP ${resp.status})`);
        }
        const usedEngine = resp.headers.get("X-Metis-TTS-Engine");
        if (usedEngine === "orpheus" || usedEngine === "kokoro") {
          setLastTtsEngine(usedEngine);
        }
        const wavBuf = await resp.arrayBuffer();
        if (seq !== ttsPlaySeqRef.current) return;
        const { ctx } = ensurePlaybackContext();
        if (ctx.state === "suspended") {
          await ctx.resume().catch(() => undefined);
        }
        const decoded = await ctx.decodeAudioData(wavBuf.slice(0));
        if (seq !== ttsPlaySeqRef.current) return;
        const readyAfterDecode = ensurePlaybackContext();
        const src = readyAfterDecode.ctx.createBufferSource();
        src.buffer = decoded;
        src.connect(readyAfterDecode.analyser);
        ttsSourceRef.current = src;
        setTtsSpeaking(true);
        setActiveAudioSpeaker(opts?.speaker ?? "metis");
        setSpeakingMessageId(opts?.messageId ?? "__audio__");
        src.onended = () => {
          if (ttsSourceRef.current === src) {
            ttsSourceRef.current = null;
            setTtsSpeaking(false);
            setActiveAudioSpeaker(null);
            setSpeakingMessageId(null);
            opts?.onEnded?.();
          }
        };
        src.start(0);
      } catch (exc) {
        if (seq !== ttsPlaySeqRef.current) return;
        setTtsError(exc instanceof Error ? exc.message : "Broadcast audio playback failed.");
        setTtsSpeaking(false);
        setActiveAudioSpeaker(null);
        setSpeakingMessageId(null);
        throw exc;
      }
    },
    [ensurePlaybackContext, stopTts]
  );

  const playAudioBlob = useCallback(
    async (
      audio: Blob | ArrayBuffer,
      opts?: {
        messageId?: string;
        speaker?: "metis" | "opponent";
        engine?: "orpheus" | "kokoro" | null;
        onEnded?: () => void;
      }
    ) => {
      stopTts();
      const seq = ttsPlaySeqRef.current;
      setTtsError(null);
      try {
        const initReady = ensurePlaybackContext();
        if (initReady.ctx.state === "suspended") {
          await initReady.ctx.resume().catch(() => undefined);
        }
        if (opts?.engine === "orpheus" || opts?.engine === "kokoro") {
          setLastTtsEngine(opts.engine);
        }
        const wavBuf = audio instanceof Blob ? await audio.arrayBuffer() : audio;
        if (seq !== ttsPlaySeqRef.current) return;
        const { ctx } = ensurePlaybackContext();
        if (ctx.state === "suspended") {
          await ctx.resume().catch(() => undefined);
        }
        const decoded = await ctx.decodeAudioData(wavBuf.slice(0));
        if (seq !== ttsPlaySeqRef.current) return;
        const readyAfterDecode = ensurePlaybackContext();
        const src = readyAfterDecode.ctx.createBufferSource();
        src.buffer = decoded;
        src.connect(readyAfterDecode.analyser);
        ttsSourceRef.current = src;
        setTtsSpeaking(true);
        setActiveAudioSpeaker(opts?.speaker ?? "metis");
        setSpeakingMessageId(opts?.messageId ?? "__audio__");
        src.onended = () => {
          if (ttsSourceRef.current === src) {
            ttsSourceRef.current = null;
            setTtsSpeaking(false);
            setActiveAudioSpeaker(null);
            setSpeakingMessageId(null);
            opts?.onEnded?.();
          }
        };
        src.start(0);
      } catch (exc) {
        if (seq !== ttsPlaySeqRef.current) return;
        setTtsError(exc instanceof Error ? exc.message : "Audio playback failed.");
        setTtsSpeaking(false);
        setActiveAudioSpeaker(null);
        setSpeakingMessageId(null);
        throw exc;
      }
    },
    [ensurePlaybackContext, stopTts]
  );

  const getAudioEnergy = useCallback(() => {
    const readBands = (analyser: AnalyserNode | null, bins: Uint8Array<ArrayBuffer> | null) => {
      if (!analyser || !bins) return { avg: 0, bass: 0, mid: 0, high: 0 };
      analyser.getByteFrequencyData(bins);
      const n = bins.length;
      if (n === 0) return { avg: 0, bass: 0, mid: 0, high: 0 };
      const bEnd = Math.max(1, Math.floor(n * 0.16));
      const mEnd = Math.max(bEnd + 1, Math.floor(n * 0.55));
      let sB = 0, sM = 0, sH = 0, sAll = 0;
      for (let i = 0; i < n; i++) {
        const v = bins[i] / 255;
        sAll += v;
        if (i < bEnd) sB += v;
        else if (i < mEnd) sM += v;
        else sH += v;
      }
      return {
        avg: sAll / n,
        bass: sB / bEnd,
        mid: sM / Math.max(1, mEnd - bEnd),
        high: sH / Math.max(1, n - mEnd),
      };
    };
    const p = readBands(playAnalyserRef.current, playBinsRef.current);
    const m = readBands(micAnalyserRef.current, micBinsRef.current);
    return { voice: Math.min(1, p.avg * 1.9), mic: Math.min(1, m.avg * 2.1), bass: p.bass, mid: p.mid, high: p.high };
  }, []);

  const consolidateMemories = useCallback(
    async (force = false) => {
      const res = await metisApi.consolidateMemories({ force });
      await refreshState();
      return res;
    },
    [refreshState]
  );

  const approvePendingMemory = useCallback(
    async (memoryId: number, patch: { title?: string; content?: string; category?: string; importance?: number; pinned?: boolean; entity_tags?: string; review_at?: string | null } = {}) => {
      const saved = await metisApi.approveMemory(memoryId, patch);
      await refreshState();
      return saved;
    },
    [refreshState]
  );

  const dismissPendingMemory = useCallback(
    async (memoryId: number) => {
      await metisApi.dismissMemory(memoryId);
      await refreshState();
    },
    [refreshState]
  );

  const markDecisionReviewed = useCallback(
    async (memoryId: number, nextReviewAt?: string | null) => {
      const saved = await metisApi.markDecisionReviewed(memoryId, nextReviewAt);
      await refreshState();
      return saved;
    },
    [refreshState]
  );

  const toggleLiveVoice = useCallback(() => {
    if (liveStatusRef.current === "idle") {
      void startLiveVoice();
    } else {
      stopLiveVoice();
    }
  }, [startLiveVoice, stopLiveVoice]);

  // Stream Screen Peek frames into active Live Voice session every 1.5s
  useEffect(() => {
    if (!screenPeekActive || liveStatus === "idle") return;
    const id = window.setInterval(() => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
      const b64 = captureScreenSnapshot();
      if (b64) {
        wsRef.current.send(JSON.stringify({ type: "video", data: b64, mimeType: "image/jpeg" }));
      }
    }, 1500);
    return () => window.clearInterval(id);
  }, [screenPeekActive, liveStatus, captureScreenSnapshot]);

  // Silence auto-sleep timer while Live Voice is open
  useEffect(() => {
    if (liveStatus !== "listening" && liveStatus !== "speaking") return;
    const timeoutMs = Math.max(15_000, (config?.auto_sleep_silence_sec ?? 45) * 1000);
    const id = window.setInterval(() => {
      if (liveStatusRef.current === "listening" && Date.now() - lastActivityRef.current >= timeoutMs) {
        stopLiveVoice(false);
      }
    }, 2000);
    return () => window.clearInterval(id);
  }, [liveStatus, config?.auto_sleep_silence_sec, stopLiveVoice]);

  // Local browser wake-word ("Metis") standby loop when On Duty & Live WS is idle
  useEffect(() => {
    if (!onDuty || liveStatus !== "idle") {
      if (wakeRecRef.current) {
        try {
          wakeRecRef.current.stop();
        } catch {
          // ignore
        }
        wakeRecRef.current = null;
      }
      setWakeListening(false);
      return;
    }

    const winAny = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const RecCtor = winAny.SpeechRecognition || winAny.webkitSpeechRecognition;
    if (!RecCtor) return;

    let cancelled = false;
    const rec = new RecCtor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = "en-US";
    wakeRecRef.current = rec;

    rec.onresult = (ev) => {
      if (cancelled || liveStatusRef.current !== "idle" || peerVoiceActiveRef.current) return;
      if (typeof window !== "undefined" && "speechSynthesis" in window && window.speechSynthesis.speaking) {
        return;
      }
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const transcript = String(ev.results[i][0]?.transcript || "").trim();
        const m = transcript.match(/^(.*?)\b(?:hey\s+metis|ok\s+metis|okay\s+metis|yo\s+metis|metis)\b[,:\s?!.]*(.*)$/i);
        if (m) {
          const prefix = (m[1] || "").replace(/^[\s,.:;?!-]+|[\s,.:;?!-]+$/g, "").trim();
          const remainder = (m[2] || "").trim();
          const pureWakePrefix = /^(?:hey|ok|okay|yo|hi|hello|uh|um)?$/i.test(prefix);
          let spokenArg: string | undefined;
          if (!pureWakePrefix && prefix.length >= 3) {
            spokenArg = transcript;
          } else if (remainder.length >= 3) {
            spokenArg = remainder;
          }
          try {
            rec.stop();
          } catch {
            // ignore
          }
          setWakeListening(false);
          if (surface === "companion") {
            window.setTimeout(() => {
              if (!cancelled && !peerVoiceActiveRef.current && liveStatusRef.current === "idle") {
                void startLiveVoice(spokenArg);
              }
            }, 180);
          } else {
            void startLiveVoice(spokenArg);
          }
          return;
        }
      }
    };

    rec.onerror = () => {
      if (!cancelled) setWakeListening(false);
    };

    rec.onend = () => {
      if (cancelled) return;
      setWakeListening(false);
      if (onDutyRef.current && liveStatusRef.current === "idle") {
        window.setTimeout(() => {
          if (!cancelled && onDutyRef.current && liveStatusRef.current === "idle") {
            try {
              rec.start();
              setWakeListening(true);
            } catch {
              // ignore restart error
            }
          }
        }, 450);
      }
    };

    try {
      rec.start();
      setWakeListening(true);
    } catch {
      setWakeListening(false);
    }

    return () => {
      cancelled = true;
      try {
        rec.stop();
      } catch {
        // ignore
      }
      wakeRecRef.current = null;
      setWakeListening(false);
    };
  }, [onDuty, liveStatus, startLiveVoice, surface]);

  // Global Ctrl+Space push-to-talk toggle
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.code === "Space") {
        const tgt = e.target as HTMLElement | null;
        if (tgt && (tgt.tagName === "TEXTAREA" || tgt.tagName === "INPUT" || tgt.isContentEditable)) {
          return;
        }
        e.preventDefault();
        toggleLiveVoice();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleLiveVoice]);

  useEffect(() => {
    return () => {
      stopLiveVoice(true);
      stopScreenPeek();
      localRecRef.current?.cancel();
      localRecRef.current = null;
    };
  }, [stopLiveVoice, stopScreenPeek]);

  const cancelLocalAudio = useCallback(() => {
    localRecRef.current?.cancel();
    localRecRef.current = null;
    setLocalAudioState("idle");
    setLocalAudioError(null);
  }, []);

  const toggleLocalAudio = useCallback(
    async (mode: "chat" | "memo"): Promise<MetisLocalAudioResponse | null> => {
      const curState = localAudioStateRef.current;
      if (curState === "processing") return null;

      const targetRecordingState = mode === "memo" ? "recording_memo" : "recording_chat";
      if (curState === "idle") {
        setLocalAudioError(null);
        if (liveStatusRef.current !== "idle") {
          stopLiveVoice(true);
        }
        try {
          const sess = await startLocalWavRecorder();
          localRecRef.current = sess;
          setLocalAudioState(targetRecordingState);
        } catch (exc) {
          setLocalAudioError(exc instanceof Error ? exc.message : "Microphone access failed");
        }
        return null;
      }

      if (curState !== targetRecordingState) {
        cancelLocalAudio();
        return null;
      }

      const sess = localRecRef.current;
      localRecRef.current = null;
      if (!sess) {
        setLocalAudioState("idle");
        return null;
      }

      setLocalAudioState("processing");
      setLocalAudioError(null);
      try {
        const rec = await sess.stop();
        if (rec.durationSec < 0.3 || !rec.wavBase64) {
          setLocalAudioError("Clip too short — speak for at least half a second and click stop.");
          setLocalAudioState("idle");
          return null;
        }
        const res = await metisApi.sendLocalAudio({
          audio_wav_b64: rec.wavBase64,
          mode,
          thread_id: mode === "chat" ? threadIdRef.current : null,
          channel: surface === "companion" ? "companion" : "web",
          active_context: activeContextRef.current,
          speed_mode: mode === "chat" ? speedModeRef.current : undefined,
        });
        if (mode === "chat" && res.chat) {
          const chatRes = res.chat;
          const userMsg: MetisThreadMessage = {
            id: Date.now(),
            thread_id: chatRes.thread_id,
            role: "user",
            content: res.transcript,
            tool_steps: [],
            cards: [],
            model: res.audio_model || "",
            created_at: new Date().toISOString(),
          };
          setThreadId(chatRes.thread_id);
          setMessages((prev) => [...prev, userMsg, chatRes.message]);
          if (chatRes.active_game !== undefined) setActiveGame(chatRes.active_game);
          if (chatRes.ui_commands && chatRes.ui_commands.length > 0) {
            dispatchUiCommands(chatRes.ui_commands);
          }
          void refreshThreads();
        }
        void refreshState();
        setLocalAudioState("idle");
        return res;
      } catch (exc) {
        setLocalAudioError(exc instanceof Error ? exc.message : "Local audio processing failed");
        setLocalAudioState("idle");
        return null;
      }
    },
    [cancelLocalAudio, dispatchUiCommands, refreshState, refreshThreads, stopLiveVoice, surface]
  );

  const sendChat = useCallback(
    async (
      text: string,
      opts?: { newThread?: boolean; nudgeId?: number | null; speedModeOverride?: MetisSpeedMode; replyStyleOverride?: MetisReplyStyle }
    ) => {
      const clean = text.trim();
      if (!clean || chatLoading) return;
      setChatError(null);

      // If Live Voice WS is actively connected (and not opening a dedicated nudge walkthrough), forward text straight into live call
      if (
        !opts?.newThread &&
        wsRef.current &&
        wsRef.current.readyState === WebSocket.OPEN &&
        liveStatusRef.current !== "idle"
      ) {
        lastActivityRef.current = Date.now();
        appendLiveTranscript("user", clean);
        wsRef.current.send(JSON.stringify({ type: "text", text: clean }));
        return;
      }

      const targetThreadId = opts?.newThread ? null : threadId;
      const optimisticUser: MetisThreadMessage = {
        id: Date.now(),
        thread_id: targetThreadId ?? 0,
        role: "user",
        content: clean,
        tool_steps: [],
        cards: [],
        model: "",
        created_at: new Date().toISOString(),
      };
      if (opts?.newThread) {
        setThreadId(null);
        setMessages([optimisticUser]);
      } else {
        setMessages((prev) => [...prev, optimisticUser]);
      }
      setChatLoading(true);
      setStreamStatus("Thinking...");
      setStreamText("");
      setStreamTools([]);
      let receivedStreamData = false;
      const autoSpeakStreaming =
        Boolean(configRef.current?.tts_auto_speak) &&
        !inQuietHoursRef.current &&
        liveStatusRef.current === "idle";
      if (autoSpeakStreaming) {
        startStreamingTts("__streaming__");
      }
      try {
        const snap = screenPeekActive ? captureScreenSnapshot() : null;
        const joinedTranscript = liveTranscriptRef.current.map((c) => c.text).join(" ").trim();
        const mergedContext = joinedTranscript
          ? {
              ...(activeContextRef.current || {}),
              live_transcript_source: tabSourceRef.current || "Tab Audio",
              live_transcript: joinedTranscript.slice(-3600),
            }
          : activeContextRef.current;
        const reqPayload = {
          message: clean,
          thread_id: targetThreadId,
          channel: surface === "companion" ? "companion" : "web",
          active_context: mergedContext,
          screen_image_b64: snap,
          nudge_id: opts?.nudgeId ?? null,
          speed_mode: opts?.speedModeOverride ?? speedMode,
          reply_style: opts?.replyStyleOverride ?? replyStyle,
        };
        let res;
        try {
          res = await metisApi.chatStream(reqPayload, (ev) => {
            receivedStreamData = true;
            if (ev.event === "status" && ev.data && typeof ev.data === "object") {
              const lbl = (ev.data as { label?: string }).label;
              if (lbl) setStreamStatus(lbl);
            } else if (ev.event === "tool_done" && ev.data && typeof ev.data === "object") {
              setStreamTools((prev) => [...prev, ev.data as MetisToolStep]);
            } else if (ev.event === "delta" && ev.data && typeof ev.data === "object") {
              const txt = (ev.data as { text?: string }).text;
              if (txt) {
                setStreamText((prev) => prev + txt);
                if (autoSpeakStreaming) pushStreamingTtsDelta(txt);
              }
            }
          });
        } catch (streamErr) {
          if (receivedStreamData) throw streamErr;
          res = await metisApi.chat(reqPayload);
        }
        setThreadId(res.thread_id);
        const msgWithTimings: MetisThreadMessage = {
          ...res.message,
          quick_replies: res.quick_replies ?? res.message.quick_replies ?? [],
          ...(res.timings ? { timings: res.timings } : {}),
        };
        setMessages((prev) => [...prev, msgWithTimings]);
        if (res.active_game !== undefined) setActiveGame(res.active_game);
        if (res.ui_commands && res.ui_commands.length > 0) {
          dispatchUiCommands(res.ui_commands);
        }
        if (autoSpeakStreaming && res.reply) {
          finishStreamingTts(res.reply, String(res.message?.id ?? ""));
        } else if (autoSpeakStreaming) {
          stopTts();
        }
        void refreshState();
        void refreshThreads();
      } catch (exc) {
        if (autoSpeakStreaming) stopTts();
        setChatError(exc instanceof Error ? exc.message : "Failed to reach Metis");
      } finally {
        setChatLoading(false);
        setStreamStatus(null);
        setStreamText("");
        setStreamTools([]);
      }
    },
    [appendLiveTranscript, captureScreenSnapshot, chatLoading, dispatchUiCommands, finishStreamingTts, pushStreamingTtsDelta, refreshState, refreshThreads, replyStyle, screenPeekActive, speedMode, startStreamingTts, stopTts, surface, threadId]
  );

  const resetChat = useCallback(() => {
    setThreadId(null);
    setMessages([]);
    setChatError(null);
    setLiveTurns([]);
    setLiveTools([]);
    setLiveCards([]);
  }, []);

  const resolvePendingAction = useCallback(
    async (actionId: number, approve: boolean) => {
      await metisApi.resolveAction(actionId, approve);
      await refreshState();
    },
    [refreshState]
  );

  const markAllNudgesRead = useCallback(async () => {
    await metisApi.markNudgesRead();
    setUnreadNudgeCount(0);
    setNudges((prev) => prev.map((n) => ({ ...n, read: true })));
  }, []);

  const markNudgeRead = useCallback(async (nudgeId: number) => {
    setNudges((prev) => {
      const next = prev.map((n) => (n.id === nudgeId ? { ...n, read: true } : n));
      setUnreadNudgeCount(next.filter((n) => !n.read).length);
      return next;
    });
    await metisApi.markNudgesRead([nudgeId]).catch(() => undefined);
  }, []);

  const dismissNudge = useCallback(async (nudgeId: number) => {
    setNudges((prev) => {
      const next = prev.filter((n) => n.id !== nudgeId);
      setUnreadNudgeCount(next.filter((n) => !n.read).length);
      return next;
    });
    await metisApi.dismissNudges({ nudge_ids: [nudgeId] });
  }, []);

  const clearReadNudges = useCallback(async () => {
    setNudges((prev) => {
      const next = prev.filter((n) => !n.read);
      setUnreadNudgeCount(next.filter((n) => !n.read).length);
      return next;
    });
    await metisApi.dismissNudges({ read_only: true });
  }, []);

  const clearAllNudges = useCallback(async () => {
    setNudges([]);
    setUnreadNudgeCount(0);
    await metisApi.dismissNudges({});
  }, []);

  const broadcastTasksChanged = useCallback(() => {
    if (typeof BroadcastChannel === "undefined") return;
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "tasks_changed" });
      ch.close();
    } catch {
      // ignore
    }
  }, []);

  const refreshTasks = useCallback(async () => {
    const res = await metisApi.listTasks("all", 80);
    setTasks(res.tasks || []);
    setOpenTaskCount((res.tasks || []).filter((t) => t.status === "open").length);
    return res.tasks || [];
  }, []);

  const createTask = useCallback(
    async (payload: {
      title: string;
      notes?: string;
      due_at?: string | null;
      priority?: number;
      app_tag?: string;
      recurrence?: string;
      pinned_today?: boolean;
      source?: string;
    }) => {
      const res = await metisApi.createTask(payload);
      await refreshTasks();
      broadcastTasksChanged();
      return res.task;
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const updateTask = useCallback(
    async (
      taskId: number,
      payload: {
        title?: string;
        notes?: string;
        status?: "open" | "done" | string;
        due_at?: string | null;
        clear_due_at?: boolean;
        priority?: number;
        app_tag?: string;
        recurrence?: string;
        pinned_today?: boolean;
      }
    ) => {
      const res = await metisApi.updateTask(taskId, payload);
      await refreshTasks();
      broadcastTasksChanged();
      return res.task;
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const toggleTaskDone = useCallback(
    async (task: MetisTask) => {
      const nextStatus = task.status === "done" ? "open" : "done";
      await metisApi.updateTask(task.id, { status: nextStatus });
      await refreshTasks();
      broadcastTasksChanged();
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const toggleTaskPin = useCallback(
    async (task: MetisTask) => {
      await metisApi.updateTask(task.id, { pinned_today: !task.pinned_today });
      await refreshTasks();
      broadcastTasksChanged();
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const completeTask = useCallback(
    async (taskId: number) => {
      await metisApi.updateTask(taskId, { status: "done" });
      await refreshTasks();
      broadcastTasksChanged();
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const snoozeTask = useCallback(
    async (taskId: number, presetOrDue = "1h") => {
      const res = await metisApi.snoozeTask(taskId, presetOrDue);
      await refreshTasks();
      broadcastTasksChanged();
      return res.task;
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const deleteTask = useCallback(
    async (taskId: number) => {
      await metisApi.deleteTask(taskId);
      await refreshTasks();
      broadcastTasksChanged();
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const bulkTriageTasks = useCallback(
    async (action: "clear_done" | "defer_overdue") => {
      const res = await metisApi.bulkTriageTasks(action);
      setTasks(res.tasks || []);
      await refreshTasks();
      broadcastTasksChanged();
      return res;
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const snoozeNudge = useCallback(
    async (nudgeId: number, presetOrDue = "1h") => {
      setNudges((prev) => {
        const next = prev.filter((n) => n.id !== nudgeId);
        setUnreadNudgeCount(next.filter((n) => !n.read).length);
        return next;
      });
      await metisApi.snoozeNudge(nudgeId, presetOrDue);
      await refreshTasks();
      broadcastTasksChanged();
    },
    [broadcastTasksChanged, refreshTasks]
  );

  const refreshPhrases = useCallback(async () => {
    const res = await metisApi.listPhrases();
    setPhrases(res.phrases || []);
    return res.phrases || [];
  }, []);

  const createPhrase = useCallback(
    async (payload: { label: string; prompt: string; app_scope?: string; sort_order?: number }) => {
      const res = await metisApi.createPhrase(payload);
      await refreshPhrases();
      return res.phrase;
    },
    [refreshPhrases]
  );

  const updatePhrase = useCallback(
    async (phraseId: number, payload: { label?: string; prompt?: string; app_scope?: string; sort_order?: number }) => {
      const res = await metisApi.updatePhrase(phraseId, payload);
      await refreshPhrases();
      return res.phrase;
    },
    [refreshPhrases]
  );

  const deletePhrase = useCallback(
    async (phraseId: number) => {
      await metisApi.deletePhrase(phraseId);
      await refreshPhrases();
    },
    [refreshPhrases]
  );

  const appendToDeskPad = useCallback(
    async (snippet: string) => {
      const clean = snippet.trim();
      if (!clean) return null;
      const res = await metisApi.manageDeskPad({ action: "append", content: clean, updated_by: "user" });
      if (res?.pad) setDeskPad(res.pad);
      return res?.pad ?? null;
    },
    []
  );

  return {
    config,
    inQuietHours,
    pendingActions,
    nudges,
    unreadNudgeCount,
    memories,
    pendingMemories,
    dueDecisions,
    ttsStatus,
    ttsSpeaking,
    activeAudioSpeaker,
    speakingMessageId,
    ttsError,
    lastTtsEngine,
    speakText,
    stopTts,
    playChime: playMetisChime,
    getAudioEnergy,
    consolidateMemories,
    approvePendingMemory,
    dismissPendingMemory,
    markDecisionReviewed,
    tasks,
    openTaskCount,
    phrases,
    activeContext,
    activeGame,
    deskTimer,
    setDeskTimer,
    deskPad,
    setDeskPad,
    ambientMood,
    latestMoodDrop,
    threads,
    threadId,
    messages,
    chatLoading,
    chatError,
    speedMode,
    setSpeedMode,
    replyStyle,
    setReplyStyle,
    streamStatus,
    streamText,
    streamTools,
    onDuty,
    setOnDuty,
    wakeSupported,
    wakeListening,
    liveStatus,
    liveMuted,
    setLiveMuted,
    liveError,
    liveTurns,
    liveTools,
    liveCards,
    screenPeekActive,
    screenPreviewUrl,
    tabListenActive,
    tabListenBusy,
    tabListenSource,
    tabListenError,
    liveTranscriptChunks,
    liveTranscriptText,
    localAudioState,
    localAudioError,
    refreshState,
    refreshThreads,
    selectThread,
    deleteThread,
    sendChat,
    resetChat,
    toggleLocalAudio,
    playAudioUrl,
    playAudioBlob,
    cancelLocalAudio,
    startLiveVoice,
    stopLiveVoice,
    toggleLiveVoice,
    startScreenPeek,
    stopScreenPeek,
    startTabListen,
    stopTabListen,
    toggleTabListen,
    clearLiveTranscript,
    pinCurrentTranscriptToNooner,
    resolvePendingAction,
    markAllNudgesRead,
    markNudgeRead,
    dismissNudge,
    snoozeNudge,
    clearReadNudges,
    clearAllNudges,
    refreshTasks,
    createTask,
    updateTask,
    toggleTaskDone,
    toggleTaskPin,
    completeTask,
    snoozeTask,
    deleteTask,
    bulkTriageTasks,
    refreshPhrases,
    createPhrase,
    updatePhrase,
    deletePhrase,
    appendToDeskPad,
    setActiveGame,
  };
}

export type MetisController = ReturnType<typeof useMetisController>;
