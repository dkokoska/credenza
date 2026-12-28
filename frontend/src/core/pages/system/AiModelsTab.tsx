import React, { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, ChevronRight, Cloud, Cpu, KeyRound, Loader2, RotateCcw, Square, Upload, Volume2 } from "lucide-react";
import { metisApi } from "../../metis/api";
import type { MetisOrpheusProbeResponse, MetisTtsStatus, MetisVrmStatus } from "../../metis/types";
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
  standaloneBriefcase?: boolean;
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
  standaloneBriefcase = false,
  onGoToKeys,
}) => {
  const [overridesOpen, setOverridesOpen] = useState(false);

  const isAlphaOnly = standaloneAlpha || import.meta.env.VITE_ALPHA_STANDALONE === "true";
  const isBriefcaseOnly = standaloneBriefcase || import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";

  const allAppsForRouting = useMemo(
    () => [
      {
        id: "metis",
        name: isAlphaOnly
          ? "Metis (Alpha Mentor)"
          : isBriefcaseOnly
          ? "Metis (Briefcase Assistant)"
          : "Metis (Suite Mentor)",
      },
      ...registeredApps,
    ],
    [registeredApps, isAlphaOnly, isBriefcaseOnly]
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
                  : isBriefcaseOnly
                  ? "Route OSINT triage, SitReps, global briefs, dossier synthesis, and Whisper Agent to your local model server"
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

      {/* Metis Local Neural Voice Card */}
      <MetisVoiceSystemCard />
    </div>
  );
};

const FALLBACK_TTS_VOICES = [
  { id: "blend_transatlantic", label: "Transatlantic Scholar · Heart + Emma (Blend)" },
  { id: "blend_poised_bright", label: "Poised & Bright · Aoede + Bella (Blend)" },
  { id: "blend_soft_observatory", label: "Soft Observatory · Sarah + Nicole (Blend)" },
  { id: "af_heart", label: "Heart · Warm & Natural" },
  { id: "af_aoede", label: "Aoede · Smooth & Poised" },
  { id: "af_bella", label: "Bella · Bright Conversational" },
  { id: "bf_emma", label: "Emma · Crisp British Scholar" },
];

const FALLBACK_ORPHEUS_VOICES = [
  { id: "tara", label: "Tara · Warm & Conversational" },
  { id: "leah", label: "Leah · Calm & Smooth" },
  { id: "jess", label: "Jess · Expressive & Bright" },
  { id: "mia", label: "Mia · Clear & Friendly" },
  { id: "zoe", label: "Zoe · Crisp & Direct" },
  { id: "leo", label: "Leo · Steady & Warm (Male)" },
  { id: "dan", label: "Dan · Calm & Grounded (Male)" },
  { id: "zac", label: "Zac · Casual & Upbeat (Male)" },
];

