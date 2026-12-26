import React from "react";
import { Activity, MapPin, ShieldAlert } from "lucide-react";
import { alertBadgeStyle } from "../api";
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

  return (
    <div className="bg-[#0d1424] border border-amber-500/35 rounded-xl p-2.5 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-200">
          <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
          Cross-Stream Convergence ({alerts.length})
        </span>
        {baselinesTracked > 0 && (
          <span className="text-[10px] text-slate-500 tabular-nums">
            {baselinesTracked} rolling baselines
          </span>
        )}
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-2">
        {alerts.map((al) => (
          <div
            key={al.theater}
            className="rounded-lg bg-slate-950/75 border border-slate-800 px-3 py-2 flex flex-wrap items-start justify-between gap-2"
          >
            <div className="space-y-1 min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                <span className={`px-1.5 py-0.5 rounded border font-bold uppercase ${alertBadgeStyle(al.level)}`}>
                  {al.level}
                </span>
                <span className="font-semibold text-slate-100 text-xs">{al.theater_name}</span>
                <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-amber-200 font-mono">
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
    </div>
  );
};
