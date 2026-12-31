import React from "react";
import { Calendar, ExternalLink, Newspaper } from "lucide-react";
import {
  Bar,
  BarChart,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { CatalystsResponse } from "../types";
import { isKnownNewsPublisher, publisherBadgeStyle } from "../utils/format";

interface Props {
  catalysts: CatalystsResponse | null;
  loading: boolean;
}

export function daysUntil(dateStr?: string | null): number | null {
  if (!dateStr) return null;
  const target = new Date(`${dateStr}T00:00:00`);
  if (Number.isNaN(target.getTime())) return null;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((target.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
}

export const CatalystsPanel: React.FC<Props> = ({ catalysts, loading }) => {
  if (loading && !catalysts) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 text-xs text-slate-400">
        Loading earnings calendar, EPS surprises, and recent headlines...
      </div>
    );
  }

  const days = daysUntil(catalysts?.next_earnings_date);
  const urgent = days !== null && days >= 0 && days <= 14;
  const history = catalysts?.earnings_history ?? [];
  const news = catalysts?.news ?? [];

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
      {/* Earnings Calendar & EPS History */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Calendar className="w-4 h-4 text-cyan-400" />
            <div>
              <h3 className="text-sm font-semibold text-slate-100">Earnings Calendar & EPS Surprises</h3>
              <p className="text-[11px] text-slate-400">Upcoming report date & historical quarterly beats/misses</p>
            </div>
          </div>

          {catalysts?.next_earnings_date ? (
            <span
              className={`px-2.5 py-1 rounded-md border text-xs font-semibold tabular-nums ${
                urgent
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                  : "bg-slate-800 border-slate-700 text-slate-200"
              }`}
            >
              Next: {catalysts.next_earnings_date}
              {days !== null && days >= 0 ? ` (${days}d)` : ""}
            </span>
          ) : (
            <span className="text-xs text-slate-500">Next earnings date N/A</span>
          )}
        </div>

        {history.length > 0 ? (
          <>
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={history} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <XAxis dataKey="quarter" stroke="#64748b" fontSize={10} />
                  <YAxis stroke="#64748b" fontSize={10} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid #334155",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "11px" }} />
                  <Bar dataKey="eps_estimate" name="EPS Estimate" fill="#64748b" radius={[3, 3, 0, 0]} />
                  <Bar dataKey="eps_actual" name="EPS Actual" fill="#10b981" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="flex flex-wrap gap-2">
              {history.map((q) => {
                const surp = q.surprise_pct;
                const beat = (surp ?? 0) >= 0;
                return (
                  <div
                    key={q.quarter}
                    className="px-2.5 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11px] tabular-nums"
                  >
                    <span className="text-slate-400 mr-1.5">{q.quarter}:</span>
                    <span className={beat ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                      {surp !== null && surp !== undefined
                        ? `${beat ? "+" : ""}${(surp * 100).toFixed(1)}%`
                        : "—"}
                    </span>
                  </div>
                );
              })}
            </div>
          </>
        ) : (
          <div className="py-10 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
            No quarterly EPS surprise history returned by Yahoo Finance for this symbol.
          </div>
        )}
      </div>

      {/* Live News Feed */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex items-center gap-2">
          <Newspaper className="w-4 h-4 text-cyan-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Latest Ticker Headlines</h3>
            <p className="text-[11px] text-slate-400">Ticker-matched WSJ, Seeking Alpha, CNBC, MarketWatch, FT, SEC & Yahoo news</p>
          </div>
        </div>

        {news.length > 0 ? (
          <div className="divide-y divide-slate-800/70 max-h-64 overflow-y-auto pr-1">
            {news.map((item, idx) => (
              <a
                key={`${item.link}-${idx}`}
                href={item.link}
                target="_blank"
                rel="noopener noreferrer"
                className="block py-2.5 hover:bg-slate-800/40 px-2 rounded-md transition group"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="text-xs font-medium text-slate-200 group-hover:text-cyan-300 leading-snug">
                    {item.title}
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 shrink-0 mt-0.5" />
                </div>
                <div className="flex items-center gap-2 text-[10px] text-slate-500 mt-1">
                  {isKnownNewsPublisher(item.publisher) ? (
                    <span
                      className={`px-1.5 py-0.5 rounded border font-bold tracking-wide ${publisherBadgeStyle(
                        item.publisher
                      )}`}
                    >
                      {item.publisher}
                    </span>
                  ) : (
                    <span className="font-medium text-slate-400">{item.publisher}</span>
                  )}
                  {item.published_at && (
                    <>
                      <span>•</span>
                      <span>{new Date(item.published_at).toLocaleString()}</span>
                    </>
                  )}
                </div>
              </a>
            ))}
          </div>
        ) : (
          <div className="py-10 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
            No recent headlines available for this ticker.
          </div>
        )}
      </div>
    </div>
  );
};
