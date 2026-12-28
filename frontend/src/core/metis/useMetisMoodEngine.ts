import { useCallback, useEffect, useRef, useState } from "react";
import { metisApi } from "./api";
import {
  broadcastMoodChanged,
  broadcastMoodDrop,
  claimAmbientLeader,
  getAmbientChannel,
  hasSpokenDropId,
  markSpokenDropId,
  releaseAmbientLeader,
  type AmbientSurface,
} from "./moodAudioLock";
import type { MetisAmbientMood, MetisMoodDrop, MetisMoodInfo } from "./types";
import type { MetisChimeKind, MetisController } from "./useMetisController";

const DEFAULT_CATALOG: MetisMoodInfo[] = [
  { id: "lively", label: "Lively", tagline: "YouTube drops, stock moves & live alerts", accent: "cyan", cooldown_minutes: 15, tts_speed_mult: 1.04, auto_speak: true },
  { id: "calm", label: "Calm", tagline: "Stoic quotes & memory callbacks", accent: "gold", cooldown_minutes: 35, tts_speed_mult: 0.94, auto_speak: true },
  { id: "war_room", label: "War Room", tagline: "Strict high-signal alerts only", accent: "rose", cooldown_minutes: 5, tts_speed_mult: 1.06, auto_speak: true },
  { id: "socratic", label: "Socratic", tagline: "Devil's-advocate thesis questions", accent: "violet", cooldown_minutes: 35, tts_speed_mult: 0.97, auto_speak: true },
  { id: "silent", label: "Silent", tagline: "Zero voice — quiet thought ribbon only", accent: "slate", cooldown_minutes: 20, tts_speed_mult: 1.0, auto_speak: false },
];

const HEARTBEAT_INTERVAL_MS = 90_000;
const TYPING_GRACE_MS = 12_000;

