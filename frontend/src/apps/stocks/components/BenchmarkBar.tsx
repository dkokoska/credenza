import React, { useEffect, useMemo, useRef, useState } from "react";
import { Bell, ChevronDown, RefreshCw, Search, Settings2, Target, Trash2, X, Zap } from "lucide-react";
import type { StockTab } from "../StocksApp";
import type { OpeningTapeSignal, StockAlertsResponse, StockSummary } from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

interface Props {
  benchmarks: StockSummary[];
  pinnedStocks?: StockSummary[];
  watchlist?: StockSummary[];
  alerts?: StockAlertsResponse | null;
  openingTape?: OpeningTapeSignal | null;
  refreshing: boolean;
  refreshMode?: "prices" | "full" | "pts" | null;
  onRefreshPrices: () => void;
  onRefresh: () => void;
  onRefreshModelPts?: () => void;
  autoRefreshLabel?: string | null;
  onOpenSystemJobs?: () => void;
  onSearchTicker: (symbol: string) => void;
  onDismissAlert?: (alertId: string) => void;
  onDismissAllAlerts?: () => void;
  onNavigateTab?: (tab: StockTab) => void;
  onOpenMarkets?: () => void;
}

const TOP_TICKER_ORDER = ["SPX:IND", "COMP:IND", "DJI", "BTC-USD", "GC=F", "CL=F"] as const;
const TOP_TICKER_SET = new Set<string>(TOP_TICKER_ORDER);
const TOP_TICKER_RANK: Record<string, number> = {
  "SPX:IND": 0,
  "COMP:IND": 1,
  DJI: 2,
  "BTC-USD": 3,
  "GC=F": 4,
  "CL=F": 5,
};

function displayLabel(symbol: string): string {
  if (symbol === "SPX:IND") return "S&P 500";
  if (symbol === "COMP:IND") return "NASDAQ";
  if (symbol === "DJI") return "DOW";
  if (symbol === "BTC-USD") return "BTC";
  if (symbol === "GC=F") return "GOLD";
  if (symbol === "CL=F") return "OIL";
  return symbol;
}

function labelColorClass(symbol: string): string {
  if (symbol === "BTC-USD") return "text-amber-300";
  if (symbol === "GC=F") return "text-yellow-300";
  if (symbol === "CL=F") return "text-sky-300";
  return "text-slate-200";
}

function formatTickerPrice(symbol: string, price?: number | null): string {
  if (symbol === "SPX:IND" || symbol === "COMP:IND" || symbol === "DJI") {
    return price !== null && price !== undefined
      ? Math.round(price).toLocaleString("en-US")
      : "—";
  }
  if (symbol === "BTC-USD" || symbol === "GC=F") {
    return price !== null && price !== undefined
      ? `$${Math.round(price).toLocaleString("en-US")}`
      : "—";
  }
  return fmtPrice(price);
}

