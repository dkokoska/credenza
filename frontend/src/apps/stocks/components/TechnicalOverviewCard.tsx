import React from "react";
import type { TechnicalOverview } from "../types";

interface Props {
  symbol: string;
  overview?: TechnicalOverview;
}

function pillClass(label?: string): string {
  switch (label) {
    case "Bullish":
    case "Oversold":
      return "bg-emerald-500/15 text-emerald-400";
    case "Bearish":
    case "Overbought":
      return "bg-rose-500/15 text-rose-400";
    default:
      return "bg-slate-800 text-slate-300";
  }
}

function overallClass(signal?: string): string {
  switch (signal) {
    case "Bullish":
      return "text-emerald-400";
    case "Bearish":
      return "text-rose-400";
    default:
      return "text-amber-400";
  }
}

function fmtBand(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val >= 100 ? `$${val.toFixed(0)}` : `$${val.toFixed(2)}`;
}

export const TechnicalOverviewCard: React.FC<Props> = ({ symbol, overview }) => {
  const o = overview;

  return (
    <section className="space-y-2.5">
      <h2 className="text-lg font-bold text-slate-100">{symbol} Technical Analysis</h2>

      <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        {/* Row 1 */}
        <div className="grid grid-cols-1 md:grid-cols-3 border-b border-slate-800/80 divide-y md:divide-y-0 md:divide-x divide-slate-800/80">
          {/* Overall Signal */}
          <div className="py-5 px-4 text-center flex flex-col items-center justify-center">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Overall Signal
            </div>
            <div className={`text-xl font-bold ${overallClass(o?.overall_signal)}`}>
              {o?.overall_signal || "Neutral"}
            </div>
            <div className="text-xs text-slate-400 mt-1 tabular-nums">
              {o?.buy_signals_pct !== null && o?.buy_signals_pct !== undefined
                ? `${o.buy_signals_pct}% buy signals`
                : "No live candle data"}
            </div>
          </div>

          {/* RSI (14) */}
          <div className="py-5 px-4 text-center flex flex-col items-center justify-center">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              RSI (14)
            </div>
            <div className="text-xl font-bold tabular-nums text-slate-100">
              {o?.rsi_14 !== null && o?.rsi_14 !== undefined ? o.rsi_14.toFixed(1) : "—"}
            </div>
            <span className={`mt-1.5 px-2.5 py-0.5 rounded text-[11px] font-semibold ${pillClass(o?.rsi_label)}`}>
              {o?.rsi_label || "Neutral"}
            </span>
          </div>

          {/* MACD */}
          <div className="py-5 px-4 text-center flex flex-col items-center justify-center">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              MACD
            </div>
            <div className="text-xl font-bold tabular-nums text-slate-100">
              {o?.macd !== null && o?.macd !== undefined ? o.macd.toFixed(2) : "—"}
            </div>
            <span className={`mt-1.5 px-2.5 py-0.5 rounded text-[11px] font-semibold ${pillClass(o?.macd_label)}`}>
              {o?.macd_label || "Neutral"}
            </span>
          </div>
        </div>

        {/* Row 2 */}
        <div className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-slate-800/80">
          {/* Stochastic %K */}
          <div className="py-5 px-4 text-center flex flex-col items-center justify-center">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Stochastic %K
            </div>
            <div className="text-xl font-bold tabular-nums text-slate-100">
              {o?.stoch_k !== null && o?.stoch_k !== undefined ? o.stoch_k.toFixed(1) : "—"}
            </div>
            <span className={`mt-1.5 px-2.5 py-0.5 rounded text-[11px] font-semibold ${pillClass(o?.stoch_label)}`}>
              {o?.stoch_label || "Neutral"}
            </span>
          </div>

          {/* Volatility (ATR) */}
          <div className="py-5 px-4 text-center flex flex-col items-center justify-center">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Volatility (ATR)
            </div>
            <div className="text-xl font-bold tabular-nums text-slate-100">
              {o?.atr_14 !== null && o?.atr_14 !== undefined ? `$${o.atr_14.toFixed(2)}` : "—"}
            </div>
            <div className="text-xs text-slate-400 mt-1 tabular-nums">
              {o?.atr_pct !== null && o?.atr_pct !== undefined
                ? `${o.atr_pct.toFixed(1)}% of price`
                : "—"}
            </div>
          </div>

          {/* Bollinger Band */}
          <div className="py-5 px-4 text-center flex flex-col items-center justify-center">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Bollinger Band
            </div>
            <div className="text-xl font-bold tabular-nums text-slate-100">
              {o?.bb_pct !== null && o?.bb_pct !== undefined ? `${Math.round(o.bb_pct)}%` : "—"}
            </div>
            <div className="text-xs text-slate-400 mt-1 tabular-nums">
              {o?.bb_lower !== null && o?.bb_lower !== undefined && o?.bb_upper !== null && o?.bb_upper !== undefined
                ? `${fmtBand(o.bb_lower)} - ${fmtBand(o.bb_upper)}`
                : "—"}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
