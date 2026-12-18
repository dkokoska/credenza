import React, { useEffect } from "react";
import { Upload, X } from "lucide-react";
import type { PhotoAlbum, PhotoLibraryStats } from "../types";
import { PhotoImportDropView } from "./PhotoImportDropView";

interface Props {
  open: boolean;
  stats: PhotoLibraryStats | null;
  albums: PhotoAlbum[];
  onClose: () => void;
  onImported: () => void;
}

/** Modal wrapper around Darkroom's vault path, Takeout ZIP/dir importer, and Phone QR Drop. */
export const PhotoImportModal: React.FC<Props> = ({
  open,
  stats,
  albums,
  onClose,
  onImported,
}) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      const tgt = ev.target as HTMLElement | null;
      if (tgt && (tgt.tagName === "INPUT" || tgt.tagName === "TEXTAREA")) {
        if (ev.key === "Escape") tgt.blur();
        return;
      }
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/90 backdrop-blur-sm flex items-center justify-center p-3 lg:p-6">
      <div className="w-full max-w-5xl max-h-[90vh] flex flex-col rounded-2xl border border-slate-700/90 bg-[#0b1120] shadow-2xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 bg-[#0d1424] flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-300">
            <Upload className="w-4 h-4" />
            <span>Import &amp; Phone Wi-Fi Drop</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-white text-xs font-semibold"
          >
            <X className="w-3.5 h-3.5" />
            Close
          </button>
        </div>
        <div className="flex-1 min-h-0 flex flex-col p-4 overflow-hidden">
          <PhotoImportDropView
            stats={stats}
            albums={albums}
            onImported={onImported}
          />
        </div>
      </div>
    </div>
  );
};
