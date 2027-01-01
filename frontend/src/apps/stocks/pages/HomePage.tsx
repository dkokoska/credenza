import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  Bookmark,
  BookOpen,
  Briefcase,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  LayoutDashboard,
  Palette,
  ShieldAlert,
  Sparkles,
  Target,
  Upload,
  X,
} from "lucide-react";
import { api } from "../api";
import { InfoTooltip } from "../components/InfoTooltip";
import { MorningBriefCard } from "../components/MorningBriefCard";
import { sentimentTextColor } from "../components/SentimentGauge";
import { TacticalSignalsDrawer } from "../components/TacticalSignalsPanel";
import type { StockTab } from "../StocksApp";
import type {
  LocalWatchlistDigestResponse,
  MacroHorizonResponse,
  MarketsOverviewResponse,
  MetisPortfolioHomeSummary,
  PortfolioSummaryResponse,
  PreBuyItem,
  PreBuyStage,
  StockAlertsResponse,
  StockSummary,
  TacticalSignalsResponse,
} from "../types";
import { fmtPct, fmtPrice, scoreTextColor } from "../utils/format";
import { evaluateHoldingStance, type HoldingStance } from "../utils/portfolioStance";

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
  onOpenPlaybook?: () => void;
  onOpenPreBuyRanker?: () => void;
  onOpenMacroHorizon?: () => void;
  onOpenPtBuilder?: (symbol: string) => void;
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

function fmtCompactUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2).replace(/\.00$/, "")}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  return `${sign}$${Math.round(abs).toLocaleString("en-US")}`;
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

function stanceBadgeCls(tone: HoldingStance["tone"]): string {
  if (tone === "rose") return "bg-rose-500/15 border-rose-500/45 text-rose-300";
  if (tone === "amber") return "bg-amber-500/15 border-amber-500/45 text-amber-300";
  if (tone === "cyan") return "bg-cyan-500/15 border-cyan-500/45 text-cyan-300";
  if (tone === "emerald") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  return "bg-slate-800/80 border-slate-700 text-slate-300";
}

function shortStageLabel(stage: string): string {
  if (stage === "ready") return "Ready";
  if (stage === "pullback") return "Pullback";
  return "Research";
}

