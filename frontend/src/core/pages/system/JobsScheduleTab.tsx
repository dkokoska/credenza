import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Clock,
  Cpu,
  Loader2,
  Play,
  RefreshCw,
  Rss,
  Zap,
} from "lucide-react";
import type { SitRoomRefreshStatus } from "../../../apps/sitroom/types";
import type {
  BackgroundJobRuntimeStatus,
  BackgroundJobsStatusResponse,
  MarketRefreshScheduleConfig,
  RegisteredJobMeta,
} from "../../types";
import {
  END_HOUR_OPTIONS,
  HOUR_OPTIONS,
  PULSE_INTERVAL_OPTIONS,
  STANDARD_INTERVAL_OPTIONS,
  formatCountdown,
  formatDurationMs,
  formatIntervalCompact,
  formatRelativeAgo,
  jobStateBadgeClass,
} from "./shared";

interface Props {
  registeredJobs: RegisteredJobMeta[];
  enabledApps: Record<string, boolean>;
  backgroundJobs: Record<string, boolean>;
  jobIntervalsSec: Record<string, number>;
  marketSchedule: MarketRefreshScheduleConfig;
  jobsSnapshot: BackgroundJobsStatusResponse | null;
  jobStatuses?: BackgroundJobRuntimeStatus[];
  runningJobs: Record<string, boolean>;
  jobRunNotes: Record<string, { ok: boolean; text: string }>;
  localLlmEnabled: boolean;
  chefFluxBatchSize: number;
  chefFluxGpuBatchSize: number;
  photosVisionBatchSize: number;
  batchGpuLanePaused: boolean;
  onToggleBatchGpuLanePaused: () => void;
  onChangeChefFluxBatchSize: (val: number) => void;
  onChangeChefFluxGpuBatchSize: (val: number) => void;
  onChangePhotosVisionBatchSize: (val: number) => void;
  onChangeJobInterval: (jobId: string, sec: number) => void;
  onChangeMarketSchedule: (
    updater: (prev: MarketRefreshScheduleConfig) => MarketRefreshScheduleConfig
  ) => void;
  onToggleJob: (jobId: string) => void;
  onRunJobNow: (jobId: string) => void;
  onRefreshTelemetry: () => void;
  standaloneAlpha?: boolean;
  standaloneBriefcase?: boolean;
}

const MODE_LABELS: Record<string, string> = {
  work_hours: "Work Hours",
  rth_only: "RTH Only",
  always_fast: "24/7 Fast",
};

const OFFHOURS_LABELS: Record<string, string> = {
  "23x5_crypto": "23×5 crypto off-hours",
  throttled: "throttled off-hours",
  paused: "paused off-hours",
};

