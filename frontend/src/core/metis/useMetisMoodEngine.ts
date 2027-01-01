import { useCallback, useEffect, useRef, useState } from "react";
import { metisApi } from "./api";
import { calmSoundscape, type CalmSoundscapeMode } from "./calmSoundscape";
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
  { id: "radio_dj", label: "Radio DJ", tagline: "Spotify FM host · ducks music every 3 songs", accent: "emerald", cooldown_minutes: 8, tts_speed_mult: 1.03, auto_speak: true },
  { id: "silent", label: "Silent", tagline: "Zero voice — quiet thought ribbon only", accent: "slate", cooldown_minutes: 20, tts_speed_mult: 1.0, auto_speak: false },
];

const HEARTBEAT_INTERVAL_MS = 90_000;
const SPOTIFY_POLL_INTERVAL_MS = 12_000;
const TRACKS_PER_DJ_DROP = 3;
const TYPING_GRACE_MS = 12_000;
const DJ_DUCK_SAFETY_MS = 25_000;

interface SpotifyPlayerSnapshot {
  active?: boolean;
  is_playing?: boolean;
  device?: {
    id?: string;
    is_restricted?: boolean;
    volume_percent?: number | null;
  } | null;
  item?: {
    id?: string;
    uri?: string;
    name?: string;
    artists?: string;
    album_name?: string;
  } | null;
}

async function fetchSpotifyPlayerSnapshot(): Promise<SpotifyPlayerSnapshot | null> {
  try {
    const resp = await fetch("/api/system/spotify/player");
    if (!resp.ok) return null;
    return (await resp.json()) as SpotifyPlayerSnapshot;
  } catch {
    return null;
  }
}

async function setSpotifyVolume(volumePercent: number, deviceId?: string): Promise<void> {
  try {
    const clamped = Math.max(0, Math.min(100, Math.round(volumePercent)));
    await fetch("/api/system/spotify/player/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "volume",
        volume_percent: clamped,
        ...(deviceId ? { device_id: deviceId } : {}),
      }),
    });
  } catch {
    // non-fatal
  }
}

