import type { MetisAmbientMood, MetisMoodDrop } from "./types";

const LEADER_KEY = "credenza_metis_ambient_leader_v1";
const SPOKEN_KEY = "credenza_metis_ambient_spoken_ids_v1";
const CHANNEL_NAME = "credenza-metis-ambient";
const LEASE_TTL_MS = 12_000;

export type AmbientSurface = "companion" | "totem" | "studio";

interface LeaderLease {
  tabId: string;
  surface: AmbientSurface;
  priority: number;
  expiresAt: number;
}

const SURFACE_PRIORITY: Record<AmbientSurface, number> = {
  companion: 2,
  totem: 1.5,
  studio: 1,
};

let sharedChannel: BroadcastChannel | null = null;

export function getAmbientChannel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }
  if (!sharedChannel) {
    try {
      sharedChannel = new BroadcastChannel(CHANNEL_NAME);
    } catch {
      return null;
    }
  }
  return sharedChannel;
}

function readLease(): LeaderLease | null {
  try {
    const raw = window.localStorage.getItem(LEADER_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as LeaderLease;
    if (!parsed || typeof parsed.tabId !== "string" || typeof parsed.expiresAt !== "number") {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeLease(lease: LeaderLease): void {
  try {
    window.localStorage.setItem(LEADER_KEY, JSON.stringify(lease));
  } catch {
    // ignore storage errors
  }
}

/**
 * Claim single-speaker ambient leadership across browser tabs.
 * Companion Dock (priority 2) supersedes Metis Studio (priority 1).
 */
export function claimAmbientLeader(surface: AmbientSurface, tabId: string): boolean {
  const now = Date.now();
  const myPrio = SURFACE_PRIORITY[surface] ?? 0;
  const cur = readLease();
  if (!cur || cur.expiresAt <= now || cur.tabId === tabId || myPrio > cur.priority) {
    writeLease({ tabId, surface, priority: myPrio, expiresAt: now + LEASE_TTL_MS });
    return true;
  }
  return false;
}

export function releaseAmbientLeader(tabId: string): void {
  const cur = readLease();
  if (cur && cur.tabId === tabId) {
    try {
      window.localStorage.removeItem(LEADER_KEY);
    } catch {
      // ignore
    }
  }
}

function readSpokenIds(): number[] {
  try {
    const raw = window.localStorage.getItem(SPOKEN_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((x): x is number => typeof x === "number") : [];
  } catch {
    return [];
  }
}

export function hasSpokenDropId(id: number): boolean {
  return readSpokenIds().includes(id);
}

export function markSpokenDropId(id: number): void {
  const next = Array.from(new Set([...readSpokenIds(), id])).slice(-60);
  try {
    window.localStorage.setItem(SPOKEN_KEY, JSON.stringify(next));
  } catch {
    // ignore
  }
}

export function broadcastMoodChanged(
  mood: MetisAmbientMood,
  opts?: { latest?: MetisMoodDrop | null; confirmed?: boolean }
): void {
  const latest = opts?.latest ?? null;
  const confirmed = Boolean(opts?.confirmed);
  try {
    getAmbientChannel()?.postMessage({
      type: "mood_changed",
      mood,
      latest,
      confirmed,
      ts: Date.now(),
    });
  } catch {
    // ignore
  }
  window.dispatchEvent(
    new CustomEvent("metis-mood-updated", { detail: { mood, latest, confirmed } })
  );
}

export function broadcastMoodDrop(drop: MetisMoodDrop | number): void {
  const dropId = typeof drop === "number" ? drop : drop.id;
  const dropObj = typeof drop === "number" ? null : drop;
  try {
    getAmbientChannel()?.postMessage({
      type: "mood_drop",
      dropId,
      drop: dropObj,
      ts: Date.now(),
    });
  } catch {
    // ignore
  }
}