const MetisVoiceSystemCard: React.FC = () => {
  const [ttsStatus, setTtsStatus] = useState<MetisTtsStatus | null>(null);
  const [ttsEngine, setTtsEngine] = useState<string>("auto");
  const [orpheusUrl, setOrpheusUrl] = useState("http://100.83.194.0:5005");
  const [orpheusVoice, setOrpheusVoice] = useState("tara");
  const [voice, setVoice] = useState("blend_transatlantic");
  const [speed, setSpeed] = useState(1.0);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const [avatarMode, setAvatarMode] = useState("3d");
  const [vrmStatus, setVrmStatus] = useState<MetisVrmStatus | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [savedBadge, setSavedBadge] = useState(false);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewPlaying, setPreviewPlaying] = useState(false);
  const [lastEnginePlayed, setLastEnginePlayed] = useState<"orpheus" | "kokoro" | null>(null);
  const [probing, setProbing] = useState(false);
  const [probeResult, setProbeResult] = useState<MetisOrpheusProbeResponse | null>(null);
  const [vrmBusy, setVrmBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const savedTimerRef = useRef<number | null>(null);
  const speedTimerRef = useRef<number | null>(null);
  const vrmInputRef = useRef<HTMLInputElement | null>(null);

  const stopPreview = () => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current = null;
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    setPreviewPlaying(false);
  };

  useEffect(() => {
    let active = true;
    Promise.all([metisApi.getTtsVoices(), metisApi.getConfig(), metisApi.getVrmStatus()])
      .then(([status, cfg, vrm]) => {
        if (!active) return;
        setTtsStatus(status);
        setTtsEngine(cfg.tts_engine || "auto");
        setOrpheusUrl(cfg.orpheus_url ?? status.default_orpheus_url ?? "http://100.83.194.0:5005");
        setOrpheusVoice(cfg.orpheus_voice || status.default_orpheus_voice || "tara");
        setVoice(cfg.tts_voice || status.default_voice || "blend_transatlantic");
        setSpeed(typeof cfg.tts_speed === "number" ? cfg.tts_speed : 1.0);
        setAutoSpeak(Boolean(cfg.tts_auto_speak));
        setAvatarMode(cfg.avatar_mode || "3d");
        setVrmStatus(vrm);
        setLoaded(true);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load Metis voice settings.");
        setLoaded(true);
      });
    return () => {
      active = false;
      stopPreview();
      if (savedTimerRef.current) window.clearTimeout(savedTimerRef.current);
      if (speedTimerRef.current) window.clearTimeout(speedTimerRef.current);
    };
  }, []);

  const flashSaved = () => {
    setSavedBadge(true);
    if (savedTimerRef.current) window.clearTimeout(savedTimerRef.current);
    savedTimerRef.current = window.setTimeout(() => setSavedBadge(false), 2000);
  };

  const persist = async (patch: {
    tts_engine?: string;
    orpheus_url?: string;
    orpheus_voice?: string;
    tts_voice?: string;
    tts_speed?: number;
    tts_auto_speak?: boolean;
    avatar_mode?: string;
  }) => {
    setError(null);
    try {
      await metisApi.saveConfig(patch);
      window.dispatchEvent(new CustomEvent("metis-config-updated"));
      flashSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save voice setting.");
    }
  };

  const handleEngineChange = (next: string) => {
    setTtsEngine(next);
    void persist({ tts_engine: next });
  };

  const handleOrpheusVoiceChange = (next: string) => {
    setOrpheusVoice(next);
    void persist({ orpheus_voice: next });
  };

  const handleVoiceChange = (nextVoice: string) => {
    setVoice(nextVoice);
    void persist({ tts_voice: nextVoice });
  };

  const handleAvatarModeChange = (nextMode: string) => {
    setAvatarMode(nextMode);
    void persist({ avatar_mode: nextMode });
  };

  const handleSpeedChange = (nextSpeed: number) => {
    setSpeed(nextSpeed);
    if (speedTimerRef.current) window.clearTimeout(speedTimerRef.current);
    speedTimerRef.current = window.setTimeout(() => {
      void persist({ tts_speed: nextSpeed });
    }, 250);
  };

  const commitSpeedNow = (nextSpeed: number) => {
    if (speedTimerRef.current) {
      window.clearTimeout(speedTimerRef.current);
      speedTimerRef.current = null;
    }
    void persist({ tts_speed: nextSpeed });
  };

  const handleToggleAutoSpeak = () => {
    const nextVal = !autoSpeak;
    setAutoSpeak(nextVal);
    void persist({ tts_auto_speak: nextVal });
  };

  const handleProbeOrpheus = async () => {
    setProbing(true);
    setProbeResult(null);
    setError(null);
    try {
      const cleanedUrl = orpheusUrl.trim();
      await persist({ orpheus_url: cleanedUrl });
      const res = await metisApi.probeOrpheus(cleanedUrl);
      setProbeResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Orpheus probe failed.");
    } finally {
      setProbing(false);
    }
  };

  const handlePreview = async () => {
    if (previewPlaying) {
      stopPreview();
      return;
    }
    setPreviewBusy(true);
    setError(null);
    try {
      const { buffer: wavBuf, engine } = await metisApi.synthesizeTts({
        text: "Hello David! I am Metis, ready across Credenza, Atlas, and CogWorks.",
        voice,
        speed,
        engine: ttsEngine,
        orpheus_url: orpheusUrl.trim(),
        orpheus_voice: orpheusVoice,
      });
      setLastEnginePlayed(engine);
      stopPreview();
      const url = URL.createObjectURL(new Blob([wavBuf], { type: "audio/wav" }));
      audioUrlRef.current = url;
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => stopPreview();
      audio.onerror = () => {
        stopPreview();
        setError("Audio playback failed in browser.");
      };
      setPreviewPlaying(true);
      await audio.play();
    } catch (err) {
      stopPreview();
      setError(err instanceof Error ? err.message : "Voice preview failed.");
    } finally {
      setPreviewBusy(false);
    }
  };

  const handleVrmUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setVrmBusy(true);
    setError(null);
    try {
      const st = await metisApi.uploadVrm(file);
      setVrmStatus(st);
      flashSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload .vrm avatar.");
    } finally {
      setVrmBusy(false);
    }
  };

  const handleVrmDelete = async () => {
    setVrmBusy(true);
    setError(null);
    try {
      const st = await metisApi.deleteVrm();
      setVrmStatus(st);
      flashSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove .vrm avatar.");
    } finally {
      setVrmBusy(false);
    }
  };

  const voicesList = ttsStatus?.voices?.length ? ttsStatus.voices : FALLBACK_TTS_VOICES;
  const orpheusVoicesList = ttsStatus?.orpheus_voices?.length
    ? ttsStatus.orpheus_voices
    : FALLBACK_ORPHEUS_VOICES;
  const available = ttsStatus ? ttsStatus.available : true;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Volume2 className="w-4 h-4 text-amber-400 shrink-0" />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-100">
                Metis Voice &amp; 3D Avatar (Orpheus 5090 + Kokoro + WebGL)
              </h2>
              <span
                className={`px-2 py-0.5 rounded-full text-[10.5px] font-medium border ${
                  available
                    ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                    : "bg-slate-800 border-slate-700 text-slate-400"
                }`}
              >
                {available
                  ? `Kokoro ${(ttsStatus?.precision || "cpu").toUpperCase()} Ready`
                  : "Kokoro Unavailable"}
              </span>
              {lastEnginePlayed && (
                <span
                  className={`px-2 py-0.5 rounded-full text-[10.5px] font-medium border ${
                    lastEnginePlayed === "orpheus"
                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      : "bg-sky-500/15 border-sky-500/35 text-sky-300"
                  }`}
                >
                  Last played: {lastEnginePlayed === "orpheus" ? "Orpheus 5090" : "Kokoro CPU"}
                </span>
              )}
              {savedBadge && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-medium border bg-emerald-500/15 border-emerald-500/35 text-emerald-300">
                  <Check className="w-3 h-3" />
                  Saved
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Uses your Windows 5090 Orpheus 3B worker when awake, with automatic fallback to Ubuntu CPU Kokoro. Applies suite-wide.
            </p>
          </div>
        </div>
      </div>

      {/* Row 1: Engine + 5090 Endpoint + Probe */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3 text-xs items-end">
        <label className="md:col-span-4 space-y-1">
          <span className="block text-[11px] font-medium text-slate-300">Voice Engine</span>
          <select
            value={ttsEngine}
            disabled={!loaded}
            onChange={(e) => handleEngineChange(e.target.value)}
            className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-amber-500 disabled:opacity-50"
          >
            <option value="auto">Auto · 5090 Orpheus → Kokoro Fallback</option>
            <option value="kokoro">Local Kokoro (Ubuntu CPU)</option>
            <option value="orpheus">5090 Orpheus Only</option>
          </select>
        </label>

        <label className="md:col-span-6 space-y-1">
          <span className="block text-[11px] font-medium text-slate-300">
            Windows 5090 Orpheus URL
          </span>
          <input
            type="text"
            value={orpheusUrl}
            disabled={!loaded}
            onChange={(e) => setOrpheusUrl(e.target.value)}
            onBlur={() => void persist({ orpheus_url: orpheusUrl.trim() })}
            placeholder="http://100.83.194.0:5005"
            className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono text-xs placeholder:text-slate-500 focus:outline-none focus:border-emerald-500 disabled:opacity-50"
          />
        </label>

        <div className="md:col-span-2">
          <button
            type="button"
            disabled={!loaded || probing}
            onClick={() => void handleProbeOrpheus()}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 font-semibold disabled:opacity-50 transition h-[34px]"
          >
            {probing && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {probing ? "Testing..." : "Test 5090"}
          </button>
        </div>
      </div>

      {probeResult && (
        <div
          className={`text-[11px] rounded-lg px-3 py-2 border flex flex-wrap items-center justify-between gap-2 ${
            probeResult.reachable
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
              : "bg-amber-500/10 border-amber-500/30 text-amber-200"
          }`}
        >
          <span>
            {probeResult.reachable ? "5090 Orpheus Online: " : "5090 Orpheus Offline (Kokoro fallback active): "}
            {probeResult.detail}
          </span>
          <span className="font-mono text-[10.5px] opacity-80">{probeResult.latency_ms} ms</span>
        </div>
      )}

      {/* Row 2: Orpheus Voice + Kokoro Fallback + Speed + Auto-speak + Test Voice */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3 text-xs items-end">
        <label className="md:col-span-3 space-y-1">
          <span className="block text-[11px] font-medium text-slate-300">Orpheus 3B Voice</span>
          <select
            value={orpheusVoice}
            disabled={!loaded}
            onChange={(e) => handleOrpheusVoiceChange(e.target.value)}
            className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-emerald-500 disabled:opacity-50"
          >
            {orpheusVoicesList.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
        </label>

        <label className="md:col-span-3 space-y-1">
          <span className="block text-[11px] font-medium text-slate-300">Kokoro Fallback Voice</span>
          <select
            value={voice}
            disabled={!loaded || !available}
            onChange={(e) => handleVoiceChange(e.target.value)}
            className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-amber-500 disabled:opacity-50"
          >
            {voicesList.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
        </label>

        <label className="md:col-span-2 space-y-1">
          <span className="flex items-center justify-between text-[11px] font-medium text-slate-300">
            <span>Speed</span>
            <span className="font-mono text-amber-300">{speed.toFixed(2)}×</span>
          </span>
          <div className="flex items-center h-[34px]">
            <input
              type="range"
              min={0.8}
              max={1.2}
              step={0.05}
              disabled={!loaded}
              value={speed}
              onChange={(e) => handleSpeedChange(parseFloat(e.target.value))}
              onMouseUp={(e) => commitSpeedNow(parseFloat((e.target as HTMLInputElement).value))}
              onTouchEnd={(e) => commitSpeedNow(parseFloat((e.target as HTMLInputElement).value))}
              onKeyUp={(e) => commitSpeedNow(parseFloat((e.target as HTMLInputElement).value))}
              className="w-full accent-amber-400 cursor-pointer disabled:opacity-50"
            />
          </div>
        </label>

        <div className="md:col-span-2 flex items-center justify-between md:flex-col md:items-start gap-1 h-[54px] justify-center">
          <span className="text-[11px] font-medium text-slate-300">Auto-speak</span>
          <button
            type="button"
            role="switch"
            aria-checked={autoSpeak}
            disabled={!loaded}
            onClick={handleToggleAutoSpeak}
            title={autoSpeak ? "Disable auto-speak replies" : "Enable auto-speak replies"}
            className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors disabled:opacity-50 ${
              autoSpeak ? "bg-amber-500" : "bg-slate-700"
            }`}
          >
            <span
              className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                autoSpeak ? "translate-x-4" : "translate-x-0"
              }`}
            />
          </button>
        </div>

        <div className="md:col-span-2">
          <button
            type="button"
            disabled={!loaded || previewBusy}
            onClick={() => void handlePreview()}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold disabled:opacity-50 transition h-[34px]"
          >
            {previewBusy ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : previewPlaying ? (
              <Square className="w-3.5 h-3.5" />
            ) : (
              <Volume2 className="w-3.5 h-3.5" />
            )}
            {previewBusy ? "Speaking..." : previewPlaying ? "Stop" : "Test Voice"}
          </button>
        </div>
      </div>

      {/* Row 3: Metis 3D Presence & Custom .vrm Upload */}
      <div className="pt-3 border-t border-slate-800/80 grid grid-cols-1 md:grid-cols-12 gap-3 text-xs items-end">
        <label className="md:col-span-5 space-y-1">
          <span className="block text-[11px] font-medium text-slate-300">
            Metis Presence Style (runs on browser GPU / 5090)
          </span>
          <select
            value={avatarMode}
            disabled={!loaded}
            onChange={(e) => handleAvatarModeChange(e.target.value)}
            className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-cyan-500 disabled:opacity-50"
          >
            <option value="3d">3D Observatory Avatar (WebGL / VRM)</option>
            <option value="portrait">2D Animated Portrait</option>
            <option value="orb">Astrolabe Orb Only</option>
          </select>
        </label>

        <div className="md:col-span-7 flex flex-wrap items-center gap-2">
          <input
            ref={vrmInputRef}
            type="file"
            accept=".vrm,.glb"
            className="hidden"
            onChange={(e) => void handleVrmUpload(e)}
          />
          <button
            type="button"
            disabled={vrmBusy}
            onClick={() => vrmInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold disabled:opacity-50 transition h-[34px]"
          >
            <Upload className="w-3.5 h-3.5" />
            {vrmBusy ? "Uploading..." : "Upload .vrm Avatar"}
          </button>
          {vrmStatus?.has_custom_vrm && (
            <button
              type="button"
              disabled={vrmBusy}
              onClick={() => void handleVrmDelete()}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 font-semibold disabled:opacity-50 transition h-[34px]"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Remove .vrm
            </button>
          )}
          <span className="text-[11px] text-slate-400">
            {vrmStatus?.has_custom_vrm
              ? `Custom VRM loaded (${(vrmStatus.size_bytes / (1024 * 1024)).toFixed(1)} MB)`
              : "Using built-in 3D Observatory medallion (drop any .vrm/.glb humanoid rig anytime)"}
          </span>
        </div>
      </div>

      {error && (
        <div className="text-[11px] text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 py-2">
          {error}
        </div>
      )}
    </div>
  );
};
