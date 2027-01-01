import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Cloud,
  Compass,
  Cpu,
  HelpCircle,
  Landmark,
  Layers,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { api } from "../api";
import { AiCreditTab } from "../components/AiCreditTab";
import { AiDiffusionTab } from "../components/AiDiffusionTab";
import { CmeFedWatchCard } from "../components/CmeFedWatchCard";
import { EcbFxRatesCard } from "../components/EcbFxRatesCard";
import { InfoTooltip } from "../components/InfoTooltip";
import type {
  AiCreditResponse,
  AiDiffusionResponse,
  MacroAiForecastResponse,
  MacroHorizonResponse,
  MacroIndicatorItem,
  MacroPredictionMarketItem,
} from "../types";

type MacroTab = "brief" | "cycle_odds" | "pillars" | "diffusion" | "ai_credit" | "playbook";

function readInitialMacroTab(): MacroTab {
  if (typeof window === "undefined") return "brief";
  const h = window.location.hash || "";
  const m = h.match(/[?&]tab=([a-z_]+)/i);
  const raw = (m?.[1] || "").toLowerCase();
  if (raw === "diffusion" || raw === "ai_credit" || raw === "cycle_odds" || raw === "pillars" || raw === "playbook" || raw === "brief") {
    return raw;
  }
  return "brief";
}

function pmCategoryCls(cat: string): string {
  const c = cat.toLowerCase();
  if (c.includes("recession")) return "bg-rose-500/15 border-rose-500/35 text-rose-300";
  if (c.includes("jobs") || c.includes("u-3") || c.includes("unemploy")) {
    return "bg-indigo-500/15 border-indigo-500/35 text-indigo-300";
  }
  if (c.includes("fomc") || c.includes("cut") || c.includes("rate") || c.includes("fed")) {
    return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
  }
  if (c.includes("inflation") || c.includes("cpi")) {
    return "bg-amber-500/15 border-amber-500/35 text-amber-300";
  }
  if (c.includes("gdp")) return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

function pmBarColor(cat: string): string {
  const c = cat.toLowerCase();
  if (c.includes("recession")) return "bg-rose-400";
  if (c.includes("jobs") || c.includes("u-3") || c.includes("unemploy")) return "bg-indigo-400";
  if (c.includes("inflation") || c.includes("cpi")) return "bg-amber-400";
  if (c.includes("gdp")) return "bg-emerald-400";
  return "bg-cyan-400";
}

function fmtUsdCompact(v?: number | null): string | null {
  if (v == null || v <= 0) return null;
  if (v >= 1_000_000) return `$${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `$${(v / 1_000).toFixed(0)}k`;
  return `$${Math.round(v)}`;
}

function fmtCloseShort(iso?: string | null): string | null {
  if (!iso) return null;
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return null;
    const mon = d.toLocaleString("en-US", { month: "short" });
    const yr = String(d.getFullYear()).slice(-2);
    return `${mon} '${yr}`;
  } catch {
    return null;
  }
}

