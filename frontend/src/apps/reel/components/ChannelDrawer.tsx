import React, { useEffect, useState } from "react";
import { Play, Search, X } from "lucide-react";
import { reelApi } from "../api";
import {
  formatDuration,
  formatRelativeDate,
  formatViews,
  type ReelChannelItem,
  type ReelFolderItem,
  type ReelSearchItem,
  type ReelStatusResponse,
  type ReelVideoItem,
} from "../types";

interface Props {
  channelId: string | null;
  channelTitle: string;
  folders: ReelFolderItem[];
  status: ReelStatusResponse | null;
  onClose: () => void;
  onPlayVideo: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string }) => void;
  onSubscriptionsChanged: () => void;
}

export const ChannelDrawer: React.FC<Props> = ({
  channelId,
  channelTitle,
  folders,
  status,
  onClose,
  onPlayVideo,
  onSubscriptionsChanged,
}) => {
  const [channelMeta, setChannelMeta] = useState<ReelChannelItem | null>(null);
  const [cachedVideos, setCachedVideos] = useState<ReelVideoItem[]>([]);
  const [archiveQuery, setArchiveQuery] = useState("");
  const [archiveItems, setArchiveItems] = useState<ReelSearchItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchingArchive, setSearchingArchive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!channelId) return;
    setLoading(true);
    setError(null);
    setArchiveQuery("");
    setArchiveItems([]);
    Promise.all([
      reelApi.getChannels(true),
      reelApi.getFeed({ channelId, unwatchedOnly: false, hideShorts: false, limit: 60 }),
    ])
      .then(([chs, feed]) => {
        setChannelMeta(chs.find((c) => c.channel_id === channelId) || null);
        setCachedVideos(feed.items);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load channel."))
      .finally(() => setLoading(false));
  }, [channelId]);

  if (!channelId) return null;

  const handleAssignFolder = async (value: string) => {
    if (!channelMeta || channelMeta.is_credenza_virtual) return;
    try {
      const updated = await reelApi.updateChannel(
        channelId,
        value === "" ? { clear_folder: true } : { folder_id: Number(value) }
      );
      setChannelMeta(updated);
      onSubscriptionsChanged();
    } catch {
      // ignore
    }
  };

  const handleSearchArchive = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!archiveQuery.trim()) return;
    setSearchingArchive(true);
    setError(null);
    try {
      const res = await reelApi.search({
        q: archiveQuery.trim(),
        channelId,
        type: "video",
        order: "relevance",
      });
      if (res.requires_api_key) {
        setError("Configure a YouTube Data API v3 key in Setup to search full channel history.");
        setArchiveItems([]);
      } else {
        setArchiveItems(res.items);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Archive search failed.");
    } finally {
      setSearchingArchive(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-lg bg-[#0d1424] border-l border-slate-800 h-full overflow-y-auto p-5 flex flex-col gap-4 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-base font-bold text-slate-100 truncate">
              {channelMeta?.title || channelTitle || channelId}
            </h2>
            <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-2 mt-0.5">
              <span>{channelMeta?.handle || channelId}</span>
              {channelMeta?.folder_name && (
                <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-200 text-[10px] font-semibold">
                  {channelMeta.folder_name}
                </span>
              )}
              <span>{cachedVideos.length} cached videos</span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-slate-100 shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Folder assignment */}
        {channelMeta && !channelMeta.is_credenza_virtual && (
          <div className="flex items-center gap-2 text-xs">
            <span className="text-slate-400">Folder:</span>
            <select
              value={channelMeta.folder_id ? String(channelMeta.folder_id) : ""}
              onChange={(e) => void handleAssignFolder(e.target.value)}
              className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
            >
              <option value="">Unfiled</option>
              {folders.map((f) => (
                <option key={f.id} value={String(f.id)}>
                  {f.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Full Channel YouTube API History Search */}
        <form onSubmit={handleSearchArchive} className="space-y-1.5">
          <label className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
            Search Full Channel History {status?.has_api_key ? "(YouTube API · 100 units)" : "(API key required)"}
          </label>
          <div className="flex gap-1.5">
            <div className="relative flex-1 min-w-0">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={archiveQuery}
                onChange={(e) => setArchiveQuery(e.target.value)}
                placeholder="Find older videos on this channel…"
                className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
              />
            </div>
            <button
              type="submit"
              disabled={!archiveQuery.trim() || searchingArchive}
              className="px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-40 text-slate-950 text-xs font-bold"
            >
              {searchingArchive ? "…" : "Search"}
            </button>
          </div>
        </form>

        {error && (
          <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-3 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}

        {archiveItems.length > 0 && (
          <div className="space-y-2">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-300">
              Archive Results ({archiveItems.length})
            </div>
            <div className="space-y-1.5">
              {archiveItems.map((it) => (
                <button
                  key={it.id}
                  type="button"
                  onClick={() => {
                    onPlayVideo(it.id, { title: it.title, channelId, channelTitle: it.channel_title });
                    onClose();
                  }}
                  className="w-full text-left flex items-center gap-2.5 p-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-800 transition"
                >
                  <img src={it.thumbnail_url} alt="" className="w-24 aspect-video rounded object-cover shrink-0 bg-slate-950" />
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-slate-100 line-clamp-2 leading-tight">{it.title}</div>
                    <div className="text-[10px] text-slate-400 mt-0.5">
                      {formatDuration(it.duration_sec)}
                      {it.view_count != null && ` • ${formatViews(it.view_count)}`}
                      {it.published_at && ` • ${formatRelativeDate(it.published_at)}`}
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Cached Uploads */}
        <div className="space-y-2">
          <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
            Recent Uploads ({cachedVideos.length})
          </div>
          {loading ? (
            <div className="text-xs text-slate-400 py-4 text-center">Loading channel videos…</div>
          ) : cachedVideos.length === 0 ? (
            <div className="text-xs text-slate-500 py-4 text-center">No cached uploads yet. Hit Refresh in Inbox.</div>
          ) : (
            <div className="space-y-1.5">
              {cachedVideos.map((v) => (
                <button
                  key={v.video_id}
                  type="button"
                  onClick={() => {
                    onPlayVideo(v.video_id, {
                      title: v.title,
                      channelId: v.channel_id,
                      channelTitle: v.channel_title,
                    });
                    onClose();
                  }}
                  className="w-full text-left flex items-center gap-2.5 p-1.5 rounded-lg bg-slate-900/70 hover:bg-slate-800 border border-slate-800 transition"
                >
                  <div className="relative w-24 aspect-video rounded overflow-hidden shrink-0 bg-slate-950">
                    <img src={v.thumbnail_url} alt="" className="w-full h-full object-cover" />
                    {v.duration_sec && (
                      <span className="absolute bottom-0.5 right-0.5 px-1 rounded bg-black/85 text-[9px] font-semibold text-white tabular-nums">
                        {formatDuration(v.duration_sec)}
                      </span>
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-slate-100 line-clamp-2 leading-tight">{v.title}</div>
                    <div className="text-[10px] text-slate-400 mt-0.5 flex items-center gap-1.5">
                      <span>{formatRelativeDate(v.published_at)}</span>
                      {v.view_count != null && <span>• {formatViews(v.view_count)}</span>}
                      {v.watched && <span className="text-emerald-400">• Watched</span>}
                    </div>
                  </div>
                  <Play className="w-3.5 h-3.5 text-rose-400 shrink-0 mr-1" />
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
