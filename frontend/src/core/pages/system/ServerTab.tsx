import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Hammer,
  Loader2,
  PauseCircle,
  PlayCircle,
  Power,
  RefreshCw,
  RotateCw,
  Server,
  Terminal,
  XCircle,
} from "lucide-react";
import { coreApi, waitForServerReboot } from "../../api";
import type { ServerLogsResponse, ServerStatusResponse } from "../../types";
import { BackupVaultCard, McpConfigCard } from "./BackupVaultCard";

function formatUptime(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${rem}s`;
  return `${rem}s`;
}

interface ServerTabProps {
  standaloneAlpha?: boolean;
  standaloneBriefcase?: boolean;
}

export const ServerTab: React.FC<ServerTabProps> = ({
  standaloneAlpha = false,
  standaloneBriefcase = false,
}) => {
  const isAlphaOnly = standaloneAlpha || import.meta.env.VITE_ALPHA_STANDALONE === "true";
  const isBriefcaseOnly = standaloneBriefcase || import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const [status, setStatus] = useState<ServerStatusResponse | null>(null);
  const [logs, setLogs] = useState<ServerLogsResponse | null>(null);
  const [logTab, setLogTab] = useState<"stderr" | "stdout" | "control">("stderr");
  const [loading, setLoading] = useState(true);
  const [forceKill, setForceKill] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);

  const [phase, setPhase] = useState<"idle" | "restarting" | "rebuilding" | "reconnected" | "stopped" | "error">("idle");
  const [phaseMsg, setPhaseMsg] = useState("");
  const [elapsedSec, setElapsedSec] = useState(0);
  const [busyScheduler, setBusyScheduler] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [st, lg] = await Promise.all([
        coreApi.getServerStatus(),
        coreApi.getServerLogs(80),
      ]);
      setStatus(st);
      setLogs(lg);
      if (phase === "stopped" || phase === "error") {
        setPhase("idle");
        setPhaseMsg("");
      }
    } catch (err) {
      if (phase === "idle") {
        setPhase("error");
        setPhaseMsg(err instanceof Error ? err.message : "Could not reach server.");
      }
    } finally {
      setLoading(false);
    }
  }, [phase]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleServerAction = async (action: "restart" | "rebuild" | "stop") => {
    setConfirmStop(false);
    setElapsedSec(0);
    try {
      const res = await coreApi.triggerServerAction({ action, force: forceKill });
      if (action === "stop") {
        setPhase("stopped");
        setPhaseMsg(
          isAlphaOnly
            ? "Alpha server stopped cleanly. Run .\\start-alpha.ps1 (or ./start-alpha.sh) on the host PC to start it again."
            : isBriefcaseOnly
            ? "Briefcase server stopped cleanly. Run ./start-briefcase.sh (or .\\start-briefcase.ps1) on the host to start it again."
            : "Credenza server stopped cleanly. Run .\\start.ps1 on the host PC to start it again."
        );
        return;
      }

      setPhase(action === "rebuild" ? "rebuilding" : "restarting");
      setPhaseMsg(res.message);
      const maxWait = action === "rebuild" ? 150_000 : 75_000;
      const booted = await waitForServerReboot(res.previous_boot_id, maxWait, setElapsedSec);
      if (booted) {
        setPhase("reconnected");
        setPhaseMsg(`Server PID ${booted.pid} is online — refreshing interface...`);
        window.setTimeout(() => {
          window.location.reload();
        }, 700);
      } else {
        setPhase("error");
        const latestLogs = await coreApi.getServerLogs(80).catch(() => null);
        if (latestLogs) {
          setLogs(latestLogs);
          if (latestLogs.control && latestLogs.control.length > 0) {
            setLogTab("control");
          }
        }
        setPhaseMsg("Server did not respond within timeout. Check Control Log or .run/server.err.log on host.");
      }
    } catch (err) {
      setPhase("error");
      setPhaseMsg(err instanceof Error ? err.message : `Failed to ${action} server.`);
    }
  };

  const handleToggleScheduler = async () => {
    if (!status) return;
    setBusyScheduler(true);
    try {
      const nextAct = status.scheduler_running ? "stop" : "start";
      const res = await coreApi.controlScheduler(nextAct);
      setPhaseMsg(res.message);
      await refresh();
    } catch (err) {
      setPhase("error");
      setPhaseMsg(err instanceof Error ? err.message : "Failed to toggle background engine.");
    } finally {
      setBusyScheduler(false);
    }
  };

  const activeLines =
    logTab === "stderr"
      ? logs?.stderr || []
      : logTab === "control"
      ? logs?.control || []
      : logs?.stdout || [];
  const inTransition = phase === "restarting" || phase === "rebuilding";

  return (
    <div className="space-y-4 text-xs">
      {/* Live State Banner */}
      {phase !== "idle" && (
        <div
          className={`rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-3 ${
            phase === "reconnected"
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
              : phase === "stopped"
              ? "bg-amber-500/15 border-amber-500/40 text-amber-100"
              : phase === "error"
              ? "bg-rose-500/15 border-rose-500/40 text-rose-200"
              : "bg-cyan-500/15 border-cyan-500/40 text-cyan-100"
          }`}
        >
          <div className="flex items-center gap-2.5">
            {inTransition ? (
              <Loader2 className="w-4 h-4 animate-spin text-cyan-300 shrink-0" />
            ) : phase === "reconnected" ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            ) : phase === "error" ? (
              <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
            ) : (
              <Power className="w-4 h-4 text-amber-300 shrink-0" />
            )}
            <div>
              <div className="font-bold">{phaseMsg}</div>
              {inTransition && (
                <div className="text-[11px] opacity-80 tabular-nums">
                  Waiting for new boot ID on port {status?.port ?? 8080} · {elapsedSec}s elapsed
                </div>
              )}
            </div>
          </div>

          {phase === "stopped" && (
            <button
              type="button"
              onClick={() => void refresh()}
              className="px-3 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:border-amber-400"
            >
              Check Connection
            </button>
          )}
        </div>
      )}

      {/* Status Card */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Server className="w-4 h-4 text-cyan-400 shrink-0" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                {isAlphaOnly ? "Alpha Server Runtime" : "Credenza Server Runtime"}
              </h2>
              <p className="text-[11px] text-slate-400">
                {isAlphaOnly
                  ? "Manage the Standalone Alpha FastAPI server and background job engine"
                  : "Manage the unified FastAPI + Vite LAN server and background job engine"}
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={loading || inTransition}
            onClick={() => void refresh()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-300 hover:text-white hover:border-slate-600 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>

        {status && (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Status</div>
              <div className="mt-0.5 font-bold text-emerald-300 flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                Online
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Process PID</div>
              <div className="mt-0.5 font-mono font-bold text-slate-100">{status.pid}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Uptime</div>
              <div className="mt-0.5 font-bold text-slate-100 tabular-nums">
                {formatUptime(status.uptime_sec)}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Boot ID</div>
              <div className="mt-0.5 font-mono text-cyan-300">{status.boot_id}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">Background Engine</div>
              <div
                className={`mt-0.5 font-bold ${
                  status.scheduler_running ? "text-emerald-300" : "text-amber-300"
                }`}
              >
                {status.scheduler_running ? "Running" : "Paused"}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-500">LAN Address</div>
              <div className="mt-0.5 font-mono text-slate-200 truncate" title={status.lan_url}>
                {status.lan_url.replace(/^http:\/\//, "")}
              </div>
            </div>
          </div>
        )}

        {status && status.active_jobs.length > 0 && (
          <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-[11px] text-cyan-100 flex items-center gap-2">
            <Activity className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
            <span>Active job(s): {status.active_jobs.join(", ")}</span>
          </div>
        )}

        {/* Control Buttons */}
        <div className="pt-2 border-t border-slate-800/80 space-y-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={inTransition || !status?.supports_restart}
              onClick={() => void handleServerAction("restart")}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50 transition"
            >
              <RotateCw className="w-4 h-4" />
              Restart Server
            </button>

            <button
              type="button"
              disabled={inTransition || !status?.supports_restart}
              onClick={() => void handleServerAction("rebuild")}
              title="Runs npm run build in frontend/ and restarts the Python backend"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 font-semibold disabled:opacity-50 transition"
            >
              <Hammer className="w-4 h-4 text-amber-400" />
              Rebuild UI &amp; Restart
            </button>

            <button
              type="button"
              disabled={busyScheduler || inTransition}
              onClick={() => void handleToggleScheduler()}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border font-semibold disabled:opacity-50 transition ${
                status?.scheduler_running
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-200 hover:bg-amber-500/25"
                  : "bg-emerald-500/15 border-emerald-500/40 text-emerald-200 hover:bg-emerald-500/25"
              }`}
            >
              {status?.scheduler_running ? (
                <>
                  <PauseCircle className="w-4 h-4" /> Stop Background Engine
                </>
              ) : (
                <>
                  <PlayCircle className="w-4 h-4" /> Start Background Engine
                </>
              )}
            </button>

            {!confirmStop ? (
              <button
                type="button"
                disabled={inTransition || !status?.supports_restart}
                onClick={() => setConfirmStop(true)}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 font-semibold disabled:opacity-50 ml-auto transition"
              >
                <Power className="w-4 h-4" />
                Stop Server
              </button>
            ) : (
              <div className="flex items-center gap-1.5 ml-auto">
                <button
                  type="button"
                  onClick={() => void handleServerAction("stop")}
                  className="px-3.5 py-2 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-bold"
                >
                  Confirm Shut Down
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmStop(false)}
                  className="px-2.5 py-2 rounded-lg bg-slate-800 text-slate-300"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>

          <label className="inline-flex items-center gap-2 text-[11px] text-slate-400 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={forceKill}
              onChange={(e) => setForceKill(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 accent-cyan-400"
            />
            Force immediate restart/stop (skip 8s background job drain wait)
          </label>
        </div>
      </div>

      {/* Server Logs Tail */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Terminal className="w-4 h-4 text-slate-400" />
            <h3 className="text-sm font-semibold text-slate-100">Server Logs</h3>
          </div>

          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setLogTab("stderr")}
              className={`px-2.5 py-1 rounded-md font-medium ${
                logTab === "stderr" ? "bg-slate-800 text-slate-100" : "text-slate-400"
              }`}
            >
              uvicorn / stderr ({logs?.stderr.length ?? 0})
            </button>
            <button
              type="button"
              onClick={() => setLogTab("stdout")}
              className={`px-2.5 py-1 rounded-md font-medium ${
                logTab === "stdout" ? "bg-slate-800 text-slate-100" : "text-slate-400"
              }`}
            >
              stdout ({logs?.stdout.length ?? 0})
            </button>
            <button
              type="button"
              onClick={() => setLogTab("control")}
              className={`px-2.5 py-1 rounded-md font-medium ${
                logTab === "control" ? "bg-slate-800 text-cyan-200" : "text-slate-400"
              }`}
            >
              control ({logs?.control?.length ?? 0})
            </button>
          </div>
        </div>

        <pre className="rounded-xl border border-slate-800 bg-slate-950/90 p-3 text-[11px] font-mono text-slate-300 max-h-72 overflow-auto whitespace-pre-wrap break-all leading-relaxed">
          {activeLines.length > 0 ? activeLines.join("\n") : "No log output captured yet."}
        </pre>
      </div>

      {/* SQLite Backup Vault & Local MCP Server */}
      {!isAlphaOnly && <BackupVaultCard />}
      {!isAlphaOnly && !isBriefcaseOnly && <McpConfigCard />}
    </div>
  );
};
