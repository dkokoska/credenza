import React, { useEffect, useMemo, useRef, useState } from "react";
import { Bell, ChevronDown, Lock, RefreshCw, Search, Shield, Trash2, TrendingDown, TrendingUp, X, Zap } from "lucide-react";
import type { StockTab } from "../StocksApp";
import type { OpeningTapeSignal, StockAlertsResponse, StockSummary } from "../types";
import { fmtIndex, fmtPct, fmtPrice } from "../utils/format";

interface Props {
  benchmarks: StockSummary[];
  pinnedStocks?: StockSummary[];
  watchlist?: StockSummary[];
  alerts?: StockAlertsResponse | null;
  openingTape?: OpeningTapeSignal | null;
  refreshing: boolean;
  refreshMode?: "prices" | "full" | null;
  onRefreshPrices: () => void;
  onRefresh: () => void;
  onSearchTicker: (symbol: string) => void;
  onDismissAlert?: (alertId: string) => void;
  onDismissAllAlerts?: () => void;
  onNavigateTab?: (tab: StockTab) => void;
  onOpenMarkets?: () => void;
  alphaPinEnabled?: boolean;
  onLockAlpha?: () => void;
  onOpenPinSettings?: () => void;
}

const SYMBOL_ORDER: Record<string, number> = {
  "COMP:IND": 0,
  DJI: 1,
  "BTC-USD": 2,
  GOOG: 3,
};

function displayLabel(symbol: string): string {
  if (symbol === "COMP:IND") return "NASDAQ";
  if (symbol === "BTC-USD") return "BTC";
  return symbol;
}

