import React, { useCallback, useEffect, useState } from "react";
import { Bookmark, Film, Play, Radio, RefreshCw } from "lucide-react";
import { sidequestApi } from "../api";
import type { SidequestGameVideosResponse, SidequestVideoItem } from "../types";
import { SidequestVideoTheaterModal } from "./SidequestVideoTheaterModal";

interface Props {
  title: string;
  steamAppid?: number | null;
  libraryId?: number | null;
}

const SOURCE_BADGE: Record<string, { label: string; cls: string }> = {
  youtube: { label: "YouTube", cls: "bg-rose-500/85 text-white" },
  steam_trailer: { label: "Official Trailer", cls: "bg-amber-500/90 text-slate-950" },
  twitch_stream: { label: "Twitch Live", cls: "bg-violet-500/90 text-white" },
  twitch_clip: { label: "Twitch Clip", cls: "bg-indigo-500/90 text-white" },
};

export const SidequestGameVideosStrip: React.FC<Props> = ({ title, steamAppid, libraryId }) => {
  const [data, setData] = useState<SidequestGameVideosResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [theaterVideo, setTheaterVideo] = useState<SidequestVideoItem | null>(null);

  const load = useCallback(
    async (force = false) => {
      if (!title && !steamAppid && !libraryId) return;
      setLoading(true);
      try {
        const res = await sidequestApi.getGameVideos({
          steam_appid: steamAppid,
          title,
          library_id: libraryId,
          force,
        });
        setData(res);
      } catch {
        // Optional feed strip
      } finally {
        setLoading(false);
      }
    },
    [title, steamAppid, libraryId]
  );

  useEffect(() => {
    void load(false);
  }, [load]);

  const merged: SidequestVideoItem[] = [];
  const seen = new Set<string>();
  for (const list of [data?.trailers, data?.youtube, data?.twitch, data?.saved]) {
    for (const item of list || []) {
      if (!seen.has(item.video_key)) {
        seen.add(item.video_key);
        merged.push(item);
      }
    }
  }

  const handleToggleWatchLater = async (item: SidequestVideoItem) => {
    const nextSaved = !item.in_watch_later;
    if (nextSaved) await sidequestApi.addWatchLater(item);
    else await sidequestApi.removeWatchLater(item.video_key);
    const updateList = (arr: SidequestVideoItem[] = []) =>
      arr.map((x) => (x.video_key === item.video_key ? { ...x, in_watch_later: nextSaved } : x));
    setData((prev) =>
      prev
        ? {
            ...prev,
            trailers: updateList(prev.trailers),
            youtube: updateList(prev.youtube),
            twitch: updateList(prev.twitch),
            saved: nextSaved
              ? [{ ...item, in_watch_later: true }, ...prev.saved.filter((x) => x.video_key !== item.video_key)]
              : prev.saved.filter((x) => x.video_key !== item.video_key),
          }
        : prev
    );
    setTheaterVideo((prev) =>
      prev && prev.video_key === item.video_key ? { ...prev, in_watch_later: nextSaved } : prev
    );
  };

  if (!loading && merged.length === 0) {
    return null;
  }

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Film className="w-4 h-4 text-amber-400" />
          <span className="font-bold uppercase tracking-wider text-[11px] text-amber-300">
            Trailers, Creator Videos &amp; Live Streams
          </span>
        </div>
        <button
          type="button"
          onClick={() => void load(true)}
          disabled={loading}
          className="text-[11px] text-slate-400 hover:text-slate-200 inline-flex items-center gap-1"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} /> Refresh
        </button>
      </div>

      {loading && merged.length === 0 ? (
        <div className="py-4 text-slate-500">Loading trailers &amp; matched videos...</div>
      ) : (
        <div className="flex items-stretch gap-3 overflow-x-auto pb-1">
          {merged.map((v) => {
            const badge = SOURCE_BADGE[v.source] || {
              label: v.source,
              cls: "bg-slate-800 text-slate-200",
            };
            return (
              <div
                key={v.video_key}
                onClick={() => setTheaterVideo(v)}
                className="w-60 shrink-0 bg-slate-900/75 hover:border-amber-500/45 border border-slate-800 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
              >
                <div>
                  <div className="aspect-video bg-slate-950 relative overflow-hidden">
                    {v.thumbnail_url ? (
                      <img
                        src={v.thumbnail_url}
                        alt={v.title}
                        className="w-full h-full object-cover opacity-90 group-hover:scale-[1.03] transition"
                        loading="lazy"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <Film className="w-6 h-6" />
                      </div>
                    )}
                    <span className={`absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded text-[9px] font-bold ${badge.cls}`}>
                      {v.is_live && <Radio className="w-2.5 h-2.5 inline mr-0.5" />}
                      {badge.label}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleToggleWatchLater(v);
                      }}
                      title={v.in_watch_later ? "Saved in Watch Later" : "Save to Watch Later"}
                      className={`absolute top-1.5 right-1.5 p-1 rounded border ${
                        v.in_watch_later
                          ? "bg-amber-500 border-amber-400 text-slate-950"
                          : "bg-slate-950/75 border-slate-700 text-slate-200"
                      }`}
                    >
                      <Bookmark className="w-3 h-3" />
                    </button>
                    <div className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition">
                      <div className="w-9 h-9 rounded-full bg-amber-500/95 text-slate-950 flex items-center justify-center shadow">
                        <Play className="w-4 h-4 fill-current ml-0.5" />
                      </div>
                    </div>
                  </div>
                  <div className="p-2.5 space-y-1">
                    <div className="font-semibold text-slate-100 line-clamp-2 leading-snug group-hover:text-amber-300 transition">
                      {v.title}
                    </div>
                    <div className="text-[10px] text-slate-400 truncate">
                      {v.channel_name}
                      {v.viewer_count != null && v.viewer_count > 0
                        ? ` · ${v.viewer_count.toLocaleString()} ${v.is_live ? "live" : "views"}`
                        : ""}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <SidequestVideoTheaterModal
        video={theaterVideo}
        onClose={() => setTheaterVideo(null)}
        onToggleWatchLater={handleToggleWatchLater}
      />
    </section>
  );
};
