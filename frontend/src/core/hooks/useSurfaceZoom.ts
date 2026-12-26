import React, { useCallback, useEffect, useRef, useState } from "react";

export type SurfaceZoomSurface = "main" | "dock" | "alpha" | "briefcase";

const STORAGE_KEYS: Record<SurfaceZoomSurface, string> = {
  main: "credenza_surface_zoom_main",
  dock: "credenza_surface_zoom_dock",
  alpha: "alpha_standalone_surface_zoom",
  briefcase: "briefcase_standalone_surface_zoom",
};

const MIN_ZOOM = 0.65;
const MAX_ZOOM = 1.5;
const ZOOM_STEP = 0.05;
const DEFAULT_ZOOM = 1.0;

function clampZoom(raw: number): number {
  const clamped = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, raw));
  return Math.round(clamped * 100) / 100;
}

function readStoredZoom(surface: SurfaceZoomSurface): number {
  try {
    const raw = localStorage.getItem(STORAGE_KEYS[surface]);
    if (!raw) return DEFAULT_ZOOM;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed <= 0) return DEFAULT_ZOOM;
    return clampZoom(parsed);
  } catch {
    return DEFAULT_ZOOM;
  }
}

function applyRootZoom(scale: number): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const style = root.style as CSSStyleDeclaration & { zoom?: string };
  if (Math.abs(scale - 1) < 0.001) {
    style.zoom = "";
    root.style.removeProperty("--credenza-zoom");
    root.removeAttribute("data-surface-zoomed");
  } else {
    style.zoom = String(scale);
    root.style.setProperty("--credenza-zoom", String(scale));
    root.setAttribute("data-surface-zoomed", "1");
  }
}

export interface SurfaceZoomState {
  surface: SurfaceZoomSurface;
  scale: number;
  hudVisible: boolean;
  stepZoom: (delta: number) => void;
  resetZoom: () => void;
  setHudHovered: (hovered: boolean) => void;
}

export function useSurfaceZoom(surface: SurfaceZoomSurface): SurfaceZoomState {
  const [scale, setScale] = useState<number>(() => readStoredZoom(surface));
  const [hudVisible, setHudVisible] = useState(false);
  const [hudHovered, setHudHovered] = useState(false);
  const hideTimerRef = useRef<number | null>(null);

  const clearHideTimer = useCallback(() => {
    if (hideTimerRef.current !== null) {
      window.clearTimeout(hideTimerRef.current);
      hideTimerRef.current = null;
    }
  }, []);

  const flashHud = useCallback(() => {
    setHudVisible(true);
    clearHideTimer();
    hideTimerRef.current = window.setTimeout(() => {
      setHudVisible(false);
      hideTimerRef.current = null;
    }, 1800);
  }, [clearHideTimer]);

  // Keep HUD open while hovered; restart fade timer once pointer leaves
  useEffect(() => {
    if (hudHovered) {
      clearHideTimer();
    } else if (hudVisible) {
      clearHideTimer();
      hideTimerRef.current = window.setTimeout(() => {
        setHudVisible(false);
        hideTimerRef.current = null;
      }, 1800);
    }
  }, [hudHovered, hudVisible, clearHideTimer]);

  // Reload scale if route switches between Main and Dock within the same tab
  useEffect(() => {
    const next = readStoredZoom(surface);
    setScale(next);
    applyRootZoom(next);
  }, [surface]);

  // Sync CSS zoom & localStorage whenever scale changes
  useEffect(() => {
    applyRootZoom(scale);
    try {
      localStorage.setItem(STORAGE_KEYS[surface], String(scale));
    } catch {
      // ignore storage errors
    }
  }, [scale, surface]);

  // Sync changes across sibling windows/tabs of the same surface only
  useEffect(() => {
    const key = STORAGE_KEYS[surface];
    const onStorage = (ev: StorageEvent) => {
      if (ev.key !== key) return;
      setScale(readStoredZoom(surface));
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [surface]);

  const stepZoom = useCallback(
    (delta: number) => {
      setScale((prev) => clampZoom(prev + delta));
      flashHud();
    },
    [flashHud]
  );

  const resetZoom = useCallback(() => {
    setScale(DEFAULT_ZOOM);
    flashHud();
  }, [flashHud]);

  // Window input handlers: Ctrl/Cmd + Wheel, Ctrl/Cmd + +/-/0, Ctrl/Cmd + Middle-Click
  useEffect(() => {
    const onWheel = (ev: WheelEvent) => {
      if (!(ev.ctrlKey || ev.metaKey) || ev.deltaY === 0) return;
      ev.preventDefault();
      stepZoom(ev.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP);
    };

    const onKeyDown = (ev: KeyboardEvent) => {
      if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) return;
      if (ev.key === "=" || ev.key === "+") {
        ev.preventDefault();
        stepZoom(ZOOM_STEP);
      } else if (ev.key === "-" || ev.key === "_") {
        ev.preventDefault();
        stepZoom(-ZOOM_STEP);
      } else if (ev.key === "0") {
        ev.preventDefault();
        resetZoom();
      }
    };

    const onMouseDown = (ev: MouseEvent) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.button === 1) {
        ev.preventDefault();
        resetZoom();
      }
    };

    const onAuxClick = (ev: MouseEvent) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.button === 1) {
        ev.preventDefault();
      }
    };

    window.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onMouseDown);
    window.addEventListener("auxclick", onAuxClick);

    return () => {
      window.removeEventListener("wheel", onWheel);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("auxclick", onAuxClick);
      clearHideTimer();
    };
  }, [stepZoom, resetZoom, clearHideTimer]);

  return {
    surface,
    scale,
    hudVisible,
    stepZoom,
    resetZoom,
    setHudHovered,
  };
}

