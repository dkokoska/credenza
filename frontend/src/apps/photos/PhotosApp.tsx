import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Calendar,
  Camera,
  CheckSquare,
  FolderPlus,
  Heart,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import type { AppShellProps } from "../../core/types";
import { photosApi } from "./api";
import { DarkroomStudioView } from "./components/DarkroomStudioView";
import { PhotoAiLabView } from "./components/PhotoAiLabView";
import { PhotoAlbumsFoldersView } from "./components/PhotoAlbumsFoldersView";
import { PhotoCullDuplicatesView } from "./components/PhotoCullDuplicatesView";
import { PhotoImportDropView } from "./components/PhotoImportDropView";
import { PhotoLightboxModal } from "./components/PhotoLightboxModal";
import { PhotoWorldMapView } from "./components/PhotoWorldMapView";
import { VirtualizedPhotoGrid } from "./components/VirtualizedPhotoGrid";
import type {
  PhotoAlbum,
  PhotoFolderNode,
  PhotoItem,
  PhotoLibraryStats,
  PhotosTab,
  TimelineBucket,
} from "./types";

export const PhotosApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [stats, setStats] = useState<PhotoLibraryStats | null>(null);
  const [albums, setAlbums] = useState<PhotoAlbum[]>([]);
  const [folders, setFolders] = useState<PhotoFolderNode[]>([]);
  const [buckets, setBuckets] = useState<TimelineBucket[]>([]);

  const [items, setItems] = useState<PhotoItem[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanNotice, setScanNotice] = useState<string | null>(null);

  // Active filters
  const [searchQ, setSearchQ] = useState("");
  const [activeYearMonth, setActiveYearMonth] = useState("");
  const [albumId, setAlbumId] = useState<number | null>(null);
  const [folderFilter, setFolderFilter] = useState<string | null>(null);
  const [mediaFilter, setMediaFilter] = useState<string>("");
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [onThisDay, setOnThisDay] = useState(false);
  const [hasEditsOnly, setHasEditsOnly] = useState(false);
  const [creationsOnly, setCreationsOnly] = useState(false);
  const [minRating, setMinRating] = useState(0);

  // Interactive Selection, Lightbox, Studio & AI Lab focus
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [lightboxId, setLightboxId] = useState<number | null>(null);
  const [studioItem, setStudioItem] = useState<PhotoItem | null>(null);
  const [aiLabItem, setAiLabItem] = useState<PhotoItem | null>(null);
  const [batchAlbumId, setBatchAlbumId] = useState<string>("");

  // Sync URL query params like ?on_this_day=1&id=12
  useEffect(() => {
    const qIdx = hash.indexOf("?");
    if (qIdx < 0) return;
    const sp = new URLSearchParams(hash.slice(qIdx + 1));
    if (sp.get("on_this_day") === "1") setOnThisDay(true);
    const openId = Number(sp.get("id") || 0);
    if (openId > 0) setLightboxId(openId);
  }, [hash]);

  const loadMetadata = useCallback(async () => {
    try {
      const [st, albs, flds, bkts] = await Promise.all([
        photosApi.getStatus(),
        photosApi.listAlbums(),
        photosApi.getFolders(),
        photosApi.getTimelineBuckets(),
      ]);
      setStats(st);
      setAlbums(albs);
      setFolders(flds);
      setBuckets(bkts);
    } catch {
      // non-fatal
    }
  }, []);

  const fetchItems = useCallback(
    async (offsetVal = 0, append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      try {
        const res = await photosApi.listItems({
          q: searchQ.trim() || undefined,
          year_month: activeYearMonth || undefined,
          album_id: albumId,
          folder: folderFilter,
          media_type: mediaFilter || undefined,
          favorites_only: favoritesOnly,
          on_this_day: onThisDay,
          has_edits: hasEditsOnly || undefined,
          creations_only: creationsOnly || undefined,
          min_rating: minRating,
          limit: 120,
          offset: offsetVal,
        });
        setItems((prev) => (append ? [...prev, ...res.items] : res.items));
        setTotal(res.total);
        setHasMore(res.has_more);
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [
      searchQ,
      activeYearMonth,
      albumId,
      folderFilter,
      mediaFilter,
      favoritesOnly,
      onThisDay,
      hasEditsOnly,
      creationsOnly,
      minRating,
    ]
  );

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  useEffect(() => {
    void fetchItems(0, false);
  }, [fetchItems]);

  const handleScan = async () => {
    setScanning(true);
    try {
      const res = await photosApi.scanLibrary(false);
      if (
        res.added > 0 ||
        res.updated > 0 ||
        res.removed > 0 ||
        (res.orphan_thumbs_removed ?? 0) > 0
      ) {
        setScanNotice(
          `Vault updated: ${res.scanned.toLocaleString()} checked · +${res.added} added · ${res.updated} updated · ${res.removed} missing removed · ${res.total.toLocaleString()} active`
        );
      } else {
        setScanNotice(
          `Vault up to date: ${res.total.toLocaleString()} items verified on disk (0 missing).`
        );
      }
      setSelectedIds(new Set());
      await Promise.all([loadMetadata(), fetchItems(0, false)]);

      if (lightboxId != null) {
        photosApi.getItem(lightboxId).catch(() => setLightboxId(null));
      }
      if (studioItem) {
        photosApi.getItem(studioItem.id).catch(() => setStudioItem(null));
      }
      if (aiLabItem) {
        photosApi.getItem(aiLabItem.id).catch(() => setAiLabItem(null));
      }
    } finally {
      setScanning(false);
    }
  };

  const resetFilters = () => {
    setSearchQ("");
    setActiveYearMonth("");
    setAlbumId(null);
    setFolderFilter(null);
    setMediaFilter("");
    setFavoritesOnly(false);
    setOnThisDay(false);
    setHasEditsOnly(false);
    setCreationsOnly(false);
    setMinRating(0);
  };

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleItemUpdated = (updated: PhotoItem) => {
    setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
    if (studioItem?.id === updated.id) setStudioItem(updated);
    if (aiLabItem?.id === updated.id) setAiLabItem(updated);
    void loadMetadata();
  };

  const handleItemCreated = (created: PhotoItem) => {
    setItems((prev) => [created, ...prev]);
    void loadMetadata();
  };

  const handleToggleFav = async (it: PhotoItem) => {
    const updated = await photosApi.patchItem(it.id, { favorite: !it.favorite });
    handleItemUpdated(updated);
  };

  const lightboxIndex = useMemo(
    () => (lightboxId == null ? -1 : items.findIndex((i) => i.id === lightboxId)),
    [lightboxId, items]
  );
  const lightboxItem = lightboxIndex >= 0 ? items[lightboxIndex] : null;

  const hasAnyFilter = Boolean(
    searchQ ||
      activeYearMonth ||
      albumId != null ||
      folderFilter ||
      mediaFilter ||
      favoritesOnly ||
      onThisDay ||
      hasEditsOnly ||
      creationsOnly ||
      minRating > 0
  );

  const tab = (activeTab || "photos_timeline") as PhotosTab;

  return (
    <div className="flex flex-col h-[calc(100vh-2rem)] min-h-[600px] px-4 py-3 gap-3 max-w-[1680px] mx-auto w-full">
      {/* Header Strip */}
      <header className="rounded-xl border border-slate-800 bg-[#0d1424] px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-rose-400 to-amber-400 text-slate-950 flex items-center justify-center shrink-0">
            <Camera className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-black tracking-wide uppercase text-slate-100">
                Darkroom
              </h1>
              <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 font-mono text-[10.5px] text-amber-300 truncate max-w-[210px]">
                {stats?.active_root || "D:\\credpic"}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 tabular-nums">
              {(stats?.total_items ?? total).toLocaleString()} items · {stats?.favorite_count ?? 0} favorites ·{" "}
              {stats?.raw_count ?? 0} RAW · {stats?.video_count ?? 0} videos
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQ}
              onChange={(e) => {
                setSearchQ(e.target.value);
                if (tab !== "photos_timeline") onNavigateHash("#/photos/timeline");
              }}
              placeholder="Search city, camera, OCR, AI tags..."
              className="w-56 pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
            />
          </div>

          <button
            type="button"
            onClick={() => void handleScan()}
            disabled={scanning}
            title="Rescan source folders, add new files, and remove deleted items & cached thumbnails"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:border-amber-500/45 text-slate-200 font-semibold disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${scanning ? "animate-spin" : ""}`} />
            {scanning ? "Updating Vault..." : "Update Vault"}
          </button>

          <button
            type="button"
            onClick={() => onNavigateHash("#/photos/import")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-gradient-to-r from-rose-400 to-amber-400 text-slate-950 font-bold hover:brightness-110"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Import / QR Drop
          </button>
        </div>
      </header>

      {scanNotice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs text-emerald-200 flex items-center justify-between gap-2 shrink-0">
          <span>{scanNotice}</span>
          <button
            type="button"
            onClick={() => setScanNotice(null)}
            className="p-0.5 rounded hover:bg-emerald-500/20 text-emerald-300"
            title="Dismiss"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Route Views */}
      {tab === "photos_timeline" && (
        <>
          {/* Filter + Multi-Select Action Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs shrink-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setFavoritesOnly((v) => !v)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
                  favoritesOnly
                    ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-300"
                }`}
              >
                <Heart className="w-3.5 h-3.5" /> Favorites
              </button>
              <button
                type="button"
                onClick={() => setOnThisDay((v) => !v)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
                  onThisDay
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-300"
                }`}
              >
                <Calendar className="w-3.5 h-3.5" /> On This Day ({stats?.on_this_day_count ?? 0})
              </button>
              <select
                value={mediaFilter}
                onChange={(e) => setMediaFilter(e.target.value)}
                className="px-2.5 py-1 rounded-lg bg-[#0d1424] border border-slate-800 text-slate-200"
              >
                <option value="">All Media</option>
                <option value="photo">Photos / HEIC</option>
                <option value="raw">Camera RAW</option>
                <option value="video">Home Videos</option>
              </select>
              <select
                value={minRating}
                onChange={(e) => setMinRating(Number(e.target.value))}
                className="px-2.5 py-1 rounded-lg bg-[#0d1424] border border-slate-800 text-slate-200"
              >
                <option value={0}>Any Rating</option>
                <option value={3}>3+ Stars</option>
                <option value={4}>4+ Stars</option>
                <option value={5}>5 Stars</option>
              </select>

              {hasAnyFilter && (
                <button
                  type="button"
                  onClick={resetFilters}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 text-slate-200"
                >
                  <X className="w-3 h-3" /> Clear
                </button>
              )}
            </div>

            {selectedIds.size > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1">
                <span className="inline-flex items-center gap-1 font-bold text-rose-200">
                  <CheckSquare className="w-3.5 h-3.5" />
                  {selectedIds.size} selected
                </span>
                <select
                  value={batchAlbumId}
                  onChange={(e) => setBatchAlbumId(e.target.value)}
                  className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                >
                  <option value="">Add to album...</option>
                  {albums.map((a) => (
                    <option key={a.id} value={String(a.id)}>
                      {a.name}
                    </option>
                  ))}
                </select>
                {batchAlbumId && (
                  <button
                    type="button"
                    onClick={() => {
                      void photosApi
                        .modifyAlbumItems(Number(batchAlbumId), Array.from(selectedIds), "add")
                        .then(() => {
                          setBatchAlbumId("");
                          void loadMetadata();
                        });
                    }}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500 text-slate-950 font-bold"
                  >
                    <FolderPlus className="w-3 h-3" /> Add
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    void photosApi
                      .batchUpdate({ photo_ids: Array.from(selectedIds), favorite: true })
                      .then(() => fetchItems(0, false));
                  }}
                  className="px-2 py-0.5 rounded bg-rose-500/25 border border-rose-400/50 text-rose-100 font-semibold"
                >
                  Favorite
                </button>
                <button
                  type="button"
                  onClick={() => {
                    void photosApi
                      .batchUpdate({ photo_ids: Array.from(selectedIds), action: "trash" })
                      .then(() => {
                        setSelectedIds(new Set());
                        void Promise.all([loadMetadata(), fetchItems(0, false)]);
                      });
                  }}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200 hover:text-rose-300"
                >
                  <Trash2 className="w-3 h-3" /> Trash
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedIds(new Set())}
                  className="text-slate-400 hover:text-white px-1"
                >
                  None
                </button>
              </div>
            )}
          </div>

          {loading ? (
            <div className="flex-1 flex items-center justify-center text-sm text-slate-400">
              Loading Darkroom vault...
            </div>
          ) : (
            <VirtualizedPhotoGrid
              items={items}
              total={total}
              hasMore={hasMore}
              loadingMore={loadingMore}
              selectedIds={selectedIds}
              timelineBuckets={buckets}
              activeYearMonth={activeYearMonth}
              onSelectYearMonth={(ym) => setActiveYearMonth(ym)}
              onToggleSelect={toggleSelect}
              onOpenLightbox={(id) => setLightboxId(id)}
              onToggleFavorite={(it) => void handleToggleFav(it)}
              onLoadMore={() => void fetchItems(items.length, true)}
            />
          )}
        </>
      )}

      {tab === "photos_albums" && (
        <PhotoAlbumsFoldersView
          stats={stats}
          albums={albums}
          folders={folders}
          onRefreshMeta={() => void loadMetadata()}
          onOpenFilterInTimeline={(f) => {
            resetFilters();
            if (f.album_id !== undefined) setAlbumId(f.album_id ?? null);
            if (f.folder !== undefined) setFolderFilter(f.folder ?? null);
            if (f.favorites_only) setFavoritesOnly(true);
            if (f.on_this_day) setOnThisDay(true);
            if (f.has_edits) setHasEditsOnly(true);
            if (f.creations_only) setCreationsOnly(true);
            if (f.media_type) setMediaFilter(f.media_type);
            onNavigateHash("#/photos/timeline");
          }}
          onNavigateHash={onNavigateHash}
        />
      )}

      {tab === "photos_studio" && (
        <DarkroomStudioView
          item={studioItem || items.find((i) => i.media_type !== "video") || null}
          onUpdated={handleItemUpdated}
          onCreatedDerivative={handleItemCreated}
          onOpenAiLab={(it) => {
            setAiLabItem(it);
            onNavigateHash("#/photos/ai-lab");
          }}
        />
      )}

      {tab === "photos_ai_lab" && (
        <PhotoAiLabView
          item={aiLabItem || studioItem || items.find((i) => i.media_type !== "video") || null}
          selectedIds={selectedIds}
          onUpdated={handleItemUpdated}
          onCreated={handleItemCreated}
          onOpenLightbox={(id) => setLightboxId(id)}
        />
      )}

      {tab === "photos_cull" && (
        <PhotoCullDuplicatesView
          onOpenLightbox={(id) => setLightboxId(id)}
          onChanged={() => {
            void Promise.all([loadMetadata(), fetchItems(0, false)]);
          }}
        />
      )}

      {tab === "photos_map" && (
        <PhotoWorldMapView onOpenLightbox={(id) => setLightboxId(id)} />
      )}

      {tab === "photos_import" && (
        <PhotoImportDropView
          stats={stats}
          albums={albums}
          onImported={() => {
            void Promise.all([loadMetadata(), fetchItems(0, false)]);
          }}
        />
      )}

      {tab === "photos_agent" && (
        <StandardAgentWorkspace
          appId="photos"
          onNavigateHash={onNavigateHash}
          context={{
            total_items: stats?.total_items ?? total,
            active_root: stats?.active_root ?? "D:\\credpic",
            selected_count: selectedIds.size,
          }}
          onDataMutated={() => {
            void Promise.all([loadMetadata(), fetchItems(0, false)]);
          }}
        />
      )}

      {/* Lightbox Overlay */}
      {lightboxItem && (
        <PhotoLightboxModal
          item={lightboxItem}
          hasPrev={lightboxIndex > 0}
          hasNext={lightboxIndex >= 0 && lightboxIndex < items.length - 1}
          onClose={() => setLightboxId(null)}
          onPrev={() => setLightboxId(items[lightboxIndex - 1].id)}
          onNext={() => setLightboxId(items[lightboxIndex + 1].id)}
          onUpdated={handleItemUpdated}
          onTrashed={(id) => {
            setItems((prev) => prev.filter((x) => x.id !== id));
            setLightboxId(null);
            void loadMetadata();
          }}
          onOpenStudio={(it) => {
            setLightboxId(null);
            setStudioItem(it);
            onNavigateHash("#/photos/studio");
          }}
          onOpenAiLab={(it) => {
            setLightboxId(null);
            setAiLabItem(it);
            onNavigateHash("#/photos/ai-lab");
          }}
        />
      )}
    </div>
  );
};
