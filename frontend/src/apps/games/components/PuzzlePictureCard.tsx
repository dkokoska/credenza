import React, { useEffect, useState } from "react";
import { Camera, ChevronDown, ChevronUp, Maximize2, X } from "lucide-react";

interface Props {
  imageUrl?: string | null;
  caption?: string | null;
  subject?: string | null;
}

export const PuzzlePictureCard: React.FC<Props> = ({ imageUrl, caption, subject }) => {
  const [collapsed, setCollapsed] = useState(false);
  const [zoomOpen, setZoomOpen] = useState(false);

  useEffect(() => {
    setCollapsed(false);
    setZoomOpen(false);
  }, [imageUrl]);

  useEffect(() => {
    if (!zoomOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomOpen]);

  if (!imageUrl) return null;

  return (
    <>
      <div className="bg-[#0d1424] border border-cyan-500/35 rounded-2xl overflow-hidden">
        <div className="px-3 py-2 border-b border-slate-800 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0 text-xs">
            <Camera className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
            <span className="font-bold text-cyan-200">Picture Clue</span>
            {caption && subject && (
              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] font-semibold truncate">
                {subject}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() => setZoomOpen(true)}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
              title="Zoom photo"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
              title={collapsed ? "Show photo" : "Minimize photo"}
            >
              {collapsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>

        {!collapsed && (
          <div className="p-3 flex flex-col sm:flex-row items-center gap-3">
            <button
              type="button"
              onClick={() => setZoomOpen(true)}
              className="relative group rounded-xl overflow-hidden border border-slate-700 bg-slate-950 shrink-0"
            >
              <img
                src={imageUrl}
                alt={caption || subject || "Puzzle picture clue"}
                className="max-h-48 sm:max-h-40 w-auto object-contain mx-auto"
              />
            </button>
            <div className="text-xs text-slate-300 space-y-1 text-center sm:text-left">
              {caption ? (
                <>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                    Pictured Subject
                  </div>
                  <div className="text-sm font-bold text-slate-100">{caption}</div>
                </>
              ) : (
                <>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400">
                    Mystery Photo
                  </div>
                  <div className="text-xs text-slate-300">
                    Look closely — details from this picture appear in the{" "}
                    <span className="font-semibold text-cyan-200">📷</span> clues! Caption unlocks when solved.
                  </div>
                </>
              )}
            </div>
          </div>
        )}
      </div>

      {zoomOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm"
          onClick={() => setZoomOpen(false)}
        >
          <div
            className="relative max-w-2xl w-full bg-[#0d1424] border border-slate-700 rounded-2xl p-3 space-y-2"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between text-xs text-slate-200 px-1">
              <span className="font-bold">{caption || `Picture Clue${subject ? ` · ${subject}` : ""}`}</span>
              <button
                type="button"
                onClick={() => setZoomOpen(false)}
                className="p-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <img
              src={imageUrl}
              alt={caption || subject || "Puzzle picture clue"}
              className="max-h-[75vh] w-auto mx-auto rounded-xl object-contain"
            />
          </div>
        </div>
      )}
    </>
  );
};
