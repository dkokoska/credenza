import React, { useEffect, useMemo, useState } from "react";
import { BarChart3 } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { FinancialPeriodPoint } from "../types";
import { fmtCompact } from "../utils/format";

interface Props {
  annual: FinancialPeriodPoint[];
  quarterly: FinancialPeriodPoint[];
  loading?: boolean;
}

function fmtSignedCurrencyCompact(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  if (val < 0) return `-${fmtCompact(Math.abs(val), true)}`;
  return fmtCompact(val, true);
}

export const FinancialsTrendCard: React.FC<Props> = ({
  annual,
  quarterly,
  loading = false,
}) => {
  const [mode, setMode] = useState<"annual" | "quarterly">(
    annual.length > 0 ? "annual" : "quarterly"
  );

  useEffect(() => {
    if (mode === "annual" && annual.length === 0 && quarterly.length > 0) {
      setMode("quarterly");
    } else if (mode === "quarterly" && quarterly.length === 0 && annual.length > 0) {
      setMode("annual");
    }
  }, [annual, quarterly, mode]);

  const activeData = mode === "annual" ? annual : quarterly;
  const latest = activeData.length > 0 ? activeData[activeData.length - 1] : null;
  const prev = activeData.length > 1 ? activeData[activeData.length - 2] : null;

  const yoySummary = useMemo(() => {
    if (mode !== "annual" || !latest || !prev) return null;
    const pctDelta = (cur?: number | null, old?: number | null): number | null => {
      if (cur == null || old == null || old === 0) return null;
      return ((cur - old) / Math.abs(old)) * 100;
    };
    return {
      revPct: pctDelta(latest.revenue, prev.revenue),
      niPct: pctDelta(latest.net_income, prev.net_income),
      fcfPct: pctDelta(latest.free_cashflow, prev.free_cashflow),
    };
  }, [mode, latest, prev]);

  const renderDeltaBadge = (pct?: number | null) => {
    if (pct === null || pct === undefined || Number.isNaN(pct)) return null;
    const up = pct >= 0;
    return (
      <span
        className={`ml-1.5 text-[10px] font-semibold tabular-nums ${
          up ? "text-emerald-400" : "text-rose-400"
        }`}
      >
        ({up ? "+" : ""}
        {pct.toFixed(1)}% YoY)
      </span>
    );
  };

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-sky-400 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Revenue, Net Income &amp; Free Cash Flow Trend
            </h3>
            <p className="text-[11px] text-slate-400">
              Historical 4-period top-line scale and cash generation
            </p>
          </div>
        </div>

        <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-xs">
          {(["annual", "quarterly"] as const).map((tab) => {
            const disabled = tab === "annual" ? annual.length === 0 : quarterly.length === 0;
            const active = mode === tab;
            return (
              <button
                key={tab}
                type="button"
                disabled={disabled && !loading}
                onClick={() => setMode(tab)}
                className={`px-3 py-1 rounded-md capitalize font-semibold transition ${
                  active
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "text-slate-400 hover:text-slate-200 disabled:opacity-40"
                }`}
              >
                {tab}
              </button>
            );
          })}
        </div>
      </div>

      {loading && annual.length === 0 && quarterly.length === 0 ? (
        <div className="py-10 text-center text-xs text-slate-400">
          Loading historical income statement &amp; cash flow data...
        </div>
      ) : activeData.length === 0 ? (
        <div className="py-10 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
          No historical income statement or cash flow data returned by Yahoo Finance for this symbol.
        </div>
      ) : (
        <>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={activeData} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="period" stroke="#64748b" fontSize={11} />
                <YAxis
                  stroke="#64748b"
                  fontSize={11}
                  tickFormatter={(v: number) => fmtSignedCurrencyCompact(v)}
                />
                <Tooltip
                  formatter={(value) => fmtSignedCurrencyCompact(Number(value))}
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    border: "1px solid #334155",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Bar dataKey="revenue" name="Revenue" fill="#38bdf8" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="net_income" name="Net Income" fill="#10b981" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="free_cashflow" name="Free Cash Flow" fill="#a855f7" radius={[3, 3, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>

          {latest && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">
                  Latest Revenue ({latest.period})
                </div>
                <div className="text-sm font-bold tabular-nums text-sky-400 mt-0.5">
                  {fmtSignedCurrencyCompact(latest.revenue)}
                  {renderDeltaBadge(yoySummary?.revPct)}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">
                  Latest Net Income ({latest.period})
                </div>
                <div className="text-sm font-bold tabular-nums text-emerald-400 mt-0.5">
                  {fmtSignedCurrencyCompact(latest.net_income)}
                  {renderDeltaBadge(yoySummary?.niPct)}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">
                  Latest Free Cash Flow ({latest.period})
                </div>
                <div className="text-sm font-bold tabular-nums text-purple-400 mt-0.5">
                  {fmtSignedCurrencyCompact(latest.free_cashflow)}
                  {renderDeltaBadge(yoySummary?.fcfPct)}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
