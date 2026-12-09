import React, { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronsUpDown, Menu, PanelLeftClose, PanelLeftOpen, Tv, Wrench, X } from "lucide-react";

const SIDEBAR_COLLAPSED_KEY = "app_suite_sidebar_collapsed";
import { useWatchRoomTvDevices } from "../../apps/watchroom/tvStore";
import type { AppManifest } from "../types";

interface Props {
  apps: AppManifest[];
  activeApp: AppManifest;
  activeTab: string;
  isSystemActive: boolean;
  onNavigateHash: (hash: string) => void;
  onSwitchApp: (app: AppManifest) => void;
}

const WatchRoomSidebarTv: React.FC<{ onNavigateHash: (hash: string) => void }> = ({
  onNavigateHash,
}) => {
  const { devices, selectedDeviceId, selectDevice } = useWatchRoomTvDevices(true);

  return (
    <div className="mx-3 mt-1 p-2.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-1.5">
      <div className="flex items-center justify-between text-[11px]">
        <span className="inline-flex items-center gap-1.5 font-semibold text-slate-300">
          <Tv className="w-3.5 h-3.5 text-cyan-400" />
          <span>Active TV</span>
        </span>
        <button
          type="button"
          onClick={() => onNavigateHash("#/watchroom/tv")}
          className="text-[10px] font-medium text-cyan-300 hover:text-cyan-200"
        >
          Remote
        </button>
      </div>
      {devices.length > 0 ? (
        <select
          value={selectedDeviceId ?? ""}
          onChange={(e) => selectDevice(Number(e.target.value))}
          className="w-full px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-cyan-200 focus:outline-none focus:border-cyan-500"
        >
          {devices.map((d) => (
            <option key={d.id} value={d.id} className="bg-slate-900">
              {d.name} ({d.device_type === "googletv" ? "Google TV" : "Fire TV"})
            </option>
          ))}
        </select>
      ) : (
        <button
          type="button"
          onClick={() => onNavigateHash("#/watchroom/tv")}
          className="w-full px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-cyan-300 font-medium text-center"
        >
          Pair Fire / Google TV
        </button>
      )}
    </div>
  );
};

