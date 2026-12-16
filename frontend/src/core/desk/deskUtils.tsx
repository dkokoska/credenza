import React from "react";
import {
  Cloud,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSnow,
  CloudSun,
  Sun,
} from "lucide-react";

export type DeskViewMode = "desk" | "video" | "music" | "frame" | "sidequest";

export interface TickerItem {
  key: string;
  symbol: string;
  label: string;
  price: number;
  changePct: number | null;
  group: "Portfolio" | "Futures" | "Index" | "Rate" | "Crypto";
  format: "currency" | "points" | "percent";
  extBadge?: "PRE" | "POST";
}

export interface PortfolioDayPnlSummary {
  dayPnl: number;
  dayPnlPct: number | null;
  totalValue: number;
  extPnl?: number | null;
  extPnlPct?: number | null;
  extSession?: string | null;
}

export function WeatherIcon({
  code,
  isDay,
  className,
}: {
  code: number;
  isDay?: boolean;
  className?: string;
}) {
  if (code === 0 || code === 1) {
    return (
      <Sun
        className={`${className || ""} ${
          isDay === false ? "text-amber-400/80" : "text-amber-400"
        }`}
      />
    );
  }
  if (code === 2) return <CloudSun className={`${className || ""} text-amber-400`} />;
  if (code === 3) return <Cloud className={`${className || ""} text-slate-400`} />;
  if (code === 45 || code === 48) return <CloudFog className={`${className || ""} text-slate-400`} />;
  if (code >= 71 && code <= 86) return <CloudSnow className={`${className || ""} text-sky-300`} />;
  if (code >= 95) return <CloudLightning className={`${className || ""} text-yellow-400`} />;
  if (code >= 51) return <CloudRain className={`${className || ""} text-sky-400`} />;
  return <CloudSun className={`${className || ""} text-amber-400`} />;
}

export function getNyseSessionStatus(now: Date): {
  label: string;
  detail: string;
  toneClass: string;
} {
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    }).formatToParts(now);
    const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
    const day = map.weekday || "";
    const hh = Number(map.hour ?? 0) % 24;
    const mm = Number(map.minute ?? 0);
    const ss = Number(map.second ?? 0);
    const secsOfDay = hh * 3600 + mm * 60 + ss;

    const closedCls = "bg-slate-800 border-slate-700 text-slate-400";

    if (day === "Sat" || day === "Sun") {
      return { label: "NYSE Closed", detail: "Weekend", toneClass: closedCls };
    }

    const preOpen = 4 * 3600;
    const regOpen = 9 * 3600 + 30 * 60;
    const regClose = 16 * 3600;
    const postClose = 20 * 3600;

    const fmtLeft = (deltaSec: number) => {
      const mTotal = Math.max(0, Math.floor(deltaSec / 60));
      const h = Math.floor(mTotal / 60);
      const m = mTotal % 60;
      return h > 0 ? `${h}h ${m}m` : `${m}m`;
    };

    if (secsOfDay >= regOpen && secsOfDay < regClose) {
      return {
        label: "NYSE Open",
        detail: `${fmtLeft(regClose - secsOfDay)} to close`,
        toneClass: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
      };
    }
    if (secsOfDay >= preOpen && secsOfDay < regOpen) {
      return {
        label: "Pre-Market",
        detail: `${fmtLeft(regOpen - secsOfDay)} to bell`,
        toneClass: "bg-amber-500/15 border-amber-500/40 text-amber-300",
      };
    }
    if (secsOfDay >= regClose && secsOfDay < postClose) {
      return {
        label: "After Hours",
        detail: `${fmtLeft(postClose - secsOfDay)} left`,
        toneClass: "bg-sky-500/15 border-sky-500/40 text-sky-300",
      };
    }
    return { label: "NYSE Closed", detail: "Overnight", toneClass: closedCls };
  } catch {
    return {
      label: "Market Clock",
      detail: "",
      toneClass: "bg-slate-800 border-slate-700 text-slate-400",
    };
  }
}

export function formatTimerMs(ms: number): string {
  const totalSecs = Math.max(0, Math.ceil(ms / 1000));
  const hrs = Math.floor(totalSecs / 3600);
  const mins = Math.floor((totalSecs % 3600) / 60);
  const secs = totalSecs % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

export function playTimerChime() {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const notes = [880, 1174.66, 1318.51];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      const start = ctx.currentTime + idx * 0.14;
      gain.gain.setValueAtTime(0.001, start);
      gain.gain.exponentialRampToValueAtTime(0.18, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.35);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + 0.36);
    });
    window.setTimeout(() => void ctx.close().catch(() => {}), 1500);
  } catch {
    // Ignore autoplay / audio restrictions
  }
}
