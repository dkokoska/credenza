import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRightCircle,
  Bookmark,
  CheckCircle2,
  DollarSign,
  GitCompare,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { PromoteToPortfolioModal } from "../components/PromoteToPortfolioModal";
import type {
  PortfolioHoldingItem,
  PreBuyAiRankResponse,
  PreBuyItem,
  PreBuyPromoteResponse,
  PreBuyScorecardResponse,
  PreBuyStage,
  PreBuySummaryResponse,
} from "../types";
import { fmtPct, fmtPrice, scoreTextColor, tierStyle } from "../utils/format";

interface Props {
  prebuy: PreBuySummaryResponse | null;
  ownedMap: Record<string, PortfolioHoldingItem>;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols: (symbols: string[]) => void;
  onPreBuyUpdated: (next: PreBuySummaryResponse) => void;
  onPromoted: (res: PreBuyPromoteResponse) => void;
}

type StageFilter = "all" | "buy_zone" | "near_zone" | PreBuyStage;
type SortKey = "priority" | "entry_dist" | "score" | "model_upside" | "planned" | "rsi";

function actionBadgeCls(action: string): string {
  if (action === "Buy Now") return "bg-emerald-500/20 border-emerald-500/45 text-emerald-300";
  if (action === "Starter Position") return "bg-cyan-500/20 border-cyan-500/45 text-cyan-300";
  if (action === "Wait for Pullback") return "bg-amber-500/20 border-amber-500/45 text-amber-300";
  return "bg-rose-500/20 border-rose-500/45 text-rose-300";
}

function stageSelectCls(stage: string): string {
  if (stage === "ready") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (stage === "pullback") return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
}

