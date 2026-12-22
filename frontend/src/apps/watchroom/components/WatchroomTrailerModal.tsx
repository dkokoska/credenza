import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ExternalLink,
  GripHorizontal,
  Maximize2,
  Minimize2,
  MonitorPlay,
  Tv,
  X,
} from "lucide-react";
import { pingCompanionDock, sendVideoToCompanionDock } from "../../../core/desk/deskVideoBridge";
import { serviceBadgeCls, serviceLabel } from "../api";
import type { TrailerItem, TvDeviceItem } from "../types";

interface Props {
  trailer: TrailerItem;
  activeTv: TvDeviceItem | null;
  onPlayOnTv: (t: TrailerItem) => void;
  onClose: () => void;
}

const DEFAULT_WIDE_W = 720;
const DEFAULT_COMPACT_W = 460;

function clampPos(x: number, y: number, width: number): { x: number; y: number } {
  if (typeof window === "undefined") return { x, y };
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const effW = Math.min(width, Math.max(300, vw - 16));
  const maxX = Math.max(8, vw - effW - 8);
  const maxY = Math.max(8, vh - 120);
  return {
    x: Math.max(8, Math.min(maxX, x)),
    y: Math.max(8, Math.min(maxY, y)),
  };
}

export const WatchroomTrailerModal: React.FC<Props> = ({
  trailer,
  activeTv,
  onPlayOnTv,
  onClose,
}) => {
  const [compact, setCompact] = useState(false);
  const [pos, setPos] = useState<{ x: number; y: number }>(() => {
    if (typeof window === "undefined") return { x: 80, y: 80 };
    const w = Math.min(DEFAULT_WIDE_W, window.innerWidth - 32);
    return clampPos(window.innerWidth - w - 28, Math.max(68, Math.round((window.innerHeight - 480) / 2)), w);
  });
  const [isDragging, setIsDragging] = useState(false);
  const [dockNotice, setDockNotice] = useState<string | null>(null);
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null);

  const modalW = compact ? DEFAULT_COMPACT_W : DEFAULT_WIDE_W;

  useEffect(() => {
    pingCompanionDock();
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    const onResize = () => {
      setPos((prev) => clampPos(prev.x, prev.y, modalW));
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", onResize);
    };
  }, [onClose, modalW]);

  useEffect(() => {
    setPos((prev) => clampPos(prev.x, prev.y, modalW));
  }, [modalW]);

  const handlePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if ((e.target as HTMLElement).closest("button, a")) return;
      e.preventDefault();
      dragRef.current = { startX: e.clientX, startY: e.clientY, origX: pos.x, origY: pos.y };
      setIsDragging(true);
    },
    [pos.x, pos.y]
  );

  useEffect(() => {
    if (!isDragging) return;
    const onMove = (e: PointerEvent) => {
      if (!dragRef.current) return;
      const dx = e.clientX - dragRef.current.startX;
      const dy = e.clientY - dragRef.current.startY;
      setPos(clampPos(dragRef.current.origX + dx, dragRef.current.origY + dy, modalW));
    };
    const onUp = () => {
      dragRef.current = null;
      setIsDragging(false);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [isDragging, modalW]);

  const handlePlayInDock = () => {
    const watchUrl = trailer.video_url || `https://www.youtube.com/watch?v=${trailer.video_id}`;
    const result = sendVideoToCompanionDock({
      url: watchUrl,
      title: trailer.title,
      channel_name: trailer.channel_name,
      source: "youtube",
      thumbnail_url: trailer.thumbnail_url ?? null,
    });
    if (result === "blocked") {
      setDockNotice("Popup blocked — allow popups for Credenza to open Companion Dock.");
      return;
    }
    setDockNotice(result === "sent" ? "Sent to Companion Dock" : "Opened Companion Dock");
    window.setTimeout(() => onClose(), 180);
  };

  return (
    <div
      style={{ left: `${pos.x}px`, top: `${pos.y}px` }}
      className={`fixed z-50 ${
        compact ? "w-[min(90vw,460px)]" : "w-[min(92vw,720px)]"
      } rounded-xl bg-[#0d1424] border border-violet-500/45 shadow-2xl shadow-black/75 overflow-hidden select-none`}
      role="dialog"
      aria-label={trailer.title}
    >
      {/* Draggable header bar */}
      <div
        onPointerDown={handlePointerDown}
        className={`flex items-center justify-between gap-2 px-3 py-2 bg-slate-950/90 border-b border-slate-800 ${
          isDragging ? "cursor-grabbing" : "cursor-grab"
        }`}
      >
        <div className="flex items-center gap-2 min-w-0">
          <GripHorizontal className="w-4 h-4 text-slate-500 shrink-0" />
          <span
            className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold shrink-0 ${serviceBadgeCls(
              trailer.service
            )}`}
          >
            {trailer.service === "all" ? trailer.channel_name : serviceLabel(trailer.service)}
          </span>
          <span className="text-xs font-semibold text-slate-100 truncate" title={trailer.title}>
            {trailer.title}
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setCompact((v) => !v)}
            title={compact ? "Expand popout" : "Compact popout"}
            className="p-1 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition"
          >
            {compact ? <Maximize2 className="w-3.5 h-3.5" /> : <Minimize2 className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            title="Close (Esc)"
            className="p-1 rounded-md text-slate-400 hover:text-rose-300 hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* 16:9 player with iframe drag shield while dragging */}
      <div className={`aspect-video w-full bg-black relative ${isDragging ? "pointer-events-none" : ""}`}>
        <iframe
          title={trailer.title}
          src={`https://www.youtube.com/embed/${trailer.video_id}?autoplay=1`}
          className="w-full h-full"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
        />
        {isDragging && <div className="absolute inset-0 z-10 bg-transparent" />}
      </div>

      {/* Footer action bar */}
      <div className="px-3 py-2 bg-slate-950/85 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={handlePlayInDock}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/45 text-violet-200 font-semibold transition"
          >
            <MonitorPlay className="w-3.5 h-3.5" />
            Play in Dock
          </button>
          <button
            type="button"
            onClick={() => onPlayOnTv(trailer)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold transition"
          >
            <Tv className="w-3.5 h-3.5" />
            {activeTv ? `Send to ${activeTv.name}` : "Send to TV"}
          </button>
          {dockNotice && <span className="text-[10.5px] text-amber-300">{dockNotice}</span>}
        </div>

        <a
          href={trailer.video_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 text-[11px] transition"
        >
          YouTube
          <ExternalLink className="w-3 h-3" />
        </a>
      </div>
    </div>
  );
};
