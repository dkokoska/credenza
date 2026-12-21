import React, { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Cloud, Cpu, KeyRound, Loader2 } from "lucide-react";
import type {
  GeminiModelMeta,
  LocalLlmProbeResponse,
  RegisteredAppMeta,
} from "../../types";

interface Props {
  localLlmEnabled: boolean;
  onToggleLocalLlm: () => void;
  localLlmUrl: string;
  onChangeLocalLlmUrl: (url: string) => void;
  localLlmModel: string;
  onChangeLocalLlmModel: (model: string) => void;
  localLlmRouting: string;
  onChangeLocalLlmRouting: (routing: string) => void;
  localLlmAppRoutes: Record<string, string>;
  onChangeAppRoute: (appId: string, routeVal: string) => void;
  probingLocal: boolean;
  localProbe: LocalLlmProbeResponse | null;
  onProbeLocalLlm: (runTest: boolean) => void;
  geminiModel: string;
  onChangeGeminiModel: (model: string) => void;
  geminiLiveModel: string;
  onChangeGeminiLiveModel: (model: string) => void;
  availableGeminiModels?: GeminiModelMeta[];
  availableGeminiLiveModels?: GeminiModelMeta[];
  geminiKeyConfigured: boolean;
  registeredApps: RegisteredAppMeta[];
  standaloneAlpha?: boolean;
  onGoToKeys: () => void;
}

const ROUTE_SHORT_LABEL: Record<string, string> = {
  local: "Local 1st",
  local_only: "Local Only",
  cloud: "Cloud",
};

