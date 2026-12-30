import React, { useCallback, useEffect, useState } from "react";
import { Building2, ExternalLink, Landmark, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { FederalContractsResponse } from "../types";

interface Props {
  symbol: string;
}

function fmtUsd(val?: number | null): string {
  if (val == null || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  if (abs >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(val / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `$${(val / 1e3).toFixed(0)}K`;
  return `$${val.toFixed(0)}`;
}

function signalBadgeClass(label: string): string {
  switch (label) {
    case "Surging":
      return "bg-emerald-500/20 border-emerald-500/45 text-emerald-200";
    case "Growing":
      return "bg-cyan-500/20 border-cyan-500/45 text-cyan-200";
    case "Declining":
      return "bg-rose-500/20 border-rose-500/45 text-rose-200";
    case "Material":
      return "bg-amber-500/20 border-amber-500/45 text-amber-200";
    default:
      return "bg-slate-800 border-slate-700 text-slate-400";
  }
}

export const FederalContractsCard: React.FC<Props> = ({ symbol }) => {
  const [data, setData] = useState<FederalContractsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(
    async (force = false) => {
      if (force) setRefreshing(true);
      else setLoading(true);
      try {
        const res = await api.getFederalContracts(symbol, force, false);
        setData(res);
      } catch {
        setData(null);
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [symbol]
  );

  useEffect(() => {
    void load(false);
  }, [load]);

  const hasMaterial = Boolean(
    data && ((data.ttm_obligations_usd ?? 0) > 0 || (data.awards?.length ?? 0) > 0)
  );
  const maxQ = Math.max(
    1,
    ...(data?.quarterly_series ?? []).map((q) => Math.max(0, q.amount_usd))
  );

  if (loading && !data) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-3 text-xs text-slate-500 flex items-center gap-2">
        <Landmark className="w-3.5 h-3.5 text-slate-500" />
        Checking USAspending.gov federal contracts...
      </div>
    );
  }

  if (!hasMaterial) {
    return (
      <div className="bg-slate-900/50 border border-slate-800/80 rounded-xl px-4 py-2.5 flex items-center justify-between gap-2 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <Landmark className="w-3.5 h-3.5" />
          Federal Contracts (USAspending.gov, free): no material contract awards found for {symbol}.
        </span>
        <button
          type="button"
          onClick={() => void load(true)}
          disabled={refreshing}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-slate-200 disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
          Recheck
        </button>
      </div>
    );
  }

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Landmark className="w-4 h-4 text-emerald-400 shrink-0" />
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-100">
                Federal Contracts &amp; Backlog (USAspending.gov)
              </h3>
              <span
                className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${signalBadgeClass(
                  data?.signal_label || "Minimal"
                )}`}
              >
                {data?.signal_label}
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              Free keyless federal obligations · 7d cache · Matched: {(data?.recipient_terms ?? []).join(", ")}
            </p>
          </div>
        </div>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void load(true)}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Slim KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs tabular-nums">
        <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
          <div className="text-[10px] text-slate-500 uppercase">TTM Obligations</div>
          <div className="text-sm font-bold text-slate-100">{fmtUsd(data?.ttm_obligations_usd)}</div>
        </div>
        <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
          <div className="text-[10px] text-slate-500 uppercase">YoY Award Growth</div>
          <div
            className={`text-sm font-bold ${
              (data?.yoy_growth_pct ?? 0) > 0
                ? "text-emerald-300"
                : (data?.yoy_growth_pct ?? 0) < 0
                ? "text-rose-300"
                : "text-slate-300"
            }`}
          >
            {data?.yoy_growth_pct != null
              ? `${data.yoy_growth_pct >= 0 ? "+" : ""}${data.yoy_growth_pct.toFixed(1)}%`
              : "—"}
          </div>
        </div>
        <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
          <div className="text-[10px] text-slate-500 uppercase">Fed % of Fwd Rev</div>
          <div className="text-sm font-bold text-cyan-300">
            {data?.contracts_to_revenue_pct != null ? `${data.contracts_to_revenue_pct.toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
          <div className="text-[10px] text-slate-500 uppercase">Top Agency</div>
          <div className="text-xs font-semibold text-slate-200 truncate" title={data?.top_agency || ""}>
            {data?.top_agency || "—"}
          </div>
        </div>
      </div>

      {/* Quarterly Obligations Spark Bars */}
      {(data?.quarterly_series?.length ?? 0) > 0 && (
        <div className="rounded-lg bg-slate-950/50 border border-slate-800/80 p-3 space-y-2">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
            Quarterly Federal Contract Obligations
          </div>
          <div className="flex items-end gap-1.5 h-16">
            {data!.quarterly_series.map((q) => {
              const pct = Math.max(4, Math.round((Math.max(0, q.amount_usd) / maxQ) * 100));
              return (
                <div
                  key={q.period}
                  title={`${q.period}: ${fmtUsd(q.amount_usd)}`}
                  className="flex-1 flex flex-col items-center justify-end h-full gap-1 min-w-0"
                >
                  <div
                    className="w-full rounded-t bg-emerald-500/70 hover:bg-emerald-400 transition-colors"
                    style={{ height: `${pct}%` }}
                  />
                  <span className="text-[8.5px] text-slate-500 truncate w-full text-center">
                    {q.period.replace(/^FY/, "'")}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Agency Pills */}
      {(data?.agency_breakdown?.length ?? 0) > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          {data!.agency_breakdown.map((ag) => (
            <span
              key={ag.agency}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10.5px] text-slate-300 tabular-nums"
            >
              <Building2 className="w-3 h-3 text-slate-500" />
              <span className="truncate max-w-[180px]">{ag.agency}</span>
              <span className="text-emerald-300 font-semibold">{fmtUsd(ag.amount_usd)}</span>
            </span>
          ))}
        </div>
      )}

      {/* Top Active Awards Table */}
      {(data?.awards?.length ?? 0) > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-slate-950/50">
          <table className="w-full text-xs tabular-nums">
            <thead className="text-[10px] uppercase text-slate-500 border-b border-slate-800">
              <tr>
                <th className="text-left px-3 py-1.5">Award</th>
                <th className="text-left px-2 py-1.5">Agency</th>
                <th className="text-left px-2 py-1.5">Description</th>
                <th className="text-right px-2 py-1.5">Start</th>
                <th className="text-right px-3 py-1.5">Value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {data!.awards.slice(0, 8).map((aw, idx) => (
                <tr key={`${aw.award_id}-${idx}`} className="text-slate-300 hover:bg-slate-800/35">
                  <td className="px-3 py-1.5 whitespace-nowrap font-medium text-cyan-300">
                    {aw.award_url ? (
                      <a
                        href={aw.award_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 hover:text-cyan-200"
                      >
                        {aw.award_id || "View"}
                        <ExternalLink className="w-2.5 h-2.5 opacity-70" />
                      </a>
                    ) : (
                      aw.award_id || "—"
                    )}
                  </td>
                  <td className="px-2 py-1.5 max-w-[160px] truncate text-slate-300">{aw.agency}</td>
                  <td className="px-2 py-1.5 max-w-[260px] truncate text-slate-400" title={aw.description}>
                    {aw.description || "—"}
                  </td>
                  <td className="px-2 py-1.5 text-right text-slate-500 whitespace-nowrap">{aw.start_date || "—"}</td>
                  <td className="px-3 py-1.5 text-right font-semibold text-emerald-300 whitespace-nowrap">
                    {fmtUsd(aw.amount_usd)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
