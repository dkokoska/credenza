import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Factory,
  Layers,
  Loader2,
  RefreshCw,
  Rocket,
  TrendingDown,
  TrendingUp,
  Users,
} from "lucide-react";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import type { AiDiffusionBasketTicker, AiDiffusionResponse } from "../types";
import { InfoTooltip } from "./InfoTooltip";

interface HintCopy {
  title: string;
  summary: string;
  ideal: string;
  why: string;
}

const PILLAR_HINTS: Record<string, HintCopy> = {
  micro: {
    title: "Micro-Economy Pillar (35% wt)",
    summary: "Tracks whether small businesses, solopreneurs, and indie builders are actually adopting AI to create revenue — not just Big Tech demos.",
    ideal: "BTOS AI use ≥25% & rising, High-Propensity Apps >+5% YoY, SMB tooling growing faster than gig marketplaces.",
    why: "Confirms the 'economic engine' thesis from the bottom up. Strong SMB growth with flat gig revenue points to fewer low-end tasks and higher operator leverage.",
  },
  enterprise: {
    title: "Enterprise Monetization Pillar (40% wt)",
    summary: "Tests whether downstream software and macro labor productivity are catching up to Big-4 Hyperscaler CapEx.",
    ideal: "SaaS median rev YoY ≥20%, CapEx-vs-SaaS spread narrowing toward 0, and Labor Productivity >+2.0% YoY.",
    why: "Prevents getting trapped in a 'CapEx Air Pocket' where hyperscalers spend hundreds of billions without durable customer ROI.",
  },
  physical: {
    title: "Physical Backbone Pillar (25% wt)",
    summary: "Measures real-world industrial orders, grid demand, and NPU/edge device refreshes that anchor AI infrastructure.",
    ideal: "Electronics & Core CapEx orders >+8% YoY, Edge Hardware rev positive with healthy gross margins, Power IP trending up.",
    why: "Connects software hype directly to physical assets you track (like CEG, VST, VRT, AAPL, DELL) and filters out pure narrative rallies.",
  },
};

const METRIC_HINTS: Record<string, HintCopy> = {
  "Census BTOS AI Use": {
    title: "Census BTOS AI Usage (Q7)",
    summary: "Biweekly U.S. Census Bureau survey asking whether businesses used AI/SI in any business function during the last two weeks.",
    ideal: "Rising steadily past 25%–30% with positive 6-period momentum.",
    why: "Gold-standard government pulse on real-economy adoption across all industries, not just tech press releases.",
  },
  "6M Forward Intent": {
    title: "6-Month Forward AI Intent (Q28)",
    summary: "Share of surveyed U.S. businesses expecting to use AI/SI in the next six months, paired with non-tech sector breadth (≥20% adoption).",
    ideal: "Forward intent staying 3–6 pp above current usage (active pipeline) and non-tech breadth >60%.",
    why: "A widening gap above current usage signals incoming adoption; falling below current usage warns of plateau or fatigue.",
  },
  "High-Propensity Apps": {
    title: "High-Propensity Business Apps (FRED)",
    summary: "Monthly new business EIN applications classified by Census as likely to hire payroll or generate meaningful revenue (BAHBATOTALSAUS).",
    ideal: "Positive YoY growth (>+3% to +10%) confirming new operating firms are forming.",
    why: "Filters out idle LLCs to test the 'solopreneur explosion' — flat or negative YoY means AI isn't yet sparking a wave of durable startups.",
  },
  "HN 'Show HN' AI Share": {
    title: "Hacker News 'Show HN' AI Share",
    summary: "Trailing 30-day share of indie developer product launches on Hacker News mentioning AI (Algolia API).",
    ideal: "20%+ share with steady or rising MoM launch count.",
    why: "Real-time leading proxy for builder velocity and new micro-SaaS experiments before they show up in quarterly earnings.",
  },
  "SMB Tooling Rev YoY": {
    title: "SMB Tooling vs. Gig Platforms",
    summary: "Median quarterly revenue growth of SMB platforms (SHOP, INTU, GDDY, WIX, HUBS) vs. freelance marketplaces (UPWK, FVRR).",
    ideal: "SMB tooling >+12% YoY while staying resilient even if low-end gig marketplaces lag.",
    why: "Positive SMB growth alongside shrinking gig revenue is the classic signature of AI turning solo operators into higher-output businesses.",
  },
  "Hyperscaler CapEx YoY": {
    title: "Big-4 Hyperscaler CapEx",
    summary: "Median YoY quarterly capital expenditure growth and combined TTM spend for MSFT, AMZN, GOOGL, and META.",
    ideal: "Constructive when paired with rising cloud/SaaS revenue; risky if accelerating >+50% YoY while downstream growth stalls.",
    why: "Measures how much cash Big Tech is betting on future AI demand — the denominator of the ROI equation.",
  },
  "SaaS Basket Rev YoY": {
    title: "Enterprise SaaS Revenue & Spread",
    summary: "Median quarterly YoY revenue growth across NOW, CRM, PLTR, SNOW, DDOG, MDB, and NET. Spread = SaaS YoY minus Hyperscaler CapEx YoY.",
    ideal: "SaaS ≥20% YoY and a narrowing (less negative) CapEx spread.",
    why: "The cleanest public proxy for whether enterprises are paying real recurring dollars for AI modules and data platforms.",
  },
  "Labor Productivity YoY": {
    title: "Nonfarm Labor Productivity (OPHNFB)",
    summary: "BLS quarterly real economic output per hour worked across the U.S. nonfarm business sector.",
    ideal: "Sustained >+2.0% YoY (well above the ~1.4% 2010s average).",
    why: "The ultimate macro proof that AI is shifting the economy from cost center to real output expansion.",
  },
  "Electronics Orders YoY": {
    title: "Computers & Electronics Orders (A34SNO)",
    summary: "FRED monthly new orders for U.S. manufactured computers, communications, and electronic equipment.",
    ideal: "Positive YoY (>+5% to +15%) confirming physical hardware demand.",
    why: "Hard Census manufacturing order data — far harder to spin than earnings-call commentary.",
  },
  "Core CapEx Orders YoY": {
    title: "Core Capital Goods Orders (ACOGNO)",
    summary: "FRED monthly non-defense capital goods orders — a broad barometer of U.S. corporate equipment investment.",
    ideal: "Steady positive YoY (>+3% to +10%).",
    why: "Shows whether AI buildout spending is spilling into broader industrial automation and infrastructure.",
  },
  "Electric Power IP YoY": {
    title: "Electric Power Generation IP (IPG2211S)",
    summary: "Federal Reserve industrial production index for U.S. electric power generation.",
    ideal: "Sustained >+2% YoY (breaking above historical ~0–1% flatline).",
    why: "Directly ties data-center load forecasts (and nuclear/utility plays like CEG & VST) to actual megawatts generated.",
  },
  "Edge Hardware Rev YoY": {
    title: "Edge AI Hardware Refresh Basket",
    summary: "Median quarterly YoY revenue growth and gross margin across AAPL, QCOM, DELL, HPQ, and ARM.",
    ideal: "Revenue >+8% YoY alongside stable or expanding gross margins.",
    why: "Proves AI is moving out of hyperscale clouds and driving real upgrade cycles in PCs, phones, and local inference chips.",
  },
};

