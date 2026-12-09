import React, { useEffect, useRef, useState } from "react";
import { Bookmark, BookmarkCheck, ChevronDown, Loader2, X } from "lucide-react";
import type { PreBuyItem, PreBuyStage } from "../types";

interface Props {
  symbol: string;
  item?: PreBuyItem;
  onStage: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemove: (symbol: string) => Promise<void> | void;
  compact?: boolean;
}

const STAGE_OPTIONS: Array<{
  id: PreBuyStage;
  shortLabel: string;
  label: string;
  pillCls: string;
  dotCls: string;
}> = [
  {
    id: "ready",
    shortLabel: "Ready",
    label: "Ready to Buy",
    pillCls: "bg-emerald-500/20 border-emerald-500/45 text-emerald-300 hover:bg-emerald-500/30",
    dotCls: "bg-emerald-400",
  },
  {
    id: "pullback",
    shortLabel: "Pullback",
    label: "Pullback Watch",
    pillCls: "bg-amber-500/20 border-amber-500/45 text-amber-300 hover:bg-amber-500/30",
    dotCls: "bg-amber-400",
  },
  {
    id: "researching",
    shortLabel: "Research",
    label: "Researching",
    pillCls: "bg-cyan-500/20 border-cyan-500/45 text-cyan-300 hover:bg-cyan-500/30",
    dotCls: "bg-cyan-400",
  },
];

export const PreBuyPillButton: React.FC<Props> = ({
  symbol,
  item,
  onStage,
  onRemove,
  compact = false,
}) => {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [menuPos, setMenuPos] = useState<{ top: number; left: number; openUp: boolean } | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    const onScrollOrResize = () => setOpen(false);
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScrollOrResize, true);
    window.addEventListener("resize", onScrollOrResize);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScrollOrResize, true);
      window.removeEventListener("resize", onScrollOrResize);
    };
  }, [open]);

  const toggleMenu = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (open) {
      setOpen(false);
      return;
    }
    const rect = wrapRef.current?.getBoundingClientRect();
    if (rect) {
      const menuW = 176;
      const openUp = window.innerHeight - rect.bottom < 190 && rect.top > 190;
      const left = Math.max(8, Math.min(rect.left, window.innerWidth - menuW - 8));
      const top = openUp ? rect.top - 4 : rect.bottom + 4;
      setMenuPos({ top, left, openUp });
    }
    setOpen(true);
  };

  const activeMeta = item
    ? STAGE_OPTIONS.find((s) => s.id === item.stage) ?? STAGE_OPTIONS[0]
    : null;

  const handleChooseStage = async (e: React.MouseEvent, stage: PreBuyStage) => {
    e.stopPropagation();
    setBusy(true);
    setOpen(false);
    try {
      await onStage(symbol, stage);
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = async (e: React.MouseEvent) => {
    e.stopPropagation();
    setBusy(true);
    setOpen(false);
    try {
      await onRemove(symbol);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div ref={wrapRef} className="relative inline-flex" onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        disabled={busy}
        onClick={toggleMenu}
        title={
          item
            ? `Staged in Pre-Buy (${activeMeta?.label ?? item.stage})${
                item.in_buy_zone ? " • IN BUY ZONE" : ""
              }`
            : `Stage ${symbol} into Pre-Buy Pad`
        }
        className={`inline-flex items-center gap-1 rounded-md border font-semibold transition whitespace-nowrap disabled:opacity-50 ${
          compact ? "px-1.5 py-0.5 text-[10px]" : "px-2.5 py-1.5 text-xs"
        } ${
          activeMeta
            ? activeMeta.pillCls
            : "bg-slate-900/90 hover:bg-slate-800 border-slate-700 text-slate-300 hover:text-cyan-300"
        }`}
      >
        {busy ? (
          <Loader2 className={compact ? "w-3 h-3 animate-spin" : "w-3.5 h-3.5 animate-spin"} />
        ) : item ? (
          <BookmarkCheck className={compact ? "w-3 h-3" : "w-3.5 h-3.5"} />
        ) : (
          <Bookmark className={compact ? "w-3 h-3" : "w-3.5 h-3.5"} />
        )}

        {activeMeta ? (
          <span>{compact ? activeMeta.shortLabel : activeMeta.label}</span>
        ) : (
          <span>{compact ? "+Pre-Buy" : "+ Pre-Buy"}</span>
        )}

        {item?.in_buy_zone && (
          <span
            className="w-1.5 h-1.5 rounded-full bg-emerald-300 animate-pulse"
            title="In Buy Zone (current price <= target entry)"
          />
        )}
        {!compact && <ChevronDown className="w-3 h-3 opacity-75" />}
      </button>

      {open && menuPos && (
        <div
          style={{
            position: "fixed",
            top: menuPos.top,
            left: menuPos.left,
            transform: menuPos.openUp ? "translateY(-100%)" : undefined,
          }}
          className="z-[70] w-44 rounded-lg bg-[#0d1424] border border-slate-700 shadow-2xl p-1 space-y-0.5 text-xs"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-400 border-b border-slate-800 mb-0.5">
            Pre-Buy Stage ({symbol})
          </div>
          {STAGE_OPTIONS.map((opt) => {
            const active = item?.stage === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={(e) => void handleChooseStage(e, opt.id)}
                className={`w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded text-left transition ${
                  active
                    ? "bg-slate-800 text-slate-100 font-semibold"
                    : "text-slate-300 hover:bg-slate-800/70"
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  <span className={`w-2 h-2 rounded-full ${opt.dotCls}`} />
                  {opt.label}
                </span>
                {active && <span className="text-[10px] text-cyan-300">Active</span>}
              </button>
            );
          })}
          {item && (
            <button
              type="button"
              onClick={(e) => void handleRemove(e)}
              className="w-full flex items-center gap-2 px-2 py-1.5 rounded text-left text-rose-300 hover:bg-rose-500/15 border-t border-slate-800 mt-1 pt-1.5"
            >
              <X className="w-3 h-3" />
              Remove from Pre-Buy
            </button>
          )}
        </div>
      )}
    </div>
  );
};
