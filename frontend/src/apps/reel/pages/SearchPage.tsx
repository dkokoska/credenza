import React, { useEffect, useState } from "react";
import {
  Check,
  Clock,
  Globe,
  HardDrive,
  ListPlus,
  Pin,
  Play,
  Search,
  Settings2,
  Sparkles,
  UserCheck,
  UserPlus,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { reelApi } from "../api";
import { VideoCard } from "../components/VideoCard";
import {
  formatDuration,
  formatRelativeDate,
  formatViews,
  type ReelLocalSearchResponse,
  type ReelSavedQueryItem,
  type ReelSearchItem,
  type ReelStatusResponse,
  type ReelVideoItem,
} from "../types";

interface Props {
  status: ReelStatusResponse | null;
  savedQueries: ReelSavedQueryItem[];
  hasActiveTv: boolean;
  onPlayVideo: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string; startSeconds?: number }) => void;
  onOpenDetails: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string; startSeconds?: number }) => void;
  onQueueVideo: (item: { video_id: string; title: string; channel_id?: string | null; channel_title: string; thumbnail_url: string; duration_sec?: number | null }) => void;
  onSendToTv: (video: ReelVideoItem) => void;
  onOpenSetup: () => void;
  onOpenChannel: (channelId: string, channelTitle: string) => void;
  onSaveQuery: (query: string) => Promise<void>;
  onDeleteSavedQuery: (id: number) => Promise<void>;
}

type SearchMode = "local" | "youtube";

