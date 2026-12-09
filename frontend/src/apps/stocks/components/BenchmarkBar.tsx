import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, RefreshCw, Search, Sparkles, TrendingDown, TrendingUp, Zap } from "lucide-react";
import type { StockSummary } from "../types";
import { fmtIndex, fmtPct, fmtPrice } from "../utils/format";

interface Props {
  benchmarks: StockSummary[];
  pinnedStocks?: StockSummary[];
  refreshing: boolean;
  refreshMode?: "prices" | "full" | null;
  onRefreshPrices: () => void;
  onRefresh: () => void;
  onSearchTicker: (symbol: string) => void;
  onOpenCopilot: () => void;
  onOpenMarkets?: () => void;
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
  refreshing,
  refreshMode = null,
  onRefreshPrices,
  onRefresh,
  onSearchTicker,
  onOpenCopilot,
  onOpenMarkets,
}) => {
  const [query, setQuery] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [menuOpen]);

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

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const sym = query.trim().toUpperCase();
    if (!sym) return;
    onSearchTicker(sym);
    setQuery("");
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

      <div className="flex items-center gap-3 shrink-0">
        <form onSubmit={handleSubmit} className="relative">
          <Search className="w-4 h-4 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Analyze ticker (e.g. AVGO)..."
            className="w-44 sm:w-56 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500 transition"
          />
        </form>

        <button
          onClick={onOpenCopilot}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-cyan-500/35 text-cyan-300 text-xs font-medium transition"
          title="Ask Alpha AI Copilot"
        >
          <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
          <span className="hidden sm:inline">Ask AI</span>
        </button>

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
      </div>
    </header>
  );
};
