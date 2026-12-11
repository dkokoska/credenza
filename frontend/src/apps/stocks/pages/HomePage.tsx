import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Bell,
  Briefcase,
  Calendar,
  ChevronDown,
  ChevronUp,
  Cpu,
  ExternalLink,
  Gauge,
  Globe,
  LayoutDashboard,
  Newspaper,
  Sparkles,
  X,
  Youtube,
} from "lucide-react";
import { api } from "../api";
import { daysUntil } from "../components/CatalystsPanel";
import { MorningBriefCard } from "../components/MorningBriefCard";
import { sentimentTextColor } from "../components/SentimentGauge";
import { TacticalSignalsPanel } from "../components/TacticalSignalsPanel";
import type { StockTab } from "../StocksApp";
import type {
  LocalWatchlistDigestResponse,
  MarketsOverviewResponse,
  NewsDigestResponse,
  NewsFeedResponse,
  PortfolioSummaryResponse,
  PreBuyItem,
  PreBuyStage,
  StockAlertsResponse,
  StockSummary,
  TacticalSignalsResponse,
  YouTubeAnalysis,
} from "../types";
import { fmtNum, fmtPct, fmtPrice, scoreTextColor, tierStyle } from "../utils/format";
import { computeStockBubbles } from "../utils/signals";

interface Props {
  stocks: StockSummary[];
  ownedSymbols: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  alerts?: StockAlertsResponse | null;
  refreshVersion?: number;
  portfolioVersion?: number;
  onSelectStock: (symbol: string) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => void;
  onStageAndAutoPlan?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onNavigate: (tab: StockTab) => void;
  onDismissAlert?: (alertId: string) => void;
}