const SPARKLINE_HINTS: Record<string, HintCopy> = {
  "Census BTOS AI Use": METRIC_HINTS["Census BTOS AI Use"],
  "High-Propensity Biz Apps": METRIC_HINTS["High-Propensity Apps"],
  "Labor Productivity (OPHNFB)": METRIC_HINTS["Labor Productivity YoY"],
  "Electronics Orders (A34SNO)": METRIC_HINTS["Electronics Orders YoY"],
};

const LAYER_HINTS: Record<string, HintCopy> = {
  power_grid: {
    title: "Layer 0 — Power & Grid",
    summary: "Utilities, nuclear baseload, cooling, and electrical equipment (CEG, VST, VRT, GEV, ETN).",
    ideal: "Stable/positive 3M trend validates physical capacity demand.",
    why: "Earliest bottleneck in the AI buildout; vulnerable if hyperscalers pause CapEx or power approvals stall.",
  },
  silicon: {
    title: "Layer 1 — Silicon",
    summary: "GPUs, custom ASICs, foundries, and HBM memory (NVDA, AVGO, TSM, MU).",
    ideal: "Healthy consolidation while Layer 3 catches up — avoids extreme bubble concentration.",
    why: "Highest-beta 'picks and shovels' layer; leads both booms and CapEx air-pocket pullbacks.",
  },
  cloud: {
    title: "Layer 2 — Hyperscale Cloud",
    summary: "Cloud compute & model distribution platforms (MSFT, AMZN, GOOGL, ORCL).",
    ideal: "Steady relative strength confirming AI compute translates into cloud revenue.",
    why: "Bridge between heavy CapEx (Layers 0–1) and customer applications (Layer 3).",
  },
  apps_smb: {
    title: "Layer 3 — Apps & SMB Diffusion",
    summary: "Enterprise workflow, data, and SMB platforms (IGV, NOW, CRM, PLTR, SHOP, INTU, APP, DDOG).",
    ideal: "Outperforming Layers 0–1 (positive L3 − Infra spread).",
    why: "Strong Layer 3 leadership signals investors see durable end-user monetization rather than just infrastructure spend.",
  },
};

const BASKET_HINTS: Record<string, HintCopy> = {
  "Hyperscaler CapEx (Big 4)": {
    title: "Hyperscaler CapEx (Big 4)",
    summary: "Combined trailing 12M CapEx and median quarterly YoY growth across MSFT, AMZN, GOOGL, and META.",
    ideal: "High CapEx is healthy only if downstream SaaS & cloud monetization accelerate alongside it.",
    why: "Tracks the magnitude of the AI infrastructure bet — rapid surges raise the bar for future ROI.",
  },
  "Enterprise SaaS & AI": {
    title: "Enterprise SaaS & AI Basket",
    summary: "Median quarterly YoY revenue growth across NOW, CRM, PLTR, SNOW, DDOG, MDB, and NET.",
    ideal: "Sustained ≥20% YoY keeps the CapEx-to-Monetization spread manageable.",
    why: "If SaaS accelerates, enterprises are buying real AI workflows; if it slows below 10%, CapEx faces scrutiny.",
  },
  "SMB & Gig Economy": {
    title: "SMB Tooling vs. Gig Marketplaces",
    summary: "Compares SMB software platforms (SHOP, INTU, GDDY, WIX, HUBS) against freelance marketplaces (UPWK, FVRR).",
    ideal: "SMB tooling solidly positive (+10% to +20%); watch whether gig platforms stabilize upmarket.",
    why: "Directly tests Metis's 'young operators with AI' theory — strong SMB tools + weak gig volume implies automation replacing basic tasks.",
  },
  "Edge AI Hardware": {
    title: "Edge AI Hardware Basket",
    summary: "Median revenue growth and gross margin across AAPL, QCOM, DELL, HPQ, and ARM.",
    ideal: "Positive YoY growth with steady/rising gross margins (pricing power on NPU devices).",
    why: "Confirms whether consumers and enterprises are paying for local/on-device AI upgrades.",
  },
};

