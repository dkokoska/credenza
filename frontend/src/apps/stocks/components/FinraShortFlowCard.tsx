import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { FinraShortFlowResponse } from "../types";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  symbol: string;
  isBenchmark?: boolean;
  onLoaded?: (data: FinraShortFlowResponse | null) => void;
}

function fmtVolCompact(v?: number | null): string {
  if (v == null || v <= 0) return "—";
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`;
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(0)}k`;
  return String(Math.round(v));
}

function regimeBadgeCls(tone?: string): string {
  if (tone === "bearish") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  if (tone === "warning") return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  if (tone === "bullish") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

function ratioTextCls(pct?: number | null): string {
  if (pct == null) return "text-slate-300";
  if (pct >= 55) return "text-rose-300";
  if (pct >= 48) return "text-amber-300";
  if (pct <= 38) return "text-emerald-300";
  return "text-slate-100";
}

function barColorCls(pct: number): string {
  if (pct >= 55) return "bg-rose-400/85 hover:bg-rose-300";
  if (pct >= 48) return "bg-amber-400/85 hover:bg-amber-300";
  if (pct <= 38) return "bg-emerald-400/85 hover:bg-emerald-300";
  return "bg-cyan-400/75 hover:bg-cyan-300";
}

export const FinraShortFlowCard: React.FC<Props> = ({ symbol, isBenchmark = false, onLoaded }) => {
  const [data, setData] = useState<FinraShortFlowResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const mountedRef = useRef(true);
  const reqIdRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const fetchFlow = useCallback(
    async (forceRefresh = false) => {
      if (!symbol || isBenchmark) return;
      const reqId = ++reqIdRef.current;
      if (forceRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const res = await api.getFinraShortFlow(symbol, forceRefresh);
        if (!mountedRef.current || reqIdRef.current !== reqId) return;
        setData(res);
        onLoaded?.(res);
      } catch {
        if (!mountedRef.current || reqIdRef.current !== reqId) return;
        setData(null);
        onLoaded?.(null);
      } finally {
        if (mountedRef.current && reqIdRef.current === reqId) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [symbol, isBenchmark, onLoaded]
  );

  useEffect(() => {
    setData(null);
    onLoaded?.(null);
    if (!isBenchmark) {
      void fetchFlow(false);
    }
  }, [symbol, isBenchmark, fetchFlow, onLoaded]);

  const chartDays = useMemo(() => {
    const days = data?.days ?? [];
    return days.slice(-20);
  }, [data?.days]);

  const scaleMax = useMemo(() => {
    if (chartDays.length === 0) return 70;
    const peak = Math.max(...chartDays.map((d) => d.short_ratio_pct), 55);
    return Math.min(100, Math.ceil(peak / 5) * 5 + 5);
  }, [chartDays]);

  const ref50Pct = useMemo(() => {
    return Math.max(0, Math.min(100, (50 / scaleMax) * 100));
  }, [scaleMax]);

  if (isBenchmark) return null;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <Activity className="w-4 h-4 text-cyan-400 shrink-0" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            <InfoTooltip term="finra_short_flow" showIcon>
              FINRA Off-Exchange Short Flow
            </InfoTooltip>
          </h3>
          {data?.available && (
            <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${regimeBadgeCls(data.tone)}`}>
              {data.regime}
            </span>
          )}
          {data?.latest_date && (
            <span className="text-[10.5px] text-slate-500 tabular-nums">
              {data.latest_date}
              {data.cached ? " · cached" : ""}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => void fetchFlow(true)}
          disabled={loading || refreshing}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-950/70 hover:bg-slate-800 border border-slate-700/80 text-[11px] font-medium text-slate-300 disabled:opacity-50 transition"
          title="Refresh FINRA RegSHO daily short-volume data"
        >
          <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
          <span>{refreshing ? "Refreshing..." : "Refresh"}</span>
        </button>
      </div>

      {loading && !data ? (
        <div className="text-xs text-slate-500 py-2">Loading FINRA RegSHO off-exchange flow…</div>
      ) : !data || !data.available ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-950/60 border border-slate-800/80 px-3 py-2 text-[11px] text-slate-400">
          <span>
            {data?.summary || `No FINRA RegSHO daily short-volume data available for ${symbol}.`}
          </span>
          {data?.error && <span className="text-rose-400/90 text-[10px] truncate max-w-full">{data.error}</span>}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <div className="rounded-lg bg-slate-950/70 border border-slate-800/90 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Latest Short %</div>
              <div className={`text-base font-extrabold tabular-nums ${ratioTextCls(data.latest_short_ratio_pct)}`}>
                {data.latest_short_ratio_pct != null ? `${data.latest_short_ratio_pct.toFixed(1)}%` : "—"}
              </div>
              <div className="text-[10px] text-slate-500">RegSHO daily off-exch</div>
            </div>

            <div className="rounded-lg bg-slate-950/70 border border-slate-800/90 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">5D Avg vs 20D</div>
              <div className="flex items-baseline gap-1.5 flex-wrap">
                <span className={`text-base font-extrabold tabular-nums ${ratioTextCls(data.avg_5d_pct)}`}>
                  {data.avg_5d_pct != null ? `${data.avg_5d_pct.toFixed(1)}%` : "—"}
                </span>
                {data.trend_delta_pct != null && (
                  <span
                    className={`text-[10.5px] font-bold tabular-nums ${
                      data.trend_delta_pct > 0.5
                        ? "text-rose-300"
                        : data.trend_delta_pct < -0.5
                        ? "text-emerald-300"
                        : "text-slate-400"
                    }`}
                  >
                    {data.trend_delta_pct >= 0 ? "+" : ""}
                    {data.trend_delta_pct.toFixed(1)}pp
                  </span>
                )}
              </div>
              <div className="text-[10px] text-slate-500 tabular-nums">
                20D avg {data.avg_20d_pct != null ? `${data.avg_20d_pct.toFixed(1)}%` : "—"}
              </div>
            </div>

            <div className="rounded-lg bg-slate-950/70 border border-slate-800/90 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Off-Exch Vol</div>
              <div className="text-base font-extrabold tabular-nums text-slate-100">
                {fmtVolCompact(data.latest_short_volume)}
                <span className="text-[11px] font-medium text-slate-500">
                  {" "}
                  / {fmtVolCompact(data.latest_total_volume)}
                </span>
              </div>
              <div className="text-[10px] text-slate-500 tabular-nums">
                {data.elevated_days_5d}/5 recent &ge;50%
              </div>
            </div>

            <div className="rounded-lg bg-slate-950/70 border border-slate-800/90 px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">
                <InfoTooltip term="float_short_interest" showIcon>
                  Float Short Int.
                </InfoTooltip>
              </div>
              <div className="text-base font-extrabold tabular-nums text-slate-100">
                {data.yahoo_short_interest_pct != null ? `${data.yahoo_short_interest_pct.toFixed(2)}%` : "—"}
              </div>
              <div className="text-[10px] text-slate-500">Yahoo bi-monthly SI</div>
            </div>
          </div>

          {chartDays.length > 0 && (
            <div className="space-y-1">
              <div className="relative h-14 rounded-lg bg-slate-950/60 border border-slate-800/80 px-2 pt-2 pb-1 flex items-end gap-1">
                <div
                  className="absolute left-0 right-0 border-t border-dashed border-amber-400/35 pointer-events-none"
                  style={{ bottom: `${ref50Pct}%` }}
                />
                <span
                  className="absolute right-1.5 text-[9px] font-semibold text-amber-300/70 pointer-events-none tabular-nums"
                  style={{ bottom: `calc(${ref50Pct}% + 2px)` }}
                >
                  50%
                </span>
                {chartDays.map((d) => {
                  const hPct = Math.max(8, Math.min(100, (d.short_ratio_pct / scaleMax) * 100));
                  return (
                    <div
                      key={d.date}
                      title={`${d.date}: ${d.short_ratio_pct.toFixed(1)}% short (${fmtVolCompact(d.short_volume)} / ${fmtVolCompact(d.total_volume)} shares)`}
                      className="flex-1 h-full flex items-end"
                    >
                      <div
                        className={`w-full rounded-t-sm transition-all ${barColorCls(d.short_ratio_pct)}`}
                        style={{ height: `${hPct}%` }}
                      />
                    </div>
                  );
                })}
              </div>
              <div className="flex items-center justify-between text-[10px] text-slate-500 tabular-nums px-0.5">
                <span>{chartDays[0]?.date}</span>
                <span>{chartDays.length} sessions · FINRA TRF aggregated</span>
                <span>{chartDays[chartDays.length - 1]?.date}</span>
              </div>
            </div>
          )}

          <div className="space-y-0.5">
            <p className="text-[11px] text-slate-300 leading-snug">{data.summary}</p>
            <p className="text-[10px] text-slate-500">
              Orthogonal positioning flow — does not dilute Alpha&apos;s 4-pillar Composite Score.
            </p>
          </div>
          {data.error && <div className="text-[10px] text-amber-300/90">{data.error}</div>}
        </>
      )}
    </div>
  );
};
