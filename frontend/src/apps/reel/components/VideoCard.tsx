import React, { useState } from "react";
import { Check, CheckCircle2, FileText, Headphones, ListPlus, Play, Sparkles, Tv, Youtube } from "lucide-react";
import { formatDuration, formatRelativeDate, formatViews, type ReelVideoItem } from "../types";
import { SendToAppMenu, type ReelSendResult } from "./SendToAppMenu";

interface Props {
  video: ReelVideoItem;
  hasActiveTv?: boolean;
  onPlay: (video: ReelVideoItem) => void;
  onListenAudio?: (video: ReelVideoItem) => void;
  onQueue?: (video: ReelVideoItem) => void;
  onOpenDetails?: (video: ReelVideoItem) => void;
  onToggleWatched?: (video: ReelVideoItem) => void;
  onSendToTv?: (video: ReelVideoItem) => void;
  onOpenChannel?: (channelId: string, channelTitle: string) => void;
  onSentToApp?: (result: ReelSendResult) => void;
  onSendToAppError?: (err: string) => void;
}

export const VideoCard: React.FC<Props> = ({
  video,
  hasActiveTv = false,
  onPlay,
  onListenAudio,
  onQueue,
  onOpenDetails,
  onToggleWatched,
  onSendToTv,
  onOpenChannel,
  onSentToApp,
  onSendToAppError,
}) => {
  const [imgFailed, setImgFailed] = useState(false);

  const progressPct =
    video.duration_sec && video.duration_sec > 0 && video.position_sec > 2
      ? Math.min(100, Math.round((video.position_sec / video.duration_sec) * 100))
      : 0;
  const durLabel = formatDuration(video.duration_sec);
  const viewsLabel = formatViews(video.view_count);
  const relDate = formatRelativeDate(video.published_at);

  return (
    <div
      className={`group rounded-xl bg-slate-900/80 border transition flex flex-col ${
        video.watched
          ? "border-slate-800/60 opacity-75 hover:opacity-100"
          : "border-slate-800 hover:border-rose-500/45"
      }`}
    >
      {/* Thumbnail */}
      <button
        type="button"
        onClick={() => onPlay(video)}
        className="relative aspect-video w-full bg-slate-950 rounded-t-xl overflow-hidden text-left"
      >
        {!imgFailed && video.thumbnail_url ? (
          <img
            src={video.thumbnail_url}
            alt={video.title}
            loading="lazy"
            onError={() => setImgFailed(true)}
            className="w-full h-full object-cover group-hover:scale-[1.03] transition-transform duration-300"
          />
        ) : (
          <div className="w-full h-full flex items-center justify-center bg-slate-900 text-slate-600">
            <Youtube className="w-8 h-8" />
          </div>
        )}

        <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent opacity-0 group-hover:opacity-100 transition flex items-center justify-center">
          <span className="w-10 h-10 rounded-full bg-rose-500/95 text-slate-950 flex items-center justify-center shadow-lg">
            <Play className="w-4 h-4 fill-current ml-0.5" />
          </span>
        </div>

        {/* Badges */}
        <div className="absolute top-1.5 left-1.5 flex items-center gap-1 flex-wrap pr-2">
          {video.folder_name && (
            <span
              className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold backdrop-blur-sm ${
                video.folder_name === "Credenza"
                  ? "bg-cyan-950/85 border-cyan-500/45 text-cyan-200"
                  : "bg-slate-950/85 border-slate-700/80 text-slate-200"
              }`}
            >
              {video.folder_name === "Credenza" && video.credenza_apps?.length
                ? `Credenza · ${video.credenza_apps.join(" · ")}`
                : video.folder_name}
            </span>
          )}
          {video.folder_name &&
            video.folder_name !== "Credenza" &&
            video.credenza_apps &&
            video.credenza_apps.length > 0 && (
              <span className="px-1.5 py-0.5 rounded bg-cyan-950/85 border border-cyan-500/45 text-[9px] font-semibold text-cyan-200 backdrop-blur-sm">
                {video.credenza_apps.join(" · ")}
              </span>
            )}
          {video.has_brief && (
            <span
              className="px-1.5 py-0.5 rounded bg-rose-500/85 text-slate-950 text-[9px] font-bold inline-flex items-center gap-0.5"
              title="AI Brief saved"
            >
              <Sparkles className="w-2.5 h-2.5" />
              Brief
            </span>
          )}
        </div>

        <div className="absolute bottom-1.5 right-1.5 flex items-center gap-1">
          {video.live_status === "live" && (
            <span className="px-1.5 py-0.5 rounded bg-red-600 text-white text-[9px] font-bold uppercase tracking-wide">
              LIVE
            </span>
          )}
          {video.is_short && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/90 text-slate-950 text-[9px] font-bold uppercase">
              Short
            </span>
          )}
          {durLabel && video.live_status !== "live" && (
            <span className="px-1.5 py-0.5 rounded bg-black/85 text-slate-100 text-[10px] font-semibold tabular-nums">
              {durLabel}
            </span>
          )}
        </div>

        {(progressPct > 0 || video.watched) && (
          <div className="absolute bottom-0 left-0 right-0 h-1 bg-slate-900/90">
            <div
              className={`h-full ${video.watched ? "bg-emerald-400" : "bg-rose-500"}`}
              style={{ width: `${video.watched ? 100 : progressPct}%` }}
            />
          </div>
        )}
      </button>

      {/* Body */}
      <div className="p-2.5 flex-1 flex flex-col gap-1.5">
        <button
          type="button"
          onClick={() => onPlay(video)}
          className="text-left text-[12.5px] font-semibold text-slate-100 hover:text-rose-300 leading-snug line-clamp-2 transition"
        >
          {video.title}
        </button>

        <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 mt-auto">
          {onOpenChannel && video.channel_id ? (
            <button
              type="button"
              onClick={() => onOpenChannel(video.channel_id, video.channel_title)}
              className="text-slate-300 hover:text-rose-300 hover:underline truncate max-w-[160px] text-left transition"
            >
              {video.channel_title}
            </button>
          ) : (
            <span className="text-slate-300 truncate max-w-[160px]">{video.channel_title}</span>
          )}
          {viewsLabel && (
            <>
              <span className="text-slate-600">•</span>
              <span className="tabular-nums">{viewsLabel}</span>
            </>
          )}
          {relDate && (
            <>
              <span className="text-slate-600">•</span>
              <span>{relDate}</span>
            </>
          )}
        </div>

        {/* Actions */}
        <div className="pt-1 flex items-center gap-1 border-t border-slate-800/70">
          <button
            type="button"
            onClick={() => onPlay(video)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 sm:px-2 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-[10.5px] font-semibold text-rose-200 transition touch-manipulation"
          >
            <Play className="w-3 h-3" />
            Watch
          </button>

          {onListenAudio && (
            <button
              type="button"
              onClick={() => onListenAudio(video)}
              title="Listen in Screen-Off Audio Mode"
              aria-label="Listen in Screen-Off Audio Mode"
              className="inline-flex items-center justify-center px-2 py-1.5 sm:px-1.5 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-300 transition touch-manipulation"
            >
              <Headphones className="w-3.5 h-3.5" />
            </button>
          )}

          {onQueue && (
            <button
              type="button"
              onClick={() => onQueue(video)}
              title={video.in_queue ? "In queue" : "Add to Up Next queue"}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 sm:px-2 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md border text-[10.5px] font-medium transition touch-manipulation ${
                video.in_queue
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                  : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-300"
              }`}
            >
              {video.in_queue ? <Check className="w-3 h-3" /> : <ListPlus className="w-3 h-3" />}
              {video.in_queue ? "Queued" : "Queue"}
            </button>
          )}

          <div className="ml-auto flex items-center gap-1">
            {onOpenDetails && (
              <button
                type="button"
                onClick={() => onOpenDetails(video)}
                title="Details, Transcript & AI Brief"
                className={`p-1 rounded-md border transition ${
                  video.has_brief
                    ? "bg-rose-500/15 border-rose-500/35 text-rose-300 hover:bg-rose-500/25"
                    : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-400 hover:text-cyan-300"
                }`}
              >
                {video.has_brief ? (
                  <Sparkles className="w-3.5 h-3.5" />
                ) : (
                  <FileText className="w-3.5 h-3.5" />
                )}
              </button>
            )}
            {onToggleWatched && (
              <button
                type="button"
                onClick={() => onToggleWatched(video)}
                title={video.watched ? "Mark unwatched" : "Mark watched"}
                className={`p-1 rounded-md border transition ${
                  video.watched
                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                    : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
              </button>
            )}
            {onSentToApp && (
              <SendToAppMenu
                variant="icon"
                align="right"
                video={{
                  videoId: video.video_id,
                  title: video.title,
                  channelId: video.channel_id,
                  channelTitle: video.channel_title,
                  thumbnailUrl: video.thumbnail_url,
                  publishedAt: video.published_at,
                  folderName: video.folder_name,
                  credenzaApps: video.credenza_apps,
                }}
                onSent={onSentToApp}
                onError={onSendToAppError}
              />
            )}
            {onSendToTv && hasActiveTv && (
              <button
                type="button"
                onClick={() => onSendToTv(video)}
                title="Send to active living room TV"
                className="p-1 rounded-md bg-slate-950 hover:bg-cyan-500/15 border border-slate-800 hover:border-cyan-500/40 text-slate-400 hover:text-cyan-300 transition"
              >
                <Tv className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
