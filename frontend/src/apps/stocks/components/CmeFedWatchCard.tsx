import React, { useState } from "react";
import { ExternalLink, Landmark, Loader2, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { AlexandriaBudgetStatus, CmeFedWatchData } from "../types";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  initialData?: CmeFedWatchData | null;
  onUpdated?: (data: CmeFedWatchData) => void;
}

function fmtBps(bps: string): string {
  const parts = String(bps || "").split("-");
  if (parts.length !== 2) return bps;
  const lo = Number(parts[0]) / 100;
  const hi = Number(parts[1]) / 100;
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return bps;
  return `${lo.toFixed(2)}%–${hi.toFixed(2)}%`;
}

function fmtPct(v?: number | null): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${v.toFixed(1)}%`;
}

export const CmeFedWatchCard: React.FC<Props> = ({ initialData = null, onUpdated }) => {
  const [fedwatch, setFedwatch] = useState<CmeFedWatchData | null>(initialData);
  const [budget, setBudget] = useState<AlexandriaBudgetStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeData = fedwatch ?? initialData;

  const handleRefresh = async (force: boolean) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getFedWatch(force);
      if (res.budget) setBudget(res.budget);
      if (res.fedwatch) {
        setFedwatch(res.fedwatch);
        onUpdated?.(res.fedwatch);
      }
      if (!res.ok && res.error) {
        setError(res.error);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch CME FedWatch.");
    } finally {
      setLoading(false);
    }
  };

  const sel = activeData?.selected_meeting;
  const ease = sel?.probabilities_pct.ease ?? 0;
  const hold = sel?.probabilities_pct.no_change ?? 0;
  const hike = sel?.probabilities_pct.hike ?? 0;
  const total = Math.max(1, ease + hold + hike);

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Landmark className="w-4 h-4 text-amber-400 shrink-0" />
          <div className="min-w-0">
            <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
              <InfoTooltip term="cme_fedwatch" showIcon>
                CME Group FedWatch · FOMC Rate Probabilities
              </InfoTooltip>
            </div>
            <div className="text-[11px] text-slate-400 truncate">
              {activeData
                ? `Next meeting: ${sel?.meeting_date || "—"} (${sel?.contract || "ZQ"}) · Target ${fmtBps(
                    sel?.current_target_range_bps || ""
                  )} · As of ${activeData.data_as_of || activeData.fetched_at || "recent"}`
                : "Futures-implied ease / hold / hike odds via Firecrawl Alexandria (6h cache)"}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {budget && (
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-400 tabular-nums">
              {budget.daily_used}/{budget.daily_cap} cr today
            </span>
          )}
          {activeData?.source_url && (
            <a
              href={activeData.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-700/80 bg-slate-900/70 text-[10.5px] text-slate-300 hover:text-amber-200 transition"
              title="Open CME FedWatch Tool"
            >
              <ExternalLink className="w-3 h-3" />
              CME
            </a>
          )}
          <button
            type="button"
            disabled={loading}
            onClick={() => void handleRefresh(Boolean(activeData))}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-amber-500/40 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 text-[11px] font-semibold disabled:opacity-50 transition"
          >
            {loading ? (
              <Loader2 className="w-3 h-3 animate-spin" />
            ) : (
              <RefreshCw className="w-3 h-3" />
            )}
            {activeData ? "Refresh (5 cr)" : "Load FedWatch (5 cr)"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3 py-1.5 text-xs text-rose-200">
          {error}
        </div>
      )}

      {activeData && sel && (
        <div className="space-y-3">
          {/* 3-segment Ease / Hold / Hike probability bar */}
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs tabular-nums">
              <span className="text-emerald-300 font-semibold">Ease: {ease.toFixed(1)}%</span>
              <span className="text-slate-200 font-semibold">No Change: {hold.toFixed(1)}%</span>
              <span className="text-rose-300 font-semibold">Hike: {hike.toFixed(1)}%</span>
            </div>
            <div className="h-2.5 w-full rounded-full overflow-hidden bg-slate-950 border border-slate-800 flex">
              {ease > 0 && (
                <div
                  style={{ width: `${(ease / total) * 100}%` }}
                  className="bg-emerald-500/80 transition-all"
                  title={`Ease ${ease.toFixed(1)}%`}
                />
              )}
              {hold > 0 && (
                <div
                  style={{ width: `${(hold / total) * 100}%` }}
                  className="bg-slate-400/75 transition-all"
                  title={`No Change ${hold.toFixed(1)}%`}
                />
              )}
              {hike > 0 && (
                <div
                  style={{ width: `${(hike / total) * 100}%` }}
                  className="bg-rose-500/80 transition-all"
                  title={`Hike ${hike.toFixed(1)}%`}
                />
              )}
            </div>
          </div>

          {/* Target-rate probability breakdown */}
          {sel.target_rates.length > 0 && (
            <div className="overflow-x-auto rounded-lg border border-slate-800/90 bg-slate-950/60">
              <table className="w-full text-[11px] tabular-nums">
                <thead className="text-slate-400 border-b border-slate-800/90">
                  <tr>
                    <th className="text-left px-3 py-1.5 font-semibold">Target Range</th>
                    <th className="text-right px-2.5 py-1.5 font-semibold">Now</th>
                    <th className="text-right px-2.5 py-1.5 font-semibold">1D Ago</th>
                    <th className="text-right px-2.5 py-1.5 font-semibold">1W Ago</th>
                    <th className="text-right px-2.5 py-1.5 font-semibold">1M Ago</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {sel.target_rates.map((r) => (
                    <tr
                      key={r.range_bps}
                      className={r.current ? "bg-amber-500/10 text-amber-100" : "text-slate-300"}
                    >
                      <td className="px-3 py-1.5 font-medium">
                        {fmtBps(r.range_bps)}
                        {r.current && (
                          <span className="ml-1.5 px-1 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-[9px] font-bold uppercase text-amber-200">
                            Current
                          </span>
                        )}
                      </td>
                      <td className="text-right px-2.5 py-1.5 font-bold text-white">
                        {fmtPct(r.now_pct)}
                      </td>
                      <td className="text-right px-2.5 py-1.5 text-slate-400">
                        {fmtPct(r.one_day_pct)}
                      </td>
                      <td className="text-right px-2.5 py-1.5 text-slate-400">
                        {fmtPct(r.one_week_pct)}
                      </td>
                      <td className="text-right px-2.5 py-1.5 text-slate-400">
                        {fmtPct(r.one_month_pct)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Upcoming FOMC meeting pills */}
          {activeData.meetings.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
              <span className="uppercase tracking-wider font-semibold text-slate-500 mr-1">
                FOMC Slate:
              </span>
              {activeData.meetings.slice(0, 7).map((m) => (
                <span
                  key={m.meeting_date}
                  className={`px-2 py-0.5 rounded border tabular-nums ${
                    m.selected
                      ? "bg-amber-500/20 border-amber-400/50 text-amber-200 font-bold"
                      : "bg-slate-950/70 border-slate-800 text-slate-400"
                  }`}
                >
                  {m.label || m.meeting_date}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
