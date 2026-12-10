import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Bell,
  BellOff,
  Check,
  Clock,
  Cloud,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSnow,
  CloudSun,
  Compass,
  Copy,
  Cpu,
  Droplets,
  Image as ImageIcon,
  LayoutGrid,
  Link2,
  MapPin,
  Maximize2,
  Minimize2,
  Monitor,
  Music,
  Palette,
  Pause,
  Pin,
  Play,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Square,
  Star,
  StickyNote,
  Sun,
  Timer as TimerIcon,
  Trash2,
  TrendingDown,
  TrendingUp,
  Trophy,
  Tv,
  Wind,
  X,
} from "lucide-react";
import { api as stocksApi } from "../../apps/stocks/api";
import { watchroomApi } from "../../apps/watchroom/api";
import type { SportsEventItem } from "../../apps/watchroom/types";
import { coreApi } from "../api";
import { DeskFrameView } from "../components/DeskFrameView";
import { DeskMusicView } from "../components/DeskMusicView";
import { DeskVideoView } from "../components/DeskVideoView";
import { MetisWorkspacePanel } from "../components/MetisWorkspacePanel";
import { metisApi } from "../metis/api";
import { useMetisController } from "../metis/useMetisController";
import type { MetisDeskTimerState, MetisUiCommand } from "../metis/types";
import { APP_REGISTRY } from "../registry";
import type {
  DeskWeatherResponse,
  LocalLlmProbeResponse,
  SystemSettingsResponse,
} from "../types";

const SidequestApp = React.lazy(() =>
  import("../../apps/sidequest/SidequestApp").then((m) => ({ default: m.SidequestApp }))
);

interface Props {
  hash: string;
  onNavigateHash: (hash: string) => void;
}

interface TickerItem {
  key: string;
  symbol: string;
  label: string;
  price: number;
  changePct: number | null;
  group: "Portfolio" | "Futures" | "Index" | "Rate" | "Crypto";
  format: "currency" | "points" | "percent";
  extBadge?: "PRE" | "POST";
}

type DeskThemeId =
  | "midnight"
  | "oled"
  | "amber"
  | "emerald"
  | "crimson"
  | "tokyo"
  | "nordic"
  | "gruvbox"
  | "monochrome";

interface DeskTheme {
  id: DeskThemeId;
  name: string;
  isLight?: boolean;
  swatchCls: string;
  shellBg: string;
  tickerBg: string;
  tickerLeadBg: string;
  controlBarBg: string;
  cardBg: string;
  subCardBg: string;
  inputBg: string;
  borderCls: string;
  dividerCls: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  accentText: string;
  accentBtn: string;
  accentSoft: string;
  userBubble: string;
  aiBubble: string;
  posText: string;
  negText: string;
  tagCls: string;
  portTagCls: string;
  cryptoTagCls: string;
  badgeCls: string;
}

const DESK_THEMES: Record<DeskThemeId, DeskTheme> = {
  midnight: {
    id: "midnight",
    name: "Midnight Slate",
    swatchCls: "bg-gradient-to-br from-slate-800 to-cyan-500",
    shellBg: "bg-[#060a13] text-slate-100",
    tickerBg: "bg-[#090f1d]",
    tickerLeadBg: "bg-slate-950/90",
    controlBarBg: "bg-[#0c1322]",
    cardBg: "bg-[#0d1424]",
    subCardBg: "bg-slate-900/75",
    inputBg: "bg-slate-950/90 text-slate-100 placeholder:text-slate-500 border-slate-700",
    borderCls: "border-slate-800/90",
    dividerCls: "border-slate-800/80",
    textPrimary: "text-slate-50",
    textSecondary: "text-slate-200",
    textMuted: "text-slate-400",
    accentText: "text-cyan-300",
    accentBtn: "bg-cyan-500 hover:bg-cyan-400 text-slate-950",
    accentSoft: "bg-cyan-500/20 text-cyan-200 border-cyan-500/40",
    userBubble: "bg-slate-900/85 border-slate-700 text-slate-100",
    aiBubble: "bg-cyan-950/35 border-cyan-500/35 text-slate-100",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-slate-800 text-slate-300",
    portTagCls: "bg-cyan-500/15 text-cyan-300",
    cryptoTagCls: "bg-amber-500/15 text-amber-300",
    badgeCls: "bg-slate-900 border-slate-700 text-slate-200",
  },
  oled: {
    id: "oled",
    name: "OLED Pitch Black",
    swatchCls: "bg-gradient-to-br from-black to-sky-400",
    shellBg: "bg-black text-zinc-100",
    tickerBg: "bg-[#030303]",
    tickerLeadBg: "bg-black",
    controlBarBg: "bg-[#050505]",
    cardBg: "bg-[#080808]",
    subCardBg: "bg-zinc-950",
    inputBg: "bg-black text-zinc-100 placeholder:text-zinc-600 border-zinc-800",
    borderCls: "border-zinc-800",
    dividerCls: "border-zinc-800/90",
    textPrimary: "text-white",
    textSecondary: "text-zinc-200",
    textMuted: "text-zinc-400",
    accentText: "text-sky-400",
    accentBtn: "bg-sky-400 hover:bg-sky-300 text-black",
    accentSoft: "bg-sky-500/20 text-sky-200 border-sky-400/45",
    userBubble: "bg-zinc-900/90 border-zinc-700 text-zinc-100",
    aiBubble: "bg-sky-950/25 border-sky-500/30 text-zinc-100",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-zinc-900 text-zinc-300",
    portTagCls: "bg-sky-500/15 text-sky-300",
    cryptoTagCls: "bg-amber-500/15 text-amber-300",
    badgeCls: "bg-zinc-950 border-zinc-800 text-zinc-200",
  },
  amber: {
    id: "amber",
    name: "Amber Terminal",
    swatchCls: "bg-gradient-to-br from-stone-900 to-amber-500",
    shellBg: "bg-[#0c0906] text-amber-50",
    tickerBg: "bg-[#120d08]",
    tickerLeadBg: "bg-[#090704]",
    controlBarBg: "bg-[#140f09]",
    cardBg: "bg-[#17110a]",
    subCardBg: "bg-[#100c07]",
    inputBg: "bg-[#0a0704] text-amber-50 placeholder:text-stone-500 border-amber-900/60",
    borderCls: "border-amber-900/45",
    dividerCls: "border-amber-900/40",
    textPrimary: "text-amber-50",
    textSecondary: "text-amber-100/90",
    textMuted: "text-stone-400",
    accentText: "text-amber-300",
    accentBtn: "bg-amber-500 hover:bg-amber-400 text-stone-950",
    accentSoft: "bg-amber-500/20 text-amber-200 border-amber-500/45",
    userBubble: "bg-stone-900/90 border-amber-900/55 text-amber-50",
    aiBubble: "bg-amber-950/35 border-amber-500/35 text-amber-50",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-stone-900 text-stone-300",
    portTagCls: "bg-amber-500/20 text-amber-300",
    cryptoTagCls: "bg-orange-500/20 text-orange-300",
    badgeCls: "bg-stone-900 border-amber-900/50 text-amber-100",
  },
  emerald: {
    id: "emerald",
    name: "Emerald Quant",
    swatchCls: "bg-gradient-to-br from-emerald-950 to-emerald-400",
    shellBg: "bg-[#040d0a] text-emerald-50",
    tickerBg: "bg-[#06130f]",
    tickerLeadBg: "bg-[#030a07]",
    controlBarBg: "bg-[#071611]",
    cardBg: "bg-[#081a14]",
    subCardBg: "bg-[#05120e]",
    inputBg: "bg-[#030b08] text-emerald-50 placeholder:text-emerald-700 border-emerald-900/60",
    borderCls: "border-emerald-900/50",
    dividerCls: "border-emerald-900/45",
    textPrimary: "text-emerald-50",
    textSecondary: "text-emerald-100/90",
    textMuted: "text-emerald-300/65",
    accentText: "text-emerald-300",
    accentBtn: "bg-emerald-400 hover:bg-emerald-300 text-emerald-950",
    accentSoft: "bg-emerald-500/20 text-emerald-200 border-emerald-500/45",
    userBubble: "bg-[#0b231b] border-emerald-800/70 text-emerald-50",
    aiBubble: "bg-emerald-950/45 border-emerald-500/35 text-emerald-50",
    posText: "text-emerald-300",
    negText: "text-rose-400",
    tagCls: "bg-emerald-950 text-emerald-200",
    portTagCls: "bg-teal-500/20 text-teal-200",
    cryptoTagCls: "bg-amber-500/20 text-amber-200",
    badgeCls: "bg-[#05140f] border-emerald-900/60 text-emerald-100",
  },
  crimson: {
    id: "crimson",
    name: "Crimson War Room",
    swatchCls: "bg-gradient-to-br from-neutral-950 to-rose-600",
    shellBg: "bg-[#090608] text-rose-50",
    tickerBg: "bg-[#110a0d]",
    tickerLeadBg: "bg-[#070406]",
    controlBarBg: "bg-[#130b0f]",
    cardBg: "bg-[#160d12]",
    subCardBg: "bg-[#0e080b]",
    inputBg: "bg-[#090507] text-rose-50 placeholder:text-rose-900/80 border-rose-950",
    borderCls: "border-rose-950/80",
    dividerCls: "border-rose-950/70",
    textPrimary: "text-rose-50",
    textSecondary: "text-rose-100/90",
    textMuted: "text-rose-300/60",
    accentText: "text-rose-400",
    accentBtn: "bg-rose-500 hover:bg-rose-400 text-neutral-950",
    accentSoft: "bg-rose-500/20 text-rose-200 border-rose-500/45",
    userBubble: "bg-[#1c1016] border-rose-900/60 text-rose-50",
    aiBubble: "bg-rose-950/40 border-rose-500/35 text-rose-50",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-rose-950/80 text-rose-200",
    portTagCls: "bg-red-500/20 text-red-200",
    cryptoTagCls: "bg-amber-500/20 text-amber-200",
    badgeCls: "bg-[#12090d] border-rose-950 text-rose-100",
  },
  tokyo: {
    id: "tokyo",
    name: "Tokyo Night",
    swatchCls: "bg-gradient-to-br from-[#1a1b26] to-indigo-400",
    shellBg: "bg-[#11131f] text-[#c0caf5]",
    tickerBg: "bg-[#161929]",
    tickerLeadBg: "bg-[#0d0f18]",
    controlBarBg: "bg-[#181b2c]",
    cardBg: "bg-[#1a1e30]",
    subCardBg: "bg-[#141726]",
    inputBg: "bg-[#0f111c] text-[#c0caf5] placeholder:text-[#565f89] border-[#292e42]",
    borderCls: "border-[#292e42]",
    dividerCls: "border-[#24283b]",
    textPrimary: "text-[#c0caf5]",
    textSecondary: "text-[#a9b1d6]",
    textMuted: "text-[#7882b0]",
    accentText: "text-[#7aa2f7]",
    accentBtn: "bg-[#7aa2f7] hover:bg-[#89b4fa] text-[#11131f]",
    accentSoft: "bg-indigo-500/20 text-indigo-200 border-indigo-400/45",
    userBubble: "bg-[#1f2335] border-[#3b4261] text-[#c0caf5]",
    aiBubble: "bg-[#1b2238] border-[#7aa2f7]/35 text-[#c0caf5]",
    posText: "text-[#73daca]",
    negText: "text-[#f7768e]",
    tagCls: "bg-[#24283b] text-[#a9b1d6]",
    portTagCls: "bg-[#7aa2f7]/20 text-[#89b4fa]",
    cryptoTagCls: "bg-[#e0af68]/20 text-[#e0af68]",
    badgeCls: "bg-[#161929] border-[#292e42] text-[#c0caf5]",
  },
  nordic: {
    id: "nordic",
    name: "Nordic Frost",
    swatchCls: "bg-gradient-to-br from-slate-700 to-sky-300",
    shellBg: "bg-[#131720] text-[#eceff4]",
    tickerBg: "bg-[#191f2b]",
    tickerLeadBg: "bg-[#10141c]",
    controlBarBg: "bg-[#1c2230]",
    cardBg: "bg-[#1f2636]",
    subCardBg: "bg-[#171c28]",
    inputBg: "bg-[#111620] text-[#eceff4] placeholder:text-[#6c7a96] border-[#2e3648]",
    borderCls: "border-[#2e3648]",
    dividerCls: "border-[#293040]",
    textPrimary: "text-[#eceff4]",
    textSecondary: "text-[#d8dee9]",
    textMuted: "text-[#8fa1c0]",
    accentText: "text-[#88c0d0]",
    accentBtn: "bg-[#88c0d0] hover:bg-[#8fbcbb] text-[#131720]",
    accentSoft: "bg-sky-400/20 text-[#b4e3ef] border-[#88c0d0]/45",
    userBubble: "bg-[#242c3d] border-[#3b465e] text-[#eceff4]",
    aiBubble: "bg-[#1a2836] border-[#88c0d0]/35 text-[#eceff4]",
    posText: "text-[#a3be8c]",
    negText: "text-[#bf616a]",
    tagCls: "bg-[#2a3346] text-[#d8dee9]",
    portTagCls: "bg-[#81a1c1]/20 text-[#9fc3e6]",
    cryptoTagCls: "bg-[#ebcb8b]/20 text-[#ebcb8b]",
    badgeCls: "bg-[#171c28] border-[#2e3648] text-[#e5e9f0]",
  },
  gruvbox: {
    id: "gruvbox",
    name: "Gruvbox Espresso",
    swatchCls: "bg-gradient-to-br from-[#282828] to-orange-400",
    shellBg: "bg-[#141210] text-[#ebdbb2]",
    tickerBg: "bg-[#1b1815]",
    tickerLeadBg: "bg-[#0f0e0c]",
    controlBarBg: "bg-[#1e1b18]",
    cardBg: "bg-[#221e1a]",
    subCardBg: "bg-[#191613]",
    inputBg: "bg-[#12100e] text-[#ebdbb2] placeholder:text-[#7c6f64] border-[#3c3836]",
    borderCls: "border-[#3c3836]",
    dividerCls: "border-[#32302f]",
    textPrimary: "text-[#fbf1c7]",
    textSecondary: "text-[#ebdbb2]",
    textMuted: "text-[#a89984]",
    accentText: "text-[#fe8019]",
    accentBtn: "bg-[#fe8019] hover:bg-[#fabd2f] text-[#141210]",
    accentSoft: "bg-orange-500/20 text-[#fabd2f] border-[#fe8019]/45",
    userBubble: "bg-[#282420] border-[#504945] text-[#ebdbb2]",
    aiBubble: "bg-[#291e14] border-[#fe8019]/35 text-[#fbf1c7]",
    posText: "text-[#b8bb26]",
    negText: "text-[#fb4934]",
    tagCls: "bg-[#32302f] text-[#ebdbb2]",
    portTagCls: "bg-[#fabd2f]/20 text-[#fabd2f]",
    cryptoTagCls: "bg-[#fe8019]/20 text-[#fe8019]",
    badgeCls: "bg-[#1c1916] border-[#3c3836] text-[#ebdbb2]",
  },
  monochrome: {
    id: "monochrome",
    name: "Monochrome Graphite",
    swatchCls: "bg-gradient-to-br from-neutral-900 to-neutral-300",
    shellBg: "bg-[#0d0d0e] text-neutral-100",
    tickerBg: "bg-[#131315]",
    tickerLeadBg: "bg-[#080809]",
    controlBarBg: "bg-[#161618]",
    cardBg: "bg-[#19191c]",
    subCardBg: "bg-[#121214]",
    inputBg: "bg-[#0b0b0c] text-neutral-100 placeholder:text-neutral-500 border-neutral-700",
    borderCls: "border-neutral-800",
    dividerCls: "border-neutral-800",
    textPrimary: "text-white",
    textSecondary: "text-neutral-200",
    textMuted: "text-neutral-400",
    accentText: "text-neutral-200",
    accentBtn: "bg-neutral-200 hover:bg-white text-neutral-950",
    accentSoft: "bg-neutral-200/15 text-white border-neutral-400/50",
    userBubble: "bg-neutral-800/80 border-neutral-700 text-neutral-100",
    aiBubble: "bg-neutral-900 border-neutral-600 text-neutral-100",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-neutral-800 text-neutral-200",
    portTagCls: "bg-neutral-700/70 text-white",
    cryptoTagCls: "bg-neutral-700/70 text-neutral-200",
    badgeCls: "bg-neutral-900 border-neutral-700 text-neutral-200",
  },
};

