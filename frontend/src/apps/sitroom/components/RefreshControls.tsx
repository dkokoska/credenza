import React from "react";
import { RefreshCw } from "lucide-react";
import { formatRelativeTime } from "../api";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  refresh: SitRoomRefreshHandle;
  fallbackUpdatedAt?: string | null;
  label?: string;
}

function stageLabel(stage?: string): string {
  switch (stage) {
    case "rss":
      return "Refreshing feeds…";
    case "market":
      return "Updating markets…";
    case "polymarket":
      return "Updating Polymarket…";
    case "gdelt":
      return "Warming GDELT…";
    default:
      return "Refreshing intel…";
  }
}

export const RefreshControls: React.FC<Props> = ({
  refresh,
  fallbackUpdatedAt,
  label = "Refresh Intel",
}) => {
  const { status, isRefreshing, autoRefresh, toggleAutoRefresh, triggerRefresh, error } = refresh;
  const updatedAt = status?.last_rss_at || fallbackUpdatedAt;
  const hasPartialFailures =
    !isRefreshing && status != null && status.feeds_total > 0 && status.feeds_failed > 0;

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      {isRefreshing ? (
        <span className="inline-flex items-center gap-1.5 text-[11px] text-cyan-300 font-medium">
          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
          {stageLabel(status?.stage)}
        </span>
      ) : updatedAt ? (
        <span className="text-[11px] text-slate-500">
          Intel {formatRelativeTime(updatedAt)}
        </span>
      ) : null}

      {hasPartialFailures && (
        <span
          title={`${status.feeds_failed} feed${status.feeds_failed === 1 ? "" : "s"} failed on last refresh — inspect health in OSINT News → Manage Feeds`}
          className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] font-medium text-amber-300 tabular-nums"
        >
          {status.feeds_ok}/{status.feeds_total} feeds
        </span>
      )}

      {!isRefreshing && error && (
        <span title={error} className="text-[11px] text-rose-400">
          Refresh error
        </span>
      )}

      <button
        type="button"
        onClick={toggleAutoRefresh}
        title="Toggle visibility-aware 5-minute background intel refresh"
        className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
          autoRefresh
            ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
            : "bg-slate-900 border-slate-800 text-slate-400"
        }`}
      >
        <span
          className={`w-1.5 h-1.5 rounded-full ${
            autoRefresh ? "bg-emerald-400 animate-pulse" : "bg-slate-500"
          }`}
        />
        {autoRefresh ? "Live: 5m" : "Paused"}
      </button>

      <button
        type="button"
        disabled={isRefreshing}
        onClick={() => void triggerRefresh({ includeGdelt: false, includeMarket: true })}
        title="Fetch fresh OSINT RSS dispatches and market proxies in the background"
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium disabled:opacity-50"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? "animate-spin" : ""}`} />
        {isRefreshing ? "Refreshing..." : label}
      </button>
    </div>
  );
};
