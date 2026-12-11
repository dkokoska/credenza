import React from "react";
import { ArrowDown, ArrowUp, Check, Flag, Heart, Star } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoItem, PhotoSortBy, PhotoSortDir } from "../types";

interface Props {
  items: PhotoItem[];
  total: number;
  hasMore: boolean;
  loadingMore: boolean;
  selectedIds: Set<number>;
  sortBy: PhotoSortBy;
  sortDir: PhotoSortDir;
  onSortHeader: (field: PhotoSortBy) => void;
  onSelectItem: (id: number, index: number, shiftKey: boolean) => void;
  onOpenLightbox: (id: number) => void;
  onUpdated: (item: PhotoItem) => void;
  onLoadMore: () => void;
}

export const PhotoMetadataTableView: React.FC<Props> = ({
  items,
  total,
  hasMore,
  loadingMore,
  selectedIds,
  sortBy,
  sortDir,
  onSortHeader,
  onSelectItem,
  onOpenLightbox,
  onUpdated,
  onLoadMore,
}) => {
  const SortHead: React.FC<{ field: PhotoSortBy; label: string; align?: string }> = ({
    field,
    label,
    align = "text-left",
  }) => {
    const active = sortBy === field;
    return (
      <th className={`px-2.5 py-2 font-bold uppercase tracking-wider text-[10px] ${align}`}>
        <button
          type="button"
          onClick={() => onSortHeader(field)}
          className={`inline-flex items-center gap-1 hover:text-amber-300 ${
            active ? "text-amber-300" : "text-slate-400"
          }`}
        >
          <span>{label}</span>
          {active && (sortDir === "asc" ? <ArrowUp className="w-3 h-3" /> : <ArrowDown className="w-3 h-3" />)}
        </button>
      </th>
    );
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col rounded-xl border border-slate-800/80 bg-[#080d18] overflow-hidden">
      <div className="flex-1 min-h-0 overflow-auto">
        <table className="w-full text-xs border-collapse">
          <thead className="sticky top-0 z-10 bg-[#0d1424] border-b border-slate-800">
            <tr>
              <th className="w-10 px-2.5 py-2 text-center text-[10px] text-slate-400">Sel</th>
              <th className="w-14 px-2 py-2 text-left text-[10px] text-slate-400">Thumb</th>
              <SortHead field="filename" label="Filename" />
              <SortHead field="folder" label="Folder" />
              <SortHead field="captured_at" label="Captured" />
              <SortHead field="resolution" label="Dimensions" align="text-right" />
              <SortHead field="file_size" label="Size" align="text-right" />
              <th className="px-2.5 py-2 text-left text-[10px] font-bold uppercase tracking-wider text-slate-400">
                Camera / Location
              </th>
              <SortHead field="sharpness" label="Sharp" align="text-right" />
              <SortHead field="rating" label="Rating / Flag" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {items.map((it, idx) => {
              const sel = selectedIds.has(it.id);
              return (
                <tr
                  key={it.id}
                  onDoubleClick={() => onOpenLightbox(it.id)}
                  className={`h-12 cursor-pointer transition ${
                    sel ? "bg-rose-500/10" : "hover:bg-slate-900/70"
                  }`}
                >
                  <td className="px-2.5 text-center">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectItem(it.id, idx, e.shiftKey);
                      }}
                      className={`w-5 h-5 rounded border inline-flex items-center justify-center ${
                        sel
                          ? "bg-rose-500 border-rose-300 text-slate-950"
                          : "bg-slate-900 border-slate-700 text-transparent hover:border-slate-400"
                      }`}
                    >
                      <Check className="w-3 h-3 stroke-[3]" />
                    </button>
                  </td>
                  <td className="px-2 py-1" onClick={() => onOpenLightbox(it.id)}>
                    <img
                      src={photoThumbUrl(it.id, "sm", it.thumb_version)}
                      alt={it.filename}
                      loading="lazy"
                      className="w-10 h-10 rounded object-cover border border-slate-800"
                    />
                  </td>
                  <td className="px-2.5 font-medium text-slate-100 max-w-[200px] truncate" onClick={() => onOpenLightbox(it.id)}>
                    {it.filename}
                  </td>
                  <td className="px-2.5 text-slate-400 max-w-[180px] truncate font-mono text-[11px]">
                    {it.folder_rel || "(root)"}
                  </td>
                  <td className="px-2.5 text-slate-300 tabular-nums whitespace-nowrap">
                    {it.captured_date}
                  </td>
                  <td className="px-2.5 text-right text-slate-300 tabular-nums whitespace-nowrap">
                    {it.width}×{it.height}
                  </td>
                  <td className="px-2.5 text-right text-slate-400 tabular-nums whitespace-nowrap">
                    {(it.file_size / (1024 * 1024)).toFixed(2)} MB
                  </td>
                  <td className="px-2.5 text-slate-300 max-w-[200px] truncate">
                    {[it.camera_model, it.location_label].filter(Boolean).join(" · ") || "—"}
                  </td>
                  <td className="px-2.5 text-right text-emerald-300 tabular-nums">
                    {it.sharpness.toFixed(0)}
                  </td>
                  <td className="px-2.5 whitespace-nowrap">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => void photosApi.patchItem(it.id, { favorite: !it.favorite }).then(onUpdated)}
                        className={it.favorite ? "text-rose-400" : "text-slate-600 hover:text-rose-300"}
                      >
                        <Heart className={`w-3.5 h-3.5 ${it.favorite ? "fill-rose-400" : ""}`} />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void photosApi
                            .patchItem(it.id, { flag: it.flag === "pick" ? "unflagged" : "pick" })
                            .then(onUpdated)
                        }
                        className={it.flag === "pick" ? "text-emerald-400" : "text-slate-600 hover:text-emerald-300"}
                        title="Toggle Pick"
                      >
                        <Flag className="w-3.5 h-3.5" />
                      </button>
                      <span className="inline-flex items-center gap-0.5 text-amber-300 font-bold tabular-nums">
                        <Star className={`w-3 h-3 ${it.rating > 0 ? "fill-amber-400" : "text-slate-600"}`} />
                        {it.rating}
                      </span>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {hasMore && (
        <div className="p-2 border-t border-slate-800 flex justify-center bg-[#0b1120]">
          <button
            type="button"
            onClick={onLoadMore}
            disabled={loadingMore}
            className="px-4 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-xs font-semibold text-slate-200 hover:border-amber-500/50"
          >
            {loadingMore ? "Loading..." : `Load more (${items.length} of ${total.toLocaleString()})`}
          </button>
        </div>
      )}
    </div>
  );
};
