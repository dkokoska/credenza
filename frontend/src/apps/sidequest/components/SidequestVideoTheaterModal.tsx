import React, { useEffect, useRef, useState } from "react";
import Hls from "hls.js";
import { Bookmark, ExternalLink, Gamepad2, Radio, X } from "lucide-react";
import type { SidequestVideoItem } from "../types";

interface Props {
  video: SidequestVideoItem | null;
  onClose: () => void;
  onToggleWatchLater?: (video: SidequestVideoItem) => void;
  onOpenMatchedGame?: (video: SidequestVideoItem) => void;
}

const MATCH_BADGE_STYLE: Record<string, string> = {
  playing: "bg-emerald-500/20 border-emerald-500/45 text-emerald-200",
  next_up: "bg-amber-500/20 border-amber-500/45 text-amber-200",
  atlas: "bg-amber-500/20 border-amber-500/45 text-amber-200",
  owned: "bg-sky-500/20 border-sky-500/45 text-sky-200",
  wishlist: "bg-violet-500/20 border-violet-500/45 text-violet-200",
};

const MATCH_LABEL: Record<string, string> = {
  playing: "Playing",
  next_up: "Next Up",
  atlas: "Atlas",
  owned: "Owned",
  wishlist: "Wishlist",
};

export const SidequestVideoTheaterModal: React.FC<Props> = ({
  video,
  onClose,
  onToggleWatchLater,
  onOpenMatchedGame,
}) => {
  const videoElRef = useRef<HTMLVideoElement | null>(null);
  const [hlsFallbackMp4, setHlsFallbackMp4] = useState(false);
  const [forceTwitchEmbed, setForceTwitchEmbed] = useState(false);

  useEffect(() => {
    setHlsFallbackMp4(false);
    setForceTwitchEmbed(false);
  }, [video?.video_key]);

  useEffect(() => {
    if (!video) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [video, onClose]);

  useEffect(() => {
    if (!video || video.embed_kind !== "hls" || hlsFallbackMp4) return;
    const el = videoElRef.current;
    if (!el || !video.embed_target) return;

    let hls: Hls | null = null;
    if (Hls.isSupported()) {
      hls = new Hls({ enableWorker: true });
      hls.loadSource(video.embed_target);
      hls.attachMedia(el);
      hls.on(Hls.Events.ERROR, (_ev, data) => {
        if (data.fatal && video.fallback_mp4_url) {
          setHlsFallbackMp4(true);
        }
      });
    } else if (el.canPlayType("application/vnd.apple.mpegurl")) {
      el.src = video.embed_target;
    } else if (video.fallback_mp4_url) {
      setHlsFallbackMp4(true);
    }

    return () => {
      if (hls) {
        hls.destroy();
      }
    };
  }, [video, hlsFallbackMp4]);

  if (!video) return null;

  const host =
    typeof window !== "undefined" && window.location.hostname
      ? window.location.hostname
      : "127.0.0.1";
  const isTwitchEmbedSupported =
    typeof window === "undefined"
      ? true
      : window.location.protocol === "https:" ||
        host === "localhost" ||
        host === "127.0.0.1";

  const renderPlayer = () => {
    if (video.embed_kind === "youtube") {
      return (
        <iframe
          key={video.video_key}
          src={`https://www.youtube.com/embed/${encodeURIComponent(video.embed_target)}?autoplay=1&rel=0`}
          title={video.title}
          className="w-full h-full border-0"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
        />
      );
    }
    if (video.embed_kind === "twitch_stream" || video.embed_kind === "twitch_clip") {
      if (!isTwitchEmbedSupported && !forceTwitchEmbed) {
        const directUrl =
          video.watch_url ||
          (video.embed_kind === "twitch_stream"
            ? `https://www.twitch.tv/${encodeURIComponent(video.embed_target)}`
            : `https://clips.twitch.tv/${encodeURIComponent(video.embed_target)}`);
        return (
          <div className="relative w-full h-full flex flex-col items-center justify-center p-6 text-center bg-slate-950 overflow-hidden">
            {video.thumbnail_url && (
              <img
                src={video.thumbnail_url}
                alt={video.title}
                className="absolute inset-0 w-full h-full object-cover opacity-30 blur-[2px] scale-105"
              />
            )}
            <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/75 to-slate-950/60" />
            <div className="relative z-10 max-w-lg space-y-3">
              <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-violet-500/20 border border-violet-400/45 text-violet-200 text-[11px] font-bold">
                <Radio className="w-3.5 h-3.5" />
                {video.is_live ? "Twitch Live Stream" : "Twitch Clip"}
                {video.viewer_count != null ? ` · ${video.viewer_count.toLocaleString()} ${video.is_live ? "viewers" : "views"}` : ""}
              </div>
              <h3 className="text-base sm:text-lg font-extrabold text-white leading-snug">
                {video.title}
              </h3>
              <p className="text-xs text-slate-300 leading-relaxed">
                Twitch blocks embedded players on HTTP LAN IPs (<code className="text-violet-300">{host}</code>).
                Inline playback works on <code className="text-slate-200">localhost</code> / <code className="text-slate-200">127.0.0.1</code>, or open directly on Twitch.
              </p>
              <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
                <a
                  href={directUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-violet-600 hover:bg-violet-500 text-white text-xs font-bold shadow-lg"
                >
                  {video.is_live ? "Watch Live on Twitch" : "Watch Clip on Twitch"}
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
                <button
                  type="button"
                  onClick={() => setForceTwitchEmbed(true)}
                  className="px-3 py-2 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-700 text-slate-300 text-xs font-semibold"
                >
                  Try Embed Anyway
                </button>
              </div>
            </div>
          </div>
        );
      }
      if (video.embed_kind === "twitch_stream") {
        return (
          <iframe
            key={video.video_key}
            src={`https://player.twitch.tv/?channel=${encodeURIComponent(video.embed_target)}&parent=${encodeURIComponent(host)}&autoplay=true`}
            title={video.title}
            className="w-full h-full border-0"
            allowFullScreen
          />
        );
      }
      return (
        <iframe
          key={video.video_key}
          src={`https://clips.twitch.tv/embed?clip=${encodeURIComponent(video.embed_target)}&parent=${encodeURIComponent(host)}&autoplay=true`}
          title={video.title}
          className="w-full h-full border-0"
          allowFullScreen
        />
      );
    }
    const directSrc =
      video.embed_kind === "hls" && hlsFallbackMp4
        ? video.fallback_mp4_url
        : video.embed_kind === "mp4"
        ? video.embed_target || video.fallback_mp4_url
        : undefined;

    return (
      <video
        ref={videoElRef}
        key={`${video.video_key}-${hlsFallbackMp4 ? "mp4" : "hls"}`}
        src={directSrc}
        poster={video.thumbnail_url || undefined}
        controls
        autoPlay
        playsInline
        className="w-full h-full bg-black object-contain"
      />
    );
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        className="w-full max-w-5xl bg-[#0b1120] border border-amber-500/35 rounded-2xl overflow-hidden shadow-2xl flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="aspect-video w-full bg-black relative">
          {renderPlayer()}
          <button
            type="button"
            onClick={onClose}
            aria-label="Close video theater"
            className="absolute top-3 right-3 p-2 rounded-full bg-slate-950/85 border border-slate-700 text-slate-200 hover:text-amber-300 transition shadow"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 flex flex-wrap items-center justify-between gap-3 bg-[#0d1424] border-t border-slate-800 text-xs">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              {video.is_live && (
                <span className="px-2 py-0.5 rounded bg-rose-500/20 border border-rose-500/45 text-rose-200 text-[10px] font-bold inline-flex items-center gap-1">
                  <Radio className="w-3 h-3" /> LIVE
                  {video.viewer_count != null ? ` · ${video.viewer_count.toLocaleString()} viewers` : ""}
                </span>
              )}
              <span className="text-[11px] font-semibold text-amber-300">
                {video.channel_name || video.source}
              </span>
              {video.published_at && (
                <span className="text-[11px] text-slate-500">{video.published_at.slice(0, 10)}</span>
              )}
              {video.matched_status && (
                <button
                  type="button"
                  onClick={() => {
                    if (onOpenMatchedGame) {
                      onClose();
                      onOpenMatchedGame(video);
                    }
                  }}
                  className={`px-2 py-0.5 rounded border text-[10.5px] font-semibold inline-flex items-center gap-1 ${
                    MATCH_BADGE_STYLE[video.matched_status] ||
                    "bg-slate-800 border-slate-700 text-slate-200"
                  }`}
                >
                  <Gamepad2 className="w-3 h-3" />
                  {MATCH_LABEL[video.matched_status] || video.matched_status}:{" "}
                  {video.matched_game_title}
                </button>
              )}
            </div>
            <h3 className="text-sm font-bold text-slate-100 leading-snug">{video.title}</h3>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {onToggleWatchLater && (
              <button
                type="button"
                onClick={() => onToggleWatchLater(video)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-semibold transition ${
                  video.in_watch_later
                    ? "bg-amber-500 text-slate-950 border-amber-400"
                    : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
              >
                <Bookmark className="w-3.5 h-3.5" />
                {video.in_watch_later ? "Saved in Watch Later" : "Watch Later"}
              </button>
            )}
            {video.watch_url && (
              <a
                href={video.watch_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
              >
                Open Source <ExternalLink className="w-3.5 h-3.5" />
              </a>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
