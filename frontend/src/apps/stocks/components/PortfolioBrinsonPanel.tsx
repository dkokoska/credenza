import React, { useCallback, useEffect, useState } from "react";
import { Layers, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { PortfolioBrinsonResponse } from "../types";
import { InfoTooltip } from "./InfoTooltip";

type PeriodKey = "3M" | "6M" | "1Y";

function fmtSigned(val: number): string {
  return `${val >= 0 ? "+" : ""}${val.toFixed(2)}%`;
}

function colorCls(val: number): string {
  if (val > 0.05) return "text-emerald-400";
  if (val < -0.05) return "text-rose-400";
  return "text-slate-400";
}

export const PortfolioBrinsonPanel: React.FC = () => {
  const [period, setPeriod] = useState<PeriodKey>("1Y");
  const [data, setData] = useState<PortfolioBrinsonResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (p: PeriodKey) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getPortfolioBrinson(p);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute Brinson attribution");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(period);
  }, [period, load]);

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
            <Layers className="w-4 h-4 text-cyan-400" />
            <InfoTooltip term="brinson_attribution" showIcon>
              Brinson Performance Attribution
            </InfoTooltip>
          </h3>
          <p className="text-[11px] text-slate-400">
            Splits active return vs. S&amp;P 500 Sector ETFs into Allocation (sector bets) vs. Selection (stock picking)
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[10.5px]">
            {(["3M", "6M", "1Y"] as PeriodKey[]).map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className={`px-2.5 py-1 rounded-md font-semibold transition ${
                  period === p
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => void load(period)}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{error}</div>
      )}

      {data && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 tabular-nums">
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">Equity Return</div>
              <div className={`text-base font-bold mt-0.5 ${colorCls(data.portfolio_return_pct)}`}>
                {fmtSigned(data.portfolio_return_pct)}
              </div>
              <div className="text-[10px] text-slate-400">vs {fmtSigned(data.benchmark_return_pct)} BM</div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="brinson_active_return" showIcon>
                  Active Return
                </InfoTooltip>
              </div>
              <div className={`text-base font-bold mt-0.5 ${colorCls(data.active_return_pct)}`}>
                {fmtSigned(data.active_return_pct)}
              </div>
              <div className="text-[10px] text-slate-400">Total edge</div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="brinson_allocation" showIcon>
                  Allocation
                </InfoTooltip>
              </div>
              <div className={`text-base font-bold mt-0.5 ${colorCls(data.total_allocation_pct)}`}>
                {fmtSigned(data.total_allocation_pct)}
              </div>
              <div className="text-[10px] text-slate-400">Sector weights</div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="brinson_selection" showIcon>
                  Selection
                </InfoTooltip>
              </div>
              <div className={`text-base font-bold mt-0.5 ${colorCls(data.total_selection_pct)}`}>
                {fmtSigned(data.total_selection_pct)}
              </div>
              <div className="text-[10px] text-slate-400">Stock picking</div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="brinson_interaction" showIcon>
                  Interaction
                </InfoTooltip>
              </div>
              <div className={`text-base font-bold mt-0.5 ${colorCls(data.total_interaction_pct)}`}>
                {fmtSigned(data.total_interaction_pct)}
              </div>
              <div className="text-[10px] text-slate-400">Combined effect</div>
            </div>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/40">
            <table className="w-full text-left border-collapse text-[11px] tabular-nums min-w-[660px]">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-500 bg-slate-900/60">
                  <th className="py-2 pl-3 pr-2">Sector / ETF</th>
                  <th className="py-2 px-2 text-right">Port Wt</th>
                  <th className="py-2 px-2 text-right">S&amp;P Wt</th>
                  <th className="py-2 px-2 text-right">Port Ret</th>
                  <th className="py-2 px-2 text-right">ETF Ret</th>
                  <th className="py-2 px-2 text-right">Alloc</th>
                  <th className="py-2 px-2 text-right">Select</th>
                  <th className="py-2 px-2 text-right">Interact</th>
                  <th className="py-2 pl-2 pr-3 text-right">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/50">
                {data.sectors.map((s) => (
                  <tr key={s.sector} className="hover:bg-slate-900/50">
                    <td className="py-2 pl-3 pr-2 font-medium text-slate-200">
                      {s.sector} <span className="text-slate-500 font-normal">({s.etf})</span>
                    </td>
                    <td className="py-2 px-2 text-right text-slate-200">{s.portfolio_weight_pct.toFixed(1)}%</td>
                    <td className="py-2 px-2 text-right text-slate-400">{s.benchmark_weight_pct.toFixed(1)}%</td>
                    <td className={`py-2 px-2 text-right ${colorCls(s.portfolio_return_pct)}`}>{fmtSigned(s.portfolio_return_pct)}</td>
                    <td className={`py-2 px-2 text-right ${colorCls(s.benchmark_return_pct)}`}>{fmtSigned(s.benchmark_return_pct)}</td>
                    <td className={`py-2 px-2 text-right ${colorCls(s.allocation_pct)}`}>{fmtSigned(s.allocation_pct)}</td>
                    <td className={`py-2 px-2 text-right ${colorCls(s.selection_pct)}`}>{fmtSigned(s.selection_pct)}</td>
                    <td className={`py-2 px-2 text-right ${colorCls(s.interaction_pct)}`}>{fmtSigned(s.interaction_pct)}</td>
                    <td className={`py-2 pl-2 pr-3 text-right font-bold ${colorCls(s.total_effect_pct)}`}>{fmtSigned(s.total_effect_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};
