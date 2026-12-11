import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { coreApi } from "./core/api";
import { Sidebar } from "./core/components/Sidebar";
import { MetisGlobalWidget } from "./core/components/MetisGlobalWidget";
import { SystemSettingsPage, type SystemSettingsPageHandle } from "./core/pages/SystemSettingsPage";
import { APP_REGISTRY, resolveRoute } from "./core/registry";
import type { AppId, AppManifest, SystemSettingsResponse } from "./core/types";

const CredenzaCompanionDeck = React.lazy(() =>
  import("./core/pages/CredenzaCompanionDeck").then((m) => ({ default: m.CredenzaCompanionDeck }))
);
const PhoneWifiDropPage = React.lazy(() =>
  import("./apps/photos/pages/PhoneWifiDropPage").then((m) => ({ default: m.PhoneWifiDropPage }))
);
const PhotoTvAmbientPage = React.lazy(() =>
  import("./apps/photos/pages/PhotoTvAmbientPage").then((m) => ({ default: m.PhotoTvAmbientPage }))
);
const CookModePage = React.lazy(() =>
  import("./apps/chef/pages/CookModePage").then((m) => ({ default: m.CookModePage }))
);

export function App() {
  const [hash, setHash] = useState<string>(() => window.location.hash || "");
  const [systemSettings, setSystemSettings] = useState<SystemSettingsResponse | null>(null);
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
      .then(setSystemSettings)
      .catch(() => {
        // Non-fatal: fall back to all registered apps enabled
      });
  }, []);

  useEffect(() => {
    const onHashChange = () => {
      setHash(window.location.hash || "");
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "auto" });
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

  const navigateHash = useCallback((targetHash: string) => {
    if (window.location.hash !== targetHash) {
      window.location.hash = targetHash;
    } else {
      setHash(targetHash);
    }
  }, []);

  // Redirect bare root ("", "#", "#/") to the first enabled app if default is disabled
  useEffect(() => {
    const clean = (hash || "").trim();
    const isRoot = clean === "" || clean === "#" || clean === "#/";
    if (!isRoot || route.isSystem || route.isCompanion || !route.appId) return;
    const targetEnabled = enabledApps.some((a) => a.id === route.appId);
    if (!targetEnabled && enabledApps[0]) {
      navigateHash(enabledApps[0].defaultHash);
    }
  }, [hash, route, enabledApps, navigateHash]);

  useEffect(() => {
    if (!route.isSystem && !route.isCompanion && route.appId && enabledApps.some((a) => a.id === route.appId)) {
      setLastAppId(route.appId);
    }
    if (!route.isSystem && !route.isCompanion && hash) {
      setLastNonSystemHash(hash);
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
    if (route.isSystem) {
      return enabledApps.find((a) => a.id === lastAppId) ?? enabledApps[0];
    }
    return enabledApps.find((a) => a.id === route.appId) ?? routeManifest;
  }, [route.isSystem, route.appId, enabledApps, lastAppId, routeManifest]);

  const isRouteAppEnabled = useMemo(() => {
    if (route.isSystem) return true;
    return enabledApps.some((a) => a.id === routeManifest.id);
  }, [route.isSystem, enabledApps, routeManifest.id]);

  useEffect(() => {
    document.title = route.isSystem
      ? "System Settings — Credenza"
      : route.isCompanion
      ? "Credenza — Desk Companion"
      : isPopout && routeManifest.id === "sidequest"
      ? "Sidequest Companion — Live Map"
      : routeManifest.pageTitle;
  }, [route.isSystem, route.isCompanion, isPopout, routeManifest.id, routeManifest.pageTitle]);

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
        navigateHash(lastNonSystemHash || sidebarApp.defaultHash);
      }
    } else {
      navigateHash("#/system");
    }
  }, [route.isSystem, navigateHash, lastNonSystemHash, sidebarApp.defaultHash]);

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
  const cleanStandaloneHash = hash.trim().toLowerCase().split("?")[0];

  if (cleanStandaloneHash === "#/photos/upload") {
    return (
      <Suspense fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Darkroom Drop...</div>}>
        <PhoneWifiDropPage onNavigateHash={navigateHash} />
      </Suspense>
    );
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
          onExit={() => navigateHash("#/chef/vault")}
          onNavigateHash={navigateHash}
        />
      </Suspense>
    );
  }

  if (route.isCompanion) {
    return (
      <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#060a13] text-slate-100">
        <Suspense
          fallback={<div className="py-16 text-center text-sm text-slate-400">Loading Desk Companion...</div>}
        >
          <CredenzaCompanionDeck hash={hash} onNavigateHash={navigateHash} />
        </Suspense>
      </div>
    );
  }

  if (isPopout && !route.isSystem && isRouteAppEnabled) {
    return (
      <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#070b14] text-slate-100">
        <Suspense
          fallback={<div className="py-16 text-center text-sm text-slate-400">Loading app...</div>}
        >
          <ActiveAppComponent
            activeTab={route.tab}
            hash={hash}
            onNavigateHash={navigateHash}
          />
        </Suspense>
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
        systemSettings={systemSettings}
        onNavigateHash={navigateHash}
        onSwitchApp={handleSwitchApp}
        onToggleSystem={handleToggleSystem}
      />

      <div className="flex-1 flex flex-col min-w-0">
        {route.isSystem ? (
          <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
            <SystemSettingsPage
              ref={systemSettingsRef}
              onSettingsSaved={setSystemSettings}
              onExit={() => navigateHash(lastNonSystemHash || sidebarApp.defaultHash)}
            />
          </main>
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
      <MetisGlobalWidget
        activeAppId={routeManifest.id}
        activeTab={route.tab}
        hash={hash}
        onNavigateHash={navigateHash}
      />
    </div>
  );
}

export default App;
