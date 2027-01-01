import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlphaLockGate } from "./apps/stocks/components/AlphaLockGate";
import { coreApi } from "./core/api";
import { metisApi } from "./core/metis/api";
import { Sidebar } from "./core/components/Sidebar";
import { MobileBottomNav } from "./core/components/MobileBottomNav";
import { MetisGlobalWidget } from "./core/components/MetisGlobalWidget";
import { QuickTodoSheet } from "./core/components/QuickTodoSheet";
import { ReelGlobalPlayer } from "./apps/reel/components/ReelGlobalPlayer";
import { reelApi } from "./apps/reel/api";
import { reelPlayerStore } from "./apps/reel/playerStore";
import { CommandPalette } from "./core/components/CommandPalette";
import { ClipInboxDrawer } from "./core/components/ClipInboxDrawer";
import { SurfaceZoomHud, useSurfaceZoom } from "./core/hooks/useSurfaceZoom";
import { SystemSettingsPage, type SystemSettingsPageHandle } from "./core/pages/SystemSettingsPage";
import { OPTIONAL_APP_PLUGINS } from "./core/plugins";
import { APP_REGISTRY, resolveRoute } from "./core/registry";
import { DemoBanner } from "./demo/DemoBanner";
import {
  normalizeCredenzaTheme,
  readStoredCredenzaTheme,
  writeStoredCredenzaTheme,
  type CredenzaThemeId,
} from "./core/themes";
import type { AlphaLockStatus, AppId, AppManifest, SystemSettingsResponse } from "./core/types";

const CredenzaCompanionDeck = React.lazy(() =>
  import("./core/pages/CredenzaCompanionDeck").then((m) => ({ default: m.CredenzaCompanionDeck }))
);
const PhoneWifiDropPage = React.lazy(() =>
  import("./apps/photos/pages/PhoneWifiDropPage").then((m) => ({ default: m.PhoneWifiDropPage }))
);
const SharedAlbumPage = React.lazy(() =>
  import("./apps/photos/pages/SharedAlbumPage").then((m) => ({ default: m.SharedAlbumPage }))
);
const PhotoTvAmbientPage = React.lazy(() =>
  import("./apps/photos/pages/PhotoTvAmbientPage").then((m) => ({ default: m.PhotoTvAmbientPage }))
);
const CookModePage = React.lazy(() =>
  import("./apps/chef/pages/CookModePage").then((m) => ({ default: m.CookModePage }))
);
const DailyBriefingPage = React.lazy(() =>
  import("./core/pages/DailyBriefingPage").then((m) => ({ default: m.DailyBriefingPage }))
);
const MetisStudioPage = React.lazy(() =>
  import("./core/pages/MetisStudioPage").then((m) => ({ default: m.MetisStudioPage }))
);
const MetisTotemPage = React.lazy(() =>
  import("./core/pages/MetisTotemPage").then((m) => ({ default: m.MetisTotemPage }))
);

interface CompanionErrorBoundaryState {
  error: Error | null;
}

class CompanionErrorBoundary extends React.Component<
  { children: React.ReactNode },
  CompanionErrorBoundaryState
