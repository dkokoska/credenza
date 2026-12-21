import React, { useCallback, useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldAlert, Target, TrendingUp } from "lucide-react";
import { api } from "../api";
import type { SignalBacktestResponse, SignalBacktestRow } from "../types";
import { fmtPrice } from "../utils/format";

interface Props {
  onSelectStock: (symbol: string) => void;
}

type HorizonKey = "5d" | "14d" | "30d";

const SOURCE_OPTIONS = [
  { id: "all", label: "All Sources" },
  { id: "stock_memo", label: "Stock Memo" },
  { id: "morning_brief", label: "Morning Brief" },
  { id: "ai_ranker", label: "AI Ranker" },
  { id: "quant_history", label: "Quant History" },
];

const SOURCE_LABELS: Record<string, string> = {
  stock_memo: "Stock Memo",
  morning_brief: "Morning Brief",
  ai_ranker: "AI Ranker",
  quant_history: "Quant History",
};

const LENS_LABELS: Record<string, string> = {
  balanced: "Balanced",
  core_compounder: "Core",
  tactical_swing: "Swing",
  event_catalyst: "Catalyst",
};

function fmtSignedPct(val?: number | null): string {
  if (val == null || Number.isNaN(val)) return "—";
  return `${val >= 0 ? "+" : ""}${val.toFixed(2)}%`;
}

function pctColor(val?: number | null): string {
  if (val == null || Number.isNaN(val)) return "text-slate-500";
  return val >= 0 ? "text-emerald-400" : "text-rose-400";
}

