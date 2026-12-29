import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  Briefcase,
  Coins,
  Crosshair,
  ExternalLink,
  Globe,
  RefreshCw,
  Scale,
  Search,
  Sparkles,
  Target,
} from "lucide-react";
import { api } from "../api";
import type {
  AlexandriaBudgetStatus,
  MacroHorizonResponse,
  MarketsOverviewResponse,
  PortfolioHoldingItem,
  PortfolioSummaryResponse,
  PreBuySummaryResponse,
} from "../types";

interface Props {
  ownedMap: Record<string, PortfolioHoldingItem>;
  prebuy: PreBuySummaryResponse | null;
  onTriggerPrompt: (prompt: string, autoRun: boolean) => void;
  onNavigateHash: (hash: string) => void;
}

function quadBadgeCls(quad?: string): string {
  const q = String(quad || "").toLowerCase();
  if (q === "goldilocks") return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
  if (q === "reflation") return "border-cyan-500/40 bg-cyan-500/15 text-cyan-300";
  if (q === "stagflation") return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  return "border-amber-500/40 bg-amber-500/15 text-amber-300";
}

function tacticalCls(score?: number | null): string {
  if (score === null || score === undefined || !Number.isFinite(score)) {
    return "border-slate-700 bg-slate-900/70 text-slate-300";
  }
  if (score >= 25) return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
  if (score <= -25) return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  return "border-amber-500/40 bg-amber-500/15 text-amber-300";
}

