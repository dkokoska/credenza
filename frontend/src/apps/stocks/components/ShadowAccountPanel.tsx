import React, { useCallback, useEffect, useState } from "react";
import { Ghost, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { ShadowAccountResponse } from "../types";
import { fmtPrice } from "../utils/format";

interface Props {
  refreshKey?: number;
  onSelectStock: (symbol: string) => void;
}

type TfKey = "all" | "ytd" | "1y" | "90d";

function fmtSignedUsd(val: number): string {
  const abs = Math.abs(val).toLocaleString(undefined, { maximumFractionDigits: 0 });
  return val >= 0 ? `+$${abs}` : `-$${abs}`;
}

function pnlCls(val: number): string {
  if (val > 0.01) return "text-emerald-400";
  if (val < -0.01) return "text-rose-400";
  return "text-slate-400";
}

function leakBadgeCls(cat: string): string {
  if (cat === "Cut Winner Early") return "bg-amber-500/15 border-amber-500/40 text-amber-200";
  if (cat === "Held Past Stop") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  if (cat === "Outperformed Rules") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

export const ShadowAccountPanel: React.FC<Props> = ({ refreshKey = 0, onSelectStock }) => {
  const [timeframe, setTimeframe] = useState<TfKey>("all");
  const [data, setData] = useState<ShadowAccountResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (tf: TfKey) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getShadowAccount(tf);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run Shadow Account replay");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(timeframe);
  }, [timeframe, refreshKey, load]);

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
            <Ghost className="w-4 h-4 text-purple-300" />
            Shadow Account — Actual Trades vs. Playbook Twin
          </h3>
          <p className="text-[11px] text-slate-400">
            Replays closed trades against mechanical Playbook rules (Stop / -8%, Target / +20%, 10% trailing stop after +15% gain)
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[10.5px]">
            {(["all", "ytd", "1y", "90d"] as TfKey[]).map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`px-2 py-1 rounded-md font-semibold uppercase transition ${
                  timeframe === tf
                    ? "bg-purple-500/20 text-purple-200 border border-purple-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => void load(timeframe)}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{error}</div>
      )}

      {data && data.trade_count > 0 ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 tabular-nums">
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">Actual vs. Twin P&amp;L</div>
              <div className={`text-base font-bold mt-0.5 ${pnlCls(data.actual_total_pnl)}`}>
                {fmtSignedUsd(data.actual_total_pnl)}
              </div>
              <div className={`text-[10px] ${pnlCls(data.twin_total_pnl)}`}>
                Twin: {fmtSignedUsd(data.twin_total_pnl)}
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">Behavioral Delta</div>
              <div className={`text-base font-bold mt-0.5 ${pnlCls(data.net_behavioral_delta)}`}>
                {fmtSignedUsd(data.net_behavioral_delta)}
              </div>
              <div className="text-[10px] text-slate-400">
                {data.net_behavioral_delta >= 0 ? "Beat your rules" : "Rules outperformed"}
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">Cut Winners Early</div>
              <div className="text-base font-bold text-amber-300 mt-0.5">
                ${Math.round(data.cut_winners_early_usd).toLocaleString()}
              </div>
              <div className="text-[10px] text-slate-400">Left on table</div>
            </div>
            <div className="rounded-lg bg-slate-950/75 border border-slate-800 p-3">
              <div className="text-[10px] uppercase text-slate-500">Held Past Stop</div>
              <div className="text-base font-bold text-rose-300 mt-0.5">
                ${Math.round(data.held_past_stop_usd).toLocaleString()}
              </div>
              <div className="text-[10px] text-slate-400">
                Win {data.actual_win_rate_pct ?? "—"}% vs {data.twin_win_rate_pct ?? "—"}% twin
              </div>
            </div>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/40">
            <table className="w-full text-left border-collapse text-[11px] tabular-nums min-w-[680px]">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-500 bg-slate-900/60">
                  <th className="py-2 pl-3 pr-2">Ticker</th>
                  <th className="py-2 px-2">Closed</th>
                  <th className="py-2 px-2 text-right">Entry → Exit</th>
                  <th className="py-2 px-2 text-right">Actual P&amp;L</th>
                  <th className="py-2 px-2 text-right">Twin Exit</th>
                  <th className="py-2 px-2 text-right">Twin P&amp;L</th>
                  <th className="py-2 px-2 text-right">Delta</th>
                  <th className="py-2 pl-2 pr-3 text-right">Diagnosis</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/50">
                {data.trades.map((t, i) => (
                  <tr key={`${t.symbol}-${i}`} className="hover:bg-slate-900/50">
                    <td className="py-2 pl-3 pr-2 font-bold">
                      <button type="button" onClick={() => onSelectStock(t.symbol)} className="text-cyan-300 hover:underline">
                        {t.symbol}
                      </button>
                    </td>
                    <td className="py-2 px-2 text-slate-400">{t.closed_at}</td>
                    <td className="py-2 px-2 text-right text-slate-300">
                      {fmtPrice(t.entry_price)} → {fmtPrice(t.actual_exit_price)}
                    </td>
                    <td className={`py-2 px-2 text-right font-semibold ${pnlCls(t.actual_pnl)}`}>
                      {fmtSignedUsd(t.actual_pnl)}
                    </td>
                    <td className="py-2 px-2 text-right text-slate-400">
                      {fmtPrice(t.twin_exit_price)} <span className="text-[9.5px] text-slate-500">({t.twin_exit_reason.replace("_", " ")})</span>
                    </td>
                    <td className={`py-2 px-2 text-right font-semibold ${pnlCls(t.twin_pnl)}`}>
                      {fmtSignedUsd(t.twin_pnl)}
                    </td>
                    <td className={`py-2 px-2 text-right font-semibold ${pnlCls(t.behavioral_delta)}`}>
                      {fmtSignedUsd(t.behavioral_delta)}
                    </td>
                    <td className="py-2 pl-2 pr-3 text-right">
                      <span className={`inline-block px-1.5 py-0.5 rounded border text-[10px] font-semibold ${leakBadgeCls(t.leak_category)}`}>
                        {t.leak_category}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="py-8 text-center text-slate-500">
          {loading ? "Replaying closed trades..." : "No closed trades with entry prices available to replay yet."}
        </div>
      )}
    </div>
  );
};
