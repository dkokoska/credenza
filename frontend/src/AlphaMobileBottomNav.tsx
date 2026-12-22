import React, { useEffect, useState } from "react";
import { Briefcase, Gauge, Home, LayoutDashboard, Sparkles } from "lucide-react";

interface Props {
  activeTab: string;
  isSystemActive: boolean;
  onNavigateHash: (hash: string) => void;
}

export const AlphaMobileBottomNav: React.FC<Props> = ({
  activeTab,
  isSystemActive,
  onNavigateHash,
}) => {
  const [metisOpen, setMetisOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    const onStatus = (ev: Event) => {
      const detail = (ev as CustomEvent<{ open?: boolean; unreadCount?: number }>).detail;
      if (!detail) return;
      if (typeof detail.open === "boolean") setMetisOpen(detail.open);
      if (typeof detail.unreadCount === "number") setUnreadCount(detail.unreadCount);
    };
    window.addEventListener("metis:status-update", onStatus);
    return () => window.removeEventListener("metis:status-update", onStatus);
  }, []);

  const itemCls = (active: boolean) =>
    `flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
      active ? "text-cyan-300" : "text-slate-400 hover:text-slate-200"
    }`;

  return (
    <nav
      aria-label="Alpha mobile quick navigation"
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-[#0d1424]/95 backdrop-blur-md border-t border-slate-800/90 shadow-[0_-8px_24px_rgba(0,0,0,0.45)]"
    >
      <div className="grid grid-cols-5 h-14">
        <button type="button" onClick={() => onNavigateHash("#/home")} className={itemCls(!isSystemActive && activeTab === "home")}>
          <Home className="w-[18px] h-[18px]" />
          <span>Home</span>
        </button>
        <button type="button" onClick={() => onNavigateHash("#/portfolio")} className={itemCls(!isSystemActive && activeTab === "portfolio")}>
          <Briefcase className="w-[18px] h-[18px]" />
          <span>Portfolio</span>
        </button>
        <button
          type="button"
          onClick={() => onNavigateHash("#/screening")}
          className={itemCls(!isSystemActive && (activeTab === "dashboard" || activeTab === "lists" || activeTab === "detail"))}
        >
          <LayoutDashboard className="w-[18px] h-[18px]" />
          <span>Screen</span>
        </button>
        <button
          type="button"
          onClick={() => onNavigateHash("#/markets")}
          className={itemCls(!isSystemActive && (activeTab === "markets" || activeTab === "heatmap" || activeTab === "sentiment" || activeTab === "macro"))}
        >
          <Gauge className="w-[18px] h-[18px]" />
          <span>Markets</span>
        </button>
        <button
          type="button"
          onClick={() => window.dispatchEvent(new CustomEvent("metis:toggle-drawer"))}
          className={`relative flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
            metisOpen ? "text-violet-300" : "text-slate-400 hover:text-violet-200"
          }`}
        >
          <Sparkles className="w-[18px] h-[18px]" />
          <span>Metis</span>
          {unreadCount > 0 && (
            <span className="absolute top-1.5 right-3 min-w-[15px] h-[15px] px-1 rounded-full bg-amber-500 text-slate-950 text-[9px] font-black leading-[15px] text-center">
              {unreadCount}
            </span>
          )}
        </button>
      </div>
    </nav>
  );
};
