import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlphaLockGate } from "./apps/stocks/components/AlphaLockGate";
import { coreApi, notifyAlphaLockChanged } from "./core/api";
import { MetisGlobalWidget } from "./core/components/MetisGlobalWidget";
import { QuickTodoSheet } from "./core/components/QuickTodoSheet";
import { SurfaceZoomHud, useSurfaceZoom } from "./core/hooks/useSurfaceZoom";
import { SystemSettingsPage, type SystemSettingsPageHandle } from "./core/pages/SystemSettingsPage";
import { normalizeCredenzaTheme, type CredenzaThemeId } from "./core/themes";
import type { AlphaLockStatus, SystemSettingsResponse } from "./core/types";
import { AlphaMobileBottomNav } from "./AlphaMobileBottomNav";
import { AlphaStandaloneSidebar } from "./AlphaStandaloneSidebar";
import { DemoBanner } from "./demo/DemoBanner";
import { IS_DEMO_MODE } from "./demo/isDemo";

const ALPHA_THEME_STORAGE_KEY = "alpha_standalone_theme";

const StocksApp = React.lazy(() =>
  import("./apps/stocks/StocksApp").then((m) => ({ default: m.StocksApp }))
);

function readStoredAlphaTheme(): CredenzaThemeId {
  try {
    return normalizeCredenzaTheme(localStorage.getItem(ALPHA_THEME_STORAGE_KEY) || "midnight");
  } catch {
    return "midnight";
  }
}

function writeStoredAlphaTheme(theme: CredenzaThemeId): void {
  try {
    localStorage.setItem(ALPHA_THEME_STORAGE_KEY, theme);
  } catch {
    // ignore storage errors
  }
}

function matchAlphaHash(rawHash: string): { isSystem: boolean; tab: string } {
  const clean = (rawHash || "#/home").split("?")[0].trim().toLowerCase();
  if (clean === "#/system" || clean.startsWith("#/system/")) {
    return { isSystem: true, tab: "system" };
  }
  if (clean === "" || clean === "#" || clean === "#/" || clean === "#/home" || clean === "#/stocks") {
    return { isSystem: false, tab: "home" };
  }
  if (
    clean === "#/screening" ||
    clean === "#/dashboard" ||
    clean === "#/watchlist" ||
    clean === "#/themes" ||
    clean === "#/lists"
  ) {
    return { isSystem: false, tab: "dashboard" };
  }
  if (clean === "#/portfolio") return { isSystem: false, tab: "portfolio" };
  if (clean === "#/endgame") return { isSystem: false, tab: "endgame" };
  if (clean === "#/metis-portfolio") return { isSystem: false, tab: "metis_portfolio" };
  if (clean === "#/prebuy" || clean === "#/antechamber") return { isSystem: false, tab: "prebuy" };
  if (clean === "#/markets" || clean === "#/sentiment") return { isSystem: false, tab: "markets" };
  if (clean === "#/heatmap") return { isSystem: false, tab: "heatmap" };
  if (clean === "#/macro") return { isSystem: false, tab: "macro" };
  if (clean === "#/news" || clean === "#/youtube" || clean === "#/insider") {
    return { isSystem: false, tab: "news" };
  }
  if (clean === "#/academy") return { isSystem: false, tab: "academy" };
  if (clean === "#/compare") return { isSystem: false, tab: "compare" };
  if (clean === "#/pt-builder" || clean === "#/target-lock" || clean.startsWith("#/pt-builder/")) {
    return { isSystem: false, tab: "pt_builder" };
  }
  if (clean === "#/stocks/agent" || clean === "#/agent") return { isSystem: false, tab: "stocks_agent" };
  if (clean === "#/settings") return { isSystem: false, tab: "settings" };
  if (clean.startsWith("#/stock/")) return { isSystem: false, tab: "detail" };
  return { isSystem: false, tab: "home" };
}

