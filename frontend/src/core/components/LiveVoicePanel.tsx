import React, { useEffect, useRef, useState } from "react";
import {
  BookmarkCheck,
  Cpu,
  Mic,
  MicOff,
  PhoneCall,
  PhoneOff,
  Send,
  Volume2,
  X,
} from "lucide-react";

import type { AppId } from "../types";

interface TranscriptEntry {
  id: string;
  role: "user" | "assistant";
  text: string;
}

interface LiveToolStep {
  call_id: string;
  tool: string;
  status: "running" | "ok" | "error";
  summary: string;
  duration_ms?: number;
}

interface Props {
  app: AppId;
  tripId?: number | null;
  smiles?: string;
  compoundName?: string;
  onDataMutated?: () => void;
  onTranscriptSaved?: (res: { thread_id: number; message_id: number }) => void;
  onClose?: () => void;
}

const VOICES = ["Aoede", "Puck", "Charon", "Kore", "Fenrir"] as const;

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

export const LiveVoicePanel: React.FC<Props> = ({
  app,
  tripId,
  smiles = "",
  compoundName = "",
  onDataMutated,
  onTranscriptSaved,
  onClose,
}) => {
  const [status, setStatus] = useState<"idle" | "connecting" | "listening" | "speaking">("idle");
  const [activeModel, setActiveModel] = useState<string>("gemini-4-live");
  const [voice, setVoice] = useState<string>("Aoede");
  const [muted, setMuted] = useState(false);
  const [interactionStatus, setInteractionStatus] = useState<string>("");
  const [err, setErr] = useState<string | null>(null);
  const [textNote, setTextNote] = useState("");
  const [turns, setTurns] = useState<TranscriptEntry[]>([]);
  const [tools, setTools] = useState<LiveToolStep[]>([]);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const capCtxRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const playCtxRef = useRef<AudioContext | null>(null);
  const nextPlayTimeRef = useRef<number>(0);
  const activeSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const mutedRef = useRef(false);
  const suggestedStopsRef = useRef<unknown[]>([]);
  const moleculeCardsRef = useRef<unknown[]>([]);
  const cardsRef = useRef<unknown[]>([]);
  const listEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, tools.length]);

  const stopPlayback = () => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // ignore already stopped
      }
    }
    activeSourcesRef.current.clear();
    nextPlayTimeRef.current = 0;
  };

  const cleanupCall = () => {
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
    stopPlayback();
    if (playCtxRef.current) {
      void playCtxRef.current.close().catch(() => undefined);
      playCtxRef.current = null;
    }
    if (wsRef.current) {
      try {
        if (wsRef.current.readyState === WebSocket.OPEN || wsRef.current.readyState === WebSocket.CONNECTING) {
          wsRef.current.close();
        }
      } catch {
        // ignore
      }
      wsRef.current = null;
    }
    setStatus("idle");
    setInteractionStatus("");
  };

  useEffect(() => {
    return () => {
      cleanupCall();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const appendTranscript = (role: "user" | "assistant", text: string) => {
    const clean = text;
    if (!clean) return;
    setTurns((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === role) {
        const needsSpace = last.text.length > 0 && !/\s$/.test(last.text) && !/^[.,!?;:'"]/.test(clean);
        const updated = { ...last, text: last.text + (needsSpace ? " " : "") + clean.trimStart() };
        return [...prev.slice(0, -1), updated];
      }
      return [...prev, { id: `${Date.now()}-${Math.random()}`, role, text: clean.trimStart() }];
    });
  };

  const playAudioChunk = (b64: string) => {
    let ctx = playCtxRef.current;
    if (!ctx) {
      ctx = new AudioContext({ sampleRate: 24000 });
      playCtxRef.current = ctx;
      nextPlayTimeRef.current = 0;
    }
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => undefined);
    }
    const rawBytes = base64ToUint8Array(b64);
    const sampleCount = Math.floor(rawBytes.byteLength / 2);
    if (sampleCount <= 0) return;

    const view = new DataView(rawBytes.buffer, rawBytes.byteOffset, sampleCount * 2);
    const floatData = new Float32Array(sampleCount);
    for (let i = 0; i < sampleCount; i++) {
      floatData[i] = view.getInt16(i * 2, true) / 32768;
    }
    const buffer = ctx.createBuffer(1, sampleCount, 24000);
    buffer.copyToChannel(floatData, 0);

    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);

    const startAt = Math.max(ctx.currentTime + 0.02, nextPlayTimeRef.current);
    nextPlayTimeRef.current = startAt + buffer.duration;
    activeSourcesRef.current.add(source);
    source.onended = () => {
      activeSourcesRef.current.delete(source);
      if (activeSourcesRef.current.size === 0 && wsRef.current?.readyState === WebSocket.OPEN) {
        setStatus("listening");
      }
    };
    source.start(startAt);
    setStatus("speaking");
  };

  const startCall = async () => {
    if (status !== "idle") return;
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      setErr("Live Voice streaming requires a local Credenza server with Gemini Live API.");
      return;
    }
    setErr(null);
    setSavedNotice(null);
    setStatus("connecting");
    suggestedStopsRef.current = [];
    moleculeCardsRef.current = [];
    cardsRef.current = [];

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      setErr(e instanceof Error ? `Microphone access denied: ${e.message}` : "Microphone permission denied.");
      setStatus("idle");
      return;
    }
    mediaStreamRef.current = stream;

    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({ app, voice });
    if (tripId != null) params.set("trip_id", String(tripId));
    if (smiles) params.set("smiles", smiles);
    if (compoundName) params.set("name", compoundName);

    const ws = new WebSocket(`${proto}//${window.location.host}/api/live/ws?${params.toString()}`);
    wsRef.current = ws;

    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(String(evt.data));
        if (msg.type === "ready") {
          setActiveModel(String(msg.model || "gemini-4-live"));
          setStatus("listening");
          try {
            const capCtx = new AudioContext();
            capCtxRef.current = capCtx;
            const src = capCtx.createMediaStreamSource(stream);
            const proc = capCtx.createScriptProcessor(2048, 1, 1);
            processorRef.current = proc;
            proc.onaudioprocess = (ev) => {
              if (mutedRef.current || ws.readyState !== WebSocket.OPEN) return;
              const f32 = ev.inputBuffer.getChannelData(0);
              const pcm = downsampleTo16kPcm16(f32, capCtx.sampleRate);
              ws.send(JSON.stringify({ type: "audio", data: arrayBufferToBase64(pcm) }));
            };
            src.connect(proc);
            proc.connect(capCtx.destination);
          } catch (micErr) {
            setErr(micErr instanceof Error ? micErr.message : "Audio capture failed");
          }
        } else if (msg.type === "audio" && msg.data) {
          playAudioChunk(String(msg.data));
        } else if (msg.type === "input_transcript" && msg.text) {
          appendTranscript("user", String(msg.text));
        } else if (msg.type === "output_transcript" && msg.text) {
          appendTranscript("assistant", String(msg.text));
        } else if (msg.type === "interrupted") {
          stopPlayback();
          setStatus("listening");
        } else if (msg.type === "turn_complete") {
          if (activeSourcesRef.current.size === 0) setStatus("listening");
        } else if (msg.type === "interaction_status") {
          setInteractionStatus(String(msg.status || ""));
        } else if (msg.type === "tool_start") {
          setTools((prev) => [
            ...prev,
            { call_id: String(msg.call_id), tool: String(msg.tool), status: "running", summary: "Running..." },
          ]);
        } else if (msg.type === "tool_done") {
          setTools((prev) =>
            prev.map((t) =>
              t.call_id === msg.call_id
                ? {
                    ...t,
                    status: msg.status === "ok" ? "ok" : "error",
                    summary: String(msg.summary || ""),
                    duration_ms: Number(msg.duration_ms || 0),
                  }
                : t
            )
          );
          if (Array.isArray(msg.suggested_stops) && msg.suggested_stops.length > 0) {
            suggestedStopsRef.current = [...suggestedStopsRef.current, ...msg.suggested_stops];
          }
          if (Array.isArray(msg.molecule_cards) && msg.molecule_cards.length > 0) {
            moleculeCardsRef.current = [...moleculeCardsRef.current, ...msg.molecule_cards];
          }
          if (Array.isArray(msg.cards) && msg.cards.length > 0) {
            cardsRef.current = [...cardsRef.current, ...msg.cards];
          }
          if (msg.mutated && onDataMutated) {
            onDataMutated();
          }
        } else if (msg.type === "error") {
          setErr(String(msg.message || "Live voice error"));
        }
      } catch {
        // ignore malformed frame
      }
    };

    ws.onerror = () => {
      setErr("WebSocket connection error during Live Voice session.");
    };

    ws.onclose = () => {
      cleanupCall();
    };
  };

  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    if (next && wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "audio_end" }));
    }
  };

  const sendLiveText = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = textNote.trim();
    if (!clean || wsRef.current?.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(JSON.stringify({ type: "text", text: clean }));
    appendTranscript("user", clean);
    setTextNote("");
  };

  const handleSaveToChat = async () => {
    if (turns.length === 0 || saving) return;
    setSaving(true);
    setErr(null);
    try {
      const resp = await fetch("/api/live/save-transcript", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          app,
          trip_id: tripId ?? null,
          model: activeModel,
          smiles,
          compound_name: compoundName,
          turns: turns.map((t) => ({ role: t.role, text: t.text })),
          tool_steps: tools
            .filter((t) => t.status !== "running")
            .map((t) => ({
              tool: t.tool,
              status: t.status,
              summary: t.summary,
              duration_ms: t.duration_ms ?? 0,
            })),
          suggested_stops: suggestedStopsRef.current,
          molecule_cards: moleculeCardsRef.current,
          cards: cardsRef.current,
        }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.detail || `Failed (${resp.status})`);
      }
      const saved = (await resp.json()) as { thread_id: number; message_id: number };
      setSavedNotice("Saved voice session into chat thread.");
      onTranscriptSaved?.(saved);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not save transcript");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="bg-slate-950/90 border border-cyan-500/40 rounded-xl p-3.5 space-y-3 text-xs shadow-lg">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={`w-2.5 h-2.5 rounded-full ${
              status === "listening"
                ? "bg-emerald-400 animate-pulse"
                : status === "speaking"
                ? "bg-cyan-400 animate-ping"
                : status === "connecting"
                ? "bg-amber-400 animate-pulse"
                : "bg-slate-600"
            }`}
          />
          <span className="font-bold text-slate-100">
            Live Voice Mode{" "}
            <span className="text-[10.5px] font-mono text-cyan-300 ml-1">{activeModel}</span>
          </span>
          {interactionStatus === "IN_PROGRESS" && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-200 text-[10px]">
              Thinking...
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <select
            value={voice}
            disabled={status !== "idle"}
            onChange={(e) => setVoice(e.target.value)}
            className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px] disabled:opacity-50"
            title="Live Voice Persona"
          >
            {VOICES.map((v) => (
              <option key={v} value={v}>
                Voice: {v}
              </option>
            ))}
          </select>

          {status === "idle" ? (
            <button
              type="button"
              onClick={() => void startCall()}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-[11px]"
            >
              <PhoneCall className="w-3.5 h-3.5" />
              Start Live Call
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={toggleMute}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold ${
                  muted
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                    : "bg-slate-900 border-slate-700 text-slate-200"
                }`}
              >
                {muted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5 text-emerald-400" />}
                {muted ? "Muted" : "Mic On"}
              </button>
              <button
                type="button"
                onClick={cleanupCall}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/45 text-rose-200 font-semibold text-[11px]"
              >
                <PhoneOff className="w-3.5 h-3.5" />
                End
              </button>
            </>
          )}

          {turns.length > 0 && (
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSaveToChat()}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold text-[11px] disabled:opacity-50"
            >
              <BookmarkCheck className="w-3.5 h-3.5" />
              {saving ? "Saving..." : "Save to Chat"}
            </button>
          )}

          {onClose && (
            <button
              type="button"
              onClick={() => {
                cleanupCall();
                onClose();
              }}
              className="p-1 text-slate-500 hover:text-slate-200"
              title="Close Live Voice Panel"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {status === "idle" && turns.length === 0 && (
        <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800 text-[11px] text-slate-400 flex items-center gap-2">
          <Volume2 className="w-4 h-4 text-cyan-400 shrink-0" />
          <span>
            Click <strong>Start Live Call</strong> to talk hands-free with real-time tools (use headphones to avoid echo; interrupt anytime mid-sentence). Save any voice conversation into a regular thread afterward.
          </span>
        </div>
      )}

      {tools.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {tools.map((t) => (
            <span
              key={t.call_id}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] ${
                t.status === "running"
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                  : t.status === "ok"
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                  : "bg-rose-500/15 border-rose-500/35 text-rose-200"
              }`}
            >
              <Cpu className="w-3 h-3" />
              <code>{t.tool}</code>
              {t.summary ? `· ${t.summary}` : ""}
            </span>
          ))}
        </div>
      )}

      {turns.length > 0 && (
        <div className="max-h-44 overflow-y-auto space-y-1.5 p-2.5 rounded-lg bg-slate-900/60 border border-slate-800 text-[11.5px]">
          {turns.map((t) => (
            <div key={t.id} className={t.role === "user" ? "text-sky-200" : "text-slate-200"}>
              <span className="font-bold uppercase text-[9.5px] mr-1.5 text-slate-400">
                {t.role === "user" ? "You:" : "Gemini:"}
              </span>
              {t.text}
            </div>
          ))}
          <div ref={listEndRef} />
        </div>
      )}

      {status !== "idle" && (
        <form onSubmit={sendLiveText} className="flex items-center gap-2">
          <input
            type="text"
            value={textNote}
            onChange={(e) => setTextNote(e.target.value)}
            placeholder="Optional: type dates, city name, or SMILES straight into the live call..."
            className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-[11.5px] text-slate-100"
          />
          <button
            type="submit"
            disabled={!textNote.trim()}
            className="px-2.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-[11px] disabled:opacity-40 inline-flex items-center gap-1"
          >
            <Send className="w-3 h-3" />
            Send
          </button>
        </form>
      )}

      {savedNotice && (
        <div className="p-2 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[11px]">
          {savedNotice}
        </div>
      )}
      {err && (
        <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300 text-[11px]">
          {err}
        </div>
      )}
    </div>
  );
};
