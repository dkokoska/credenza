import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  BookmarkPlus,
  CheckCircle2,
  ExternalLink,
  Headphones,
  ListPlus,
  Loader2,
  Maximize2,
  MessageSquare,
  PictureInPicture2,
  Play,
  Scale,
  Search,
  SkipBack,
  SkipForward,
  Sparkles,
  Sun,
  ThumbsUp,
  Trash2,
  Tv,
  UserCheck,
  UserPlus,
  Video,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { reelApi } from "../api";
import { SendToAppMenu, type ReelSendResult } from "../components/SendToAppMenu";
import {
  reelPlayerStore,
  supportsDocumentPiP,
  useReelPlayerState,
  VOLUME_SLIDER_MAX,
  volumePctToSlider,
  volumeSliderToPct,
} from "../playerStore";
import {
  formatDuration,
  formatRelativeDate,
  formatViews,
  parseTimeLabelToSec,
  SPONSORBLOCK_COLORS,
  type ReelAiBriefResponse,
  type ReelCommentsResponse,
  type ReelPlaylistItem,
  type ReelQueueItem,
  type ReelSponsorSegment,
  type ReelStatusResponse,
  type ReelTranscriptResponse,
  type ReelVideoDetailResponse,
} from "../types";

interface Props {
  videoId: string | null;
  status: ReelStatusResponse | null;
  queue: ReelQueueItem[];
  sponsorSegments: ReelSponsorSegment[];
  hasActiveTv: boolean;
  onPlayVideoId: (videoId: string, meta?: { title?: string; channelId?: string; channelTitle?: string; startSeconds?: number }) => void;
  onQueueChanged: (next: ReelQueueItem[]) => void;
  onSendToTv: (videoId: string) => void;
  onOpenChannel: (channelId: string, channelTitle: string) => void;
  onNavigateHash: (hash: string) => void;
  onSentToApp?: (result: ReelSendResult) => void;
  onSendToAppError?: (err: string) => void;
}

type RailTab = "queue" | "transcript" | "brief" | "comments";

