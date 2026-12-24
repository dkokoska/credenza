import React, { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Columns3, EyeOff, Image as ImageIcon, Maximize, Pause, Play, RefreshCw, Shuffle, Sparkles } from "lucide-react";
import { photoThumbUrl, photosApi } from "../../apps/photos/api";
import type { PhotoAlbum, PhotoItem } from "../../apps/photos/types";

interface Props {
  requestedSource?: { source: string; nonce: number } | null;
  onNavigateMain?: (hash: string) => void;
}

export const DeskFrameView: React.FC<Props> = ({ requestedSource, onNavigateMain }) => {
  const [items, setItems] = useState<PhotoItem[]>([]);
  const [albums, setAlbums] = useState<PhotoAlbum[]>([]);
  const [source, setSource] = useState("favorites");
  const [layoutMode, setLayoutMode] = useState<"triptych3" | "strip4" | "single">("triptych3");
  const [fitMode, setFitMode] = useState<"contain" | "cover">("contain");
  const [intervalSec, setIntervalSec] = useState(12);
  const [paused, setPaused] = useState(false);
  const [shuffled, setShuffled] = useState(false);
  const [cleanFilter, setCleanFilter] = useState(true);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    photosApi.listAlbums().then(setAlbums).catch(() => {});
  }, []);

  useEffect(() => {
    if (requestedSource?.source) {
      setSource(requestedSource.source);
    }
  }, [requestedSource]);

  const loadFeed = async (src: string, clean = cleanFilter) => {
    setLoading(true);
    try {
      const params: Parameters<typeof photosApi.listItems>[0] = {
        limit: 160,
        media_type: "photo",
        hide_rejects: true,
        clean_showcase: clean,
      };
      if (src === "favorites") params.favorites_only = true;
      else if (src === "on_this_day") params.on_this_day = true;
      else if (src.startsWith("album:")) params.album_id = Number(src.slice(6));

      let res = await photosApi.listItems(params);
      if (res.items.length === 0 && src === "favorites") {
        res = await photosApi.listItems({
          limit: 100,
          media_type: "photo",
          hide_rejects: true,
          clean_showcase: clean,
        });
      }
      const imgs = res.items.filter((x) => x.media_type !== "video");
      setItems(shuffled ? [...imgs].sort(() => Math.random() - 0.5) : imgs);
      setOffset(0);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadFeed(source, cleanFilter);
  }, [source, shuffled, cleanFilter]);

  const handleHidePhoto = (e: React.MouseEvent, photoId: number) => {
    e.stopPropagation();
    setItems((prev) => prev.filter((x) => x.id !== photoId));
    void photosApi.patchItem(photoId, { flag: "reject" }).catch(() => {});
  };

  useEffect(() => {
    if (paused || items.length <= 1) return;
    const id = window.setInterval(() => {
      setOffset((o) => (o + 1) % items.length);
    }, intervalSec * 1000);
    return () => window.clearInterval(id);
  }, [paused, items.length, intervalSec]);

  const visibleCount = layoutMode === "strip4" ? 4 : layoutMode === "triptych3" ? 3 : 1;
  const visibleItems = useMemo(() => {
    if (items.length === 0) return [];
    const out: PhotoItem[] = [];
    const count = Math.min(visibleCount, items.length);
    for (let i = 0; i < count; i++) {
      out.push(items[(offset + i) % items.length]);
    }
    return out;
  }, [items, offset, visibleCount]);

  return (
    <div className="flex-1 min-h-0 h-full flex flex-col bg-[#060911] p-3 gap-2.5 overflow-hidden">
      {/* Compact Top Control Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 rounded-xl border border-slate-800/80 bg-[#0c1220]/90 text-xs shrink-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 font-bold uppercase tracking-wider text-rose-300">
            <ImageIcon className="w-4 h-4" /> Darkroom Frame
          </span>
          <select
            value={source}
            onChange={(e) => setSource(e.target.value)}
            className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          >
            <option value="favorites">Favorites Showcase</option>
            <option value="on_this_day">On This Day Memories</option>
            <option value="all">Full Photo Archive</option>
            {albums.map((a) => (
              <option key={a.id} value={`album:${a.id}`}>
                Album: {a.name} ({a.item_count})
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg p-0.5">
            {(
              [
                ["triptych3", "3-Up Triptych", <Columns3 className="w-3.5 h-3.5" />],
                ["strip4", "4-Up Filmstrip", <Columns3 className="w-3.5 h-3.5" />],
                ["single", "Single Feature", <Maximize className="w-3.5 h-3.5" />],
              ] as const
            ).map(([k, lbl, ic]) => (
              <button
                key={k}
                type="button"
                onClick={() => setLayoutMode(k)}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded font-semibold ${
                  layoutMode === k
                    ? "bg-rose-500/20 text-rose-200 border border-rose-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {ic}
                {lbl}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-0.5 bg-slate-950 border border-slate-800 rounded-lg p-0.5">
            {(
              [
                ["contain", "Fit"],
                ["cover", "Fill"],
              ] as const
            ).map(([mode, lbl]) => (
              <button
                key={mode}
                type="button"
                onClick={() => setFitMode(mode)}
                title={
                  mode === "contain"
                    ? "Fit entire photo without cropping"
                    : "Fill frame edge-to-edge"
                }
                className={`px-2 py-0.5 rounded font-semibold ${
                  fitMode === mode
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <select
            value={intervalSec}
            onChange={(e) => setIntervalSec(Number(e.target.value))}
            className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            title="Rotation interval"
          >
            <option value={8}>8s</option>
            <option value={12}>12s</option>
            <option value={25}>25s</option>
            <option value={60}>60s</option>
          </select>

          <button
            type="button"
            onClick={() => setCleanFilter((c) => !c)}
            className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border font-semibold ${
              cleanFilter
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : "bg-slate-950 border-slate-700 text-slate-400 hover:text-slate-200"
            }`}
            title="Filter out accidental shots, blurry pocket photos, screenshots, and receipts"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Clean</span>
          </button>

          <button
            type="button"
            onClick={() => setShuffled((s) => !s)}
            className={`p-1.5 rounded-lg border ${
              shuffled ? "bg-amber-500/20 border-amber-500/45 text-amber-200" : "bg-slate-950 border-slate-700 text-slate-300"
            }`}
            title="Shuffle order"
          >
            <Shuffle className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setOffset((o) => (items.length ? (o - 1 + items.length) % items.length : 0))}
            className="p-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            title="Previous frame"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className="p-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            title={paused ? "Resume slideshow" : "Pause slideshow"}
          >
            {paused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => setOffset((o) => (items.length ? (o + 1) % items.length : 0))}
            className="p-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            title="Next frame"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => void loadFeed(source, cleanFilter)}
            className="p-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            title="Refresh photos"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Panoramic Frame Gallery */}
      {loading ? (
        <div className="flex-1 flex items-center justify-center text-sm text-slate-400">
          Loading Darkroom Frame...
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="flex-1 rounded-2xl border border-slate-800 bg-[#0b1120] flex flex-col items-center justify-center text-slate-400 space-y-2 p-6 text-center">
          <ImageIcon className="w-8 h-8 text-rose-400 opacity-70" />
          <div className="text-sm font-bold text-slate-200">No photos in Darkroom yet</div>
          <p className="text-xs max-w-md">
            Drop images into your Darkroom vault or scan from Darkroom on Monitor 1 to stream your panoramic Triptych here.
          </p>
        </div>
      ) : (
        <div
          className={`flex-1 min-h-0 h-full overflow-hidden grid gap-3 ${
            visibleItems.length >= 4
              ? "grid-cols-2 grid-rows-2 lg:grid-cols-4 lg:grid-rows-1"
              : visibleItems.length === 3
              ? "grid-cols-1 grid-rows-3 md:grid-cols-3 md:grid-rows-1"
              : visibleItems.length === 2
              ? "grid-cols-1 grid-rows-2 md:grid-cols-2 md:grid-rows-1"
              : "grid-cols-1 grid-rows-1"
          }`}
        >
          {visibleItems.map((it) => (
            <div
              key={it.id}
              onClick={() => onNavigateMain?.(`#/photos/timeline?id=${it.id}`)}
              className="group relative h-full w-full min-h-0 min-w-0 rounded-2xl overflow-hidden border border-slate-800/90 bg-black cursor-pointer"
              title="Click to inspect in Darkroom on Monitor 1"
            >
              {fitMode === "contain" && (
                <img
                  src={photoThumbUrl(it.id, "lg", it.thumb_version)}
                  alt=""
                  className="absolute inset-0 w-full h-full object-cover blur-2xl scale-110 opacity-30 pointer-events-none"
                />
              )}
              <img
                src={photoThumbUrl(it.id, "lg", it.thumb_version)}
                alt={it.filename}
                className={`absolute inset-0 z-10 w-full h-full ${
                  fitMode === "cover" ? "object-cover" : "object-contain"
                } transition duration-700 group-hover:scale-[1.02]`}
              />
              <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 p-3 bg-gradient-to-t from-slate-950/90 via-slate-950/40 to-transparent flex items-end justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-xs font-bold text-slate-100 truncate">
                    {it.location_label || it.ai_scene || it.filename}
                  </div>
                  <div className="text-[11px] text-slate-300">
                    {it.captured_date}
                    {it.camera_model ? ` · ${it.camera_model}` : ""}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={(e) => handleHidePhoto(e, it.id)}
                title="Hide forever (flag as rejected in Darkroom)"
                className="opacity-0 group-hover:opacity-100 transition-opacity absolute top-2.5 right-2.5 z-30 inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-950/85 hover:bg-rose-950/90 border border-slate-700 hover:border-rose-500/50 text-[11px] font-semibold text-slate-300 hover:text-rose-200"
              >
                <EyeOff className="w-3 h-3" />
                <span>Hide</span>
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
