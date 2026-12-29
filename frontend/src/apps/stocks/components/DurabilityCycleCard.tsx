import React, { useMemo } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart2,
  Cpu,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { StockDurabilityResponse } from "../types";
import { fmtCompact, fmtNum, fmtPct, fmtPrice } from "../utils/format";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  durability: StockDurabilityResponse | null;
  loading?: boolean;
  onRefresh?: () => void;
  onSelectStock?: (symbol: string) => void;
}

function riskPillStyle(risk: string): string {
  switch (risk) {
    case "Low":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Moderate":
      return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
    case "Elevated":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    default:
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  }
}

function ecoSignalStyle(sig: string): string {
  if (sig === "Contracting") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  if (sig === "Elevated / Watch Peak" || sig === "Moderating") {
    return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
  if (sig === "Accelerating") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

function revTrendStyle(trend: string): string {
  if (trend === "Upgrading") return "text-emerald-400";
  if (trend === "Cutting") return "text-rose-400";
  if (trend === "Stable") return "text-cyan-300";
  return "text-slate-400";
}

export const DurabilityCycleCard: React.FC<Props> = ({
  durability,
  loading = false,
  onRefresh,
  onSelectStock,
}) => {
  const chartData = useMemo(() => {
    const hist = durability?.cycle_valuation?.history ?? [];
    return hist.map((h) => ({
      year: h.year,
      grossMarginPct: h.gross_margin != null ? Number((h.gross_margin * 100).toFixed(1)) : null,
      opMarginPct: h.operating_margin != null ? Number((h.operating_margin * 100).toFixed(1)) : null,
      fcfMarginPct: h.fcf_margin != null ? Number((h.fcf_margin * 100).toFixed(1)) : null,
    }));
  }, [durability?.cycle_valuation?.history]);

  if (!durability && loading) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 text-xs text-slate-400">
        Loading multi-year consensus, SEC XBRL cycle history &amp; ecosystem capex signals...
      </div>
    );
  }

  if (!durability) {
    return null;
  }

  const { consensus, cycle_valuation: cycle, balance_sheet: bs, ecosystem_capex: eco } = durability;
  const revYoYRows = bs.rev_yoy_trajectory ?? [];

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Multi-Year Durability, Cycle-Risk &amp; Revision Velocity
            </h3>
            <p className="text-[11px] text-slate-400">
              Looks beyond 1-year targets using 0Y→+1Y consensus trajectory, SEC XBRL {cycle.years_analyzed || "multi"}-yr margin history, balance-sheet quality &amp; customer capex
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs tabular-nums">
            <span className="text-slate-400 mr-1.5">
              <InfoTooltip term="durability_score" showIcon>
                Durability:
              </InfoTooltip>
            </span>
            <strong
              className={
                durability.durability_score >= 70
                  ? "text-emerald-400"
                  : durability.durability_score >= 50
                  ? "text-amber-300"
                  : "text-rose-400"
              }
            >
              {durability.durability_score}/100
            </strong>
          </div>
          <span
            className={`px-2.5 py-1 rounded-lg border text-xs font-semibold ${riskPillStyle(
              durability.cycle_risk_level
            )}`}
          >
            <InfoTooltip term="cycle_risk" className="border-b-0">
              Cycle Risk: {durability.cycle_risk_level}
            </InfoTooltip>
          </span>
          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 disabled:opacity-50"
              title="Refresh multi-year durability & XBRL analysis"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          )}
        </div>
      </div>

      {/* Watchout flags & notes */}
      {(durability.watchout_flags.length > 0 || durability.summary_notes.length > 0) && (
        <div className="bg-slate-950/60 border border-slate-800/80 rounded-lg p-3 space-y-2">
          {durability.watchout_flags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {durability.watchout_flags.map((f) => (
                <span
                  key={f.id}
                  title={f.title}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[11px] font-semibold ${
                    f.tone === "rose"
                      ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                      : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                  }`}
                >
                  <AlertTriangle className="w-3 h-3" />
                  {f.label}
                </span>
              ))}
            </div>
          )}
          {durability.summary_notes.length > 0 && (
            <ul className="text-xs text-slate-300 space-y-0.5 list-disc list-inside">
              {durability.summary_notes.map((n, idx) => (
                <li key={idx}>{n}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* 3-Column Metrics Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
        {/* Column 1: Multi-Year Consensus & Revision Velocity */}
        <div className="bg-slate-950/70 border border-slate-800/90 rounded-xl p-3.5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-cyan-400">
              <InfoTooltip term="revision_velocity" showIcon>
                2-Year Consensus &amp; Revisions
              </InfoTooltip>
            </span>
            <span className={`text-[11px] font-bold ${revTrendStyle(consensus.revision_trend)}`}>
              {consensus.revision_trend}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2 tabular-nums">
            <div className="p-2 rounded bg-slate-900/80 border border-slate-800/80">
              <div className="text-[10px] text-slate-400">Current Year (0Y)</div>
              <div className="font-bold text-slate-100 mt-0.5">
                EPS {fmtPrice(consensus.cur_year_eps)}
              </div>
              <div className="text-[11px] text-slate-300">
                EPS Gr: {fmtPct(consensus.cur_year_eps_growth, true)}
              </div>
              <div className="text-[11px] text-slate-400">
                Rev Gr: {fmtPct(consensus.cur_year_rev_growth, true)}
              </div>
            </div>

            <div className="p-2 rounded bg-slate-900/80 border border-slate-800/80">
              <div className="text-[10px] text-slate-400">Next Year (+1Y)</div>
              <div className="font-bold text-slate-100 mt-0.5">
                EPS {fmtPrice(consensus.next_year_eps)}
              </div>
              <div className="text-[11px] text-slate-300">
                EPS Gr: {fmtPct(consensus.next_year_eps_growth, true)}
              </div>
              <div className="text-[11px] text-slate-400">
                Rev Gr: {fmtPct(consensus.next_year_rev_growth, true)}
              </div>
            </div>
          </div>

          <div className="space-y-1 pt-1 border-t border-slate-800/70 tabular-nums">
            <div className="flex justify-between">
              <span className="text-slate-400">0Y → +1Y EPS Decel / Accel</span>
              <span
                className={
                  (consensus.eps_deceleration_pp ?? 0) <= -0.25
                    ? "text-amber-300 font-semibold"
                    : (consensus.eps_deceleration_pp ?? 0) >= 0.05
                    ? "text-emerald-400 font-semibold"
                    : "text-slate-200"
                }
              >
                {consensus.eps_deceleration_pp != null
                  ? `${consensus.eps_deceleration_pp >= 0 ? "+" : ""}${(
                      consensus.eps_deceleration_pp * 100
                    ).toFixed(1)} pp`
                  : "—"}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">EPS Estimate Revision (30D / 90D)</span>
              <span className={revTrendStyle(consensus.revision_trend)}>
                {fmtPct(consensus.eps_rev_30d_pct, true)} / {fmtPct(consensus.eps_rev_90d_pct, true)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">30D Analyst Revisions (Up / Down)</span>
              <span className="text-slate-200">
                <span className="text-emerald-400">{consensus.up_30d ?? "—"}</span>
                {" / "}
                <span className="text-rose-400">{consensus.down_30d ?? "—"}</span>
              </span>
            </div>
          </div>
        </div>

        {/* Column 2: Cycle-Normalized Valuation */}
        <div className="bg-slate-950/70 border border-slate-800/90 rounded-xl p-3.5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-cyan-400">
              <InfoTooltip term="cycle_norm_pe" showIcon>
                Cycle-Normalized P/E ({cycle.years_analyzed || 0}Y)
              </InfoTooltip>
            </span>
            <span className="text-[10px] text-slate-500 uppercase">
              {cycle.source === "sec_xbrl"
                ? "SEC XBRL"
                : cycle.source === "yahoo_annual"
                ? "Annual Fin"
                : "N/A"}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2 tabular-nums">
            <div className="p-2 rounded bg-slate-900/80 border border-slate-800/80">
              <div className="text-[10px] text-slate-400">
                <InfoTooltip term="pe_fwd" showIcon>
                  Forward P/E (1Y)
                </InfoTooltip>
              </div>
              <div className="text-base font-bold text-slate-100 mt-0.5">
                {fmtNum(cycle.forward_pe, 1, "x")}
              </div>
              <div className="text-[10px] text-slate-500">Current Est. Earnings</div>
            </div>
            <div className="p-2 rounded bg-slate-900/80 border border-slate-800/80">
              <div className="text-[10px] text-slate-400">
                <InfoTooltip term="cycle_norm_pe" showIcon>
                  Mid-Cycle P/E
                </InfoTooltip>
              </div>
              <div
                className={`text-base font-bold mt-0.5 ${
                  (cycle.cycle_pe_premium_pct ?? 0) >= 0.3 ? "text-amber-300" : "text-slate-100"
                }`}
              >
                {fmtNum(cycle.normalized_pe, 1, "x")}
              </div>
              <div className="text-[10px] text-slate-500">
                {cycle.cycle_pe_premium_pct != null
                  ? `${cycle.cycle_pe_premium_pct >= 0 ? "+" : ""}${(
                      cycle.cycle_pe_premium_pct * 100
                    ).toFixed(0)}% vs Fwd`
                  : "At median op margin"}
              </div>
            </div>
          </div>

          <div className="space-y-1 pt-1 border-t border-slate-800/70 tabular-nums">
            <div className="flex justify-between">
              <span className="text-slate-400">Op Margin (Cur vs Median)</span>
              <span className="text-slate-200">
                {fmtPct(cycle.current_op_margin)} vs {fmtPct(cycle.median_op_margin)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Op Margin Spread vs Median</span>
              <span
                className={
                  (cycle.op_margin_vs_median_bps ?? 0) >= 1000
                    ? "text-amber-300 font-semibold"
                    : "text-slate-200"
                }
              >
                {cycle.op_margin_vs_median_bps != null
                  ? `${cycle.op_margin_vs_median_bps >= 0 ? "+" : ""}${cycle.op_margin_vs_median_bps.toFixed(
                      0
                    )} bps`
                  : "—"}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Gross Margin vs Cycle Peak</span>
              <span
                className={
                  (cycle.gross_margin_off_peak_bps ?? 0) <= -200
                    ? "text-amber-300 font-semibold"
                    : "text-slate-200"
                }
              >
                {fmtPct(cycle.current_gross_margin)}
                {cycle.gross_margin_off_peak_bps != null
                  ? ` (${cycle.gross_margin_off_peak_bps >= 0 ? "+" : ""}${cycle.gross_margin_off_peak_bps.toFixed(
                      0
                    )} bps)`
                  : ""}
              </span>
            </div>
          </div>
        </div>

        {/* Column 3: Second-Derivative & Balance-Sheet Quality */}
        <div className="bg-slate-950/70 border border-slate-800/90 rounded-xl p-3.5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-cyan-400">
              Balance-Sheet &amp; Accel Signals
            </span>
            <Activity className="w-3.5 h-3.5 text-slate-500" />
          </div>

          <div className="space-y-1.5 tabular-nums">
            <div className="flex justify-between">
              <span className="text-slate-400">Inventory YoY vs Rev YoY</span>
              <span
                className={
                  (bs.inv_vs_rev_spread ?? 0) >= 0.15
                    ? "text-rose-400 font-semibold"
                    : "text-slate-200"
                }
              >
                {fmtPct(bs.inventory_yoy, true)} vs {fmtPct(bs.latest_rev_yoy, true)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Receivables YoY vs Rev YoY</span>
              <span
                className={
                  (bs.rec_vs_rev_spread ?? 0) >= 0.15
                    ? "text-amber-300 font-semibold"
                    : "text-slate-200"
                }
              >
                {fmtPct(bs.receivables_yoy, true)} vs {fmtPct(bs.latest_rev_yoy, true)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">FCF / Net Income (TTM)</span>
              <span
                className={
                  bs.fcf_to_net_income != null && bs.fcf_to_net_income < 0.7
                    ? "text-rose-400 font-semibold"
                    : bs.fcf_to_net_income != null && bs.fcf_to_net_income >= 0.95
                    ? "text-emerald-400 font-semibold"
                    : "text-slate-200"
                }
              >
                {fmtNum(bs.fcf_to_net_income, 2, "x")}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Capex Intensity (Capex/Rev)</span>
              <span className="text-slate-200">{fmtPct(bs.capex_to_revenue)}</span>
            </div>
          </div>

          {revYoYRows.length > 0 && (
            <div className="pt-2 border-t border-slate-800/70">
              <div className="flex items-center justify-between text-[10px] text-slate-400 mb-1">
                <span>Quarterly YoY Rev Trajectory</span>
                {bs.rev_accel_delta != null && (
                  <span
                    className={`inline-flex items-center gap-0.5 font-semibold ${
                      bs.rev_accel_delta >= 0 ? "text-emerald-400" : "text-amber-300"
                    }`}
                  >
                    {bs.rev_accel_delta >= 0 ? (
                      <TrendingUp className="w-3 h-3" />
                    ) : (
                      <TrendingDown className="w-3 h-3" />
                    )}
                    {bs.rev_accel_delta >= 0 ? "+" : ""}
                    {(bs.rev_accel_delta * 100).toFixed(1)}pp QoQ
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5 tabular-nums">
                {revYoYRows.map((q) => (
                  <span
                    key={q.quarter}
                    className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-200"
                  >
                    {q.quarter.slice(2, 7)}: {fmtPct(q.rev_yoy, true)}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Multi-Year SEC XBRL Margin Trajectory Chart */}
      {chartData.length >= 2 && (
        <div className="bg-slate-950/60 border border-slate-800/80 rounded-xl p-3.5 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
              <BarChart2 className="w-3.5 h-3.5 text-cyan-400" />
              Multi-Year Margin Cycle ({chartData[0].year} – {chartData[chartData.length - 1].year})
            </span>
            <span className="text-[11px] text-slate-500">
              Gross %, Operating % &amp; FCF Margin %
            </span>
          </div>
          <div className="h-44">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 6, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="year" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                <YAxis
                  tick={{ fontSize: 10, fill: "#94a3b8" }}
                  tickFormatter={(v) => `${v}%`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    fontSize: "11px",
                    borderRadius: "8px",
                  }}
                  formatter={(value) => (value != null ? [`${value}%`, undefined] : ["—", undefined])}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Line
                  type="monotone"
                  dataKey="grossMarginPct"
                  name="Gross Margin %"
                  stroke="#22d3ee"
                  strokeWidth={2}
                  dot={{ r: 2.5 }}
                  connectNulls
                />
                <Line
                  type="monotone"
                  dataKey="opMarginPct"
                  name="Operating Margin %"
                  stroke="#10b981"
                  strokeWidth={2}
                  dot={{ r: 2.5 }}
                  connectNulls
                />
                <Line
                  type="monotone"
                  dataKey="fcfMarginPct"
                  name="FCF Margin %"
                  stroke="#a78bfa"
                  strokeWidth={1.5}
                  strokeDasharray="4 2"
                  dot={{ r: 2 }}
                  connectNulls
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Ecosystem / Customer Capex Monitor */}
      {eco && (
        <div className="bg-slate-950/60 border border-slate-800/80 rounded-xl p-3.5 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-cyan-400 shrink-0" />
              <div>
                <div className="font-semibold text-slate-100">{eco.ecosystem_name}</div>
                <div className="text-[11px] text-slate-400">{eco.role_description}</div>
              </div>
            </div>
            <span className={`px-2 py-0.5 rounded border text-[11px] font-bold ${ecoSignalStyle(eco.signal)}`}>
              {eco.signal}
            </span>
          </div>

          <p className="text-slate-300 text-xs">{eco.summary}</p>

          <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-300 tabular-nums">
            <span>
              Aggregate Capex: <strong>{fmtCompact(eco.aggregate_capex, true)}</strong>
            </span>
            <span>
              <InfoTooltip term="capex_cycle" showIcon>
                Avg YoY Capex Growth:
              </InfoTooltip>{" "}
              <strong
                className={
                  (eco.aggregate_capex_yoy ?? 0) < 0
                    ? "text-rose-400"
                    : "text-emerald-400"
                }
              >
                {fmtPct(eco.aggregate_capex_yoy, true)}
              </strong>
            </span>
            <span>
              Avg Capex / Revenue: <strong>{fmtPct(eco.avg_capex_intensity)}</strong>
            </span>
          </div>

          {eco.proxies.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 pt-1">
              {eco.proxies.map((p) => (
                <button
                  key={p.symbol}
                  type="button"
                  onClick={() => onSelectStock?.(p.symbol)}
                  className="text-left p-2 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-800 hover:border-cyan-500/40 transition tabular-nums"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-cyan-300">{p.symbol}</span>
                    <span
                      className={`text-[10px] font-semibold ${
                        (p.capex_yoy ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtPct(p.capex_yoy, true)}
                    </span>
                  </div>
                  <div className="text-[10px] text-slate-400 truncate">{p.name}</div>
                  <div className="text-[10px] text-slate-300 mt-0.5">
                    Capex {fmtCompact(p.latest_capex, true)} · {fmtPct(p.capex_to_revenue)} rev
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
