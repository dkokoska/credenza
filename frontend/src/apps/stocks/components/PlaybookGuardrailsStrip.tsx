import React, { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, BookOpen, CheckCircle2, Compass, ShieldAlert, X } from "lucide-react";

export type PlaybookFilterMode = "all" | "overweight" | "dust" | "sector_cap" | "no_fly";

export interface MacroPosturePill {
  quadrant: string;
  compositeScore: number;
  divergenceTitle?: string | null;
  exitRule?: string | null;
}

interface Props {
  mode: "portfolio" | "prebuy";
  holdingsCount: number;
  maxHoldings: number;
  holdingsCapStatus?: string | null;
  positionCapBreaches?: string[];
  subFloorPositions?: string[];
  sectorCapBreaches?: string[];
  noFlyBreaches?: string[];
  cash?: number;
  permanentCashBufferUsd?: number;
  cashBufferFlexible?: boolean;
  macroPosture?: MacroPosturePill | null;
  onOpenMacroHorizon?: () => void;
  activeFilter: PlaybookFilterMode;
  onChangeFilter: (next: PlaybookFilterMode) => void;
  onOpenSwapSimulator?: () => void;
  onOpenPlaybook?: () => void;
}

export const PlaybookGuardrailsStrip: React.FC<Props> = ({
  mode,
  holdingsCount,
  maxHoldings,
  holdingsCapStatus,
  positionCapBreaches = [],
  subFloorPositions = [],
  sectorCapBreaches = [],
  noFlyBreaches = [],
  cash = 0,
  permanentCashBufferUsd = 0,
  cashBufferFlexible = true,
  macroPosture = null,
  onOpenMacroHorizon,
  activeFilter,
  onChangeFilter,
  onOpenSwapSimulator,
  onOpenPlaybook,
}) => {
  const [macroOpen, setMacroOpen] = useState(false);
  const macroRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!macroOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (macroRef.current && !macroRef.current.contains(e.target as Node)) {
        setMacroOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMacroOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [macroOpen]);

  const capWarn = holdingsCapStatus === "at_or_over_cap" || holdingsCapStatus === "near_cap";
  const cashGap = permanentCashBufferUsd > 0 ? permanentCashBufferUsd - cash : 0;
  const cashBreached = cashGap > 0;

  const hasAnyIssue =
    capWarn ||
    positionCapBreaches.length > 0 ||
    subFloorPositions.length > 0 ||
    sectorCapBreaches.length > 0 ||
    noFlyBreaches.length > 0 ||
    cashBreached;

  const toggle = (key: PlaybookFilterMode) => {
    onChangeFilter(activeFilter === key ? "all" : key);
  };

  const macroPillNode = macroPosture ? (
    <div ref={macroRef} className="relative inline-flex items-center">
      <button
        type="button"
        onClick={() => setMacroOpen((v) => !v)}
        title={macroPosture.exitRule || `Macro Risk Posture: ${macroPosture.quadrant}`}
        className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border border-amber-500/40 bg-amber-500/12 hover:bg-amber-500/20 text-amber-200 font-semibold tabular-nums transition"
      >
        <Compass className="w-3 h-3 text-amber-300 shrink-0" />
        <span>
          {macroPosture.quadrant} ({macroPosture.compositeScore >= 0 ? `+${macroPosture.compositeScore}` : macroPosture.compositeScore})
        </span>
        {macroPosture.divergenceTitle && (
          <span className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" />
        )}
      </button>

      {macroOpen && (
        <div className="absolute left-0 top-full mt-1.5 w-80 sm:w-96 rounded-xl border border-amber-500/40 bg-[#0d1424] shadow-2xl shadow-black/80 p-3 z-30 space-y-2 text-[11px]">
          <div className="flex items-start justify-between gap-2">
            <div className="font-bold text-amber-200 leading-snug">
              Macro Risk Posture: {macroPosture.quadrant} (
              {macroPosture.compositeScore >= 0
                ? `+${macroPosture.compositeScore}`
                : macroPosture.compositeScore}
              )
              {macroPosture.divergenceTitle ? ` · ${macroPosture.divergenceTitle}` : ""}
            </div>
            <button
              type="button"
              onClick={() => setMacroOpen(false)}
              className="p-0.5 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800 shrink-0"
              aria-label="Close macro posture details"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          {macroPosture.exitRule && (
            <p className="text-slate-300 leading-relaxed">{macroPosture.exitRule}</p>
          )}
          {onOpenMacroHorizon && (
            <div className="pt-1 border-t border-slate-800/80 flex justify-end">
              <button
                type="button"
                onClick={() => {
                  setMacroOpen(false);
                  onOpenMacroHorizon();
                }}
                className="text-[11px] font-semibold text-cyan-300 hover:text-cyan-200"
              >
                Open Macro Horizon →
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  ) : null;

  if (!hasAnyIssue) {
    return (
      <div
        className={`bg-[#0d1424]/90 rounded-lg px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] border ${
          macroPosture ? "border-amber-500/30" : "border-slate-800/80"
        }`}
      >
        <div className="flex flex-wrap items-center gap-2 text-slate-300">
          {macroPillNode}
          {macroPillNode && <span className="w-px h-3.5 bg-slate-800" aria-hidden="true" />}
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-semibold">
            <CheckCircle2 className="w-3 h-3" />
            Playbook: All Clear
          </span>
          <span className="text-slate-400 tabular-nums">
            {holdingsCount}/{maxHoldings} stocks
            {permanentCashBufferUsd > 0
              ? cashBreached
                ? ""
                : ` · Reserve $${Math.round(permanentCashBufferUsd).toLocaleString("en-US")} OK`
              : ""}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          {onOpenSwapSimulator && (
            <button
              type="button"
              onClick={onOpenSwapSimulator}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 font-medium transition"
            >
              <ArrowLeftRight className="w-3 h-3" />
              Swap Sim
            </button>
          )}
          {onOpenPlaybook && (
            <button
              type="button"
              onClick={onOpenPlaybook}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 transition"
            >
              <BookOpen className="w-3 h-3 text-cyan-400" />
              Rules
            </button>
          )}
          {macroPosture && onOpenMacroHorizon && (
            <button
              type="button"
              onClick={onOpenMacroHorizon}
              className="px-2 py-0.5 rounded text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 whitespace-nowrap transition"
            >
              Macro →
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="bg-[#0d1424] border border-amber-500/30 rounded-lg px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
      <div className="flex flex-wrap items-center gap-1.5">
        {macroPillNode}
        {macroPillNode && <span className="w-px h-3.5 bg-slate-800 mx-0.5" aria-hidden="true" />}
        <span className="inline-flex items-center gap-1 text-amber-300 font-semibold mr-1">
          <ShieldAlert className="w-3.5 h-3.5" />
          Playbook
        </span>

        {capWarn && (
          <button
            type="button"
            onClick={onOpenSwapSimulator}
            title="At or near position count cap — click to open One-In / One-Out Swap Simulator"
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-semibold tabular-nums transition ${
              holdingsCapStatus === "at_or_over_cap"
                ? "bg-rose-500/15 border-rose-500/45 text-rose-200 hover:bg-rose-500/25"
                : "bg-amber-500/15 border-amber-500/40 text-amber-200 hover:bg-amber-500/25"
            }`}
          >
            Cap {holdingsCount}/{maxHoldings}
          </button>
        )}

        {mode === "portfolio" && positionCapBreaches.length > 0 && (
          <button
            type="button"
            onClick={() => toggle("overweight")}
            title={`Overweight single-stock cap: ${positionCapBreaches.join(", ")}`}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-semibold transition ${
              activeFilter === "overweight"
                ? "bg-amber-500 text-slate-950 border-amber-400"
                : "bg-amber-500/15 border-amber-500/40 text-amber-200 hover:bg-amber-500/25"
            }`}
          >
            Overweight ({positionCapBreaches.length})
          </button>
        )}

        {mode === "portfolio" && subFloorPositions.length > 0 && (
          <button
            type="button"
            onClick={() => toggle("dust")}
            title={`Below minimum meaningful position floor: ${subFloorPositions.join(", ")}`}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-semibold transition ${
              activeFilter === "dust"
                ? "bg-cyan-500 text-slate-950 border-cyan-400"
                : "bg-cyan-500/10 border-cyan-500/35 text-cyan-200 hover:bg-cyan-500/20"
            }`}
          >
            Dust ({subFloorPositions.length})
          </button>
        )}

        {mode === "portfolio" && sectorCapBreaches.length > 0 && (
          <button
            type="button"
            onClick={() => toggle("sector_cap")}
            title={`Sectors above max sector weight: ${sectorCapBreaches.join(", ")}`}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-semibold transition ${
              activeFilter === "sector_cap"
                ? "bg-amber-500 text-slate-950 border-amber-400"
                : "bg-amber-500/15 border-amber-500/40 text-amber-200 hover:bg-amber-500/25"
            }`}
          >
            Sector Cap: {sectorCapBreaches.join(", ")}
          </button>
        )}

        {cashBreached && (
          <span
            title={`Cash is $${Math.round(cashGap).toLocaleString("en-US")} below your $${Math.round(
              permanentCashBufferUsd
            ).toLocaleString("en-US")} ${cashBufferFlexible ? "soft" : "strict"} safety buffer`}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-semibold tabular-nums ${
              cashBufferFlexible
                ? "bg-amber-500/10 border-amber-500/35 text-amber-300"
                : "bg-rose-500/15 border-rose-500/45 text-rose-200"
            }`}
          >
            Cash Reserve (-${Math.round(cashGap).toLocaleString("en-US")})
          </span>
        )}

        {noFlyBreaches.length > 0 && (
          <button
            type="button"
            onClick={() => toggle("no_fly")}
            title={`Playbook No-Fly match: ${noFlyBreaches.join(", ")}`}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-semibold transition ${
              activeFilter === "no_fly"
                ? "bg-rose-500 text-slate-950 border-rose-400"
                : "bg-rose-500/15 border-rose-500/45 text-rose-200 hover:bg-rose-500/25"
            }`}
          >
            No-Fly ({noFlyBreaches.length})
          </button>
        )}

        {activeFilter !== "all" && (
          <button
            type="button"
            onClick={() => onChangeFilter("all")}
            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300"
          >
            <X className="w-3 h-3" />
            Clear
          </button>
        )}
      </div>

      <div className="flex items-center gap-1.5">
        {onOpenSwapSimulator && (
          <button
            type="button"
            onClick={onOpenSwapSimulator}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold transition"
          >
            <ArrowLeftRight className="w-3 h-3" />
            Swap Sim
          </button>
        )}
        {onOpenPlaybook && (
          <button
            type="button"
            onClick={onOpenPlaybook}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 transition"
          >
            <BookOpen className="w-3 h-3 text-cyan-400" />
            Rules
          </button>
        )}
        {macroPosture && onOpenMacroHorizon && (
          <button
            type="button"
            onClick={onOpenMacroHorizon}
            className="px-2 py-0.5 rounded text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 whitespace-nowrap transition"
          >
            Macro →
          </button>
        )}
      </div>
    </div>
  );
};
