import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ClipboardPaste,
  Headphones,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Trash2,
  Youtube,
} from "lucide-react";
import { reelApi } from "../api";
import { formatDuration, formatRelativeDate, type ReelQueueItem, type ReelVideoItem } from "../types";

interface Props {
  queue: ReelQueueItem[];
  onPlayVideoId: (
    videoId: string,
    meta?: {
      title?: string;
      channelId?: string;
      channelTitle?: string;
      thumbnailUrl?: string;
      startSeconds?: number;
      playbackMode?: "video" | "audio";
      returnHash?: string;
      returnLabel?: string;
    }
  ) => void;
  onQueueChanged: (next: ReelQueueItem[]) => void;
  onResolveUrl: (url: string, opts?: { mode?: "video" | "audio"; queueOnly?: boolean }) => Promise<void>;
  onNavigateHash: (hash: string) => void;
  onNotify?: (msg: string) => void;
}

const YT_URL_PATTERN = /https?:\/\/(?:www\.|m\.)?(?:youtube\.com\/|youtu\.be\/)/i;

export const QueuePage: React.FC<Props> = ({
  queue,
  onPlayVideoId,
  onQueueChanged,
  onResolveUrl,
  onNavigateHash,
  onNotify,
}) => {
  const [continueList, setContinueList] = useState<ReelVideoItem[]>([]);
  const [loadingCw, setLoadingCw] = useState(false);
  const [pasteInput, setPasteInput] = useState("");
  const [resolving, setResolving] = useState(false);
  const [pasteError, setPasteError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const loadContinueWatching = useCallback(async () => {
    setLoadingCw(true);
    try {
      const res = await reelApi.getContinueWatching(12);
      setContinueList(res.items || []);
    } catch {
      // non-fatal
    } finally {
      setLoadingCw(false);
    }
  }, []);

  useEffect(() => {
    void loadContinueWatching();
    const onQueueEv = () => {
      void loadContinueWatching();
      reelApi
        .getQueue()
        .then(onQueueChanged)
        .catch(() => {});
    };
    window.addEventListener("reel:queue-changed", onQueueEv);
    return () => window.removeEventListener("reel:queue-changed", onQueueEv);
  }, [loadContinueWatching, onQueueChanged]);

  const submitUrl = async (raw: string, mode: "video" | "audio" = "video", queueOnly = false) => {
    const clean = raw.trim();
    if (!clean) return;
    setResolving(true);
    setPasteError(null);
    try {
      await onResolveUrl(clean, { mode, queueOnly });
      setPasteInput("");
    } catch (e) {
      setPasteError(e instanceof Error ? e.message : "Could not resolve YouTube URL.");
    } finally {
      setResolving(false);
    }
  };

  const handleOneTapPaste = async () => {
    setPasteError(null);
    try {
      if (navigator.clipboard?.readText) {
        const clip = (await navigator.clipboard.readText()).trim();
        if (clip && YT_URL_PATTERN.test(clip)) {
          await submitUrl(clip, "video", true);
          return;
        }
        if (clip) {
          setPasteInput(clip);
        }
      }
    } catch {
      // Clipboard blocked on some mobile browsers — fall through to focus input
    }
    inputRef.current?.focus();
    onNotify?.("Paste a YouTube link below and tap Add");
  };

  const handleMove = async (index: number, delta: number) => {
    const target = index + delta;
    if (target < 0 || target >= queue.length) return;
    const copy = [...queue];
    const [item] = copy.splice(index, 1);
    copy.splice(target, 0, item);
    try {
      const updated = await reelApi.reorderQueue(copy.map((q) => q.video_id));
      onQueueChanged(updated);
    } catch {
      // ignore
    }
  };

  const handleRemove = async (videoId: string) => {
    try {
      await reelApi.removeFromQueue(videoId);
      onQueueChanged(queue.filter((q) => q.video_id !== videoId));
    } catch {
      // ignore
    }
  };

  const handleClearAll = async () => {
    try {
      await reelApi.clearQueue();
      onQueueChanged([]);
      onNotify?.("Cleared watch queue");
    } catch {
      // ignore
    }
  };

  return (
    <div className="space-y-4 pb-20 md:pb-6">
      {/* Quick Capture Bar */}
      <section className="rounded-2xl bg-slate-900/80 border border-slate-800 p-3 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={resolving}
            onClick={() => void handleOneTapPaste()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-rose-500 hover:bg-rose-400 text-slate-950 text-xs font-bold min-h-[40px] touch-manipulation active:scale-[0.98] disabled:opacity-60 transition"
          >
            {resolving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ClipboardPaste className="w-3.5 h-3.5" />}
            Paste YouTube Link
          </button>

          {queue.length > 0 && (
            <button
              type="button"
              onClick={() =>
                onPlayVideoId(queue[0].video_id, {
                  title: queue[0].title,
                  channelId: queue[0].channel_id || "",
                  channelTitle: queue[0].channel_title,
                  thumbnailUrl: queue[0].thumbnail_url || undefined,
                  startSeconds: queue[0].position_sec || 0,
                  playbackMode: "audio",
                  returnHash: "#/reel/queue",
                  returnLabel: "Queue",
                })
              }
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-bold min-h-[40px] touch-manipulation active:scale-[0.98] transition"
            >
              <Headphones className="w-3.5 h-3.5" />
              Listen Queue (Audio)
            </button>
          )}

          <button
            type="button"
            onClick={() => void loadContinueWatching()}
            title="Refresh Continue Watching"
            className="ml-auto inline-flex items-center justify-center w-10 h-10 rounded-xl bg-slate-950/70 hover:bg-slate-800 border border-slate-800 text-slate-300 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingCw ? "animate-spin" : ""}`} />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void submitUrl(pasteInput, "video", true);
          }}
          className="flex items-center gap-2"
        >
          <input
            ref={inputRef}
            type="url"
            value={pasteInput}
            onChange={(e) => setPasteInput(e.target.value)}
            placeholder="https://youtube.com/watch?v=... or youtu.be/..."
            className="flex-1 min-w-0 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 focus:border-rose-500/60 focus:outline-none text-xs text-slate-100 placeholder:text-slate-500 min-h-[40px]"
          />
          <button
            type="submit"
            disabled={resolving || !pasteInput.trim()}
            className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 min-h-[40px] disabled:opacity-40 transition"
          >
            Add
          </button>
        </form>

        {pasteError && <p className="text-[11px] text-rose-300">{pasteError}</p>}
      </section>

      {/* Continue Watching Shelf */}
      {(continueList.length > 0 || loadingCw) && (
        <section className="space-y-2">
          <div className="flex items-center justify-between px-0.5">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Continue Watching
            </h2>
            <span className="text-[11px] text-slate-500">{continueList.length} in progress</span>
          </div>

          <div className="flex gap-3 overflow-x-auto pb-2 snap-x snap-mandatory scrollbar-thin">
            {continueList.map((v) => {
              const dur = v.duration_sec || 0;
              const pct = dur > 0 ? Math.min(100, Math.round((v.position_sec / dur) * 100)) : 0;
              const remaining = dur > v.position_sec ? Math.max(0, Math.round(dur - v.position_sec)) : 0;
              return (
                <article
                  key={v.video_id}
                  className="snap-start shrink-0 w-[236px] sm:w-[260px] rounded-xl bg-slate-900/85 border border-slate-800 hover:border-rose-500/45 overflow-hidden flex flex-col transition"
                >
                  <button
                    type="button"
                    onClick={() =>
                      onPlayVideoId(v.video_id, {
                        title: v.title,
                        channelId: v.channel_id,
                        channelTitle: v.channel_title,
                        thumbnailUrl: v.thumbnail_url,
                        startSeconds: v.position_sec,
                        returnHash: "#/reel/queue",
                        returnLabel: "Queue",
                      })
                    }
                    className="relative aspect-video w-full bg-slate-950 overflow-hidden text-left"
                  >
                    {v.thumbnail_url ? (
                      <img
                        src={v.thumbnail_url}
                        alt={v.title}
                        loading="lazy"
                        className="w-full h-full object-cover"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <Youtube className="w-7 h-7" />
                      </div>
                    )}
                    <span className="absolute bottom-2 right-1.5 px-1.5 py-0.5 rounded bg-black/85 text-[10px] font-semibold text-slate-100 tabular-nums">
                      {remaining > 0 ? `${formatDuration(remaining)} left` : formatDuration(v.position_sec)}
                    </span>
                    <div className="absolute bottom-0 inset-x-0 h-1 bg-slate-950/90">
                      <div className="h-full bg-rose-500" style={{ width: `${Math.max(4, pct)}%` }} />
                    </div>
                  </button>

                  <div className="p-2.5 flex flex-col gap-1.5 flex-1">
                    <button
                      type="button"
                      onClick={() =>
                        onPlayVideoId(v.video_id, {
                          title: v.title,
                          channelId: v.channel_id,
                          channelTitle: v.channel_title,
                          thumbnailUrl: v.thumbnail_url,
                          startSeconds: v.position_sec,
                          returnHash: "#/reel/queue",
                          returnLabel: "Queue",
                        })
                      }
                      className="text-left text-xs font-semibold text-slate-100 line-clamp-2 leading-snug"
                    >
                      {v.title}
                    </button>
                    <div className="mt-auto flex items-center justify-between gap-2 text-[11px] text-slate-400">
                      <span className="truncate">{v.channel_title}</span>
                      <button
                        type="button"
                        onClick={() =>
                          onPlayVideoId(v.video_id, {
                            title: v.title,
                            channelId: v.channel_id,
                            channelTitle: v.channel_title,
                            thumbnailUrl: v.thumbnail_url,
                            startSeconds: v.position_sec,
                            playbackMode: "audio",
                            returnHash: "#/reel/queue",
                            returnLabel: "Queue",
                          })
                        }
                        title="Resume in Screen-Off Audio Mode"
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-300 text-[10.5px] font-semibold shrink-0 touch-manipulation"
                      >
                        <Headphones className="w-3 h-3" />
                        Audio
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </section>
      )}

      {/* Up Next Watch Queue */}
      <section className="space-y-2">
        <div className="flex items-center justify-between px-0.5">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
            Up Next ({queue.length})
          </h2>
          {queue.length > 0 && (
            <button
              type="button"
              onClick={() => void handleClearAll()}
              className="text-[11px] text-slate-400 hover:text-rose-300 transition"
            >
              Clear queue
            </button>
          )}
        </div>

        {queue.length === 0 ? (
          <div className="rounded-2xl bg-slate-900/60 border border-slate-800 p-8 text-center space-y-3">
            <div className="text-sm font-semibold text-slate-200">Your Watch Queue is clear</div>
            <p className="text-xs text-slate-400 max-w-sm mx-auto">
              Share any YouTube link to Metis on Telegram, paste a URL above, or queue videos from your Inbox.
            </p>
            <button
              type="button"
              onClick={() => onNavigateHash("#/reel/inbox")}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100"
            >
              <Layers className="w-3.5 h-3.5 text-rose-400" />
              Browse Inbox
            </button>
          </div>
        ) : (
          <div className="space-y-2">
            {queue.map((q, idx) => {
              const dur = q.duration_sec || 0;
              const pct = dur > 0 && q.position_sec > 2 ? Math.min(100, Math.round((q.position_sec / dur) * 100)) : 0;
              const rel = formatRelativeDate(q.added_at);
              return (
                <div
                  key={q.video_id}
                  className="rounded-xl bg-slate-900/80 border border-slate-800 hover:border-slate-700 p-2 flex items-center gap-2.5 min-h-[76px]"
                >
                  <button
                    type="button"
                    onClick={() =>
                      onPlayVideoId(q.video_id, {
                        title: q.title,
                        channelId: q.channel_id || "",
                        channelTitle: q.channel_title,
                        thumbnailUrl: q.thumbnail_url || undefined,
                        startSeconds: q.position_sec || 0,
                        returnHash: "#/reel/queue",
                        returnLabel: "Queue",
                      })
                    }
                    className="relative w-28 sm:w-32 aspect-video rounded-lg overflow-hidden bg-slate-950 shrink-0"
                  >
                    <img
                      src={q.thumbnail_url || `https://i.ytimg.com/vi/${q.video_id}/hqdefault.jpg`}
                      alt={q.title}
                      loading="lazy"
                      className="w-full h-full object-cover"
                    />
                    {q.duration_sec ? (
                      <span className="absolute bottom-1 right-1 px-1 py-0.5 rounded bg-black/85 text-[9.5px] font-semibold text-slate-100 tabular-nums">
                        {formatDuration(q.duration_sec)}
                      </span>
                    ) : null}
                    {pct > 0 && (
                      <div className="absolute bottom-0 inset-x-0 h-1 bg-slate-950/90">
                        <div className="h-full bg-rose-500" style={{ width: `${pct}%` }} />
                      </div>
                    )}
                  </button>

                  <div className="min-w-0 flex-1 space-y-1">
                    <button
                      type="button"
                      onClick={() =>
                        onPlayVideoId(q.video_id, {
                          title: q.title,
                          channelId: q.channel_id || "",
                          channelTitle: q.channel_title,
                          thumbnailUrl: q.thumbnail_url || undefined,
                          startSeconds: q.position_sec || 0,
                          returnHash: "#/reel/queue",
                          returnLabel: "Queue",
                        })
                      }
                      className="block w-full text-left text-xs sm:text-[13px] font-semibold text-slate-100 line-clamp-2 leading-snug hover:text-rose-300 transition"
                    >
                      {q.title}
                    </button>
                    <div className="text-[11px] text-slate-400 truncate">
                      {q.channel_title}
                      {rel ? ` · added ${rel}` : ""}
                    </div>
                  </div>

                  <div className="flex flex-col sm:flex-row items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() =>
                        onPlayVideoId(q.video_id, {
                          title: q.title,
                          channelId: q.channel_id || "",
                          channelTitle: q.channel_title,
                          thumbnailUrl: q.thumbnail_url || undefined,
                          startSeconds: q.position_sec || 0,
                          playbackMode: "audio",
                          returnHash: "#/reel/queue",
                          returnLabel: "Queue",
                        })
                      }
                      title="Listen in Screen-Off Audio Mode"
                      aria-label="Listen in Screen-Off Audio Mode"
                      className="w-9 h-9 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-300 flex items-center justify-center touch-manipulation"
                    >
                      <Headphones className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onPlayVideoId(q.video_id, {
                          title: q.title,
                          channelId: q.channel_id || "",
                          channelTitle: q.channel_title,
                          thumbnailUrl: q.thumbnail_url || undefined,
                          startSeconds: q.position_sec || 0,
                          returnHash: "#/reel/queue",
                          returnLabel: "Queue",
                        })
                      }
                      title="Play Video"
                      aria-label="Play Video"
                      className="hidden sm:flex w-9 h-9 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-rose-300 items-center justify-center"
                    >
                      <Play className="w-3.5 h-3.5 fill-current" />
                    </button>
                    <div className="flex items-center gap-0.5">
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() => void handleMove(idx, -1)}
                        title="Move up"
                        aria-label="Move up"
                        className="w-8 h-8 rounded-lg bg-slate-950/70 hover:bg-slate-800 text-slate-400 disabled:opacity-25 flex items-center justify-center"
                      >
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === queue.length - 1}
                        onClick={() => void handleMove(idx, 1)}
                        title="Move down"
                        aria-label="Move down"
                        className="w-8 h-8 rounded-lg bg-slate-950/70 hover:bg-slate-800 text-slate-400 disabled:opacity-25 flex items-center justify-center"
                      >
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleRemove(q.video_id)}
                        title="Remove from queue"
                        aria-label="Remove from queue"
                        className="w-8 h-8 rounded-lg bg-slate-950/70 hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 flex items-center justify-center"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
};