> {
  state: CompanionErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): CompanionErrorBoundaryState {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="h-screen w-screen flex items-center justify-center bg-[#060a13] text-slate-100 p-6">
          <div className="max-w-md w-full rounded-xl border border-rose-500/40 bg-[#0d1424] p-5 space-y-3 text-center">
            <div className="text-sm font-bold text-rose-300">Desk Companion Error</div>
            <p className="text-xs text-slate-300 break-words">
              {this.state.error.message || "Unexpected render error in Desk Companion."}
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="px-3.5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold transition"
            >
              Reload Dock
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export function App() {
  const [hash, setHash] = useState<string>(() => window.location.hash || "");
  const [systemSettings, setSystemSettings] = useState<SystemSettingsResponse | null>(null);
  const [uiTheme, setUiTheme] = useState<CredenzaThemeId>(() => readStoredCredenzaTheme());
  const [previewTheme, setPreviewTheme] = useState<CredenzaThemeId | null>(null);
  const [alphaLock, setAlphaLock] = useState<AlphaLockStatus | null>(null);
  const [clipInboxOpen, setClipInboxOpen] = useState(false);
  const [clipInitialUrl, setClipInitialUrl] = useState("");
  const [lastAppId, setLastAppId] = useState<AppId>(() => {
    const initial = resolveRoute(window.location.hash || "");
    return initial.appId ?? APP_REGISTRY[0].id;
  });
  const [lastNonSystemHash, setLastNonSystemHash] = useState<string>(() => {
    const initialHash = window.location.hash || "";
    const initial = resolveRoute(initialHash);
    return !initial.isSystem && initialHash ? initialHash : APP_REGISTRY[0].defaultHash;
  });

  useEffect(() => {
    coreApi
      .getSystemSettings()
      .then((res) => {
        setSystemSettings(res);
        if (res.ui_theme) {
          const norm = normalizeCredenzaTheme(res.ui_theme);
          setUiTheme(norm);
          writeStoredCredenzaTheme(norm);
        }
      })
      .catch(() => {
        // Non-fatal: fall back to all registered apps enabled
      });

    const syncAlphaLock = () => {
      coreApi
        .getAlphaLockStatus()
        .then(setAlphaLock)
        .catch(() => setAlphaLock({ enabled: false, unlocked: true }));
    };
    syncAlphaLock();

    const onLockChanged = (ev: Event) => {
      const detail = (ev as CustomEvent<AlphaLockStatus | null>).detail;
      if (detail && typeof detail.enabled === "boolean") {
        setAlphaLock(detail);
      } else {
        syncAlphaLock();
      }
    };
    window.addEventListener("alpha:lock-changed", onLockChanged);

    let ch: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      try {
        ch = new BroadcastChannel("credenza-companion");
        ch.onmessage = (ev: MessageEvent) => {
          const msg = ev.data as { type?: string } | null;
          if (msg?.type === "alpha_lock_changed") {
            syncAlphaLock();
          }
        };
      } catch {
        // ignore BroadcastChannel failures
      }
    }

    const onOpenClipInbox = () => setClipInboxOpen(true);
    const checkClipHash = () => {
      const rawHash = window.location.hash || "";
      const match = rawHash.match(/[?&]clip=([^&]+)/);
      if (match && match[1]) {
        try {
          setClipInitialUrl(decodeURIComponent(match[1]));
        } catch {
          setClipInitialUrl(match[1]);
        }
        setClipInboxOpen(true);
        window.history.replaceState(null, "", "#/");
        setHash("#/");
      }
    };
    checkClipHash();
    window.addEventListener("credenza:open-clip-inbox", onOpenClipInbox);

    // PWA Share Target handler (/?reel_share=1&url=...&text=...&title=...)
    try {
      const sp = new URLSearchParams(window.location.search || "");
      if (sp.get("reel_share") === "1") {
        const rawShare = `${sp.get("url") || ""} ${sp.get("text") || ""} ${sp.get("title") || ""}`;
        const cleanBase = window.location.pathname + (window.location.hash || "#/reel/queue");
        window.history.replaceState(null, "", cleanBase);
        const ytMatch = rawShare.match(
          /https?:\/\/(?:www\.|m\.)?(?:youtube\.com\/(?:watch\?[^\s]+|shorts\/[A-Za-z0-9_-]{6,}|live\/[A-Za-z0-9_-]{6,})|youtu\.be\/[A-Za-z0-9_-]{6,}[^\s]*)/i
        );
        if (ytMatch && ytMatch[0]) {
          const sharedUrl = ytMatch[0].replace(/[.,);]+$/, "");
          void reelApi
            .resolveUrl(sharedUrl)
            .then(async (res) => {
              if (res.kind === "video") {
                await reelApi.addToQueue({
                  video_id: res.id,
                  title: res.title,
                  channel_id: res.channel_id || "",
                  channel_title: res.channel_title || "YouTube",
                  thumbnail_url: res.thumbnail_url || undefined,
                  duration_sec: res.duration_sec || undefined,
                });
                const nextQ = await reelApi.getQueue();
                reelPlayerStore.setQueue(nextQ);
                const dest = `#/reel/watch/${encodeURIComponent(res.id)}`;
                window.location.hash = dest;
                setHash(dest);
              }
            })
            .catch(() => {
              const dest = "#/reel/queue";
              window.location.hash = dest;
              setHash(dest);
            });
        }
      }
    } catch {
      // ignore malformed share URL
    }
    window.addEventListener("hashchange", checkClipHash);

    return () => {
      window.removeEventListener("credenza:open-clip-inbox", onOpenClipInbox);
      window.removeEventListener("hashchange", checkClipHash);
      window.removeEventListener("alpha:lock-changed", onLockChanged);
      ch?.close();
    };
  }, []);

  useEffect(() => {
    const onHashChange = () => {
      const nextHash = window.location.hash || "";
      if (!isForwardNavRef.current && lastHashRef.current !== nextHash) {
        scrollPositionsRef.current.set(lastHashRef.current, window.scrollY);
      }
      lastHashRef.current = nextHash;
      setHash(nextHash);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const scrollPositionsRef = useRef<Map<string, number>>(new Map());
  const lastHashRef = useRef<string>(window.location.hash || "");
  const isForwardNavRef = useRef<boolean>(false);
  const internalNavCountRef = useRef<number>(0);

  useEffect(() => {
    if (isForwardNavRef.current) {
      isForwardNavRef.current = false;
      window.scrollTo({ top: 0, behavior: "auto" });
      return;
    }
    const savedY = scrollPositionsRef.current.get(hash) ?? 0;
    const rafId = window.requestAnimationFrame(() => {
      window.scrollTo({ top: savedY, behavior: "auto" });
    });
    const timerId =
      savedY > 0
        ? window.setTimeout(() => {
            window.scrollTo({ top: savedY, behavior: "auto" });
          }, 60)
        : null;
    return () => {
      window.cancelAnimationFrame(rafId);
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [hash]);

  const enabledApps = useMemo(() => {
    if (!systemSettings) return APP_REGISTRY;
    const filtered = APP_REGISTRY.filter((app) => systemSettings.enabled_apps[app.id] ?? true);
    return filtered.length > 0 ? filtered : [APP_REGISTRY[0]];
  }, [systemSettings]);

  const route = useMemo(() => resolveRoute(hash), [hash]);
  const isPopout = useMemo(() => {
    const qIdx = hash.indexOf("?");
    if (qIdx < 0) return false;
    return new URLSearchParams(hash.slice(qIdx + 1)).get("popout") === "1";
  }, [hash]);

  useEffect(() => {
    if (route.isCompanion || route.isTotem) {
      document.documentElement.removeAttribute("data-credenza-theme");
      document.body.removeAttribute("data-credenza-theme");
      return;
    }
    const active = previewTheme ?? uiTheme;
    document.documentElement.setAttribute("data-credenza-theme", active);
    document.body.setAttribute("data-credenza-theme", active);
  }, [route.isCompanion, route.isTotem, previewTheme, uiTheme]);

  const handleThemePreview = useCallback((t: CredenzaThemeId | null) => {
    setPreviewTheme(t);
  }, []);

  const handleSettingsSaved = useCallback((updated: SystemSettingsResponse) => {
    setSystemSettings(updated);
    const norm = normalizeCredenzaTheme(updated.ui_theme);
    setUiTheme(norm);
    writeStoredCredenzaTheme(norm);
    setPreviewTheme(null);
  }, []);

  const navigateHash = useCallback((targetHash: string) => {
    scrollPositionsRef.current.set(lastHashRef.current, window.scrollY);
    if (window.location.hash !== targetHash) {
      isForwardNavRef.current = true;
      internalNavCountRef.current += 1;
      window.location.hash = targetHash;
    } else {
      setHash(targetHash);
    }
  }, []);

  const navigateBackOr = useCallback(
    (fallbackHash: string) => {
      if (internalNavCountRef.current > 0) {
        internalNavCountRef.current -= 1;
        isForwardNavRef.current = false;
        window.history.back();
      } else {
        navigateHash(fallbackHash);
      }
    },
    [navigateHash]
  );

  // Redirect bare root ("", "#", "#/") to the first enabled app if default is disabled
  useEffect(() => {
    const clean = (hash || "").trim();
    const isRoot = clean === "" || clean === "#" || clean === "#/";
    if (!isRoot || route.isSystem || route.isCompanion || route.isTotem || route.isBriefing || route.isMetis || !route.appId) return;
    const targetEnabled = enabledApps.some((a) => a.id === route.appId);
    if (!targetEnabled && enabledApps[0]) {
      navigateHash(enabledApps[0].defaultHash);
    }
  }, [hash, route, enabledApps, navigateHash]);

  const lastNonMetisHashRef = useRef<string>("");

  useEffect(() => {
    if (!route.isSystem && !route.isCompanion && !route.isTotem && !route.isBriefing && !route.isMetis && route.appId && enabledApps.some((a) => a.id === route.appId)) {
      setLastAppId(route.appId);
    }
    if (!route.isSystem && !route.isCompanion && !route.isTotem && !route.isBriefing && !route.isMetis && hash) {
      setLastNonSystemHash(hash);
    }
    if (!route.isMetis && !route.isCompanion && !route.isTotem) {
      lastNonMetisHashRef.current = hash || "#/";
    }
  }, [route, hash, enabledApps]);

  const companionChannelRef = useRef<BroadcastChannel | null>(null);
  const systemSettingsRef = useRef<SystemSettingsPageHandle | null>(null);
  useEffect(() => {
    if (isPopout || route.isCompanion || typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel("credenza-companion");
    ch.onmessage = (ev: MessageEvent) => {
      const msg = ev.data as Record<string, unknown> | null;
      if (!msg || typeof msg !== "object") return;
      if (msg.type === "navigate_main" && typeof msg.hash === "string" && msg.hash.trim()) {
        const target = msg.hash.trim();
        window.location.hash = target.startsWith("#") ? target : `#/${target.replace(/^\/+/, "")}`;
      }
    };
    companionChannelRef.current = ch;
    return () => {
      if (companionChannelRef.current === ch) companionChannelRef.current = null;
      ch.close();
    };
  }, [isPopout, route.isCompanion]);

  useEffect(() => {
    if (isPopout || route.isCompanion || route.isSystem || !route.appId) return;
    try {
      companionChannelRef.current?.postMessage({
        type: "active_app",
        appId: route.appId,
        hash,
      });
    } catch {
      // Ignore BroadcastChannel errors
    }
  }, [isPopout, route.isCompanion, route.isSystem, route.appId, hash]);

  const routeManifest = useMemo(
    () => APP_REGISTRY.find((a) => a.id === route.appId) ?? enabledApps[0],
    [route.appId, enabledApps]
  );

  const sidebarApp = useMemo(() => {
    if (route.isSystem || route.isBriefing || route.isMetis) {
      return enabledApps.find((a) => a.id === lastAppId) ?? enabledApps[0];
    }
    return enabledApps.find((a) => a.id === route.appId) ?? routeManifest;
  }, [route.isSystem, route.isBriefing, route.appId, enabledApps, lastAppId, routeManifest]);

  const isRouteAppEnabled = useMemo(() => {
    if (route.isSystem || route.isBriefing) return true;
    return enabledApps.some((a) => a.id === routeManifest.id);
  }, [route.isSystem, route.isBriefing, enabledApps, routeManifest.id]);

  useEffect(() => {
    document.title = route.isSystem
      ? "System Settings — Credenza"
      : route.isBriefing
      ? "The Credenza Chronicle — Front Page"
      : route.isCompanion
      ? "Credenza — Desk Companion"
      : route.isTotem
      ? "Metis — Desk Totem"
      : isPopout && routeManifest.id === "sidequest"
      ? "Sidequest Companion — Live Map"
      : isPopout && routeManifest.id === "reel"
      ? "Reel Popout — Credenza"
      : routeManifest.pageTitle;
  }, [route.isSystem, route.isBriefing, route.isCompanion, route.isTotem, isPopout, routeManifest.id, routeManifest.pageTitle]);

  const handleSwitchApp = useCallback(
    (app: AppManifest) => {
      setLastAppId(app.id);
      navigateHash(app.defaultHash);
    },
    [navigateHash]
  );

  const handleToggleSystem = useCallback(() => {
    if (route.isSystem) {
      if (systemSettingsRef.current) {
        void systemSettingsRef.current.saveAndClose();
      } else {
        navigateBackOr(lastNonSystemHash || sidebarApp.defaultHash);
      }
    } else {
      navigateHash("#/system");
    }
  }, [route.isSystem, navigateBackOr, navigateHash, lastNonSystemHash, sidebarApp.defaultHash]);

  const handleToggleMetis = useCallback(() => {
    if (route.isMetis) {
      const target = lastNonMetisHashRef.current || lastNonSystemHash || sidebarApp.defaultHash || "#/";
      navigateHash(target);
    } else {
      navigateHash("#/metis");
    }
  }, [route.isMetis, lastNonSystemHash, sidebarApp.defaultHash, navigateHash]);

  const [searchStr, setSearchStr] = useState<string>(() => window.location.search || "");
  const isTvSearchView = useMemo(() => {
    try {
      return (new URLSearchParams(searchStr).get("view") || "").trim().toLowerCase() === "tv";
    } catch {
      return false;
    }
  }, [searchStr]);

  const handleExitTv = useCallback(() => {
    try {
      if (window.location.search) {
        window.history.replaceState({}, "", `${window.location.pathname}#/photos/timeline`);
        setSearchStr("");
      }
    } catch {
      // ignore history failures
    }
    navigateHash("#/photos/timeline");
  }, [navigateHash]);

  const ActiveAppComponent = routeManifest.Component;
  const isAlphaLocked = Boolean(alphaLock?.enabled && !alphaLock.unlocked);
  const alphaLockPending = routeManifest.id === "stocks" && alphaLock === null;

  // Debounced cross-suite 48h activity trail for Metis Mnemosyne
  useEffect(() => {
    if (import.meta.env.VITE_DEMO_MODE === "true") return;
    if (isPopout || route.isSystem || route.isCompanion || route.isTotem || route.isMetis || route.isBriefing) {
      return;
    }
    const appId = route.appId || "";
    if (!appId || (appId === "stocks" && (isAlphaLocked || alphaLockPending))) return;

    const cleanHash = (hash || "").split("?")[0];
    const stockMatch = cleanHash.match(/^#\/stock\/([A-Za-z0-9.-]{1,10})$/i);
    const symbol = stockMatch ? stockMatch[1].toUpperCase() : "";
    const title = symbol
      ? `Viewed ${symbol}`
      : `${routeManifest?.name || appId}${route.tab && route.tab !== routeManifest?.defaultTab ? ` · ${route.tab}` : ""}`;

    const timer = window.setTimeout(() => {
      void metisApi
        .recordMnemosyneActivity({
          app_id: appId,
          kind: "view",
          title,
          symbol,
          action_hash: cleanHash || routeManifest?.defaultHash || "#/",
        })
        .catch(() => {
          // Non-fatal background telemetry
        });
    }, 2500);
    return () => window.clearTimeout(timer);
  }, [hash, route, routeManifest, isAlphaLocked, alphaLockPending, isPopout]);
  const cleanStandaloneHash = hash.trim().toLowerCase().split("?")[0];
  const surfaceZoom = useSurfaceZoom(route.isCompanion ? "dock" : "main");

  const sharedAlbumMatch = hash.trim().split("?")[0].match(/^#\/shared\/album\/([A-Za-z0-9_-]+)$/i);
  if (sharedAlbumMatch) {
    return (
      <Suspense fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Shared Album...</div>}>
        <SharedAlbumPage token={sharedAlbumMatch[1]} />
      </Suspense>
    );
  }

  if (cleanStandaloneHash === "#/photos/upload") {
    return (
      <Suspense fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Darkroom Drop...</div>}>
        <PhoneWifiDropPage onNavigateHash={navigateHash} />
      </Suspense>
    );
  }

  for (const plugin of OPTIONAL_APP_PLUGINS) {
    const standaloneMatch = plugin.standaloneRoutes?.find((r) => r.hash === cleanStandaloneHash);
    if (standaloneMatch) {
      const StandaloneComponent = standaloneMatch.Component;
      return (
        <Suspense fallback={<div className="py-16 text-center text-sm text-slate-400">{standaloneMatch.loadingLabel}</div>}>
          <StandaloneComponent onNavigateHash={navigateHash} />
        </Suspense>
      );
    }
  }

  if (cleanStandaloneHash === "#/photos/tv" || isTvSearchView) {
    return (
      <Suspense fallback={<div className="py-16 text-center text-sm text-slate-400">Loading TV Slideshow...</div>}>
        <PhotoTvAmbientPage hash={hash} onNavigateHash={navigateHash} onExit={handleExitTv} />
      </Suspense>
    );
  }

  const cookMatch = cleanStandaloneHash.match(/^#\/chef\/cook\/(\d+)$/i);
  if (cookMatch) {
    const recipeId = Number(cookMatch[1]);
    return (
      <Suspense fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Chef Cook Mode...</div>}>
        <CookModePage
          recipeId={recipeId}
          onExit={() => navigateBackOr("#/chef/vault")}
          onNavigateHash={navigateHash}
        />
      </Suspense>
    );
  }

  if (route.isCompanion) {
    return (
      <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#060a13] text-slate-100">
        {import.meta.env.VITE_DEMO_MODE === "true" && !isPopout && (
          <DemoBanner compact onNavigateHash={navigateHash} />
        )}
        <CompanionErrorBoundary>
          <Suspense
            fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Desk Companion...</div>}
          >
            <CredenzaCompanionDeck hash={hash} onNavigateHash={navigateHash} />
          </Suspense>
        </CompanionErrorBoundary>
        <QuickTodoSheet onNavigateHash={navigateHash} />
        <SurfaceZoomHud {...surfaceZoom} />
      </div>
    );
  }

  if (route.isTotem) {
    return (
      <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#060a14] text-slate-100">
        <CompanionErrorBoundary>
          <Suspense
            fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Metis Totem...</div>}
          >
            <MetisTotemPage onNavigateHash={navigateHash} />
          </Suspense>
        </CompanionErrorBoundary>
        <QuickTodoSheet onNavigateHash={navigateHash} />
        <SurfaceZoomHud {...surfaceZoom} />
      </div>
    );
  }

  if (isPopout && !route.isSystem && isRouteAppEnabled) {
    return (
      <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#070b14] text-slate-100">
        {routeManifest.id === "stocks" && alphaLockPending ? (
          <div className="py-16 text-center text-sm text-slate-400">Checking Alpha lock...</div>
        ) : routeManifest.id === "stocks" && isAlphaLocked ? (
          <AlphaLockGate
            otherApps={enabledApps.filter((a) => a.id !== "stocks")}
            onSwitchApp={handleSwitchApp}
            onUnlocked={(st) => setAlphaLock(st)}
          />
        ) : (
          <Suspense
            fallback={<div className="py-16 text-center text-sm text-slate-400">Loading app...</div>}
          >
            <ActiveAppComponent
              activeTab={route.tab}
              hash={hash}
              onNavigateHash={navigateHash}
            />
          </Suspense>
        )}
        <SurfaceZoomHud {...surfaceZoom} />
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#0b1120] text-slate-100">
      <Sidebar
        apps={enabledApps}
        activeApp={sidebarApp}
        activeTab={route.tab}
        isSystemActive={route.isSystem}
        isBriefingActive={route.isBriefing}
        isMetisActive={route.isMetis}
        systemSettings={systemSettings}
        alphaLocked={isAlphaLocked}
        onNavigateHash={navigateHash}
        onSwitchApp={handleSwitchApp}
        onToggleSystem={handleToggleSystem}
        onToggleMetis={handleToggleMetis}
      />

      <div className="flex-1 flex flex-col min-w-0 pb-16 md:pb-0">
        {import.meta.env.VITE_DEMO_MODE === "true" && (
          <DemoBanner onNavigateHash={navigateHash} />
        )}
        {route.isSystem ? (
          <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
            <SystemSettingsPage
              ref={systemSettingsRef}
              onSettingsSaved={handleSettingsSaved}
              onThemePreview={handleThemePreview}
              onExit={() => {
                setPreviewTheme(null);
                navigateBackOr(lastNonSystemHash || sidebarApp.defaultHash);
              }}
            />
          </main>
        ) : route.isBriefing ? (
          <Suspense
            fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Front Page...</div>}
          >
            <DailyBriefingPage
              enabledApps={enabledApps}
              onNavigateHash={navigateHash}
              onExit={() => navigateBackOr(lastNonSystemHash || sidebarApp.defaultHash)}
            />
          </Suspense>
        ) : route.isMetis ? (
          <Suspense
            fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Metis Studio...</div>}
          >
            <MetisStudioPage hash={hash} onNavigateHash={navigateHash} />
          </Suspense>
        ) : !isRouteAppEnabled ? (
          <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto flex items-center justify-center">
            <div className="max-w-md w-full bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center space-y-4">
              <div className="text-base font-semibold text-slate-100">
                {routeManifest.name} is currently disabled
              </div>
              <p className="text-xs text-slate-400">
                You can re-enable it in System Settings or switch to an active application.
              </p>
              <div className="flex items-center justify-center gap-2.5">
                <button
                  type="button"
                  onClick={() => navigateHash("#/system")}
                  className="px-3.5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold transition"
                >
                  Open System Settings
                </button>
                <button
                  type="button"
                  onClick={() => handleSwitchApp(enabledApps[0])}
                  className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-medium transition"
                >
                  Go to {enabledApps[0].name}
                </button>
              </div>
            </div>
          </main>
        ) : routeManifest.id === "stocks" && alphaLockPending ? (
          <div className="py-16 text-center text-sm text-slate-400">Checking Alpha lock...</div>
        ) : routeManifest.id === "stocks" && isAlphaLocked ? (
          <AlphaLockGate
            otherApps={enabledApps.filter((a) => a.id !== "stocks")}
            onSwitchApp={handleSwitchApp}
            onUnlocked={(st) => setAlphaLock(st)}
          />
        ) : (
          <Suspense
            fallback={<div className="py-16 text-center text-sm text-slate-400">Loading app...</div>}
          >
            <ActiveAppComponent
              activeTab={route.tab}
              hash={hash}
              onNavigateHash={navigateHash}
            />
          </Suspense>
        )}
      </div>
      <MobileBottomNav
        apps={enabledApps}
        activeAppId={routeManifest.id}
        activeTab={route.tab}
        isBriefingActive={route.isBriefing}
        isSystemActive={route.isSystem}
        onNavigateHash={navigateHash}
      />
      {!route.isMetis && (
        <MetisGlobalWidget
          activeAppId={routeManifest.id}
          activeTab={route.tab}
          hash={hash}
          onNavigateHash={navigateHash}
        />
      )}
      <QuickTodoSheet onNavigateHash={navigateHash} />
      <ReelGlobalPlayer
        activeAppId={routeManifest.id}
        activeTab={route.tab}
        onNavigateHash={navigateHash}
      />
      <CommandPalette
        apps={enabledApps}
        alphaLocked={isAlphaLocked}
        onNavigateHash={navigateHash}
        onOpenClipInbox={() => setClipInboxOpen(true)}
      />
      <ClipInboxDrawer
        open={clipInboxOpen}
        initialUrl={clipInitialUrl}
        onClose={() => setClipInboxOpen(false)}
        onClearInitialUrl={() => setClipInitialUrl("")}
        onNavigateHash={navigateHash}
      />
      <SurfaceZoomHud {...surfaceZoom} />
    </div>
  );
}

export default App;