export const SearchPage: React.FC<Props> = ({
  status,
  savedQueries,
  hasActiveTv,
  onPlayVideo,
  onOpenDetails,
  onQueueVideo,
  onSendToTv,
  onOpenSetup,
  onOpenChannel,
  onSaveQuery,
  onDeleteSavedQuery,
}) => {
  const [mode, setMode] = useState<SearchMode>("local");
  const [query, setQuery] = useState("");
  const [localRes, setLocalRes] = useState<ReelLocalSearchResponse | null>(null);
  const [localLoading, setLocalLoading] = useState(false);

  const [searchType, setSearchType] = useState<"video" | "channel" | "playlist">("video");
  const [order, setOrder] = useState<"relevance" | "date" | "viewCount">("relevance");
  const [duration, setDuration] = useState<"any" | "short" | "medium" | "long">("any");
  const [uploadWindow, setUploadWindow] = useState<string>("");
  const [ytItems, setYtItems] = useState<ReelSearchItem[]>([]);
  const [nextPageToken, setNextPageToken] = useState<string | null>(null);
  const [ytLoading, setYtLoading] = useState(false);
  const [needsKey, setNeedsKey] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Instant 0-quota local search (debounced)
  useEffect(() => {
    if (mode !== "local") return;
    const q = query.trim();
    if (!q) {
      setLocalRes(null);
      return;
    }
    const timer = window.setTimeout(() => {
      setLocalLoading(true);
      reelApi
        .localSearch(q, 30)
        .then(setLocalRes)
        .catch(() => {})
        .finally(() => setLocalLoading(false));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [mode, query]);

  const runYouTubeSearch = async (qStr: string, pageToken?: string) => {
    const clean = qStr.trim();
    if (!clean) return;
    setYtLoading(true);
    setError(null);
    setNeedsKey(false);
    let publishedAfter: string | undefined;
    if (uploadWindow) {
      const days = Number(uploadWindow);
      if (Number.isFinite(days) && days > 0) {
        publishedAfter = new Date(Date.now() - days * 86400_000).toISOString();
      }
    }
    try {
      const res = await reelApi.search({
        q: clean,
        type: searchType,
        order,
        duration: searchType === "video" ? duration : "any",
        publishedAfter,
        pageToken,
      });
      if (res.requires_api_key) {
        setNeedsKey(true);
        setYtItems([]);
        setNextPageToken(null);
        return;
      }
      setYtItems((prev) => (pageToken ? [...prev, ...res.items] : res.items));
      setNextPageToken(res.next_page_token || null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed.");
    } finally {
      setYtLoading(false);
    }
  };

  const handleSubscribe = async (item: ReelSearchItem) => {
    try {
      await reelApi.addChannel(item.id, null, Boolean(status?.oauth_connected));
      setYtItems((prev) => prev.map((x) => (x.id === item.id ? { ...x, is_subscribed: true } : x)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Subscribe failed.");
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    if (mode === "youtube") {
      void runYouTubeSearch(query);
    } else {
      setLocalLoading(true);
      reelApi
        .localSearch(query.trim(), 40)
        .then(setLocalRes)
        .catch(() => {})
        .finally(() => setLocalLoading(false));
    }
  };

  return (
    <div className="space-y-3.5">
      <FolderTabShell
        accent="rose"
        activeTab={mode}
        onTabChange={(id) => setMode(id as SearchMode)}
        ariaLabel="Search source"
        tabs={[
          { id: "local", label: "My Library & Transcripts (0 Quota)", icon: <HardDrive className="w-3.5 h-3.5" /> },
          { id: "youtube", label: "All of YouTube (Live API)", icon: <Globe className="w-3.5 h-3.5" /> },
        ]}
      />

      <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[240px]">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={
              mode === "local"
                ? "Instant search across cached videos, channels, AI briefs & transcripts…"
                : "Search all of YouTube (100 quota units per search)…"
            }
            className="w-full pl-9 pr-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
          />
        </div>

        {query.trim() && (
          <button
            type="button"
            onClick={() => void onSaveQuery(query.trim())}
            title="Pin this topic query"
            className="px-2.5 py-2 rounded-lg bg-slate-900 hover:bg-amber-500/15 border border-slate-800 hover:border-amber-500/40 text-xs text-amber-200 inline-flex items-center gap-1"
          >
            <Pin className="w-3.5 h-3.5" />
            Pin
          </button>
        )}

        {mode === "youtube" && (
          <>
            <select
              value={searchType}
              onChange={(e) => setSearchType(e.target.value as "video" | "channel" | "playlist")}
              className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
            >
              <option value="video">Videos</option>
              <option value="channel">Channels</option>
              <option value="playlist">Playlists</option>
            </select>
            <select
              value={order}
              onChange={(e) => setOrder(e.target.value as "relevance" | "date" | "viewCount")}
              className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
            >
              <option value="relevance">Relevance</option>
              <option value="date">Newest</option>
              <option value="viewCount">Most Viewed</option>
            </select>
            {searchType === "video" && (
              <>
                <select
                  value={duration}
                  onChange={(e) => setDuration(e.target.value as "any" | "short" | "medium" | "long")}
                  className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                >
                  <option value="any">Any Length</option>
                  <option value="short">Under 4m</option>
                  <option value="medium">4–20m</option>
                  <option value="long">20m+</option>
                </select>
                <select
                  value={uploadWindow}
                  onChange={(e) => setUploadWindow(e.target.value)}
                  className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200"
                >
                  <option value="">Any Date</option>
                  <option value="1">Last 24h</option>
                  <option value="7">Last 7d</option>
                  <option value="30">Last 30d</option>
                  <option value="365">Last Year</option>
                </select>
              </>
            )}
          </>
        )}

        <button
          type="submit"
          disabled={!query.trim() || ytLoading || localLoading}
          className="px-4 py-2 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-40 text-slate-950 text-xs font-bold transition"
        >
          {ytLoading || localLoading ? "Searching…" : "Search"}
        </button>
      </form>

      {/* Saved Topic Pins */}
      {savedQueries.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[10.5px] font-semibold text-slate-500 mr-1">Pinned Topics:</span>
          {savedQueries.map((sq) => (
            <span
              key={sq.id}
              className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/35 text-[11px] text-amber-200"
            >
              <button
                type="button"
                onClick={() => {
                  setQuery(sq.query);
                  if (mode === "youtube") void runYouTubeSearch(sq.query);
                }}
                className="inline-flex items-center gap-1 hover:text-white"
              >
                <Pin className="w-2.5 h-2.5" />
                {sq.label}
              </button>
              <button
                type="button"
                onClick={() => void onDeleteSavedQuery(sq.id)}
                className="text-amber-400/70 hover:text-rose-300"
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      {error && (
        <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* LOCAL UNIFIED SEARCH RESULTS */}
      {mode === "local" && (
        <div className="space-y-5">
          {!query.trim() ? (
            <div className="rounded-xl bg-slate-900/60 border border-slate-800 p-8 text-center text-xs text-slate-400">
              Start typing to search your cached videos, 179 subscribed channels, saved AI Briefs, and transcript timestamps for <strong className="text-emerald-300">0 API quota</strong>.
            </div>
          ) : localLoading && !localRes ? (
            <div className="text-xs text-slate-400 py-8 text-center">Searching local library…</div>
          ) : localRes ? (
            <>
              {/* Transcript Hits */}
              {localRes.transcript_hits.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-rose-300 inline-flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5" />
                    Transcript Matches ({localRes.transcript_hits.length})
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {localRes.transcript_hits.map((hit, idx) => (
                      <button
                        key={`${hit.video_id}-${hit.start_sec}-${idx}`}
                        type="button"
                        onClick={() =>
                          onPlayVideo(hit.video_id, {
                            title: hit.title,
                            channelTitle: hit.channel_title,
                            startSeconds: hit.start_sec,
                          })
                        }
                        className="text-left p-2.5 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-800 transition flex items-start gap-2.5"
                      >
                        <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/40 font-mono text-[10.5px] text-rose-300 shrink-0 tabular-nums">
                          {hit.time_label}
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="text-xs font-semibold text-slate-100 truncate">{hit.title}</div>
                          <div className="text-[11px] text-slate-400 line-clamp-2 mt-0.5">
                            &ldquo;{hit.snippet}&rdquo;
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {/* Matching Channels */}
              {localRes.channels.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                    Channels ({localRes.channels.length})
                  </h3>
                  <div className="flex flex-wrap gap-2">
                    {localRes.channels.map((ch) => (
                      <button
                        key={ch.channel_id}
                        type="button"
                        onClick={() => onOpenChannel(ch.channel_id, ch.title)}
                        className="px-3 py-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-100 inline-flex items-center gap-2 transition"
                      >
                        <span>{ch.title}</span>
                        {ch.folder_name && (
                          <span className="text-[10px] text-rose-300 font-normal">{ch.folder_name}</span>
                        )}
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {/* Matching AI Briefs */}
              {localRes.briefs.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-amber-300 inline-flex items-center gap-1.5">
                    <Sparkles className="w-3.5 h-3.5" />
                    AI Briefs ({localRes.briefs.length})
                  </h3>
                  <div className="space-y-2">
                    {localRes.briefs.map((b) => (
                      <button
                        key={b.video_id}
                        type="button"
                        onClick={() => onOpenDetails(b.video_id, { title: b.title, channelTitle: b.channel_title })}
                        className="w-full text-left p-3 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-800 transition space-y-1"
                      >
                        <div className="text-xs font-bold text-slate-100">{b.title}</div>
                        <p className="text-[11.5px] text-slate-400 line-clamp-2">{b.summary}</p>
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {/* Matching Videos */}
              <section className="space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                    Videos ({localRes.videos.length})
                  </h3>
                  <button
                    type="button"
                    onClick={() => {
                      setMode("youtube");
                      void runYouTubeSearch(query);
                    }}
                    className="text-[11px] font-semibold text-cyan-400 hover:text-cyan-300"
                  >
                    Search all of YouTube for &ldquo;{query.trim()}&rdquo; →
                  </button>
                </div>
                {localRes.videos.length === 0 ? (
                  <div className="text-xs text-slate-500 py-4">No cached videos matched.</div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
                    {localRes.videos.map((v) => (
                      <VideoCard
                        key={v.video_id}
                        video={v}
                        hasActiveTv={hasActiveTv}
                        onPlay={(vid) =>
                          onPlayVideo(vid.video_id, {
                            title: vid.title,
                            channelId: vid.channel_id,
                            channelTitle: vid.channel_title,
                          })
                        }
                        onOpenDetails={(vid) =>
                          onOpenDetails(vid.video_id, {
                            title: vid.title,
                            channelId: vid.channel_id,
                            channelTitle: vid.channel_title,
                          })
                        }
                        onQueue={onQueueVideo}
                        onSendToTv={onSendToTv}
                        onOpenChannel={onOpenChannel}
                      />
                    ))}
                  </div>
                )}
              </section>
            </>
          ) : null}
        </div>
      )}

      {/* LIVE YOUTUBE SEARCH RESULTS */}
      {mode === "youtube" && (
        <>
          {needsKey && (
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/35 p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs text-amber-200">
                Live YouTube search requires a YouTube Data API v3 key (or connected Google OAuth).
              </div>
              <button
                type="button"
                onClick={onOpenSetup}
                className="px-3 py-1.5 rounded-lg bg-amber-400 text-slate-950 text-xs font-bold inline-flex items-center gap-1"
              >
                <Settings2 className="w-3.5 h-3.5" />
                Configure API Key
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
            {ytItems.map((item) => (
              <div
                key={`${item.kind}-${item.id}`}
                className="rounded-xl bg-slate-900/80 border border-slate-800 hover:border-rose-500/40 overflow-hidden flex flex-col transition"
              >
                <button
                  type="button"
                  onClick={() => {
                    if (item.kind === "video") {
                      onPlayVideo(item.id, {
                        title: item.title,
                        channelId: item.channel_id || "",
                        channelTitle: item.channel_title,
                      });
                    } else if (item.kind === "channel") {
                      onOpenChannel(item.id, item.title);
                    }
                  }}
                  className="relative aspect-video w-full bg-slate-950 overflow-hidden"
                >
                  <img src={item.thumbnail_url} alt={item.title} loading="lazy" className="w-full h-full object-cover" />
                  {item.kind === "video" && item.duration_sec ? (
                    <span className="absolute bottom-1.5 right-1.5 px-1.5 py-0.5 rounded bg-black/85 text-[10px] font-semibold text-slate-100 tabular-nums">
                      {formatDuration(item.duration_sec)}
                    </span>
                  ) : (
                    <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-slate-950/85 border border-slate-700 text-[9px] font-bold uppercase text-slate-200">
                      {item.kind}
                    </span>
                  )}
                </button>
                <div className="p-2.5 flex-1 flex flex-col gap-1.5">
                  <div className="text-[12.5px] font-semibold text-slate-100 line-clamp-2 leading-snug">
                    {item.title}
                  </div>
                  <div className="text-[11px] text-slate-400 truncate">
                    {item.channel_id ? (
                      <button
                        type="button"
                        onClick={() => onOpenChannel(item.channel_id!, item.channel_title)}
                        className="hover:text-rose-300 hover:underline"
                      >
                        {item.channel_title}
                      </button>
                    ) : (
                      item.channel_title
                    )}
                    {item.view_count != null && ` • ${formatViews(item.view_count)}`}
                    {item.published_at && ` • ${formatRelativeDate(item.published_at)}`}
                  </div>
                  <div className="pt-1 mt-auto flex items-center gap-1.5 border-t border-slate-800/70">
                    {item.kind === "video" && (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            onPlayVideo(item.id, {
                              title: item.title,
                              channelId: item.channel_id || "",
                              channelTitle: item.channel_title,
                            })
                          }
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-rose-500/15 border border-rose-500/35 text-[10.5px] font-semibold text-rose-200"
                        >
                          <Play className="w-3 h-3" />
                          Watch
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            onQueueVideo({
                              video_id: item.id,
                              title: item.title,
                              channel_id: item.channel_id,
                              channel_title: item.channel_title,
                              thumbnail_url: item.thumbnail_url,
                              duration_sec: item.duration_sec,
                            });
                            setYtItems((prev) => prev.map((x) => (x.id === item.id ? { ...x, in_queue: true } : x)));
                          }}
                          className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border text-[10.5px] ${
                            item.in_queue
                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                              : "bg-slate-950 border-slate-800 text-slate-300"
                          }`}
                        >
                          {item.in_queue ? <Check className="w-3 h-3" /> : <ListPlus className="w-3 h-3" />}
                          {item.in_queue ? "Queued" : "Queue"}
                        </button>
                      </>
                    )}
                    {item.kind === "channel" && (
                      <button
                        type="button"
                        onClick={() => void handleSubscribe(item)}
                        disabled={item.is_subscribed}
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[10.5px] font-semibold ${
                          item.is_subscribed
                            ? "bg-slate-800 border-slate-700 text-slate-300"
                            : "bg-rose-500 border-rose-400 text-slate-950"
                        }`}
                      >
                        {item.is_subscribed ? <UserCheck className="w-3 h-3" /> : <UserPlus className="w-3 h-3" />}
                        {item.is_subscribed ? "Subscribed" : "Subscribe"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>

          {nextPageToken && (
            <div className="flex justify-center">
              <button
                type="button"
                onClick={() => void runYouTubeSearch(query, nextPageToken)}
                disabled={ytLoading}
                className="px-4 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-200"
              >
                {ytLoading ? "Loading…" : "Load More"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
};
