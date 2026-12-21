import React, { useCallback, useEffect, useRef, useState } from "react";
import { BarChart3, KeyRound, RefreshCw, Users } from "lucide-react";
import { api } from "../api";
import type { FinnhubPulseResponse } from "../types";

interface Props {
  symbol: string;
  isBenchmark?: boolean;
}

function trendBadgeCls(trend?: string): string {
  if (trend === "Upgrading") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (trend === "Downgrading") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

function insiderBadgeCls(stance?: string): string {
  if (stance === "Accumulating") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (stance === "Distributing") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

function fmtShortMonth(period: string): string {
  const parts = period.split("-");
  if (parts.length < 2) return period;
  const idx = Number(parts[1]) - 1;
  const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return names[idx] || period.slice(0, 7);
}

function fmtSharesSigned(v?: number | null): string {
  if (v == null) return "—";
  const abs = Math.abs(v);
  const sign = v > 0 ? "+" : v < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${sign}${(abs / 1_000).toFixed(1)}k`;
  return `${sign}${Math.round(abs)}`;
}

export const FinnhubPulseCard: React.FC<Props> = ({ symbol, isBenchmark = false }) => {
  const [data, setData] = useState<FinnhubPulseResponse | null>(null);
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

  const loadPulse = useCallback(
    async (forceRefresh = false) => {
      if (!symbol || isBenchmark) return;
      const reqId = ++reqIdRef.current;
      if (forceRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const res = await api.getFinnhubPulse(symbol, forceRefresh);
        if (!mountedRef.current || reqIdRef.current !== reqId) return;
        setData(res);
      } catch {
        if (!mountedRef.current || reqIdRef.current !== reqId) return;
        setData(null);
      } finally {
        if (mountedRef.current && reqIdRef.current === reqId) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [symbol, isBenchmark]
  );

  useEffect(() => {
    setData(null);
    if (!isBenchmark) {
      void loadPulse(false);
    }
  }, [symbol, isBenchmark, loadPulse]);

  if (isBenchmark) return null;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <BarChart3 className="w-4 h-4 text-cyan-400 shrink-0" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Street Revision Drift &amp; Insider MSPR
          </h3>
          {data?.available && (
            <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${trendBadgeCls(data.revision_trend)}`}>
              {data.revision_trend}
            </span>
          )}
          <span className="text-[10px] text-slate-500">Finnhub</span>
        </div>

        {data?.configured !== false && (
          <button
            type="button"
            onClick={() => void loadPulse(true)}
            disabled={loading || refreshing}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-950/70 hover:bg-slate-800 border border-slate-700/80 text-[10.5px] font-medium text-slate-300 disabled:opacity-50 transition"
            title="Refresh Finnhub analyst recommendation drift and insider sentiment"
          >
            <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
            <span>{refreshing ? "Refreshing..." : "Refresh"}</span>
          </button>
        )}
      </div>

      {loading && !data ? (
        <div className="text-xs text-slate-500 py-1">Loading Finnhub street revision &amp; MSPR data…</div>
      ) : data && !data.configured ? (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-950/60 border border-slate-800/80 px-3 py-2 text-[11px] text-slate-400">
          <KeyRound className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          <span>
            Add a free Finnhub API key in{" "}
            <strong className="text-slate-200">System Settings → Keys &amp; Home</strong> to unlock 4M Street Revision Drift &amp; Insider MSPR.
          </span>
        </div>
      ) : !data || !data.available ? (
        <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 px-3 py-2 text-[11px] text-slate-400">
          {data?.summary || `No Finnhub recommendation or insider MSPR data available for ${symbol}.`}
          {data?.error && <div className="text-rose-400/90 text-[10px] mt-0.5">{data.error}</div>}
        </div>
      ) : (
        <>
          {/* 4-Month Recommendation Drift Stacked Bars */}
          {data.recommendations.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-400">
                  Analyst Buy Share{" "}
                  <strong className="text-slate-100 tabular-nums">
                    {data.latest_buy_pct != null ? `${data.latest_buy_pct.toFixed(1)}%` : "—"}
                  </strong>{" "}
                  <span className="text-slate-500 tabular-nums">({data.total_analysts} analysts)</span>
                </span>
                {data.buy_pct_drift != null && (
                  <span
                    className={`font-bold tabular-nums ${
                      data.buy_pct_drift >= 4
                        ? "text-emerald-300"
                        : data.buy_pct_drift <= -4
                        ? "text-rose-300"
                        : "text-slate-400"
                    }`}
                  >
                    {data.buy_pct_drift >= 0 ? "+" : ""}
                    {data.buy_pct_drift.toFixed(1)}pp drift
                  </span>
                )}
              </div>

              <div className="space-y-1.5">
                {data.recommendations.map((m) => {
                  const buyPct = ((m.strong_buy + m.buy) / m.total) * 100;
                  const holdPct = (m.hold / m.total) * 100;
                  const sellPct = ((m.sell + m.strong_sell) / m.total) * 100;
                  return (
                    <div key={m.period} className="flex items-center gap-2 text-[10.5px]">
                      <span className="w-8 text-slate-500 tabular-nums shrink-0">{fmtShortMonth(m.period)}</span>
                      <div
                        className="flex-1 h-2.5 rounded-full overflow-hidden bg-slate-950 border border-slate-800/80 flex"
                        title={`${m.period}: ${m.strong_buy + m.buy} Buy · ${m.hold} Hold · ${m.sell + m.strong_sell} Sell (${m.total} total)`}
                      >
                        <div className="bg-emerald-400/85 h-full" style={{ width: `${buyPct}%` }} />
                        <div className="bg-amber-400/75 h-full" style={{ width: `${holdPct}%` }} />
                        <div className="bg-rose-400/85 h-full" style={{ width: `${sellPct}%` }} />
                      </div>
                      <span className="w-10 text-right font-semibold text-slate-300 tabular-nums shrink-0">
                        {m.buy_pct.toFixed(0)}%
                      </span>
                    </div>
                  );
                })}
              </div>
              <div className="flex items-center gap-3 text-[9.5px] text-slate-500 pt-0.5">
                <span className="inline-flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-emerald-400/85" /> Buy</span>
                <span className="inline-flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-amber-400/75" /> Hold</span>
                <span className="inline-flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-rose-400/85" /> Sell</span>
              </div>
            </div>
          )}

          {/* Insider Sentiment MSPR Strip */}
          {data.insider_sentiment.length > 0 && (
            <div className="rounded-lg bg-slate-950/70 border border-slate-800/90 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <div className="flex items-center gap-2">
                <Users className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                <span className="text-slate-400">Insider MSPR (3M Avg):</span>
                <strong
                  className={`tabular-nums ${
                    (data.avg_3m_mspr ?? 0) >= 15
                      ? "text-emerald-300"
                      : (data.avg_3m_mspr ?? 0) <= -15
                      ? "text-rose-300"
                      : "text-slate-200"
                  }`}
                >
                  {data.avg_3m_mspr != null ? `${data.avg_3m_mspr >= 0 ? "+" : ""}${data.avg_3m_mspr.toFixed(1)}` : "—"}
                </strong>
                <span className={`px-1.5 py-0.5 rounded-full border text-[9.5px] font-bold ${insiderBadgeCls(data.insider_stance)}`}>
                  {data.insider_stance}
                </span>
              </div>
              <span className="text-[10px] text-slate-500 tabular-nums">
                Net {fmtSharesSigned(data.net_share_change_3m)} shs
              </span>
            </div>
          )}

          <div className="space-y-0.5">
            <p className="text-[11px] text-slate-300 leading-snug">{data.summary}</p>
            <p className="text-[10px] text-slate-500">
              Orthogonal consensus &amp; insider context — does not alter Alpha&apos;s 4-pillar Composite Score.
            </p>
          </div>
          {data.error && <div className="text-[10px] text-amber-300/90">{data.error}</div>}
        </>
      )}
    </div>
  );
};