const THEME_STORAGE_KEY = "credenza_desk_theme";
const SCRATCHPAD_STORAGE_KEY = "credenza_desk_scratchpad";
const CLOCK_24H_STORAGE_KEY = "credenza_desk_clock_24h";
const PINNED_MODE_STORAGE_KEY = "credenza_desk_pinned_mode";
const HIDE_MARKETS_TICKER_KEY = "credenza_desk_hide_markets_ticker";
const HIDE_SPORTS_TICKER_KEY = "credenza_desk_hide_sports_ticker";
const DESK_EXT_TICKER_KEY = "credenza_desk_ext_tickers";

function WeatherIcon({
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

function getNyseSessionStatus(
  now: Date,
  isLight = false
): {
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

    const closedCls = isLight
      ? "bg-slate-100 border-slate-300 text-slate-600"
      : "bg-slate-800 border-slate-700 text-slate-400";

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
        toneClass: isLight
          ? "bg-emerald-100 border-emerald-300 text-emerald-800"
          : "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
      };
    }
    if (secsOfDay >= preOpen && secsOfDay < regOpen) {
      return {
        label: "Pre-Market",
        detail: `${fmtLeft(regOpen - secsOfDay)} to bell`,
        toneClass: isLight
          ? "bg-amber-100 border-amber-300 text-amber-800"
          : "bg-amber-500/15 border-amber-500/40 text-amber-300",
      };
    }
    if (secsOfDay >= regClose && secsOfDay < postClose) {
      return {
        label: "After Hours",
        detail: `${fmtLeft(postClose - secsOfDay)} left`,
        toneClass: isLight
          ? "bg-sky-100 border-sky-300 text-sky-800"
          : "bg-sky-500/15 border-sky-500/40 text-sky-300",
      };
    }
    return { label: "NYSE Closed", detail: "Overnight", toneClass: closedCls };
  } catch {
    return {
      label: "Market Clock",
      detail: "",
      toneClass: isLight
        ? "bg-slate-100 border-slate-300 text-slate-600"
        : "bg-slate-800 border-slate-700 text-slate-400",
    };
  }
}

