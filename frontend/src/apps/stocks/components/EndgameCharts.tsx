import React, { useMemo } from "react";
import { Activity, Coins, Layers, TrendingUp } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { EndgameProjectionResponse } from "../types";

interface Props {
  projection: EndgameProjectionResponse;
  dollarMode: "real" | "nominal";
  primaryRetireAge: number;
  spouseRetireAge: number;
  primaryAge: number;
  spouseAge: number;
}

function fmtAxisUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(0)}k`;
  return `${sign}$${abs.toFixed(0)}`;
}

function fmtUsd(val: number): string {
  const abs = Math.abs(val);
  const str = abs.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return val < 0 ? `-$${str}` : `$${str}`;
}

interface FanRow {
  year: number;
  primaryAge: number;
  spouseAge: number;
  phase: string;
  p10: number;
  p25: number;
  p50: number;
  p75: number;
  p90: number;
  outerBase: number;
  outerSpan: number;
  innerBase: number;
  innerSpan: number;
  detTotal: number;
}

interface CashFlowRow {
  year: number;
  primaryAge: number;
  phase: string;
  ssIncome: number;
  pensions: number;
  dividends: number;
  otherIncome: number;
  withdrawal: number;
  totalNeed: number;
  spending: number;
  healthcare: number;
  taxes: number;
}

interface BucketRow {
  year: number;
  primaryAge: number;
  taxable: number;
  traditional: number;
  roth: number;
  hsa: number;
  cash: number;
  total: number;
}

interface DivCovRow {
  year: number;
  primaryAge: number;
  dividends: number;
  targetNeed: number;
  coveragePct: number;
}

const FanTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: FanRow }>;
  dollarMode: "real" | "nominal";
}> = ({ active, payload, dollarMode }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-1">
      <div className="font-bold text-slate-100">
        {row.year} · Ages {row.primaryAge} / {row.spouseAge}{" "}
        <span className="text-[10px] text-cyan-300 ml-1">({row.phase})</span>
      </div>
      <div className="text-[10px] text-slate-500">
        {dollarMode === "real" ? "Today's $ (Inflation-Adjusted)" : "Future Nominal $"}
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 tabular-nums text-[11px]">
        <span className="text-emerald-300">90th Pct:</span>
        <span className="text-right font-semibold text-emerald-300">{fmtUsd(row.p90)}</span>
        <span className="text-cyan-300">75th Pct:</span>
        <span className="text-right text-cyan-300">{fmtUsd(row.p75)}</span>
        <span className="text-white font-semibold">Median (50th):</span>
        <span className="text-right font-bold text-white">{fmtUsd(row.p50)}</span>
        <span className="text-slate-400">Baseline Det.:</span>
        <span className="text-right text-slate-300">{fmtUsd(row.detTotal)}</span>
        <span className="text-amber-300">25th Pct:</span>
        <span className="text-right text-amber-300">{fmtUsd(row.p25)}</span>
        <span className="text-rose-300">10th Pct:</span>
        <span className="text-right font-semibold text-rose-300">{fmtUsd(row.p10)}</span>
      </div>
    </div>
  );
};

const CashFlowTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: CashFlowRow }>;
}> = ({ active, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-1">
      <div className="font-bold text-slate-100">
        {row.year} · Age {row.primaryAge} <span className="text-[10px] text-cyan-300">({row.phase})</span>
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 tabular-nums text-[11px]">
        <span className="text-indigo-300">Social Security:</span>
        <span className="text-right text-indigo-300">{fmtUsd(row.ssIncome)}</span>
        {row.pensions > 0 && (
          <>
            <span className="text-purple-300">Pensions:</span>
            <span className="text-right text-purple-300">{fmtUsd(row.pensions)}</span>
          </>
        )}
        <span className="text-emerald-300">Dividends:</span>
        <span className="text-right text-emerald-300">{fmtUsd(row.dividends)}</span>
        {row.otherIncome > 0 && (
          <>
            <span className="text-teal-300">Other Income:</span>
            <span className="text-right text-teal-300">{fmtUsd(row.otherIncome)}</span>
          </>
        )}
        <span className="text-cyan-300">Portfolio Draw:</span>
        <span className="text-right text-cyan-300">{fmtUsd(row.withdrawal)}</span>
        <span className="border-t border-slate-800 pt-1 text-amber-300 font-semibold">Total Outflow:</span>
        <span className="border-t border-slate-800 pt-1 text-right text-amber-300 font-bold">
          {fmtUsd(row.totalNeed)}
        </span>
        <span className="text-slate-400">Living + HC + Tax:</span>
        <span className="text-right text-slate-300">
          {fmtUsd(row.spending)} / {fmtUsd(row.healthcare)} / {fmtUsd(row.taxes)}
        </span>
      </div>
    </div>
  );
};

const BucketTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: BucketRow }>;
}> = ({ active, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-0.5">
      <div className="font-bold text-slate-100">
        {row.year} · Age {row.primaryAge}
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 tabular-nums text-[11px]">
        <span className="text-cyan-300">Taxable:</span>
        <span className="text-right text-cyan-300">{fmtUsd(row.taxable)}</span>
        <span className="text-indigo-300">Traditional:</span>
        <span className="text-right text-indigo-300">{fmtUsd(row.traditional)}</span>
        <span className="text-emerald-300">Roth:</span>
        <span className="text-right text-emerald-300">{fmtUsd(row.roth)}</span>
        <span className="text-violet-300">HSA:</span>
        <span className="text-right text-violet-300">{fmtUsd(row.hsa)}</span>
        <span className="text-slate-300">Cash:</span>
        <span className="text-right text-slate-300">{fmtUsd(row.cash)}</span>
        <span className="border-t border-slate-800 pt-0.5 font-bold text-white">Total:</span>
        <span className="border-t border-slate-800 pt-0.5 text-right font-bold text-white">
          {fmtUsd(row.total)}
        </span>
      </div>
    </div>
  );
};

const DivTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: DivCovRow }>;
}> = ({ active, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-0.5">
      <div className="font-bold text-slate-100">
        {row.year} · Age {row.primaryAge}
      </div>
      <div className="text-emerald-300 tabular-nums">Dividends: {fmtUsd(row.dividends)}/yr</div>
      {row.targetNeed > 0 && (
        <>
          <div className="text-amber-300 tabular-nums">Target Spend + HC: {fmtUsd(row.targetNeed)}/yr</div>
          <div className="text-cyan-300 font-semibold tabular-nums">
            Dividend Coverage: {row.coveragePct.toFixed(1)}%
          </div>
        </>
      )}
    </div>
  );
};

export const EndgameCharts: React.FC<Props> = ({
  projection,
  dollarMode,
  primaryRetireAge,
  primaryAge,
}) => {
  const isReal = dollarMode === "real";

  const fanRows: FanRow[] = useMemo(() => {
    const detByYear = new Map(projection.yearly.map((r) => [r.year, r]));
    return projection.monte_carlo.bands.map((b) => {
      const det = detByYear.get(b.year);
      const p10 = isReal ? b.p10_real : b.p10_nominal;
      const p25 = isReal ? b.p25_real : b.p25_nominal;
      const p50 = isReal ? b.p50_real : b.p50_nominal;
      const p75 = isReal ? b.p75_real : b.p75_nominal;
      const p90 = isReal ? b.p90_real : b.p90_nominal;
      const detTotal = det ? (isReal ? det.total_end_real : det.total_end_nominal) : p50;
      return {
        year: b.year,
        primaryAge: b.primary_age,
        spouseAge: det?.spouse_age ?? b.primary_age,
        phase: det?.phase ?? "—",
        p10,
        p25,
        p50,
        p75,
        p90,
        outerBase: p10,
        outerSpan: Math.max(0, p90 - p10),
        innerBase: p25,
        innerSpan: Math.max(0, p75 - p25),
        detTotal,
      };
    });
  }, [projection, isReal]);

  const cashFlowRows: CashFlowRow[] = useMemo(() => {
    return projection.yearly
      .filter((r) => r.primary_age >= Math.max(primaryAge, primaryRetireAge - 2))
      .map((r) => {
        const ssIncome = isReal ? r.ss_income_real : r.ss_income_nominal;
        const pensions = isReal ? r.pension_income_real : r.pension_income_nominal;
        const dividends = isReal ? r.dividend_income_real : r.dividend_income_nominal;
        const otherIncome = isReal ? r.other_income_real : r.other_income_nominal;
        const withdrawal = isReal ? r.portfolio_withdrawal_real : r.portfolio_withdrawal_nominal;
        const spending = isReal ? r.spending_real : r.spending_nominal;
        const healthcare = isReal ? r.healthcare_real : r.healthcare_nominal;
        const taxes = isReal ? r.taxes_real : r.taxes_nominal;
        return {
          year: r.year,
          primaryAge: r.primary_age,
          phase: r.phase,
          ssIncome,
          pensions,
          dividends,
          otherIncome,
          withdrawal,
          spending,
          healthcare,
          taxes,
          totalNeed: Math.max(0, spending + healthcare + taxes),
        };
      });
  }, [projection.yearly, isReal, primaryAge, primaryRetireAge]);

  const bucketRows: BucketRow[] = useMemo(() => {
    return projection.yearly.map((r) => ({
      year: r.year,
      primaryAge: r.primary_age,
      taxable: isReal ? r.taxable_end_real : r.taxable_end_nominal,
      traditional: isReal ? r.traditional_end_real : r.traditional_end_nominal,
      roth: isReal ? r.roth_end_real : r.roth_end_nominal,
      hsa: isReal ? r.hsa_end_real : r.hsa_end_nominal,
      cash: isReal ? r.cash_end_real : r.cash_end_nominal,
      total: isReal ? r.total_end_real : r.total_end_nominal,
    }));
  }, [projection.yearly, isReal]);

  const divRows: DivCovRow[] = useMemo(() => {
    return projection.yearly.map((r) => {
      const dividends = isReal ? r.dividend_income_real : r.dividend_income_nominal;
      const targetNeed = isReal ? r.spending_real + r.healthcare_real : r.spending_nominal + r.healthcare_nominal;
      return {
        year: r.year,
        primaryAge: r.primary_age,
        dividends,
        targetNeed,
        coveragePct: targetNeed > 0 ? Math.min(200, (dividends / targetNeed) * 100) : 0,
      };
    });
  }, [projection.yearly, isReal]);

  const retireAgeInBands = fanRows.some((r) => r.primaryAge === primaryRetireAge);

  return (
    <div className="space-y-4">
      {/* Row 1: Monte Carlo Fan Chart (Full Width) */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-cyan-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Monte Carlo Wealth Fan ({projection.monte_carlo.trials.toLocaleString()} Trials · P10 / P25 / P50 / P75 / P90)
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-2 rounded-xs bg-cyan-500/20 border border-cyan-500/40 inline-block" /> 10th–90th
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-2 rounded-xs bg-cyan-500/40 inline-block" /> 25th–75th
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 bg-cyan-300 inline-block" /> Median
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 border-t border-dashed border-amber-300 inline-block" /> Baseline
            </span>
          </div>
        </div>

        <div className="h-[280px]">
          <ResponsiveContainer width="100%" height={280}>
            <ComposedChart data={fanRows} margin={{ top: 10, right: 14, left: 6, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
              <XAxis
                dataKey="primaryAge"
                tick={{ fill: "#94a3b8", fontSize: 11 }}
                axisLine={{ stroke: "#334155" }}
                tickLine={false}
                tickFormatter={(v: number) => `Age ${v}`}
              />
              <YAxis
                tick={{ fill: "#94a3b8", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
                width={62}
                tickFormatter={fmtAxisUsd}
              />
              {retireAgeInBands && (
                <ReferenceLine
                  x={primaryRetireAge}
                  stroke="#fbbf24"
                  strokeDasharray="4 4"
                  label={{ value: `Retire ${primaryRetireAge}`, fill: "#fbbf24", fontSize: 10, position: "insideTopLeft" }}
                />
              )}
              <Tooltip content={<FanTooltip dollarMode={dollarMode} />} />

              {/* P10-P90 Outer Band */}
              <Area
                type="monotone"
                dataKey="outerBase"
                stackId="outer"
                stroke="none"
                fill="transparent"
                isAnimationActive={false}
              />
              <Area
                type="monotone"
                dataKey="outerSpan"
                stackId="outer"
                stroke="none"
                fill="#06b6d4"
                fillOpacity={0.14}
                isAnimationActive={false}
              />

              {/* P25-P75 Inner Band */}
              <Area
                type="monotone"
                dataKey="innerBase"
                stackId="inner"
                stroke="none"
                fill="transparent"
                isAnimationActive={false}
              />
              <Area
                type="monotone"
                dataKey="innerSpan"
                stackId="inner"
                stroke="none"
                fill="#06b6d4"
                fillOpacity={0.28}
                isAnimationActive={false}
              />

              <Line
                type="monotone"
                dataKey="p50"
                stroke="#22d3ee"
                strokeWidth={2.5}
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="detTotal"
                stroke="#fbbf24"
                strokeWidth={1.6}
                strokeDasharray="5 4"
                dot={false}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Row 2: Cash-Flow Income Bridge + Tax-Bucket Evolution */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Retirement Income Bridge &amp; Outflows
              </h3>
            </div>
            <div className="flex flex-wrap items-center gap-2.5 text-[10px] text-slate-400">
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-indigo-500 inline-block" /> SS
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-purple-500 inline-block" /> Pension
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-emerald-500 inline-block" /> Div
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-cyan-500 inline-block" /> Portfolio Draw
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-0.5 bg-amber-400 inline-block" /> Need
              </span>
            </div>
          </div>

          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height={240}>
              <ComposedChart data={cashFlowRows} margin={{ top: 8, right: 10, left: 2, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="primaryAge"
                  tick={{ fill: "#94a3b8", fontSize: 10 }}
                  axisLine={{ stroke: "#334155" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: "#94a3b8", fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  width={54}
                  tickFormatter={fmtAxisUsd}
                />
                <Tooltip content={<CashFlowTooltip />} />
                <Bar dataKey="ssIncome" stackId="inc" fill="#6366f1" isAnimationActive={false} />
                <Bar dataKey="pensions" stackId="inc" fill="#a855f7" isAnimationActive={false} />
                <Bar dataKey="dividends" stackId="inc" fill="#10b981" isAnimationActive={false} />
                <Bar dataKey="otherIncome" stackId="inc" fill="#14b8a6" isAnimationActive={false} />
                <Bar dataKey="withdrawal" stackId="inc" fill="#06b6d4" isAnimationActive={false} />
                <Line
                  type="monotone"
                  dataKey="totalNeed"
                  stroke="#fbbf24"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Layers className="w-4 h-4 text-indigo-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Tax-Bucket Evolution Over Time
              </h3>
            </div>
            <div className="flex flex-wrap items-center gap-2.5 text-[10px] text-slate-400">
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-cyan-500 inline-block" /> Taxable
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-indigo-500 inline-block" /> Trad
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-emerald-500 inline-block" /> Roth
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-violet-500 inline-block" /> HSA
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-slate-500 inline-block" /> Cash
              </span>
            </div>
          </div>

          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={bucketRows} margin={{ top: 8, right: 10, left: 2, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="primaryAge"
                  tick={{ fill: "#94a3b8", fontSize: 10 }}
                  axisLine={{ stroke: "#334155" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: "#94a3b8", fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  width={56}
                  tickFormatter={fmtAxisUsd}
                />
                <Tooltip content={<BucketTooltip />} />
                <Area type="monotone" dataKey="cash" stackId="1" stroke="#64748b" fill="#64748b" fillOpacity={0.65} isAnimationActive={false} />
                <Area type="monotone" dataKey="taxable" stackId="1" stroke="#06b6d4" fill="#06b6d4" fillOpacity={0.55} isAnimationActive={false} />
                <Area type="monotone" dataKey="traditional" stackId="1" stroke="#6366f1" fill="#6366f1" fillOpacity={0.55} isAnimationActive={false} />
                <Area type="monotone" dataKey="roth" stackId="1" stroke="#10b981" fill="#10b981" fillOpacity={0.55} isAnimationActive={false} />
                <Area type="monotone" dataKey="hsa" stackId="1" stroke="#8b5cf6" fill="#8b5cf6" fillOpacity={0.55} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Row 3: Dividend Coverage vs Spending Target */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Coins className="w-4 h-4 text-emerald-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Projected Dividend Income vs. Retirement Living &amp; Healthcare Need
            </h3>
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            Now: <strong className="text-emerald-300">{projection.summary.current_dividend_coverage_pct.toFixed(1)}%</strong>{" "}
            · At Retirement: <strong className="text-cyan-300">{projection.summary.retire_dividend_coverage_pct.toFixed(1)}%</strong>
          </div>
        </div>

        <div className="h-[220px]">
          <ResponsiveContainer width="100%" height={220}>
            <ComposedChart data={divRows} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
              <XAxis
                dataKey="primaryAge"
                tick={{ fill: "#94a3b8", fontSize: 10 }}
                axisLine={{ stroke: "#334155" }}
                tickLine={false}
              />
              <YAxis
                tick={{ fill: "#94a3b8", fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                width={56}
                tickFormatter={fmtAxisUsd}
              />
              <Tooltip content={<DivTooltip />} />
              <Area
                type="monotone"
                dataKey="dividends"
                stroke="#10b981"
                fill="#10b981"
                fillOpacity={0.25}
                strokeWidth={2}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="targetNeed"
                stroke="#fbbf24"
                strokeWidth={1.8}
                strokeDasharray="4 4"
                dot={false}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
};
