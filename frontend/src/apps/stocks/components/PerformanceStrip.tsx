import React from "react";
import type { PerformanceMetrics } from "../types";

interface Props {
  performance?: PerformanceMetrics;
}

const WINDOWS: { key: keyof PerformanceMetrics; label: string }[] = [
  { key: "d1", label: "1D" },
  { key: "w1", label: "1W" },
  { key: "m1", label: "1M" },
  { key: "m3", label: "3M" },
  { key: "m6", label: "6M" },
  { key: "y1", label: "1Y" },
  { key: "ytd", label: "YTD" },
  { key: "y3", label: "3Y" },
];

export const PerformanceStrip: React.FC<Props> = ({ performance }) => {
  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
      <div className="px-5 py-3 border-b border-slate-800/90">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
          Performance
        </h2>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 divide-y sm:divide-y-0 sm:divide-x divide-slate-800/80">
        {WINDOWS.map(({ key, label }) => {
          const val = performance?.[key];
          const hasVal = val !== null && val !== undefined && !Number.isNaN(val);
          const isPos = hasVal && val >= 0;
          const formatted = hasVal
            ? `${val >= 0 ? "+" : ""}${(val * 100).toFixed(2)}%`
            : "—";

          return (
            <div key={key} className="py-4 px-2 text-center">
              <div className="text-xs font-semibold text-slate-400 mb-1.5">{label}</div>
              <div
                className={`text-base font-bold tabular-nums ${
                  !hasVal
                    ? "text-slate-500"
                    : isPos
                    ? "text-emerald-400"
                    : "text-rose-500"
                }`}
              >
                {formatted}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
};
