import React from "react";
import { AlertTriangle, CheckCircle2, Cpu, Loader2, Scale } from "lucide-react";
import type { DualJudgeReport } from "../types";

interface Props {
  report?: DualJudgeReport | null;
  modelUsed?: string | null;
  running: boolean;
  onRunDualJudge: () => void;
}

export const DualJudgeCard: React.FC<Props> = ({
  report,
  modelUsed,
  running,
  onRunDualJudge,
}) => {
  const isLocalInitial = Boolean(modelUsed && modelUsed.startsWith("local:"));

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Scale className="w-4 h-4 text-emerald-400" />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Dual-Judge Calibration (Local vs Gemini)
              </h3>
              {modelUsed && (
                <span
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono ${
                    isLocalInitial
                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      : "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                  }`}
                >
                  <Cpu className="w-2.5 h-2.5" />
                  {isLocalInitial ? modelUsed.replace(/^local:/, "Local: ") : modelUsed}
                </span>
              )}
            </div>
            <p className="text-[10px] text-slate-500">
              Cross-checks your loaded local model against Gemini Cloud and flags criteria differing by &gt;10%
            </p>
          </div>
        </div>

        <button
          type="button"
          disabled={running}
          onClick={onRunDualJudge}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-xs font-semibold text-emerald-300 disabled:opacity-50 transition"
        >
          {running ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Calibrating...
            </>
          ) : (
            <>
              <Scale className="w-3.5 h-3.5" />
              {report ? "Re-run Dual-Judge" : "Run Dual-Judge"}
            </>
          )}
        </button>
      </div>

      {report && (
        <div className="space-y-3 pt-1">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
              <div className="text-[10px] text-slate-500 uppercase">Local Model</div>
              <div className="font-bold text-emerald-300 tabular-nums mt-0.5">
                {report.local_overall_pct.toFixed(1)}%
              </div>
              <div className="text-[10px] text-slate-400 font-mono truncate">
                {report.local_model}
              </div>
            </div>

            <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
              <div className="text-[10px] text-slate-500 uppercase">Gemini Cloud</div>
              <div className="font-bold text-cyan-300 tabular-nums mt-0.5">
                {report.cloud_overall_pct.toFixed(1)}%
              </div>
              <div className="text-[10px] text-slate-400 font-mono truncate">
                {report.cloud_model}
              </div>
            </div>

            <div
              className={`border rounded-lg px-3 py-2 ${
                report.needs_review
                  ? "bg-amber-500/10 border-amber-500/35"
                  : "bg-emerald-500/10 border-emerald-500/30"
              }`}
            >
              <div className="text-[10px] uppercase text-slate-400">Alignment Status</div>
              <div className="flex items-center gap-1.5 font-bold mt-0.5">
                {report.needs_review ? (
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-300 shrink-0" />
                ) : (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300 shrink-0" />
                )}
                <span className={report.needs_review ? "text-amber-300" : "text-emerald-300"}>
                  {report.overall_diff_pct.toFixed(1)}% gap ·{" "}
                  {report.needs_review
                    ? `${report.flagged_count} criterion flag${report.flagged_count === 1 ? "" : "s"}`
                    : "Aligned"}
                </span>
              </div>
            </div>
          </div>

          {report.criteria_diffs.length > 0 && (
            <div className="space-y-2">
              {report.criteria_diffs.map((cd) => (
                <div
                  key={cd.name}
                  className={`rounded-lg border px-3 py-2 text-xs space-y-1 ${
                    cd.flagged
                      ? "bg-amber-500/10 border-amber-500/35"
                      : "bg-slate-950/50 border-slate-800"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-200">{cd.name}</span>
                      {cd.flagged && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-[10px] font-semibold text-amber-300">
                          &gt;10% Divergence ({cd.diff_pct.toFixed(1)}%)
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-3 text-[11px] font-mono tabular-nums">
                      <span className="text-emerald-300">
                        Local: {cd.local_score}/{cd.max_points}
                      </span>
                      <span className="text-cyan-300">
                        Cloud: {cd.cloud_score}/{cd.max_points}
                      </span>
                      <span className={cd.flagged ? "text-amber-300 font-bold" : "text-slate-400"}>
                        Δ {cd.diff_pct.toFixed(1)}%
                      </span>
                    </div>
                  </div>
                  {(cd.local_feedback || cd.cloud_feedback) && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px] text-slate-400 pt-0.5">
                      {cd.local_feedback && (
                        <div>
                          <span className="text-emerald-400/90 font-medium">Local: </span>
                          {cd.local_feedback}
                        </div>
                      )}
                      {cd.cloud_feedback && (
                        <div>
                          <span className="text-cyan-400/90 font-medium">Cloud: </span>
                          {cd.cloud_feedback}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
