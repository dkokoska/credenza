import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Briefcase,
  Check,
  DollarSign,
  Pencil,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import { AiRatingBadge, hasQuantAiDivergence } from "../components/AiRatingBadge";
import { daysUntil } from "../components/CatalystsPanel";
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
  onPortfolioChanged,
}) => {
  const [data, setData] = useState<PortfolioSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Cash form
  const [cashInput, setCashInput] = useState("0");
  const [savingCash, setSavingCash] = useState(false);

  // Add holding form
  const [symbolInput, setSymbolInput] = useState("");
  const [sharesInput, setSharesInput] = useState("");
  const [costInput, setCostInput] = useState("");
  const [notesInput, setNotesInput] = useState("");
  const [adding, setAdding] = useState(false);

  // Inline row editing
  const [editingSym, setEditingSym] = useState<string | null>(null);
  const [editShares, setEditShares] = useState("");
  const [editCost, setEditCost] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // Sorting
  const [sortKey, setSortKey] = useState<SortKey>("market_value");
  const [sortAsc, setSortAsc] = useState(false);

  // AI Portfolio Health Review
  const [review, setReview] = useState<PortfolioAiReviewResponse | null>(null);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [valRefreshing, setValRefreshing] = useState(false);

  const loadPortfolio = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getPortfolio();
      setData(res);
      setCashInput(String(res.cash));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load portfolio");
    } finally {
      setLoading(false);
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
    if (!Number.isFinite(num) || num < 0) {
      setError("Cash balance must be a valid non-negative number.");
      return;
    }
    setSavingCash(true);
    setError(null);
    try {
      const res = await api.updatePortfolioCash(num);
      setData(res);
      setCashInput(String(res.cash));
      setReview(null);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update cash balance");
    } finally {
      setSavingCash(false);
    }
  };

  const handleAddHolding = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = symbolInput.trim().toUpperCase();
    const shares = Number(sharesInput);
    const avg_cost = Number(costInput);
    if (!sym || !Number.isFinite(shares) || shares <= 0 || !Number.isFinite(avg_cost) || avg_cost < 0) {
      setError("Enter a valid ticker symbol, positive share count, and non-negative cost basis.");
      return;
    }
    setAdding(true);
    setError(null);
    try {
      const res = await api.addPortfolioHolding({
        symbol: sym,
        shares,
        avg_cost,
        notes: notesInput.trim(),
      });
      setData(res);
      setSymbolInput("");
      setSharesInput("");
      setCostInput("");
      setNotesInput("");
      setReview(null);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add holding");
    } finally {
      setAdding(false);
    }
  };

  const startEditing = (h: PortfolioHoldingItem) => {
    setEditingSym(h.symbol);
    setEditShares(String(h.shares));
    setEditCost(String(h.avg_cost));
    setEditNotes(h.notes || "");
  };

  const handleSaveEdit = async (sym: string) => {
    const shares = Number(editShares);
    const avg_cost = Number(editCost);
    if (!Number.isFinite(shares) || shares <= 0 || !Number.isFinite(avg_cost) || avg_cost < 0) {
      setError("Shares must be > 0 and Avg Cost must be ≥ 0.");
      return;
    }
    setSavingEdit(true);
    setError(null);
    try {
      const res = await api.updatePortfolioHolding(sym, {
        shares,
        avg_cost,
        notes: editNotes.trim(),
      });
      setData(res);
      setEditingSym(null);
      setReview(null);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update holding");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (sym: string) => {
    setError(null);
    try {
      const res = await api.deletePortfolioHolding(sym);
      setData(res);
      if (editingSym === sym) setEditingSym(null);
      setReview(null);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete holding");
    }
  };

  const handleRunReview = async (forceRefresh = false) => {
    setReviewLoading(true);
    setReviewError(null);
    try {
      const res = await api.generatePortfolioReview(forceRefresh);
      setReview(res);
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
          <form onSubmit={handleSaveCash} className="flex items-center gap-2 text-xs">
          <span className="text-slate-400 font-medium">Cash Balance ($):</span>
          <div className="relative">
            <DollarSign className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="number"
              step="any"
              min={0}
              value={cashInput}
              onChange={(e) => setCashInput(e.target.value)}
              className="w-32 pl-7 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
            />
          </div>
          <button
            type="submit"
            disabled={savingCash}
            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium disabled:opacity-50"
          >
            {savingCash ? "Saving..." : "Update Cash"}
          </button>
        </form>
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
            <div className="text-xs text-slate-400">Day&apos;s Change</div>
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
              {data.day_pnl_pct != null ? fmtPct(data.day_pnl_pct, true) : "—"} today
            </div>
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
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Annual Dividend Income</div>
            <div className="text-xl font-bold tabular-nums text-cyan-300 mt-1">
              {fmtMoney(data.annual_dividend)}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              {data.portfolio_yield != null ? `${(data.portfolio_yield * 100).toFixed(2)}% portfolio yield` : "—"}
            </div>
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

      {/* Add Position Form */}
      <form
        onSubmit={handleAddHolding}
        className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 flex flex-wrap items-end gap-3 text-xs"
      >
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
            className="w-32 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        <div className="space-y-1 flex-1 min-w-[180px]">
          <label className="text-[11px] text-slate-400 block">Notes (optional)</label>
          <input
            type="text"
            value={notesInput}
            onChange={(e) => setNotesInput(e.target.value)}
            placeholder="Long-term core hold, IRA, etc."
            className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
          />
        </div>

        <button
          type="submit"
          disabled={adding}
          className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50 transition"
        >
          <Plus className="w-4 h-4" />
          {adding ? "Adding..." : "Add / Update Position"}
        </button>
      </form>

      {/* Gemini AI Portfolio Health Check */}
      {data && data.holdings.length > 0 && (
        review ? (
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
                <span className="text-[11px] text-slate-500">
                  {new Date(review.generated_at).toLocaleString()}
                </span>
              </div>

              <div className="flex items-center gap-2">
                {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
                <button
                  type="button"
                  onClick={() => handleRunReview(true)}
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
          <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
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
            <div className="flex items-center gap-3">
              {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
              <button
                type="button"
                onClick={() => handleRunReview(false)}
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
                <th className="py-3 px-3 text-right">Price</th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("market_value")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Mkt Value / Wt <SortIcon col="market_value" />
                  </button>
                </th>
                <th className="py-3 px-3 text-right">
                  <button onClick={() => handleSort("day_pnl")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Day P&amp;L <SortIcon col="day_pnl" />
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
                        <input
                          type="text"
                          value={editNotes}
                          onChange={(e) => setEditNotes(e.target.value)}
                          placeholder="Notes..."
                          className="mt-1 w-40 px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
                        />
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

                    <td className="py-3 px-3 text-right tabular-nums text-slate-200">
                      {fmtPrice(h.price)}
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      <div className="font-semibold text-slate-100">{fmtMoney(h.market_value)}</div>
                      <div className="text-[10px] text-slate-500">{h.weight_pct.toFixed(1)}% wt</div>
                    </td>

                    <td className="py-3 px-3 text-right tabular-nums">
                      <div className={h.day_pnl >= 0 ? "text-emerald-400 font-medium" : "text-rose-400 font-medium"}>
                        {fmtSignedCurrency(h.day_pnl)}
                      </div>
                      <div className="text-[10px] text-slate-500">
                        {h.change_pct != null ? fmtPct(h.change_pct, true) : "—"}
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
                      {h.annual_dividend > 0 ? fmtMoney(h.annual_dividend) : "—"}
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
                        <div className="inline-flex flex-col items-end gap-0.5">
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
                              onClick={() => startEditing(h)}
                              className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-300"
                              title="Edit position"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDelete(h.symbol)}
                              className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-400"
                              title="Remove position"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}

              {sortedHoldings.length === 0 && (
                <tr>
                  <td colSpan={12} className="py-12 text-center text-sm text-slate-500">
                    No holdings yet. Add any stock or ETF above to track live P&amp;L, dividends, and quant risk signals.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