export const Sidebar: React.FC<Props> = ({
  apps,
  activeApp,
  activeTab,
  isSystemActive,
  onNavigateHash,
  onSwitchApp,
}) => {
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "true";
    } catch {
      return false;
    }
  });
  const switcherRef = useRef<HTMLDivElement>(null);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(next));
      } catch {
        // ignore storage failures
      }
      if (next) setSwitcherOpen(false);
      return next;
    });
  };

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (switcherRef.current && !switcherRef.current.contains(e.target as Node)) {
        setSwitcherOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSwitcherOpen(false);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        const target = e.target as HTMLElement | null;
        if (target?.isContentEditable) return;
        e.preventDefault();
        toggleCollapsed();
      }
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  const sortedApps = useMemo(
    () => [...apps].sort((a, b) => a.name.localeCompare(b.name)),
    [apps]
  );

  return (
    <>
      {/* Mobile top bar */}
      <header className="md:hidden sticky top-0 z-40 h-12 bg-[#0d1424] border-b border-slate-800 px-3 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <div
            className={`w-7 h-7 rounded-md bg-gradient-to-br ${activeApp.badgeCls} flex items-center justify-center font-bold shrink-0`}
          >
            {activeApp.icon}
          </div>
          <div className="min-w-0">
            <div className="text-xs font-bold tracking-tight text-slate-100 truncate">
              {isSystemActive ? "System Settings" : activeApp.name}
            </div>
            <div className="text-[10px] text-slate-400 truncate">
              {activeApp.navItems.find((n) => n.id === activeTab)?.label ?? activeApp.subtitle}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen((o) => !o)}
          aria-label={mobileOpen ? "Close menu" : "Open menu"}
          className="p-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:bg-slate-800 transition"
        >
          {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
        </button>
      </header>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative w-72 max-w-[85vw] h-full bg-[#0d1424] border-r border-slate-800 flex flex-col justify-between overflow-y-auto z-10">
            <div>
              <div className="h-12 px-3 border-b border-slate-800 flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Navigation
                </span>
                <button
                  type="button"
                  onClick={() => setMobileOpen(false)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="p-3 border-b border-slate-800 space-y-1">
                <div className="px-1 pb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Switch App ({sortedApps.length})
                </div>
                {sortedApps.map((app) => {
                  const isSelected = app.id === activeApp.id && !isSystemActive;
                  return (
                    <button
                      key={app.id}
                      type="button"
                      onClick={() => {
                        setMobileOpen(false);
                        onSwitchApp(app);
                      }}
                      className={`w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg text-left transition ${
                        isSelected
                          ? "bg-cyan-500/15 border border-cyan-500/35 text-slate-100"
                          : "hover:bg-slate-800/70 border border-transparent text-slate-300"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <div
                          className={`w-6 h-6 rounded-md bg-gradient-to-br ${app.badgeCls} flex items-center justify-center font-bold shrink-0`}
                        >
                          {app.icon}
                        </div>
                        <span className="text-xs font-semibold truncate">{app.name}</span>
                      </div>
                      {isSelected && <Check className="w-3.5 h-3.5 text-cyan-400 shrink-0" />}
                    </button>
                  );
                })}
              </div>

              <nav className="p-3 space-y-1">
                {activeApp.navItems.map((item) => {
                  const active = !isSystemActive && activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setMobileOpen(false);
                        onNavigateHash(item.hash);
                      }}
                      className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
                        active
                          ? activeApp.activeNavCls
                          : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent"
                      }`}
                    >
                      <span className="flex items-center gap-2.5 min-w-0">
                        <span className="shrink-0">{item.icon}</span>
                        <span className="leading-snug text-left">{item.label}</span>
                      </span>
                    </button>
                  );
                })}
              </nav>
            </div>

            <div className="p-3 border-t border-slate-800">
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  onNavigateHash("#/system");
                }}
                className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
                  isSystemActive
                    ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent"
                }`}
              >
                <Wrench className="w-4 h-4 shrink-0" />
                <span>System Settings</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Desktop floating reopen button when collapsed */}
      {collapsed && (
        <button
          type="button"
          onClick={toggleCollapsed}
          title="Show sidebar (Ctrl+B)"
          aria-label="Show sidebar"
          className="hidden md:inline-flex fixed top-3 left-3 z-40 items-center justify-center p-2 rounded-lg bg-[#0d1424]/90 hover:bg-slate-800 border border-slate-700 text-slate-200 hover:text-cyan-300 shadow-lg backdrop-blur-sm transition"
        >
          <PanelLeftOpen className="w-4 h-4" />
        </button>
      )}

      {/* Desktop persistent collapsible sidebar */}
      <aside
        className={`hidden md:flex shrink-0 bg-[#0d1424] sticky top-0 h-screen transition-[width] duration-200 ease-in-out ${
          collapsed ? "w-0 border-r-0 overflow-hidden" : "w-56 border-r border-slate-800"
        }`}
      >
      <div
        className={`w-56 h-full flex flex-col justify-between overflow-y-auto transition-all duration-200 ease-in-out ${
          collapsed ? "-translate-x-full opacity-0 pointer-events-none" : "translate-x-0 opacity-100"
        }`}
      >
      <div>
        {/* App Switcher Dropdown + Collapse Toggle */}
        <div ref={switcherRef} className="relative border-b border-slate-800 flex items-center h-14">
          <button
            type="button"
            onClick={() => setSwitcherOpen((o) => !o)}
            className="flex-1 min-w-0 h-full px-3 flex items-center justify-between gap-2 hover:bg-slate-800/50 transition text-left"
            title="Switch application"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div
                className={`w-8 h-8 rounded-lg bg-gradient-to-br ${activeApp.badgeCls} flex items-center justify-center font-bold shrink-0`}
              >
                {activeApp.icon}
              </div>
              <div className="min-w-0">
                <div className="text-sm font-bold tracking-tight text-slate-100 truncate">
                  {activeApp.name}
                </div>
                <div className="text-[10px] text-slate-400 truncate">
                  {activeApp.subtitle}
                </div>
              </div>
            </div>
            <ChevronsUpDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          </button>
          <button
            type="button"
            onClick={toggleCollapsed}
            title="Hide sidebar (Ctrl+B)"
            aria-label="Hide sidebar"
            className="p-2 mr-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition shrink-0"
          >
            <PanelLeftClose className="w-4 h-4" />
          </button>

          {switcherOpen && (
            <div className="absolute left-2 right-2 top-14 mt-1 z-50 bg-[#0b1120] border border-slate-700 rounded-xl shadow-2xl p-1.5 space-y-1">
              <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                Switch App ({sortedApps.length})
              </div>
              <div className="max-h-[calc(100vh-5rem)] overflow-y-auto space-y-0.5">
                {sortedApps.map((app) => {
                  const isSelected = app.id === activeApp.id && !isSystemActive;
                  return (
                    <button
                      key={app.id}
                      type="button"
                      onClick={() => {
                        setSwitcherOpen(false);
                        onSwitchApp(app);
                      }}
                      className={`w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg text-left transition ${
                        isSelected
                          ? "bg-cyan-500/15 border border-cyan-500/35 text-slate-100"
                          : "hover:bg-slate-800/70 border border-transparent text-slate-300"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <div
                          className={`w-7 h-7 rounded-md bg-gradient-to-br ${app.badgeCls} flex items-center justify-center font-bold shrink-0`}
                        >
                          {app.icon}
                        </div>
                        <div className="min-w-0">
                          <div className="text-xs font-semibold truncate">{app.name}</div>
                          <div className="text-[10px] text-slate-400 truncate">{app.subtitle}</div>
                        </div>
                      </div>
                      {isSelected && <Check className="w-3.5 h-3.5 text-cyan-400 shrink-0" />}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        <nav className="p-3 space-y-1">
          {activeApp.navItems.map((item) => {
            const active = !isSystemActive && activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onNavigateHash(item.hash)}
                className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
                  active
                    ? activeApp.activeNavCls
                    : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent"
                }`}
              >
                <span className="flex items-center gap-2.5 min-w-0">
                  <span className="shrink-0">{item.icon}</span>
                  <span className="leading-snug text-left">{item.label}</span>
                </span>
              </button>
            );
          })}
        </nav>

        {activeApp.id === "watchroom" && (
          <WatchRoomSidebarTv onNavigateHash={onNavigateHash} />
        )}
      </div>

      <div className="mt-auto">
        <div className="px-3 pb-3">
          <button
            onClick={() => onNavigateHash("#/system")}
            className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
              isSystemActive
                ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent"
            }`}
          >
            <span className="flex items-center gap-2.5 min-w-0">
              <span className="shrink-0">
                <Wrench className="w-4 h-4" />
              </span>
              <span className="leading-snug text-left">System Settings</span>
            </span>
          </button>
        </div>

        <div className="p-4 border-t border-slate-800/80 text-[11px] text-slate-500 space-y-1">
          <div>Credenza</div>
          <div>Local SQLite Persistence</div>
        </div>
      </div>
      </div>
    </aside>
    </>
  );
};
