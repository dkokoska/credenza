import React from "react";
import {
  Check,
  Compass,
  Crosshair,
  Keyboard,
  ListChecks,
  Radio,
  ShoppingCart,
  Sparkles,
  X,
} from "lucide-react";
import { sidequestApi } from "../../api";
import type { SidequestPinItem, SidequestQuestItem, SidequestShoppingItem } from "../../types";

export interface NearbyRadarItem {
  pin: SidequestPinItem;
  distance: number;
  direction: string;
  isHighlightedMat: boolean;
}

interface SidequestMapHudOverlaysProps {
  nearAnchorLabel: string;
  isLivePlayerAnchor: boolean;
  radarOpen: boolean;
  onCloseRadar: () => void;
  nearbyItems: NearbyRadarItem[];
  onCenterPin: (pin: SidequestPinItem) => void;
  onPinUpdated: (pin: SidequestPinItem) => void;
  farmHudOpen: boolean;
  setFarmHudOpen: React.Dispatch<React.SetStateAction<boolean>>;
  highlightNeededMats: boolean;
  setHighlightNeededMats: React.Dispatch<React.SetStateAction<boolean>>;
  highlightedMatCount: number;
  openShopping: SidequestShoppingItem[];
  openQuests: SidequestQuestItem[];
  onShoppingChanged?: () => void;
  onQuestUpdated?: (q: SidequestQuestItem) => void;
  hotkeysOpen: boolean;
  onCloseHotkeys: () => void;
}

