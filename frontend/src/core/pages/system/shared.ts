import type { MarketRefreshScheduleConfig } from "../../types";

export type SystemTabId = "ai" | "jobs" | "apps" | "keys" | "server";

export const DEFAULT_MARKET_SCHEDULE: MarketRefreshScheduleConfig = {
  mode: "work_hours",
  timezone: "America/New_York",
  work_start_hour: 7,
  work_end_hour: 18,
  weekdays_only: true,
  active_interval_sec: 60,
  offhours_mode: "23x5_crypto",
  offhours_interval_sec: 900,
  offhours_full_refresh: "throttled",
  desk_extended_tickers: true,
};

export const HOUR_OPTIONS = Array.from({ length: 24 }, (_, h) => {
  const disp =
    h === 0 ? "12:00 AM" : h < 12 ? `${h}:00 AM` : h === 12 ? "12:00 PM" : `${h - 12}:00 PM`;
  return { value: h, label: disp };
});

export const END_HOUR_OPTIONS = [
  ...HOUR_OPTIONS.slice(1),
  { value: 24, label: "12:00 AM (Midnight)" },
];

export const PULSE_INTERVAL_OPTIONS = [
  { value: 30, label: "30 sec" },
  { value: 60, label: "1 min" },
  { value: 120, label: "2 min" },
  { value: 300, label: "5 min" },
  { value: 600, label: "10 min" },
  { value: 900, label: "15 min" },
];

export const STANDARD_INTERVAL_OPTIONS = [
  { value: 300, label: "5 min" },
  { value: 600, label: "10 min" },
  { value: 900, label: "15 min" },
  { value: 1800, label: "30 min" },
  { value: 3600, label: "60 min" },
  { value: 7200, label: "2 hr" },
  { value: 21600, label: "6 hr" },
];

export function formatDurationMs(ms?: number | null): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return "";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export function formatRelativeAgo(iso?: string | null): string {
  if (!iso) return "Never";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "Never";
  const sec = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (sec < 5) return "just now";
  if (sec < 60) return `${sec}s ago`;
  const min = Math.round(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  return `${hr}h ago`;
}

export function formatCountdown(iso?: string | null): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const sec = Math.max(0, Math.round((ts - Date.now()) / 1000));
  if (sec <= 2) return "due now";
  if (sec < 60) return `in ${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  if (min < 60) return rem > 0 ? `in ${min}m ${rem}s` : `in ${min}m`;
  return `in ${Math.round(min / 60)}h`;
}

export function jobStateBadgeClass(state: string, lastStatus: string): string {
  if (state === "running") {
    return "bg-cyan-500/20 border-cyan-400/50 text-cyan-200";
  }
  if (lastStatus === "error") {
    return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  }
  switch (state) {
    case "active_fast":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "active":
      return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
    case "off_hours":
      return "bg-sky-500/15 border-sky-500/35 text-sky-300";
    case "deferred":
    case "paused_local_llm":
    case "paused_lane":
    case "paused_app":
      return "bg-amber-500/15 border-amber-500/35 text-amber-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-400";
  }
}

export function formatIntervalCompact(sec: number): string {
  if (sec < 60) return `${sec}s`;
  if (sec % 3600 === 0 && sec >= 3600) return `${sec / 3600}h`;
  return `${Math.round(sec / 60)}m`;
}