function makeTabId(): string {
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function asChimeKind(raw?: string): MetisChimeKind | null {
  if (
    raw === "mood_lively" ||
    raw === "mood_calm" ||
    raw === "mood_war_room" ||
    raw === "mood_socratic"
  ) {
    return raw;
  }
  return null;
}

export interface UseMetisMoodEngineOptions {
  surface: AmbientSurface;
  controller: MetisController;
  isBusy: boolean;
}

export function useMetisMoodEngine({
  surface,
  controller,
  isBusy,
}: UseMetisMoodEngineOptions) {
  const [mood, setMood] = useState<MetisAmbientMood>("calm");
  const [catalog, setCatalog] = useState<MetisMoodInfo[]>(DEFAULT_CATALOG);
  const [latestDrop, setLatestDrop] = useState<MetisMoodDrop | null>(null);
  const [busyTrigger, setBusyTrigger] = useState(false);

  const tabIdRef = useRef<string>(makeTabId());
  const lastTypingAtRef = useRef<number>(0);
  const isBusyRef = useRef<boolean>(isBusy);
  isBusyRef.current = isBusy;
  const moodRef = useRef<MetisAmbientMood>(mood);
  moodRef.current = mood;
  const catalogRef = useRef<MetisMoodInfo[]>(catalog);
  catalogRef.current = catalog;
  const controllerRef = useRef<MetisController>(controller);
  controllerRef.current = controller;

  const speakDrop = useCallback(async (drop: MetisMoodDrop, opts?: { forceSpeak?: boolean }) => {
    const ctrl = controllerRef.current;
    if (!opts?.forceSpeak) {
      if (!drop.speak_allowed || moodRef.current === "silent") return;
      if (ctrl.inQuietHours || isBusyRef.current) return;
      if (Date.now() - lastTypingAtRef.current < TYPING_GRACE_MS) return;
      if (hasSpokenDropId(drop.id)) return;
      if (!claimAmbientLeader(surface, tabIdRef.current)) return;
    }

    markSpokenDropId(drop.id);
    broadcastMoodDrop(drop.id);

    const chime = asChimeKind(drop.chime_kind);
    if (chime && ctrl.config?.chime_enabled !== false) {
      ctrl.playChime(chime);
      await new Promise((r) => window.setTimeout(r, 280));
    }

    const moodMeta = catalogRef.current.find((m) => m.id === (drop.mood as MetisAmbientMood));
    const baseSpeed = Number(ctrl.config?.tts_speed ?? 1.0);
    const mult = Number(moodMeta?.tts_speed_mult ?? 1.0);
    const speed = Math.max(0.8, Math.min(1.25, baseSpeed * mult));

    await ctrl.speakText(drop.spoken_text, {
      speed,
      messageId: `mood-${drop.id}`,
    });
  }, [surface]);

  const loadState = useCallback(async () => {
    try {
      const res = await metisApi.getMoodState();
      if (res.mood) setMood(res.mood);
      if (Array.isArray(res.catalog) && res.catalog.length > 0) setCatalog(res.catalog);
      if (res.latest) setLatestDrop(res.latest);
    } catch {
      // non-fatal
    }
  }, []);

  // Track recent typing in inputs/textareas so Metis never interrupts you mid-thought
  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null;
      if (!target) return;
      const tag = target.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || target.isContentEditable) {
        lastTypingAtRef.current = Date.now();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, []);

  // Load initial state & listen for cross-tab mood updates
  useEffect(() => {
    void loadState();
    const onLocalMood = (ev: Event) => {
      const detail = (ev as CustomEvent<{ mood?: MetisAmbientMood }>).detail;
      if (detail?.mood) setMood(detail.mood);
    };
    const ch = getAmbientChannel();
    const onChannelMsg = (ev: MessageEvent) => {
      const data = ev.data as { type?: string; mood?: MetisAmbientMood } | null;
      if (!data) return;
      if (data.type === "mood_changed" && data.mood) {
        setMood(data.mood);
        void loadState();
      } else if (data.type === "mood_drop") {
        void loadState();
      }
    };
    const onConfigUpdated = () => void loadState();

    window.addEventListener("metis-mood-updated", onLocalMood);
    window.addEventListener("metis-config-updated", onConfigUpdated);
    ch?.addEventListener("message", onChannelMsg);
    return () => {
      window.removeEventListener("metis-mood-updated", onLocalMood);
      window.removeEventListener("metis-config-updated", onConfigUpdated);
      ch?.removeEventListener("message", onChannelMsg);
    };
  }, [loadState]);

  // Interrupt-budgeted ambient heartbeat (single leader tab only)
  useEffect(() => {
    const tabId = tabIdRef.current;
    claimAmbientLeader(surface, tabId);

    const tick = async () => {
      if (!claimAmbientLeader(surface, tabId)) return;
      try {
        const res = await metisApi.runMoodHeartbeat(false);
        if (res.mood) setMood(res.mood);
        if (res.latest) setLatestDrop(res.latest);
        if (res.dropped && res.drop) {
          setLatestDrop(res.drop);
          void speakDrop(res.drop);
        }
      } catch {
        // non-fatal background tick
      }
    };

    const id = window.setInterval(() => {
      void tick();
    }, HEARTBEAT_INTERVAL_MS);

    return () => {
      window.clearInterval(id);
      releaseAmbientLeader(tabId);
    };
  }, [speakDrop, surface]);

  const selectMood = useCallback(async (nextMood: MetisAmbientMood) => {
    setMood(nextMood);
    broadcastMoodChanged(nextMood);
    try {
      const res = await metisApi.selectMood(nextMood);
      if (res.mood) setMood(res.mood);
      if (Array.isArray(res.catalog) && res.catalog.length > 0) setCatalog(res.catalog);
      if (res.latest) setLatestDrop(res.latest);
    } catch {
      void loadState();
    }
  }, [loadState]);

  const triggerNow = useCallback(async () => {
    if (busyTrigger) return;
    setBusyTrigger(true);
    try {
      const res = await metisApi.runMoodHeartbeat(true);
      if (res.mood) setMood(res.mood);
      if (res.dropped && res.drop) {
        setLatestDrop(res.drop);
        if (res.mood !== "silent") {
          void speakDrop(res.drop, { forceSpeak: true });
        } else {
          broadcastMoodDrop(res.drop.id);
        }
      } else if (res.latest) {
        setLatestDrop(res.latest);
      }
    } finally {
      setBusyTrigger(false);
    }
  }, [busyTrigger, speakDrop]);

  return {
    mood,
    catalog,
    latestDrop,
    busyTrigger,
    selectMood,
    triggerNow,
    speakDrop,
  };
}

export type MetisMoodEngine = ReturnType<typeof useMetisMoodEngine>;