function outcomeBadge(outcome: SignalBacktestRow["path_outcome"]): { label: string; cls: string } {
  switch (outcome) {
    case "target_hit":
      return { label: "Target Hit", cls: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300" };
    case "stop_hit":
      return { label: "Stop Hit", cls: "bg-rose-500/15 border-rose-500/40 text-rose-300" };
    case "expired":
      return { label: "30D Close", cls: "bg-slate-800 border-slate-700 text-slate-300" };
    default:
      return { label: "Open", cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300" };
  }
}

export const SignalBacktestPanel: React.FC<Props> = ({ onSelectStock }) => {
  const [data, setData] = useState<SignalBacktestResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [horizon, setHorizon] = useState<HorizonKey>("14d");

  const loadData = useCallback(
    async (forceRefresh = false) => {
      setLoading(true);
      setError(null);
      try {
        const res = forceRefresh
          ? await api.runSignalBacktest(sourceFilter)
          : await api.getSignalBacktest(sourceFilter, false);
        setData(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load signal backtest");
      } finally {
        setLoading(false);
      }
    },
    [sourceFilter]
  );

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  const activeWinRate =
    horizon === "5d"
      ? data?.win_rate_5d_pct
      : horizon === "30d"
      ? data?.win_rate_30d_pct
      : data?.win_rate_14d_pct;

  return (
    <div className="space-y-4 text-xs">
      {/* Header Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
            <Activity className="w-4 h-4 text-cyan-400" />
            AI &amp; Quant Signal Backtester
          </h2>
          <p className="text-[11px] text-slate-400">
            Grades Stock Memos, Morning Brief calls, AI Ranker picks &amp; Quant tiers vs. SPY with realistic gap-down stop fills
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[10.5px]">
            {(["5d", "14d", "30d"] as HorizonKey[]).map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHorizon(h)}
                className={`px-2 py-1 rounded-md font-semibold uppercase transition ${
                  horizon === h
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {h}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadData(true)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold disabled:opacity-50 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Run Backtest / Backfill
          </button>
        </div>
      </div>

      {/* Source Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5">
        {SOURCE_OPTIONS.map((opt) => (
          <button
            key={opt.id}
            type="button"
            onClick={() => setSourceFilter(opt.id)}
            className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition ${
              sourceFilter === opt.id
                ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            {opt.label}
          </button>
        ))}
        {data && (
          <span className="ml-auto text-[10.5px] text-slate-500 tabular-nums">
            {data.total_signals} logged · {data.directional_signals} directional · {data.evaluated_14d} matured 14D
          </span>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Slim KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 tabular-nums">
        <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-3">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">
            {horizon.toUpperCase()} Win Rate
          </div>
          <div className="text-lg font-bold text-slate-100 mt-0.5">
            {activeWinRate != null ? `${activeWinRate.toFixed(1)}%` : "—"}
          </div>
          <div className="text-[10px] text-slate-400">
            5D {data?.win_rate_5d_pct != null ? `${data.win_rate_5d_pct.toFixed(0)}%` : "—"} · 30D{" "}
            {data?.win_rate_30d_pct != null ? `${data.win_rate_30d_pct.toFixed(0)}%` : "—"}
          </div>
        </div>

        <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-3">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Avg 14D Return / Alpha</div>
          <div className={`text-lg font-bold mt-0.5 ${pctColor(data?.avg_return_14d_pct)}`}>
            {fmtSignedPct(data?.avg_return_14d_pct)}
          </div>
          <div className={`text-[10px] ${pctColor(data?.avg_alpha_14d_pct)}`}>
            vs SPY: {fmtSignedPct(data?.avg_alpha_14d_pct)}
          </div>
        </div>

        <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-3">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 flex items-center gap-1">
            <Target className="w-3 h-3 text-emerald-400" />
            Target vs Stop
          </div>
          <div className="text-lg font-bold text-slate-100 mt-0.5">
            {data?.target_hit_rate_pct != null ? `${data.target_hit_rate_pct.toFixed(0)}%` : "—"}
            <span className="text-slate-600 mx-1">/</span>
            <span className="text-rose-300">
              {data?.stop_hit_rate_pct != null ? `${data.stop_hit_rate_pct.toFixed(0)}%` : "—"}
            </span>
          </div>
          <div className="text-[10px] text-slate-400">
            {data?.resolved_paths ?? 0} paths hit target or stop
          </div>
        </div>

        <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-3">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 flex items-center gap-1">
            <TrendingUp className="w-3 h-3 text-amber-400" />
            Profit Factor &amp; Streaks
          </div>
          <div className="text-lg font-bold text-slate-100 mt-0.5">
            {data?.profit_factor != null ? `${data.profit_factor.toFixed(2)}x` : "—"}
          </div>
          <div className="text-[10px] text-slate-400">
            Max W {data?.max_win_streak ?? 0} · Max L {data?.max_loss_streak ?? 0}
          </div>
        </div>
      </div>

      {/* Attribution Breakdown */}
      {data && (data.by_source.length > 0 || data.by_verdict.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-3 space-y-2">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
              Attribution by Source
            </div>
            <div className="space-y-1.5">
              {data.by_source.map((a) => (
                <div
                  key={a.label}
                  className="flex items-center justify-between gap-2 text-[11px] py-1 border-b border-slate-800/60 last:border-0"
                >
                  <span className="font-semibold text-slate-200">
                    {SOURCE_LABELS[a.label] || a.label}
                    <span className="text-slate-500 font-normal ml-1.5">({a.count})</span>
                  </span>
                  <div className="flex items-center gap-3 tabular-nums">
                    <span className="text-slate-300">
                      Win {a.win_rate_14d_pct != null ? `${a.win_rate_14d_pct.toFixed(0)}%` : "—"}
                    </span>
                    <span className={`font-semibold ${pctColor(a.avg_alpha_14d_pct)}`}>
                      α {fmtSignedPct(a.avg_alpha_14d_pct)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-3 space-y-2">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
              Attribution by Verdict
            </div>
            <div className="space-y-1.5">
              {data.by_verdict.slice(0, 6).map((a) => (
                <div
                  key={a.label}
                  className="flex items-center justify-between gap-2 text-[11px] py-1 border-b border-slate-800/60 last:border-0"
                >
                  <span className="font-semibold text-slate-200">
                    {a.label}
                    <span className="text-slate-500 font-normal ml-1.5">({a.count})</span>
                  </span>
                  <div className="flex items-center gap-3 tabular-nums">
                    <span className="text-emerald-300 text-[10px]">{a.target_hits}T</span>
                    <span className="text-rose-300 text-[10px]">{a.stop_hits}S</span>
                    <span className={`font-semibold ${pctColor(a.avg_return_14d_pct)}`}>
                      {fmtSignedPct(a.avg_return_14d_pct)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Signal Ledger Table */}
      {loading && !data ? (
        <div className="py-10 text-center text-slate-400">Evaluating historical signals...</div>
      ) : data && data.signals.length > 0 ? (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/50">
          <table className="w-full text-left border-collapse text-[11px] tabular-nums min-w-[680px]">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-500 bg-slate-900/60">
                <th className="py-2 pl-3 pr-2">Date</th>
                <th className="py-2 px-2">Ticker</th>
                <th className="py-2 px-2">Source</th>
                <th className="py-2 px-2">Call</th>
                <th className="py-2 px-2 text-right">Entry</th>
                <th className="py-2 px-2 text-right">Stop / Target</th>
                <th className="py-2 px-2 text-right">{horizon.toUpperCase()} Ret</th>
                <th className="py-2 px-2 text-right">SPY α</th>
                <th className="py-2 pl-2 pr-3 text-right">Path</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {data.signals.slice(0, 80).map((row) => {
                const hRet =
                  horizon === "5d"
                    ? row.ret_5d_pct
                    : horizon === "30d"
                    ? row.ret_30d_pct
                    : row.ret_14d_pct;
                const hAlpha =
                  horizon === "5d"
                    ? row.alpha_5d_pct
                    : horizon === "30d"
                    ? row.alpha_30d_pct
                    : row.alpha_14d_pct;
                const badge = outcomeBadge(row.path_outcome);
                return (
                  <tr key={row.id} className="hover:bg-slate-900/50">
                    <td className="py-2 pl-3 pr-2 text-slate-400">{row.signal_date}</td>
                    <td className="py-2 px-2">
                      <button
                        type="button"
                        onClick={() => onSelectStock(row.symbol)}
                        className="font-bold text-cyan-300 hover:underline"
                      >
                        {row.symbol}
                      </button>
                    </td>
                    <td className="py-2 px-2">
                      <span className="text-slate-300">{SOURCE_LABELS[row.source] || row.source}</span>
                      {row.lens !== "balanced" && (
                        <span className="ml-1 px-1 py-0.5 rounded bg-slate-800 text-[9px] text-slate-400">
                          {LENS_LABELS[row.lens] || row.lens}
                        </span>
                      )}
                    </td>
                    <td className="py-2 px-2">
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                          row.direction === "long"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : row.direction === "short"
                            ? "bg-rose-500/15 text-rose-300"
                            : "bg-slate-800 text-slate-300"
                        }`}
                      >
                        {row.action}
                      </span>
                    </td>
                    <td className="py-2 px-2 text-right text-slate-200">
                      {row.entry_price != null ? fmtPrice(row.entry_price) : "—"}
                    </td>
                    <td className="py-2 px-2 text-right text-slate-400">
                      {row.stop_loss != null ? fmtPrice(row.stop_loss) : "—"}
                      <span className="text-slate-600 mx-1">/</span>
                      {row.target_price != null ? fmtPrice(row.target_price) : "—"}
                    </td>
                    <td className={`py-2 px-2 text-right font-semibold ${pctColor(hRet ?? row.latest_return_pct)}`}>
                      {fmtSignedPct(hRet)}
                      {hRet == null && row.latest_return_pct != null && (
                        <span className="block text-[9px] text-slate-500 font-normal">
                          Live {fmtSignedPct(row.latest_return_pct)}
                        </span>
                      )}
                    </td>
                    <td className={`py-2 px-2 text-right ${pctColor(hAlpha)}`}>
                      {fmtSignedPct(hAlpha)}
                    </td>
                    <td className="py-2 pl-2 pr-3 text-right">
                      <span className={`inline-block px-1.5 py-0.5 rounded border text-[10px] font-semibold ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="py-10 rounded-xl border border-dashed border-slate-800 text-center text-slate-400 space-y-2">
          <ShieldAlert className="w-5 h-5 text-slate-500 mx-auto" />
          <div>No signals logged yet. Click <strong>Run Backtest / Backfill</strong> to seed from cached Stock Memos, Morning Briefs, and Score History.</div>
        </div>
      )}
    </div>
  );
};
