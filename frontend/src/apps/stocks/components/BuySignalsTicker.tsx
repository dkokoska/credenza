import React, { useMemo } from "react";
import type { StockSummary } from "../types";
import { fmtPct, fmtPrice, scoreTextColor } from "../utils/format";

interface Props {
  stocks: StockSummary[];
  onSelectStock: (symbol: string) => void;
}

export const BuySignalsTicker: React.FC<Props> = ({ stocks, onSelectStock }) => {
  const buyStocks = useMemo(() => {
    return stocks
      .filter((s) => s.signal_tier === "Strong Buy" || s.signal_tier === "Buy")
      .sort((a, b) => (b.composite_score ?? 0) - (a.composite_score ?? 0));
  }, [stocks]);

  if (buyStocks.length === 0) return null;

  const marqueeStocks = buyStocks.slice(0, 25);
  const durationSec = Math.max(22, marqueeStocks.length * 4.5);

  const renderGroup = (prefix: string) => (
    <div className="flex items-center gap-6 pr-6 shrink-0">
      {marqueeStocks.map((s) => {
        const isStrong = s.signal_tier === "Strong Buy";
        const up = (s.change_pct ?? 0) >= 0;
        return (
          <button
            key={`${prefix}-${s.symbol}`}
            onClick={() => onSelectStock(s.symbol)}
            className="inline-flex items-center gap-2 px-2.5 py-1 rounded-lg hover:bg-slate-800/80 transition text-xs shrink-0"
          >
            <span
              className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide ${
                isStrong
                  ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                  : "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
              }`}
            >
              {isStrong ? "STRONG BUY" : "BUY"}
            </span>
            <span className="font-bold text-slate-100">{s.symbol}</span>
            <span className="tabular-nums text-slate-300">{fmtPrice(s.price)}</span>
            <span className={`tabular-nums font-medium ${up ? "text-emerald-400" : "text-rose-400"}`}>
              {fmtPct(s.change_pct, true)}
            </span>
            <span className={`tabular-nums font-semibold ${scoreTextColor(s.composite_score)}`}>
              Score {s.composite_score?.toFixed(1) ?? "—"}
            </span>
          </button>
        );
      })}
    </div>
  );

  return (
    <div className="ticker-container bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex items-center h-11">
      <div className="px-3.5 h-full bg-slate-900/95 border-r border-slate-800 flex items-center gap-2 shrink-0 z-10">
        <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
        <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
          Buy Range
        </span>
        <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-semibold tabular-nums">
          {buyStocks.length}
        </span>
      </div>

      <div className="flex-1 overflow-hidden relative">
        <div
          className="animate-ticker"
          style={{ "--ticker-duration": `${durationSec}s` } as React.CSSProperties}
        >
          {renderGroup("a")}
          {renderGroup("b")}
        </div>
      </div>
    </div>
  );
};
