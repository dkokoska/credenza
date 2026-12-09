import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Clock,
  ExternalLink,
  RefreshCw,
  Search,
  UserCheck,
  Users,
} from "lucide-react";
import { api } from "../api";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import type {
  InsiderFeedResponse,
  InsiderTransactionItem,
  PreBuyItem,
  PreBuyStage,
  StockSummary,
} from "../types";
import {
  fmtCompact,
  fmtNum,
  fmtPct,
  fmtPrice,
  scoreTextColor,
  tierStyle,
} from "../utils/format";
import { computeStockBubbles } from "../utils/signals";

interface Props {
  stocks: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
}

type InsiderTab = "feed" | "lookup" | "ownership";
type ActionFilter = "ALL" | "Buy" | "Sell" | "Option / Award";
type FeedSortKey = "date" | "symbol" | "shares" | "value";

function actionBadgeStyle(action: string): string {
  switch (action) {
    case "Buy":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Sell":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    case "Option / Award":
      return "bg-violet-500/15 border-violet-500/40 text-violet-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

function formatRefreshTimestamp(iso?: string | null): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const formatted = new Date(ms).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
  const diffMin = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (diffMin < 1) return `${formatted} (just now)`;
  if (diffMin < 60) return `${formatted} (${diffMin}m ago)`;
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) return `${formatted} (${diffHrs}h ago)`;
  return `${formatted} (${Math.floor(diffHrs / 24)}d ago)`;
}

