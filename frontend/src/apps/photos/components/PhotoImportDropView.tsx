import React, { useCallback, useEffect, useState } from "react";
import { Archive, FolderOpen, HardDrive, RefreshCw, Smartphone, Upload } from "lucide-react";
import { SafeSvg } from "../../../core/components/SafeSvg";
import { photosApi } from "../api";
import type {
  ImportProgressStatus,
  PhoneDropInfoResponse,
  PhotoAlbum,
  PhotoLibraryStats,
  ScanProgressStatus,
} from "../types";

interface Props {
  stats: PhotoLibraryStats | null;
  albums: PhotoAlbum[];
  onImported: () => void;
}

interface UploadProgressState {
  active: boolean;
  total: number;
  processed: number;
  imported: number;
  duplicates: number;
  errors: number;
  currentFile: string;
  etaSec: number | null;
}

const UPLOAD_CHUNK_SIZE = 10;

export const PhotoImportDropView: React.FC<Props> = ({ stats, albums, onImported }) => {
  const [rootInput, setRootInput] = useState(stats?.configured_root || "");
  const [savingRoot, setSavingRoot] = useState(false);
  const [scanningVault, setScanningVault] = useState(false);
  const [scanProgress, setScanProgress] = useState<ScanProgressStatus | null>(null);
  const [targetAlbumId, setTargetAlbumId] = useState<string>("");
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<UploadProgressState | null>(null);
  const [takeoutDir, setTakeoutDir] = useState("");
  const [importingTakeout, setImportingTakeout] = useState(false);
  const [importProgress, setImportProgress] = useState<ImportProgressStatus | null>(null);
  const [dropInfo, setDropInfo] = useState<PhoneDropInfoResponse | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  useEffect(() => {
    if (stats?.configured_root) setRootInput(stats.configured_root);
  }, [stats?.configured_root]);

  useEffect(() => {
    const activePort =
      typeof window !== "undefined" && window.location.port
        ? Number(window.location.port)
        : 8000;
    photosApi.getPhoneDropInfo(activePort).then(setDropInfo).catch(() => {});
  }, []);

  const finishScan = useCallback(
    (res: ScanProgressStatus) => {
      setScanningVault(false);
      setScanProgress(null);
      if (res.last_error) {
        setErrMsg(`Vault update failed: ${res.last_error}`);
      } else {
        setStatusMsg(
          `Update Vault complete: +${res.added} added, ${res.moved} moved, ${res.removed} missing removed, ${res.total.toLocaleString()} active.`
        );
        onImported();
      }
    },
    [onImported]
  );

  const finishTakeout = useCallback(
    (res: ImportProgressStatus) => {
      setImportingTakeout(false);
      setImportProgress(null);
      if (res.last_error) {
        setErrMsg(`Import failed: ${res.last_error}`);
      } else {
        setStatusMsg(
          `Takeout import complete: ${res.imported.toLocaleString()} imported, ${res.duplicates.toLocaleString()} duplicates skipped, ${res.skipped.toLocaleString()} unsupported.`
        );
        onImported();
      }
    },
    [onImported]
  );

  // Resume active background status if already running when switching tabs
  useEffect(() => {
    photosApi
      .getImportStatus()
      .then((st) => {
        if (st.running) {
          setImportingTakeout(true);
          setImportProgress(st);
        }
      })
      .catch(() => {});
    photosApi
      .getScanStatus()
      .then((st) => {
        if (st.running) {
          setScanningVault(true);
          setScanProgress(st);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!importingTakeout) return;
    let active = true;
    const id = window.setInterval(() => {
      photosApi
        .getImportStatus()
        .then((st) => {
          if (!active) return;
          setImportProgress(st);
          if (!st.running) {
            window.clearInterval(id);
            finishTakeout(st);
          }
        })
        .catch(() => {});
    }, 600);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [importingTakeout, finishTakeout]);

  useEffect(() => {
    if (!scanningVault) return;
    let active = true;
    const id = window.setInterval(() => {
      photosApi
        .getScanStatus()
        .then((st) => {
          if (!active) return;
          setScanProgress(st);
          if (!st.running) {
            window.clearInterval(id);
            finishScan(st);
          }
        })
        .catch(() => {});
    }, 600);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [scanningVault, finishScan]);

  const handleSaveRoot = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingRoot(true);
    setErrMsg(null);
    try {
      const updated = await photosApi.updateRootSetting(rootInput.trim());
      setStatusMsg(`Vault active at ${updated.active_root} (${updated.total_items} indexed items).`);
      onImported();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to update vault path");
    } finally {
      setSavingRoot(false);
    }
  };

  const handleBackgroundScan = async () => {
    setScanningVault(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const res = await photosApi.scanLibrary(false, true);
      setScanProgress(res);
      if (!res.running) finishScan(res);
    } catch (err) {
      setScanningVault(false);
      setScanProgress(null);
      setErrMsg(err instanceof Error ? err.message : "Failed to start vault update");
    }
  };

  const uploadFileList = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (!arr.length) return;
    setUploading(true);
    setErrMsg(null);
    setStatusMsg(null);
    const albId = targetAlbumId ? Number(targetAlbumId) : null;
    const t0 = performance.now();
    let processed = 0;
    let imported = 0;
    let duplicates = 0;
    let errors = 0;

    setUploadProgress({
      active: true,
      total: arr.length,
      processed: 0,
      imported: 0,
      duplicates: 0,
      errors: 0,
      currentFile: arr[0]?.name || "",
      etaSec: null,
    });

    try {
      for (let i = 0; i < arr.length; i += UPLOAD_CHUNK_SIZE) {
        const chunk = arr.slice(i, i + UPLOAD_CHUNK_SIZE);
        setUploadProgress((prev) =>
          prev ? { ...prev, currentFile: chunk[0]?.name || "" } : null
        );
        try {
          const res = await photosApi.uploadFiles(chunk, albId);
          imported += res.imported_count;
          duplicates += res.duplicate_count;
          errors += res.errors?.length ?? 0;
        } catch {
          errors += chunk.length;
        }
        processed += chunk.length;
        const elapsedSec = Math.max(0.1, (performance.now() - t0) / 1000);
        const rate = processed / elapsedSec;
        const eta =
          rate > 0 && processed < arr.length
            ? Math.round((arr.length - processed) / rate)
            : 0;
        setUploadProgress({
          active: true,
          total: arr.length,
          processed,
          imported,
          duplicates,
          errors,
          currentFile: chunk[chunk.length - 1]?.name || "",
          etaSec: eta,
        });
      }
      setStatusMsg(
        `Upload complete: ${imported.toLocaleString()} new item(s) saved to YYYY/YYYY-MM (${duplicates.toLocaleString()} duplicate(s) skipped${
          errors > 0 ? `, ${errors} error(s)` : ""
        }).`
      );
      onImported();
    } finally {
      setUploading(false);
      setUploadProgress(null);
    }
  };

  const handleTakeoutZip = async (file: File | undefined) => {
    if (!file) return;
    setImportingTakeout(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const res = await photosApi.importTakeoutZip(file, true);
      setImportProgress(res);
      if (!res.running) finishTakeout(res);
    } catch (err) {
      setImportingTakeout(false);
      setImportProgress(null);
      setErrMsg(err instanceof Error ? err.message : "Takeout ZIP import failed");
    }
  };

  const handleTakeoutDir = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!takeoutDir.trim()) return;
    setImportingTakeout(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const res = await photosApi.importTakeoutDir(takeoutDir.trim(), true);
      setImportProgress(res);
      if (!res.running) finishTakeout(res);
    } catch (err) {
      setImportingTakeout(false);
      setImportProgress(null);
      setErrMsg(err instanceof Error ? err.message : "Takeout folder import failed");
    }
  };

  const importPct =
    importProgress && importProgress.total_files > 0
      ? Math.min(100, Math.round((importProgress.processed / importProgress.total_files) * 100))
      : 0;
  const uploadPct =
    uploadProgress && uploadProgress.total > 0
      ? Math.min(100, Math.round((uploadProgress.processed / uploadProgress.total) * 100))
      : 0;
  const scanPct =
    scanProgress && scanProgress.total_candidates > 0
      ? Math.min(100, Math.round((scanProgress.processed / scanProgress.total_candidates) * 100))
      : 0;

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 text-xs">
      {/* Live Takeout Import Progress Card */}
      {importingTakeout && importProgress && (
        <div className="rounded-xl border border-emerald-500/45 bg-emerald-500/10 p-3.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-emerald-200">
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-ping" />
              <span>
                {importProgress.phase === "scanning"
                  ? `Scanning ${importProgress.source_label || "Takeout source"} for media & JSON sidecars...`
                  : `Importing: ${importProgress.processed.toLocaleString()} / ${importProgress.total_files.toLocaleString()} (${importPct}%)`}
              </span>
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px] text-emerald-300">
              <span>+{importProgress.imported.toLocaleString()} new</span>
              <span>{importProgress.duplicates.toLocaleString()} dup</span>
              {importProgress.skipped > 0 && <span>{importProgress.skipped} skipped</span>}
              {importProgress.eta_sec != null && importProgress.eta_sec > 0 && (
                <span>ETA ~{Math.ceil(importProgress.eta_sec)}s</span>
              )}
            </div>
          </div>
          <div className="h-2 w-full rounded-full bg-slate-900 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-emerald-400 to-cyan-400 transition-all duration-300"
              style={{
                width:
                  importProgress.phase === "scanning"
                    ? "15%"
                    : `${Math.max(5, importPct)}%`,
              }}
            />
          </div>
          {importProgress.current_file && (
            <div className="text-[11px] text-slate-300 font-mono truncate">
              Processing: {importProgress.current_file}
            </div>
          )}
        </div>
      )}

      {/* Live Chunked File Upload Progress Card */}
      {uploadProgress && (
        <div className="rounded-xl border border-rose-500/45 bg-rose-500/10 p-3.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-rose-200">
              <span className="w-2.5 h-2.5 rounded-full bg-rose-400 animate-ping" />
              <span>
                Uploading &amp; Indexing: {uploadProgress.processed.toLocaleString()} /{" "}
                {uploadProgress.total.toLocaleString()} ({uploadPct}%)
              </span>
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px] text-rose-200">
              <span>+{uploadProgress.imported.toLocaleString()} new</span>
              <span>{uploadProgress.duplicates.toLocaleString()} dup</span>
              {uploadProgress.etaSec != null && uploadProgress.etaSec > 0 && (
                <span>ETA ~{uploadProgress.etaSec}s</span>
              )}
            </div>
          </div>
          <div className="h-2 w-full rounded-full bg-slate-900 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-rose-400 to-amber-400 transition-all duration-300"
              style={{ width: `${Math.max(5, uploadPct)}%` }}
            />
          </div>
          {uploadProgress.currentFile && (
            <div className="text-[11px] text-slate-300 font-mono truncate">
              Current batch file: {uploadProgress.currentFile}
            </div>
          )}
        </div>
      )}

      {/* Live Background Scan Progress inside Import Tab */}
      {scanningVault && scanProgress && (
        <div className="rounded-xl border border-amber-500/45 bg-amber-500/10 p-3.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-amber-200">
              <span className="w-2.5 h-2.5 rounded-full bg-amber-400 animate-ping" />
              <span>
                {scanProgress.phase === "walking"
                  ? `Scanning ${stats?.active_root || "Darkroom vault"} (${scanProgress.scanned.toLocaleString()} found)...`
                  : scanProgress.phase === "indexing"
                  ? `Indexing multi-core: ${scanProgress.processed.toLocaleString()} / ${scanProgress.total_candidates.toLocaleString()} (${scanPct}%)`
                  : "Pruning deleted records & orphan thumbnails..."}
              </span>
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px] text-amber-300">
              <span>+{scanProgress.added} new</span>
              <span>{scanProgress.moved} moved</span>
              {scanProgress.eta_sec != null && scanProgress.eta_sec > 0 && (
                <span>ETA ~{Math.ceil(scanProgress.eta_sec)}s</span>
              )}
            </div>
          </div>
          <div className="h-2 w-full rounded-full bg-slate-900 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-amber-400 to-rose-400 transition-all duration-300"
              style={{
                width:
                  scanProgress.phase === "walking"
                    ? "15%"
                    : scanProgress.phase === "pruning"
                    ? "95%"
                    : `${Math.max(8, scanPct)}%`,
              }}
            />
          </div>
        </div>
      )}

      {statusMsg && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200">
          {statusMsg}
        </div>
      )}
      {errMsg && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200">
          {errMsg}
        </div>
      )}

      {/* Vault Storage Location */}
      <form
        onSubmit={handleSaveRoot}
        className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
            <HardDrive className="w-4 h-4" />
            Self-Contained Vault Location
          </div>
          {stats?.using_fallback_root && (
            <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-amber-200 text-[10.5px]">
              Using Fallback ({stats.active_root})
            </span>
          )}
        </div>
        <p className="text-slate-400">
          Keeps existing folders intact in-place, indexes metadata &amp; WebP thumbnails inside{" "}
          <code className="text-slate-200">.credenza\</code>, and files browser/phone uploads into{" "}
          <code className="text-slate-200">YYYY\YYYY-MM\</code>.
        </p>
        <div className="flex flex-wrap gap-2">
          <input
            type="text"
            value={rootInput}
            onChange={(e) => setRootInput(e.target.value)}
            className="flex-1 min-w-[260px] px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 font-mono text-slate-100"
          />
          <button
            type="submit"
            disabled={savingRoot}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold"
          >
            <FolderOpen className="w-3.5 h-3.5" />
            {savingRoot ? "Applying..." : "Save & Scan Vault"}
          </button>
          <button
            type="button"
            disabled={scanningVault}
            onClick={() => void handleBackgroundScan()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:border-amber-500/45 text-slate-200 font-semibold disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${scanningVault ? "animate-spin" : ""}`} />
            {scanningVault ? "Updating Vault..." : "Update Vault & Prune Missing"}
          </button>
        </div>
      </form>

      {/* Drag & Drop + Phone Wi-Fi QR Drop */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            void uploadFileList(e.dataTransfer.files);
          }}
          className={`lg:col-span-7 rounded-xl border-2 border-dashed p-6 flex flex-col items-center justify-center text-center space-y-3 transition ${
            dragActive ? "border-rose-400 bg-rose-500/10" : "border-slate-700 bg-[#0d1424]"
          }`}
        >
          <Upload className={`w-8 h-8 text-rose-400 ${uploading ? "animate-bounce" : ""}`} />
          <div className="text-sm font-bold text-slate-100">
            Drag &amp; Drop Photos, RAWs, HEICs or Videos
          </div>
          <p className="text-slate-400 max-w-md">
            Exact SHA-256 duplicates are skipped automatically. Large drops upload in live-tracked chunks into{" "}
            <code className="text-slate-200">&lt;vault&gt;/YYYY/YYYY-MM/</code>.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            <select
              value={targetAlbumId}
              onChange={(e) => setTargetAlbumId(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            >
              <option value="">No specific album</option>
              {albums.map((a) => (
                <option key={a.id} value={String(a.id)}>
                  Also add to: {a.name}
                </option>
              ))}
            </select>
            <label
              className={`px-4 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold cursor-pointer inline-flex items-center gap-1.5 ${
                uploading ? "opacity-75 pointer-events-none" : ""
              }`}
            >
              {uploading && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
              {uploading && uploadProgress
                ? `Uploading ${uploadProgress.processed}/${uploadProgress.total}...`
                : "Choose Files"}
              <input
                type="file"
                multiple
                disabled={uploading}
                accept="image/*,video/*,.heic,.heif,.dng,.cr2,.cr3,.nef,.arw"
                onChange={(e) => e.target.files && void uploadFileList(e.target.files)}
                className="hidden"
              />
            </label>
          </div>
        </div>

        {/* Phone Wi-Fi QR Drop */}
        <div className="lg:col-span-5 rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex items-center gap-4">
          {dropInfo?.upload_qr_svg ? (
            <SafeSvg
              svg={dropInfo.upload_qr_svg}
              className="w-32 h-32 shrink-0 rounded-lg overflow-hidden border border-slate-700 bg-slate-900 p-1"
            />
          ) : (
            <div className="w-32 h-32 shrink-0 rounded-lg bg-slate-900 border border-slate-800" />
          )}
          <div className="space-y-1.5 min-w-0">
            <div className="font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
              <Smartphone className="w-4 h-4" />
              Phone Wi-Fi QR Drop
            </div>
            <p className="text-slate-400 text-[11px]">
              Scan with iPhone or Android on home Wi-Fi to beam your camera roll straight to your Darkroom vault with zero cloud upload.
            </p>
            {dropInfo && (
              <a
                href={dropInfo.upload_url}
                target="_blank"
                rel="noreferrer"
                className="block font-mono text-[10.5px] text-amber-300 underline break-all"
              >
                {dropInfo.upload_url}
              </a>
            )}
          </div>
        </div>
      </div>

      {/* Google Photos Takeout / Apple Export Importer */}
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5">
        <div className="font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
          <Archive className="w-4 h-4 text-emerald-400" />
          Google Photos Takeout &amp; Sidecar JSON Importer
        </div>
        <p className="text-slate-400">
          Restores stripped capture timestamps, GPS coordinates, captions, and favorites from Takeout{" "}
          <code className="text-slate-200">.json</code> /{" "}
          <code className="text-slate-200">.supplemental-metadata.json</code> sidecars. Runs in the background with live progress above.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <label
            className={`px-3.5 py-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 font-bold cursor-pointer hover:bg-emerald-500/25 inline-flex items-center gap-1.5 ${
              importingTakeout ? "opacity-75 pointer-events-none" : ""
            }`}
          >
            {importingTakeout && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
            {importingTakeout ? "Importing..." : "Upload Takeout .ZIP"}
            <input
              type="file"
              accept=".zip"
              disabled={importingTakeout}
              onChange={(e) => void handleTakeoutZip(e.target.files?.[0])}
              className="hidden"
            />
          </label>

          <form onSubmit={handleTakeoutDir} className="flex flex-1 min-w-[260px] gap-2">
            <input
              type="text"
              value={takeoutDir}
              onChange={(e) => setTakeoutDir(e.target.value)}
              disabled={importingTakeout}
              placeholder="Or local unzipped Takeout folder path e.g. /home/user/Downloads/Takeout"
              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              disabled={importingTakeout}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 font-semibold disabled:opacity-60"
            >
              {importingTakeout && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
              {importingTakeout ? "Importing..." : "Import Folder"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
