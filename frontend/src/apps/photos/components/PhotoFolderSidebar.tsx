import React from "react";
import {
  Camera,
  Flag,
  MapPin,
  MapPinOff,
  Trash2,
} from "lucide-react";
import type { PhotoFacetsResponse } from "../types";

interface Props {
  facets: PhotoFacetsResponse | null;
  totalActive: number;
  activeFlag: string;
  hideRejects: boolean;
  cameraFilter: string;
  locationFilter: string;
  noGpsOnly: boolean;
  noCameraExif: boolean;
  viewingTrash: boolean;
  onSelectFlag: (flag: string) => void;
  onToggleHideRejects: () => void;
  onSelectCamera: (cam: string) => void;
  onSelectLocation: (loc: string) => void;
  onToggleNoGps: () => void;
  onToggleNoCameraExif: () => void;
  onToggleTrash: (open: boolean) => void;
}

export const PhotoFolderSidebar: React.FC<Props> = ({
  facets,
  totalActive,
  activeFlag,
  hideRejects,
  cameraFilter,
  locationFilter,
  noGpsOnly,
  noCameraExif,
  viewingTrash,
  onSelectFlag,
  onToggleHideRejects,
  onSelectCamera,
  onSelectLocation,
  onToggleNoGps,
  onToggleNoCameraExif,
  onToggleTrash,
}) => {
  return (
    <aside className="hidden md:flex flex-col w-60 shrink-0 rounded-xl border border-slate-800/90 bg-[#0b1120] p-2.5 overflow-y-auto gap-3 text-xs">
      {/* Culling Flags */}
      <section className="space-y-1.5">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1 flex items-center gap-1">
          <Flag className="w-3 h-3 text-emerald-400" />
          Culling Flags
        </div>
        <div className="grid grid-cols-2 gap-1">
          {[
            { key: "", label: "All Flags", cnt: totalActive },
            { key: "pick", label: "Picks", cnt: facets?.flags?.pick ?? 0 },
            { key: "unflagged", label: "Unflagged", cnt: facets?.flags?.unflagged ?? 0 },
            { key: "reject", label: "Rejects", cnt: facets?.flags?.reject ?? 0 },
          ].map((f) => (
            <button
              key={f.key || "all"}
              type="button"
              onClick={() => {
                onToggleTrash(false);
                onSelectFlag(activeFlag === f.key ? "" : f.key);
              }}
              className={`flex items-center justify-between px-2 py-1 rounded text-[10.5px] border transition ${
                !viewingTrash && activeFlag === f.key
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200 font-semibold"
                  : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
            >
              <span>{f.label}</span>
              <span className="text-[9.5px] opacity-75 tabular-nums">{f.cnt}</span>
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 px-1 py-0.5 text-[11px] text-slate-300 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={hideRejects}
            onChange={onToggleHideRejects}
            className="rounded border-slate-600 bg-slate-900 accent-amber-400"
          />
          <span>Hide Rejects in Grid</span>
        </label>
      </section>

      {/* Audit & Trash */}
      <section className="space-y-1 pt-2 border-t border-slate-800/80">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1">
          Library Audit
        </div>
        <button
          type="button"
          onClick={() => {
            onToggleTrash(false);
            onToggleNoGps();
          }}
          className={`w-full flex items-center justify-between px-2 py-1 rounded text-[11px] transition ${
            noGpsOnly
              ? "bg-amber-500/20 text-amber-200 font-semibold"
              : "text-slate-300 hover:bg-slate-800/60"
          }`}
        >
          <span className="inline-flex items-center gap-1.5">
            <MapPinOff className="w-3.5 h-3.5 text-slate-400" />
            Missing GPS
          </span>
          <span className="text-[10px] tabular-nums text-slate-400">
            {facets?.no_gps_count ?? 0}
          </span>
        </button>

        <button
          type="button"
          onClick={() => {
            onToggleTrash(false);
            onToggleNoCameraExif();
          }}
          className={`w-full flex items-center justify-between px-2 py-1 rounded text-[11px] transition ${
            noCameraExif
              ? "bg-amber-500/20 text-amber-200 font-semibold"
              : "text-slate-300 hover:bg-slate-800/60"
          }`}
        >
          <span className="inline-flex items-center gap-1.5">
            <Camera className="w-3.5 h-3.5 text-slate-400" />
            No Camera EXIF
          </span>
          <span className="text-[10px] tabular-nums text-slate-400">
            {facets?.no_exif_camera_count ?? 0}
          </span>
        </button>

        <button
          type="button"
          onClick={() => onToggleTrash(!viewingTrash)}
          className={`w-full flex items-center justify-between px-2 py-1 rounded text-[11px] transition ${
            viewingTrash
              ? "bg-rose-500/25 border border-rose-500/50 text-rose-200 font-semibold"
              : "text-slate-300 hover:bg-slate-800/60"
          }`}
        >
          <span className="inline-flex items-center gap-1.5">
            <Trash2 className="w-3.5 h-3.5 text-rose-400" />
            Trash Bin
          </span>
          <span className="text-[10px] tabular-nums text-rose-300">
            {facets?.trashed_count ?? 0}
          </span>
        </button>
      </section>

      {/* Top Locations */}
      {facets && facets.locations.length > 0 && (
        <section className="space-y-1 pt-2 border-t border-slate-800/80">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1 flex items-center gap-1">
            <MapPin className="w-3 h-3 text-amber-400" />
            Locations
          </div>
          <div className="max-h-36 overflow-y-auto space-y-0.5 pr-0.5">
            {facets.locations.slice(0, 14).map((loc) => (
              <button
                key={loc.value}
                type="button"
                onClick={() => {
                  onToggleTrash(false);
                  onSelectLocation(locationFilter === loc.value ? "" : loc.value);
                }}
                className={`w-full flex items-center justify-between px-2 py-0.5 rounded text-[10.5px] transition ${
                  !viewingTrash && locationFilter === loc.value
                    ? "bg-amber-500/20 text-amber-200 font-semibold"
                    : "text-slate-300 hover:bg-slate-800/60"
                }`}
              >
                <span className="truncate">{loc.label}</span>
                <span className="text-[9.5px] text-slate-500 tabular-nums">{loc.count}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* Top Cameras */}
      {facets && facets.cameras.length > 0 && (
        <section className="space-y-1 pt-2 border-t border-slate-800/80">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1 flex items-center gap-1">
            <Camera className="w-3 h-3 text-sky-400" />
            Cameras
          </div>
          <div className="max-h-36 overflow-y-auto space-y-0.5 pr-0.5">
            {facets.cameras.slice(0, 14).map((cam) => (
              <button
                key={cam.value}
                type="button"
                onClick={() => {
                  onToggleTrash(false);
                  onSelectCamera(cameraFilter === cam.value ? "" : cam.value);
                }}
                className={`w-full flex items-center justify-between px-2 py-0.5 rounded text-[10.5px] transition ${
                  !viewingTrash && cameraFilter === cam.value
                    ? "bg-sky-500/20 text-sky-200 font-semibold"
                    : "text-slate-300 hover:bg-slate-800/60"
                }`}
              >
                <span className="truncate">{cam.label}</span>
                <span className="text-[9.5px] text-slate-500 tabular-nums">{cam.count}</span>
              </button>
            ))}
          </div>
        </section>
      )}
    </aside>
  );
};
