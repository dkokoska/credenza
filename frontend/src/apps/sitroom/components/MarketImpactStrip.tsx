import React from "react";
import { Briefcase, Lock, Shield, TrendingDown, TrendingUp } from "lucide-react";
import { THEATER_LABELS } from "../api";
import type { MarketImpactResponse } from "../types";

interface Props {
  data: MarketImpactResponse | null;
  compact?: boolean;
  standalone?: boolean;
  onSelectSymbol?: (symbol: string) => void;
}

export const MarketImpactStrip: React.FC<Props> = ({
  data,
  compact = false,
  standalone = false,
  onSelectSymbol,
}) => {
  if (!data) return null;

  const isStandalone = standalone || import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const visibleProxies = compact ? data.proxies.slice(0, 8) : data.proxies;

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Shield className="w-4 h-4 text-amber-400" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            {isStandalone
              ? "Geopolitical Macro & Commodity Proxies"
              : "Geopolitical Market & Portfolio Exposure"}
          </h3>
        </div>
        {isStandalone ? null : data.alpha_locked ? (
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-900 border border-slate-700/80 text-[11px] text-slate-400">
            <Lock className="w-3 h-3 text-slate-400" />
            <span>Alpha PIN locked · portfolio exposures hidden</span>
          </div>
        ) : (
          data.portfolio_exposures.length > 0 && (
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200 tabular-nums">
              <Briefcase className="w-3.5 h-3.5" />
              <span>
                {data.portfolio_exposures.length} Exposed Holding{data.portfolio_exposures.length === 1 ? "" : "s"} · $
                {data.portfolio_total_exposed_value.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </span>
            </div>
          )
        )}
      </div>

      {/* Macro / Sector Proxies */}
      <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-2">
        {visibleProxies.map((p) => {
          const chg = p.change_pct ?? 0;
          const up = chg >= 0;
          return (
            <div
              key={p.symbol}
              className="bg-slate-900/70 border border-slate-800 rounded-lg px-2.5 py-2 space-y-0.5"
              title={`${p.name} (${p.group}) — Linked: ${p.theaters.map((t) => THEATER_LABELS[t] || t).join(", ")}`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="text-[11px] font-bold text-slate-100">{p.symbol}</span>
                <span className="text-[9px] text-slate-500 uppercase truncate">{p.group}</span>
              </div>
              <div className="text-xs font-semibold tabular-nums text-slate-200">
                {p.price !== null && p.price !== undefined ? p.price.toFixed(2) : "—"}
              </div>
              <div
                className={`inline-flex items-center gap-0.5 text-[10px] font-semibold tabular-nums ${
                  p.change_pct == null ? "text-slate-500" : up ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {p.change_pct != null &&
                  (up ? <TrendingUp className="w-2.5 h-2.5" /> : <TrendingDown className="w-2.5 h-2.5" />)}
                {p.change_pct != null ? `${up ? "+" : ""}${(chg * 100).toFixed(2)}%` : "—"}
              </div>
            </div>
          );
        })}
      </div>

      {/* Stock Scavenger Portfolio Cross-Reference */}
      {!isStandalone && !data.alpha_locked && data.portfolio_exposures.length > 0 && (
        compact ? (
          <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/80">
            <span className="text-[11px] text-slate-400 mr-1">Your Holdings Impact:</span>
            {data.portfolio_exposures.slice(0, 8).map((h) => {
              const cls = `px-2 py-0.5 rounded-md border text-[11px] font-medium tabular-nums ${
                h.sensitivity.includes("Risk")
                  ? "bg-rose-500/15 border-rose-500/35 text-rose-200"
                  : h.sensitivity.includes("Hedge")
                  ? "bg-amber-500/15 border-amber-500/35 text-amber-200"
                  : "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
              }`;
              return onSelectSymbol ? (
                <button
                  key={h.symbol}
                  type="button"
                  onClick={() => onSelectSymbol(h.symbol)}
                  title={`${h.name} — ${h.channel} (${h.sensitivity}). Open in Alpha`}
                  className={`${cls} hover:brightness-125 transition-all cursor-pointer`}
                >
                  {h.symbol} · {h.channel}
                </button>
              ) : (
                <span
                  key={h.symbol}
                  title={`${h.name} — ${h.channel} (${h.sensitivity})`}
                  className={cls}
                >
                  {h.symbol} · {h.channel}
                </span>
              );
            })}
          </div>
        ) : (
          <div className="overflow-x-auto pt-2 border-t border-slate-800/80">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="text-[10px] uppercase tracking-wider text-slate-500 border-b border-slate-800">
                  <th className="py-2 pr-3">Holding</th>
                  <th className="py-2 px-3">Transmission Channel</th>
                  <th className="py-2 px-3">Sensitivity</th>
                  <th className="py-2 px-3">Theaters</th>
                  <th className="py-2 px-3 text-right">Value</th>
                  <th className="py-2 pl-3 text-right">Unrealized P&amp;L</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.portfolio_exposures.map((h) => (
                  <tr
                    key={h.symbol}
                    onClick={onSelectSymbol ? () => onSelectSymbol(h.symbol) : undefined}
                    className={`hover:bg-slate-900/60 ${onSelectSymbol ? "cursor-pointer" : ""}`}
                  >
                    <td className="py-2 pr-3 font-semibold text-slate-100">
                      <span className={onSelectSymbol ? "text-amber-300 hover:underline" : ""}>{h.symbol}</span>{" "}
                      <span className="font-normal text-slate-500 text-[11px]">{h.name}</span>
                    </td>
                    <td className="py-2 px-3 text-slate-300">{h.channel}</td>
                    <td className="py-2 px-3">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${
                          h.sensitivity.includes("Risk")
                            ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                            : h.sensitivity.includes("Hedge")
                            ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                            : "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                        }`}
                      >
                        {h.sensitivity}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-[11px] text-slate-400">
                      {h.theaters.map((t) => THEATER_LABELS[t] || t).join(", ")}
                    </td>
                    <td className="py-2 px-3 text-right tabular-nums text-slate-200">
                      {h.market_value != null ? `$${h.market_value.toLocaleString()}` : "—"}
                    </td>
                    <td
                      className={`py-2 pl-3 text-right tabular-nums font-medium ${
                        (h.unrealized_pnl_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {h.unrealized_pnl_pct != null
                        ? `${h.unrealized_pnl_pct >= 0 ? "+" : ""}${(h.unrealized_pnl_pct * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </div>
  );
};
