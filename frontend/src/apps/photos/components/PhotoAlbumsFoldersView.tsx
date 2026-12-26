import React, { useState } from "react";
import { Calendar, Check, Copy, Folder, Gamepad2, Heart, Image as ImageIcon, Plus, Share2, Sliders, Sparkles, Trash2, Tv, X } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoAlbum, PhotoFolderNode, PhotoLibraryStats } from "../types";

interface Props {
  stats: PhotoLibraryStats | null;
  albums: PhotoAlbum[];
  folders: PhotoFolderNode[];
  onRefreshMeta: () => void;
  onOpenFilterInTimeline: (filter: {
    album_id?: number | null;
    folder?: string | null;
    favorites_only?: boolean;
    on_this_day?: boolean;
    has_edits?: boolean;
    creations_only?: boolean;
    media_type?: string;
  }) => void;
  onOpenCleanupTrash: () => void;
  onCastAlbum: (album: PhotoAlbum) => void;
  onNavigateHash: (hash: string) => void;
}

export const PhotoAlbumsFoldersView: React.FC<Props> = ({
  stats,
  albums,
  folders,
  onRefreshMeta,
  onOpenFilterInTimeline,
  onOpenCleanupTrash,
  onCastAlbum,
  onNavigateHash,
}) => {
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [creating, setCreating] = useState(false);
  const [shareAlbum, setShareAlbum] = useState<PhotoAlbum | null>(null);
  const [shares, setShares] = useState<Array<{ token: string; label: string; expires_at: string; share_hash: string }>>([]);
  const [copiedToken, setCopiedToken] = useState<string | null>(null);

  const openShareModal = async (alb: PhotoAlbum) => {
    setShareAlbum(alb);
    try {
      const res = await photosApi.listAlbumShares(alb.id);
      setShares(res.shares || []);
    } catch {
      setShares([]);
    }
  };

  const handleCreateShare = async () => {
    if (!shareAlbum) return;
    const created = await photosApi.createAlbumShare(shareAlbum.id, { label: shareAlbum.name, expires_in_days: 30 });
    setShares((prev) => [created, ...prev]);
  };

  const handleRevokeShare = async (token: string) => {
    if (!shareAlbum) return;
    await photosApi.revokeAlbumShare(shareAlbum.id, token);
    setShares((prev) => prev.filter((s) => s.token !== token));
  };

  // Parlor Couch Game Pack modal state
  const [packTitle, setPackTitle] = useState("Family Photo Pack");
  const [packType, setPackType] = useState<"trivia" | "crossword">("trivia");
  const [packAlbumId, setPackAlbumId] = useState<string>("");
  const [packUseGemini, setPackUseGemini] = useState(false);
  const [buildingPack, setBuildingPack] = useState(false);
  const [packResult, setPackResult] = useState<{ title: string; launch_hash: string } | null>(null);

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const handleCreateAlbum = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreating(true);
    setErrMsg(null);
    try {
      await photosApi.createAlbum({ name: newName.trim(), description: newDesc.trim() });
      setNewName("");
      setNewDesc("");
      onRefreshMeta();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to create album");
    } finally {
      setCreating(false);
    }
  };

  const handleBuildParlor = async (e: React.FormEvent) => {
    e.preventDefault();
    setBuildingPack(true);
    setErrMsg(null);
    setPackResult(null);
    try {
      const res = await photosApi.buildParlorPack({
        game_type: packType,
        title: packTitle.trim() || "Family Photo Pack",
        album_id: packAlbumId ? Number(packAlbumId) : null,
        use_gemini: packUseGemini,
      });
      setPackResult({ title: res.title, launch_hash: res.launch_hash });
      setStatusMsg(`Built Parlor ${res.game_type} pack '${res.title}' (${res.item_count} items)!`);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to build Parlor pack");
    } finally {
      setBuildingPack(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 text-xs">
      {statusMsg && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 flex items-center justify-between">
          <span>{statusMsg}</span>
          {packResult && (
            <button
              type="button"
              onClick={() => onNavigateHash(packResult.launch_hash)}
              className="px-2.5 py-1 rounded bg-emerald-400 text-slate-950 font-bold"
            >
              Play in Parlor
            </button>
          )}
        </div>
      )}
      {errMsg && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200">
          {errMsg}
        </div>
      )}

      {/* Smart Collections */}
      <section className="space-y-2">
        <div className="font-bold uppercase tracking-wider text-[11px] text-slate-400">
          Smart Collections
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
          {[
            { label: "Favorites", count: stats?.favorite_count ?? 0, icon: <Heart className="w-4 h-4 text-rose-400" />, filter: { favorites_only: true } },
            { label: "On This Day", count: stats?.on_this_day_count ?? 0, icon: <Calendar className="w-4 h-4 text-amber-400" />, filter: { on_this_day: true } },
            { label: "AI Creations", count: stats?.creations_count ?? 0, icon: <Sparkles className="w-4 h-4 text-fuchsia-400" />, filter: { creations_only: true } },
            { label: "Edited", count: stats?.edited_count ?? 0, icon: <Sliders className="w-4 h-4 text-emerald-400" />, filter: { has_edits: true } },
            { label: "Camera RAW", count: stats?.raw_count ?? 0, icon: <ImageIcon className="w-4 h-4 text-amber-300" />, filter: { media_type: "raw" } },
            { label: "Home Videos", count: stats?.video_count ?? 0, icon: <Tv className="w-4 h-4 text-sky-400" />, filter: { media_type: "video" }, isTrash: false },
            { label: "Trash Bin", count: stats?.trashed_count ?? 0, icon: <Trash2 className="w-4 h-4 text-rose-400" />, filter: {}, isTrash: true },
          ].map((c) => (
            <button
              key={c.label}
              type="button"
              onClick={() => (c.isTrash ? onOpenCleanupTrash() : onOpenFilterInTimeline(c.filter))}
              className="rounded-xl border border-slate-800 bg-[#0d1424] hover:border-amber-500/45 p-3 text-left transition space-y-1"
            >
              <div className="flex items-center justify-between">
                {c.icon}
                <span className="text-base font-black text-slate-100 tabular-nums">{c.count}</span>
              </div>
              <div className="font-semibold text-slate-200">{c.label}</div>
            </button>
          ))}
        </div>
      </section>

      {/* Custom Albums */}
      <section className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-bold uppercase tracking-wider text-[11px] text-slate-300">
            Custom Albums ({albums.length})
          </div>
          <form onSubmit={handleCreateAlbum} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="New album name..."
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="Description (optional)"
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              disabled={creating}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold"
            >
              <Plus className="w-3.5 h-3.5" />
              Create Album
            </button>
          </form>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {albums.map((alb) => (
            <div
              key={alb.id}
              onClick={() => onOpenFilterInTimeline({ album_id: alb.id })}
              className="group rounded-xl border border-slate-800 bg-slate-950/70 hover:border-rose-400/50 overflow-hidden cursor-pointer transition"
            >
              <div className="h-28 bg-slate-900 relative flex items-center justify-center overflow-hidden">
                {alb.cover_photo_id ? (
                  <img
                    src={photoThumbUrl(alb.cover_photo_id, "sm")}
                    alt={alb.name}
                    className="w-full h-full object-cover group-hover:scale-105 transition"
                  />
                ) : (
                  <ImageIcon className="w-7 h-7 text-slate-700" />
                )}
                <div className="absolute top-2 right-2 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      void openShareModal(alb);
                    }}
                    title="Share read-only LAN link"
                    className="p-1 rounded bg-slate-950/85 border border-emerald-500/40 text-emerald-300 hover:bg-emerald-500 hover:text-slate-950"
                  >
                    <Share2 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onCastAlbum(alb);
                    }}
                    title="Cast album to TV"
                    className="p-1 rounded bg-slate-950/85 border border-cyan-500/40 text-cyan-300 hover:bg-cyan-500 hover:text-slate-950"
                  >
                    <Tv className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      void photosApi.deleteAlbum(alb.id).then(onRefreshMeta);
                    }}
                    title="Delete album"
                    className="p-1 rounded bg-slate-950/85 border border-slate-700 text-slate-400 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
              <div className="p-2.5">
                <div className="font-bold text-slate-100 truncate">{alb.name}</div>
                <div className="text-[11px] text-slate-400">
                  {alb.item_count} item(s) {alb.description ? `· ${alb.description}` : ""}
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {shareAlbum && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-3"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setShareAlbum(null);
          }}
        >
          <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-[#0b1120] p-4 space-y-3 text-xs shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2">
              <div className="font-bold text-slate-100 flex items-center gap-1.5">
                <Share2 className="w-4 h-4 text-emerald-400" />
                Share &quot;{shareAlbum.name}&quot; (LAN Read-Only)
              </div>
              <button type="button" onClick={() => setShareAlbum(null)} className="text-slate-400 hover:text-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <button
              type="button"
              onClick={() => void handleCreateShare()}
              className="w-full py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
            >
              + Create 30-Day Share Link
            </button>
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {shares.length === 0 ? (
                <div className="text-slate-500 text-center py-4">No active share links.</div>
              ) : (
                shares.map((sh) => {
                  const fullUrl = `${window.location.origin}/${sh.share_hash}`;
                  return (
                    <div key={sh.token} className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-mono text-[10.5px] text-cyan-300 truncate">{fullUrl}</div>
                        <div className="text-[10px] text-slate-500">
                          {sh.expires_at ? `Expires ${sh.expires_at.slice(0, 10)}` : "No expiry"}
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => {
                            void navigator.clipboard.writeText(fullUrl);
                            setCopiedToken(sh.token);
                            window.setTimeout(() => setCopiedToken(null), 1500);
                          }}
                          className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200"
                        >
                          {copiedToken === sh.token ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleRevokeShare(sh.token)}
                          title="Revoke link"
                          className="p-1.5 rounded bg-slate-800 hover:bg-rose-900/60 text-slate-400 hover:text-rose-300"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* Parlor Couch Game Pack Builder */}
      <form
        onSubmit={handleBuildParlor}
        className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
              <Gamepad2 className="w-4 h-4" />
              Parlor 2-Device Family Game Builder
            </div>
            <p className="text-[11.5px] text-slate-400 mt-0.5">
              Turn your favorites or any album into a playable 2-device Trivia Duel or Picture Crossword pack in Parlor.
            </p>
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <input
            type="text"
            value={packTitle}
            onChange={(e) => setPackTitle(e.target.value)}
            placeholder="Pack title"
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          />
          <select
            value={packType}
            onChange={(e) => setPackType(e.target.value as "trivia" | "crossword")}
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          >
            <option value="trivia">Photo Trivia Duel</option>
            <option value="crossword">Picture Crossword</option>
          </select>
          <select
            value={packAlbumId}
            onChange={(e) => setPackAlbumId(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          >
            <option value="">Favorites / Top Shots</option>
            {albums.map((a) => (
              <option key={a.id} value={String(a.id)}>
                {a.name}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center justify-between pt-1">
          <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={packUseGemini}
              onChange={(e) => setPackUseGemini(e.target.checked)}
            />
            Generate custom clues with Gemini Vision
          </label>
          <button
            type="submit"
            disabled={buildingPack}
            className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
          >
            {buildingPack ? "Building..." : "Build Parlor Pack"}
          </button>
        </div>
      </form>

      {/* In-Place Vault Folders */}
      <section className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5">
        <div className="font-bold uppercase tracking-wider text-[11px] text-slate-400 flex items-center gap-1.5">
          <Folder className="w-4 h-4 text-amber-400" />
          On-Disk Vault Folders ({stats?.active_root || "Darkroom Vault"})
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
          {folders.map((fn) => (
            <button
              key={fn.folder_rel || "__root__"}
              type="button"
              onClick={() => onOpenFilterInTimeline({ folder: fn.folder_rel || "__root__" })}
              className="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-800 bg-slate-950/70 hover:border-amber-500/45 text-left"
            >
              <span className="truncate font-mono text-[11px] text-slate-200">{fn.label}</span>
              <span className="text-[11px] font-bold text-amber-300 tabular-nums ml-2">{fn.count}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
};
