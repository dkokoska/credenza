import React, { useMemo, useState } from "react";
import { BarChart3, PieChart as PieChartIcon, Scale, TrendingUp } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { PortfolioSummaryResponse } from "../types";

interface Props {
  data: PortfolioSummaryResponse;
  onSelectStock: (symbol: string) => void;
}

const SLICE_COLORS = [
  "#06b6d4", // cyan-500
  "#3b82f6", // blue-500
  "#8b5cf6", // violet-500
  "#f59e0b", // amber-500
  "#ec4899", // pink-500
  "#14b8a6", // teal-500
  "#6366f1", // indigo-500
  "#f97316", // orange-500
  "#64748b", // slate-500 ("Other")
];
const CASH_COLOR = "#10b981"; // emerald-500

function fmtUsd(val: number, digits = 0): string {
  const abs = Math.abs(val);
  const str = abs.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return val < 0 ? `-$${str}` : `$${str}`;
}

function fmtSignedUsd(val: number, digits = 0): string {
  const abs = Math.abs(val);
  const str = abs.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${val >= 0 ? "+" : "-"}$${str}`;
}

interface SliceRow {
  name: string;
  symbol?: string;
  value: number;
  weightPct: number;
  color: string;
  isClickable: boolean;
}

interface PnlRow {
  symbol: string;
  name: string;
  pnlUsd: number;
  pnlPct: number | null;
  marketValue: number;
  value: number;
}

interface WeightRow {
  symbol: string;
  actualWt: number;
  targetWt: number | null;
  driftPct: number | null;
  rebalanceUsd: number | null;
  marketValue: number;
  isCash?: boolean;
}

interface ConvictionRow {
  symbol: string;
  name: string;
  score: number | null;
  upsidePct: number | null;
  bearTarget: number | null;
  baseTarget: number | null;
  bullTarget: number | null;
  price: number | null;
  metricVal: number;
}

const AllocationTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: SliceRow }>;
}> = ({ active, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl">
      <div className="font-bold text-slate-100">{row.name}</div>
      <div className="text-slate-300 tabular-nums mt-0.5">{fmtUsd(row.value, 2)}</div>
      <div className="text-cyan-300 tabular-nums">{row.weightPct.toFixed(1)}% of portfolio</div>
    </div>
  );
};

const PnlTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: PnlRow }>;
}> = ({ active, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-0.5">
      <div className="font-bold text-slate-100">
        {row.symbol}
        {row.name ? <span className="font-normal text-slate-400 ml-1.5">{row.name}</span> : null}
      </div>
      <div className={row.pnlUsd >= 0 ? "text-emerald-400 font-semibold tabular-nums" : "text-rose-400 font-semibold tabular-nums"}>
        Unrealized: {fmtSignedUsd(row.pnlUsd, 2)}
        {row.pnlPct != null ? ` (${row.pnlPct >= 0 ? "+" : ""}${row.pnlPct.toFixed(1)}%)` : ""}
      </div>
      <div className="text-slate-400 tabular-nums">Mkt Value: {fmtUsd(row.marketValue, 2)}</div>
    </div>
  );
};

const WeightTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ payload?: WeightRow }>;
}> = ({ active, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-0.5">
      <div className="font-bold text-slate-100">{row.symbol}</div>
      <div className="text-cyan-300 tabular-nums">Actual Wt: {row.actualWt.toFixed(1)}% ({fmtUsd(row.marketValue, 0)})</div>
      {row.targetWt != null && (
        <div className="text-indigo-300 tabular-nums">Target Wt: {row.targetWt.toFixed(1)}%</div>
      )}
      {row.driftPct != null && (
        <div className={Math.abs(row.driftPct) <= 0.5 ? "text-emerald-300 tabular-nums" : "text-amber-300 tabular-nums"}>
          Drift: {row.driftPct >= 0 ? "+" : ""}{row.driftPct.toFixed(1)}%
          {row.rebalanceUsd != null && Math.abs(row.rebalanceUsd) >= 25
            ? ` · ${row.rebalanceUsd > 0 ? `Buy ${fmtUsd(row.rebalanceUsd, 0)}` : `Trim ${fmtUsd(Math.abs(row.rebalanceUsd), 0)}`}`
            : ""}
        </div>
      )}
    </div>
  );
};

const ConvictionTooltip: React.FC<{
  active?: boolean;
  mode: "upside" | "score";
  payload?: Array<{ payload?: ConvictionRow }>;
}> = ({ active, mode, payload }) => {
  const row = active && payload?.[0]?.payload ? payload[0].payload : null;
  if (!row) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-0.5">
      <div className="font-bold text-slate-100">{row.symbol}</div>
      {mode === "upside" ? (
        <>
          <div className={row.metricVal >= 0 ? "text-emerald-400 font-semibold tabular-nums" : "text-rose-400 font-semibold tabular-nums"}>
            Model Upside: {row.metricVal >= 0 ? "+" : ""}{row.metricVal.toFixed(1)}%
          </div>
          {row.price != null && <div className="text-slate-400 tabular-nums">Price: ${row.price.toFixed(2)}</div>}
          {(row.bearTarget != null || row.baseTarget != null || row.bullTarget != null) && (
            <div className="text-slate-300 tabular-nums text-[11px]">
              {row.bearTarget != null ? `Bear $${row.bearTarget.toFixed(0)}` : "—"} ·{" "}
              {row.baseTarget != null ? `Base $${row.baseTarget.toFixed(0)}` : "—"} ·{" "}
              {row.bullTarget != null ? `Bull $${row.bullTarget.toFixed(0)}` : "—"}
            </div>
          )}
        </>
      ) : (
        <>
          <div className="text-cyan-300 font-semibold tabular-nums">Buy Score: {row.score?.toFixed(1) ?? "—"} / 100</div>
          {row.upsidePct != null && (
            <div className="text-slate-400 tabular-nums">
              Model Upside: {row.upsidePct >= 0 ? "+" : ""}{row.upsidePct.toFixed(1)}%
            </div>
          )}
        </>
      )}
    </div>
  );
};

export const PortfolioChartsPanel: React.FC<Props> = ({ data, onSelectStock }) => {
  const [allocMode, setAllocMode] = useState<"holding" | "sector">("holding");
  const [pnlMode, setPnlMode] = useState<"usd" | "pct">("usd");

  const upsideHoldingsCount = useMemo(
    () => data.holdings.filter((h) => h.model_upside_pct != null).length,
    [data.holdings]
  );
  const [convictionMode, setConvictionMode] = useState<"upside" | "score">(() =>
    upsideHoldingsCount >= 2 ? "upside" : "score"
  );

  // Card A: Allocation Donut slices
  const allocationSlices: SliceRow[] = useMemo(() => {
    const total = Math.max(1, data.total_value || 0);
    if (allocMode === "sector") {
      if (data.sector_weights && data.sector_weights.length > 0) {
        let colorIdx = 0;
        return data.sector_weights
          .filter((sw) => sw.value > 0)
          .map((sw) => {
            const isCash = sw.sector === "Cash";
            const color = isCash ? CASH_COLOR : SLICE_COLORS[colorIdx++ % SLICE_COLORS.length];
            return {
              name: sw.sector,
              value: sw.value,
              weightPct: sw.weight_pct,
              color,
              isClickable: false,
            };
          });
      }
      const bySec = new Map<string, number>();
      for (const h of data.holdings) {
        const sec = h.sector || "Unclassified";
        bySec.set(sec, (bySec.get(sec) ?? 0) + Math.max(0, h.market_value));
      }
      if (data.cash > 0) bySec.set("Cash", data.cash);
      let idx = 0;
      return Array.from(bySec.entries())
        .sort((a, b) => b[1] - a[1])
        .map(([sec, val]) => ({
          name: sec,
          value: val,
          weightPct: (val / total) * 100,
          color: sec === "Cash" ? CASH_COLOR : SLICE_COLORS[idx++ % SLICE_COLORS.length],
          isClickable: false,
        }));
    }

    const sorted = [...data.holdings]
      .filter((h) => h.market_value > 0)
      .sort((a, b) => b.market_value - a.market_value);
    const top = sorted.slice(0, 8);
    const rest = sorted.slice(8);
    const slices: SliceRow[] = top.map((h, i) => ({
      name: h.symbol,
      symbol: h.symbol,
      value: h.market_value,
      weightPct: h.weight_pct,
      color: SLICE_COLORS[i % (SLICE_COLORS.length - 1)],
      isClickable: true,
    }));
    if (rest.length > 0) {
      const restVal = rest.reduce((acc, h) => acc + h.market_value, 0);
      slices.push({
        name: `Other (${rest.length})`,
        value: restVal,
        weightPct: (restVal / total) * 100,
        color: SLICE_COLORS[SLICE_COLORS.length - 1],
        isClickable: false,
      });
    }
    if (data.cash > 0) {
      slices.push({
        name: "Cash",
        value: data.cash,
        weightPct: (data.cash / total) * 100,
        color: CASH_COLOR,
        isClickable: false,
      });
    }
    return slices;
  }, [allocMode, data]);

  // Card B: Unrealized P&L Attribution
  const pnlRows: PnlRow[] = useMemo(() => {
    const mapped: PnlRow[] = data.holdings.map((h) => {
      const pct = h.total_pnl_pct != null ? h.total_pnl_pct * 100 : null;
      return {
        symbol: h.symbol,
        name: h.name ?? "",
        pnlUsd: h.total_pnl,
        pnlPct: pct,
        marketValue: h.market_value,
        value: pnlMode === "usd" ? h.total_pnl : (pct ?? 0),
      };
    });
    mapped.sort((a, b) => b.value - a.value);
    return mapped.slice(0, 14);
  }, [data.holdings, pnlMode]);

  // Card C: Actual vs Target Weight & Rebalance Drift
  const { weightRows, hasTargets, showCapLine } = useMemo(() => {
    const total = Math.max(1, data.total_value || 0);
    const rows: WeightRow[] = [...data.holdings]
      .sort((a, b) => b.weight_pct - a.weight_pct)
      .map((h) => {
        const tgt = h.target_weight_pct ?? null;
        const drift =
          h.weight_drift_pct != null
            ? h.weight_drift_pct
            : tgt != null
            ? h.weight_pct - tgt
            : null;
        const reb =
          h.rebalance_delta_usd != null
            ? h.rebalance_delta_usd
            : tgt != null
            ? (tgt / 100) * total - h.market_value
            : null;
        return {
          symbol: h.symbol,
          actualWt: h.weight_pct,
          targetWt: tgt,
          driftPct: drift,
          rebalanceUsd: reb,
          marketValue: h.market_value,
        };
      });
    if (data.cash > 0) {
      rows.push({
        symbol: "CASH",
        actualWt: (data.cash / total) * 100,
        targetWt: null,
        driftPct: null,
        rebalanceUsd: null,
        marketValue: data.cash,
        isCash: true,
      });
    }
    const anyTargets = rows.some((r) => r.targetWt != null);
    const highWeight = rows.some((r) => !r.isCash && r.actualWt >= 18);
    return { weightRows: rows.slice(0, 14), hasTargets: anyTargets, showCapLine: highWeight };
  }, [data.holdings, data.cash, data.total_value]);

  // Card D: Conviction & Valuation Upside
  const convictionRows: ConvictionRow[] = useMemo(() => {
    const rows: ConvictionRow[] = [];
    for (const h of data.holdings) {
      const upside = h.model_upside_pct != null ? h.model_upside_pct * 100 : null;
      const score = h.composite_score ?? null;
      const metricVal = convictionMode === "upside" ? upside : score;
      if (metricVal == null) continue;
      rows.push({
        symbol: h.symbol,
        name: h.name ?? "",
        score,
        upsidePct: upside,
        bearTarget: h.model_bear_target ?? null,
        baseTarget: h.model_base_target ?? null,
        bullTarget: h.model_bull_target ?? null,
        price: h.price ?? null,
        metricVal,
      });
    }
    rows.sort((a, b) => b.metricVal - a.metricVal);
    return rows.slice(0, 14);
  }, [data.holdings, convictionMode]);

  if (data.holdings.length === 0) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center text-xs text-slate-400">
        Add positions on the <strong className="text-slate-200">Holdings</strong> tab to populate allocation, P&amp;L attribution, target-weight drift, and valuation charts.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Row 1: Allocation Donut + Unrealized P&L Attribution */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        {/* Card A: Portfolio Allocation Donut */}
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <PieChartIcon className="w-4 h-4 text-cyan-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Portfolio Allocation
              </h3>
            </div>
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setAllocMode("holding")}
                className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                  allocMode === "holding" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                By Holding
              </button>
              <button
                type="button"
                onClick={() => setAllocMode("sector")}
                className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                  allocMode === "sector" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                By Sector
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-12 items-center gap-3">
            <div className="sm:col-span-6 h-[240px] relative">
              <ResponsiveContainer width="100%" height={240}>
                <PieChart>
                  <Pie
                    data={allocationSlices}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={58}
                    outerRadius={90}
                    paddingAngle={2}
                    stroke="#0d1424"
                    strokeWidth={2}
                    onClick={(_, index) => {
                      const slice = allocationSlices[index];
                      if (slice?.isClickable && slice.symbol) {
                        onSelectStock(slice.symbol);
                      }
                    }}
                  >
                    {allocationSlices.map((s) => (
                      <Cell
                        key={s.name}
                        fill={s.color}
                        style={{ cursor: s.isClickable ? "pointer" : "default" }}
                      />
                    ))}
                  </Pie>
                  <Tooltip content={<AllocationTooltip />} />
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">Total</div>
                <div className="text-sm font-bold text-slate-100 tabular-nums">
                  {fmtUsd(data.total_value, 0)}
                </div>
                <div className="text-[10px] text-slate-500">
                  {data.holdings.length} {data.holdings.length === 1 ? "pos" : "pos"}
                </div>
              </div>
            </div>

            <div className="sm:col-span-6 space-y-1.5 max-h-[232px] overflow-y-auto pr-1 text-xs">
              {allocationSlices.map((s) => (
                <div
                  key={s.name}
                  className="flex items-center justify-between gap-2 px-2 py-1 rounded-md bg-slate-900/55 border border-slate-800/70"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="w-2.5 h-2.5 rounded-sm shrink-0"
                      style={{ backgroundColor: s.color }}
                    />
                    {s.isClickable && s.symbol ? (
                      <button
                        type="button"
                        onClick={() => onSelectStock(s.symbol!)}
                        className="font-semibold text-cyan-300 hover:underline truncate"
                      >
                        {s.name}
                      </button>
                    ) : (
                      <span className="font-medium text-slate-200 truncate">{s.name}</span>
                    )}
                  </div>
                  <div className="text-right tabular-nums shrink-0 text-[11px]">
                    <span className="font-semibold text-slate-200">{s.weightPct.toFixed(1)}%</span>
                    <span className="text-slate-500 ml-1.5">{fmtUsd(s.value, 0)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Card B: Unrealized P&L Attribution */}
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-emerald-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Unrealized P&amp;L Attribution
              </h3>
            </div>
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setPnlMode("usd")}
                className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                  pnlMode === "usd" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                $ P&amp;L
              </button>
              <button
                type="button"
                onClick={() => setPnlMode("pct")}
                className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                  pnlMode === "pct" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                % Return
              </button>
            </div>
          </div>

          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={pnlRows} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="symbol"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={{ stroke: "#334155" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  width={56}
                  tickFormatter={(v: number) =>
                    pnlMode === "usd" ? fmtUsd(v, 0) : `${v >= 0 ? "+" : ""}${v.toFixed(0)}%`
                  }
                />
                <ReferenceLine y={0} stroke="#475569" />
                <Tooltip content={<PnlTooltip />} cursor={{ fill: "rgba(148,163,184,0.08)" }} />
                <Bar
                  dataKey="value"
                  radius={[4, 4, 0, 0]}
                  onClick={(_, index) => {
                    const row = pnlRows[index];
                    if (row?.symbol) onSelectStock(row.symbol);
                  }}
                >
                  {pnlRows.map((row) => (
                    <Cell
                      key={row.symbol}
                      fill={row.value >= 0 ? "#10b981" : "#f43f5e"}
                      style={{ cursor: "pointer" }}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Row 2: Actual vs Target Weight & Drift + Conviction & Valuation Upside */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        {/* Card C: Actual vs Target Weight & Drift */}
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Scale className="w-4 h-4 text-cyan-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Actual vs. Target Weight &amp; Drift
              </h3>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-slate-400">
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-sm bg-cyan-500 inline-block" /> Actual %
              </span>
              {hasTargets ? (
                <span className="inline-flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-sm bg-indigo-500 inline-block" /> Target %
                </span>
              ) : (
                <span className="text-[10px] text-slate-500">
                  Set Target Wt % on Holdings to track drift
                </span>
              )}
            </div>
          </div>

          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={weightRows} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="symbol"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={{ stroke: "#334155" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  width={42}
                  tickFormatter={(v: number) => `${v}%`}
                />
                {showCapLine && (
                  <ReferenceLine
                    y={25}
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    label={{ value: "25% cap", fill: "#fbbf24", fontSize: 10, position: "insideTopRight" }}
                  />
                )}
                <Tooltip content={<WeightTooltip />} cursor={{ fill: "rgba(148,163,184,0.08)" }} />
                <Bar
                  dataKey="actualWt"
                  name="Actual Wt %"
                  radius={[4, 4, 0, 0]}
                  onClick={(_, index) => {
                    const row = weightRows[index];
                    if (row && !row.isCash) onSelectStock(row.symbol);
                  }}
                >
                  {weightRows.map((row) => {
                    const overweight =
                      row.isCash
                        ? false
                        : (row.targetWt != null && (row.driftPct ?? 0) > 1) ||
                          (row.targetWt == null && row.actualWt > 25);
                    return (
                      <Cell
                        key={row.symbol}
                        fill={row.isCash ? CASH_COLOR : overweight ? "#f59e0b" : "#06b6d4"}
                        style={{ cursor: row.isCash ? "default" : "pointer" }}
                      />
                    );
                  })}
                </Bar>
                {hasTargets && (
                  <Bar
                    dataKey="targetWt"
                    name="Target Wt %"
                    fill="#6366f1"
                    radius={[4, 4, 0, 0]}
                  />
                )}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        {/* Card D: Conviction & Valuation Upside */}
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-indigo-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Conviction &amp; Valuation Upside
              </h3>
            </div>
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setConvictionMode("upside")}
                className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                  convictionMode === "upside" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Model Upside %
              </button>
              <button
                type="button"
                onClick={() => setConvictionMode("score")}
                className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                  convictionMode === "score" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Buy Score
              </button>
            </div>
          </div>

          {convictionRows.length === 0 ? (
            <div className="h-[240px] flex items-center justify-center text-xs text-slate-500 text-center px-4">
              {convictionMode === "upside"
                ? 'Click "Refresh Model PTs" in the header above to populate cycle-adjusted upside targets.'
                : "No Quant Buy Scores available yet for held symbols."}
            </div>
          ) : (
            <div className="h-[240px]">
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={convictionRows} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="symbol"
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    axisLine={{ stroke: "#334155" }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    width={46}
                    domain={convictionMode === "score" ? [0, 100] : ["auto", "auto"]}
                    tickFormatter={(v: number) =>
                      convictionMode === "upside" ? `${v >= 0 ? "+" : ""}${v.toFixed(0)}%` : `${v}`
                    }
                  />
                  {convictionMode === "score" ? (
                    <ReferenceLine
                      y={70}
                      stroke="#10b981"
                      strokeDasharray="4 4"
                      label={{ value: "Strong Buy", fill: "#34d399", fontSize: 10, position: "insideTopRight" }}
                    />
                  ) : (
                    <ReferenceLine y={0} stroke="#475569" />
                  )}
                  <Tooltip
                    content={<ConvictionTooltip mode={convictionMode} />}
                    cursor={{ fill: "rgba(148,163,184,0.08)" }}
                  />
                  <Bar
                    dataKey="metricVal"
                    radius={[4, 4, 0, 0]}
                    onClick={(_, index) => {
                      const row = convictionRows[index];
                      if (row?.symbol) onSelectStock(row.symbol);
                    }}
                  >
                    {convictionRows.map((row) => {
                      let fill = "#06b6d4";
                      if (convictionMode === "upside") {
                        fill = row.metricVal >= 0 ? "#10b981" : "#f43f5e";
                      } else {
                        fill =
                          row.metricVal >= 70
                            ? "#10b981"
                            : row.metricVal >= 55
                            ? "#06b6d4"
                            : row.metricVal >= 40
                            ? "#f59e0b"
                            : "#f43f5e";
                      }
                      return (
                        <Cell
                          key={row.symbol}
                          fill={fill}
                          style={{ cursor: "pointer" }}
                        />
                      );
                    })}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
