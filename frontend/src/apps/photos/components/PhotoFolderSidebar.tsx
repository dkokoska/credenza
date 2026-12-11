import React, { useMemo, useState } from "react";
import {
  Camera,
  ChevronDown,
  ChevronRight,
  Flag,
  Folder,
  FolderOpen,
  MapPin,
  MapPinOff,
  Trash2,
} from "lucide-react";
import type { PhotoFacetsResponse, PhotoFolderNode } from "../types";

interface TreeNode {
  name: string;
  fullPath: string;
  directCount: number;
  totalCount: number;
  children: TreeNode[];
}

function buildFolderTree(nodes: PhotoFolderNode[]): { rootCount: number; tree: TreeNode[] } {
  let rootCount = 0;
  const map = new Map<string, TreeNode>();

  const getOrCreate = (fullPath: string, name: string): TreeNode => {
    let n = map.get(fullPath);
    if (!n) {
      n = { name, fullPath, directCount: 0, totalCount: 0, children: [] };
      map.set(fullPath, n);
    }
    return n;
  };

  for (const row of nodes) {
    const rel = (row.folder_rel || "").trim();
    if (!rel) {
      rootCount += row.count;
      continue;
    }
    const parts = rel.split("/").filter(Boolean);
    let curPath = "";
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      curPath = curPath ? `${curPath}/${part}` : part;
      const node = getOrCreate(curPath, part);
      if (i === parts.length - 1) {
        node.directCount += row.count;
      }
      node.totalCount += row.count;
    }
  }

  const roots: TreeNode[] = [];
  for (const node of map.values()) {
    const idx = node.fullPath.lastIndexOf("/");
    if (idx < 0) {
      roots.push(node);
    } else {
      const parentPath = node.fullPath.slice(0, idx);
      const parent = map.get(parentPath);
      if (parent && !parent.children.some((c) => c.fullPath === node.fullPath)) {
        parent.children.push(node);
      } else if (!parent) {
        roots.push(node);
      }
    }
  }

  const sortTree = (arr: TreeNode[]) => {
    arr.sort((a, b) => a.name.localeCompare(b.name));
    for (const n of arr) sortTree(n.children);
  };
  sortTree(roots);
  return { rootCount, tree: roots };
}

interface Props {
  folders: PhotoFolderNode[];
  facets: PhotoFacetsResponse | null;
  totalActive: number;
  activeFolder: string | null;
  activeFlag: string;
  hideRejects: boolean;
  cameraFilter: string;
  locationFilter: string;
  noGpsOnly: boolean;
  noCameraExif: boolean;
  viewingTrash: boolean;
  onSelectFolder: (folder: string | null) => void;
  onSelectFlag: (flag: string) => void;
  onToggleHideRejects: () => void;
  onSelectCamera: (cam: string) => void;
  onSelectLocation: (loc: string) => void;
  onToggleNoGps: () => void;
  onToggleNoCameraExif: () => void;
  onToggleTrash: (open: boolean) => void;
}

export const PhotoFolderSidebar: React.FC<Props> = ({
  folders,
  facets,
  totalActive,
  activeFolder,
  activeFlag,
  hideRejects,
  cameraFilter,
  locationFilter,
  noGpsOnly,
  noCameraExif,
  viewingTrash,
  onSelectFolder,
  onSelectFlag,
  onToggleHideRejects,
  onSelectCamera,
  onSelectLocation,
  onToggleNoGps,
  onToggleNoCameraExif,
  onToggleTrash,
}) => {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const { rootCount, tree } = useMemo(() => buildFolderTree(folders), [folders]);

  const toggleExpand = (path: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const renderNode = (node: TreeNode, depth = 0): React.ReactNode => {
    const isExp = expanded.has(node.fullPath);
    const hasKids = node.children.length > 0;
    const isSelected = !viewingTrash && activeFolder === node.fullPath;
    return (
      <div key={node.fullPath}>
        <div
          className={`flex items-center gap-1 pr-1.5 py-1 rounded-md text-[11px] cursor-pointer transition ${
            isSelected
              ? "bg-amber-500/20 text-amber-200 font-semibold"
              : "text-slate-300 hover:bg-slate-800/60"
          }`}
          style={{ paddingLeft: `${depth * 12 + 4}px` }}
          onClick={() => {
            onToggleTrash(false);
            onSelectFolder(isSelected ? null : node.fullPath);
          }}
        >
          {hasKids ? (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                toggleExpand(node.fullPath);
              }}
              className="p-0.5 rounded hover:bg-slate-700/70 text-slate-400 shrink-0"
            >
              {isExp ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
            </button>
          ) : (
            <span className="w-4 shrink-0" />
          )}
          {isSelected ? (
            <FolderOpen className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          ) : (
            <Folder className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          )}
          <span className="truncate flex-1">{node.name}</span>
          <span className="text-[9.5px] text-slate-500 tabular-nums">{node.totalCount}</span>
        </div>
        {hasKids && isExp && node.children.map((ch) => renderNode(ch, depth + 1))}
      </div>
    );
  };

  return (
    <aside className="hidden md:flex flex-col w-60 shrink-0 rounded-xl border border-slate-800/90 bg-[#0b1120] p-2.5 overflow-y-auto gap-3 text-xs">
      {/* Nested Folder Tree */}
      <section className="space-y-1">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1">
          Source Folders
        </div>
        <button
          type="button"
          onClick={() => {
            onToggleTrash(false);
            onSelectFolder(null);
          }}
          className={`w-full flex items-center justify-between px-2 py-1 rounded-md text-[11px] transition ${
            !viewingTrash && activeFolder === null
              ? "bg-rose-500/20 text-rose-200 border border-rose-500/40 font-semibold"
              : "text-slate-300 hover:bg-slate-800/60"
          }`}
        >
          <span>All Vault Items</span>
          <span className="text-[10px] opacity-80 tabular-nums">{totalActive.toLocaleString()}</span>
        </button>

        {rootCount > 0 && (
          <button
            type="button"
            onClick={() => {
              onToggleTrash(false);
              onSelectFolder(activeFolder === "__root__" ? null : "__root__");
            }}
            className={`w-full flex items-center justify-between px-2 py-1 rounded-md text-[11px] transition ${
              !viewingTrash && activeFolder === "__root__"
                ? "bg-amber-500/20 text-amber-200 font-semibold"
                : "text-slate-400 hover:bg-slate-800/60"
            }`}
          >
            <span>(Vault Root)</span>
            <span className="text-[10px] opacity-75 tabular-nums">{rootCount}</span>
          </button>
        )}

        <div className="max-h-56 overflow-y-auto space-y-0.5 pr-0.5">
          {tree.map((node) => renderNode(node, 0))}
        </div>
      </section>

      {/* Culling Flags */}
      <section className="space-y-1.5 pt-2 border-t border-slate-800/80">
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
