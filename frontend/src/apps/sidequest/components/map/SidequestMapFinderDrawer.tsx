import React from "react";
import { Compass, Navigation, X } from "lucide-react";
import type {
  SidequestBaseCamp,
  SidequestPinItem,
  SidequestResourceFinderResponse,
} from "../../types";

interface SidequestMapFinderDrawerProps {
  mapExpanded: boolean;
  layerBases: SidequestBaseCamp[];
  activeBase: SidequestBaseCamp;
  villages: SidequestPinItem[];
  finderRadius: number;
  setFinderRadius: (val: number) => void;
  gatherableCats: string[];
  finderCats: string[];
  setFinderCats: React.Dispatch<React.SetStateAction<string[]>>;
  finderData: SidequestResourceFinderResponse | null;
  pins: SidequestPinItem[];
  setActiveBaseId: (id: string) => void;
  moveActiveBaseTo: (x: number, y: number, label: string) => void;
  buildRouteFromFinder: () => void;
  centerOnPin: (pin: SidequestPinItem) => void;
  onEnableCategoryAndSelect: (category: string, pinId: string) => void;
  onClose: () => void;
}

export const SidequestMapFinderDrawer: React.FC<SidequestMapFinderDrawerProps> = ({
  mapExpanded,
  layerBases,
  activeBase,
  villages,
  finderRadius,
  setFinderRadius,
  gatherableCats,
  finderCats,
  setFinderCats,
  finderData,
  pins,
  setActiveBaseId,
  moveActiveBaseTo,
  buildRouteFromFinder,
  centerOnPin,
  onEnableCategoryAndSelect,
  onClose,
}) => (
  <aside
    className={`w-full lg:w-84 shrink-0 bg-[#0d1424] border border-amber-500/35 rounded-xl p-4 space-y-3 overflow-y-auto text-xs ${
      mapExpanded ? "h-full max-h-full" : "max-h-[760px]"
    }`}
  >
    <div className="flex items-center justify-between">
      <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-amber-300">
        <Compass className="w-4 h-4" /> Base &amp; Resource Finder
      </div>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={buildRouteFromFinder}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 text-[10px] font-semibold"
        >
          <Navigation className="w-3 h-3" /> Build Route
        </button>
        <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-200">
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>

    <div className="space-y-1.5">
      <div className="text-[10px] uppercase tracking-wider text-slate-400">Active &amp; Quick Bases</div>
      <div className="flex flex-wrap gap-1">
        {layerBases.map((b) => (
          <button
            key={b.id}
            type="button"
            onClick={() => setActiveBaseId(b.id)}
            className={`px-2 py-1 rounded border text-[11px] ${
              activeBase.id === b.id
                ? "bg-amber-500/25 border-amber-500/50 text-amber-200 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-300 hover:text-white"
            }`}
          >
            {b.label}
          </button>
        ))}
        {villages.map((v) => (
          <button
            key={v.id}
            type="button"
            onClick={() => moveActiveBaseTo(v.x, v.y, v.title)}
            className={`px-2 py-1 rounded border text-[11px] ${
              activeBase.label === v.title
                ? "bg-amber-500/20 border-amber-500/50 text-amber-200 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-300 hover:text-white"
            }`}
          >
            {v.title}
          </button>
        ))}
      </div>
    </div>

    <div className="space-y-1">
      <div className="flex justify-between text-[11px]">
        <span className="text-slate-400">Search Radius</span>
        <span className="font-bold text-amber-300 tabular-nums">{finderRadius} map units</span>
      </div>
      <input
        type="range"
        min={80}
        max={600}
        step={20}
        value={finderRadius}
        onChange={(e) => setFinderRadius(Number(e.target.value))}
        className="w-full accent-amber-400"
      />
    </div>

    <div className="space-y-1.5">
      <div className="text-[10px] uppercase tracking-wider text-slate-400">Tracked Resources</div>
      <div className="flex flex-wrap gap-1">
        {gatherableCats.map((cat) => {
          const active = finderCats.includes(cat);
          return (
            <button
              key={cat}
              type="button"
              onClick={() =>
                setFinderCats((prev) => (active ? prev.filter((x) => x !== cat) : [...prev, cat]))
              }
              className={`px-2 py-0.5 rounded-full border text-[10px] ${
                active
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-400"
              }`}
            >
              {cat}
            </button>
          );
        })}
      </div>
    </div>

    <div className="space-y-2 pt-1">
      {(finderData?.groups ?? []).map((grp) => (
        <div key={grp.category} className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="font-bold text-slate-100">{grp.category}</span>
            <span className="text-[10px] text-amber-300 tabular-nums">
              {grp.within_radius_count} of {grp.total_count} within {finderRadius}
            </span>
          </div>
          <div className="space-y-1">
            {grp.nearest.slice(0, 3).map((node) => (
              <div key={node.pin_id} className="flex items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-300 truncate">{node.title}</span>
                <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                  <span className={node.within_radius ? "text-emerald-300 font-semibold" : "text-slate-500"}>
                    {Math.round(node.distance)}u {node.direction}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const hit = pins.find((p) => p.id === node.pin_id);
                      if (hit) centerOnPin(hit);
                      else onEnableCategoryAndSelect(node.category, node.pin_id);
                    }}
                    className="text-amber-300 hover:underline"
                  >
                    Map
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  </aside>
);
