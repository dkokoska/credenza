import React from "react";
import { Target } from "lucide-react";
import type { AnalystTargets } from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

interface Props {
  targets?: AnalystTargets | null;
  currentPrice?: number | null;
  fairValuePrice?: number | null;
}

export const AnalystTargetsCard: React.FC<Props> = ({
  targets,
  currentPrice,
  fairValuePrice,
}) => {
  if (!targets) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
        <div className="flex items-center gap-2">
          <Target className="w-4 h-4 text-cyan-400" />
          <h3 className="text-sm font-semibold text-slate-100">Wall Street Analyst Targets</h3>
        </div>
        <div className="text-xs text-slate-500">
          No analyst price target consensus returned by Yahoo Finance for this ticker.
        </div>
      </div>
    );
  }

  const low = targets.target_low ?? targets.target_mean ?? 0;
  const high = targets.target_high ?? targets.target_mean ?? 0;
  const mean = targets.target_mean ?? targets.target_median;

  const allVals = [low, high, mean, currentPrice, fairValuePrice].filter(
    (v): v is number => v !== null && v !== undefined && v > 0
  );
  const minBound = allVals.length ? Math.min(...allVals) * 0.96 : 0;
  const maxBound = allVals.length ? Math.max(...allVals) * 1.04 : 100;
  const span = maxBound - minBound || 1;
  const pctPos = (v?: number | null) =>
    v !== null && v !== undefined && v > 0
      ? Math.max(2, Math.min(98, ((v - minBound) / span) * 100))
      : null;

  const lowPos = pctPos(targets.target_low);
  const highPos = pctPos(targets.target_high);
  const meanPos = pctPos(mean);
  const curPos = pctPos(currentPrice);
  const fvPos = pctPos(fairValuePrice);

  const up = (targets.upside_pct ?? 0) >= 0;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Target className="w-4 h-4 text-cyan-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Wall Street Analyst Targets</h3>
            <p className="text-[11px] text-slate-400">
              {targets.analyst_count ? `${targets.analyst_count} analysts` : "Consensus price targets"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {targets.recommendation && (
            <span className="px-2.5 py-0.5 rounded border border-cyan-500/40 bg-cyan-500/15 text-cyan-300 text-xs font-semibold">
              {targets.recommendation}
            </span>
          )}
          {targets.upside_pct !== null && targets.upside_pct !== undefined && (
            <span
              className={`text-sm font-bold tabular-nums ${
                up ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {fmtPct(targets.upside_pct, true)}
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-3 text-center">
        <div className="p-2.5 rounded-lg bg-slate-950 border border-slate-800">
          <div className="text-[10px] uppercase text-slate-500">Low Target</div>
          <div className="text-sm font-bold tabular-nums text-slate-300 mt-0.5">
            {fmtPrice(targets.target_low)}
          </div>
        </div>
        <div className="p-2.5 rounded-lg bg-slate-950 border border-cyan-500/30">
          <div className="text-[10px] uppercase text-cyan-400">Mean Target</div>
          <div className="text-sm font-bold tabular-nums text-cyan-300 mt-0.5">
            {fmtPrice(mean)}
          </div>
        </div>
        <div className="p-2.5 rounded-lg bg-slate-950 border border-slate-800">
          <div className="text-[10px] uppercase text-slate-500">High Target</div>
          <div className="text-sm font-bold tabular-nums text-emerald-300 mt-0.5">
            {fmtPrice(targets.target_high)}
          </div>
        </div>
      </div>

      {/* Range Bar */}
      <div className="pt-2 pb-1 space-y-2">
        <div className="relative h-2.5 bg-slate-800 rounded-full">
          {lowPos !== null && highPos !== null && (
            <div
              className="absolute top-0 bottom-0 rounded-full bg-slate-700"
              style={{ left: `${lowPos}%`, width: `${Math.max(2, highPos - lowPos)}%` }}
            />
          )}
          {meanPos !== null && (
            <div
              className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full bg-cyan-400 border-2 border-slate-950"
              style={{ left: `${meanPos}%` }}
              title={`Mean Target: ${fmtPrice(mean)}`}
            />
          )}
          {curPos !== null && (
            <div
              className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full bg-amber-400 border-2 border-slate-950"
              style={{ left: `${curPos}%` }}
              title={`Current Price: ${fmtPrice(currentPrice)}`}
            />
          )}
          {fvPos !== null && (
            <div
              className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full bg-emerald-400 border-2 border-slate-950"
              style={{ left: `${fvPos}%` }}
              title={`Your Fair Value: ${fmtPrice(fairValuePrice)}`}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-4 text-[10px] text-slate-400">
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-amber-400" /> Current ({fmtPrice(currentPrice)})
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-cyan-400" /> Mean ({fmtPrice(mean)})
          </span>
          {fairValuePrice && (
            <span className="inline-flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-emerald-400" /> Your Fair Value ({fmtPrice(fairValuePrice)})
            </span>
          )}
        </div>
      </div>
    </div>
  );
};
