import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, Film, Heart, Sliders, Sparkles, Star } from "lucide-react";
import { photoThumbUrl } from "../api";
import type { PhotoItem, TimelineBucket } from "../types";

interface Props {
  items: PhotoItem[];
  total: number;
  hasMore: boolean;
  loadingMore: boolean;
  selectedIds: Set<number>;
  timelineBuckets: TimelineBucket[];
  activeYearMonth: string;
  onSelectYearMonth: (ym: string) => void;
  onToggleSelect: (id: number) => void;
  onOpenLightbox: (id: number) => void;
  onToggleFavorite: (item: PhotoItem) => void;
  onLoadMore: () => void;
}

const CARD_HEIGHT = 206;
const OVERSCAN_ROWS = 3;

export const VirtualizedPhotoGrid: React.FC<Props> = ({
  items,
  total,
  hasMore,
  loadingMore,
  selectedIds,
  timelineBuckets,
  activeYearMonth,
  onSelectYearMonth,
  onToggleSelect,
  onOpenLightbox,
  onToggleFavorite,
  onLoadMore,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [cols, setCols] = useState(5);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportH, setViewportH] = useState(640);
  const [brokenIds, setBrokenIds] = useState<Set<number>>(new Set());

  useEffect(() => {
    setBrokenIds(new Set());
  }, [items]);

  const measure = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const w = el.clientWidth;
    const nextCols = w >= 1450 ? 6 : w >= 1120 ? 5 : w >= 820 ? 4 : w >= 540 ? 3 : 2;
    setCols(nextCols);
    setViewportH(el.clientHeight || 640);
  }, []);

  useEffect(() => {
    measure();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    if (ro && containerRef.current) ro.observe(containerRef.current);
    return () => ro?.disconnect();
  }, [measure]);

  const rowCount = Math.ceil(items.length / cols);
  const totalHeight = rowCount * CARD_HEIGHT;

  const startRow = Math.max(0, Math.floor(scrollTop / CARD_HEIGHT) - OVERSCAN_ROWS);
  const visibleRowCount = Math.ceil(viewportH / CARD_HEIGHT) + OVERSCAN_ROWS * 2;
  const endRow = Math.min(rowCount, startRow + visibleRowCount);

  const visibleSlice = useMemo(() => {
    const rows: { rowIdx: number; rowItems: PhotoItem[] }[] = [];
    for (let r = startRow; r < endRow; r++) {
      rows.push({
        rowIdx: r,
        rowItems: items.slice(r * cols, r * cols + cols),
      });
    }
    return rows;
  }, [items, cols, startRow, endRow]);

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    setScrollTop(el.scrollTop);
    if (hasMore && !loadingMore && el.scrollTop + el.clientHeight >= el.scrollHeight - 420) {
      onLoadMore();
    }
  };

  // Group timeline buckets by year for ultra-clean scrubber pills
  const yearsList = useMemo(() => {
    const seen = new Map<string, TimelineBucket[]>();
    for (const b of timelineBuckets) {
      const arr = seen.get(b.year) || [];
      arr.push(b);
      seen.set(b.year, arr);
    }
    return Array.from(seen.entries());
  }, [timelineBuckets]);

  return (
    <div className="flex gap-3 flex-1 min-h-0">
      {/* Main Virtualized Scroll Grid */}
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="flex-1 min-h-0 overflow-y-auto pr-1 relative rounded-xl border border-slate-800/80 bg-[#080d18] p-3"
      >
        {items.length === 0 ? (
          <div className="h-full min-h-[280px] flex flex-col items-center justify-center text-center text-slate-400 space-y-2">
            <p className="text-sm font-semibold text-slate-200">No photos or videos match this view yet.</p>
            <p className="text-xs text-slate-500 max-w-md">
              Drop photos in D:\credpic (and hit Scan Vault) or drag-and-drop files / Takeout ZIPs in Import &amp; Phone Drop.
            </p>
          </div>
        ) : (
          <div style={{ height: totalHeight + 56, position: "relative" }}>
            {visibleSlice.map(({ rowIdx, rowItems }) => (
              <div
                key={rowIdx}
                style={{
                  position: "absolute",
                  top: rowIdx * CARD_HEIGHT,
                  left: 0,
                  right: 0,
                  height: CARD_HEIGHT - 10,
                  display: "grid",
                  gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
                  gap: "10px",
                }}
              >
                {rowItems.map((item) => {
                  const selected = selectedIds.has(item.id);
                  return (
                    <div
                      key={item.id}
                      onClick={() => onOpenLightbox(item.id)}
                      className={`group relative rounded-xl overflow-hidden border bg-[#0d1424] cursor-pointer transition ${
                        selected
                          ? "border-rose-400 ring-2 ring-rose-500/40"
                          : "border-slate-800/90 hover:border-amber-500/45"
                      }`}
                    >
                      {brokenIds.has(item.id) ? (
                        <div className="w-full h-full flex flex-col items-center justify-center bg-slate-900/90 text-slate-500 text-[10px] px-2 text-center gap-1">
                          <span className="font-semibold text-slate-400">Missing on disk</span>
                          <span>Click Update Vault</span>
                        </div>
                      ) : (
                        <img
                          src={photoThumbUrl(item.id, "sm", item.thumb_version)}
                          alt={item.filename}
                          loading="lazy"
                          onError={() =>
                            setBrokenIds((prev) => {
                              const next = new Set(prev);
                              next.add(item.id);
                              return next;
                            })
                          }
                          className="w-full h-full object-cover transition duration-300 group-hover:scale-[1.03]"
                        />
                      )}

                      {/* Gradient scrim */}
                      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-slate-950/95 via-slate-950/55 to-transparent" />

                      {/* Selection Checkbox */}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleSelect(item.id);
                        }}
                        title="Select item"
                        className={`absolute top-2 left-2 w-6 h-6 rounded-md border flex items-center justify-center transition ${
                          selected
                            ? "bg-rose-500 border-rose-300 text-slate-950 opacity-100"
                            : "bg-slate-950/70 border-slate-600/80 text-transparent opacity-0 group-hover:opacity-100 hover:border-slate-300"
                        }`}
                      >
                        <Check className="w-3.5 h-3.5 stroke-[3]" />
                      </button>

                      {/* Media / Edit / Creation Badges */}
                      <div className="absolute top-2 right-2 flex items-center gap-1">
                        {item.media_type === "raw" && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-500/90 text-slate-950 text-[9px] font-black uppercase">
                            RAW
                          </span>
                        )}
                        {item.media_type === "video" && (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-sky-500/90 text-slate-950 text-[9px] font-black uppercase">
                            <Film className="w-2.5 h-2.5" />
                            {item.duration_sec ? `${Math.round(item.duration_sec)}s` : "VID"}
                          </span>
                        )}
                        {item.parent_id != null && (
                          <span
                            title="AI Lab or Derivative Creation"
                            className="inline-flex items-center px-1.5 py-0.5 rounded bg-fuchsia-500/90 text-slate-950 text-[9px] font-black"
                          >
                            <Sparkles className="w-2.5 h-2.5" />
                          </span>
                        )}
                        {item.has_edits && (
                          <span
                            title="Non-destructive Darkroom edits applied"
                            className="inline-flex items-center px-1.5 py-0.5 rounded bg-emerald-500/90 text-slate-950 text-[9px] font-black"
                          >
                            <Sliders className="w-2.5 h-2.5" />
                          </span>
                        )}
                      </div>

                      {/* Bottom Metadata Strip */}
                      <div className="absolute inset-x-2 bottom-1.5 flex items-end justify-between gap-1 text-[10.5px]">
                        <div className="min-w-0">
                          <div className="font-semibold text-slate-100 truncate">
                            {item.location_label || item.filename}
                          </div>
                          <div className="text-[10px] text-slate-400 flex items-center gap-1.5">
                            <span>{item.captured_date}</span>
                            {item.rating > 0 && (
                              <span className="inline-flex items-center gap-0.5 text-amber-300 font-bold">
                                <Star className="w-2.5 h-2.5 fill-amber-400" />
                                {item.rating}
                              </span>
                            )}
                            {item.flag === "pick" && (
                              <span className="text-emerald-300 font-bold">PICK</span>
                            )}
                            {item.flag === "reject" && (
                              <span className="text-rose-400 font-bold">REJ</span>
                            )}
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onToggleFavorite(item);
                          }}
                          className={`p-1 rounded-full transition ${
                            item.favorite
                              ? "text-rose-400"
                              : "text-slate-400 opacity-0 group-hover:opacity-100 hover:text-rose-300"
                          }`}
                          title={item.favorite ? "Unfavorite" : "Favorite"}
                        >
                          <Heart className={`w-3.5 h-3.5 ${item.favorite ? "fill-rose-400" : ""}`} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}

            {hasMore && (
              <div
                style={{ position: "absolute", bottom: 8, left: 0, right: 0 }}
                className="flex justify-center"
              >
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
        )}
      </div>

      {/* 50k+ Year / Month Timeline Scrubber */}
      {timelineBuckets.length > 0 && (
        <aside className="hidden lg:flex flex-col w-28 shrink-0 rounded-xl border border-slate-800/80 bg-[#0b1120] p-2 overflow-y-auto gap-1.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1">
            Timeline
          </div>
          <button
            type="button"
            onClick={() => onSelectYearMonth("")}
            className={`text-left px-2 py-1 rounded text-[11px] font-semibold transition ${
              !activeYearMonth
                ? "bg-rose-500/20 text-rose-200 border border-rose-500/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            All Dates
          </button>
          {yearsList.map(([yr, buckets]) => (
            <div key={yr} className="space-y-0.5 pt-1 border-t border-slate-800/70">
              <div className="px-1 text-[10px] font-black text-amber-300">{yr}</div>
              {buckets.map((b) => (
                <button
                  key={b.year_month}
                  type="button"
                  onClick={() => onSelectYearMonth(activeYearMonth === b.year_month ? "" : b.year_month)}
                  className={`w-full flex items-center justify-between px-1.5 py-0.5 rounded text-[10.5px] transition ${
                    activeYearMonth === b.year_month
                      ? "bg-amber-500/20 text-amber-200 font-bold"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                  }`}
                >
                  <span>{b.month}</span>
                  <span className="text-[9.5px] opacity-75 tabular-nums">{b.count}</span>
                </button>
              ))}
            </div>
          ))}
        </aside>
      )}
    </div>
  );
};