function formatTimerMs(ms: number): string {
  const totalSecs = Math.max(0, Math.ceil(ms / 1000));
  const hrs = Math.floor(totalSecs / 3600);
  const mins = Math.floor((totalSecs % 3600) / 60);
  const secs = totalSecs % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

function playTimerChime() {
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

export const CredenzaCompanionDeck: React.FC<Props> = ({ hash, onNavigateHash }) => {
  const { initialAppParam, isPopout, autoMove } = useMemo(() => {
    const qIdx = hash.indexOf("?");
    if (qIdx < 0) return { initialAppParam: "", isPopout: false, autoMove: false };
    const params = new URLSearchParams(hash.slice(qIdx + 1));
    return {
      initialAppParam: params.get("app") || "",
      isPopout: params.get("popout") === "1",
      autoMove: params.get("automove") === "1",
    };
  }, [hash]);

  const [mainAppId, setMainAppId] = useState<string>(initialAppParam || "stocks");
  const [autoFollow, setAutoFollow] = useState<boolean>(() => {
    try {
      return localStorage.getItem(PINNED_MODE_STORAGE_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const [viewMode, setViewMode] = useState<"desk" | "video" | "music" | "frame" | "sidequest">(() => {
    if (initialAppParam === "sidequest") return "sidequest";
    if (initialAppParam === "watchroom") return "video";
    if (initialAppParam === "photos") return "frame";
    return "desk";
  });
  const viewModeRef = useRef<"desk" | "video" | "music" | "frame" | "sidequest">(viewMode);
  useEffect(() => {
    viewModeRef.current = viewMode;
  }, [viewMode]);

  const [videoMounted, setVideoMounted] = useState(() => initialAppParam === "watchroom");
  useEffect(() => {
    if (viewMode === "video") {
      setVideoMounted(true);
    }
  }, [viewMode]);

  const [videoRefreshToken, setVideoRefreshToken] = useState(0);
  const [requestedVideoPreset, setRequestedVideoPreset] = useState<{ presetId: string; nonce: number } | null>(null);
  const [requestedFrameSource, setRequestedFrameSource] = useState<{ source: string; nonce: number } | null>(null);
  const [musicRefreshToken, setMusicRefreshToken] = useState(0);
  const [stopVideoSignal, setStopVideoSignal] = useState(0);
  const [pauseMusicSignal, setPauseMusicSignal] = useState(0);
  const [videoNowPlaying, setVideoNowPlaying] = useState<{
    isPlaying: boolean;
    title: string;
    subtitle: string;
  }>({ isPlaying: false, title: "", subtitle: "" });
  const [musicNowPlaying, setMusicNowPlaying] = useState<{
    connected: boolean;
    isPlaying: boolean;
    title: string;
    subtitle: string;
  }>({ connected: false, isPlaying: false, title: "", subtitle: "" });

  const handleVideoPlaybackStart = useCallback((info: { title: string; subtitle?: string }) => {
    setVideoNowPlaying({
      isPlaying: true,
      title: info.title,
      subtitle: info.subtitle || "",
    });
    setPauseMusicSignal((n) => n + 1);
  }, []);

  const handleVideoPlaybackStop = useCallback(() => {
    setVideoNowPlaying((prev) => (prev.isPlaying ? { ...prev, isPlaying: false } : prev));
  }, []);

  const handleMusicPlaybackStart = useCallback((info: { title: string; subtitle?: string }) => {
    setMusicNowPlaying((prev) => ({
      ...prev,
      connected: true,
      isPlaying: true,
      title: info.title || prev.title,
      subtitle: info.subtitle || prev.subtitle,
    }));
    setStopVideoSignal((n) => n + 1);
    setVideoNowPlaying((prev) => (prev.isPlaying ? { ...prev, isPlaying: false } : prev));
  }, []);

  const handleMusicStateChange = useCallback(
    (st: { connected: boolean; isPlaying: boolean; title: string; subtitle: string }) => {
      setMusicNowPlaying(st);
    },
    []
  );
  const [showMarketsTicker, setShowMarketsTicker] = useState<boolean>(() => {
    try {
      return localStorage.getItem(HIDE_MARKETS_TICKER_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const [showSportsTicker, setShowSportsTicker] = useState<boolean>(() => {
    try {
      return localStorage.getItem(HIDE_SPORTS_TICKER_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const [themeId, setThemeId] = useState<DeskThemeId>(() => {
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY) as DeskThemeId | null;
      return saved && saved in DESK_THEMES ? saved : "midnight";
    } catch {
      return "midnight";
    }
  });
  const theme = DESK_THEMES[themeId];
  const isLight = Boolean(theme.isLight);

  useEffect(() => {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, themeId);
    } catch {
      // Ignore
    }
  }, [themeId]);

  const rootRef = useRef<HTMLDivElement | null>(null);
  const checkDomFullscreen = () =>
    typeof document !== "undefined" &&
    Boolean(
      document.fullscreenElement ||
        (document as unknown as { webkitFullscreenElement?: Element | null }).webkitFullscreenElement
    );
  const checkBrowserFullscreen = () =>
    typeof window !== "undefined" &&
    Math.abs(window.innerWidth - window.screen.width) <= 2 &&
    Math.abs(window.innerHeight - window.screen.height) <= 2;

  const [isDomFullscreen, setIsDomFullscreen] = useState<boolean>(checkDomFullscreen);
  const [isBrowserFullscreen, setIsBrowserFullscreen] = useState<boolean>(checkBrowserFullscreen);
  const [fullscreenNotice, setFullscreenNotice] = useState<string | null>(null);
  const [dockingMonitor, setDockingMonitor] = useState(false);
  const isFullscreen = isDomFullscreen || isBrowserFullscreen;

  const showFsNotice = useCallback((msg: string) => {
    setFullscreenNotice(msg);
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const prevTitle = document.title;
    document.title = "Credenza Desk Companion";
    return () => {
      document.title = prevTitle;
    };
  }, []);

  const dockToMonitor2 = useCallback(
    async (enterFullscreen: boolean): Promise<boolean> => {
      setDockingMonitor(true);
      try {
        const res = await coreApi.dockDeskWindow({
          title_hint: "Credenza Desk Companion",
          monitor: 2,
          fullscreen: enterFullscreen,
        });
        if (res.ok) {
          setIsBrowserFullscreen(Boolean(res.fullscreen));
          setFullscreenNotice(null);
          return true;
        }
        return false;
      } catch {
        return false;
      } finally {
        setDockingMonitor(false);
      }
    },
    []
  );

  const autoMovedRef = useRef(false);
  useEffect(() => {
    if (!autoMove || autoMovedRef.current) return;
    autoMovedRef.current = true;
    const timer = window.setTimeout(() => {
      void dockToMonitor2(true);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [autoMove, dockToMonitor2]);

  useEffect(() => {
    if (!fullscreenNotice) return;
    const t = window.setTimeout(() => setFullscreenNotice(null), 3500);
    return () => window.clearTimeout(t);
  }, [fullscreenNotice]);

  // Listen to main Credenza window app changes over BroadcastChannel
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel("credenza-companion");
    ch.onmessage = (ev: MessageEvent) => {
      const msg = ev.data as Record<string, unknown> | null;
      if (!msg) return;
      if (msg.type === "desk_timer" && msg.timer && typeof msg.timer === "object") {
        applyRemoteTimer(msg.timer as MetisDeskTimerState);
        return;
      }
      if (msg.type === "set_desk_mode") {
        const mode = typeof msg.mode === "string" ? msg.mode.trim() : "";
        if (mode === "desk" || mode === "video" || mode === "music" || mode === "frame" || mode === "sidequest") {
          setViewMode(mode);
        }
        const presetId = typeof msg.video_preset === "string" ? msg.video_preset.trim() : "";
        if (presetId) {
          setViewMode("video");
          setVideoMounted(true);
          setRequestedVideoPreset((prev) => ({ presetId, nonce: (prev?.nonce ?? 0) + 1 }));
        }
        const frameSource = typeof msg.frame_source === "string" ? msg.frame_source.trim() : "";
        if (frameSource) {
          setViewMode("frame");
          setRequestedFrameSource((prev) => ({ source: frameSource, nonce: (prev?.nonce ?? 0) + 1 }));
        }
        return;
      }
      if (msg.type !== "active_app" || typeof msg.appId !== "string") return;
      const appId = msg.appId;
      setMainAppId(appId);
      setAutoFollow((curFollow) => {
        if (!curFollow || viewModeRef.current === "video" || viewModeRef.current === "music" || viewModeRef.current === "frame") {
          return curFollow;
        }
        if (appId === "sidequest") {
          setViewMode("sidequest");
        } else if (appId === "watchroom") {
          setViewMode("video");
        } else if (appId === "photos") {
          setViewMode("frame");
        } else if (viewModeRef.current === "sidequest") {
          setViewMode("desk");
        }
        return curFollow;
      });
    };
    return () => ch.close();
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(PINNED_MODE_STORAGE_KEY, autoFollow ? "0" : "1");
    } catch {
      // Ignore storage failures
    }
  }, [autoFollow]);

  useEffect(() => {
    try {
      localStorage.setItem(HIDE_MARKETS_TICKER_KEY, showMarketsTicker ? "0" : "1");
    } catch {
      // Ignore storage failures
    }
  }, [showMarketsTicker]);

  useEffect(() => {
    try {
      localStorage.setItem(HIDE_SPORTS_TICKER_KEY, showSportsTicker ? "0" : "1");
    } catch {
      // Ignore storage failures
    }
  }, [showSportsTicker]);

  useEffect(() => {
    if (typeof document === "undefined" || typeof window === "undefined") return;
    const syncFsState = () => {
      setIsDomFullscreen(checkDomFullscreen());
      setIsBrowserFullscreen(checkBrowserFullscreen());
    };
    const onFsError = () => {
      showFsNotice("Fullscreen blocked — press F11");
    };
    document.addEventListener("fullscreenchange", syncFsState);
    document.addEventListener("webkitfullscreenchange", syncFsState);
    document.addEventListener("fullscreenerror", onFsError);
    window.addEventListener("resize", syncFsState);
    return () => {
      document.removeEventListener("fullscreenchange", syncFsState);
      document.removeEventListener("webkitfullscreenchange", syncFsState);
      document.removeEventListener("fullscreenerror", onFsError);
      window.removeEventListener("resize", syncFsState);
    };
  }, [showFsNotice]);

  const toggleFullscreen = async () => {
    if (typeof document === "undefined") return;
    const docAny = document as unknown as {
      webkitFullscreenElement?: Element | null;
      webkitExitFullscreen?: () => Promise<void> | void;
    };
    try {
      if (document.fullscreenElement || docAny.webkitFullscreenElement) {
        if (document.exitFullscreen) {
          await document.exitFullscreen();
        } else if (docAny.webkitExitFullscreen) {
          await docAny.webkitExitFullscreen();
        }
        setFullscreenNotice(null);
        return;
      }
      if (checkBrowserFullscreen()) {
        if (isPopout && (await dockToMonitor2(false))) {
          return;
        }
        showFsNotice("Press F11 to exit browser fullscreen");
        return;
      }
      if (isPopout && (await dockToMonitor2(true))) {
        return;
      }
      const target = (rootRef.current || document.documentElement) as HTMLElement & {
        webkitRequestFullscreen?: () => Promise<void> | void;
      };
      if (target.requestFullscreen) {
        try {
          await target.requestFullscreen({ navigationUI: "hide" });
        } catch {
          await target.requestFullscreen();
        }
        setFullscreenNotice(null);
      } else if (target.webkitRequestFullscreen) {
        await target.webkitRequestFullscreen();
        setFullscreenNotice(null);
      } else {
        showFsNotice("Fullscreen unsupported — press F11");
      }
    } catch {
      showFsNotice("Fullscreen blocked — press F11");
    }
  };

  const closeCompanionWindow = async () => {
    const docAny = typeof document !== "undefined"
      ? (document as unknown as {
          webkitFullscreenElement?: Element | null;
          webkitExitFullscreen?: () => Promise<void> | void;
        })
      : null;
    if (typeof document !== "undefined") {
      if (document.fullscreenElement) {
        await document.exitFullscreen().catch(() => {});
      } else if (docAny?.webkitFullscreenElement && docAny.webkitExitFullscreen) {
        await Promise.resolve(docAny.webkitExitFullscreen()).catch(() => {});
      }
    }
    window.close();
  };

  // ==================== CLOCK STATE ====================
  const [now, setNow] = useState(() => new Date());
  const [use24h, setUse24h] = useState<boolean>(() => {
    try {
      return localStorage.getItem(CLOCK_24H_STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(CLOCK_24H_STORAGE_KEY, use24h ? "1" : "0");
    } catch {
      // Ignore
    }
  }, [use24h]);

  // ==================== CURRENT-LOCATION WEATHER STATE ====================
  const [weather, setWeather] = useState<DeskWeatherResponse | null>(null);
  const [weatherLoading, setWeatherLoading] = useState(false);
  const [weatherError, setWeatherError] = useState<string | null>(null);
  const coordsRef = useRef<{ lat: number; lon: number } | null>(null);

  const loadCurrentLocationWeather = useCallback(async (force = false) => {
    setWeatherLoading(true);
    setWeatherError(null);

    const resolveBrowserCoords = (): Promise<{ lat: number; lon: number } | null> =>
      new Promise((resolve) => {
        if (coordsRef.current && !force) {
          resolve(coordsRef.current);
          return;
        }
        if (typeof navigator === "undefined" || !navigator.geolocation) {
          resolve(null);
          return;
        }
        navigator.geolocation.getCurrentPosition(
          (pos) => {
            const c = {
              lat: Number(pos.coords.latitude.toFixed(4)),
              lon: Number(pos.coords.longitude.toFixed(4)),
            };
            coordsRef.current = c;
            resolve(c);
          },
          () => resolve(coordsRef.current),
          { timeout: 4000, maximumAge: 600_000 }
        );
      });

    try {
      const geo = await resolveBrowserCoords();
      const res = geo
        ? await coreApi.getDeskWeather({ lat: geo.lat, lon: geo.lon, force })
        : await coreApi.getDeskWeather({ autoLocation: true, force });
      setWeather(res);
    } catch (err) {
      setWeatherError(err instanceof Error ? err.message : "Weather unavailable");
    } finally {
      setWeatherLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCurrentLocationWeather(false);
    const id = window.setInterval(() => void loadCurrentLocationWeather(false), 15 * 60_000);
    return () => window.clearInterval(id);
  }, [loadCurrentLocationWeather]);

  // ==================== EDITABLE QUICK TIMER (0-999 MIN) ====================
  const [timerDurationSec, setTimerDurationSec] = useState(25 * 60);
  const [remainingMs, setRemainingMs] = useState(25 * 60 * 1000);
  const [timerRunning, setTimerRunning] = useState(false);
  const [timerDone, setTimerDone] = useState(false);
  const [timerMuted, setTimerMuted] = useState(false);
  const [timerLabel, setTimerLabel] = useState("");
  const [customMinInput, setCustomMinInput] = useState("25");
  const endTimeRef = useRef<number | null>(null);
  const timerVersionRef = useRef<number>(0);
  const timerHydratedRef = useRef<boolean>(false);

  const broadcastTimerSnapshot = useCallback((t: MetisDeskTimerState) => {
    if (typeof BroadcastChannel === "undefined") return;
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "desk_timer", timer: t });
      ch.close();
    } catch {
      // ignore
    }
  }, []);

  const syncTimerBackend = useCallback(
    (payload: {
      action: string;
      minutes?: number;
      seconds?: number;
      label?: string;
      muted?: boolean;
      emit_ui_command?: boolean;
    }) => {
      void metisApi
        .controlTimer({ emit_ui_command: true, ...payload })
        .then((res) => {
          if (res?.timer) {
            if (res.timer.version > timerVersionRef.current) {
              timerVersionRef.current = res.timer.version;
            }
            timerHydratedRef.current = true;
            broadcastTimerSnapshot(res.timer);
          }
        })
        .catch(() => {
          // keep local responsiveness if offline
        });
    },
    [broadcastTimerSnapshot]
  );

  const applyRemoteTimer = useCallback((t: MetisDeskTimerState) => {
    if (timerHydratedRef.current && t.version <= timerVersionRef.current) {
      return;
    }
    timerHydratedRef.current = true;
    timerVersionRef.current = t.version;
    const durSec = Math.max(0, Number(t.duration_sec || 0));
    setTimerDurationSec(durSec);
    setCustomMinInput(String(Math.max(0, Math.round(durSec / 60))));
    setTimerLabel(t.label || "");
    setTimerMuted(Boolean(t.muted));

    if (t.status === "running") {
      const endMs =
        typeof t.ends_at_epoch_ms === "number" && t.ends_at_epoch_ms > 0
          ? t.ends_at_epoch_ms
          : Date.now() + Math.max(0, Number(t.remaining_ms || 0));
      const left = Math.max(0, endMs - Date.now());
      endTimeRef.current = endMs;
      setRemainingMs(left);
      setTimerDone(left === 0);
      setTimerRunning(left > 0);
    } else if (t.status === "done") {
      endTimeRef.current = null;
      setRemainingMs(0);
      setTimerRunning(false);
      setTimerDone(true);
    } else {
      endTimeRef.current = null;
      setRemainingMs(Math.max(0, Number(t.remaining_ms || 0)));
      setTimerRunning(false);
      setTimerDone(false);
    }
  }, []);

  useEffect(() => {
    if (!timerRunning || endTimeRef.current === null) return;
    const id = window.setInterval(() => {
      if (endTimeRef.current === null) return;
      const left = Math.max(0, endTimeRef.current - Date.now());
      setRemainingMs(left);
      if (left === 0) {
        endTimeRef.current = null;
        setTimerRunning(false);
        setTimerDone(true);
        if (!timerMuted) playTimerChime();
        syncTimerBackend({ action: "complete", emit_ui_command: true });
      }
    }, 250);
    return () => window.clearInterval(id);
  }, [timerRunning, timerMuted, syncTimerBackend]);

  const applyMinutes = (minutesRaw: number, autoStart = false) => {
    const clamped = Math.max(0, Math.min(999, Math.round(minutesRaw)));
    const secs = clamped * 60;
    const ms = secs * 1000;
    setTimerDurationSec(secs);
    setRemainingMs(ms);
    setCustomMinInput(String(clamped));
    setTimerDone(false);
    if (autoStart && ms > 0) {
      endTimeRef.current = Date.now() + ms;
      setTimerRunning(true);
      syncTimerBackend({ action: "start", minutes: clamped });
    } else {
      endTimeRef.current = null;
      setTimerRunning(false);
      syncTimerBackend({ action: "set", minutes: clamped });
    }
  };

  const handleTimerMinutesInputChange = (raw: string) => {
    const cleaned = raw.replace(/[^\d]/g, "").slice(0, 3);
    setCustomMinInput(cleaned);
    if (cleaned === "") return;
    const clamped = Math.max(0, Math.min(999, Number(cleaned)));
    if (!timerRunning) {
      const secs = clamped * 60;
      setTimerDurationSec(secs);
      setRemainingMs(secs * 1000);
      setTimerDone(false);
    }
  };

  const toggleTimerRun = () => {
    if (timerRunning) {
      const left = endTimeRef.current !== null ? Math.max(0, endTimeRef.current - Date.now()) : remainingMs;
      endTimeRef.current = null;
      setRemainingMs(left);
      setTimerRunning(false);
      syncTimerBackend({ action: "pause" });
    } else {
      const parsedInput = Number(customMinInput);
      const startMs =
        remainingMs > 0
          ? remainingMs
          : Number.isFinite(parsedInput) && parsedInput > 0
          ? Math.min(999, parsedInput) * 60_000
          : timerDurationSec * 1000;
      if (startMs <= 0) return;
      const startingFresh = timerDone || remainingMs <= 0;
      setTimerDone(false);
      setRemainingMs(startMs);
      endTimeRef.current = Date.now() + startMs;
      setTimerRunning(true);
      syncTimerBackend(
        startingFresh
          ? { action: "start", minutes: Math.round(startMs / 60_000) }
          : { action: "resume" }
      );
    }
  };

  const resetTimer = () => {
    endTimeRef.current = null;
    setTimerRunning(false);
    setTimerDone(false);
    setRemainingMs(timerDurationSec * 1000);
    syncTimerBackend({ action: "reset" });
  };

  // ==================== TICKERS & AI/SPORTS ====================
  const [tickers, setTickers] = useState<TickerItem[]>([]);
  const [portfolioDayPnl, setPortfolioDayPnl] = useState<{
    dayPnl: number;
    dayPnlPct: number | null;
    totalValue: number;
    extPnl?: number | null;
    extPnlPct?: number | null;
    extSession?: string | null;
  } | null>(null);
  const [sportsEvents, setSportsEvents] = useState<SportsEventItem[]>([]);
  const [hasLiveSports, setHasLiveSports] = useState(false);
  const [tickerPollMs, setTickerPollMs] = useState(60_000);
  const [deskExtOverride, setDeskExtOverride] = useState<boolean | null>(() => {
    try {
      const saved = localStorage.getItem(DESK_EXT_TICKER_KEY);
      if (saved === "1") return true;
      if (saved === "0") return false;
      return null;
    } catch {
      return null;
    }
  });
  const [sysSettings, setSysSettings] = useState<SystemSettingsResponse | null>(null);
  const [localProbe, setLocalProbe] = useState<LocalLlmProbeResponse | null>(null);
  const [refreshingFeeds, setRefreshingFeeds] = useState(false);
  const localProbedOnceRef = useRef(false);

  const effectiveExtTickers =
    deskExtOverride ?? (sysSettings?.market_refresh_schedule?.desk_extended_tickers ?? true);

  const toggleDeskExtTickers = (e: React.MouseEvent) => {
    e.stopPropagation();
    const next = !effectiveExtTickers;
    setDeskExtOverride(next);
    try {
      localStorage.setItem(DESK_EXT_TICKER_KEY, next ? "1" : "0");
    } catch {
      // Ignore storage errors
    }
  };

  // Scratchpad
  const [scratchpad, setScratchpad] = useState<string>(() => {
    try {
      return localStorage.getItem(SCRATCHPAD_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  });
  const [copiedNote, setCopiedNote] = useState(false);

  useEffect(() => {
    try {
      localStorage.setItem(SCRATCHPAD_STORAGE_KEY, scratchpad);
    } catch {
      // Ignore
    }
  }, [scratchpad]);

  const loadTickers = useCallback(async () => {
    const mktRes = await stocksApi.getMarketsOverview(false).then(
      (value) => ({ status: "fulfilled" as const, value }),
      (reason) => ({ status: "rejected" as const, reason })
    );

    const sessionKey =
      mktRes.status === "fulfilled"
        ? (mktRes.value.opening_tape?.session || "").toLowerCase()
        : "";
    const useExtQuotes = Boolean(effectiveExtTickers && sessionKey !== "regular");

    const portRes = await stocksApi.getPortfolio(useExtQuotes).then(
      (value) => ({ status: "fulfilled" as const, value }),
      (reason) => ({ status: "rejected" as const, reason })
    );

    const items: TickerItem[] = [];
    const seen = new Set<string>();

    if (useExtQuotes && mktRes.status === "fulfilled") {
      const futures = mktRes.value.futures || [];
      for (const futTarget of [
        { raw: "ES=F", disp: "ES" },
        { raw: "NQ=F", disp: "NQ" },
      ]) {
        const fut = futures.find(
          (f) => f.symbol?.toUpperCase() === futTarget.raw || f.display_symbol?.toUpperCase() === futTarget.disp
        );
        if (fut && typeof fut.price === "number" && !seen.has(futTarget.disp)) {
          seen.add(futTarget.raw);
          seen.add(futTarget.disp);
          items.push({
            key: `fut-${futTarget.disp}`,
            symbol: futTarget.disp,
            label: fut.name || futTarget.disp,
            price: fut.price,
            changePct: typeof fut.change_pct === "number" ? fut.change_pct * 100 : null,
            group: "Futures",
            format: "points",
          });
        }
      }
    }

    if (portRes.status === "fulfilled") {
      const p = portRes.value;
      if (p.holdings.length > 0 || p.total_value > 0) {
        setPortfolioDayPnl({
          dayPnl: p.day_pnl,
          dayPnlPct: typeof p.day_pnl_pct === "number" ? p.day_pnl_pct * 100 : null,
          totalValue: p.total_value,
          extPnl: useExtQuotes && typeof p.extended_pnl === "number" ? p.extended_pnl : null,
          extPnlPct:
            useExtQuotes && typeof p.extended_pnl_pct === "number" ? p.extended_pnl_pct * 100 : null,
          extSession: useExtQuotes ? p.extended_session ?? null : null,
        });
      } else {
        setPortfolioDayPnl(null);
      }
      for (const h of p.holdings) {
        const sym = h.symbol.toUpperCase();
        const showExt = useExtQuotes && typeof h.ext_price === "number" && h.ext_price > 0;
        const displayPx = showExt ? h.ext_price : h.price;
        const rawChgPct = showExt ? (h.ext_change_pct ?? h.change_pct) : h.change_pct;
        if (typeof displayPx === "number" && !seen.has(sym)) {
          seen.add(sym);
          if (sym === "BTC-USD") seen.add("BTC");
          if (sym === "BTC") seen.add("BTC-USD");
          items.push({
            key: `port-${sym}`,
            symbol: sym,
            label: h.name || sym,
            price: displayPx,
            changePct: typeof rawChgPct === "number" ? rawChgPct * 100 : null,
            group: "Portfolio",
            format: "currency",
            extBadge: showExt
              ? h.ext_session === "pre"
                ? "PRE"
                : h.ext_session === "post"
                ? "POST"
                : undefined
              : undefined,
          });
        }
      }
    }

    if (mktRes.status === "fulfilled") {
      const m = mktRes.value;
      const pool = [...(m.indices || []), ...(m.fx_rates || []), ...(m.crypto || [])];
      const targets: Array<{
        displaySymbol: string;
        aliases: string[];
        group: TickerItem["group"];
        format: TickerItem["format"];
      }> = [
        { displaySymbol: "DJI", aliases: ["^DJI", "DJI"], group: "Index", format: "points" },
        { displaySymbol: "IXIC", aliases: ["^IXIC", "IXIC"], group: "Index", format: "points" },
        { displaySymbol: "VIX", aliases: ["^VIX", "VIX"], group: "Index", format: "points" },
        { displaySymbol: "US10YR", aliases: ["^TNX", "US10Y", "US10YR"], group: "Rate", format: "percent" },
        { displaySymbol: "BTC-USD", aliases: ["BTC-USD", "BTC"], group: "Crypto", format: "currency" },
      ];

      for (const target of targets) {
        if (target.aliases.some((alias) => seen.has(alias))) continue;
        const match = pool.find((asset) => {
          const raw = (asset.symbol || "").toUpperCase();
          const disp = (asset.display_symbol || "").toUpperCase();
          return target.aliases.includes(raw) || target.aliases.includes(disp);
        });
        if (match && typeof match.price === "number") {
          for (const alias of target.aliases) seen.add(alias);
          seen.add(target.displaySymbol);
          items.push({
            key: `mkt-${target.displaySymbol}`,
            symbol: target.displaySymbol,
            label: match.name || target.displaySymbol,
            price: match.price,
            changePct: typeof match.change_pct === "number" ? match.change_pct * 100 : null,
            group: target.group,
            format: target.format,
          });
        }
      }
    }

    setTickers(items);
  }, [effectiveExtTickers]);

  const loadSports = useCallback(async () => {
    try {
      const res = await watchroomApi.getMyTeamsSports(14, false);
      const liveGames = res.live_games || [];
      setHasLiveSports(liveGames.length > 0);
      const seenIds = new Set<string>();
      const merged: SportsEventItem[] = [];
      for (const ev of [
        ...liveGames,
        ...(res.upcoming_games || []),
        ...(res.recent_results || []),
      ]) {
        if (!ev?.id || seenIds.has(ev.id)) continue;
        seenIds.add(ev.id);
        merged.push(ev);
      }
      setSportsEvents(merged.slice(0, 32));
    } catch {
      // Non-fatal
    }
  }, []);

  const syncPollSchedule = useCallback(async () => {
    try {
      const jobsSnap = await coreApi.getSystemJobs();
      const sec = jobsSnap.recommended_ticker_poll_sec;
      if (typeof sec === "number" && Number.isFinite(sec)) {
        setTickerPollMs(Math.max(30_000, Math.min(300_000, Math.round(sec * 1000))));
      }
    } catch {
      // Non-fatal
    }
  }, []);

  const loadAiStatus = useCallback(async (probeLocal = false) => {
    try {
      const settings = await coreApi.getSystemSettings();
      setSysSettings(settings);
      if (settings.local_llm_enabled) {
        if (probeLocal || !localProbedOnceRef.current) {
          localProbedOnceRef.current = true;
          try {
            const probe = await coreApi.probeLocalLlm({});
            setLocalProbe(probe);
          } catch {
            setLocalProbe(null);
          }
        }
      } else {
        localProbedOnceRef.current = false;
        setLocalProbe(null);
      }
    } catch {
      // Non-fatal
    }
  }, []);

  useEffect(() => {
    void loadTickers();
    const idStocks = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadTickers();
    }, tickerPollMs);
    return () => window.clearInterval(idStocks);
  }, [loadTickers, tickerPollMs]);

  useEffect(() => {
    void loadSports();
    const sportsMs = hasLiveSports ? 30_000 : 300_000;
    const idSports = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadSports();
    }, sportsMs);
    return () => window.clearInterval(idSports);
  }, [loadSports, hasLiveSports]);

  useEffect(() => {
    void loadAiStatus(true);
    void syncPollSchedule();
    const idAi = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadAiStatus(false);
      void syncPollSchedule();
    }, 300_000);
    return () => window.clearInterval(idAi);
  }, [loadAiStatus, syncPollSchedule]);

  const handleManualRefreshAll = async () => {
    setRefreshingFeeds(true);
    if (viewMode === "video") {
      setVideoRefreshToken((v) => v + 1);
    }
    if (viewMode === "music") {
      setMusicRefreshToken((v) => v + 1);
    }
    await Promise.allSettled([
      loadTickers(),
      loadSports(),
      loadCurrentLocationWeather(true),
      loadAiStatus(true),
      syncPollSchedule(),
    ]);
    setRefreshingFeeds(false);
  };

  const mainAppManifest = useMemo(
    () => APP_REGISTRY.find((a) => a.id === mainAppId),
    [mainAppId]
  );

  const marketSession = useMemo(() => getNyseSessionStatus(now, isLight), [now, isLight]);
  const timeFormatted = useMemo(
    () =>
      now.toLocaleTimeString("en-US", {
        hour: use24h ? "2-digit" : "numeric",
        minute: "2-digit",
        second: "2-digit",
        hour12: !use24h,
      }),
    [now, use24h]
  );
  const timeShortFormatted = useMemo(
    () =>
      now.toLocaleTimeString("en-US", {
        hour: use24h ? "2-digit" : "numeric",
        minute: "2-digit",
        hour12: !use24h,
      }),
    [now, use24h]
  );
  const dateFormatted = useMemo(
    () =>
      now.toLocaleDateString("en-US", {
        weekday: "long",
        month: "short",
        day: "numeric",
        year: "numeric",
      }),
    [now]
  );

  const timerPct =
    timerDurationSec > 0 ? Math.min(100, Math.max(0, (remainingMs / (timerDurationSec * 1000)) * 100)) : 0;
  const stockTickerLoop = tickers.length >= 3 ? [...tickers, ...tickers] : tickers;
  const sportsTickerLoop = sportsEvents.length >= 3 ? [...sportsEvents, ...sportsEvents] : sportsEvents;
  const tickerDurationSec = Math.max(24, tickers.length * 4);
  const sportsDurationSec = Math.max(28, sportsEvents.length * 4.5);

  // Metis Suite-Wide Mentor Stage Controller (Monitor 2)
  const handleMetisDeskCommand = useCallback(
    (cmd: MetisUiCommand) => {
      if (cmd.type === "desk_timer" && cmd.timer) {
        applyRemoteTimer(cmd.timer);
        return;
      }
      if (cmd.type === "set_desk_mode") {
        const mode = String(cmd.mode || "").trim();
        if (mode === "desk" || mode === "video" || mode === "music" || mode === "frame" || mode === "sidequest") {
          setViewMode(mode);
        }
        const presetId = typeof cmd.video_preset === "string" ? cmd.video_preset.trim() : "";
        if (presetId) {
          setViewMode("video");
          setVideoMounted(true);
          setRequestedVideoPreset((prev) => ({ presetId, nonce: (prev?.nonce ?? 0) + 1 }));
        }
        const frameSource = typeof cmd.frame_source === "string" ? cmd.frame_source.trim() : "";
        if (frameSource) {
          setViewMode("frame");
          setRequestedFrameSource((prev) => ({ source: frameSource, nonce: (prev?.nonce ?? 0) + 1 }));
        }
      }
    },
    [applyRemoteTimer]
  );

  const handleNavigateMainFromCompanion = useCallback((targetHash: string) => {
    if (typeof BroadcastChannel === "undefined") return;
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "navigate_main", hash: targetHash });
      ch.close();
    } catch {
      // ignore
    }
  }, []);

  const metisController = useMetisController({
    surface: "companion",
    activeContext: { active_app: mainAppId, view_mode: viewMode, monitor: "companion" },
    onNavigateMain: handleNavigateMainFromCompanion,
    onDeskCommand: handleMetisDeskCommand,
  });

  useEffect(() => {
    if (metisController.deskTimer) {
      applyRemoteTimer(metisController.deskTimer);
    }
  }, [metisController.deskTimer, applyRemoteTimer]);

  return (
    <div
      ref={rootRef}
      className={`h-screen w-screen overflow-hidden flex flex-col select-none transition-colors ${theme.shellBg}`}
    >
      {/* 1. TOP STREAMING STOCK & MARKET TICKER (+25%) */}
      {showMarketsTicker && (
        <div className={`h-14 shrink-0 ${theme.tickerBg} border-b ${theme.borderCls} flex items-center overflow-hidden`}>
          <button
            type="button"
            onClick={() => setShowMarketsTicker(false)}
            title="Click to hide Markets ticker"
            className={`shrink-0 h-full px-4 ${theme.tickerLeadBg} border-r ${theme.borderCls} flex items-center gap-2.5 text-base font-bold cursor-pointer hover:brightness-125 transition`}
          >
            <Activity className={`w-6 h-6 ${isLight ? "text-emerald-600" : "text-emerald-400"}`} />
            <span className={`${theme.textSecondary} uppercase tracking-wider text-base`}>Markets</span>
            <span
              role="button"
              tabIndex={0}
              onClick={toggleDeskExtTickers}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  toggleDeskExtTickers(e as unknown as React.MouseEvent);
                }
              }}
              title={
                effectiveExtTickers
                  ? "23×5 Extended & Futures overlay ON outside RTH (click to toggle)"
                  : "23×5 Extended & Futures overlay OFF (click to enable)"
              }
              className={`px-2 py-0.5 rounded text-xs font-bold border transition ${
                effectiveExtTickers ? theme.accentSoft : `${theme.badgeCls} ${theme.textMuted} opacity-75`
              }`}
            >
              23×5
            </span>
            {portfolioDayPnl && (
              <span
                className={`px-2.5 py-0.5 rounded text-base tabular-nums border ${
                  portfolioDayPnl.dayPnl >= 0
                    ? isLight
                      ? "bg-emerald-100 border-emerald-300 text-emerald-800"
                      : "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                    : isLight
                    ? "bg-rose-100 border-rose-300 text-rose-800"
                    : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                }`}
                title={`Total Portfolio Value: $${portfolioDayPnl.totalValue.toLocaleString(undefined, { maximumFractionDigits: 0 })}`}
              >
                {typeof portfolioDayPnl.extPnl === "number" ? "Ext " : "Day "}
                {(typeof portfolioDayPnl.extPnl === "number" ? portfolioDayPnl.extPnl : portfolioDayPnl.dayPnl) >= 0
                  ? "+"
                  : "-"}
                $
                {Math.abs(
                  typeof portfolioDayPnl.extPnl === "number" ? portfolioDayPnl.extPnl : portfolioDayPnl.dayPnl
                ).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                {typeof (portfolioDayPnl.extPnlPct ?? portfolioDayPnl.dayPnlPct) === "number"
                  ? ` (${(portfolioDayPnl.extPnlPct ?? portfolioDayPnl.dayPnlPct)! >= 0 ? "+" : ""}${(portfolioDayPnl.extPnlPct ?? portfolioDayPnl.dayPnlPct)!.toFixed(2)}%)`
                  : ""}
              </span>
            )}
          </button>

          <div className="flex-1 min-w-0 overflow-hidden ticker-container">
            {tickers.length === 0 ? (
              <div className={`px-4 text-lg ${theme.textMuted}`}>Loading market quotes...</div>
            ) : (
              <div
                className={tickers.length >= 3 ? "animate-ticker items-center gap-7 px-4" : "flex items-center gap-7 px-4"}
                style={{ "--ticker-duration": `${tickerDurationSec}s` } as React.CSSProperties}
              >
                {stockTickerLoop.map((item, i) => {
                  const pos = (item.changePct ?? 0) >= 0;
                  return (
                    <div
                      key={`${item.key}-${i}`}
                      className="inline-flex items-center gap-2 text-xl whitespace-nowrap tabular-nums"
                    >
                      <span
                        className={`text-sm px-1.5 py-0.5 rounded font-bold uppercase ${
                          item.group === "Portfolio"
                            ? theme.portTagCls
                            : item.group === "Futures"
                            ? theme.accentSoft
                            : item.group === "Crypto"
                            ? theme.cryptoTagCls
                            : theme.tagCls
                        }`}
                      >
                        {item.group === "Portfolio"
                          ? "HOLD"
                          : item.group === "Futures"
                          ? "FUT"
                          : item.group === "Index"
                          ? "IDX"
                          : item.group === "Rate"
                          ? "YLD"
                          : "CRY"}
                      </span>
                      <span className={`font-bold ${theme.textPrimary}`}>{item.symbol}</span>
                      {item.extBadge && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-amber-300 font-bold">
                          {item.extBadge}
                        </span>
                      )}
                      <span className={theme.textSecondary}>
                        {item.format === "currency"
                          ? `$${item.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : item.format === "percent"
                          ? `${item.price.toFixed(2)}%`
                          : item.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </span>
                      {typeof item.changePct === "number" && (
                        <span
                          className={`inline-flex items-center gap-1 font-semibold ${pos ? theme.posText : theme.negText}`}
                        >
                          {pos ? <TrendingUp className="w-5 h-5" /> : <TrendingDown className="w-5 h-5" />}
                          {pos ? "+" : ""}
                          {item.changePct.toFixed(2)}%
                        </span>
                      )}
                      <span className={`${theme.textMuted} opacity-35 ml-2`}>|</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* 2. SLIM COMPANION CONTROL BAR + THEME SWITCHER */}
      <div
        className={`h-12 shrink-0 px-3.5 ${theme.controlBarBg} border-b ${theme.borderCls} flex items-center justify-between gap-2 text-sm`}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-md border text-sm font-bold ${theme.accentSoft}`}
          >
            <Monitor className="w-4 h-4" />
            Credenza Desk
          </div>

          <div className={`inline-flex rounded-lg border p-0.5 text-sm ${theme.subCardBg} ${theme.borderCls}`}>
            <button
              type="button"
              onClick={() => setViewMode("desk")}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                viewMode === "desk"
                  ? `border ${theme.accentSoft}`
                  : `${theme.textMuted} hover:opacity-100`
              }`}
            >
              <LayoutGrid className="w-4 h-4" /> Desk Fallback
            </button>
            <button
              type="button"
              onClick={() => setViewMode("video")}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                viewMode === "video"
                  ? "bg-violet-500/20 text-violet-200 border border-violet-500/40"
                  : `${theme.textMuted} hover:opacity-100`
              }`}
            >
              <Tv className="w-4 h-4" />
              <span>Video</span>
              {videoNowPlaying.isPlaying && viewMode !== "video" && (
                <span className="w-2 h-2 rounded-full bg-violet-400 animate-pulse" title="Playing in background" />
              )}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("music")}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                viewMode === "music"
                  ? "bg-emerald-500/20 text-emerald-200 border border-emerald-500/40"
                  : `${theme.textMuted} hover:opacity-100`
              }`}
            >
              <Music className="w-4 h-4" />
              <span>Music</span>
              {musicNowPlaying.isPlaying && viewMode !== "music" && (
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" title="Playing in background" />
              )}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("frame")}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                viewMode === "frame"
                  ? isLight
                    ? "bg-indigo-100 text-indigo-900 border border-indigo-300"
                    : "bg-indigo-500/20 text-indigo-200 border border-indigo-500/40"
                  : `${theme.textMuted} hover:opacity-100`
              }`}
            >
              <ImageIcon className="w-4 h-4" /> Frame
            </button>
            <button
              type="button"
              onClick={() => setViewMode("sidequest")}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                viewMode === "sidequest"
                  ? isLight
                    ? "bg-amber-100 text-amber-900 border border-amber-300"
                    : "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                  : `${theme.textMuted} hover:opacity-100`
              }`}
            >
              <Compass className="w-4 h-4" /> Sidequest Map
            </button>
          </div>

          {musicNowPlaying.isPlaying && viewMode !== "music" && (
            <div
              className={`hidden md:inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 rounded-lg border border-emerald-500/35 bg-emerald-500/15 text-emerald-200 text-xs font-semibold max-w-[260px]`}
            >
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse shrink-0" />
              <button
                type="button"
                onClick={() => setViewMode("music")}
                className="truncate hover:underline text-left"
                title={`Spotify: ${musicNowPlaying.title}${musicNowPlaying.subtitle ? ` — ${musicNowPlaying.subtitle}` : ""}`}
              >
                {musicNowPlaying.title || "Spotify Playing"}
              </button>
              <button
                type="button"
                onClick={() => setPauseMusicSignal((n) => n + 1)}
                className="p-1 rounded hover:bg-emerald-500/25 shrink-0"
                title="Pause Spotify"
              >
                <Pause className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {videoNowPlaying.isPlaying && viewMode !== "video" && (
            <div
              className={`hidden md:inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 rounded-lg border border-violet-500/35 bg-violet-500/15 text-violet-200 text-xs font-semibold max-w-[260px]`}
            >
              <span className="w-2 h-2 rounded-full bg-violet-400 animate-pulse shrink-0" />
              <button
                type="button"
                onClick={() => setViewMode("video")}
                className="truncate hover:underline text-left"
                title={`Video: ${videoNowPlaying.title}`}
              >
                {videoNowPlaying.title || "Video Playing"}
              </button>
              <button
                type="button"
                onClick={() => setStopVideoSignal((n) => n + 1)}
                className="p-1 rounded hover:bg-violet-500/25 shrink-0"
                title="Stop Video"
              >
                <Square className="w-3 h-3 fill-current" />
              </button>
            </div>
          )}

          {mainAppManifest && (
            <span
              className={`hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-sm ${theme.badgeCls}`}
            >
              <span className={theme.textMuted}>Main:</span>
              <span className="font-semibold">{mainAppManifest.name}</span>
            </span>
          )}

          {!showMarketsTicker && (
            <button
              type="button"
              onClick={() => setShowMarketsTicker(true)}
              title="Show Markets ticker"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold hover:brightness-125 transition ${theme.badgeCls}`}
            >
              <Activity className="w-4 h-4 text-emerald-400" /> Show Markets
            </button>
          )}

          {!showSportsTicker && (
            <button
              type="button"
              onClick={() => setShowSportsTicker(true)}
              title="Show My Teams ticker"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold hover:brightness-125 transition ${theme.badgeCls}`}
            >
              <Trophy className="w-4 h-4 text-amber-400" /> Show My Teams
            </button>
          )}
        </div>

        <div className="flex items-center gap-2">
          {viewMode !== "desk" && (
            <>
              {(timerRunning || timerDone || (remainingMs > 0 && remainingMs < timerDurationSec * 1000)) && (
                <div
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border text-lg font-black tabular-nums tracking-tight transition ${
                    timerDone
                      ? isLight
                        ? "bg-amber-100 border-amber-400 text-amber-900 animate-pulse"
                        : "bg-amber-500/20 border-amber-400/50 text-amber-200 animate-pulse"
                      : timerRunning
                      ? isLight
                        ? "bg-emerald-100 border-emerald-300 text-emerald-900"
                        : "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                      : theme.badgeCls
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => (timerDone ? resetTimer() : toggleTimerRun())}
                    title={
                      timerDone
                        ? "Timer finished — click to dismiss & reset"
                        : timerRunning
                        ? "Timer running — click to pause"
                        : "Timer paused — click to resume"
                    }
                    className="inline-flex items-center gap-1.5 hover:brightness-125"
                  >
                    {timerRunning || timerDone ? (
                      <TimerIcon className="w-4 h-4 shrink-0" />
                    ) : (
                      <Pause className="w-4 h-4 shrink-0 opacity-80" />
                    )}
                    <span>
                      {timerDone
                        ? timerLabel
                          ? `${timerLabel}: Time's Up!`
                          : "Time's Up!"
                        : `${timerLabel ? `${timerLabel} · ` : ""}${formatTimerMs(remainingMs)}`}
                    </span>
                  </button>
                  {(!timerRunning || timerDone) && (
                    <button
                      type="button"
                      onClick={resetTimer}
                      title="Reset timer"
                      className="ml-0.5 p-0.5 rounded hover:bg-black/20 opacity-80 hover:opacity-100"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              )}
              <button
                type="button"
                onClick={() => setUse24h((v) => !v)}
                title="Current time (click to toggle 12h / 24h)"
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border text-lg font-black tabular-nums tracking-tight hover:brightness-125 transition ${theme.badgeCls}`}
              >
                <Clock className={`w-4 h-4 ${theme.accentText}`} />
                <span>{timeShortFormatted}</span>
              </button>
            </>
          )}

          {fullscreenNotice && (
            <span className="hidden lg:inline-flex items-center px-2.5 py-1 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 text-xs font-semibold">
              {fullscreenNotice}
            </span>
          )}

          {/* Desk Theme Switcher */}
          <div
            className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border ${theme.badgeCls}`}
            title={`Theme: ${theme.name}`}
          >
            <Palette className={`w-4 h-4 ${theme.accentText}`} />
            {(Object.values(DESK_THEMES) as DeskTheme[]).map((t) => {
              const active = t.id === themeId;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setThemeId(t.id)}
                  title={`${t.name} theme`}
                  className={`w-4 h-4 rounded-full border transition ${t.swatchCls} ${
                    active
                      ? isLight
                        ? "ring-2 ring-sky-600 scale-110 border-white"
                        : "ring-2 ring-white scale-110 border-white"
                      : "opacity-65 hover:opacity-100 border-slate-500"
                  }`}
                />
              );
            })}
          </div>

          {viewMode === "frame" && (
          <div className={`relative z-10 flex-1 min-h-0 flex flex-col h-full ${theme.shellBg}`}>
            <DeskFrameView
              requestedSource={requestedFrameSource}
              onNavigateMain={handleNavigateMainFromCompanion}
            />
          </div>
        )}

        {viewMode === "sidequest" && (
            <button
              type="button"
              onClick={() => setAutoFollow((v) => !v)}
              title={
                autoFollow
                  ? "Auto-Follow ON: switches automatically to Sidequest Map when Sidequest is active in Credenza"
                  : "Pinned: stays on Sidequest Map regardless of main Credenza window"
              }
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold transition ${
                autoFollow
                  ? theme.accentSoft
                  : isLight
                  ? "bg-amber-100 border-amber-300 text-amber-800"
                  : "bg-amber-500/15 border-amber-500/40 text-amber-200"
              }`}
            >
              {autoFollow ? <Link2 className="w-4 h-4" /> : <Pin className="w-4 h-4" />}
              {autoFollow ? "Auto-Follow" : "Pinned"}
            </button>
          )}

          <button
            type="button"
            onClick={() => void handleManualRefreshAll()}
            title="Refresh tickers, sports, weather & AI status"
            className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-sm font-semibold ${theme.badgeCls}`}
          >
            <RefreshCw className={`w-4 h-4 ${refreshingFeeds ? `animate-spin ${theme.accentText}` : ""}`} />
          </button>

          <button
            type="button"
            onClick={() => void toggleFullscreen()}
            title={isFullscreen ? "Exit borderless fullscreen" : "Remove Windows bar & fill Monitor 2 (F11)"}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold ${
              isFullscreen ? theme.accentSoft : theme.badgeCls
            }`}
          >
            {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
            {isFullscreen ? "Exit Fullscreen" : "Fullscreen"}
          </button>

          {isPopout && (
            <button
              type="button"
              onClick={() => {
                void dockToMonitor2(true).then((ok) => {
                  if (!ok) showFsNotice("Could not move window automatically");
                });
              }}
              disabled={dockingMonitor}
              title="Move Desk Companion to Monitor 2 & snap borderless fullscreen"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-sm font-semibold hover:brightness-125 transition ${theme.badgeCls}`}
            >
              <Monitor className={`w-4 h-4 ${theme.accentText}`} />
              {dockingMonitor ? "Docking..." : "Mon 2"}
            </button>
          )}

          <button
            type="button"
            onClick={() => void closeCompanionWindow()}
            title="Close Desk Companion window"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-semibold ${
              isLight
                ? "bg-rose-100 hover:bg-rose-200 border-rose-300 text-rose-800"
                : "bg-rose-500/15 hover:bg-rose-500/25 border-rose-500/40 text-rose-200"
            }`}
          >
            <X className="w-4 h-4" /> Close
          </button>
        </div>
      </div>

      {/* 3. CENTER COCKPIT AREA (Persistent Media Mount + Active View) */}
      <div className="flex-1 min-h-0 flex flex-col overflow-hidden relative">
        {videoMounted && (
          <div
            className={
              viewMode === "video"
                ? "relative z-10 flex-1 min-h-0 flex flex-col h-full"
                : "absolute inset-0 invisible pointer-events-none opacity-0 -z-10 flex flex-col"
            }
          >
            <DeskVideoView
              theme={theme}
              refreshToken={videoRefreshToken}
              stopSignal={stopVideoSignal}
              onPlaybackStart={handleVideoPlaybackStart}
              onPlaybackStop={handleVideoPlaybackStop}
              requestedPreset={requestedVideoPreset}
            />
          </div>
        )}

        <div
          className={
            viewMode === "music"
              ? "relative z-10 flex-1 min-h-0 flex flex-col h-full"
              : "hidden"
          }
        >
          <DeskMusicView
            theme={theme}
            isVisible={viewMode === "music"}
            refreshToken={musicRefreshToken}
            pauseSignal={pauseMusicSignal}
            onPlaybackStart={handleMusicPlaybackStart}
            onPlaybackStateChange={handleMusicStateChange}
          />
        </div>

        {viewMode === "frame" && (
          <div className={`relative z-10 flex-1 min-h-0 flex flex-col h-full ${theme.shellBg}`}>
            <DeskFrameView
              requestedSource={requestedFrameSource}
              onNavigateMain={handleNavigateMainFromCompanion}
            />
          </div>
        )}

        {viewMode === "sidequest" && (
          <div className={`relative z-10 flex-1 min-h-0 flex flex-col h-full ${theme.shellBg}`}>
            <Suspense
              fallback={
                <div className={`flex-1 flex items-center justify-center text-base ${theme.textMuted}`}>
                  Loading Sidequest Live Map...
                </div>
              }
            >
              <SidequestApp
                activeTab="sidequest_map"
                hash="#/sidequest/map?popout=1&embedded=1"
                onNavigateHash={onNavigateHash}
              />
            </Suspense>
          </div>
        )}

        {viewMode === "desk" && (
          <div className={`relative z-10 flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-3 p-3 overflow-y-auto lg:overflow-hidden ${theme.shellBg}`}>
            {/* LEFT PANEL (col-span-3): CLOCK + EDITABLE TIMER + CURRENT-LOCATION WEATHER */}
            <section
              className={`lg:col-span-3 ${theme.cardBg} border ${
                timerDone
                  ? "border-amber-400 shadow-[0_0_24px_rgba(251,191,36,0.2)]"
                  : theme.borderCls
              } rounded-2xl p-3.5 flex flex-col justify-between gap-2 min-h-0 overflow-y-auto`}
            >
              {/* TOP: CLOCK & MARKET SESSION (no world time zones) */}
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-1.5">
                  <div className={`inline-flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider ${theme.accentText}`}>
                    <Clock className="w-4 h-4" /> Time
                  </div>
                  <div className="flex items-center gap-1">
                    <span className={`px-2 py-0.5 rounded-full border text-xs font-bold ${marketSession.toneClass}`}>
                      {marketSession.label}
                      {marketSession.detail ? ` · ${marketSession.detail}` : ""}
                    </span>
                    <button
                      type="button"
                      onClick={() => setUse24h((v) => !v)}
                      className={`px-1.5 py-0.5 rounded border text-xs font-bold ${theme.badgeCls}`}
                      title="Toggle 12h / 24h clock"
                    >
                      {use24h ? "24H" : "12H"}
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap items-baseline justify-between gap-2 pt-0.5">
                  <div className={`text-4xl 2xl:text-5xl font-black tracking-tight tabular-nums leading-none ${theme.textPrimary}`}>
                    {timeFormatted}
                  </div>
                  <div className={`text-sm 2xl:text-base font-medium ${theme.textMuted}`}>{dateFormatted}</div>
                </div>
              </div>

              {/* MIDDLE: COMPACT EDITABLE QUICK TIMER (0-999m) */}
              <div className={`pt-2 border-t ${theme.dividerCls} space-y-1.5`}>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <div className={`inline-flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider shrink-0 ${isLight ? "text-amber-700" : "text-amber-300"}`}>
                      <TimerIcon className="w-4 h-4" /> Timer
                    </div>
                    {timerLabel && (
                      <span className={`px-2 py-0.5 rounded-md border text-xs font-semibold truncate max-w-[140px] ${theme.badgeCls}`}>
                        {timerLabel}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {timerDone && (
                      <span
                        className={`px-2 py-0.5 rounded border text-xs font-bold animate-pulse ${
                          isLight
                            ? "bg-amber-100 border-amber-400 text-amber-900"
                            : "bg-amber-500/20 border-amber-400/50 text-amber-200"
                        }`}
                      >
                        Time&apos;s Up!
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        const nextMuted = !timerMuted;
                        setTimerMuted(nextMuted);
                        syncTimerBackend({ action: nextMuted ? "mute" : "unmute" });
                      }}
                      className={`p-1 rounded border ${
                        timerMuted ? `${theme.badgeCls} ${theme.textMuted}` : `${theme.badgeCls} text-amber-400`
                      }`}
                      title={timerMuted ? "Unmute completion chime" : "Mute completion chime"}
                    >
                      {timerMuted ? <BellOff className="w-4 h-4" /> : <Bell className="w-4 h-4" />}
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div
                    className={`text-3xl 2xl:text-4xl font-black tracking-tight tabular-nums leading-none ${
                      timerDone
                        ? isLight
                          ? "text-amber-700 animate-pulse"
                          : "text-amber-300 animate-pulse"
                        : timerRunning
                        ? theme.posText
                        : theme.textPrimary
                    }`}
                  >
                    {formatTimerMs(remainingMs)}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const parsed = Number(customMinInput);
                        if (Number.isFinite(parsed)) applyMinutes(parsed, true);
                      }}
                      className="inline-flex items-center gap-1"
                      title="Edit minutes (0–999) and press Enter to start"
                    >
                      <input
                        type="number"
                        min={0}
                        max={999}
                        value={customMinInput}
                        onChange={(e) => handleTimerMinutesInputChange(e.target.value)}
                        onBlur={() => {
                          if (customMinInput === "") {
                            setCustomMinInput(String(Math.round(timerDurationSec / 60)));
                          }
                        }}
                        className={`w-16 px-1.5 py-1 rounded-lg border text-base font-bold text-center tabular-nums focus:outline-none select-text ${theme.inputBg}`}
                      />
                      <span className={`text-sm font-bold ${theme.textMuted}`}>m</span>
                    </form>

                    <button
                      type="button"
                      onClick={toggleTimerRun}
                      className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-sm font-bold shadow transition ${
                        timerRunning
                          ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
                          : "bg-emerald-500 hover:bg-emerald-400 text-slate-950"
                      }`}
                    >
                      {timerRunning ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                      {timerRunning ? "Pause" : "Start"}
                    </button>
                    <button
                      type="button"
                      onClick={resetTimer}
                      title="Reset timer"
                      className={`p-1.5 rounded-lg border ${theme.badgeCls}`}
                    >
                      <RotateCcw className="w-4 h-4" />
                    </button>
                  </div>
                </div>

                <div className={`h-2 rounded-full overflow-hidden ${isLight ? "bg-slate-200" : "bg-slate-950"}`}>
                  <div
                    className={`h-full transition-all ${
                      timerDone ? "bg-amber-400" : timerRunning ? "bg-emerald-400" : "bg-cyan-400"
                    }`}
                    style={{ width: `${timerPct}%` }}
                  />
                </div>
              </div>

              {/* BOTTOM: CURRENT-LOCATION WEATHER (NO CITY PICKER; +25% OUTSIDE TEMP) */}
              <div className={`pt-2 border-t ${theme.dividerCls} space-y-2`}>
                <div className="flex items-center justify-between gap-2">
                  <div className={`inline-flex items-center gap-1.5 text-lg font-bold uppercase tracking-wider min-w-0 ${theme.accentText}`}>
                    <MapPin className="w-5 h-5 shrink-0" />
                    <span className="truncate">{weather?.location_label || "Current Location"}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => void loadCurrentLocationWeather(true)}
                    title="Refresh local weather"
                    className={`p-1 rounded border text-xs ${theme.badgeCls}`}
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${weatherLoading ? "animate-spin" : ""}`} />
                  </button>
                </div>

                {weatherLoading && !weather ? (
                  <div className={`py-4 text-center text-lg ${theme.textMuted}`}>Detecting location &amp; weather...</div>
                ) : weatherError && !weather ? (
                  <div className="py-3 text-center space-y-1.5 text-base text-rose-400">
                    <div>{weatherError}</div>
                    <button
                      type="button"
                      onClick={() => void loadCurrentLocationWeather(true)}
                      className={`px-3 py-1 rounded border text-sm ${theme.badgeCls}`}
                    >
                      Retry
                    </button>
                  </div>
                ) : weather ? (
                  <>
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-3">
                        <WeatherIcon code={weather.weather_code} isDay={weather.is_day} className="w-14 h-14 shrink-0" />
                        <div>
                          <div className={`text-4xl 2xl:text-5xl font-black tabular-nums leading-none ${theme.textPrimary}`}>
                            {Math.round(weather.temp_f)}°F
                          </div>
                          <div className={`text-xl font-semibold mt-1 ${theme.accentText}`}>{weather.condition}</div>
                        </div>
                      </div>

                      <div className={`text-right text-lg space-y-1 tabular-nums ${theme.textMuted}`}>
                        {typeof weather.feels_like_f === "number" && (
                          <div>
                            Feels <span className={`font-semibold ${theme.textSecondary}`}>{Math.round(weather.feels_like_f)}°</span>
                          </div>
                        )}
                        {typeof weather.humidity_pct === "number" && (
                          <div className="inline-flex items-center justify-end gap-1 w-full">
                            <Droplets className="w-4 h-4 text-sky-400" />
                            <span className={`font-semibold ${theme.textSecondary}`}>{weather.humidity_pct}%</span>
                          </div>
                        )}
                        {typeof weather.wind_mph === "number" && (
                          <div className="inline-flex items-center justify-end gap-1 w-full">
                            <Wind className="w-4 h-4" />
                            <span className={`font-semibold ${theme.textSecondary}`}>{Math.round(weather.wind_mph)} mph</span>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-4 gap-1.5 pt-1">
                      {(weather.daily || []).slice(0, 4).map((d, idx) => {
                        const lbl =
                          idx === 0
                            ? "Today"
                            : new Date(`${d.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "short" });
                        return (
                          <div
                            key={d.date}
                            className={`rounded-lg ${theme.subCardBg} border ${theme.borderCls} p-1.5 text-center space-y-0.5`}
                            title={`${d.condition}${typeof d.precip_prob === "number" ? ` · ${d.precip_prob}% precip` : ""}`}
                          >
                            <div className={`text-sm font-bold uppercase ${theme.textMuted}`}>{lbl}</div>
                            <WeatherIcon code={d.weather_code} className="w-7 h-7 mx-auto" />
                            <div className={`text-lg font-bold tabular-nums ${theme.textPrimary}`}>
                              {typeof d.temp_max_f === "number" ? `${Math.round(d.temp_max_f)}°` : "--"}
                              <span className={`${theme.textMuted} font-normal`}>
                                /{typeof d.temp_min_f === "number" ? `${Math.round(d.temp_min_f)}°` : "--"}
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </>
                ) : null}
              </div>
            </section>

            {/* CENTER PANEL (FULL MIDDLE col-span-6): METIS MENTOR & GAMING STAGE */}
            <section
              className={`lg:col-span-6 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-4 flex flex-col min-h-0 overflow-hidden`}
            >
              <MetisWorkspacePanel
                controller={metisController}
                variant="stage"
                theme={theme}
                onNavigateMain={handleNavigateMainFromCompanion}
              />
            </section>

            {/* RIGHT PANEL (col-span-3): AI STACK + DESK PAD (+25% TEXT AREA) */}
            <section
              className={`lg:col-span-3 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-4 flex flex-col gap-3 min-h-0`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className={`inline-flex items-center gap-2 text-base font-bold uppercase tracking-wider ${theme.posText}`}>
                  <Cpu className="w-5 h-5" /> AI Stack &amp; Desk Pad
                </div>
                <button
                  type="button"
                  onClick={() => void loadAiStatus(true)}
                  className={`text-sm ${theme.textMuted} hover:opacity-100 inline-flex items-center gap-1`}
                  title="Re-check local & cloud models"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Check
                </button>
              </div>

              <div className="grid grid-cols-2 gap-2 text-sm">
                <div className={`rounded-lg ${theme.subCardBg} border ${theme.borderCls} px-3 py-2 min-w-0`}>
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                        localProbe?.reachable
                          ? "bg-emerald-400 shadow-[0_0_6px_rgba(52,211,153,0.8)]"
                          : sysSettings?.local_llm_enabled
                          ? "bg-rose-400"
                          : "bg-slate-500"
                      }`}
                    />
                    <span className={`text-xs uppercase font-bold ${theme.textMuted}`}>Local LLM</span>
                  </div>
                  <div className={`truncate text-base font-semibold mt-0.5 ${theme.textPrimary}`}>
                    {localProbe?.reachable
                      ? (localProbe.loaded_model || localProbe.selected_model || "Online").replace(/^[^/]+\//, "")
                      : sysSettings?.local_llm_enabled
                      ? "Offline"
                      : "Disabled"}
                  </div>
                </div>

                <div className={`rounded-lg ${theme.subCardBg} border ${theme.borderCls} px-3 py-2 min-w-0`}>
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                        sysSettings?.gemini_api_key_configured ? "bg-cyan-400" : "bg-slate-500"
                      }`}
                    />
                    <Sparkles className={`w-3.5 h-3.5 shrink-0 ${theme.accentText}`} />
                    <span className={`text-xs uppercase font-bold ${theme.textMuted}`}>Cloud</span>
                  </div>
                  <div className={`truncate text-base font-semibold mt-0.5 ${theme.textPrimary}`}>
                    {sysSettings?.gemini_api_key_configured
                      ? sysSettings.gemini_model || "Gemini Configured"
                      : "No Key"}
                  </div>
                </div>
              </div>

              <div className="flex-1 min-h-0 flex flex-col gap-1.5">
                <div className="flex items-center justify-between text-base">
                  <span className={`inline-flex items-center gap-1.5 font-semibold ${theme.textMuted}`}>
                    <StickyNote className="w-4 h-4 text-amber-400" /> Scratchpad (auto-saved)
                  </span>
                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard?.writeText(scratchpad);
                        setCopiedNote(true);
                        window.setTimeout(() => setCopiedNote(false), 1500);
                      }}
                      className={`${theme.accentText} hover:underline inline-flex items-center gap-1`}
                    >
                      {copiedNote ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                      {copiedNote ? "Copied" : "Copy"}
                    </button>
                    {scratchpad && (
                      <button
                        type="button"
                        onClick={() => setScratchpad("")}
                        className={`${theme.textMuted} hover:text-rose-400 inline-flex items-center gap-1`}
                      >
                        <Trash2 className="w-4 h-4" /> Clear
                      </button>
                    )}
                  </div>
                </div>
                <textarea
                  value={scratchpad}
                  onChange={(e) => setScratchpad(e.target.value)}
                  placeholder="Quick phone numbers, watch tickers, quest coordinates, meeting notes..."
                  className={`flex-1 min-h-[78px] w-full resize-none rounded-xl border p-3 text-xl focus:outline-none select-text ${theme.inputBg}`}
                />
              </div>
            </section>
          </div>
        )}
      </div>

      {/* 4. BOTTOM STREAMING SPORTS SCOREBOARD TICKER (+25%) */}
      {showSportsTicker && (
        <div className={`h-14 shrink-0 ${theme.tickerBg} border-t ${theme.borderCls} flex items-center overflow-hidden`}>
          <button
            type="button"
            onClick={() => setShowSportsTicker(false)}
            title="Click to hide My Teams ticker"
            className={`shrink-0 h-full px-4 ${theme.tickerLeadBg} border-r ${theme.borderCls} flex items-center gap-2 text-base font-bold uppercase tracking-wider cursor-pointer hover:brightness-125 transition ${
              isLight ? "text-amber-700" : "text-amber-300"
            }`}
          >
            <Trophy className="w-6 h-6 text-amber-400" />
            My Teams
            {hasLiveSports && (
              <span
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-xs font-bold"
                title="Live game active — polling every 30s"
              >
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                LIVE
              </span>
            )}
          </button>

          <div className="flex-1 min-w-0 overflow-hidden ticker-container">
            {sportsEvents.length === 0 ? (
              <div className={`px-4 text-lg ${theme.textMuted}`}>
                No live, upcoming, or recent games for your favorite teams
              </div>
            ) : (
              <div
                className={
                  sportsEvents.length >= 3
                    ? "animate-ticker items-center gap-7 px-4"
                    : "flex items-center gap-7 px-4"
                }
                style={{ "--ticker-duration": `${sportsDurationSec}s` } as React.CSSProperties}
              >
                {sportsTickerLoop.map((ev, i) => {
                  const isLive = ev.state === "live";
                  const away = ev.away;
                  const home = ev.home;
                  return (
                    <div
                      key={`${ev.id}-${i}`}
                      className="inline-flex items-center gap-2.5 text-xl whitespace-nowrap tabular-nums"
                    >
                      {isLive && <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse" />}
                      {ev.is_favorite && <Star className="w-5 h-5 text-amber-400 fill-amber-400" />}
                      <span className={`text-sm font-bold uppercase px-1.5 py-0.5 rounded ${theme.tagCls}`}>
                        {ev.league.toUpperCase()}
                      </span>
                      {away && home ? (
                        <span className={`font-semibold ${theme.textSecondary}`}>
                          <span className={away.winner ? theme.posText : ""}>{away.abbr}</span>{" "}
                          {away.score ? <span className={`font-bold ${theme.textPrimary}`}>{away.score}</span> : null}
                          <span className={`${theme.textMuted} mx-1.5`}>–</span>
                          <span className={home.winner ? theme.posText : ""}>{home.abbr}</span>{" "}
                          {home.score ? <span className={`font-bold ${theme.textPrimary}`}>{home.score}</span> : null}
                        </span>
                      ) : (
                        <span className={`font-semibold ${theme.textSecondary}`}>{ev.short_name || ev.name}</span>
                      )}
                      <span
                        className={`text-base font-medium ${
                          isLive
                            ? theme.posText
                            : ev.state === "final"
                            ? theme.textMuted
                            : theme.accentText
                        }`}
                      >
                        {ev.status_detail}
                      </span>
                      <span className={`${theme.textMuted} opacity-35 ml-1`}>|</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
