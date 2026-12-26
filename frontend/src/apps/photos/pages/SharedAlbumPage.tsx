import React, { useEffect, useState } from "react";
import { Calendar, ChevronLeft, ChevronRight, Image as ImageIcon, Loader2, X } from "lucide-react";
import { photosApi } from "../api";
import type { PhotoItem } from "../types";

interface Props {
  token: string;
}

type SharedPhotoItem = PhotoItem & {
  thumb_url?: string;
  thumb_lg_url?: string;
  media_url?: string;
};

const SharedPhotoTile: React.FC<{ photo: SharedPhotoItem; onClick: () => void }> = ({ photo, onClick }) => {
  const [failed, setFailed] = useState(false);
  return (
    <button
      type="button"
      onClick={onClick}
      className="group relative aspect-square rounded-xl overflow-hidden bg-slate-900 border border-slate-800 hover:border-cyan-500/50 transition"
    >
      {failed ? (
        <div className="w-full h-full flex items-center justify-center text-slate-600">
          <ImageIcon className="w-6 h-6" />
        </div>
      ) : (
        <img
          src={photo.thumb_url}
          alt={photo.filename}
          loading="lazy"
          onError={() => setFailed(true)}
          className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
        />
      )}
    </button>
  );
};

export const SharedAlbumPage: React.FC<Props> = ({ token }) => {
  const [album, setAlbum] = useState<{ name: string; description: string; label: string; photo_count: number; expires_at: string } | null>(null);
  const [photos, setPhotos] = useState<SharedPhotoItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeIdx, setActiveIdx] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    photosApi
      .getSharedAlbum(token)
      .then((res) => {
        if (!active) return;
        setAlbum(res.album);
        setPhotos(res.photos || []);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Share link unavailable or revoked.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    if (activeIdx === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setActiveIdx(null);
      else if (e.key === "ArrowRight") setActiveIdx((i) => (i === null ? null : Math.min(photos.length - 1, i + 1)));
      else if (e.key === "ArrowLeft") setActiveIdx((i) => (i === null ? null : Math.max(0, i - 1)));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeIdx, photos.length]);

  const activePhoto = activeIdx !== null ? photos[activeIdx] : null;

  return (
    <div className="min-h-screen bg-[#070b14] text-slate-100 px-4 py-6 sm:px-8">
      <div className="max-w-6xl mx-auto space-y-5">
        {loading ? (
          <div className="py-24 text-center text-sm text-slate-400">
            <Loader2 className="w-5 h-5 animate-spin inline mr-2" />
            Loading shared album…
          </div>
        ) : error ? (
          <div className="max-w-md mx-auto mt-20 rounded-2xl border border-rose-500/40 bg-slate-900/80 p-6 text-center space-y-2">
            <div className="text-sm font-bold text-rose-300">Shared Album Unavailable</div>
            <p className="text-xs text-slate-400">{error}</p>
          </div>
        ) : album ? (
          <>
            <header className="border-b border-slate-800 pb-4 flex flex-wrap items-end justify-between gap-2">
              <div className="space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-widest text-cyan-400">
                  Credenza Shared Album · Read-Only
                </div>
                <h1 className="text-xl font-bold text-slate-100">{album.name}</h1>
                {album.description && <p className="text-xs text-slate-400">{album.description}</p>}
              </div>
              <div className="text-xs text-slate-400 flex items-center gap-3">
                <span>{album.photo_count} photos</span>
                {album.expires_at && (
                  <span className="inline-flex items-center gap-1">
                    <Calendar className="w-3 h-3" />
                    Expires {album.expires_at.slice(0, 10)}
                  </span>
                )}
              </div>
            </header>

            {photos.length === 0 ? (
              <div className="py-16 text-center text-xs text-slate-500">This album has no photos yet.</div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2.5">
                {photos.map((p, idx) => (
                  <SharedPhotoTile key={p.id} photo={p} onClick={() => setActiveIdx(idx)} />
                ))}
              </div>
            )}
          </>
        ) : null}
      </div>

      {activePhoto && activeIdx !== null && (
        <div
          className="fixed inset-0 z-50 bg-black/95 flex items-center justify-center p-4"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setActiveIdx(null);
          }}
        >
          <button
            type="button"
            onClick={() => setActiveIdx(null)}
            className="absolute top-4 right-4 p-2 rounded-full bg-slate-900/80 text-slate-200 hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
          {activeIdx > 0 && (
            <button
              type="button"
              onClick={() => setActiveIdx(activeIdx - 1)}
              className="absolute left-4 top-1/2 -translate-y-1/2 p-2 rounded-full bg-slate-900/80 text-slate-200 hover:bg-slate-800"
            >
              <ChevronLeft className="w-6 h-6" />
            </button>
          )}
          <img
            src={activePhoto.thumb_lg_url || activePhoto.media_url}
            alt={activePhoto.filename}
            className="max-h-[88vh] max-w-[90vw] object-contain rounded-lg"
          />
          {activeIdx < photos.length - 1 && (
            <button
              type="button"
              onClick={() => setActiveIdx(activeIdx + 1)}
              className="absolute right-4 top-1/2 -translate-y-1/2 p-2 rounded-full bg-slate-900/80 text-slate-200 hover:bg-slate-800"
            >
              <ChevronRight className="w-6 h-6" />
            </button>
          )}
          <div className="absolute bottom-4 left-1/2 -translate-x-1/2 px-3 py-1 rounded-full bg-slate-900/85 border border-slate-700 text-xs text-slate-300">
            {activePhoto.captured_date || activePhoto.filename} · {activeIdx + 1} / {photos.length}
          </div>
        </div>
      )}
    </div>
  );
};
