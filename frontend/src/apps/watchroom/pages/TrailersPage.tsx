import React, { useCallback, useEffect, useState } from "react";
import { ExternalLink, Film, Plus, RefreshCw, Trash2, Tv, Users } from "lucide-react";
import { formatRelativeTime, serviceBadgeCls, serviceLabel, watchroomApi } from "../api";
import type { SubscriptionItem, TrailerItem, TrailersResponse, TvDeviceItem } from "../types";

interface Props {
  subscriptions: SubscriptionItem[];
  activeTv: TvDeviceItem | null;
}

export const TrailersPage: React.FC<Props> = ({ subscriptions, activeTv }) => {
  const [service, setService] = useState("all");
  const [data, setData] = useState<TrailersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedTrailer, setSelectedTrailer] = useState<TrailerItem | null>(null);
  const [showChannels, setShowChannels] = useState(false);
  const [newQuery, setNewQuery] = useState("");
  const [newService, setNewService] = useState("all");
  const [err, setErr] = useState<string | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [tvMsg, setTvMsg] = useState<string | null>(null);

  const loadTrailers = useCallback(
    async (force = false) => {
      setLoading(true);
      setLoadErr(null);
      try {
        const res = await watchroomApi.getTrailers(service, force);
        setData(res);
      } catch (e) {
        setLoadErr(e instanceof Error ? e.message : "Failed to load trailers");
      } finally {
        setLoading(false);
      }
    },
    [service]
  );

  useEffect(() => {
    void loadTrailers(false);
  }, [loadTrailers]);

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await watchroomApi.addTrailerChannel(newQuery, newService);
      setNewQuery("");
      await loadTrailers(true);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not add trailer channel");
    }
  };

  const handleDeleteChannel = async (id: number) => {
    await watchroomApi.deleteTrailerChannel(id);
    await loadTrailers(true);
  };

  const handlePlayOnTv = async (t: TrailerItem) => {
    if (!activeTv) {
      setTvMsg("Add a Fire TV or Google TV Streamer device in the TV Remotes tab first.");
      return;
    }
    setTvMsg(null);
    try {
      const res = await watchroomApi.playTrailerOnTv(activeTv.id, t.video_id);
      setTvMsg(res.message);
    } catch (e) {
      setTvMsg(e instanceof Error ? e.message : "Failed to play trailer on TV");
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setService("all")}
            className={`px-2.5 py-1 rounded-lg border text-xs font-medium ${
              service === "all"
                ? "bg-violet-500/20 border-violet-500/50 text-violet-200 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-300"
            }`}
          >
            All Channels
          </button>
          {subscriptions.map((s) => (
            <button
              key={s.service_id}
              type="button"
              onClick={() => setService(s.service_id)}
              className={`px-2.5 py-1 rounded-lg border text-xs font-medium ${
                service === s.service_id
                  ? serviceBadgeCls(s.service_id)
                  : "bg-slate-900 border-slate-800 text-slate-300"
              }`}
            >
              {s.name}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowChannels((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
          >
            <Users className="w-3.5 h-3.5" />
            Channels ({data?.channels.length ?? 0})
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadTrailers(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {tvMsg && <div className="text-xs text-cyan-300 px-1">{tvMsg}</div>}
      {loadErr && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {loadErr}
        </div>
      )}

      {showChannels && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-200">Official Trailer Channels</div>
          <form onSubmit={handleAddChannel} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
            <input
              type="text"
              required
              value={newQuery}
              onChange={(e) => setNewQuery(e.target.value)}
              placeholder="@handle or YouTube URL"
              className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <select
              value={newService}
              onChange={(e) => setNewService(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="all">General Trailers</option>
              {subscriptions.map((s) => (
                <option key={s.service_id} value={s.service_id}>
                  {s.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" />
              Add Channel
            </button>
          </form>
          {err && <div className="text-xs text-rose-400">{err}</div>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {(data?.channels ?? []).map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 text-xs"
              >
                <div className="min-w-0">
                  <div className="font-medium text-slate-200 truncate">{c.name}</div>
                  <div className="text-[10px] text-slate-500 truncate">{c.handle}</div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDeleteChannel(c.id)}
                  title="Remove channel"
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Selected Inline Trailer Player */}
      {selectedTrailer && (
        <div className="bg-[#0d1424] border border-violet-500/40 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-semibold text-slate-100">{selectedTrailer.title}</div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void handlePlayOnTv(selectedTrailer)}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-xs font-semibold"
              >
                <Tv className="w-3.5 h-3.5" />
                Play on {activeTv ? activeTv.name : "TV"}
              </button>
              <button
                type="button"
                onClick={() => setSelectedTrailer(null)}
                className="px-2.5 py-1 rounded-lg bg-slate-800 text-xs text-slate-300"
              >
                Close
              </button>
            </div>
          </div>
          <div className="aspect-video max-h-[440px] w-full rounded-lg overflow-hidden bg-black">
            <iframe
              title={selectedTrailer.title}
              src={`https://www.youtube.com/embed/${selectedTrailer.video_id}?autoplay=1`}
              className="w-full h-full"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
            />
          </div>
        </div>
      )}

      {/* Trailer Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {(data?.trailers ?? []).map((t) => (
          <div
            key={t.video_id}
            className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex flex-col justify-between"
          >
            <div>
              <button
                type="button"
                onClick={() => setSelectedTrailer(t)}
                className="relative aspect-video w-full bg-slate-900 block group"
              >
                {t.thumbnail_url ? (
                  <img src={t.thumbnail_url} alt={t.title} className="w-full h-full object-cover" />
                ) : (
                  <div className="w-full h-full flex items-center justify-center">
                    <Film className="w-8 h-8 text-slate-600" />
                  </div>
                )}
                <div className="absolute inset-0 bg-black/25 group-hover:bg-black/10 transition" />
              </button>
              <div className="p-3.5 space-y-2">
                <div className="flex items-center justify-between gap-2 text-[10px]">
                  <span
                    className={`px-1.5 py-0.2 rounded border font-semibold ${serviceBadgeCls(
                      t.service
                    )}`}
                  >
                    {t.service === "all" ? t.channel_name : serviceLabel(t.service)}
                  </span>
                  <span className="text-slate-500">{formatRelativeTime(t.published_at)}</span>
                </div>
                <div className="text-xs font-semibold text-slate-100 line-clamp-2">{t.title}</div>
              </div>
            </div>

            <div className="px-3.5 pb-3.5 flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setSelectedTrailer(t)}
                className="flex-1 px-2.5 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/40 text-violet-200 font-semibold"
              >
                Watch Here
              </button>
              <button
                type="button"
                onClick={() => void handlePlayOnTv(t)}
                title={`Open trailer in YouTube on ${activeTv ? activeTv.name : "TV"}`}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300"
              >
                <Tv className="w-3.5 h-3.5" />
                Cast TV
              </button>
              <a
                href={t.video_url}
                target="_blank"
                rel="noreferrer"
                title="Open on YouTube"
                className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
              >
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          </div>
        ))}
      </div>

      {!loading && !loadErr && (data?.trailers ?? []).length === 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
          No trailers found for this channel filter. Try switching to All Channels or clicking Refresh.
        </div>
      )}
    </div>
  );
};
