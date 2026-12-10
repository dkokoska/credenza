import React from "react";
import { Check, Copy, Hammer, Navigation, Trash2, X } from "lucide-react";
import { sidequestApi } from "../../api";
import type { SidequestBaseCamp, SidequestPinItem, SidequestRecipeItem } from "../../types";
import type { PinSwatch } from "./SidequestMapModals";

interface SidequestMapPinPopupProps {
  pin: SidequestPinItem;
  nearAnchor: { x: number; y: number; label: string; isPlayer?: boolean };
  activeBase: SidequestBaseCamp;
  pinRecipes: SidequestRecipeItem[];
  routeStopIds: string[];
  colorSwatches: Record<string, PinSwatch>;
  copiedId: string | null;
  setCopiedId: (id: string | null) => void;
  pinNotesDraft: string;
  setPinNotesDraft: (val: string) => void;
  compassBetween: (x1: number, y1: number, x2: number, y2: number) => string;
  onPinUpdated: (pin: SidequestPinItem) => void;
  onPinDeleted: (pinId: string) => void;
  onToggleRoute: (pin: SidequestPinItem) => void;
  onMoveBase: (x: number, y: number, label: string) => void;
  onAddSatelliteBase: (x: number, y: number, label: string) => void;
  onOpenRecipe?: (recipeId: string) => void;
  onClose: () => void;
}

export const SidequestMapPinPopup: React.FC<SidequestMapPinPopupProps> = ({
  pin,
  nearAnchor,
  activeBase,
  pinRecipes,
  routeStopIds,
  colorSwatches,
  copiedId,
  setCopiedId,
  pinNotesDraft,
  setPinNotesDraft,
  compassBetween,
  onPinUpdated,
  onPinDeleted,
  onToggleRoute,
  onMoveBase,
  onAddSatelliteBase,
  onOpenRecipe,
  onClose,
}) => (
  <div
    onClick={(e) => e.stopPropagation()}
    onMouseDown={(e) => e.stopPropagation()}
    className="absolute bottom-4 left-4 z-30 w-80 bg-[#0d1424]/95 backdrop-blur-md border border-amber-500/45 rounded-xl p-3.5 shadow-2xl space-y-2 text-xs"
  >
    <div className="flex items-start justify-between gap-2">
      <div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-semibold">
            {pin.category}
          </span>
          {pin.region && <span className="text-[10px] text-slate-400">{pin.region}</span>}
          {pin.difficulty && (
            <span className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 text-[10px]">
              {pin.difficulty}
            </span>
          )}
        </div>
        <div className="text-sm font-bold text-slate-100 mt-1">{pin.title}</div>
      </div>
      <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-200">
        <X className="w-4 h-4" />
      </button>
    </div>

    {pin.description && (
      <p className="text-[11px] text-slate-300 leading-relaxed">{pin.description}</p>
    )}

    <div className="flex items-center justify-between text-[11px] text-slate-400 bg-slate-900/80 px-2.5 py-1.5 rounded-lg tabular-nums">
      <span>
        Coords ({Math.round(pin.x)}, {Math.round(pin.y)}) ·{" "}
        {Math.round(Math.hypot(pin.x - nearAnchor.x, pin.y - nearAnchor.y))}u{" "}
        {compassBetween(nearAnchor.x, nearAnchor.y, pin.x, pin.y)} of {nearAnchor.label}
      </span>
      <button
        type="button"
        onClick={() => {
          navigator.clipboard?.writeText(`${Math.round(pin.x)}, ${Math.round(pin.y)}`);
          setCopiedId(pin.id);
          setTimeout(() => setCopiedId(null), 1500);
        }}
        className="text-amber-300 hover:underline inline-flex items-center gap-0.5"
      >
        <Copy className="w-3 h-3" /> {copiedId === pin.id ? "Copied" : "Copy"}
      </button>
    </div>

    {pinRecipes.length > 0 && onOpenRecipe && (
      <div className="space-y-1">
        <div className="text-[10px] text-slate-400">Used in Recipes:</div>
        <div className="flex flex-wrap gap-1">
          {pinRecipes.map((rec) => (
            <button
              key={rec.id}
              type="button"
              onClick={() => onOpenRecipe(rec.id)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[10px] font-semibold text-emerald-200"
            >
              <Hammer className="w-2.5 h-2.5" /> {rec.name}
            </button>
          ))}
        </div>
      </div>
    )}

    <div className="flex items-center justify-between gap-2">
      <span className="text-[10px] text-slate-400">Pin Color:</span>
      <div className="flex items-center gap-1.5">
        {Object.entries(colorSwatches).map(([key, sw]) => (
          <button
            key={key}
            type="button"
            title={sw.label}
            onClick={async () => {
              const updated = await sidequestApi.updatePin(pin.id, { color: key });
              onPinUpdated(updated);
            }}
            className={`w-4 h-4 rounded-full ${sw.chip} ${
              pin.color === key ? "ring-2 ring-white" : "opacity-65 hover:opacity-100"
            }`}
          />
        ))}
      </div>
    </div>

    <div className="flex gap-1.5">
      <input
        value={pinNotesDraft}
        onChange={(e) => setPinNotesDraft(e.target.value)}
        placeholder="Personal note..."
        className="flex-1 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
      />
      <button
        type="button"
        onClick={async () => {
          const updated = await sidequestApi.updatePin(pin.id, { notes: pinNotesDraft });
          onPinUpdated(updated);
        }}
        className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200"
      >
        Save
      </button>
    </div>

    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
      <button
        type="button"
        onClick={async () => {
          const updated = await sidequestApi.updatePin(pin.id, { found: !pin.found });
          onPinUpdated(updated);
        }}
        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold ${
          pin.found
            ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
            : "bg-slate-800 border-slate-700 text-slate-200"
        }`}
      >
        <Check className="w-3.5 h-3.5" />
        {pin.found ? "Found" : "Mark as Found"}
      </button>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => onToggleRoute(pin)}
          className={`px-2 py-1 rounded border text-[11px] font-semibold inline-flex items-center gap-1 ${
            routeStopIds.includes(pin.id)
              ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
              : "bg-slate-800 border-slate-700 text-slate-200 hover:border-emerald-500/40"
          }`}
        >
          <Navigation className="w-3 h-3" />
          {routeStopIds.includes(pin.id) ? "In Route" : "+ Route"}
        </button>
        <button
          type="button"
          onClick={() => onMoveBase(pin.x, pin.y, pin.title)}
          className="px-2 py-1 rounded bg-amber-500/15 border border-amber-500/40 text-[11px] text-amber-200 font-semibold"
          title={`Move '${activeBase.label}' here`}
        >
          Move Base
        </button>
        <button
          type="button"
          onClick={() => onAddSatelliteBase(pin.x, pin.y, pin.title)}
          className="px-2 py-1 rounded bg-sky-500/15 border border-sky-500/40 text-[11px] text-sky-200 font-semibold"
          title="Add new satellite base here"
        >
          + Outpost
        </button>
        <button
          type="button"
          onClick={async () => {
            await sidequestApi.deletePin(pin.id);
            onPinDeleted(pin.id);
            onClose();
          }}
          className="p-1 text-slate-500 hover:text-rose-400"
          title="Delete pin"
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  </div>
);
