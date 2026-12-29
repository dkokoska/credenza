import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, RefreshCw, ShieldAlert } from "lucide-react";
import { api } from "../api";
import type { PortfolioRiskXRayResponse } from "../types";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  onSelectStock: (symbol: string) => void;
}

type PeriodKey = "3M" | "6M" | "1Y";

export const PortfolioRiskXRayPanel: React.FC<Props> = ({ onSelectStock }) => {
  const [period, setPeriod] = useState<PeriodKey>("1Y");
  const [data, setData] = useState<PortfolioRiskXRayResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (p: PeriodKey) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getPortfolioRiskXRay(p);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute Risk X-Ray");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(period);
  }, [period, load]);

  const maxBar = Math.max(
    1,
    ...(data?.assets ?? []).map((a) => Math.max(Math.abs(a.risk_share_pct), Math.abs(a.weight_pct)))
  );

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
            <ShieldAlert className="w-4 h-4 text-cyan-400" />
            Portfolio Risk X-Ray
          </h3>
          <p className="text-[11px] text-slate-400">
            Exact signed volatility contribution per holding (dollar weight vs. true risk share summing to 100%)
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
            title="Refresh Risk X-Ray"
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
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 tabular-nums">
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="annualized_vol" showIcon>
                  Annualized Vol
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold text-slate-100 mt-0.5">
                {data.annualized_vol_pct != null ? `${data.annualized_vol_pct.toFixed(1)}%` : "—"}
              </div>
              <div className="text-[10px] text-slate-400">{data.sample_days} trading days</div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="var_cvar_95" showIcon>
                  95% Daily VaR / CVaR
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold text-rose-300 mt-0.5">
                {data.var_95_daily_pct != null ? `${data.var_95_daily_pct.toFixed(2)}%` : "—"}
              </div>
              <div className="text-[10px] text-slate-400">
                CVaR tail: {data.cvar_95_daily_pct != null ? `${data.cvar_95_daily_pct.toFixed(2)}%` : "—"}
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="max_drawdown" showIcon>
                  Max Drawdown
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold text-amber-300 mt-0.5">
                {data.max_drawdown_pct != null ? `${data.max_drawdown_pct.toFixed(2)}%` : "—"}
              </div>
              <div className="text-[10px] text-slate-400">
                {data.drawdown_episodes.length} episode{data.drawdown_episodes.length === 1 ? "" : "s"}
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">
                <InfoTooltip term="sharpe_ratio" showIcon>
                  Sharpe (4% RF)
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold text-emerald-300 mt-0.5">
                {data.sharpe_ratio != null ? data.sharpe_ratio.toFixed(2) : "—"}
              </div>
              <div className="text-[10px] text-slate-400">{data.period} realized window</div>
            </div>
          </div>

          {data.risk_warnings.length > 0 && (
            <div className="rounded-lg bg-amber-500/10 border border-amber-500/35 px-3 py-2 space-y-1 text-[11px] text-amber-100">
              {data.risk_warnings.map((w, i) => (
                <div key={i} className="flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {data.assets.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-[10.5px] text-slate-400 font-semibold uppercase tracking-wider">
                <span>Signed Risk Share vs. Dollar Weight</span>
                <span className="flex items-center gap-3 normal-case font-normal">
                  <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-slate-500" /> $ Weight</span>
                  <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-rose-400" /> Risk Share</span>
                  <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-emerald-400" /> Hedge</span>
                </span>
              </div>
              <div className="space-y-2.5">
                {data.assets.map((a) => (
                  <div key={a.symbol} className="space-y-1 tabular-nums">
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-2 min-w-0">
                        <button
                          type="button"
                          onClick={() => onSelectStock(a.symbol)}
                          className="font-bold text-cyan-300 hover:underline shrink-0"
                        >
                          {a.symbol}
                        </button>
                        <span className="text-slate-400 truncate">{a.name}</span>
                        {a.is_hedge && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[9px] font-bold">
                            HEDGE
                          </span>
                        )}
                      </div>
                      <div className="shrink-0 text-right">
                        <span className="text-slate-400 mr-2">{a.weight_pct.toFixed(1)}% $</span>
                        <span className={`font-bold ${a.is_hedge ? "text-emerald-300" : a.risk_share_pct >= 25 ? "text-rose-300" : "text-slate-100"}`}>
                          {a.risk_share_pct >= 0 ? "" : ""}{a.risk_share_pct.toFixed(1)}% risk
                        </span>
                      </div>
                    </div>
                    <div className="space-y-0.5">
                      <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
                        <div className="h-full rounded-full bg-slate-500/80" style={{ width: `${Math.min(100, (a.weight_pct / maxBar) * 100)}%` }} />
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${a.is_hedge ? "bg-emerald-400" : a.risk_share_pct >= 25 ? "bg-rose-400" : "bg-cyan-400"}`}
                          style={{ width: `${Math.min(100, (Math.abs(a.risk_share_pct) / maxBar) * 100)}%` }}
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {data.drawdown_episodes.length > 0 && (
            <div className="pt-2 border-t border-slate-800/80 space-y-2">
              <div className="text-[10.5px] uppercase font-bold tracking-wider text-slate-400">
                Top Drawdown Episodes
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[11px] tabular-nums">
                  <thead>
                    <tr className="text-[10px] uppercase text-slate-500 border-b border-slate-800">
                      <th className="py-1.5 pr-2">Peak</th>
                      <th className="py-1.5 px-2">Trough</th>
                      <th className="py-1.5 px-2">Recovery</th>
                      <th className="py-1.5 px-2 text-right">Depth</th>
                      <th className="py-1.5 pl-2 text-right">Duration</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/50">
                    {data.drawdown_episodes.map((e, i) => (
                      <tr key={i}>
                        <td className="py-1.5 pr-2 text-slate-300">{e.peak_date}</td>
                        <td className="py-1.5 px-2 text-slate-300">{e.trough_date}</td>
                        <td className="py-1.5 px-2 text-slate-400">{e.recovery_date || "Active"}</td>
                        <td className="py-1.5 px-2 text-right font-semibold text-rose-300">
                          {e.drawdown_pct.toFixed(2)}%
                        </td>
                        <td className="py-1.5 pl-2 text-right text-slate-400">{e.duration_days}d</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