function makeTabId(): string {
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function asChimeKind(raw?: string): MetisChimeKind | null {
  if (
    raw === "mood_lively" ||
    raw === "mood_calm" ||
    raw === "mood_war_room" ||
    raw === "mood_socratic" ||
    raw === "mood_radio_dj"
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

  const initialSoundscape = calmSoundscape.getState();
  const [soundscapeMode, setSoundscapeModeState] = useState<CalmSoundscapeMode>(initialSoundscape.mode);
  const [soundscapeVolume, setSoundscapeVolumeState] = useState<number>(initialSoundscape.volume);

  const tabIdRef = useRef<string>(makeTabId());
  const lastTypingAtRef = useRef<number>(0);
  const lastTrackKeyRef = useRef<string>("");
  const tracksSinceDropRef = useRef<number>(0);
  const isDjBreakingRef = useRef<boolean>(false);
  const localMoodLockUntilRef = useRef<number>(0);
  const selectSeqRef = useRef<number>(0);

  const isBusyRef = useRef<boolean>(isBusy);
  isBusyRef.current = isBusy;
  const moodRef = useRef<MetisAmbientMood>(mood);
  moodRef.current = mood;
  const catalogRef = useRef<MetisMoodInfo[]>(catalog);
  catalogRef.current = catalog;
  const controllerRef = useRef<MetisController>(controller);
  controllerRef.current = controller;

  const setSoundscapeMode = useCallback((nextMode: CalmSoundscapeMode) => {
    calmSoundscape.setMode(nextMode);
    setSoundscapeModeState(nextMode);
  }, []);

  const setSoundscapeVolume = useCallback((nextVol: number) => {
    calmSoundscape.setVolume(nextVol);
    setSoundscapeVolumeState(calmSoundscape.getState().volume);
  }, []);

  // Auto-duck calm soundscape whenever Metis speaks
  useEffect(() => {
    const isSpeaking = controller.ttsSpeaking || controller.liveStatus === "speaking";
    calmSoundscape.setDucked(isSpeaking);
  }, [controller.ttsSpeaking, controller.liveStatus]);

  // Stop ambient soundscape when leaving calm mood
  useEffect(() => {
    if (mood !== "calm" && calmSoundscape.getState().mode !== "off") {
      calmSoundscape.stop();
      setSoundscapeModeState("off");
    }
  }, [mood]);

  // Listen for ritual-driven soundscape changes (e.g., "Switch to Calm with rain")
  useEffect(() => {
    const onSetSoundscape = (ev: Event) => {
      const detail = (ev as CustomEvent<{ mode?: string }>).detail;
      const mode = String(detail?.mode || "").toLowerCase();
      if (mode === "off" || mode === "rain" || mode === "hearth" || mode === "hum") {
        setSoundscapeMode(mode);
      }
    };
    window.addEventListener("metis:set-soundscape", onSetSoundscape);
    return () => window.removeEventListener("metis:set-soundscape", onSetSoundscape);
  }, [setSoundscapeMode]);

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
    broadcastMoodDrop(drop);

    const moodMeta = catalogRef.current.find((m) => m.id === (drop.mood as MetisAmbientMood));
    const baseSpeed = Number(ctrl.config?.tts_speed ?? 1.0);
    const mult = Number(moodMeta?.tts_speed_mult ?? 1.0);
    const speed = Math.max(0.8, Math.min(1.25, baseSpeed * mult));

    const chime = asChimeKind(drop.chime_kind);
    const isRadioDj = drop.mood === "radio_dj";

    if (isRadioDj) {
      if (isDjBreakingRef.current) return;
      isDjBreakingRef.current = true;
      let restoreVol: number | null = null;
      let restoreDeviceId: string | undefined;
      try {
        const snap = await fetchSpotifyPlayerSnapshot();
        const devVol = snap?.device?.volume_percent;
        if (
          snap?.is_playing &&
          !snap.device?.is_restricted &&
          typeof devVol === "number" &&
          devVol > 14
        ) {
          restoreVol = devVol;
          restoreDeviceId = snap.device?.id || undefined;
          const duckVol = Math.max(12, Math.round(devVol * 0.25));
          await setSpotifyVolume(duckVol, restoreDeviceId);
          await new Promise((r) => window.setTimeout(r, 220));
        }

        if (chime && ctrl.config?.chime_enabled !== false) {
          ctrl.playChime(chime);
          await new Promise((r) => window.setTimeout(r, 260));
        }

        await Promise.race([
          ctrl.speakText(drop.spoken_text, {
            speed,
            messageId: `mood-${drop.id}`,
            waitForEnd: true,
          }),
          new Promise<void>((r) => window.setTimeout(r, DJ_DUCK_SAFETY_MS)),
        ]);
      } finally {
        if (restoreVol !== null) {
          await setSpotifyVolume(restoreVol, restoreDeviceId);
        }
        isDjBreakingRef.current = false;
      }
      return;
    }

    if (chime && ctrl.config?.chime_enabled !== false) {
      ctrl.playChime(chime);
      await new Promise((r) => window.setTimeout(r, 280));
    }

    await ctrl.speakText(drop.spoken_text, {
      speed,
      messageId: `mood-${drop.id}`,
    });
  }, [surface]);

  const loadState = useCallback(async () => {
    try {
      const res = await metisApi.getMoodState();
      if (res.mood && Date.now() >= localMoodLockUntilRef.current) {
        setMood(res.mood);
      }
      if (Array.isArray(res.catalog) && res.catalog.length > 0) setCatalog(res.catalog);
      const recentList = Array.isArray(res.recent) ? res.recent : [];
      const recentIds = new Set(recentList.map((d) => d.id));
      setLatestDrop((prev) => {
        if (!res.latest) return null;
        if (!prev || !recentIds.has(prev.id)) return res.latest;
        return res.latest.id >= prev.id ? res.latest : prev;
      });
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
      const detail = (ev as CustomEvent<{
        mood?: MetisAmbientMood;
        latest?: MetisMoodDrop | null;
      }>).detail;
      if (detail?.mood) {
        setMood(detail.mood);
        localMoodLockUntilRef.current = Math.max(localMoodLockUntilRef.current, Date.now() + 2500);
      }
      if (detail?.latest && typeof detail.latest === "object") {
        const incoming = detail.latest;
        setLatestDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
      }
    };
    const ch = getAmbientChannel();
    const onChannelMsg = (ev: MessageEvent) => {
      const data = ev.data as {
        type?: string;
        mood?: MetisAmbientMood;
        latest?: MetisMoodDrop | null;
        drop?: MetisMoodDrop | null;
      } | null;
      if (!data) return;
      if (data.type === "mood_changed" && data.mood) {
        setMood(data.mood);
        localMoodLockUntilRef.current = Date.now() + 3000;
        if (data.latest && typeof data.latest === "object") {
          const incoming = data.latest;
          setLatestDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
        }
      } else if (data.type === "mood_drop") {
        if (data.drop && typeof data.drop === "object") {
          const incoming = data.drop;
          setLatestDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
        } else {
          void loadState();
        }
      }
    };
    const onConfigUpdated = () => void loadState();
    const onNudgesUpdated = () => void loadState();
    const onFocusOrVisible = () => {
      if (document.visibilityState === "visible" && Date.now() >= localMoodLockUntilRef.current) {
        void loadState();
      }
    };

    window.addEventListener("metis-mood-updated", onLocalMood);
    window.addEventListener("metis-config-updated", onConfigUpdated);
    window.addEventListener("metis-nudges-updated", onNudgesUpdated);
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);
    ch?.addEventListener("message", onChannelMsg);
    return () => {
      window.removeEventListener("metis-mood-updated", onLocalMood);
      window.removeEventListener("metis-config-updated", onConfigUpdated);
      window.removeEventListener("metis-nudges-updated", onNudgesUpdated);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
      ch?.removeEventListener("message", onChannelMsg);
    };
  }, [loadState]);

  // Self-healing sync from polled /api/metis/state and ui_commands
  useEffect(() => {
    const incomingMood = controller.ambientMood;
    if (!incomingMood) return;
    if (Date.now() < localMoodLockUntilRef.current) return;
    setMood((prev) => (prev === incomingMood ? prev : incomingMood));
  }, [controller.ambientMood]);

  useEffect(() => {
    const incoming = controller.latestMoodDrop;
    if (!incoming) return;
    setLatestDrop((prev) => (!prev || incoming.id >= prev.id ? incoming : prev));
  }, [controller.latestMoodDrop]);

  // Interrupt-budgeted ambient heartbeat (single leader tab only)
  useEffect(() => {
    const tabId = tabIdRef.current;
    claimAmbientLeader(surface, tabId);

    const tick = async () => {
      if (!claimAmbientLeader(surface, tabId)) return;
      if (moodRef.current === "radio_dj") return; // driven by Spotify track transitions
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

  // Spotify Radio DJ watcher: counts unique track transitions & fires FM break every 3 songs
  useEffect(() => {
    if (mood !== "radio_dj") {
      lastTrackKeyRef.current = "";
      tracksSinceDropRef.current = 0;
      return;
    }

    const tabId = tabIdRef.current;
    let cancelled = false;

    const pollSpotify = async () => {
      if (cancelled || isDjBreakingRef.current) return;
      if (!claimAmbientLeader(surface, tabId)) return;
      const snap = await fetchSpotifyPlayerSnapshot();
      if (cancelled || !snap?.is_playing || !snap.item?.name) return;

      const trackKey = String(snap.item.id || snap.item.uri || `${snap.item.name}::${snap.item.artists || ""}`);
      if (!lastTrackKeyRef.current) {
        lastTrackKeyRef.current = trackKey;
        tracksSinceDropRef.current = 0;
        return;
      }
      if (trackKey === lastTrackKeyRef.current) return;

      lastTrackKeyRef.current = trackKey;
      tracksSinceDropRef.current += 1;

      if (tracksSinceDropRef.current < TRACKS_PER_DJ_DROP) return;
      if (controllerRef.current.inQuietHours || isBusyRef.current) return;
      if (Date.now() - lastTypingAtRef.current < TYPING_GRACE_MS) return;

      tracksSinceDropRef.current = 0;
      try {
        const res = await metisApi.runMoodHeartbeat(true, {
          name: snap.item.name,
          artists: snap.item.artists,
          album: snap.item.album_name,
        });
        if (res.dropped && res.drop) {
          setLatestDrop(res.drop);
          void speakDrop(res.drop);
        }
      } catch {
        // non-fatal
      }
    };

    void pollSpotify();
    const id = window.setInterval(() => {
      void pollSpotify();
    }, SPOTIFY_POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [mood, speakDrop, surface]);

  const selectMood = useCallback(async (nextMood: MetisAmbientMood) => {
    const seq = ++selectSeqRef.current;
    localMoodLockUntilRef.current = Date.now() + 4000;
    setMood(nextMood);
    broadcastMoodChanged(nextMood, { confirmed: false });
    try {
      const res = await metisApi.selectMood(nextMood);
      if (seq !== selectSeqRef.current) return;
      const confirmedMood = res.mood || nextMood;
      setMood(confirmedMood);
      if (Array.isArray(res.catalog) && res.catalog.length > 0) setCatalog(res.catalog);
      const recentList = Array.isArray(res.recent) ? res.recent : [];
      const recentIds = new Set(recentList.map((d) => d.id));
      setLatestDrop((prev) => {
        if (!res.latest) return null;
        if (!prev || !recentIds.has(prev.id)) return res.latest;
        return res.latest.id >= prev.id ? res.latest : prev;
      });
      localMoodLockUntilRef.current = Date.now() + 2500;
      broadcastMoodChanged(confirmedMood, { latest: res.latest ?? null, confirmed: true });
    } catch {
      if (seq !== selectSeqRef.current) return;
      localMoodLockUntilRef.current = 0;
      void loadState();
    }
  }, [loadState]);

  const triggerNow = useCallback(async () => {
    if (busyTrigger) return;
    setBusyTrigger(true);
    try {
      let trackHint: { name?: string; artists?: string; album?: string } | undefined;
      if (moodRef.current === "radio_dj") {
        const snap = await fetchSpotifyPlayerSnapshot();
        if (snap?.item?.name) {
          trackHint = {
            name: snap.item.name,
            artists: snap.item.artists,
            album: snap.item.album_name,
          };
        }
      }
      const res = await metisApi.runMoodHeartbeat(true, trackHint);
      if (res.mood) setMood(res.mood);
      if (res.dropped && res.drop) {
        setLatestDrop(res.drop);
        if (res.mood !== "silent") {
          void speakDrop(res.drop, { forceSpeak: true });
        } else {
          broadcastMoodDrop(res.drop);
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
    soundscapeMode,
    soundscapeVolume,
    selectMood,
    triggerNow,
    speakDrop,
    setSoundscapeMode,
    setSoundscapeVolume,
  };
}

export type MetisMoodEngine = ReturnType<typeof useMetisMoodEngine>;
