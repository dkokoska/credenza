import { useCallback, useEffect, useRef, useState } from "react";
import { metisApi } from "./api";
import type { MetisCoWatchFootnote } from "./types";
import type { MetisController } from "./useMetisController";

const MIN_ANALYZE_INTERVAL_MS = 15_000;
const FAST_BATCH_CHARS = 220;
const FAST_BATCH_CHUNKS = 3;
const MIN_WORDS = 6;
const MAX_FOOTNOTES = 40;

export interface UseMetisCoWatchOptions {
  controller: MetisController;
  isBusy?: boolean;
}

export function useMetisCoWatch({
  controller,
  isBusy = false,
}: UseMetisCoWatchOptions) {
  const [footnotes, setFootnotes] = useState<MetisCoWatchFootnote[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  // Silent footnotes by default — explicit user toggle required to speak callouts aloud
  const [speakCallouts, setSpeakCallouts] = useState(false);
  const [lastError, setLastError] = useState<string | null>(null);

  const processedCountRef = useRef(0);
  const lastAnalyzeAtRef = useRef(0);
  const seenKeysRef = useRef<Set<string>>(new Set());
  const inFlightRef = useRef(false);

  const controllerRef = useRef(controller);
  controllerRef.current = controller;
  const speakCalloutsRef = useRef(speakCallouts);
  speakCalloutsRef.current = speakCallouts;
  const isBusyRef = useRef(isBusy);
  isBusyRef.current = isBusy;

  const maybeAnalyze = useCallback(async (forceDue = false) => {
    const ctrl = controllerRef.current;
    const chunks = ctrl.liveTranscriptChunks;
    if (chunks.length < processedCountRef.current) {
      processedCountRef.current = 0;
    }
    if (inFlightRef.current || chunks.length <= processedCountRef.current) return;

    const pendingChunks = chunks.slice(processedCountRef.current);
    const pendingText = pendingChunks.map((c) => c.text).join(" ").trim();
    const wordCount = pendingText ? pendingText.split(/\s+/).length : 0;
    if (wordCount < MIN_WORDS) return;

    const elapsed = Date.now() - lastAnalyzeAtRef.current;
    const dueByTime = elapsed >= MIN_ANALYZE_INTERVAL_MS;
    const dueBySize =
      pendingText.length >= FAST_BATCH_CHARS || pendingChunks.length >= FAST_BATCH_CHUNKS;

    if (!forceDue && !dueByTime && !dueBySize) return;

    const endIdx = chunks.length;
    const recentTranscript = chunks
      .slice(Math.max(0, endIdx - 12), endIdx)
      .map((c) => c.text)
      .join(" ")
      .slice(-1200);

    inFlightRef.current = true;
    processedCountRef.current = endIdx;
    lastAnalyzeAtRef.current = Date.now();
    setAnalyzing(true);
    setLastError(null);

    try {
      const res = await metisApi.analyzeCoWatch({
        chunk_text: pendingText,
        recent_transcript: recentTranscript,
        source_label: ctrl.tabListenSource || "Tab Audio",
        seen_keys: Array.from(seenKeysRef.current).slice(-40),
      });
      const incoming = (res.footnotes || []).filter((f) => {
        const dk = (f.dedup_key || f.id || "").trim();
        if (!dk || seenKeysRef.current.has(dk)) return false;
        seenKeysRef.current.add(dk);
        return true;
      });
      if (incoming.length > 0) {
        setFootnotes((prev) => [...incoming, ...prev].slice(0, MAX_FOOTNOTES));
        const liveCtrl = controllerRef.current;
        if (
          speakCalloutsRef.current &&
          !liveCtrl.inQuietHours &&
          !liveCtrl.ttsSpeaking &&
          !isBusyRef.current &&
          incoming[0].spoken_text
        ) {
          void liveCtrl.speakText(incoming[0].spoken_text, {
            messageId: `cowatch-${incoming[0].id}`,
          });
        }
      }
    } catch (err) {
      setLastError(err instanceof Error ? err.message : "Co-Watch analysis failed.");
    } finally {
      inFlightRef.current = false;
      setAnalyzing(false);
    }
  }, []);

  // React to new transcript chunks
  useEffect(() => {
    void maybeAnalyze(false);
  }, [controller.liveTranscriptChunks.length, maybeAnalyze]);

  // Flush trailing chunks once 15s passes while actively listening
  useEffect(() => {
    if (!controller.tabListenActive) return;
    const id = window.setInterval(() => {
      void maybeAnalyze(false);
    }, 5_000);
    return () => window.clearInterval(id);
  }, [controller.tabListenActive, maybeAnalyze]);

  const dismissFootnote = useCallback((id: string) => {
    setFootnotes((prev) => prev.filter((f) => f.id !== id));
  }, []);

  const clearFootnotes = useCallback(() => {
    setFootnotes([]);
    seenKeysRef.current.clear();
    setLastError(null);
  }, []);

  return {
    footnotes,
    analyzing,
    speakCallouts,
    setSpeakCallouts,
    dismissFootnote,
    clearFootnotes,
    lastError,
  };
}

export type MetisCoWatchState = ReturnType<typeof useMetisCoWatch>;
