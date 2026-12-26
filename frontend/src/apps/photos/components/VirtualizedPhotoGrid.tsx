import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowUp, Check, CheckSquare, Film, Heart, Sliders, Sparkles, Star, Users } from "lucide-react";
import { photoThumbUrl } from "../api";
import type { PhotoAspectMode, PhotoGroupBy, PhotoItem, TimelineBucket } from "../types";

interface Props {
  items: PhotoItem[];
  total: number;
  hasMore: boolean;
  loadingMore: boolean;
  hasPrev?: boolean;
  loadingPrev?: boolean;
  selectedIds: Set<number>;
  timelineBuckets: TimelineBucket[];
  activeYearMonth: string;
  densityCols: number;
  aspectMode: PhotoAspectMode;
  groupBy: PhotoGroupBy;
  captionMode?: "hover" | "always";
  scrollResetToken?: number;
  prependDelta?: { seq: number; count: number };
  onSelectYearMonth: (ym: string) => void;
  onVisibleYearMonthChange?: (ym: string) => void;
  onSelectItem: (id: number, index: number, shiftKey: boolean) => void;
  onSelectBatch: (ids: number[], select: boolean) => void;
  onOpenLightbox: (id: number) => void;
  onToggleFavorite: (item: PhotoItem) => void;
  onLoadMore: () => void;
  onLoadPrev?: () => void;
}

const MONTH_SHORT: Record<string, string> = {
  "01": "Jan",
  "02": "Feb",
  "03": "Mar",
  "04": "Apr",
  "05": "May",
  "06": "Jun",
  "07": "Jul",
  "08": "Aug",
  "09": "Sep",
  "10": "Oct",
  "11": "Nov",
  "12": "Dec",
};

function formatBucketMonth(m: string): string {
  const clean = (m || "").trim();
  const padded = clean.length === 1 ? `0${clean}` : clean;
  return MONTH_SHORT[padded] || clean;
}

const HEADER_HEIGHT = 38;
const OVERSCAN_PX = 600;
const JUSTIFIED_GAP = 8;

type CardEntry = { item: PhotoItem; flatIndex: number };
type JustifiedEntry = CardEntry & { widthPx: number };

type VirtualRow =
  | {
      kind: "header";
      key: string;
      label: string;
      groupIds: number[];
      top: number;
      height: number;
    }
  | {
      kind: "cards";
      key: string;
      entries: CardEntry[];
      widthsPx?: number[];
      justified?: boolean;
      top: number;
      height: number;
    };

function itemAspectRatio(item: PhotoItem): number {
  if (item.width > 0 && item.height > 0) {
    return Math.max(0.55, Math.min(2.4, item.width / item.height));
  }
  return 1.33;
}

function packJustifiedRows(
  entries: CardEntry[],
  containerWidth: number,
  targetRowHeight: number,
  gap: number
): Array<{ entries: JustifiedEntry[]; rowHeight: number }> {
  const safeWidth = Math.max(240, containerWidth);
  const rows: Array<{ entries: JustifiedEntry[]; rowHeight: number }> = [];
  let rowItems: { entry: CardEntry; ar: number }[] = [];
  let sumAr = 0;

  for (const entry of entries) {
    const ar = itemAspectRatio(entry.item);
    rowItems.push({ entry, ar });
    sumAr += ar;

    const availW = safeWidth - gap * Math.max(0, rowItems.length - 1);
    if (sumAr * targetRowHeight >= availW) {
      const exactH = Math.round(
        Math.max(targetRowHeight * 0.65, Math.min(targetRowHeight * 1.45, availW / sumAr))
      );
      let usedW = 0;
      const packed: JustifiedEntry[] = rowItems.map((ri, idx) => {
        const w =
          idx === rowItems.length - 1
            ? Math.max(60, availW - usedW)
            : Math.max(60, Math.round(ri.ar * exactH));
        usedW += w;
        return { ...ri.entry, widthPx: w };
      });
      rows.push({ entries: packed, rowHeight: exactH });
      rowItems = [];
      sumAr = 0;
    }
  }

  if (rowItems.length > 0) {
    const availW = safeWidth - gap * Math.max(0, rowItems.length - 1);
    const totalNaturalW = sumAr * targetRowHeight;
    const scale = totalNaturalW > availW ? availW / totalNaturalW : 1;
    const rowH = Math.max(90, Math.round(targetRowHeight * scale));
    const packed: JustifiedEntry[] = rowItems.map((ri) => ({
      ...ri.entry,
      widthPx: Math.max(60, Math.min(safeWidth, Math.round(ri.ar * rowH))),
    }));
    rows.push({ entries: packed, rowHeight: rowH });
  }

  return rows;
}

