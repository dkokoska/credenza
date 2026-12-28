import React, { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Activity, Check, CheckCircle2, Cpu, KeyRound, LayoutGrid, Lock, Palette, Save, Server, Shield, Wrench, X } from "lucide-react";
import { coreApi, notifyAlphaLockChanged } from "../api";
import { FolderTabShell } from "../components/FolderTabBar";
import { CREDENZA_THEMES, normalizeCredenzaTheme, type CredenzaThemeId } from "../themes";
import type {
  AlphaLockStatus,
  BackgroundJobsStatusResponse,
  LocalLlmProbeResponse,
  MarketRefreshScheduleConfig,
  SystemSettingsResponse,
} from "../types";
import { AlphaPinModal } from "../../apps/stocks/components/AlphaPinModal";
import { AiModelsTab } from "./system/AiModelsTab";
import { JobsScheduleTab } from "./system/JobsScheduleTab";
import { KeysHomeTab } from "./system/KeysHomeTab";
import { ServerTab } from "./system/ServerTab";
import { DEFAULT_MARKET_SCHEDULE, type SystemTabId } from "./system/shared";

const AppsTab = React.lazy(() =>
  import("./system/AppsTab").then((m) => ({ default: m.AppsTab }))
);

export interface SystemSettingsPageHandle {
  saveAndClose: () => Promise<void>;
}

interface Props {
  onSettingsSaved?: (updated: SystemSettingsResponse) => void;
  onThemePreview?: (theme: CredenzaThemeId | null) => void;
  onExit?: () => void;
  standaloneAlpha?: boolean;
  standaloneBriefcase?: boolean;
}

function stableMapEqual(
  a: Record<string, string | number | boolean> | undefined,
  b: Record<string, string | number | boolean> | undefined
): boolean {
  const keysA = Object.keys(a ?? {}).sort();
  const keysB = Object.keys(b ?? {}).sort();
  if (keysA.length !== keysB.length) return false;
  for (let i = 0; i < keysA.length; i += 1) {
    const k = keysA[i];
    if (k !== keysB[i] || a?.[k] !== b?.[k]) return false;
  }
  return true;
}

