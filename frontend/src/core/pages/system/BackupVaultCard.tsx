import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  CheckCircle2,
  Copy,
  DatabaseBackup,
  Loader2,
  Plug,
  RefreshCw,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import { coreApi } from "../../api";
import type {
  BackupSnapshotSummary,
  BackupVaultStatusResponse,
  McpConfigResponse,
} from "../../types";

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export const BackupVaultCard: React.FC = () => {
  const [status, setStatus] = useState<BackupVaultStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyRun, setBusyRun] = useState(false);
  const [includeCatalogs, setIncludeCatalogs] = useState(false);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [verifyMsgs, setVerifyMsgs] = useState<Record<string, { ok: boolean; text: string }>>({});
  const [showConfig, setShowConfig] = useState(false);
  const [rsyncTarget, setRsyncTarget] = useState("");
  const [dailyKeep, setDailyKeep] = useState(7);
  const [weeklyKeep, setWeeklyKeep] = useState(4);
  const [intervalHours, setIntervalHours] = useState(24);
  const [autoEnabled, setAutoEnabled] = useState(true);
  const [savingCfg, setSavingCfg] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await coreApi.getBackupStatus();
      setStatus(res);
      setIncludeCatalogs(Boolean(res.config.include_catalogs));
      setRsyncTarget(res.config.rsync_target || "");
      setDailyKeep(res.config.daily_keep || 7);
      setWeeklyKeep(res.config.weekly_keep ?? 4);
      setIntervalHours(res.config.interval_hours || 24);
      setAutoEnabled(Boolean(res.config.enabled));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Backup Vault status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRunBackup = async () => {
    setBusyRun(true);
    setError(null);
    setNotice(null);
    try {
      const snap = await coreApi.runBackup({ include_catalogs: includeCatalogs, run_rsync: true });
      setNotice(
        `Snapshot ${snap.snapshot_id} complete (${snap.files.length} DBs, ${formatBytes(snap.total_gz_bytes)} compressed${snap.rsync_status ? `, rsync: ${snap.rsync_status}` : ""}).`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backup failed.");
    } finally {
      setBusyRun(false);
    }
  };

  const handleVerify = async (snap: BackupSnapshotSummary) => {
    setVerifyingId(snap.snapshot_id);
    try {
      const res = await coreApi.verifyBackup(snap.snapshot_id);
      setVerifyMsgs((prev) => ({
        ...prev,
        [snap.snapshot_id]: {
          ok: res.ok,
          text: res.ok ? "SHA-256 & integrity OK" : "Verification failed",
        },
      }));
    } catch (err) {
      setVerifyMsgs((prev) => ({
        ...prev,
        [snap.snapshot_id]: {
          ok: false,
          text: err instanceof Error ? err.message : "Verify error",
        },
      }));
    } finally {
      setVerifyingId(null);
    }
  };

  const handleDelete = async (snapshotId: string) => {
    setError(null);
    try {
      await coreApi.deleteBackup(snapshotId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete snapshot.");
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingCfg(true);
    setError(null);
    setNotice(null);
    try {
      await coreApi.updateBackupConfig({
        enabled: autoEnabled,
        daily_keep: dailyKeep,
        weekly_keep: weeklyKeep,
        interval_hours: intervalHours,
        include_catalogs: includeCatalogs,
        rsync_target: rsyncTarget.trim(),
      });
      setNotice("Backup schedule settings saved.");
      setShowConfig(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save backup config.");
    } finally {
      setSavingCfg(false);
    }
  };

  const activeCount = status?.databases.filter((d) => d.tier === "active").length ?? 0;
  const catalogCount = status?.databases.filter((d) => d.tier === "catalog").length ?? 0;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <DatabaseBackup className="w-4 h-4 text-sky-400" />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-100">SQLite Backup Vault</h3>
              {status?.external_atlas_timer_active && (
                <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-semibold text-emerald-300">
                  Atlas nightly backup timer active — auto-schedule delegated
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-400">
              Online WAL-safe snapshots with gzip compression, SHA-256 &amp; integrity verification
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={includeCatalogs}
              onChange={(e) => setIncludeCatalogs(e.target.checked)}
              className="rounded border-slate-600 bg-slate-950 text-sky-500"
            />
            Include Catalogs ({catalogCount})
          </label>
          <button
            type="button"
            onClick={() => setShowConfig((v) => !v)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 text-[11px] font-medium text-slate-300 transition"
          >
            {showConfig ? "Hide Schedule" : "Schedule & Rsync"}
          </button>
          <button
            type="button"
            onClick={() => void handleRunBackup()}
            disabled={busyRun}
            className="px-3 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 text-xs font-bold flex items-center gap-1.5 transition"
          >
            {busyRun ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            Backup Now
          </button>
        </div>
      </div>

      {notice && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200">
          {notice}
        </div>
      )}
      {error && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">
          {error}
        </div>
      )}

      {loading ? (
        <div className="text-xs text-slate-500 py-4">Loading backup inventory…</div>
      ) : status ? (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-[11px]">
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="text-slate-500 uppercase text-[9.5px] font-semibold">Active DBs</div>
              <div className="text-slate-100 font-semibold mt-0.5">
                {activeCount} · {formatBytes(status.active_db_bytes)}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="text-slate-500 uppercase text-[9.5px] font-semibold">Catalog DBs</div>
              <div className="text-slate-100 font-semibold mt-0.5">
                {catalogCount} · {formatBytes(status.catalog_db_bytes)}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="text-slate-500 uppercase text-[9.5px] font-semibold">Snapshots</div>
              <div className="text-slate-100 font-semibold mt-0.5">
                {status.snapshots.length} stored
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="text-slate-500 uppercase text-[9.5px] font-semibold">Last Status</div>
              <div className="text-slate-100 font-semibold mt-0.5 flex items-center gap-1">
                {status.config.last_status === "ok" ? (
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                ) : status.config.last_status === "error" ? (
                  <XCircle className="w-3 h-3 text-rose-400" />
                ) : null}
                <span>{status.config.last_status || "idle"}</span>
              </div>
            </div>
          </div>

          {showConfig && (
            <form
              onSubmit={handleSaveConfig}
              className="rounded-lg border border-slate-800 bg-slate-950/70 p-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-[11px]"
            >
              <label className="flex items-center gap-2 text-slate-200 sm:col-span-2 lg:col-span-4">
                <input
                  type="checkbox"
                  checked={autoEnabled}
                  onChange={(e) => setAutoEnabled(e.target.checked)}
                />
                Enable automatic scheduled snapshots
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Interval (hours)</span>
                <input
                  type="number"
                  min={1}
                  max={168}
                  value={intervalHours}
                  onChange={(e) => setIntervalHours(Number(e.target.value) || 24)}
                  className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Daily Keep</span>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={dailyKeep}
                  onChange={(e) => setDailyKeep(Number(e.target.value) || 7)}
                  className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Weekly Keep</span>
                <input
                  type="number"
                  min={0}
                  max={16}
                  value={weeklyKeep}
                  onChange={(e) => setWeeklyKeep(Number(e.target.value) || 0)}
                  className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Optional Rsync Target</span>
                <input
                  type="text"
                  value={rsyncTarget}
                  onChange={(e) => setRsyncTarget(e.target.value)}
                  placeholder="/mnt/nas/credenza-backups/"
                  className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              </label>
              <div className="sm:col-span-2 lg:col-span-4 flex items-center justify-between gap-2 pt-1">
                <span className="text-[10.5px] text-slate-500 font-mono truncate">
                  Vault dir: {status.config.backup_dir}
                </span>
                <button
                  type="submit"
                  disabled={savingCfg}
                  className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-bold text-xs"
                >
                  {savingCfg ? "Saving…" : "Save Schedule"}
                </button>
              </div>
            </form>
          )}

          {status.snapshots.length === 0 ? (
            <div className="text-xs text-slate-500 py-2">
              No snapshots created yet. Click <span className="text-slate-300 font-semibold">Backup Now</span> to take your first verified snapshot.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] text-left">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-800">
                    <th className="py-1.5 pr-3 font-semibold">Snapshot</th>
                    <th className="py-1.5 pr-3 font-semibold">DBs</th>
                    <th className="py-1.5 pr-3 font-semibold">Size</th>
                    <th className="py-1.5 pr-3 font-semibold">Status</th>
                    <th className="py-1.5 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {status.snapshots.slice(0, 12).map((snap) => {
                    const vMsg = verifyMsgs[snap.snapshot_id];
                    return (
                      <tr key={snap.snapshot_id}>
                        <td className="py-2 pr-3 font-mono text-slate-200 whitespace-nowrap">
                          {snap.snapshot_id}
                        </td>
                        <td className="py-2 pr-3 text-slate-400">
                          {snap.files.length}
                          {snap.include_catalogs ? " (full)" : ""}
                        </td>
                        <td className="py-2 pr-3 text-slate-300 whitespace-nowrap">
                          {formatBytes(snap.total_gz_bytes)}
                        </td>
                        <td className="py-2 pr-3 whitespace-nowrap">
                          {vMsg ? (
                            <span className={vMsg.ok ? "text-emerald-300" : "text-rose-300"}>
                              {vMsg.text}
                            </span>
                          ) : snap.integrity_ok ? (
                            <span className="text-emerald-400">integrity ok</span>
                          ) : (
                            <span className="text-rose-400">failed</span>
                          )}
                        </td>
                        <td className="py-2 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => void handleVerify(snap)}
                              disabled={verifyingId === snap.snapshot_id}
                              className="px-2 py-1 rounded border border-slate-700 bg-slate-950 hover:bg-slate-800 text-slate-200 inline-flex items-center gap-1"
                            >
                              {verifyingId === snap.snapshot_id ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <ShieldCheck className="w-3 h-3 text-emerald-400" />
                              )}
                              Verify
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleDelete(snap.snapshot_id)}
                              title="Delete snapshot"
                              className="p-1 rounded text-slate-400 hover:text-rose-300 hover:bg-slate-800"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
};

export const McpConfigCard: React.FC = () => {
  const [cfg, setCfg] = useState<McpConfigResponse | null>(null);
  const [scraperHealth, setScraperHealth] = useState<import("../../types").AtlasScraperHealthResponse | null>(null);
  const [allowWrites, setAllowWrites] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    coreApi
      .getMcpConfig()
      .then(setCfg)
      .catch(() => setCfg(null));
    coreApi
      .getAtlasScraperStatus()
      .then(setScraperHealth)
      .catch(() => setScraperHealth(null));
  }, []);

  const snippet = cfg
    ? JSON.stringify(allowWrites ? cfg.read_write_config : cfg.read_only_config, null, 2)
    : "";

  const handleCopy = async () => {
    if (!snippet) return;
    try {
      await navigator.clipboard.writeText(snippet);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Plug className="w-4 h-4 text-violet-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Local MCP Server (credenza-mcp)</h3>
            <p className="text-[11px] text-slate-400">
              Zero-dependency stdio server for Antigravity, Claude Desktop, or Cursor
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={allowWrites}
              onChange={(e) => setAllowWrites(e.target.checked)}
            />
            Allow safe writes
          </label>
          <button
            type="button"
            onClick={() => void handleCopy()}
            disabled={!snippet}
            className="px-2.5 py-1.5 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 text-[11px] font-medium text-slate-200 flex items-center gap-1 transition"
          >
            {copied ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
            {copied ? "Copied" : "Copy JSON"}
          </button>
        </div>
      </div>

      {cfg && (
        <>
          <pre className="rounded-xl border border-slate-800 bg-slate-950/90 p-3 text-[11px] font-mono text-slate-300 overflow-x-auto">
            {snippet}
          </pre>
          <div className="text-[11px] text-slate-400 flex flex-wrap gap-x-4 gap-y-1">
            <span>
              <strong className="text-slate-300">{cfg.read_only_tools.length}</strong> read-only tools
            </span>
            <span>
              <strong className="text-slate-300">{cfg.write_tools.length}</strong> opt-in write tools{" "}
              <span className="text-slate-500">(--allow-writes: reminders, groceries, clips, dossier notes)</span>
            </span>
            {scraperHealth?.configured && (
              <span className={scraperHealth.reachable ? "text-emerald-300" : "text-amber-300"}>
                Atlas Scraper:{" "}
                {scraperHealth.reachable
                  ? `Connected (${[
                      scraperHealth.chrome_available ? "Chrome" : "",
                      scraperHealth.searxng_reachable ? "SearXNG" : "",
                      scraperHealth.rsshub_reachable ? "RSSHub" : "",
                    ]
                      .filter(Boolean)
                      .join(" + ") || "OK"})`
                  : "Unreachable"}
              </span>
            )}
          </div>
        </>
      )}
    </div>
  );
};
