import React, { useCallback, useEffect, useState } from "react";
import { Scale, X } from "lucide-react";
import { api } from "../api";
import type { PortfolioHoldingItem, RebalancePreviewResponse } from "../types";
import { fmtNum } from "../utils/format";

function fmtMoney(val: number): string {
  const abs = Math.abs(val);
  const str = `$${abs.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
  return val < 0 ? `-${str}` : str;
}

interface Props {
  open: boolean;
  holdings: PortfolioHoldingItem[];
  totalValue: number;
  cash: number;
  onClose: () => void;
  onApplied: (stagedCount: number) => void;
}

export const PortfolioRebalancerModal: React.FC<Props> = ({
  open,
  holdings,
  totalValue,
  cash,
  onClose,
  onApplied,
}) => {
  const [weights, setWeights] = useState<Record<string, number>>({});
  const [preview, setPreview] = useState<RebalancePreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const init: Record<string, number> = {};
    for (const h of holdings) {
      init[h.symbol] = Number(((h.target_weight_pct ?? h.weight_pct ?? 0)).toFixed(2));
    }
    setWeights(init);
    setError(null);
  }, [open, holdings]);

  const refreshPreview = useCallback(async (wMap: Record<string, number>) => {
    if (Object.keys(wMap).length === 0) return;
    try {
      const res = await api.previewPortfolioRebalance(wMap);
      setPreview(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not preview rebalance");
    }
  }, []);

  useEffect(() => {
    if (!open || Object.keys(weights).length === 0) return;
    const t = window.setTimeout(() => {
      void refreshPreview(weights);
    }, 180);
    return () => window.clearTimeout(t);
  }, [open, weights, refreshPreview]);

  if (!open) return null;

  const setEqualWeight = () => {
    if (holdings.length === 0) return;
    const cashPct = totalValue > 0 ? Math.max(0, (cash / totalValue) * 100) : 0;
    const eq = Math.max(0, Math.min(100, (100 - cashPct) / holdings.length));
    const next: Record<string, number> = {};
    for (const h of holdings) next[h.symbol] = Number(eq.toFixed(2));
    setWeights(next);
  };

  const setCapAt12 = () => {
    const next: Record<string, number> = {};
    for (const h of holdings) {
      next[h.symbol] = Number(Math.min(12, h.weight_pct ?? 0).toFixed(2));
    }
    setWeights(next);
  };

  const setMatchCurrent = () => {
    const next: Record<string, number> = {};
    for (const h of holdings) {
      next[h.symbol] = Number((h.weight_pct ?? 0).toFixed(2));
    }
    setWeights(next);
  };

  const handleApply = async (stageBuys: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.applyPortfolioRebalance(weights, stageBuys);
      onApplied(res.staged_count);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save target weights");
    } finally {
      setBusy(false);
    }
  };

  const weightSum = Object.values(weights).reduce((acc, v) => acc + (Number.isFinite(v) ? v : 0), 0);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl max-h-[88vh] flex flex-col rounded-2xl bg-slate-950 border border-slate-700 shadow-2xl overflow-hidden text-xs"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-slate-800 bg-slate-900/80">
          <div className="flex items-center gap-2">
            <Scale className="w-4 h-4 text-cyan-400" />
            <div>
              <h2 className="text-sm font-bold text-slate-100">Full-Book Target-Weight Rebalancer</h2>
              <p className="text-[11px] text-slate-400">
                Edit target weights, inspect exact share/dollar deltas, save targets &amp; optionally stage buys to Pre-Buy
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-800 hover:text-slate-100">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b border-slate-800/80 bg-slate-900/40">
          <div className="flex flex-wrap items-center gap-1.5">
            <button type="button" onClick={setEqualWeight} className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium">
              Equal Weight
            </button>
            <button type="button" onClick={setCapAt12} className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium">
              Cap at 12%
            </button>
            <button type="button" onClick={setMatchCurrent} className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium">
              Match Current
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-3 tabular-nums text-[11px]">
            <span className={weightSum > 100.05 ? "text-rose-400 font-bold" : "text-slate-300"}>
              Sum: <strong>{weightSum.toFixed(1)}%</strong> / 100%
            </span>
            {preview && (
              <span className={preview.cash_sufficient ? "text-emerald-300" : "text-rose-300 font-semibold"}>
                Proj Cash: {fmtMoney(preview.projected_cash_usd)} ({preview.projected_cash_pct.toFixed(1)}%)
              </span>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{error}</div>
          )}

          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left border-collapse text-[11px] tabular-nums min-w-[640px]">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-500 bg-slate-900/60">
                  <th className="py-2 pl-3 pr-2">Ticker</th>
                  <th className="py-2 px-2 text-right">Current %</th>
                  <th className="py-2 px-2 text-right">Target %</th>
                  <th className="py-2 px-2 text-right">Drift</th>
                  <th className="py-2 px-2 text-center">Action</th>
                  <th className="py-2 px-2 text-right">Delta $</th>
                  <th className="py-2 pl-2 pr-3 text-right">Delta Sh</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {(preview?.rows ?? holdings.map((h) => ({
                  symbol: h.symbol,
                  name: h.name,
                  price: h.price ?? h.avg_cost,
                  market_value: h.market_value ?? 0,
                  current_weight_pct: h.weight_pct ?? 0,
                  target_weight_pct: weights[h.symbol] ?? 0,
                  drift_pct: 0,
                  target_value: 0,
                  delta_dollars: 0,
                  delta_shares: 0,
                  action: "Hold",
                }))).map((r) => (
                  <tr key={r.symbol} className="hover:bg-slate-900/40">
                    <td className="py-1.5 pl-3 pr-2 font-bold text-cyan-300">{r.symbol}</td>
                    <td className="py-1.5 px-2 text-right text-slate-300">{r.current_weight_pct.toFixed(1)}%</td>
                    <td className="py-1.5 px-2 text-right">
                      <input
                        type="number"
                        min={0}
                        max={100}
                        step={0.5}
                        value={weights[r.symbol] ?? r.target_weight_pct}
                        onChange={(e) => {
                          const v = parseFloat(e.target.value);
                          setWeights((prev) => ({
                            ...prev,
                            [r.symbol]: Number.isFinite(v) ? v : 0,
                          }));
                        }}
                        className="w-16 text-right px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
                      />
                    </td>
                    <td className={`py-1.5 px-2 text-right font-semibold ${Math.abs(r.drift_pct) >= 3 ? "text-amber-300" : "text-slate-400"}`}>
                      {r.drift_pct >= 0 ? "+" : ""}{r.drift_pct.toFixed(1)}%
                    </td>
                    <td className="py-1.5 px-2 text-center">
                      <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                        r.action === "Buy"
                          ? "bg-emerald-500/15 text-emerald-300"
                          : r.action === "Trim"
                          ? "bg-rose-500/15 text-rose-300"
                          : "bg-slate-800 text-slate-400"
                      }`}>
                        {r.action}
                      </span>
                    </td>
                    <td className={`py-1.5 px-2 text-right font-semibold ${r.delta_dollars > 0 ? "text-emerald-300" : r.delta_dollars < 0 ? "text-rose-300" : "text-slate-500"}`}>
                      {r.delta_dollars >= 0 ? "+" : ""}{fmtMoney(r.delta_dollars)}
                    </td>
                    <td className="py-1.5 pl-2 pr-3 text-right text-slate-300">
                      {r.delta_shares >= 0 ? "+" : ""}{fmtNum(r.delta_shares, 2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-t border-slate-800 bg-slate-900/70">
          <button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold">
            Cancel
          </button>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy || weightSum > 100.05}
              onClick={() => void handleApply(false)}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-600 text-slate-100 font-semibold disabled:opacity-50"
            >
              Save Target Weights
            </button>
            <button
              type="button"
              disabled={busy || weightSum > 100.05}
              onClick={() => void handleApply(true)}
              className="px-3.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
            >
              Save &amp; Stage Buys to Pre-Buy
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