export const SystemSettingsPage = React.forwardRef<SystemSettingsPageHandle, Props>(
  (
    {
      onSettingsSaved,
      onThemePreview,
      onExit,
      standaloneAlpha = false,
      standaloneBriefcase = false,
    },
    ref
  ) => {
    const isBriefcaseOnly =
      standaloneBriefcase || import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
    const [activeTab, setActiveTab] = useState<SystemTabId>(() => {
      try {
        const queued = sessionStorage.getItem("credenza_system_tab") as SystemTabId | null;
        if (queued && ["ai", "jobs", "apps", "keys", "server"].includes(queued)) {
          sessionStorage.removeItem("credenza_system_tab");
          return queued;
        }
      } catch {
        // ignore storage errors
      }
      return "ai";
    });
    const [settings, setSettings] = useState<SystemSettingsResponse | null>(null);
    const [saving, setSaving] = useState(false);
    const [savedMsg, setSavedMsg] = useState(false);
    const [errorMsg, setErrorMsg] = useState<string | null>(null);

    // Draft API keys & home base
    const [newGeminiKey, setNewGeminiKey] = useState("");
    const [clearGeminiKey, setClearGeminiKey] = useState(false);
    const [newTmdbKey, setNewTmdbKey] = useState("");
    const [clearTmdbKey, setClearTmdbKey] = useState(false);
    const [newGplacesKey, setNewGplacesKey] = useState("");
    const [clearGplacesKey, setClearGplacesKey] = useState(false);
    const [newTmKey, setNewTmKey] = useState("");
    const [clearTmKey, setClearTmKey] = useState(false);
    const [newNpsKey, setNewNpsKey] = useState("");
    const [clearNpsKey, setClearNpsKey] = useState(false);
    const [newFirecrawlKey, setNewFirecrawlKey] = useState("");
    const [clearFirecrawlKey, setClearFirecrawlKey] = useState(false);
    const [newFinnhubKey, setNewFinnhubKey] = useState("");
    const [clearFinnhubKey, setClearFinnhubKey] = useState(false);
    const [homeCity, setHomeCity] = useState("");
    const [homeAirport, setHomeAirport] = useState("");

    // Draft AI models & Local LLM
    const [geminiModel, setGeminiModel] = useState("gemini-3.5-flash-lite");
    const [geminiLiveModel, setGeminiLiveModel] = useState("gemini-4-live");
    const [localLlmEnabled, setLocalLlmEnabled] = useState(false);
    const [localLlmUrl, setLocalLlmUrl] = useState("http://127.0.0.1:8081");
    const [localLlmModel, setLocalLlmModel] = useState("");
    const [localLlmRouting, setLocalLlmRouting] = useState("hybrid");
    const [localLlmAppRoutes, setLocalLlmAppRoutes] = useState<Record<string, string>>({});

    // Draft apps, theme, jobs & schedules
    const [uiTheme, setUiTheme] = useState<CredenzaThemeId>("midnight");
    const [enabledApps, setEnabledApps] = useState<Record<string, boolean>>({});
    const [backgroundJobs, setBackgroundJobs] = useState<Record<string, boolean>>({});
    const [jobIntervalsSec, setJobIntervalsSec] = useState<Record<string, number>>({});
    const [chefFluxBatchSize, setChefFluxBatchSize] = useState<number>(24);
    const [chefFluxGpuBatchSize, setChefFluxGpuBatchSize] = useState<number>(2);
    const [photosVisionBatchSize, setPhotosVisionBatchSize] = useState<number>(24);
    const [batchGpuLanePaused, setBatchGpuLanePaused] = useState<boolean>(false);
    const [marketSchedule, setMarketSchedule] =
      useState<MarketRefreshScheduleConfig>(DEFAULT_MARKET_SCHEDULE);

    // Live telemetry & probes
    const [jobsSnapshot, setJobsSnapshot] = useState<BackgroundJobsStatusResponse | null>(null);
    const [runningJobs, setRunningJobs] = useState<Record<string, boolean>>({});
    const [jobRunNotes, setJobRunNotes] = useState<Record<string, { ok: boolean; text: string }>>({});
    const [probingLocal, setProbingLocal] = useState(false);
    const [localProbe, setLocalProbe] = useState<LocalLlmProbeResponse | null>(null);

    // Alpha Privacy Lock state
    const [alphaLock, setAlphaLock] = useState<AlphaLockStatus | null>(null);
    const [pinModalOpen, setPinModalOpen] = useState(false);
    const [pinToast, setPinToast] = useState<{ tone: "ok" | "err"; message: string } | null>(null);
    const pinToastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

    const showPinToast = useCallback((tone: "ok" | "err", message: string) => {
      setPinToast({ tone, message });
      if (pinToastTimerRef.current) clearTimeout(pinToastTimerRef.current);
      pinToastTimerRef.current = setTimeout(() => setPinToast(null), 3500);
    }, []);

    useEffect(() => {
      if (isBriefcaseOnly) {
        setAlphaLock(null);
        return;
      }
      const syncLock = () => {
        coreApi
          .getAlphaLockStatus()
          .then(setAlphaLock)
          .catch(() => setAlphaLock({ enabled: false, unlocked: true }));
      };
      syncLock();
      window.addEventListener("alpha:lock-changed", syncLock);
      return () => {
        window.removeEventListener("alpha:lock-changed", syncLock);
        if (pinToastTimerRef.current) clearTimeout(pinToastTimerRef.current);
      };
    }, [isBriefcaseOnly]);

    const handleLockAlpha = useCallback(async () => {
      try {
        const st = await coreApi.lockAlpha();
        setAlphaLock(st);
        notifyAlphaLockChanged(st);
        showPinToast("ok", "Alpha locked — PIN required to re-open");
      } catch (err) {
        showPinToast("err", err instanceof Error ? err.message : "Failed to lock Alpha");
      }
    }, [showPinToast]);

    const saveAndCloseRef = useRef<() => Promise<void>>(async () => {
      onExit?.();
    });
    const saveShortcutRef = useRef<() => void>(() => {});

    useImperativeHandle(
      ref,
      () => ({
        saveAndClose: () => saveAndCloseRef.current(),
      }),
      []
    );

    const applyServerSettings = useCallback((res: SystemSettingsResponse) => {
      setSettings(res);
      setNewGeminiKey("");
      setClearGeminiKey(false);
      setNewTmdbKey("");
      setClearTmdbKey(false);
      setNewGplacesKey("");
      setClearGplacesKey(false);
      setNewTmKey("");
      setClearTmKey(false);
      setNewNpsKey("");
      setClearNpsKey(false);
      setNewFirecrawlKey("");
      setClearFirecrawlKey(false);
      setNewFinnhubKey("");
      setClearFinnhubKey(false);
      setHomeCity(res.home_city || "");
      setHomeAirport(res.home_airport || "");
      setGeminiModel(res.gemini_model || "gemini-3.5-flash-lite");
      setGeminiLiveModel(res.gemini_live_model || "gemini-4-live");
      setLocalLlmEnabled(Boolean(res.local_llm_enabled));
      setLocalLlmUrl(res.local_llm_url || "http://127.0.0.1:8081");
      setLocalLlmModel(res.local_llm_model || "");
      setLocalLlmRouting(res.local_llm_routing || "hybrid");
      setLocalLlmAppRoutes(res.local_llm_app_routes || {});
      setUiTheme(normalizeCredenzaTheme(res.ui_theme));
      setEnabledApps(res.enabled_apps || {});
      setBackgroundJobs(res.background_jobs || {});
      setJobIntervalsSec(res.job_intervals_sec || {});
      setChefFluxBatchSize(res.chef_flux_batch_size ?? 24);
      setChefFluxGpuBatchSize(res.chef_flux_gpu_batch_size ?? 2);
      setPhotosVisionBatchSize(res.photos_vision_batch_size ?? 24);
      setBatchGpuLanePaused(Boolean(res.batch_gpu_lane_paused));
      setMarketSchedule(res.market_refresh_schedule || DEFAULT_MARKET_SCHEDULE);
    }, []);

    const refreshJobsTelemetry = useCallback(() => {
      coreApi
        .getSystemJobs()
        .then((snap) => setJobsSnapshot(snap))
        .catch(() => {
          // Non-fatal
        });
    }, []);

    const loadSettings = useCallback(() => {
      setErrorMsg(null);
      coreApi
        .getSystemSettings()
        .then((res) => {
          applyServerSettings(res);
          refreshJobsTelemetry();
        })
        .catch((err) =>
          setErrorMsg(err instanceof Error ? err.message : "Failed to load system settings")
        );
    }, [applyServerSettings, refreshJobsTelemetry]);

    useEffect(() => {
      loadSettings();
      const timer = window.setInterval(() => {
        if (typeof document !== "undefined" && document.hidden) return;
        refreshJobsTelemetry();
      }, 5000);
      return () => window.clearInterval(timer);
    }, [loadSettings, refreshJobsTelemetry]);

    useEffect(() => {
      const onOpenTab = (ev: Event) => {
        const tabId = (ev as CustomEvent<SystemTabId>).detail;
        if (tabId && ["ai", "jobs", "apps", "keys", "server"].includes(tabId)) {
          setActiveTab(tabId);
        }
      };
      window.addEventListener("credenza:open-system-tab", onOpenTab);
      return () => window.removeEventListener("credenza:open-system-tab", onOpenTab);
    }, []);

    useEffect(() => {
      const onKeyDown = (e: KeyboardEvent) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
          e.preventDefault();
          saveShortcutRef.current();
          return;
        }
        if (onExit && e.key === "Escape" && !e.defaultPrevented) {
          e.preventDefault();
          onExit();
        }
      };
      window.addEventListener("keydown", onKeyDown);
      return () => window.removeEventListener("keydown", onKeyDown);
    }, [onExit]);

    const enabledAppCount = useMemo(() => {
      if (!settings) return 0;
      return settings.registered_apps.filter((a) => enabledApps[a.id] ?? a.default_enabled).length;
    }, [settings, enabledApps]);

    const activeJobCount = useMemo(() => {
      if (!settings) return 0;
      return settings.registered_jobs.filter((job) => {
        const jobOn = backgroundJobs[job.id] ?? job.default_enabled;
        const appOn = enabledApps[job.app_id] ?? true;
        const laneBlocked = job.lane === "batch_gpu" && batchGpuLanePaused;
        return jobOn && appOn && !laneBlocked && (!job.requires_local_llm || localLlmEnabled);
      }).length;
    }, [settings, backgroundJobs, enabledApps, localLlmEnabled, batchGpuLanePaused]);

    const isDirty = useMemo(() => {
      if (!settings) return false;
      if (
        clearGeminiKey ||
        clearTmdbKey ||
        clearGplacesKey ||
        clearTmKey ||
        clearNpsKey ||
        clearFirecrawlKey ||
        clearFinnhubKey ||
        newGeminiKey.trim() !== "" ||
        newTmdbKey.trim() !== "" ||
        newGplacesKey.trim() !== "" ||
        newTmKey.trim() !== "" ||
        newNpsKey.trim() !== "" ||
        newFirecrawlKey.trim() !== "" ||
        newFinnhubKey.trim() !== ""
      ) {
        return true;
      }
      if (homeCity.trim() !== (settings.home_city || "")) return true;
      if (homeAirport.trim().toUpperCase() !== (settings.home_airport || "")) return true;
      if (geminiModel !== (settings.gemini_model || "gemini-3.5-flash-lite")) return true;
      if (geminiLiveModel !== (settings.gemini_live_model || "gemini-4-live")) return true;
      if (localLlmEnabled !== Boolean(settings.local_llm_enabled)) return true;
      if ((localLlmUrl.trim() || "http://127.0.0.1:8081") !== (settings.local_llm_url || "http://127.0.0.1:8081")) {
        return true;
      }
      if (localLlmModel.trim() !== (settings.local_llm_model || "")) return true;
      if (localLlmRouting !== (settings.local_llm_routing || "hybrid")) return true;
      if (!stableMapEqual(localLlmAppRoutes, settings.local_llm_app_routes)) return true;
      if (uiTheme !== normalizeCredenzaTheme(settings.ui_theme)) return true;
      if (!stableMapEqual(enabledApps, settings.enabled_apps)) return true;
      if (!stableMapEqual(backgroundJobs, settings.background_jobs)) return true;
      if (!stableMapEqual(jobIntervalsSec, settings.job_intervals_sec)) return true;
      if (chefFluxBatchSize !== (settings.chef_flux_batch_size ?? 24)) return true;
      if (chefFluxGpuBatchSize !== (settings.chef_flux_gpu_batch_size ?? 2)) return true;
      if (photosVisionBatchSize !== (settings.photos_vision_batch_size ?? 24)) return true;
      if (batchGpuLanePaused !== Boolean(settings.batch_gpu_lane_paused)) return true;

      const baseSched = settings.market_refresh_schedule || DEFAULT_MARKET_SCHEDULE;
      if (
        marketSchedule.mode !== baseSched.mode ||
        marketSchedule.timezone !== baseSched.timezone ||
        marketSchedule.work_start_hour !== baseSched.work_start_hour ||
        marketSchedule.work_end_hour !== baseSched.work_end_hour ||
        marketSchedule.weekdays_only !== baseSched.weekdays_only ||
        marketSchedule.active_interval_sec !== baseSched.active_interval_sec ||
        marketSchedule.offhours_mode !== baseSched.offhours_mode ||
        marketSchedule.offhours_interval_sec !== baseSched.offhours_interval_sec ||
        marketSchedule.offhours_full_refresh !== baseSched.offhours_full_refresh ||
        marketSchedule.desk_extended_tickers !== baseSched.desk_extended_tickers
      ) {
        return true;
      }
      return false;
    }, [
      settings,
      clearGeminiKey,
      clearTmdbKey,
      clearGplacesKey,
      clearTmKey,
      clearNpsKey,
      clearFirecrawlKey,
      clearFinnhubKey,
      newGeminiKey,
      newTmdbKey,
      newGplacesKey,
      newTmKey,
      newNpsKey,
      newFirecrawlKey,
      newFinnhubKey,
      homeCity,
      homeAirport,
      geminiModel,
      geminiLiveModel,
      localLlmEnabled,
      localLlmUrl,
      localLlmModel,
      localLlmRouting,
      localLlmAppRoutes,
      uiTheme,
      enabledApps,
      backgroundJobs,
      jobIntervalsSec,
      chefFluxBatchSize,
      chefFluxGpuBatchSize,
      photosVisionBatchSize,
      batchGpuLanePaused,
      marketSchedule,
    ]);

    const handleSave = async (): Promise<boolean> => {
      if (!settings || saving) return false;
      setSaving(true);
      setSavedMsg(false);
      setErrorMsg(null);
      try {
        const trimmedKey = newGeminiKey.trim();
        const trimmedTmdb = newTmdbKey.trim();
        const trimmedGplaces = newGplacesKey.trim();
        const trimmedTm = newTmKey.trim();
        const trimmedNps = newNpsKey.trim();
        const trimmedFirecrawl = newFirecrawlKey.trim();
        const trimmedFinnhub = newFinnhubKey.trim();
        const updated = await coreApi.saveSystemSettings({
          ...(clearGeminiKey
            ? { clear_gemini_api_key: true }
            : trimmedKey
            ? { gemini_api_key: trimmedKey }
            : {}),
          ...(clearTmdbKey
            ? { clear_tmdb_api_key: true }
            : trimmedTmdb
            ? { tmdb_api_key: trimmedTmdb }
            : {}),
          ...(clearGplacesKey
            ? { clear_google_places_api_key: true }
            : trimmedGplaces
            ? { google_places_api_key: trimmedGplaces }
            : {}),
          ...(clearTmKey
            ? { clear_ticketmaster_api_key: true }
            : trimmedTm
            ? { ticketmaster_api_key: trimmedTm }
            : {}),
          ...(clearNpsKey
            ? { clear_nps_api_key: true }
            : trimmedNps
            ? { nps_api_key: trimmedNps }
            : {}),
          ...(clearFirecrawlKey
            ? { clear_firecrawl_api_key: true }
            : trimmedFirecrawl
            ? { firecrawl_api_key: trimmedFirecrawl }
            : {}),
          ...(clearFinnhubKey
            ? { clear_finnhub_api_key: true }
            : trimmedFinnhub
            ? { finnhub_api_key: trimmedFinnhub }
            : {}),
          home_city: homeCity.trim(),
          home_airport: homeAirport.trim().toUpperCase(),
          gemini_model: geminiModel,
          gemini_live_model: geminiLiveModel,
          local_llm_enabled: localLlmEnabled,
          local_llm_url: localLlmUrl.trim() || "http://127.0.0.1:8081",
          local_llm_model: localLlmModel.trim(),
          local_llm_routing: localLlmRouting,
          local_llm_app_routes: localLlmAppRoutes,
          ui_theme: uiTheme,
          enabled_apps: enabledApps,
          background_jobs: backgroundJobs,
          job_intervals_sec: jobIntervalsSec,
          chef_flux_batch_size: chefFluxBatchSize,
          chef_flux_gpu_batch_size: chefFluxGpuBatchSize,
          photos_vision_batch_size: photosVisionBatchSize,
          batch_gpu_lane_paused: batchGpuLanePaused,
          market_refresh_schedule: marketSchedule,
        });
        applyServerSettings(updated);
        refreshJobsTelemetry();
        setSavedMsg(true);
        onSettingsSaved?.(updated);
        window.setTimeout(() => setSavedMsg(false), 3000);
        return true;
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to save system settings");
        return false;
      } finally {
        setSaving(false);
      }
    };

    saveShortcutRef.current = () => {
      if (isDirty && !saving) {
        void handleSave();
      }
    };

    saveAndCloseRef.current = async () => {
      if (saving) return;
      if (!isDirty) {
        onExit?.();
        return;
      }
      const ok = await handleSave();
      if (ok) onExit?.();
    };

    const toggleApp = (appId: string) => {
      const currentlyEnabled = enabledApps[appId] ?? true;
      if (currentlyEnabled && enabledAppCount <= 1) return;
      setEnabledApps((prev) => ({ ...prev, [appId]: !currentlyEnabled }));
    };

    useEffect(() => {
      return () => {
        onThemePreview?.(null);
      };
    }, [onThemePreview]);

    const toggleJob = (jobId: string) => {
      const currentlyEnabled = backgroundJobs[jobId] ?? true;
      setBackgroundJobs((prev) => ({ ...prev, [jobId]: !currentlyEnabled }));
    };

    const handleRunJobNow = async (jobId: string) => {
      setRunningJobs((prev) => ({ ...prev, [jobId]: true }));
      setJobRunNotes((prev) => {
        const next = { ...prev };
        delete next[jobId];
        return next;
      });
      try {
        const res = await coreApi.runSystemJob(jobId);
        setJobRunNotes((prev) => ({
          ...prev,
          [jobId]: { ok: res.ok, text: res.message },
        }));
        refreshJobsTelemetry();
      } catch (err) {
        setJobRunNotes((prev) => ({
          ...prev,
          [jobId]: {
            ok: false,
            text: err instanceof Error ? err.message : "Job run failed",
          },
        }));
        refreshJobsTelemetry();
      } finally {
        setRunningJobs((prev) => ({ ...prev, [jobId]: false }));
      }
    };

    const handleProbeLocalLlm = async (runTest: boolean) => {
      setProbingLocal(true);
      setErrorMsg(null);
      try {
        const res = await coreApi.probeLocalLlm({
          url: localLlmUrl.trim() || "http://127.0.0.1:8081",
          model: localLlmModel.trim(),
          run_test: runTest,
        });
        setLocalProbe(res);
        if (res.reachable && !localLlmModel.trim() && res.loaded_model) {
          setLocalLlmModel(res.loaded_model);
        }
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to probe Local LLM server");
      } finally {
        setProbingLocal(false);
      }
    };

    if (!settings) {
      if (errorMsg) {
        return (
          <div className="max-w-xl py-8 space-y-3">
            <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {errorMsg}
            </div>
            <button
              type="button"
              onClick={loadSettings}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 font-medium"
            >
              Retry
            </button>
          </div>
        );
      }
      return (
        <div className="py-10 text-center text-sm text-slate-400">
          Loading system settings...
        </div>
      );
    }

    const tabs: {
      id: SystemTabId;
      label: string;
      icon: React.ReactNode;
      badge?: string;
    }[] = [
      {
        id: "ai",
        label: "AI & Models",
        icon: <Cpu className="w-3.5 h-3.5" />,
        badge: localLlmEnabled ? "Local On" : undefined,
      },
      {
        id: "jobs",
        label: "Jobs & Schedule",
        icon: <Activity className="w-3.5 h-3.5" />,
        badge: `${activeJobCount}/${settings.registered_jobs.length}`,
      },
      {
        id: "apps",
        label: standaloneAlpha || isBriefcaseOnly ? "Theme" : "Apps & Theme",
        icon:
          standaloneAlpha || isBriefcaseOnly ? (
            <Palette className="w-3.5 h-3.5" />
          ) : (
            <LayoutGrid className="w-3.5 h-3.5" />
          ),
      },
      {
        id: "keys",
        label: "Keys & Home",
        icon: <KeyRound className="w-3.5 h-3.5" />,
      },
      {
        id: "server",
        label: "Server",
        icon: <Server className="w-3.5 h-3.5" />,
      },
    ];

    return (
      <div className="max-w-5xl space-y-5">
        {/* Sticky Top Header & Attached Folder Tabs */}
        <FolderTabShell
          sticky
          stickyTopClass="top-0"
          ariaLabel="System Settings sections"
          activeTab={activeTab}
          onTabChange={(id) => setActiveTab(id as SystemTabId)}
          topContent={
            <div className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 min-w-0">
                <Wrench className="w-4 h-4 text-cyan-400 shrink-0" />
                <span className="text-sm font-bold text-slate-100 truncate">System Settings</span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {!isBriefcaseOnly && alphaLock?.enabled && alphaLock.unlocked ? (
                  <div className="inline-flex items-stretch rounded-lg border border-amber-500/35 bg-amber-500/15 overflow-hidden shrink-0">
                    <button
                      type="button"
                      onClick={() => void handleLockAlpha()}
                      title="Lock Alpha now (requires PIN to re-open)"
                      className="inline-flex items-center gap-1 px-2.5 py-1 hover:bg-amber-500/25 text-amber-200 text-xs font-semibold transition"
                    >
                      <Lock className="w-3.5 h-3.5" />
                      <span>Lock Alpha</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setPinModalOpen(true)}
                      title="Manage Alpha PIN Lock"
                      aria-label="Manage Alpha PIN Lock"
                      className="inline-flex items-center justify-center px-2 border-l border-amber-500/35 hover:bg-amber-500/25 text-amber-200/80 hover:text-amber-100 transition"
                    >
                      <Shield className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ) : !isBriefcaseOnly && alphaLock?.enabled && !alphaLock.unlocked ? (
                  <div className="inline-flex items-stretch rounded-lg border border-amber-500/40 bg-amber-500/15 overflow-hidden shrink-0">
                    <span className="inline-flex items-center gap-1 px-2.5 py-1 text-amber-300 text-xs font-semibold">
                      <Lock className="w-3.5 h-3.5" />
                      <span>Alpha Locked</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => setPinModalOpen(true)}
                      title="Manage Alpha PIN Lock"
                      aria-label="Manage Alpha PIN Lock"
                      className="inline-flex items-center justify-center px-2 border-l border-amber-500/35 hover:bg-amber-500/25 text-amber-200/80 hover:text-amber-100 transition"
                    >
                      <Shield className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ) : !isBriefcaseOnly && alphaLock ? (
                  <button
                    type="button"
                    onClick={() => setPinModalOpen(true)}
                    title="Set Alpha PIN Lock"
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700/80 bg-slate-900/70 hover:bg-slate-800 text-slate-300 hover:text-cyan-300 text-xs font-medium transition"
                  >
                    <Shield className="w-3.5 h-3.5" />
                    <span>Alpha PIN</span>
                  </button>
                ) : null}

                {isDirty ? (
                  <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/35 text-[11px] font-medium text-amber-300">
                    Unsaved changes
                  </span>
                ) : savedMsg ? (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-[11px] font-medium text-emerald-300">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Saved
                  </span>
                ) : null}

                <button
                  type="button"
                  onClick={() => void handleSave()}
                  disabled={saving || !isDirty}
                  title="Save changes (Ctrl+S)"
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition ${
                    isDirty
                      ? "bg-cyan-500 hover:bg-cyan-400 text-slate-950 shadow-sm shadow-cyan-500/20"
                      : "bg-slate-800/80 text-slate-400 border border-slate-700/80 cursor-default"
                  } disabled:opacity-60`}
                >
                  <Save className="w-3.5 h-3.5" />
                  {saving ? "Saving..." : isDirty ? "Save Changes" : "Saved"}
                </button>

                {onExit && (
                  <button
                    type="button"
                    onClick={onExit}
                    title="Close System Settings (Esc)"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300 hover:text-slate-100 transition"
                  >
                    <span className="font-mono text-[10px] text-slate-400">Esc</span>
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </div>
          }
          tabs={tabs.map((tab) => ({
            id: tab.id,
            label: tab.label,
            icon: tab.icon,
            badge: tab.badge ? (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] font-mono text-slate-300">
                {tab.badge}
              </span>
            ) : undefined,
          }))}
        />

        <div className="relative isolate z-0 space-y-5">

        {errorMsg && (
          <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
            {errorMsg}
          </div>
        )}

        {pinToast && (
          <div
            className={`p-3 rounded-xl border text-xs flex items-center justify-between gap-2 ${
              pinToast.tone === "ok"
                ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                : "bg-rose-500/10 border-rose-500/35 text-rose-300"
            }`}
          >
            <span>{pinToast.message}</span>
            <button
              type="button"
              onClick={() => setPinToast(null)}
              className="opacity-70 hover:opacity-100"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {activeTab === "ai" && (
          <AiModelsTab
            standaloneAlpha={standaloneAlpha}
            standaloneBriefcase={isBriefcaseOnly}
            localLlmEnabled={localLlmEnabled}
            onToggleLocalLlm={() => setLocalLlmEnabled((v) => !v)}
            localLlmUrl={localLlmUrl}
            onChangeLocalLlmUrl={setLocalLlmUrl}
            localLlmModel={localLlmModel}
            onChangeLocalLlmModel={setLocalLlmModel}
            localLlmRouting={localLlmRouting}
            onChangeLocalLlmRouting={setLocalLlmRouting}
            localLlmAppRoutes={localLlmAppRoutes}
            onChangeAppRoute={(appId, routeVal) => {
              setLocalLlmAppRoutes((prev) => {
                const copy = { ...prev };
                if (routeVal === "inherit") {
                  delete copy[appId];
                } else {
                  copy[appId] = routeVal;
                }
                return copy;
              });
            }}
            probingLocal={probingLocal}
            localProbe={localProbe}
            onProbeLocalLlm={(runTest) => void handleProbeLocalLlm(runTest)}
            geminiModel={geminiModel}
            onChangeGeminiModel={setGeminiModel}
            geminiLiveModel={geminiLiveModel}
            onChangeGeminiLiveModel={setGeminiLiveModel}
            availableGeminiModels={settings.available_gemini_models}
            availableGeminiLiveModels={settings.available_gemini_live_models}
            geminiKeyConfigured={Boolean(settings.gemini_api_key_configured && !clearGeminiKey)}
            registeredApps={settings.registered_apps}
            onGoToKeys={() => setActiveTab("keys")}
          />
        )}

        {activeTab === "jobs" && (
          <JobsScheduleTab
            standaloneAlpha={standaloneAlpha}
            standaloneBriefcase={isBriefcaseOnly}
            registeredJobs={settings.registered_jobs}
            enabledApps={enabledApps}
            backgroundJobs={backgroundJobs}
            jobIntervalsSec={jobIntervalsSec}
            marketSchedule={marketSchedule}
            jobsSnapshot={jobsSnapshot}
            jobStatuses={settings.job_statuses}
            runningJobs={runningJobs}
            jobRunNotes={jobRunNotes}
            localLlmEnabled={localLlmEnabled}
            chefFluxBatchSize={chefFluxBatchSize}
            chefFluxGpuBatchSize={chefFluxGpuBatchSize}
            photosVisionBatchSize={photosVisionBatchSize}
            batchGpuLanePaused={batchGpuLanePaused}
            onToggleBatchGpuLanePaused={() => setBatchGpuLanePaused((v) => !v)}
            onChangeChefFluxBatchSize={setChefFluxBatchSize}
            onChangeChefFluxGpuBatchSize={setChefFluxGpuBatchSize}
            onChangePhotosVisionBatchSize={setPhotosVisionBatchSize}
            onChangeJobInterval={(jobId, sec) => {
              setJobIntervalsSec((prev) => ({ ...prev, [jobId]: sec }));
              if (jobId === "stocks_ticker_pulse") {
                setMarketSchedule((prev) => ({ ...prev, active_interval_sec: sec }));
              }
            }}
            onChangeMarketSchedule={setMarketSchedule}
            onToggleJob={toggleJob}
            onRunJobNow={(jobId) => void handleRunJobNow(jobId)}
            onRefreshTelemetry={refreshJobsTelemetry}
          />
        )}

        {activeTab === "apps" &&
          (standaloneAlpha || isBriefcaseOnly ? (
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <Palette
                    className={`w-4 h-4 shrink-0 ${
                      isBriefcaseOnly ? "text-rose-400" : "text-cyan-400"
                    }`}
                  />
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-sm font-semibold text-slate-100">
                        {isBriefcaseOnly ? "Briefcase Dark Theme" : "Alpha Dark Theme"}
                      </h2>
                      {uiTheme !== normalizeCredenzaTheme(settings.ui_theme) && (
                        <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/40 text-[10.5px] text-amber-200">
                          Previewing · Save Changes to keep
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {isBriefcaseOnly
                        ? "Choose from 15 dark themes for Standalone Briefcase."
                        : "Choose from 15 dark themes for Standalone Alpha."}
                    </p>
                  </div>
                </div>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2.5">
                {CREDENZA_THEMES.map((t) => {
                  const selected = uiTheme === t.id;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => {
                        setUiTheme(t.id);
                        onThemePreview?.(t.id);
                      }}
                      className={`p-2.5 rounded-lg border text-left transition ${
                        selected
                          ? isBriefcaseOnly
                            ? "border-rose-400 bg-rose-500/10 ring-1 ring-rose-400/40"
                            : "border-cyan-400 bg-cyan-500/10 ring-1 ring-cyan-400/40"
                          : "border-slate-800 bg-slate-950/70 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 mb-2">
                        <span className="text-xs font-semibold text-slate-100 truncate">{t.name}</span>
                        {selected && (
                          <Check
                            className={`w-3.5 h-3.5 shrink-0 ${
                              isBriefcaseOnly ? "text-rose-300" : "text-cyan-300"
                            }`}
                          />
                        )}
                      </div>
                      <div className="flex items-center gap-1">
                        {[t.previewBg, t.previewCard, t.previewBorder, t.previewAccent].map((hex, i) => (
                          <span
                            key={i}
                            className="h-3 flex-1 rounded-sm border border-white/10"
                            style={{ backgroundColor: hex }}
                          />
                        ))}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <React.Suspense
              fallback={<div className="py-8 text-center text-xs text-slate-400">Loading Apps &amp; Theme...</div>}
            >
              <AppsTab
                registeredApps={settings.registered_apps}
                enabledApps={enabledApps}
                enabledAppCount={enabledAppCount}
                onToggleApp={toggleApp}
                uiTheme={uiTheme}
                savedUiTheme={normalizeCredenzaTheme(settings.ui_theme)}
                onSelectUiTheme={(t) => {
                  setUiTheme(t);
                  onThemePreview?.(t);
                }}
              />
            </React.Suspense>
          ))}

        {activeTab === "keys" && (
          <KeysHomeTab
            standaloneAlpha={standaloneAlpha}
            standaloneBriefcase={isBriefcaseOnly}
            geminiConfigured={settings.gemini_api_key_configured}
            geminiMasked={settings.gemini_api_key_masked}
            newGeminiKey={newGeminiKey}
            onChangeGeminiKey={setNewGeminiKey}
            clearGeminiKey={clearGeminiKey}
            onSetClearGeminiKey={setClearGeminiKey}
            tmdbConfigured={settings.tmdb_api_key_configured}
            tmdbMasked={settings.tmdb_api_key_masked}
            newTmdbKey={newTmdbKey}
            onChangeTmdbKey={setNewTmdbKey}
            clearTmdbKey={clearTmdbKey}
            onSetClearTmdbKey={setClearTmdbKey}
            gplacesConfigured={settings.google_places_api_key_configured}
            gplacesMasked={settings.google_places_api_key_masked}
            newGplacesKey={newGplacesKey}
            onChangeGplacesKey={setNewGplacesKey}
            clearGplacesKey={clearGplacesKey}
            onSetClearGplacesKey={setClearGplacesKey}
            tmConfigured={settings.ticketmaster_api_key_configured}
            tmMasked={settings.ticketmaster_api_key_masked}
            newTmKey={newTmKey}
            onChangeTmKey={setNewTmKey}
            clearTmKey={clearTmKey}
            onSetClearTmKey={setClearTmKey}
            npsConfigured={settings.nps_api_key_configured}
            npsMasked={settings.nps_api_key_masked}
            newNpsKey={newNpsKey}
            onChangeNpsKey={setNewNpsKey}
            clearNpsKey={clearNpsKey}
            onSetClearNpsKey={setClearNpsKey}
            firecrawlConfigured={settings.firecrawl_api_key_configured}
            firecrawlMasked={settings.firecrawl_api_key_masked}
            newFirecrawlKey={newFirecrawlKey}
            onChangeFirecrawlKey={setNewFirecrawlKey}
            clearFirecrawlKey={clearFirecrawlKey}
            onSetClearFirecrawlKey={setClearFirecrawlKey}
            finnhubConfigured={settings.finnhub_api_key_configured}
            finnhubMasked={settings.finnhub_api_key_masked}
            newFinnhubKey={newFinnhubKey}
            onChangeFinnhubKey={setNewFinnhubKey}
            clearFinnhubKey={clearFinnhubKey}
            onSetClearFinnhubKey={setClearFinnhubKey}
            homeCity={homeCity}
            onChangeHomeCity={setHomeCity}
            homeAirport={homeAirport}
            onChangeHomeAirport={setHomeAirport}
            alphaLock={alphaLock}
            onLockAlpha={() => void handleLockAlpha()}
            onOpenPinSettings={() => setPinModalOpen(true)}
          />
        )}

        {activeTab === "server" && (
          <ServerTab
            standaloneAlpha={standaloneAlpha}
            standaloneBriefcase={isBriefcaseOnly}
          />
        )}
        </div>

        {!isBriefcaseOnly && (
          <AlphaPinModal
            open={pinModalOpen}
            pinEnabled={Boolean(alphaLock?.enabled)}
            onClose={() => setPinModalOpen(false)}
            onSavedToast={showPinToast}
          />
        )}
      </div>
    );
  }
);
