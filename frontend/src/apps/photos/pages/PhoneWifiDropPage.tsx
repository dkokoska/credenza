import React, { useEffect, useState } from "react";
import { Camera, CheckCircle2, Upload } from "lucide-react";
import { photosApi } from "../api";
import type { PhotoAlbum } from "../types";

export const PhoneWifiDropPage: React.FC<{ onNavigateHash: (hash: string) => void }> = ({
  onNavigateHash,
}) => {
  const [albums, setAlbums] = useState<PhotoAlbum[]>([]);
  const [albumId, setAlbumId] = useState<string>("");
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<{ imported: number; dupes: number } | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    photosApi.listAlbums().then(setAlbums).catch(() => {});
  }, []);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setUploading(true);
    setErr(null);
    setResult(null);
    try {
      const res = await photosApi.uploadFiles(
        Array.from(fileList),
        albumId ? Number(albumId) : null
      );
      setResult({ imported: res.imported_count, dupes: res.duplicate_count });
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#070b14] text-slate-100 flex flex-col items-center justify-center p-5">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-[#0d1424] p-6 space-y-5 shadow-2xl">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-rose-400 to-amber-400 text-slate-950 flex items-center justify-center">
              <Camera className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-black tracking-tight">Darkroom Wi-Fi Drop</h1>
              <p className="text-xs text-slate-400">Direct phone-to-Credenza upload (Darkroom Vault)</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/photos/timeline")}
            className="text-xs text-slate-400 hover:text-slate-200 underline"
          >
            Vault
          </button>
        </div>

        <label className="block space-y-1.5 text-xs">
          <span className="text-slate-400 font-semibold">Optional Destination Album</span>
          <select
            value={albumId}
            onChange={(e) => setAlbumId(e.target.value)}
            className="w-full px-3 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 text-sm"
          >
            <option value="">Save straight to Timeline (YYYY/YYYY-MM)</option>
            {albums.map((a) => (
              <option key={a.id} value={String(a.id)}>
                {a.name}
              </option>
            ))}
          </select>
        </label>

        <label className="w-full py-10 px-4 rounded-2xl border-2 border-dashed border-rose-500/45 bg-rose-500/10 flex flex-col items-center justify-center gap-2 cursor-pointer active:scale-[0.99] transition text-center">
          <Upload className="w-9 h-9 text-rose-300" />
          <span className="text-base font-bold text-slate-100">
            {uploading ? "Uploading to Credenza..." : "Tap to Select Photos / Videos"}
          </span>
          <span className="text-xs text-slate-400">
            Supports HEIC, JPEG, PNG, RAW &amp; MP4/MOV · Duplicates skipped automatically
          </span>
          <input
            type="file"
            multiple
            accept="image/*,video/*,.heic,.heif,.dng"
            onChange={(e) => void handleFiles(e.target.files)}
            className="hidden"
          />
        </label>

        {result && (
          <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/15 p-3.5 text-xs text-emerald-200 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>
              Sent {result.imported} new photo(s) to Darkroom! ({result.dupes} duplicate(s) skipped)
            </span>
          </div>
        )}
        {err && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/15 p-3 text-xs text-rose-200">
            {err}
          </div>
        )}
      </div>
    </div>
  );
};
