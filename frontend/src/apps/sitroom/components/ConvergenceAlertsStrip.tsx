import React, { useState } from "react";
import { Activity, MapPin, ShieldAlert } from "lucide-react";
import { statusDotClass, statusTextClass } from "../api";
import type { ConvergenceAlert } from "../types";
import { PinToCaseButton } from "./PinToCaseButton";

interface Props {
  alerts: ConvergenceAlert[];
  onLocateTheater?: (theaterId: string) => void;
  showEmpty?: boolean;
  baselinesTracked?: number;
}

export const ConvergenceAlertsStrip: React.FC<Props> = ({
  alerts,
  onLocateTheater,
  showEmpty = false,
  baselinesTracked = 0,
}) => {
  const [showElevated, setShowElevated] = useState(false);

  if (alerts.length === 0) {
    if (!showEmpty) return null;
    return (
      <div className="px-3 py-1.5 rounded-xl bg-[#0d1424] border border-slate-800/80 text-[11px] text-slate-400 flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5">
          <Activity className="w-3.5 h-3.5 text-emerald-400" />
          Cross-Stream Convergence: nominal across monitored theaters
        </span>
        {baselinesTracked > 0 && (
          <span className="text-[10px] text-slate-500 tabular-nums">
            {baselinesTracked} Welford baselines
          </span>
        )}
      </div>
    );
  }

  const priorityAlerts = alerts.filter((a) => a.level === "CRITICAL" || a.level === "HIGH");
  const elevatedAlerts = alerts.filter((a) => a.level !== "CRITICAL" && a.level !== "HIGH");
  const visibleAlerts = showElevated ? alerts : priorityAlerts;

  const hasCritical = priorityAlerts.some((a) => a.level === "CRITICAL");
  const hasHigh = priorityAlerts.some((a) => a.level === "HIGH");
  const leftAccentCls = hasCritical
    ? "border-l-2 border-l-rose-500/70"
    : hasHigh
    ? "border-l-2 border-l-amber-500/60"
    : "";
  const iconCls = hasCritical
    ? "text-rose-400"
    : hasHigh
    ? "text-amber-400"
    : "text-sky-400";

  return (
    <div className={`bg-[#0d1424] border border-slate-800 ${leftAccentCls} rounded-xl p-2.5 space-y-2`}>
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-200">
            <ShieldAlert className={`w-3.5 h-3.5 ${iconCls}`} />
            Cross-Stream Convergence
            {priorityAlerts.length > 0 ? ` (${priorityAlerts.length})` : ""}
          </span>
          {priorityAlerts.length === 0 && !showElevated && (
            <span className="text-[11px] text-slate-500">
              No high/critical multi-stream spikes
            </span>
          )}
          {elevatedAlerts.length > 0 && (
            <button
              type="button"
              onClick={() => setShowElevated((v) => !v)}
              className="px-2 py-0.5 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700/80 text-[10px] font-medium text-slate-300 transition"
            >
              {showElevated ? "Hide elevated" : `+${elevatedAlerts.length} elevated`}
            </button>
          )}
        </div>
        {baselinesTracked > 0 && (
          <span className="text-[10px] text-slate-500 tabular-nums">
            {baselinesTracked} rolling baselines
          </span>
        )}
      </div>
      {visibleAlerts.length > 0 && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-2">
          {visibleAlerts.map((al) => (
            <div
              key={al.theater}
              className="rounded-lg bg-slate-950/75 border border-slate-800 px-3 py-2 flex flex-wrap items-start justify-between gap-2"
            >
              <div className="space-y-1 min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 text-[10px]">
                  <span
                    className={`inline-flex items-center gap-1 font-bold uppercase ${statusTextClass(
                      al.level
                    )}`}
                  >
                    <span className={`w-1.5 h-1.5 rounded-full ${statusDotClass(al.level)}`} />
                    {al.level}
                  </span>
                  <span className="font-semibold text-slate-100 text-xs">{al.theater_name}</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-slate-300 font-mono">
                    {al.stream_count} streams · {al.score}
                  </span>
                </div>
                <div className="flex flex-wrap gap-1">
                  {al.signals.map((sig) => (
                    <span
                      key={sig.stream}
                      className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-[10px] text-slate-300 tabular-nums"
                    >
                      <strong className="text-slate-100">{sig.label}</strong> {sig.detail}
                    </span>
                  ))}
                </div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {onLocateTheater && (
                  <button
                    type="button"
                    onClick={() => onLocateTheater(al.theater)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[10px] text-cyan-300 font-medium"
                  >
                    <MapPin className="w-3 h-3" />
                    Map
                  </button>
                )}
                <PinToCaseButton
                  compact
                  item={{
                    item_type: "convergence",
                    title: al.headline,
                    subtitle: al.signals.map((s) => `${s.label} ${s.detail}`).join(" · "),
                    source: "Convergence Engine",
                    theater: al.theater,
                    severity: al.level.toLowerCase(),
                    occurred_at: al.detected_at,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
