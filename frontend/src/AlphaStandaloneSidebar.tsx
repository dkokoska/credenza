import React, { useEffect, useState } from "react";
import {
  Bookmark,
  Bot,
  Briefcase,
  Compass,
  Flag,
  Gauge,
  GitCompare,
  GraduationCap,
  Home,
  LayoutDashboard,
  LayoutGrid,
  Lock,
  Menu,
  Newspaper,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Sparkles,
  Target,
  Wrench,
  X,
} from "lucide-react";

import { AlphaLogo } from "./core/components/AlphaLogo";

const SIDEBAR_COLLAPSED_KEY = "alpha_standalone_sidebar_collapsed";

export interface AlphaNavItem {
  id: string;
  label: string;
  hash: string;
  icon: React.ReactNode;
  section?: string;
}

export const ALPHA_NAV_ITEMS: AlphaNavItem[] = [
  { id: "home", label: "Home", hash: "#/home", icon: <Home className="w-4 h-4" />, section: "Own & Plan" },
  { id: "portfolio", label: "Portfolio", hash: "#/portfolio", icon: <Briefcase className="w-4 h-4" /> },
  { id: "prebuy", label: "Antechamber", hash: "#/prebuy", icon: <Bookmark className="w-4 h-4" /> },
  { id: "endgame", label: "Endgame", hash: "#/endgame", icon: <Flag className="w-4 h-4" /> },
  { id: "metis_portfolio", label: "Metis Portfolio", hash: "#/metis-portfolio", icon: <Sparkles className="w-4 h-4" /> },
  { id: "dashboard", label: "Screening Room", hash: "#/screening", icon: <LayoutDashboard className="w-4 h-4" />, section: "Research" },
  { id: "compare", label: "Comparison Tool", hash: "#/compare", icon: <GitCompare className="w-4 h-4" /> },
  { id: "pt_builder", label: "Target Lock", hash: "#/pt-builder", icon: <Target className="w-4 h-4" /> },
  { id: "academy", label: "Alpha Academy", hash: "#/academy", icon: <GraduationCap className="w-4 h-4" /> },
  { id: "markets", label: "Market Pulse", hash: "#/markets", icon: <Gauge className="w-4 h-4" />, section: "Markets & Intel" },
  { id: "heatmap", label: "S&P 500 Heatmap", hash: "#/heatmap", icon: <LayoutGrid className="w-4 h-4" /> },
  { id: "macro", label: "Macro Horizon", hash: "#/macro", icon: <Compass className="w-4 h-4" /> },
  { id: "news", label: "Media Coverage", hash: "#/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "stocks_agent", label: "Quant Agent", hash: "#/stocks/agent", icon: <Bot className="w-4 h-4" />, section: "Tools" },
  { id: "settings", label: "Scoring Settings", hash: "#/settings", icon: <Settings className="w-4 h-4" /> },
];

interface MetisSidebarStatus {
  open: boolean;
  liveStatus: string;
  wakeListening: boolean;
  unreadCount: number;
}

interface Props {
  activeTab: string;
  isSystemActive: boolean;
  alphaLocked?: boolean;
  alphaLockEnabled?: boolean;
  onLockAlpha?: () => void;
  onNavigateHash: (hash: string) => void;
}

export const AlphaStandaloneSidebar: React.FC<Props> = ({
  activeTab,
  isSystemActive,
  alphaLocked = false,
  alphaLockEnabled = false,
  onLockAlpha,
  onNavigateHash,
}) => {
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const [metisStatus, setMetisStatus] = useState<MetisSidebarStatus>({
    open: false,
    liveStatus: "idle",
    wakeListening: false,
    unreadCount: 0,
  });

  useEffect(() => {
    const onStatus = (ev: Event) => {
      const detail = (ev as CustomEvent<Partial<MetisSidebarStatus>>).detail;
      if (!detail) return;
      setMetisStatus({
        open: Boolean(detail.open),
        liveStatus: detail.liveStatus ?? "idle",
        wakeListening: Boolean(detail.wakeListening),
        unreadCount: Number(detail.unreadCount ?? 0),
      });
    };
    window.addEventListener("metis:status-update", onStatus);
    return () => window.removeEventListener("metis:status-update", onStatus);
  }, []);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_COLLAPSED_KEY, next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const navClick = (hash: string) => {
    onNavigateHash(hash);
    setMobileOpen(false);
  };

  const liveActive = metisStatus.liveStatus !== "idle";

  const renderNavContent = (isCompact: boolean) => (
    <div className="flex flex-col h-full">
      {/* Brand header */}
      <div className={`px-3 py-3 border-b border-slate-800/80 flex items-center ${isCompact ? "justify-center" : "justify-between"} gap-2`}>
        <button
          type="button"
          onClick={() => navClick("#/home")}
          className="flex items-center gap-2.5 min-w-0 text-left group"
          title="Alpha — Equity Research & Portfolio Terminal"
        >
          <AlphaLogo size={28} className="shrink-0" />
          {!isCompact && (
            <div className="min-w-0">
              <div className="text-sm font-extrabold tracking-tight text-slate-100 leading-none flex items-center gap-1.5">
                Alpha
                <span className="text-[9px] font-mono font-semibold px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-400/35">
                  STANDALONE
                </span>
              </div>
              <div className="text-[10px] text-slate-400 truncate mt-1">GARP &amp; Technical Terminal</div>
            </div>
          )}
        </button>

        {!isCompact && (
          <button
            type="button"
            onClick={toggleCollapsed}
            className="hidden md:inline-flex p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition"
            title="Collapse sidebar"
            aria-label="Collapse sidebar"
          >
            <PanelLeftClose className="w-4 h-4" />
          </button>
        )}
      </div>

      {isCompact && (
        <div className="hidden md:flex justify-center pt-2">
          <button
            type="button"
            onClick={toggleCollapsed}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition"
            title="Expand sidebar"
            aria-label="Expand sidebar"
          >
            <PanelLeftOpen className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Navigation items */}
      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-0.5" aria-label="Alpha navigation">
        {ALPHA_NAV_ITEMS.map((item) => {
          const isActive =
            !isSystemActive &&
            (activeTab === item.id ||
              (item.id === "markets" && activeTab === "sentiment") ||
              (item.id === "news" && activeTab === "youtube") ||
              (item.id === "dashboard" && (activeTab === "lists" || activeTab === "detail")));
          return (
            <React.Fragment key={item.id}>
              {item.section && !isCompact && (
                <div className="px-2.5 pt-3 pb-1 first:pt-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  {item.section}
                </div>
              )}
              <button
                type="button"
                onClick={() => navClick(item.hash)}
                title={item.label}
                className={`w-full flex items-center ${isCompact ? "justify-center px-2" : "px-2.5 gap-2.5"} py-2 rounded-lg text-[13px] font-medium text-left transition ${
                  isActive
                    ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/35"
                    : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent"
                }`}
              >
                <span className={`shrink-0 ${isActive ? "text-cyan-300" : "text-slate-400"}`}>{item.icon}</span>
                {!isCompact && <span className="truncate">{item.label}</span>}
              </button>
            </React.Fragment>
          );
        })}
      </nav>

      {/* Footer actions */}
      <div className="border-t border-slate-800/80 p-2 space-y-1">
        <button
          type="button"
          onClick={() => {
            window.dispatchEvent(new CustomEvent("metis:toggle-drawer"));
            setMobileOpen(false);
          }}
          title='Open Metis Investment Mentor (Ctrl+Space voice)'
          className={`w-full flex items-center ${isCompact ? "justify-center px-2" : "justify-between px-2.5"} py-2 rounded-lg text-[13px] font-medium transition ${
            metisStatus.open
              ? "bg-violet-500/15 text-violet-200 border border-violet-500/35"
              : "text-slate-300 hover:text-violet-200 hover:bg-violet-500/10 border border-transparent hover:border-violet-500/25"
          }`}
        >
          <span className="flex items-center gap-2.5 min-w-0">
            <span className={`shrink-0 ${liveActive ? "text-emerald-400" : metisStatus.wakeListening ? "text-cyan-400" : "text-violet-400"}`}>
              <Sparkles className="w-4 h-4" />
            </span>
            {!isCompact && <span className="truncate">Metis Mentor</span>}
          </span>
          {!isCompact && (
            <span className="flex items-center gap-1.5 shrink-0">
              <span
                className={`w-2 h-2 rounded-full ${
                  liveActive
                    ? "bg-emerald-400 animate-ping"
                    : metisStatus.wakeListening
                    ? "bg-cyan-400 animate-pulse"
                    : "bg-slate-600"
                }`}
              />
              {metisStatus.unreadCount > 0 && (
                <span className="px-1.5 py-0.5 rounded-full bg-amber-500 text-slate-950 text-[10px] font-black leading-none">
                  {metisStatus.unreadCount}
                </span>
              )}
            </span>
          )}
        </button>

        {alphaLockEnabled && !alphaLocked && onLockAlpha && (
          <button
            type="button"
            onClick={() => {
              onLockAlpha();
              setMobileOpen(false);
            }}
            title="Lock Alpha (PIN required)"
            className={`w-full flex items-center ${isCompact ? "justify-center px-2" : "px-2.5 gap-2.5"} py-1.5 rounded-lg text-[12px] font-medium text-amber-300 hover:bg-amber-500/15 border border-transparent hover:border-amber-500/30 transition`}
          >
            <Lock className="w-3.5 h-3.5 shrink-0" />
            {!isCompact && <span>Lock Alpha</span>}
          </button>
        )}

        <button
          type="button"
          onClick={() => navClick("#/system")}
          title="System, AI & Market Refresh Settings"
          className={`w-full flex items-center ${isCompact ? "justify-center px-2" : "px-2.5 gap-2.5"} py-2 rounded-lg text-[13px] font-medium transition ${
            isSystemActive
              ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/35"
              : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent"
          }`}
        >
          <Wrench className="w-4 h-4 shrink-0 text-slate-400" />
          {!isCompact && <span className="truncate">System Settings</span>}
        </button>

        {!isCompact && (
          <div className="px-2.5 pt-1 flex items-center justify-between text-[10px] font-mono text-slate-500">
            <div className="flex items-center gap-1">
              <span>{typeof __APP_VERSION__ !== "undefined" ? __APP_VERSION__ : "v1.0.0"}</span>
              <button
                type="button"
                onClick={() => window.dispatchEvent(new CustomEvent("alpha:open-quick-jump"))}
                title="Quick Jump (/ or Ctrl+J)"
                className="px-1 py-0.5 rounded bg-slate-900 border border-slate-800 hover:border-cyan-500/40 hover:text-cyan-300 text-[9.5px] leading-none transition"
              >
                /
              </button>
              <button
                type="button"
                onClick={() => window.dispatchEvent(new CustomEvent("alpha:open-shortcuts"))}
                title="Keyboard Shortcuts (?)"
                className="px-1 py-0.5 rounded bg-slate-900 border border-slate-800 hover:border-cyan-500/40 hover:text-cyan-300 text-[9.5px] leading-none transition"
              >
                ?
              </button>
            </div>
            <span className="inline-flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              :8085
            </span>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <>
      {/* Mobile top bar */}
      <div className="md:hidden shrink-0 sticky top-0 z-30 h-12 px-3 bg-[#0d1424]/95 backdrop-blur-md border-b border-slate-800/90 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="p-1.5 rounded-lg text-slate-300 hover:text-slate-100 hover:bg-slate-800/80 transition"
          aria-label="Open Alpha menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <button
          type="button"
          onClick={() => navClick("#/home")}
          className="flex items-center gap-2 min-w-0"
        >
          <AlphaLogo size={22} className="shrink-0" />
          <span className="text-sm font-extrabold tracking-tight text-slate-100">Alpha</span>
        </button>
        <button
          type="button"
          onClick={() => navClick("#/system")}
          className="p-1.5 rounded-lg text-slate-300 hover:text-cyan-300 hover:bg-slate-800/80 transition"
          aria-label="System Settings"
        >
          <Wrench className="w-4 h-4" />
        </button>
      </div>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-50 flex">
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 w-64 max-w-[82vw] h-full bg-[#0d1424] border-r border-slate-800 shadow-2xl">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="absolute top-3 right-3 p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
              aria-label="Close menu"
            >
              <X className="w-4 h-4" />
            </button>
            {renderNavContent(false)}
          </aside>
        </div>
      )}

      {/* Desktop sidebar */}
      <aside
        className={`hidden md:flex shrink-0 flex-col h-full bg-[#0d1424] border-r border-slate-800/90 transition-[width] duration-150 ${
          collapsed ? "w-16" : "w-56"
        }`}
      >
        {renderNavContent(collapsed)}
      </aside>
    </>
  );
};
