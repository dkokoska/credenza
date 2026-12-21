import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Briefcase,
  ChevronDown,
  ChevronUp,
  Clock,
  Compass,
  Cpu,
  Gauge,
  Globe,
  LayoutDashboard,
  Palette,
  ShieldAlert,
  Upload,
  X,
} from "lucide-react";
import { api } from "../api";
import { MorningBriefCard } from "../components/MorningBriefCard";
import { sentimentTextColor } from "../components/SentimentGauge";
import { TacticalHorizonStrip, TacticalSignalsDrawer } from "../components/TacticalSignalsPanel";
import type { StockTab } from "../StocksApp";
import type {
  LocalWatchlistDigestResponse,
  MacroHorizonResponse,
  MarketsOverviewResponse,
  PortfolioSummaryResponse,
  PreBuyItem,
  PreBuyStage,
  StockAlertsResponse,
  StockSummary,
  TacticalSignalsResponse,
} from "../types";
import { fmtPct, scoreTextColor } from "../utils/format";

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
  refreshVersion = 0,
  portfolioVersion = 0,
  onSelectStock,
  onNavigate,
  onOpenPlaybook,
  onOpenPreBuyRanker,
  onOpenMacroHorizon,
}) => {
  const [portfolio, setPortfolio] = useState<PortfolioSummaryResponse | null>(null);
  const [markets, setMarkets] = useState<MarketsOverviewResponse | null>(null);
  const [tacticalSignals, setTacticalSignals] = useState<TacticalSignalsResponse | null>(null);
  const [macroHorizon, setMacroHorizon] = useState<MacroHorizonResponse | null>(null);
  const [localDigest, setLocalDigest] = useState<LocalWatchlistDigestResponse | null>(null);
  const [morningBriefCollapsed, setMorningBriefCollapsed] = useState(false);
  const [localDigestCollapsed, setLocalDigestCollapsed] = useState(false);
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
      api.getPortfolio().catch(() => null),
      api.getMarketsOverview(false).catch(() => null),
      api.getTacticalSignals({ limit: 5 }).catch(() => null),
      api.getCachedLocalWatchlistDigest().catch(() => null),
      api.getMacroHorizon(false).catch(() => null),
    ])
      .then(([p, m, ts, ld, mh]) => {
        if (!active) return;
        setPortfolio(p);
        setMarkets(m);
        setTacticalSignals(ts);
        setLocalDigest(ld);
        setMacroHorizon(mh);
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
    }

    return {
      total: stocks.length,
      strongBuy,
      squeeze,
      deepGarp,
      rsLeaders,
    };
  }, [stocks]);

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

      {/* Row 1: Compact Executive Pulse Strip ("Look Here First" HUD) */}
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
          title={
            portfolio && (portfolio.permanent_cash_buffer_usd ?? 0) > 0
              ? `Deployable cash: ${fmtMoney(portfolio.deployable_cash_usd ?? 0)} above ${fmtMoney(
                  portfolio.permanent_cash_buffer_usd ?? 0
                )} safety buffer`
              : undefined
          }
          className="text-left px-3 py-2 hover:bg-slate-900/90 transition group flex flex-col justify-between gap-1 min-w-0 cursor-pointer"
        >
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
            <div className="flex items-center gap-1.5 shrink-0">
              <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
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
                  className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700/80 hover:border-cyan-500/50 text-[9px] font-semibold text-cyan-300 hover:text-cyan-200 transition normal-case tracking-normal"
                >
                  <BookOpen className="w-2.5 h-2.5" />
                  Playbook
                </button>
              )}
            </div>
            <span className="inline-flex items-center gap-1.5 min-w-0 truncate tabular-nums">
              {portfolio && (portfolio.holdings.length > 0 || portfolio.cash > 0) && (
                <span className="truncate">
                  Total{" "}
                  <strong
                    className={
                      portfolio.total_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                    }
                  >
                    {fmtPct(portfolio.total_pnl_pct, true)}
                  </strong>{" "}
                  · Wt{" "}
                  <strong className={scoreTextColor(portfolio.weighted_score)}>
                    {portfolio.weighted_score?.toFixed(1) ?? "—"}
                  </strong>
                </span>
              )}
              <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition shrink-0" />
            </span>
          </div>
          {portfolio && (portfolio.holdings.length > 0 || portfolio.cash > 0) ? (
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-bold tabular-nums text-slate-100">
                {fmtMoney(portfolio.total_value)}
              </span>
              <span
                className={`text-[11px] font-semibold tabular-nums ${
                  portfolio.day_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {fmtSignedMoney(portfolio.day_pnl)} {portfolio.prepre_rollover ? "Prior 1D" : "1D"}
              </span>
            </div>
          ) : (
            <div className="text-[11px] text-slate-500 truncate">
              {!loaded
                ? "Loading portfolio summary..."
                : portfolio === null
                ? "Portfolio unavailable"
                : "No holdings yet — click to add"}
            </div>
          )}
        </div>

        {/* Cell 2: Sentiment & Macro */}
        <button
          type="button"
          onClick={() => onNavigate("sentiment")}
          className="text-left px-3 py-2 hover:bg-slate-900/90 transition group flex flex-col justify-between gap-1 min-w-0"
        >
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
              <Gauge className="w-3 h-3 text-cyan-400 shrink-0" />
              Sentiment
            </span>
            <span className="inline-flex items-center gap-1.5 min-w-0 truncate tabular-nums">
              {markets && (
                <span className="truncate">
                  Macro{" "}
                  <strong className="text-slate-200">
                    {macroBullCount.total > 0
                      ? `${macroBullCount.bull}/${macroBullCount.total} Bull`
                      : "7-Factor"}
                  </strong>
                </span>
              )}
              <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition shrink-0" />
            </span>
          </div>
          {markets ? (
            <div className="flex items-baseline justify-between gap-2">
              <div className="flex items-baseline gap-1.5 min-w-0">
                <span
                  className={`text-sm font-bold tabular-nums ${sentimentTextColor(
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
              {sentiment1wDelta != null && (
                <span
                  className={`text-[11px] font-semibold tabular-nums shrink-0 ${
                    sentiment1wDelta >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  1W: {sentiment1wDelta > 0 ? `+${sentiment1wDelta}` : sentiment1wDelta}
                </span>
              )}
            </div>
          ) : (
            <div className="text-[11px] text-slate-500 truncate">
              {loaded ? "Sentiment internals unavailable" : "Loading sentiment internals..."}
            </div>
          )}
        </button>

        {/* Cell 3: Global Markets */}
        <button
          type="button"
          onClick={() => onNavigate("markets")}
          className="text-left px-3 py-2 hover:bg-slate-900/90 transition group flex flex-col justify-between gap-1 min-w-0"
        >
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
              <Globe className="w-3 h-3 text-cyan-400 shrink-0" />
              Markets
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
          {keyMarkets.length > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[10.5px] tabular-nums">
              {keyMarkets.map((m) => {
                const up = (m.change_pct ?? 0) >= 0;
                return (
                  <span key={m.display_symbol} className="inline-flex items-center gap-1">
                    <span className="text-slate-400">{m.display_symbol}</span>
                    <span
                      className={`font-semibold ${
                        up ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtPct(m.change_pct, true)}
                    </span>
                  </span>
                );
              })}
            </div>
          ) : (
            <div className="text-[11px] text-slate-500 truncate">
              {loaded ? "Market quotes unavailable" : "Loading market quotes..."}
            </div>
          )}
        </button>

        {/* Cell 4: Screening Room Pulse */}
        <button
          type="button"
          onClick={() => onNavigate("dashboard")}
          className="text-left px-3 py-2 hover:bg-slate-900/90 transition group flex flex-col justify-between gap-1 min-w-0"
        >
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-slate-300 shrink-0">
              <LayoutDashboard className="w-3 h-3 text-cyan-400 shrink-0" />
              Screener
            </span>
            <span className="inline-flex items-center gap-1.5 tabular-nums shrink-0">
              <span>{screenerPulse.total} tracked</span>
              <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition" />
            </span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-sm font-bold tabular-nums text-emerald-400 shrink-0">
              {screenerPulse.strongBuy} Strong Buys
            </span>
            <span className="text-[10px] text-slate-400 tabular-nums truncate">
              <strong className="text-violet-300">{screenerPulse.squeeze}</strong> Sqz ·{" "}
              <strong className="text-emerald-300">{screenerPulse.deepGarp}</strong> GARP ·{" "}
              <strong className="text-cyan-300">{screenerPulse.rsLeaders}</strong> RS
            </span>
          </div>
        </button>
      </div>

      {/* Row 2: Compact Single-Line 2-5D Tactical + 1-3M Macro Horizon Bar */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
        <div className="lg:col-span-7">
          <TacticalHorizonStrip
            outlook={tacticalSignals?.tactical_outlook ?? null}
            compact
            expanded={tacticalSignalsOpen}
            onToggleExpanded={() => setTacticalSignalsOpen((v) => !v)}
            hideInlineDrawer
          />
        </div>
        <button
          type="button"
          onClick={() => onOpenMacroHorizon?.()}
          title={
            macroHorizon
              ? `${macroHorizon.quadrant} (${macroHorizon.regime_label}) — ${macroHorizon.action_posture.entry_rule}`
              : "Open Macro Horizon 1-3M Regime & Forecast"
          }
          className={`lg:col-span-5 text-left border rounded-xl px-3 py-2 flex items-center justify-between gap-2 transition ${
            macroHorizon?.tone === "bullish"
              ? "bg-emerald-500/[0.05] hover:bg-emerald-500/[0.09] border-emerald-500/30"
              : macroHorizon?.tone === "bearish"
              ? "bg-rose-500/[0.06] hover:bg-rose-500/[0.10] border-rose-500/35"
              : "bg-[#0d1424] hover:bg-slate-900/90 border-slate-800"
          }`}
        >
          <div className="flex items-center gap-2 min-w-0">
            <Compass className="w-4 h-4 text-cyan-400 shrink-0" />
            <span className="text-xs font-bold uppercase tracking-wider text-slate-100 whitespace-nowrap">
              1–3M Macro
            </span>
            {macroHorizon ? (
              <>
                <span
                  className={`text-base font-extrabold tabular-nums leading-none ${
                    macroHorizon.tone === "bullish"
                      ? "text-emerald-300"
                      : macroHorizon.tone === "bearish"
                      ? "text-rose-300"
                      : "text-amber-300"
                  }`}
                >
                  {macroHorizon.composite_score >= 0
                    ? `+${macroHorizon.composite_score}`
                    : macroHorizon.composite_score}
                </span>
                <span className="px-2 py-0.5 rounded-full border border-slate-700 bg-slate-900/80 text-[10.5px] font-bold text-slate-200 whitespace-nowrap">
                  {macroHorizon.quadrant}
                </span>
                <span className="hidden xl:inline text-[11px] text-slate-400 truncate">
                  {macroHorizon.drift_label}
                </span>
              </>
            ) : (
              <span className="text-xs text-slate-500 truncate">Loading 6-pillar cycle...</span>
            )}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {macroHorizon && macroHorizon.divergences.length > 0 && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] font-semibold text-amber-300">
                <ShieldAlert className="w-3 h-3" />
                {macroHorizon.divergences.length} Div
              </span>
            )}
            <ArrowRight className="w-3.5 h-3.5 text-slate-400" />
          </div>
        </button>

        {tacticalSignalsOpen && tacticalSignals?.tactical_outlook && (
          <div className="lg:col-span-12">
            <TacticalSignalsDrawer outlook={tacticalSignals.tactical_outlook} />
          </div>
        )}
      </div>

      {/* Row 3: Full-Width Stacked AI Desk Brief & Local Watchlist Sweep */}
      <div className="space-y-4">
        <MorningBriefCard
          onSelectStock={onSelectStock}
          onOpenPreBuyRanker={onOpenPreBuyRanker}
          collapsed={morningBriefCollapsed}
          onToggleCollapsed={() => setMorningBriefCollapsed((c) => !c)}
        />

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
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
                  {localDigest?.generated_at && (
                    <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                      <Clock className="w-3 h-3 text-slate-500" />
                      {new Date(localDigest.generated_at).toLocaleTimeString([], {
                        hour: "numeric",
                        minute: "2-digit",
                      })}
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
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${stanceBadge(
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
    </div>
  );
};
