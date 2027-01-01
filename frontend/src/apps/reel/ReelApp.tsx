import React, { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, ClipboardPaste, ExternalLink, Layers, ListVideo, Settings2, Tv, Users } from "lucide-react";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import type { AppShellProps } from "../../core/types";
import { watchroomApi } from "../watchroom/api";
import { useWatchRoomTvDevices } from "../watchroom/tvStore";
import { reelApi } from "./api";
import { ChannelDrawer } from "./components/ChannelDrawer";
import { ReelPopoutPlayer } from "./components/ReelGlobalPlayer";
import type { ReelSendResult } from "./components/SendToAppMenu";
import { SetupDrawer } from "./components/SetupDrawer";
import { ChannelsPage } from "./pages/ChannelsPage";
import { InboxPage } from "./pages/InboxPage";
import { LibraryPage } from "./pages/LibraryPage";
import { QueuePage } from "./pages/QueuePage";
import { SearchPage } from "./pages/SearchPage";
import { WatchPage } from "./pages/WatchPage";
import { reelPlayerStore, useReelPlayerState, type ReelContextVideo } from "./playerStore";
import type {
  ReelFolderItem,
  ReelSavedQueryItem,
  ReelStatusResponse,
  ReelVideoItem,
} from "./types";

function parseWatchHash(rawHash: string): {
  videoId: string | null;
  isPopout: boolean;
  startSec: number;
  audioMode: boolean;
} {
  const [pathPart, queryPart = ""] = (rawHash || "").split("?");
  const clean = pathPart.replace(/\/+$/, "");
  const m = clean.match(/^#\/reel\/watch\/([^/?#]+)$/i);
  const sp = new URLSearchParams(queryPart);
  const tRaw = Number(sp.get("t") || "0");
  return {
    videoId: m && m[1] ? decodeURIComponent(m[1]) : null,
    isPopout: sp.get("popout") === "1",
    startSec: Number.isFinite(tRaw) && tRaw > 0 ? tRaw : 0,
    audioMode: sp.get("audio") === "1",
  };
}

export const ReelApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const { activeTv } = useWatchRoomTvDevices(true);
  const ps = useReelPlayerState();

  const [status, setStatus] = useState<ReelStatusResponse | null>(null);
  const [folders, setFolders] = useState<ReelFolderItem[]>([]);
  const [savedQueries, setSavedQueries] = useState<ReelSavedQueryItem[]>([]);
  const [setupOpen, setSetupOpen] = useState(false);
  const [feedRevision, setFeedRevision] = useState(0);
  const [toast, setToast] = useState<{ text: string; actionLabel?: string; actionHash?: string } | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const [drawerChannel, setDrawerChannel] = useState<{ id: string; title: string } | null>(null);

  const parsedHash = parseWatchHash(hash);

  const loadBootstrap = useCallback(async () => {
    try {
      const [st, fld, q, sq] = await Promise.all([
        reelApi.getStatus(),
        reelApi.getFolders(),
        reelApi.getQueue(),
        reelApi.getSavedQueries(),
      ]);
      setStatus(st);
      setFolders(fld);
      reelPlayerStore.setQueue(q);
      setSavedQueries(sq);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    if (parsedHash.isPopout) return;
    void loadBootstrap();
  }, [loadBootstrap, parsedHash.isPopout]);

  // Listen for OAuth popup completion + Telegram/external queue updates
  useEffect(() => {
    const onMsg = (ev: MessageEvent) => {
      if ((ev.data as { type?: string } | null)?.type === "reel-oauth-connected") {
        void loadBootstrap();
        setFeedRevision((r) => r + 1);
      }
    };
    const onQueueChanged = () => {
      reelApi
        .getQueue()
        .then((q) => reelPlayerStore.setQueue(q, false))
        .catch(() => {});
    };
    window.addEventListener("message", onMsg);
    window.addEventListener("reel:queue-changed", onQueueChanged);
    return () => {
      window.removeEventListener("message", onMsg);
      window.removeEventListener("reel:queue-changed", onQueueChanged);
    };
  }, [loadBootstrap]);

  // Sync deep-link video ID & ?audio=1 mode from hash into global store
  useEffect(() => {
    if (parsedHash.isPopout) return;
    if (parsedHash.videoId && (parsedHash.videoId !== ps.videoId || (parsedHash.audioMode && ps.playbackMode !== "audio"))) {
      reelPlayerStore.openVideo(parsedHash.videoId, {
        startSeconds: parsedHash.startSec > 0 ? parsedHash.startSec : undefined,
        playbackMode: parsedHash.audioMode ? "audio" : undefined,
        inlineOverride: true,
      });
    }
  }, [parsedHash.isPopout, parsedHash.videoId, parsedHash.startSec, parsedHash.audioMode, ps.videoId, ps.playbackMode]);

  // Load SponsorBlock segments whenever active video changes
  useEffect(() => {
    if (parsedHash.isPopout) return;
    if (!ps.videoId || !(status?.sponsorblock_enabled ?? true)) {
      reelPlayerStore.setSponsorBlock(Boolean(status?.sponsorblock_enabled ?? true), []);
      return;
    }
    reelApi
      .getSponsorBlock(ps.videoId)
      .then((res) => reelPlayerStore.setSponsorBlock(Boolean(status?.sponsorblock_enabled ?? true), res.segments))
      .catch(() => reelPlayerStore.setSponsorBlock(Boolean(status?.sponsorblock_enabled ?? true), []));
  }, [ps.videoId, status?.sponsorblock_enabled, parsedHash.isPopout]);

  const showToast = useCallback((text: string, actionLabel?: string, actionHash?: string) => {
    setToast({ text, actionLabel, actionHash });
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), actionHash ? 5500 : 3200);
  }, []);

  const handleVideoSent = useCallback(
    (res: ReelSendResult) => showToast(res.message, `Open in ${res.appLabel}`, res.targetHash),
    [showToast]
  );
  const handleVideoSendError = useCallback((err: string) => showToast(err), [showToast]);

  const handlePlayVideoId = useCallback(
    (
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
        contextList?: ReelContextVideo[];
      }
    ) => {
      const mode = meta?.playbackMode ?? reelPlayerStore.getState().playbackMode;
      reelPlayerStore.openVideo(videoId, {
        ...meta,
        playbackMode: mode,
        inlineOverride: true,
      });
      void reelApi.updateVideoState(videoId, { touch_played: true }).catch(() => {});
      onNavigateHash(`#/reel/watch/${encodeURIComponent(videoId)}${mode === "audio" ? "?audio=1" : ""}`);
    },
    [activeTab, onNavigateHash]
  );

  const handleOpenDetails = useCallback(
    (
      videoId: string,
      meta?: {
        title?: string;
        channelId?: string;
        channelTitle?: string;
        startSeconds?: number;
        returnHash?: string;
        returnLabel?: string;
        contextList?: ReelContextVideo[];
      }
    ) => {
      reelPlayerStore.openVideo(videoId, { ...meta, inlineOverride: true });
      onNavigateHash(`#/reel/watch/${encodeURIComponent(videoId)}`);
    },
    [onNavigateHash]
  );

  const handlePlayVideo = useCallback(
    (
      video: ReelVideoItem,
      opts?: {
        returnHash?: string;
        returnLabel?: string;
        contextList?: ReelContextVideo[];
        playbackMode?: "video" | "audio";
      }
    ) => {
      handlePlayVideoId(video.video_id, {
        title: video.title,
        channelId: video.channel_id,
        channelTitle: video.channel_title,
        thumbnailUrl: video.thumbnail_url,
        startSeconds: video.watched ? 0 : video.position_sec,
        playbackMode: opts?.playbackMode,
        returnHash: opts?.returnHash,
        returnLabel: opts?.returnLabel,
        contextList: opts?.contextList,
      });
    },
    [handlePlayVideoId]
  );

  const handleQueueVideo = useCallback(
    async (video: {
      video_id: string;
      title: string;
      channel_id?: string | null;
      channel_title: string;
      thumbnail_url: string;
      duration_sec?: number | null;
    }) => {
      try {
        await reelApi.addToQueue(video);
        const next = await reelApi.getQueue();
        reelPlayerStore.setQueue(next);
        showToast(`Queued "${video.title.slice(0, 36)}"`);
      } catch {
        // ignore
      }
    },
    [showToast]
  );

  const handleSendToTvId = useCallback(
    async (videoId: string) => {
      if (!activeTv) return;
      try {
        await watchroomApi.playTrailerOnTv(activeTv.id, videoId);
        showToast(`Sent to ${activeTv.name}`);
      } catch (e) {
        showToast(e instanceof Error ? e.message : "TV cast failed");
      }
    },
    [activeTv, showToast]
  );

  const handleSendToTv = useCallback(
    (video: ReelVideoItem) => {
      void handleSendToTvId(video.video_id);
    },
    [handleSendToTvId]
  );

  const handleResolveUrl = useCallback(
    async (url: string, opts?: { mode?: "video" | "audio"; queueOnly?: boolean }) => {
      const res = await reelApi.resolveUrl(url);
      if (res.kind === "video") {
        if (opts?.queueOnly) {
          await reelApi.addToQueue({
            video_id: res.id,
            title: res.title,
            channel_id: res.channel_id || "",
            channel_title: res.channel_title || "YouTube",
            thumbnail_url: res.thumbnail_url || undefined,
            duration_sec: res.duration_sec || undefined,
          });
          const nextQ = await reelApi.getQueue();
          reelPlayerStore.setQueue(nextQ);
          showToast(`Queued "${(res.title || res.id).slice(0, 36)}"`, "Watch", `#/reel/watch/${encodeURIComponent(res.id)}`);
          return;
        }
        handlePlayVideoId(res.id, {
          title: res.title,
          channelId: res.channel_id || "",
          channelTitle: res.channel_title || "YouTube",
          thumbnailUrl: res.thumbnail_url || undefined,
          playbackMode: opts?.mode,
          returnHash: activeTab === "reel_queue" ? "#/reel/queue" : "#/reel/inbox",
          returnLabel: activeTab === "reel_queue" ? "Queue" : "Inbox",
        });
      } else if (res.kind === "channel") {
        await reelApi.addChannel(res.id);
        setFeedRevision((r) => r + 1);
        void loadBootstrap();
        showToast(`Added channel "${res.title}"`);
      } else {
        onNavigateHash("#/reel/library");
      }
    },
    [activeTab, handlePlayVideoId, loadBootstrap, onNavigateHash, showToast]
  );

  const handleSaveQuery = useCallback(
    async (q: string) => {
      const clean = q.trim();
      if (!clean) return;
      try {
        const created = await reelApi.createSavedQuery(clean);
        setSavedQueries((prev) => (prev.some((x) => x.id === created.id) ? prev : [...prev, created]));
        showToast(`Pinned "${created.label}"`);
      } catch {
        // ignore
      }
    },
    [showToast]
  );

  const handleDeleteSavedQuery = useCallback(async (id: number) => {
    try {
      await reelApi.deleteSavedQuery(id);
      setSavedQueries((prev) => prev.filter((x) => x.id !== id));
    } catch {
      // ignore
    }
  }, []);

  // Chromeless Popout Window mode (?popout=1)
  if (parsedHash.isPopout && parsedHash.videoId) {
    return <ReelPopoutPlayer videoId={parsedHash.videoId} startSeconds={parsedHash.startSec} />;
  }

  const quotaPct = status
    ? Math.round((status.quota_used_today / Math.max(1, status.quota_daily_limit)) * 100)
    : 0;

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto flex flex-col gap-3.5">
      {toast && (
        <div className="flex items-center">
          <span className="inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[11px] font-medium">
            <span>{toast.text}</span>
            {toast.actionHash && toast.actionLabel && (
              <button
                type="button"
                onClick={() => {
                  const dest = toast.actionHash!;
                  setToast(null);
                  onNavigateHash(dest);
                }}
                className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-emerald-400/20 hover:bg-emerald-400/30 border border-emerald-400/40 text-emerald-100 text-[10.5px] font-bold transition"
              >
                {toast.actionLabel}
                <ExternalLink className="w-2.5 h-2.5" />
              </button>
            )}
          </span>
        </div>
      )}

      {/* Slim Utility Strip (bottom on mobile, top-right on desktop) */}
      <div className="order-last md:order-none flex flex-wrap items-center justify-start md:justify-end gap-2 pt-2 pb-16 md:pt-0 md:pb-0 text-xs">

        {activeTv && (
          <button
            type="button"
            onClick={() => onNavigateHash("#/watchroom/tv")}
            title="Active living room TV target"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-[11px] text-cyan-300 transition"
          >
            <Tv className="w-3 h-3 shrink-0" />
            <span className="truncate max-w-[140px]">{activeTv.name}</span>
          </button>
        )}

        {status?.oauth_connected && (
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-[11px] text-emerald-300">
            <CheckCircle2 className="w-3 h-3" />
            {status.oauth_account_handle || status.oauth_account_title || "Google Linked"}
          </span>
        )}

        {status && (
          <span
            className={`px-2 py-1 rounded-lg border text-[10.5px] font-mono tabular-nums ${
              quotaPct > 85
                ? "bg-rose-500/15 border-rose-500/40 text-rose-200"
                : "bg-slate-900/80 border-slate-800 text-slate-400"
            }`}
            title="YouTube Data API v3 daily quota used"
          >
            Quota {status.quota_used_today}/{status.quota_daily_limit}
          </span>
        )}

        <button
          type="button"
          onClick={() => setSetupOpen(true)}
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700/80 text-[11px] font-semibold text-slate-200 transition"
        >
          <Settings2 className="w-3 h-3 text-rose-400" />
          Setup & Tools
        </button>
      </div>

      {/* Mobile Thumb-Friendly Reel Sub-Nav (Queue-First) */}
      <div className="md:hidden grid grid-cols-4 gap-1.5">
        <button
          type="button"
          onClick={() => onNavigateHash("#/reel/queue")}
          className={`flex items-center justify-center gap-1 py-2 px-1.5 rounded-xl border text-[11px] font-bold touch-manipulation transition ${
            activeTab === "reel_queue"
              ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
              : "bg-slate-900/80 border-slate-800 text-slate-300"
          }`}
        >
          <ListVideo className="w-3.5 h-3.5 shrink-0" />
          <span>Queue{ps.queue.length > 0 ? ` (${ps.queue.length})` : ""}</span>
        </button>
        <button
          type="button"
          onClick={() => onNavigateHash("#/reel/inbox")}
          className={`flex items-center justify-center gap-1 py-2 px-1.5 rounded-xl border text-[11px] font-bold touch-manipulation transition ${
            activeTab === "reel_inbox"
              ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
              : "bg-slate-900/80 border-slate-800 text-slate-300"
          }`}
        >
          <Layers className="w-3.5 h-3.5 shrink-0" />
          <span>Inbox</span>
        </button>
        <button
          type="button"
          onClick={() => onNavigateHash("#/reel/channels")}
          className={`flex items-center justify-center gap-1 py-2 px-1.5 rounded-xl border text-[11px] font-bold touch-manipulation transition ${
            activeTab === "reel_channels"
              ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
              : "bg-slate-900/80 border-slate-800 text-slate-300"
          }`}
        >
          <Users className="w-3.5 h-3.5 shrink-0" />
          <span>Channels</span>
        </button>
        <button
          type="button"
          onClick={async () => {
            try {
              const clip = navigator.clipboard?.readText ? (await navigator.clipboard.readText()).trim() : "";
              if (clip && /https?:\/\/(?:www\.|m\.)?(?:youtube\.com|youtu\.be)\//i.test(clip)) {
                await handleResolveUrl(clip, { queueOnly: true });
                return;
              }
            } catch {
              // ignore clipboard denied
            }
            onNavigateHash("#/reel/queue");
          }}
          className="flex items-center justify-center gap-1 py-2 px-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 text-[11px] font-bold touch-manipulation"
        >
          <ClipboardPaste className="w-3.5 h-3.5 shrink-0" />
          <span>+ Paste</span>
        </button>
      </div>

      {/* Active Page */}
      <div className="flex-1 min-w-0">
        {activeTab === "reel_queue" && (
          <QueuePage
            queue={ps.queue}
            onPlayVideoId={handlePlayVideoId}
            onQueueChanged={(next) => reelPlayerStore.setQueue(next)}
            onResolveUrl={handleResolveUrl}
            onNavigateHash={onNavigateHash}
            onNotify={(msg) => showToast(msg)}
          />
        )}
        {activeTab === "reel_inbox" && (
          <InboxPage
            status={status}
            folders={folders}
            savedQueries={savedQueries}
            hasActiveTv={Boolean(activeTv)}
            feedRevision={feedRevision}
            onPlayVideo={(v, list, playbackMode) =>
              handlePlayVideo(v, {
                returnHash: "#/reel/inbox",
                returnLabel: "Inbox",
                contextList: list,
                playbackMode,
              })
            }
            onOpenDetails={(v, list) =>
              handleOpenDetails(v.video_id, {
                title: v.title,
                channelId: v.channel_id,
                channelTitle: v.channel_title,
                startSeconds: v.watched ? 0 : v.position_sec,
                returnHash: "#/reel/inbox",
                returnLabel: "Inbox",
                contextList: list,
              })
            }
            onQueueVideo={(v) => void handleQueueVideo(v)}
            onSendToTv={handleSendToTv}
            onOpenSetup={() => setSetupOpen(true)}
            onResolveUrl={handleResolveUrl}
            onOpenChannel={(id, title) => setDrawerChannel({ id, title })}
            onSaveQuery={handleSaveQuery}
            onDeleteSavedQuery={handleDeleteSavedQuery}
            onSentToApp={handleVideoSent}
            onSendToAppError={handleVideoSendError}
          />
        )}
        {activeTab === "reel_watch" && (
          <WatchPage
            videoId={parsedHash.videoId || ps.videoId}
            status={status}
            queue={ps.queue}
            sponsorSegments={ps.sponsorSegments}
            hasActiveTv={Boolean(activeTv)}
            onPlayVideoId={handlePlayVideoId}
            onQueueChanged={(next) => reelPlayerStore.setQueue(next)}
            onSendToTv={(vid) => void handleSendToTvId(vid)}
            onOpenChannel={(id, title) => setDrawerChannel({ id, title })}
            onNavigateHash={onNavigateHash}
            onSentToApp={handleVideoSent}
            onSendToAppError={handleVideoSendError}
          />
        )}
        {activeTab === "reel_search" && (
          <SearchPage
            status={status}
            savedQueries={savedQueries}
            hasActiveTv={Boolean(activeTv)}
            onPlayVideo={(vid, meta) =>
              handlePlayVideoId(vid, {
                ...meta,
                returnHash: "#/reel/search",
                returnLabel: "Search",
              })
            }
            onOpenDetails={(vid, meta) =>
              handleOpenDetails(vid, {
                ...meta,
                returnHash: "#/reel/search",
                returnLabel: "Search",
              })
            }
            onQueueVideo={(item) => void handleQueueVideo(item)}
            onSendToTv={handleSendToTv}
            onOpenSetup={() => setSetupOpen(true)}
            onOpenChannel={(id, title) => setDrawerChannel({ id, title })}
            onSaveQuery={handleSaveQuery}
            onDeleteSavedQuery={handleDeleteSavedQuery}
          />
        )}
        {activeTab === "reel_library" && (
          <LibraryPage
            status={status}
            hasActiveTv={Boolean(activeTv)}
            onPlayVideo={(v) =>
              handlePlayVideo(v, { returnHash: "#/reel/library", returnLabel: "Library" })
            }
            onPlayVideoId={(vid, meta) =>
              handlePlayVideoId(vid, { ...meta, returnHash: "#/reel/library", returnLabel: "Library" })
            }
            onOpenDetails={(vid, meta) =>
              handleOpenDetails(vid, { ...meta, returnHash: "#/reel/library", returnLabel: "Library" })
            }
            onQueueVideo={(v) => void handleQueueVideo(v)}
            onSendToTv={handleSendToTv}
            onOpenSetup={() => setSetupOpen(true)}
            onSentToApp={handleVideoSent}
            onSendToAppError={handleVideoSendError}
          />
        )}
        {activeTab === "reel_channels" && (
          <ChannelsPage
            status={status}
            folders={folders}
            onFoldersChanged={setFolders}
            onOpenChannel={(id, title) => setDrawerChannel({ id, title })}
            onSubscriptionsChanged={() => {
              void loadBootstrap();
              setFeedRevision((r) => r + 1);
            }}
          />
        )}
        {activeTab === "reel_agent" && (
          <StandardAgentWorkspace
            appId="reel"
            context={{ current_video_id: ps.videoId, queue_count: ps.queue.length }}
            contextLabel={ps.videoId ? `Watching ${ps.videoId}` : undefined}
            onNavigateHash={onNavigateHash}
            onDataMutated={() => {
              void loadBootstrap();
              setFeedRevision((r) => r + 1);
            }}
          />
        )}
      </div>

      {/* Shared Channel Drawer */}
      <ChannelDrawer
        channelId={drawerChannel?.id || null}
        channelTitle={drawerChannel?.title || ""}
        folders={folders}
        status={status}
        onClose={() => setDrawerChannel(null)}
        onSelectChannel={(id, title) => setDrawerChannel({ id, title })}
        onPlayVideo={(vid, meta) =>
          handlePlayVideoId(vid, { ...meta, returnHash: hash || "#/reel/inbox", returnLabel: "Back" })
        }
        onOpenDetails={(vid, meta) =>
          handleOpenDetails(vid, { ...meta, returnHash: hash || "#/reel/inbox", returnLabel: "Back" })
        }
        onQueueVideo={(v) => void handleQueueVideo(v)}
        onSentToApp={handleVideoSent}
        onSendToAppError={handleVideoSendError}
        onSubscriptionsChanged={() => {
          void loadBootstrap();
          setFeedRevision((r) => r + 1);
        }}
      />

      {/* Setup & Tools Drawer */}
      <SetupDrawer
        open={setupOpen}
        status={status}
        onClose={() => setSetupOpen(false)}
        onStatusChanged={(next) => {
          setStatus(next);
          setFeedRevision((r) => r + 1);
        }}
        onSubscriptionsChanged={() => {
          void loadBootstrap();
          setFeedRevision((r) => r + 1);
        }}
      />
    </main>
  );
};