export const InsiderPage: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
}) => {
  const [activeTab, setActiveTab] = useState<InsiderTab>("feed");
  const [feed, setFeed] = useState<InsiderFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Feed filters & sort
  const [search, setSearch] = useState("");
  const [actionFilter, setActionFilter] = useState<ActionFilter>("ALL");
  const [onlyPortfolio, setOnlyPortfolio] = useState(false);
  const [onlyWatchlist, setOnlyWatchlist] = useState(false);
  const [sortKey, setSortKey] = useState<FeedSortKey>("date");
  const [sortAsc, setSortAsc] = useState(false);

  // Ticker Lookup
  const [lookupInput, setLookupInput] = useState("");
  const [lookupSymbol, setLookupSymbol] = useState<string | null>(null);
  const [lookupRows, setLookupRows] = useState<InsiderTransactionItem[]>([]);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const feedReqIdRef = useRef(0);
  const lookupReqIdRef = useRef(0);

  const loadFeed = async (force = false) => {
    const reqId = ++feedReqIdRef.current;
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getInsiderFeed(force);
      if (feedReqIdRef.current !== reqId) return;
      setFeed(res);
    } catch (err) {
      if (feedReqIdRef.current !== reqId) return;
      setError(err instanceof Error ? err.message : "Failed to load Form 4 feed");
    } finally {
      if (feedReqIdRef.current === reqId) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  };

  useEffect(() => {
    loadFeed(false);
  }, []);

  const runTickerLookup = async (symRaw: string) => {
    const sym = symRaw.trim().toUpperCase();
    if (!sym) return;
    const reqId = ++lookupReqIdRef.current;
    setLookupSymbol(sym);
    setLookupLoading(true);
    setLookupError(null);
    try {
      const rows = await api.getInsiderForStock(sym);
      if (lookupReqIdRef.current !== reqId) return;
      setLookupRows(rows);
    } catch (err) {
      if (lookupReqIdRef.current !== reqId) return;
      setLookupError(err instanceof Error ? err.message : `Failed to load insider filings for ${sym}`);
      setLookupRows([]);
    } finally {
      if (lookupReqIdRef.current === reqId) {
        setLookupLoading(false);
      }
    }
  };

  const quickLookupChips = useMemo(() => {
    const owned = Array.from(ownedSymbols ?? []);
    const topWatchlist = stocks
      .filter((s) => !ownedSymbols?.has(s.symbol))
      .slice(0, Math.max(0, 8 - owned.length))
      .map((s) => s.symbol);
    return [...owned, ...topWatchlist].slice(0, 8);
  }, [stocks, ownedSymbols]);

  const filteredFeed = useMemo(() => {
    const txs = feed?.transactions ?? [];
    const q = search.trim().toLowerCase();
    const filtered = txs.filter((tx) => {
      if (actionFilter !== "ALL" && tx.action !== actionFilter) return false;
      if (onlyPortfolio && !tx.is_owned && !ownedSymbols?.has(tx.symbol)) return false;
      if (onlyWatchlist && !tx.in_watchlist) return false;
      if (!q) return true;
      return (
        tx.symbol.toLowerCase().includes(q) ||
        tx.company_name.toLowerCase().includes(q) ||
        tx.insider_name.toLowerCase().includes(q) ||
        tx.insider_title.toLowerCase().includes(q)
      );
    });

    return [...filtered].sort((a, b) => {
      if (sortKey === "symbol") {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol);
      }
      if (sortKey === "shares") {
        const va = a.shares ?? -1;
        const vb = b.shares ?? -1;
        return sortAsc ? va - vb : vb - va;
      }
      if (sortKey === "value") {
        const va = a.value ?? -1;
        const vb = b.value ?? -1;
        return sortAsc ? va - vb : vb - va;
      }
      const da = a.transaction_date || a.filed_at || "";
      const db = b.transaction_date || b.filed_at || "";
      return sortAsc ? da.localeCompare(db) : db.localeCompare(da);
    });
  }, [feed?.transactions, search, actionFilter, onlyPortfolio, onlyWatchlist, ownedSymbols, sortKey, sortAsc]);

  const highOwnershipStocks = useMemo(() => {
    return stocks
      .filter((s) => s.insider_pct != null && s.insider_pct > 0)
      .sort((a, b) => (b.insider_pct ?? 0) - (a.insider_pct ?? 0))
      .slice(0, 50);
  }, [stocks]);

  const toggleSort = (key: FeedSortKey) => {
    if (sortKey === key) setSortAsc(!sortAsc);
    else {
      setSortKey(key);
      setSortAsc(key === "symbol");
    }
  };

  const SortIcon: React.FC<{ col: FeedSortKey }> = ({ col }) => {
    if (sortKey !== col) return <ArrowUpDown className="w-3 h-3 opacity-40" />;
    return sortAsc ? (
      <ArrowUp className="w-3 h-3 text-cyan-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-cyan-400" />
    );
  };

  const renderTransactionTable = (rows: InsiderTransactionItem[], showTicker = true) => (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              <th className="py-3 px-4">
                {showTicker ? (
                  <button onClick={() => toggleSort("date")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Date <SortIcon col="date" />
                  </button>
                ) : (
                  "Date"
                )}
              </th>
              {showTicker && (
                <th className="py-3 px-3">
                  <button onClick={() => toggleSort("symbol")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Ticker &amp; Company <SortIcon col="symbol" />
                  </button>
                </th>
              )}
              <th className="py-3 px-3">Insider &amp; Role</th>
              <th className="py-3 px-3">Action</th>
              <th className="py-3 px-3 text-right">
                {showTicker ? (
                  <button onClick={() => toggleSort("shares")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Shares <SortIcon col="shares" />
                  </button>
                ) : (
                  "Shares"
                )}
              </th>
              <th className="py-3 px-3 text-right">Price</th>
              <th className="py-3 px-3 text-right">
                {showTicker ? (
                  <button onClick={() => toggleSort("value")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Value <SortIcon col="value" />
                  </button>
                ) : (
                  "Value"
                )}
              </th>
              <th className="py-3 px-4 text-right">Filing</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {rows.map((tx, idx) => {
              const owned = tx.is_owned || Boolean(ownedSymbols?.has(tx.symbol));
              return (
                <tr
                  key={`${tx.symbol}-${tx.insider_name}-${tx.transaction_date}-${idx}`}
                  className="hover:bg-slate-800/40 transition"
                >
                  <td className="py-2.5 px-4 text-slate-300 tabular-nums whitespace-nowrap">
                    {tx.transaction_date || (tx.filed_at ? tx.filed_at.slice(0, 10) : "—")}
                  </td>
                  {showTicker && (
                    <td className="py-2.5 px-3">
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onSelectStock(tx.symbol)}
                          className="font-bold text-cyan-300 hover:underline"
                        >
                          {tx.symbol}
                        </button>
                        {owned && (
                          <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[9px] font-bold">
                            OWNED
                          </span>
                        )}
                        {tx.in_watchlist && !owned && (
                          <span className="px-1.5 py-0.2 rounded bg-slate-800 border border-slate-700 text-slate-300 text-[9px] font-semibold">
                            WL
                          </span>
                        )}
                        {onStagePreBuy && onRemovePreBuy && (
                          <PreBuyPillButton
                            compact
                            symbol={tx.symbol}
                            item={prebuyMap?.[tx.symbol]}
                            onStage={onStagePreBuy}
                            onRemove={onRemovePreBuy}
                          />
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate max-w-[175px]">
                        {tx.company_name}
                      </div>
                    </td>
                  )}
                  <td className="py-2.5 px-3">
                    <div className="font-medium text-slate-100 truncate max-w-[200px]">
                      {tx.insider_name}
                    </div>
                    {tx.insider_title && (
                      <div className="text-[10px] text-slate-500 truncate max-w-[200px]">
                        {tx.insider_title}
                      </div>
                    )}
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap">
                    <span
                      className={`inline-block px-2 py-0.5 rounded border text-[10px] font-bold ${actionBadgeStyle(
                        tx.action
                      )}`}
                    >
                      {tx.action}
                      {tx.transaction_code ? ` (${tx.transaction_code})` : ""}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                    {tx.shares != null ? tx.shares.toLocaleString("en-US", { maximumFractionDigits: 0 }) : "—"}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">
                    {tx.price != null ? fmtPrice(tx.price) : "—"}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums font-semibold text-slate-100">
                    {tx.value != null ? fmtCompact(tx.value, true) : "—"}
                  </td>
                  <td className="py-2.5 px-4 text-right">
                    {tx.filing_url ? (
                      <a
                        href={tx.filing_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300 text-[11px] font-medium"
                      >
                        SEC <ExternalLink className="w-3 h-3" />
                      </a>
                    ) : (
                      <span className="text-[10px] text-slate-500">{tx.source}</span>
                    )}
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={showTicker ? 8 : 7} className="py-10 text-center text-slate-500">
                  No insider transactions match the current filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );

  const buySellRatio =
    feed && feed.sell_count > 0
      ? (feed.buy_count / feed.sell_count).toFixed(2)
      : feed && feed.buy_count > 0
      ? "∞"
      : "—";

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <UserCheck className="w-5 h-5 text-cyan-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Insider Trading</h1>
            <p className="text-xs text-slate-400">
              Live SEC EDGAR Form 4 executive transactions, ticker-specific lookup, and S&amp;P 500 high insider ownership
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {feed?.updated_at ? (
            <span
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-900 border border-slate-800 text-[11px] text-slate-300 tabular-nums"
              title={new Date(feed.updated_at).toLocaleString()}
            >
              <Clock className="w-3.5 h-3.5 text-slate-400" />
              Last refreshed: {formatRefreshTimestamp(feed.updated_at)}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-900 border border-slate-800 text-[11px] text-slate-400">
              <Clock className="w-3.5 h-3.5 text-slate-500" />
              Not refreshed yet
            </span>
          )}
          <button
            type="button"
            onClick={() => loadFeed(true)}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            {refreshing ? "Refreshing..." : "Refresh Form 4 Feed"}
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-[#0d1424] border border-emerald-500/30 rounded-xl p-4">
          <div className="text-xs text-emerald-300">Open-Market Buys (P)</div>
          <div className="text-2xl font-bold tabular-nums text-emerald-400 mt-1">
            {feed ? feed.buy_count : "—"}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
            {feed ? `${fmtCompact(feed.buy_value, true)} total value` : "Loading filings..."}
          </div>
        </div>

        <div className="bg-[#0d1424] border border-rose-500/30 rounded-xl p-4">
          <div className="text-xs text-rose-300">Open-Market Sells (S)</div>
          <div className="text-2xl font-bold tabular-nums text-rose-400 mt-1">
            {feed ? feed.sell_count : "—"}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
            {feed ? `${fmtCompact(feed.sell_value, true)} total value` : "Loading filings..."}
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Buy / Sell Count Ratio</div>
          <div className="text-2xl font-bold tabular-nums text-slate-100 mt-1">
            {buySellRatio}
          </div>
          <div className="text-[11px] text-slate-500 tabular-nums mt-0.5">
            Across {feed ? feed.total_filings : 0} parsed Form 4 filings
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Tracked Universe Hits</div>
          <div className="text-2xl font-bold tabular-nums text-cyan-300 mt-1">
            {feed ? feed.watchlist_matches : "—"}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
            {feed ? `${feed.portfolio_matches} in Portfolio` : "Screening Room matches"}
          </div>
        </div>
      </div>

      {/* Sub-Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800 pb-3">
        {(
          [
            { id: "feed", label: "Live Form 4 Feed", icon: <UserCheck className="w-3.5 h-3.5" /> },
            { id: "lookup", label: "Ticker Lookup", icon: <Search className="w-3.5 h-3.5" /> },
            { id: "ownership", label: "High Insider Ownership", icon: <Users className="w-3.5 h-3.5" /> },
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

      {/* Tab 1: Live Form 4 Feed */}
      {activeTab === "feed" && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter ticker, company, or insider..."
                  className="w-60 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                />
              </div>

              {(["ALL", "Buy", "Sell", "Option / Award"] as ActionFilter[]).map((act) => (
                <button
                  key={act}
                  type="button"
                  onClick={() => setActionFilter(act)}
                  className={`px-2.5 py-1 rounded-md border text-xs font-medium transition ${
                    actionFilter === act
                      ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {act === "ALL" ? "All Actions" : act === "Buy" ? "Buys" : act === "Sell" ? "Sells" : "Awards/Options"}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setOnlyPortfolio((v) => !v)}
                className={`px-2.5 py-1 rounded-md border transition ${
                  onlyPortfolio
                    ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                My Portfolio
              </button>
              <button
                type="button"
                onClick={() => setOnlyWatchlist((v) => !v)}
                className={`px-2.5 py-1 rounded-md border transition ${
                  onlyWatchlist
                    ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                Screening Room Only
              </button>
            </div>
          </div>

          {error && (!feed || !feed.updated_at) ? (
            <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {error}
            </div>
          ) : loading && !feed ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Loading cached Form 4 snapshot...
            </div>
          ) : !feed || !feed.updated_at ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center space-y-3">
              <UserCheck className="w-8 h-8 text-cyan-400 mx-auto opacity-80" />
              <div className="text-sm font-semibold text-slate-200">
                Form 4 Insider Feed Loads on Demand
              </div>
              <p className="text-xs text-slate-400 max-w-md mx-auto">
                To keep Insider Trading instant on navigation, live SEC EDGAR Form 4 filings are fetched only when you click refresh, and your latest snapshot stays saved with its timestamp.
              </p>
              <button
                type="button"
                onClick={() => loadFeed(true)}
                disabled={refreshing}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 text-xs font-semibold disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
                {refreshing ? "Fetching SEC Form 4 Filings..." : "Fetch Live SEC Form 4 Filings"}
              </button>
            </div>
          ) : (
            <>
              {refreshing && (
                <div className="px-3.5 py-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-xs text-cyan-200 flex items-center gap-2">
                  <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0" />
                  Refreshing latest Form 4 filings from SEC EDGAR...
                </div>
              )}
              {renderTransactionTable(filteredFeed, true)}
            </>
          )}
        </section>
      )}

      {/* Tab 2: Ticker Lookup */}
      {activeTab === "lookup" && (
        <section className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runTickerLookup(lookupInput);
              }}
              className="flex flex-wrap items-center gap-2.5"
            >
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={lookupInput}
                  onChange={(e) => setLookupInput(e.target.value)}
                  placeholder="Enter ticker (e.g. NVDA, AAPL, MSFT)..."
                  className="w-64 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-950 border border-slate-700 text-slate-100 uppercase placeholder:normal-case placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                />
              </div>
              <button
                type="submit"
                disabled={lookupLoading}
                className="px-3.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50"
              >
                {lookupLoading ? "Loading..." : "Lookup Filings"}
              </button>
            </form>

            {quickLookupChips.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="text-slate-500 mr-1">Quick Pick:</span>
                {quickLookupChips.map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    onClick={() => {
                      setLookupInput(sym);
                      runTickerLookup(sym);
                    }}
                    className={`px-2 py-0.5 rounded border transition ${
                      lookupSymbol === sym
                        ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-semibold"
                        : "bg-slate-900 hover:bg-slate-800 border-slate-800 text-slate-300"
                    }`}
                  >
                    {sym}
                    {ownedSymbols?.has(sym) ? " ★" : ""}
                  </button>
                ))}
              </div>
            )}
          </div>

          {lookupError && (
            <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {lookupError}
            </div>
          )}

          {lookupSymbol && !lookupLoading && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-bold text-slate-100">
                  <span>Recent Insider Transactions for {lookupSymbol}</span>
                  <span className="text-xs font-normal text-slate-400">
                    ({lookupRows.length} records)
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => onSelectStock(lookupSymbol)}
                  className="text-xs text-cyan-400 hover:text-cyan-300 font-medium"
                >
                  Open {lookupSymbol} Detail &rarr;
                </button>
              </div>
              {renderTransactionTable(lookupRows, false)}
            </div>
          )}
        </section>
      )}

      {/* Tab 3: High Insider Ownership */}
      {activeTab === "ownership" && (
        <section className="space-y-3">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>
              Top 50 S&amp;P 500 equities ranked by percentage of shares held by corporate insiders &amp; officers
            </span>
            <span className="tabular-nums">{highOwnershipStocks.length} ranked</span>
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    <th className="py-3 px-4">#</th>
                    <th className="py-3 px-3">Ticker &amp; Name</th>
                    <th className="py-3 px-3 text-right">Insider %</th>
                    <th className="py-3 px-3 text-right">Buy Score</th>
                    <th className="py-3 px-3">Signals</th>
                    <th className="py-3 px-3 text-right">Price</th>
                    <th className="py-3 px-3 text-right">1D %</th>
                    <th className="py-3 px-4 text-right">Mkt Cap</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {highOwnershipStocks.map((s, idx) => {
                    const up = (s.change_pct ?? 0) >= 0;
                    const bubbles = computeStockBubbles(s).slice(0, 3);
                    return (
                      <tr
                        key={s.symbol}
                        onClick={() => onSelectStock(s.symbol)}
                        className="hover:bg-slate-800/45 cursor-pointer transition"
                      >
                        <td className="py-2.5 px-4 text-slate-500 tabular-nums">{idx + 1}</td>
                        <td className="py-2.5 px-3">
                          <div className="flex items-center gap-1.5">
                            <span className="font-bold text-cyan-300">{s.symbol}</span>
                            {ownedSymbols?.has(s.symbol) && (
                              <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[9px] font-bold">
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
                          <div className="text-[11px] text-slate-400 truncate max-w-[200px]">
                            {s.name ?? s.symbol}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-right tabular-nums font-bold text-emerald-300">
                          {fmtPct(s.insider_pct)}
                        </td>
                        <td className="py-2.5 px-3 text-right tabular-nums">
                          <span className={`font-bold ${scoreTextColor(s.composite_score)}`}>
                            {fmtNum(s.composite_score, 1)}
                          </span>
                          {s.signal_tier && (
                            <span
                              className={`ml-1.5 inline-block px-1.5 py-0.2 rounded border text-[9px] font-semibold ${tierStyle(
                                s.signal_tier
                              )}`}
                            >
                              {s.signal_tier}
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-3">
                          <div className="flex flex-wrap gap-1">
                            {bubbles.map((b) => (
                              <span
                                key={b.id}
                                title={b.title}
                                className={`px-1.5 py-0.5 rounded border text-[9px] font-bold whitespace-nowrap ${b.cls}`}
                              >
                                {b.label}
                              </span>
                            ))}
                            {bubbles.length === 0 && <span className="text-slate-600">—</span>}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-right tabular-nums font-semibold text-slate-100">
                          {fmtPrice(s.price)}
                        </td>
                        <td
                          className={`py-2.5 px-3 text-right tabular-nums font-medium ${
                            up ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {fmtPct(s.change_pct, true)}
                        </td>
                        <td className="py-2.5 px-4 text-right tabular-nums text-slate-300">
                          {fmtCompact(s.market_cap, true)}
                        </td>
                      </tr>
                    );
                  })}
                  {highOwnershipStocks.length === 0 && (
                    <tr>
                      <td colSpan={8} className="py-10 text-center text-slate-500">
                        No insider ownership percentages populated yet.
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