function regimeStyle(tone: string): {
  card: string;
  badge: string;
  bar: string;
  icon: React.ReactNode;
} {
  if (tone === "bullish") {
    return {
      card: "border-emerald-500/40 bg-emerald-500/[0.06]",
      badge: "border-emerald-400/50 bg-emerald-500/20 text-emerald-200",
      bar: "bg-emerald-400",
      icon: <CheckCircle2 className="w-5 h-5 text-emerald-300 shrink-0" />,
    };
  }
  if (tone === "bearish") {
    return {
      card: "border-rose-500/45 bg-rose-500/[0.07]",
      badge: "border-rose-400/50 bg-rose-500/20 text-rose-200",
      bar: "bg-rose-400",
      icon: <AlertTriangle className="w-5 h-5 text-rose-300 shrink-0" />,
    };
  }
  return {
    card: "border-amber-500/40 bg-amber-500/[0.05]",
    badge: "border-amber-400/45 bg-amber-500/15 text-amber-200",
    bar: "bg-amber-400",
    icon: <Activity className="w-5 h-5 text-amber-300 shrink-0" />,
  };
}

function fmtPct(v?: number | null, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

function pctColor(v?: number | null): string {
  if (v == null || !Number.isFinite(v)) return "text-slate-400";
  if (v > 0) return "text-emerald-300";
  if (v < 0) return "text-rose-300";
  return "text-slate-300";
}

function fmtTime(iso?: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

const SparklineBox: React.FC<{
  title: string;
  data: Array<{ x: string; y: number }>;
  color: string;
  suffix?: string;
}> = ({ title, data, color, suffix = "" }) => {
  if (!data || data.length < 2) return null;
  const last = data[data.length - 1];
  const hint = SPARKLINE_HINTS[title];
  return (
    <div className="rounded-lg border border-slate-800/80 bg-[#080e1c] p-2.5 space-y-1">
      <div className="flex items-center justify-between gap-2 text-[11px]">
        {hint ? (
          <InfoTooltip title={hint.title} summary={hint.summary} ideal={hint.ideal} why={hint.why}>
            <span className="text-slate-400 font-semibold truncate border-b border-dotted border-slate-600/70 cursor-help">
              {title}
            </span>
          </InfoTooltip>
        ) : (
          <span className="text-slate-400 font-semibold truncate">{title}</span>
        )}
        <span className="font-mono font-bold text-slate-200 tabular-nums shrink-0">
          {last.y.toLocaleString(undefined, { maximumFractionDigits: 1 })}
          {suffix}
        </span>
      </div>
      <div className="h-16 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 2, right: 2, left: 2, bottom: 0 }}>
            <XAxis dataKey="x" hide />
            <YAxis domain={["dataMin", "dataMax"]} hide />
            <Tooltip
              contentStyle={{
                background: "#0b1220",
                border: "1px solid #334155",
                borderRadius: 8,
                fontSize: 11,
                padding: "4px 8px",
              }}
              labelStyle={{ color: "#94a3b8" }}
              formatter={(v: unknown) => [
                `${Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix}`,
                title,
              ]}
            />
            <Area
              type="monotone"
              dataKey="y"
              stroke={color}
              strokeWidth={1.8}
              fill={color}
              fillOpacity={0.14}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};

const BasketRow: React.FC<{
  title: string;
  subtitle: string;
  metricLabel: string;
  metricVal?: number | null;
  extra?: string | null;
  tickers: AiDiffusionBasketTicker[];
  valueKey: "revenue_yoy_pct" | "capex_yoy_pct";
  onNavigateHash?: (hash: string) => void;
}> = ({ title, subtitle, metricLabel, metricVal, extra, tickers, valueKey, onNavigateHash }) => {
  const [open, setOpen] = useState(false);
  const hint = BASKET_HINTS[title];
  return (
    <div className="rounded-xl border border-slate-800/90 bg-[#091122]/85 p-3 space-y-2">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          {hint ? (
            <InfoTooltip title={hint.title} summary={hint.summary} ideal={hint.ideal} why={hint.why} showIcon>
              <span className="text-xs font-bold text-slate-100">{title}</span>
            </InfoTooltip>
          ) : (
            <div className="text-xs font-bold text-slate-100">{title}</div>
          )}
          <div className="text-[11px] text-slate-400 truncate">{subtitle}</div>
        </div>
        <div className="flex items-center gap-2.5 shrink-0">
          {extra && (
            <span className="text-[11px] text-slate-400 font-mono tabular-nums hidden sm:inline">
              {extra}
            </span>
          )}
          <div className="text-right">
            <div className={`text-sm font-black tabular-nums ${pctColor(metricVal)}`}>
              {fmtPct(metricVal)}
            </div>
            <div className="text-[10px] uppercase tracking-wider text-slate-500">{metricLabel}</div>
          </div>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="px-2 py-1 rounded-md border border-slate-700/80 bg-slate-900/70 text-[11px] font-semibold text-slate-300 hover:text-cyan-200 hover:border-cyan-500/40 transition"
          >
            {open ? "Hide" : `${tickers.length}`}
          </button>
        </div>
      </div>
      {open && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 pt-2 border-t border-slate-800/80">
          {tickers.map((t) => {
            const v = valueKey === "capex_yoy_pct" ? t.capex_yoy_pct : t.revenue_yoy_pct;
            return (
              <button
                key={t.symbol}
                type="button"
                onClick={() => onNavigateHash?.(`#/stock/${t.symbol}`)}
                className="flex items-center justify-between gap-1 rounded-lg border border-slate-800 bg-slate-950/75 px-2 py-1.5 text-left hover:border-cyan-500/40 transition"
              >
                <span className="text-xs font-bold text-slate-100">{t.symbol}</span>
                <span className={`text-[11px] font-mono font-semibold tabular-nums ${pctColor(v)}`}>
                  {fmtPct(v)}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};

export const AiDiffusionTab: React.FC<{ onNavigateHash?: (hash: string) => void }> = ({
  onNavigateHash,
}) => {
  const [data, setData] = useState<AiDiffusionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);

  const load = useCallback(async (forceRefresh = false) => {
    if (forceRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getAiDiffusion(forceRefresh);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI Diffusion metrics");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  if (loading && !data) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-sm text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin text-cyan-400 mx-auto mb-2" />
        Pulling Census BTOS, FRED, Hacker News, and quarterly CapEx vs. SaaS telemetry…
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="bg-[#0d1424] border border-rose-500/40 rounded-xl p-6 space-y-3">
        <div className="text-sm font-bold text-rose-300">AI Diffusion Monitor unavailable</div>
        <p className="text-xs text-slate-400">{error}</p>
        <button
          type="button"
          onClick={() => void load(true)}
          className="px-3 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-500/40 text-xs font-semibold text-cyan-200"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  const rs = regimeStyle(data.tone);
  const score = Math.max(0, Math.min(100, data.composite_score || 0));
  const btosHist = (data.btos?.business_ai?.history || []).map((p) => ({ x: p.period, y: p.pct }));
  const appsHist = (data.fred?.BAHBATOTALSAUS?.history || []).map((p) => ({
    x: p.date.slice(0, 7),
    y: Math.round(p.value / 1000 * 10) / 10,
  }));
  const prodHist = (data.fred?.OPHNFB?.history || []).map((p) => ({ x: p.date.slice(0, 7), y: p.value }));
  const elecHist = (data.fred?.A34SNO?.history || []).map((p) => ({
    x: p.date.slice(0, 7),
    y: Math.round((p.value / 1000) * 10) / 10,
  }));

  const pillarIcons: Record<string, React.ReactNode> = {
    micro: <Rocket className="w-4 h-4 text-cyan-300" />,
    enterprise: <Layers className="w-4 h-4 text-violet-300" />,
    physical: <Factory className="w-4 h-4 text-amber-300" />,
  };

  const microScore = data.pillars.find((p) => p.id === "micro")?.score ?? 0;
  const entScore = data.pillars.find((p) => p.id === "enterprise")?.score ?? 0;

  let thresholdHint = "";
  if (data.regime === "Buildout") {
    const gaps: string[] = [];
    if (microScore < 55) gaps.push(`Micro ≥ 55 (+${(55 - microScore).toFixed(1)} pts)`);
    if (entScore < 55) gaps.push(`Enterprise ≥ 55 (+${(55 - entScore).toFixed(1)} pts)`);
    if (score < 62) gaps.push(`Composite ≥ 62 (+${(62 - score).toFixed(1)} pts)`);
    thresholdHint =
      gaps.length > 0
        ? `To upgrade → Diffusing: needs ${gaps.join(" · ")}. Watch Enterprise < 48 or Composite < 45 for Air Pocket risk.`
        : "Right on the threshold of Diffusing — sustained confirmation flips the regime.";
  } else if (data.regime === "Diffusing") {
    thresholdHint =
      "Healthy confirmation — early downgrade watch triggers if Micro < 55, Enterprise < 55, or CapEx-vs-SaaS lag widens.";
  } else {
    const exitGaps: string[] = [];
    if (entScore < 48) exitGaps.push(`Enterprise ≥ 48 (+${(48 - entScore).toFixed(1)} pts)`);
    if (score < 45) exitGaps.push(`Composite ≥ 45 (+${(45 - score).toFixed(1)} pts)`);
    thresholdHint =
      exitGaps.length > 0
        ? `To exit Air Pocket: needs ${exitGaps.join(" · ")} as SaaS monetization catches up to CapEx.`
        : "Monitor CapEx-vs-SaaS spread and L3 − Infra rotation for stabilization.";
  }

  return (
    <div className="space-y-4">
      <button
        type="button"
        onClick={() => {
          const hash = "#/macro?tab=ai_credit";
          if (onNavigateHash) onNavigateHash(hash);
          else window.location.hash = hash;
        }}
        className="w-full rounded-xl border border-cyan-500/30 bg-cyan-500/[0.06] hover:bg-cyan-500/[0.11] px-3.5 py-2 flex items-center justify-between gap-3 text-left transition"
      >
        <span className="text-[11.5px] text-slate-200 truncate">
          <span className="font-bold text-cyan-300">Follow the Private Capital:</span>{" "}
          Track Databricks ARR loans, GPU-backed debt &amp; live BDC SEC filings
        </span>
        <span className="text-[11px] font-bold text-cyan-300 shrink-0">Open AI Credit →</span>
      </button>
      {/* Composite Regime Hero */}
      <div className={`rounded-xl border p-4 space-y-3 ${rs.card}`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0 flex-1">
            {rs.icon}
            <div className="min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <InfoTooltip
                  title="AI Diffusion Score"
                  summary="Composite 0–100 score blending Micro-Economy adoption (35%), Enterprise CapEx vs. SaaS Monetization (40%), and Physical Backbone orders & power (25%)."
                  ideal="≥ 62 composite with both Micro & Enterprise ≥ 55 confirms broad diffusion."
                  why="Separates durable real-economy AI adoption from pure Big Tech CapEx hype."
                  showIcon
                >
                  <span className="text-sm font-black uppercase tracking-wider text-slate-100">
                    AI Diffusion Score
                  </span>
                </InfoTooltip>
                <span className={`px-2.5 py-0.5 rounded-full border text-xs font-bold ${rs.badge}`}>
                  {data.regime}
                </span>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed max-w-3xl">{data.verdict}</p>
              <p className="text-[11px] text-slate-400 leading-snug max-w-3xl">
                <span className="font-semibold text-slate-300">What shifts this:</span> {thresholdHint}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2.5 shrink-0">
            <div className="text-right">
              <div className="text-2xl font-black tabular-nums text-slate-100 leading-none">
                {score.toFixed(1)}
                <span className="text-xs text-slate-400 font-semibold">/100</span>
              </div>
              <div className="text-[11px] text-slate-400 tabular-nums mt-1">
                {fmtTime(data.generated_at)}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setGuideOpen((v) => !v)}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                guideOpen
                  ? "border-amber-400/50 bg-amber-500/15 text-amber-200"
                  : "border-slate-700/80 bg-slate-900/70 text-slate-300 hover:text-amber-200 hover:border-amber-400/40"
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" />
              How to Read
              {guideOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
            <button
              type="button"
              disabled={refreshing}
              onClick={() => void load(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        </div>
        <div className="h-2 w-full rounded-full bg-slate-900/90 overflow-hidden border border-slate-800/80">
          <div className={`h-full rounded-full transition-all duration-500 ${rs.bar}`} style={{ width: `${score}%` }} />
        </div>

        {guideOpen && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 pt-2 border-t border-slate-800/70">
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-3 space-y-1">
              <div className="text-xs font-bold text-emerald-300">Diffusing (Bullish)</div>
              <div className="text-[10.5px] font-mono text-emerald-200/80">Composite ≥ 62 · Micro &amp; Ent ≥ 55</div>
              <p className="text-[11px] text-slate-300 leading-snug">
                Small businesses, SaaS revenue, and physical orders are confirming together. Favors holding core infra (<span className="font-semibold text-slate-100">CEG, NVDA</span>) while leaning into software &amp; SMB compounders (<span className="font-semibold text-slate-100">NOW, SHOP, MSFT</span>).
              </p>
            </div>
            <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 p-3 space-y-1">
              <div className="text-xs font-bold text-amber-300">Buildout (Mixed / Neutral)</div>
              <div className="text-[10.5px] font-mono text-amber-200/80">Transitional middle band</div>
              <p className="text-[11px] text-slate-300 leading-snug">
                CapEx and hardware buildout stay strong, while some downstream signals (business starts, power IP, or SaaS spread) still lag. Be selective on valuation and demand proof in quarterly earnings.
              </p>
            </div>
            <div className="rounded-lg border border-rose-500/35 bg-rose-950/20 p-3 space-y-1">
              <div className="text-xs font-bold text-rose-300">CapEx Air Pocket (Bearish)</div>
              <div className="text-[10.5px] font-mono text-rose-200/80">Composite &lt; 45 or CapEx overhang</div>
              <p className="text-[11px] text-slate-300 leading-snug">
                Big Tech spends heavily while SaaS growth stalls and Layer 3 breaks down. Signals ROI pushback — tighten stops on high-beta infra and wait for monetization to re-accelerate.
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Divergences Strip */}
      {data.divergences.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
          {data.divergences.map((d) => {
            const cls =
              d.kind === "bullish"
                ? "border-emerald-500/35 bg-emerald-500/[0.06] text-emerald-200"
                : d.kind === "bearish"
                ? "border-rose-500/40 bg-rose-500/[0.07] text-rose-200"
                : "border-amber-500/35 bg-amber-500/[0.05] text-amber-200";
            return (
              <div key={d.id} className={`rounded-xl border p-3 space-y-1 ${cls}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold leading-snug">{d.title}</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-950/70 border border-slate-800 text-[10.5px] font-mono font-bold shrink-0">
                    {d.metric_badge}
                  </span>
                </div>
                <p className="text-[11px] text-slate-300 leading-snug">{d.detail}</p>
              </div>
            );
          })}
        </div>
      )}

      {/* 3 Pillar Scorecards */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        {data.pillars.map((p) => {
          const pTone = p.score >= 62 ? "text-emerald-300" : p.score >= 48 ? "text-amber-300" : "text-rose-300";
          const barCls = p.score >= 62 ? "bg-emerald-400" : p.score >= 48 ? "bg-amber-400" : "bg-rose-400";
          return (
            <div key={p.id} className="rounded-xl border border-slate-800 bg-[#0d1424] p-3.5 flex flex-col gap-3">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2 min-w-0">
                  {pillarIcons[p.id] || <Cpu className="w-4 h-4 text-cyan-300" />}
                  <div className="min-w-0">
                    {PILLAR_HINTS[p.id] ? (
                      <InfoTooltip
                        title={PILLAR_HINTS[p.id].title}
                        summary={PILLAR_HINTS[p.id].summary}
                        ideal={PILLAR_HINTS[p.id].ideal}
                        why={PILLAR_HINTS[p.id].why}
                        showIcon
                      >
                        <span className="text-sm font-bold text-slate-100">{p.label}</span>
                      </InfoTooltip>
                    ) : (
                      <div className="text-sm font-bold text-slate-100">{p.label}</div>
                    )}
                    <div className="text-[11px] text-slate-400 leading-snug">{p.subtitle}</div>
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div className={`text-lg font-black tabular-nums leading-none ${pTone}`}>
                    {p.score.toFixed(0)}
                  </div>
                  <div className="text-[10px] text-slate-500 mt-0.5">{p.weight_pct}% wt</div>
                </div>
              </div>
              <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
                <div className={`h-full rounded-full ${barCls}`} style={{ width: `${Math.min(100, Math.max(0, p.score))}%` }} />
              </div>
              <div className="divide-y divide-slate-800/70">
                {p.metrics.map((m) => {
                  const mHint = METRIC_HINTS[m.label];
                  return (
                    <div key={m.label} className="py-1.5 flex items-center justify-between gap-2 text-xs">
                      {mHint ? (
                        <InfoTooltip
                          title={mHint.title}
                          summary={mHint.summary}
                          ideal={mHint.ideal}
                          why={mHint.why}
                        >
                          <span className="text-slate-400 border-b border-dotted border-slate-600/70 cursor-help">
                            {m.label}
                          </span>
                        </InfoTooltip>
                      ) : (
                        <span className="text-slate-400">{m.label}</span>
                      )}
                      <div className="text-right shrink-0">
                        <span className="font-mono font-bold text-slate-100 tabular-nums">{m.value}</span>
                        {m.delta && (
                          <span className="ml-1.5 text-[10.5px] text-slate-400 font-mono tabular-nums">
                            {m.delta}
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      {/* Sparklines Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
        <SparklineBox title="Census BTOS AI Use" data={btosHist} color="#22d3ee" suffix="%" />
        <SparklineBox title="High-Propensity Biz Apps" data={appsHist} color="#34d399" suffix="k" />
        <SparklineBox title="Labor Productivity (OPHNFB)" data={prodHist} color="#a78bfa" />
        <SparklineBox title="Electronics Orders (A34SNO)" data={elecHist} color="#fbbf24" suffix="B" />
      </div>

      {/* Unscored Diagnostic: White-Collar AI Labor Pulse */}
      {data.white_collar_labor && (() => {
        const wc = data.white_collar_labor;
        const wcBadgeCls =
          wc.tone === "bullish"
            ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
            : wc.tone === "bearish"
            ? "border-rose-500/40 bg-rose-500/15 text-rose-200"
            : wc.tone === "watch"
            ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
            : "border-slate-700 bg-slate-900 text-slate-300";
        return (
          <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Users className="w-4 h-4 text-sky-300 shrink-0" />
                <InfoTooltip
                  title="White-Collar AI Labor Pulse (Unscored)"
                  summary="Cross-checks tech/info & professional-services headcount against Bachelor's+ vs. headline unemployment and OPHNFB productivity."
                  ideal="Falling USINFO payrolls + rising productivity + tight headline U-3 points to AI operating leverage — bullish for margins, watch risk for per-seat SaaS models."
                  why="Kept intentionally outside the 0–100 adoption score so it acts as a clean diagnostic lens rather than conflating layoffs with demand."
                  showIcon
                >
                  <span className="text-sm font-bold text-slate-100">White-Collar AI Labor Pulse</span>
                </InfoTooltip>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="px-2 py-0.5 rounded-full border border-slate-700/80 bg-slate-950/70 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Unscored Diagnostic
                </span>
                <span className={`px-2.5 py-0.5 rounded-full border text-[11px] font-bold ${wcBadgeCls}`}>
                  {wc.status}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div className="rounded-lg border border-slate-800/90 bg-[#080e1c] p-3 space-y-1">
                <InfoTooltip
                  title="Info & Tech Payrolls (FRED USINFO)"
                  summary="Total U.S. Information sector employment (software, publishing, telecom, data hosting)."
                  ideal="Contraction <= -2.0% YoY alongside rising productivity flags white-collar AI compression."
                  why="First sector to show AI headcount substitution — directly informs per-seat SaaS vs. margin expansion."
                >
                  <span className="text-[11px] font-semibold text-slate-400 border-b border-dotted border-slate-600/70 cursor-help">
                    Info &amp; Tech Payrolls
                  </span>
                </InfoTooltip>
                <div className="flex items-baseline justify-between gap-2 tabular-nums">
                  <span className={`text-lg font-black font-mono ${pctColor(wc.info_payrolls_yoy_pct)}`}>
                    {fmtPct(wc.info_payrolls_yoy_pct)}
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">
                    {wc.info_payrolls_k != null ? `${(wc.info_payrolls_k / 1000).toFixed(2)}M` : "—"}
                    {wc.info_date ? ` · ${wc.info_date.slice(0, 7)}` : ""}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-slate-800/90 bg-[#080e1c] p-3 space-y-1">
                <InfoTooltip
                  title="Prof & Biz Services Payrolls (FRED USPBS)"
                  summary="Consulting, legal, accounting, engineering, and business-services headcount (~22.6M jobs)."
                  ideal="Flat/soft USPBS while GDP expands signals AI efficiency absorbing white-collar workload."
                  why="Much broader knowledge-work footprint than tech alone."
                >
                  <span className="text-[11px] font-semibold text-slate-400 border-b border-dotted border-slate-600/70 cursor-help">
                    Prof &amp; Biz Services
                  </span>
                </InfoTooltip>
                <div className="flex items-baseline justify-between gap-2 tabular-nums">
                  <span className={`text-lg font-black font-mono ${pctColor(wc.prof_services_yoy_pct)}`}>
                    {fmtPct(wc.prof_services_yoy_pct)}
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">
                    {wc.prof_services_k != null ? `${(wc.prof_services_k / 1000).toFixed(2)}M` : "—"}
                    {wc.prof_services_date ? ` · ${wc.prof_services_date.slice(0, 7)}` : ""}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-slate-800/90 bg-[#080e1c] p-3 space-y-1">
                <InfoTooltip
                  title="Bachelor's+ vs. U-3 Unemp (LNS14027662 / UNRATE)"
                  summary="Compares college-educated unemployment rate against overall U-3 headline unemployment."
                  ideal="Normally ~1.5–1.8 pp below U-3. A narrowing spread signals disproportionate white-collar softness."
                  why="Distinguishes broad recessionary layoffs from targeted college-educated labor pressure."
                >
                  <span className="text-[11px] font-semibold text-slate-400 border-b border-dotted border-slate-600/70 cursor-help">
                    Bachelor&apos;s+ vs. U-3
                  </span>
                </InfoTooltip>
                <div className="flex items-baseline justify-between gap-2 tabular-nums">
                  <span className="text-lg font-black font-mono text-slate-100">
                    {wc.bachelors_unemp_pct != null ? `${wc.bachelors_unemp_pct.toFixed(1)}%` : "—"}
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">
                    {wc.headline_unemp_pct != null ? `U-3 ${wc.headline_unemp_pct.toFixed(1)}%` : "—"}
                    {wc.bachelors_vs_headline_pp != null
                      ? ` (${wc.bachelors_vs_headline_pp >= 0 ? "+" : ""}${wc.bachelors_vs_headline_pp.toFixed(1)} pp)`
                      : ""}
                  </span>
                </div>
              </div>
            </div>

            <p className="text-[11px] text-slate-300 leading-snug">{wc.summary}</p>
          </div>
        );
      })()}

      {/* 4-Layer Value-Chain Relative Strength */}
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-cyan-300" />
            <InfoTooltip
              title="4-Layer AI Stack Rotation"
              summary="Equal-weight 1M and 3M returns across Power/Grid → Silicon → Cloud → Apps/SMB. When Apps/SMB catch up or lead Power & Silicon, the market is confirming diffusion."
              showIcon
            >
              <span className="text-sm font-bold text-slate-100">4-Layer AI Stack Rotation</span>
            </InfoTooltip>
          </div>
          {data.value_chain.diffusion_rotation_spread_3m != null && (
            <span
              className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full border text-xs font-mono font-bold tabular-nums ${
                data.value_chain.diffusion_rotation_spread_3m >= 0
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                  : "border-amber-500/40 bg-amber-500/15 text-amber-200"
              }`}
            >
              {data.value_chain.diffusion_rotation_spread_3m >= 0 ? (
                <TrendingUp className="w-3.5 h-3.5" />
              ) : (
                <TrendingDown className="w-3.5 h-3.5" />
              )}
              L3 − Infra (3M): {data.value_chain.diffusion_rotation_spread_3m >= 0 ? "+" : ""}
              {data.value_chain.diffusion_rotation_spread_3m.toFixed(1)} pp
            </span>
          )}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          {data.value_chain.layers.map((layer) => {
            const lHint = LAYER_HINTS[layer.id];
            return (
              <div key={layer.id} className="rounded-xl border border-slate-800/90 bg-[#080e1c] p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[10px] uppercase font-bold tracking-wider text-slate-500">
                      {layer.layer_tag}
                    </div>
                    {lHint ? (
                      <InfoTooltip
                        title={lHint.title}
                        summary={lHint.summary}
                        ideal={lHint.ideal}
                        why={lHint.why}
                        showIcon
                      >
                        <span className="text-xs font-bold text-slate-100">{layer.label}</span>
                      </InfoTooltip>
                    ) : (
                      <div className="text-xs font-bold text-slate-100">{layer.label}</div>
                    )}
                  </div>
                  <div className="text-right font-mono tabular-nums">
                    <div className={`text-sm font-black ${pctColor(layer.ret_3m_pct)}`}>
                      {fmtPct(layer.ret_3m_pct)}
                    </div>
                    <div className={`text-[10.5px] ${pctColor(layer.ret_1m_pct)}`}>
                      1M {fmtPct(layer.ret_1m_pct)}
                    </div>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1 pt-1 border-t border-slate-800/70">
                  {layer.tickers.map((t) => (
                    <button
                      key={t.symbol}
                      type="button"
                      onClick={() => onNavigateHash?.(`#/stock/${t.symbol}`)}
                      className="px-1.5 py-0.5 rounded border border-slate-800 bg-slate-950/75 text-[10.5px] font-semibold text-slate-200 hover:border-cyan-500/45 transition tabular-nums"
                    >
                      {t.symbol}{" "}
                      <span className={pctColor(t.ret_3m_pct)}>
                        {t.ret_3m_pct != null ? `${t.ret_3m_pct >= 0 ? "+" : ""}${t.ret_3m_pct.toFixed(0)}%` : ""}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
        <p className="text-[11px] text-slate-400">
          {data.value_chain.diffusion_rotation_spread_3m != null && data.value_chain.diffusion_rotation_spread_3m >= 0
            ? "Positive spread: capital is rotating downstream into Apps & SMB (broadening trade) rather than hiding solely in chips and power."
            : "Negative spread: market is still rewarding picks-and-shovels infrastructure over downstream software adoption."}
        </p>
      </div>

      {/* CapEx vs Monetization + Sector Heatmap */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-violet-300" />
            <InfoTooltip
              title="CapEx vs. Monetization Baskets"
              summary="Compares trailing Big-4 Hyperscaler CapEx growth against downstream Enterprise SaaS, SMB tooling, Gig platforms, and Edge AI hardware revenue growth."
              showIcon
            >
              <span className="text-sm font-bold text-slate-100">CapEx vs. Monetization Baskets</span>
            </InfoTooltip>
          </div>
          <BasketRow
            title="Hyperscaler CapEx (Big 4)"
            subtitle="MSFT, AMZN, GOOGL, META — quarterly capital spend"
            metricLabel="Median YoY"
            metricVal={data.baskets.hyperscalers.capex_yoy_median_pct}
            extra={
              data.baskets.hyperscalers.capex_ttm_total_b
                ? `TTM $${data.baskets.hyperscalers.capex_ttm_total_b.toFixed(0)}B`
                : null
            }
            tickers={data.baskets.hyperscalers.tickers}
            valueKey="capex_yoy_pct"
            onNavigateHash={onNavigateHash}
          />
          <BasketRow
            title="Enterprise SaaS & AI"
            subtitle="NOW, CRM, PLTR, SNOW, DDOG, MDB, NET"
            metricLabel="Median Rev YoY"
            metricVal={data.baskets.enterprise_saas.revenue_yoy_median_pct}
            extra={
              data.capex_monetization_spread_pp != null
                ? `Spread ${data.capex_monetization_spread_pp >= 0 ? "+" : ""}${data.capex_monetization_spread_pp.toFixed(1)} pp`
                : null
            }
            tickers={data.baskets.enterprise_saas.tickers}
            valueKey="revenue_yoy_pct"
            onNavigateHash={onNavigateHash}
          />
          <BasketRow
            title="SMB & Gig Economy"
            subtitle="SHOP, INTU, GDDY, WIX, HUBS vs. UPWK, FVRR"
            metricLabel="SMB Rev YoY"
            metricVal={data.baskets.smb_gig.smb_revenue_yoy_median_pct}
            extra={
              data.baskets.smb_gig.gig_revenue_yoy_median_pct != null
                ? `Gig ${fmtPct(data.baskets.smb_gig.gig_revenue_yoy_median_pct)}`
                : null
            }
            tickers={data.baskets.smb_gig.tickers}
            valueKey="revenue_yoy_pct"
            onNavigateHash={onNavigateHash}
          />
          <BasketRow
            title="Edge AI Hardware"
            subtitle="AAPL, QCOM, DELL, HPQ, ARM"
            metricLabel="Median Rev YoY"
            metricVal={data.baskets.edge_hardware.revenue_yoy_median_pct}
            extra={
              data.baskets.edge_hardware.gross_margin_median_pct != null
                ? `GM ${data.baskets.edge_hardware.gross_margin_median_pct.toFixed(1)}%`
                : null
            }
            tickers={data.baskets.edge_hardware.tickers}
            valueKey="revenue_yoy_pct"
            onNavigateHash={onNavigateHash}
          />
        </div>

        {/* Census BTOS Sector Heatmap */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-cyan-300" />
              <InfoTooltip
                title="Census BTOS Sector Adoption"
                summary="Biweekly U.S. Census Bureau survey (Q7: 'Did this business use AI/SI in the last two weeks?') across NAICS 2-digit sectors. Cyan = Tech leaders; Emerald = Non-Tech breadth ≥20%."
                showIcon
              >
                <span className="text-sm font-bold text-slate-100">Census BTOS Sector Adoption</span>
              </InfoTooltip>
            </div>
            <div className="flex items-center gap-2 text-[11px] text-slate-400 font-mono tabular-nums">
              {data.btos.non_tech_median_pct != null && (
                <span>Non-Tech Med: {data.btos.non_tech_median_pct.toFixed(1)}%</span>
              )}
              {data.btos.latest_period && <span>· {data.btos.latest_period}</span>}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[10.5px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2 rounded-sm bg-cyan-400" />
              Tech Leaders (51/54)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2 rounded-sm bg-emerald-400" />
              Non-Tech Broadened (≥20%)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2 rounded-sm bg-slate-500" />
              Early (&lt;20%)
            </span>
          </div>
          {data.btos.sectors.length === 0 ? (
            <div className="text-xs text-slate-500 py-8 text-center">No sector breakdown returned.</div>
          ) : (
            <div className="space-y-1.5 max-h-[360px] overflow-y-auto pr-1">
              {data.btos.sectors.map((s) => {
                const widthPct = Math.min(100, (s.pct / 55) * 100);
                const barColor = s.is_tech
                  ? "bg-cyan-400"
                  : s.pct >= 20
                  ? "bg-emerald-400"
                  : "bg-slate-500";
                return (
                  <div key={s.code} className="grid grid-cols-12 items-center gap-2 text-xs">
                    <div className="col-span-5 truncate text-slate-300" title={`${s.code} · ${s.name}`}>
                      <span className="text-slate-500 font-mono text-[10px] mr-1">{s.code}</span>
                      {s.name}
                    </div>
                    <div className="col-span-5 h-2 rounded-full bg-slate-900 overflow-hidden">
                      <div className={`h-full rounded-full ${barColor}`} style={{ width: `${widthPct}%` }} />
                    </div>
                    <div className="col-span-2 text-right font-mono font-bold tabular-nums text-slate-100">
                      {s.pct.toFixed(1)}%
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
