import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ChevronRight,
  EyeOff,
  Folder,
  LayoutGrid,
  Pin,
  Play,
  RefreshCw,
  Rows3,
  Search,
  Settings2,
} from "lucide-react";
import { reelApi } from "../api";
import { VideoCard } from "../components/VideoCard";
import { reelPlayerStore, type ReelContextVideo } from "../playerStore";
import type {
  ReelFolderItem,
  ReelSavedQueryItem,
  ReelStatusResponse,
  ReelTopicHubShelf,
  ReelVideoItem,
} from "../types";

interface Props {
  status: ReelStatusResponse | null;
  folders: ReelFolderItem[];
  savedQueries: ReelSavedQueryItem[];
  hasActiveTv: boolean;
  feedRevision: number;
  onPlayVideo: (video: ReelVideoItem, contextList?: ReelContextVideo[]) => void;
  onOpenDetails: (video: ReelVideoItem, contextList?: ReelContextVideo[]) => void;
  onQueueVideo: (video: ReelVideoItem) => void;
  onSendToTv: (video: ReelVideoItem) => void;
  onOpenSetup: () => void;
  onResolveUrl: (url: string) => Promise<void>;
  onOpenChannel: (channelId: string, channelTitle: string) => void;
  onSaveQuery: (query: string) => Promise<void>;
  onDeleteSavedQuery: (id: number) => Promise<void>;
}