function formatTickerPrice(symbol: string, price?: number | null): string {
  if (symbol === "COMP:IND" || symbol === "DJI") {
    return fmtIndex(price);
  }
  if (symbol === "BTC-USD") {
    return price !== null && price !== undefined ? `$${fmtIndex(price)}` : "—";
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
  onSearchTicker,
  onDismissAlert,
  onDismissAllAlerts,
  onNavigateTab,
  onOpenMarkets,
  alphaPinEnabled = false,
  onLockAlpha,
  onOpenPinSettings,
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
    for (const b of [...benchmarks, ...pinnedStocks]) {
      if (!bySym.has(b.symbol)) {
        bySym.set(b.symbol, b);
      }
    }
    return Array.from(bySym.values()).sort((a, b) => {
      const oa = SYMBOL_ORDER[a.symbol] ?? 99;
      const ob = SYMBOL_ORDER[b.symbol] ?? 99;
      if (oa !== ob) return oa - ob;
      return a.symbol.localeCompare(b.symbol);
    });
  }, [benchmarks, pinnedStocks]);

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
    if ((symbol === "COMP:IND" || symbol === "DJI") && onOpenMarkets) {
      onOpenMarkets();
      return;
    }
    onSearchTicker(symbol);
  };

  const renderHalfTrack = (halfKey: string) => (
    <div className="flex items-center gap-3 pr-3 shrink-0">
      {[0, 1, 2].map((rep) => (
        <React.Fragment key={`${halfKey}-${rep}`}>
          {tickerItems.map((item) => {
            const pct = item.change_pct ?? 0;
            const up = pct >= 0;
            const isCrypto = item.symbol === "BTC-USD";
            const isStock = item.is_benchmark === 0;
            return (
              <button
                key={`${halfKey}-${rep}-${item.symbol}`}
                type="button"
                onClick={() => handleItemClick(item.symbol)}
                title={
                  item.is_benchmark === 1 && !isCrypto
                    ? `${item.name || item.symbol} — Open Global Market Data`
                    : `${item.name || item.symbol} — Open detail view`
                }
                className="flex items-center gap-2 px-3 py-1 rounded-md bg-slate-900/90 border border-slate-800 hover:border-cyan-500/45 text-xs shrink-0 transition cursor-pointer"
              >
                <span
                  className={`font-semibold ${
                    isCrypto
                      ? "text-amber-300"
                      : isStock
                      ? "text-cyan-300"
                      : "text-slate-200"
                  }`}
                >
                  {displayLabel(item.symbol)}
                </span>
                <span className="tabular-nums text-slate-200">
                  {formatTickerPrice(item.symbol, item.price)}
                </span>
                <span
                  className={`tabular-nums inline-flex items-center gap-0.5 font-medium ${
                    up ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {up ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                  {fmtPct(item.change_pct, true)}
                </span>
              </button>
            );
          })}
        </React.Fragment>
      ))}
    </div>
  );

  return (
    <header className="h-14 border-b border-slate-800 bg-[#0d1424]/95 backdrop-blur px-4 lg:px-6 flex items-center justify-between gap-4 sticky top-0 z-20">
      <div className="flex-1 min-w-0 flex items-center gap-3 overflow-hidden">
        <button
          type="button"
          onClick={() => onOpenMarkets?.()}
          className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-wider font-semibold text-slate-400 hover:text-cyan-300 shrink-0 transition"
          title="Open Global Market Data"
        >
          <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
          <span className="hidden sm:inline">Markets</span>
        </button>

        {openingTape && (openingTape.es_change_pct != null || openingTape.nq_change_pct != null) && (
          <button
            type="button"
            onClick={() => onOpenMarkets?.()}
            title={`${openingTape.session_label} · ${openingTape.regime} — ${openingTape.headline}`}
            className={`hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-semibold tabular-nums shrink-0 transition ${
              openingTape.tone === "bearish"
                ? "bg-rose-500/15 border-rose-500/40 text-rose-300 hover:border-rose-400"
                : openingTape.tone === "bullish"
                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:border-emerald-400"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:border-cyan-500/45"
            }`}
          >
            <span className="uppercase text-[10px] opacity-80">
              {openingTape.session === "premarket"
                ? "PRE"
                : openingTape.session === "overnight"
                ? "23×5"
                : openingTape.session === "afterhours"
                ? "AH"
                : "FUT"}
            </span>
            {openingTape.es_change_pct != null && (
              <span>ES {fmtPct(openingTape.es_change_pct, true)}</span>
            )}
            {openingTape.nq_change_pct != null && (
              <span className="opacity-90">NQ {fmtPct(openingTape.nq_change_pct, true)}</span>
            )}
          </button>
        )}

        <div className="ticker-container flex-1 min-w-0 overflow-hidden relative">
          <div className="pointer-events-none absolute inset-y-0 left-0 w-4 bg-gradient-to-r from-[#0d1424] to-transparent z-10" />
          <div className="pointer-events-none absolute inset-y-0 right-0 w-6 bg-gradient-to-l from-[#0d1424] to-transparent z-10" />
          {tickerItems.length > 0 && (
            <div
              className="animate-ticker"
              style={{ "--ticker-duration": "32s" } as React.CSSProperties}
            >
              {renderHalfTrack("a")}
              {renderHalfTrack("b")}
            </div>
          )}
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
              placeholder="Analyze ticker or name..."
              className="w-44 sm:w-56 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500 transition"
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
            <div className="absolute right-0 top-full mt-1.5 w-64 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl shadow-black/70 p-1.5 z-50 space-y-1">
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
            </div>
          )}
        </div>

        {(onLockAlpha || onOpenPinSettings) && (
          <div className="flex items-center shrink-0">
            {alphaPinEnabled && onLockAlpha && onOpenPinSettings ? (
              <div className="inline-flex items-stretch rounded-lg border border-amber-500/35 bg-amber-500/15 overflow-hidden shrink-0">
                <button
                  type="button"
                  onClick={onLockAlpha}
                  title="Lock Alpha now (requires PIN to re-open)"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 hover:bg-amber-500/25 text-amber-200 text-xs font-semibold transition"
                >
                  <Lock className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Lock</span>
                </button>
                <button
                  type="button"
                  onClick={onOpenPinSettings}
                  title="Manage Alpha PIN Lock"
                  aria-label="Manage Alpha PIN Lock"
                  className="inline-flex items-center justify-center px-2 border-l border-amber-500/35 hover:bg-amber-500/25 text-amber-200/80 hover:text-amber-100 transition"
                >
                  <Shield className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : alphaPinEnabled && onLockAlpha ? (
              <button
                type="button"
                onClick={onLockAlpha}
                title="Lock Alpha now (requires PIN to re-open)"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-500/35 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 text-xs font-semibold transition"
              >
                <Lock className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Lock</span>
              </button>
            ) : onOpenPinSettings ? (
              <button
                type="button"
                onClick={onOpenPinSettings}
                title={alphaPinEnabled ? "Manage Alpha PIN Lock" : "Set Alpha PIN Lock"}
                className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-slate-700/80 bg-slate-900/70 hover:bg-slate-800 text-slate-400 hover:text-cyan-300 text-xs font-medium transition"
              >
                <Shield className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">PIN</span>
              </button>
            ) : null}
          </div>
        )}
      </div>
    </header>
  );
};
