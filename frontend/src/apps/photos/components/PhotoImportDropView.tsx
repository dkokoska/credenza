import React, { useEffect, useState } from "react";
import { Archive, FolderOpen, HardDrive, RefreshCw, Smartphone, Upload } from "lucide-react";
import { photosApi } from "../api";
import type { PhoneDropInfoResponse, PhotoAlbum, PhotoLibraryStats } from "../types";

interface Props {
  stats: PhotoLibraryStats | null;
  albums: PhotoAlbum[];
  onImported: () => void;
}

export const PhotoImportDropView: React.FC<Props> = ({ stats, albums, onImported }) => {
  const [rootInput, setRootInput] = useState(stats?.configured_root || "D:\\credpic");
  const [savingRoot, setSavingRoot] = useState(false);
  const [scanningVault, setScanningVault] = useState(false);
  const [targetAlbumId, setTargetAlbumId] = useState<string>("");
  const [uploading, setUploading] = useState(false);
  const [takeoutDir, setTakeoutDir] = useState("");
  const [importingTakeout, setImportingTakeout] = useState(false);
  const [dropInfo, setDropInfo] = useState<PhoneDropInfoResponse | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  useEffect(() => {
    if (stats?.configured_root) setRootInput(stats.configured_root);
  }, [stats?.configured_root]);

  useEffect(() => {
    photosApi.getPhoneDropInfo(8080).then(setDropInfo).catch(() => {});
  }, []);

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

  const uploadFileList = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (!arr.length) return;
    setUploading(true);
    setErrMsg(null);
    try {
      const res = await photosApi.uploadFiles(arr, targetAlbumId ? Number(targetAlbumId) : null);
      setStatusMsg(
        `Uploaded ${res.imported_count} new item(s) to YYYY/YYYY-MM (${res.duplicate_count} exact SHA-256 duplicate(s) skipped).`
      );
      onImported();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleTakeoutZip = async (file: File | undefined) => {
    if (!file) return;
    setImportingTakeout(true);
    setErrMsg(null);
    try {
      const res = await photosApi.importTakeoutZip(file);
      setStatusMsg(
        `Google Takeout ZIP complete: ${res.imported} imported, ${res.duplicates} duplicates skipped, ${res.skipped} unsupported.`
      );
      onImported();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Takeout ZIP import failed");
    } finally {
      setImportingTakeout(false);
    }
  };

  const handleTakeoutDir = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!takeoutDir.trim()) return;
    setImportingTakeout(true);
    setErrMsg(null);
    try {
      const res = await photosApi.importTakeoutDir(takeoutDir.trim());
      setStatusMsg(
        `Takeout folder import complete: ${res.imported} imported, ${res.duplicates} duplicates skipped.`
      );
      onImported();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Takeout folder import failed");
    } finally {
      setImportingTakeout(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 text-xs">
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
          Keeps existing folders intact in-place, indexes metadata &amp; WebP thumbnails inside <code className="text-slate-200">.credenza\</code>, and files browser/phone uploads into <code className="text-slate-200">YYYY\YYYY-MM\</code>.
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
            onClick={() => {
              setScanningVault(true);
              setErrMsg(null);
              void photosApi
                .scanLibrary(false)
                .then((res) => {
                  setStatusMsg(
                    `Update Vault complete: +${res.added} added, ${res.removed} missing removed, ${res.total.toLocaleString()} active.`
                  );
                  onImported();
                })
                .catch((err) => {
                  setErrMsg(err instanceof Error ? err.message : "Failed to update vault");
                })
                .finally(() => setScanningVault(false));
            }}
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
            dragActive
              ? "border-rose-400 bg-rose-500/10"
              : "border-slate-700 bg-[#0d1424]"
          }`}
        >
          <Upload className="w-8 h-8 text-rose-400" />
          <div className="text-sm font-bold text-slate-100">
            Drag &amp; Drop Photos, RAWs, HEICs or Videos
          </div>
          <p className="text-slate-400 max-w-md">
            Exact SHA-256 duplicates are skipped automatically. Files land in <code className="text-slate-200">D:\credpic\YYYY\YYYY-MM\</code>.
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
            <label className="px-4 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold cursor-pointer">
              {uploading ? "Uploading..." : "Choose Files"}
              <input
                type="file"
                multiple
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
            <div
              className="w-32 h-32 shrink-0 rounded-lg overflow-hidden border border-slate-700 bg-slate-900 p-1"
              dangerouslySetInnerHTML={{ __html: dropInfo.upload_qr_svg }}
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
              Scan with iPhone or Android on home Wi-Fi to beam your camera roll straight to D:\credpic with zero cloud upload.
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
          Restores stripped capture timestamps, GPS coordinates, captions, and favorites from Takeout <code className="text-slate-200">.json</code> / <code className="text-slate-200">.supplemental-metadata.json</code> sidecars.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <label className="px-3.5 py-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 font-bold cursor-pointer hover:bg-emerald-500/25">
            {importingTakeout ? "Importing..." : "Upload Takeout .ZIP"}
            <input
              type="file"
              accept=".zip"
              onChange={(e) => void handleTakeoutZip(e.target.files?.[0])}
              className="hidden"
            />
          </label>

          <form onSubmit={handleTakeoutDir} className="flex flex-1 min-w-[260px] gap-2">
            <input
              type="text"
              value={takeoutDir}
              onChange={(e) => setTakeoutDir(e.target.value)}
              placeholder="Or local unzipped Takeout folder path e.g. D:\Downloads\Takeout"
              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              disabled={importingTakeout}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 font-semibold"
            >
              Import Folder
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
