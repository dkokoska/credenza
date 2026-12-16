import React from "react";
import { Laptop, Smartphone, Speaker } from "lucide-react";
import type { SpotifyDevice } from "../../types";

export type LibraryCollection = "made_for_you" | "liked" | "recent" | "albums" | "search";
export type CenterPanelTab = "lyrics" | "video" | "queue";

export const DEFAULT_PREFERRED_DEVICE_NAME = "d5090";

export function formatMs(ms?: number | null): string {
  const safe = Math.max(0, Math.floor((ms || 0) / 1000));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function DeviceIcon({ type }: { type?: string }) {
  const norm = (type || "").toLowerCase();
  if (norm.includes("phone") || norm.includes("tablet")) {
    return <Smartphone className="w-4 h-4 shrink-0" />;
  }
  if (norm.includes("speaker") || norm.includes("cast") || norm.includes("avr") || norm.includes("tv")) {
    return <Speaker className="w-4 h-4 shrink-0" />;
  }
  return <Laptop className="w-4 h-4 shrink-0" />;
}

export function findDefaultPreferredDevice(devices: SpotifyDevice[]): SpotifyDevice | undefined {
  const target = DEFAULT_PREFERRED_DEVICE_NAME.toLowerCase();
  const exact = devices.find(
    (d) => !d.is_restricted && Boolean(d.id) && (d.name || "").trim().toLowerCase() === target
  );
  if (exact) return exact;
  return devices.find(
    (d) => !d.is_restricted && Boolean(d.id) && (d.name || "").toLowerCase().includes(target)
  );
}