export const AlphaQuantHeader: React.FC<Props> = ({
  ownedMap,
  prebuy,
  onTriggerPrompt,
  onNavigateHash,
}) => {
  const [portfolio, setPortfolio] = useState<PortfolioSummaryResponse | null>(null);
  const [macro, setMacro] = useState<MacroHorizonResponse | null>(null);
  const [markets, setMarkets] = useState<MarketsOverviewResponse | null>(null);
  const [budget, setBudget] = useState<AlexandriaBudgetStatus | null>(null);
  const [chipMode, setChipMode] = useState<"holdings" | "antechamber">("holdings");
  const [selectedSym, setSelectedSym] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const loadTelemetry = async () => {
    setRefreshing(true);
    try {
      const [pRes, mRes, mkRes, bRes] = await Promise.allSettled([
        api.getPortfolio(false, false),
        api.getMacroHorizon(false),
        api.getMarketsOverview(false),
        api.getAlexandriaBudget(false),
      ]);
      if (pRes.status === "fulfilled") setPortfolio(pRes.value);
      if (mRes.status === "fulfilled") setMacro(mRes.value);
      if (mkRes.status === "fulfilled") setMarkets(mkRes.value);
      if (bRes.status === "fulfilled") setBudget(bRes.value);
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    void loadTelemetry();
  }, []);

  const holdingsList = useMemo(() => {
    if (portfolio?.holdings && portfolio.holdings.length > 0) return portfolio.holdings;
    return Object.values(ownedMap);
  }, [ownedMap, portfolio?.holdings]);

  const prebuyItems = useMemo(() => prebuy?.items ?? [], [prebuy?.items]);
  const readyCount = useMemo(
    () => prebuyItems.filter((it) => String(it.stage || "").toLowerCase() === "ready").length,
    [prebuyItems]
  );

  const cashPct = useMemo(() => {
    const total = Number(portfolio?.total_value || 0);
    const cash = Number(portfolio?.cash || 0);
    if (total <= 0) return null;
    return (cash / total) * 100;
  }, [portfolio?.cash, portfolio?.total_value]);

  const holdingsCount = holdingsList.length;
  const maxHoldings = Number(portfolio?.max_holdings || 19);
  const tactical = markets?.tactical_outlook as { composite_score?: number; regime?: string } | null | undefined;
  const activeChips = useMemo(() => {
    if (chipMode === "holdings") {
      return holdingsList
        .slice()
        .sort((a, b) => Number(b.market_value || 0) - Number(a.market_value || 0))
        .map((h) => ({
          symbol: String(h.symbol || "").toUpperCase(),
          pct: h.day_pnl_pct ?? h.change_pct ?? null,
          dot: h.signal_tier === "Buy" ? "bg-emerald-400" : h.signal_tier === "Caution" ? "bg-rose-400" : "bg-slate-500",
        }));
    }
    return prebuyItems.map((it) => ({
      symbol: String(it.symbol || "").toUpperCase(),
      pct: null as number | null,
      dot: String(it.stage || "").toLowerCase() === "ready" ? "bg-emerald-400" : "bg-amber-400",
    }));
  }, [chipMode, holdingsList, prebuyItems]);

  const handleDebateTicker = (sym: string) => {
    onNavigateHash(
      `#/metis?tab=debate&mode=stock&symbol=${encodeURIComponent(sym)}&foil=contrarian&topic=${encodeURIComponent(
        `Bull vs Bear thesis on ${sym}`
      )}`
    );
  };

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2.5">
      {/* Row 1: Live Alpha Telemetry Strip */}
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <button
          type="button"
          onClick={() => onNavigateHash("#/macro")}
          title="Open Macro Horizon"
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold transition hover:brightness-110 ${quadBadgeCls(
            macro?.quadrant
          )}`}
        >
          <Globe className="w-3.5 h-3.5 shrink-0" />
          <span>{macro?.quadrant || "Macro"}</span>
          {macro?.composite_score !== undefined && (
            <span className="font-mono opacity-85 tabular-nums">
              {macro.composite_score >= 0 ? `+${macro.composite_score}` : macro.composite_score}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => onNavigateHash("#/markets")}
          title="Open 2–5D Tactical Outlook"
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold transition hover:brightness-110 ${tacticalCls(
            tactical?.composite_score
          )}`}
        >
          <Activity className="w-3.5 h-3.5 shrink-0" />
          <span>Tactical</span>
          <span className="font-mono tabular-nums">
            {tactical?.composite_score !== undefined
              ? `${tactical.composite_score >= 0 ? "+" : ""}${tactical.composite_score}`
              : "—"}
          </span>
        </button>

        <button
          type="button"
          onClick={() => onNavigateHash("#/portfolio")}
          title="Open Portfolio"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-700/90 bg-slate-950/70 text-slate-200 hover:border-cyan-500/45 transition tabular-nums"
        >
          <Briefcase className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
          <span className="font-semibold">
            {holdingsCount}/{maxHoldings}
          </span>
          <span className="text-slate-400">
            · Cash {cashPct !== null ? `${cashPct.toFixed(1)}%` : "—"}
          </span>
        </button>

        <button
          type="button"
          onClick={() => onNavigateHash("#/prebuy")}
          title="Open Antechamber"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-700/90 bg-slate-950/70 text-slate-200 hover:border-amber-500/45 transition tabular-nums"
        >
          <Crosshair className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          <span className="font-semibold text-emerald-300">{readyCount}</span>
          <span className="text-slate-400">ready / {prebuyItems.length} staged</span>
        </button>

        {budget && (
          <span
            title="Firecrawl Alexandria daily credit usage"
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-800 bg-slate-950/60 text-slate-400 tabular-nums"
          >
            <Coins className="w-3.5 h-3.5 text-amber-400/90 shrink-0" />
            <span>
              {budget.daily_used}/{budget.daily_cap} cr
            </span>
          </span>
        )}

        <button
          type="button"
          disabled={refreshing}
          onClick={() => void loadTelemetry()}
          title="Refresh telemetry ribbon"
          className="ml-auto p-1.5 rounded-lg border border-slate-800 bg-slate-950/70 text-slate-400 hover:text-cyan-300 hover:border-cyan-500/40 disabled:opacity-50 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
        </button>
      </div>

      {/* Row 2: Clickable Holdings & Antechamber Ticker Chips */}
      <div className="flex items-center gap-2 min-w-0">
        <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950/80 p-0.5 shrink-0 text-[10.5px] font-bold">
          <button
            type="button"
            onClick={() => {
              setChipMode("holdings");
              setSelectedSym(null);
            }}
            className={`px-2 py-1 rounded-md transition ${
              chipMode === "holdings"
                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/35"
                : "text-slate-400 hover:text-slate-200 border border-transparent"
            }`}
          >
            Holdings ({holdingsCount})
          </button>
          <button
            type="button"
            onClick={() => {
              setChipMode("antechamber");
              setSelectedSym(null);
            }}
            className={`px-2 py-1 rounded-md transition ${
              chipMode === "antechamber"
                ? "bg-amber-500/20 text-amber-200 border border-amber-500/35"
                : "text-slate-400 hover:text-slate-200 border border-transparent"
            }`}
          >
            Antechamber ({prebuyItems.length})
          </button>
        </div>

        <div className="flex-1 min-w-0 flex items-center gap-1.5 overflow-x-auto no-scrollbar py-0.5">
          {activeChips.length === 0 ? (
            <span className="text-[11px] text-slate-500 px-1">
              {chipMode === "holdings" ? "No holdings loaded." : "No Antechamber candidates staged."}
            </span>
          ) : (
            activeChips.map((chip) => {
              const active = selectedSym === chip.symbol;
              return (
                <button
                  key={chip.symbol}
                  type="button"
                  onClick={() => setSelectedSym((prev) => (prev === chip.symbol ? null : chip.symbol))}
                  className={`shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-bold transition tabular-nums touch-manipulation ${
                    active
                      ? "border-amber-400/65 bg-amber-500/20 text-amber-100"
                      : "border-slate-800 bg-slate-950/70 text-slate-200 hover:border-cyan-500/45 hover:text-cyan-200"
                  }`}
                >
                  <span className={`w-1.5 h-1.5 rounded-full ${chip.dot}`} />
                  <span>{chip.symbol}</span>
                  {chip.pct !== null && (
                    <span className={`text-[9.5px] font-medium ${chip.pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {chip.pct >= 0 ? "+" : ""}
                      {chip.pct.toFixed(1)}%
                    </span>
                  )}
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Selected Ticker 1-Click Action Strip */}
      {selectedSym && (
        <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80 text-[11px]">
          <span className="font-mono font-bold text-amber-300 px-1.5">{selectedSym}</span>
          <button
            type="button"
            onClick={() =>
              onTriggerPrompt(
                `Run a full Quant dossier on ${selectedSym}: inspect_stock_detail, inspect_target_lock_pt, and get_tactical_outlook_and_bargains (symbol='${selectedSym}'). Give me valuation, durability, Target Lock margin of safety, technical setup, and a clear verdict.`,
                true
              )
            }
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 font-semibold transition"
          >
            <Sparkles className="w-3 h-3" />
            Quant Dossier
          </button>
          <button
            type="button"
            onClick={() =>
              onTriggerPrompt(
                `Call inspect_target_lock_pt for ${selectedSym}. Compare current price vs baseline PT and custom Target Lock PT, bear/base/bull range, key assumptions, and margin of safety.`,
                true
              )
            }
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-200 font-semibold transition"
          >
            <Target className="w-3 h-3 text-cyan-300" />
            Target Lock
          </button>
          <button
            type="button"
            onClick={() =>
              onTriggerPrompt(
                `Run audit_playbook_and_swap with buy_symbol='${selectedSym}' to test adding or swapping into ${selectedSym} under my Playbook rules (holding cap, sector weight, cash buffer, No-Fly check).`,
                true
              )
            }
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-200 font-semibold transition"
          >
            <Briefcase className="w-3 h-3 text-amber-300" />
            Swap Sim
          </button>
          <button
            type="button"
            onClick={() =>
              onTriggerPrompt(
                `Use lookup_alexandria_market_intel for ${selectedSym} with kind='quiver_institutions' and kind='quiver_congress' (5 cr each, SQLite-cached). Summarize notable 13F institutional and Congress flow.`,
                true
              )
            }
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-amber-200 font-semibold transition"
          >
            <Search className="w-3 h-3" />
            Quiver 13F/Congress (5 cr)
          </button>
          <button
            type="button"
            onClick={() => handleDebateTicker(selectedSym)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-rose-500/40 bg-rose-500/15 hover:bg-rose-500/25 text-rose-200 font-semibold transition"
          >
            <Scale className="w-3 h-3" />
            Debate
          </button>
          <button
            type="button"
            onClick={() => onNavigateHash(`#/stock/${encodeURIComponent(selectedSym)}`)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-800 bg-slate-950/70 text-slate-300 hover:text-white transition"
          >
            <ExternalLink className="w-3 h-3" />
            Detail
          </button>
        </div>
      )}
    </div>
  );
};
