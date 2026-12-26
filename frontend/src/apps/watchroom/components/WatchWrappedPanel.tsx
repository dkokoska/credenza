import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Award, DollarSign, Loader2, Tv, X } from "lucide-react";
import { watchroomApi } from "../api";
import type { WatchWrappedResponse } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onSubscriptionsChanged?: () => void;
}

export const WatchWrappedPanel: React.FC<Props> = ({ open, onClose, onSubscriptionsChanged }) => {
  const [data, setData] = useState<WatchWrappedResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [editingCost, setEditingCost] = useState<Record<string, string>>({});
  const [savingId, setSavingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await watchroomApi.getWatchWrapped();
      setData(res);
      const nextCosts: Record<string, string> = {};
      for (const s of res.by_service) {
        nextCosts[s.service_id] = s.monthly_cost > 0 ? String(s.monthly_cost) : "";
      }
      setEditingCost(nextCosts);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  if (!open) return null;

  const saveCost = async (serviceId: string) => {
    const raw = (editingCost[serviceId] || "").trim();
    const num = raw === "" ? 0 : Number(raw);
    if (!Number.isFinite(num) || num < 0) return;
    setSavingId(serviceId);
    try {
      await watchroomApi.toggleSubscription(serviceId, undefined, num);
      onSubscriptionsChanged?.();
      await load();
    } finally {
      setSavingId(null);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-3"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-3xl max-h-[85vh] rounded-2xl border border-slate-700 bg-[#0b1120] flex flex-col overflow-hidden shadow-2xl">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Award className="w-4 h-4 text-violet-400" />
            <h2 className="text-sm font-bold text-slate-100">Watch Wrapped &amp; Subscription Value</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
          {loading || !data ? (
            <div className="py-16 text-center text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin inline mr-2" />
              Computing watch stats…
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Watched</div>
                  <div className="text-lg font-bold text-emerald-300 tabular-nums mt-0.5">{data.watched_count}</div>
                  <div className="text-[10px] text-slate-500">{data.total_episodes_watched} episodes</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">In Progress</div>
                  <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">{data.watching_count}</div>
                  <div className="text-[10px] text-slate-500">{data.want_count} queued</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Avg Rating</div>
                  <div className="text-lg font-bold text-amber-300 tabular-nums mt-0.5">
                    {data.avg_user_rating != null ? data.avg_user_rating.toFixed(1) : "—"}
                  </div>
                  <div className="text-[10px] text-slate-500">{data.movies_count}M · {data.series_count}TV</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Monthly Spend</div>
                  <div className="text-lg font-bold text-violet-300 tabular-nums mt-0.5">
                    ${data.total_monthly_spend.toFixed(2)}
                  </div>
                  <div className="text-[10px] text-slate-500">${(data.total_monthly_spend * 12).toFixed(0)}/yr</div>
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3.5 space-y-2.5">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-200">
                  <DollarSign className="w-3.5 h-3.5 text-emerald-400" />
                  Streaming Services &amp; Cost / Watched
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px] text-left">
                    <thead>
                      <tr className="text-slate-500 border-b border-slate-800">
                        <th className="py-1.5 pr-2">Service</th>
                        <th className="py-1.5 pr-2 text-right">$/mo</th>
                        <th className="py-1.5 pr-2 text-right">Watched</th>
                        <th className="py-1.5 pr-2 text-right">Active</th>
                        <th className="py-1.5 text-right">$/Watched</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {data.by_service.map((s) => (
                        <tr key={s.service_id}>
                          <td className="py-2 pr-2 font-medium text-slate-200 flex items-center gap-1.5">
                            <Tv className="w-3 h-3 text-slate-500" />
                            <span className={s.enabled ? "" : "line-through text-slate-500"}>{s.name}</span>
                            {s.underused && (
                              <span
                                title="Paid & active with 0 watched or in-progress titles"
                                className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[9.5px] text-amber-300 font-semibold"
                              >
                                <AlertTriangle className="w-2.5 h-2.5" />
                                Underused
                              </span>
                            )}
                          </td>
                          <td className="py-1.5 pr-2 text-right">
                            <div className="inline-flex items-center gap-1">
                              <input
                                type="number"
                                min={0}
                                step="0.50"
                                value={editingCost[s.service_id] ?? ""}
                                placeholder="0"
                                onChange={(e) =>
                                  setEditingCost((prev) => ({ ...prev, [s.service_id]: e.target.value }))
                                }
                                onBlur={() => void saveCost(s.service_id)}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter") void saveCost(s.service_id);
                                }}
                                className="w-16 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-right tabular-nums text-slate-100"
                              />
                              {savingId === s.service_id && <Loader2 className="w-3 h-3 animate-spin text-slate-400" />}
                            </div>
                          </td>
                          <td className="py-2 pr-2 text-right tabular-nums text-emerald-300">{s.watched_count}</td>
                          <td className="py-2 pr-2 text-right tabular-nums text-cyan-300">{s.active_count}</td>
                          <td className="py-2 text-right tabular-nums font-semibold text-slate-200">
                            {s.cost_per_watched != null ? `$${s.cost_per_watched.toFixed(2)}` : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {data.top_rated.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Top Rated</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {data.top_rated.map((t) => (
                      <div key={t.id} className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 flex items-center justify-between gap-2">
                        <span className="truncate font-semibold text-slate-200">{t.title}</span>
                        <span className="text-amber-300 font-bold tabular-nums shrink-0">★ {t.rating}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
