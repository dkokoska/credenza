import React, { useMemo, useState } from "react";
import { Layers, X } from "lucide-react";
import type { MarketAssetItem } from "../types";
import { fmtPrice } from "../utils/format";

interface Props {
  sectors: MarketAssetItem[];
  selectedSector?: string | null;
  onSelectSector?: (sector: string | null) => void;
}

type Horizon = "1D" | "1W" | "1M";

function tileClasses(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) {
    return "bg-slate-900/80 border-slate-800 text-slate-300";
  }
  const pct = val * 100;
  if (pct >= 2.0) return "bg-emerald-500/30 border-emerald-500/60 text-emerald-100";
  if (pct >= 0.6) return "bg-emerald-500/20 border-emerald-500/40 text-emerald-200";
  if (pct >= 0.0) return "bg-emerald-500/10 border-emerald-500/25 text-emerald-300";
  if (pct > -0.6) return "bg-rose-500/10 border-rose-500/25 text-rose-300";
  if (pct > -2.0) return "bg-rose-500/20 border-rose-500/40 text-rose-200";
  return "bg-rose-500/30 border-rose-500/60 text-rose-100";
}

export const SectorHeatmap: React.FC<Props> = ({
  sectors,
  selectedSector,
  onSelectSector,
}) => {
  const [horizon, setHorizon] = useState<Horizon>("1D");

  const getMetric = (s: MarketAssetItem): number | null | undefined => {
    if (horizon === "1D") return s.change_pct;
    if (horizon === "1W") return s.perf_1w;
    return s.perf_1m;
  };

  const sorted = useMemo(() => {
    return [...sectors].sort((a, b) => (getMetric(b) ?? -999) - (getMetric(a) ?? -999));
  }, [sectors, horizon]);

  if (sectors.length === 0) return null;

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Layers className="w-4 h-4 text-cyan-400" />
          <div>
            <h2 className="text-sm font-bold text-slate-100">S&amp;P 500 Sector Rotation Heatmap</h2>
            <p className="text-[11px] text-slate-400">
              {onSelectSector
                ? "Click any sector to filter & load its top 4 Buy Score peers"
                : "11 SPDR Sector ETFs ranked strongest to weakest"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {selectedSector && onSelectSector && (
            <button
              onClick={() => onSelectSector(null)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 text-xs font-medium hover:bg-cyan-500/25 transition"
            >
              <X className="w-3 h-3" />
              All Sectors
            </button>
          )}
          <div className="flex items-center gap-1">
            {(["1D", "1W", "1M"] as const).map((h) => (
              <button
                key={h}
                onClick={() => setHorizon(h)}
                className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                  horizon === h
                    ? "bg-cyan-500 text-slate-950"
                    : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                {h}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2.5">
        {sorted.map((sec) => {
          const val = getMetric(sec);
          const hasVal = val !== null && val !== undefined && !Number.isNaN(val);
          const formatted = hasVal
            ? `${val >= 0 ? "+" : ""}${(val * 100).toFixed(2)}%`
            : "—";
          const isSelected = selectedSector === sec.name;

          const cardBody = (
            <>
              <div className="flex items-start justify-between gap-1">
                <span className="text-xs font-semibold leading-tight">{sec.name}</span>
                <span className="text-[10px] font-bold opacity-75 shrink-0">{sec.display_symbol}</span>
              </div>
              <div className="flex items-baseline justify-between gap-2 pt-2">
                <span className="text-base font-bold tabular-nums">{formatted}</span>
                <span className="text-[10px] opacity-75 tabular-nums">{fmtPrice(sec.price)}</span>
              </div>
            </>
          );

          const classes = `rounded-lg border p-3 flex flex-col justify-between min-h-[84px] text-left transition ${tileClasses(
            val
          )} ${isSelected ? "ring-2 ring-cyan-400 shadow-lg" : ""} ${
            onSelectSector ? "cursor-pointer hover:brightness-110" : ""
          }`;

          if (onSelectSector) {
            return (
              <button
                key={sec.symbol}
                type="button"
                onClick={() => onSelectSector(isSelected ? null : sec.name)}
                className={classes}
              >
                {cardBody}
              </button>
            );
          }

          return (
            <div key={sec.symbol} className={classes}>
              {cardBody}
            </div>
          );
        })}
      </div>
    </section>
  );
};
