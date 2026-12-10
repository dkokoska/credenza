import React, { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Pause, Play, X } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoItem } from "../types";

export const PhotoTvAmbientPage: React.FC<{
  hash: string;
  onNavigateHash: (hash: string) => void;
}> = ({ hash, onNavigateHash }) => {
  const source = useMemo(() => {
    const qIdx = hash.indexOf("?");
    if (qIdx < 0) return "favorites";
    return new URLSearchParams(hash.slice(qIdx + 1)).get("source") || "favorites";
  }, [hash]);

  const [items, setItems] = useState<PhotoItem[]>([]);
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [clockText, setClockText] = useState(() =>
    new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
  );

  useEffect(() => {
    const id = window.setInterval(() => {
      setClockText(new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    }, 15000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const params: Parameters<typeof photosApi.listItems>[0] = { limit: 150 };
    if (source === "favorites") params.favorites_only = true;
    else if (source === "on_this_day") params.on_this_day = true;
    else if (source.startsWith("album:")) params.album_id = Number(source.slice(6));

    photosApi.listItems(params).then((res) => {
      if (res.items.length > 0) {
        setItems(res.items);
      } else {
        void photosApi.listItems({ limit: 80 }).then((fallback) => setItems(fallback.items));
      }
    });
  }, [source]);

  useEffect(() => {
    if (!playing || items.length <= 1) return;
    const id = window.setInterval(() => {
      setIdx((i) => (i + 1) % items.length);
    }, 12000);
    return () => window.clearInterval(id);
  }, [playing, items.length]);

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "ArrowRight") setIdx((i) => (items.length ? (i + 1) % items.length : 0));
      else if (ev.key === "ArrowLeft") setIdx((i) => (items.length ? (i - 1 + items.length) % items.length : 0));
      else if (ev.key === " " || ev.key === "Enter") setPlaying((p) => !p);
      else if (ev.key === "Escape") onNavigateHash("#/photos/timeline");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items.length, onNavigateHash]);

  const current = items[idx] || null;

  return (
    <div className="fixed inset-0 bg-black text-slate-100 flex items-center justify-center overflow-hidden select-none">
      {!current ? (
        <div className="text-slate-400 text-lg">No photos in Darkroom vault yet.</div>
      ) : (
        <>
          <img
            src={photoThumbUrl(current.id, "lg", current.thumb_version)}
            alt=""
            className="absolute inset-0 w-full h-full object-cover blur-3xl scale-110 opacity-25 pointer-events-none"
          />
          <img
            key={current.id}
            src={photoThumbUrl(current.id, "lg", current.thumb_version)}
            alt={current.filename}
            className="relative z-10 max-w-[94vw] max-h-[90vh] object-contain rounded-xl shadow-2xl transition-opacity duration-700"
          />

          <div className="absolute top-6 right-8 z-20 text-4xl font-black tracking-tight tabular-nums text-white/85 drop-shadow">
            {clockText}
          </div>

          <div className="absolute bottom-6 left-8 z-20 rounded-xl bg-black/55 backdrop-blur-md border border-white/10 px-4 py-2.5">
            <div className="text-base font-bold text-white">
              {current.location_label || current.filename}
            </div>
            <div className="text-xs text-slate-300">
              {current.captured_date} · {idx + 1} / {items.length}
            </div>
          </div>

          <div className="absolute bottom-6 right-8 z-20 flex items-center gap-2 opacity-60 hover:opacity-100 transition">
            <button
              type="button"
              onClick={() => setIdx((i) => (i - 1 + items.length) % items.length)}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              <ChevronLeft className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={() => setPlaying((p) => !p)}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              {playing ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5" />}
            </button>
            <button
              type="button"
              onClick={() => setIdx((i) => (i + 1) % items.length)}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              <ChevronRight className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={() => onNavigateHash("#/photos/timeline")}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </>
      )}
    </div>
  );
};