export const BenchmarkBar: React.FC<Props> = ({
  benchmarks,
  pinnedStocks = [],
  watchlist = [],
  alerts = null,
  openingTape = null,
  refreshing,
  refreshMode = null,
  onRefreshPrices,
  onRefresh,
  onRefreshModelPts,
  autoRefreshLabel = null,
  onOpenSystemJobs,
  onSearchTicker,
  onDismissAlert,
  onDismissAllAlerts,
  onNavigateTab,
  onOpenMarkets,
}) => {
  const [query, setQuery] = useState("");
  const [acOpen, setAcOpen] = useState(false);
  const [acIdx, setAcIdx] = useState(-1);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const searchRef = useRef<HTMLDivElement | null>(null);
  const alertsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!menuOpen && !acOpen && !alertsOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (menuOpen && menuRef.current && !menuRef.current.contains(target)) {
        setMenuOpen(false);
      }
      if (acOpen && searchRef.current && !searchRef.current.contains(target)) {
        setAcOpen(false);
      }
      if (alertsOpen && alertsRef.current && !alertsRef.current.contains(target)) {
        setAlertsOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        setAcOpen(false);
        setAlertsOpen(false);
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [menuOpen, acOpen, alertsOpen]);

  const acMatches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const exactPrefix: StockSummary[] = [];
    const subMatch: StockSummary[] = [];
    for (const s of watchlist) {
      const symLow = s.symbol.toLowerCase();
      const nameLow = (s.name || "").toLowerCase();
      if (symLow.startsWith(q)) exactPrefix.push(s);
      else if (symLow.includes(q) || nameLow.includes(q)) subMatch.push(s);
    }
    return [...exactPrefix, ...subMatch].slice(0, 8);
  }, [query, watchlist]);

  const tickerItems = useMemo(() => {
    const bySym = new Map<string, StockSummary>();
    for (const b of benchmarks) {
      if (TOP_TICKER_SET.has(b.symbol) && !bySym.has(b.symbol)) {
        bySym.set(b.symbol, b);
      }
    }
    return Array.from(bySym.values()).sort(
      (a, b) => (TOP_TICKER_RANK[a.symbol] ?? 99) - (TOP_TICKER_RANK[b.symbol] ?? 99)
    );
  }, [benchmarks]);

  // Suppress unused prop warning while keeping backwards-compatible signature
  void pinnedStocks;

  const pickSymbol = (sym: string) => {
    onSearchTicker(sym);
    setQuery("");
    setAcOpen(false);
    setAcIdx(-1);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (acOpen && acIdx >= 0 && acIdx < acMatches.length) {
      pickSymbol(acMatches[acIdx].symbol);
      return;
    }
    const sym = query.trim().toUpperCase();
    if (!sym) return;
    pickSymbol(sym);
  };

  const handleItemClick = (symbol: string) => {
    if (symbol === "BTC-USD") {
      onSearchTicker(symbol);
      return;
    }
    if (onOpenMarkets) {
      onOpenMarkets();
      return;
    }
    onSearchTicker(symbol);
  };

  const marketsTooltip = useMemo(() => {
    if (
      openingTape &&
      (openingTape.es_change_pct != null || openingTape.nq_change_pct != null)
    ) {
      const parts: string[] = [];
      if (openingTape.es_change_pct != null) parts.push(`ES ${fmtPct(openingTape.es_change_pct, true)}`);
      if (openingTape.nq_change_pct != null) parts.push(`NQ ${fmtPct(openingTape.nq_change_pct, true)}`);
      return `${openingTape.session_label} · ${parts.join(" · ")} — ${openingTape.headline}`;
    }
    return "Open Global Market Data";
  }, [openingTape]);

  const marketsDotCls =
    openingTape?.tone === "bearish"
      ? "bg-rose-400"
      : openingTape?.tone === "bullish"
      ? "bg-emerald-400"
      : "bg-emerald-400";

  return (
    <header className="h-12 mx-3 sm:mx-4 lg:mx-6 mt-2.5 rounded-xl border border-slate-800/90 bg-[#0d1424]/95 backdrop-blur-md shadow-md px-3 lg:px-3.5 flex items-center justify-between gap-2.5 sticky top-2.5 z-20">
      <div className="flex-1 min-w-0 flex items-center gap-2 overflow-hidden">
        <button
          type="button"
          onClick={() => onOpenMarkets?.()}
          className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-wider font-semibold text-slate-400 hover:text-cyan-300 shrink-0 transition"
          title={marketsTooltip}
        >
          <span className={`w-2 h-2 rounded-full animate-pulse ${marketsDotCls}`} />
          <span className="hidden 2xl:inline">Markets</span>
        </button>

        <div className="flex-1 min-w-0 flex items-center gap-1.5 overflow-x-auto no-scrollbar">
          {tickerItems.map((item) => {
            const pct = item.change_pct ?? 0;
            const up = pct >= 0;
            const isCrypto = item.symbol === "BTC-USD";
            return (
              <button
                key={item.symbol}
                type="button"
                onClick={() => handleItemClick(item.symbol)}
                title={
                  isCrypto
                    ? `${item.name || item.symbol} ${fmtPrice(item.price)} — Open detail view`
                    : `${item.name || item.symbol} ${
                        item.price != null ? item.price.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"
                      } — Open Global Market Data`
                }
                className="flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-slate-900/90 border border-slate-800 hover:border-cyan-500/45 text-[11px] shrink-0 transition cursor-pointer whitespace-nowrap"
              >
                <span className={`font-semibold ${labelColorClass(item.symbol)}`}>
                  {displayLabel(item.symbol)}
                </span>
                <span className="tabular-nums text-slate-200">
                  {formatTickerPrice(item.symbol, item.price)}
                </span>
                <span
                  className={`tabular-nums font-medium ${
                    item.change_pct == null
                      ? "text-slate-500"
                      : up
                      ? "text-emerald-400"
                      : "text-rose-400"
                  }`}
                >
                  {fmtPct(item.change_pct, true)}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex items-center gap-2.5 shrink-0">
        <div ref={searchRef} className="relative">
          <form onSubmit={handleSubmit} className="relative">
            <Search className="w-4 h-4 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onFocus={() => setAcOpen(true)}
              onChange={(e) => {
                setQuery(e.target.value);
                setAcOpen(true);
                setAcIdx(-1);
              }}
              onKeyDown={(e) => {
                if (!acOpen || acMatches.length === 0) return;
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setAcIdx((i) => Math.min(acMatches.length - 1, i + 1));
                } else if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setAcIdx((i) => Math.max(-1, i - 1));
                }
              }}
              placeholder="Ticker..."
              className="w-24 sm:w-28 focus:w-40 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500 transition-all"
            />
          </form>

          {acOpen && acMatches.length > 0 && (
            <div className="absolute left-0 top-full mt-1.5 w-72 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl shadow-black/80 py-1 z-50">
              {acMatches.map((m, i) => (
                <button
                  key={m.symbol}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    pickSymbol(m.symbol);
                  }}
                  className={`w-full px-3 py-1.5 text-left flex items-center justify-between gap-2 text-xs transition ${
                    i === acIdx ? "bg-cyan-500/20 text-cyan-200" : "hover:bg-slate-800/80 text-slate-200"
                  }`}
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="font-bold text-cyan-300 shrink-0">{m.symbol}</span>
                    <span className="text-[11px] text-slate-400 truncate">{m.name || m.sector || ""}</span>
                  </div>
                  <span className="tabular-nums text-[11px] text-slate-300 shrink-0">
                    {fmtPrice(m.price)}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Live Alerts Bell */}
        <div ref={alertsRef} className="relative">
          <button
            type="button"
            onClick={() => setAlertsOpen((v) => !v)}
            className={`relative inline-flex items-center justify-center p-1.5 rounded-lg border text-xs transition ${
              (alerts?.critical_count ?? 0) > 0
                ? "bg-rose-500/15 border-rose-500/45 text-rose-300 hover:bg-rose-500/25"
                : (alerts?.warning_count ?? 0) > 0
                ? "bg-amber-500/15 border-amber-500/45 text-amber-300 hover:bg-amber-500/25"
                : (alerts?.total_count ?? 0) > 0
                ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-300 hover:bg-emerald-500/25"
                : "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200"
            }`}
            title={
              alerts && alerts.total_count > 0
                ? `${alerts.total_count} active Alpha triggers`
                : "Alpha Triggers & Alerts"
            }
          >
            <Bell className="w-4 h-4" />
            {(alerts?.total_count ?? 0) > 0 && (
              <span
                className={`ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-bold tabular-nums ${
                  (alerts?.critical_count ?? 0) > 0
                    ? "bg-rose-500 text-white"
                    : (alerts?.warning_count ?? 0) > 0
                    ? "bg-amber-400 text-slate-950"
                    : "bg-emerald-400 text-slate-950"
                }`}
              >
                {alerts?.total_count}
              </span>
            )}
          </button>

          {alertsOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-80 sm:w-96 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl shadow-black/80 overflow-hidden z-50">
              <div className="px-3.5 py-2.5 border-b border-slate-800 flex items-center justify-between bg-slate-900/70">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-200">
                  Live Alpha Alerts ({alerts?.total_count ?? 0})
                </span>
                <div className="flex items-center gap-1">
                  {onDismissAllAlerts && (alerts?.total_count ?? 0) > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        onDismissAllAlerts();
                        setAlertsOpen(false);
                      }}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium text-slate-300 hover:text-rose-200 hover:bg-rose-500/15 border border-slate-700/80 hover:border-rose-500/40 transition"
                      title="Clear all alerts and close"
                      aria-label="Clear all alerts and close"
                    >
                      <Trash2 className="w-3 h-3" />
                      <span>Clear</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setAlertsOpen(false)}
                    className="p-1 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 transition"
                    title="Close without clearing"
                    aria-label="Close without clearing"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
              <div className="max-h-80 overflow-y-auto divide-y divide-slate-800/70">
                {!alerts || alerts.alerts.length === 0 ? (
                  <div className="py-8 text-center text-xs text-slate-500">
                    All quiet — no active stop breaches, buy-zone hits, or warnings.
                  </div>
                ) : (
                  alerts.alerts.map((a) => (
                    <div key={a.id} className="px-3.5 py-2.5 hover:bg-slate-800/40 flex items-start gap-2.5 text-xs">
                      <span
                        className={`mt-1 w-2 h-2 rounded-full shrink-0 ${
                          a.severity === "critical"
                            ? "bg-rose-400"
                            : a.severity === "warning"
                            ? "bg-amber-400"
                            : "bg-emerald-400"
                        }`}
                      />
                      <button
                        type="button"
                        onClick={() => {
                          setAlertsOpen(false);
                          if (
                            a.action_tab === "portfolio" ||
                            a.action_tab === "prebuy" ||
                            a.action_tab === "news" ||
                            a.action_tab === "youtube"
                          ) {
                            onNavigateTab?.(a.action_tab);
                          } else {
                            onSearchTicker(a.symbol);
                          }
                        }}
                        className="flex-1 min-w-0 text-left"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-100 truncate">{a.title}</span>
                          {a.metric_label && (
                            <span className="text-[10px] font-mono text-cyan-300 shrink-0">{a.metric_label}</span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 line-clamp-2 mt-0.5">{a.detail}</div>
                      </button>
                      {onDismissAlert && (
                        <button
                          type="button"
                          onClick={() => onDismissAlert(a.id)}
                          className="p-1 text-slate-500 hover:text-slate-200 shrink-0"
                          title="Dismiss for today"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        <div ref={menuRef} className="relative inline-flex items-stretch">
          <div className="inline-flex items-stretch rounded-lg border border-cyan-500/30 bg-cyan-500/15 overflow-hidden">
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                onRefreshPrices();
              }}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 hover:bg-cyan-500/20 text-cyan-300 text-xs font-medium disabled:opacity-50 transition"
              title="Fast quote refresh (prices, Day P&L & Pre-Buy zones)"
            >
              {refreshing ? (
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Zap className="w-3.5 h-3.5" />
              )}
              <span className="hidden sm:inline">
                {refreshing
                  ? refreshMode === "full"
                    ? "Full Refresh..."
                    : refreshMode === "pts"
                    ? "Model PTs..."
                    : "Updating..."
                  : "Quick Prices"}
              </span>
            </button>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              disabled={refreshing}
              aria-label="Refresh options"
              aria-expanded={menuOpen}
              className="inline-flex items-center justify-center px-1.5 border-l border-cyan-500/30 hover:bg-cyan-500/25 text-cyan-300 disabled:opacity-50 transition"
              title="Choose Quick Prices or Full Refresh"
            >
              <ChevronDown className="w-3.5 h-3.5" />
            </button>
          </div>

          {menuOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-72 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl shadow-black/70 p-1.5 z-50 space-y-1">
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  onRefreshPrices();
                }}
                className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 transition flex items-start gap-2.5"
              >
                <Zap className="w-4 h-4 text-cyan-400 shrink-0 mt-0.5" />
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-100">Quick Prices</div>
                  <div className="text-[11px] text-slate-400">
                    Fast quotes, Day P&amp;L &amp; Buy Zones (~2s)
                  </div>
                </div>
              </button>
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  onRefresh();
                }}
                className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 transition flex items-start gap-2.5"
              >
                <RefreshCw className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-100">Full Refresh</div>
                  <div className="text-[11px] text-slate-400">
                    Prices + 1Y Technicals &amp; Quant Scores
                  </div>
                </div>
              </button>
              {onRefreshModelPts && (
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    onRefreshModelPts();
                  }}
                  className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 transition flex items-start gap-2.5"
                >
                  <Target className="w-4 h-4 text-indigo-400 shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-100">Refresh Active Model PTs</div>
                    <div className="text-[11px] text-slate-400">
                      Portfolio &amp; Pre-Buy targets (Custom PTs protected)
                    </div>
                  </div>
                </button>
              )}
              {(autoRefreshLabel || onOpenSystemJobs) && (
                <div className="pt-1 mt-1 border-t border-slate-800 space-y-1">
                  {autoRefreshLabel && (
                    <div className="px-2.5 pt-1 text-[10px] text-slate-500 leading-snug">
                      Auto: {autoRefreshLabel}
                    </div>
                  )}
                  {onOpenSystemJobs && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        onOpenSystemJobs();
                      }}
                      className="w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-slate-800/80 text-[11px] font-medium text-cyan-300 flex items-center gap-2 transition"
                    >
                      <Settings2 className="w-3.5 h-3.5 shrink-0" />
                      <span>Manage Auto-Refresh &amp; Jobs →</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
