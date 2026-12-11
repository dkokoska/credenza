import React, { useState } from "react";
import {
  Camera,
  ChevronDown,
  ChevronRight,
  Flag,
  Film,
  MapPin,
  MapPinOff,
  RotateCcw,
  Sparkles,
  Star,
  Trash2,
  Users,
} from "lucide-react";
import type { PhotoFacetsResponse } from "../types";

interface Props {
  facets: PhotoFacetsResponse | null;
  totalActive: number;
  mediaFilter: string;
  minRating: number;
  activeFlag: string;
  hideRejects: boolean;
  cameraFilter: string;
  locationFilter: string;
  personId: number | null;
  sceneFilter: string;
  noGpsOnly: boolean;
  noCameraExif: boolean;
  viewingTrash: boolean;
  hasAnyFilter?: boolean;
  onSelectMedia: (media: string) => void;
  onSelectMinRating: (rating: number) => void;
  onSelectFlag: (flag: string) => void;
  onToggleHideRejects: () => void;
  onSelectCamera: (cam: string) => void;
  onSelectLocation: (loc: string) => void;
  onSelectPerson: (id: number | null, name?: string) => void;
  onSelectScene: (scene: string) => void;
  onToggleNoGps: () => void;
  onToggleNoCameraExif: () => void;
  onToggleTrash: (open: boolean) => void;
  onResetFilters?: () => void;
}