export const WatchPage: React.FC<Props> = ({
  videoId,
  status,
  queue,
  sponsorSegments,
  hasActiveTv,
  onPlayVideoId,
  onQueueChanged,
  onSendToTv,
  onOpenChannel,
  onNavigateHash,
  onSentToApp,
  onSendToAppError,
}) => {
  const ps = useReelPlayerState();
  const slotRef = useRef<HTMLDivElement | null>(null);
  const [railTab, setRailTab] = useState<RailTab>("queue");
  const [detail, setDetail] = useState<ReelVideoDetailResponse | null>(null);
  const [transcript, setTranscript] = useState<ReelTranscriptResponse | null>(null);
  const [transcriptQuery, setTranscriptQuery] = useState("");
  const [brief, setBrief] = useState<ReelAiBriefResponse | null>(null);
  const [briefLoading, setBriefLoading] = useState(false);
  const [briefError, setBriefError] = useState<string | null>(null);
  const [comments, setComments] = useState<ReelCommentsResponse | null>(null);
  const [descExpanded, setDescExpanded] = useState(false);
  const [showPlaylistMenu, setShowPlaylistMenu] = useState(false);
  const [playlists, setPlaylists] = useState<ReelPlaylistItem[]>([]);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [savingZettel, setSavingZettel] = useState(false);

  const isPlayingInPopout = Boolean(
    videoId && ps.popoutAlive && ps.popoutVideoId === videoId && !ps.inlineOverride
  );

  useEffect(() => {
    reelPlayerStore.setTheaterSlot(isPlayingInPopout ? null : slotRef.current);
    return () => reelPlayerStore.setTheaterSlot(null);
  }, [videoId, isPlayingInPopout]);

  // Esc key returns cleanly to the originating list
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const tag = (document.activeElement?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      onNavigateHash(ps.returnHash || "#/reel/inbox");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onNavigateHash, ps.returnHash]);

  useEffect(() => {
    if (!videoId) {
      setDetail(null);
      setTranscript(null);
      setBrief(null);
      setComments(null);
      return;
    }
    setDescExpanded(false);
    setBriefError(null);
    setBrief(null);
    setTranscript(null);
    setComments(null);
    setActionMsg(null);

    reelApi
      .getVideoDetail(videoId)
      .then((d) => {
        setDetail(d);
        reelPlayerStore.updateActiveMeta({
          title: d.title,
          channelId: d.channel_id || "",
          channelTitle: d.channel_title || "",
        });
        if (d.has_brief) {
          reelApi
            .generateAiBrief(videoId, false)
            .then(setBrief)
            .catch(() => {});
        }
      })
      .catch(() => {});
  }, [videoId]);

  useEffect(() => {
    if (!videoId) return;
    if (railTab === "transcript" && !transcript) {
      reelApi.getTranscript(videoId).then(setTranscript).catch(() => {});
    } else if (railTab === "comments" && !comments) {
      reelApi.getComments(videoId).then(setComments).catch(() => {});
    }
  }, [videoId, railTab, transcript, comments]);

  const filteredSegments = useMemo(() => {
    const segs = transcript?.segments || [];
    const q = transcriptQuery.trim().toLowerCase();
    if (!q) return segs;
    return segs.filter((s) => s.text.toLowerCase().includes(q));
  }, [transcript, transcriptQuery]);

  const handleGenerateBrief = useCallback(
    async (force = false) => {
      if (!videoId) return;
      setBriefLoading(true);
      setBriefError(null);
      try {
        const res = await reelApi.generateAiBrief(videoId, force);
        setBrief(res);
      } catch (e) {
        setBriefError(e instanceof Error ? e.message : "Failed to generate AI Brief.");
      } finally {
        setBriefLoading(false);
      }
    },
    [videoId]
  );

  const handleRate = async () => {
    if (!videoId || !detail) return;
    const next = detail.rating === "like" ? "none" : "like";
    try {
      const res = await reelApi.rateVideo(videoId, next);
      setDetail({ ...detail, rating: res.rating });
      setActionMsg(res.synced_to_youtube ? (next === "like" ? "Liked on YouTube!" : "Like removed.") : "Saved locally.");
    } catch (e) {
      setActionMsg(e instanceof Error ? e.message : "Could not update rating.");
    }
  };

  const handleToggleSubscribe = async () => {
    if (!detail?.channel_id) return;
    try {
      if (detail.is_subscribed) {
        await reelApi.deleteChannel(detail.channel_id, Boolean(status?.oauth_connected));
        setDetail({ ...detail, is_subscribed: false, oauth_subscription_id: null });
        setActionMsg("Unsubscribed.");
      } else {
        const ch = await reelApi.addChannel(detail.channel_id, null, Boolean(status?.oauth_connected));
        setDetail({ ...detail, is_subscribed: true, oauth_subscription_id: ch.oauth_subscription_id });
        setActionMsg(status?.oauth_connected ? "Subscribed on YouTube!" : "Added channel to Reel.");
      }
    } catch (e) {
      setActionMsg(e instanceof Error ? e.message : "Subscription action failed.");
    }
  };

  const handleToggleWatched = async () => {
    if (!videoId || !detail) return;
    const next = !detail.watched;
    await reelApi.updateVideoState(videoId, { watched: next });
    setDetail({ ...detail, watched: next });
  };

  const handleSaveZettel = async () => {
    if (!videoId || savingZettel) return;
    setSavingZettel(true);
    try {
      const res = await reelApi.saveToZettelkasten(videoId, true);
      setActionMsg(res.used_brief ? "Saved AI Brief to Zettelkasten!" : "Saved video note to Zettelkasten!");
      onSentToApp?.({
        appLabel: "Zettelkasten",
        message: `Saved "${res.title}" to Metis Zettelkasten`,
        targetHash: res.target_hash || "#/metis?tab=zettel",
      });
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Could not save to Zettelkasten.";
      setActionMsg(msg);
      onSendToAppError?.(msg);
    } finally {
      setSavingZettel(false);
    }
  };

  const handleDebateWithMetis = () => {
    const t = detail?.title || ps.title || videoId || "";
    const ch = detail?.channel_title || ps.channelTitle || "YouTube";
    const summarySnippet = (brief?.summary || "").trim().slice(0, 140);
    const topic = summarySnippet
      ? `${t} (${ch}) — ${summarySnippet}`
      : `${t} (${ch})`;
    onNavigateHash(`#/metis?tab=debate&mode=open&topic=${encodeURIComponent(topic.slice(0, 260))}&foil=contrarian`);
  };

  const handleOpenPlaylistMenu = async () => {
    setShowPlaylistMenu((v) => !v);
    if (playlists.length === 0 && status?.oauth_connected) {
      try {
        setPlaylists(await reelApi.getPlaylists());
      } catch {
        // ignore
      }
    }
  };

  const handleAddToPlaylist = async (playlistId: string, title: string) => {
    if (!videoId) return;
    setShowPlaylistMenu(false);
    try {
      await reelApi.addToPlaylist(playlistId, videoId);
      setActionMsg(`Added to "${title}".`);
    } catch (e) {
      setActionMsg(e instanceof Error ? e.message : "Could not add to playlist.");
    }
  };

  const handleMoveQueue = async (index: number, delta: number) => {
    const nextIdx = index + delta;
    if (nextIdx < 0 || nextIdx >= queue.length) return;
    const copy = [...queue];
    const [moved] = copy.splice(index, 1);
    copy.splice(nextIdx, 0, moved);
    const updated = await reelApi.reorderQueue(copy.map((q) => q.video_id));
    onQueueChanged(updated);
  };

  const handleRemoveQueue = async (vid: string) => {
    await reelApi.removeFromQueue(vid);
    onQueueChanged(queue.filter((q) => q.video_id !== vid));
  };

  const { prev, next } = reelPlayerStore.getAdjacentVideos();

  if (!videoId) {
    return (
      <div className="rounded-xl bg-slate-900/60 border border-slate-800 p-10 text-center space-y-3">
        <div className="text-sm font-semibold text-slate-200">Nothing playing in Reel Theater yet</div>
        <p className="text-xs text-slate-400">Pick any video from Inbox, Search, or Library — or paste a YouTube URL above.</p>
        <div className="flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => onNavigateHash(ps.returnHash || "#/reel/inbox")}
            className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to {ps.returnLabel || "Inbox"}
          </button>
          {queue.length > 0 && (
            <button
              type="button"
              onClick={() =>
                onPlayVideoId(queue[0].video_id, {
                  title: queue[0].title,
                  channelTitle: queue[0].channel_title,
                  startSeconds: queue[0].position_sec,
                })
              }
              className="px-4 py-2 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 text-xs font-bold inline-flex items-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              Play First in Queue ({queue.length})
            </button>
          )}
        </div>
      </div>
    );
  }

  const totalDur = detail?.duration_sec || 0;

  return (
    <div className="flex flex-col gap-2.5">
      {/* Smart Theater Navigation Bar (bottom on mobile, top on desktop) */}
      <div className="order-last md:order-none flex flex-wrap items-center gap-2 pt-2 pb-2 md:pt-0 md:pb-0 text-xs">
        <button
          type="button"
          onClick={() => onNavigateHash(ps.returnHash || "#/reel/inbox")}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-200 font-semibold transition"
          title="Return to list (Esc)"
        >
          <ArrowLeft className="w-3.5 h-3.5 text-rose-400" />
          Back to {ps.returnLabel || "Inbox"}
          <span className="text-[10px] text-slate-500 font-normal hidden sm:inline">(Esc)</span>
        </button>

        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={!prev}
            onClick={() =>
              prev &&
              onPlayVideoId(prev.video_id, {
                title: prev.title,
                channelId: prev.channel_id,
                channelTitle: prev.channel_title,
                startSeconds: prev.position_sec || 0,
              })
            }
            title={prev ? `Previous: ${prev.title}` : "No previous video"}
            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 disabled:opacity-35 transition"
          >
            <SkipBack className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Prev</span>
          </button>
          <button
            type="button"
            disabled={!next}
            onClick={() =>
              next &&
              onPlayVideoId(next.video_id, {
                title: next.title,
                channelId: next.channel_id,
                channelTitle: next.channel_title,
                startSeconds: next.position_sec || 0,
              })
            }
            title={next ? `Next: ${next.title}` : "No next video"}
            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 disabled:opacity-35 transition"
          >
            <span className="hidden sm:inline">Next</span>
            <SkipForward className="w-3.5 h-3.5" />
          </button>
        </div>

        {isPlayingInPopout ? (
          <div className="ml-auto flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-300 font-semibold">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              Playing in Popout
            </span>
            <button
              type="button"
              onClick={() => reelPlayerStore.focusPopout()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-cyan-300 font-semibold transition"
              title="Bring the Popout window to the front"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              Focus Popout
            </button>
            <button
              type="button"
              onClick={() => reelPlayerStore.setInlineOverride(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-200 font-semibold transition"
              title="Pause Popout and play inline in Theater"
            >
              <Maximize2 className="w-3.5 h-3.5" />
              Play Inline
            </button>
          </div>
        ) : (
          <>
            <button
              type="button"
              onClick={() => reelPlayerStore.setPlaybackMode(ps.playbackMode === "audio" ? "video" : "audio")}
              className={`ml-auto inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition touch-manipulation ${
                ps.playbackMode === "audio"
                  ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-200 hover:bg-emerald-500/30"
                  : "bg-slate-900 border-slate-700 text-emerald-300 hover:bg-emerald-500/15"
              }`}
              title="Toggle Screen-Off Audio Mode (lock-screen controls & SponsorBlock)"
            >
              {ps.playbackMode === "audio" ? (
                <>
                  <Video className="w-3.5 h-3.5" />
                  <span>Video Mode</span>
                </>
              ) : (
                <>
                  <Headphones className="w-3.5 h-3.5" />
                  <span>Audio Mode</span>
                </>
              )}
            </button>

            {/* Low-Range Tapered Volume Slider */}
            <div
              className="hidden sm:flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-900/90 border border-slate-800"
              onWheel={(e) => {
                e.preventDefault();
                reelPlayerStore.nudgeVolume(e.deltaY < 0 ? 1 : -1);
              }}
              title="Expanded low-volume taper (0–20% in 1% steps). Scroll wheel nudges ±1%."
            >
              <button
                type="button"
                onClick={() => reelPlayerStore.toggleMute()}
                title={ps.muted || ps.volume === 0 ? "Unmute" : "Mute"}
                aria-label={ps.muted || ps.volume === 0 ? "Unmute" : "Mute"}
                className="inline-flex items-center gap-1 text-[11px] font-mono tabular-nums text-cyan-300 hover:text-cyan-200 min-w-[44px]"
              >
                {ps.muted || ps.volume === 0 ? (
                  <VolumeX className="w-3.5 h-3.5 text-rose-400" />
                ) : (
                  <Volume2 className="w-3.5 h-3.5" />
                )}
                <span>{ps.muted ? 0 : ps.volume}%</span>
              </button>
              <input
                type="range"
                min={0}
                max={VOLUME_SLIDER_MAX}
                step={1}
                value={ps.muted ? 0 : volumePctToSlider(ps.volume)}
                onChange={(e) => reelPlayerStore.setVolume(volumeSliderToPct(Number(e.target.value)))}
                aria-label="Volume"
                className="w-24 accent-cyan-400 cursor-pointer"
              />
            </div>

            {/* Pure Brightness Slider */}
            <div className="hidden md:flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-900/90 border border-slate-800">
              <button
                type="button"
                onClick={() => reelPlayerStore.setBrightness(100)}
                title="Click to reset brightness to 100%"
                className="inline-flex items-center gap-1 text-[11px] font-mono tabular-nums text-amber-300 hover:text-amber-200"
              >
                <Sun className="w-3.5 h-3.5" />
                {ps.brightness}%
              </button>
              <input
                type="range"
                min={30}
                max={150}
                step={5}
                value={ps.brightness}
                onChange={(e) => reelPlayerStore.setBrightness(Number(e.target.value))}
                aria-label="Video brightness"
                className="w-24 accent-amber-400 cursor-pointer"
              />
            </div>

            {supportsDocumentPiP() && (
              <button
                type="button"
                onClick={() => void reelPlayerStore.openDocumentPiP()}
                className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 font-semibold transition"
                title="Float always-on-top with no URL bar (Document Picture-in-Picture)"
              >
                <PictureInPicture2 className="w-3.5 h-3.5" />
                Float
              </button>
            )}

            <button
              type="button"
              onClick={() => reelPlayerStore.openPopoutWindow()}
              className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-cyan-300 font-semibold transition"
              title="Detach video into the Popout window"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              Pop Out
            </button>
          </>
        )}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_400px] gap-4 items-start">
        {/* Left: Theater stage (or Popout companion card) + details */}
        <div className="space-y-3 min-w-0">
          {isPlayingInPopout ? (
            <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 flex flex-col sm:flex-row items-start sm:items-center gap-3.5">
              <div className="relative w-full sm:w-44 aspect-video rounded-lg overflow-hidden bg-slate-950 border border-slate-800 shrink-0">
                <img
                  src={detail?.thumbnail_url || `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`}
                  alt=""
                  className="w-full h-full object-cover"
                />
                <span className="absolute top-1.5 left-1.5 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/80 text-[9.5px] font-semibold text-emerald-300">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                  Live in Popout
                </span>
              </div>
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="text-sm font-bold text-slate-100">Playing in Popout Window</div>
                <p className="text-xs text-slate-400 leading-snug">
                  Click any SponsorBlock bar, chapter, transcript line, or AI Brief highlight to seek the live Popout player directly.
                </p>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => reelPlayerStore.focusPopout()}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-[11.5px] font-semibold transition"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    Focus Popout
                  </button>
                  <button
                    type="button"
                    onClick={() => reelPlayerStore.setInlineOverride(true)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11.5px] font-semibold transition"
                  >
                    <Maximize2 className="w-3.5 h-3.5" />
                    Play Inline
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="sticky top-0 z-20 -mx-4 px-0 sm:mx-0 lg:static bg-[#060a14]">
              <div
                ref={slotRef}
                className="w-full aspect-video sm:rounded-xl bg-black border-y sm:border border-slate-800"
              />
              {ps.playbackMode === "video" ? (
                <button
                  type="button"
                  onClick={() => reelPlayerStore.setPlaybackMode("audio")}
                  className="md:hidden w-full flex items-center justify-center gap-2 py-2 px-3 bg-emerald-500/15 hover:bg-emerald-500/25 border-b border-emerald-500/40 text-emerald-200 text-xs font-semibold touch-manipulation active:bg-emerald-500/30 transition"
                >
                  <Headphones className="w-3.5 h-3.5 shrink-0" />
                  <span>Tap for Screen-Off Audio Mode (keeps playing when locked)</span>
                </button>
              ) : (
                <div className="md:hidden w-full flex items-center justify-between gap-2 py-1.5 px-3 bg-emerald-500/10 border-b border-emerald-500/35 text-[11px] text-emerald-200">
                  <span className="font-semibold truncate">Screen-Off Audio Active — safe to lock your phone</span>
                  <button
                    type="button"
                    onClick={() => reelPlayerStore.setPlaybackMode("video")}
                    className="shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900/90 border border-slate-700 text-slate-200 font-semibold"
                  >
                    <Video className="w-3 h-3 text-rose-400" />
                    Video
                  </button>
                </div>
              )}
            </div>
          )}

          {/* SponsorBlock segment timeline bar */}
          {sponsorSegments.length > 0 && totalDur > 0 && (
            <div className="space-y-1">
              <div className="relative h-2 rounded-full bg-slate-900 overflow-hidden border border-slate-800">
                {sponsorSegments.map((seg) => {
                  const leftPct = Math.max(0, Math.min(100, (seg.start_sec / totalDur) * 100));
                  const widthPct = Math.max(0.8, Math.min(100 - leftPct, ((seg.end_sec - seg.start_sec) / totalDur) * 100));
                  const meta = SPONSORBLOCK_COLORS[seg.category];
                  return (
                    <button
                      key={seg.uuid || `${seg.category}-${seg.start_sec}`}
                      type="button"
                      title={`${meta?.label || seg.category}: ${formatDuration(seg.start_sec)} – ${formatDuration(seg.end_sec)}`}
                      onClick={() => reelPlayerStore.seekTo(seg.end_sec)}
                      style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                      className={`absolute top-0 bottom-0 ${meta?.barCls || "bg-emerald-400"} opacity-85 hover:opacity-100`}
                    />
                  );
                })}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                <span>SponsorBlock ({sponsorSegments.length}):</span>
                {Array.from(new Set(sponsorSegments.map((s) => s.category))).map((cat) => (
                  <span
                    key={cat}
                    className={`px-1.5 py-0.5 rounded border ${SPONSORBLOCK_COLORS[cat]?.badgeCls || "border-slate-700 text-slate-300"}`}
                  >
                    {SPONSORBLOCK_COLORS[cat]?.label || cat}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Title & Action Strip */}
          <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-3.5 space-y-2.5">
            <h2 className="text-base font-bold text-slate-100 leading-snug">
              {detail?.title || ps.title || "Loading video…"}
            </h2>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2 text-slate-400">
                {detail?.channel_id ? (
                  <button
                    type="button"
                    onClick={() => onOpenChannel(detail.channel_id, detail.channel_title)}
                    className="font-semibold text-slate-200 hover:text-rose-300 hover:underline transition"
                  >
                    {detail.channel_title}
                  </button>
                ) : (
                  <span className="font-semibold text-slate-200">{detail?.channel_title}</span>
                )}
                {detail?.channel_id && (
                  <button
                    type="button"
                    onClick={() => void handleToggleSubscribe()}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full border text-[11px] font-semibold transition ${
                      detail.is_subscribed
                        ? "bg-slate-800 border-slate-700 text-slate-200"
                        : "bg-rose-500 border-rose-400 text-slate-950 hover:bg-rose-400"
                    }`}
                  >
                    {detail.is_subscribed ? <UserCheck className="w-3 h-3" /> : <UserPlus className="w-3 h-3" />}
                    {detail.is_subscribed ? "Subscribed" : "Subscribe"}
                  </button>
                )}
                {detail?.view_count != null && <span className="tabular-nums">{formatViews(detail.view_count)}</span>}
                {detail?.published_at && <span>{formatRelativeDate(detail.published_at)}</span>}
              </div>

              <div className="flex flex-wrap items-center gap-1.5 relative">
                <button
                  type="button"
                  onClick={() => void handleRate()}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
                    detail?.rating === "like"
                      ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                      : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-300"
                  }`}
                >
                  <ThumbsUp className="w-3.5 h-3.5" />
                  {detail?.rating === "like" ? "Liked" : "Like"}
                </button>

                {status?.oauth_connected && (
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => void handleOpenPlaylistMenu()}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-800 text-[11px] font-semibold text-slate-300 transition"
                    >
                      <ListPlus className="w-3.5 h-3.5" />
                      Save to Playlist
                    </button>
                    {showPlaylistMenu && (
                      <div className="absolute right-0 mt-1 w-56 z-30 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 max-h-64 overflow-y-auto">
                        {playlists.length === 0 ? (
                          <div className="px-2 py-2 text-[11px] text-slate-400">No playlists synced yet.</div>
                        ) : (
                          playlists.map((pl) => (
                            <button
                              key={pl.playlist_id}
                              type="button"
                              onClick={() => void handleAddToPlaylist(pl.playlist_id, pl.title)}
                              className="w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-slate-800 text-[11.5px] text-slate-200 flex items-center justify-between"
                            >
                              <span className="truncate">{pl.title}</span>
                              <span className="text-[10px] text-slate-500 ml-2">{pl.item_count}</span>
                            </button>
                          ))
                        )}
                      </div>
                    )}
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => void handleToggleWatched()}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
                    detail?.watched
                      ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                      : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-300"
                  }`}
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {detail?.watched ? "Watched" : "Mark Watched"}
                </button>

                {hasActiveTv && (
                  <button
                    type="button"
                    onClick={() => onSendToTv(videoId)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-[11px] font-semibold text-cyan-200 transition"
                  >
                    <Tv className="w-3.5 h-3.5" />
                    Send to TV
                  </button>
                )}

                <button
                  type="button"
                  disabled={savingZettel}
                  onClick={() => void handleSaveZettel()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-[11px] font-semibold text-amber-200 disabled:opacity-50 transition"
                  title="Distill AI Brief / takeaways into Metis Zettelkasten"
                >
                  {savingZettel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
                  Save Zettel
                </button>

                <button
                  type="button"
                  onClick={handleDebateWithMetis}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-[11px] font-semibold text-violet-200 transition"
                  title="Launch Metis Debate Desk seeded with this video"
                >
                  <Scale className="w-3.5 h-3.5" />
                  Debate
                </button>

                <SendToAppMenu
                  variant="button"
                  align="right"
                  video={{
                    videoId,
                    title: detail?.title || ps.title || videoId,
                    channelId: detail?.channel_id || ps.channelId,
                    channelTitle: detail?.channel_title || ps.channelTitle,
                    thumbnailUrl: detail?.thumbnail_url,
                    publishedAt: detail?.published_at,
                    folderName: detail?.folder_name,
                    credenzaApps: detail?.credenza_apps,
                    briefSummary: brief?.summary,
                    briefTakeaways: brief?.takeaways,
                  }}
                  onSent={onSentToApp}
                  onError={onSendToAppError}
                />

                <a
                  href={`https://www.youtube.com/watch?v=${videoId}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-800 text-[11px] text-slate-300 transition"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                  YouTube
                </a>
              </div>
            </div>

            {actionMsg && <div className="text-[11px] text-emerald-300">{actionMsg}</div>}

            {detail?.description && (
              <div className="pt-2 border-t border-slate-800/80">
                <p className={`text-xs text-slate-300 whitespace-pre-line ${descExpanded ? "" : "line-clamp-3"}`}>
                  {detail.description}
                </p>
                <button
                  type="button"
                  onClick={() => setDescExpanded((v) => !v)}
                  className="mt-1 text-[11px] font-semibold text-rose-400 hover:text-rose-300"
                >
                  {descExpanded ? "Show less" : "Show description"}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Right: Tabbed Side Rail */}
        <div className="space-y-2.5 min-w-0">
          <FolderTabShell
            accent="rose"
            activeTab={railTab}
            onTabChange={(id) => setRailTab(id as RailTab)}
            ariaLabel="Theater side rail"
            tabs={[
              { id: "queue", label: `Up Next (${queue.length})` },
              { id: "transcript", label: "Transcript" },
              { id: "brief", label: "AI Brief", icon: <Sparkles className="w-3 h-3" /> },
              { id: "comments", label: "Comments", icon: <MessageSquare className="w-3 h-3" /> },
            ]}
          />

          <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3 max-h-[680px] overflow-y-auto">
            {railTab === "queue" && (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>{queue.length} queued</span>
                  {queue.length > 0 && (
                    <button
                      type="button"
                      onClick={async () => {
                        await reelApi.clearQueue();
                        onQueueChanged([]);
                      }}
                      className="text-rose-400 hover:text-rose-300 font-medium inline-flex items-center gap-1"
                    >
                      <Trash2 className="w-3 h-3" />
                      Clear
                    </button>
                  )}
                </div>
                {queue.length === 0 ? (
                  <div className="text-xs text-slate-500 py-6 text-center">
                    Queue is empty. Click &ldquo;Queue&rdquo; on any video card to build an auto-advancing playlist.
                  </div>
                ) : (
                  queue.map((item, idx) => (
                    <div
                      key={item.video_id}
                      className={`flex items-center gap-2 p-1.5 rounded-lg border transition ${
                        item.video_id === videoId
                          ? "bg-rose-500/15 border-rose-500/45"
                          : "bg-slate-950/70 border-slate-800 hover:border-slate-700"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() =>
                          onPlayVideoId(item.video_id, {
                            title: item.title,
                            channelId: item.channel_id || "",
                            channelTitle: item.channel_title,
                            startSeconds: item.position_sec,
                          })
                        }
                        className="w-20 aspect-video rounded bg-slate-900 overflow-hidden shrink-0"
                      >
                        <img
                          src={item.thumbnail_url || `https://i.ytimg.com/vi/${item.video_id}/hqdefault.jpg`}
                          alt=""
                          className="w-full h-full object-cover"
                        />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          onPlayVideoId(item.video_id, {
                            title: item.title,
                            channelId: item.channel_id || "",
                            channelTitle: item.channel_title,
                            startSeconds: item.position_sec,
                          })
                        }
                        className="min-w-0 flex-1 text-left"
                      >
                        <div className="text-[11.5px] font-semibold text-slate-100 line-clamp-2 leading-tight">
                          {item.title}
                        </div>
                        <div className="text-[10px] text-slate-400 truncate mt-0.5">
                          {item.channel_title}
                          {item.duration_sec ? ` • ${formatDuration(item.duration_sec)}` : ""}
                        </div>
                      </button>
                      <div className="flex flex-col gap-0.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => void handleMoveQueue(idx, -1)}
                          disabled={idx === 0}
                          className="p-0.5 text-slate-500 hover:text-slate-200 disabled:opacity-30"
                        >
                          <ArrowUp className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleMoveQueue(idx, 1)}
                          disabled={idx === queue.length - 1}
                          className="p-0.5 text-slate-500 hover:text-slate-200 disabled:opacity-30"
                        >
                          <ArrowDown className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleRemoveQueue(item.video_id)}
                          className="p-0.5 text-slate-500 hover:text-rose-400"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}

            {railTab === "transcript" && (
              <div className="space-y-3">
                {(transcript?.chapters?.length || detail?.chapters?.length) ? (
                  <div className="space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Chapters</div>
                    <div className="space-y-1 max-h-40 overflow-y-auto pr-1">
                      {(transcript?.chapters?.length ? transcript.chapters : detail?.chapters || []).map((ch) => (
                        <button
                          key={`${ch.start_sec}-${ch.title}`}
                          type="button"
                          onClick={() => reelPlayerStore.seekTo(ch.start_sec)}
                          className="w-full text-left px-2 py-1 rounded-md hover:bg-slate-800 text-[11.5px] flex items-center gap-2 transition"
                        >
                          <span className="font-mono text-rose-400 shrink-0 tabular-nums">{ch.time_label}</span>
                          <span className="text-slate-200 truncate">{ch.title}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}

                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={transcriptQuery}
                    onChange={(e) => setTranscriptQuery(e.target.value)}
                    placeholder="Search inside transcript…"
                    className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
                  />
                </div>

                {!transcript ? (
                  <div className="text-xs text-slate-400 py-4 text-center">Loading transcript…</div>
                ) : !transcript.available ? (
                  <div className="text-xs text-slate-400 py-4 text-center">
                    {transcript.error || "No transcript available for this video."}
                  </div>
                ) : (
                  <div className="space-y-1">
                    {filteredSegments.map((seg, i) => (
                      <button
                        key={`${seg.start}-${i}`}
                        type="button"
                        onClick={() => reelPlayerStore.seekTo(seg.start)}
                        className="w-full text-left px-2 py-1 rounded-md hover:bg-slate-800 text-[11.5px] flex items-start gap-2 transition"
                      >
                        <span className="font-mono text-[10.5px] text-rose-400 shrink-0 tabular-nums pt-0.5">
                          {formatDuration(seg.start)}
                        </span>
                        <span className="text-slate-300 leading-snug">{seg.text}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {railTab === "brief" && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-[11px] text-slate-400">
                    {brief ? `Cached · ${brief.model_used || "AI"}` : "On-demand summary (uses local LLM / Gemini)"}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <SendToAppMenu
                      variant="button"
                      align="right"
                      video={{
                        videoId,
                        title: detail?.title || ps.title || videoId,
                        channelId: detail?.channel_id || ps.channelId,
                        channelTitle: detail?.channel_title || ps.channelTitle,
                        thumbnailUrl: detail?.thumbnail_url,
                        publishedAt: detail?.published_at,
                        folderName: detail?.folder_name,
                        credenzaApps: detail?.credenza_apps,
                        briefSummary: brief?.summary,
                        briefTakeaways: brief?.takeaways,
                      }}
                      onSent={onSentToApp}
                      onError={onSendToAppError}
                    />
                    <button
                      type="button"
                      onClick={() => void handleGenerateBrief(Boolean(brief))}
                      disabled={briefLoading}
                      className="px-2.5 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-slate-950 text-[11px] font-bold inline-flex items-center gap-1 transition"
                    >
                      <Sparkles className="w-3 h-3" />
                      {briefLoading ? "Summarizing…" : brief ? "Regenerate" : "Summarize"}
                    </button>
                  </div>
                </div>

                {briefError && (
                  <div className="rounded-lg bg-rose-500/10 border border-rose-500/35 px-2.5 py-2 text-[11.5px] text-rose-200">
                    {briefError}
                  </div>
                )}

                {brief && (
                  <div className="space-y-3 text-xs">
                    <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 text-slate-200 leading-relaxed">
                      {brief.summary}
                    </div>

                    {brief.takeaways.length > 0 && (
                      <div className="space-y-1.5">
                        <div className="text-[10.5px] font-bold uppercase tracking-wider text-rose-300">
                          Key Takeaways
                        </div>
                        <ul className="space-y-1 list-disc list-inside text-slate-300 leading-snug">
                          {brief.takeaways.map((t, i) => (
                            <li key={i}>{t}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {brief.chapters.length > 0 && (
                      <div className="space-y-1.5">
                        <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
                          Highlights
                        </div>
                        {brief.chapters.map((ch, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => reelPlayerStore.seekTo(parseTimeLabelToSec(ch.time))}
                            className="w-full text-left p-2 rounded-lg bg-slate-950/60 hover:bg-slate-800 border border-slate-800 transition"
                          >
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-[10.5px] text-rose-400 tabular-nums">{ch.time}</span>
                              <span className="font-semibold text-slate-100">{ch.title}</span>
                            </div>
                            {ch.note && <p className="text-[11px] text-slate-400 mt-0.5">{ch.note}</p>}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {railTab === "comments" && (
              <div className="space-y-2.5">
                {!comments ? (
                  <div className="text-xs text-slate-400 py-4 text-center">Loading comments…</div>
                ) : comments.disabled ? (
                  <div className="text-xs text-slate-400 py-4 text-center">Comments are disabled on this video.</div>
                ) : comments.requires_api_key || comments.error ? (
                  <div className="text-xs text-amber-300 py-4 text-center">{comments.error}</div>
                ) : (
                  comments.items.map((c) => (
                    <div key={c.comment_id} className="rounded-lg bg-slate-950/60 border border-slate-800 p-2.5 space-y-1">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-semibold text-slate-200">{c.author_name}</span>
                        <span className="text-slate-500">{formatRelativeDate(c.published_at)}</span>
                      </div>
                      <p className="text-[11.5px] text-slate-300 whitespace-pre-line leading-snug">{c.text}</p>
                      <div className="text-[10px] text-slate-500 inline-flex items-center gap-1">
                        <ThumbsUp className="w-2.5 h-2.5" />
                        {c.like_count}
                        {c.reply_count > 0 && ` • ${c.reply_count} replies`}
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
