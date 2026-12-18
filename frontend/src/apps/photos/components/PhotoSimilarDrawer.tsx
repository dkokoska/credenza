import React, { useCallback, useEffect, useState } from "react";
import {
  CheckSquare,
  FolderPlus,
  Heart,
  Loader2,
  ScanSearch,
  Sparkles,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoAlbum, PhotoItem, SimilarPhotosResponse } from "../types";

interface Props {
  anchor: PhotoItem | null;
  albums: PhotoAlbum[];
  onClose: () => void;
  onOpenLightbox: (item: PhotoItem) => void;
  onPivotAnchor: (item: PhotoItem) => void;
  onMutated: () => void;
}

export const PhotoSimilarDrawer: React.FC<Props> = ({
  anchor,
  albums,
  onClose,
  onOpenLightbox,
  onPivotAnchor,
  onMutated,
}) => {
  const [mode, setMode] = useState<"hybrid" | "visual" | "people">("hybrid");
  const [data, setData] = useState<SimilarPhotosResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [targetAlbumId, setTargetAlbumId] = useState<string>("");
  const [indexingVisuals, setIndexingVisuals] = useState(false);
  const [batchBusy, setBatchBusy] = useState(false);
  const [brokenThumbs, setBrokenThumbs] = useState<Set<number>>(new Set());

  const loadSimilar = useCallback(async (photoId: number, simMode: "hybrid" | "visual" | "people") => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await photosApi.findSimilarPhotos(photoId, {
        mode: simMode,
        limit: 42,
      });
      setData(res);
      setIndexingVisuals(Boolean(res.visual_index?.progress?.running));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not find similar photos.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!anchor?.id) {
      setData(null);
      setSelectedIds(new Set());
      return;
    }
    setSelectedIds(new Set());
    void loadSimilar(anchor.id, mode);
  }, [anchor?.id, mode, loadSimilar]);

  // Poll visual embedding indexer while active
  useEffect(() => {
    if (!indexingVisuals || !anchor?.id) return;
    let active = true;
    const timer = window.setInterval(() => {
      photosApi
        .getVisualIndexStatus()
        .then((st) => {
          if (!active) return;
          setData((prev) => (prev ? { ...prev, visual_index: st } : prev));
          if (!st.progress.running) {
            setIndexingVisuals(false);
            window.clearInterval(timer);
            void loadSimilar(anchor.id, mode);
          }
        })
        .catch(() => {});
    }, 800);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [indexingVisuals, anchor?.id, mode, loadSimilar]);

  const handleStartVisualIndex = async () => {
    if (indexingVisuals) return;
    setErrorMsg(null);
    try {
      const st = await photosApi.startVisualIndex({ limit: 2000, background: true });
      setIndexingVisuals(Boolean(st.progress?.running ?? true));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not start visual indexing.");
    }
  };

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const runBatchAction = async (action: "favorite" | "trash" | "album") => {
    const ids = Array.from(selectedIds);
    if (!ids.length || batchBusy) return;
    setBatchBusy(true);
    setErrorMsg(null);
    try {
      if (action === "favorite") {
        await photosApi.batchUpdate({ photo_ids: ids, favorite: true });
      } else if (action === "trash") {
        await photosApi.batchUpdate({ photo_ids: ids, action: "trash" });
      } else if (action === "album" && targetAlbumId) {
        await photosApi.modifyAlbumItems(Number(targetAlbumId), ids, "add");
        setTargetAlbumId("");
      }
      setSelectedIds(new Set());
      onMutated();
      if (anchor?.id) {
        void loadSimilar(anchor.id, mode);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Batch update failed.");
    } finally {
      setBatchBusy(false);
    }
  };

  if (!anchor) return null;

  const vis = data?.visual_index;
  const visPct =
    vis && vis.total > 0 ? Math.min(100, Math.round((vis.indexed / vis.total) * 100)) : 0;

  return (
    <div
      className="fixed inset-0 z-40 bg-slate-950/75 backdrop-blur-sm flex justify-end"
      onClick={onClose}
    >
      <div
        className="w-full max-w-5xl h-full bg-[#090f1d] border-l border-slate-800 shadow-2xl flex flex-col overflow-hidden text-xs"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 bg-[#0d1424]">
          <div className="flex items-center gap-3 min-w-0">
            <img
              src={photoThumbUrl(anchor.id, "sm", anchor.thumb_version)}
              alt={anchor.filename}
              className="w-12 h-12 rounded-lg object-cover border border-amber-400/60 shrink-0 bg-slate-900"
              onError={(e) => {
                e.currentTarget.style.display = "none";
              }}
            />
            <div className="min-w-0">
              <div className="font-bold text-slate-100 text-sm flex items-center gap-2">
                <ScanSearch className="w-4 h-4 text-sky-400 shrink-0" />
                <span>Similar Photos</span>
                <span className="text-[11px] font-normal text-slate-400 truncate">
                  matching {anchor.filename}
                </span>
              </div>
              <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-2 mt-0.5">
                {anchor.captured_date && <span>{anchor.captured_date}</span>}
                {anchor.ai_scene && (
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                    {anchor.ai_scene}
                  </span>
                )}
                {vis && (
                  <span className="text-sky-300/90">
                    Visual Index: {vis.indexed}/{vis.total} ({visPct}%)
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Mode Switcher */}
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              {([
                { id: "hybrid", label: "Hybrid" },
                { id: "visual", label: "Visual" },
                { id: "people", label: "Same People" },
              ] as const).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMode(m.id)}
                  className={`px-2.5 py-1 rounded-md font-semibold transition ${
                    mode === m.id
                      ? "bg-sky-500 text-slate-950"
                      : "text-slate-300 hover:text-white"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {vis?.available && (vis.indexed < vis.total || indexingVisuals) && (
              <button
                type="button"
                disabled={indexingVisuals}
                onClick={() => void handleStartVisualIndex()}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/40 text-violet-200 font-semibold disabled:opacity-60"
                title="Compute ResNet50 visual embeddings locally on your GPU/CPU for deeper match accuracy"
              >
                {indexingVisuals ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5" />
                )}
                {indexingVisuals
                  ? `Indexing (${vis.progress.processed}/${vis.progress.total_candidates})...`
                  : "Index Visuals (GPU)"}
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 hover:text-white"
              title="Close Similar Photos"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Multi-Select Action Bar */}
        {selectedIds.size > 0 && (
          <div className="px-4 py-2 bg-sky-500/10 border-b border-sky-500/30 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-bold text-sky-200">{selectedIds.size} selected</span>
              <button
                type="button"
                onClick={() => setSelectedIds(new Set())}
                className="text-slate-400 hover:text-white"
              >
                Clear
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <select
                value={targetAlbumId}
                onChange={(e) => setTargetAlbumId(e.target.value)}
                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
              >
                <option value="">Add to album...</option>
                {albums.map((a) => (
                  <option key={a.id} value={String(a.id)}>
                    {a.name}
                  </option>
                ))}
              </select>
              {targetAlbumId && (
                <button
                  type="button"
                  disabled={batchBusy}
                  onClick={() => void runBatchAction("album")}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500 text-slate-950 font-bold"
                >
                  <FolderPlus className="w-3.5 h-3.5" /> Add
                </button>
              )}
              <button
                type="button"
                disabled={batchBusy}
                onClick={() => void runBatchAction("favorite")}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-rose-500/20 border border-rose-500/40 text-rose-200 font-semibold"
              >
                <Heart className="w-3.5 h-3.5" /> Favorite
              </button>
              <button
                type="button"
                disabled={batchBusy}
                onClick={() => void runBatchAction("trash")}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-rose-300 font-semibold"
              >
                <Trash2 className="w-3.5 h-3.5" /> Move to .trash
              </button>
            </div>
          </div>
        )}

        {errorMsg && (
          <div className="mx-4 mt-3 p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
            {errorMsg}
          </div>
        )}

        {/* Results Grid */}
        <div className="flex-1 overflow-y-auto p-4">
          {loading ? (
            <div className="py-16 flex items-center justify-center gap-2 text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-sky-400" /> Finding visually &amp; semantically similar photos...
            </div>
          ) : !data || data.results.length === 0 ? (
            <div className="py-16 text-center space-y-2 text-slate-400">
              <div className="text-slate-200 font-semibold text-sm">
                No similar matches found in {mode} mode
              </div>
              <p className="max-w-md mx-auto">
                {mode === "people"
                  ? "This photo may not have tagged people in common with other shots yet—try Hybrid or Visual mode."
                  : vis && vis.available && vis.indexed < vis.total
                  ? "Click Index Visuals (GPU) above to compute deep visual similarity embeddings across your vault."
                  : "Try switching between Hybrid and Visual modes."}
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
              {data.results.map(({ item, match_pct, reasons }) => {
                const isSel = selectedIds.has(item.id);
                return (
                  <div
                    key={item.id}
                    className={`rounded-xl border overflow-hidden flex flex-col justify-between bg-[#0d1424] transition ${
                      isSel ? "border-sky-400 ring-1 ring-sky-400/40" : "border-slate-800 hover:border-slate-700"
                    }`}
                  >
                    <div className="relative aspect-[4/3] bg-slate-950 overflow-hidden">
                      {!brokenThumbs.has(item.id) ? (
                        <button
                          type="button"
                          onClick={() => onOpenLightbox(item)}
                          className="w-full h-full block"
                          title={`Open ${item.filename} in Lightbox`}
                        >
                          <img
                            src={photoThumbUrl(item.id, "sm", item.thumb_version)}
                            alt={item.filename}
                            loading="lazy"
                            onError={() => setBrokenThumbs((prev) => new Set(prev).add(item.id))}
                            className="w-full h-full object-cover hover:scale-105 transition duration-200"
                          />
                        </button>
                      ) : (
                        <div className="w-full h-full flex items-center justify-center text-slate-600">
                          No Preview
                        </div>
                      )}

                      <button
                        type="button"
                        onClick={() => toggleSelect(item.id)}
                        className="absolute top-2 left-2 p-1 rounded bg-slate-950/85 border border-slate-700 text-slate-200 hover:text-sky-300"
                        title={isSel ? "Deselect" : "Select"}
                      >
                        {isSel ? (
                          <CheckSquare className="w-3.5 h-3.5 text-sky-400" />
                        ) : (
                          <Square className="w-3.5 h-3.5" />
                        )}
                      </button>

                      <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded bg-slate-950/90 border border-sky-500/40 text-sky-200 text-[10px] font-bold">
                        {match_pct}% match
                      </span>
                    </div>

                    <div className="p-2.5 space-y-1.5">
                      <div className="flex items-center justify-between gap-1 text-[10.5px]">
                        <span className="text-slate-200 font-medium truncate">{item.filename}</span>
                        <span className="text-slate-500 shrink-0">{item.captured_date}</span>
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {reasons.map((rs) => (
                          <span
                            key={rs}
                            className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300 text-[10px]"
                          >
                            {rs}
                          </span>
                        ))}
                      </div>
                      <div className="flex items-center gap-1.5 pt-1 border-t border-slate-800/80">
                        <button
                          type="button"
                          onClick={() => onOpenLightbox(item)}
                          className="flex-1 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[10.5px] font-medium"
                        >
                          Inspect
                        </button>
                        <button
                          type="button"
                          onClick={() => onPivotAnchor(item)}
                          className="px-2 py-1 rounded bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/35 text-sky-200 text-[10.5px] font-semibold inline-flex items-center gap-1"
                          title="Find photos similar to this one"
                        >
                          <ScanSearch className="w-3 h-3" />
                          Pivot
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
