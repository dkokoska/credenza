import React, { useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  Cpu,
  Eye,
  EyeOff,
  KeyRound,
  LayoutGrid,
  Loader2,
  Play,
  RefreshCw,
  Save,
  Wrench,
  X,
} from "lucide-react";
import { coreApi } from "../api";
import type {
  BackgroundJobRuntimeStatus,
  BackgroundJobsStatusResponse,
  LocalLlmProbeResponse,
  MarketRefreshScheduleConfig,
  SystemSettingsResponse,
} from "../types";

const DEFAULT_MARKET_SCHEDULE: MarketRefreshScheduleConfig = {
  mode: "work_hours",
  timezone: "America/New_York",
  work_start_hour: 7,
  work_end_hour: 18,
  weekdays_only: true,
  active_interval_sec: 60,
  offhours_mode: "23x5_crypto",
  offhours_interval_sec: 900,
  offhours_full_refresh: "throttled",
  desk_extended_tickers: true,
};

const HOUR_OPTIONS = Array.from({ length: 24 }, (_, h) => {
  const disp = h === 0 ? "12:00 AM" : h < 12 ? `${h}:00 AM` : h === 12 ? "12:00 PM" : `${h - 12}:00 PM`;
  return { value: h, label: disp };
});

const END_HOUR_OPTIONS = [
  ...HOUR_OPTIONS.slice(1),
  { value: 24, label: "12:00 AM (Midnight)" },
];

const PULSE_INTERVAL_OPTIONS = [
  { value: 30, label: "30 sec" },
  { value: 60, label: "1 min" },
  { value: 120, label: "2 min" },
  { value: 300, label: "5 min" },
  { value: 600, label: "10 min" },
  { value: 900, label: "15 min" },
];

const STANDARD_INTERVAL_OPTIONS = [
  { value: 300, label: "5 min" },
  { value: 600, label: "10 min" },
  { value: 900, label: "15 min" },
  { value: 1800, label: "30 min" },
  { value: 3600, label: "60 min" },
  { value: 7200, label: "2 hr" },
];

