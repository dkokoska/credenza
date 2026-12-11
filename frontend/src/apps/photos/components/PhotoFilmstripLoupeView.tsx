import React, { useEffect, useRef, useState } from "react";
import {
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  Flag,
  Heart,
  Info,
  Maximize2,
  Sliders,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { photoMediaUrl, photoThumbUrl, photosApi } from "../api";
import type { PhotoItem } from "../types";

interface Props {
  items: PhotoItem[];
  total: number;
  hasMore: boolean;
  loadingMore: boolean;
  selectedIds: Set<number>;
  onSelectItem: (id: number, index: number, shiftKey: boolean) => void;
  onUpdated: (item: PhotoItem) => void;
  onTrashed: (id: number) => void;
  onOpenLightbox: (id: number) => void;
  onOpenStudio: (item: PhotoItem) => void;
  onOpenAiLab: (item: PhotoItem) => void;
  onLoadMore: () => void;
}

export const PhotoFilmstripLoupeView: React.FC<Props> = ({
  items,
  total,
  hasMore,
  loadingMore,
  selectedIds,
  onSelectItem,
  onUpdated,
  onTrashed,
  onOpenLightbox,
  onOpenStudio,
  onOpenAiLab,
  onLoadMore,
}) => {
  const [activeIndex, setActiveIndex] = useState(0);
  const [autoAdvance, setAutoAdvance] = useState(true);
  const [showHud, setShowHud] = useState(true);
  const stripRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (items.length === 0) {
      setActiveIndex(0);
    } else if (activeIndex >= items.length) {
      setActiveIndex(items.length - 1);
    }
  }, [items.length, activeIndex]);

  const item = items[activeIndex] ?? null;

  // Preload neighbor lg thumbnails for zero-latency arrow culling
  useEffect(() => {
    [activeIndex - 1, activeIndex + 1, activeIndex + 2].forEach((idx) => {
      const target = items[idx];
      if (target && target.media_type !== "video") {
        const img = new Image();
        img.src = photoThumbUrl(target.id, "lg", target.thumb_version);
      }
    });
    if (hasMore && !loadingMore && activeIndex >= items.length - 10) {
      onLoadMore();
    }
  }, [activeIndex, items, hasMore, loadingMore, onLoadMore]);

  // Keep active thumbnail visible in bottom strip
  useEffect(() => {
    const strip = stripRef.current;
    if (!strip || !item) return;
    const node = strip.querySelector(`[data-loupe-idx="${activeIndex}"]`) as HTMLElement | null;
    if (node) {
      node.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
    }
  }, [activeIndex, item]);

  const patchAndMaybeAdvance = async (
    patch: Parameters<typeof photosApi.patchItem>[1],
    advance: boolean
  ) => {
    if (!item) return;
    const updated = await photosApi.patchItem(item.id, patch);
    onUpdated(updated);
    if (advance && autoAdvance && activeIndex < items.length - 1) {
      setActiveIndex((i) => Math.min(items.length - 1, i + 1));
    }
  };

  const trashActive = async () => {
    if (!item) return;
    await photosApi.batchUpdate({ photo_ids: [item.id], action: "trash" });
    onTrashed(item.id);
  };

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const tgt = ev.target as HTMLElement | null;
      if (tgt && (tgt.tagName === "INPUT" || tgt.tagName === "TEXTAREA" || tgt.tagName === "SELECT")) {
        return;
      }
      if (!item) return;
      if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        setActiveIndex((i) => Math.max(0, i - 1));
      } else if (ev.key === "ArrowRight") {
        ev.preventDefault();
        setActiveIndex((i) => Math.min(items.length - 1, i + 1));
      } else if (/^[1-5]$/.test(ev.key)) {
        const val = Number(ev.key);
        void patchAndMaybeAdvance({ rating: item.rating === val ? 0 : val }, true);
      } else if (ev.key.toLowerCase() === "f") {
        void patchAndMaybeAdvance({ favorite: !item.favorite }, false);
      } else if (ev.key.toLowerCase() === "p") {
        void patchAndMaybeAdvance({ flag: item.flag === "pick" ? "unflagged" : "pick" }, true);
      } else if (ev.key.toLowerCase() === "x") {
        void patchAndMaybeAdvance({ flag: item.flag === "reject" ? "unflagged" : "reject" }, true);
      } else if (ev.key === "Delete") {
        ev.preventDefault();
        void trashActive();
      } else if (ev.key.toLowerCase() === "e" && item.media_type !== "video") {
        onOpenStudio(item);
      } else if (ev.key.toLowerCase() === "g" && item.media_type !== "video") {
        onOpenAiLab(item);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (!item) {
    return (
      <div className="flex-1 min-h-0 rounded-xl border border-slate-800/80 bg-[#080d18] flex items-center justify-center text-sm text-slate-400">
        No items loaded for Filmstrip Loupe view.
      </div>
    );
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 rounded-xl border border-slate-800/90 bg-[#070b14] p-2.5">
      {/* Top Loupe Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs shrink-0 px-1">
        <div className="flex items-center gap-2 min-w-0">
          <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 font-mono text-[10.5px] text-amber-300 tabular-nums">
            {activeIndex + 1} / {total.toLocaleString()}
          </span>
          <span className="font-semibold text-slate-100 truncate">{item.filename}</span>
          <span className="text-slate-400">{item.captured_date}</span>
          {item.location_label && <span className="text-amber-300 truncate">{item.location_label}</span>}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <label className="inline-flex items-center gap-1.5 px-2 py-1 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={autoAdvance}
              onChange={(e) => setAutoAdvance(e.target.checked)}
              className="accent-amber-400"
            />
            Auto-advance on 1–5 / P / X
          </label>
          <button
            type="button"
            onClick={() => setShowHud((s) => !s)}
            className={`inline-flex items-center gap-1 px-2 py-1 rounded border text-[11px] ${
              showHud
                ? "bg-slate-800 border-slate-600 text-slate-100"
                : "bg-slate-900 border-slate-800 text-slate-400"
            }`}
          >
            <Info className="w-3 h-3" /> HUD
          </button>
          <button
            type="button"
            onClick={() => onOpenLightbox(item.id)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-700 bg-slate-900 text-slate-200 hover:border-amber-400"
          >
            <Maximize2 className="w-3 h-3" /> Inspector
          </button>
        </div>
      </div>

      {/* Center Stage */}
      <div className="flex-1 min-h-0 relative flex items-center justify-center rounded-xl bg-black/75 border border-slate-800/80 overflow-hidden">
        {activeIndex > 0 && (
          <button
            type="button"
            onClick={() => setActiveIndex((i) => Math.max(0, i - 1))}
            className="absolute left-3 z-10 p-2 rounded-full bg-slate-950/80 border border-slate-700 text-slate-200 hover:text-white"
            title="Previous (←)"
          >
            <ChevronLeft className="w-5 h-5" />
          </button>
        )}

        {item.media_type === "video" ? (
          <video
            key={item.id}
            src={photoMediaUrl(item.id)}
            poster={photoThumbUrl(item.id, "lg", item.thumb_version)}
            controls
            playsInline
            className="max-h-full max-w-full object-contain"
          />
        ) : (
          <img
            key={`${item.id}-${item.thumb_version}`}
            src={photoThumbUrl(item.id, "lg", item.thumb_version)}
            alt={item.filename}
            className="max-h-full max-w-full object-contain select-none"
          />
        )}

        {activeIndex < items.length - 1 && (
          <button
            type="button"
            onClick={() => setActiveIndex((i) => Math.min(items.length - 1, i + 1))}
            className="absolute right-3 z-10 p-2 rounded-full bg-slate-950/80 border border-slate-700 text-slate-200 hover:text-white"
            title="Next (→)"
          >
            <ChevronRight className="w-5 h-5" />
          </button>
        )}

        {/* EXIF & Sharpness HUD */}
        {showHud && (
          <div className="absolute top-3 left-3 z-10 rounded-lg bg-slate-950/85 border border-slate-800 px-3 py-2 text-[11px] text-slate-200 space-y-0.5 backdrop-blur-sm">
            <div className="flex items-center gap-2 font-semibold">
              <Camera className="w-3.5 h-3.5 text-amber-400" />
              <span>{item.camera_model || "Unknown Camera"}</span>
              <span className="text-slate-500">·</span>
              <span className="tabular-nums">{item.width}×{item.height}</span>
              <span className="text-slate-500">·</span>
              <span className="text-emerald-300 tabular-nums">Sharp {item.sharpness.toFixed(0)}</span>
            </div>
            {(item.focal_length_mm || item.aperture || item.shutter_speed || item.iso) && (
              <div className="font-mono text-[10.5px] text-amber-300">
                {[
                  item.focal_length_mm ? `${item.focal_length_mm}mm` : "",
                  item.aperture ? `f/${item.aperture}` : "",
                  item.shutter_speed || "",
                  item.iso ? `ISO ${item.iso}` : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Rapid Culling Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs shrink-0 px-1">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void patchAndMaybeAdvance({ favorite: !item.favorite }, false)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
              item.favorite
                ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                : "bg-slate-900 border-slate-700 text-slate-300"
            }`}
          >
            <Heart className={`w-3.5 h-3.5 ${item.favorite ? "fill-rose-400" : ""}`} />
            Fav (F)
          </button>

          <div className="flex items-center gap-0.5 px-2 py-1 rounded-lg border border-slate-700 bg-slate-900">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                type="button"
                onClick={() => void patchAndMaybeAdvance({ rating: item.rating === n ? 0 : n }, true)}
                className="p-0.5"
              >
                <Star
                  className={`w-3.5 h-3.5 ${
                    n <= item.rating ? "text-amber-400 fill-amber-400" : "text-slate-600"
                  }`}
                />
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => void patchAndMaybeAdvance({ flag: item.flag === "pick" ? "unflagged" : "pick" }, true)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
              item.flag === "pick"
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : "bg-slate-900 border-slate-700 text-slate-300"
            }`}
          >
            <Flag className="w-3.5 h-3.5" /> Pick (P)
          </button>

          <button
            type="button"
            onClick={() => void patchAndMaybeAdvance({ flag: item.flag === "reject" ? "unflagged" : "reject" }, true)}
            className={`px-2.5 py-1 rounded-lg border font-semibold ${
              item.flag === "reject"
                ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                : "bg-slate-900 border-slate-700 text-slate-300"
            }`}
          >
            Reject (X)
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          {item.media_type !== "video" && (
            <>
              <button
                type="button"
                onClick={() => onOpenStudio(item)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 font-semibold"
              >
                <Sliders className="w-3.5 h-3.5" /> Studio (E)
              </button>
              <button
                type="button"
                onClick={() => onOpenAiLab(item)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-fuchsia-500/40 bg-fuchsia-500/15 text-fuchsia-200 font-semibold"
              >
                <Sparkles className="w-3.5 h-3.5" /> AI Lab (G)
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => void trashActive()}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-rose-300"
          >
            <Trash2 className="w-3.5 h-3.5" /> Trash (Del)
          </button>
        </div>
      </div>

      {/* Bottom Scrollable Filmstrip */}
      <div
        ref={stripRef}
        className="h-24 shrink-0 flex items-center gap-1.5 overflow-x-auto rounded-lg bg-[#050810] border border-slate-800/80 p-1.5"
      >
        {items.map((it, idx) => {
          const isCur = idx === activeIndex;
          const isSel = selectedIds.has(it.id);
          return (
            <div
              key={it.id}
              data-loupe-idx={idx}
              onClick={() => setActiveIndex(idx)}
              className={`relative h-full aspect-square shrink-0 rounded-md overflow-hidden cursor-pointer border-2 transition ${
                isCur
                  ? "border-amber-400 ring-2 ring-amber-400/40"
                  : it.flag === "pick"
                  ? "border-emerald-500/70"
                  : it.flag === "reject"
                  ? "border-rose-500/60 opacity-50"
                  : "border-slate-800 hover:border-slate-600"
              }`}
            >
              <img
                src={photoThumbUrl(it.id, "sm", it.thumb_version)}
                alt={it.filename}
                loading="lazy"
                className="w-full h-full object-cover"
              />
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectItem(it.id, idx, e.shiftKey);
                }}
                className={`absolute top-1 left-1 w-4 h-4 rounded border flex items-center justify-center ${
                  isSel
                    ? "bg-rose-500 border-rose-300 text-slate-950"
                    : "bg-slate-950/60 border-slate-600 text-transparent hover:text-slate-300"
                }`}
              >
                <Check className="w-2.5 h-2.5 stroke-[3]" />
              </button>
              {it.rating > 0 && (
                <span className="absolute bottom-0.5 right-0.5 px-1 rounded bg-slate-950/85 text-[9px] font-bold text-amber-300">
                  ★{it.rating}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