function fmtSignedMoney(val: number): string {
  const sign = val >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(val).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  })}`;
}

function timeAgoLabel(iso?: string | null): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const diffMin = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) return `${diffHrs}h ago`;
  return `${Math.floor(diffHrs / 24)}d ago`;
}

function getGlobalSessions(): { region: string; short: string; open: boolean }[] {
  const now = new Date();
  const day = now.getUTCDay();
  const isWeekday = day >= 1 && day <= 5;
  const mins = now.getUTCHours() * 60 + now.getUTCMinutes();
  return [
    {
      region: "US (NYSE/Nasdaq)",
      short: "US",
      open: isWeekday && mins >= 14 * 60 + 30 && mins < 21 * 60,
    },
    {
      region: "Europe (LSE/Xetra)",
      short: "EU",
      open: isWeekday && mins >= 7 * 60 && mins < 15 * 60 + 30,
    },
    {
      region: "Asia (TSE/HKEX)",
      short: "Asia",
      open: isWeekday && mins >= 0 && mins < 7 * 60,
    },
  ];
}

function stanceBadge(stance: string): string {
  switch (stance) {
    case "Bullish":
      return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
    case "Bearish":
      return "bg-rose-500/15 border-rose-500/35 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/35 text-amber-300";
  }
}

export const HomePage: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap = {},
  alerts = null,
  refreshVersion = 0,
  portfolioVersion = 0,
  onSelectStock,
  onStagePreBuy,
  onStageAndAutoPlan,
  onNavigate,
  onDismissAlert,
}) => {
  const [portfolio, setPortfolio] = useState<PortfolioSummaryResponse | null>(null);
  const [markets, setMarkets] = useState<MarketsOverviewResponse | null>(null);
  const [tacticalSignals, setTacticalSignals] = useState<TacticalSignalsResponse | null>(null);
  const [news, setNews] = useState<NewsFeedResponse | null>(null);
  const [newsDigest, setNewsDigest] = useState<NewsDigestResponse | null>(null);
  const [localDigest, setLocalDigest] = useState<LocalWatchlistDigestResponse | null>(null);
  const [morningBriefCollapsed, setMorningBriefCollapsed] = useState(true);
  const [localDigestCollapsed, setLocalDigestCollapsed] = useState(true);
  const [localDigestLoading, setLocalDigestLoading] = useState(false);
  const [localDigestErr, setLocalDigestErr] = useState<string | null>(null);
  const [ytAnalyses, setYtAnalyses] = useState<YouTubeAnalysis[]>([]);
  const [alertsExpanded, setAlertsExpanded] = useState(false);
  const [ideaTab, setIdeaTab] = useState<"strong_buys" | "earnings">("strong_buys");
  const [intelTab, setIntelTab] = useState<"headlines" | "videos">("headlines");
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getPortfolio().catch(() => null),
      api.getMarketsOverview(false).catch(() => null),
      api.getTacticalSignals({ limit: 40 }).catch(() => null),
      api.getNews(false).catch(() => null),
      api.getCachedNewsDigest().catch(() => null),
      api.getCachedLocalWatchlistDigest().catch(() => null),
      api.getYouTubeAnalyses().catch(() => [] as YouTubeAnalysis[]),
    ])
      .then(([p, m, ts, n, d, ld, yt]) => {
        if (!active) return;
        setPortfolio(p);
        setMarkets(m);
        setTacticalSignals(ts);
        setNews(n);
        setNewsDigest(d);
        setLocalDigest(ld);
        setYtAnalyses(yt);
      })
      .finally(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
    };
  }, [refreshVersion, portfolioVersion]);

  const sessions = useMemo(() => getGlobalSessions(), []);

  const screenerPulse = useMemo(() => {
    let strongBuy = 0;
    let squeeze = 0;
    let deepGarp = 0;
    let rsLeaders = 0;
    const upgrades: StockSummary[] = [];

    for (const s of stocks) {
      if (s.signal_tier === "Strong Buy") strongBuy++;
      if (s.bb_squeeze === 1) squeeze++;
      if (
        s.peg_fwd != null &&
        s.peg_fwd > 0 &&
        s.peg_fwd < 0.8 &&
        s.eps_growth_fwd != null &&
        s.eps_growth_fwd >= 0.15
      ) {
        deepGarp++;
      }
      if (s.rs_vs_spy_3m != null && s.rs_vs_spy_3m >= 0.05) rsLeaders++;
      if ((s.score_delta_7d ?? 0) >= 2.0) upgrades.push(s);
    }

    upgrades.sort((a, b) => (b.score_delta_7d ?? 0) - (a.score_delta_7d ?? 0));

    const topStrongBuys = stocks
      .filter((s) => s.signal_tier === "Strong Buy" && s.composite_score != null)
      .sort((a, b) => (b.composite_score ?? 0) - (a.composite_score ?? 0))
      .slice(0, 5);

    return {
      total: stocks.length,
      strongBuy,
      squeeze,
      deepGarp,
      rsLeaders,
      upgrades: upgrades.slice(0, 6),
      topStrongBuys,
    };
  }, [stocks]);

  const upcomingEarnings = useMemo(() => {
    const list: { stock: StockSummary; days: number; owned: boolean }[] = [];
    for (const s of stocks) {
      if (!s.next_earnings_date) continue;
      const d = daysUntil(s.next_earnings_date);
      if (d !== null && d >= 0 && d <= 14) {
        list.push({ stock: s, days: d, owned: ownedSymbols.has(s.symbol) });
      }
    }
    list.sort((a, b) => {
      if (a.owned !== b.owned) return a.owned ? -1 : 1;
      if (a.days !== b.days) return a.days - b.days;
      return (b.stock.composite_score ?? 0) - (a.stock.composite_score ?? 0);
    });
    return list.slice(0, 7);
  }, [stocks, ownedSymbols]);

  const macroBullCount = useMemo(() => {
    const sigs = markets?.macro_signals ?? [];
    const bull = sigs.filter((s) => s.tone === "bullish").length;
    return { bull, total: sigs.length };
  }, [markets?.macro_signals]);

  const sentiment1wDelta = useMemo(() => {
    const hist = markets?.sentiment.history ?? [];
    if (hist.length < 2) return null;
    const idx = Math.min(5, hist.length - 1);
    return hist[0].score - hist[idx].score;
  }, [markets?.sentiment.history]);

  const keyMarkets = useMemo(() => {
    const idx = markets?.indices ?? [];
    const wanted = ["SPX", "IXIC", "VIX", "US10Y"];
    return wanted
      .map((sym) => idx.find((i) => i.display_symbol === sym))
      .filter((x): x is NonNullable<typeof x> => Boolean(x));
  }, [markets?.indices]);

  const topHeadlines = useMemo(() => {
    return (news?.articles ?? []).slice(0, 5);
  }, [news?.articles]);

  const topVideos = useMemo(() => {
    return ytAnalyses.slice(0, 3);
  }, [ytAnalyses]);

  const handleRunLocalDigest = async () => {
    setLocalDigestLoading(true);
    setLocalDigestErr(null);
    try {
      const res = await api.generateLocalWatchlistDigest(true);
      setLocalDigest(res);
      setLocalDigestCollapsed(false);
    } catch (err) {
      setLocalDigestErr(err instanceof Error ? err.message : "Local watchlist sweep failed");
    } finally {
      setLocalDigestLoading(false);
    }
  };

  const visibleAlerts = alerts
    ? alertsExpanded
      ? alerts.alerts
      : alerts.alerts.slice(0, 3)
    : [];

  return (
    <div className="space-y-4">
      {/* Row 1: Slim Active Triggers Strip */}
      {alerts && alerts.alerts.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
              <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
                <Bell className="w-3.5 h-3.5 text-amber-400" />
                Alerts ({alerts.total_count})
              </span>
              {alerts.critical_count > 0 && (
                <span className="text-rose-300 font-medium">{alerts.critical_count} critical</span>
              )}
              {alerts.warning_count > 0 && (
                <span className="text-amber-300 font-medium">{alerts.warning_count} warning</span>
              )}
              {alerts.opportunity_count > 0 && (
                <span className="text-emerald-300 font-medium">{alerts.opportunity_count} setups</span>
              )}
            </div>

            {alerts.alerts.length > 3 && (
              <button
                type="button"
                onClick={() => setAlertsExpanded((v) => !v)}
                className="text-[11px] text-cyan-400 hover:text-cyan-300 font-medium"
              >
                {alertsExpanded ? "Show top 3" : `Show all (${alerts.alerts.length})`}
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
            {visibleAlerts.map((a) => {
              const accent =
                a.severity === "critical"
                  ? "border-l-rose-400"
                  : a.severity === "warning"
                  ? "border-l-amber-400"
                  : "border-l-emerald-400";
              return (
                <div
                  key={a.id}
                  className={`flex items-center gap-2 px-3 py-2 rounded-lg bg-[#0d1424] border border-slate-800 border-l-2 ${accent} text-xs hover:border-slate-700 transition`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      if (
                        a.action_tab === "portfolio" ||
                        a.action_tab === "prebuy" ||
                        a.action_tab === "news" ||
                        a.action_tab === "youtube"
                      ) {
                        onNavigate(a.action_tab);
                      } else {
                        onSelectStock(a.symbol);
                      }
                    }}
                    className="flex-1 min-w-0 text-left"
                  >
                    <div className="font-semibold text-slate-100 truncate">{a.title}</div>
                    <div className="text-[11px] text-slate-400 truncate">{a.detail}</div>
                  </button>
                  {onDismissAlert && (
                    <button
                      type="button"
                      onClick={() => onDismissAlert(a.id)}
                      className="p-0.5 text-slate-500 hover:text-slate-200 shrink-0"
                      title="Dismiss for today"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Row 2: 4-Card Executive Pulse Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        {/* Card 1: Portfolio */}
        <button
          type="button"
          onClick={() => onNavigate("portfolio")}
          className="text-left bg-[#0d1424] hover:bg-slate-900/90 border border-slate-800 hover:border-cyan-500/40 rounded-xl p-4 space-y-2 transition group"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
              <Briefcase className="w-3.5 h-3.5 text-cyan-400" />
              Portfolio
            </span>
            <ArrowRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 transition" />
          </div>
          {portfolio && (portfolio.holdings.length > 0 || portfolio.cash > 0) ? (
            <>
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-xl font-bold tabular-nums text-slate-100">
                  {fmtMoney(portfolio.total_value)}
                </span>
                <span
                  className={`text-xs font-semibold tabular-nums ${
                    portfolio.day_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {fmtSignedMoney(portfolio.day_pnl)} {portfolio.prepre_rollover ? "Prior 1D" : "1D"}
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px] text-slate-400 tabular-nums">
                <span>
                  Total:{" "}
                  <strong
                    className={
                      portfolio.total_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                    }
                  >
                    {fmtPct(portfolio.total_pnl_pct, true)}
                  </strong>
                </span>
                <span>
                  Wt Score:{" "}
                  <strong className={scoreTextColor(portfolio.weighted_score)}>
                    {portfolio.weighted_score?.toFixed(1) ?? "—"}
                  </strong>
                </span>
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-500 pt-1">
              {!loaded
                ? "Loading portfolio summary..."
                : portfolio === null
                ? "Portfolio unavailable"
                : "No holdings yet — click to add positions or cash balance"}
            </div>
          )}
        </button>

        {/* Card 2: Sentiment & Macro */}
        <button
          type="button"
          onClick={() => onNavigate("sentiment")}
          className="text-left bg-[#0d1424] hover:bg-slate-900/90 border border-slate-800 hover:border-cyan-500/40 rounded-xl p-4 space-y-2 transition group"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
              <Gauge className="w-3.5 h-3.5 text-cyan-400" />
              Sentiment &amp; Macro
            </span>
            <ArrowRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 transition" />
          </div>
          {markets ? (
            <>
              <div className="flex items-baseline justify-between gap-2">
                <div className="flex items-baseline gap-2">
                  <span
                    className={`text-xl font-bold tabular-nums ${sentimentTextColor(
                      markets.sentiment.sentiment
                    )}`}
                  >
                    {markets.sentiment.score}
                  </span>
                  <span
                    className={`text-xs font-semibold ${sentimentTextColor(
                      markets.sentiment.sentiment
                    )}`}
                  >
                    {markets.sentiment.sentiment}
                  </span>
                </div>
                {sentiment1wDelta != null && (
                  <span
                    className={`text-[11px] font-semibold tabular-nums ${
                      sentiment1wDelta >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    1W: {sentiment1wDelta > 0 ? `+${sentiment1wDelta}` : sentiment1wDelta}
                  </span>
                )}
              </div>
              <div className="text-[11px] text-slate-400 tabular-nums">
                Macro Regime:{" "}
                <strong className="text-slate-200">
                  {macroBullCount.total > 0
                    ? `${macroBullCount.bull}/${macroBullCount.total} Bullish`
                    : "7-Factor Internals"}
                </strong>
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-500 pt-1">
              {loaded ? "Sentiment internals unavailable" : "Loading sentiment internals..."}
            </div>
          )}
        </button>

        {/* Card 3: Global Markets */}
        <button
          type="button"
          onClick={() => onNavigate("markets")}
          className="text-left bg-[#0d1424] hover:bg-slate-900/90 border border-slate-800 hover:border-cyan-500/40 rounded-xl p-4 space-y-2 transition group"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
              <Globe className="w-3.5 h-3.5 text-cyan-400" />
              Global Markets
            </span>
            <div className="flex items-center gap-1.5">
              {sessions.map((s) => (
                <span
                  key={s.short}
                  title={`${s.region}: ${s.open ? "Open" : "Closed"}`}
                  className="inline-flex items-center gap-1 text-[10px] text-slate-400"
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      s.open ? "bg-emerald-400" : "bg-slate-600"
                    }`}
                  />
                  {s.short}
                </span>
              ))}
              <ArrowRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 transition ml-0.5" />
            </div>
          </div>
          {keyMarkets.length > 0 ? (
            <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs tabular-nums">
              {keyMarkets.map((m) => {
                const up = (m.change_pct ?? 0) >= 0;
                return (
                  <div key={m.display_symbol} className="flex items-center justify-between">
                    <span className="text-slate-400 text-[11px]">{m.display_symbol}</span>
                    <span
                      className={`font-semibold text-[11px] ${
                        up ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtPct(m.change_pct, true)}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-500 pt-1">
              {loaded ? "Market quotes unavailable" : "Loading market quotes..."}
            </div>
          )}
        </button>

        {/* Card 4: Screening Room Pulse */}
        <button
          type="button"
          onClick={() => onNavigate("dashboard")}
          className="text-left bg-[#0d1424] hover:bg-slate-900/90 border border-slate-800 hover:border-cyan-500/40 rounded-xl p-4 space-y-2 transition group"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
              <LayoutDashboard className="w-3.5 h-3.5 text-cyan-400" />
              Screening Room
            </span>
            <ArrowRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 transition" />
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-xl font-bold tabular-nums text-emerald-400">
              {screenerPulse.strongBuy} Strong Buys
            </span>
            <span className="text-[11px] text-slate-400 tabular-nums">
              {screenerPulse.total} tracked
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-slate-400 tabular-nums">
            <span>
              <strong className="text-violet-300">{screenerPulse.squeeze}</strong> Squeeze
            </span>
            <span>·</span>
            <span>
              <strong className="text-emerald-300">{screenerPulse.deepGarp}</strong> Deep GARP
            </span>
            <span>·</span>
            <span>
              <strong className="text-cyan-300">{screenerPulse.rsLeaders}</strong> RS
            </span>
          </div>
        </button>
      </div>

      {/* Row 3: Centerpiece Tactical Horizon + Bargain Radar */}
      <TacticalSignalsPanel
        data={tacticalSignals}
        prebuyMap={prebuyMap}
        onSelectStock={onSelectStock}
        onStagePreBuy={onStagePreBuy}
        onStageAndAutoPlan={onStageAndAutoPlan}
      />

      {/* Row 4: Unified 2-Column AI Briefings Strip */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <div className={!morningBriefCollapsed ? "lg:col-span-2" : ""}>
          <MorningBriefCard
            onSelectStock={onSelectStock}
            collapsed={morningBriefCollapsed}
            onToggleCollapsed={() => setMorningBriefCollapsed((c) => !c)}
          />
        </div>

        <div
          className={`bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 ${
            !localDigestCollapsed ? "lg:col-span-2" : ""
          }`}
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0 flex-1">
              <Cpu className="w-4 h-4 text-emerald-400 shrink-0" />
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-100">
                    Local Watchlist Sweep
                  </span>
                  {localDigest && (
                    <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-mono text-emerald-300">
                      {localDigest.tickers_scanned} scanned · {localDigest.model_used}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-300 truncate">
                  {localDigest
                    ? localDigest.headline
                    : "Scan watchlist quant scores, earnings & cached SEC filings on local GPU"}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                disabled={localDigestLoading}
                onClick={() => void handleRunLocalDigest()}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[11px] font-semibold text-emerald-300 disabled:opacity-50 transition"
              >
                <Cpu className={`w-3.5 h-3.5 ${localDigestLoading ? "animate-spin" : ""}`} />
                {localDigestLoading ? "Sweeping..." : localDigest ? "Refresh" : "Run Sweep"}
              </button>
              {localDigest && (
                <button
                  type="button"
                  onClick={() => setLocalDigestCollapsed((c) => !c)}
                  className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
                  title={localDigestCollapsed ? "Expand local digest" : "Collapse local digest"}
                >
                  {localDigestCollapsed ? (
                    <ChevronDown className="w-3.5 h-3.5" />
                  ) : (
                    <ChevronUp className="w-3.5 h-3.5" />
                  )}
                </button>
              )}
            </div>
          </div>

          {localDigestErr && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {localDigestErr}
            </div>
          )}

          {localDigest && !localDigestCollapsed && (
            <div className="space-y-2.5 pt-1 border-t border-slate-800/80">
              {localDigest.ticker_signals.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2">
                  {localDigest.ticker_signals.slice(0, 8).map((sig) => (
                    <button
                      key={sig.symbol}
                      type="button"
                      onClick={() => onSelectStock(sig.symbol)}
                      className="text-left bg-slate-950/60 hover:bg-slate-900 border border-slate-800 rounded-lg p-2.5 space-y-1 transition"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-cyan-300">{sig.symbol}</span>
                        <span
                          className={`px-1.5 py-0.2 rounded border text-[10px] font-semibold ${stanceBadge(
                            sig.stance
                          )}`}
                        >
                          {sig.stance}
                        </span>
                      </div>
                      {sig.catalyst && (
                        <div className="text-[11px] text-emerald-300/90 truncate">{sig.catalyst}</div>
                      )}
                      <div className="text-[11px] text-slate-400 line-clamp-2">{sig.summary}</div>
                      {sig.risk_flag && (
                        <div className="text-[10px] text-amber-300/90 truncate">Risk: {sig.risk_flag}</div>
                      )}
                    </button>
                  ))}
                </div>
              )}
              {localDigest.top_action_items.length > 0 && (
                <div className="flex flex-wrap gap-2 text-[11px] text-slate-300 pt-1">
                  {localDigest.top_action_items.map((item, idx) => (
                    <span
                      key={idx}
                      className="px-2.5 py-1 rounded-md bg-slate-950/70 border border-slate-800"
                    >
                      • {item}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Row 5: Consolidated Bottom Intelligence Deck */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left: Opportunities & Catalysts */}
        <section className="xl:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1 bg-slate-950/70 p-0.5 rounded-lg border border-slate-800">
              <button
                type="button"
                onClick={() => setIdeaTab("strong_buys")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold transition ${
                  ideaTab === "strong_buys"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <Sparkles className="w-3.5 h-3.5 text-emerald-400" />
                Strong Buys
              </button>
              <button
                type="button"
                onClick={() => setIdeaTab("earnings")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold transition ${
                  ideaTab === "earnings"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <Calendar className="w-3.5 h-3.5 text-amber-400" />
                Earnings 14D ({upcomingEarnings.length})
              </button>
            </div>

            <button
              type="button"
              onClick={() => onNavigate("dashboard")}
              className="inline-flex items-center gap-1 text-[11px] text-cyan-400 hover:text-cyan-300 font-medium"
            >
              Screening Room <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          {ideaTab === "strong_buys" ? (
            <>
              {screenerPulse.upgrades.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pb-2 border-b border-slate-800/80">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400 mr-1">
                    7D Upgrades:
                  </span>
                  {screenerPulse.upgrades.map((s) => (
                    <button
                      key={s.symbol}
                      type="button"
                      onClick={() => onSelectStock(s.symbol)}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-emerald-500/30 text-[11px] transition"
                    >
                      <span className="font-bold text-slate-100">{s.symbol}</span>
                      <span className="text-emerald-400 font-semibold tabular-nums">
                        +{(s.score_delta_7d ?? 0).toFixed(1)}
                      </span>
                    </button>
                  ))}
                </div>
              )}

              <div className="divide-y divide-slate-800/70">
                {screenerPulse.topStrongBuys.map((s) => {
                  const bubbles = computeStockBubbles(s).slice(0, 2);
                  const up = (s.change_pct ?? 0) >= 0;
                  return (
                    <div
                      key={s.symbol}
                      onClick={() => onSelectStock(s.symbol)}
                      className="py-2.5 flex flex-wrap sm:flex-nowrap items-center justify-between gap-2.5 cursor-pointer hover:bg-slate-800/35 px-2 -mx-2 rounded-lg transition"
                    >
                      <div className="flex items-center gap-2.5 min-w-0 flex-1">
                        <span className="text-sm font-bold text-cyan-300 w-14 shrink-0">
                          {s.symbol}
                        </span>
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="text-xs text-slate-200 font-medium truncate">
                              {s.name ?? s.symbol}
                            </span>
                            {ownedSymbols.has(s.symbol) && (
                              <span className="px-1.5 py-0.2 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-[9px] font-bold shrink-0">
                                OWNED
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-500 truncate">{s.sector}</div>
                        </div>
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        {bubbles.map((b) => (
                          <span
                            key={b.id}
                            title={b.title}
                            className={`px-1.5 py-0.5 rounded border text-[9px] font-bold whitespace-nowrap ${b.cls}`}
                          >
                            {b.label}
                          </span>
                        ))}
                      </div>

                      <div className="flex items-center gap-3 text-xs tabular-nums shrink-0">
                        <div className="text-right">
                          <div className="font-semibold text-slate-100">{fmtPrice(s.price)}</div>
                          <div className={`text-[10px] ${up ? "text-emerald-400" : "text-rose-400"}`}>
                            {fmtPct(s.change_pct, true)}
                          </div>
                        </div>
                        <div className="px-2 py-1 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-bold">
                          {fmtNum(s.composite_score, 1)}
                        </div>
                      </div>
                    </div>
                  );
                })}
                {screenerPulse.topStrongBuys.length === 0 && (
                  <div className="py-6 text-center text-xs text-slate-500">
                    No Strong Buy stocks loaded yet.
                  </div>
                )}
              </div>
            </>
          ) : upcomingEarnings.length > 0 ? (
            <div className="divide-y divide-slate-800/70">
              {upcomingEarnings.map(({ stock: s, days, owned }) => (
                <div
                  key={s.symbol}
                  onClick={() => onSelectStock(s.symbol)}
                  className="py-2.5 flex items-center justify-between gap-2 cursor-pointer hover:bg-slate-800/35 px-2 -mx-2 rounded-lg transition text-xs"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-bold text-slate-100 w-12 shrink-0">{s.symbol}</span>
                    {owned && (
                      <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[9px] font-bold shrink-0">
                        OWNED
                      </span>
                    )}
                    <span className="text-slate-400 truncate text-[11px]">{s.name}</span>
                  </div>

                  <div className="flex items-center gap-2 shrink-0 tabular-nums">
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${tierStyle(
                        s.signal_tier
                      )}`}
                    >
                      {s.composite_score != null ? s.composite_score.toFixed(0) : "—"}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[10px] font-bold">
                      {days === 0 ? "Today" : `${days}d`}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-slate-500">
              No watchlist earnings scheduled within the next 14 days.
            </div>
          )}
        </section>

        {/* Right: Market Intelligence (Headlines & Analyst Videos) */}
        <section className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1 bg-slate-950/70 p-0.5 rounded-lg border border-slate-800">
              <button
                type="button"
                onClick={() => setIntelTab("headlines")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold transition ${
                  intelTab === "headlines"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <Newspaper className="w-3.5 h-3.5 text-amber-400" />
                Headlines
                {newsDigest && (
                  <span
                    className={`px-1.5 py-0.2 rounded border text-[9.5px] font-bold ${stanceBadge(
                      newsDigest.tone === "Mixed" ? "Neutral" : newsDigest.tone
                    )}`}
                  >
                    {newsDigest.tone}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => setIntelTab("videos")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold transition ${
                  intelTab === "videos"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <Youtube className="w-3.5 h-3.5 text-rose-400" />
                Videos ({topVideos.length})
              </button>
            </div>

            <button
              type="button"
              onClick={() => onNavigate(intelTab === "headlines" ? "news" : "youtube")}
              className="inline-flex items-center gap-1 text-[11px] text-cyan-400 hover:text-cyan-300 font-medium"
            >
              {intelTab === "headlines" ? "All News" : "Video Zone"} <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          {intelTab === "headlines" ? (
            topHeadlines.length > 0 ? (
              <div className="divide-y divide-slate-800/70">
                {topHeadlines.map((art, i) => {
                  const isOwned = art.tickers.some((t) => ownedSymbols.has(t));
                  const ago = timeAgoLabel(art.published_at);
                  return (
                    <div key={`${art.link}-${i}`} className="py-2.5 space-y-1">
                      <a
                        href={art.link}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs font-medium text-slate-100 hover:text-cyan-300 leading-snug inline-flex items-start gap-1"
                      >
                        <span>{art.title}</span>
                        <ExternalLink className="w-3 h-3 text-slate-500 shrink-0 mt-0.5" />
                      </a>
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-500">
                        <span className="font-semibold text-slate-400">{art.publisher}</span>
                        {ago && <span>· {ago}</span>}
                        {isOwned && (
                          <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[9px] font-bold">
                            PORTFOLIO
                          </span>
                        )}
                        {art.tickers.slice(0, 4).map((t) => (
                          <button
                            key={t}
                            type="button"
                            onClick={() => onSelectStock(t)}
                            className="px-1.5 py-0.2 rounded bg-slate-800 hover:bg-cyan-500/20 text-cyan-300 font-semibold"
                          >
                            {t}
                          </button>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center text-xs text-slate-500">
                {loaded ? "No headlines available." : "Loading multi-source headlines..."}
              </div>
            )
          ) : topVideos.length > 0 ? (
            <div className="space-y-2.5">
              {topVideos.map((v) => (
                <div
                  key={v.video_id}
                  className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold text-slate-400 truncate">
                      {v.channel_name || "YouTube"}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold shrink-0 ${stanceBadge(
                        v.stance
                      )}`}
                    >
                      {v.stance}
                    </span>
                  </div>
                  <a
                    href={v.video_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="block text-xs font-semibold text-slate-100 hover:text-cyan-300 line-clamp-1"
                  >
                    {v.title}
                  </a>
                  <p className="text-[11px] text-slate-400 line-clamp-2 leading-relaxed">
                    {v.summary}
                  </p>
                  {v.tickers.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {v.tickers.slice(0, 5).map((t) => (
                        <button
                          key={t}
                          type="button"
                          onClick={() => onSelectStock(t)}
                          className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-cyan-500/20 text-[10px] font-semibold text-cyan-300"
                        >
                          {t}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-slate-500">
              No analyzed videos yet — analyze a video in Video Zone to surface AI theses here.
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
