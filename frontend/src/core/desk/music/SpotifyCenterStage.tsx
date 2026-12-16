import React from "react";
import {
  ExternalLink,
  FileText,
  Film,
  Heart,
  ListMusic,
  Loader2,
  Music,
  RefreshCw,
  Volume2,
  VolumeX,
} from "lucide-react";
import type {
  SpotifyLyricsResponse,
  SpotifyMusicVideoCandidate,
  SpotifyTrackItem,
} from "../../types";
import type { DeskSurfaceTheme } from "../deskThemes";
import { type CenterPanelTab, formatMs } from "./musicUtils";

interface SpotifyCenterStageProps {
  theme: DeskSurfaceTheme;
  centerPanel: CenterPanelTab;
  onSelectCenterPanel: (tab: CenterPanelTab) => void;
  activeTrack: SpotifyTrackItem | null;
  lyricsData: SpotifyLyricsResponse | null;
  lyricsLoading: boolean;
  autoScrollLyrics: boolean;
  onToggleAutoScrollLyrics: () => void;
  activeLyricIdx: number;
  lyricLineRefs: React.MutableRefObject<(HTMLButtonElement | null)[]>;
  onSeekMs: (positionMs: number) => void;
  activeVideo: SpotifyMusicVideoCandidate | null;
  videoCandidates: SpotifyMusicVideoCandidate[];
  videoCandidateIdx: number;
  videoLoading: boolean;
  videoError: string | null;
  allVideosBlocked: boolean;
  videoEmbedUrl: string;
  videoReloadKey: number;
  videoMuted: boolean;
  localProgressMs: number;
  videoIframeRef: React.MutableRefObject<HTMLIFrameElement | null>;
  onNextVideoCandidate: () => void;
  onSyncVideoToTrack: () => void;
  onToggleVideoAudio: () => void;
  onRetryVideoEmbed: () => void;
  queueTracks: SpotifyTrackItem[];
  queueLoading: boolean;
  onRefreshQueue: () => void;
  likedMap: Record<string, boolean>;
  likeBusyUri: string | null;
  onToggleLike: (track: SpotifyTrackItem) => void;
  onPlayTrack: (track: SpotifyTrackItem, index: number, contextUri?: string, siblingUris?: string[]) => void;
}

