import React from "react";
import { EyeOff, Play, Sparkles } from "lucide-react";
import { photoThumbUrl } from "../api";
import type { PhotoMemoryCard } from "../types";

interface Props {
  memories: PhotoMemoryCard[];
  onPlayMemory: (memory: PhotoMemoryCard) => void;
  onHideStrip: () => void;
}

const BADGE_COLORS: Record<string, string> = {
  on_this_day: "bg-amber-400 text-slate-950",
  year_best: "bg-rose-400 text-slate-950",
  trip: "bg-cyan-400 text-slate-950",
  person: "bg-emerald-400 text-slate-950",
  favorites: "bg-rose-500 text-white",
  place: "bg-sky-400 text-slate-950",
};

/** Horizontal curated Memories highlight cards strip at top of Timeline. */
export const PhotoMemoriesStrip: React.FC<Props> = ({
  memories,
  onPlayMemory,
  onHideStrip,
}) => {
  if (!memories.length) return null;

  return (
    <section className="shrink-0 space-y-1.5">
      <div className="flex items-center justify-between px-0.5 text-[11px]">
        <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-amber-300/90">
          <Sparkles className="w-3.5 h-3.5" />
          <span>Memories</span>
        </div>
        <button
          type="button"
          onClick={onHideStrip}
          className="inline-flex items-center gap-1 text-slate-400 hover:text-slate-200 transition text-[10.5px]"
          title="Hide Memories strip"
        >
          <EyeOff className="w-3 h-3" />
          Hide
        </button>
      </div>

      <div className="flex gap-2.5 overflow-x-auto pb-1">
        {memories.map((mem) => {
          const badgeCls = BADGE_COLORS[mem.kind] || "bg-amber-400 text-slate-950";
          return (
            <button
              key={mem.id}
              type="button"
              onClick={() => onPlayMemory(mem)}
              className="group relative h-[116px] w-[204px] shrink-0 rounded-xl overflow-hidden border border-slate-800 bg-slate-950 text-left hover:border-amber-400/65 transition shadow-md"
            >
              {mem.cover_photo_id != null ? (
                <img
                  src={photoThumbUrl(mem.cover_photo_id, "sm", mem.cover_thumb_version)}
                  alt={mem.title}
                  className="w-full h-full object-cover group-hover:scale-105 transition duration-500"
                />
              ) : (
                <div className="w-full h-full bg-slate-900" />
              )}

              <div className="absolute inset-0 bg-gradient-to-t from-black/90 via-black/35 to-black/15" />

              <div className="absolute top-2 left-2 right-2 flex items-center justify-between gap-1">
                <span className={`px-1.5 py-0.5 rounded text-[9px] font-black uppercase tracking-wide ${badgeCls}`}>
                  {mem.badge}
                </span>
                <span className="w-6 h-6 rounded-full bg-slate-950/75 border border-slate-600/80 text-white flex items-center justify-center opacity-85 group-hover:opacity-100 group-hover:bg-amber-400 group-hover:text-slate-950 group-hover:border-amber-300 transition">
                  <Play className="w-3 h-3 fill-current ml-0.5" />
                </span>
              </div>

              <div className="absolute bottom-2 left-2.5 right-2.5">
                <div className="text-xs font-bold text-white truncate drop-shadow">
                  {mem.title}
                </div>
                <div className="flex items-center justify-between gap-1 text-[10px] text-slate-300 tabular-nums">
                  <span className="truncate">{mem.subtitle}</span>
                  <span className="text-amber-300/90 font-semibold shrink-0">{mem.count}</span>
                </div>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
};
