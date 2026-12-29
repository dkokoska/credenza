import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Gauge,
  Layers,
  Newspaper,
  RefreshCw,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
  Youtube,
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
import { api } from "../api";
import { InfoTooltip } from "../components/InfoTooltip";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import {
  SentimentGauge,
  sentimentBarColor,
  sentimentTextColor,
} from "../components/SentimentGauge";
import type {
  MarketsOverviewResponse,
  NewsDigestResponse,
  PreBuyItem,
  PreBuyStage,
  RetailBuzzFeedResponse,
  StockSummary,
  YouTubeAnalysis,
} from "../types";

interface Props {
  embedded?: boolean;
  embeddedView?: "sentiment_internals" | "breadth_credit";
  externalData?: MarketsOverviewResponse | null;
  externalLoading?: boolean;
  externalError?: string | null;
  stocks?: StockSummary[];
  refreshVersion?: number;
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
  onOpenScoopTab?: (tab: "news" | "form4" | "videos") => void;
}

type SentimentTab = "macro" | "breadth" | "internals";

const RISK_ON_SECTORS = new Set(["XLK", "XLY", "XLC", "XLF", "XLI", "XLB", "XLE"]);

const TENORS: { displaySymbol: string; tenor: string }[] = [
  { displaySymbol: "US3M", tenor: "3M" },
  { displaySymbol: "US5Y", tenor: "5Y" },
  { displaySymbol: "US10Y", tenor: "10Y" },
  { displaySymbol: "US30Y", tenor: "30Y" },
];

function tonePillStyle(tone: string): string {
  switch (tone) {
    case "Bullish":
      return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
    case "Bearish":
      return "bg-rose-500/15 border-rose-500/35 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/35 text-amber-300";
  }
}

