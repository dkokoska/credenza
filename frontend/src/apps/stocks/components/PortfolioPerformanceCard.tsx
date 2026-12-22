import React, { useEffect, useState } from "react";
import { LineChart as LineChartIcon } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import { DarkSelect } from "./DarkSelect";
import type { PortfolioHistoryResponse } from "../types";

interface Props {
  refreshVersion?: number;
  portfolioVersion?: number;
}

const PERIODS = ["1M", "3M", "6M", "1Y", "ALL"] as const;

export const PortfolioPerformanceCard: React.FC<Props> = ({
  refreshVersion = 0,
  portfolioVersion = 0,
}) => {
  const [period, setPeriod] = useState<(typeof PERIODS)[number]>("3M");
  const [mode, setMode] = useState<"auto" | "snapshots" | "backfill">("auto");
  const [viewMetric, setViewMetric] = useState<"pct" | "value">("pct");
  const [data, setData] = useState<PortfolioHistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getPortfolioHistory(period, mode)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load history");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [period, mode, refreshVersion, portfolioVersion]);

  const points = data?.points ?? [];
  const retPct = data?.portfolio_return_pct;
  const spyPct = data?.spy_return_pct;
  const alphaPct = data?.alpha_vs_spy_pct;
  const mddPct = data?.max_drawdown_pct;

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <LineChartIcon className="w-4 h-4 text-cyan-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Historical Portfolio Performance
          </h2>
          {data && (
            <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-400">
              {data.mode === "snapshots"
                ? `${data.snapshot_count} daily snapshot${data.snapshot_count === 1 ? "" : "s"}`
                : `Backfilled holdings (${data.snapshot_count} snapshot${data.snapshot_count === 1 ? "" : "s"} recorded)`}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
            <button
              type="button"
              onClick={() => setViewMetric("pct")}
              className={`px-2 py-0.5 rounded-md font-medium ${
                viewMetric === "pct" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              vs. SPY (%)
            </button>
            <button
              type="button"
              onClick={() => setViewMetric("value")}
              className={`px-2 py-0.5 rounded-md font-medium ${
                viewMetric === "value" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Value ($)
            </button>
          </div>

          <DarkSelect
            value={mode}
            onChange={(val) => setMode(val as "auto" | "snapshots" | "backfill")}
            ariaLabel="History mode"
            align="right"
            buttonClassName="px-2 py-1 text-[11px] text-slate-300 border-slate-800"
            options={[
              { value: "auto", label: "Auto History" },
              { value: "backfill", label: "Backfill Holdings" },
              { value: "snapshots", label: "Daily Snapshots" },
            ]}
          />

          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
            {PERIODS.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className={`px-2 py-0.5 rounded-md font-semibold ${
                  period === p ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Summary Stat Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
        <div className="bg-slate-900/65 border border-slate-800 rounded-lg px-3 py-2">
          <div className="text-[10px] text-slate-400">Portfolio ({period})</div>
          <div
            className={`text-sm font-bold tabular-nums mt-0.5 ${
              (retPct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {retPct != null ? `${retPct >= 0 ? "+" : ""}${retPct.toFixed(2)}%` : "—"}
          </div>
        </div>

        <div className="bg-slate-900/65 border border-slate-800 rounded-lg px-3 py-2">
          <div className="text-[10px] text-slate-400">S&amp;P 500 (SPY)</div>
          <div
            className={`text-sm font-bold tabular-nums mt-0.5 ${
              (spyPct ?? 0) >= 0 ? "text-slate-200" : "text-rose-300"
            }`}
          >
            {spyPct != null ? `${spyPct >= 0 ? "+" : ""}${spyPct.toFixed(2)}%` : "—"}
          </div>
        </div>

        <div className="bg-slate-900/65 border border-slate-800 rounded-lg px-3 py-2">
          <div className="text-[10px] text-slate-400">Alpha vs. SPY</div>
          <div
            className={`text-sm font-bold tabular-nums mt-0.5 ${
              (alphaPct ?? 0) >= 0 ? "text-cyan-300" : "text-amber-300"
            }`}
          >
            {alphaPct != null ? `${alphaPct >= 0 ? "+" : ""}${alphaPct.toFixed(2)}%` : "—"}
          </div>
        </div>

        <div className="bg-slate-900/65 border border-slate-800 rounded-lg px-3 py-2">
          <div className="text-[10px] text-slate-400">Max Drawdown</div>
          <div className="text-sm font-bold tabular-nums text-rose-300 mt-0.5">
            {mddPct != null ? `${mddPct.toFixed(2)}%` : "—"}
          </div>
        </div>
      </div>

      {error && (
        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      <div className="h-56 w-full">
        {loading && points.length === 0 ? (
          <div className="h-full flex items-center justify-center text-xs text-slate-500">
            Computing historical portfolio curve...
          </div>
        ) : points.length < 2 ? (
          <div className="h-full flex items-center justify-center text-xs text-slate-500">
            Not enough historical points yet for {period} ({mode} mode).
          </div>
        ) : viewMetric === "pct" ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fontSize: 10, fill: "#64748b" }}
                minTickGap={28}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                tickFormatter={(v) => `${Number(v).toFixed(0)}%`}
                tick={{ fontSize: 10, fill: "#64748b" }}
                width={44}
                axisLine={false}
                tickLine={false}
              />
              <ReferenceLine y={0} stroke="#334155" />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0b1120",
                  borderColor: "#334155",
                  borderRadius: "0.75rem",
                  fontSize: "11px",
                }}
                formatter={(val: unknown, name: unknown) => [
                  `${Number(val) >= 0 ? "+" : ""}${Number(val).toFixed(2)}%`,
                  String(name),
                ]}
              />
              <Line
                type="monotone"
                dataKey="portfolio_return_pct"
                name="Portfolio"
                stroke="#22d3ee"
                strokeWidth={2}
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="spy_return_pct"
                name="SPY Benchmark"
                stroke="#94a3b8"
                strokeDasharray="4 4"
                strokeWidth={1.6}
                dot={false}
                connectNulls
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={points} margin={{ top: 6, right: 12, left: 8, bottom: 0 }}>
              <defs>
                <linearGradient id="portValGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#22d3ee" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fontSize: 10, fill: "#64748b" }}
                minTickGap={28}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                domain={["auto", "auto"]}
                tickFormatter={(v) => `$${(Number(v) / 1000).toFixed(0)}k`}
                tick={{ fontSize: 10, fill: "#64748b" }}
                width={52}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0b1120",
                  borderColor: "#334155",
                  borderRadius: "0.75rem",
                  fontSize: "11px",
                }}
                formatter={(val: unknown) => [
                  `$${Number(val).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
                  "Total Portfolio",
                ]}
              />
              <Area
                type="monotone"
                dataKey="total_value"
                stroke="#22d3ee"
                strokeWidth={2}
                fill="url(#portValGrad)"
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
};