export const SurfaceZoomHud: React.FC<SurfaceZoomState> = ({
  surface,
  scale,
  hudVisible,
  stepZoom,
  resetZoom,
  setHudHovered,
}) => {
  if (!hudVisible) return null;

  const pct = Math.round(scale * 100);
  const label = surface === "dock" ? "Dock" : "Main";

  return React.createElement(
    "div",
    {
      onMouseEnter: () => setHudHovered(true),
      onMouseLeave: () => setHudHovered(false),
      className:
        "fixed top-3 right-3 z-[70] no-print flex items-center gap-1.5 rounded-full border border-slate-700/90 bg-[#0d1424]/95 backdrop-blur px-2.5 py-1 text-[11px] text-slate-100 shadow-xl",
      role: "status",
      "aria-live": "polite",
    },
    React.createElement(
      "span",
      { className: "uppercase tracking-[0.12em] text-[9.5px] font-bold text-amber-300/90 px-1" },
      label
    ),
    React.createElement(
      "button",
      {
        type: "button",
        onClick: () => stepZoom(-ZOOM_STEP),
        className:
          "w-5 h-5 rounded-full border border-slate-700 bg-slate-900/90 hover:border-slate-500 text-slate-200 flex items-center justify-center font-mono leading-none transition-colors",
        title: "Zoom out (Ctrl + -)",
      },
      "−"
    ),
    React.createElement(
      "span",
      { className: "font-mono tabular-nums font-semibold min-w-[3.1rem] text-center text-slate-100" },
      `${pct}%`
    ),
    React.createElement(
      "button",
      {
        type: "button",
        onClick: () => stepZoom(ZOOM_STEP),
        className:
          "w-5 h-5 rounded-full border border-slate-700 bg-slate-900/90 hover:border-slate-500 text-slate-200 flex items-center justify-center font-mono leading-none transition-colors",
        title: "Zoom in (Ctrl + +)",
      },
      "+"
    ),
    React.createElement(
      "button",
      {
        type: "button",
        onClick: resetZoom,
        disabled: pct === 100,
        className:
          "px-1.5 py-0.5 rounded-full border border-slate-700 bg-slate-900/90 hover:border-amber-500/50 hover:text-amber-200 disabled:opacity-40 text-[10px] font-mono text-slate-300 transition-colors",
        title: "Reset to 100% (Ctrl + 0 or Ctrl + Middle-Click)",
      },
      "100%"
    )
  );
};
