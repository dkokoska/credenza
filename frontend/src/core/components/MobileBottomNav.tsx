import React, { useEffect, useState } from "react";
import { Inbox, LayoutGrid, ShoppingCart, Sparkles } from "lucide-react";
import type { AppManifest } from "../types";
import { CredenzaLogo } from "./CredenzaLogo";

interface Props {
  apps: AppManifest[];
  activeAppId: string;
  activeTab: string;
  isBriefingActive: boolean;
  isSystemActive: boolean;
  onNavigateHash: (hash: string) => void;
}

export const MobileBottomNav: React.FC<Props> = ({
  apps,
  activeAppId,
  activeTab,
  isBriefingActive,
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

  const chefApp = apps.find((a) => a.id === "chef");
  const slot2App = chefApp ? null : apps[0] ?? null;
  const slot3App = chefApp ? null : apps[1] ?? apps[0] ?? null;

  const isSlot2Active = chefApp
    ? !isBriefingActive && !isSystemActive && activeAppId === "chef" && activeTab === "plan"
    : Boolean(slot2App && !isBriefingActive && !isSystemActive && activeAppId === slot2App.id);

  const isSlot3Active = chefApp
    ? !isBriefingActive && !isSystemActive && activeAppId === "chef" && activeTab === "groceries"
    : Boolean(slot3App && !isBriefingActive && !isSystemActive && activeAppId === slot3App.id);

  return (
    <nav
      aria-label="Mobile quick navigation"
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-[#0d1424]/95 backdrop-blur-md border-t border-slate-800/90 shadow-[0_-8px_24px_rgba(0,0,0,0.45)]"
    >
      <div className="grid grid-cols-5 h-14">
        <button
          type="button"
          onClick={() => onNavigateHash("#/")}
          className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
            isBriefingActive ? "text-[#e5c17b]" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <CredenzaLogo size={18} />
          <span>Front Page</span>
        </button>

        {chefApp ? (
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/plan")}
            className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
              isSlot2Active ? "text-orange-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Inbox className="w-[18px] h-[18px]" />
            <span>Hopper</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={() => slot2App && onNavigateHash(slot2App.defaultHash)}
            className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
              isSlot2Active ? "text-cyan-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <span className="w-[18px] h-[18px] flex items-center justify-center">{slot2App?.icon}</span>
            <span className="truncate max-w-[60px]">{slot2App?.name ?? "Home"}</span>
          </button>
        )}

        {chefApp ? (
          <button
            type="button"
            onClick={() => onNavigateHash("#/chef/groceries")}
            className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
              isSlot3Active ? "text-emerald-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <ShoppingCart className="w-[18px] h-[18px]" />
            <span>Groceries</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={() => slot3App && onNavigateHash(slot3App.defaultHash)}
            className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
              isSlot3Active ? "text-cyan-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <span className="w-[18px] h-[18px] flex items-center justify-center">{slot3App?.icon}</span>
            <span className="truncate max-w-[60px]">{slot3App?.name ?? "Explore"}</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => window.dispatchEvent(new CustomEvent("metis:toggle-drawer"))}
          className={`relative flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
            metisOpen ? "text-violet-300" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <span className="relative">
            <Sparkles className="w-[18px] h-[18px]" />
            {unreadCount > 0 && (
              <span className="absolute -top-1.5 -right-2 min-w-[14px] h-[14px] px-1 rounded-full bg-cyan-500 text-slate-950 text-[9px] font-bold flex items-center justify-center leading-none">
                {unreadCount > 9 ? "9+" : unreadCount}
              </span>
            )}
          </span>
          <span>Metis</span>
        </button>

        <button
          type="button"
          onClick={() => window.dispatchEvent(new CustomEvent("credenza:toggle-mobile-drawer"))}
          className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition touch-manipulation active:scale-95 ${
            isSystemActive ? "text-cyan-300" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <LayoutGrid className="w-[18px] h-[18px]" />
          <span>Apps</span>
        </button>
      </div>
    </nav>
  );
};