export const SpotifyCenterStage: React.FC<SpotifyCenterStageProps> = ({
  theme,
  centerPanel,
  onSelectCenterPanel,
  activeTrack,
  lyricsData,
  lyricsLoading,
  autoScrollLyrics,
  onToggleAutoScrollLyrics,
  activeLyricIdx,
  lyricLineRefs,
  onSeekMs,
  activeVideo,
  videoCandidates,
  videoCandidateIdx,
  videoLoading,
  videoError,
  allVideosBlocked,
  videoEmbedUrl,
  videoReloadKey,
  videoMuted,
  localProgressMs,
  videoIframeRef,
  onNextVideoCandidate,
  onSyncVideoToTrack,
  onToggleVideoAudio,
  onRetryVideoEmbed,
  queueTracks,
  queueLoading,
  onRefreshQueue,
  likedMap,
  likeBusyUri,
  onToggleLike,
  onPlayTrack,
}) => {
  return (
    <div
      className={`xl:col-span-7 ${theme.subCardBg} border ${theme.borderCls} rounded-2xl flex flex-col min-h-0 overflow-hidden`}
    >
      {/* PANEL TAB BAR */}
      <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex items-center justify-between gap-2 shrink-0`}>
        <div className="inline-flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => onSelectCenterPanel("lyrics")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl border text-sm 2xl:text-base font-bold transition ${
              centerPanel === "lyrics"
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : `${theme.badgeCls} opacity-80 hover:opacity-100`
            }`}
          >
            <FileText className="w-4 h-4" /> Lyrics
          </button>
          <button
            type="button"
            onClick={() => onSelectCenterPanel("video")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl border text-sm 2xl:text-base font-bold transition ${
              centerPanel === "video"
                ? "bg-violet-500/20 border-violet-500/45 text-violet-200"
                : `${theme.badgeCls} opacity-80 hover:opacity-100`
            }`}
          >
            <Film className="w-4 h-4" /> Music Video
          </button>
          <button
            type="button"
            onClick={() => onSelectCenterPanel("queue")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl border text-sm 2xl:text-base font-bold transition ${
              centerPanel === "queue"
                ? "bg-sky-500/20 border-sky-500/45 text-sky-200"
                : `${theme.badgeCls} opacity-80 hover:opacity-100`
            }`}
          >
            <ListMusic className="w-4 h-4" /> Up Next ({queueTracks.length})
          </button>
        </div>

        {centerPanel === "lyrics" && lyricsData?.synced && (
          <button
            type="button"
            onClick={onToggleAutoScrollLyrics}
            className={`px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold transition ${
              autoScrollLyrics ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300" : theme.badgeCls
            }`}
            title="Toggle auto-scrolling with track playback"
          >
            {autoScrollLyrics ? "Sync Scroll: ON" : "Sync Scroll: OFF"}
          </button>
        )}

        {centerPanel === "queue" && (
          <button
            type="button"
            onClick={onRefreshQueue}
            disabled={queueLoading}
            className={`p-2 rounded-xl border ${theme.badgeCls}`}
            title="Refresh Spotify queue"
          >
            <RefreshCw className={`w-4 h-4 ${queueLoading ? "animate-spin text-sky-400" : ""}`} />
          </button>
        )}
      </div>

      {/* PANEL BODY */}
      {centerPanel === "lyrics" ? (
        <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-2">
          {!activeTrack ? (
            <div className={`h-full flex items-center justify-center text-base ${theme.textMuted}`}>
              Play a track on Spotify to view live synced lyrics.
            </div>
          ) : lyricsLoading ? (
            <div className={`h-full flex items-center justify-center gap-2.5 text-base ${theme.textMuted}`}>
              <Loader2 className="w-5 h-5 animate-spin text-emerald-400" />
              Finding lyrics for {activeTrack.name}...
            </div>
          ) : !lyricsData?.found ? (
            <div className={`h-full flex flex-col items-center justify-center text-center gap-2 px-4 ${theme.textMuted}`}>
              <FileText className="w-10 h-10 opacity-40" />
              <div className="text-base font-semibold">No lyrics found for &quot;{activeTrack.name}&quot;</div>
            </div>
          ) : lyricsData.instrumental ? (
            <div className={`h-full flex flex-col items-center justify-center text-center gap-2 ${theme.textMuted}`}>
              <Music className="w-10 h-10 opacity-50 text-emerald-400" />
              <div className="text-base font-semibold">Instrumental Track</div>
            </div>
          ) : lyricsData.synced && lyricsData.synced_lines.length > 0 ? (
            <div className="space-y-2 py-2">
              <div className={`text-xs font-bold uppercase tracking-wider pb-2 ${theme.textMuted}`}>
                Synced Lyrics · Click any line to seek
              </div>
              {lyricsData.synced_lines.map((line, idx) => {
                const isActive = idx === activeLyricIdx;
                const isPast = activeLyricIdx >= 0 && idx < activeLyricIdx;
                return (
                  <button
                    key={`${line.time_ms}-${idx}`}
                    ref={(el) => {
                      lyricLineRefs.current[idx] = el;
                    }}
                    type="button"
                    onClick={() => onSeekMs(line.time_ms)}
                    className={`w-full text-left px-3.5 py-2 rounded-xl transition block ${
                      isActive
                        ? "bg-emerald-500/15 text-emerald-200 text-2xl 2xl:text-3xl font-black"
                        : isPast
                        ? `${theme.textMuted} text-base 2xl:text-lg opacity-60 hover:opacity-100`
                        : `${theme.textSecondary} text-base 2xl:text-lg font-medium hover:brightness-125`
                    }`}
                  >
                    {line.text || "♪"}
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="space-y-2.5">
              <span className={`inline-block px-2.5 py-0.5 rounded text-xs font-bold uppercase ${theme.tagCls}`}>
                Unsynced Lyrics
              </span>
              <pre className={`whitespace-pre-wrap font-sans text-base 2xl:text-lg leading-relaxed ${theme.textSecondary}`}>
                {lyricsData.plain_lyrics}
              </pre>
            </div>
          )}
        </div>
      ) : centerPanel === "video" ? (
        <div className="flex-1 min-h-0 flex flex-col">
          <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex flex-wrap items-center justify-between gap-2 shrink-0`}>
            <div className="min-w-0 flex-1">
              <div className={`text-sm 2xl:text-base font-bold truncate ${theme.textPrimary}`}>
                {activeVideo ? activeVideo.title : activeTrack ? `Music Video · ${activeTrack.name}` : "Music Video"}
              </div>
              {activeVideo?.channel_name && (
                <div className={`text-xs 2xl:text-sm truncate ${theme.textMuted}`}>{activeVideo.channel_name}</div>
              )}
            </div>

            {activeVideo && (
              <div className="flex items-center gap-2 shrink-0">
                {videoCandidates.length > 1 && (
                  <button
                    type="button"
                    onClick={onNextVideoCandidate}
                    className={`px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold hover:brightness-125 ${theme.badgeCls}`}
                    title="Try alternate YouTube music video match"
                  >
                    Next ({(videoCandidateIdx % videoCandidates.length) + 1}/{videoCandidates.length})
                  </button>
                )}
                <button
                  type="button"
                  onClick={onSyncVideoToTrack}
                  className={`px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold hover:brightness-125 ${theme.badgeCls}`}
                  title={`Jump video to ${formatMs(localProgressMs)}`}
                >
                  Sync {formatMs(localProgressMs)}
                </button>
                <button
                  type="button"
                  onClick={onToggleVideoAudio}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs 2xl:text-sm font-bold transition ${
                    videoMuted
                      ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                      : "bg-violet-500/20 border-violet-500/45 text-violet-200"
                  }`}
                  title={
                    videoMuted
                      ? "Video is muted so Spotify Lossless audio plays. Click to switch to Video Audio (pauses Spotify)."
                      : "Playing YouTube video audio. Click to mute video & resume Spotify."
                  }
                >
                  {videoMuted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
                  {videoMuted ? "Muted (Spotify Audio)" : "Video Audio"}
                </button>
                {activeVideo.watch_url && (
                  <a
                    href={activeVideo.watch_url}
                    target="_blank"
                    rel="noreferrer"
                    className={`p-2 rounded-xl border hover:brightness-125 ${theme.badgeCls}`}
                    title="Open on YouTube"
                  >
                    <ExternalLink className="w-4 h-4" />
                  </a>
                )}
              </div>
            )}
          </div>

          <div className="flex-1 min-h-0 bg-black flex items-center justify-center relative">
            {!activeTrack ? (
              <div className={`text-base ${theme.textMuted}`}>
                Play a track on Spotify to watch its Official Music Video.
              </div>
            ) : videoLoading ? (
              <div className="flex items-center gap-2.5 text-base text-slate-300">
                <Loader2 className="w-6 h-6 animate-spin text-violet-400" />
                Finding official music video...
              </div>
            ) : videoError ? (
              <div className="text-center px-6 space-y-2 text-rose-300">
                <Film className="w-10 h-10 mx-auto opacity-75" />
                <div className="text-base font-semibold">{videoError}</div>
              </div>
            ) : allVideosBlocked && activeVideo ? (
              <div className="w-full h-full relative flex items-center justify-center p-5">
                {activeVideo.thumbnail_url && (
                  <img
                    src={activeVideo.thumbnail_url}
                    alt={activeVideo.title}
                    className="absolute inset-0 w-full h-full object-cover opacity-25 blur-sm"
                  />
                )}
                <div className="relative z-10 max-w-md rounded-2xl border border-white/15 bg-slate-950/85 p-5 text-center space-y-3 shadow-2xl">
                  <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
                    YouTube Embed Restricted
                  </div>
                  <div className="text-base font-bold text-slate-100 line-clamp-2">{activeVideo.title}</div>
                  <p className="text-sm text-slate-400">
                    The label restricted embedded playback for the matched YouTube videos on this track.
                  </p>
                  <div className="flex items-center justify-center gap-2">
                    <a
                      href={activeVideo.watch_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-500 hover:bg-rose-400 text-white text-sm font-bold"
                    >
                      <ExternalLink className="w-4 h-4" /> Watch on YouTube
                    </a>
                    <button
                      type="button"
                      onClick={onRetryVideoEmbed}
                      className={`px-3.5 py-2 rounded-xl border text-sm font-bold ${theme.badgeCls}`}
                    >
                      Retry Embed
                    </button>
                  </div>
                </div>
              </div>
            ) : videoEmbedUrl ? (
              <iframe
                ref={videoIframeRef}
                key={`${videoEmbedUrl}-${videoReloadKey}`}
                src={videoEmbedUrl}
                title={activeVideo?.title || "Music Video"}
                className="w-full h-full border-0"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share; fullscreen"
                allowFullScreen
                referrerPolicy="strict-origin-when-cross-origin"
                onLoad={() => {
                  try {
                    videoIframeRef.current?.contentWindow?.postMessage(
                      JSON.stringify({ event: "listening", id: 1, channel: "widget" }),
                      "*"
                    );
                  } catch {
                    // Ignore cross-origin postMessage restrictions
                  }
                }}
              />
            ) : (
              <div className={`text-center px-6 space-y-2 ${theme.textMuted}`}>
                <Film className="w-10 h-10 mx-auto opacity-45" />
                <div className="text-base font-semibold">No matching music video found</div>
              </div>
            )}
          </div>
        </div>
      ) : (
        /* UP NEXT QUEUE TAB */
        <div className="flex-1 min-h-0 overflow-y-auto p-3.5 space-y-2">
          {queueLoading && queueTracks.length === 0 ? (
            <div className={`h-full flex items-center justify-center gap-2.5 text-base ${theme.textMuted}`}>
              <Loader2 className="w-5 h-5 animate-spin text-sky-400" /> Loading Spotify queue...
            </div>
          ) : queueTracks.length === 0 ? (
            <div className={`h-full flex items-center justify-center text-base text-center px-4 ${theme.textMuted}`}>
              Queue is empty or no Spotify Connect device is active yet.
            </div>
          ) : (
            queueTracks.map((tr, idx) => {
              const trLiked = Boolean(likedMap[tr.uri]);
              return (
                <div
                  key={`q-${tr.uri}-${idx}`}
                  className={`group w-full flex items-center gap-2.5 p-2.5 rounded-xl border hover:brightness-110 transition ${theme.cardBg} ${theme.borderCls}`}
                >
                  <button
                    type="button"
                    onClick={() =>
                      onPlayTrack(
                        tr,
                        idx,
                        undefined,
                        queueTracks.slice(idx, Math.min(queueTracks.length, idx + 40)).map((x) => x.uri)
                      )
                    }
                    className="flex-1 min-w-0 flex items-center gap-3 text-left"
                  >
                    <span className={`w-6 text-sm font-bold tabular-nums text-center shrink-0 ${theme.textMuted}`}>
                      {idx + 1}
                    </span>
                    {tr.album_art_url ? (
                      <img src={tr.album_art_url} alt={tr.name} className="w-12 h-12 rounded-lg object-cover shrink-0" />
                    ) : (
                      <div className={`w-12 h-12 rounded-lg border flex items-center justify-center shrink-0 ${theme.badgeCls}`}>
                        <Music className="w-5 h-5" />
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className={`text-base font-bold truncate ${theme.textPrimary}`}>{tr.name}</div>
                      <div className={`text-sm truncate ${theme.textMuted}`}>{tr.artists}</div>
                    </div>
                  </button>
                  {tr.uri.startsWith("spotify:track:") && (
                    <button
                      type="button"
                      onClick={() => onToggleLike(tr)}
                      disabled={likeBusyUri === tr.uri}
                      className={`p-2 rounded-lg transition shrink-0 ${
                        trLiked
                          ? "text-rose-400"
                          : `${theme.textMuted} opacity-40 group-hover:opacity-100 hover:text-rose-300`
                      }`}
                      title={trLiked ? "Remove from Liked Songs" : "Save to Liked Songs"}
                    >
                      <Heart className={`w-4 h-4 ${trLiked ? "fill-rose-400" : ""}`} />
                    </button>
                  )}
                  <span className={`text-sm tabular-nums shrink-0 ${theme.textMuted}`}>
                    {formatMs(tr.duration_ms)}
                  </span>
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};
