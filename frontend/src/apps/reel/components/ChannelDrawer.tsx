import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  EyeOff,
  FileText,
  ListPlus,
  Play,
  Search,
  Sparkles,
  X,
} from "lucide-react";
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
import { SendToAppMenu, type ReelSendResult } from "./SendToAppMenu";

interface Props {
  channelId: string | null;
  channelTitle: string;
  folders: ReelFolderItem[];
  status: ReelStatusResponse | null;
  onClose: () => void;
  onPlayVideo: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string }) => void;
  onSubscriptionsChanged: () => void;
  onSelectChannel?: (channelId: string, channelTitle: string) => void;
  onOpenDetails?: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string }) => void;
  onQueueVideo?: (video: ReelVideoItem) => void;
  onSentToApp?: (result: ReelSendResult) => void;
  onSendToAppError?: (err: string) => void;
}

const UPLOADS_PAGE_SIZE = 20;

export const ChannelDrawer: React.FC<Props> = ({
  channelId,
  channelTitle,
  folders,
  status,
  onClose,
  onPlayVideo,
  onSubscriptionsChanged,
  onSelectChannel,
  onOpenDetails,
  onQueueVideo,
  onSentToApp,
  onSendToAppError,
}) => {
  const panelRef = useRef<HTMLDivElement | null>(null);
  const [allChannels, setAllChannels] = useState<ReelChannelItem[]>([]);
  const [channelMeta, setChannelMeta] = useState<ReelChannelItem | null>(null);
  const [cachedVideos, setCachedVideos] = useState<ReelVideoItem[]>([]);
  const [totalUploads, setTotalUploads] = useState(0);
  const [page, setPage] = useState(1);
  const [unwatchedOnly, setUnwatchedOnly] = useState(false);
  const [hideShorts, setHideShorts] = useState(false);
  const [sortBy, setSortBy] = useState("newest");

  const [archiveQuery, setArchiveQuery] = useState("");
  const [archiveItems, setArchiveItems] = useState<ReelSearchItem[]>([]);
  const [archiveNextToken, setArchiveNextToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [searchingArchive, setSearchingArchive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Load channel list once per drawer open session for Prev/Next channel switching
  useEffect(() => {
    if (!channelId) return;
    let active = true;
    reelApi
      .getChannels(true)
      .then((chs) => {
        if (!active) return;
        setAllChannels(chs);
        setChannelMeta(chs.find((c) => c.channel_id === channelId) || null);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [Boolean(channelId)]);

  // Reset per-channel state when switching channelId
  useEffect(() => {
    if (!channelId) return;
    setArchiveQuery("");
    setArchiveItems([]);
    setArchiveNextToken(null);
    setError(null);
    setPage(1);
    setChannelMeta((prev) => {
      if (prev?.channel_id === channelId) return prev;
      return allChannels.find((c) => c.channel_id === channelId) || null;
    });
    panelRef.current?.scrollTo({ top: 0, behavior: "auto" });
  }, [channelId, allChannels]);

  // Load paginated uploads whenever channel, filters, sort, or page change
  useEffect(() => {
    if (!channelId) return;
    let active = true;
    setLoading(true);
    setError(null);
    reelApi
      .getFeed({
        channelId,
        unwatchedOnly,
        hideShorts,
        sortBy,
        limit: UPLOADS_PAGE_SIZE,
        offset: (page - 1) * UPLOADS_PAGE_SIZE,
      })
      .then((feed) => {
        if (!active) return;
        setCachedVideos(feed.items);
        setTotalUploads(feed.total);
      })
      .catch((e) => {
        if (!active) return;
        setError(e instanceof Error ? e.message : "Failed to load channel.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [channelId, unwatchedOnly, hideShorts, sortBy, page]);

  // Escape closes drawer (unless typing inside an input/select)
  useEffect(() => {
    if (!channelId) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key !== "Escape") return;
      const tag = (document.activeElement?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [channelId, onClose]);

  const channelIdx = useMemo(
    () => (channelId ? allChannels.findIndex((c) => c.channel_id === channelId) : -1),
    [allChannels, channelId]
  );
  const prevChannel = channelIdx > 0 ? allChannels[channelIdx - 1] : null;
  const nextChannel =
    channelIdx >= 0 && channelIdx < allChannels.length - 1 ? allChannels[channelIdx + 1] : null;

  if (!channelId) return null;

  const totalPages = Math.max(1, Math.ceil(totalUploads / UPLOADS_PAGE_SIZE));
  const rangeStart = totalUploads === 0 ? 0 : (page - 1) * UPLOADS_PAGE_SIZE + 1;
  const rangeEnd = Math.min(totalUploads, page * UPLOADS_PAGE_SIZE);

  const goToPage = (nextPage: number) => {
    const clamped = Math.max(1, Math.min(totalPages, nextPage));
    if (clamped === page) return;
    setPage(clamped);
    panelRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleAssignFolder = async (value: string) => {
    if (!channelMeta) return;
    try {
      const updated = await reelApi.updateChannel(
        channelId,
        value === "" ? { clear_folder: true } : { folder_id: Number(value) }
      );
      setChannelMeta(updated);
      setAllChannels((prev) => prev.map((c) => (c.channel_id === channelId ? updated : c)));
      onSubscriptionsChanged();
    } catch {
      // ignore
    }
  };

  const runArchiveSearch = async (pageToken?: string) => {
    if (!archiveQuery.trim()) return;
    setSearchingArchive(true);
    setError(null);
    try {
      const res = await reelApi.search({
        q: archiveQuery.trim(),
        channelId,
        type: "video",
        order: "relevance",
        pageToken,
      });
      if (res.requires_api_key) {
        setError("Configure a YouTube Data API v3 key in Setup to search full channel history.");
        setArchiveItems([]);
        setArchiveNextToken(null);
      } else {
        setArchiveItems((prev) => (pageToken ? [...prev, ...res.items] : res.items));
        setArchiveNextToken(res.next_page_token || null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Archive search failed.");
    } finally {
      setSearchingArchive(false);
    }
  };

  const handleSearchArchive = async (e: React.FormEvent) => {
    e.preventDefault();
    await runArchiveSearch(undefined);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        ref={panelRef}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg bg-[#0d1424] border-l border-slate-800 h-full overflow-y-auto p-5 flex flex-col gap-4 shadow-2xl"
      >
        {/* Header + Channel Switcher */}
        <div className="space-y-2.5">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-base font-bold text-slate-100 truncate">
                {channelMeta?.title || channelTitle || channelId}
              </h2>
              <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-1.5 mt-0.5">
                <span>{channelMeta?.handle || channelId}</span>
                {channelMeta?.folder_name && (
                  <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-200 text-[10px] font-semibold">
                    {channelMeta.folder_name}
                  </span>
                )}
                {channelMeta?.credenza_apps && channelMeta.credenza_apps.length > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-cyan-950/85 border border-cyan-500/45 text-cyan-200 text-[10px] font-semibold">
                    {channelMeta.credenza_apps.join(" · ")}
                  </span>
                )}
                <span>• {channelMeta?.video_count ?? totalUploads} cached videos</span>
              </div>
            </div>
            <div className="flex items-center gap-1 shrink-0">
              <a
                href={`https://www.youtube.com/channel/${encodeURIComponent(channelId)}`}
                target="_blank"
                rel="noreferrer"
                title="Open channel on YouTube"
                className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-cyan-300 transition"
              >
                <ExternalLink className="w-4 h-4" />
              </a>
              <button
                type="button"
                onClick={onClose}
                title="Close (Esc)"
                className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-slate-100 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {onSelectChannel && allChannels.length > 1 && (
            <div className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800/80 text-[11px]">
              <button
                type="button"
                disabled={!prevChannel}
                onClick={() => prevChannel && onSelectChannel(prevChannel.channel_id, prevChannel.title)}
                title={prevChannel ? `Previous: ${prevChannel.title}` : undefined}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-md hover:bg-slate-800 disabled:opacity-35 text-slate-300 font-medium transition max-w-[42%]"
              >
                <ChevronLeft className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">{prevChannel ? prevChannel.title : "Prev"}</span>
              </button>
              <span className="text-[10.5px] font-mono text-slate-500 tabular-nums shrink-0">
                {channelIdx >= 0 ? `${channelIdx + 1}/${allChannels.length}` : allChannels.length}
              </span>
              <button
                type="button"
                disabled={!nextChannel}
                onClick={() => nextChannel && onSelectChannel(nextChannel.channel_id, nextChannel.title)}
                title={nextChannel ? `Next: ${nextChannel.title}` : undefined}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-md hover:bg-slate-800 disabled:opacity-35 text-slate-300 font-medium transition max-w-[42%]"
              >
                <span className="truncate">{nextChannel ? nextChannel.title : "Next"}</span>
                <ChevronRight className="w-3.5 h-3.5 shrink-0" />
              </button>
            </div>
          )}
        </div>

        {/* Folder assignment */}
        {channelMeta && (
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
              {searchingArchive && !archiveNextToken ? "…" : "Search"}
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
            <div className="flex items-center justify-between gap-2">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-300">
                Archive Results ({archiveItems.length})
              </div>
              <button
                type="button"
                onClick={() => {
                  setArchiveItems([]);
                  setArchiveNextToken(null);
                }}
                title="Clear archive results"
                className="text-[10.5px] text-slate-400 hover:text-slate-200 inline-flex items-center gap-0.5"
              >
                <X className="w-3 h-3" />
                Clear
              </button>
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
            {archiveNextToken && (
              <button
                type="button"
                disabled={searchingArchive}
                onClick={() => void runArchiveSearch(archiveNextToken)}
                className="w-full py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 border border-slate-700 text-xs font-semibold text-cyan-300 transition"
              >
                {searchingArchive ? "Loading more…" : "Load More Results"}
              </button>
            )}
          </div>
        )}

        {/* Cached Uploads Controls + List */}
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
              Recent Uploads ({totalUploads})
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setUnwatchedOnly((v) => !v);
                  setPage(1);
                }}
                className={`px-2 py-0.5 rounded-md border text-[10.5px] font-semibold transition ${
                  unwatchedOnly
                    ? "bg-rose-500/15 border-rose-500/45 text-rose-200"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                Unwatched
              </button>
              <button
                type="button"
                onClick={() => {
                  setHideShorts((v) => !v);
                  setPage(1);
                }}
                className={`px-2 py-0.5 rounded-md border text-[10.5px] font-semibold inline-flex items-center gap-1 transition ${
                  hideShorts
                    ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                <EyeOff className="w-2.5 h-2.5" />
                Shorts
              </button>
              <select
                value={sortBy}
                onChange={(e) => {
                  setSortBy(e.target.value);
                  setPage(1);
                }}
                className="px-1.5 py-0.5 rounded-md bg-slate-950 border border-slate-800 text-[10.5px] text-slate-200"
                title="Sort uploads"
              >
                <option value="newest">Newest</option>
                <option value="views">Most Viewed</option>
                <option value="shortest">Shortest</option>
                <option value="longest">Longest</option>
              </select>
            </div>
          </div>

          {loading ? (
            <div className="text-xs text-slate-400 py-4 text-center">Loading channel videos…</div>
          ) : cachedVideos.length === 0 ? (
            <div className="text-xs text-slate-500 py-4 text-center">
              {unwatchedOnly || hideShorts
                ? "No uploads match these filters."
                : "No cached uploads yet. Hit Refresh in Inbox."}
            </div>
          ) : (
            <div className="space-y-1.5">
              {cachedVideos.map((v) => (
                <div
                  key={v.video_id}
                  className="flex items-center gap-2.5 p-1.5 rounded-lg bg-slate-900/70 hover:bg-slate-800/80 border border-slate-800 transition"
                >
                  <button
                    type="button"
                    onClick={() => {
                      onPlayVideo(v.video_id, {
                        title: v.title,
                        channelId: v.channel_id,
                        channelTitle: v.channel_title,
                      });
                      onClose();
                    }}
                    className="relative w-24 aspect-video rounded overflow-hidden shrink-0 bg-slate-950 text-left"
                  >
                    <img src={v.thumbnail_url} alt="" className="w-full h-full object-cover" />
                    {v.duration_sec && (
                      <span className="absolute bottom-0.5 right-0.5 px-1 rounded bg-black/85 text-[9px] font-semibold text-white tabular-nums">
                        {formatDuration(v.duration_sec)}
                      </span>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onPlayVideo(v.video_id, {
                        title: v.title,
                        channelId: v.channel_id,
                        channelTitle: v.channel_title,
                      });
                      onClose();
                    }}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="text-xs font-semibold text-slate-100 hover:text-rose-300 line-clamp-2 leading-tight transition">
                      {v.title}
                    </div>
                    <div className="text-[10px] text-slate-400 mt-0.5 flex flex-wrap items-center gap-1.5">
                      <span>{formatRelativeDate(v.published_at)}</span>
                      {v.view_count != null && <span>• {formatViews(v.view_count)}</span>}
                      {v.watched && <span className="text-emerald-400">• Watched</span>}
                    </div>
                  </button>
                  <div className="flex items-center gap-1 shrink-0">
                    {onQueueVideo && (
                      <button
                        type="button"
                        onClick={() => onQueueVideo(v)}
                        title={v.in_queue ? "In queue" : "Add to queue"}
                        className="p-1 rounded-md bg-slate-950 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-emerald-300 transition"
                      >
                        <ListPlus className="w-3.5 h-3.5" />
                      </button>
                    )}
                    {onOpenDetails && (
                      <button
                        type="button"
                        onClick={() => {
                          onOpenDetails(v.video_id, {
                            title: v.title,
                            channelId: v.channel_id,
                            channelTitle: v.channel_title,
                          });
                          onClose();
                        }}
                        title="Details, Transcript & AI Brief"
                        className={`p-1 rounded-md border transition ${
                          v.has_brief
                            ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                            : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-400 hover:text-cyan-300"
                        }`}
                      >
                        {v.has_brief ? (
                          <Sparkles className="w-3.5 h-3.5" />
                        ) : (
                          <FileText className="w-3.5 h-3.5" />
                        )}
                      </button>
                    )}
                    {onSentToApp && (
                      <SendToAppMenu
                        variant="icon"
                        align="right"
                        video={{
                          videoId: v.video_id,
                          title: v.title,
                          channelId: v.channel_id,
                          channelTitle: v.channel_title,
                          thumbnailUrl: v.thumbnail_url,
                          publishedAt: v.published_at,
                          folderName: v.folder_name || channelMeta?.folder_name,
                          credenzaApps: v.credenza_apps || channelMeta?.credenza_apps,
                        }}
                        onSent={onSentToApp}
                        onError={onSendToAppError}
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        onPlayVideo(v.video_id, {
                          title: v.title,
                          channelId: v.channel_id,
                          channelTitle: v.channel_title,
                        });
                        onClose();
                      }}
                      title="Watch video"
                      className="p-1 rounded-md hover:bg-rose-500/15 text-rose-400 transition"
                    >
                      <Play className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {totalPages > 1 && (
            <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px]">
              <button
                type="button"
                onClick={() => goToPage(page - 1)}
                disabled={page <= 1}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 border border-slate-800 text-slate-200 font-medium transition"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                Prev
              </button>
              <span className="text-slate-400 tabular-nums">
                Page {page}/{totalPages} ({rangeStart}–{rangeEnd} of {totalUploads})
              </span>
              <button
                type="button"
                onClick={() => goToPage(page + 1)}
                disabled={page >= totalPages}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 border border-slate-800 text-slate-200 font-medium transition"
              >
                Next
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