export const VirtualizedPhotoGrid: React.FC<Props> = ({
  items,
  total,
  hasMore,
  loadingMore,
  hasPrev = false,
  loadingPrev = false,
  selectedIds,
  timelineBuckets,
  activeYearMonth,
  densityCols,
  aspectMode,
  groupBy,
  captionMode = "hover",
  scrollResetToken = 0,
  prependDelta,
  onSelectYearMonth,
  onVisibleYearMonthChange,
  onSelectItem,
  onSelectBatch,
  onOpenLightbox,
  onToggleFavorite,
  onLoadMore,
  onLoadPrev,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [cols, setCols] = useState(densityCols || 5);
  const [gridWidth, setGridWidth] = useState(960);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportH, setViewportH] = useState(640);
  const [brokenIds, setBrokenIds] = useState<Set<number>>(new Set());
  const prevTotalHeightRef = useRef(0);
  const lastPrependSeqRef = useRef(0);
  const lastReportedYmRef = useRef("");

  useEffect(() => {
    setBrokenIds(new Set());
  }, [items]);

  const measure = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const w = el.clientWidth;
    const target = Math.max(2, Math.min(10, densityCols || 5));
    const maxFitting = w >= 1450 ? 10 : w >= 1120 ? 8 : w >= 820 ? 6 : w >= 540 ? 4 : 3;
    setCols(Math.min(target, maxFitting));
    setGridWidth(Math.max(240, w - 24));
    setViewportH(el.clientHeight || 640);
  }, [densityCols]);

  useEffect(() => {
    measure();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    if (ro && containerRef.current) ro.observe(containerRef.current);
    return () => ro?.disconnect();
  }, [measure]);

  const cardHeight = cols >= 8 ? 140 : cols >= 6 ? 186 : cols >= 4 ? 224 : 310;
  const targetJustifiedHeight = Math.round(
    Math.max(115, Math.min(300, 340 - (Math.max(2, Math.min(10, densityCols || 5)) - 2) * 28))
  );
  const useLgThumb = cols <= 3 || aspectMode === "justified" && densityCols <= 3;

  const { virtualRows, totalHeight, headerRows } = useMemo(() => {
    const rows: VirtualRow[] = [];
    const headers: Extract<VirtualRow, { kind: "header" }>[] = [];
    let y = hasPrev ? 40 : 0;

    const pushBucketRows = (bucket: CardEntry[], keyPrefix: string) => {
      if (aspectMode === "justified") {
        const packedRows = packJustifiedRows(bucket, gridWidth, targetJustifiedHeight, JUSTIFIED_GAP);
        packedRows.forEach((pr, rIdx) => {
          rows.push({
            kind: "cards",
            key: `${keyPrefix}-j-${rIdx}`,
            entries: pr.entries,
            widthsPx: pr.entries.map((e) => e.widthPx),
            justified: true,
            top: y,
            height: pr.rowHeight + JUSTIFIED_GAP,
          });
          y += pr.rowHeight + JUSTIFIED_GAP;
        });
      } else {
        for (let i = 0; i < bucket.length; i += cols) {
          rows.push({
            kind: "cards",
            key: `${keyPrefix}-${i}`,
            entries: bucket.slice(i, i + cols),
            top: y,
            height: cardHeight,
          });
          y += cardHeight;
        }
      }
    };

    if (groupBy === "none") {
      const flat = items.map((item, flatIndex) => ({ item, flatIndex }));
      pushBucketRows(flat, "row");
    } else {
      const grouped = new Map<string, CardEntry[]>();
      items.forEach((item, idx) => {
        const key =
          groupBy === "month"
            ? item.year_month || "Unknown Date"
            : groupBy === "day"
            ? item.captured_date || "Unknown Date"
            : item.folder_rel || "(Vault Root)";
        const bucket = grouped.get(key) || [];
        bucket.push({ item, flatIndex: idx });
        grouped.set(key, bucket);
      });

      for (const [label, bucket] of grouped.entries()) {
        const groupIds = bucket.map((b) => b.item.id);
        const hRow: Extract<VirtualRow, { kind: "header" }> = {
          kind: "header",
          key: `hdr-${label}`,
          label,
          groupIds,
          top: y,
          height: HEADER_HEIGHT,
        };
        rows.push(hRow);
        headers.push(hRow);
        y += HEADER_HEIGHT;

        pushBucketRows(bucket, `row-${label}`);
      }
    }

    return { virtualRows: rows, totalHeight: y, headerRows: headers };
  }, [items, cols, gridWidth, groupBy, cardHeight, targetJustifiedHeight, aspectMode, hasPrev]);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (prependDelta && prependDelta.seq !== lastPrependSeqRef.current) {
      lastPrependSeqRef.current = prependDelta.seq;
      const addedPx = totalHeight - prevTotalHeightRef.current;
      if (el && addedPx > 0) {
        el.scrollTop += addedPx;
        setScrollTop(el.scrollTop);
      }
    }
    prevTotalHeightRef.current = totalHeight;
  }, [prependDelta, totalHeight]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    el.scrollTop = 0;
    setScrollTop(0);
  }, [scrollResetToken]);

  // O(log N) binary search for visible slice
  const visibleRows = useMemo(() => {
    if (virtualRows.length === 0) return [];
    const minY = Math.max(0, scrollTop - OVERSCAN_PX);
    const maxY = scrollTop + viewportH + OVERSCAN_PX;

    let lo = 0;
    let hi = virtualRows.length - 1;
    let startIdx = 0;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const r = virtualRows[mid];
      if (r.top + r.height >= minY) {
        startIdx = mid;
        hi = mid - 1;
      } else {
        lo = mid + 1;
      }
    }

    const out: VirtualRow[] = [];
    for (let i = startIdx; i < virtualRows.length; i++) {
      const r = virtualRows[i];
      if (r.top > maxY) break;
      out.push(r);
    }
    return out;
  }, [virtualRows, scrollTop, viewportH]);

  const activeStickyHeader = useMemo(() => {
    if (groupBy === "none" || headerRows.length === 0) return null;
    let current = headerRows[0];
    for (const h of headerRows) {
      if (h.top <= scrollTop + 4) current = h;
      else break;
    }
    return current;
  }, [groupBy, headerRows, scrollTop]);

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    setScrollTop(el.scrollTop);
    if (hasPrev && !loadingPrev && el.scrollTop < 320) {
      onLoadPrev?.();
    }
    if (hasMore && !loadingMore && el.scrollTop + el.clientHeight >= el.scrollHeight - 420) {
      onLoadMore();
    }
  };

  const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    if (!hasPrev || loadingPrev || e.deltaY >= 0) return;
    const el = containerRef.current;
    if (el && el.scrollTop < 120) {
      onLoadPrev?.();
    }
  };

  useEffect(() => {
    if (!onVisibleYearMonthChange || visibleRows.length === 0) return;
    const topCard = visibleRows.find(
      (r): r is Extract<VirtualRow, { kind: "cards" }> =>
        r.kind === "cards" && r.top + r.height > scrollTop + 20
    );
    const ym = topCard?.entries[0]?.item.year_month || "";
    if (ym && ym !== lastReportedYmRef.current) {
      lastReportedYmRef.current = ym;
      onVisibleYearMonthChange(ym);
    }
  }, [visibleRows, scrollTop, onVisibleYearMonthChange]);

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

  const renderGroupBar = (label: string, groupIds: number[]) => {
    const allSel = groupIds.length > 0 && groupIds.every((id) => selectedIds.has(id));
    return (
      <div className="flex items-center justify-between gap-2 px-2.5 py-1 rounded-lg bg-[#0d1424]/95 border border-slate-800/90 text-xs">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-bold text-amber-300 truncate">{label}</span>
          <span className="text-[10.5px] text-slate-400 tabular-nums">({groupIds.length})</span>
        </div>
        <button
          type="button"
          onClick={() => onSelectBatch(groupIds, !allSel)}
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10.5px] font-semibold border transition ${
            allSel
              ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
              : "bg-slate-900 border-slate-700 text-slate-300 hover:border-amber-400"
          }`}
        >
          <CheckSquare className="w-3 h-3" />
          {allSel ? "Deselect Group" : `Select All (${groupIds.length})`}
        </button>
      </div>
    );
  };

  return (
    <div className="flex gap-3 flex-1 min-h-0">
      {/* Main Virtualized Scroll Grid */}
      <div className="flex-1 min-w-0 min-h-0 flex flex-col relative rounded-xl border border-slate-800/80 bg-[#080d18]">
        {activeStickyHeader && items.length > 0 && (
          <div className="shrink-0 px-3 pt-2 pb-1 bg-[#080d18]/95 border-b border-slate-800/60 z-10">
            {renderGroupBar(activeStickyHeader.label, activeStickyHeader.groupIds)}
          </div>
        )}

        <div
          ref={containerRef}
          onScroll={handleScroll}
          onWheel={handleWheel}
          className="flex-1 min-h-0 overflow-y-auto p-3 relative"
        >
          {items.length === 0 ? (
            <div className="h-full min-h-[280px] flex flex-col items-center justify-center text-center text-slate-400 space-y-2">
              <p className="text-sm font-semibold text-slate-200">No photos or videos match this view yet.</p>
              <p className="text-xs text-slate-500 max-w-md">
                Drop photos in your vault folder and click Update Vault, or adjust your active filters.
              </p>
            </div>
          ) : (
            <div style={{ height: totalHeight + 56, position: "relative" }}>
              {hasPrev && (
                <div
                  style={{ position: "absolute", top: 0, left: 0, right: 0 }}
                  className="flex justify-center pb-2"
                >
                  <button
                    type="button"
                    onClick={() => onLoadPrev?.()}
                    disabled={loadingPrev}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-lg border border-slate-700 bg-slate-900/90 text-[11px] font-semibold text-slate-200 hover:border-amber-500/50 disabled:opacity-60"
                  >
                    <ArrowUp className="w-3 h-3 text-amber-300" />
                    {loadingPrev ? "Loading newer..." : "Scroll up or click to load newer"}
                  </button>
                </div>
              )}
              {visibleRows.map((vRow) => {
                if (vRow.kind === "header") {
                  return (
                    <div
                      key={vRow.key}
                      style={{
                        position: "absolute",
                        top: vRow.top,
                        left: 0,
                        right: 0,
                        height: vRow.height - 6,
                      }}
                    >
                      {renderGroupBar(vRow.label, vRow.groupIds)}
                    </div>
                  );
                }

                const isJustified = Boolean(vRow.justified);
                return (
                  <div
                    key={vRow.key}
                    style={
                      isJustified
                        ? {
                            position: "absolute",
                            top: vRow.top,
                            left: 0,
                            right: 0,
                            height: vRow.height - JUSTIFIED_GAP,
                            display: "flex",
                            alignItems: "stretch",
                            gap: `${JUSTIFIED_GAP}px`,
                          }
                        : {
                            position: "absolute",
                            top: vRow.top,
                            left: 0,
                            right: 0,
                            height: vRow.height - 10,
                            display: "grid",
                            gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
                            gap: "10px",
                          }
                    }
                  >
                    {vRow.entries.map(({ item, flatIndex }, eIdx) => {
                      const selected = selectedIds.has(item.id);
                      const cardW = vRow.widthsPx?.[eIdx];
                      return (
                        <div
                          key={item.id}
                          style={
                            isJustified && cardW != null
                              ? { width: cardW, height: vRow.height - JUSTIFIED_GAP, flexShrink: 0 }
                              : undefined
                          }
                          onClick={(e) => {
                            if (e.shiftKey) {
                              e.preventDefault();
                              onSelectItem(item.id, flatIndex, true);
                            } else {
                              onOpenLightbox(item.id);
                            }
                          }}
                          className={`group relative rounded-xl overflow-hidden border bg-[#0d1424] cursor-pointer transition ${
                            selected
                              ? "border-rose-400 ring-2 ring-rose-500/40"
                              : item.flag === "reject"
                              ? "border-rose-900/60 opacity-60 hover:opacity-100"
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
                              src={photoThumbUrl(item.id, useLgThumb ? "lg" : "sm", item.thumb_version)}
                              alt={item.filename}
                              loading="lazy"
                              onError={() =>
                                setBrokenIds((prev) => {
                                  const next = new Set(prev);
                                  next.add(item.id);
                                  return next;
                                })
                              }
                              className={`w-full h-full transition duration-300 ${
                                aspectMode === "contain"
                                  ? "object-contain bg-[#050912] p-0.5"
                                  : "object-cover group-hover:scale-[1.03]"
                              }`}
                            />
                          )}

                          {/* Persistent Family Name Pill (when captions are hover-only) */}
                          {captionMode === "hover" &&
                            cols <= 8 &&
                            item.people_names &&
                            item.people_names.length > 0 && (
                              <span
                                title={item.people_names.join(", ")}
                                className="pointer-events-none absolute bottom-2 left-2 max-w-[calc(100%-2.75rem)] inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md bg-slate-950/75 border border-emerald-400/35 backdrop-blur-[2px] text-[10px] font-semibold text-emerald-200 truncate group-hover:opacity-0 transition-opacity"
                              >
                                <Users className="w-2.5 h-2.5 text-emerald-300 shrink-0" />
                                <span className="truncate">
                                  {item.people_names.length <= 2
                                    ? item.people_names.join(", ")
                                    : `${item.people_names.slice(0, 2).join(", ")} +${
                                        item.people_names.length - 2
                                      }`}
                                </span>
                              </span>
                            )}

                          {/* Persistent Favorite Corner Indicator (when captions are hover-only) */}
                          {captionMode === "hover" && item.favorite && (
                            <span
                              title="Favorite"
                              className="pointer-events-none absolute bottom-2 right-2 p-1 rounded-full bg-slate-950/60 backdrop-blur-[2px] text-rose-400 group-hover:opacity-0 transition-opacity"
                            >
                              <Heart className="w-3 h-3 fill-rose-400" />
                            </span>
                          )}

                          {/* Gradient scrim */}
                          <div
                            className={`pointer-events-none absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-slate-950/95 via-slate-950/55 to-transparent transition-opacity ${
                              captionMode === "hover" ? "opacity-0 group-hover:opacity-100" : "opacity-100"
                            }`}
                          />

                          {/* Selection Checkbox (supports Shift+Click range) */}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectItem(item.id, flatIndex, e.shiftKey);
                            }}
                            title="Select item (Shift+Click for range)"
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
                          {cols <= 8 && (
                            <div
                              className={`absolute inset-x-2 bottom-1.5 flex items-end justify-between gap-1 text-[10.5px] transition-opacity ${
                                captionMode === "hover" ? "opacity-0 group-hover:opacity-100" : "opacity-100"
                              }`}
                            >
                              <div className="min-w-0">
                                {item.people_names && item.people_names.length > 0 && (
                                  <div className="flex items-center gap-1 text-[10px] font-semibold text-emerald-300 truncate">
                                    <Users className="w-2.5 h-2.5 shrink-0" />
                                    <span className="truncate">{item.people_names.join(", ")}</span>
                                  </div>
                                )}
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
                          )}
                        </div>
                      );
                    })}
                  </div>
                );
              })}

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
      </div>

      {/* Sleek Year / Month Timeline Scrubber */}
      {timelineBuckets.length > 0 && (
        <aside className="hidden lg:flex flex-col w-20 shrink-0 rounded-xl border border-slate-800/80 bg-[#0b1120] p-1.5 overflow-y-auto gap-1">
          <button
            type="button"
            onClick={() => onSelectYearMonth("")}
            className={`text-center px-1.5 py-1 rounded-md text-[10.5px] font-semibold transition ${
              !activeYearMonth
                ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                : "text-slate-400 hover:text-slate-200 border border-transparent"
            }`}
          >
            All
          </button>
          {yearsList.map(([yr, buckets]) => (
            <div key={yr} className="space-y-0.5 pt-1 border-t border-slate-800/70">
              <div className="px-1 text-[10px] font-bold text-amber-300/90 tabular-nums">{yr}</div>
              {buckets.map((b) => (
                <button
                  key={b.year_month}
                  type="button"
                  title={`${formatBucketMonth(b.month)} ${yr}: ${b.count.toLocaleString()} items`}
                  onClick={() => onSelectYearMonth(b.year_month)}
                  className={`w-full flex items-center justify-between px-1.5 py-0.5 rounded text-[10px] transition ${
                    activeYearMonth === b.year_month
                      ? "bg-amber-500/20 text-amber-200 font-bold"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                  }`}
                >
                  <span>{formatBucketMonth(b.month)}</span>
                  <span className="text-[9px] opacity-60 tabular-nums">{b.count}</span>
                </button>
              ))}
            </div>
          ))}
        </aside>
      )}
    </div>
  );
};
