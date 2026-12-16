import React, { useState } from "react";
import { Activity, ExternalLink } from "lucide-react";
import { THEATER_LABELS, formatUsdCompact } from "../api";
import type { PredictionMarketItem } from "../types";

interface Props {
  title: string;
  subtitle?: string;
  markets: PredictionMarketItem[];
  movers?: PredictionMarketItem[];
  showTheaterTag?: boolean;
  degraded?: boolean;
  emptyText?: string;
}

export const PredictionMarketsPanel: React.FC<Props> = ({
  title,
  subtitle,
  markets,
  movers,
  showTheaterTag = false,
  degraded = false,
  emptyText = "No active Polymarket contracts matched yet.",
}) => {
  const hasMovers = Boolean(movers && movers.length > 0);
  const [tab, setTab] = useState<"volume" | "movers">("volume");
  const [sourceFilter, setSourceFilter] = useState<"all" | "polymarket" | "kalshi">("all");
  const hasKalshi = markets.some((m) => (m.source || "").toLowerCase() === "kalshi") ||
    Boolean(movers?.some((m) => (m.source || "").toLowerCase() === "kalshi"));
  const hasPolymarket = markets.some((m) => (m.source || "polymarket").toLowerCase() === "polymarket") ||
    Boolean(movers?.some((m) => (m.source || "polymarket").toLowerCase() === "polymarket"));
  const baseList = tab === "movers" && hasMovers ? movers! : markets;
  const displayed =
    sourceFilter === "all"
      ? baseList
      : baseList.filter((m) => (m.source || "polymarket").toLowerCase() === sourceFilter);

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-violet-400" />
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                {title}
              </h3>
              {degraded && (
                <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] text-amber-300">
                  Cached
                </span>
              )}
            </div>
            {subtitle && <p className="text-[11px] text-slate-500">{subtitle}</p>}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {hasKalshi && hasPolymarket && (
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/80 p-0.5 text-[11px]">
              {(
                [
                  ["all", "All"],
                  ["polymarket", "Polymarket"],
                  ["kalshi", "Kalshi"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setSourceFilter(id)}
                  className={`px-2 py-1 rounded-md font-medium transition ${
                    sourceFilter === id ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          )}

          {hasMovers && (
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/80 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setTab("volume")}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  tab === "volume" ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Top Volume
              </button>
              <button
                type="button"
                onClick={() => setTab("movers")}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  tab === "movers" ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                24h Movers
              </button>
            </div>
          )}
        </div>
      </div>

      {displayed.length === 0 ? (
        <div className="text-xs text-slate-500 bg-slate-900/50 border border-slate-800/80 rounded-lg p-3.5">
          {emptyText}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {displayed.map((m) => {
            const delta = m.change_24h_pts;
            const hasDelta = delta != null && Math.abs(delta) >= 0.1;
            const deltaClass =
              delta != null && delta > 0
                ? "text-rose-300 bg-rose-500/15 border-rose-500/35"
                : delta != null && delta < 0
                ? "text-emerald-300 bg-emerald-500/15 border-emerald-500/35"
                : "text-slate-400 bg-slate-800 border-slate-700";

            return (
              <a
                key={m.id}
                href={m.url}
                target="_blank"
                rel="noreferrer"
                className="group bg-slate-900/65 hover:bg-slate-900 border border-slate-800 hover:border-violet-500/40 rounded-lg p-3 flex flex-col justify-between gap-2.5 transition"
              >
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span
                      className={`px-1.5 py-0.5 rounded border font-semibold ${
                        (m.source || "").toLowerCase() === "kalshi"
                          ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                          : "bg-violet-500/15 border-violet-500/35 text-violet-300"
                      }`}
                    >
                      {m.source || "Polymarket"}
                    </span>
                    {showTheaterTag && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                        {THEATER_LABELS[m.theater] || m.theater}
                      </span>
                    )}
                    {m.outcome_label && (
                      <span className="px-1.5 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-violet-200 font-medium">
                        {m.outcome_label}
                      </span>
                    )}
                    <ExternalLink className="w-3 h-3 text-slate-500 group-hover:text-violet-300 ml-auto shrink-0" />
                  </div>
                  <div className="text-xs font-medium text-slate-100 leading-snug line-clamp-2">
                    {m.title}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-baseline justify-between gap-2">
                    <div className="flex items-baseline gap-1.5">
                      <span className="text-lg font-bold tabular-nums text-violet-200">
                        {m.yes_prob.toFixed(0)}%
                      </span>
                      <span className="text-[10px] uppercase tracking-wider text-slate-500">Yes</span>
                    </div>
                    {hasDelta && delta != null && (
                      <span
                        className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${deltaClass}`}
                      >
                        {delta > 0 ? "+" : ""}
                        {delta.toFixed(1)} pts 24h
                      </span>
                    )}
                  </div>

                  <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-violet-500 to-cyan-400 rounded-full"
                      style={{ width: `${Math.max(2, Math.min(100, m.yes_prob))}%` }}
                    />
                  </div>

                  <div className="flex items-center justify-between text-[10px] text-slate-500 tabular-nums">
                    <span>24h Vol: {formatUsdCompact(m.volume_24h)}</span>
                    <span>Total: {formatUsdCompact(m.total_volume)}</span>
                  </div>
                </div>
              </a>
            );
          })}
        </div>
      )}
    </div>
  );
};