export const HomePage: React.FC<Props> = ({
  stocks,
  prebuyMap,
  refreshVersion = 0,
  portfolioVersion = 0,
  onSelectStock,
  onNavigate,
  onOpenPlaybook,
  onOpenPreBuyRanker,
  onOpenMacroHorizon,
  onOpenPtBuilder,
}) => {
  const [portfolio, setPortfolio] = useState<PortfolioSummaryResponse | null>(null);
  const [markets, setMarkets] = useState<MarketsOverviewResponse | null>(null);
  const [tacticalSignals, setTacticalSignals] = useState<TacticalSignalsResponse | null>(null);
  const [macroHorizon, setMacroHorizon] = useState<MacroHorizonResponse | null>(null);
  const [localDigest, setLocalDigest] = useState<LocalWatchlistDigestResponse | null>(null);
  const [metisBook, setMetisBook] = useState<MetisPortfolioHomeSummary | null>(null);
  const [morningBriefCollapsed, setMorningBriefCollapsed] = useState<boolean>(() => {
    try {
      const raw = localStorage.getItem("alpha_home_brief_collapsed_v1");
      return raw === null ? true : raw === "1";
    } catch {
      return true;
    }
  });
  const [localDigestLoading, setLocalDigestLoading] = useState(false);
  const [localDigestErr, setLocalDigestErr] = useState<string | null>(null);
  const [onboardingDismissed, setOnboardingDismissed] = useState<boolean>(() => {
    try {
      return localStorage.getItem("alpha_onboarding_dismissed") === "1";
    } catch {
      return false;
    }
  });
  const [tacticalSignalsOpen, setTacticalSignalsOpen] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getPortfolio(true).catch(() => api.getPortfolio(false).catch(() => null)),
      api.getMarketsOverview(false).catch(() => null),
      api.getTacticalSignals({ limit: 5 }).catch(() => null),
      api.getCachedLocalWatchlistDigest().catch(() => null),
      api.getMacroHorizon(false).catch(() => null),
      api.getMetisPortfolioSummary().catch(() => null),
    ])
      .then(([p, m, ts, ld, mh, mb]) => {
        if (!active) return;
        setPortfolio(p);
        setMarkets(m);
        setTacticalSignals(ts);
        setLocalDigest(ld);
        setMacroHorizon(mh);
        setMetisBook(mb);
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
    for (const s of stocks) {
      if (s.signal_tier === "Strong Buy") strongBuy++;
    }
    return {
      total: stocks.length,
      strongBuy,
    };
  }, [stocks]);

  const sentiment1wDelta = useMemo(() => {
    const hist = markets?.sentiment.history ?? [];
    if (hist.length < 2) return null;
    const idx = Math.min(5, hist.length - 1);
    return hist[0].score - hist[idx].score;
  }, [markets?.sentiment.history]);

  // Live Rates & Vol (no duplicate SPX / IXIC from top ticker bar)
  const ratesAndVol = useMemo(() => {
    const indices = markets?.indices ?? [];
    const fxRates = markets?.fx_rates ?? [];
    const vix = indices.find((i) => i.display_symbol === "VIX") ?? null;
    const us10y =
      fxRates.find((i) => i.display_symbol === "US10Y") ??
      indices.find((i) => i.display_symbol === "US10Y") ??
      null;
    return { vix, us10y };
  }, [markets?.indices, markets?.fx_rates]);

  // Portfolio Attention + Today's Movers
  const portfolioRadar = useMemo(() => {
    const holdings = portfolio?.holdings ?? [];
    const totalVal = portfolio?.total_value ?? 0;
    const evaluated = holdings.map((h) => ({
      holding: h,
      stance: evaluateHoldingStance(h, totalVal),
    }));
    const actionItems = evaluated
      .filter((x) => x.stance.bucket === "action")
      .sort((a, b) => b.stance.priority - a.stance.priority);

    const byMove = [...holdings]
      .map((h) => ({ holding: h, pct: h.day_pnl_pct ?? h.change_pct ?? null }))
      .filter((x): x is { holding: typeof holdings[number]; pct: number } => x.pct != null)
      .sort((a, b) => b.pct - a.pct);

    const topWinners = byMove.filter((x) => x.pct > 0).slice(0, 2);
    const topLosers = [...byMove].reverse().filter((x) => x.pct < 0).slice(0, 2);

    return {
      totalCount: holdings.length,
      actionItems,
      topWinners,
      topLosers,
    };
  }, [portfolio]);

  // Antechamber Strike Radar
  const strikeRadar = useMemo(() => {
    const items = Object.values(prebuyMap ?? {});
    const isZone = (it: PreBuyItem) => Boolean(it.in_buy_zone || it.ext_in_buy_zone);
    const isNear = (it: PreBuyItem) => Boolean(it.near_buy_zone || it.ext_near_buy_zone);
    const buyZoneCount = items.filter(isZone).length;
    const nearZoneCount = items.filter((it) => !isZone(it) && isNear(it)).length;

    const sorted = [...items].sort((a, b) => {
      const rank = (x: PreBuyItem) => (isZone(x) ? 0 : isNear(x) ? 1 : 2);
      const ra = rank(a);
      const rb = rank(b);
      if (ra !== rb) return ra - rb;
      const da = a.pct_to_entry ?? 999;
      const db = b.pct_to_entry ?? 999;
      return da - db;
    });

    return {
      totalCount: items.length,
      buyZoneCount,
      nearZoneCount,
      featured: sorted.slice(0, 5),
    };
  }, [prebuyMap]);

  const handleRunLocalDigest = async () => {
    setLocalDigestLoading(true);
    setLocalDigestErr(null);
    try {
      const res = await api.generateLocalWatchlistDigest(true);
      setLocalDigest(res);
    } catch (err) {
      setLocalDigestErr(err instanceof Error ? err.message : "Local watchlist sweep failed");
    } finally {
      setLocalDigestLoading(false);
    }
  };

  const tacOutlook = tacticalSignals?.tactical_outlook ?? null;

  const ratesMacroSubline = useMemo(() => {
    const parts: string[] = [];
    const probs = macroHorizon?.fedwatch?.selected_meeting?.probabilities_pct;
    if (probs) {
      const top = [
        { label: "Hold", pct: probs.no_change },
        { label: "Cut", pct: probs.ease },
        { label: "Hike", pct: probs.hike },
      ].sort((a, b) => (b.pct ?? 0) - (a.pct ?? 0))[0];
      if (top && typeof top.pct === "number" && Number.isFinite(top.pct)) {
        parts.push(`FOMC ${top.label} ${Math.round(top.pct)}%`);
      }
    }
    const eurUsd = macroHorizon?.fx_ecb?.pairs?.find((p) => p.pair === "EUR/USD");
    if (eurUsd && typeof eurUsd.rate === "number" && Number.isFinite(eurUsd.rate)) {
      parts.push(`EUR/USD ${eurUsd.rate.toFixed(3)}`);
    }
    return parts.join(" · ");
  }, [macroHorizon]);

  return (
    <div className="space-y-4">
      {loaded && portfolio !== null && portfolio.holdings.length === 0 && !onboardingDismissed && (
        <div className="rounded-xl border border-blue-500/35 bg-gradient-to-r from-[#0b162b] via-[#0d182d] to-[#0b162b] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="text-xs font-bold text-slate-100">Welcome to Alpha — get started in 30 seconds</div>
            <div className="text-[11px] text-slate-400 mt-0.5">
              Import a brokerage CSV, explore the GARP screener, or configure optional local/cloud AI and dark themes.
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => {
                onNavigate("portfolio");
                window.setTimeout(() => {
                  window.dispatchEvent(new CustomEvent("alpha:open-csv-import"));
                }, 120);
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold transition"
            >
              <Upload className="w-3.5 h-3.5" />
              Import Portfolio CSV
            </button>
            <button
              type="button"
              onClick={() => onNavigate("dashboard")}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium transition"
            >
              <LayoutDashboard className="w-3.5 h-3.5 text-cyan-400" />
              Screening Room
            </button>
            <button
              type="button"
              onClick={() => {
                window.location.hash = "#/system";
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium transition"
            >
              <Palette className="w-3.5 h-3.5 text-blue-400" />
              AI &amp; Themes
            </button>
            <button
              type="button"
              onClick={() => {
                setOnboardingDismissed(true);
                try {
                  localStorage.setItem("alpha_onboarding_dismissed", "1");
                } catch {
                  // ignore storage errors
                }
              }}
              title="Dismiss quick-start banner"
              aria-label="Dismiss quick-start banner"
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Row 1: Unified 4-Tile Executive Pulse Strip (Zero Overlap / No Duplicate SPX/IXIC) */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 divide-y sm:divide-y-0 xl:divide-x divide-slate-800/80 overflow-hidden">
        {/* Cell 1: Portfolio */}
        <div
          role="button"
          tabIndex={0}
          onClick={() => onNavigate("portfolio")}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              onNavigate("portfolio");
            }
          }}
          className="text-left px-3.5 py-2.5 hover:bg-slate-900/90 transition group flex flex-col justify-between gap-1.5 min-w-0 cursor-pointer"
        >
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
            <div className="flex items-center gap-1.5 shrink-0">
              <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300">
                <Briefcase className="w-3 h-3 text-cyan-400 shrink-0" />
                Portfolio
              </span>
              {onOpenPlaybook && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onOpenPlaybook();
                  }}
                  title="Edit Investor Playbook, barbell cash buffer & buy hurdles"
                  className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700/80 hover:border-cyan-500/50 text-[9px] font-semibold text-cyan-300 transition normal-case tracking-normal"
                >
                  <BookOpen className="w-2.5 h-2.5" />
                  Playbook
                </button>
              )}
            </div>
            <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition shrink-0" />
          </div>

          {portfolio && (portfolio.holdings.length > 0 || portfolio.cash > 0) ? (
            <div className="space-y-0.5">
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-base font-bold tabular-nums text-slate-100 leading-tight">
                  {fmtMoney(portfolio.total_value)}
                </span>
                <span
                  className={`text-[11px] font-semibold tabular-nums whitespace-nowrap ${
                    portfolio.day_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {fmtSignedMoney(portfolio.day_pnl)} {portfolio.prepre_rollover ? "Prior" : "1D"}
                </span>
              </div>
              <div className="text-[10.5px] text-slate-400 tabular-nums truncate">
                {(portfolio.permanent_cash_buffer_usd ?? 0) > 0
                  ? `${fmtCompactUsd(portfolio.deployable_cash_usd ?? 0)} deploy`
                  : `Total ${fmtPct(portfolio.total_pnl_pct, true)}`}
                {" · Wt "}
                <strong className={scoreTextColor(portfolio.weighted_score)}>
                  {portfolio.weighted_score?.toFixed(1) ?? "—"}
                </strong>
              </div>
            </div>
          ) : (
            <div className="text-[11px] text-slate-500 truncate">
              {!loaded
                ? "Loading portfolio..."
                : portfolio === null
                ? "Portfolio unavailable"
                : "No holdings yet — click to add"}
            </div>
          )}
        </div>

        {/* Cell 2: Regime (Tactical + Macro + Sentiment combined cleanly) */}
        <div className="px-3.5 py-2.5 flex flex-col justify-between gap-1.5 min-w-0">
          <div className="flex items-center justify-between gap-1.5 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
              <Compass className="w-3 h-3 text-cyan-400 shrink-0" />
              Regime
            </span>
            <div className="flex items-center gap-1 min-w-0">
              {tacOutlook && (
                <button
                  type="button"
                  onClick={() => setTacticalSignalsOpen((v) => !v)}
                  title={tacOutlook.headline || "Expand 2–5D Tactical Signals drawer"}
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[9.5px] font-bold tabular-nums whitespace-nowrap transition ${
                    tacticalSignalsOpen
                      ? "bg-cyan-500/20 border-cyan-400/60 text-cyan-200"
                      : "bg-slate-900/90 border-slate-700/90 text-slate-200 hover:bg-slate-800 hover:border-cyan-500/50"
                  }`}
                >
                  <span className="text-slate-400 font-semibold">2–5D</span>
                  <span
                    className={
                      tacOutlook.composite_score > 10
                        ? "text-emerald-300"
                        : tacOutlook.composite_score < -10
                        ? "text-rose-300"
                        : "text-amber-300"
                    }
                  >
                    {tacOutlook.composite_score >= 0
                      ? `+${tacOutlook.composite_score}`
                      : tacOutlook.composite_score}
                  </span>
                  {tacticalSignalsOpen ? (
                    <ChevronUp className="w-2.5 h-2.5 text-cyan-300" />
                  ) : (
                    <ChevronDown className="w-2.5 h-2.5 text-slate-400" />
                  )}
                </button>
              )}
              {macroHorizon && (
                <button
                  type="button"
                  onClick={() => onOpenMacroHorizon?.()}
                  title={`Open Macro Horizon · ${macroHorizon.quadrant} (${macroHorizon.regime_label}) — ${macroHorizon.action_posture.entry_rule}`}
                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-slate-700/90 bg-slate-900/90 hover:bg-slate-800 hover:border-cyan-500/50 text-[9.5px] font-bold text-slate-200 tabular-nums whitespace-nowrap transition group"
                >
                  <span className="text-slate-400 font-semibold">Macro</span>
                  <span
                    className={
                      macroHorizon.tone === "bullish"
                        ? "text-emerald-300"
                        : macroHorizon.tone === "bearish"
                        ? "text-rose-300"
                        : "text-amber-300"
                    }
                  >
                    {macroHorizon.composite_score >= 0
                      ? `+${macroHorizon.composite_score}`
                      : macroHorizon.composite_score}
                  </span>
                  <span>{macroHorizon.quadrant}</span>
                  {macroHorizon.divergences.length > 0 && (
                    <ShieldAlert className="w-2.5 h-2.5 text-amber-400 shrink-0" />
                  )}
                  <ArrowRight className="w-2.5 h-2.5 text-slate-500 group-hover:text-cyan-400 transition shrink-0" />
                </button>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={() => onNavigate("sentiment")}
            title="Open Market Pulse Sentiment"
            className="text-left group flex items-baseline justify-between gap-2 min-w-0"
          >
            {markets ? (
              <>
                <div className="flex items-baseline gap-1.5 min-w-0">
                  <span className="text-[10px] uppercase tracking-wider font-semibold text-slate-500 shrink-0">
                    Sentiment
                  </span>
                  <span
                    className={`text-base font-bold tabular-nums leading-tight ${sentimentTextColor(
                      markets.sentiment.sentiment
                    )}`}
                  >
                    {markets.sentiment.score}
                  </span>
                  <span
                    className={`text-[11px] font-semibold truncate ${sentimentTextColor(
                      markets.sentiment.sentiment
                    )}`}
                  >
                    {markets.sentiment.sentiment}
                  </span>
                </div>
                <span className="inline-flex items-center gap-1 text-[10.5px] tabular-nums shrink-0">
                  {sentiment1wDelta != null && (
                    <span
                      className={`font-semibold ${
                        sentiment1wDelta >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      1W {sentiment1wDelta > 0 ? `+${sentiment1wDelta}` : sentiment1wDelta}
                    </span>
                  )}
                  <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition" />
                </span>
              </>
            ) : (
              <span className="text-[11px] text-slate-500 truncate">
                {loaded ? "Regime data unavailable" : "Loading regime..."}
              </span>
            )}
          </button>
        </div>

        {/* Cell 3: Rates & Vol (What's NOT in the top ticker bar) */}
        <button
          type="button"
          onClick={() => onNavigate("markets")}
          className="text-left px-3.5 py-2.5 hover:bg-slate-900/90 transition group flex flex-col justify-between gap-1.5 min-w-0"
        >
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
              <Activity className="w-3 h-3 text-cyan-400 shrink-0" />
              Rates &amp; Vol
            </span>
            <div className="flex items-center gap-1.5 shrink-0">
              {sessions.map((s) => (
                <span
                  key={s.short}
                  title={`${s.region}: ${s.open ? "Open" : "Closed"}`}
                  className="inline-flex items-center gap-1 text-[9.5px] text-slate-400"
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      s.open ? "bg-emerald-400" : "bg-slate-600"
                    }`}
                  />
                  {s.short}
                </span>
              ))}
              <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition ml-0.5" />
            </div>
          </div>

          {ratesAndVol.vix || ratesAndVol.us10y ? (
            <div className="space-y-0.5 min-w-0">
              <div className="flex items-baseline justify-between gap-3 tabular-nums">
                {ratesAndVol.vix ? (
                  <div className="min-w-0">
                    <span className="text-[10px] text-slate-400 mr-1">VIX</span>
                    <span className="text-base font-bold text-slate-100 leading-tight">
                      {ratesAndVol.vix.price != null ? ratesAndVol.vix.price.toFixed(1) : "—"}
                    </span>
                    {ratesAndVol.vix.change_pct != null && (
                      <span
                        className={`ml-1 text-[10.5px] font-semibold ${
                          ratesAndVol.vix.change_pct >= 0 ? "text-rose-400" : "text-emerald-400"
                        }`}
                      >
                        {fmtPct(ratesAndVol.vix.change_pct, true)}
                      </span>
                    )}
                  </div>
                ) : (
                  <span className="text-[11px] text-slate-500">VIX —</span>
                )}

                {ratesAndVol.us10y ? (
                  <div className="min-w-0 text-right">
                    <span className="text-[10px] text-slate-400 mr-1">10Y</span>
                    <span className="text-base font-bold text-slate-100 leading-tight">
                      {ratesAndVol.us10y.price != null ? `${ratesAndVol.us10y.price.toFixed(2)}%` : "—"}
                    </span>
                  </div>
                ) : (
                  <span className="text-[11px] text-slate-500">10Y —</span>
                )}
              </div>
              {ratesMacroSubline && (
                <div className="text-[10px] text-slate-400 tabular-nums truncate">
                  {ratesMacroSubline}
                </div>
              )}
            </div>
          ) : (
            <div className="text-[11px] text-slate-500 truncate">
              {loaded ? "Rates & VIX unavailable" : "Loading rates & vol..."}
            </div>
          )}
        </button>

        {/* Cell 4: Pipeline (Antechamber + Screener) */}
        <div className="px-3.5 py-2.5 flex flex-col justify-between gap-1.5 min-w-0">
          <div className="flex items-center justify-between gap-1.5 text-[10px] text-slate-400">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
                <Bookmark className="w-3 h-3 text-cyan-400 shrink-0" />
                Pipeline
              </span>
              <button
                type="button"
                onClick={() => onNavigate("stocks_agent")}
                title="Open Alpha Quant Workbench"
                className="px-1.5 py-0.5 rounded bg-slate-800/80 hover:bg-cyan-500/20 border border-slate-700/80 hover:border-cyan-500/50 text-[9.5px] font-semibold text-slate-300 hover:text-cyan-200 transition normal-case tracking-normal whitespace-nowrap shrink-0"
              >
                Quant
              </button>
              <button
                type="button"
                onClick={() => onNavigate("pt_builder")}
                title="Open Target Lock PT Builder"
                className="px-1.5 py-0.5 rounded bg-slate-800/80 hover:bg-cyan-500/20 border border-slate-700/80 hover:border-cyan-500/50 text-[9.5px] font-semibold text-slate-300 hover:text-cyan-200 transition normal-case tracking-normal whitespace-nowrap shrink-0"
              >
                Target Lock
              </button>
            </div>
            <span className="tabular-nums text-slate-400 shrink-0">{screenerPulse.total} tracked</span>
          </div>

          <div className="flex items-baseline justify-between gap-2 text-[11px] tabular-nums">
            <button
              type="button"
              onClick={() => onNavigate("prebuy")}
              className="text-left hover:text-emerald-200 transition truncate"
              title="Open Antechamber strike queue"
            >
              <strong
                className={
                  strikeRadar.buyZoneCount > 0 ? "text-emerald-400" : "text-slate-200"
                }
              >
                {strikeRadar.buyZoneCount} Buy Zone
              </strong>
              <span className="text-slate-500"> · </span>
              <strong
                className={
                  strikeRadar.nearZoneCount > 0 ? "text-cyan-300" : "text-slate-400"
                }
              >
                {strikeRadar.nearZoneCount} Near
              </strong>
            </button>
            <button
              type="button"
              onClick={() => onNavigate("dashboard")}
              className="text-right font-semibold text-emerald-300 hover:text-emerald-200 whitespace-nowrap transition"
              title="Open Screening Room"
            >
              {screenerPulse.strongBuy} SB →
            </button>
          </div>
        </div>
      </div>

      {/* Expandable 2–5D Tactical Signals Drawer (triggered from Regime tile) */}
      {tacticalSignalsOpen && tacOutlook && (
        <TacticalSignalsDrawer outlook={tacOutlook} />
      )}

      {/* Compact Metis Portfolio Paper Game Strip */}
      {metisBook && (
        <button
          type="button"
          onClick={() => onNavigate("metis_portfolio")}
          className="w-full text-left bg-[#0d1424] hover:bg-slate-900/90 border border-cyan-500/25 hover:border-cyan-500/45 rounded-xl px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 transition group"
        >
          <div className="flex flex-wrap items-center gap-2 min-w-0 text-xs">
            <span className="inline-flex items-center gap-1.5 font-bold uppercase tracking-wider text-[10px] text-cyan-300">
              <Sparkles className="w-3.5 h-3.5" />
              Metis Portfolio
            </span>
            <span className="text-slate-400 text-[11px]">{metisBook.season_name}</span>
            <span className="font-bold tabular-nums text-slate-100">
              {fmtMoney(metisBook.equity)}
            </span>
            <span
              className={`font-semibold tabular-nums text-[11px] ${
                metisBook.total_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {fmtPct(metisBook.total_pnl_pct, true)}
            </span>
            {metisBook.vs_spy_pct != null && (
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] font-semibold tabular-nums border ${
                  metisBook.vs_spy_pct >= 0
                    ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                    : "bg-rose-500/10 border-rose-500/30 text-rose-300"
                }`}
              >
                vs SPY {fmtPct(metisBook.vs_spy_pct, true)}
              </span>
            )}
            <span className="text-[11px] text-slate-400 tabular-nums">
              {metisBook.open_longs}L / {metisBook.open_shorts}S
            </span>
            {metisBook.latest_rising_star && (
              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-semibold">
                +{metisBook.latest_rising_star}
              </span>
            )}
            {metisBook.latest_floundering && (
              <span className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 text-[10px] font-semibold">
                -{metisBook.latest_floundering}
              </span>
            )}
          </div>
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-300 group-hover:text-cyan-200 shrink-0">
            <span>{metisBook.ran_today ? "6 PM Done" : "6 PM Tonight"}</span>
            <ArrowRight className="w-3 h-3" />
          </span>
        </button>
      )}

      {/* Row 2: Live Action Radar (2-Column Instant SQLite View — Zero LLM Wait) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Left: Portfolio Attention */}
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex flex-col">
          <div className="px-3.5 py-2.5 bg-slate-950/60 border-b border-slate-800/80 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <Briefcase className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
              <span className="text-xs font-bold uppercase tracking-wider text-slate-100 truncate">
                <InfoTooltip term="home_portfolio_guardrails" showIcon>
                  <span>Portfolio Attention</span>
                </InfoTooltip>
              </span>
              {portfolioRadar.totalCount > 0 && (
                portfolioRadar.actionItems.length > 0 ? (
                  <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-[10px] font-bold text-rose-300 tabular-nums shrink-0">
                    {portfolioRadar.actionItems.length} Needs Action
                  </span>
                ) : (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-semibold text-emerald-300 shrink-0">
                    All Clear
                  </span>
                )
              )}
            </div>
            <button
              type="button"
              onClick={() => onNavigate("portfolio")}
              className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 whitespace-nowrap shrink-0"
            >
              Portfolio <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          <div className="flex-1 divide-y divide-slate-800/70">
            {portfolioRadar.totalCount === 0 ? (
              <div className="px-4 py-6 text-center text-xs text-slate-500">
                {loaded ? "No holdings tracked yet." : "Loading portfolio positions..."}
              </div>
            ) : portfolioRadar.actionItems.length === 0 ? (
              <div className="px-4 py-5 flex items-center gap-2 text-xs text-emerald-300/90">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>
                  All {portfolioRadar.totalCount} positions clear — no stops near or trim alerts triggered.
                </span>
              </div>
            ) : (
              portfolioRadar.actionItems.slice(0, 4).map(({ holding: h, stance }) => {
                const dayPct = h.day_pnl_pct ?? h.change_pct;
                return (
                  <div
                    key={h.symbol}
                    role="button"
                    tabIndex={0}
                    onClick={() => onSelectStock(h.symbol)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelectStock(h.symbol);
                      }
                    }}
                    className="px-3.5 py-2 hover:bg-slate-800/40 flex items-center justify-between gap-2.5 cursor-pointer transition text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-bold text-slate-100 w-12 shrink-0">{h.symbol}</span>
                      <span
                        className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold whitespace-nowrap shrink-0 ${stanceBadgeCls(
                          stance.tone
                        )}`}
                      >
                        {stance.label}
                      </span>
                      <span
                        className="text-[11px] text-slate-400 truncate"
                        title={stance.reasons.join(" · ")}
                      >
                        {stance.tags.length > 0 ? stance.tags.join(" · ") : stance.reasons[0]}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 shrink-0 tabular-nums">
                      <div
                        className="flex items-baseline gap-1.5 whitespace-nowrap"
                        title={`Today: ${dayPct != null ? fmtPct(dayPct, true) : "—"} · 1W: ${
                          h.change_1w_pct != null ? fmtPct(h.change_1w_pct, true) : "—"
                        }`}
                      >
                        <span
                          className={`text-[11px] font-semibold ${
                            (dayPct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {dayPct != null ? fmtPct(dayPct, true) : "—"}
                        </span>
                        {h.change_1w_pct != null && (
                          <span
                            className={`hidden sm:inline text-[10px] ${
                              h.change_1w_pct >= 0 ? "text-emerald-400/75" : "text-rose-400/75"
                            }`}
                          >
                            1W {fmtPct(h.change_1w_pct, true)}
                          </span>
                        )}
                      </div>
                      {onOpenPtBuilder && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenPtBuilder(h.symbol);
                          }}
                          title={`Open ${h.symbol} in Target Lock`}
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-cyan-500/20 border border-slate-800 hover:border-cyan-500/45 text-[9.5px] font-semibold text-slate-400 hover:text-cyan-300 transition"
                        >
                          <Target className="w-3 h-3" />
                          <span>PT</span>
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {(portfolioRadar.topWinners.length > 0 || portfolioRadar.topLosers.length > 0) && (
            <div className="px-3.5 py-2 border-t border-slate-800/80 bg-slate-950/40 flex flex-wrap items-center gap-1.5 text-[10.5px] tabular-nums">
              <span className="text-[10px] uppercase tracking-wider font-semibold text-slate-500 mr-0.5">
                Movers
              </span>
              {portfolioRadar.topWinners.map((w) => (
                <button
                  key={`win-${w.holding.symbol}`}
                  type="button"
                  onClick={() => onSelectStock(w.holding.symbol)}
                  className="px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-semibold hover:border-emerald-400 transition"
                >
                  {w.holding.symbol} {fmtPct(w.pct, true)}
                </button>
              ))}
              {portfolioRadar.topLosers.map((l) => (
                <button
                  key={`los-${l.holding.symbol}`}
                  type="button"
                  onClick={() => onSelectStock(l.holding.symbol)}
                  className="px-1.5 py-0.5 rounded bg-rose-500/10 border border-rose-500/30 text-rose-300 font-semibold hover:border-rose-400 transition"
                >
                  {l.holding.symbol} {fmtPct(l.pct, true)}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Right: Antechamber Strike Radar */}
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex flex-col">
          <div className="px-3.5 py-2.5 bg-slate-950/60 border-b border-slate-800/80 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <Bookmark className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="text-xs font-bold uppercase tracking-wider text-slate-100 truncate">
                <InfoTooltip term="home_buy_zone_ready" showIcon>
                  <span>Antechamber Strike Radar</span>
                </InfoTooltip>
              </span>
              {strikeRadar.totalCount > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-[10px] font-semibold text-slate-300 tabular-nums shrink-0">
                  {strikeRadar.buyZoneCount > 0
                    ? `${strikeRadar.buyZoneCount} Zone · ${strikeRadar.nearZoneCount} Near`
                    : `${strikeRadar.totalCount} Staged`}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => onNavigate("prebuy")}
              className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 whitespace-nowrap shrink-0"
            >
              Antechamber <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          <div className="flex-1 divide-y divide-slate-800/70">
            {strikeRadar.totalCount === 0 ? (
              <div className="px-4 py-6 text-center text-xs text-slate-500">
                No candidates staged yet.{" "}
                <button
                  type="button"
                  onClick={() => onNavigate("dashboard")}
                  className="text-cyan-300 font-semibold hover:underline"
                >
                  Open Screening Room →
                </button>
              </div>
            ) : (
              (() => {
                const isAct = (it: PreBuyItem) =>
                  Boolean(it.in_buy_zone || it.ext_in_buy_zone || it.near_buy_zone || it.ext_near_buy_zone);
                const actionableRows = strikeRadar.featured.filter(isAct);
                const onDeckRows = strikeRadar.featured.filter((it) => !isAct(it));

                const renderRadarRow = (it: PreBuyItem, muted = false) => {
                  const inZone = Boolean(it.in_buy_zone || it.ext_in_buy_zone);
                  const nearZone = !inZone && Boolean(it.near_buy_zone || it.ext_near_buy_zone);
                  const belowHurdle = it.meets_buy_hurdle === false;
                  const badge = inZone
                    ? { label: "BUY ZONE", cls: "bg-emerald-500/20 border-emerald-400/50 text-emerald-200" }
                    : nearZone
                    ? { label: "NEAR ENTRY", cls: "bg-cyan-500/20 border-cyan-400/45 text-cyan-200" }
                    : {
                        label: shortStageLabel(it.stage),
                        cls:
                          it.stage === "ready"
                            ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                            : "bg-amber-500/10 border-amber-500/35 text-amber-300",
                      };
                  const d = it.pct_to_entry;
                  const entCls =
                    d == null
                      ? "text-slate-500"
                      : d <= 0
                      ? "text-emerald-300 font-semibold"
                      : d <= 3
                      ? "text-cyan-300 font-semibold"
                      : d <= 10
                      ? "text-amber-300"
                      : "text-slate-400";

                  return (
                    <div
                      key={it.symbol}
                      role="button"
                      tabIndex={0}
                      onClick={() => onSelectStock(it.symbol)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          onSelectStock(it.symbol);
                        }
                      }}
                      className={`px-3.5 py-2 flex items-center justify-between gap-2.5 cursor-pointer transition text-xs ${
                        inZone
                          ? "bg-emerald-500/[0.06] hover:bg-emerald-500/10 border-l-2 border-l-emerald-400/70"
                          : muted
                          ? "opacity-80 hover:opacity-100 hover:bg-slate-800/40"
                          : belowHurdle
                          ? "opacity-85 hover:opacity-100 hover:bg-slate-800/40"
                          : "hover:bg-slate-800/40"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-bold text-cyan-300 w-12 shrink-0">{it.symbol}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold whitespace-nowrap shrink-0 ${badge.cls}`}
                        >
                          {badge.label}
                        </span>
                        <span className={`text-[11px] tabular-nums truncate ${entCls}`}>
                          {it.target_entry != null
                            ? `Ent ${fmtPrice(it.target_entry)}${
                                d != null ? ` (${d > 0 ? `+${d}%` : `${d}%`})` : ""
                              }`
                            : "No entry set"}
                        </span>
                      </div>

                      <div className="flex items-center gap-2 shrink-0 tabular-nums">
                        {it.meets_buy_hurdle != null && (
                          <span
                            className={`hidden sm:inline px-1.5 py-0.5 rounded border text-[9px] font-semibold ${
                              it.meets_buy_hurdle
                                ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                            }`}
                          >
                            {it.meets_buy_hurdle ? "Hurdle ✓" : "Below"}
                          </span>
                        )}
                        <div
                          className="flex items-baseline gap-1.5 whitespace-nowrap"
                          title={`Spot: ${fmtPrice(it.price)} · 1W: ${
                            it.change_1w_pct != null ? fmtPct(it.change_1w_pct, true) : "—"
                          }`}
                        >
                          <span className="text-[11px] font-semibold text-slate-200">
                            {fmtPrice(it.price)}
                          </span>
                          {it.change_1w_pct != null && (
                            <span
                              className={`hidden sm:inline text-[10px] ${
                                it.change_1w_pct >= 0 ? "text-emerald-400/75" : "text-rose-400/75"
                              }`}
                            >
                              1W {fmtPct(it.change_1w_pct, true)}
                            </span>
                          )}
                        </div>
                        {onOpenPtBuilder && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onOpenPtBuilder(it.symbol);
                            }}
                            title={`Open ${it.symbol} in Target Lock`}
                            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-cyan-500/20 border border-slate-800 hover:border-cyan-500/45 text-[9.5px] font-semibold text-slate-400 hover:text-cyan-300 transition"
                          >
                            <Target className="w-3 h-3" />
                            <span>PT</span>
                          </button>
                        )}
                      </div>
                    </div>
                  );
                };

                return (
                  <>
                    {actionableRows.map((it) => renderRadarRow(it, false))}
                    {onDeckRows.length > 0 && (
                      <>
                        {actionableRows.length > 0 && (
                          <div className="px-3.5 py-1 bg-slate-950/50 text-[9.5px] uppercase tracking-wider font-semibold text-slate-500">
                            On Deck
                          </div>
                        )}
                        {onDeckRows.map((it) => renderRadarRow(it, true))}
                      </>
                    )}
                  </>
                );
              })()
            )}
          </div>
        </div>
      </div>

      {/* Row 3: Unified 3-Tab AI Command Deck (Desk Brief | Deploy Ranker | Local Sweep) */}
      <MorningBriefCard
        onSelectStock={onSelectStock}
        onOpenPreBuyRanker={onOpenPreBuyRanker}
        localDigest={localDigest}
        localDigestLoading={localDigestLoading}
        localDigestError={localDigestErr}
        onRunLocalDigest={() => void handleRunLocalDigest()}
        collapsed={morningBriefCollapsed}
        onToggleCollapsed={() =>
          setMorningBriefCollapsed((c) => {
            const next = !c;
            try {
              localStorage.setItem("alpha_home_brief_collapsed_v1", next ? "1" : "0");
            } catch {
              // ignore storage errors
            }
            return next;
          })
        }
      />
    </div>
  );
};
