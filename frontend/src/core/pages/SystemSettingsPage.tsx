import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Cpu,
  Eye,
  EyeOff,
  KeyRound,
  LayoutGrid,
  Loader2,
  Save,
  Wrench,
  X,
} from "lucide-react";
import { coreApi } from "../api";
import type { LocalLlmProbeResponse, SystemSettingsResponse } from "../types";

interface Props {
  onSettingsSaved?: (updated: SystemSettingsResponse) => void;
  onExit?: () => void;
}

export const SystemSettingsPage: React.FC<Props> = ({ onSettingsSaved, onExit }) => {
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
  const [probingLocal, setProbingLocal] = useState(false);
  const [localProbe, setLocalProbe] = useState<LocalLlmProbeResponse | null>(null);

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
      })
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : "Failed to load system settings"));
  };

  useEffect(() => {
    loadSettings();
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

  const handleSave = async () => {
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
      });
      setSettings(updated);
      setLocalLlmEnabled(Boolean(updated.local_llm_enabled));
      setLocalLlmUrl(updated.local_llm_url || "http://127.0.0.1:8081");
      setLocalLlmModel(updated.local_llm_model || "");
      setLocalLlmRouting(updated.local_llm_routing || "hybrid");
      setLocalLlmAppRoutes(updated.local_llm_app_routes || {});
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
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save system settings");
    } finally {
      setSaving(false);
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
              {settings.registered_apps.map((app) => {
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

      {/* 3. Background Jobs */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-400" />
          <div>
            <h2 className="text-base font-semibold text-slate-100">Background Jobs</h2>
            <p className="text-xs text-slate-400">
              Control scheduled backend workers (automatically paused whenever their parent app is disabled)
            </p>
          </div>
        </div>

        <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-lg overflow-hidden">
          {settings.registered_jobs.map((job) => {
            const jobEnabled = settings.background_jobs[job.id] ?? job.default_enabled;
            const parentEnabled = settings.enabled_apps[job.app_id] ?? true;
            return (
              <div
                key={job.id}
                className="flex items-center justify-between gap-4 px-4 py-3 bg-slate-950/40"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-100">{job.name}</span>
                    {!parentEnabled && (
                      <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[10px] text-amber-300">
                        Paused (parent app disabled)
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5">{job.description}</p>
                </div>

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
};
