import React from "react";
import { Ban, Sparkles, Star } from "lucide-react";

export type DraftTag = "" | "target" | "sleeper" | "avoid";

interface Props {
  tag?: string | null;
  onChangeTag: (nextTag: DraftTag) => void;
  showLabels?: boolean;
}

export const TagPillButton: React.FC<Props> = ({
  tag,
  onChangeTag,
  showLabels = false,
}) => {
  const cur = (tag || "").toLowerCase();

  const toggle = (target: Exclude<DraftTag, "">, e: React.MouseEvent) => {
    e.stopPropagation();
    onChangeTag(cur === target ? "" : target);
  };

  return (
    <div
      className="inline-flex items-center gap-0.5 rounded-md bg-slate-950/80 border border-slate-800 p-0.5"
      onClick={(e) => e.stopPropagation()}
    >
      <button
        type="button"
        onClick={(e) => toggle("target", e)}
        title={cur === "target" ? "Remove Target tag" : "Tag as Target (Scratch Pad)"}
        className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold transition ${
          cur === "target"
            ? "bg-amber-500/25 text-amber-300"
            : "text-slate-500 hover:text-amber-300"
        }`}
      >
        <Star className="w-3 h-3" fill={cur === "target" ? "currentColor" : "none"} />
        {showLabels && <span>Target</span>}
      </button>

      <button
        type="button"
        onClick={(e) => toggle("sleeper", e)}
        title={cur === "sleeper" ? "Remove Sleeper tag" : "Tag as Sleeper (Scratch Pad)"}
        className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold transition ${
          cur === "sleeper"
            ? "bg-cyan-500/25 text-cyan-300"
            : "text-slate-500 hover:text-cyan-300"
        }`}
      >
        <Sparkles className="w-2.5 h-2.5" />
        <span>{showLabels ? "Sleeper" : "S"}</span>
      </button>

      <button
        type="button"
        onClick={(e) => toggle("avoid", e)}
        title={cur === "avoid" ? "Remove Avoid tag" : "Tag as Avoid / Fade (Scratch Pad)"}
        className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold transition ${
          cur === "avoid"
            ? "bg-rose-500/25 text-rose-300"
            : "text-slate-500 hover:text-rose-300"
        }`}
      >
        <Ban className="w-2.5 h-2.5" />
        <span>{showLabels ? "Avoid" : "A"}</span>
      </button>
    </div>
  );
};
