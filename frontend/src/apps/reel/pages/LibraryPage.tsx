import React, { useEffect, useState } from "react";
import { ArrowLeft, Heart, History, ListVideo, Play, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { reelApi } from "../api";
import { VideoCard } from "../components/VideoCard";
import { SendToAppMenu, type ReelSendResult } from "../components/SendToAppMenu";
import {
  formatDuration,
  type ReelAiBriefResponse,
  type ReelPlaylistItem,
  type ReelPlaylistVideoItem,
  type ReelStatusResponse,
  type ReelVideoItem,
} from "../types";

interface Props {
  status: ReelStatusResponse | null;
  hasActiveTv: boolean;
  onPlayVideo: (video: ReelVideoItem) => void;
  onPlayVideoId: (videoId: string, meta?: { title?: string; channelTitle?: string }) => void;
  onOpenDetails: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string }) => void;
  onQueueVideo: (video: ReelVideoItem) => void;
  onSendToTv: (video: ReelVideoItem) => void;
  onOpenSetup: () => void;
  onSentToApp?: (result: ReelSendResult) => void;
  onSendToAppError?: (err: string) => void;
}

type LibTab = "playlists" | "liked" | "history" | "briefs";

export const LibraryPage: React.FC<Props> = ({
  status,
  hasActiveTv,
  onPlayVideo,
  onPlayVideoId,
  onOpenDetails,
  onQueueVideo,
  onSendToTv,
  onOpenSetup,
  onSentToApp,
  onSendToAppError,
}) => {
  const [subTab, setSubTab] = useState<LibTab>("playlists");
  const [playlists, setPlaylists] = useState<ReelPlaylistItem[]>([]);
  const [activePlaylist, setActivePlaylist] = useState<ReelPlaylistItem | null>(null);
  const [playlistVideos, setPlaylistVideos] = useState<ReelPlaylistVideoItem[]>([]);
  const [liked, setLiked] = useState<ReelVideoItem[]>([]);
  const [history, setHistory] = useState<ReelVideoItem[]>([]);
  const [briefs, setBriefs] = useState<ReelAiBriefResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    if (subTab === "history") {
      setLoading(true);
      reelApi
        .getWatchHistory()
        .then((r) => setHistory(r.items))
        .catch((e) => setError(e instanceof Error ? e.message : "Failed to load history."))
        .finally(() => setLoading(false));
    } else if (subTab === "briefs") {
      setLoading(true);
      reelApi
        .getSavedBriefs()
        .then(setBriefs)
        .catch((e) => setError(e instanceof Error ? e.message : "Failed to load briefs."))
        .finally(() => setLoading(false));
    } else if (subTab === "playlists" && status?.oauth_connected) {
      setLoading(true);
      reelApi
        .getPlaylists(false)
        .then(setPlaylists)
        .catch((e) => setError(e instanceof Error ? e.message : "Failed to load playlists."))
        .finally(() => setLoading(false));
    } else if (subTab === "liked" && status?.oauth_connected) {
      setLoading(true);
      reelApi
        .getLikedVideos()
        .then((r) => setLiked(r.items))
        .catch((e) => setError(e instanceof Error ? e.message : "Failed to load liked videos."))
        .finally(() => setLoading(false));
    }
  }, [subTab, status?.oauth_connected]);

  const openPlaylist = async (pl: ReelPlaylistItem) => {
    setActivePlaylist(pl);
    setLoading(true);
    setError(null);
    try {
      const res = await reelApi.getPlaylistItems(pl.playlist_id);
      setPlaylistVideos(res.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load playlist.");
    } finally {
      setLoading(false);
    }
  };

  const handleRemovePlItem = async (item: ReelPlaylistVideoItem) => {
    if (!activePlaylist) return;
    try {
      await reelApi.removePlaylistItem(activePlaylist.playlist_id, item.playlist_item_id);
      setPlaylistVideos((prev) => prev.filter((x) => x.playlist_item_id !== item.playlist_item_id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to remove item.");
    }
  };

  return (
    <div className="space-y-3.5">
      <FolderTabShell
        accent="rose"
        activeTab={subTab}
        onTabChange={(id) => {
          setActivePlaylist(null);
          setSubTab(id as LibTab);
        }}
        ariaLabel="Library sections"
        tabs={[
          { id: "playlists", label: "Playlists", icon: <ListVideo className="w-3.5 h-3.5" /> },
          { id: "liked", label: "Liked Videos", icon: <Heart className="w-3.5 h-3.5" /> },
          { id: "history", label: "History", icon: <History className="w-3.5 h-3.5" /> },
          { id: "briefs", label: "AI Briefs", icon: <Sparkles className="w-3.5 h-3.5" /> },
        ]}
        rightSlot={
          subTab === "playlists" && status?.oauth_connected && !activePlaylist ? (
            <button
              type="button"
              onClick={async () => {
                setLoading(true);
                try {
                  setPlaylists(await reelApi.getPlaylists(true));
                } finally {
                  setLoading(false);
                }
              }}
              className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-[11px] text-slate-200 inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
              Sync
            </button>
          ) : null
        }
      />

      {error && (
        <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {(subTab === "playlists" || subTab === "liked") && !status?.oauth_connected ? (
        <div className="rounded-xl bg-slate-900/60 border border-slate-800 p-8 text-center space-y-2.5">
          <div className="text-sm font-semibold text-slate-200">Connect Google OAuth to sync your {subTab}</div>
          <p className="text-xs text-slate-400">Your local Watch History and Saved AI Briefs work anytime without OAuth.</p>
          <button
            type="button"
            onClick={onOpenSetup}
            className="px-3.5 py-1.5 rounded-lg bg-rose-500 text-slate-950 text-xs font-bold"
          >
            Open Reel Setup
          </button>
        </div>
      ) : subTab === "playlists" ? (
        activePlaylist ? (
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActivePlaylist(null)}
                className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs text-slate-200 inline-flex items-center gap-1"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                Back
              </button>
              <span className="text-sm font-bold text-slate-100">{activePlaylist.title}</span>
              <span className="text-xs text-slate-500">({playlistVideos.length} videos)</span>
            </div>
            <div className="space-y-2">
              {playlistVideos.map((v) => (
                <div
                  key={v.playlist_item_id}
                  className="flex items-center gap-3 p-2 rounded-xl bg-slate-900/80 border border-slate-800"
                >
                  <button
                    type="button"
                    onClick={() => onPlayVideoId(v.video_id, { title: v.title, channelTitle: v.channel_title })}
                    className="w-32 aspect-video rounded-lg overflow-hidden bg-slate-950 shrink-0 relative"
                  >
                    <img src={v.thumbnail_url} alt="" className="w-full h-full object-cover" />
                    {v.duration_sec && (
                      <span className="absolute bottom-1 right-1 px-1 rounded bg-black/85 text-[9.5px] font-semibold text-white tabular-nums">
                        {formatDuration(v.duration_sec)}
                      </span>
                    )}
                  </button>
                  <div className="min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => onPlayVideoId(v.video_id, { title: v.title, channelTitle: v.channel_title })}
                      className="text-left text-xs font-semibold text-slate-100 hover:text-rose-300 line-clamp-2"
                    >
                      {v.title}
                    </button>
                    <div className="text-[11px] text-slate-400 mt-0.5">{v.channel_title}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleRemovePlItem(v)}
                    title="Remove from YouTube playlist"
                    className="p-1.5 rounded-lg hover:bg-rose-500/15 text-slate-500 hover:text-rose-300"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
            {playlists.map((pl) => (
              <button
                key={pl.playlist_id}
                type="button"
                onClick={() => void openPlaylist(pl)}
                className="text-left rounded-xl bg-slate-900/80 border border-slate-800 hover:border-rose-500/45 overflow-hidden transition"
              >
                <div className="relative aspect-video bg-slate-950">
                  {pl.thumbnail_url && <img src={pl.thumbnail_url} alt="" className="w-full h-full object-cover" />}
                  <span className="absolute bottom-1.5 right-1.5 px-2 py-0.5 rounded bg-black/85 text-[10px] font-bold text-slate-100">
                    {pl.item_count} videos
                  </span>
                </div>
                <div className="p-2.5">
                  <div className="text-xs font-bold text-slate-100 truncate">{pl.title}</div>
                  <div className="text-[10.5px] text-slate-400 capitalize mt-0.5">{pl.privacy_status}</div>
                </div>
              </button>
            ))}
          </div>
        )
      ) : subTab === "liked" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {liked.map((v) => (
            <VideoCard
              key={v.video_id}
              video={v}
              hasActiveTv={hasActiveTv}
              onPlay={onPlayVideo}
              onOpenDetails={(vid) =>
                onOpenDetails(vid.video_id, {
                  title: vid.title,
                  channelId: vid.channel_id,
                  channelTitle: vid.channel_title,
                })
              }
              onQueue={onQueueVideo}
              onSendToTv={onSendToTv}
              onSentToApp={onSentToApp}
              onSendToAppError={onSendToAppError}
            />
          ))}
        </div>
      ) : subTab === "history" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {history.map((v) => (
            <VideoCard
              key={v.video_id}
              video={v}
              hasActiveTv={hasActiveTv}
              onPlay={onPlayVideo}
              onOpenDetails={(vid) =>
                onOpenDetails(vid.video_id, {
                  title: vid.title,
                  channelId: vid.channel_id,
                  channelTitle: vid.channel_title,
                })
              }
              onQueue={onQueueVideo}
              onSendToTv={onSendToTv}
              onSentToApp={onSentToApp}
              onSendToAppError={onSendToAppError}
            />
          ))}
        </div>
      ) : (
        <div className="space-y-3">
          {briefs.length === 0 ? (
            <div className="text-xs text-slate-500 py-8 text-center">
              No AI Briefs saved yet. Open any video and click Summarize in the AI Brief tab.
            </div>
          ) : (
            briefs.map((b) => (
              <div key={b.video_id} className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-bold text-slate-100">{b.title}</div>
                    <div className="text-[10.5px] text-slate-400">
                      {b.channel_title} • {b.model_used}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <SendToAppMenu
                      variant="button"
                      align="right"
                      video={{
                        videoId: b.video_id,
                        title: b.title,
                        channelTitle: b.channel_title,
                        thumbnailUrl: b.thumbnail_url,
                        briefSummary: b.summary,
                        briefTakeaways: b.takeaways,
                      }}
                      onSent={onSentToApp}
                      onError={onSendToAppError}
                    />
                    <button
                      type="button"
                      onClick={() => onOpenDetails(b.video_id, { title: b.title, channelTitle: b.channel_title })}
                      className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-cyan-200 text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <Sparkles className="w-3 h-3" />
                      Details
                    </button>
                    <button
                      type="button"
                      onClick={() => onPlayVideoId(b.video_id, { title: b.title, channelTitle: b.channel_title })}
                      className="px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <Play className="w-3 h-3" />
                      Watch
                    </button>
                  </div>
                </div>
                <p className="text-xs text-slate-300 leading-relaxed">{b.summary}</p>
                {b.takeaways.length > 0 && (
                  <ul className="list-disc list-inside text-[11.5px] text-slate-400 space-y-0.5">
                    {b.takeaways.slice(0, 4).map((t, i) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
};