export const PreBuyPage: React.FC<Props> = ({
  prebuy,
  ownedMap,
  onSelectStock,
  onCompareSymbols,
  onPreBuyUpdated,
  onPromoted,
}) => {
  const [stageFilter, setStageFilter] = useState<StageFilter>("all");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("priority");
  const [selectedCompare, setSelectedCompare] = useState<string[]>([]);

  // Stage New Stock form
  const [symInput, setSymInput] = useState("");
  const [stageInput, setStageInput] = useState<PreBuyStage>("ready");
  const [entryInput, setEntryInput] = useState("");
  const [stopInput, setStopInput] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [plannedInput, setPlannedInput] = useState("");
  const [notesInput, setNotesInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Inline edit state
  const [editingSym, setEditingSym] = useState<string | null>(null);
  const [editEntry, setEditEntry] = useState("");
  const [editStop, setEditStop] = useState("");
  const [editTarget, setEditTarget] = useState("");
  const [editPlanned, setEditPlanned] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // Promote modal
  const [promoteItem, setPromoteItem] = useState<PreBuyItem | null>(null);

  // AI Pre-Buy Ranker & Automation
  const [ranker, setRanker] = useState<PreBuyAiRankResponse | null>(null);
  const [rankerLoading, setRankerLoading] = useState(false);
  const [rankerError, setRankerError] = useState<string | null>(null);
  const [valRefreshing, setValRefreshing] = useState(false);
  const [autoPlanning, setAutoPlanning] = useState(false);
  const [scorecardOpen, setScorecardOpen] = useState(false);
  const [scorecard, setScorecard] = useState<PreBuyScorecardResponse | null>(null);
  const [scorecardLoading, setScorecardLoading] = useState(false);
  const [discoveryOpen, setDiscoveryOpen] = useState(true);
  const extLoadedKeyRef = useRef<string>("");

  useEffect(() => {
    if (!prebuy) return;
    let active = true;
    api
      .getCachedPreBuyRanker()
      .then((res) => {
        if (active) setRanker(res ?? null);
      })
      .catch(() => {
        // non-fatal
      });
    return () => {
      active = false;
    };
  }, [prebuy?.total_count]);

  useEffect(() => {
    if (!prebuy || prebuy.total_count === 0) return;
    const key = prebuy.items.map((it) => it.symbol).join(",");
    if (!key || extLoadedKeyRef.current === key) return;
    extLoadedKeyRef.current = key;
    let active = true;
    api
      .getPreBuy(true)
      .then((extRes) => {
        if (active) {
          onPreBuyUpdated(extRes);
        }
      })
      .catch(() => {
        // Non-fatal extended-hours enrichment
      });
    return () => {
      active = false;
    };
  }, [prebuy, onPreBuyUpdated]);

  const parseOptNum = (raw: string): number | null => {
    const t = raw.trim();
    if (!t) return null;
    const n = Number(t);
    return Number.isFinite(n) ? n : null;
  };

  const handleStageSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = symInput.trim().toUpperCase();
    if (!sym) return;
    setSubmitting(true);
    setError(null);
    try {
      const next = await api.upsertPreBuy({
        symbol: sym,
        stage: stageInput,
        target_entry: parseOptNum(entryInput),
        stop_loss: parseOptNum(stopInput),
        price_target: parseOptNum(targetInput),
        planned_amount: parseOptNum(plannedInput),
        notes: notesInput.trim(),
      });
      onPreBuyUpdated(next);
      setSymInput("");
      setEntryInput("");
      setStopInput("");
      setTargetInput("");
      setPlannedInput("");
      setNotesInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stage stock");
    } finally {
      setSubmitting(false);
    }
  };

  const handleQuickStageChange = async (symbol: string, stage: PreBuyStage) => {
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, { stage });
      onPreBuyUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update stage");
    }
  };

  const handleRemove = async (symbol: string) => {
    setError(null);
    try {
      const next = await api.deletePreBuy(symbol);
      onPreBuyUpdated(next);
      setSelectedCompare((prev) => prev.filter((s) => s !== symbol));
      if (editingSym === symbol) setEditingSym(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove item");
    }
  };

  const openEditor = (it: PreBuyItem) => {
    if (editingSym === it.symbol) {
      setEditingSym(null);
      return;
    }
    setEditingSym(it.symbol);
    setEditEntry(it.target_entry !== null && it.target_entry !== undefined ? String(it.target_entry) : "");
    setEditStop(it.stop_loss !== null && it.stop_loss !== undefined ? String(it.stop_loss) : "");
    setEditTarget(it.price_target !== null && it.price_target !== undefined ? String(it.price_target) : "");
    setEditPlanned(it.planned_amount !== null && it.planned_amount !== undefined ? String(it.planned_amount) : "");
    setEditNotes(it.notes || "");
  };

  const handleSaveEdit = async (symbol: string) => {
    setSavingEdit(true);
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, {
        target_entry: parseOptNum(editEntry),
        stop_loss: parseOptNum(editStop),
        price_target: parseOptNum(editTarget),
        planned_amount: parseOptNum(editPlanned),
        notes: editNotes.trim(),
      });
      onPreBuyUpdated(next);
      setEditingSym(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save plan");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleRunRanker = async (force = false, localOnly = false) => {
    setRankerLoading(true);
    setRankerError(null);
    try {
      const res = await api.generatePreBuyRanker(force, localOnly);
      setRanker(res);
    } catch (err) {
      setRankerError(err instanceof Error ? err.message : "AI Pre-Buy Ranker failed");
    } finally {
      setRankerLoading(false);
    }
  };

  const handleAutoPlanAll = async (symbol?: string, overwrite = false) => {
    setAutoPlanning(true);
    setError(null);
    try {
      const updated = await api.autoPlanPreBuy({
        ...(symbol ? { symbol } : {}),
        sizing_mode: "portfolio_pct",
        portfolio_pct: 2.0,
        overwrite,
      });
      onPreBuyUpdated(updated);
      if (symbol && editingSym === symbol) {
        const refRow = updated.items.find((x) => x.symbol === symbol);
        if (refRow) {
          setEditEntry(refRow.target_entry != null ? String(refRow.target_entry) : "");
          setEditStop(refRow.stop_loss != null ? String(refRow.stop_loss) : "");
          setEditTarget(refRow.price_target != null ? String(refRow.price_target) : "");
          setEditPlanned(refRow.planned_amount != null ? String(refRow.planned_amount) : "");
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to auto-plan trade");
    } finally {
      setAutoPlanning(false);
    }
  };

  const handleApplySuggestedSize = async (symbol: string, amount: number) => {
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, { planned_amount: Math.round(amount * 100) / 100 });
      onPreBuyUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply suggested allocation");
    }
  };

  const handleStageDiscovery = async (symbol: string) => {
    setError(null);
    try {
      await api.upsertPreBuy({ symbol, stage: "pullback" });
      const planned = await api.autoPlanPreBuy({
        symbol,
        sizing_mode: "portfolio_pct",
        portfolio_pct: 2.0,
        overwrite: true,
      });
      onPreBuyUpdated(planned);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to stage ${symbol}`);
    }
  };

  const handleToggleScorecard = async () => {
    const nextOpen = !scorecardOpen;
    setScorecardOpen(nextOpen);
    if (nextOpen && !scorecard && !scorecardLoading) {
      setScorecardLoading(true);
      try {
        const sc = await api.getPreBuyScorecard();
        setScorecard(sc);
      } catch {
        // non-fatal
      } finally {
        setScorecardLoading(false);
      }
    }
  };

  const toggleCompareSym = (sym: string) => {
    setSelectedCompare((prev) => {
      if (prev.includes(sym)) return prev.filter((s) => s !== sym);
      if (prev.length >= 4) return [...prev.slice(1), sym];
      return [...prev, sym];
    });
  };

  const displayedItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (prebuy?.items ?? []).filter((it) => {
      if (stageFilter === "buy_zone" && !it.in_buy_zone) return false;
      if (stageFilter === "near_zone" && !(it.near_buy_zone && !it.in_buy_zone)) return false;
      if (
        (stageFilter === "ready" || stageFilter === "pullback" || stageFilter === "researching") &&
        it.stage !== stageFilter
      ) {
        return false;
      }
      if (q) {
        return (
          it.symbol.toLowerCase().includes(q) ||
          (it.name || "").toLowerCase().includes(q) ||
          (it.sector || "").toLowerCase().includes(q) ||
          (it.notes || "").toLowerCase().includes(q)
        );
      }
      return true;
    });

    if (sortBy === "priority") return list;
    return [...list].sort((a, b) => {
      if (sortBy === "entry_dist") {
        const av = a.pct_to_entry ?? 9999;
        const bv = b.pct_to_entry ?? 9999;
        return av - bv;
      }
      if (sortBy === "score") {
        return (b.composite_score ?? -1) - (a.composite_score ?? -1);
      }
      if (sortBy === "model_upside") {
        return (b.model_upside_pct ?? -999) - (a.model_upside_pct ?? -999);
      }
      if (sortBy === "planned") {
        return (b.planned_amount ?? -1) - (a.planned_amount ?? -1);
      }
      if (sortBy === "rsi") {
        return (a.rsi_14 ?? 999) - (b.rsi_14 ?? 999);
      }
      return 0;
    });
  }, [prebuy, stageFilter, search, sortBy]);

  const compareTargets =
    selectedCompare.length >= 2
      ? selectedCompare
      : (prebuy?.items ?? []).slice(0, 4).map((i) => i.symbol);

  const handleRefreshValuations = async () => {
    const syms = (prebuy?.items ?? []).map((i) => i.symbol);
    if (syms.length === 0 || valRefreshing) return;
    setValRefreshing(true);
    setError(null);
    try {
      await api.refreshValuations(syms, false);
      const updated = await api.getPreBuy(true);
      onPreBuyUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh model price targets");
    } finally {
      setValRefreshing(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Bookmark className="w-5 h-5 text-cyan-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Pre-Buy Pad &amp; Trade Staging Queue</h1>
            <p className="text-xs text-slate-400">
              Track target entry zones, position sizing against portfolio cash, R:R setups, and AI buy-priority rankings before committing capital
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(prebuy?.items?.length ?? 0) > 0 && (
            <button
              type="button"
              onClick={() => void handleAutoPlanAll(undefined, false)}
              disabled={autoPlanning}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-semibold disabled:opacity-50 transition"
              title="Fill missing Entry, Stop, Target, and Planned Size across queue using support anchors"
            >
              {autoPlanning ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              Auto-Plan Missing
            </button>
          )}
          <button
            type="button"
            onClick={() => void handleToggleScorecard()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-semibold transition"
            title="View execution slippage and live returns for promoted Pre-Buy entries"
          >
            Scorecard
          </button>
          {(prebuy?.items?.length ?? 0) > 0 && (
            <button
              type="button"
              onClick={handleRefreshValuations}
              disabled={valRefreshing}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 text-xs font-semibold disabled:opacity-50 transition"
              title="Compute cycle-adjusted Model Price Targets for staged candidates"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${valRefreshing ? "animate-spin" : ""}`} />
              {valRefreshing ? "Computing Model PTs..." : "Refresh Model PTs"}
            </button>
          )}
          {compareTargets.length >= 2 && (
            <button
              type="button"
              onClick={() => onCompareSymbols(compareTargets)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-cyan-500/40 text-cyan-300 text-xs font-semibold"
            >
              <GitCompare className="w-4 h-4" />
              {selectedCompare.length >= 2
                ? `Compare Selected (${selectedCompare.length})`
                : `Compare Top ${compareTargets.length}`}
            </button>
          )}
        </div>
      </div>

      {/* 4-Card KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-1">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
            Staged Candidates
          </div>
          <div className="text-2xl font-bold text-slate-100 tabular-nums">
            {prebuy?.total_count ?? 0}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            <span className="text-emerald-300 font-semibold">{prebuy?.ready_count ?? 0} Ready</span> ·{" "}
            <span className="text-amber-300 font-semibold">{prebuy?.pullback_count ?? 0} Pullback</span> ·{" "}
            <span className="text-cyan-300 font-semibold">{prebuy?.researching_count ?? 0} Research</span>
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-1">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
            In Buy Zone (Price ≤ Entry)
          </div>
          <div
            className={`text-2xl font-bold tabular-nums ${
              (prebuy?.in_buy_zone_count ?? 0) > 0 ? "text-emerald-400" : "text-slate-300"
            }`}
          >
            {prebuy?.in_buy_zone_count ?? 0}
          </div>
          <div className="text-[11px] text-slate-500">
            Live price at or below your staged entry
            {(prebuy?.near_buy_zone_count ?? 0) > 0 && (
              <span className="text-cyan-300 font-semibold">
                {" "}
                · {prebuy?.near_buy_zone_count} near (+2.5%)
              </span>
            )}
          </div>
          {((prebuy?.extended_in_buy_zone_count ?? 0) > 0 || (prebuy?.extended_near_buy_zone_count ?? 0) > 0) && (
            <div className="text-[11px] text-amber-300 font-semibold tabular-nums">
              {prebuy?.extended_session === "pre" ? "Pre-Mkt" : "After-Hrs"}:{" "}
              {prebuy?.extended_in_buy_zone_count ?? 0} in zone
              {(prebuy?.extended_near_buy_zone_count ?? 0) > 0
                ? ` · ${prebuy?.extended_near_buy_zone_count} near`
                : ""}
            </div>
          )}
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
            <span>Cash vs. Staged Capital</span>
            <DollarSign className="w-3.5 h-3.5 text-cyan-400" />
          </div>
          <div className="text-lg font-bold text-slate-100 tabular-nums">
            ${(prebuy?.total_planned_amount ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 })}{" "}
            <span className="text-xs font-normal text-slate-400">
              / ${(prebuy?.portfolio_cash ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 })} cash
            </span>
          </div>
          <div
            className={`text-[11px] font-semibold tabular-nums ${
              (prebuy?.cash_remaining_after_plan ?? 0) < 0 ? "text-rose-400" : "text-emerald-400"
            }`}
          >
            Remaining after plan: $
            {(prebuy?.cash_remaining_after_plan ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 })}
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-1">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
            Earnings Caution (&le; 7d)
          </div>
          <div
            className={`text-2xl font-bold tabular-nums ${
              (prebuy?.earnings_warning_count ?? 0) > 0 ? "text-amber-300" : "text-slate-300"
            }`}
          >
            {prebuy?.earnings_warning_count ?? 0}
          </div>
          <div className="text-[11px] text-slate-500">
            Staged names reporting within 7 days
          </div>
        </div>
      </div>

      {/* Execution Scorecard Drawer */}
      {scorecardOpen && (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-100">Pre-Buy Execution Scorecard</h2>
              <p className="text-[11px] text-slate-400">
                Tracks entry slippage vs staged target and post-promotion return across every promoted tranche
              </p>
            </div>
            {scorecardLoading && <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />}
          </div>
          {scorecard && scorecard.total_promotions > 0 ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs tabular-nums">
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Promotions</div>
                  <div className="text-base font-bold text-slate-100">{scorecard.total_promotions}</div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Win Rate</div>
                  <div className="text-base font-bold text-emerald-300">
                    {scorecard.win_rate_pct != null ? `${scorecard.win_rate_pct.toFixed(1)}%` : "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Avg Return Since Promote</div>
                  <div
                    className={`text-base font-bold ${
                      (scorecard.avg_return_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                    }`}
                  >
                    {scorecard.avg_return_pct != null
                      ? `${scorecard.avg_return_pct >= 0 ? "+" : ""}${scorecard.avg_return_pct.toFixed(2)}%`
                      : "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Avg Entry Slippage</div>
                  <div className="text-base font-bold text-cyan-300">
                    {scorecard.avg_slippage_pct != null
                      ? `${scorecard.avg_slippage_pct >= 0 ? "+" : ""}${scorecard.avg_slippage_pct.toFixed(2)}%`
                      : "—"}
                  </div>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-[11px] text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-500 uppercase">
                      <th className="py-1.5 pr-3">Ticker</th>
                      <th className="py-1.5 px-2">Tranche</th>
                      <th className="py-1.5 px-2 text-right">Staged Entry</th>
                      <th className="py-1.5 px-2 text-right">Fill</th>
                      <th className="py-1.5 px-2 text-right">Live</th>
                      <th className="py-1.5 px-2 text-right">Slippage</th>
                      <th className="py-1.5 pl-2 text-right">Return</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 tabular-nums">
                    {scorecard.outcomes.slice(0, 8).map((o, idx) => (
                      <tr key={`${o.symbol}-${idx}`}>
                        <td className="py-1.5 pr-3 font-bold text-cyan-300">{o.symbol}</td>
                        <td className="py-1.5 px-2 text-slate-400">#{o.tranche_num}</td>
                        <td className="py-1.5 px-2 text-right text-slate-400">
                          {o.staged_target_entry != null ? fmtPrice(o.staged_target_entry) : "—"}
                        </td>
                        <td className="py-1.5 px-2 text-right text-slate-200">{fmtPrice(o.exec_price)}</td>
                        <td className="py-1.5 px-2 text-right text-slate-200">{fmtPrice(o.current_price)}</td>
                        <td className="py-1.5 px-2 text-right text-slate-300">
                          {o.slippage_pct != null ? `${o.slippage_pct >= 0 ? "+" : ""}${o.slippage_pct.toFixed(2)}%` : "—"}
                        </td>
                        <td
                          className={`py-1.5 pl-2 text-right font-semibold ${
                            (o.return_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {o.return_pct != null ? `${o.return_pct >= 0 ? "+" : ""}${o.return_pct.toFixed(2)}%` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="text-slate-500">No promoted entries logged yet.</div>
          )}
        </div>
      )}

      {/* Stage Stock Form */}
      <form
        onSubmit={(e) => void handleStageSubmit(e)}
        className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3"
      >
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
            <Plus className="w-3.5 h-3.5" />
            Stage New Candidate &amp; Trade Plan
          </span>
          <span className="text-[11px] text-slate-500">All fields except Ticker &amp; Stage are optional</span>
        </div>

        {error && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-xs">
          <input
            type="text"
            required
            value={symInput}
            onChange={(e) => setSymInput(e.target.value.toUpperCase())}
            placeholder="Ticker (AAPL)"
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 uppercase focus:outline-none focus:border-cyan-400"
          />
          <select
            value={stageInput}
            onChange={(e) => setStageInput(e.target.value as PreBuyStage)}
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          >
            <option value="ready">Ready to Buy</option>
            <option value="pullback">Pullback Watch</option>
            <option value="researching">Researching</option>
          </select>
          <input
            type="number"
            step="any"
            min="0"
            value={entryInput}
            onChange={(e) => setEntryInput(e.target.value)}
            placeholder="Target Entry $"
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <input
            type="number"
            step="any"
            min="0"
            value={stopInput}
            onChange={(e) => setStopInput(e.target.value)}
            placeholder="Stop Loss $"
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <input
            type="number"
            step="any"
            min="0"
            value={targetInput}
            onChange={(e) => setTargetInput(e.target.value)}
            placeholder="Price Target $"
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <input
            type="number"
            step="any"
            min="0"
            value={plannedInput}
            onChange={(e) => setPlannedInput(e.target.value)}
            placeholder="Planned $"
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <input
            type="text"
            value={notesInput}
            onChange={(e) => setNotesInput(e.target.value)}
            placeholder="Entry trigger / thesis"
            className="px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <button
            type="submit"
            disabled={submitting || !symInput.trim()}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
          >
            {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
            Stage Stock
          </button>
        </div>
      </form>

      {/* AI Pre-Buy Ranker Card */}
      <div className="bg-slate-900/70 border border-cyan-500/30 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-cyan-400" />
            <div>
              <h2 className="text-sm font-bold text-slate-100">AI Pre-Buy Ranker</h2>
              <p className="text-[11px] text-slate-400">
                Ranks your staged queue against live Portfolio holdings, sector exposure, available cash, R:R, and earnings risk
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={rankerLoading || (prebuy?.total_count ?? 0) === 0}
              onClick={() => void handleRunRanker(true, true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-semibold disabled:opacity-50"
              title="Run ultra-fast local ranking via loaded Ollama model"
            >
              {rankerLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              Fast Local Rank
            </button>
            <button
              type="button"
              disabled={rankerLoading || (prebuy?.total_count ?? 0) === 0}
              onClick={() => void handleRunRanker(Boolean(ranker), false)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50"
            >
              {rankerLoading ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <RefreshCw className="w-3.5 h-3.5" />
              )}
              {rankerLoading ? "Ranking Queue..." : ranker ? "Refresh Cloud Rank" : "Run Cloud Ranker"}
            </button>
          </div>
        </div>

        {rankerError && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
            {rankerError}
          </div>
        )}

        {ranker ? (
          <div className="space-y-3">
            <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1.5">
              <div className="text-xs font-bold text-cyan-200">{ranker.headline}</div>
              <p className="text-xs text-slate-300 leading-relaxed">{ranker.summary}</p>
              {ranker.cash_plan && (
                <div className="text-[11px] text-emerald-300 pt-1">
                  <strong>Cash Deployment:</strong> {ranker.cash_plan}
                </div>
              )}
            </div>

            {ranker.ranked_picks.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {ranker.ranked_picks.map((pick) => (
                  <div
                    key={pick.symbol}
                    onClick={() => onSelectStock(pick.symbol)}
                    className="rounded-lg bg-slate-950/80 border border-slate-800 hover:border-cyan-500/45 p-3 space-y-1.5 cursor-pointer transition"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-bold text-slate-300 tabular-nums">
                          #{pick.rank}
                        </span>
                        <span className="text-xs font-bold text-cyan-300">{pick.symbol}</span>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded border text-[10px] font-bold ${actionBadgeCls(
                          pick.action
                        )}`}
                      >
                        {pick.action}
                      </span>
                    </div>

                    {pick.suggested_allocation !== null && pick.suggested_allocation !== undefined && (
                      <div className="flex items-center justify-between gap-2 text-[11px] text-slate-300 tabular-nums">
                        <span>
                          Suggested Size:{" "}
                          <strong className="text-emerald-300">
                            ${pick.suggested_allocation.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                          </strong>
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleApplySuggestedSize(pick.symbol, pick.suggested_allocation!);
                          }}
                          className="px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-500/35 text-[10px] font-semibold text-emerald-200"
                        >
                          Apply Size
                        </button>
                      </div>
                    )}

                    <p className="text-[11px] text-slate-400 leading-snug">{pick.rationale}</p>

                    {pick.risk_flag && (
                      <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] text-amber-200">
                        <AlertTriangle className="w-2.5 h-2.5 shrink-0" />
                        {pick.risk_flag}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {ranker.portfolio_fit_notes.length > 0 && (
              <div className="flex flex-wrap gap-2 text-[11px] text-slate-300">
                {ranker.portfolio_fit_notes.map((note, idx) => (
                  <div
                    key={idx}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/70 border border-slate-800"
                  >
                    <CheckCircle2 className="w-3 h-3 text-cyan-400 shrink-0" />
                    <span>{note}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <div className="text-xs text-slate-500">
            Stage one or more candidates and click &ldquo;Run AI Pre-Buy Ranker&rdquo; to prioritize entries against your portfolio cash and sector exposure.
          </div>
        )}
      </div>

      {/* Bargain Radar / Unstaged Discovery Strip */}
      {(prebuy?.discovery_candidates?.length ?? 0) > 0 && (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-2.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-bold uppercase tracking-wider text-emerald-300 text-[11px]">
                Top Bargains Not Staged
              </span>
              {prebuy?.tactical_regime && (
                <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-[10px] text-slate-300">
                  2–5D: {prebuy.tactical_regime} ({(prebuy.tactical_score ?? 0) >= 0 ? "+" : ""}
                  {prebuy.tactical_score ?? 0})
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setDiscoveryOpen((v) => !v)}
              className="text-[11px] text-slate-400 hover:text-slate-200"
            >
              {discoveryOpen ? "Hide" : `Show (${prebuy?.discovery_candidates?.length ?? 0})`}
            </button>
          </div>
          {discoveryOpen && (
            <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-5 gap-2">
              {prebuy!.discovery_candidates!.map((cand) => (
                <div
                  key={cand.symbol}
                  onClick={() => onSelectStock(cand.symbol)}
                  className="rounded-lg bg-slate-950/75 border border-slate-800 hover:border-emerald-500/40 p-2.5 space-y-1.5 cursor-pointer transition"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-bold text-cyan-300">{cand.symbol}</span>
                    <span className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/35 text-[9px] text-emerald-200 font-semibold">
                      {cand.knife_label}
                    </span>
                  </div>
                  <div className="text-[10px] text-slate-400 truncate">
                    {fmtPrice(cand.price)} · Score {cand.composite_score?.toFixed(0) ?? "—"}
                    {cand.bargain_score > 0 ? ` · Bargain ${cand.bargain_score}` : ""}
                  </div>
                  <div className="text-[10px] text-slate-500 truncate" title={cand.headline_reason}>
                    {cand.headline_reason}
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      void handleStageDiscovery(cand.symbol);
                    }}
                    className="w-full py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-[10px] font-semibold"
                  >
                    + Stage &amp; Auto-Plan
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Filters & Staged Candidates Table */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
        <div className="p-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "all", label: `All (${prebuy?.total_count ?? 0})` },
                { id: "buy_zone", label: `In Buy Zone (${prebuy?.in_buy_zone_count ?? 0})` },
                { id: "near_zone", label: `Near Entry (${prebuy?.near_buy_zone_count ?? 0})` },
                { id: "ready", label: `Ready (${prebuy?.ready_count ?? 0})` },
                { id: "pullback", label: `Pullback (${prebuy?.pullback_count ?? 0})` },
                { id: "researching", label: `Research (${prebuy?.researching_count ?? 0})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStageFilter(tab.id)}
                className={`px-2.5 py-1 rounded-lg border transition ${
                  stageFilter === tab.id
                    ? "bg-cyan-500/20 border-cyan-400 text-cyan-200 font-semibold"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter ticker, sector, notes..."
                className="pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
              />
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortKey)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            >
              <option value="priority">Sort: Buy Zone &amp; Stage</option>
              <option value="entry_dist">Sort: Closest to Entry</option>
              <option value="score">Sort: Highest Buy Score</option>
              <option value="model_upside">Sort: Highest Model Upside</option>
              <option value="planned">Sort: Highest Planned $</option>
              <option value="rsi">Sort: Lowest RSI-14</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-2.5 px-3 w-8">Cmp</th>
                <th className="py-2.5 px-2">Ticker</th>
                <th className="py-2.5 px-2">Stage</th>
                <th className="py-2.5 px-2 text-right">Price</th>
                <th className="py-2.5 px-2 text-right">Entry / Gap</th>
                <th className="py-2.5 px-2 text-right">Stop / Target / R:R</th>
                <th className="py-2.5 px-2 text-right">Model PT</th>
                <th className="py-2.5 px-2 text-right">Planned Size</th>
                <th className="py-2.5 px-2 text-right">Score / RSI</th>
                <th className="py-2.5 px-2">Earnings &amp; Notes</th>
                <th className="py-2.5 px-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {displayedItems.length === 0 ? (
                <tr>
                  <td colSpan={11} className="py-12 text-center text-slate-500">
                    No staged candidates yet. Add a ticker above or click &ldquo;+Pre-Buy&rdquo; anywhere in Alpha.
                  </td>
                </tr>
              ) : (
                displayedItems.map((it) => {
                  const isEditing = editingSym === it.symbol;
                  const checked = selectedCompare.includes(it.symbol);
                  return (
                    <React.Fragment key={it.symbol}>
                      <tr
                        onClick={() => onSelectStock(it.symbol)}
                        className={`cursor-pointer transition ${
                          it.in_buy_zone
                            ? "bg-emerald-500/[0.06] hover:bg-emerald-500/10"
                            : "hover:bg-slate-800/40"
                        }`}
                      >
                        <td className="py-2.5 px-3" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleCompareSym(it.symbol)}
                            className="accent-cyan-400"
                            title="Select 2-4 stocks to compare"
                          />
                        </td>
                        <td className="py-2.5 px-2">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="font-bold text-cyan-300">{it.symbol}</span>
                            {it.in_buy_zone && (
                              <span className="px-1.5 py-0.2 rounded bg-emerald-500/25 border border-emerald-400/50 text-[9px] font-bold text-emerald-200">
                                BUY ZONE
                              </span>
                            )}
                            {!it.in_buy_zone && it.near_buy_zone && (
                              <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-400/45 text-[9px] font-bold text-cyan-200">
                                NEAR ENTRY
                              </span>
                            )}
                            {!it.in_buy_zone && it.ext_in_buy_zone && (
                              <span className="px-1.5 py-0.2 rounded bg-amber-500/25 border border-amber-400/50 text-[9px] font-bold text-amber-200">
                                {it.ext_session === "pre" ? "PRE BUY ZONE" : "POST BUY ZONE"}
                              </span>
                            )}
                            {!it.in_buy_zone && !it.ext_in_buy_zone && it.ext_near_buy_zone && (
                              <span className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-400/35 text-[9px] font-semibold text-amber-200">
                                {it.ext_session === "pre" ? "PRE NEAR" : "POST NEAR"}
                              </span>
                            )}
                            {(it.tranches_filled ?? 0) > 0 && (
                              <span className="px-1.5 py-0.2 rounded bg-indigo-500/20 border border-indigo-400/40 text-[9px] font-semibold text-indigo-200">
                                Tranche #{it.tranches_filled}
                              </span>
                            )}
                            {it.is_stale && (
                              <span
                                title={it.stale_reason || `Staged ${it.days_staged ?? 0}d`}
                                className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/35 text-[9px] font-semibold text-amber-300"
                              >
                                Stale {it.days_staged}d
                              </span>
                            )}
                            {it.in_portfolio && (
                              <span className="px-1.5 py-0.2 rounded bg-slate-800 border border-slate-700 text-[9px] font-semibold text-slate-300">
                                OWNED
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-slate-400 truncate max-w-[170px]">
                            {it.name || it.symbol}
                          </div>
                        </td>
                        <td className="py-2.5 px-2" onClick={(e) => e.stopPropagation()}>
                          <select
                            value={it.stage}
                            onChange={(e) =>
                              void handleQuickStageChange(it.symbol, e.target.value as PreBuyStage)
                            }
                            className={`px-2 py-1 rounded border text-[11px] font-semibold bg-slate-950 ${stageSelectCls(
                              it.stage
                            )}`}
                          >
                            <option value="ready">Ready to Buy</option>
                            <option value="pullback">Pullback Watch</option>
                            <option value="researching">Researching</option>
                          </select>
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums font-semibold text-slate-100">
                          <div>{fmtPrice(it.price)}</div>
                          {it.ext_session && it.ext_price != null && (
                            <div
                              className={`text-[10px] font-medium mt-0.5 ${
                                (it.ext_change_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                              }`}
                            >
                              {it.ext_session.toUpperCase()} {fmtPrice(it.ext_price)}
                              {it.ext_change_pct != null && ` (${fmtPct(it.ext_change_pct, true)})`}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums">
                          <div>{it.target_entry ? fmtPrice(it.target_entry) : "—"}</div>
                          {it.pct_to_entry !== null && it.pct_to_entry !== undefined && (
                            <div
                              className={`text-[10px] font-semibold ${
                                it.pct_to_entry <= 0 ? "text-emerald-400" : "text-amber-300"
                              }`}
                            >
                              {it.pct_to_entry > 0 ? `+${it.pct_to_entry}% above` : `${it.pct_to_entry}%`}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums text-[11px]">
                          <div className="text-slate-300">
                            {it.stop_loss ? fmtPrice(it.stop_loss) : "—"} /{" "}
                            {it.price_target ? fmtPrice(it.price_target) : "—"}
                          </div>
                          {it.reward_risk && (
                            <div className="text-cyan-300 font-bold">{it.reward_risk}R</div>
                          )}
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums text-[11px]">
                          {it.model_base_target != null ? (
                            <div
                              className="inline-flex flex-col items-end gap-0.5"
                              title={it.model_pt_summary ?? undefined}
                            >
                              <div className="font-semibold text-slate-100">
                                {fmtPrice(it.model_base_target)}
                              </div>
                              <div className="flex items-center gap-1">
                                {it.model_upside_pct != null && (
                                  <span
                                    className={`text-[10px] font-semibold ${
                                      it.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                    }`}
                                  >
                                    {fmtPct(it.model_upside_pct, true)}
                                  </span>
                                )}
                                {it.model_asymmetry_rr != null && it.model_asymmetry_rr > 0 && (
                                  <span className="text-[10px] text-indigo-300 font-semibold">
                                    {it.model_asymmetry_rr.toFixed(1)}R
                                  </span>
                                )}
                              </div>
                              {it.cycle_risk_level ? (
                                <span
                                  className={`px-1 py-0.2 rounded text-[9px] font-semibold border ${
                                    it.cycle_risk_level === "Low"
                                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                      : it.cycle_risk_level === "Moderate"
                                      ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                      : it.cycle_risk_level === "Elevated"
                                      ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                      : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                  }`}
                                >
                                  {it.cycle_risk_level}
                                </span>
                              ) : (
                                <span
                                  title="Baseline estimate — click Refresh Model PTs for full Cycle Risk & SEC XBRL model"
                                  className="px-1 py-0.2 rounded text-[9px] font-semibold border bg-slate-800 border-slate-700 text-slate-400"
                                >
                                  Est
                                </span>
                              )}
                            </div>
                          ) : (
                            <span className="text-slate-600">—</span>
                          )}
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums">
                          {it.planned_amount ? (
                            <>
                              <div className="font-semibold text-slate-100">
                                ${it.planned_amount.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                              </div>
                              {it.est_shares && (
                                <div className="text-[10px] text-slate-400">
                                  ~{it.est_shares.toFixed(1)} sh
                                </div>
                              )}
                            </>
                          ) : (
                            <span className="text-slate-600">—</span>
                          )}
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            <span className={`font-bold ${scoreTextColor(it.composite_score)}`}>
                              {it.composite_score !== null && it.composite_score !== undefined
                                ? it.composite_score.toFixed(0)
                                : "—"}
                            </span>
                            {it.signal_tier && (
                              <span
                                className={`px-1.5 py-0.2 rounded border text-[9px] font-semibold ${tierStyle(
                                  it.signal_tier
                                )}`}
                              >
                                {it.signal_tier}
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-400">
                            RSI {it.rsi_14 !== null && it.rsi_14 !== undefined ? it.rsi_14.toFixed(1) : "—"}
                          </div>
                          {it.knife_label && (
                            <div
                              className={`text-[9.5px] font-semibold mt-0.5 ${
                                it.knife_status === "falling_knife"
                                  ? "text-rose-300"
                                  : it.knife_status === "stabilized"
                                  ? "text-emerald-300"
                                  : "text-slate-400"
                              }`}
                              title={it.recommended_tranche_label || ""}
                            >
                              {it.knife_label}
                              {it.recommended_tranche_label ? ` · ${it.recommended_tranche_label}` : ""}
                            </div>
                          )}
                          {it.ai_verdict && (
                            <div className="mt-1 flex justify-end">
                              <AiRatingBadge
                                compact
                                verdict={it.ai_verdict}
                                conviction={it.ai_conviction}
                                generatedAt={it.ai_memo_at}
                              />
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-2 max-w-[280px]">
                          {it.earnings_soon && (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.2 rounded bg-amber-500/20 border border-amber-500/40 text-[10px] font-semibold text-amber-200 mb-0.5">
                              <AlertTriangle className="w-2.5 h-2.5" />
                              Earnings in {it.earnings_days}d
                            </span>
                          )}
                          {it.notes && (
                            <div className="text-[11px] text-slate-300 truncate" title={it.notes}>
                              {it.notes}
                            </div>
                          )}
                          {it.model_pt_summary && !it.notes?.includes("Model PT (") && (
                            <div
                              className={`text-[10.5px] truncate ${
                                it.in_buy_zone || it.near_buy_zone
                                  ? "text-emerald-200/90 font-medium"
                                  : "text-slate-300"
                              }`}
                              title={it.model_pt_summary}
                            >
                              {it.model_pt_summary}
                            </div>
                          )}
                          {!it.notes && !it.model_pt_summary && (
                            <div className="text-[11px] text-slate-600">—</div>
                          )}
                        </td>
                        <td className="py-2.5 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => openEditor(it)}
                              className="p-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-slate-300"
                              title="Edit trade plan"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setPromoteItem(it)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/40 text-emerald-300 text-[11px] font-semibold"
                              title="Promote to Portfolio holding"
                            >
                              <ArrowRightCircle className="w-3.5 h-3.5" />
                              Promote
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleRemove(it.symbol)}
                              className="p-1.5 rounded-lg bg-slate-950 hover:bg-rose-500/20 border border-slate-800 text-slate-400 hover:text-rose-300"
                              title="Remove from Pre-Buy Pad"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                      {isEditing && (
                        <tr className="bg-slate-950/80">
                          <td colSpan={11} className="px-4 py-3 space-y-2.5">
                            <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                              <span className="text-slate-500 uppercase tracking-wider mr-1">Anchors:</span>
                              {it.price != null && it.price > 0 && (
                                <button
                                  type="button"
                                  onClick={() => setEditEntry(String(Number(it.price!.toFixed(2))))}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                                >
                                  Live {fmtPrice(it.price)}
                                </button>
                              )}
                              {it.sma_50 != null && it.sma_50 > 0 && (
                                <button
                                  type="button"
                                  onClick={() => setEditEntry(String(Number(it.sma_50!.toFixed(2))))}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300"
                                >
                                  SMA-50 {fmtPrice(it.sma_50)}
                                </button>
                              )}
                              {it.sma_200 != null && it.sma_200 > 0 && (
                                <button
                                  type="button"
                                  onClick={() => setEditEntry(String(Number(it.sma_200!.toFixed(2))))}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-emerald-300"
                                >
                                  SMA-200 {fmtPrice(it.sma_200)}
                                </button>
                              )}
                              {it.model_bear_target != null && it.model_bear_target > 0 && (
                                <button
                                  type="button"
                                  onClick={() => setEditEntry(String(Number(it.model_bear_target!.toFixed(2))))}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-amber-300"
                                >
                                  Model Bear {fmtPrice(it.model_bear_target)}
                                </button>
                              )}
                              {it.model_base_target != null && it.model_base_target > 0 && (
                                <button
                                  type="button"
                                  onClick={() => setEditTarget(String(Number(it.model_base_target!.toFixed(2))))}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-indigo-300"
                                >
                                  Target: Model Base {fmtPrice(it.model_base_target)}
                                </button>
                              )}
                              <span className="text-slate-600 mx-1">|</span>
                              {[10000, 15000].map((usd) => (
                                <button
                                  key={usd}
                                  type="button"
                                  onClick={() => setEditPlanned(String(usd))}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                                >
                                  ${usd / 1000}k
                                </button>
                              ))}
                              <button
                                type="button"
                                disabled={autoPlanning}
                                onClick={() => void handleAutoPlanAll(it.symbol, true)}
                                className="px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 font-semibold"
                              >
                                Auto-Plan Row
                              </button>
                            </div>
                            <div className="flex flex-wrap items-end gap-2.5 text-xs">
                              <label className="space-y-1">
                                <span className="text-[10px] text-slate-400 block">Target Entry ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  value={editEntry}
                                  onChange={(e) => setEditEntry(e.target.value)}
                                  className="w-28 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-[10px] text-slate-400 block">Stop Loss ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  value={editStop}
                                  onChange={(e) => setEditStop(e.target.value)}
                                  className="w-28 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-[10px] text-slate-400 block">Price Target ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  value={editTarget}
                                  onChange={(e) => setEditTarget(e.target.value)}
                                  className="w-28 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-[10px] text-slate-400 block">Planned Allocation ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  value={editPlanned}
                                  onChange={(e) => setEditPlanned(e.target.value)}
                                  className="w-32 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                />
                              </label>
                              <label className="flex-1 min-w-[200px] space-y-1">
                                <span className="text-[10px] text-slate-400 block">Thesis / Trigger Notes</span>
                                <input
                                  type="text"
                                  value={editNotes}
                                  onChange={(e) => setEditNotes(e.target.value)}
                                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                />
                              </label>
                              <button
                                type="button"
                                disabled={savingEdit}
                                onClick={() => void handleSaveEdit(it.symbol)}
                                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
                              >
                                {savingEdit ? (
                                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                ) : (
                                  <Save className="w-3.5 h-3.5" />
                                )}
                                Save Plan
                              </button>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      <PromoteToPortfolioModal
        item={promoteItem}
        portfolioCash={prebuy?.portfolio_cash ?? 0}
        existingHolding={promoteItem ? ownedMap[promoteItem.symbol] : undefined}
        onClose={() => setPromoteItem(null)}
        onPromoted={(res) => {
          setPromoteItem(null);
          onPromoted(res);
        }}
      />
    </div>
  );
};