export const AiModelsTab: React.FC<Props> = ({
  localLlmEnabled,
  onToggleLocalLlm,
  localLlmUrl,
  onChangeLocalLlmUrl,
  localLlmModel,
  onChangeLocalLlmModel,
  localLlmRouting,
  onChangeLocalLlmRouting,
  localLlmAppRoutes,
  onChangeAppRoute,
  probingLocal,
  localProbe,
  onProbeLocalLlm,
  geminiModel,
  onChangeGeminiModel,
  geminiLiveModel,
  onChangeGeminiLiveModel,
  availableGeminiModels,
  availableGeminiLiveModels,
  geminiKeyConfigured,
  registeredApps,
  standaloneAlpha = false,
  onGoToKeys,
}) => {
  const [overridesOpen, setOverridesOpen] = useState(false);

  const isAlphaOnly = standaloneAlpha || import.meta.env.VITE_ALPHA_STANDALONE === "true";

  const allAppsForRouting = useMemo(
    () => [{ id: "metis", name: isAlphaOnly ? "Metis (Alpha Mentor)" : "Metis (Suite Mentor)" }, ...registeredApps],
    [registeredApps, isAlphaOnly]
  );

  const activeOverrides = useMemo(
    () =>
      allAppsForRouting
        .map((a) => ({
          id: a.id,
          name: a.id === "metis" ? "Metis" : a.name,
          mode: localLlmAppRoutes[a.id],
        }))
        .filter((x) => x.mode && x.mode !== "inherit"),
    [allAppsForRouting, localLlmAppRoutes]
  );

  const geminiChoices = availableGeminiModels ?? [
    { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite", tier: "Free / Budget", description: "" },
    { id: "gemini-helium", label: "Gemini Helium", tier: "Free / Fast G4", description: "" },
    { id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen", tier: "Free / Fast G4", description: "" },
    { id: "gemini-4-neon", label: "Gemini 4 Neon", tier: "Paid / Frontier", description: "" },
    { id: "gemini-4-carbon", label: "Gemini 4 Carbon", tier: "Paid / Deep Science", description: "" },
  ];

  const liveChoices = availableGeminiLiveModels ?? [
    { id: "gemini-4-live", label: "Gemini 4 Live", tier: "Default Voice", description: "" },
    { id: "gemini-3.8-live", label: "Gemini 3.8 Live", tier: "Low-Latency Voice", description: "" },
  ];

  return (
    <div className="space-y-4">
      {/* Local LLM Card */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Cpu className="w-4 h-4 text-emerald-400 shrink-0" />
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-100">
                  Local LLM (Ollama / llama-server)
                </h2>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10.5px] font-medium border ${
                    localLlmEnabled
                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      : "bg-slate-800 border-slate-700 text-slate-400"
                  }`}
                >
                  {localLlmEnabled ? "Enabled" : "Off"}
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                {isAlphaOnly
                  ? "Route chat, structured JSON tasks, filing/news digests, and local analysis to your local model server"
                  : "Route chat, structured JSON tasks, OSINT triage, and local vision to your local model server"}
              </p>
            </div>
          </div>

          <button
            type="button"
            role="switch"
            aria-checked={localLlmEnabled}
            onClick={onToggleLocalLlm}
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
              onChange={(e) => onChangeLocalLlmUrl(e.target.value)}
              placeholder="http://127.0.0.1:8081"
              className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
            <button
              type="button"
              disabled={probingLocal}
              onClick={() => onProbeLocalLlm(true)}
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
              <label className="block text-[11px] font-medium text-slate-300">Local Model ID</label>
              {localProbe && localProbe.models.length > 0 ? (
                <select
                  value={localLlmModel}
                  onChange={(e) => onChangeLocalLlmModel(e.target.value)}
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
                  onChange={(e) => onChangeLocalLlmModel(e.target.value)}
                  placeholder="Blank = auto-pick loaded model (e.g. gemma4:e4b)"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
                />
              )}
              <p className="text-[10.5px] text-slate-500">
                Leave blank to follow whichever model is currently loaded on your server.
              </p>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-medium text-slate-300">Global Routing Mode</label>
              <select
                value={localLlmRouting}
                onChange={(e) => onChangeLocalLlmRouting(e.target.value)}
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-emerald-500"
              >
                <option value="hybrid">Hybrid (Local First, Gemini Fallback)</option>
                <option value="local_only">Local Only (Strict Privacy — Never Cloud)</option>
                <option value="cloud">Cloud Only (Gemini)</option>
              </select>
              <p className="text-[10.5px] text-slate-500">
                Live Voice and Deep Research use Gemini Cloud unless blocked by an app override.
              </p>
            </div>
          </div>

          {/* Collapsible Per-App Overrides */}
          <div className="pt-2 border-t border-slate-800/80">
            <button
              type="button"
              onClick={() => setOverridesOpen((v) => !v)}
              aria-expanded={overridesOpen}
              className="w-full flex flex-wrap items-center justify-between gap-2 py-1 text-left group"
            >
              <div className="flex items-center gap-2">
                {overridesOpen ? (
                  <ChevronDown className="w-4 h-4 text-slate-400 group-hover:text-slate-200" />
                ) : (
                  <ChevronRight className="w-4 h-4 text-slate-400 group-hover:text-slate-200" />
                )}
                <span className="text-xs font-medium text-slate-200 group-hover:text-white">
                  Per-App Routing Overrides
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10.5px] border ${
                    activeOverrides.length > 0
                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      : "bg-slate-800 border-slate-700 text-slate-400"
                  }`}
                >
                  {activeOverrides.length > 0
                    ? `${activeOverrides.length} override${activeOverrides.length === 1 ? "" : "s"}`
                    : "All inherit global"}
                </span>
              </div>

              {!overridesOpen && activeOverrides.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {activeOverrides.slice(0, 4).map((o) => (
                    <span
                      key={o.id}
                      className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300"
                    >
                      {o.name}: {ROUTE_SHORT_LABEL[o.mode] || o.mode}
                    </span>
                  ))}
                  {activeOverrides.length > 4 && (
                    <span className="text-[10px] text-slate-500">
                      +{activeOverrides.length - 4} more
                    </span>
                  )}
                </div>
              )}
            </button>

            {overridesOpen && (
              <div className="pt-3 grid grid-cols-1 sm:grid-cols-2 gap-2">
                {allAppsForRouting.map((app) => {
                  const routeVal = localLlmAppRoutes[app.id] || "inherit";
                  return (
                    <div
                      key={app.id}
                      className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-950/60 border border-slate-800"
                    >
                      <span className="text-xs font-medium text-slate-200 truncate">{app.name}</span>
                      <select
                        value={routeVal}
                        onChange={(e) => onChangeAppRoute(app.id, e.target.value)}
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
            )}
          </div>
        </div>
      </div>

      {/* Gemini Cloud Models Card */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Cloud className="w-4 h-4 text-cyan-400 shrink-0" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Gemini Cloud Models</h2>
              <p className="text-xs text-slate-400">
                Select default text/tool and Live Voice models when routing to Gemini Cloud
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onGoToKeys}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-medium transition ${
              geminiKeyConfigured
                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/15"
                : "bg-amber-500/10 border-amber-500/35 text-amber-300 hover:bg-amber-500/15"
            }`}
          >
            <KeyRound className="w-3 h-3" />
            {geminiKeyConfigured ? "Gemini Key Configured" : "Configure Gemini Key →"}
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div className="space-y-1">
            <label className="block text-[11px] font-medium text-slate-300">
              Standard REST Agent &amp; JSON Model
            </label>
            <select
              value={geminiModel}
              onChange={(e) => onChangeGeminiModel(e.target.value)}
              className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-cyan-500"
            >
              {geminiChoices.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label} ({m.tier})
                </option>
              ))}
            </select>
            <p className="text-[10.5px] text-slate-500">
              {availableGeminiModels?.find((m) => m.id === geminiModel)?.description ||
                "Used for text chat, tool loops, JSON imports, and AI memos across all apps."}
            </p>
          </div>

          <div className="space-y-1">
            <label className="block text-[11px] font-medium text-slate-300">
              Real-Time Live Voice Model
            </label>
            <select
              value={geminiLiveModel}
              onChange={(e) => onChangeGeminiLiveModel(e.target.value)}
              className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-cyan-500"
            >
              {liveChoices.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label} ({m.tier})
                </option>
              ))}
            </select>
            <p className="text-[10.5px] text-slate-500">
              {availableGeminiLiveModels?.find((m) => m.id === geminiLiveModel)?.description ||
                "Used for low-latency bidirectional Live Voice across Metis and app agents."}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
