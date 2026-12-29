import React, { useEffect, useMemo, useRef, useState } from "react";
import { Bookmark, Check, ChevronDown, ChevronRight, ChevronsUpDown, Lock, Menu, Monitor, PanelLeftClose, PanelLeftOpen, Plus, Power, Search, Sparkles, Tv, Wrench, X } from "lucide-react";
import { CredenzaLogo } from "./CredenzaLogo";

interface MetisSidebarStatus {
  open: boolean;
  liveStatus: string;
  wakeListening: boolean;
  unreadCount: number;
}

const SidebarMetisButton: React.FC<{ isActive?: boolean; onClick?: () => void }> = ({ isActive = false, onClick }) => {
  const [status, setStatus] = useState<MetisSidebarStatus>({
    open: false,
    liveStatus: "idle",
    wakeListening: false,
    unreadCount: 0,
  });

  useEffect(() => {
    const onStatus = (ev: Event) => {
      const detail = (ev as CustomEvent<Partial<MetisSidebarStatus>>).detail;
      if (!detail) return;
      setStatus({
        open: Boolean(detail.open),
        liveStatus: detail.liveStatus ?? "idle",
        wakeListening: Boolean(detail.wakeListening),
        unreadCount: Number(detail.unreadCount ?? 0),
      });
    };
    window.addEventListener("metis:status-update", onStatus);
    return () => window.removeEventListener("metis:status-update", onStatus);
  }, []);

  const liveActive = status.liveStatus !== "idle";
  const highlighted = isActive || status.open;
  return (
    <button
      type="button"
      onClick={() => onClick?.()}
      title={isActive ? "Close Metis Studio" : "Open full-page Metis Studio (#/metis)"}
      className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
        highlighted
          ? "bg-violet-500/15 text-violet-200 border border-violet-500/35"
          : "text-slate-300 hover:text-violet-200 hover:bg-violet-500/10 border border-transparent hover:border-violet-500/25"
      }`}
    >
      <span className="flex items-center gap-2.5 min-w-0">
        <span className={`shrink-0 ${liveActive ? "text-emerald-400" : status.wakeListening ? "text-cyan-400" : "text-violet-400"}`}>
          <Sparkles className="w-4 h-4" />
        </span>
        <span className="leading-snug text-left">Metis Studio</span>
      </span>
      <span className="flex items-center gap-1.5 shrink-0">
        <span
          className={`w-2 h-2 rounded-full ${
            liveActive
              ? "bg-emerald-400 animate-ping"
              : status.wakeListening
              ? "bg-cyan-400 animate-pulse"
              : "bg-slate-600"
          }`}
        />
        {status.unreadCount > 0 && (
          <span className="px-1.5 py-0.5 rounded-full bg-amber-500 text-slate-950 text-[10px] font-black leading-none">
            {status.unreadCount}
          </span>
        )}
      </span>
    </button>
  );
};

const SIDEBAR_COLLAPSED_KEY = "app_suite_sidebar_collapsed";
const SIDEBAR_GROUPS_COLLAPSED_KEY = "credenza_sidebar_groups_collapsed";
import { useWatchRoomTvDevices } from "../../apps/watchroom/tvStore";
import { coreApi } from "../api";
import { APP_CATEGORIES } from "../registry";
import type { AppManifest, LocalLlmProbeResponse, SystemSettingsResponse } from "../types";

interface Props {
  apps: AppManifest[];
  activeApp: AppManifest;
  activeTab: string;
  isSystemActive: boolean;
  isBriefingActive?: boolean;
  isMetisActive?: boolean;
  systemSettings?: SystemSettingsResponse | null;
  alphaLocked?: boolean;
  onNavigateHash: (hash: string) => void;
  onSwitchApp: (app: AppManifest) => void;
  onToggleSystem?: () => void;
  onToggleMetis?: () => void;
}

function formatShortModelName(raw: string): string {
  return (raw || "")
    .trim()
    .replace(/^[^/]+\//, "")
    .replace(/-GGUF(?=(:|$))/i, "");
}

const SidebarAiStatus: React.FC<{
  activeAppId: string;
  isSystemActive: boolean;
  systemSettings?: SystemSettingsResponse | null;
  onOpenSettings: () => void;
}> = ({ activeAppId, isSystemActive, systemSettings, onOpenSettings }) => {
  const [probe, setProbe] = useState<LocalLlmProbeResponse | null>(null);
  const [probing, setProbing] = useState(false);

  const localEnabled = Boolean(systemSettings?.local_llm_enabled);
  const localUrl = (systemSettings?.local_llm_url || "http://127.0.0.1:8081").trim();
  const localModelCfg = (systemSettings?.local_llm_model || "").trim();

  useEffect(() => {
    if (!localEnabled) {
      setProbe(null);
      setProbing(false);
      return;
    }

    let cancelled = false;
    const runProbe = async () => {
      if (document.hidden) return;
      if (!cancelled) setProbing(true);
      try {
        const res = await coreApi.probeLocalLlm({
          url: localUrl,
          model: localModelCfg,
          run_test: false,
        });
        if (!cancelled) setProbe(res);
      } catch {
        if (!cancelled) {
          setProbe({
            reachable: false,
            url: localUrl,
            models: [],
            loaded_model: "",
            selected_model: localModelCfg,
            test_reply: "",
            error: "Probe failed",
          });
        }
      } finally {
        if (!cancelled) setProbing(false);
      }
    };

    runProbe();
    const timer = window.setInterval(runProbe, 120000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [localEnabled, localUrl, localModelCfg]);

  if (!systemSettings) {
    return null;
  }

  let effectiveMode: "cloud" | "hybrid" | "local_only" = "cloud";
  if (localEnabled) {
    const appOverride = !isSystemActive
      ? (systemSettings.local_llm_app_routes?.[activeAppId] || "inherit").toLowerCase()
      : "inherit";
    if (appOverride === "cloud") {
      effectiveMode = "cloud";
    } else if (appOverride === "local") {
      effectiveMode = "hybrid";
    } else if (appOverride === "local_only") {
      effectiveMode = "local_only";
    } else {
      const globalRoute = (systemSettings.local_llm_routing || "hybrid").toLowerCase();
      effectiveMode =
        globalRoute === "local_only"
          ? "local_only"
          : globalRoute === "cloud"
          ? "cloud"
          : "hybrid";
    }
  }

  const geminiConfigured = Boolean(systemSettings.gemini_api_key_configured);
  const geminiModelId = systemSettings.gemini_model || "gemini-3.5-flash-lite";
  const geminiLabel =
    systemSettings.available_gemini_models?.find((m) => m.id === geminiModelId)?.label ||
    geminiModelId;

  const isCheckingLocal =
    localEnabled && (probe === null || (probing && !probe.reachable && !probe.error));
  const localReachable = Boolean(localEnabled && probe?.reachable);
  const fullLocalModel = localReachable
    ? probe?.selected_model || probe?.loaded_model || localModelCfg || "Local LLM"
    : "";
  const localMatchedMeta = localReachable
    ? probe?.models.find((m) => m.id === fullLocalModel)
    : undefined;
  const vramPart =
    localMatchedMeta?.vram_gb != null ? ` · ${localMatchedMeta.vram_gb} GB` : "";

  let localDotClass = "bg-slate-600";
  let localText = "Off";
  let localTextClass = "text-slate-500";
  let localBadge: { text: string; cls: string } | null = null;

  if (!localEnabled) {
    localDotClass = "bg-slate-600";
    localText = "Off";
    localTextClass = "text-slate-500";
  } else if (isCheckingLocal) {
    localDotClass = "bg-amber-400 animate-pulse";
    localText = "Checking...";
    localTextClass = "text-slate-400";
  } else if (localReachable) {
    localDotClass = "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.85)]";
    localText = formatShortModelName(fullLocalModel);
    localTextClass = effectiveMode !== "cloud" ? "text-slate-100" : "text-slate-300";
    if (effectiveMode === "local_only") {
      localBadge = {
        text: "Only",
        cls: "text-emerald-300 bg-emerald-500/15 border border-emerald-500/30",
      };
    } else if (effectiveMode === "hybrid") {
      localBadge = {
        text: "Primary",
        cls: "text-emerald-300 bg-emerald-500/15 border border-emerald-500/30",
      };
    } else {
      localBadge = {
        text: "Idle",
        cls: "text-slate-400 bg-slate-800/80 border border-slate-700/60",
      };
    }
  } else {
    localDotClass = "bg-rose-400";
    localText = "Offline";
    localTextClass = "text-rose-300";
  }

  let cloudDotClass = "bg-slate-600";
  let cloudText = "No key";
  let cloudTextClass = "text-slate-500";
  let cloudBadge: { text: string; cls: string } | null = null;

  if (geminiConfigured) {
    cloudText = geminiLabel;
    if (effectiveMode === "cloud") {
      cloudDotClass = "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]";
      cloudTextClass = "text-slate-100";
      cloudBadge = {
        text: "Primary",
        cls: "text-cyan-300 bg-cyan-500/15 border border-cyan-500/30",
      };
    } else if (effectiveMode === "hybrid") {
      const localDownFallbackActive = localEnabled && !isCheckingLocal && !localReachable;
      if (localDownFallbackActive) {
        cloudDotClass = "bg-amber-400 shadow-[0_0_6px_rgba(251,191,36,0.6)]";
        cloudTextClass = "text-slate-100";
        cloudBadge = {
          text: "Active",
          cls: "text-amber-300 bg-amber-500/15 border border-amber-500/30",
        };
      } else {
        cloudDotClass = "bg-emerald-400 shadow-[0_0_6px_rgba(52,211,153,0.55)]";
        cloudTextClass = "text-slate-300";
        cloudBadge = {
          text: "Fallback",
          cls: "text-slate-300 bg-slate-800/90 border border-slate-700/70",
        };
      }
    } else {
      cloudDotClass = "bg-emerald-400/45";
      cloudTextClass = "text-slate-400";
      cloudBadge = {
        text: "Paused",
        cls: "text-slate-500 bg-slate-800/60 border border-slate-800",
      };
    }
  }

  const localSummary = localReachable
    ? `${fullLocalModel}${vramPart} @ ${probe?.url || localUrl}`
    : localEnabled
    ? `${localUrl} (${isCheckingLocal ? "checking" : probe?.error || "offline"})`
    : "Disabled";
  const cloudSummary = geminiConfigured ? geminiModelId : "Not configured";
  const tooltipText = `App route: ${effectiveMode}\nLocal: ${localSummary}\nCloud: ${cloudSummary}`;

  return (
    <button
      type="button"
      onClick={onOpenSettings}
      title={tooltipText}
      className="w-full rounded-lg bg-slate-900/75 hover:bg-slate-800/80 border border-slate-800/90 px-2.5 py-2 space-y-1.5 text-left transition"
    >
      <div className="flex items-center gap-2 min-w-0">
        <span className={`w-2 h-2 rounded-full shrink-0 ${localDotClass}`} />
        <span className="text-[9.5px] uppercase tracking-wider text-slate-500 w-9 shrink-0">
          Local
        </span>
        <span className={`text-[11px] font-medium truncate flex-1 ${localTextClass}`}>
          {localText}
        </span>
        {localBadge && (
          <span className={`text-[9px] px-1 py-0.5 rounded shrink-0 leading-none ${localBadge.cls}`}>
            {localBadge.text}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 min-w-0">
        <span className={`w-2 h-2 rounded-full shrink-0 ${cloudDotClass}`} />
        <span className="text-[9.5px] uppercase tracking-wider text-slate-500 w-9 shrink-0">
          Cloud
        </span>
        <span className={`text-[11px] font-medium truncate flex-1 ${cloudTextClass}`}>
          {cloudText}
        </span>
        {cloudBadge && (
          <span className={`text-[9px] px-1 py-0.5 rounded shrink-0 leading-none ${cloudBadge.cls}`}>
            {cloudBadge.text}
          </span>
        )}
      </div>
    </button>
  );
};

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
  isBriefingActive = false,
  isMetisActive = false,
  systemSettings,
  alphaLocked = false,
  onNavigateHash,
  onSwitchApp,
  onToggleSystem,
  onToggleMetis,
}) => {
  const handleSystemClick = () => (onToggleSystem ? onToggleSystem() : onNavigateHash("#/system"));
  const handleMetisClick = () => (onToggleMetis ? onToggleMetis() : onNavigateHash("#/metis"));
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "true";
    } catch {
      return false;
    }
  });
  const [metisSidebarOverride, setMetisSidebarOverride] = useState<boolean | null>(null);
  useEffect(() => {
    if (!isMetisActive) {
      setMetisSidebarOverride(null);
    }
  }, [isMetisActive]);
  const effectiveCollapsed = isMetisActive ? (metisSidebarOverride ?? true) : collapsed;
  const switcherRef = useRef<HTMLDivElement>(null);
  const [deskOpen, setDeskOpen] = useState(false);
  const deskPopupRef = useRef<Window | null>(null);
  const lastCompanionHeartbeatRef = useRef<number>(0);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    let ch: BroadcastChannel | null = null;
    try {
      ch = new BroadcastChannel("credenza-companion");
      ch.onmessage = (ev: MessageEvent) => {
        if (ev.data?.type === "companion_presence") {
          if (ev.data.open === true) {
            lastCompanionHeartbeatRef.current = Date.now();
            setDeskOpen(true);
          } else if (ev.data.open === false) {
            lastCompanionHeartbeatRef.current = 0;
            deskPopupRef.current = null;
            setDeskOpen(false);
          }
        }
      };
      ch.postMessage({ type: "companion_ping" });
      return () => {
        ch?.close();
      };
    } catch {
      return undefined;
    }
  }, []);

  useEffect(() => {
    if (!deskOpen) return;
    const timer = window.setInterval(() => {
      if (deskPopupRef.current && deskPopupRef.current.closed) {
        deskPopupRef.current = null;
        lastCompanionHeartbeatRef.current = 0;
        setDeskOpen(false);
        return;
      }
      if (
        lastCompanionHeartbeatRef.current > 0 &&
        Date.now() - lastCompanionHeartbeatRef.current > 12000
      ) {
        lastCompanionHeartbeatRef.current = 0;
        setDeskOpen(false);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [deskOpen]);

  const handleToggleDeskCompanion = () => {
    const isAlreadyOpen = deskOpen || Boolean(deskPopupRef.current && !deskPopupRef.current.closed);
    if (isAlreadyOpen) {
      if (typeof BroadcastChannel !== "undefined") {
        try {
          const ch = new BroadcastChannel("credenza-companion");
          ch.postMessage({ type: "close_companion" });
          ch.close();
        } catch {
          // ignore
        }
      }
      if (deskPopupRef.current && !deskPopupRef.current.closed) {
        try {
          deskPopupRef.current.close();
        } catch {
          // ignore
        }
      }
      deskPopupRef.current = null;
      lastCompanionHeartbeatRef.current = 0;
      setDeskOpen(false);
      return;
    }
    const params = new URLSearchParams({ popout: "1", app: activeApp.id, automove: "1" });
    const url = `${window.location.origin}${window.location.pathname}#/companion?${params.toString()}`;
    const popupWidth = Math.min(2560, Math.max(1280, window.screen.availWidth - 40));
    const pop = window.open(
      url,
      "credenza-desk-companion",
      `popup=yes,width=${popupWidth},height=680,menubar=no,toolbar=no,location=no,status=no,resizable=yes`
    );
    if (pop) {
      deskPopupRef.current = pop;
      lastCompanionHeartbeatRef.current = Date.now();
      setDeskOpen(true);
      pop.focus();
    }
  };

  const toggleCollapsed = () => {
    if (isMetisActive) {
      setMetisSidebarOverride((prev) => {
        const next = !(prev ?? true);
        if (next) setSwitcherOpen(false);
        return next;
      });
      return;
    }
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
    const onToggleMobileDrawer = () => setMobileOpen((o) => !o);
    window.addEventListener("credenza:toggle-mobile-drawer", onToggleMobileDrawer);
    return () => window.removeEventListener("credenza:toggle-mobile-drawer", onToggleMobileDrawer);
  }, []);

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

  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>(() => {
    try {
      const raw = localStorage.getItem(SIDEBAR_GROUPS_COLLAPSED_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") return parsed as Record<string, boolean>;
      }
    } catch {
      // ignore storage failures
    }
    return {};
  });

  const toggleGroupCollapsed = (groupId: string) => {
    setCollapsedGroups((prev) => {
      const next = { ...prev, [groupId]: !prev[groupId] };
      try {
        localStorage.setItem(SIDEBAR_GROUPS_COLLAPSED_KEY, JSON.stringify(next));
      } catch {
        // ignore storage failures
      }
      return next;
    });
  };

  const groupedApps = useMemo(
    () =>
      APP_CATEGORIES.map((cat) => ({
        ...cat,
        apps: sortedApps.filter((a) => (a.category || "home") === cat.id),
      })).filter((g) => g.apps.length > 0),
    [sortedApps]
  );

  const openSystemTab = (tabId: "server" | "ai") => {
    setMobileOpen(false);
    try {
      sessionStorage.setItem("credenza_system_tab", tabId);
    } catch {
      // ignore storage error
    }
    if (!isSystemActive) {
      onNavigateHash("#/system");
    }
    window.setTimeout(() => {
      window.dispatchEvent(new CustomEvent("credenza:open-system-tab", { detail: tabId }));
    }, 30);
  };

  return (
    <>
      {/* Mobile top bar */}
      <header className="md:hidden sticky top-0 z-40 h-12 bg-[#0d1424] border-b border-slate-800 px-3 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <div
            className={`w-7 h-7 rounded-md bg-gradient-to-br ${
              isBriefingActive
                ? "bg-[#080d18] border border-[#e5c17b]/40"
                : isMetisActive
                ? "from-violet-600 to-amber-500 text-white"
                : isSystemActive
                ? "from-slate-600 to-slate-700 text-slate-100"
                : activeApp.badgeCls
            } flex items-center justify-center font-bold shrink-0`}
          >
            {isBriefingActive ? (
              <CredenzaLogo size={18} />
            ) : isMetisActive ? (
              <Sparkles className="w-4 h-4" />
            ) : isSystemActive ? (
              <Wrench className="w-4 h-4" />
            ) : (
              activeApp.icon
            )}
          </div>
          <div className="min-w-0">
            <div className="text-xs font-bold tracking-tight text-slate-100 truncate">
              {isBriefingActive ? "Front Page" : isMetisActive ? "Metis Studio" : isSystemActive ? "System Settings" : activeApp.name}
            </div>
            <div className="text-[10px] text-slate-400 truncate">
              {isBriefingActive
                ? "The Credenza Chronicle"
                : isMetisActive
                ? "Chat, Debate & Nooner"
                : isSystemActive
                ? "Preferences, AI & Jobs"
                : activeApp.navItems.find((n) => n.id === activeTab)?.label ?? activeApp.subtitle}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("credenza:open-metis-status"))}
            aria-label="Open Metis status, mood and sleep controls"
            className="min-h-[36px] px-2 rounded-lg bg-violet-500/15 border border-violet-500/35 text-violet-200 hover:bg-violet-500/25 inline-flex items-center gap-1 text-[11px] font-bold touch-manipulation transition"
          >
            <Sparkles className="w-3.5 h-3.5 text-amber-300 shrink-0" />
            <span>Metis</span>
          </button>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("credenza:open-command-palette"))}
            aria-label="Search Credenza"
            className="min-h-[36px] min-w-[36px] flex items-center justify-center rounded-lg bg-slate-900 border border-slate-700 text-slate-300 hover:text-cyan-300 hover:bg-slate-800 touch-manipulation transition"
          >
            <Search className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("credenza:open-clip-inbox"))}
            aria-label="Open Clip Stash"
            className="min-h-[36px] min-w-[36px] flex items-center justify-center rounded-lg bg-slate-900 border border-slate-700 text-slate-300 hover:text-amber-300 hover:bg-slate-800 touch-manipulation transition"
          >
            <Bookmark className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen((o) => !o)}
            aria-label={mobileOpen ? "Close menu" : "Open menu"}
            className="min-h-[36px] min-w-[36px] flex items-center justify-center rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:bg-slate-800 touch-manipulation transition"
          >
            {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {/* Mobile active-app horizontal quick sub-tab strip */}
      {!isBriefingActive && !isMetisActive &&
        !isSystemActive &&
        activeApp.navItems.length > 1 &&
        !(activeApp.id === "stocks" && alphaLocked) && (
          <div className="md:hidden sticky top-12 z-30 bg-[#0b1120]/95 backdrop-blur-sm border-b border-slate-800/80 px-2.5 py-1.5 flex items-center gap-1.5 overflow-x-auto no-scrollbar shrink-0">
            {activeApp.navItems.map((item) => {
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onNavigateHash(item.hash)}
                  className={`shrink-0 whitespace-nowrap px-2.5 py-1.5 rounded-lg text-[11.5px] font-semibold flex items-center gap-1.5 transition touch-manipulation ${
                    active
                      ? activeApp.activeNavCls
                      : "bg-slate-900/75 border border-slate-800/90 text-slate-400 hover:text-slate-100"
                  }`}
                >
                  <span className="shrink-0">{item.icon}</span>
                  <span>{item.label}</span>
                </button>
              );
            })}
          </div>
        )}

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative w-72 max-w-[85vw] h-full bg-[#0d1424] border-r border-slate-800 flex flex-col justify-between overflow-y-auto z-10">
            <div>
              <div className="h-12 px-2.5 border-b border-slate-800 flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    onNavigateHash("#/");
                  }}
                  title="Open The Credenza Chronicle Front Page (#/)"
                  className={`flex-1 min-w-0 flex items-center gap-2 px-2 py-1.5 rounded-lg transition text-left ${
                    isBriefingActive
                      ? "bg-[#e5c17b]/15 text-[#e5c17b] border border-[#e5c17b]/35"
                      : "text-slate-100 hover:bg-slate-800/70 border border-transparent"
                  }`}
                >
                  <CredenzaLogo size={20} badge className="shrink-0" />
                  <span className="text-[12.5px] font-bold tracking-[0.16em] uppercase truncate">
                    CREDENZA
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setMobileOpen(false)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 shrink-0"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="p-3 border-b border-slate-800 space-y-2">
                <div className="px-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Switch App
                </div>
                {groupedApps.map((group) => {
                  const isCollapsed = Boolean(collapsedGroups[group.id]);
                  const hasActiveApp = !isSystemActive && !isBriefingActive && !isMetisActive && group.apps.some((a) => a.id === activeApp.id);
                  return (
                    <div key={group.id} className="space-y-0.5">
                      <button
                        type="button"
                        onClick={() => toggleGroupCollapsed(group.id)}
                        className="w-full flex items-center justify-between px-1.5 py-1 rounded-md text-[10px] font-bold uppercase tracking-wider text-slate-400 hover:text-slate-200 hover:bg-slate-800/50 transition"
                      >
                        <span className="flex items-center gap-1.5 min-w-0">
                          {isCollapsed ? (
                            <ChevronRight className="w-3 h-3 text-slate-500 shrink-0" />
                          ) : (
                            <ChevronDown className="w-3 h-3 text-slate-500 shrink-0" />
                          )}
                          <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${group.dotCls}`} />
                          <span className="truncate">{group.label}</span>
                        </span>
                        {isCollapsed && hasActiveApp && (
                          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 shrink-0" title="Active workspace inside" />
                        )}
                      </button>
                      {!isCollapsed &&
                        group.apps.map((app) => {
                          const isSelected = app.id === activeApp.id && !isSystemActive && !isBriefingActive && !isMetisActive;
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
                                {app.id === "stocks" && alphaLocked && (
                                  <span title="Alpha is PIN-locked">
                                    <Lock className="w-3 h-3 text-amber-400 shrink-0" />
                                  </span>
                                )}
                              </div>
                              {isSelected && <Check className="w-3.5 h-3.5 text-cyan-400 shrink-0" />}
                            </button>
                          );
                        })}
                    </div>
                  );
                })}
              </div>

              <nav className="p-3 space-y-1">
                {!isSystemActive && !isBriefingActive && !isMetisActive && activeApp.id === "stocks" && alphaLocked ? (
                  <div className="px-2.5 py-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200 flex items-center gap-2">
                    <Lock className="w-3.5 h-3.5 shrink-0" />
                    <span>Locked · Enter PIN to view</span>
                  </div>
                ) : (
                  activeApp.navItems.map((item) => {
                    const active = !isSystemActive && !isBriefingActive && !isMetisActive && activeTab === item.id;
                    return (
                      <React.Fragment key={item.id}>
                        {item.section && (
                          <div className="px-2.5 pt-3 pb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                            {item.section}
                          </div>
                        )}
                        <button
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
                      </React.Fragment>
                    );
                  })
                )}
              </nav>
            </div>

            <div className="p-3 border-t border-slate-800 space-y-1">
              <SidebarMetisButton
                isActive={isMetisActive}
                onClick={() => {
                  setMobileOpen(false);
                  handleMetisClick();
                }}
              />
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  handleSystemClick();
                }}
                title={isSystemActive ? "Save & close System Settings" : "Open System Settings"}
                className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
                  isSystemActive
                    ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent hover:border-slate-700/60"
                }`}
              >
                <Wrench className={`w-4 h-4 shrink-0 ${isSystemActive ? "text-cyan-300" : "text-slate-400"}`} />
                <span>System Settings</span>
              </button>
              <div className="pt-2 px-1 text-[11px] text-slate-500 flex items-center justify-between gap-2 border-t border-slate-800/80">
                <span
                  title={__APP_COMMIT__ ? `Credenza ${__APP_VERSION__} (${__APP_COMMIT__})` : `Credenza ${__APP_VERSION__}`}
                  className="rounded border border-slate-700/80 bg-slate-900/80 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-slate-400"
                >
                  {__APP_VERSION__}
                </span>
                <button
                  type="button"
                  onClick={() => openSystemTab("server")}
                  title="Server Control (System Settings → Server)"
                  aria-label="Open Server Control in System Settings"
                  className="p-1 rounded-md border border-transparent text-slate-400 hover:text-cyan-300 hover:bg-slate-800 transition"
                >
                  <Power className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Desktop floating reopen button when collapsed */}
      {effectiveCollapsed && (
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
          effectiveCollapsed ? "w-0 border-r-0 overflow-hidden" : "w-56 border-r border-slate-800"
        }`}
      >
      <div
        className={`w-56 h-full flex flex-col justify-between overflow-y-auto transition-all duration-200 ease-in-out ${
          effectiveCollapsed ? "-translate-x-full opacity-0 pointer-events-none" : "translate-x-0 opacity-100"
        }`}
      >
      <div>
        {/* Suite Brand Home (Front Page) + Collapse Toggle */}
        <div className="border-b border-slate-800 flex items-center h-12 px-2 gap-1">
          <button
            type="button"
            onClick={() => onNavigateHash("#/")}
            title="Open The Credenza Chronicle Front Page (#/)"
            className={`flex-1 min-w-0 h-9 px-2 rounded-lg flex items-center gap-2.5 transition text-left ${
              isBriefingActive
                ? "bg-[#e5c17b]/15 text-[#e5c17b] border border-[#e5c17b]/35"
                : "text-slate-100 hover:bg-slate-800/60 border border-transparent"
            }`}
          >
            <CredenzaLogo size={22} badge className="shrink-0" />
            <span className="text-[13px] font-bold tracking-[0.16em] uppercase truncate">
              CREDENZA
            </span>
          </button>
          <button
            type="button"
            onClick={toggleCollapsed}
            title="Hide sidebar (Ctrl+B)"
            aria-label="Hide sidebar"
            className="p-2 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition shrink-0"
          >
            <PanelLeftClose className="w-4 h-4" />
          </button>
        </div>

        {/* Quick Search & Clip Stash Row */}
        <div className="border-b border-slate-800 px-2 py-1.5 flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("credenza:open-command-palette"))}
            title="Universal Search & Actions (Ctrl+K)"
            className="flex-1 min-w-0 h-7 px-2 rounded-md bg-slate-900/90 hover:bg-slate-800 border border-slate-700/80 text-slate-400 hover:text-slate-100 flex items-center justify-between gap-1.5 text-[11px] transition"
          >
            <span className="flex items-center gap-1.5 min-w-0">
              <Search className="w-3 h-3 shrink-0" />
              <span className="truncate">Search…</span>
            </span>
            <kbd className="font-mono text-[9.5px] px-1 rounded bg-slate-800 text-slate-400 shrink-0">⌘K</kbd>
          </button>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("credenza:open-clip-inbox"))}
            title="Open Clip Stash Inbox"
            aria-label="Open Clip Stash Inbox"
            className="h-7 w-7 rounded-md bg-slate-900/90 hover:bg-slate-800 border border-slate-700/80 text-slate-400 hover:text-amber-300 flex items-center justify-center shrink-0 transition"
          >
            <Bookmark className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* App Switcher Dropdown */}
        <div ref={switcherRef} className="relative border-b border-slate-800 flex items-center h-12">
          <button
            type="button"
            onClick={() => setSwitcherOpen((o) => !o)}
            className="flex-1 min-w-0 h-full px-3 flex items-center justify-between gap-2 hover:bg-slate-800/50 transition text-left"
            title="Switch application"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div
                className={`w-7 h-7 rounded-lg bg-gradient-to-br ${activeApp.badgeCls} flex items-center justify-center font-bold shrink-0`}
              >
                {activeApp.icon}
              </div>
              <div className="min-w-0">
                <div className="text-[13px] font-bold tracking-tight text-slate-100 truncate flex items-center gap-1.5 leading-tight">
                  <span className="truncate">{activeApp.name}</span>
                  {activeApp.id === "stocks" && alphaLocked && (
                    <span title="Alpha is PIN-locked">
                      <Lock className="w-3 h-3 text-amber-400 shrink-0" />
                    </span>
                  )}
                </div>
                <div className="text-[10px] text-slate-400 truncate leading-tight">
                  {activeApp.subtitle}
                </div>
              </div>
            </div>
            <ChevronsUpDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          </button>

          {switcherOpen && (
            <div className="absolute left-2 right-2 top-12 mt-1 z-50 bg-[#0b1120] border border-slate-700 rounded-xl shadow-2xl p-1.5 space-y-1">
              <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                Switch App
              </div>
              <button
                type="button"
                onClick={() => {
                  setSwitcherOpen(false);
                  handleMetisClick();
                }}
                title={isMetisActive ? "Close Metis Studio" : "Open full-page Metis Studio (#/metis)"}
                className={`w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg text-left transition ${
                  isMetisActive
                    ? "bg-violet-500/15 border border-violet-500/35 text-violet-100"
                    : "hover:bg-slate-800/70 border border-transparent text-slate-300"
                }`}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <div className="w-7 h-7 rounded-md bg-gradient-to-br from-violet-600/80 to-amber-500/80 flex items-center justify-center text-white shrink-0">
                    <Sparkles className="w-3.5 h-3.5" />
                  </div>
                  <div className="min-w-0">
                    <div className="text-xs font-semibold truncate">Metis Studio</div>
                    <div className="text-[10px] text-slate-400 truncate">Chat, Debate &amp; Nooner</div>
                  </div>
                </div>
                {isMetisActive && <Check className="w-3.5 h-3.5 text-violet-300 shrink-0" />}
              </button>
              <div className="max-h-[calc(100vh-8rem)] overflow-y-auto space-y-2">
                {groupedApps.map((group) => {
                  const isCollapsed = Boolean(collapsedGroups[group.id]);
                  const hasActiveApp = !isSystemActive && !isBriefingActive && !isMetisActive && group.apps.some((a) => a.id === activeApp.id);
                  return (
                    <div key={group.id} className="space-y-0.5">
                      <button
                        type="button"
                        onClick={() => toggleGroupCollapsed(group.id)}
                        className="w-full flex items-center justify-between px-2 py-1 rounded-md text-[10px] font-bold uppercase tracking-wider text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 transition"
                      >
                        <span className="flex items-center gap-1.5 min-w-0">
                          {isCollapsed ? (
                            <ChevronRight className="w-3 h-3 text-slate-500 shrink-0" />
                          ) : (
                            <ChevronDown className="w-3 h-3 text-slate-500 shrink-0" />
                          )}
                          <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${group.dotCls}`} />
                          <span className="truncate">{group.label}</span>
                        </span>
                        {isCollapsed && hasActiveApp && (
                          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 shrink-0" title="Active workspace inside" />
                        )}
                      </button>
                      {!isCollapsed &&
                        group.apps.map((app) => {
                          const isSelected = app.id === activeApp.id && !isSystemActive && !isBriefingActive && !isMetisActive;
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
                                  <div className="text-xs font-semibold truncate flex items-center gap-1.5">
                                    <span className="truncate">{app.name}</span>
                                    {app.id === "stocks" && alphaLocked && (
                                      <span title="Alpha is PIN-locked">
                                        <Lock className="w-3 h-3 text-amber-400 shrink-0" />
                                      </span>
                                    )}
                                  </div>
                                  <div className="text-[10px] text-slate-400 truncate">{app.subtitle}</div>
                                </div>
                              </div>
                              {isSelected && <Check className="w-3.5 h-3.5 text-cyan-400 shrink-0" />}
                            </button>
                          );
                        })}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        <nav className="p-3 space-y-1">
          {!isSystemActive && !isBriefingActive && !isMetisActive && activeApp.id === "stocks" && alphaLocked ? (
            <div className="px-2.5 py-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200 flex items-center gap-2">
              <Lock className="w-3.5 h-3.5 shrink-0" />
              <span>Locked · Enter PIN to view</span>
            </div>
          ) : (
            activeApp.navItems.map((item) => {
              const active = !isSystemActive && !isBriefingActive && !isMetisActive && activeTab === item.id;
              return (
                <React.Fragment key={item.id}>
                  {item.section && (
                    <div className="px-2.5 pt-3 pb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                      {item.section}
                    </div>
                  )}
                  <button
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
                </React.Fragment>
              );
            })
          )}
        </nav>

        {activeApp.id === "watchroom" && (
          <WatchRoomSidebarTv onNavigateHash={onNavigateHash} />
        )}

        {activeApp.id === "sidequest" && (
          <div className="px-3 pb-2">
            <button
              type="button"
              onClick={() => {
                if (isSystemActive) {
                  onNavigateHash("#/sidequest/hub");
                  window.setTimeout(() => {
                    window.dispatchEvent(new CustomEvent("sidequest:open-add-game"));
                  }, 60);
                } else {
                  window.dispatchEvent(new CustomEvent("sidequest:open-add-game"));
                }
              }}
              className="w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-semibold text-left transition bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 border border-amber-500/35"
            >
              <span className="flex items-center gap-2 min-w-0">
                <Plus className="w-4 h-4 shrink-0 text-amber-300" />
                <span>Add / AI Game</span>
              </span>
            </button>
          </div>
        )}
      </div>

      <div className="mt-auto">
        <div className="px-3 pt-3 pb-3 border-t border-slate-800/80 space-y-1">
          <SidebarMetisButton isActive={isMetisActive} onClick={handleMetisClick} />
          <button
            type="button"
            onClick={handleToggleDeskCompanion}
            title={
              deskOpen
                ? "Close Desk Companion window"
                : "Open 2560x720 Desk Companion pop-out window (Clock, Weather, Timer, Tickers & Auto-Follow)"
            }
            className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
              deskOpen
                ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                : "text-slate-300 hover:text-cyan-200 hover:bg-cyan-500/10 border border-transparent hover:border-cyan-500/25"
            }`}
          >
            <span className="flex items-center gap-2.5 min-w-0">
              <span className={`shrink-0 ${deskOpen ? "text-cyan-300" : "text-cyan-400"}`}>
                <Monitor className="w-4 h-4" />
              </span>
              <span className="leading-snug text-left truncate">Desk Companion</span>
            </span>
          </button>

          <button
            onClick={handleSystemClick}
            title={isSystemActive ? "Save & close System Settings" : "Open System Settings"}
            className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[13px] font-medium text-left transition ${
              isSystemActive
                ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent hover:border-slate-700/60"
            }`}
          >
            <span className="flex items-center gap-2.5 min-w-0">
              <span className={`shrink-0 ${isSystemActive ? "text-cyan-300" : "text-slate-400"}`}>
                <Wrench className="w-4 h-4" />
              </span>
              <span className="leading-snug text-left">System Settings</span>
            </span>
          </button>
        </div>

        <div className="px-3 py-3 border-t border-slate-800/80 space-y-2.5">
          <SidebarAiStatus
            activeAppId={activeApp.id}
            isSystemActive={isSystemActive}
            systemSettings={systemSettings}
            onOpenSettings={() => openSystemTab("ai")}
          />
          <div className="px-1 text-[11px] text-slate-500 flex items-center justify-between gap-2">
            <span
              title={__APP_COMMIT__ ? `Credenza ${__APP_VERSION__} (${__APP_COMMIT__})` : `Credenza ${__APP_VERSION__}`}
              className="rounded border border-slate-700/80 bg-slate-900/80 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-slate-400"
            >
              {__APP_VERSION__}
            </span>
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => openSystemTab("server")}
                title="Server Control (System Settings → Server)"
                aria-label="Open Server Control in System Settings"
                className="p-1 rounded-md border border-transparent text-slate-400 hover:text-cyan-300 hover:bg-slate-800 transition"
              >
                <Power className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>
      </div>
    </aside>
    </>
  );
};