export function AlphaStandaloneApp() {
  const [hash, setHash] = useState<string>(() => window.location.hash || "#/home");
  const [uiTheme, setUiTheme] = useState<CredenzaThemeId>(() => readStoredAlphaTheme());
  const [previewTheme, setPreviewTheme] = useState<CredenzaThemeId | null>(null);
  const [alphaLock, setAlphaLock] = useState<AlphaLockStatus | null>(null);
  const [lastNonSystemHash, setLastNonSystemHash] = useState<string>(() => {
    const initial = window.location.hash || "#/home";
    return matchAlphaHash(initial).isSystem ? "#/home" : initial;
  });
  const settingsRef = useRef<SystemSettingsPageHandle | null>(null);
  const zoomState = useSurfaceZoom("alpha");

  const route = useMemo(() => matchAlphaHash(hash), [hash]);
  const activeTheme = previewTheme ?? uiTheme;

  useEffect(() => {
    document.documentElement.setAttribute("data-credenza-theme", activeTheme);
    document.body.setAttribute("data-credenza-theme", activeTheme);
    document.documentElement.classList.add("dark");
  }, [activeTheme]);

  useEffect(() => {
    const onHash = () => {
      const next = window.location.hash || "#/home";
      setHash(next);
      if (!matchAlphaHash(next).isSystem) {
        setLastNonSystemHash(next);
      }
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    coreApi
      .getSystemSettings()
      .then((res) => {
        if (res.ui_theme) {
          const norm = normalizeCredenzaTheme(res.ui_theme);
          setUiTheme(norm);
          writeStoredAlphaTheme(norm);
        }
      })
      .catch(() => {
        // non-fatal
      });

    const syncAlphaLock = () => {
      coreApi
        .getAlphaLockStatus()
        .then(setAlphaLock)
        .catch(() => setAlphaLock({ enabled: false, unlocked: true }));
    };
    syncAlphaLock();
    window.addEventListener("alpha-lock:changed", syncAlphaLock);
    return () => window.removeEventListener("alpha-lock:changed", syncAlphaLock);
  }, []);

  useEffect(() => {
    document.title = route.isSystem
      ? "Alpha — System Settings"
      : "Alpha — Equity Research & Portfolio Terminal";
  }, [route.isSystem]);

  const handleNavigateHash = useCallback((nextHash: string) => {
    const target = nextHash || "#/home";
    if (window.location.hash !== target) {
      window.location.hash = target;
    } else {
      setHash(target);
    }
    if (!matchAlphaHash(target).isSystem) {
      setLastNonSystemHash(target);
    }
  }, []);

  const handleSettingsSaved = useCallback((updated: SystemSettingsResponse) => {
    if (updated.ui_theme) {
      const norm = normalizeCredenzaTheme(updated.ui_theme);
      setUiTheme(norm);
      writeStoredAlphaTheme(norm);
    }
    setPreviewTheme(null);
  }, []);

  const handleLockAlpha = useCallback(async () => {
    try {
      await coreApi.lockAlpha();
      notifyAlphaLockChanged();
    } catch {
      // ignore
    }
  }, []);

  const handleExitSystem = useCallback(() => {
    handleNavigateHash(lastNonSystemHash || "#/home");
  }, [handleNavigateHash, lastNonSystemHash]);

  const isAlphaBlocked = Boolean(alphaLock?.enabled && !alphaLock.unlocked && !route.isSystem);

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#0b1120] text-slate-100">
      {IS_DEMO_MODE && (
        <DemoBanner compact={false} onNavigateHash={handleNavigateHash} />
      )}

      <div className="flex-1 min-h-0 flex flex-col md:flex-row overflow-hidden">
        <AlphaStandaloneSidebar
          activeTab={route.tab}
          isSystemActive={route.isSystem}
          alphaLocked={Boolean(alphaLock?.enabled && !alphaLock.unlocked)}
          alphaLockEnabled={Boolean(alphaLock?.enabled)}
          onLockAlpha={handleLockAlpha}
          onNavigateHash={handleNavigateHash}
        />

        <main className="flex-1 min-w-0 h-full overflow-y-auto px-4 md:px-6 pt-3 pb-20 md:pb-6">
          {isAlphaBlocked ? (
            <AlphaLockGate
              otherApps={[]}
              onSwitchApp={() => {}}
              onUnlocked={() => {
                notifyAlphaLockChanged();
              }}
            />
          ) : route.isSystem ? (
            <SystemSettingsPage
              ref={settingsRef}
              standaloneAlpha
              onSettingsSaved={handleSettingsSaved}
              onThemePreview={setPreviewTheme}
              onExit={handleExitSystem}
            />
          ) : (
            <Suspense
              fallback={
                <div className="py-12 text-center text-sm text-slate-400">
                  Loading Alpha workspace...
                </div>
              }
            >
              <StocksApp
                activeTab={route.tab}
                hash={hash}
                onNavigateHash={handleNavigateHash}
              />
            </Suspense>
          )}
        </main>
      </div>

      <AlphaMobileBottomNav
        activeTab={route.tab}
        isSystemActive={route.isSystem}
        onNavigateHash={handleNavigateHash}
      />

      <MetisGlobalWidget
        activeAppId="stocks"
        activeTab={route.tab}
        hash={hash}
        onNavigateHash={handleNavigateHash}
      />
      <QuickTodoSheet onNavigateHash={handleNavigateHash} />

      <SurfaceZoomHud {...zoomState} />
    </div>
  );
}
