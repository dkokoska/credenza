import React, { useState } from "react";
import { Filter, MapPin, Shuffle, Tv, User, X } from "lucide-react";
import { faceThumbUrl, photoThumbUrl } from "../api";
import type { PhotoItem } from "../types";

export interface TimelineSpotlight {
  kind: "person" | "place";
  key: string;
  title: string;
  subtitle: string;
  count: number;
  personId?: number;
  faceId?: number | null;
  locationLabel?: string;
  previews: PhotoItem[];
}

interface Props {
  spotlight: TimelineSpotlight;
  shuffling: boolean;
  onOpenPhoto: (item: PhotoItem) => void;
  onApplyFilter: (spotlight: TimelineSpotlight) => void;
  onCast: (spotlight: TimelineSpotlight) => void;
  onShuffle: () => void;
  onDismiss: () => void;
}

export const PhotoSpotlightBanner: React.FC<Props> = ({
  spotlight,
  shuffling,
  onOpenPhoto,
  onApplyFilter,
  onCast,
  onShuffle,
  onDismiss,
}) => {
  const [avatarBroken, setAvatarBroken] = useState(false);
  const leadPreview = spotlight.previews[0] || null;

  return (
    <div className="rounded-xl border border-amber-500/30 bg-gradient-to-r from-[#11192e] via-[#141a2e] to-[#1d1527] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 shrink-0 shadow-lg shadow-black/20">
      {/* Left: Avatar / Cover + Label */}
      <button
        type="button"
        onClick={() => onApplyFilter(spotlight)}
        className="flex items-center gap-3 min-w-0 text-left group"
        title={`Filter Timeline to ${spotlight.title}`}
      >
        <div
          className={`w-12 h-12 shrink-0 overflow-hidden border-2 border-amber-400/70 bg-slate-900 flex items-center justify-center group-hover:scale-105 transition ${
            spotlight.kind === "person" ? "rounded-full" : "rounded-xl"
          }`}
        >
          {spotlight.kind === "person" && spotlight.faceId && !avatarBroken ? (
            <img
              src={faceThumbUrl(spotlight.faceId)}
              alt={spotlight.title}
              onError={() => setAvatarBroken(true)}
              className="w-full h-full object-cover"
            />
          ) : leadPreview ? (
            <img
              src={photoThumbUrl(leadPreview.id, "sm", leadPreview.thumb_version)}
              alt={spotlight.title}
              className="w-full h-full object-cover"
            />
          ) : spotlight.kind === "person" ? (
            <User className="w-5 h-5 text-amber-300" />
          ) : (
            <MapPin className="w-5 h-5 text-amber-300" />
          )}
        </div>

        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-amber-300">
            {spotlight.kind === "person" ? (
              <User className="w-3 h-3" />
            ) : (
              <MapPin className="w-3 h-3" />
            )}
            <span>{spotlight.subtitle}</span>
          </div>
          <div className="text-sm font-bold text-slate-100 truncate group-hover:text-amber-200 transition">
            {spotlight.title}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            {spotlight.count.toLocaleString()} photos
          </div>
        </div>
      </button>

      {/* Center: Preview Thumbnail Strip */}
      <div className="flex items-center gap-1.5 overflow-x-auto py-0.5">
        {spotlight.previews.slice(0, 5).map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => onOpenPhoto(p)}
            title={`${p.filename} (${p.captured_date})`}
            className="w-16 h-12 rounded-lg overflow-hidden border border-slate-700/80 hover:border-amber-400 bg-slate-950 shrink-0 transition group"
          >
            <img
              src={photoThumbUrl(p.id, "sm", p.thumb_version)}
              alt={p.filename}
              className="w-full h-full object-cover group-hover:scale-105 transition duration-200"
            />
          </button>
        ))}
      </div>

      {/* Right: Quick Actions */}
      <div className="flex items-center gap-1.5 text-xs shrink-0">
        <button
          type="button"
          onClick={() => onApplyFilter(spotlight)}
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold transition"
        >
          <Filter className="w-3.5 h-3.5" />
          View All
        </button>

        <button
          type="button"
          onClick={() => onCast(spotlight)}
          title={`Cast ${spotlight.title} to TV`}
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold transition"
        >
          <Tv className="w-3.5 h-3.5" />
          Cast
        </button>

        <button
          type="button"
          disabled={shuffling}
          onClick={onShuffle}
          title="Pop another random person or place"
          className="p-1.5 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-slate-300 hover:text-amber-300 disabled:opacity-50 transition"
        >
          <Shuffle className={`w-3.5 h-3.5 ${shuffling ? "animate-spin" : ""}`} />
        </button>

        <button
          type="button"
          onClick={onDismiss}
          title="Dismiss spotlight"
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
};
