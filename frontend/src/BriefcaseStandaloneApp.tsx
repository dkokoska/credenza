import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bot,
  Crosshair,
  Globe2,
  Keyboard,
  Lock,
  Menu,
  Newspaper,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  Search,
  ShieldAlert,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import { BriefcaseQuickJumpModal } from "./apps/sitroom/components/BriefcaseQuickJumpModal";
import { BriefcaseShortcutsModal } from "./apps/sitroom/components/BriefcaseShortcutsModal";
import { coreApi } from "./core/api";
import { MetisGlobalWidget } from "./core/components/MetisGlobalWidget";
import { SurfaceZoomHud, useSurfaceZoom } from "./core/hooks/useSurfaceZoom";
import { SystemSettingsPage, type SystemSettingsPageHandle } from "./core/pages/SystemSettingsPage";
import { normalizeCredenzaTheme, type CredenzaThemeId } from "./core/themes";
import type { SystemSettingsResponse } from "./core/types";
import { DemoBanner } from "./demo/DemoBanner";
import { IS_DEMO_MODE } from "./demo/isDemo";

const BRIEFCASE_THEME_STORAGE_KEY = "briefcase_standalone_theme";
const SIDEBAR_COLLAPSED_KEY = "briefcase_standalone_sidebar_collapsed";

const SitRoomApp = React.lazy(() =>
  import("./apps/sitroom/SitRoomApp").then((m) => ({ default: m.SitRoomApp }))
);

interface NavItem {
  id: string;
  label: string;
  hash: string;
  icon: React.ReactNode;
  section?: string;
}

const BRIEFCASE_NAV_ITEMS: NavItem[] = [
  { id: "sitroom_map", label: "Command Map", hash: "#/sitroom/map", icon: <Globe2 className="w-4 h-4" />, section: "Briefcase" },
  { id: "sitroom_desk", label: "Situation Desk", hash: "#/sitroom/desk", icon: <Radar className="w-4 h-4" /> },
  { id: "sitroom_theaters", label: "Active Theaters", hash: "#/sitroom/theaters", icon: <Crosshair className="w-4 h-4" /> },
  { id: "sitroom_domestic", label: "Homeland Watch", hash: "#/sitroom/domestic", icon: <ShieldAlert className="w-4 h-4" /> },
  { id: "sitroom_news", label: "OSINT Wire", hash: "#/sitroom/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "sitroom_agent", label: "Whisper Agent", hash: "#/sitroom/agent", icon: <Bot className="w-4 h-4" />, section: "Tools" },
];

const CHORD_ROUTES: Record<string, string> = {
  m: "#/sitroom/map",
  d: "#/sitroom/desk",
  c: "#/sitroom/desk?tab=dossiers",
  t: "#/sitroom/theaters",
  h: "#/sitroom/domestic",
  n: "#/sitroom/news",
  v: "#/sitroom/video",
  w: "#/sitroom/agent",
  s: "#/system",
};

function readStoredBriefcaseTheme(): CredenzaThemeId {
  try {
    return normalizeCredenzaTheme(localStorage.getItem(BRIEFCASE_THEME_STORAGE_KEY) || "midnight");
  } catch {
    return "midnight";
  }
}

function writeStoredBriefcaseTheme(theme: CredenzaThemeId): void {
  try {
    localStorage.setItem(BRIEFCASE_THEME_STORAGE_KEY, theme);
  } catch {
    // ignore storage errors
  }
}

function matchBriefcaseHash(rawHash: string): { isSystem: boolean; tab: string } {
  const clean = (rawHash || "#/sitroom/map").split("?")[0].trim().toLowerCase();
  if (clean === "#/system" || clean.startsWith("#/system/")) {
    return { isSystem: true, tab: "system" };
  }
  if (
    clean === "#/sitroom/desk" ||
    clean === "#/sitroom/dossiers" ||
    clean === "#/sitroom/cases"
  ) {
    return { isSystem: false, tab: "sitroom_desk" };
  }
  if (clean === "#/sitroom/radar" || clean === "#/sitroom/flashpoints") {
    return { isSystem: false, tab: "sitroom_radar" };
  }
  if (clean === "#/sitroom/theaters") {
    return { isSystem: false, tab: "sitroom_theaters" };
  }
  if (clean === "#/sitroom/domestic" || clean === "#/sitroom/homeland") {
    return { isSystem: false, tab: "sitroom_domestic" };
  }
  if (clean === "#/sitroom/news" || clean === "#/sitroom/video" || clean === "#/sitroom/videos") {
    return { isSystem: false, tab: "sitroom_news" };
  }
  if (clean === "#/sitroom/agent" || clean === "#/whisper") {
    return { isSystem: false, tab: "sitroom_agent" };
  }
  return { isSystem: false, tab: "sitroom_map" };
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    target.isContentEditable
  );
}

