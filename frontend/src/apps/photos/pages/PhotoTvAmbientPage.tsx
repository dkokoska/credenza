import React, { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Pause, Play, X } from "lucide-react";
import { photoMediaUrl, photoThumbUrl, photoTvImageUrl, photosApi } from "../api";
import type { PhotoItem, TvCastItemBrief } from "../types";

function readParam(hash: string, key: string): string {
  const qIdx = hash.indexOf("?");
  if (qIdx >= 0) {
    const val = new URLSearchParams(hash.slice(qIdx + 1)).get(key);
    if (val) return val;
  }
  try {
    return new URLSearchParams(window.location.search).get(key) || "";
  } catch {
    return "";
  }
}

export const PhotoTvAmbientPage: React.FC<{
  hash: string;
  onNavigateHash: (hash: string) => void;
  onExit?: () => void;
}> = ({ hash, onNavigateHash, onExit }) => {
  const sessionId = useMemo(() => readParam(hash, "session"), [hash]);
  const source = useMemo(() => readParam(hash, "source") || "favorites", [hash]);

  const [items, setItems] = useState<(PhotoItem | TvCastItemBrief)[]>([]);
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [intervalSec, setIntervalSec] = useState(12);
  const [clockText, setClockText] = useState(() =>
    new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
  );

  useEffect(() => {
    const id = window.setInterval(() => {
      setClockText(new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    }, 15000);
    return () => window.clearInterval(id);
  }, []);

  // Poll synced session when launched via Cast Session (?session=...)
  useEffect(() => {
    if (!sessionId) return;
    let active = true;
    const syncSession = () => {
      photosApi
        .getTvSession()
        .then((sess) => {
          if (!active || !sess.active) return;
          if (sess.items.length > 0) setItems(sess.items);
          setIdx(sess.current_index);
          setPlaying(sess.playing);
          if (sess.interval_sec > 0) setIntervalSec(sess.interval_sec);
        })
        .catch(() => {});
    };
    syncSession();
    const timer = window.setInterval(syncSession, 2000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [sessionId]);

  // Standalone source loading when opened directly via ?source=favorites
  useEffect(() => {
    if (sessionId) return;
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
  }, [sessionId, source]);

  // Auto-advance locally when NOT driven by a backend session
  useEffect(() => {
    if (sessionId || !playing || items.length <= 1 || intervalSec <= 0) return;
    const id = window.setInterval(() => {
      setIdx((i) => (i + 1) % items.length);
    }, intervalSec * 1000);
    return () => window.clearInterval(id);
  }, [sessionId, playing, items.length, intervalSec]);

  const stepPrev = () => {
    if (sessionId) {
      void photosApi.controlTvSession({ action: "prev" }).then((s) => {
        if (s.active) setIdx(s.current_index);
      });
    } else if (items.length) {
      setIdx((i) => (i - 1 + items.length) % items.length);
    }
  };

  const stepNext = () => {
    if (sessionId) {
      void photosApi.controlTvSession({ action: "next" }).then((s) => {
        if (s.active) setIdx(s.current_index);
      });
    } else if (items.length) {
      setIdx((i) => (i + 1) % items.length);
    }
  };

  const togglePlay = () => {
    if (sessionId) {
      const nextAction = playing ? "pause" : "resume";
      void photosApi.controlTvSession({ action: nextAction }).then((s) => {
        if (s.active) setPlaying(s.playing);
      });
    } else {
      setPlaying((p) => !p);
    }
  };

  const handleExit = () => {
    if (onExit) {
      onExit();
      return;
    }
    if (window.location.search.includes("view=tv")) {
      window.history.replaceState({}, "", `${window.location.pathname}#/photos/timeline`);
    }
    onNavigateHash("#/photos/timeline");
  };

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "ArrowRight") stepNext();
      else if (ev.key === "ArrowLeft") stepPrev();
      else if (ev.key === " " || ev.key === "Enter") togglePlay();
      else if (ev.key === "Escape") handleExit();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const current = items[idx] || null;
  const ver = current?.thumb_version ?? 1;

  return (
    <div className="fixed inset-0 bg-black text-slate-100 flex items-center justify-center overflow-hidden select-none">
      <style>{`
        @keyframes darkroomKenBurns {
          0% { transform: scale(1); }
          100% { transform: scale(1.06); }
        }
      `}</style>
      {!current ? (
        <div className="text-slate-400 text-lg">No photos in Darkroom vault yet.</div>
      ) : (
        <>
          <img
            src={photoThumbUrl(current.id, "lg", ver)}
            alt=""
            className="absolute inset-0 w-full h-full object-cover blur-3xl scale-110 opacity-25 pointer-events-none"
          />
          {current.media_type === "video" ? (
            <video
              key={current.id}
              src={photoMediaUrl(current.id)}
              poster={photoTvImageUrl(current.id, ver)}
              autoPlay
              muted
              loop
              playsInline
              className="relative z-10 max-w-[96vw] max-h-[92vh] object-contain rounded-xl shadow-2xl"
            />
          ) : (
            <img
              key={`${current.id}-${ver}`}
              src={photoTvImageUrl(current.id, ver)}
              alt={current.filename}
              style={{
                animation: playing ? "darkroomKenBurns 18s ease-out forwards" : undefined,
              }}
              className="relative z-10 max-w-[96vw] max-h-[92vh] object-contain rounded-xl shadow-2xl transition-opacity duration-700"
            />
          )}

          <div className="absolute top-6 right-8 z-20 text-4xl font-black tracking-tight tabular-nums text-white/85 drop-shadow">
            {clockText}
          </div>

          <div className="absolute bottom-6 left-8 z-20 rounded-xl bg-black/55 backdrop-blur-md border border-white/10 px-4 py-2.5">
            <div className="text-base font-bold text-white">
              {current.location_label || current.filename}
            </div>
            <div className="text-xs text-slate-300 tabular-nums">
              {current.captured_date} · {idx + 1} / {items.length}
            </div>
          </div>

          <div className="absolute bottom-6 right-8 z-30 flex items-center gap-2 opacity-75 hover:opacity-100 transition">
            <button
              type="button"
              onClick={stepPrev}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              <ChevronLeft className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={togglePlay}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              {playing ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5" />}
            </button>
            <button
              type="button"
              onClick={stepNext}
              className="p-2.5 rounded-full bg-black/70 border border-white/20"
            >
              <ChevronRight className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={handleExit}
              aria-label="Exit TV viewer"
              title="Exit TV viewer (Esc)"
              className="p-2.5 rounded-full bg-black/70 border border-white/20 hover:bg-rose-600/80 hover:border-rose-400 transition"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </>
      )}
    </div>
  );
};