const PredictionMarketsGrid: React.FC<{
  markets: MacroPredictionMarketItem[];
}> = ({ markets }) => {
  const [sourceFilter, setSourceFilter] = useState<"all" | "Kalshi" | "Polymarket">("all");

  const counts = useMemo(() => {
    let kalshi = 0;
    let polymarket = 0;
    for (const m of markets ?? []) {
      const s = (m.source || "").toLowerCase();
      if (s === "kalshi") kalshi += 1;
      else if (s === "polymarket") polymarket += 1;
    }
    return { all: (markets ?? []).length, kalshi, polymarket };
  }, [markets]);

  const filtered = useMemo(() => {
    if (sourceFilter === "all") return markets ?? [];
    return (markets ?? []).filter((m) => (m.source || "").toLowerCase() === sourceFilter.toLowerCase());
  }, [markets, sourceFilter]);

  if (!markets || markets.length === 0) {
    return <div className="text-xs text-slate-500">No active macro prediction contracts returned.</div>;
  }
  return (
    <div className="space-y-2">
      {counts.kalshi > 0 && counts.polymarket > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pb-0.5">
          {(
            [
              ["all", `All (${counts.all})`],
              ["Kalshi", `Kalshi (${counts.kalshi})`],
              ["Polymarket", `Polymarket (${counts.polymarket})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setSourceFilter(key)}
              className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold transition ${
                sourceFilter === key
                  ? key === "Kalshi"
                    ? "bg-teal-500/20 border-teal-500/50 text-teal-200"
                    : key === "Polymarket"
                    ? "bg-violet-500/20 border-violet-500/50 text-violet-200"
                    : "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                  : "bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {filtered.map((pm, idx) => {
        const prob = Math.max(0, Math.min(100, pm.probability_pct ?? 0));
        const volStr = fmtUsdCompact(pm.volume_usd);
        const oiStr = fmtUsdCompact(pm.open_interest_usd);
        const closeStr = fmtCloseShort(pm.close_time);
        const isKalshi = (pm.source || "").toLowerCase() === "kalshi";
        const showSubtitle =
          Boolean(pm.subtitle) &&
          !(pm.title || "").toLowerCase().includes((pm.subtitle || "").toLowerCase());
        return (
          <div
            key={`${pm.source}-${pm.ticker || idx}`}
            className="rounded-lg bg-slate-950/75 border border-slate-800 px-3 py-2 space-y-1.5"
          >
            <div className="flex items-start justify-between gap-2 text-xs">
              <div className="min-w-0 space-y-0.5">
                <span className="text-slate-200 font-medium leading-snug line-clamp-2" title={pm.title}>
                  {pm.title}
                </span>
                {showSubtitle && (
                  <span className="inline-block px-1.5 py-0.2 rounded bg-slate-900/90 border border-slate-800 text-[9.5px] font-semibold text-cyan-200/90">
                    {pm.subtitle}
                  </span>
                )}
              </div>
              <span className="font-extrabold text-cyan-300 tabular-nums shrink-0">
                {pm.probability_pct != null ? `${pm.probability_pct.toFixed(1)}%` : "—"}
              </span>
            </div>
            <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
              <div
                className={`h-full rounded-full ${pmBarColor(pm.category)} transition-all`}
                style={{ width: `${prob}%` }}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px] text-slate-400">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className={`px-1.5 py-0.5 rounded border font-semibold ${
                    isKalshi
                      ? "bg-teal-500/10 border-teal-500/35 text-teal-300"
                      : "bg-violet-500/10 border-violet-500/35 text-violet-300"
                  }`}
                >
                  {pm.source}
                </span>
                <span className={`px-1.5 py-0.5 rounded border font-semibold ${pmCategoryCls(pm.category)}`}>
                  {pm.category}
                </span>
                {closeStr && <span className="text-slate-500 tabular-nums">{closeStr}</span>}
              </div>
              <div className="flex items-center gap-2 tabular-nums text-slate-500">
                {oiStr && <span>OI {oiStr}</span>}
                {volStr && <span>Vol {volStr}</span>}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

function toneBadgeCls(tone: string): string {
  if (tone === "bullish") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (tone === "bearish") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  return "bg-amber-500/15 border-amber-500/40 text-amber-300";
}

function toneTextCls(tone: string): string {
  if (tone === "bullish") return "text-emerald-300";
  if (tone === "bearish") return "text-rose-300";
  return "text-amber-300";
}

function quadrantColor(quadrant: string): { badge: string; dot: string; glow: string } {
  switch (quadrant) {
    case "Goldilocks":
      return {
        badge: "bg-emerald-500/15 border-emerald-500/45 text-emerald-300",
        dot: "#34d399",
        glow: "rgba(52, 211, 153, 0.28)",
      };
    case "Reflation":
      return {
        badge: "bg-cyan-500/15 border-cyan-500/45 text-cyan-300",
        dot: "#22d3ee",
        glow: "rgba(34, 211, 238, 0.28)",
      };
    case "Stagflation":
      return {
        badge: "bg-rose-500/15 border-rose-500/45 text-rose-300",
        dot: "#fb7185",
        glow: "rgba(251, 113, 133, 0.28)",
      };
    default:
      return {
        badge: "bg-amber-500/15 border-amber-500/45 text-amber-300",
        dot: "#fbbf24",
        glow: "rgba(251, 191, 36, 0.28)",
      };
  }
}

function fmtShortTime(iso?: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  } catch {
    return "";
  }
}

function SparklineMini({ values, tone }: { values?: number[]; tone: string }) {
  if (!values || values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1e-6;
  const w = 96;
  const h = 24;
  const pad = 2;
  const pts = values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * w;
      const y = h - pad - ((v - min) / span) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const stroke = tone === "bullish" ? "#34d399" : tone === "bearish" ? "#fb7185" : "#fbbf24";
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-24 h-6 shrink-0 overflow-visible">
      <polyline fill="none" stroke={stroke} strokeWidth="1.6" points={pts} />
    </svg>
  );
}

const CycleClockSvg: React.FC<{ data: MacroHorizonResponse }> = ({ data }) => {
  // SVG space: 0..320 wide, 0..230 tall. Origin center at (160, 115)
  const cx = 160;
  const cy = 115;
  const scaleX = 1.25; // maps -100..+100 -> -125..+125
  const scaleY = 0.88; // maps -100..+100 -> -88..+88

  const curX = cx + Math.max(-100, Math.min(100, data.growth_axis)) * scaleX;
  const curY = cy - Math.max(-100, Math.min(100, data.inflation_axis)) * scaleY;
  const tgtG = Math.max(-100, Math.min(100, data.growth_axis + data.growth_momentum));
  const tgtI = Math.max(-100, Math.min(100, data.inflation_axis + data.inflation_momentum));
  const tgtX = cx + tgtG * scaleX;
  const tgtY = cy - tgtI * scaleY;
  const qc = quadrantColor(data.quadrant);

  return (
    <div className="relative isolate z-0 bg-slate-950/75 border border-slate-800 rounded-xl p-3">
      <svg viewBox="0 0 320 230" className="w-full h-56 select-none">
        <defs>
          <marker id="macroDriftArrow" markerWidth="6" markerHeight="6" refX="4" refY="3" orient="auto">
            <path d="M0,0 L6,3 L0,6 Z" fill="#22d3ee" />
          </marker>
        </defs>

        {/* Quadrant fills */}
        <rect
          x="16"
          y="16"
          width="144"
          height="99"
          fill={data.quadrant === "Stagflation" ? "rgba(244, 63, 94, 0.12)" : "rgba(15, 23, 42, 0.5)"}
        />
        <rect
          x="160"
          y="16"
          width="144"
          height="99"
          fill={data.quadrant === "Reflation" ? "rgba(34, 211, 238, 0.12)" : "rgba(15, 23, 42, 0.5)"}
        />
        <rect
          x="16"
          y="115"
          width="144"
          height="99"
          fill={
            data.quadrant === "Deflationary Slowdown" ? "rgba(251, 191, 36, 0.12)" : "rgba(15, 23, 42, 0.5)"
          }
        />
        <rect
          x="160"
          y="115"
          width="144"
          height="99"
          fill={data.quadrant === "Goldilocks" ? "rgba(16, 185, 129, 0.12)" : "rgba(15, 23, 42, 0.5)"}
        />

        {/* Grid & Axes */}
        <rect x="16" y="16" width="288" height="198" rx="6" fill="none" stroke="#1e293b" strokeWidth="1" />
        <line x1="16" y1="115" x2="304" y2="115" stroke="#334155" strokeDasharray="3 3" strokeWidth="1" />
        <line x1="160" y1="16" x2="160" y2="214" stroke="#334155" strokeDasharray="3 3" strokeWidth="1" />

        {/* Quadrant Titles */}
        <text x="24" y="32" fill="#fda4af" fontSize="9.5" fontWeight="700">
          STAGFLATION
        </text>
        <text x="24" y="43" fill="#64748b" fontSize="8">
          Growth ↓ · Inflation ↑
        </text>

        <text x="296" y="32" textAnchor="end" fill="#67e8f9" fontSize="9.5" fontWeight="700">
          REFLATION
        </text>
        <text x="296" y="43" textAnchor="end" fill="#64748b" fontSize="8">
          Growth ↑ · Inflation ↑
        </text>

        <text x="24" y="196" fill="#fcd34d" fontSize="9.5" fontWeight="700">
          SLOWDOWN
        </text>
        <text x="24" y="207" fill="#64748b" fontSize="8">
          Growth ↓ · Inflation ↓
        </text>

        <text x="296" y="196" textAnchor="end" fill="#6ee7b7" fontSize="9.5" fontWeight="700">
          GOLDILOCKS
        </text>
        <text x="296" y="207" textAnchor="end" fill="#64748b" fontSize="8">
          Growth ↑ · Inflation ↓
        </text>

        {/* Axis labels */}
        <text x="160" y="11" textAnchor="middle" fill="#94a3b8" fontSize="8" fontWeight="600">
          INFLATION / REAL RATE PRESSURE ↑
        </text>
        <text x="160" y="226" textAnchor="middle" fill="#94a3b8" fontSize="8" fontWeight="600">
          ← WEAK GROWTH · GROWTH MOMENTUM · STRONG GROWTH →
        </text>

        {/* Drift vector */}
        {(Math.abs(tgtX - curX) > 3 || Math.abs(tgtY - curY) > 3) && (
          <line
            x1={curX}
            y1={curY}
            x2={tgtX}
            y2={tgtY}
            stroke="#22d3ee"
            strokeWidth="2"
            strokeDasharray="3 2"
            markerEnd="url(#macroDriftArrow)"
          />
        )}

        {/* Current point */}
        <circle cx={curX} cy={curY} r="13" fill={qc.glow} />
        <circle cx={curX} cy={curY} r="5.5" fill={qc.dot} stroke="#0f172a" strokeWidth="1.5" />
      </svg>
    </div>
  );
};

const MACRO_PILLAR_HINTS: Record<
  string,
  { title: string; summary: string; ideal: string; why: string }
> = {
  liquidity: {
    title: "Liquidity Plumbing (20% wt)",
    summary:
      "Tracks net dollar reserves (Fed − TGA − RRP with valve levels), SOFR–EFFR repo spreads, bank credit, M2 money supply YoY, and the Broad US Dollar.",
    ideal: "Positive score: expanding reserves, tight repo (<3 bps), steady M2 (+3% to +7%), and a soft/stable USD.",
    why: "Reserve liquidity and global dollar conditions feed equity P/E multiples 1–3 weeks ahead of headline macro turns.",
  },
  credit: {
    title: "Credit & Lending (20% wt)",
    summary:
      "Monitors HY, CCC distress, and IG corporate bond spreads (plus CCC-vs-IG bifurcation alerts), Chicago Fed NFCI, and Fed SLOOS lending standards.",
    ideal: "Positive score: tight IG (<105 bps) & HY (<350 bps), calm CCC, negative NFCI, and easing bank standards.",
    why: "Bond investors reprice default and refinancing risk 2–8 weeks before stock indices react.",
  },
  growth_inflation: {
    title: "Growth & Inflation (15% wt)",
    summary:
      "Balances real growth (GDPNow, WEI, OECD CLI, 10Y–2Y/3M yield curve, Freight) against realized Core PCE YoY, 10Y real yields, 5Y5Y inflation, and WTI crude oil.",
    ideal: "Positive growth + un-inverted curve with Core PCE <=2.4% and WTI <$75 favors Goldilocks multiples.",
    why: "Explains the Fed's real reaction function — sticky Core PCE or oil shocks drive hawkish hikes even when 5Y5Y looks calm.",
  },
  labor_wages: {
    title: "Labor & Wages (15% wt)",
    summary:
      "Separates layoffs (Claims), rehiring friction (Continued Claims), recession onset (Sahm/U-3), the 6–9M Temp Help canary, JOLTS churn, and Goldilocks hourly wage growth.",
    ideal: "Low claims (<225k), fast rehiring (<1.75M cont.), rising Temp Help, and wages in the 2.5%–3.7% YoY sweet spot.",
    why: "Catches hiring freezes and cycle turns months before full-time payroll drops, and tells you whether tight jobs threaten a Fed wage-price spiral.",
  },
  positioning_odds: {
    title: "Positioning & Forward Odds (15% wt)",
    summary:
      "Blends CFTC E-mini (HF + Asset Mgrs), 10Y Treasury & VIX futures positioning with active (non-expired) Recession odds and live Kalshi Fed Rate Path contracts.",
    ideal: "Balanced HF/AM positioning, low recession odds (<25%), and no hawkish hike repricing.",
    why: "Accounts for basis-trade crowding (AM longs vs. HF shorts) and directly prices Fed hike/cut gravity.",
  },
  cross_asset_internal: {
    title: "Cross-Asset & Alpha Internals (15% wt)",
    summary:
      "Combines SKEW/VVIX tail hedging, cyclical canaries (XHB/KRE/SMH), Street confirmers (RSP/SPY, HYG/LQD, Copper/Gold, XLY/XLP), and Street-calibrated Alpha internals (20% Form 4 & 60% 10-Q baselines).",
    ideal: "Positive score: RSP/SPY & HYG/LQD confirming, rising Copper/Gold, >50% above 50-DMA, and Form 4 buys >25%.",
    why: "Separates narrow rate-bite rotation from true systemic breakdowns without false boilerplate drag.",
  },
};

export const MacroHorizonPage: React.FC<{ onNavigateHash?: (hash: string) => void }> = ({
  onNavigateHash,
}) => {
  const [tab, setTab] = useState<MacroTab>(() => readInitialMacroTab());

  useEffect(() => {
    const onHash = () => {
      const h = (window.location.hash || "").toLowerCase();
      if (!h.startsWith("#/macro")) return;
      setTab(readInitialMacroTab());
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [data, setData] = useState<MacroHorizonResponse | null>(null);
  const [forecast, setForecast] = useState<MacroAiForecastResponse | null>(null);
  const [diffusion, setDiffusion] = useState<AiDiffusionResponse | null>(null);
  const [aiCredit, setAiCredit] = useState<AiCreditResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forecastLoading, setForecastLoading] = useState(false);
  const [localOnly, setLocalOnly] = useState(false);
  const [openEduKey, setOpenEduKey] = useState<string | null>(null);
  const [pillarsGuideOpen, setPillarsGuideOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forecastError, setForecastError] = useState<string | null>(null);

  const scrollToPillar = useCallback((key: string) => {
    const el = document.getElementById(`macro-pillar-${key}`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const loadInitial = useCallback(async (forceRefresh = false) => {
    if (forceRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const [mh, fc, diff, credit] = await Promise.all([
        api.getMacroHorizon(forceRefresh),
        api.getCachedMacroForecast().catch(() => null),
        api.getAiDiffusion(false).catch(() => null),
        api.getAiCredit(false).catch(() => null),
      ]);
      setData(mh);
      if (fc) setForecast(fc);
      if (diff) setDiffusion(diff);
      if (credit) setAiCredit(credit);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Macro Horizon");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadInitial(false);
  }, [loadInitial]);

  const handleGenerateForecast = async (forceRefresh = false) => {
    setForecastLoading(true);
    setForecastError(null);
    try {
      const res = await api.generateMacroForecast(forceRefresh, localOnly);
      setForecast(res);
    } catch (err) {
      setForecastError(err instanceof Error ? err.message : "AI Macro Forecast failed");
    } finally {
      setForecastLoading(false);
    }
  };

  const chartHistory = useMemo(() => {
    return (data?.history ?? []).map((h) => ({
      date: h.market_date_et.slice(5),
      score: h.composite_score,
      quadrant: h.quadrant,
    }));
  }, [data?.history]);

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <FolderTabShell
          ariaLabel="Macro Horizon sections"
          activeTab={tab}
          onTabChange={(id) => setTab(id as MacroTab)}
          tabs={[
            { id: "brief", label: "Brief & Forecast", icon: <Sparkles className="w-3.5 h-3.5" /> },
            { id: "cycle_odds", label: "Cycle & Odds", icon: <Compass className="w-3.5 h-3.5" /> },
            { id: "pillars", label: "Pillars", icon: <Layers className="w-3.5 h-3.5" /> },
            { id: "diffusion", label: "AI Diffusion", icon: <Cpu className="w-3.5 h-3.5" /> },
            { id: "playbook", label: "Playbook", icon: <BookOpen className="w-3.5 h-3.5" /> },
          ]}
        />
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-sm text-slate-400">
          <Loader2 className="w-5 h-5 animate-spin text-cyan-400 mx-auto mb-2" />
          Pulling live Central Bank, Treasury, CFTC, and Prediction Market telemetry...
        </div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="bg-[#0d1424] border border-rose-500/40 rounded-xl p-6 space-y-3">
        <div className="text-sm font-bold text-rose-300">Macro Horizon unavailable</div>
        <p className="text-xs text-slate-400">{error}</p>
        <button
          type="button"
          onClick={() => void loadInitial(true)}
          className="px-3 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-500/40 text-xs font-semibold text-cyan-200"
        >
          Retry Refresh
        </button>
      </div>
    );
  }

  if (!data) return null;

  const qc = quadrantColor(data.quadrant);
  const clamped = Math.max(-100, Math.min(100, data.composite_score));
  const halfPct = Math.abs(clamped) / 2;

  return (
    <div className="space-y-4">
      <FolderTabShell
        ariaLabel="Macro Horizon sections"
        activeTab={tab}
        onTabChange={(id) => setTab(id as MacroTab)}
        tabs={[
          {
            id: "brief",
            label: "Brief & Forecast",
            icon: <Sparkles className="w-3.5 h-3.5" />,
            badge:
              data.divergences.length > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-[10px] font-bold text-amber-300 tabular-nums">
                  {data.divergences.length} div
                </span>
              ) : undefined,
          },
          {
            id: "cycle_odds",
            label: "Cycle & Odds",
            icon: <Compass className="w-3.5 h-3.5" />,
            badge:
              data.prediction_markets.length > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                  {data.prediction_markets.length}
                </span>
              ) : undefined,
          },
          {
            id: "pillars",
            label: "Pillars",
            icon: <Layers className="w-3.5 h-3.5" />,
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {data.pillars.length}
              </span>
            ),
          },
          {
            id: "diffusion",
            label: "AI Diffusion",
            icon: <Cpu className="w-3.5 h-3.5" />,
            badge: diffusion ? (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {diffusion.composite_score.toFixed(0)}
              </span>
            ) : undefined,
          },
          {
            id: "ai_credit",
            label: "AI Credit",
            icon: <Landmark className="w-3.5 h-3.5" />,
            badge: aiCredit ? (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {aiCredit.composite_score.toFixed(0)}
              </span>
            ) : undefined,
          },
          { id: "playbook", label: "Playbook", icon: <BookOpen className="w-3.5 h-3.5" /> },
        ]}
        rightSlot={
          <div className="flex items-center gap-2 pb-1">
            {diffusion && (
              <button
                type="button"
                onClick={() => setTab("diffusion")}
                title="Open AI Diffusion Monitor"
                className={`hidden md:inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10.5px] font-bold hover:brightness-110 transition ${
                  diffusion.tone === "bullish"
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : diffusion.tone === "bearish"
                    ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                    : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                }`}
              >
                AI: {diffusion.regime} · {diffusion.composite_score.toFixed(1)}
              </button>
            )}
            <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${qc.badge}`}>
              {data.quadrant} · {clamped >= 0 ? `+${clamped}` : clamped}
            </span>
            <span className="hidden sm:inline text-[10.5px] text-slate-400 tabular-nums">
              {fmtShortTime(data.generated_at)}
            </span>
            <button
              type="button"
              onClick={() => void loadInitial(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold disabled:opacity-50 transition"
            >
              <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
              {refreshing ? "Refreshing..." : "Refresh"}
            </button>
          </div>
        }
      />

      {error && (
        <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-3 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      {tab === "diffusion" && <AiDiffusionTab onNavigateHash={onNavigateHash} />}
      {tab === "ai_credit" && <AiCreditTab onNavigateHash={onNavigateHash} />}

      {/* TAB 1: BRIEF & FORECAST (AI MACRO STRATEGIST ABOVE THE FOLD) */}
      {tab === "brief" && (
        <div className="space-y-4">
          {/* Divergences Strip */}
          {data.divergences.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {data.divergences.map((div) => (
                <div
                  key={div.id}
                  className={`rounded-xl border px-3.5 py-2.5 flex items-start gap-2.5 ${
                    div.severity === "alert"
                      ? "bg-rose-500/[0.08] border-rose-500/40"
                      : "bg-amber-500/[0.08] border-amber-500/40"
                  }`}
                >
                  <ShieldAlert
                    className={`w-4 h-4 shrink-0 mt-0.5 ${
                      div.severity === "alert" ? "text-rose-300" : "text-amber-300"
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <div
                        className={`text-xs font-bold ${
                          div.severity === "alert" ? "text-rose-200" : "text-amber-200"
                        }`}
                      >
                        <InfoTooltip
                          term="macro_divergence_warning"
                          title={
                            div.severity === "alert"
                              ? `${div.title} (Alert)`
                              : `${div.title} (Warning)`
                          }
                        >
                          <span>{div.title}</span>
                        </InfoTooltip>
                      </div>
                      {div.action_hash && (
                        <button
                          type="button"
                          onClick={() => {
                            if (onNavigateHash) onNavigateHash(div.action_hash!);
                            else window.location.hash = div.action_hash!;
                          }}
                          className="text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 whitespace-nowrap shrink-0"
                        >
                          {div.action_label || "Open Briefcase →"}
                        </button>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-300 leading-snug">{div.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Compact Regime & Action Strip */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <InfoTooltip term="macro_quadrant_hurdle" showIcon>
                  <span className="inline-flex items-center gap-2">
                    <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${qc.badge}`}>
                      {data.quadrant}
                    </span>
                    <span className={`text-lg font-extrabold tabular-nums leading-none ${toneTextCls(data.tone)}`}>
                      {clamped >= 0 ? `+${clamped}` : clamped}
                    </span>
                  </span>
                </InfoTooltip>
                <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${toneBadgeCls(data.tone)}`}>
                  {data.regime_label}
                </span>
                <span className="text-[11px] text-cyan-300 font-medium">{data.drift_label}</span>
              </div>

              <div className="flex items-center gap-3 text-[11px] shrink-0">
                <span className="text-slate-400 tabular-nums">{data.action_posture.equity_exposure_band}</span>
                <button
                  type="button"
                  onClick={() => setTab("cycle_odds")}
                  className="text-cyan-300 hover:text-cyan-200 font-semibold transition"
                >
                  Cycle &amp; Odds →
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              <div className="rounded-lg bg-emerald-500/[0.05] border border-emerald-500/25 px-3 py-2 flex items-start gap-2">
                <TrendingUp className="w-3.5 h-3.5 text-emerald-300 shrink-0 mt-0.5" />
                <div className="text-[11px] leading-snug text-slate-200">
                  <span className="font-bold uppercase tracking-wider text-emerald-300 mr-1.5 text-[10px]">
                    <InfoTooltip term="macro_entry_exit_rules">Entry:</InfoTooltip>
                  </span>
                  {data.action_posture.entry_rule}
                </div>
              </div>
              <div className="rounded-lg bg-amber-500/[0.05] border border-amber-500/25 px-3 py-2 flex items-start gap-2">
                <TrendingDown className="w-3.5 h-3.5 text-amber-300 shrink-0 mt-0.5" />
                <div className="text-[11px] leading-snug text-slate-200">
                  <span className="font-bold uppercase tracking-wider text-amber-300 mr-1.5 text-[10px]">
                    <InfoTooltip term="macro_entry_exit_rules">Exit:</InfoTooltip>
                  </span>
                  {data.action_posture.exit_rule}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 pt-1 border-t border-slate-800/80 text-[10.5px]">
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-300 mr-1">
                  Favored:
                </span>
                {data.action_posture.favored_sectors.map((sec) => (
                  <span
                    key={sec}
                    className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 font-semibold"
                  >
                    {sec}
                  </span>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-rose-300 mr-1">
                  Headwind:
                </span>
                {data.action_posture.headwind_sectors.map((sec) => (
                  <span
                    key={sec}
                    className="px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-200 font-semibold"
                  >
                    {sec}
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* On-Demand AI Macro Strategist 30-90D Forecast (Front & Center) */}
          <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
                <div>
                  <div className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                    <InfoTooltip
                      title="AI Macro Strategist (30–90D Synthesis)"
                      summary="On-demand narrative synthesis reading all 6 macro pillars, active divergences, Labor & Wages, AI Diffusion (plus White-Collar pulse), CFTC positioning, and live prediction-market odds."
                      why="Turns raw cross-asset telemetry into a single bull/base/bear playbook and concrete inflection triggers."
                      showIcon
                    >
                      <span>AI Macro Strategist · 30–90D Perspective &amp; Forecast</span>
                    </InfoTooltip>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    On-demand synthesis across all 6 macro pillars, AI Diffusion, CFTC crowding, and Kalshi/Polymarket probabilities
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setLocalOnly((v) => !v)}
                  disabled={forecastLoading}
                  className={`inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border text-[11px] font-medium transition ${
                    localOnly
                      ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                      : "bg-slate-900 border-slate-700/80 text-slate-300"
                  }`}
                >
                  {localOnly ? <Cpu className="w-3 h-3" /> : <Cloud className="w-3 h-3 text-cyan-400" />}
                  <span>{localOnly ? "Local" : "Cloud"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleGenerateForecast(Boolean(forecast))}
                  disabled={forecastLoading}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
                >
                  {forecastLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  {forecastLoading ? "Synthesizing..." : forecast ? "Refresh Forecast" : "Generate Forecast"}
                </button>
              </div>
            </div>

            {forecastError && (
              <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-3 py-2 text-xs text-rose-300">
                {forecastError}
              </div>
            )}

            {forecast ? (
              <div className="space-y-3 pt-1">
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-bold text-slate-100">{forecast.headline}</span>
                    <div className="flex items-center gap-1.5 text-[10px]">
                      <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 font-semibold">
                        Conviction: {forecast.regime_conviction}
                      </span>
                      <span className="text-slate-500">{fmtShortTime(forecast.generated_at)}</span>
                    </div>
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">{forecast.outlook_30_90d}</p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                  <div className="rounded-lg bg-emerald-500/[0.05] border border-emerald-500/25 p-3 space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-emerald-300">Bull Case</div>
                    <p className="text-xs text-slate-300 leading-snug">{forecast.bull_case}</p>
                  </div>
                  <div className="rounded-lg bg-cyan-500/[0.05] border border-cyan-500/25 p-3 space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-300">Base Case</div>
                    <p className="text-xs text-slate-300 leading-snug">{forecast.base_case}</p>
                  </div>
                  <div className="rounded-lg bg-rose-500/[0.05] border border-rose-500/25 p-3 space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-rose-300">Bear Case</div>
                    <p className="text-xs text-slate-300 leading-snug">{forecast.bear_case}</p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  <div className="rounded-lg bg-slate-950/60 border border-slate-800 p-3 space-y-1.5">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300">
                      Key Inflection Triggers to Watch
                    </div>
                    <ul className="list-disc pl-4 space-y-1 text-slate-300">
                      {forecast.key_triggers_to_watch.map((t, i) => (
                        <li key={i}>{t}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded-lg bg-slate-950/60 border border-slate-800 p-3 space-y-1.5">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-emerald-300">
                      Entry / Exit Execution Playbook
                    </div>
                    <p className="text-slate-300 leading-snug">{forecast.entry_exit_playbook}</p>
                    {forecast.favored_themes.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {forecast.favored_themes.map((th) => (
                          <span
                            key={th}
                            className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[10px] text-cyan-200 font-semibold"
                          >
                            {th}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-xs text-slate-500">
                Click <strong>Generate Forecast</strong> whenever you want an on-demand narrative synthesis and scenario breakdown logged for today.
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: CYCLE & ODDS */}
      {tab === "cycle_odds" && (
        <div className="space-y-4">
          {/* Cycle Clock + Macro Regime Trajectory */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-bold uppercase tracking-wider text-slate-100">
                    <InfoTooltip term="cycle_clock" showIcon>
                      4-Quadrant Cycle Clock
                    </InfoTooltip>
                  </div>
                  <div className="text-[11px] text-cyan-300 font-medium">{data.drift_label}</div>
                </div>
                <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${qc.badge}`}>
                  {data.quadrant}
                </span>
              </div>

              <CycleClockSvg data={data} />

              <div className="grid grid-cols-2 gap-2 text-[11px] tabular-nums">
                <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-2.5 py-1.5 flex items-center justify-between">
                  <span className="text-slate-400">
                    <InfoTooltip term="growth_axis" showIcon>
                      Growth Axis
                    </InfoTooltip>
                  </span>
                  <span className={data.growth_axis >= 0 ? "text-emerald-300 font-bold" : "text-amber-300 font-bold"}>
                    {data.growth_axis >= 0 ? `+${data.growth_axis}` : data.growth_axis}
                  </span>
                </div>
                <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-2.5 py-1.5 flex items-center justify-between">
                  <span className="text-slate-400">
                    <InfoTooltip term="inflation_axis" showIcon>
                      Inflation Axis
                    </InfoTooltip>
                  </span>
                  <span
                    className={data.inflation_axis >= 0 ? "text-rose-300 font-bold" : "text-emerald-300 font-bold"}
                  >
                    {data.inflation_axis >= 0 ? `+${data.inflation_axis}` : data.inflation_axis}
                  </span>
                </div>
              </div>
            </div>

            <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between gap-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-200">
                    <Activity className="w-4 h-4 text-cyan-400" />
                    Macro Regime Trajectory
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
                    {chartHistory.length} daily snapshot{chartHistory.length === 1 ? "" : "s"} logged in SQLite
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setTab("pillars")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-bold hover:brightness-110 transition ${toneBadgeCls(data.tone)}`}
                  title="Open Pillars tab for full Regime Score breakdown"
                >
                  <span>Regime {clamped >= 0 ? `+${clamped}` : clamped}</span>
                  <ArrowRight className="w-3 h-3" />
                </button>
              </div>
              {chartHistory.length >= 2 ? (
                <div className="relative isolate z-0 h-56 flex-1 min-h-[200px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartHistory} margin={{ top: 6, right: 12, bottom: 0, left: -12 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} />
                      <YAxis domain={[-100, 100]} tick={{ fill: "#64748b", fontSize: 10 }} />
                      <ReferenceLine y={0} stroke="#475569" strokeDasharray="3 3" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0f172a",
                          borderColor: "#334155",
                          borderRadius: "8px",
                          fontSize: "11px",
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="score"
                        stroke="#22d3ee"
                        fill="#22d3ee"
                        fillOpacity={0.18}
                        strokeWidth={2}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="flex-1 flex items-center text-xs text-slate-500">
                  Today&apos;s baseline ({data.market_date_et} · {data.quadrant} · {clamped >= 0 ? `+${clamped}` : clamped}) is logged in SQLite. Daily trend charts unlock automatically after 2+ market sessions.
                </div>
              )}
              <div className="text-[11px] text-slate-400 pt-2 border-t border-slate-800/70">
                Composite Regime Score, 6-pillar rollup, and Algo Entry/Exit rules now live at the top of the{" "}
                <button
                  type="button"
                  onClick={() => setTab("pillars")}
                  className="text-cyan-300 font-semibold hover:underline"
                >
                  Pillars tab
                </button>
                .
              </div>
            </div>
          </div>

          {/* CME Group FedWatch (FOMC Rate Probabilities via Firecrawl Alexandria) */}
          <CmeFedWatchCard initialData={data.fedwatch ?? null} />

          {/* ECB Reference FX Rates & Converter (Frankfurter, Free) */}
          <EcbFxRatesCard initialData={data.fx_ecb ?? null} />

          {/* Kalshi/Polymarket Forward Odds & CFTC Positioning Tables */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                <InfoTooltip term="macro_prediction_markets" showIcon>
                  Real-Money Prediction Markets (Kalshi &amp; Polymarket)
                </InfoTooltip>
              </div>
              <PredictionMarketsGrid markets={data.prediction_markets} />
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="text-xs font-bold uppercase tracking-wider text-indigo-300">
                <InfoTooltip term="macro_cftc_positioning" showIcon>
                  CFTC Institutional Futures Positioning (% of Open Interest)
                </InfoTooltip>
              </div>
              {data.cftc_positioning.length > 0 ? (
                <div className="space-y-2">
                  {data.cftc_positioning.map((c) => (
                    <div
                      key={c.key}
                      className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-200">{c.label}</span>
                        <span className="text-[10px] text-slate-500">{c.report_date}</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-3 text-[11px] tabular-nums">
                        <span className="text-slate-300">
                          Hedge Funds:{" "}
                          <strong className={c.lev_net_pct >= 0 ? "text-emerald-300" : "text-rose-300"}>
                            {c.lev_net_pct >= 0 ? `+${c.lev_net_pct.toFixed(1)}%` : `${c.lev_net_pct.toFixed(1)}%`}
                          </strong>{" "}
                          <span className="text-slate-500">
                            ({c.lev_chg_4w >= 0 ? `+${c.lev_chg_4w.toFixed(1)}` : c.lev_chg_4w.toFixed(1)} 4W)
                          </span>
                        </span>
                        <span className="text-slate-300">
                          Asset Mgrs:{" "}
                          <strong className="text-cyan-300">
                            {c.am_net_pct >= 0 ? `+${c.am_net_pct.toFixed(1)}%` : `${c.am_net_pct.toFixed(1)}%`}
                          </strong>
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-slate-500">CFTC positioning unavailable in current refresh.</div>
              )}

              {Object.keys(data.oecd_cli || {}).length > 0 && (
                <div className="pt-2 border-t border-slate-800 flex flex-wrap gap-2 text-[11px]">
                  {Object.entries(data.oecd_cli).map(([area, cli]) => (
                    <span
                      key={area}
                      className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-slate-300 tabular-nums"
                    >
                      OECD {area}: <strong>{cli.value.toFixed(2)}</strong>{" "}
                      <span className={cli.delta_3m >= 0 ? "text-emerald-300" : "text-rose-300"}>
                        ({cli.delta_3m >= 0 ? "+" : ""}
                        {cli.delta_3m.toFixed(2)})
                      </span>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: PILLARS */}
      {tab === "pillars" && (() => {
        const sortedPillars = [...data.pillars].sort((a, b) => b.score * b.weight - a.score * a.weight);
        const topSupporters = sortedPillars.filter((p) => p.score > 0).slice(0, 2);
        const topDraggers = [...sortedPillars].reverse().filter((p) => p.score < 0).slice(0, 2);
        const driverParts: string[] = [];
        if (topSupporters.length > 0) {
          driverParts.push(
            `Lifted by ${topSupporters
              .map((p) => `${p.name} (${p.score >= 0 ? `+${p.score}` : p.score})`)
              .join(" and ")}`
          );
        }
        if (topDraggers.length > 0) {
          driverParts.push(
            `dragged by ${topDraggers
              .map((p) => `${p.name} (${p.score})`)
              .join(" and ")}`
          );
        }
        const driverSummary =
          driverParts.length > 0
            ? `${driverParts.join("; ")}.`
            : "All six macro pillars are hovering near neutral.";

        return (
          <div className="space-y-4">
            {/* Top-Down 1-3M Macro Regime Score Hero */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3.5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-black uppercase tracking-wider text-slate-100">
                      <InfoTooltip term="macro_regime" showIcon>
                        1–3M Macro Regime Score
                      </InfoTooltip>
                    </span>
                    <span className={`px-2.5 py-0.5 rounded-full border text-xs font-bold ${toneBadgeCls(data.tone)}`}>
                      {data.regime_label}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed max-w-3xl">
                    {data.action_posture.education_summary}
                  </p>
                  <p className="text-[11px] text-slate-400 leading-snug max-w-3xl">
                    <span className="font-semibold text-slate-200">What&apos;s driving this:</span>{" "}
                    {driverSummary}
                  </p>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <div className="text-right">
                    <div className={`text-3xl font-extrabold tabular-nums leading-none ${toneTextCls(data.tone)}`}>
                      {clamped >= 0 ? `+${clamped}` : clamped}
                    </div>
                    <div className="text-[11px] text-slate-400 mt-1 whitespace-nowrap">
                      {data.action_posture.equity_exposure_band}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setPillarsGuideOpen((v) => !v)}
                    className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                      pillarsGuideOpen
                        ? "border-amber-400/50 bg-amber-500/15 text-amber-200"
                        : "border-slate-700/80 bg-slate-900/70 text-slate-300 hover:text-amber-200 hover:border-amber-400/40"
                    }`}
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    How to Read
                    {pillarsGuideOpen ? (
                      <ChevronUp className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronDown className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
              </div>

              {/* Bipolar Bar */}
              <div className="relative h-2 rounded-full bg-slate-950 border border-slate-800 overflow-hidden">
                <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-600 z-10" />
                {clamped >= 0 ? (
                  <div className="absolute top-0 bottom-0 left-1/2 bg-emerald-400" style={{ width: `${halfPct}%` }} />
                ) : (
                  <div className="absolute top-0 bottom-0 right-1/2 bg-rose-400" style={{ width: `${halfPct}%` }} />
                )}
              </div>

              {pillarsGuideOpen && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 pt-1 border-t border-slate-800/70">
                  <div className="rounded-lg border border-cyan-500/30 bg-cyan-950/20 p-3 space-y-1">
                    <div className="text-xs font-bold text-cyan-300">Bipolar Score (−100 to +100)</div>
                    <p className="text-[11px] text-slate-300 leading-snug">
                      Above <strong className="text-emerald-300">+20</strong> = supportive tailwind; between{" "}
                      <strong className="text-amber-300">−20 and +20</strong> = mixed/transitional; below{" "}
                      <strong className="text-rose-300">−20</strong> = defensive headwind.
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-700/80 bg-slate-950/60 p-3 space-y-1">
                    <div className="text-xs font-bold text-slate-200">Weighted Contribution</div>
                    <p className="text-[11px] text-slate-300 leading-snug">
                      Each pillar contributes <span className="font-mono">score × weight</span> to the composite (Liquidity 20%, Credit 20%, Growth &amp; Inflation 15%, Labor &amp; Wages 15%, Positioning 15%, Cross-Asset 15%).
                    </p>
                  </div>
                  <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 p-3 space-y-1">
                    <div className="text-xs font-bold text-amber-300">Fastest Action Rule</div>
                    <p className="text-[11px] text-slate-300 leading-snug">
                      Click any pillar card below to jump straight to its live indicators. Hover any title for what bullish vs. bearish readings mean.
                    </p>
                  </div>
                </div>
              )}

              {/* Clickable 6-Pillar Rollup Strip */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {data.pillars.map((p) => {
                  const contrib = p.score * p.weight;
                  const hint = MACRO_PILLAR_HINTS[p.key];
                  return (
                    <button
                      key={p.key}
                      type="button"
                      onClick={() => scrollToPillar(p.key)}
                      className="text-left rounded-lg bg-slate-950/75 hover:bg-slate-900 border border-slate-800 hover:border-cyan-500/40 p-2.5 transition flex flex-col justify-between gap-1.5"
                    >
                      <div className="text-[11px] font-semibold text-slate-200 leading-tight line-clamp-2 min-h-[2.1em]">
                        {hint ? (
                          <InfoTooltip
                            title={hint.title}
                            summary={hint.summary}
                            ideal={hint.ideal}
                            why={hint.why}
                          >
                            <span className="border-b border-dotted border-slate-600/70">{p.name}</span>
                          </InfoTooltip>
                        ) : (
                          p.name
                        )}
                      </div>
                      <div className="flex items-baseline justify-between gap-1">
                        <span className={`text-base font-extrabold tabular-nums ${toneTextCls(p.tone)}`}>
                          {p.score >= 0 ? `+${p.score}` : p.score}
                        </span>
                        <span className="text-[10.5px] font-mono text-slate-400 tabular-nums">
                          {Math.round(p.weight * 100)}% wt
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-1 text-[10.5px]">
                        <span className="text-slate-300 truncate">{p.status}</span>
                        <span
                          className={`font-mono font-semibold tabular-nums shrink-0 ${
                            contrib > 0
                              ? "text-emerald-300"
                              : contrib < 0
                              ? "text-rose-300"
                              : "text-slate-400"
                          }`}
                        >
                          {contrib >= 0 ? `+${contrib.toFixed(1)}` : contrib.toFixed(1)}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Deterministic Entry & Exit Playbook */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                <div className="rounded-lg bg-emerald-500/[0.05] border border-emerald-500/25 p-3 space-y-1">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1">
                    <TrendingUp className="w-3.5 h-3.5" />
                    Algo Entry Rule
                  </div>
                  <p className="text-xs text-slate-200 leading-snug">{data.action_posture.entry_rule}</p>
                </div>
                <div className="rounded-lg bg-amber-500/[0.05] border border-amber-500/25 p-3 space-y-1">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1">
                    <TrendingDown className="w-3.5 h-3.5" />
                    Algo Exit &amp; Stop Rule
                  </div>
                  <p className="text-xs text-slate-200 leading-snug">{data.action_posture.exit_rule}</p>
                </div>
              </div>
            </div>

            {/* Individual Pillar Breakdowns */}
            {data.pillars.map((pillar) => {
              const pClamped = Math.max(-100, Math.min(100, pillar.score));
              const pHalfPct = Math.abs(pClamped) / 2;
              const pContrib = pillar.score * pillar.weight;
              const pHint = MACRO_PILLAR_HINTS[pillar.key];
              const bullCount = pillar.indicators.filter((i) => i.tone === "bullish").length;
              const bearCount = pillar.indicators.filter((i) => i.tone === "bearish").length;
              const neutCount = pillar.indicators.length - bullCount - bearCount;

              return (
                <section
                  id={`macro-pillar-${pillar.key}`}
                  key={pillar.key}
                  className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 scroll-mt-4"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2.5">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {pHint ? (
                          <InfoTooltip
                            title={pHint.title}
                            summary={pHint.summary}
                            ideal={pHint.ideal}
                            why={pHint.why}
                            showIcon
                          >
                            <h2 className="text-sm font-bold text-slate-100">{pillar.name}</h2>
                          </InfoTooltip>
                        ) : (
                          <h2 className="text-sm font-bold text-slate-100">{pillar.name}</h2>
                        )}
                        <span className="text-[11px] font-mono text-slate-400">
                          {Math.round(pillar.weight * 100)}% wt
                        </span>
                        <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${toneBadgeCls(pillar.tone)}`}>
                          {pillar.status}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-full border border-slate-800 bg-slate-950/80 text-[10.5px] font-mono font-semibold tabular-nums ${
                            pContrib > 0
                              ? "text-emerald-300"
                              : pContrib < 0
                              ? "text-rose-300"
                              : "text-slate-300"
                          }`}
                        >
                          {pContrib >= 0 ? `+${pContrib.toFixed(1)}` : pContrib.toFixed(1)} pts to regime
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 leading-snug">{pillar.summary}</p>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <div className="flex items-center gap-1 text-[10.5px] font-semibold tabular-nums">
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/25 text-emerald-300">
                          {bullCount} Bull
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/25 text-amber-300">
                          {neutCount} Neut
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-rose-500/10 border border-rose-500/25 text-rose-300">
                          {bearCount} Bear
                        </span>
                      </div>
                      <div className={`text-xl font-extrabold tabular-nums ${toneTextCls(pillar.tone)}`}>
                        {pillar.score >= 0 ? `+${pillar.score}` : pillar.score}
                      </div>
                    </div>
                  </div>

                  {/* Mini Bipolar Pillar Bar */}
                  <div className="relative h-1.5 rounded-full bg-slate-950 border border-slate-800 overflow-hidden">
                    <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-600 z-10" />
                    {pClamped >= 0 ? (
                      <div
                        className="absolute top-0 bottom-0 left-1/2 bg-emerald-400/90"
                        style={{ width: `${pHalfPct}%` }}
                      />
                    ) : (
                      <div
                        className="absolute top-0 bottom-0 right-1/2 bg-rose-400/90"
                        style={{ width: `${pHalfPct}%` }}
                      />
                    )}
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                    {pillar.indicators.map((ind: MacroIndicatorItem) => {
                      const isOpen = openEduKey === ind.key;
                      return (
                        <div
                          key={ind.key}
                          className="rounded-lg bg-slate-950/75 border border-slate-800 p-3 space-y-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              {ind.why_it_matters ? (
                                <InfoTooltip
                                  title={ind.name}
                                  summary={ind.why_it_matters}
                                  ideal={ind.bullish_rule || undefined}
                                  why={
                                    ind.bearish_rule
                                      ? `Bearish: ${ind.bearish_rule}${ind.lead_time ? ` · Lead: ${ind.lead_time}` : ""}`
                                      : undefined
                                  }
                                >
                                  <div className="text-xs font-semibold text-slate-200 truncate border-b border-dotted border-slate-600/70 cursor-help">
                                    {ind.name}
                                  </div>
                                </InfoTooltip>
                              ) : (
                                <div className="text-xs font-semibold text-slate-200 truncate">{ind.name}</div>
                              )}
                              <div className="text-[10.5px] text-slate-500 truncate mt-0.5">
                                {ind.source}
                                {ind.as_of ? ` · ${ind.as_of}` : ""}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => setOpenEduKey(isOpen ? null : ind.key)}
                              title="Pin explanation open"
                              className={`p-1 rounded border text-[10px] transition shrink-0 ${
                                isOpen
                                  ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                                  : "bg-slate-900 border-slate-700 text-slate-400 hover:text-cyan-300"
                              }`}
                            >
                              <HelpCircle className="w-3.5 h-3.5" />
                            </button>
                          </div>

                          <div className="flex items-end justify-between gap-2">
                            <div className="min-w-0">
                              <div className={`text-base font-bold tabular-nums ${toneTextCls(ind.tone)}`}>
                                {ind.display_value}
                              </div>
                              {ind.delta_label && (
                                <div className="text-[10.5px] text-slate-400 truncate">{ind.delta_label}</div>
                              )}
                            </div>
                            <SparklineMini values={ind.sparkline} tone={ind.tone} />
                          </div>

                          <div className="flex items-center justify-between text-[10.5px]">
                            <span className={`px-1.5 py-0.5 rounded border font-semibold ${toneBadgeCls(ind.tone)}`}>
                              {ind.status}
                            </span>
                            {ind.lead_time && <span className="text-slate-500">Lead: {ind.lead_time}</span>}
                          </div>

                          {isOpen && ind.why_it_matters && (
                            <div className="pt-2 mt-1 border-t border-slate-800 space-y-1 text-[11px] text-slate-300">
                              <p>{ind.why_it_matters}</p>
                              {ind.bullish_rule && (
                                <div className="text-emerald-300/90">
                                  <strong>Bullish:</strong> {ind.bullish_rule}
                                </div>
                              )}
                              {ind.bearish_rule && (
                                <div className="text-rose-300/90">
                                  <strong>Bearish:</strong> {ind.bearish_rule}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              );
            })}
          </div>
        );
      })()}

      {/* TAB 4: MACRO PLAYBOOK (EDUCATION) */}
      {tab === "playbook" && (
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
            <div className="text-xs font-bold uppercase tracking-wider text-cyan-300">
              How Alpha Connects 1–3M Macro Horizon + 2–5D Tactical
            </div>
            <p className="text-xs text-slate-300 leading-relaxed">
              Stock scores stay grounded in bottom-up GARP quality, valuation, and technical momentum.{" "}
              <strong>2–5D Tactical</strong> governs short-term knife vs. oversold timing, while{" "}
              <strong>1–3M Macro Horizon</strong> sets your capital deployment posture, tranche sizing budget, stop discipline, and sector tailwinds from upstream liquidity and credit cycles.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.playbooks.map((pb) => {
              const isCurrent = pb.quadrant === data.quadrant;
              const qcls = quadrantColor(pb.quadrant);
              return (
                <div
                  key={pb.quadrant}
                  className={`rounded-xl border p-4 space-y-2.5 ${
                    isCurrent
                      ? "bg-cyan-500/[0.06] border-cyan-500/45"
                      : "bg-[#0d1424] border-slate-800"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className={`px-2 py-0.5 rounded-full border text-xs font-bold ${qcls.badge}`}>
                      {pb.quadrant}
                    </span>
                    <div className="flex items-center gap-1.5 text-[10.5px] text-slate-400">
                      <span>{pb.equity_exposure_band}</span>
                      {isCurrent && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200 font-bold">
                          ACTIVE
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="text-xs font-semibold text-slate-200">{pb.regime_label}</div>
                  <p className="text-xs text-slate-300 leading-snug">{pb.education_summary}</p>
                  <div className="text-[11px] text-emerald-300/90">
                    <strong>Entry:</strong> {pb.entry_rule}
                  </div>
                  <div className="text-[11px] text-amber-300/90">
                    <strong>Exit:</strong> {pb.exit_rule}
                  </div>
                  <div className="flex flex-wrap gap-1 pt-1 text-[10px]">
                    <span className="text-slate-400 mr-1">Favor:</span>
                    {pb.favored_sectors.map((s) => (
                      <span key={s} className="px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-emerald-300">
                        {s}
                      </span>
                    ))}
                  </div>
                  {pb.historical_examples && (
                    <div className="text-[10px] text-slate-500 flex items-center gap-1 pt-0.5">
                      <ArrowRight className="w-3 h-3 shrink-0" />
                      Examples: {pb.historical_examples}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
