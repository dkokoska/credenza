import React, { useCallback, useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Info,
  LayoutGrid,
  MapPin,
  Pause,
  Play,
  Tv,
  X,
} from "lucide-react";
import { photoMediaUrl, photoThumbUrl } from "../api";
import type { PhotoItem, PhotoMemoryCard } from "../types";

interface Props {
  memory: PhotoMemoryCard | null;
  onClose: () => void;
  onViewInGrid: (memory: PhotoMemoryCard) => void;
  onCastMemory: (memory: PhotoMemoryCard) => void;
  onInspectPhoto: (item: PhotoItem) => void;
}

/** Full-screen Ken Burns Memory Slideshow player. */
export const PhotoMemorySlideshowModal: React.FC<Props> = ({
  memory,
  onClose,
  onViewInGrid,
  onCastMemory,
  onInspectPhoto,
}) => {
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [intervalSec, setIntervalSec] = useState<4 | 6 | 10>(6);

  const items = memory?.items ?? [];
  const current = items[index] ?? null;

  useEffect(() => {
    setIndex(0);
    setPlaying(true);
  }, [memory?.id]);

  const goNext = useCallback(() => {
    if (items.length <= 1) return;
    setIndex((prev) => (prev + 1) % items.length);
  }, [items.length]);

  const goPrev = useCallback(() => {
    if (items.length <= 1) return;
    setIndex((prev) => (prev - 1 + items.length) % items.length);
  }, [items.length]);

  useEffect(() => {
    if (!memory || !playing || items.length <= 1 || current?.media_type === "video") return;
    const id = window.setInterval(goNext, intervalSec * 1000);
    return () => window.clearInterval(id);
  }, [memory, playing, intervalSec, items.length, current?.media_type, goNext]);

  useEffect(() => {
    if (!memory) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      } else if (ev.key === "ArrowRight") {
        ev.preventDefault();
        goNext();
      } else if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        goPrev();
      } else if (ev.key === " ") {
        ev.preventDefault();
        setPlaying((p) => !p);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [memory, onClose, goNext, goPrev]);

  if (!memory || !current) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black flex flex-col select-none">
      {/* Top Story Segmented Progress + Header */}
      <div className="px-4 pt-3 pb-2 bg-gradient-to-b from-black/90 via-black/60 to-transparent z-20 space-y-2.5">
        <div className="flex gap-1">
          {items.map((it, idx) => (
            <button
              key={it.id}
              type="button"
              onClick={() => setIndex(idx)}
              className="flex-1 h-1 rounded-full bg-white/20 overflow-hidden cursor-pointer"
              title={`Slide ${idx + 1} of ${items.length}`}
            >
              <div
                className={`h-full transition-all duration-300 ${
                  idx < index
                    ? "w-full bg-amber-400"
                    : idx === index
                    ? "w-full bg-white"
                    : "w-0 bg-transparent"
                }`}
              />
            </button>
          ))}
        </div>

        <div className="flex items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="px-2 py-0.5 rounded bg-amber-400 text-slate-950 text-[10px] font-black uppercase">
              {memory.badge}
            </span>
            <span className="font-bold text-white text-sm truncate">{memory.title}</span>
            <span className="text-slate-400 tabular-nums shrink-0">
              {index + 1} / {items.length}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onViewInGrid(memory)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900/85 hover:bg-slate-800 border border-slate-700 text-slate-100 font-semibold"
            >
              <LayoutGrid className="w-3.5 h-3.5 text-amber-300" />
              View in Grid
            </button>
            <button
              type="button"
              onClick={() => onCastMemory(memory)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/50 text-cyan-100 font-semibold"
            >
              <Tv className="w-3.5 h-3.5" />
              Cast TV
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-lg bg-slate-900/85 border border-slate-700 text-slate-300 hover:text-white"
              title="Close slideshow (Esc)"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Main Ken Burns Viewport */}
      <div className="flex-1 min-h-0 flex items-center justify-center relative overflow-hidden px-4">
        {items.length > 1 && (
          <button
            type="button"
            onClick={goPrev}
            className="absolute left-4 z-20 p-2.5 rounded-full bg-black/70 border border-white/15 text-white/80 hover:text-white hover:bg-black/90"
            title="Previous (←)"
          >
            <ChevronLeft className="w-6 h-6" />
          </button>
        )}

        {current.media_type === "video" ? (
          <video
            key={current.id}
            src={photoMediaUrl(current.id)}
            poster={photoThumbUrl(current.id, "lg", current.thumb_version)}
            controls
            autoPlay
            onEnded={goNext}
            className="max-w-full max-h-full rounded-xl shadow-2xl"
          />
        ) : (
          <img
            key={`${current.id}-${intervalSec}`}
            src={
              current.has_edits || current.media_type === "raw"
                ? photoThumbUrl(current.id, "lg", current.thumb_version)
                : photoMediaUrl(current.id)
            }
            alt={current.filename}
            style={{ "--kenburns-dur": `${intervalSec}s` } as React.CSSProperties}
            className={`max-w-full max-h-full object-contain rounded-lg shadow-2xl ${
              playing ? "darkroom-kenburns-active" : ""
            }`}
          />
        )}

        {items.length > 1 && (
          <button
            type="button"
            onClick={goNext}
            className="absolute right-4 z-20 p-2.5 rounded-full bg-black/70 border border-white/15 text-white/80 hover:text-white hover:bg-black/90"
            title="Next (→)"
          >
            <ChevronRight className="w-6 h-6" />
          </button>
        )}
      </div>

      {/* Bottom Glass Playback & Caption Bar */}
      <div className="px-4 py-3 bg-gradient-to-t from-black/95 via-black/75 to-transparent flex flex-wrap items-center justify-between gap-3 text-xs z-20">
        <div className="flex items-center gap-3 min-w-0">
          <span className="font-semibold text-white truncate max-w-[260px]">
            {current.ai_caption || current.filename}
          </span>
          <span className="text-slate-400 tabular-nums shrink-0">{current.captured_date}</span>
          {current.location_label && (
            <span className="inline-flex items-center gap-1 text-amber-300 truncate">
              <MapPin className="w-3 h-3 shrink-0" />
              {current.location_label}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPlaying((p) => !p)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white text-slate-950 font-bold hover:bg-amber-200 transition"
            title="Play / Pause (Space)"
          >
            {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5 fill-current" />}
            {playing ? "Pause" : "Play"}
          </button>

          <div className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900/90 p-0.5">
            {([4, 6, 10] as const).map((sec) => (
              <button
                key={sec}
                type="button"
                onClick={() => setIntervalSec(sec)}
                className={`px-2 py-1 rounded-md text-[11px] font-semibold ${
                  intervalSec === sec ? "bg-amber-500/25 text-amber-200" : "text-slate-400 hover:text-white"
                }`}
              >
                {sec}s
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => onInspectPhoto(current)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900/90 border border-slate-700 text-slate-200 hover:border-amber-400"
            title="Inspect photo details in Lightbox"
          >
            <Info className="w-3.5 h-3.5" />
            Details
          </button>
        </div>
      </div>
    </div>
  );
};
