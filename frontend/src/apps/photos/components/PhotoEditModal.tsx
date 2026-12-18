import React, { useEffect, useState } from "react";
import { Sliders, Sparkles, X } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import type { PhotoItem } from "../types";
import { DarkroomStudioView } from "./DarkroomStudioView";
import { PhotoAiLabView } from "./PhotoAiLabView";

export type EditModalMode = "adjust" | "ai-lab";

interface Props {
  open: boolean;
  initialMode: EditModalMode;
  item: PhotoItem | null;
  selectedIds: Set<number>;
  onClose: () => void;
  onUpdated: (item: PhotoItem) => void;
  onCreatedDerivative: (item: PhotoItem) => void;
  onOpenLightbox: (id: number) => void;
}

/** Unified contextual Darkroom Adjust + AI Lab editor launched from a photo or toolbar. */
export const PhotoEditModal: React.FC<Props> = ({
  open,
  initialMode,
  item,
  selectedIds,
  onClose,
  onUpdated,
  onCreatedDerivative,
  onOpenLightbox,
}) => {
  const [mode, setMode] = useState<EditModalMode>(initialMode);

  useEffect(() => {
    if (open) setMode(initialMode);
  }, [open, initialMode]);

  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      const tgt = ev.target as HTMLElement | null;
      if (tgt && (tgt.tagName === "INPUT" || tgt.tagName === "TEXTAREA" || tgt.tagName === "SELECT")) {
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
    <div className="fixed inset-0 z-50 bg-slate-950/95 backdrop-blur-md flex flex-col p-3 lg:p-4 gap-3">
      <FolderTabShell
        accent="amber"
        ariaLabel="Darkroom Editor Modes"
        activeTab={mode}
        onTabChange={(id) => setMode(id as EditModalMode)}
        tabs={[
          {
            id: "adjust",
            label: "Adjust (Studio)",
            icon: <Sliders className="w-3.5 h-3.5" />,
          },
          {
            id: "ai-lab",
            label: "AI Lab",
            icon: <Sparkles className="w-3.5 h-3.5" />,
          },
        ]}
        rightSlot={
          <div className="flex items-center gap-3">
            {item && (
              <span className="hidden sm:inline text-[11px] text-slate-400 truncate max-w-[260px]">
                <strong className="text-slate-200">{item.filename}</strong> · {item.captured_date}
              </span>
            )}
            <button
              type="button"
              onClick={onClose}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 text-slate-200 hover:text-white text-xs font-semibold"
              title="Close editor (Esc)"
            >
              <X className="w-3.5 h-3.5" />
              Done
            </button>
          </div>
        }
      />

      <div className="flex-1 min-h-0 flex flex-col">
        {mode === "adjust" ? (
          <DarkroomStudioView
            item={item}
            onUpdated={onUpdated}
            onCreatedDerivative={onCreatedDerivative}
            onOpenAiLab={() => setMode("ai-lab")}
          />
        ) : (
          <PhotoAiLabView
            item={item}
            selectedIds={selectedIds}
            onUpdated={onUpdated}
            onCreated={onCreatedDerivative}
            onOpenLightbox={onOpenLightbox}
          />
        )}
      </div>
    </div>
  );
};