export const PhotoFolderSidebar: React.FC<Props> = ({
  facets,
  totalActive,
  mediaFilter,
  minRating,
  activeFlag,
  hideRejects,
  cameraFilter,
  locationFilter,
  personId,
  sceneFilter,
  noGpsOnly,
  noCameraExif,
  viewingTrash,
  hasAnyFilter = false,
  onSelectMedia,
  onSelectMinRating,
  onSelectFlag,
  onToggleHideRejects,
  onSelectCamera,
  onSelectLocation,
  onSelectPerson,
  onSelectScene,
  onToggleNoGps,
  onToggleNoCameraExif,
  onToggleTrash,
  onResetFilters,
}) => {
  const [auditOpen, setAuditOpen] = useState(
    Boolean(noGpsOnly || noCameraExif || viewingTrash)
  );
  const trashedCount = facets?.trashed_count ?? 0;

  return (
    <aside className="hidden md:flex flex-col w-56 shrink-0 rounded-xl border border-slate-800/90 bg-[#0b1120] p-3 overflow-y-auto gap-3 text-xs">
      {/* Header */}
      <div className="flex items-center justify-between px-0.5">
        <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
          Filters
        </span>
        {hasAnyFilter && onResetFilters && (
          <button
            type="button"
            onClick={onResetFilters}
            className="inline-flex items-center gap-1 text-[10.5px] font-medium text-amber-300 hover:text-amber-200"
          >
            <RotateCcw className="w-3 h-3" /> Reset
          </button>
        )}
      </div>

      {/* Media Type */}
      <section className="space-y-1.5">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
          <Film className="w-3 h-3 text-cyan-400" />
          Media Type
        </div>
        <div className="grid grid-cols-2 gap-1">
          {[
            { key: "", label: "All" },
            { key: "photo", label: "Photos" },
            { key: "raw", label: "RAW" },
            { key: "video", label: "Video" },
          ].map((m) => (
            <button
              key={m.key || "all"}
              type="button"
              onClick={() => {
                onToggleTrash(false);
                onSelectMedia(mediaFilter === m.key && m.key !== "" ? "" : m.key);
              }}
              className={`px-2 py-1 rounded text-[10.5px] border text-center transition ${
                !viewingTrash && mediaFilter === m.key
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                  : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>
      </section>

      {/* Minimum Star Rating */}
      <section className="space-y-1.5 pt-2 border-t border-slate-800/80">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
          <Star className="w-3 h-3 text-amber-400" />
          Rating
        </div>
        <div className="grid grid-cols-4 gap-1">
          {[
            { val: 0, label: "Any" },
            { val: 3, label: "3+★" },
            { val: 4, label: "4+★" },
            { val: 5, label: "5★" },
          ].map((r) => (
            <button
              key={r.val}
              type="button"
              onClick={() => {
                onToggleTrash(false);
                onSelectMinRating(minRating === r.val && r.val !== 0 ? 0 : r.val);
              }}
              className={`px-1.5 py-1 rounded text-[10.5px] border text-center transition ${
                !viewingTrash && minRating === r.val
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                  : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </section>

      {/* Culling Flags */}
      <section className="space-y-1.5 pt-2 border-t border-slate-800/80">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
          <Flag className="w-3 h-3 text-emerald-400" />
          Culling Flags
        </div>
        <div className="grid grid-cols-2 gap-1">
          {[
            { key: "", label: "All", cnt: totalActive },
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
        <label className="flex items-center gap-2 px-0.5 py-0.5 text-[11px] text-slate-300 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={hideRejects}
            onChange={onToggleHideRejects}
            className="rounded border-slate-600 bg-slate-900 accent-amber-400"
          />
          <span>Hide Rejects in Grid</span>
        </label>
      </section>

      {/* People */}
      {facets && facets.people && facets.people.length > 0 && (
        <section className="space-y-1 pt-2 border-t border-slate-800/80">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
            <Users className="w-3 h-3 text-rose-400" />
            People
          </div>
          <div className="max-h-36 overflow-y-auto space-y-0.5 pr-0.5">
            {facets.people.slice(0, 14).map((p) => {
              const pid = Number(p.value);
              const active = !viewingTrash && personId === pid;
              return (
                <button
                  key={p.value}
                  type="button"
                  onClick={() => {
                    onToggleTrash(false);
                    onSelectPerson(active ? null : pid, active ? "" : p.label);
                  }}
                  className={`w-full flex items-center justify-between px-2 py-0.5 rounded text-[10.5px] transition ${
                    active
                      ? "bg-rose-500/20 text-rose-200 font-semibold"
                      : "text-slate-300 hover:bg-slate-800/60"
                  }`}
                >
                  <span className="truncate">{p.label}</span>
                  <span className="text-[9.5px] text-slate-500 tabular-nums">{p.count}</span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* AI Scenes */}
      {facets && facets.scenes && facets.scenes.length > 0 && (
        <section className="space-y-1 pt-2 border-t border-slate-800/80">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
            <Sparkles className="w-3 h-3 text-fuchsia-400" />
            Subjects &amp; Scenes
          </div>
          <div className="max-h-36 overflow-y-auto space-y-0.5 pr-0.5">
            {facets.scenes.slice(0, 14).map((sc) => {
              const active = !viewingTrash && sceneFilter === sc.value;
              return (
                <button
                  key={sc.value}
                  type="button"
                  onClick={() => {
                    onToggleTrash(false);
                    onSelectScene(active ? "" : sc.value);
                  }}
                  className={`w-full flex items-center justify-between px-2 py-0.5 rounded text-[10.5px] transition ${
                    active
                      ? "bg-fuchsia-500/20 text-fuchsia-200 font-semibold"
                      : "text-slate-300 hover:bg-slate-800/60"
                  }`}
                >
                  <span className="truncate">{sc.label}</span>
                  <span className="text-[9.5px] text-slate-500 tabular-nums">{sc.count}</span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Top Locations */}
      {facets && facets.locations.length > 0 && (
        <section className="space-y-1 pt-2 border-t border-slate-800/80">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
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
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1">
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

      {/* Collapsible Library Audit & Trash */}
      <section className="space-y-1 pt-2 border-t border-slate-800/80">
        <button
          type="button"
          onClick={() => setAuditOpen((v) => !v)}
          aria-expanded={auditOpen}
          className="w-full flex items-center justify-between px-0.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-400 hover:text-slate-200"
        >
          <span className="inline-flex items-center gap-1">
            {auditOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
            Audit &amp; Trash
          </span>
          {trashedCount > 0 && (
            <span className="px-1.5 py-0.2 rounded bg-rose-500/15 text-rose-300 font-mono text-[9.5px]">
              {trashedCount}
            </span>
          )}
        </button>

        {auditOpen && (
          <div className="space-y-1 pt-1">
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
              <span className="text-[10px] tabular-nums text-rose-300">{trashedCount}</span>
            </button>
          </div>
        )}
      </section>
    </aside>
  );
};
