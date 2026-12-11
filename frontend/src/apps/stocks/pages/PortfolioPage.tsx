import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BarChart3,
  Briefcase,
  Calendar,
  Check,
  ChevronDown,
  ChevronUp,
  Cpu,
  DollarSign,
  GitCompare,
  History,
  Minus,
  Pencil,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Table2,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import { AiRatingBadge, hasQuantAiDivergence } from "../components/AiRatingBadge";
import { daysUntil } from "../components/CatalystsPanel";
import { ClosedTradesPanel } from "../components/ClosedTradesPanel";
import { PortfolioAnalyticsPanels } from "../components/PortfolioAnalyticsPanels";
import { PortfolioChartsPanel } from "../components/PortfolioChartsPanel";
import { PortfolioPerformanceCard } from "../components/PortfolioPerformanceCard";
import { PortfolioTradeModal } from "../components/PortfolioTradeModal";
import type {
  PortfolioAiReviewResponse,
  PortfolioHoldingItem,
  PortfolioSummaryResponse,
  StockSummary,
} from "../types";
import { fmtNum, fmtPct, fmtPrice, scoreTextColor, tierStyle } from "../utils/format";

interface Props {
  watchlist: StockSummary[];
  refreshVersion?: number;
  portfolioVersion?: number;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
  onPortfolioChanged?: () => void;
}

type SortKey =
  | "symbol"
  | "market_value"
  | "weight_pct"
  | "day_pnl"
  | "total_pnl"
  | "total_pnl_pct"
  | "annual_dividend"
  | "composite_score"
  | "model_upside_pct"
  | "rsi_14";

type PortfolioTab = "holdings" | "charts" | "sold" | "activity" | "dividends" | "ai";

