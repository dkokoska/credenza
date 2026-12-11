import React, { useEffect, useState } from "react";
import { Calendar, Folder, Gamepad2, Heart, Image as ImageIcon, Plus, Sliders, Sparkles, Trash2, Tv } from "lucide-react";
import { watchroomApi } from "../../watchroom/api";
import type { TvDeviceItem } from "../../watchroom/types";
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
    trashed?: boolean;
  }) => void;
  onNavigateHash: (hash: string) => void;
}

export const PhotoAlbumsFoldersView: React.FC<Props> = ({
  stats,
  albums,
  folders,
  onRefreshMeta,
  onOpenFilterInTimeline,
  onNavigateHash,
}) => {
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [creating, setCreating] = useState(false);

  // Parlor Couch Game Pack modal state
  const [packTitle, setPackTitle] = useState("Family Photo Pack");
  const [packType, setPackType] = useState<"trivia" | "crossword">("trivia");
  const [packAlbumId, setPackAlbumId] = useState<string>("");
  const [packUseGemini, setPackUseGemini] = useState(false);
  const [buildingPack, setBuildingPack] = useState(false);
  const [packResult, setPackResult] = useState<{ title: string; launch_hash: string } | null>(null);

  // Tube Living-Room TV Cast
  const [tvDevices, setTvDevices] = useState<TvDeviceItem[]>([]);
  const [tvDeviceId, setTvDeviceId] = useState<string>("");
  const [tvSource, setTvSource] = useState("favorites");
  const [casting, setCasting] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  useEffect(() => {
    watchroomApi
      .getTvDevices()
      .then((devs) => {
        setTvDevices(devs);
        if (devs.length > 0) setTvDeviceId(String(devs[0].id));
      })
      .catch(() => {
        // non-fatal
      });
  }, []);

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

  const handleCastTv = async () => {
    if (!tvDeviceId) {
      onNavigateHash(`#/photos/tv?source=${encodeURIComponent(tvSource)}`);
      return;
    }
    setCasting(true);
    setErrMsg(null);
    try {
      const res = await photosApi.castToTv({
        device_id: Number(tvDeviceId),
        source: tvSource,
      });
      setStatusMsg(res.message);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to cast to TV");
    } finally {
      setCasting(false);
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
            { label: "Home Videos", count: stats?.video_count ?? 0, icon: <Tv className="w-4 h-4 text-sky-400" />, filter: { media_type: "video" } },
            { label: "Trash Bin", count: stats?.trashed_count ?? 0, icon: <Trash2 className="w-4 h-4 text-rose-400" />, filter: { trashed: true } },
          ].map((c) => (
            <button
              key={c.label}
              type="button"
              onClick={() => onOpenFilterInTimeline(c.filter)}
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
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    void photosApi.deleteAlbum(alb.id).then(onRefreshMeta);
                  }}
                  title="Delete album"
                  className="absolute top-2 right-2 p-1 rounded bg-slate-950/80 text-slate-400 hover:text-rose-400 opacity-0 group-hover:opacity-100"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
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

      {/* Suite Bridges: Parlor Couch Game Pack + Living Room TV Cast */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form
          onSubmit={handleBuildParlor}
          className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5"
        >
          <div className="font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
            <Gamepad2 className="w-4 h-4" />
            Parlor 2-Device Family Game Builder
          </div>
          <p className="text-[11.5px] text-slate-400">
            Turn your favorites or any album into a playable 2-device Trivia Duel or Picture Crossword pack in Parlor.
          </p>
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

        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5">
          <div className="font-bold uppercase tracking-wider text-violet-300 flex items-center gap-1.5">
            <Tv className="w-4 h-4" />
            Living Room TV Ambient Gallery (Tube Cast)
          </div>
          <p className="text-[11.5px] text-slate-400">
            Open the borderless 10-foot slideshow or cast directly to a Fire TV / Google TV Streamer paired in Tube.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <select
              value={tvSource}
              onChange={(e) => setTvSource(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            >
              <option value="favorites">Favorites</option>
              <option value="on_this_day">On This Day</option>
              <option value="all">All Library</option>
              {albums.map((a) => (
                <option key={a.id} value={`album:${a.id}`}>
                  Album: {a.name}
                </option>
              ))}
            </select>
            <select
              value={tvDeviceId}
              onChange={(e) => setTvDeviceId(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            >
              {tvDevices.length === 0 ? (
                <option value="">No TV Remotes paired (open in browser)</option>
              ) : (
                tvDevices.map((d) => (
                  <option key={d.id} value={String(d.id)}>
                    {d.name} ({d.device_type})
                  </option>
                ))
              )}
            </select>
          </div>
          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => onNavigateHash(`#/photos/tv?source=${encodeURIComponent(tvSource)}`)}
              className="px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-slate-200 font-semibold"
            >
              Preview 10-Ft Mode
            </button>
            <button
              type="button"
              onClick={() => void handleCastTv()}
              disabled={casting}
              className="px-3 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-bold"
            >
              {casting ? "Casting..." : tvDevices.length ? "Cast to TV" : "Launch TV View"}
            </button>
          </div>
        </div>
      </div>

      {/* In-Place Vault Folders */}
      <section className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-2.5">
        <div className="font-bold uppercase tracking-wider text-[11px] text-slate-400 flex items-center gap-1.5">
          <Folder className="w-4 h-4 text-amber-400" />
          On-Disk Vault Folders ({stats?.active_root || "D:\\credpic"})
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