export function BriefcaseStandaloneApp() {
  const [hash, setHash] = useState<string>(() => window.location.hash || "#/sitroom/map");
  const [uiTheme, setUiTheme] = useState<CredenzaThemeId>(() => readStoredBriefcaseTheme());
  const [previewTheme, setPreviewTheme] = useState<CredenzaThemeId | null>(null);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const [quickJumpOpen, setQuickJumpOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [accessLocked, setAccessLocked] = useState(false);
  const [accessTokenInput, setAccessTokenInput] = useState("");
  const [accessError, setAccessError] = useState<string | null>(null);
  const [unlocking, setUnlocking] = useState(false);
  const [lastNonSystemHash, setLastNonSystemHash] = useState<string>(() => {
    const initial = window.location.hash || "#/sitroom/map";
    return matchBriefcaseHash(initial).isSystem ? "#/sitroom/map" : initial;
  });
  const settingsRef = useRef<SystemSettingsPageHandle | null>(null);
  const chordPrefixRef = useRef<{ active: boolean; timer: number | null }>({
    active: false,
    timer: null,
  });
  const zoomState = useSurfaceZoom("briefcase");

  const route = useMemo(() => matchBriefcaseHash(hash), [hash]);
  const activeTheme = previewTheme ?? uiTheme;

  const handleNavigateHash = useCallback((nextHash: string) => {
    const target = nextHash || "#/sitroom/map";
    if (window.location.hash !== target) {
      window.location.hash = target;
    } else {
      setHash(target);
    }
    if (!matchBriefcaseHash(target).isSystem) {
      setLastNonSystemHash(target);
    }
    setMobileOpen(false);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-credenza-theme", activeTheme);
    document.body.setAttribute("data-credenza-theme", activeTheme);
    document.documentElement.classList.add("dark");
  }, [activeTheme]);

  useEffect(() => {
    const onHash = () => {
      const next = window.location.hash || "#/sitroom/map";
      setHash(next);
      if (!matchBriefcaseHash(next).isSystem) {
        setLastNonSystemHash(next);
      }
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    if (IS_DEMO_MODE) return;
    fetch("/api/system/access-status")
      .then((r) => (r.ok ? r.json() : null))
      .then((data: { protected?: boolean; unlocked?: boolean } | null) => {
        if (data?.protected && !data.unlocked) {
          setAccessLocked(true);
        }
      })
      .catch(() => {
        // non-fatal
      });
  }, []);

  useEffect(() => {
    if (accessLocked) return;
    coreApi
      .getSystemSettings()
      .then((res) => {
        if (res.ui_theme) {
          const norm = normalizeCredenzaTheme(res.ui_theme);
          setUiTheme(norm);
          writeStoredBriefcaseTheme(norm);
        }
      })
      .catch(() => {
        // non-fatal
      });
  }, [accessLocked]);

  useEffect(() => {
    document.title = route.isSystem
      ? "Briefcase — System Settings"
      : "Briefcase — Global Intelligence & OSINT Terminal";
  }, [route.isSystem]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (accessLocked) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        setQuickJumpOpen((v) => !v);
        setShortcutsOpen(false);
        return;
      }
      if (isEditableTarget(e.target) || e.ctrlKey || e.metaKey || e.altKey) {
        return;
      }
      if (e.key === "/") {
        e.preventDefault();
        setQuickJumpOpen(true);
        setShortcutsOpen(false);
        return;
      }
      if (e.key === "?") {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
        setQuickJumpOpen(false);
        return;
      }
      const low = e.key.toLowerCase();
      if (chordPrefixRef.current.active) {
        chordPrefixRef.current.active = false;
        if (chordPrefixRef.current.timer !== null) {
          window.clearTimeout(chordPrefixRef.current.timer);
          chordPrefixRef.current.timer = null;
        }
        const dest = CHORD_ROUTES[low];
        if (dest) {
          e.preventDefault();
          handleNavigateHash(dest);
        }
        return;
      }
      if (low === "g") {
        chordPrefixRef.current.active = true;
        chordPrefixRef.current.timer = window.setTimeout(() => {
          chordPrefixRef.current.active = false;
          chordPrefixRef.current.timer = null;
        }, 900);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (chordPrefixRef.current.timer !== null) {
        window.clearTimeout(chordPrefixRef.current.timer);
      }
    };
  }, [accessLocked, handleNavigateHash]);

  const handleUnlockAccess = async (e: React.FormEvent) => {
    e.preventDefault();
    setUnlocking(true);
    setAccessError(null);
    try {
      const resp = await fetch("/api/system/access-unlock", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: accessTokenInput }),
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        setAccessError(body?.detail || "Invalid access token");
        return;
      }
      setAccessTokenInput("");
      setAccessLocked(false);
    } catch (err) {
      setAccessError(err instanceof Error ? err.message : "Could not verify access token");
    } finally {
      setUnlocking(false);
    }
  };

  const handleSettingsSaved = useCallback((updated: SystemSettingsResponse) => {
    if (updated.ui_theme) {
      const norm = normalizeCredenzaTheme(updated.ui_theme);
      setUiTheme(norm);
      writeStoredBriefcaseTheme(norm);
    }
    setPreviewTheme(null);
  }, []);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_COLLAPSED_KEY, next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  const isNavActive = (itemId: string) => {
    if (route.isSystem) return false;
    if (itemId === "sitroom_desk") {
      return (
        route.tab === "sitroom_desk" ||
        route.tab === "sitroom_radar" ||
        route.tab === "sitroom_flashpoints"
      );
    }
    return route.tab === itemId;
  };

  if (accessLocked) {
    return (
      <div className="min-h-screen w-screen bg-[#0b1120] text-slate-100 flex items-center justify-center p-4">
        <form
          onSubmit={(e) => void handleUnlockAccess(e)}
          className="w-full max-w-sm rounded-2xl bg-[#0d1424] border border-slate-800 p-6 space-y-4 shadow-2xl"
        >
          <div className="flex items-center gap-3">
            <img
              src="./briefcase-favicon.svg?v=1"
              alt="Briefcase"
              className="w-9 h-9 rounded-xl shrink-0"
            />
            <div>
              <h1 className="text-base font-extrabold text-slate-100 leading-tight">Briefcase</h1>
              <p className="text-[11px] text-slate-400">Access token required</p>
            </div>
          </div>
          <div className="space-y-1.5">
            <label className="text-[11px] font-medium text-slate-300 flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5 text-rose-400" />
              BRIEFCASE_ACCESS_TOKEN
            </label>
            <input
              type="password"
              required
              autoFocus
              value={accessTokenInput}
              onChange={(e) => setAccessTokenInput(e.target.value)}
              placeholder="Enter access token..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-rose-500"
            />
          </div>
          {accessError && (
            <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/35 rounded-lg px-3 py-2">
              {accessError}
            </div>
          )}
          <button
            type="submit"
            disabled={unlocking}
            className="w-full py-2 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-slate-950 text-xs font-bold transition"
          >
            {unlocking ? "Verifying..." : "Unlock Briefcase"}
          </button>
        </form>
      </div>
    );
  }

  const renderNav = (compact: boolean) => (
    <div className="flex flex-col h-full">
      <div className={`px-3 py-3 border-b border-slate-800/80 flex items-center ${compact ? "justify-center" : "justify-between"} gap-2`}>
        <button
          type="button"
          onClick={() => handleNavigateHash("#/sitroom/map")}
          className="flex items-center gap-2.5 min-w-0 text-left"
        >
          <img
            src="./briefcase-favicon.svg?v=1"
            alt="Briefcase"
            className="w-7 h-7 rounded-lg shrink-0 shadow-sm shadow-rose-950/50"
          />
          {!compact && (
            <div className="min-w-0">
              <div className="text-sm font-extrabold tracking-tight text-slate-100 leading-none flex items-center gap-1.5">
                Briefcase
                <span className="text-[9px] font-mono font-semibold px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 border border-rose-400/35">
                  STANDALONE
                </span>
              </div>
              <div className="text-[10px] text-slate-400 truncate mt-1">OSINT &amp; Intel Terminal</div>
            </div>
          )}
        </button>
        {!compact && (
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

      {compact && (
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

      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-0.5" aria-label="Briefcase navigation">
        {BRIEFCASE_NAV_ITEMS.map((item) => {
          const active = isNavActive(item.id);
          return (
            <React.Fragment key={item.id}>
              {item.section && !compact && (
                <div className="px-2.5 pt-3 pb-1 first:pt-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  {item.section}
                </div>
              )}
              <button
                type="button"
                onClick={() => handleNavigateHash(item.hash)}
                title={item.label}
                className={`w-full flex items-center ${compact ? "justify-center px-2" : "px-2.5 gap-2.5"} py-2 rounded-lg text-[13px] font-medium text-left transition ${
                  active
                    ? "bg-rose-500/15 text-rose-200 border border-rose-500/35"
                    : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent"
                }`}
              >
                <span className={`shrink-0 ${active ? "text-rose-300" : "text-slate-400"}`}>{item.icon}</span>
                {!compact && <span className="truncate">{item.label}</span>}
              </button>
            </React.Fragment>
          );
        })}
      </nav>

      <div className="border-t border-slate-800/80 p-2 space-y-1">
        <button
          type="button"
          onClick={() => {
            window.dispatchEvent(new CustomEvent("metis:toggle-drawer"));
            setMobileOpen(false);
          }}
          className="w-full flex items-center justify-center md:justify-start px-2.5 gap-2.5 py-2 rounded-lg text-[13px] font-medium text-slate-300 hover:text-violet-200 hover:bg-violet-500/10 border border-transparent hover:border-violet-500/25 transition"
          title="Open Metis Assistant"
        >
          <Sparkles className="w-4 h-4 text-violet-400 shrink-0" />
          {!compact && <span className="truncate">Metis Assistant</span>}
        </button>
        <button
          type="button"
          onClick={() => handleNavigateHash("#/system")}
          className={`w-full flex items-center ${compact ? "justify-center px-2" : "px-2.5 gap-2.5"} py-2 rounded-lg text-[13px] font-medium transition ${
            route.isSystem
              ? "bg-rose-500/15 text-rose-200 border border-rose-500/35"
              : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent"
          }`}
          title="System Settings"
        >
          <Wrench className="w-4 h-4 shrink-0 text-slate-400" />
          {!compact && <span className="truncate">System Settings</span>}
        </button>
        {!compact && (
          <div className="px-2.5 pt-1 flex items-center justify-between text-[10px] font-mono text-slate-500">
            <div className="flex items-center gap-1.5">
              <span>{typeof __APP_VERSION__ !== "undefined" ? __APP_VERSION__ : "v1.1.0"}</span>
              <button
                type="button"
                onClick={() => setQuickJumpOpen(true)}
                title="Quick Jump (/ or Ctrl+J)"
                className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-slate-200 transition"
              >
                <Search className="w-2.5 h-2.5" />
                /
              </button>
              <button
                type="button"
                onClick={() => setShortcutsOpen(true)}
                title="Keyboard Shortcuts (?)"
                className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-slate-200 transition"
              >
                <Keyboard className="w-2.5 h-2.5" />
                ?
              </button>
            </div>
            <span className="inline-flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              :8086
            </span>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex flex-col md:flex-row h-screen w-screen overflow-hidden bg-[#0b1120] text-slate-100">
      {/* Mobile top bar */}
      <div className="md:hidden shrink-0 sticky top-0 z-30 h-12 px-3 bg-[#0d1424]/95 backdrop-blur-md border-b border-slate-800/90 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="p-1.5 rounded-lg text-slate-300 hover:text-slate-100 hover:bg-slate-800/80 transition"
          aria-label="Open Briefcase menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <button
          type="button"
          onClick={() => handleNavigateHash("#/sitroom/map")}
          className="flex items-center gap-2 min-w-0"
        >
          <img
            src="./briefcase-favicon.svg?v=1"
            alt="Briefcase"
            className="w-5 h-5 rounded-md shrink-0"
          />
          <span className="text-sm font-extrabold tracking-tight text-slate-100">Briefcase</span>
        </button>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setQuickJumpOpen(true)}
            className="p-1.5 rounded-lg text-slate-300 hover:text-rose-300 hover:bg-slate-800/80 transition"
            aria-label="Quick Jump"
          >
            <Search className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => handleNavigateHash("#/system")}
            className="p-1.5 rounded-lg text-slate-300 hover:text-rose-300 hover:bg-slate-800/80 transition"
            aria-label="System Settings"
          >
            <Wrench className="w-4 h-4" />
          </button>
        </div>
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
            {renderNav(false)}
          </aside>
        </div>
      )}

      {/* Desktop sidebar */}
      <aside
        className={`hidden md:flex shrink-0 flex-col h-full bg-[#0d1424] border-r border-slate-800/90 transition-[width] duration-150 ${
          collapsed ? "w-16" : "w-56"
        }`}
      >
        {renderNav(collapsed)}
      </aside>

      {/* Main workspace */}
      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-y-auto pb-16 md:pb-0">
        {IS_DEMO_MODE && <DemoBanner onNavigateHash={handleNavigateHash} />}
        {route.isSystem ? (
          <main className="flex-1 p-4 lg:p-6 max-w-[1400px] w-full mx-auto">
            <SystemSettingsPage
              ref={settingsRef}
              standaloneBriefcase
              onSettingsSaved={handleSettingsSaved}
              onThemePreview={setPreviewTheme}
              onExit={() => handleNavigateHash(lastNonSystemHash)}
            />
          </main>
        ) : (
          <Suspense
            fallback={
              <div className="flex-1 flex items-center justify-center p-10 text-sm text-slate-400">
                Loading Briefcase…
              </div>
            }
          >
            <SitRoomApp
              activeTab={route.tab}
              hash={hash}
              onNavigateHash={handleNavigateHash}
            />
          </Suspense>
        )}
      </div>

      {/* Mobile bottom nav */}
      <nav
        aria-label="Briefcase mobile navigation"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
        className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-[#0d1424]/95 backdrop-blur-md border-t border-slate-800/90"
      >
        <div className="grid grid-cols-5 h-14">
          {[
            { id: "sitroom_map", label: "Map", hash: "#/sitroom/map", icon: <Globe2 className="w-[18px] h-[18px]" /> },
            { id: "sitroom_desk", label: "Desk", hash: "#/sitroom/desk", icon: <Radar className="w-[18px] h-[18px]" /> },
            { id: "sitroom_theaters", label: "Theaters", hash: "#/sitroom/theaters", icon: <Crosshair className="w-[18px] h-[18px]" /> },
            { id: "sitroom_news", label: "OSINT", hash: "#/sitroom/news", icon: <Newspaper className="w-[18px] h-[18px]" /> },
            { id: "sitroom_agent", label: "Whisper", hash: "#/sitroom/agent", icon: <Bot className="w-[18px] h-[18px]" /> },
          ].map((item) => {
            const active = isNavActive(item.id);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNavigateHash(item.hash)}
                className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition ${
                  active ? "text-rose-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      <BriefcaseQuickJumpModal
        open={quickJumpOpen}
        onClose={() => setQuickJumpOpen(false)}
        onNavigateHash={handleNavigateHash}
      />
      <BriefcaseShortcutsModal
        open={shortcutsOpen}
        onClose={() => setShortcutsOpen(false)}
      />
      <MetisGlobalWidget
        activeAppId="sitroom"
        activeTab={route.tab}
        hash={hash}
        onNavigateHash={handleNavigateHash}
      />
      <SurfaceZoomHud {...zoomState} />
    </div>
  );
}
