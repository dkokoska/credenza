import React, { useEffect, useRef, useState } from "react";
import { Check, Database, Loader2, RefreshCw, Upload, X } from "lucide-react";
import { formatRelativeTime, sitroomApi } from "../api";
import type { AcledConfigResponse } from "../types";

interface Props {
  config?: AcledConfigResponse | null;
  onConfigChange?: (cfg: AcledConfigResponse) => void;
  onUpdated?: () => void;
  onClose?: () => void;
}

const DEFAULT_REGIONS = [
  { slug: "us_canada", label: "US & Canada" },
  { slug: "middle_east", label: "Middle East" },
  { slug: "europe_central_asia", label: "Europe & Central Asia" },
  { slug: "asia_pacific", label: "Asia-Pacific" },
  { slug: "africa", label: "Africa" },
  { slug: "latin_america", label: "Latin America & Caribbean" },
];

export const AcledConfigDrawer: React.FC<Props> = ({
  config: externalCfg,
  onConfigChange,
  onUpdated,
  onClose,
}) => {
  const [cfg, setCfg] = useState<AcledConfigResponse | null>(externalCfg ?? null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (externalCfg) {
      setCfg(externalCfg);
      return;
    }
    let cancelled = false;
    void sitroomApi
      .getAcledStatus()
      .then((res) => {
        if (!cancelled) setCfg(res);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [externalCfg]);

  const applyCfg = (next: AcledConfigResponse) => {
    setCfg(next);
    onConfigChange?.(next);
  };

  const refreshStatus = async () => {
    const latest = await sitroomApi.getAcledStatus();
    applyCfg(latest);
  };

  const handleSave = async () => {
    setBusy(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const res = await sitroomApi.saveAcledConfig({
        email: email.trim(),
        password: password.trim(),
      });
      applyCfg(res);
      setEmail("");
      setPassword("");
      setStatusMsg(
        res.configured
          ? `myACLED credentials saved (${res.email_masked}). Ready to sync.`
          : "myACLED settings updated."
      );
      onUpdated?.();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to save myACLED settings");
    } finally {
      setBusy(false);
    }
  };

  const handleClear = async () => {
    setBusy(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const res = await sitroomApi.saveAcledConfig({ email: "", password: "", api_key: "" });
      applyCfg(res);
      setEmail("");
      setPassword("");
      setStatusMsg("myACLED credentials cleared (stored SQLite rows retained).");
      onUpdated?.();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to clear myACLED credentials");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleRegion = async (slug: string) => {
    const current = cfg?.regions?.length ? cfg.regions : DEFAULT_REGIONS.map((r) => r.slug);
    const exists = current.includes(slug);
    const nextRegions = exists ? current.filter((s) => s !== slug) : [...current, slug];
    if (nextRegions.length === 0) {
      setErrMsg("Keep at least one ACLED region selected.");
      return;
    }
    setBusy(true);
    setErrMsg(null);
    try {
      const res = await sitroomApi.saveAcledConfig({ regions: nextRegions });
      applyCfg(res);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to update regions");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleAutoSync = async (checked: boolean) => {
    setBusy(true);
    setErrMsg(null);
    try {
      const res = await sitroomApi.saveAcledConfig({ auto_sync_enabled: checked });
      applyCfg(res);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to update auto-sync setting");
    } finally {
      setBusy(false);
    }
  };

  const handleSyncNow = async () => {
    setSyncing(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      if (email.trim() && password.trim()) {
        const saved = await sitroomApi.saveAcledConfig({
          email: email.trim(),
          password: password.trim(),
        });
        applyCfg(saved);
        setEmail("");
        setPassword("");
      }
      const res = await sitroomApi.syncAcled(cfg?.regions);
      await refreshStatus();
      const failedRegions = (res.regions ?? []).filter((r) => r.status !== "ok");
      if (res.status === "ok") {
        setStatusMsg(res.message);
        onUpdated?.();
      } else if (res.status === "partial") {
        setStatusMsg(res.message);
        if (failedRegions.length > 0) {
          setErrMsg(
            failedRegions
              .slice(0, 2)
              .map((r) => `${r.label}: ${r.message}`)
              .join(" | ")
          );
        }
        onUpdated?.();
      } else {
        const extra =
          failedRegions.length > 0 && !res.message.includes(failedRegions[0].message)
            ? ` (${failedRegions[0].label}: ${failedRegions[0].message})`
            : "";
        setErrMsg(`${res.message}${extra}`);
      }
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "ACLED sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const res = await sitroomApi.uploadAcledFile(file, "manual_upload");
      await refreshStatus();
      setStatusMsg(
        `Imported ${res.imported_rows.toLocaleString()} rows across ${res.weeks_covered} week(s) from ${res.filename} (latest: ${res.latest_week ?? "n/a"}).`
      );
      onUpdated?.();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "CSV/XLSX import failed");
    } finally {
      setUploading(false);
    }
  };

  const regionCatalog = cfg?.available_regions?.length ? cfg.available_regions : DEFAULT_REGIONS;
  const activeRegions = cfg?.regions?.length ? cfg.regions : regionCatalog.map((r) => r.slug);
  const canSyncNow = Boolean(cfg?.has_password || (email.trim() && password.trim()));

  return (
    <div className="rounded-xl border border-slate-700 bg-slate-950/90 p-3.5 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Database className="w-4 h-4 text-violet-400 shrink-0" />
          <span className="font-semibold text-slate-100">
            myACLED Weekly Aggregated Sync &amp; CSV/XLSX Import
          </span>
          <span className="px-2 py-0.5 rounded-md bg-slate-900 border border-slate-700 text-[10.5px] text-slate-300 tabular-nums">
            {(cfg?.row_count ?? 0).toLocaleString()} rows
            {cfg?.latest_week ? ` · latest ${cfg.latest_week}` : " · empty"}
          </span>
          {cfg?.auth_mode === "myacled_web" && (
            <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 border border-emerald-500/40 text-[10.5px] text-emerald-200">
              Web Login ({cfg.email_masked})
            </span>
          )}
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-white"
            aria-label="Close ACLED drawer"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Credentials Row */}
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder={cfg?.email_masked ? `Saved: ${cfg.email_masked}` : "myACLED account email"}
          className="flex-1 min-w-[190px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder:text-slate-500"
        />
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder={cfg?.has_password ? "Saved — leave blank to keep" : "myACLED password"}
          className="flex-1 min-w-[190px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder:text-slate-500"
        />
        <button
          type="button"
          disabled={busy || syncing || (!email.trim() && !password.trim())}
          onClick={() => void handleSave()}
          className="rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400 disabled:opacity-45"
        >
          Save
        </button>
        <button
          type="button"
          disabled={busy || syncing || !canSyncNow}
          onClick={() => void handleSyncNow()}
          title="Log in via myACLED and download selected weekly aggregated CSV/XLSX datasets"
          className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500/20 border border-cyan-500/45 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-45"
        >
          {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
          <span>{syncing ? "Syncing..." : "Sync Now"}</span>
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".csv,.xlsx,.zip"
          className="hidden"
          onChange={(e) => void handleFileSelected(e)}
        />
        <button
          type="button"
          disabled={uploading || syncing}
          onClick={() => fileInputRef.current?.click()}
          title="Manual CSV, XLSX, or ZIP upload fallback (Admin-1 weekly or ACLED export)"
          className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/45 bg-violet-500/15 px-3 py-1.5 text-xs font-semibold text-violet-200 hover:bg-violet-500/25 disabled:opacity-45"
        >
          {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
          <span>{uploading ? "Importing..." : "Upload CSV / XLSX"}</span>
        </button>
        {cfg?.configured && (
          <button
            type="button"
            disabled={busy || syncing}
            onClick={() => void handleClear()}
            className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-2.5 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
          >
            Clear
          </button>
        )}
      </div>

      {/* Regional Selector Pills + Opt-in Weekly Auto-Sync */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {regionCatalog.map((reg) => {
            const selected = activeRegions.includes(reg.slug);
            const cnt = cfg?.region_counts?.[reg.slug] ?? 0;
            return (
              <button
                key={reg.slug}
                type="button"
                disabled={busy || syncing}
                onClick={() => void handleToggleRegion(reg.slug)}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border text-[11px] transition ${
                  selected
                    ? "bg-violet-500/20 border-violet-500/45 text-violet-200"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {selected && <Check className="w-3 h-3 shrink-0" />}
                <span>{reg.label}</span>
                {cnt > 0 && <span className="text-[10px] text-slate-400 tabular-nums">({cnt.toLocaleString()})</span>}
              </button>
            );
          })}
        </div>

        <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={Boolean(cfg?.auto_sync_enabled)}
            disabled={busy || syncing}
            onChange={(e) => void handleToggleAutoSync(e.target.checked)}
            className="rounded border-slate-600 bg-slate-900 text-cyan-400 focus:ring-0"
          />
          <span>Weekly Auto-Sync (opt-in)</span>
        </label>
      </div>

      {/* Status & Last Sync Diagnostics */}
      {(statusMsg || errMsg || cfg?.last_sync_message || cfg?.cooldown_until) && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] pt-0.5 border-t border-slate-800/80">
          <div className="space-y-0.5">
            {errMsg && <div className="text-rose-300">{errMsg}</div>}
            {statusMsg && <div className="text-cyan-300">{statusMsg}</div>}
            {!statusMsg && !errMsg && cfg?.last_sync_message && (
              <div className="text-slate-400">
                Last sync ({formatRelativeTime(cfg.last_sync_at)} · {cfg.last_sync_status ?? "ok"}):{" "}
                {cfg.last_sync_message}
              </div>
            )}
          </div>
          {cfg?.cooldown_until && (
            <span className="text-amber-300">Rate-limit cooldown until {formatRelativeTime(cfg.cooldown_until)}</span>
          )}
        </div>
      )}
    </div>
  );
};