export const InboxPage: React.FC<Props> = ({
  status,
  folders,
  savedQueries,
  hasActiveTv,
  feedRevision,
  onPlayVideo,
  onOpenDetails,
  onQueueVideo,
  onSendToTv,
  onOpenSetup,
  onResolveUrl,
  onOpenChannel,
  onSaveQuery,
  onDeleteSavedQuery,
}) => {
  const initialSnap = useRef(reelPlayerStore.getInboxSnapshot());
  const [items, setItems] = useState<ReelVideoItem[]>(() => initialSnap.current?.items ?? []);
  const [total, setTotal] = useState<number>(() => initialSnap.current?.total ?? 0);
  const [hubs, setHubs] = useState<ReelTopicHubShelf[]>([]);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [folderFilter, setFolderFilter] = useState<string>(() => initialSnap.current?.folderFilter ?? "");
  const [unwatchedOnly, setUnwatchedOnly] = useState<boolean>(() => initialSnap.current?.unwatchedOnly ?? true);
  const [hideShorts, setHideShorts] = useState<boolean>(
    () => initialSnap.current?.hideShorts ?? (status?.hide_shorts_default ?? true)
  );
  const [includeCredenza, setIncludeCredenza] = useState<boolean>(
    () => initialSnap.current?.includeCredenza ?? (status?.include_credenza_channels ?? false)
  );
  const [searchText, setSearchText] = useState(() => initialSnap.current?.searchText ?? "");
  const [durationBucket, setDurationBucket] = useState<string>(() => initialSnap.current?.durationBucket ?? "all");
  const [recencyDays, setRecencyDays] = useState<number | null>(() => initialSnap.current?.recencyDays ?? null);
  const [sortBy, setSortBy] = useState<string>(() => initialSnap.current?.sortBy ?? "newest");
  const [viewMode, setViewMode] = useState<"grid" | "hubs">(() => initialSnap.current?.viewMode ?? "grid");
  const [pasteUrl, setPasteUrl] = useState("");
  const [resolvingUrl, setResolvingUrl] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const autoRefreshedRef = useRef(false);
  const credenzaRefreshedRef = useRef(false);
  const restoredScrollRef = useRef(false);

  // Restore scroll position once when returning from Watch
  useEffect(() => {
    const snap = initialSnap.current;
    if (snap && snap.scrollY > 0 && !restoredScrollRef.current) {
      restoredScrollRef.current = true;
      window.requestAnimationFrame(() => window.scrollTo({ top: snap.scrollY, behavior: "auto" }));
    }
  }, []);

  // Save snapshot continuously so returning from Watch restores exact filters & scroll
  useEffect(() => {
    const saveSnap = () => {
      reelPlayerStore.setInboxSnapshot({
        folderFilter,
        unwatchedOnly,
        hideShorts,
        includeCredenza,
        searchText,
        durationBucket,
        recencyDays,
        sortBy,
        viewMode,
        items,
        total,
        scrollY: window.scrollY,
      });
    };
    saveSnap();
    window.addEventListener("scroll", saveSnap, { passive: true });
    return () => {
      saveSnap();
      window.removeEventListener("scroll", saveSnap);
    };
  }, [
    folderFilter,
    unwatchedOnly,
    hideShorts,
    includeCredenza,
    searchText,
    durationBucket,
    recencyDays,
    sortBy,
    viewMode,
    items,
    total,
  ]);

  const loadFeed = useCallback(
    async (opts?: { refresh?: boolean }) => {
      if (opts?.refresh) setRefreshing(true);
      else if (items.length === 0) setLoading(true);
      setError(null);
      try {
        if (viewMode === "hubs" && !folderFilter && !searchText.trim() && durationBucket === "all" && !recencyDays) {
          if (opts?.refresh) {
            await reelApi.refreshFeed(includeCredenza);
          }
          const hres = await reelApi.getHubs({
            unwatchedOnly,
            hideShorts,
            includeCredenza,
            perFolder: 4,
          });
          setHubs(hres.shelves);
          setTotal(hres.shelves.reduce((acc, s) => acc + s.total, 0));
        } else {
          const res = await reelApi.getFeed({
            folderId: folderFilter || undefined,
            unwatchedOnly,
            hideShorts,
            includeCredenza,
            q: searchText.trim() || undefined,
            durationBucket,
            recencyDays,
            sortBy,
            limit: 60,
            refresh: opts?.refresh,
          });
          setItems(res.items);
          setTotal(res.total);
          if (res.sync_errors.length > 0 && opts?.refresh) {
            setError(`Refreshed with ${res.sync_errors.length} channel error(s).`);
          }
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load inbox.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [
      viewMode,
      folderFilter,
      unwatchedOnly,
      hideShorts,
      includeCredenza,
      searchText,
      durationBucket,
      recencyDays,
      sortBy,
    ]
  );

  useEffect(() => {
    void loadFeed();
  }, [loadFeed, feedRevision]);

  // Auto-sync once when channels exist (e.g. right after OAuth sync) but no videos have been pulled yet
  useEffect(() => {
    if (
      status &&
      status.channel_count > 0 &&
      status.video_count === 0 &&
      !status.last_feed_sync_at &&
      !autoRefreshedRef.current
    ) {
      autoRefreshedRef.current = true;
      void loadFeed({ refresh: true });
    }
  }, [status, loadFeed]);

  useEffect(() => {
    if (
      folderFilter === "credenza" &&
      !loading &&
      !refreshing &&
      items.length === 0 &&
      !credenzaRefreshedRef.current
    ) {
      credenzaRefreshedRef.current = true;
      void loadFeed({ refresh: true });
    }
  }, [folderFilter, loading, refreshing, items.length, loadFeed]);

  const handleToggleWatched = async (video: ReelVideoItem) => {
    const next = !video.watched;
    try {
      await reelApi.updateVideoState(video.video_id, { watched: next });
      setItems((prev) =>
        prev
          .map((v) => (v.video_id === video.video_id ? { ...v, watched: next } : v))
          .filter((v) => !(unwatchedOnly && v.watched))
      );
      setHubs((prev) =>
        prev.map((s) => ({
          ...s,
          videos: s.videos
            .map((v) => (v.video_id === video.video_id ? { ...v, watched: next } : v))
            .filter((v) => !(unwatchedOnly && v.watched)),
        }))
      );
    } catch {
      // ignore
    }
  };

  const handlePasteSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pasteUrl.trim()) return;
    setResolvingUrl(true);
    setError(null);
    try {
      await onResolveUrl(pasteUrl.trim());
      setPasteUrl("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open URL.");
    } finally {
      setResolvingUrl(false);
    }
  };

  const contextListFrom = (arr: ReelVideoItem[]): ReelContextVideo[] =>
    arr.map((v) => ({
      video_id: v.video_id,
      title: v.title,
      channel_id: v.channel_id,
      channel_title: v.channel_title,
      position_sec: v.watched ? 0 : v.position_sec,
    }));

  const showingHubs =
    viewMode === "hubs" && !folderFilter && !searchText.trim() && durationBucket === "all" && !recencyDays;

  return (
    <div className="space-y-3">
      {/* Row 1: Paste URL + Filter Inbox + View Mode + Refresh */}
      <div className="flex flex-wrap items-center gap-2">
        <form onSubmit={handlePasteSubmit} className="flex items-center gap-1.5 flex-1 min-w-[220px] max-w-sm">
          <input
            type="text"
            value={pasteUrl}
            onChange={(e) => setPasteUrl(e.target.value)}
            placeholder="Paste any YouTube URL or ID…"
            className="flex-1 min-w-0 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
          />
          <button
            type="submit"
            disabled={!pasteUrl.trim() || resolvingUrl}
            className="px-2.5 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-40 text-slate-950 text-xs font-bold inline-flex items-center gap-1 transition"
          >
            <Play className="w-3 h-3 fill-current" />
            Play
          </button>
        </form>

        <div className="flex items-center gap-1 min-w-[180px] flex-1 max-w-[280px]">
          <div className="relative flex-1 min-w-0">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Filter inbox…"
              className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-slate-700"
            />
          </div>
          {searchText.trim() && (
            <button
              type="button"
              onClick={() => void onSaveQuery(searchText.trim())}
              title="Pin this filter as a Topic chip"
              className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-800 hover:border-rose-500/40 text-rose-300 transition"
            >
              <Pin className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <button
          type="button"
          onClick={() => setUnwatchedOnly((v) => !v)}
          className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
            unwatchedOnly
              ? "bg-rose-500/15 border-rose-500/45 text-rose-200"
              : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
          }`}
        >
          {unwatchedOnly ? "Unwatched" : "All"}
        </button>

        <button
          type="button"
          onClick={() => setHideShorts((v) => !v)}
          className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold inline-flex items-center gap-1 transition ${
            hideShorts
              ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
              : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
          }`}
        >
          <EyeOff className="w-3.5 h-3.5" />
          Shorts
        </button>

        <select
          value={durationBucket}
          onChange={(e) => setDurationBucket(e.target.value)}
          className="px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
          title="Filter by length"
        >
          <option value="all">Any Length</option>
          <option value="short">&lt; 15 min</option>
          <option value="medium">15–45 min</option>
          <option value="long">45+ min</option>
        </select>

        <select
          value={recencyDays ?? ""}
          onChange={(e) => setRecencyDays(e.target.value ? Number(e.target.value) : null)}
          className="px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
          title="Filter by publish window"
        >
          <option value="">Any Time</option>
          <option value="1">24h</option>
          <option value="7">7 days</option>
          <option value="30">30 days</option>
        </select>

        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          className="px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
          title="Sort order"
        >
          <option value="newest">Newest</option>
          <option value="views">Most Viewed</option>
          <option value="shortest">Shortest</option>
          <option value="longest">Longest</option>
        </select>

        <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5">
          <button
            type="button"
            onClick={() => setViewMode("grid")}
            title="Grid view"
            className={`p-1 rounded-md transition ${
              viewMode === "grid" ? "bg-rose-500/25 text-rose-200" : "text-slate-500 hover:text-slate-200"
            }`}
          >
            <LayoutGrid className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setFolderFilter("");
              setSearchText("");
              setDurationBucket("all");
              setRecencyDays(null);
              setViewMode("hubs");
            }}
            title="Topic Hubs shelves"
            className={`p-1 rounded-md transition ${
              viewMode === "hubs" ? "bg-rose-500/25 text-rose-200" : "text-slate-500 hover:text-slate-200"
            }`}
          >
            <Rows3 className="w-3.5 h-3.5" />
          </button>
        </div>

        <button
          type="button"
          onClick={() => void loadFeed({ refresh: true })}
          disabled={refreshing}
          className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200 inline-flex items-center gap-1.5 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin text-rose-400" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Row 2: Folder Pills with unwatched counts + Saved Topic Pins */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => setFolderFilter("")}
          className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition ${
            folderFilter === ""
              ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
              : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
          }`}
        >
          All Subscriptions
        </button>
        {folders.map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => {
              setFolderFilter(String(f.id));
              setViewMode("grid");
            }}
            className={`px-2.5 py-1 rounded-full border text-[11px] font-medium inline-flex items-center gap-1 transition ${
              folderFilter === String(f.id)
                ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            <Folder className="w-3 h-3" />
            {f.name}
            {typeof f.unwatched_count === "number" && (
              <span className="text-[10px] opacity-70 tabular-nums">({f.unwatched_count})</span>
            )}
          </button>
        ))}
        <button
          type="button"
          onClick={() => {
            setFolderFilter("unfiled");
            setViewMode("grid");
          }}
          className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition ${
            folderFilter === "unfiled"
              ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
              : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
          }`}
        >
          Unfiled
        </button>
        <button
          type="button"
          onClick={() => {
            if (!includeCredenza) setIncludeCredenza(true);
            setFolderFilter("credenza");
            setViewMode("grid");
          }}
          className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition ${
            folderFilter === "credenza"
              ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
              : "bg-slate-900/70 border-slate-800 text-cyan-400/80 hover:text-cyan-200"
          }`}
        >
          Credenza Channels
        </button>

        {savedQueries.map((sq) => (
          <span
            key={sq.id}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/35 text-[10.5px] text-amber-200"
          >
            <button
              type="button"
              onClick={() => {
                setSearchText(sq.query);
                setViewMode("grid");
              }}
              className="inline-flex items-center gap-1 hover:text-white"
            >
              <Pin className="w-2.5 h-2.5" />
              {sq.label}
            </button>
            <button
              type="button"
              onClick={() => void onDeleteSavedQuery(sq.id)}
              className="text-amber-400/70 hover:text-rose-300 ml-0.5"
              title="Unpin"
            >
              ×
            </button>
          </span>
        ))}

        <span className="ml-auto text-[11px] text-slate-500 tabular-nums">{total} videos</span>
      </div>

      {error && (
        <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="rounded-xl bg-slate-900/60 border border-slate-800 h-60 animate-pulse" />
          ))}
        </div>
      ) : showingHubs ? (
        hubs.length === 0 ? (
          <div className="rounded-xl bg-slate-900/60 border border-slate-800 p-8 text-center text-xs text-slate-400">
            No Topic Hub shelves yet — organize your channels with AI Auto-Categorize in the Channels tab!
          </div>
        ) : (
          <div className="space-y-5">
            {hubs.map((shelf) => (
              <section key={shelf.folder_id} className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-bold text-slate-100">{shelf.name}</h3>
                    <span className="px-2 py-0.5 rounded-full bg-slate-900 border border-slate-800 text-[10px] text-slate-400 tabular-nums">
                      {shelf.total} videos
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setFolderFilter(shelf.folder_id);
                      setViewMode("grid");
                    }}
                    className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-rose-400 hover:text-rose-300"
                  >
                    View all
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {shelf.videos.map((video) => (
                    <VideoCard
                      key={video.video_id}
                      video={video}
                      hasActiveTv={hasActiveTv}
                      onPlay={(v) => onPlayVideo(v, contextListFrom(shelf.videos))}
                      onOpenDetails={(v) => onOpenDetails(v, contextListFrom(shelf.videos))}
                      onQueue={onQueueVideo}
                      onToggleWatched={handleToggleWatched}
                      onSendToTv={onSendToTv}
                      onOpenChannel={onOpenChannel}
                    />
                  ))}
                </div>
              </section>
            ))}
          </div>
        )
      ) : items.length === 0 ? (
        <div className="rounded-xl bg-slate-900/60 border border-slate-800 p-8 text-center space-y-3">
          <div className="text-sm font-semibold text-slate-200">
            {status && status.channel_count === 0 && folderFilter !== "credenza"
              ? "No channels subscribed in Reel yet"
              : "No matching videos in your inbox"}
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            {status && status.channel_count === 0 && folderFilter !== "credenza"
              ? "Connect your Google Account in Reel Setup to sync your subscriptions, import a Takeout CSV, or tap Credenza Channels."
              : "Try hitting Refresh, clearing filters, or turning off Unwatched."}
          </p>
          <div className="flex flex-wrap justify-center gap-2">
            <button
              type="button"
              onClick={onOpenSetup}
              className="px-3.5 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 text-xs font-bold inline-flex items-center gap-1.5 transition"
            >
              <Settings2 className="w-3.5 h-3.5" />
              Open Reel Setup
            </button>
            <button
              type="button"
              onClick={() => {
                setIncludeCredenza(true);
                setFolderFilter("credenza");
              }}
              className="px-3.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold transition"
            >
              Browse Credenza Channels
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {items.map((video) => (
            <VideoCard
              key={video.video_id}
              video={video}
              hasActiveTv={hasActiveTv}
              onPlay={(v) => onPlayVideo(v, contextListFrom(items))}
              onOpenDetails={(v) => onOpenDetails(v, contextListFrom(items))}
              onQueue={(v) => {
                onQueueVideo(v);
                setItems((prev) =>
                  prev.map((x) => (x.video_id === v.video_id ? { ...x, in_queue: true } : x))
                );
              }}
              onToggleWatched={handleToggleWatched}
              onSendToTv={onSendToTv}
              onOpenChannel={onOpenChannel}
            />
          ))}
        </div>
      )}
    </div>
  );
};