export const JobsScheduleTab: React.FC<Props> = ({
  registeredJobs,
  enabledApps,
  backgroundJobs,
  jobIntervalsSec,
  marketSchedule,
  jobsSnapshot,
  jobStatuses,
  runningJobs,
  jobRunNotes,
  localLlmEnabled,
  chefFluxBatchSize,
  chefFluxGpuBatchSize,
  photosVisionBatchSize,
  batchGpuLanePaused,
  onToggleBatchGpuLanePaused,
  onChangeChefFluxBatchSize,
  onChangeChefFluxGpuBatchSize,
  onChangePhotosVisionBatchSize,
  onChangeJobInterval,
  onChangeMarketSchedule,
  onToggleJob,
  onRunJobNow,
  onRefreshTelemetry,
  standaloneAlpha = false,
  standaloneBriefcase = false,
}) => {
  const isBriefcaseOnly = standaloneBriefcase || import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const showSitroomSync = !standaloneAlpha && import.meta.env.VITE_ALPHA_STANDALONE !== "true";
  const [scheduleOpen, setScheduleOpen] = useState(false);

  // Briefcase OSINT feeds & live sync state (skipped entirely in Standalone Alpha)
  const [sitroomStatus, setSitroomStatus] = useState<SitRoomRefreshStatus | null>(null);
  const [sitroomRefreshing, setSitroomRefreshing] = useState(false);
  const [sitroomAutoRefresh, setSitroomAutoRefresh] = useState<boolean>(true);
  const [sitroomErr, setSitroomErr] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    if (showSitroomSync) {
      import("../../../apps/sitroom/useSitRoomRefresh")
        .then((mod) => {
          if (mountedRef.current) setSitroomAutoRefresh(mod.getSitRoomAutoRefreshPref());
        })
        .catch(() => {});
    }
    return () => {
      mountedRef.current = false;
    };
  }, [showSitroomSync]);

  const fetchSitroomStatus = useCallback(async () => {
    if (!showSitroomSync) return;
    try {
      const { sitroomApi } = await import("../../../apps/sitroom/api");
      const res = await sitroomApi.getRefreshStatus();
      if (mountedRef.current) {
        setSitroomStatus(res);
      }
    } catch {
      // non-fatal
    }
  }, [showSitroomSync]);

  useEffect(() => {
    if (!showSitroomSync) return;
    void fetchSitroomStatus();
  }, [showSitroomSync, fetchSitroomStatus]);

  useEffect(() => {
    if (!showSitroomSync || !sitroomStatus?.running) return;
    const timer = window.setInterval(() => {
      void fetchSitroomStatus();
    }, 1200);
    return () => window.clearInterval(timer);
  }, [showSitroomSync, sitroomStatus?.running, fetchSitroomStatus]);

  const handleToggleSitroomAuto = () => {
    if (!showSitroomSync) return;
    setSitroomAutoRefresh((v) => {
      const next = !v;
      import("../../../apps/sitroom/useSitRoomRefresh")
        .then((mod) => mod.setSitRoomAutoRefreshPref(next))
        .catch(() => {});
      return next;
    });
  };

  const handleTriggerSitroomRefresh = async () => {
    if (!showSitroomSync) return;
    setSitroomRefreshing(true);
    setSitroomErr(null);
    try {
      const { sitroomApi } = await import("../../../apps/sitroom/api");
      const res = await sitroomApi.startRefresh({ includeGdelt: false, includeMarket: true });
      if (mountedRef.current) {
        setSitroomStatus(res);
      }
    } catch (err) {
      if (mountedRef.current) {
        setSitroomErr(err instanceof Error ? err.message : "Failed to start intel refresh");
      }
    } finally {
      if (mountedRef.current) {
        setSitroomRefreshing(false);
      }
    }
  };

  const { fastJobs, batchJobs, fastStats, batchStats } = useMemo(() => {
    const fastList: RegisteredJobMeta[] = [];
    const batchList: RegisteredJobMeta[] = [];
    const stats = {
      fast: { active: 0, running: 0, total: 0 },
      batch: { active: 0, running: 0, total: 0 },
    };
    for (const job of registeredJobs) {
      const isBatch = job.lane === "batch_gpu";
      if (isBatch) {
        batchList.push(job);
      } else {
        fastList.push(job);
      }
      const bucket = isBatch ? stats.batch : stats.fast;
      bucket.total += 1;
      const enabled = backgroundJobs[job.id] ?? job.default_enabled;
      const parentEnabled = enabledApps[job.app_id] ?? true;
      const runtime =
        jobsSnapshot?.jobs?.find((j) => j.id === job.id) ??
        jobStatuses?.find((j) => j.id === job.id);
      if (runningJobs[job.id] || runtime?.running) bucket.running += 1;
      if (
        enabled &&
        parentEnabled &&
        !(isBatch && batchGpuLanePaused) &&
        (!job.requires_local_llm || localLlmEnabled)
      ) {
        bucket.active += 1;
      }
    }
    return { fastJobs: fastList, batchJobs: batchList, fastStats: stats.fast, batchStats: stats.batch };
  }, [
    registeredJobs,
    backgroundJobs,
    enabledApps,
    jobsSnapshot,
    jobStatuses,
    runningJobs,
    localLlmEnabled,
    batchGpuLanePaused,
  ]);

  const scheduleSummary = `${MODE_LABELS[marketSchedule.mode] || marketSchedule.mode} · ${formatIntervalCompact(
    marketSchedule.active_interval_sec
  )} active · ${OFFHOURS_LABELS[marketSchedule.offhours_mode] || marketSchedule.offhours_mode}`;

  const renderJobRow = (job: RegisteredJobMeta) => {
    const isBatch = job.lane === "batch_gpu";
    const jobEnabled = backgroundJobs[job.id] ?? job.default_enabled;
    const parentEnabled = enabledApps[job.app_id] ?? true;
    const lanePaused = isBatch && batchGpuLanePaused;
    const runtime: BackgroundJobRuntimeStatus | undefined =
      jobsSnapshot?.jobs?.find((j) => j.id === job.id) ??
      jobStatuses?.find((j) => j.id === job.id);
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
    const effectiveStateKey = lanePaused
      ? "paused_lane"
      : runtime?.effective_state || (jobEnabled ? "active" : "paused_job");
    const effectiveStateLabel = lanePaused
      ? "Paused (Batch/GPU lane)"
      : runtime?.state_label ||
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
        className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 px-4 py-3 bg-slate-950/40"
      >
        <div className="min-w-0 space-y-1 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-slate-100">{job.name}</span>
            <span
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10.5px] font-medium ${jobStateBadgeClass(
                isRunning ? "running" : effectiveStateKey,
                runtime?.last_status || "idle"
              )}`}
            >
              {isRunning && <Loader2 className="w-2.5 h-2.5 animate-spin" />}
              {isRunning ? "Running..." : effectiveStateLabel}
            </span>
          </div>
          <p className="text-xs text-slate-400">{job.description}</p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400 tabular-nums">
            <span>
              Last:{" "}
              <span className="text-slate-200">{formatRelativeAgo(runtime?.last_run_at)}</span>
              {runtime?.last_duration_ms != null && (
                <span className="text-slate-500"> · {formatDurationMs(runtime.last_duration_ms)}</span>
              )}
            </span>
            {runtime?.next_run_at && jobEnabled && parentEnabled && !lanePaused && (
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
              <span className={note.ok ? "text-emerald-300" : "text-rose-300"}>{note.text}</span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {job.id === "chef_local_photo_painter" && (
            <>
              <select
                aria-label="FLUX dishes per run"
                value={chefFluxBatchSize}
                onChange={(e) => onChangeChefFluxBatchSize(Number(e.target.value))}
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
                onChange={(e) => onChangeChefFluxGpuBatchSize(Number(e.target.value))}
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
              onChange={(e) => onChangePhotosVisionBatchSize(Number(e.target.value))}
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
            onChange={(e) => onChangeJobInterval(job.id, Number(e.target.value))}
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
            onClick={() => onRunJobNow(job.id)}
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
            onClick={() => onToggleJob(job.id)}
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
  };

  return (
    <div className="space-y-4">
      {/* Fast-Lane Signals & Polling */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Zap className="w-4 h-4 text-emerald-400 shrink-0" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-100">Fast-Lane Signals &amp; Polling</h2>
                <span className="px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-[10.5px] text-emerald-300">
                  {fastStats.active}/{fastStats.total} active
                </span>
                {fastStats.running > 0 && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-[10.5px] text-cyan-300">
                    <Loader2 className="w-2.5 h-2.5 animate-spin" /> {fastStats.running} running
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                {isBriefcaseOnly
                  ? "Dedicated fast-lane worker pool for Briefcase & Metis — never blocked by local LLM jobs"
                  : "Dedicated fast-lane worker pool for Alpha, Briefcase & Metis — never blocked by GPU or batch jobs"}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onRefreshTelemetry}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 transition"
            title="Refresh live job status"
          >
            <RefreshCw className="w-3 h-3" /> Refresh
          </button>
        </div>

        <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-lg overflow-hidden">
          {fastJobs.map(renderJobRow)}
        </div>
      </div>

      {/* Batch & Local GPU Lane */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <Cpu className="w-4 h-4 text-amber-400 shrink-0" />
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-100">Batch &amp; Local GPU Lane</h2>
                <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-[10.5px] text-slate-300">
                  {batchStats.active}/{batchStats.total} active
                </span>
                {batchGpuLanePaused && (
                  <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/35 text-[10.5px] text-amber-300">
                    Lane Paused
                  </span>
                )}
                {(jobsSnapshot?.active_batch_gpu_job || batchStats.running > 0) && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-[10.5px] text-cyan-300">
                    <Loader2 className="w-2.5 h-2.5 animate-spin" />
                    {jobsSnapshot?.active_batch_gpu_job
                      ? `Running: ${jobsSnapshot.active_batch_gpu_job}`
                      : `${batchStats.running} running`}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                {showSitroomSync && !isBriefcaseOnly
                  ? "Serialized 1-at-a-time execution so FLUX, Darkroom Vision/Faces, and Ollama never collide on VRAM"
                  : "Serialized 1-at-a-time execution so local LLM jobs never collide on VRAM"}
              </p>
            </div>
          </div>

          <label className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800 cursor-pointer shrink-0">
            <span className="text-[11px] font-medium text-slate-300">Pause Batch/GPU</span>
            <button
              type="button"
              role="switch"
              aria-checked={batchGpuLanePaused}
              onClick={onToggleBatchGpuLanePaused}
              title={
                batchGpuLanePaused
                  ? "Resume scheduled Batch & Local GPU jobs (requires Save)"
                  : "Pause all scheduled Batch & Local GPU jobs while keeping Fast-Lane polling active"
              }
              className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                batchGpuLanePaused ? "bg-amber-500" : "bg-slate-700"
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                  batchGpuLanePaused ? "translate-x-4" : "translate-x-0"
                }`}
              />
            </button>
          </label>
        </div>

        <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-lg overflow-hidden">
          {batchJobs.map(renderJobRow)}
        </div>
      </div>

      {/* Collapsible Market Refresh Schedule */}
      {!isBriefcaseOnly && (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
        <button
          type="button"
          onClick={() => setScheduleOpen((v) => !v)}
          aria-expanded={scheduleOpen}
          className="w-full px-5 py-4 flex flex-wrap items-center justify-between gap-2 text-left hover:bg-slate-800/35 transition"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            {scheduleOpen ? (
              <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
            ) : (
              <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
            )}
            <Clock className="w-4 h-4 text-cyan-400 shrink-0" />
            <div className="min-w-0">
              <div className="text-sm font-semibold text-slate-100">
                Market Refresh Schedule (Work-Hours Turbo)
              </div>
              {!scheduleOpen && (
                <div className="text-xs text-slate-400 truncate mt-0.5">{scheduleSummary}</div>
              )}
            </div>
          </div>

          {jobsSnapshot && (
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[11px] font-medium shrink-0 ${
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
        </button>

        {scheduleOpen && (
          <div className="px-5 pb-5 pt-2 border-t border-slate-800/80 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <label className="space-y-1">
                <span className="text-[11px] font-medium text-slate-300 block">Schedule Mode</span>
                <select
                  value={marketSchedule.mode}
                  onChange={(e) =>
                    onChangeMarketSchedule((prev) => ({ ...prev, mode: e.target.value }))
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
                    onChangeMarketSchedule((prev) => ({ ...prev, active_interval_sec: sec }));
                    onChangeJobInterval("stocks_ticker_pulse", sec);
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
                <span className="text-[11px] font-medium text-slate-300 block">
                  Off-Hours &amp; Weekend Behavior
                </span>
                <select
                  value={marketSchedule.offhours_mode}
                  onChange={(e) =>
                    onChangeMarketSchedule((prev) => ({ ...prev, offhours_mode: e.target.value }))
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
                      onChangeMarketSchedule((prev) => ({
                        ...prev,
                        work_start_hour: Number(e.target.value),
                      }))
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
                      onChangeMarketSchedule((prev) => ({
                        ...prev,
                        work_end_hour: Number(e.target.value),
                      }))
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
                      onChangeMarketSchedule((prev) => ({ ...prev, timezone: e.target.value }))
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
                      onChangeMarketSchedule((prev) => ({
                        ...prev,
                        weekdays_only: e.target.checked,
                      }))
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
                  <span className="text-[11px] font-medium text-slate-300 block">
                    Off-Hours Pulse Cadence
                  </span>
                  <select
                    value={marketSchedule.offhours_interval_sec}
                    onChange={(e) =>
                      onChangeMarketSchedule((prev) => ({
                        ...prev,
                        offhours_interval_sec: Number(e.target.value),
                      }))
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
                <span className="text-[11px] font-medium text-slate-300 block">
                  Off-Hours Full 1Y Technicals
                </span>
                <select
                  value={marketSchedule.offhours_full_refresh}
                  onChange={(e) =>
                    onChangeMarketSchedule((prev) => ({
                      ...prev,
                      offhours_full_refresh: e.target.value,
                    }))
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
                    onChangeMarketSchedule((prev) => ({
                      ...prev,
                      desk_extended_tickers: e.target.checked,
                    }))
                  }
                  className="rounded border-slate-700 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
                />
                Desk Companion: 23×5 futures &amp; PRE/POST prices
              </label>
            </div>
          </div>
        )}
      </div>
      )}

      {/* Briefcase OSINT Feeds & Live Sync */}
      {showSitroomSync && (enabledApps.sitroom ?? true) && (() => {
        const isRunningNow = sitroomRefreshing || Boolean(sitroomStatus?.running);
        const feedsTotal = sitroomStatus?.feeds_total ?? 0;
        const feedsOk = sitroomStatus?.feeds_ok ?? 0;
        const feedsFailed = sitroomStatus?.feeds_failed ?? 0;
        const hasPartialFailures = !isRunningNow && feedsTotal > 0 && feedsFailed > 0;
        const stageText =
          sitroomStatus?.stage === "rss"
            ? "Refreshing feeds…"
            : sitroomStatus?.stage === "market"
            ? "Updating markets…"
            : sitroomStatus?.stage === "polymarket"
            ? "Updating Polymarket…"
            : sitroomStatus?.stage === "gdelt"
            ? "Warming GDELT…"
            : "Refreshing intel…";

        return (
          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-start gap-2.5 min-w-0">
              <Rss className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-sm font-semibold text-slate-100">
                    Briefcase OSINT Feeds &amp; Live Sync
                  </h2>
                  {feedsTotal > 0 && (
                    <span
                      title={
                        hasPartialFailures
                          ? `${feedsFailed} feed${feedsFailed === 1 ? "" : "s"} failed on last refresh — inspect health in Briefcase → Situation Desk → Settings`
                          : "All configured OSINT feeds succeeded on last refresh"
                      }
                      className={`px-2 py-0.5 rounded text-[10.5px] font-medium border tabular-nums ${
                        hasPartialFailures
                          ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                          : "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      }`}
                    >
                      {feedsOk}/{feedsTotal} feeds
                    </span>
                  )}
                  {isRunningNow ? (
                    <span className="inline-flex items-center gap-1.5 text-[11px] text-cyan-300 font-medium">
                      <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
                      {stageText}
                    </span>
                  ) : sitroomStatus?.last_rss_at ? (
                    <span className="text-[11px] text-slate-400">
                      Intel {formatRelativeAgo(sitroomStatus.last_rss_at)}
                    </span>
                  ) : null}
                </div>
                <p className="text-xs text-slate-400">
                  Visibility-aware 5-minute OSINT feed refresh &amp; market proxy sync for Briefcase.
                </p>
                {!isRunningNow && sitroomErr && (
                  <p className="text-[11px] text-rose-400">{sitroomErr}</p>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0 text-xs">
              <button
                type="button"
                onClick={handleToggleSitroomAuto}
                title="Toggle visibility-aware 5-minute background intel refresh"
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
                  sitroomAutoRefresh
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : "bg-slate-900 border-slate-800 text-slate-400"
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    sitroomAutoRefresh ? "bg-emerald-400 animate-pulse" : "bg-slate-500"
                  }`}
                />
                {sitroomAutoRefresh ? "Live: 5m" : "Paused"}
              </button>

              <button
                type="button"
                disabled={isRunningNow}
                onClick={() => void handleTriggerSitroomRefresh()}
                title="Fetch fresh OSINT RSS dispatches and market proxies in the background"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isRunningNow ? "animate-spin" : ""}`} />
                {isRunningNow ? "Refreshing..." : "Refresh Intel"}
              </button>
            </div>
          </div>
        );
      })()}
    </div>
  );
};
