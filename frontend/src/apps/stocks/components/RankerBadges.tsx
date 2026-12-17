import React from "react";
import { Clock, Cloud, Cpu } from "lucide-react";
import type { PreBuyAiRankItem, PreBuyAiRankResponse } from "../types";

export const PREBUY_RANKER_EVENT = "credenza:prebuy-ranker-updated";
export const INCLUDE_PORTFOLIO_STORAGE_KEY = "alpha_prebuy_ranker_include_portfolio";

export function readIncludePortfolioPref(): boolean {
  try {
    return localStorage.getItem(INCLUDE_PORTFOLIO_STORAGE_KEY) !== "false";
  } catch {
    return true;
  }
}

export function isLocalModelName(modelUsed?: string | null): boolean {
  const m = (modelUsed || "").toLowerCase();
  return m.startsWith("local") || m.includes("gemma");
}

export function rankerActionBadgeCls(action: string): string {
  if (action === "Buy Now") return "bg-emerald-500/20 border-emerald-500/45 text-emerald-300";
  if (action === "Add to Position") return "bg-violet-500/20 border-violet-500/45 text-violet-200";
  if (action === "Starter Position") return "bg-cyan-500/20 border-cyan-500/45 text-cyan-300";
  if (action === "Wait for Pullback") return "bg-amber-500/20 border-amber-500/45 text-amber-300";
  return "bg-rose-500/20 border-rose-500/45 text-rose-300";
}

export function shortRankerAction(action?: string | null): string {
  switch (action) {
    case "Buy Now":
      return "Buy";
    case "Add to Position":
      return "Add";
    case "Starter Position":
      return "Starter";
    case "Wait for Pullback":
      return "Wait";
    case "Hold Off / Risk":
      return "Hold Off";
    default:
      return action || "";
  }
}

export function formatRankerTimestamp(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const now = new Date();
  const sameDay =
    dt.getFullYear() === now.getFullYear() &&
    dt.getMonth() === now.getMonth() &&
    dt.getDate() === now.getDate();
  const timeStr = dt.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (sameDay) return timeStr;
  const dateStr = dt.toLocaleDateString([], { month: "short", day: "numeric" });
  return `${dateStr} · ${timeStr}`;
}

export const RankerFreshnessBadges: React.FC<{
  ranker: PreBuyAiRankResponse;
  showDeskRegime?: boolean;
}> = ({ ranker, showDeskRegime = true }) => {
  const local = isLocalModelName(ranker.model_used);
  const ts = formatRankerTimestamp(ranker.generated_at);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span
        title={`Generated with ${ranker.model_used}`}
        className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-semibold ${
          local
            ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
            : "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
        }`}
      >
        {local ? <Cpu className="w-2.5 h-2.5" /> : <Cloud className="w-2.5 h-2.5" />}
        {local ? "Local" : "Cloud"}
      </span>
      {ts && (
        <span className="inline-flex items-center gap-1 text-[10.5px] text-slate-400 tabular-nums">
          <Clock className="w-3 h-3 text-slate-500" />
          {ts}
        </span>
      )}
      {showDeskRegime && ranker.brief_regime && (
        <span
          title="Anchored to today's AI Desk Brief regime"
          className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-[10px] text-slate-300"
        >
          Desk: {ranker.brief_regime}
        </span>
      )}
    </div>
  );
};

export const RankerDeltaBadges: React.FC<{ pick: PreBuyAiRankItem }> = ({ pick }) => {
  const hasRankShift = pick.rank_delta != null && pick.rank_delta !== 0;
  const hasActionShift = Boolean(pick.action_changed && pick.prev_action);
  if (!pick.is_new_pick && !hasRankShift && !hasActionShift) return null;

  return (
    <div className="flex flex-wrap items-center gap-1">
      {pick.is_new_pick && (
        <span
          title="Newly added to ranked queue since previous run"
          className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-[9.5px] font-bold uppercase tracking-wide text-cyan-200"
        >
          NEW
        </span>
      )}
      {hasRankShift && (
        <span
          title={`Previous rank #${pick.prev_rank}`}
          className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold tabular-nums ${
            (pick.rank_delta ?? 0) > 0
              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
              : "bg-amber-500/15 border-amber-500/35 text-amber-300"
          }`}
        >
          {(pick.rank_delta ?? 0) > 0 ? `↑${pick.rank_delta}` : `↓${Math.abs(pick.rank_delta ?? 0)}`}
        </span>
      )}
      {hasActionShift && (
        <span
          title={`Action shifted from ${pick.prev_action} to ${pick.action}`}
          className="px-1.5 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-[9.5px] font-semibold text-indigo-200 whitespace-nowrap"
        >
          {shortRankerAction(pick.prev_action)} → {shortRankerAction(pick.action)}
        </span>
      )}
    </div>
  );
};