function formatDurationMs(ms?: number | null): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return "";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatRelativeAgo(iso?: string | null): string {
  if (!iso) return "Never";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "Never";
  const sec = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (sec < 5) return "just now";
  if (sec < 60) return `${sec}s ago`;
  const min = Math.round(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  return `${hr}h ago`;
}

function formatCountdown(iso?: string | null): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const sec = Math.max(0, Math.round((ts - Date.now()) / 1000));
  if (sec <= 2) return "due now";
  if (sec < 60) return `in ${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  if (min < 60) return rem > 0 ? `in ${min}m ${rem}s` : `in ${min}m`;
  return `in ${Math.round(min / 60)}h`;
}

function jobStateBadgeClass(state: string, lastStatus: string): string {
  if (state === "running") {
    return "bg-cyan-500/20 border-cyan-400/50 text-cyan-200";
  }
  if (lastStatus === "error") {
    return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  }
  switch (state) {
    case "active_fast":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "active":
      return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
    case "off_hours":
      return "bg-sky-500/15 border-sky-500/35 text-sky-300";
    case "deferred":
    case "paused_local_llm":
    case "paused_app":
      return "bg-amber-500/15 border-amber-500/35 text-amber-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-400";
  }
}

export interface SystemSettingsPageHandle {
  saveAndClose: () => Promise<void>;
}

interface Props {
  onSettingsSaved?: (updated: SystemSettingsResponse) => void;
  onExit?: () => void;
}

export const SystemSettingsPage = React.forwardRef<SystemSettingsPageHandle, Props>(
  ({ onSettingsSaved, onExit }, ref) => {
  const saveAndCloseRef = useRef<() => Promise<void>>(async () => {
    onExit?.();
  });
  useImperativeHandle(
    ref,
    () => ({
      saveAndClose: () => saveAndCloseRef.current(),
    }),
    []
  );
  const [settings, setSettings] = useState<SystemSettingsResponse | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [newGeminiKey, setNewGeminiKey] = useState("");
  const [clearGeminiKey, setClearGeminiKey] = useState(false);
  const [showTmdbKey, setShowTmdbKey] = useState(false);
  const [newTmdbKey, setNewTmdbKey] = useState("");
  const [clearTmdbKey, setClearTmdbKey] = useState(false);
  const [showGplacesKey, setShowGplacesKey] = useState(false);
  const [newGplacesKey, setNewGplacesKey] = useState("");
  const [clearGplacesKey, setClearGplacesKey] = useState(false);
  const [showTmKey, setShowTmKey] = useState(false);
  const [newTmKey, setNewTmKey] = useState("");
  const [clearTmKey, setClearTmKey] = useState(false);
  const [homeCity, setHomeCity] = useState("");
  const [homeAirport, setHomeAirport] = useState("");
  const [geminiModel, setGeminiModel] = useState("gemini-3.5-flash-lite");
  const [geminiLiveModel, setGeminiLiveModel] = useState("gemini-4-live");
  const [localLlmEnabled, setLocalLlmEnabled] = useState(false);
  const [localLlmUrl, setLocalLlmUrl] = useState("http://127.0.0.1:8081");
  const [localLlmModel, setLocalLlmModel] = useState("");
  const [localLlmRouting, setLocalLlmRouting] = useState("hybrid");
  const [localLlmAppRoutes, setLocalLlmAppRoutes] = useState<Record<string, string>>({});
  const [jobIntervalsSec, setJobIntervalsSec] = useState<Record<string, number>>({});
  const [chefFluxBatchSize, setChefFluxBatchSize] = useState<number>(24);
  const [chefFluxGpuBatchSize, setChefFluxGpuBatchSize] = useState<number>(2);
  const [photosVisionBatchSize, setPhotosVisionBatchSize] = useState<number>(24);
  const [marketSchedule, setMarketSchedule] = useState<MarketRefreshScheduleConfig>(DEFAULT_MARKET_SCHEDULE);
  const [jobsSnapshot, setJobsSnapshot] = useState<BackgroundJobsStatusResponse | null>(null);
  const [runningJobs, setRunningJobs] = useState<Record<string, boolean>>({});
  const [jobRunNotes, setJobRunNotes] = useState<Record<string, { ok: boolean; text: string }>>({});
  const [probingLocal, setProbingLocal] = useState(false);
  const [localProbe, setLocalProbe] = useState<LocalLlmProbeResponse | null>(null);

  const refreshJobsTelemetry = () => {
    coreApi
      .getSystemJobs()
      .then((snap) => setJobsSnapshot(snap))
      .catch(() => {
        // Non-fatal
      });
  };

  const loadSettings = () => {
    setErrorMsg(null);
    coreApi
      .getSystemSettings()
      .then((res) => {
        setSettings(res);
        setClearGeminiKey(false);
        setClearTmdbKey(false);
        setClearGplacesKey(false);
        setClearTmKey(false);
        setHomeCity(res.home_city || "");
        setHomeAirport(res.home_airport || "");
        setGeminiModel(res.gemini_model || "gemini-3.5-flash-lite");
        setGeminiLiveModel(res.gemini_live_model || "gemini-4-live");
        setLocalLlmEnabled(Boolean(res.local_llm_enabled));
        setLocalLlmUrl(res.local_llm_url || "http://127.0.0.1:8081");
        setLocalLlmModel(res.local_llm_model || "");
        setLocalLlmRouting(res.local_llm_routing || "hybrid");
        setLocalLlmAppRoutes(res.local_llm_app_routes || {});
        setJobIntervalsSec(res.job_intervals_sec || {});
        setChefFluxBatchSize(res.chef_flux_batch_size ?? 24);
        setChefFluxGpuBatchSize(res.chef_flux_gpu_batch_size ?? 2);
        setPhotosVisionBatchSize(res.photos_vision_batch_size ?? 24);
        setMarketSchedule(res.market_refresh_schedule || DEFAULT_MARKET_SCHEDULE);
        refreshJobsTelemetry();
      })
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : "Failed to load system settings"));
  };

  useEffect(() => {
    loadSettings();
    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      refreshJobsTelemetry();
    }, 5000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!onExit) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) {
        e.preventDefault();
        onExit();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onExit]);

  const enabledAppCount = useMemo(() => {
    if (!settings) return 0;
    return settings.registered_apps.filter((a) => settings.enabled_apps[a.id] ?? a.default_enabled).length;
  }, [settings]);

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

  const toggleApp = (appId: string) => {
    const currentlyEnabled = settings.enabled_apps[appId] ?? true;
    if (currentlyEnabled && enabledAppCount <= 1) return;
    setSettings({
      ...settings,
      enabled_apps: {
        ...settings.enabled_apps,
        [appId]: !currentlyEnabled,
      },
    });
  };

  const toggleJob = (jobId: string) => {
    const currentlyEnabled = settings.background_jobs[jobId] ?? true;
    setSettings({
      ...settings,
      background_jobs: {
        ...settings.background_jobs,
        [jobId]: !currentlyEnabled,
      },
    });
  };

  const handleSave = async (): Promise<boolean> => {
    if (saving) return false;
    setSaving(true);
    setSavedMsg(false);
    setErrorMsg(null);
    try {
      const trimmedKey = newGeminiKey.trim();
      const trimmedTmdb = newTmdbKey.trim();
      const trimmedGplaces = newGplacesKey.trim();
      const trimmedTm = newTmKey.trim();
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
        home_city: homeCity.trim(),
        home_airport: homeAirport.trim().toUpperCase(),
        gemini_model: geminiModel,
        gemini_live_model: geminiLiveModel,
        local_llm_enabled: localLlmEnabled,
        local_llm_url: localLlmUrl.trim() || "http://127.0.0.1:8081",
        local_llm_model: localLlmModel.trim(),
        local_llm_routing: localLlmRouting,
        local_llm_app_routes: localLlmAppRoutes,
        enabled_apps: settings.enabled_apps,
        background_jobs: settings.background_jobs,
        job_intervals_sec: jobIntervalsSec,
        chef_flux_batch_size: chefFluxBatchSize,
        chef_flux_gpu_batch_size: chefFluxGpuBatchSize,
        photos_vision_batch_size: photosVisionBatchSize,
        market_refresh_schedule: marketSchedule,
      });
      setSettings(updated);
      setLocalLlmEnabled(Boolean(updated.local_llm_enabled));
      setLocalLlmUrl(updated.local_llm_url || "http://127.0.0.1:8081");
      setLocalLlmModel(updated.local_llm_model || "");
      setLocalLlmRouting(updated.local_llm_routing || "hybrid");
      setLocalLlmAppRoutes(updated.local_llm_app_routes || {});
      setJobIntervalsSec(updated.job_intervals_sec || jobIntervalsSec);
      setChefFluxBatchSize(updated.chef_flux_batch_size ?? chefFluxBatchSize);
      setChefFluxGpuBatchSize(updated.chef_flux_gpu_batch_size ?? chefFluxGpuBatchSize);
      setPhotosVisionBatchSize(updated.photos_vision_batch_size ?? photosVisionBatchSize);
      setMarketSchedule(updated.market_refresh_schedule || marketSchedule);
      refreshJobsTelemetry();
      setNewGeminiKey("");
      setClearGeminiKey(false);
      setNewTmdbKey("");
      setClearTmdbKey(false);
      setNewGplacesKey("");
      setClearGplacesKey(false);
      setNewTmKey("");
      setClearTmKey(false);
      setHomeCity(updated.home_city || "");
      setHomeAirport(updated.home_airport || "");
      setSavedMsg(true);
      onSettingsSaved?.(updated);
      setTimeout(() => setSavedMsg(false), 3000);
      return true;
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save system settings");
      return false;
    } finally {
      setSaving(false);
    }
  };

  saveAndCloseRef.current = async () => {
    if (saving) return;
    const ok = await handleSave();
    if (ok) onExit?.();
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

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Wrench className="w-5 h-5 text-cyan-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">System Settings</h1>
            <p className="text-xs text-slate-400">
              Configure shared AI credentials, enabled apps, and background jobs across the suite
            </p>
          </div>
        </div>
        {onExit && (
          <button
            type="button"
            onClick={onExit}
            title="Exit System Settings (Esc)"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300 hover:text-slate-100 transition shrink-0"
          >
            <span className="font-mono text-[10px] text-slate-400">Esc</span>
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* 1. AI Credentials */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2">
          <KeyRound className="w-4 h-4 text-cyan-400" />
          <div>
            <h2 className="text-base font-semibold text-slate-100">
              AI Credentials (Gemini API)
            </h2>
            <p className="text-xs text-slate-400">
              Shared key powering AI features across every enabled app (Alpha, Inkwell, Parlor, and every enabled tool)
            </p>
          </div>
        </div>

        <div className="space-y-2 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-300 font-medium">Gemini API Key</span>
            <div className="flex items-center gap-2">
              {settings.gemini_api_key_configured && !clearGeminiKey ? (
                <>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-medium">
                    Configured ({settings.gemini_api_key_masked || "••••"})
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setClearGeminiKey(true);
                      setNewGeminiKey("");
                    }}
                    className="text-[11px] text-rose-400 hover:text-rose-300 underline"
                  >
                    Clear Key
                  </button>
                </>
              ) : clearGeminiKey ? (
                <span className="text-[11px] text-amber-300">
                  Key will be cleared on Save{" "}
                  <button
                    type="button"
                    onClick={() => setClearGeminiKey(false)}
                    className="underline ml-1 text-slate-300 hover:text-slate-100"
                  >
                    Undo
                  </button>
                </span>
              ) : (
                <span className="text-[11px] text-slate-500">Not configured</span>
              )}
            </div>
          </div>

          <div className="relative">
            <input
              type={showGeminiKey ? "text" : "password"}
              value={newGeminiKey}
              onChange={(e) => {
                setNewGeminiKey(e.target.value);
                if (clearGeminiKey) setClearGeminiKey(false);
              }}
              placeholder={
                settings.gemini_api_key_configured && !clearGeminiKey
                  ? "Enter a new key to replace the saved key..."
                  : "AQ... or AIza..."
              }
              className="w-full pl-3 pr-10 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
            <button
              type="button"
              onClick={() => setShowGeminiKey((v) => !v)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
              title={showGeminiKey ? "Hide API key" : "Show API key"}
            >
              {showGeminiKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>

          {/* Model Selectors */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2">
            <div className="space-y-1">
              <label className="block text-[11px] font-medium text-slate-300">
                Standard REST Agent &amp; JSON Model
              </label>
              <select
                value={geminiModel}
                onChange={(e) => setGeminiModel(e.target.value)}
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-cyan-500"
              >
                {(settings.available_gemini_models ?? [
                  { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite", tier: "Free / Budget", description: "" },
                  { id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen", tier: "Free / Fast G4", description: "" },
                ]).map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label} ({m.tier})
                  </option>
                ))}
              </select>
              <p className="text-[10.5px] text-slate-500">
                {settings.available_gemini_models?.find((m) => m.id === geminiModel)?.description ||
                  "Used for text chat, tool loops, JSON imports, and AI memos across all apps."}
              </p>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-medium text-slate-300">
                Real-Time Live Voice Model
              </label>
              <select
                value={geminiLiveModel}
                onChange={(e) => setGeminiLiveModel(e.target.value)}
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-cyan-500"
              >
                {(settings.available_gemini_live_models ?? [
                  { id: "gemini-4-live", label: "Gemini 4 Live", tier: "Default Voice", description: "" },
                  { id: "gemini-3.8-live", label: "Gemini 3.8 Live", tier: "Low-Latency Voice", description: "" },
                ]).map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label} ({m.tier})
                  </option>
                ))}
              </select>
              <p className="text-[10.5px] text-slate-500">
                {settings.available_gemini_live_models?.find((m) => m.id === geminiLiveModel)?.description ||
                  "Used when clicking Live Voice inside Travel Agent or app agents."}
              </p>
            </div>
          </div>
        </div>

        <div className="space-y-2 text-xs pt-3 border-t border-slate-800/80">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-slate-300 font-medium">TMDB API Key (Tube)</span>
              <span className="text-[11px] text-slate-500 ml-2">
                Free personal key from themoviedb.org/settings/api unlocks full 8-service US streaming availability (v3 key or v4 Bearer token)
              </span>
            </div>
            <div className="flex items-center gap-2">
              {settings.tmdb_api_key_configured && !clearTmdbKey ? (
                <>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-medium">
                    Configured ({settings.tmdb_api_key_masked || "••••"})
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setClearTmdbKey(true);
                      setNewTmdbKey("");
                    }}
                    className="text-[11px] text-rose-400 hover:text-rose-300 underline"
                  >
                    Clear Key
                  </button>
                </>
              ) : clearTmdbKey ? (
                <span className="text-[11px] text-amber-300">
                  Key will be cleared on Save{" "}
                  <button
                    type="button"
                    onClick={() => setClearTmdbKey(false)}
                    className="underline ml-1 text-slate-300 hover:text-slate-100"
                  >
                    Undo
                  </button>
                </span>
              ) : (
                <span className="text-[11px] text-slate-500">Optional (keyless mode active)</span>
              )}
            </div>
          </div>

          <div className="relative">
            <input
              type={showTmdbKey ? "text" : "password"}
              value={newTmdbKey}
              onChange={(e) => {
                setNewTmdbKey(e.target.value);
                if (clearTmdbKey) setClearTmdbKey(false);
              }}
              placeholder={
                settings.tmdb_api_key_configured && !clearTmdbKey
                  ? "Enter a new TMDB key to replace the saved key..."
                  : "TMDB v3 API key or v4 Read Access Token..."
              }
              className="w-full pl-3 pr-10 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
            <button
              type="button"
              onClick={() => setShowTmdbKey((v) => !v)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
              title={showTmdbKey ? "Hide TMDB key" : "Show TMDB key"}
            >
              {showTmdbKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Wayfinder Credentials & Home Base */}
        <div className="space-y-3 text-xs pt-3 border-t border-slate-800/80">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-slate-300 font-medium">Google Places API (New) Key (Wayfinder)</span>
              <span className="text-[11px] text-slate-500 ml-2">
                Unlocks live ratings, review counts, hours &amp; price tiers (falls back to OpenStreetMap if blank)
              </span>
            </div>
            <div className="flex items-center gap-2">
              {settings.google_places_api_key_configured && !clearGplacesKey ? (
                <>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-medium">
                    Configured ({settings.google_places_api_key_masked || "••••"})
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setClearGplacesKey(true);
                      setNewGplacesKey("");
                    }}
                    className="text-[11px] text-rose-400 hover:text-rose-300 underline"
                  >
                    Clear Key
                  </button>
                </>
              ) : clearGplacesKey ? (
                <span className="text-[11px] text-amber-300">
                  Key will be cleared on Save{" "}
                  <button
                    type="button"
                    onClick={() => setClearGplacesKey(false)}
                    className="underline ml-1 text-slate-300 hover:text-slate-100"
                  >
                    Undo
                  </button>
                </span>
              ) : (
                <span className="text-[11px] text-slate-500">Optional (OSM active)</span>
              )}
            </div>
          </div>

          <div className="relative">
            <input
              type={showGplacesKey ? "text" : "password"}
              value={newGplacesKey}
              onChange={(e) => {
                setNewGplacesKey(e.target.value);
                if (clearGplacesKey) setClearGplacesKey(false);
              }}
              placeholder={
                settings.google_places_api_key_configured && !clearGplacesKey
                  ? "Enter a new Google Places key to replace the saved key..."
                  : "AIza... (Places API New)"
              }
              className="w-full pl-3 pr-10 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
            <button
              type="button"
              onClick={() => setShowGplacesKey((v) => !v)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
              title={showGplacesKey ? "Hide Google Places key" : "Show Google Places key"}
            >
              {showGplacesKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div>
              <span className="text-slate-300 font-medium">Ticketmaster Discovery API Key (Wayfinder)</span>
              <span className="text-[11px] text-slate-500 ml-2">
                Adds concerts, comedy, theater &amp; secondary sports schedules alongside keyless MLB/ESPN feeds
              </span>
            </div>
            <div className="flex items-center gap-2">
              {settings.ticketmaster_api_key_configured && !clearTmKey ? (
                <>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-medium">
                    Configured ({settings.ticketmaster_api_key_masked || "••••"})
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setClearTmKey(true);
                      setNewTmKey("");
                    }}
                    className="text-[11px] text-rose-400 hover:text-rose-300 underline"
                  >
                    Clear Key
                  </button>
                </>
              ) : clearTmKey ? (
                <span className="text-[11px] text-amber-300">
                  Key will be cleared on Save{" "}
                  <button
                    type="button"
                    onClick={() => setClearTmKey(false)}
                    className="underline ml-1 text-slate-300 hover:text-slate-100"
                  >
                    Undo
                  </button>
                </span>
              ) : (
                <span className="text-[11px] text-slate-500">Optional (MLB/ESPN active)</span>
              )}
            </div>
          </div>

          <div className="relative">
            <input
              type={showTmKey ? "text" : "password"}
              value={newTmKey}
              onChange={(e) => {
                setNewTmKey(e.target.value);
                if (clearTmKey) setClearTmKey(false);
              }}
              placeholder={
                settings.ticketmaster_api_key_configured && !clearTmKey
                  ? "Enter a new Ticketmaster key to replace the saved key..."
                  : "Ticketmaster Consumer Key..."
              }
              className="w-full pl-3 pr-10 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
            <button
              type="button"
              onClick={() => setShowTmKey((v) => !v)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
              title={showTmKey ? "Hide Ticketmaster key" : "Show Ticketmaster key"}
            >
              {showTmKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-[11px] text-slate-300 font-medium mb-1">
                Default Home City (Drive Time Estimates)
              </label>
              <input
                type="text"
                value={homeCity}
                onChange={(e) => setHomeCity(e.target.value)}
                placeholder="e.g. Pittsburgh, PA"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-300 font-medium mb-1">
                Default Home Airport (Flight Links)
              </label>
              <input
                type="text"
                maxLength={4}
                value={homeAirport}
                onChange={(e) => setHomeAirport(e.target.value.toUpperCase())}
                placeholder="e.g. PIT"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 font-mono uppercase focus:outline-none focus:border-cyan-500"
              />
            </div>
          </div>
        </div>
      </div>

      {/* 1.5 Local LLM (llama-server / OpenAI-Compatible) */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-emerald-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-100">
                Local LLM (llama-server / OpenAI-Compatible)
              </h2>
              <p className="text-xs text-slate-400">
                Route text JSON, grading, OSINT triage, and tool-calling agents to a local model on your LAN or loopback
              </p>
            </div>
          </div>

          <button
            type="button"
            role="switch"
            aria-checked={localLlmEnabled}
            onClick={() => setLocalLlmEnabled((v) => !v)}
            title={localLlmEnabled ? "Disable Local LLM" : "Enable Local LLM"}
            className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
              localLlmEnabled ? "bg-emerald-500" : "bg-slate-700"
            }`}
          >
            <span
              className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                localLlmEnabled ? "translate-x-4" : "translate-x-0"
              }`}
            />
          </button>
        </div>

        <div className="space-y-3 text-xs">
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              value={localLlmUrl}
              onChange={(e) => setLocalLlmUrl(e.target.value)}
              placeholder="http://127.0.0.1:8081"
              className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
            <button
              type="button"
              disabled={probingLocal}
              onClick={() => handleProbeLocalLlm(true)}
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 font-semibold disabled:opacity-50 transition shrink-0"
            >
              {probingLocal && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {probingLocal ? "Testing..." : "Detect Models & Test"}
            </button>
          </div>

          {localProbe && (
            <div
              className={`p-3 rounded-lg border text-[11px] space-y-1 ${
                localProbe.reachable && localProbe.test_ok !== false
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
                  : "bg-amber-500/10 border-amber-500/35 text-amber-200"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">
                  {localProbe.reachable
                    ? localProbe.test_ok === true
                      ? "Connected & JSON test passed"
                      : localProbe.test_ok === false
                      ? "Server reachable (chat test failed)"
                      : "Server reachable"
                    : "Server unreachable"}
                </span>
                <div className="flex flex-wrap items-center gap-2 font-mono text-[10.5px]">
                  {localProbe.loaded_model && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-950/60 border border-slate-700/80">
                      Loaded: {localProbe.loaded_model}
                    </span>
                  )}
                  {localProbe.tokens_per_sec != null && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-950/60 border border-slate-700/80">
                      {localProbe.tokens_per_sec} tok/s
                    </span>
                  )}
                  {localProbe.test_latency_ms != null && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-950/60 border border-slate-700/80">
                      {localProbe.test_latency_ms} ms
                    </span>
                  )}
                </div>
              </div>
              {localProbe.error && <div className="text-rose-300">{localProbe.error}</div>}
              {localProbe.test_reply && (
                <div className="text-slate-300 font-mono truncate">Reply: {localProbe.test_reply}</div>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="block text-[11px] font-medium text-slate-300">
                Local Model ID
              </label>
              {localProbe && localProbe.models.length > 0 ? (
                <select
                  value={localLlmModel}
                  onChange={(e) => setLocalLlmModel(e.target.value)}
                  className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-emerald-500"
                >
                  <option value="">Auto (currently loaded model)</option>
                  {localProbe.models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id} [{m.status}] ({m.modalities.join(", ")}
                      {m.vram_gb != null ? `, ~${m.vram_gb} GB` : ""})
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={localLlmModel}
                  onChange={(e) => setLocalLlmModel(e.target.value)}
                  placeholder="Blank = auto-pick loaded model (e.g. Phi-4-mini-instruct)"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
                />
              )}
              <p className="text-[10.5px] text-slate-500">
                Leave blank to follow whichever model is currently loaded on your llama-server.
              </p>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-medium text-slate-300">
                Global Routing Mode
              </label>
              <select
                value={localLlmRouting}
                onChange={(e) => setLocalLlmRouting(e.target.value)}
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-emerald-500"
              >
                <option value="hybrid">Hybrid (Local First, Gemini Fallback)</option>
                <option value="local_only">Local Only (Strict Privacy — Never Cloud)</option>
                <option value="cloud">Cloud Only (Gemini)</option>
              </select>
              <p className="text-[10.5px] text-slate-500">
                Live Voice, Deep Research, and grounded web search always use Gemini Cloud unless blocked by an app override.
              </p>
            </div>
          </div>

          <div className="pt-2 border-t border-slate-800/80 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium text-slate-300">
                Per-App Routing Overrides
              </span>
              <span className="text-[10.5px] text-slate-500">
                Lock Inkwell to Local Only for private grading while keeping Alpha on Cloud
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {[{ id: "metis", name: "Metis (Suite Mentor)" }, ...settings.registered_apps].map((app) => {
                const routeVal = localLlmAppRoutes[app.id] || "inherit";
                return (
                  <div
                    key={app.id}
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-950/60 border border-slate-800"
                  >
                    <span className="text-xs font-medium text-slate-200 truncate">{app.name}</span>
                    <select
                      value={routeVal}
                      onChange={(e) => {
                        const nextVal = e.target.value;
                        setLocalLlmAppRoutes((prev) => {
                          const copy = { ...prev };
                          if (nextVal === "inherit") {
                            delete copy[app.id];
                          } else {
                            copy[app.id] = nextVal;
                          }
                          return copy;
                        });
                      }}
                      className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200 focus:outline-none focus:border-emerald-500"
                    >
                      <option value="inherit">Inherit Global</option>
                      <option value="local">Local First</option>
                      <option value="local_only">Local Only (Private)</option>
                      <option value="cloud">Cloud (Gemini)</option>
                    </select>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* 2. Installed Apps */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <LayoutGrid className="w-4 h-4 text-indigo-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-100">Installed Apps</h2>
              <p className="text-xs text-slate-400">
                Choose which apps appear in the sidebar switcher ({enabledAppCount} of {settings.registered_apps.length} active)
              </p>
            </div>
          </div>
          {enabledAppCount <= 1 && (
            <span className="text-[11px] text-amber-300/90">
              At least one app must stay enabled
            </span>
          )}
        </div>

        <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-lg overflow-hidden">
          {settings.registered_apps.map((app) => {
            const isEnabled = settings.enabled_apps[app.id] ?? app.default_enabled;
            const locked = isEnabled && enabledAppCount <= 1;
            return (
              <div
                key={app.id}
                className="flex items-center justify-between gap-4 px-4 py-3 bg-slate-950/40"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-100">{app.name}</span>
                    <span className="text-[11px] text-slate-400">· {app.subtitle}</span>
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5">{app.description}</p>
                </div>

                <button
                  type="button"
                  role="switch"
                  aria-checked={isEnabled}
                  disabled={locked}
                  onClick={() => toggleApp(app.id)}
                  title={locked ? "At least one app must stay enabled" : isEnabled ? "Disable app" : "Enable app"}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors disabled:opacity-45 disabled:cursor-not-allowed ${
                    isEnabled ? "bg-emerald-500" : "bg-slate-700"
                  }`}
                >
                  <span
                    className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                      isEnabled ? "translate-x-4" : "translate-x-0"
                    }`}
                  />
                </button>
              </div>
            );
          })}
        </div>
      </div>

      {/* 3. Background Jobs & Work-Hours Market Turbo */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-100">
                Background Jobs &amp; Market Refresh Schedule
              </h2>
              <p className="text-xs text-slate-400">
                Configure faster work-hours ticker updates, per-job intervals, live telemetry, and manual triggers (changes apply immediately on Save)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={refreshJobsTelemetry}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 transition"
            title="Refresh live job status"
          >
            <RefreshCw className="w-3 h-3" /> Refresh Status
          </button>
        </div>

        {/* Work-Hours Market Ticker Turbo Panel */}
        <div className="rounded-lg border border-slate-800 bg-slate-950/55 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-cyan-400" />
              <span className="text-xs font-semibold text-slate-100">
                Work-Hours Market Ticker Turbo (Alpha &amp; Desk Companion)
              </span>
            </div>
            {jobsSnapshot && (
              <span
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] font-medium ${
                  jobsSnapshot.in_active_market_window
                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                    : "bg-sky-500/15 border-sky-500/35 text-sky-300"
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    jobsSnapshot.in_active_market_window ? "bg-emerald-400 animate-pulse" : "bg-sky-400"
                  }`}
                />
                {jobsSnapshot.market_window_label} · UI poll {jobsSnapshot.recommended_ticker_poll_sec}s
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-[11px] font-medium text-slate-300 block">Schedule Mode</span>
              <select
                value={marketSchedule.mode}
                onChange={(e) =>
                  setMarketSchedule((prev) => ({ ...prev, mode: e.target.value }))
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
              >
                <option value="work_hours">Work Hours (Custom Window)</option>
                <option value="rth_only">Regular Market Hours (9:30–16:00 ET)</option>
                <option value="always_fast">Always Fast (24/7)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] font-medium text-slate-300 block">Active Ticker Cadence</span>
              <select
                value={marketSchedule.active_interval_sec}
                onChange={(e) => {
                  const sec = Number(e.target.value);
                  setMarketSchedule((prev) => ({ ...prev, active_interval_sec: sec }));
                  setJobIntervalsSec((prev) => ({ ...prev, stocks_ticker_pulse: sec }));
                }}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
              >
                {!PULSE_INTERVAL_OPTIONS.some((o) => o.value === marketSchedule.active_interval_sec) && (
                  <option value={marketSchedule.active_interval_sec}>
                    {marketSchedule.active_interval_sec}s (custom)
                  </option>
                )}
                {PULSE_INTERVAL_OPTIONS.filter((o) => o.value <= 300).map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] font-medium text-slate-300 block">Off-Hours &amp; Weekend Behavior</span>
              <select
                value={marketSchedule.offhours_mode}
                onChange={(e) =>
                  setMarketSchedule((prev) => ({ ...prev, offhours_mode: e.target.value }))
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
              >
                <option value="23x5_crypto">23×5 Futures &amp; Crypto Only</option>
                <option value="throttled">Throttled Full Ticker List</option>
                <option value="paused">Paused Off-Hours</option>
              </select>
            </label>
          </div>

          {marketSchedule.mode === "work_hours" && (
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs items-end pt-1">
              <label className="space-y-1">
                <span className="text-[11px] font-medium text-slate-300 block">Work Start</span>
                <select
                  value={marketSchedule.work_start_hour}
                  onChange={(e) =>
                    setMarketSchedule((prev) => ({ ...prev, work_start_hour: Number(e.target.value) }))
                  }
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
                >
                  {HOUR_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-[11px] font-medium text-slate-300 block">Work End</span>
                <select
                  value={marketSchedule.work_end_hour}
                  onChange={(e) =>
                    setMarketSchedule((prev) => ({ ...prev, work_end_hour: Number(e.target.value) }))
                  }
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
                >
                  {END_HOUR_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-[11px] font-medium text-slate-300 block">Window Timezone</span>
                <select
                  value={marketSchedule.timezone}
                  onChange={(e) =>
                    setMarketSchedule((prev) => ({ ...prev, timezone: e.target.value }))
                  }
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
                >
                  <option value="America/New_York">Eastern Time (ET)</option>
                  <option value="local">Computer Local Time</option>
                </select>
              </label>

              <label className="inline-flex items-center gap-2 py-2 text-xs text-slate-200 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={marketSchedule.weekdays_only}
                  onChange={(e) =>
                    setMarketSchedule((prev) => ({ ...prev, weekdays_only: e.target.checked }))
                  }
                  className="rounded border-slate-700 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
                />
                Weekdays Only (Mon–Fri)
              </label>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs items-center pt-1">
            {marketSchedule.offhours_mode !== "paused" && (
              <label className="space-y-1">
                <span className="text-[11px] font-medium text-slate-300 block">Off-Hours Pulse Cadence</span>
                <select
                  value={marketSchedule.offhours_interval_sec}
                  onChange={(e) =>
                    setMarketSchedule((prev) => ({ ...prev, offhours_interval_sec: Number(e.target.value) }))
                  }
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
                >
                  {STANDARD_INTERVAL_OPTIONS.filter((o) => o.value <= 3600).map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <label className="space-y-1">
              <span className="text-[11px] font-medium text-slate-300 block">Off-Hours Full 1Y Technicals</span>
              <select
                value={marketSchedule.offhours_full_refresh}
                onChange={(e) =>
                  setMarketSchedule((prev) => ({ ...prev, offhours_full_refresh: e.target.value }))
                }
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
              >
                <option value="throttled">Throttled (60m+)</option>
                <option value="paused">Paused Off-Hours</option>
              </select>
            </label>

            <label className="inline-flex items-center gap-2 pt-4 text-xs text-slate-200 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={marketSchedule.desk_extended_tickers}
                onChange={(e) =>
                  setMarketSchedule((prev) => ({ ...prev, desk_extended_tickers: e.target.checked }))
                }
                className="rounded border-slate-700 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
              />
              Desk Companion: 23×5 futures &amp; PRE/POST prices
            </label>
          </div>
        </div>

        {/* Registered Jobs Table with Live Telemetry, Intervals & Run Now */}
        <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-lg overflow-hidden">
          {settings.registered_jobs.map((job) => {
            const jobEnabled = settings.background_jobs[job.id] ?? job.default_enabled;
            const parentEnabled = settings.enabled_apps[job.app_id] ?? true;
            const runtime: BackgroundJobRuntimeStatus | undefined =
              jobsSnapshot?.jobs?.find((j) => j.id === job.id) ??
              settings.job_statuses?.find((j) => j.id === job.id);
            const isRunning = Boolean(runningJobs[job.id] || runtime?.running);
            const configuredSec =
              jobIntervalsSec[job.id] ??
              runtime?.configured_interval_sec ??
              job.default_interval_sec ??
              900;
            const intervalOpts =
              job.id === "stocks_ticker_pulse" ? PULSE_INTERVAL_OPTIONS : STANDARD_INTERVAL_OPTIONS;
            const blockedReason = !parentEnabled
              ? "Parent app is disabled"
              : job.requires_local_llm && !localLlmEnabled
              ? "Enable Local LLM to run this job"
              : null;
            const note = jobRunNotes[job.id];
            const stateKey = runtime?.effective_state || (jobEnabled ? "active" : "paused_job");
            const stateLabel =
              runtime?.state_label ||
              (!parentEnabled
                ? "Paused (App disabled)"
                : !jobEnabled
                ? "Paused"
                : job.requires_local_llm && !localLlmEnabled
                ? "Paused (Local LLM disabled)"
                : "Active");

            return (
              <div
                key={job.id}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-4 py-3 bg-slate-950/40"
              >
                <div className="min-w-0 space-y-1 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-100">{job.name}</span>
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10.5px] font-medium ${jobStateBadgeClass(
                        isRunning ? "running" : stateKey,
                        runtime?.last_status || "idle"
                      )}`}
                    >
                      {isRunning && <Loader2 className="w-2.5 h-2.5 animate-spin" />}
                      {isRunning ? "Running..." : stateLabel}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400">{job.description}</p>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400 tabular-nums">
                    <span>
                      Last:{" "}
                      <span className="text-slate-200">
                        {formatRelativeAgo(runtime?.last_run_at)}
                      </span>
                      {runtime?.last_duration_ms != null && (
                        <span className="text-slate-500"> · {formatDurationMs(runtime.last_duration_ms)}</span>
                      )}
                    </span>
                    {runtime?.next_run_at && jobEnabled && parentEnabled && (
                      <span>
                        Next: <span className="text-cyan-300">{formatCountdown(runtime.next_run_at)}</span>
                      </span>
                    )}
                    {runtime?.last_summary && runtime.last_status !== "error" && (
                      <span className="text-slate-300 truncate max-w-md">{runtime.last_summary}</span>
                    )}
                    {runtime?.last_status === "error" && runtime.last_error && (
                      <span className="text-rose-300 truncate max-w-md">{runtime.last_error}</span>
                    )}
                    {note && (
                      <span className={note.ok ? "text-emerald-300" : "text-rose-300"}>
                        {note.text}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {job.id === "chef_local_photo_painter" && (
                    <>
                      <select
                        aria-label="FLUX dishes per run"
                        value={chefFluxBatchSize}
                        onChange={(e) => setChefFluxBatchSize(Number(e.target.value))}
                        title="Scheduled dishes painted per run"
                        className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200 focus:outline-none focus:border-cyan-500"
                      >
                        {![8, 16, 24, 32, 50, 100].includes(chefFluxBatchSize) && (
                          <option value={chefFluxBatchSize}>{chefFluxBatchSize} dishes</option>
                        )}
                        {[8, 16, 24, 32, 50, 100].map((n) => (
                          <option key={n} value={n}>
                            {n} dishes/run
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="FLUX GPU micro-batch size"
                        value={chefFluxGpuBatchSize}
                        onChange={(e) => setChefFluxGpuBatchSize(Number(e.target.value))}
                        title="Images generated simultaneously per GPU pass"
                        className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200 focus:outline-none focus:border-cyan-500"
                      >
                        {[1, 2, 3, 4].map((g) => (
                          <option key={g} value={g}>
                            {g}× GPU
                          </option>
                        ))}
                      </select>
                    </>
                  )}
                  {job.id === "photos_local_vision" && (
                    <select
                      aria-label="Darkroom photos per vision run"
                      value={photosVisionBatchSize}
                      onChange={(e) => setPhotosVisionBatchSize(Number(e.target.value))}
                      title="Photos analyzed per scheduled local vision run"
                      className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200 focus:outline-none focus:border-cyan-500"
                    >
                      {![8, 16, 24, 32, 48, 64, 100].includes(photosVisionBatchSize) && (
                        <option value={photosVisionBatchSize}>{photosVisionBatchSize} photos/run</option>
                      )}
                      {[8, 16, 24, 32, 48, 64, 100].map((n) => (
                        <option key={n} value={n}>
                          {n} photos/run
                        </option>
                      ))}
                    </select>
                  )}
                  <select
                    aria-label={`${job.name} interval`}
                    value={configuredSec}
                    onChange={(e) => {
                      const sec = Number(e.target.value);
                      setJobIntervalsSec((prev) => ({ ...prev, [job.id]: sec }));
                      if (job.id === "stocks_ticker_pulse") {
                        setMarketSchedule((prev) => ({ ...prev, active_interval_sec: sec }));
                      }
                    }}
                    title="Scheduled cadence"
                    className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200 focus:outline-none focus:border-cyan-500"
                  >
                    {!intervalOpts.some((o) => o.value === configuredSec) && (
                      <option value={configuredSec}>{configuredSec}s</option>
                    )}
                    {intervalOpts.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        Every {opt.label}
                      </option>
                    ))}
                  </select>

                  <button
                    type="button"
                    disabled={isRunning || Boolean(blockedReason)}
                    onClick={() => void handleRunJobNow(job.id)}
                    title={blockedReason || `Run ${job.name} now`}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-slate-200 disabled:opacity-45 disabled:cursor-not-allowed transition"
                  >
                    {isRunning ? (
                      <Loader2 className="w-3 h-3 animate-spin text-cyan-400" />
                    ) : (
                      <Play className="w-3 h-3 text-emerald-400" />
                    )}
                    Run Now
                  </button>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={jobEnabled}
                    onClick={() => toggleJob(job.id)}
                    title={jobEnabled ? "Pause background job" : "Enable background job"}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                      jobEnabled ? "bg-cyan-500" : "bg-slate-700"
                    }`}
                  >
                    <span
                      className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                        jobEnabled ? "translate-x-4" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Save Action */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={handleSave}
          disabled={saving}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold disabled:opacity-50 transition"
        >
          <Save className="w-4 h-4" />
          {saving ? "Saving..." : "Save System Settings"}
        </button>

        {savedMsg && (
          <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
            <CheckCircle2 className="w-4 h-4" /> Saved!
          </span>
        )}
      </div>
    </div>
  );
});