export const SidequestMapHudOverlays: React.FC<SidequestMapHudOverlaysProps> = ({
  nearAnchorLabel,
  isLivePlayerAnchor,
  radarOpen,
  onCloseRadar,
  nearbyItems,
  onCenterPin,
  onPinUpdated,
  farmHudOpen,
  setFarmHudOpen,
  highlightNeededMats,
  setHighlightNeededMats,
  highlightedMatCount,
  openShopping,
  openQuests,
  onShoppingChanged,
  onQuestUpdated,
  hotkeysOpen,
  onCloseHotkeys,
}) => (
  <>
    {/* COMPACT FARMING & QUESTS HUD PILL (Top-Left/Right Safe Float) */}
    {(openShopping.length > 0 || openQuests.length > 0) && (
      <div
        onClick={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
        className="absolute top-14 right-3 z-25 flex flex-col items-end gap-1.5 text-xs pointer-events-auto"
      >
        <div className="flex flex-wrap items-center gap-1.5">
          {openShopping.length > 0 && (
            <button
              type="button"
              onClick={() => setHighlightNeededMats((v) => !v)}
              title="Highlight map pins & habitats dropping items on your Crafting Shopping List (Hotkey: M)"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-bold backdrop-blur-sm transition ${
                highlightNeededMats
                  ? "bg-emerald-500/25 border-emerald-400/60 text-emerald-100 shadow-[0_0_16px_rgba(52,211,153,0.3)]"
                  : "bg-slate-950/85 hover:bg-slate-900 border-emerald-500/35 text-emerald-200"
              }`}
            >
              <Sparkles className="w-3.5 h-3.5 text-emerald-300" />
              {highlightNeededMats
                ? `Highlighting ${highlightedMatCount} Mat Nodes`
                : `Highlight Mats (${highlightedMatCount})`}
            </button>
          )}

          <button
            type="button"
            onClick={() => setFarmHudOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/90 hover:bg-slate-900 border border-slate-700 text-[11px] font-semibold text-slate-200 backdrop-blur-sm"
          >
            <ShoppingCart className="w-3.5 h-3.5 text-emerald-300" />
            <span>{openShopping.length}</span>
            <span className="text-slate-600">·</span>
            <ListChecks className="w-3.5 h-3.5 text-amber-300" />
            <span>{openQuests.length}</span>
          </button>
        </div>

        {farmHudOpen && (
          <div className="w-72 max-h-72 overflow-y-auto bg-[#0d1424]/95 backdrop-blur-md border border-slate-700 rounded-xl p-3 shadow-2xl space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                Active Farm &amp; Quests
              </span>
              <button
                type="button"
                onClick={() => setFarmHudOpen(false)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>

            {openShopping.length > 0 && (
              <div className="space-y-1">
                <div className="text-[10px] font-bold uppercase text-slate-400">Shopping List</div>
                {openShopping.slice(0, 6).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={async () => {
                      await sidequestApi.updateShoppingItem(item.id, { completed: true });
                      onShoppingChanged?.();
                    }}
                    className="w-full flex items-center gap-2 px-2 py-1 rounded bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-left text-[11px] text-slate-200"
                  >
                    <span className="w-3 h-3 rounded border border-slate-600 shrink-0" />
                    <span className="truncate flex-1">{item.item_name}</span>
                    <span className="text-emerald-300 font-bold">×{item.quantity}</span>
                  </button>
                ))}
              </div>
            )}

            {openQuests.length > 0 && (
              <div className="space-y-1 border-t border-slate-800 pt-2">
                <div className="text-[10px] font-bold uppercase text-slate-400">Next Quest Steps</div>
                {openQuests.slice(0, 3).map((q) => {
                  const nextIdx = q.steps.findIndex((s) => !s.done);
                  const step = nextIdx >= 0 ? q.steps[nextIdx] : null;
                  return (
                    <div key={q.id} className="p-2 rounded bg-slate-900/70 border border-slate-800 space-y-1">
                      <div className="font-semibold text-slate-100 text-[11px] truncate">{q.title}</div>
                      {step && onQuestUpdated && (
                        <button
                          type="button"
                          onClick={async () => {
                            const steps = q.steps.map((s, idx) =>
                              idx === nextIdx ? { ...s, done: true } : s
                            );
                            const updated = await sidequestApi.updateQuest(q.id, { steps });
                            onQuestUpdated(updated);
                          }}
                          className="w-full text-left flex items-center gap-1.5 text-[10px] text-slate-300 hover:text-emerald-300"
                        >
                          <span className="w-3 h-3 rounded border border-slate-600 shrink-0" />
                          <span className="truncate">{step.text}</span>
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    )}

    {/* LIVE PROXIMITY RADAR CARD (Bottom-Left) */}
    {radarOpen && (
      <div
        onClick={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
        className="absolute bottom-16 left-3 z-25 w-72 bg-[#0d1424]/92 backdrop-blur-md border border-sky-500/45 rounded-xl p-3 shadow-2xl space-y-2 text-xs"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 font-bold text-sky-300 text-[11px] uppercase tracking-wider">
            <Radio className={`w-3.5 h-3.5 ${isLivePlayerAnchor ? "animate-pulse text-sky-400" : ""}`} />
            <span>Nearby ({nearAnchorLabel})</span>
          </div>
          <button
            type="button"
            onClick={onCloseRadar}
            className="text-slate-400 hover:text-slate-200 p-0.5"
            title="Hide Proximity Radar"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>

        {nearbyItems.length === 0 ? (
          <div className="text-[11px] text-slate-500">
            No unvisited pins match the active layer filters.
          </div>
        ) : (
          <div className="space-y-1">
            {nearbyItems.map((entry) => (
              <div
                key={entry.pin.id}
                className={`flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg border text-[11px] ${
                  entry.isHighlightedMat
                    ? "bg-emerald-500/15 border-emerald-500/40"
                    : "bg-slate-900/75 border-slate-800"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onCenterPin(entry.pin)}
                  className="flex-1 min-w-0 text-left hover:text-amber-200"
                  title={`Jump to ${entry.pin.title}`}
                >
                  <div className="font-semibold text-slate-100 truncate">{entry.pin.title}</div>
                  <div className="text-[10px] text-slate-400 truncate">
                    {entry.pin.category}
                    {entry.isHighlightedMat ? " · Needed Mat" : ""}
                  </div>
                </button>
                <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                  <span className="text-[10px] font-bold text-sky-300">
                    {Math.round(entry.distance)}u {entry.direction}
                  </span>
                  <button
                    type="button"
                    onClick={() => onCenterPin(entry.pin)}
                    className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-300"
                    title="Center on map"
                  >
                    <Compass className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      const updated = await sidequestApi.updatePin(entry.pin.id, { found: true });
                      onPinUpdated(updated);
                    }}
                    className="p-1 rounded bg-slate-800 hover:bg-emerald-500/20 text-slate-300 hover:text-emerald-300"
                    title="Mark as Found"
                  >
                    <Check className="w-3 h-3" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    )}

    {/* MID-GAME HOTKEYS POPOVER */}
    {hotkeysOpen && (
      <div
        onClick={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
        className="absolute bottom-16 right-4 z-35 w-64 bg-[#0d1424]/95 backdrop-blur-md border border-slate-700 rounded-xl p-3 shadow-2xl space-y-2 text-xs"
      >
        <div className="flex items-center justify-between">
          <span className="inline-flex items-center gap-1.5 font-bold text-amber-300 text-[11px] uppercase tracking-wider">
            <Keyboard className="w-3.5 h-3.5" /> Map Hotkeys
          </span>
          <button type="button" onClick={onCloseHotkeys} className="text-slate-400 hover:text-slate-200">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
        <div className="space-y-1 text-[11px]">
          {[
            { key: "/", desc: "Quick Search / Command Palette" },
            { key: "F", desc: "Toggle Base & Resource Finder" },
            { key: "L", desc: "Toggle Map Layers Panel" },
            { key: "C", desc: "Center on Live Player or Base" },
            { key: "M", desc: "Highlight Needed Crafting Mats" },
            { key: "R", desc: "Toggle Nearby Proximity Radar" },
            { key: "Esc", desc: "Close Active Popup / Drawer" },
          ].map((item) => (
            <div key={item.key} className="flex items-center justify-between gap-2 text-slate-300">
              <span>{item.desc}</span>
              <kbd className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-bold text-amber-200">
                {item.key}
              </kbd>
            </div>
          ))}
        </div>
        <div className="text-[10px] text-slate-500 pt-1 border-t border-slate-800 flex items-center gap-1">
          <Crosshair className="w-3 h-3" /> Disabled automatically while typing in inputs.
        </div>
      </div>
    )}
  </>
);