function MacroSparkline({ values, tone }: { values?: number[]; tone: string }) {
  if (!values || values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1e-6;
  const w = 88;
  const h = 26;
  const pad = 2;
  const pts = values
    .map((v, idx) => {
      const x = (idx / (values.length - 1)) * w;
      const y = h - pad - ((v - min) / span) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  const stroke =
    tone === "bullish" ? "#34d399" : tone === "bearish" ? "#fb7185" : "#fbbf24";

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-22 h-6 shrink-0 overflow-visible" aria-hidden="true">
      <polyline
        fill="none"
        stroke={stroke}
        strokeWidth={1.75}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts}
      />
    </svg>
  );
}

export const SentimentPage: React.FC<Props> = ({
  embedded = false,
  embeddedView,
  externalData,
  externalLoading,
  externalError,
  stocks = [],
  refreshVersion = 0,
  ownedSymbols,
  prebuyMap,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
  onOpenScoopTab,
}) => {
  const [internalData, setInternalData] = useState<MarketsOverviewResponse | null>(null);
  const [newsDigest, setNewsDigest] = useState<NewsDigestResponse | null>(null);
  const [ytAnalyses, setYtAnalyses] = useState<YouTubeAnalysis[]>([]);
  const [retailBuzz, setRetailBuzz] = useState<RetailBuzzFeedResponse | null>(null);
  const [activeTab, setActiveTab] = useState<SentimentTab>("macro");
  const [internalLoading, setInternalLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [internalError, setInternalError] = useState<string | null>(null);

  const useExternal = externalData !== undefined;
  const data = useExternal ? externalData : internalData;
  const loading = useExternal ? (externalLoading ?? false) : internalLoading;
  const error = useExternal ? (externalError ?? null) : internalError;

  const loadData = async (force = false) => {
    if (force) setRefreshing(true);
    else if (!useExternal) setInternalLoading(true);
    if (!useExternal) setInternalError(null);
    try {
      const [overview, digest, yt, buzz] = await Promise.all([
        useExternal ? Promise.resolve(null) : api.getMarketsOverview(force),
        api.getCachedNewsDigest().catch(() => null),
        api.getYouTubeAnalyses().catch(() => [] as YouTubeAnalysis[]),
        api.getRetailBuzzFeed(12, force).catch(() => null),
      ]);
      if (!useExternal && overview) setInternalData(overview);
      setNewsDigest(digest);
      setYtAnalyses(yt);
      setRetailBuzz(buzz);
    } catch (err) {
      if (!useExternal) {
        setInternalError(err instanceof Error ? err.message : "Failed to load sentiment analysis");
      }
    } finally {
      if (!useExternal) setInternalLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadData(false);
  }, [refreshVersion, useExternal]);

  const chartSeries = useMemo(() => {
    if (!data?.sentiment.history) return [];
    return [...data.sentiment.history].reverse();
  }, [data?.sentiment.history]);

  const sentimentDeltas = useMemo(() => {
    const hist = data?.sentiment.history ?? [];
    if (hist.length === 0) return { d1: null, d1w: null, d1m: null };
    const latest = hist[0].score;
    const d1 = hist.length > 1 ? latest - hist[1].score : null;
    const weekIdx = Math.min(5, hist.length - 1);
    const d1w = hist.length > 1 ? latest - hist[weekIdx].score : null;
    const d1m = hist.length > 1 ? latest - hist[hist.length - 1].score : null;
    return { d1, d1w, d1m };
  }, [data?.sentiment.history]);

  const ytStats = useMemo(() => {
    let bullish = 0;
    let neutral = 0;
    let bearish = 0;
    for (const a of ytAnalyses) {
      if (a.stance === "Bullish") bullish++;
      else if (a.stance === "Bearish") bearish++;
      else neutral++;
    }
    const total = ytAnalyses.length;
    let majority: "Bullish" | "Neutral" | "Bearish" = "Neutral";
    if (total > 0) {
      if (bullish > bearish && bullish >= neutral) majority = "Bullish";
      else if (bearish > bullish && bearish >= neutral) majority = "Bearish";
    }
    return { total, bullish, neutral, bearish, majority };
  }, [ytAnalyses]);

  const divergenceNotice = useMemo(() => {
    if (!data) return null;
    const score = data.sentiment.score;
    const internalsBullish = score >= 60;
    const internalsBearish = score <= 40;
    if (!internalsBullish && !internalsBearish) return null;

    const conflicts: string[] = [];
    if (internalsBullish) {
      if (newsDigest?.tone === "Bearish") conflicts.push("News Pulse is Bearish");
      if (ytStats.total > 0 && ytStats.majority === "Bearish") conflicts.push("YouTube macro commentary is Bearish");
    } else if (internalsBearish) {
      if (newsDigest?.tone === "Bullish") conflicts.push("News Pulse is Bullish");
      if (ytStats.total > 0 && ytStats.majority === "Bullish") conflicts.push("YouTube macro commentary is Bullish");
    }
    if (conflicts.length === 0) return null;

    return {
      direction: internalsBullish ? "Greed vs. Cautious Commentary" : "Fear vs. Constructive Commentary",
      detail: `Market internals score ${score} (${data.sentiment.sentiment}), while ${conflicts.join(" and ")}.`,
    };
  }, [data, newsDigest, ytStats]);

  const macroRegime = useMemo(() => {
    const signals = data?.macro_signals ?? [];
    if (signals.length === 0) return null;
    let bullish = 0;
    let neutral = 0;
    let bearish = 0;
    for (const s of signals) {
      if (s.tone === "bullish") bullish++;
      else if (s.tone === "bearish") bearish++;
      else neutral++;
    }
    const total = signals.length;
    let headline = "Mixed / Transitional Macro Backdrop";
    let badge = "Mixed Regime";
    let toneCls = "bg-amber-500/10 border-amber-500/35 text-amber-200";
    if (bullish >= Math.ceil(total * 0.6) && bullish > bearish) {
      headline = "Expansion & Easing Liquidity Backdrop";
      badge = "Constructive Risk-On";
      toneCls = "bg-emerald-500/10 border-emerald-500/35 text-emerald-200";
    } else if (bearish >= Math.ceil(total * 0.5) && bearish > bullish) {
      headline = "Defensive / Tightening Financial Conditions";
      badge = "Risk-Off Stress";
      toneCls = "bg-rose-500/10 border-rose-500/35 text-rose-200";
    }
    return { total, bullish, neutral, bearish, headline, badge, toneCls };
  }, [data?.macro_signals]);

  const yieldCurve = useMemo(() => {
    const fx = data?.fx_rates ?? [];
    const bySym: Record<string, number> = {};
    for (const item of fx) {
      if (item.price != null) {
        bySym[item.display_symbol] = item.price;
      }
    }
    const points = TENORS.filter((t) => bySym[t.displaySymbol] != null).map((t) => ({
      tenor: t.tenor,
      yieldPct: Number(bySym[t.displaySymbol].toFixed(2)),
    }));
    const spread10y3m =
      bySym.US10Y != null && bySym.US3M != null ? bySym.US10Y - bySym.US3M : null;
    const spread30y5y =
      bySym.US30Y != null && bySym.US5Y != null ? bySym.US30Y - bySym.US5Y : null;
    return { points, spread10y3m, spread30y5y };
  }, [data?.fx_rates]);

  const breadth = useMemo(() => {
    let sma50Tot = 0;
    let sma50Above = 0;
    let sma200Tot = 0;
    let sma200Above = 0;
    const oversold: StockSummary[] = [];
    const overbought: StockSummary[] = [];
    const tiers = { strongBuy: 0, buy: 0, hold: 0, caution: 0 };

    for (const s of stocks) {
      if (s.price != null && s.sma_50 != null && s.sma_50 > 0) {
        sma50Tot++;
        if (s.price > s.sma_50) sma50Above++;
      }
      if (s.price != null && s.sma_200 != null && s.sma_200 > 0) {
        sma200Tot++;
        if (s.price > s.sma_200) sma200Above++;
      }
      if (s.rsi_14 != null) {
        if (s.rsi_14 < 35) oversold.push(s);
        else if (s.rsi_14 > 70) overbought.push(s);
      }
      if (s.signal_tier === "Strong Buy") tiers.strongBuy++;
      else if (s.signal_tier === "Buy") tiers.buy++;
      else if (s.signal_tier === "Hold / Watch") tiers.hold++;
      else if (s.signal_tier === "Caution") tiers.caution++;
    }

    oversold.sort((a, b) => (a.rsi_14 ?? 99) - (b.rsi_14 ?? 99));
    overbought.sort((a, b) => (b.rsi_14 ?? 0) - (a.rsi_14 ?? 0));

    return {
      total: stocks.length,
      pctAbove50: sma50Tot > 0 ? (sma50Above / sma50Tot) * 100 : null,
      sma50Above,
      sma50Tot,
      pctAbove200: sma200Tot > 0 ? (sma200Above / sma200Tot) * 100 : null,
      sma200Above,
      sma200Tot,
      oversold,
      overbought,
      tiers,
    };
  }, [stocks]);

  const rotation = useMemo(() => {
    const sectors = data?.sectors ?? [];
    const bySym: Record<string, number> = {};
    for (const sec of sectors) {
      if (sec.perf_1m != null) bySym[sec.display_symbol] = sec.perf_1m;
    }
    const riskSyms = ["XLK", "XLY"].filter((s) => bySym[s] !== undefined);
    const defSyms = ["XLP", "XLU"].filter((s) => bySym[s] !== undefined);
    if (riskSyms.length === 0 || defSyms.length === 0) return null;

    const riskAvg = riskSyms.reduce((acc, s) => acc + bySym[s], 0) / riskSyms.length;
    const defAvg = defSyms.reduce((acc, s) => acc + bySym[s], 0) / defSyms.length;
    const spread = (riskAvg - defAvg) * 100;
    const label =
      spread >= 1.5
        ? "Risk-On Leadership"
        : spread <= -1.5
        ? "Defensive Rotation"
        : "Balanced Rotation";

    return {
      riskPct: riskAvg * 100,
      defPct: defAvg * 100,
      spread,
      label,
    };
  }, [data?.sectors]);

  const sectorLadder = useMemo(() => {
    const list = [...(data?.sectors ?? [])]
      .filter((s) => s.perf_1m != null)
      .sort((a, b) => (b.perf_1m ?? 0) - (a.perf_1m ?? 0));
    const maxAbs = list.reduce(
      (mx, s) => Math.max(mx, Math.abs((s.perf_1m ?? 0) * 100)),
      1
    );
    return { list, maxAbs };
  }, [data?.sectors]);

  if (loading && !data) {
    return (
      <div className="py-16 text-center text-sm text-slate-400">
        Fetching Market Sentiment Index, S&amp;P 500 breadth internals, and commentary consensus...
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
        {error}
      </div>
    );
  }

  if (!data) return null;

  const { sentiment } = data;
  const tierTotal =
    breadth.tiers.strongBuy +
    breadth.tiers.buy +
    breadth.tiers.hold +
    breadth.tiers.caution;

  const showHero = !embeddedView || embeddedView === "sentiment_internals";
  const showMacroCredit = embeddedView ? embeddedView === "breadth_credit" : activeTab === "macro";
  const showBreadth = embeddedView ? embeddedView === "breadth_credit" : activeTab === "breadth";
  const showInternals = embeddedView ? embeddedView === "sentiment_internals" : activeTab === "internals";

  return (
    <div className="space-y-5">
      {/* Header (hidden when parent MarketPulsePage owns shared header) */}
      {!embeddedView && (
        !embedded ? (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <Gauge className="w-5 h-5 text-cyan-400" />
            <div>
              <h1 className="text-xl font-bold text-slate-100">Sentiment &amp; Breadth Hub</h1>
              <p className="text-xs text-slate-400">
                Composite Fear &amp; Greed internals, macro liquidity, S&amp;P 500 participation, and News/YouTube consensus
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="text-[11px] text-slate-500">
              Updated: {new Date(data.updated_at).toLocaleTimeString()}
            </span>
            <button
              onClick={() => loadData(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {refreshing ? "Refreshing..." : "Refresh Sentiment"}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="text-slate-400">
            Composite Fear &amp; Greed internals, macro liquidity &amp; S&amp;P 500 participation
          </span>
          <div className="flex items-center gap-3">
            <span className="text-[11px] text-slate-500">
              Updated: {new Date(data.updated_at).toLocaleTimeString()}
            </span>
            <button
              onClick={() => loadData(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {refreshing ? "Refreshing..." : "Refresh Sentiment"}
            </button>
          </div>
        </div>
      )
      )}

      {/* Compact Balanced Hero: Gauge (4 cols) + 30-Day Trajectory with Inline Consensus Pills (8 cols) */}
      {showHero && (
      <section className="space-y-2.5">
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
          <div className="xl:col-span-4">
            <SentimentGauge
              score={sentiment.score}
              sentiment={sentiment.sentiment}
              compact
              deltas={sentimentDeltas}
            />
          </div>

          <div className="xl:col-span-8 bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between space-y-2.5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="text-sm font-bold text-slate-100">30-Day Sentiment Trajectory</h2>
                <p className="text-[11px] text-slate-400">
                  Extreme Fear (20), Neutral (50), and Extreme Greed (80)
                </p>
              </div>

              {/* Inline News & YouTube Consensus Pills (Bridge to Media Coverage) */}
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <button
                  type="button"
                  onClick={() => onOpenScoopTab?.("news")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border transition hover:brightness-110 ${
                    newsDigest
                      ? tonePillStyle(newsDigest.tone)
                      : "bg-slate-900/70 border-slate-800 text-slate-400"
                  }`}
                  title={
                    newsDigest
                      ? `${newsDigest.summary} — Click to open Media Coverage → News & Filings`
                      : "Open Media Coverage → News & Filings to generate AI News Pulse"
                  }
                >
                  <Newspaper className="w-3 h-3 shrink-0" />
                  <span className="text-slate-300">News:</span>
                  <span className="font-bold">{newsDigest ? newsDigest.tone : "Uncached"}</span>
                </button>

                <button
                  type="button"
                  onClick={() => onOpenScoopTab?.("videos")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border transition hover:brightness-110 ${
                    ytStats.total > 0
                      ? tonePillStyle(ytStats.majority)
                      : "bg-slate-900/70 border-slate-800 text-slate-400"
                  }`}
                  title={
                    ytStats.total > 0
                      ? `${ytStats.total} analyzed videos (${ytStats.bullish}B/${ytStats.neutral}N/${ytStats.bearish}Bear) — Click to open Media Coverage → Analyst Videos`
                      : "Open Media Coverage → Analyst Videos to analyze macro creators"
                  }
                >
                  <Youtube className="w-3 h-3 shrink-0" />
                  <span className="text-slate-300">YouTube:</span>
                  {ytStats.total > 0 ? (
                    <>
                      <span className="font-bold">{ytStats.majority}</span>
                      <span className="opacity-80 tabular-nums">
                        ({ytStats.bullish}B/{ytStats.neutral}N/{ytStats.bearish}Bear)
                      </span>
                    </>
                  ) : (
                    <span className="font-semibold">0 analyzed</span>
                  )}
                </button>
              </div>
            </div>

            <div className="h-36 w-full">
              {chartSeries.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartSeries} margin={{ top: 6, right: 10, left: -18, bottom: 0 }}>
                    <defs>
                      <linearGradient id="sentimentGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#22d3ee" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="date" stroke="#64748b" fontSize={10} minTickGap={18} />
                    <YAxis domain={[0, 100]} ticks={[0, 20, 50, 80, 100]} stroke="#64748b" fontSize={10} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        border: "1px solid #334155",
                        borderRadius: "8px",
                        fontSize: "11px",
                      }}
                    />
                    <ReferenceLine y={80} stroke="#10b981" strokeDasharray="3 3" strokeOpacity={0.45} />
                    <ReferenceLine y={50} stroke="#64748b" strokeDasharray="3 3" strokeOpacity={0.45} />
                    <ReferenceLine y={20} stroke="#f43f5e" strokeDasharray="3 3" strokeOpacity={0.45} />
                    <Area
                      type="monotone"
                      dataKey="score"
                      name="Sentiment"
                      stroke="#22d3ee"
                      strokeWidth={2}
                      fill="url(#sentimentGrad)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-xs text-slate-500">
                  No historical sentiment points available.
                </div>
              )}
            </div>
          </div>
        </div>

        {divergenceNotice && (
          <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span>
              <strong className="text-amber-300">Contrarian Divergence ({divergenceNotice.direction}):</strong>{" "}
              {divergenceNotice.detail}
            </span>
          </div>
        )}
      </section>
      )}

      {/* Sub-Navigation Tabs (hidden when embedded in flat 4-tab MarketPulsePage) */}
      {!embeddedView && (
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800 pb-3">
        {(
          [
            {
              id: "macro",
              label: "Macro & Credit",
              icon: <TrendingUp className="w-3.5 h-3.5" />,
            },
            {
              id: "breadth",
              label: "S&P 500 Breadth",
              icon: <Activity className="w-3.5 h-3.5" />,
            },
            {
              id: "internals",
              label: "Internals & History",
              icon: <Layers className="w-3.5 h-3.5" />,
            },
          ] as const
        ).map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold border transition ${
                active
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
              }`}
            >
              {tab.icon}
              {tab.label}
            </button>
          );
        })}
      </div>
      )}

      {/* Tab 1: Macro & Credit */}
      {showMacroCredit && (
        <section className="space-y-4">
          {/* Auto-Computed Macro Regime Summary Banner */}
          {macroRegime && (
            <div className={`flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-xl border ${macroRegime.toneCls}`}>
              <div className="flex items-center gap-2.5">
                <ShieldAlert className="w-4 h-4 shrink-0" />
                <div>
                  <div className="text-xs font-bold">
                    {macroRegime.bullish}/{macroRegime.total} Bullish · {macroRegime.headline}
                  </div>
                  <div className="text-[11px] opacity-80">
                    Real-time synthesis across Treasury curve, HYG/IEF credit spreads, Copper/Gold, USD liquidity, VIX vol, and RUT/SPX breadth
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1.5 text-[11px] font-semibold">
                <span className="px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/35 text-emerald-300 tabular-nums">
                  {macroRegime.bullish} Bullish
                </span>
                <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-500/35 text-amber-300 tabular-nums">
                  {macroRegime.neutral} Neutral
                </span>
                <span className="px-2 py-0.5 rounded bg-rose-500/20 border border-rose-500/35 text-rose-300 tabular-nums">
                  {macroRegime.bearish} Bearish
                </span>
              </div>
            </div>
          )}

          {/* 6-Card Macro & Credit Regime Grid with 30D Sparklines */}
          {data.macro_signals && data.macro_signals.length > 0 ? (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {data.macro_signals.map((sig) => {
                const badgeCls =
                  sig.tone === "bullish"
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : sig.tone === "bearish"
                    ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                    : "bg-amber-500/15 border-amber-500/40 text-amber-300";
                return (
                  <div
                    key={sig.key}
                    className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-200">{sig.name}</span>
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold shrink-0 ${badgeCls}`}>
                        {sig.status}
                      </span>
                    </div>
                    <div className="flex items-end justify-between gap-3">
                      <div>
                        <div className="text-2xl font-bold tabular-nums text-slate-100">
                          {sig.display_value}
                        </div>
                        {sig.chg_1m && (
                          <div className="text-[11px] tabular-nums text-slate-400">{sig.chg_1m}</div>
                        )}
                      </div>
                      <MacroSparkline values={sig.sparkline} tone={sig.tone} />
                    </div>
                    <p className="text-[11px] text-slate-500 leading-snug">{sig.description}</p>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 text-xs text-slate-500">
              Macro liquidity &amp; credit spread signals unavailable.
            </div>
          )}

          {/* Bottom Detail Row: Treasury Yield Curve + 11-Sector Rotation Ladder */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
            {/* US Treasury Yield Curve (3M -> 5Y -> 10Y -> 30Y) */}
            <div className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-100">
                    <InfoTooltip term="yield_curve_10y3m" showIcon>
                      US Treasury Yield Curve
                    </InfoTooltip>
                  </h3>
                  <p className="text-[11px] text-slate-400">Live 3M → 5Y → 10Y → 30Y sovereign curve</p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold tabular-nums">
                  {yieldCurve.spread10y3m != null && (
                    <span
                      className={`px-2 py-0.5 rounded border ${
                        yieldCurve.spread10y3m >= 0
                          ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                          : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                      }`}
                    >
                      10Y–3M: {yieldCurve.spread10y3m >= 0 ? "+" : ""}
                      {(yieldCurve.spread10y3m * 100).toFixed(0)} bps
                    </span>
                  )}
                  {yieldCurve.spread30y5y != null && (
                    <span className="px-2 py-0.5 rounded border bg-slate-800 border-slate-700 text-slate-300">
                      30Y–5Y: {yieldCurve.spread30y5y >= 0 ? "+" : ""}
                      {(yieldCurve.spread30y5y * 100).toFixed(0)} bps
                    </span>
                  )}
                </div>
              </div>

              {yieldCurve.points.length >= 2 ? (
                <>
                  <div className="h-48 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={yieldCurve.points} margin={{ top: 10, right: 14, left: -16, bottom: 0 }}>
                        <defs>
                          <linearGradient id="yieldCurveGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                            <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.02} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                        <XAxis dataKey="tenor" stroke="#94a3b8" fontSize={11} />
                        <YAxis
                          domain={["auto", "auto"]}
                          stroke="#64748b"
                          fontSize={10}
                          tickFormatter={(v) => `${Number(v).toFixed(1)}%`}
                        />
                        <Tooltip
                          formatter={(val: number) => [`${val.toFixed(2)}%`, "Yield"]}
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            border: "1px solid #334155",
                            borderRadius: "8px",
                            fontSize: "11px",
                          }}
                        />
                        <Area
                          type="monotone"
                          dataKey="yieldPct"
                          stroke="#38bdf8"
                          strokeWidth={2.5}
                          fill="url(#yieldCurveGrad)"
                          dot={{ r: 4, fill: "#38bdf8", stroke: "#0f172a", strokeWidth: 2 }}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="grid grid-cols-4 gap-2 pt-2 border-t border-slate-800/80 text-center">
                    {yieldCurve.points.map((pt) => (
                      <div key={pt.tenor} className="bg-slate-900/70 border border-slate-800 rounded-lg py-1.5 px-2">
                        <div className="text-[10px] text-slate-400 font-semibold">{pt.tenor}</div>
                        <div className="text-xs font-bold text-slate-100 tabular-nums">
                          {pt.yieldPct.toFixed(2)}%
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <div className="h-48 flex items-center justify-center text-xs text-slate-500">
                  Treasury yield curve data unavailable.
                </div>
              )}
            </div>

            {/* 11-Sector Rotation Ladder (1M) + Risk-On vs Defensive Spread */}
            <div className="xl:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-100">
                    11-Sector Rotation Ladder (1M)
                  </h3>
                  <p className="text-[11px] text-slate-400">
                    Cyclical vs. defensive leadership across all SPDR sectors
                  </p>
                </div>

                {rotation && (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="text-[11px] text-slate-400 tabular-nums">
                      XLK/XLY {rotation.riskPct >= 0 ? "+" : ""}
                      {rotation.riskPct.toFixed(1)}% vs XLP/XLU {rotation.defPct >= 0 ? "+" : ""}
                      {rotation.defPct.toFixed(1)}%
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold tabular-nums ${
                        rotation.spread >= 1.5
                          ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                          : rotation.spread <= -1.5
                          ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                          : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                      }`}
                    >
                      {rotation.spread >= 0 ? (
                        <TrendingUp className="w-3 h-3" />
                      ) : (
                        <TrendingDown className="w-3 h-3" />
                      )}
                      {rotation.label} ({rotation.spread >= 0 ? "+" : ""}
                      {rotation.spread.toFixed(2)}%)
                    </span>
                  </div>
                )}
              </div>

              {sectorLadder.list.length > 0 ? (
                <div className="space-y-1.5">
                  {sectorLadder.list.map((sec) => {
                    const m1 = (sec.perf_1m ?? 0) * 100;
                    const d1 = sec.change_pct != null ? sec.change_pct * 100 : null;
                    const isRiskOn = RISK_ON_SECTORS.has(sec.display_symbol);
                    const widthPct = Math.max(4, (Math.abs(m1) / sectorLadder.maxAbs) * 100);
                    return (
                      <div
                        key={sec.display_symbol}
                        className="grid grid-cols-12 items-center gap-2 text-xs py-1 px-2 rounded-lg hover:bg-slate-800/40"
                      >
                        <div className="col-span-5 sm:col-span-4 flex items-center gap-2 min-w-0">
                          <span className="font-bold text-slate-100 w-10 shrink-0 tabular-nums">
                            {sec.display_symbol}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase shrink-0 ${
                              isRiskOn
                                ? "bg-cyan-500/15 text-cyan-300"
                                : "bg-amber-500/15 text-amber-300"
                            }`}
                          >
                            {isRiskOn ? "Risk-On" : "Def"}
                          </span>
                          <span className="text-[11px] text-slate-400 truncate hidden sm:inline">
                            {sec.name}
                          </span>
                        </div>

                        <div className="col-span-4 sm:col-span-5 h-2 bg-slate-800/80 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              m1 >= 0 ? "bg-emerald-400" : "bg-rose-400"
                            }`}
                            style={{ width: `${Math.min(100, widthPct)}%` }}
                          />
                        </div>

                        <div className="col-span-3 flex items-center justify-end gap-2 tabular-nums">
                          {d1 != null && (
                            <span
                              className={`text-[10px] hidden sm:inline ${
                                d1 >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
                              }`}
                            >
                              {d1 >= 0 ? "+" : ""}
                              {d1.toFixed(1)}% 1D
                            </span>
                          )}
                          <span
                            className={`font-bold text-xs w-14 text-right ${
                              m1 >= 0 ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            {m1 >= 0 ? "+" : ""}
                            {m1.toFixed(2)}%
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="py-10 text-center text-xs text-slate-500">
                  Sector ETF performance unavailable.
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Tab 2: S&P 500 Breadth */}
      {showBreadth && (
        <section className="space-y-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-100">S&amp;P 500 Watchlist Participation</h2>
              <p className="text-xs text-slate-400">
                Live moving-average breadth, quant signal distribution, and RSI extremes across your {breadth.total} tracked equities
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* % Above 50D SMA */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span className="font-semibold text-slate-200">% Above 50-Day SMA</span>
                <span className="tabular-nums text-[11px]">
                  {breadth.sma50Above}/{breadth.sma50Tot}
                </span>
              </div>
              <div className="text-2xl font-bold tabular-nums text-cyan-300">
                {breadth.pctAbove50 != null ? `${breadth.pctAbove50.toFixed(1)}%` : "—"}
              </div>
              <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
                <div
                  className="h-full bg-cyan-400 rounded-full"
                  style={{ width: `${Math.min(100, Math.max(0, breadth.pctAbove50 ?? 0))}%` }}
                />
              </div>
              <div className="text-[11px] text-slate-500">Short-to-medium trend participation</div>
            </div>

            {/* % Above 200D SMA */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span className="font-semibold text-slate-200">% Above 200-Day SMA</span>
                <span className="tabular-nums text-[11px]">
                  {breadth.sma200Above}/{breadth.sma200Tot}
                </span>
              </div>
              <div className="text-2xl font-bold tabular-nums text-emerald-400">
                {breadth.pctAbove200 != null ? `${breadth.pctAbove200.toFixed(1)}%` : "—"}
              </div>
              <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
                <div
                  className="h-full bg-emerald-400 rounded-full"
                  style={{ width: `${Math.min(100, Math.max(0, breadth.pctAbove200 ?? 0))}%` }}
                />
              </div>
              <div className="text-[11px] text-slate-500">Long-term primary uptrend breadth</div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Quant Signal Tier Breakdown */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-200">Watchlist Signal Tier Distribution</span>
                <span className="text-[11px] text-slate-500 tabular-nums">{tierTotal} rated equities</span>
              </div>

              {tierTotal > 0 ? (
                <>
                  <div className="h-3.5 bg-slate-800 rounded-full overflow-hidden flex">
                    <div
                      className="bg-emerald-500 h-full"
                      style={{ width: `${(breadth.tiers.strongBuy / tierTotal) * 100}%` }}
                      title={`Strong Buy: ${breadth.tiers.strongBuy}`}
                    />
                    <div
                      className="bg-cyan-400 h-full"
                      style={{ width: `${(breadth.tiers.buy / tierTotal) * 100}%` }}
                      title={`Buy: ${breadth.tiers.buy}`}
                    />
                    <div
                      className="bg-amber-400 h-full"
                      style={{ width: `${(breadth.tiers.hold / tierTotal) * 100}%` }}
                      title={`Hold / Watch: ${breadth.tiers.hold}`}
                    />
                    <div
                      className="bg-rose-500 h-full"
                      style={{ width: `${(breadth.tiers.caution / tierTotal) * 100}%` }}
                      title={`Caution: ${breadth.tiers.caution}`}
                    />
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-2.5 py-2">
                      <div className="text-[10px] text-emerald-400 font-semibold">Strong Buy</div>
                      <div className="text-sm font-bold tabular-nums text-slate-100">
                        {breadth.tiers.strongBuy}
                      </div>
                    </div>
                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-2.5 py-2">
                      <div className="text-[10px] text-cyan-400 font-semibold">Buy</div>
                      <div className="text-sm font-bold tabular-nums text-slate-100">
                        {breadth.tiers.buy}
                      </div>
                    </div>
                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-2.5 py-2">
                      <div className="text-[10px] text-amber-400 font-semibold">Hold / Watch</div>
                      <div className="text-sm font-bold tabular-nums text-slate-100">
                        {breadth.tiers.hold}
                      </div>
                    </div>
                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-2.5 py-2">
                      <div className="text-[10px] text-rose-400 font-semibold">Caution</div>
                      <div className="text-sm font-bold tabular-nums text-slate-100">
                        {breadth.tiers.caution}
                      </div>
                    </div>
                  </div>
                </>
              ) : (
                <div className="text-xs text-slate-500">No rated watchlist equities loaded yet.</div>
              )}
            </div>

            {/* RSI Extremes */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-200">RSI-14 Extremes Across Watchlist</span>
                <span className="text-[11px] text-slate-500">Click ticker to inspect</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-emerald-400 font-semibold">Oversold (RSI &lt; 35)</span>
                    <span className="font-bold tabular-nums text-emerald-300">{breadth.oversold.length}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {breadth.oversold.slice(0, 6).map((s) => (
                      <div
                        key={s.symbol}
                        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/35"
                      >
                        <button
                          type="button"
                          onClick={() => onSelectStock(s.symbol)}
                          className="text-emerald-300 hover:underline text-[11px] font-semibold tabular-nums"
                        >
                          {s.symbol} {s.rsi_14?.toFixed(0)}
                        </button>
                        {ownedSymbols?.has(s.symbol) && (
                          <span className="px-1 rounded bg-emerald-500/20 text-emerald-200 text-[8px] font-bold">
                            OWNED
                          </span>
                        )}
                        {onStagePreBuy && onRemovePreBuy && (
                          <PreBuyPillButton
                            compact
                            symbol={s.symbol}
                            item={prebuyMap?.[s.symbol]}
                            onStage={onStagePreBuy}
                            onRemove={onRemovePreBuy}
                          />
                        )}
                      </div>
                    ))}
                    {breadth.oversold.length === 0 && (
                      <span className="text-[11px] text-slate-500">None currently oversold</span>
                    )}
                  </div>
                </div>

                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-amber-400 font-semibold">Overbought (RSI &gt; 70)</span>
                    <span className="font-bold tabular-nums text-amber-300">{breadth.overbought.length}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {breadth.overbought.slice(0, 6).map((s) => (
                      <div
                        key={s.symbol}
                        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/35"
                      >
                        <button
                          type="button"
                          onClick={() => onSelectStock(s.symbol)}
                          className="text-amber-300 hover:underline text-[11px] font-semibold tabular-nums"
                        >
                          {s.symbol} {s.rsi_14?.toFixed(0)}
                        </button>
                        {ownedSymbols?.has(s.symbol) && (
                          <span className="px-1 rounded bg-emerald-500/20 text-emerald-200 text-[8px] font-bold">
                            OWNED
                          </span>
                        )}
                        {onStagePreBuy && onRemovePreBuy && (
                          <PreBuyPillButton
                            compact
                            symbol={s.symbol}
                            item={prebuyMap?.[s.symbol]}
                            onStage={onStagePreBuy}
                            onRemove={onRemovePreBuy}
                          />
                        )}
                      </div>
                    ))}
                    {breadth.overbought.length === 0 && (
                      <span className="text-[11px] text-slate-500">None currently overbought</span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Retail Crowding Radar (Reddit / ApeWisdom) */}
          {retailBuzz?.available && retailBuzz.items.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-violet-400 shrink-0" />
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                    Retail Crowding Radar (Reddit / ApeWisdom)
                  </h3>
                  <span className="text-[10px] text-slate-500">
                    Top {Math.min(10, retailBuzz.items.length)} discussed · contrarian crowding context
                  </span>
                </div>
                {retailBuzz.cached && (
                  <span className="text-[10px] text-slate-500">30m cache</span>
                )}
              </div>
              <div className="flex flex-wrap gap-2">
                {retailBuzz.items.slice(0, 10).map((b) => {
                  const isSurging = b.crowding_level === "Surging Buzz";
                  return (
                    <button
                      key={b.ticker}
                      type="button"
                      onClick={() => onSelectStock(b.ticker)}
                      title={`${b.name}: #${b.rank} · ${b.mentions} mentions · ${b.upvotes} upvotes${
                        b.mention_ratio_24h != null ? ` (${b.mention_ratio_24h.toFixed(1)}x vs 24h ago)` : ""
                      }`}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-[11px] transition ${
                        isSurging
                          ? "bg-amber-500/10 border-amber-500/35 hover:border-amber-400/60 text-amber-100"
                          : "bg-slate-950/75 border-slate-800 hover:border-cyan-500/40 text-slate-200"
                      }`}
                    >
                      <span className="text-[10px] text-slate-500 tabular-nums">#{b.rank}</span>
                      <span className="font-bold">{b.ticker}</span>
                      <span className="text-[10px] text-slate-400 tabular-nums">{b.mentions}</span>
                      {b.mention_ratio_24h != null && b.mention_ratio_24h >= 1.5 && (
                        <span
                          className={`px-1 rounded text-[9px] font-bold tabular-nums ${
                            isSurging ? "bg-amber-500/20 text-amber-200" : "bg-violet-500/20 text-violet-200"
                          }`}
                        >
                          {b.mention_ratio_24h.toFixed(1)}x
                        </span>
                      )}
                      {(b.in_portfolio || ownedSymbols?.has(b.ticker)) && (
                        <span className="px-1 rounded bg-emerald-500/20 text-emerald-200 text-[8px] font-bold">
                          OWNED
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Tab 3: Internals & History */}
      {showInternals && (
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Compact 7-Row Horizontal Breakdown */}
          <div className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-100">7-Factor Index Internals</h2>
              <span className="text-[11px] text-slate-500">
                <InfoTooltip term="fear_greed_index" showIcon>
                  Fear 0 → 100 Greed
                </InfoTooltip>
              </span>
            </div>

            <div className="divide-y divide-slate-800/70">
              {sentiment.indicators.map((ind) => (
                <div key={ind.key} className="py-2.5 first:pt-1 last:pb-1 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-baseline gap-2 min-w-0">
                      <span className="text-xs font-semibold text-slate-100 truncate">{ind.name}</span>
                      <span className="text-[10px] text-slate-500 tabular-nums shrink-0">{ind.weight}%</span>
                    </div>
                    <div className="flex items-baseline gap-2 shrink-0">
                      <span className={`text-[11px] font-semibold ${sentimentTextColor(ind.sentiment)}`}>
                        {ind.sentiment}
                      </span>
                      <span className={`text-sm font-bold tabular-nums w-7 text-right ${sentimentTextColor(ind.sentiment)}`}>
                        {ind.score}
                      </span>
                    </div>
                  </div>

                  <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full ${sentimentBarColor(ind.sentiment)}`}
                      style={{ width: `${Math.min(100, Math.max(0, ind.score))}%` }}
                    />
                  </div>

                  <div className="text-[11px] text-slate-500 truncate">{ind.description}</div>
                </div>
              ))}
            </div>
          </div>

          {/* 30-Day History */}
          <div className="xl:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-100">30-Day History</h2>
              <span className="text-[11px] text-slate-500 tabular-nums">
                {sentiment.history.length} sessions
              </span>
            </div>
            <div className="overflow-x-auto max-h-[460px]">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-[#0d1424]">
                  <tr className="border-b border-slate-800 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    <th className="py-2.5 px-4 text-left">Date</th>
                    <th className="py-2.5 px-3 text-right">Score</th>
                    <th className="py-2.5 px-3 text-left">Sentiment</th>
                    <th className="py-2.5 px-3 text-right">Breadth</th>
                    <th className="py-2.5 px-3 text-right">Highs/Lows</th>
                    <th className="py-2.5 px-3 text-right">Momentum</th>
                    <th className="py-2.5 px-4 text-right">Volatility</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {sentiment.history.map((row, idx) => (
                    <tr key={`${row.date}-${idx}`} className="hover:bg-slate-800/35">
                      <td className="py-2 px-4 text-slate-300 font-medium whitespace-nowrap">{row.date}</td>
                      <td className={`py-2 px-3 text-right tabular-nums font-bold ${sentimentTextColor(row.sentiment)}`}>
                        {row.score}
                      </td>
                      <td className={`py-2 px-3 font-medium whitespace-nowrap ${sentimentTextColor(row.sentiment)}`}>
                        {row.sentiment}
                      </td>
                      <td className="py-2 px-3 text-right tabular-nums text-slate-300">{row.breadth}</td>
                      <td className="py-2 px-3 text-right tabular-nums text-slate-300">{row.highs_lows}</td>
                      <td className="py-2 px-3 text-right tabular-nums text-slate-300">{row.momentum}</td>
                      <td className="py-2 px-4 text-right tabular-nums text-slate-300">{row.volatility}</td>
                    </tr>
                  ))}
                  {sentiment.history.length === 0 && (
                    <tr>
                      <td colSpan={7} className="py-8 text-center text-slate-500">
                        No historical sentiment data available.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}
    </div>
  );
};