function fmtSignedCurrency(val: number): string {
  const sign = val >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(val).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatNextDivDate(
  exDivDate?: string | null,
  payoutDate?: string | null,
  freq?: string | null
): { label: string; tone: "amber" | "cyan" | "emerald" | "muted"; title: string } | null {
  const parseLocal = (raw?: string | null): Date | null => {
    if (!raw) return null;
    const iso = String(raw).trim().slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
    const d = new Date(`${iso}T00:00:00`);
    return Number.isNaN(d.getTime()) ? null : d;
  };
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const daysUntil = (d: Date) => Math.round((d.getTime() - today.getTime()) / 86_400_000);
  const shortFmt = (d: Date) =>
    d.toLocaleDateString("en-US", { month: "short", day: "numeric" });

  const exD = parseLocal(exDivDate);
  const payD = parseLocal(payoutDate);
  if (!exD && !payD) return null;

  const metaParts: string[] = [];
  if (exDivDate) metaParts.push(`Ex-Div: ${String(exDivDate).slice(0, 10)}`);
  if (payoutDate) metaParts.push(`Pay Date: ${String(payoutDate).slice(0, 10)}`);
  if (freq) metaParts.push(`Frequency: ${freq}`);
  const title = metaParts.join(" · ");

  const daysEx = exD ? daysUntil(exD) : null;
  const daysPay = payD ? daysUntil(payD) : null;

  if (exD && daysEx !== null && daysEx >= 0) {
    return {
      label: daysEx <= 14 ? `Ex ${shortFmt(exD)} · ${daysEx}d` : `Ex ${shortFmt(exD)}`,
      tone: daysEx <= 14 ? "amber" : "cyan",
      title,
    };
  }
  if (payD && daysPay !== null && daysPay >= 0) {
    return {
      label: `Pay ${shortFmt(payD)}`,
      tone: "emerald",
      title,
    };
  }
  if (exD) {
    return { label: `Ex ${shortFmt(exD)}`, tone: "muted", title };
  }
  if (payD) {
    return { label: `Pay ${shortFmt(payD)}`, tone: "muted", title };
  }
  return null;
}

function gradeBadgeStyle(grade: string): string {
  if (grade.startsWith("A")) return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (grade.startsWith("B")) return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  if (grade.startsWith("C")) return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  return "bg-rose-500/15 border-rose-500/40 text-rose-300";
}

export const PortfolioPage: React.FC<Props> = ({
  watchlist,
  refreshVersion = 0,
  portfolioVersion = 0,
  onSelectStock,
  onCompareSymbols,
  onPortfolioChanged,
}) => {
  const [data, setData] = useState<PortfolioSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<PortfolioTab>("holdings");
  const [showAddForm, setShowAddForm] = useState(false);

  // Cash form
  const [cashInput, setCashInput] = useState("0");
  const [cashApyInput, setCashApyInput] = useState("3.25");
  const [savingCash, setSavingCash] = useState(false);

  // Add holding form
  const [symbolInput, setSymbolInput] = useState("");
  const [sharesInput, setSharesInput] = useState("");
  const [costInput, setCostInput] = useState("");
  const [stopInput, setStopInput] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [targetWtInput, setTargetWtInput] = useState("");
  const [notesInput, setNotesInput] = useState("");
  const [addAdjustCash, setAddAdjustCash] = useState(true);
  const [adding, setAdding] = useState(false);

  // Inline row editing & delete confirmation
  const [editingSym, setEditingSym] = useState<string | null>(null);
  const [editShares, setEditShares] = useState("");
  const [editCost, setEditCost] = useState("");
  const [editStop, setEditStop] = useState("");
  const [editTarget, setEditTarget] = useState("");
  const [editTargetWt, setEditTargetWt] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editAdjustCash, setEditAdjustCash] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [confirmDeleteSym, setConfirmDeleteSym] = useState<string | null>(null);

  // Trade modal & quick cash flow
  const [tradeTarget, setTradeTarget] = useState<{
    holding: PortfolioHoldingItem;
    action: "buy" | "sell";
  } | null>(null);
  const [cashFlowMode, setCashFlowMode] = useState<"deposit" | "withdraw" | null>(null);
  const [cashFlowAmt, setCashFlowAmt] = useState("");
  const [cashFlowLoading, setCashFlowLoading] = useState(false);

  // Sorting
  const [sortKey, setSortKey] = useState<SortKey>("market_value");
  const [sortAsc, setSortAsc] = useState(false);

  // AI Portfolio Health Review
  const [review, setReview] = useState<PortfolioAiReviewResponse | null>(null);
  const [reviewStale, setReviewStale] = useState(false);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [valRefreshing, setValRefreshing] = useState(false);
  const portfolioReqSeqRef = useRef(0);

  const syncCashFields = (res: PortfolioSummaryResponse) => {
    setData(res);
    setCashInput(String(res.cash));
    if (res.cash_apy_pct != null) {
      setCashApyInput(String(res.cash_apy_pct));
    }
  };

  const loadPortfolio = async () => {
    const seq = ++portfolioReqSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getPortfolio(false);
      if (portfolioReqSeqRef.current !== seq) return;
      syncCashFields(res);
      if (res.holdings.length > 0) {
        void api
          .getPortfolio(true)
          .then((extRes) => {
            if (portfolioReqSeqRef.current === seq) {
              syncCashFields(extRes);
            }
          })
          .catch(() => {
            // Non-fatal extended-hours enrichment
          });
      }
    } catch (err) {
      if (portfolioReqSeqRef.current === seq) {
        setError(err instanceof Error ? err.message : "Failed to load portfolio");
      }
    } finally {
      if (portfolioReqSeqRef.current === seq) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    loadPortfolio();
  }, [refreshVersion, portfolioVersion]);

  useEffect(() => {
    api
      .getCachedPortfolioReview()
      .then((res) => {
        if (res) setReview(res);
      })
      .catch(() => {});
  }, []);

  const handleRefreshValuations = async () => {
    const syms = (data?.holdings ?? []).map((h) => h.symbol);
    if (syms.length === 0 || valRefreshing) return;
    setValRefreshing(true);
    setError(null);
    try {
      await api.refreshValuations(syms, false);
      await loadPortfolio();
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute model price targets");
    } finally {
      setValRefreshing(false);
    }
  };

  const handleSaveCash = async (e: React.FormEvent) => {
    e.preventDefault();
    const num = Number(cashInput);
    const apy = Number(cashApyInput);
    if (!Number.isFinite(num) || num < 0) {
      setError("Cash balance must be a valid non-negative number.");
      return;
    }
    if (!Number.isFinite(apy) || apy < 0 || apy > 25) {
      setError("Cash APY % must be between 0 and 25.");
      return;
    }
    setSavingCash(true);
    setError(null);
    try {
      const res = await api.updatePortfolioCash(num, apy);
      syncCashFields(res);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update cash balance");
    } finally {
      setSavingCash(false);
    }
  };

  const handleCashFlow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cashFlowMode) return;
    const amt = Number(cashFlowAmt);
    if (!Number.isFinite(amt) || amt <= 0) {
      setError("Enter a positive dollar amount for cash flow.");
      return;
    }
    setCashFlowLoading(true);
    setError(null);
    try {
      const res = await api.applyPortfolioCashFlow({
        action: cashFlowMode,
        amount: amt,
      });
      syncCashFields(res);
      setCashFlowAmt("");
      setCashFlowMode(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record cash flow");
    } finally {
      setCashFlowLoading(false);
    }
  };

  const addEstValue = useMemo(() => {
    const sh = Number(sharesInput);
    if (!Number.isFinite(sh) || sh <= 0) return null;
    const sym = symbolInput.trim().toUpperCase();
    const wlMatch = watchlist?.find((w) => w.symbol.toUpperCase() === sym);
    const holdingMatch = data?.holdings.find((h) => h.symbol.toUpperCase() === sym);
    const px =
      (Number(costInput) > 0 ? Number(costInput) : null) ??
      wlMatch?.price ??
      holdingMatch?.price ??
      null;
    if (!px || px <= 0) return null;
    return sh * px;
  }, [sharesInput, costInput, symbolInput, watchlist, data]);

  const applyPositionSizePct = (pct: number) => {
    if (!data || data.total_value <= 0) return;
    const sym = symbolInput.trim().toUpperCase();
    const wlMatch = watchlist?.find((w) => w.symbol.toUpperCase() === sym);
    const holdingMatch = data.holdings.find((h) => h.symbol.toUpperCase() === sym);
    const refPrice =
      (Number(costInput) > 0 ? Number(costInput) : null) ??
      wlMatch?.price ??
      holdingMatch?.price ??
      null;
    if (!refPrice || refPrice <= 0) {
      setError("Enter an Avg Cost ($) or select a ticker with a current price to size by %.");
      return;
    }
    const targetDollars = data.total_value * (pct / 100);
    const computedShares = Math.max(0.01, Math.floor((targetDollars / refPrice) * 100) / 100);
    setSharesInput(String(computedShares));
    if (!costInput.trim() && refPrice > 0) {
      setCostInput(refPrice.toFixed(2));
    }
    if (!targetWtInput.trim()) {
      setTargetWtInput(String(pct));
    }
    setError(null);
  };

  const handleAddHolding = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = symbolInput.trim().toUpperCase();
    const shares = Number(sharesInput);
    const avg_cost = Number(costInput);
    const stop_loss = stopInput.trim() ? Number(stopInput) : null;
    const price_target = targetInput.trim() ? Number(targetInput) : null;
    const target_weight_pct = targetWtInput.trim() ? Number(targetWtInput) : null;
    if (!sym || !Number.isFinite(shares) || shares <= 0 || !Number.isFinite(avg_cost) || avg_cost < 0) {
      setError("Enter a valid ticker symbol, positive share count, and non-negative cost basis.");
      return;
    }
    if (
      (stop_loss !== null && (!Number.isFinite(stop_loss) || stop_loss < 0)) ||
      (price_target !== null && (!Number.isFinite(price_target) || price_target < 0)) ||
      (target_weight_pct !== null && (!Number.isFinite(target_weight_pct) || target_weight_pct < 0 || target_weight_pct > 100))
    ) {
      setError("Stop loss, target price, and target weight % (0–100) must be valid numbers.");
      return;
    }
    setAdding(true);
    setError(null);
    try {
      const res = await api.addPortfolioHolding({
        symbol: sym,
        shares,
        avg_cost,
        stop_loss,
        price_target,
        target_weight_pct,
        notes: notesInput.trim(),
        adjust_cash: addAdjustCash,
      });
      syncCashFields(res);
      setSymbolInput("");
      setSharesInput("");
      setCostInput("");
      setStopInput("");
      setTargetInput("");
      setTargetWtInput("");
      setNotesInput("");
      setShowAddForm(false);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add holding");
    } finally {
      setAdding(false);
    }
  };

  const startEditing = (h: PortfolioHoldingItem) => {
    setConfirmDeleteSym(null);
    setEditingSym(h.symbol);
    setEditShares(String(h.shares));
    setEditCost(String(h.avg_cost));
    setEditStop(h.stop_loss != null ? String(h.stop_loss) : "");
    setEditTarget(h.price_target != null ? String(h.price_target) : "");
    setEditTargetWt(h.target_weight_pct != null ? String(h.target_weight_pct) : "");
    setEditNotes(h.notes || "");
    setEditAdjustCash(false);
  };

  const handleSaveEdit = async (sym: string) => {
    const shares = Number(editShares);
    const avg_cost = Number(editCost);
    const stop_loss = editStop.trim() ? Number(editStop) : null;
    const price_target = editTarget.trim() ? Number(editTarget) : null;
    const target_weight_pct = editTargetWt.trim() ? Number(editTargetWt) : null;
    if (!Number.isFinite(shares) || shares <= 0 || !Number.isFinite(avg_cost) || avg_cost < 0) {
      setError("Shares must be > 0 and Avg Cost must be ≥ 0.");
      return;
    }
    if (
      (stop_loss !== null && (!Number.isFinite(stop_loss) || stop_loss < 0)) ||
      (price_target !== null && (!Number.isFinite(price_target) || price_target < 0)) ||
      (target_weight_pct !== null && (!Number.isFinite(target_weight_pct) || target_weight_pct < 0 || target_weight_pct > 100))
    ) {
      setError("Stop loss, target price, and target weight % (0–100) must be valid numbers.");
      return;
    }
    setSavingEdit(true);
    setError(null);
    try {
      const res = await api.updatePortfolioHolding(sym, {
        shares,
        avg_cost,
        stop_loss,
        price_target,
        target_weight_pct,
        notes: editNotes.trim(),
        adjust_cash: editAdjustCash,
      });
      syncCashFields(res);
      setEditingSym(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update holding");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (sym: string, adjustCash = false) => {
    setError(null);
    try {
      const res = await api.deletePortfolioHolding(sym, adjustCash);
      syncCashFields(res);
      if (editingSym === sym) setEditingSym(null);
      setConfirmDeleteSym(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete holding");
    }
  };

  const handleRunReview = async (forceRefresh = false, localOnly = false) => {
    setReviewLoading(true);
    setReviewError(null);
    try {
      const res = await api.generatePortfolioReview(forceRefresh, localOnly);
      setReview(res);
      setReviewStale(false);
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Failed to run AI portfolio review");
    } finally {
      setReviewLoading(false);
    }
  };

  const sortedHoldings = useMemo(() => {
    const list = [...(data?.holdings ?? [])];
    list.sort((a, b) => {
      if (sortKey === "symbol") {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol);
      }
      const va = (a[sortKey] as number | null | undefined) ?? -Infinity;
      const vb = (b[sortKey] as number | null | undefined) ?? -Infinity;
      return sortAsc ? va - vb : vb - va;
    });
    return list;
  }, [data?.holdings, sortKey, sortAsc]);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) setSortAsc((a) => !a);
    else {
      setSortKey(key);
      setSortAsc(key === "symbol");
    }
  };

  const SortIcon: React.FC<{ col: SortKey }> = ({ col }) => {
    if (sortKey !== col) return <ArrowUpDown className="w-3 h-3 opacity-40" />;
    return sortAsc ? <ArrowUp className="w-3 h-3 text-cyan-400" /> : <ArrowDown className="w-3 h-3 text-cyan-400" />;
  };

  if (loading && !data) {
    return <div className="py-16 text-center text-sm text-slate-400">Loading portfolio...</div>;
  }

  const cashPct = data && data.total_value > 0 ? (data.cash / data.total_value) * 100 : 0;

  return (
    <div className="space-y-6">
      {/* Header & Cash Control */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <Briefcase className="w-5 h-5 text-cyan-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Portfolio Tracker</h1>
            <p className="text-xs text-slate-400">
              Editable holdings, live unrealized P&amp;L, projected dividends, and quant risk monitoring
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {(data?.holdings?.length ?? 0) >= 2 && onCompareSymbols && (
            <button
              type="button"
              onClick={() => onCompareSymbols(sortedHoldings.slice(0, 4).map((h) => h.symbol))}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
              title="Compare top holdings side-by-side"
            >
              <GitCompare className="w-3.5 h-3.5 text-cyan-400" />
              Compare Holdings
            </button>
          )}
          {(data?.holdings?.length ?? 0) > 0 && (
            <button
              type="button"
              onClick={handleRefreshValuations}
              disabled={valRefreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 text-xs font-semibold disabled:opacity-50 transition"
              title="Compute cycle-adjusted Model Price Targets for all held positions"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${valRefreshing ? "animate-spin" : ""}`} />
              {valRefreshing ? "Computing Model PTs..." : "Refresh Model PTs"}
            </button>
          )}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <form onSubmit={handleSaveCash} className="flex flex-wrap items-center gap-2">
            <span className="text-slate-400 font-medium">Cash ($):</span>
            <div className="relative">
              <DollarSign className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="number"
                step="any"
                min={0}
                value={cashInput}
                onChange={(e) => setCashInput(e.target.value)}
                className="w-28 pl-7 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
              />
            </div>
            <span className="text-slate-400 font-medium">APY (%):</span>
            <input
              type="number"
              step="0.05"
              min={0}
              max={25}
              value={cashApyInput}
              onChange={(e) => setCashApyInput(e.target.value)}
              title="Brokerage cash sweep annual percentage yield"
              className="w-20 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
            />
            <button
              type="submit"
              disabled={savingCash}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium disabled:opacity-50"
            >
              {savingCash ? "Saving..." : "Set Cash"}
            </button>
          </form>

          {cashFlowMode ? (
            <form onSubmit={handleCashFlow} className="flex items-center gap-1.5">
              <div className="relative">
                <DollarSign className="w-3 h-3 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="number"
                  step="any"
                  min="0.01"
                  autoFocus
                  value={cashFlowAmt}
                  onChange={(e) => setCashFlowAmt(e.target.value)}
                  placeholder={cashFlowMode === "deposit" ? "Deposit $" : "Withdraw $"}
                  className="w-28 pl-6 pr-2 py-1.5 rounded-lg bg-slate-950 border border-cyan-500/60 text-slate-100 tabular-nums focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={cashFlowLoading}
                className={`px-2.5 py-1.5 rounded-lg font-semibold ${
                  cashFlowMode === "deposit"
                    ? "bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/50 text-emerald-200"
                    : "bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/50 text-amber-200"
                }`}
              >
                {cashFlowLoading ? "..." : cashFlowMode === "deposit" ? "Deposit" : "Withdraw"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setCashFlowMode(null);
                  setCashFlowAmt("");
                }}
                className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400"
                title="Cancel"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </form>
          ) : (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setCashFlowMode("deposit");
                  setCashFlowAmt("");
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 text-emerald-300 font-medium"
              >
                <Plus className="w-3 h-3" /> Deposit
              </button>
              <button
                type="button"
                onClick={() => {
                  setCashFlowMode("withdraw");
                  setCashFlowAmt("");
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 font-medium"
              >
                <Minus className="w-3 h-3" /> Withdraw
              </button>
            </div>
          )}
        </div>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-rose-400 hover:text-rose-200">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* 5-Card Live Portfolio KPI Header */}
      {data && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Total Portfolio Value</div>
            <div className="text-xl font-bold tabular-nums text-slate-100 mt-1">
              {fmtMoney(data.total_value)}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              Equities {fmtMoney(data.equities_value)} · Cash {cashPct.toFixed(1)}%
            </div>
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">
              {data.day_pnl_label || (data.prepre_rollover ? "Prior Close Day P&L" : "Day's Change")}
            </div>
            <div
              className={`text-xl font-bold tabular-nums mt-1 ${
                data.day_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {fmtSignedCurrency(data.day_pnl)}
            </div>
            <div
              className={`text-[11px] mt-0.5 tabular-nums ${
                (data.day_pnl_pct ?? 0) >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
              }`}
            >
              {data.day_pnl_pct != null ? `${fmtPct(data.day_pnl_pct, true)} total` : "— today"}
              {data.cash > 0 && data.equities_day_pnl_pct != null && (
                <span className="text-slate-400">
                  {" "}
                  · {fmtPct(data.equities_day_pnl_pct, true)} equities
                </span>
              )}
            </div>
            {data.prepre_rollover && (
              <div className="text-[10px] text-amber-300/85 mt-1">
                PREPRE · {data.quote_date || "prior"} close · awaiting 4:00 AM ET
              </div>
            )}
            {data.extended_session && data.extended_pnl != null && (data.extended_quote_count ?? 0) > 0 && (
              <div
                className={`text-[11px] mt-1 tabular-nums font-medium ${
                  data.extended_pnl >= 0 ? "text-emerald-300" : "text-rose-300"
                }`}
                title={`Extended-hours quote coverage: ${data.extended_quote_count} of ${data.holdings.length} holdings`}
              >
                {data.extended_session === "pre" ? "Pre-Mkt Est:" : "After-Hrs:"}{" "}
                {fmtSignedCurrency(data.extended_pnl)}
                {data.extended_pnl_pct != null && ` (${fmtPct(data.extended_pnl_pct, true)})`}
              </div>
            )}
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Total Unrealized P&amp;L</div>
            <div
              className={`text-xl font-bold tabular-nums mt-1 ${
                data.total_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {fmtSignedCurrency(data.total_pnl)}
            </div>
            <div
              className={`text-[11px] mt-0.5 tabular-nums ${
                (data.total_pnl_pct ?? 0) >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
              }`}
            >
              {data.total_pnl_pct != null ? fmtPct(data.total_pnl_pct, true) : "—"} vs cost {fmtMoney(data.total_cost)}
            </div>
            <div className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
              Realized:{" "}
              <span
                className={
                  (data.realized_pnl_total ?? 0) >= 0 ? "text-emerald-300 font-medium" : "text-rose-300 font-medium"
                }
              >
                {fmtSignedCurrency(data.realized_pnl_total ?? 0)}
              </span>
            </div>
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Projected Annual Income</div>
            <div className="text-xl font-bold tabular-nums text-cyan-300 mt-1">
              {fmtMoney(data.total_annual_income ?? data.annual_dividend)}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              {data.portfolio_yield != null ? `${(data.portfolio_yield * 100).toFixed(2)}% blended yield` : "—"}
            </div>
            {(data.annual_cash_interest ?? 0) > 0 && (
              <div className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
                Divs {fmtMoney(data.annual_dividend)} · Cash {fmtMoney(data.annual_cash_interest ?? 0)} ({(data.cash_apy_pct ?? 3.25).toFixed(2)}%)
              </div>
            )}
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 col-span-2 lg:col-span-1">
            <div className="text-xs text-slate-400">Weighted Buy Score &amp; Beta</div>
            <div className="flex items-baseline gap-2.5 mt-1">
              <span className={`text-xl font-bold tabular-nums ${scoreTextColor(data.weighted_score)}`}>
                {data.weighted_score != null ? data.weighted_score.toFixed(1) : "—"}
              </span>
              <span className="text-xs text-slate-400 tabular-nums">
                Beta: <strong className="text-slate-200">{fmtNum(data.weighted_beta, 2)}</strong>
              </span>
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">
              {data.holdings.length} {data.holdings.length === 1 ? "position" : "positions"} held
            </div>
          </div>
        </div>
      )}

      {/* 5-Tab Workspace Navigation Bar */}
      {data && (() => {
        const soonExDivCount = (data.upcoming_dividends ?? []).filter(
          (d) => d.days_until_ex != null && d.days_until_ex >= 0 && d.days_until_ex <= 14
        ).length;
        const txCount = data.recent_transactions?.length ?? 0;
        const divCount = data.upcoming_dividends?.length ?? 0;
        const addFormOpen = showAddForm || data.holdings.length === 0;

        return (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2.5">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <button
                  type="button"
                  onClick={() => setActiveTab("holdings")}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                    activeTab === "holdings"
                      ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-transparent"
                  }`}
                >
                  <Table2 className="w-3.5 h-3.5" />
                  Holdings
                  <span className="px-1.5 py-0.2 rounded bg-slate-900/90 text-[10px] text-slate-300 tabular-nums">
                    {data.holdings.length}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab("charts")}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                    activeTab === "charts"
                      ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-transparent"
                  }`}
                >
                  <BarChart3 className="w-3.5 h-3.5" />
                  Charts &amp; Risk
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab("sold")}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                    activeTab === "sold"
                      ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-transparent"
                  }`}
                >
                  <DollarSign className="w-3.5 h-3.5" />
                  Closed / Sold
                  {Math.abs(data.realized_pnl_total ?? 0) >= 0.01 && (
                    <span
                      className={`px-1.5 py-0.2 rounded bg-slate-900/90 text-[10px] font-semibold tabular-nums ${
                        (data.realized_pnl_total ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtSignedCurrency(data.realized_pnl_total ?? 0)}
                    </span>
                  )}
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab("activity")}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                    activeTab === "activity"
                      ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-transparent"
                  }`}
                >
                  <History className="w-3.5 h-3.5" />
                  Activity
                  <span className="px-1.5 py-0.2 rounded bg-slate-900/90 text-[10px] text-slate-300 tabular-nums">
                    {txCount}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab("dividends")}
                  title={
                    soonExDivCount > 0
                      ? `${soonExDivCount} holding${soonExDivCount === 1 ? "" : "s"} ex-div within 14 days`
                      : "Upcoming dividend calendar"
                  }
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                    activeTab === "dividends"
                      ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-transparent"
                  }`}
                >
                  <Calendar className="w-3.5 h-3.5" />
                  Dividends
                  <span className="px-1.5 py-0.2 rounded bg-slate-900/90 text-[10px] text-slate-300 tabular-nums">
                    {divCount}
                  </span>
                  {soonExDivCount > 0 && (
                    <span
                      className="w-2 h-2 rounded-full bg-amber-400"
                      title={`${soonExDivCount} ex-div within 14d`}
                    />
                  )}
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab("ai")}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                    activeTab === "ai"
                      ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-transparent"
                  }`}
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  AI Audit
                  {review && !reviewStale && (
                    <span
                      className={`px-1.5 py-0.2 rounded border text-[10px] font-bold ${gradeBadgeStyle(
                        review.grade
                      )}`}
                    >
                      {review.grade}
                    </span>
                  )}
                  {reviewStale && (
                    <span
                      className="w-2 h-2 rounded-full bg-amber-400"
                      title="Holdings changed — regenerate audit"
                    />
                  )}
                </button>
              </div>

              {activeTab === "holdings" && data.holdings.length > 0 && (
                <button
                  type="button"
                  onClick={() => setShowAddForm((v) => !v)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                    addFormOpen
                      ? "bg-slate-800 border border-slate-700 text-slate-200"
                      : "bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200"
                  }`}
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Position
                  {addFormOpen ? (
                    <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                  )}
                </button>
              )}
            </div>

            {activeTab === "holdings" && (
              <>
                {/* Collapsible Add Position Form */}
                {addFormOpen && (
                  <form
                    onSubmit={handleAddHolding}
                    className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 flex flex-wrap items-end gap-3 text-xs relative"
                  >
                    {data.holdings.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setShowAddForm(false)}
                        className="absolute top-2.5 right-2.5 p-1 rounded text-slate-500 hover:text-slate-200 hover:bg-slate-800"
                        title="Collapse Add Position form"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Ticker (or ETF)</label>
          <input
            type="text"
            list="portfolio-ticker-options"
            value={symbolInput}
            onChange={(e) => setSymbolInput(e.target.value)}
            placeholder="e.g. NVDA, VOO"
            className="w-36 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 uppercase focus:outline-none focus:border-cyan-500"
          />
          <datalist id="portfolio-ticker-options">
            {watchlist.map((w) => (
              <option key={w.symbol} value={w.symbol}>
                {w.name ?? w.symbol}
              </option>
            ))}
          </datalist>
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Shares</label>
          <input
            type="number"
            step="any"
            min="0.000001"
            value={sharesInput}
            onChange={(e) => setSharesInput(e.target.value)}
            placeholder="e.g. 25"
            className="w-28 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Avg Cost ($)</label>
          <input
            type="number"
            step="any"
            min="0"
            value={costInput}
            onChange={(e) => setCostInput(e.target.value)}
            placeholder="e.g. 120.50"
            className="w-28 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Stop Loss ($)</label>
          <input
            type="number"
            step="any"
            min="0"
            value={stopInput}
            onChange={(e) => setStopInput(e.target.value)}
            placeholder="Optional"
            className="w-24 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-rose-400"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Target ($)</label>
          <input
            type="number"
            step="any"
            min="0"
            value={targetInput}
            onChange={(e) => setTargetInput(e.target.value)}
            placeholder="Optional"
            className="w-24 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-emerald-400"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Target Wt %</label>
          <input
            type="number"
            step="any"
            min="0"
            max="100"
            value={targetWtInput}
            onChange={(e) => setTargetWtInput(e.target.value)}
            placeholder="e.g. 5"
            className="w-20 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        {data && data.total_value > 0 && (
          <div className="space-y-1">
            <span className="text-[11px] text-slate-400 block">
              Size by %{" "}
              {addEstValue != null && (
                <span className="text-cyan-300 tabular-nums">
                  ({fmtMoney(addEstValue)} ·{" "}
                  {(
                    (addEstValue /
                      Math.max(
                        1,
                        addAdjustCash ? data.total_value : data.total_value + addEstValue
                      )) *
                    100
                  ).toFixed(1)}
                  %)
                </span>
              )}
            </span>
            <div className="flex items-center gap-1">
              {[2, 5, 10].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => applyPositionSizePct(pct)}
                  className="px-2 py-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-[11px] font-medium text-slate-300 tabular-nums"
                  title={`Size shares to ${pct}% of ${fmtMoney(data.total_value)}`}
                >
                  {pct}%
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-1 flex-1 min-w-[160px]">
          <label className="text-[11px] text-slate-400 block">Notes (optional)</label>
          <input
            type="text"
            value={notesInput}
            onChange={(e) => setNotesInput(e.target.value)}
            placeholder="Long-term core hold, IRA, etc."
            className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
          />
        </div>

        <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 py-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={addAdjustCash}
            onChange={(e) => setAddAdjustCash(e.target.checked)}
            className="rounded border-slate-600 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
          />
          Deduct from cash
        </label>

        <button
          type="submit"
          disabled={adding}
          className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50 transition"
        >
          <Plus className="w-4 h-4" />
          {adding ? "Adding..." : "Add / Update Position"}
        </button>
      </form>
                )}

      {/* Holdings Table with Quant & Risk Signals */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400 bg-slate-900/60">
                <th className="py-3 px-4 text-left">
                  <button onClick={() => handleSort("symbol")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Holding <SortIcon col="symbol" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">Shares</th>
                <th className="py-3 px-3 text-right">Avg Cost</th>
                <th className="py-3 px-3 text-right">Stop / Target</th>
                <th className="py-3 px-3 text-right">Price</th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("market_value")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Mkt Value / Wt <SortIcon col="market_value" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("day_pnl")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    {data?.prepre_rollover ? "Prior Close Day P&L" : "Day P&L"} <SortIcon col="day_pnl" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("total_pnl")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Total P&amp;L <SortIcon col="total_pnl" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("annual_dividend")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Ann. Div <SortIcon col="annual_dividend" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("composite_score")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Buy Score <SortIcon col="composite_score" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("model_upside_pct")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Model PT <SortIcon col="model_upside_pct" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("rsi_14")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    RSI-14 <SortIcon col="rsi_14" />
                  </button>
                </th>
                <th className="py-3 px-3 text-left">Next Earnings</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {sortedHoldings.map((h) => {
                const isEditing = editingSym === h.symbol;
                const dEarn = daysUntil(h.next_earnings_date);
                const earnSoon = dEarn !== null && dEarn >= 0 && dEarn <= 14;
                const rsiHigh = (h.rsi_14 ?? 0) > 70;
                const rsiLow = h.rsi_14 !== null && h.rsi_14 !== undefined && h.rsi_14 < 35;
                const cautionTier = h.signal_tier === "Caution";
                const aiReviewFlag =
                  h.ai_verdict === "Avoid" || hasQuantAiDivergence(h.signal_tier, h.ai_verdict);

                return (
                  <tr key={h.symbol} className="hover:bg-slate-800/35">
                    <td className="py-3 px-4">
                      <button
                        type="button"
                        onClick={() => onSelectStock(h.symbol)}
                        className="text-left group"
                      >
                        <div className="font-bold text-slate-100 group-hover:text-cyan-300 transition">
                          {h.symbol}
                        </div>
                        <div className="text-[11px] text-slate-400 truncate max-w-[160px]">
                          {h.name ?? "Custom Ticker"}
                        </div>
                      </button>
                      {isEditing ? (
                        <div className="mt-1 space-y-1">
                          <input
                            type="text"
                            value={editNotes}
                            onChange={(e) => setEditNotes(e.target.value)}
                            placeholder="Notes..."
                            className="w-40 px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-200 block"
                          />
                          <label className="inline-flex items-center gap-1 text-[10px] text-slate-400 cursor-pointer select-none">
                            <input
                              type="checkbox"
                              checked={editAdjustCash}
                              onChange={(e) => setEditAdjustCash(e.target.checked)}
                              className="rounded border-slate-600 bg-slate-950 text-cyan-500"
                            />
                            Adjust cash for delta
                          </label>
                        </div>
                      ) : (
                        h.notes && <div className="text-[10px] text-slate-500 mt-0.5">{h.notes}</div>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums text-slate-200">
                      {isEditing ? (
                        <input
                          type="number"
                          step="any"
                          value={editShares}
                          onChange={(e) => setEditShares(e.target.value)}
                          className="w-20 px-2 py-1 rounded bg-slate-950 border border-cyan-500/60 text-right text-slate-100 tabular-nums"
                        />
                      ) : (
                        h.shares.toLocaleString("en-US", { maximumFractionDigits: 4 })
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums text-slate-300">
                      {isEditing ? (
                        <input
                          type="number"
                          step="any"
                          value={editCost}
                          onChange={(e) => setEditCost(e.target.value)}
                          className="w-24 px-2 py-1 rounded bg-slate-950 border border-cyan-500/60 text-right text-slate-100 tabular-nums"
                        />
                      ) : (
                        fmtPrice(h.avg_cost)
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      {isEditing ? (
                        <div className="flex flex-col items-end gap-1">
                          <input
                            type="number"
                            step="any"
                            min="0"
                            value={editStop}
                            onChange={(e) => setEditStop(e.target.value)}
                            placeholder="Stop"
                            className="w-20 px-2 py-0.5 rounded bg-slate-950 border border-rose-500/50 text-right text-[11px] text-slate-100"
                          />
                          <input
                            type="number"
                            step="any"
                            min="0"
                            value={editTarget}
                            onChange={(e) => setEditTarget(e.target.value)}
                            placeholder="Target"
                            className="w-20 px-2 py-0.5 rounded bg-slate-950 border border-emerald-500/50 text-right text-[11px] text-slate-100"
                          />
                        </div>
                      ) : (
                        <div className="inline-flex flex-col items-end gap-0.5 text-[11px]">
                          <div className="text-rose-300/90">
                            {h.stop_loss != null ? (
                              <>
                                SL {fmtPrice(h.stop_loss)}
                                {h.stop_distance_pct != null && (
                                  <span className="text-[10px] text-slate-500 ml-1">
                                    ({fmtPct(h.stop_distance_pct, true)})
                                  </span>
                                )}
                              </>
                            ) : (
                              <span className="text-slate-600">SL —</span>
                            )}
                          </div>
                          <div className="text-emerald-300/90">
                            {h.price_target != null ? (
                              <>
                                TP {fmtPrice(h.price_target)}
                                {h.target_distance_pct != null && (
                                  <span className="text-[10px] text-slate-500 ml-1">
                                    ({fmtPct(h.target_distance_pct, true)})
                                  </span>
                                )}
                              </>
                            ) : (
                              <span className="text-slate-600">TP —</span>
                            )}
                          </div>
                          {(h.risk_flags ?? []).map((flag) => (
                            <span
                              key={flag}
                              className={`px-1.5 py-0.2 rounded border text-[9px] font-bold ${
                                flag === "Stop Hit" || flag === "Score Drop"
                                  ? "bg-rose-500/20 border-rose-500/45 text-rose-300"
                                  : flag === "Target Hit" || flag === "Model Base Hit"
                                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
                                  : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                              }`}
                            >
                              {flag}
                            </span>
                          ))}
                        </div>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums text-slate-200">
                      <div>{fmtPrice(h.price)}</div>
                      {h.ext_session && h.ext_price != null && (
                        <div
                          className={`text-[10px] font-medium mt-0.5 ${
                            (h.ext_change_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                          }`}
                          title={
                            h.ext_pnl != null
                              ? `${h.ext_session === "pre" ? "Pre-market" : "After-hours"} P&L impact: ${fmtSignedCurrency(h.ext_pnl)}`
                              : undefined
                          }
                        >
                          {h.ext_session.toUpperCase()} {fmtPrice(h.ext_price)}
                          {h.ext_change_pct != null && ` (${fmtPct(h.ext_change_pct, true)})`}
                        </div>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      <div className="font-semibold text-slate-100">{fmtMoney(h.market_value)}</div>
                      {isEditing ? (
                        <div className="mt-1 flex items-center justify-end gap-1">
                          <span className="text-[10px] text-slate-400">Target%</span>
                          <input
                            type="number"
                            step="any"
                            min="0"
                            max="100"
                            value={editTargetWt}
                            onChange={(e) => setEditTargetWt(e.target.value)}
                            placeholder="Wt %"
                            className="w-16 px-1.5 py-0.5 rounded bg-slate-950 border border-cyan-500/50 text-right text-[11px] text-slate-100"
                          />
                        </div>
                      ) : (
                        <>
                          <div className="text-[10px] text-slate-500">
                            {h.weight_pct.toFixed(1)}% wt
                            {h.target_weight_pct != null && ` / ${h.target_weight_pct.toFixed(1)}% tgt`}
                          </div>
                          {h.target_weight_pct != null && data && data.total_value > 0 && (() => {
                            const targetDollars = (h.target_weight_pct / 100) * data.total_value;
                            const deltaDollars = targetDollars - h.market_value;
                            const driftPct = h.weight_pct - h.target_weight_pct;
                            if (Math.abs(driftPct) < 0.25 && Math.abs(deltaDollars) < 25) {
                              return (
                                <div className="text-[10px] text-emerald-400/80">On target</div>
                              );
                            }
                            return (
                              <div
                                className={`text-[10px] font-medium ${
                                  deltaDollars < 0 ? "text-amber-300" : "text-cyan-300"
                                }`}
                              >
                                {deltaDollars < 0
                                  ? `Trim ${fmtMoney(Math.abs(deltaDollars))}`
                                  : `Buy ${fmtMoney(deltaDollars)}`}
                              </div>
                            );
                          })()}
                        </>
                      )}
                    </td>

                    <td
                      className="py-3 px-3 text-right tabular-nums"
                      title={
                        h.intraday_basis
                          ? `P&L vs session execution price; stock 1D: ${
                              h.change_pct != null ? fmtPct(h.change_pct, true) : "—"
                            }`
                          : undefined
                      }
                    >
                      <div className={h.day_pnl >= 0 ? "text-emerald-400 font-medium" : "text-rose-400 font-medium"}>
                        {fmtSignedCurrency(h.day_pnl)}
                      </div>
                      <div className="text-[10px] text-slate-500 flex items-center justify-end gap-1">
                        <span>
                          {h.day_pnl_pct != null
                            ? fmtPct(h.day_pnl_pct, true)
                            : h.change_pct != null
                            ? fmtPct(h.change_pct, true)
                            : "—"}
                        </span>
                        {h.intraday_basis && (
                          <span className="px-1 rounded bg-cyan-500/15 border border-cyan-500/30 text-[9px] text-cyan-300">
                            intraday
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      <div className={h.total_pnl >= 0 ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                        {fmtSignedCurrency(h.total_pnl)}
                      </div>
                      <div className={`text-[10px] ${h.total_pnl >= 0 ? "text-emerald-400/80" : "text-rose-400/80"}`}>
                        {h.total_pnl_pct != null ? fmtPct(h.total_pnl_pct, true) : "—"}
                      </div>
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums text-slate-300">
                      {(() => {
                        const nextDiv = formatNextDivDate(
                          h.ex_div_date,
                          h.payout_date,
                          h.div_frequency
                        );
                        if (h.annual_dividend <= 0 && !nextDiv) {
                          return <span className="text-slate-500">—</span>;
                        }
                        const toneCls =
                          nextDiv?.tone === "amber"
                            ? "text-amber-300 font-semibold"
                            : nextDiv?.tone === "emerald"
                            ? "text-emerald-300"
                            : nextDiv?.tone === "cyan"
                            ? "text-cyan-300/90"
                            : "text-slate-500";
                        return (
                          <div className="inline-flex flex-col items-end gap-0.5">
                            <span>{h.annual_dividend > 0 ? fmtMoney(h.annual_dividend) : "—"}</span>
                            {nextDiv && (
                              <span
                                className={`text-[10px] whitespace-nowrap ${toneCls}`}
                                title={nextDiv.title}
                              >
                                {nextDiv.label}
                              </span>
                            )}
                          </div>
                        );
                      })()}
                    </td>

                    <td className="py-3 px-3 text-right">
                      {h.composite_score != null ? (
                        <div className="inline-flex flex-col items-end gap-0.5">
                          <div className="flex items-center gap-1.5">
                            <span className={`font-bold tabular-nums ${scoreTextColor(h.composite_score)}`}>
                              {h.composite_score.toFixed(1)}
                            </span>
                            {h.score_delta_7d != null && Math.abs(h.score_delta_7d) >= 0.5 && (
                              <span
                                className={`text-[10px] tabular-nums ${
                                  h.score_delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"
                                }`}
                              >
                                {h.score_delta_7d >= 0 ? "+" : ""}
                                {h.score_delta_7d.toFixed(1)}
                              </span>
                            )}
                          </div>
                          {h.signal_tier && (
                            <span
                              className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${tierStyle(
                                h.signal_tier
                              )} ${cautionTier ? "ring-1 ring-rose-500/40" : ""}`}
                            >
                              {h.signal_tier}
                            </span>
                          )}
                          {h.ai_verdict && (
                            <div className={aiReviewFlag ? "rounded ring-1 ring-amber-400/60" : ""}>
                              <AiRatingBadge
                                compact
                                verdict={h.ai_verdict}
                                conviction={h.ai_conviction}
                                generatedAt={h.ai_memo_at}
                              />
                            </div>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      {h.model_base_target != null ? (
                        <div
                          className="inline-flex flex-col items-end gap-0.5"
                          title={h.model_pt_summary ?? undefined}
                        >
                          <div className="font-semibold text-slate-100">
                            {fmtPrice(h.model_base_target)}
                          </div>
                          <div className="flex items-center gap-1">
                            {h.model_upside_pct != null && (
                              <span
                                className={`text-[10px] font-semibold ${
                                  h.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                }`}
                              >
                                {fmtPct(h.model_upside_pct, true)}
                              </span>
                            )}
                            {h.cycle_risk_level ? (
                              <span
                                className={`px-1 py-0.2 rounded text-[9px] font-semibold border ${
                                  h.cycle_risk_level === "Low"
                                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                    : h.cycle_risk_level === "Moderate"
                                    ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                    : h.cycle_risk_level === "Elevated"
                                    ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                    : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                }`}
                              >
                                {h.cycle_risk_level}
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
                          {h.model_upside_pct != null &&
                            h.model_upside_pct <= -0.1 &&
                            (h.cycle_risk_level === "Elevated" || h.cycle_risk_level === "High") && (
                              <span
                                title="Trading >=10% above cycle-adjusted Base Target with Elevated/High cycle risk"
                                className="px-1 py-0.2 rounded bg-rose-500/15 border border-rose-500/40 text-[9px] font-bold text-rose-300"
                              >
                                Trim Watch
                              </span>
                            )}
                          {(h.model_bear_target != null || h.model_bull_target != null) && (
                            <span
                              className={`text-[9.5px] tabular-nums ${
                                h.model_pt_summary &&
                                h.knife_status === "stabilized" &&
                                (h.bargain_score ?? 0) >= 40
                                  ? "text-emerald-300/90 font-medium"
                                  : "text-slate-400"
                              }`}
                              title={h.model_pt_summary ?? undefined}
                            >
                              Bear {fmtPrice(h.model_bear_target)} · Bull {fmtPrice(h.model_bull_target)}
                            </span>
                          )}
                          {h.knife_status === "stabilized" && (h.bargain_score ?? 0) >= 40 && (
                            <span
                              title={`${h.tactical_top_trigger || h.knife_label || "Stabilized"} · ${
                                h.recommended_tranche_label || "Deploy"
                              }`}
                              className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/40 text-[9px] font-bold text-emerald-300"
                            >
                              Dip Add · {h.bargain_score}
                            </span>
                          )}
                          {h.knife_status === "falling_knife" && (
                            <span
                              title={`Below 20/50-DMA with weak momentum — ${
                                h.recommended_tranche_label || "caution"
                              }`}
                              className="px-1.5 py-0.2 rounded bg-rose-500/15 border border-rose-500/40 text-[9px] font-bold text-rose-300"
                            >
                              Falling Knife
                            </span>
                          )}
                          {h.knife_status === "stretched_high" && (
                            <span
                              title="Extended RSI — check trailing stop / trim"
                              className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/40 text-[9px] font-bold text-amber-300"
                            >
                              Stretched
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      <span
                        className={
                          rsiHigh
                            ? "text-amber-400 font-semibold"
                            : rsiLow
                            ? "text-emerald-400 font-semibold"
                            : "text-slate-300"
                        }
                        title={rsiHigh ? "Overbought (RSI > 70)" : rsiLow ? "Oversold (RSI < 35)" : undefined}
                      >
                        {fmtNum(h.rsi_14, 1)}
                      </span>
                    </td>

                    <td className="py-3 px-3">
                      {h.next_earnings_date ? (
                        <span
                          className={`text-[11px] tabular-nums ${
                            earnSoon
                              ? "px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-300 font-semibold"
                              : "text-slate-400"
                          }`}
                        >
                          {h.next_earnings_date}
                          {dEarn !== null && dEarn >= 0 ? ` (${dEarn}d)` : ""}
                        </span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>

                    <td className="py-3 px-4 text-right">
                      <div className="inline-flex items-center gap-1">
                        {isEditing ? (
                          <>
                            <button
                              type="button"
                              onClick={() => handleSaveEdit(h.symbol)}
                              disabled={savingEdit}
                              className="p-1.5 rounded bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300"
                              title="Save changes"
                            >
                              <Check className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingSym(null)}
                              className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-400"
                              title="Cancel"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              onClick={() => setTradeTarget({ holding: h, action: "buy" })}
                              className="p-1.5 rounded hover:bg-emerald-500/15 text-slate-400 hover:text-emerald-300"
                              title="Buy / Add shares"
                            >
                              <Plus className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setTradeTarget({ holding: h, action: "sell" })}
                              className="p-1.5 rounded hover:bg-amber-500/15 text-slate-400 hover:text-amber-300"
                              title="Trim / Sell shares"
                            >
                              <Minus className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => startEditing(h)}
                              className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-300"
                              title="Edit position"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            {confirmDeleteSym === h.symbol ? (
                              <div className="inline-flex items-center gap-1 ml-1">
                                <button
                                  type="button"
                                  onClick={() => handleDelete(h.symbol, true)}
                                  className="px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/50 text-[10px] font-bold text-emerald-200"
                                  title="Close position at current price and credit cash"
                                >
                                  Sell &amp; Credit
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDelete(h.symbol, false)}
                                  className="px-2 py-0.5 rounded bg-rose-500/25 hover:bg-rose-500/40 border border-rose-500/50 text-[10px] font-bold text-rose-200"
                                  title="Delete row without changing cash"
                                >
                                  Remove
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteSym(null)}
                                  className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteSym(h.symbol)}
                                className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-400"
                                title="Remove position"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}

              {sortedHoldings.length === 0 && (
                <tr>
                  <td colSpan={14} className="py-12 text-center text-sm text-slate-500">
                    No holdings yet. Add any stock or ETF above to track live P&amp;L, dividends, and quant risk signals.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
              </>
            )}

            {activeTab === "charts" && (
              <div className="space-y-5">
                {data.holdings.length === 0 && data.cash === 0 ? (
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
                    No portfolio positions or cash yet. Add a holding on the{" "}
                    <button
                      type="button"
                      onClick={() => setActiveTab("holdings")}
                      className="text-cyan-300 font-semibold hover:underline"
                    >
                      Holdings
                    </button>{" "}
                    tab to view performance curves, allocation charts, risk stress tests, and return correlations.
                  </div>
                ) : (
                  <>
                    <PortfolioPerformanceCard
                      refreshVersion={refreshVersion}
                      portfolioVersion={portfolioVersion}
                    />

                    {data.holdings.length > 0 && (
                      <>
                        <PortfolioChartsPanel data={data} onSelectStock={onSelectStock} />

                        {/* Risk & Stress Analytics Panel */}
                        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-300">
                                <ShieldAlert className="w-4 h-4 text-cyan-400" />
                                Sector &amp; Concentration Breakdown
                              </div>
                              <div className="flex items-center gap-2 text-[11px]">
                                <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 tabular-nums">
                                  HHI: <strong>{Math.round(data.concentration_hhi ?? 0)}</strong>
                                </span>
                                {(data.max_position_weight_pct ?? 0) > 25 && (
                                  <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-300 font-semibold tabular-nums">
                                    Top Pos {(data.max_position_weight_pct ?? 0).toFixed(1)}% (&gt;25%)
                                  </span>
                                )}
                              </div>
                            </div>
                            <div className="space-y-2">
                              {(data.sector_weights ?? []).map((sw) => (
                                <div key={sw.sector} className="space-y-1">
                                  <div className="flex items-center justify-between text-[11px]">
                                    <span className="text-slate-200 font-medium">
                                      {sw.sector}
                                      {sw.count > 0 ? ` (${sw.count})` : ""}
                                    </span>
                                    <span className="text-slate-400 tabular-nums">
                                      {fmtMoney(sw.value)} · <strong className="text-slate-200">{sw.weight_pct.toFixed(1)}%</strong>
                                    </span>
                                  </div>
                                  <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
                                    <div
                                      className={`h-full rounded-full ${
                                        sw.sector === "Cash" ? "bg-emerald-400" : "bg-cyan-400"
                                      }`}
                                      style={{ width: `${Math.min(100, Math.max(2, sw.weight_pct))}%` }}
                                    />
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>

                          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                            <div className="flex items-center justify-between">
                              <div className="text-xs font-bold uppercase tracking-wider text-slate-300">
                                Downside &amp; Upside Scenario Stress
                              </div>
                              <span className="text-[11px] text-slate-500">Bear PT · Beta Shock · Base PT</span>
                            </div>
                            <div className="grid grid-cols-3 gap-3">
                              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                                <div className="text-[11px] text-slate-400">Model Bear Case</div>
                                <div className="text-sm font-bold text-rose-300 tabular-nums mt-1">
                                  {fmtMoney(data.bear_case_value ?? data.total_value)}
                                </div>
                                <div className="text-[11px] text-rose-400/90 tabular-nums mt-0.5">
                                  {data.bear_case_drawdown_pct != null ? fmtPct(data.bear_case_drawdown_pct, true) : "—"} vs now
                                </div>
                              </div>

                              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                                <div className="text-[11px] text-slate-400">SPY -15% Shock</div>
                                <div className="text-sm font-bold text-amber-300 tabular-nums mt-1">
                                  {fmtSignedCurrency(data.stress_spy_down_15_pnl ?? 0)}
                                </div>
                                <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
                                  Beta-weighted equity impact
                                </div>
                              </div>

                              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                                <div className="text-[11px] text-slate-400">Model Base Case</div>
                                <div className="text-sm font-bold text-emerald-300 tabular-nums mt-1">
                                  {fmtMoney(data.base_case_value ?? data.total_value)}
                                </div>
                                <div className="text-[11px] text-emerald-400/90 tabular-nums mt-0.5">
                                  {data.base_case_upside_pct != null ? fmtPct(data.base_case_upside_pct, true) : "—"} vs now
                                </div>
                              </div>
                            </div>
                          </div>
                        </div>
                      </>
                    )}

                    <PortfolioAnalyticsPanels
                      forcedTab="correlation"
                      transactions={data.recent_transactions ?? []}
                      dividends={data.upcoming_dividends ?? []}
                      realizedPnlTotal={data.realized_pnl_total ?? 0}
                      holdingCount={data.holdings.length}
                      onSelectStock={onSelectStock}
                      onSummaryUpdated={(next) => {
                        syncCashFields(next);
                        if (review) setReviewStale(true);
                        onPortfolioChanged?.();
                      }}
                    />
                  </>
                )}
              </div>
            )}

            {activeTab === "sold" && (
              <ClosedTradesPanel
                refreshKey={portfolioVersion + refreshVersion + (data.recent_transactions?.length ?? 0)}
                onSelectStock={onSelectStock}
              />
            )}

            {activeTab === "activity" && (
              <PortfolioAnalyticsPanels
                forcedTab="activity"
                transactions={data.recent_transactions ?? []}
                dividends={data.upcoming_dividends ?? []}
                realizedPnlTotal={data.realized_pnl_total ?? 0}
                holdingCount={data.holdings.length}
                cash={data.cash}
                cashApyPct={data.cash_apy_pct ?? 3.25}
                annualCashInterest={data.annual_cash_interest ?? 0}
                onSelectStock={onSelectStock}
                onSummaryUpdated={(next) => {
                  syncCashFields(next);
                  if (review) setReviewStale(true);
                  onPortfolioChanged?.();
                }}
              />
            )}

            {activeTab === "dividends" && (
              <PortfolioAnalyticsPanels
                forcedTab="dividends"
                transactions={data.recent_transactions ?? []}
                dividends={data.upcoming_dividends ?? []}
                realizedPnlTotal={data.realized_pnl_total ?? 0}
                holdingCount={data.holdings.length}
                cash={data.cash}
                cashApyPct={data.cash_apy_pct ?? 3.25}
                annualCashInterest={data.annual_cash_interest ?? 0}
                onSelectStock={onSelectStock}
                onSummaryUpdated={(next) => {
                  syncCashFields(next);
                  if (review) setReviewStale(true);
                  onPortfolioChanged?.();
                }}
              />
            )}

            {activeTab === "ai" && (
              data.holdings.length === 0 ? (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
                  Add holdings on the{" "}
                  <button
                    type="button"
                    onClick={() => setActiveTab("holdings")}
                    className="text-cyan-300 font-semibold hover:underline"
                  >
                    Holdings
                  </button>{" "}
                  tab before running an AI Portfolio Health Check.
                </div>
              ) : review ? (
                <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Sparkles className="w-4 h-4 text-cyan-400" />
                      <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                        AI Portfolio Health Check
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded border text-xs font-bold ${gradeBadgeStyle(
                          review.grade
                        )}`}
                      >
                        Grade: {review.grade}
                      </span>
                      {review.model_used?.startsWith("local:") && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-mono text-emerald-300">
                          <Cpu className="w-3 h-3" />
                          Local · Zero Cloud ({review.model_used.replace(/^local:/, "")})
                        </span>
                      )}
                      <span className="text-[11px] text-slate-500">
                        {new Date(review.generated_at).toLocaleString()}
                      </span>
                      {reviewStale && (
                        <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-[10px] font-semibold text-amber-300">
                          Holdings changed — click Regenerate
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
                      <button
                        type="button"
                        onClick={() => handleRunReview(true, true)}
                        disabled={reviewLoading}
                        title="Run audit strictly on your loaded local model (holdings never leave your LAN)"
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[11px] font-semibold text-emerald-300 disabled:opacity-50"
                      >
                        <Cpu className={`w-3 h-3 ${reviewLoading ? "animate-spin" : ""}`} />
                        Private Local Audit
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRunReview(true, false)}
                        disabled={reviewLoading}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
                      >
                        <RefreshCw className={`w-3 h-3 ${reviewLoading ? "animate-spin" : ""}`} />
                        {reviewLoading ? "Analyzing..." : "Regenerate"}
                      </button>
                    </div>
                  </div>

                  <p className="text-xs text-slate-200 leading-relaxed">{review.summary}</p>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-rose-400">
                        Concentration &amp; Risks
                      </div>
                      <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                        {review.risks.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
                        Watch / Trim Candidates
                      </div>
                      <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                        {review.trim_candidates.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
                        Diversification Ideas
                      </div>
                      <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                        {review.add_ideas.map((a, i) => (
                          <li key={i}>{a}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {review.action_tickers.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
                        Mentioned Tickers:
                      </span>
                      {review.action_tickers.map((sym) => (
                        <button
                          key={sym}
                          type="button"
                          onClick={() => onSelectStock(sym)}
                          className="px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[11px] font-semibold transition"
                        >
                          {sym}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
                    <div>
                      <div className="text-xs font-semibold text-slate-100">
                        AI Portfolio Health Check
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Audit portfolio concentration, weighted buy quality, beta exposure, and Strong Buy diversification ideas
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2.5">
                    {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
                    <button
                      type="button"
                      onClick={() => handleRunReview(true, true)}
                      disabled={reviewLoading}
                      title="Audit your portfolio strictly on your loaded local model (zero cloud calls)"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold disabled:opacity-50 transition"
                    >
                      <Cpu className={`w-3.5 h-3.5 ${reviewLoading ? "animate-spin" : ""}`} />
                      Private Local Audit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleRunReview(false, false)}
                      disabled={reviewLoading}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
                    >
                      <Sparkles className={`w-3.5 h-3.5 ${reviewLoading ? "animate-spin" : ""}`} />
                      {reviewLoading ? "Analyzing Portfolio..." : "Run AI Portfolio Review"}
                    </button>
                  </div>
                </div>
              )
            )}
          </>
        );
      })()}

      <PortfolioTradeModal
        holding={tradeTarget?.holding ?? null}
        initialAction={tradeTarget?.action ?? "buy"}
        portfolioCash={data?.cash ?? 0}
        totalPortfolioValue={data?.total_value ?? 0}
        onClose={() => setTradeTarget(null)}
        onExecuted={(next) => {
          syncCashFields(next);
          setTradeTarget(null);
          if (review) setReviewStale(true);
          onPortfolioChanged?.();
        }}
      />
    </div>
  );
};
