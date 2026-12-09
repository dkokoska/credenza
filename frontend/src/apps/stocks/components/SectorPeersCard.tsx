import React from "react";
import { GitCompare } from "lucide-react";
import type { StockSummary } from "../types";
import { AiRatingBadge } from "./AiRatingBadge";
import {
  canonicalSector,
  fmtNum,
  fmtPct,
  fmtPrice,
  scoreTextColor,
  tierStyle,
} from "../utils/format";

interface Props {
  currentStock: StockSummary;
  peers: StockSummary[];
  onSelectStock: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
}

export const SectorPeersCard: React.FC<Props> = ({
  currentStock,
  peers,
  onSelectStock,
  onCompareSymbols,
}) => {
  if (peers.length === 0) return null;

  const rows = [currentStock, ...peers];
  const compareSymbols = rows.map((r) => r.symbol);
  const sectorLabel = canonicalSector(currentStock.sector) || currentStock.sector || "Sector";

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <GitCompare className="w-4 h-4 text-cyan-400 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Sector Peers Snapshot</h3>
            <p className="text-[11px] text-slate-400">
              Top {sectorLabel} peers ranked by Buy Score (click a row to switch ticker)
            </p>
          </div>
        </div>

        {onCompareSymbols && (
          <button
            type="button"
            onClick={() => onCompareSymbols(compareSymbols)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-cyan-300 text-xs font-semibold transition"
          >
            Full Side-by-Side Compare &rarr;
          </button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-500">
              <th className="py-2 pr-3 font-medium">Ticker</th>
              <th className="py-2 px-3 font-medium text-right">Price</th>
              <th className="py-2 px-3 font-medium text-right">1D %</th>
              <th className="py-2 px-3 font-medium text-right">Buy Score</th>
              <th className="py-2 px-3 font-medium text-right">Fwd P/E</th>
              <th className="py-2 px-3 font-medium text-right">PEG</th>
              <th className="py-2 px-3 font-medium text-right">EPS Gr</th>
              <th className="py-2 pl-3 font-medium text-right">Div Yield</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {rows.map((row) => {
              const isCurrent = row.symbol === currentStock.symbol;
              const up = (row.change_pct ?? 0) >= 0;
              return (
                <tr
                  key={row.symbol}
                  onClick={() => {
                    if (!isCurrent) onSelectStock(row.symbol);
                  }}
                  className={
                    isCurrent
                      ? "bg-cyan-500/10"
                      : "hover:bg-slate-800/45 cursor-pointer transition-colors"
                  }
                >
                  <td className="py-2.5 pr-3">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-slate-100">{row.symbol}</span>
                      {isCurrent && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[10px] font-bold">
                          Current
                        </span>
                      )}
                    </div>
                    {row.name && (
                      <div className="text-[11px] text-slate-400 truncate max-w-[200px]">
                        {row.name}
                      </div>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums font-medium text-slate-200">
                    {fmtPrice(row.price)}
                  </td>
                  <td
                    className={`py-2.5 px-3 text-right tabular-nums font-medium ${
                      row.change_pct == null
                        ? "text-slate-400"
                        : up
                        ? "text-emerald-400"
                        : "text-rose-400"
                    }`}
                  >
                    {fmtPct(row.change_pct, true)}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums">
                    <div className="inline-flex flex-col items-end gap-1">
                      <div className="inline-flex items-center justify-end gap-1.5">
                        <span className={`font-bold ${scoreTextColor(row.composite_score)}`}>
                          {row.composite_score != null ? row.composite_score.toFixed(1) : "—"}
                        </span>
                        {row.signal_tier && (
                          <span
                            className={`hidden sm:inline-block px-1.5 py-0.5 rounded border text-[10px] font-semibold ${tierStyle(
                              row.signal_tier
                            )}`}
                          >
                            {row.signal_tier}
                          </span>
                        )}
                      </div>
                      {row.ai_verdict && (
                        <AiRatingBadge
                          compact
                          verdict={row.ai_verdict}
                          conviction={row.ai_conviction}
                          generatedAt={row.ai_memo_at}
                        />
                      )}
                    </div>
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">
                    {fmtNum(row.pe_fwd, 1, "x")}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">
                    {fmtNum(row.peg_fwd, 2)}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">
                    {fmtPct(row.eps_growth_fwd)}
                  </td>
                  <td className="py-2.5 pl-3 text-right tabular-nums text-slate-300">
                    {fmtPct(row.yield_fwd)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
