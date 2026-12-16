import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Calendar,
  CalendarClock,
  Camera,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Film,
  FolderPlus,
  Heart,
  LayoutGrid,
  Maximize2,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  Shuffle,
  SlidersHorizontal,
  Sparkles,
  Square,
  Table2,
  Trash2,
  Tv,
  X,
} from "lucide-react";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import type { AppShellProps } from "../../core/types";
import { photosApi } from "./api";
import { DarkroomStudioView } from "./components/DarkroomStudioView";
import { PhotoAiLabView } from "./components/PhotoAiLabView";
import { PhotoAlbumsFoldersView } from "./components/PhotoAlbumsFoldersView";
import { PhotoCastModal } from "./components/PhotoCastModal";
import { PhotoCullDuplicatesView } from "./components/PhotoCullDuplicatesView";
import { PhotoDateRepairModal } from "./components/PhotoDateRepairModal";
import { PhotoExploreView } from "./components/PhotoExploreView";
import { PhotoFilmstripLoupeView } from "./components/PhotoFilmstripLoupeView";
import { PhotoFolderSidebar } from "./components/PhotoFolderSidebar";
import { PhotoImportDropView } from "./components/PhotoImportDropView";
import { PhotoLightboxModal } from "./components/PhotoLightboxModal";
import { PhotoMetadataTableView } from "./components/PhotoMetadataTableView";
import { PhotoSpotlightBanner, type TimelineSpotlight } from "./components/PhotoSpotlightBanner";
import { PhotoWorldMapView } from "./components/PhotoWorldMapView";
import { VirtualizedPhotoGrid } from "./components/VirtualizedPhotoGrid";
import type {
  CastFilterPreset,
  ImportProgressStatus,
  PhotoAlbum,
  PhotoAspectMode,
  PhotoFacetsResponse,
  PhotoFolderNode,
  PhotoGroupBy,
  PhotoItem,
  PhotoLibraryStats,
  PhotoPerson,
  PhotoSortBy,
  PhotoSortDir,
  PhotosTab,
  PhotoViewLayout,
  ScanProgressStatus,
  TimelineBucket,
  TvCastSessionState,
} from "./types";

function readPref<T extends string>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return (v as T) || fallback;
  } catch {
    return fallback;
  }
}

function writePref(key: string, val: string): void {
  try {
    localStorage.setItem(key, val);
  } catch {
    // ignore storage errors
  }
}

export const PhotosApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [stats, setStats] = useState<PhotoLibraryStats | null>(null);
  const [albums, setAlbums] = useState<PhotoAlbum[]>([]);
  const [folders, setFolders] = useState<PhotoFolderNode[]>([]);
  const [buckets, setBuckets] = useState<TimelineBucket[]>([]);
  const [facets, setFacets] = useState<PhotoFacetsResponse | null>(null);
  const [namedPeople, setNamedPeople] = useState<PhotoPerson[]>([]);

  const [spotlight, setSpotlight] = useState<TimelineSpotlight | null>(null);
  const [spotlightShuffling, setSpotlightShuffling] = useState(false);
  const [spotlightDismissed, setSpotlightDismissed] = useState(false);
  const [spotlightLightboxItem, setSpotlightLightboxItem] = useState<PhotoItem | null>(null);
  const prevTabRef = useRef<string>(activeTab || "photos_timeline");
  const initialSpotlightFiredRef = useRef(false);
  const skipNextSpotlightRef = useRef(false);

  const [items, setItems] = useState<PhotoItem[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanProgress, setScanProgress] = useState<ScanProgressStatus | null>(null);
  const [importProgress, setImportProgress] = useState<ImportProgressStatus | null>(null);
  const [scanNotice, setScanNotice] = useState<string | null>(null);

  // Active filters & Timeline Jump Anchor
  const [searchQ, setSearchQ] = useState("");
  const [jumpYearMonth, setJumpYearMonth] = useState("");
  const [visibleYearMonth, setVisibleYearMonth] = useState("");
  const [windowOffset, setWindowOffset] = useState(0);
  const [loadingPrev, setLoadingPrev] = useState(false);
  const [scrollResetToken, setScrollResetToken] = useState(0);
  const [prependDelta, setPrependDelta] = useState<{ seq: number; count: number }>({
    seq: 0,
    count: 0,
  });
  const [albumId, setAlbumId] = useState<number | null>(null);
  const [folderFilter, setFolderFilter] = useState<string | null>(null);
  const [mediaFilter, setMediaFilter] = useState<string>("photo");
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [onThisDay, setOnThisDay] = useState(false);
  const [hasEditsOnly, setHasEditsOnly] = useState(false);
  const [creationsOnly, setCreationsOnly] = useState(false);
  const [minRating, setMinRating] = useState(0);
  const [flagFilter, setFlagFilter] = useState("");
  const [hideRejects, setHideRejects] = useState(false);
  const [cameraFilter, setCameraFilter] = useState("");
  const [locationFilter, setLocationFilter] = useState("");
  const [personId, setPersonId] = useState<number | null>(null);
  const [personName, setPersonName] = useState("");
  const [sceneFilter, setSceneFilter] = useState("");
  const [tagFilter, setTagFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [noGpsOnly, setNoGpsOnly] = useState(false);
  const [noCameraExif, setNoCameraExif] = useState(false);
  const [viewingTrash, setViewingTrash] = useState(false);
  const [confirmEmptyTrash, setConfirmEmptyTrash] = useState(false);

  // Sorting & Viewing Controls (persisted)
  const [sortBy, setSortBy] = useState<PhotoSortBy>(() =>
    readPref<PhotoSortBy>("darkroom_sort_by", "captured_at")
  );
  const [sortDir, setSortDir] = useState<PhotoSortDir>(() =>
    readPref<PhotoSortDir>("darkroom_sort_dir", "desc")
  );
  const [randomSeed, setRandomSeed] = useState<number>(() => Math.floor(Math.random() * 99991) + 1);
  const [viewLayout, setViewLayout] = useState<PhotoViewLayout>(() =>
    readPref<PhotoViewLayout>("darkroom_view_layout", "grid")
  );
  const [densityCols, setDensityCols] = useState<number>(() => {
    const n = Number(readPref("darkroom_density_cols", "5"));
    return Number.isFinite(n) && n >= 2 && n <= 10 ? n : 5;
  });
  const [aspectMode, setAspectMode] = useState<PhotoAspectMode>(() =>
    readPref<PhotoAspectMode>("darkroom_aspect_mode", "cover")
  );
  const [groupBy, setGroupBy] = useState<PhotoGroupBy>(() =>
    readPref<PhotoGroupBy>("darkroom_group_by", "none")
  );
  const [captionMode, setCaptionMode] = useState<"hover" | "always">(() =>
    readPref<"hover" | "always">("darkroom_caption_mode", "hover") === "always" ? "always" : "hover"
  );
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(
    () => readPref<string>("darkroom_sidebar_open", "0") === "1"
  );
  const [viewPopoverOpen, setViewPopoverOpen] = useState(false);
  const viewPopoverRef = useRef<HTMLDivElement | null>(null);

  // Interactive Selection, Lightbox, Date Repair, Studio & AI Lab focus
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const lastSelectedIdxRef = useRef<number | null>(null);
  const [lightboxId, setLightboxId] = useState<number | null>(null);
  const [cullRefreshToken, setCullRefreshToken] = useState(0);
  const [repairModalOpen, setRepairModalOpen] = useState(false);
  const [studioItem, setStudioItem] = useState<PhotoItem | null>(null);
  const [aiLabItem, setAiLabItem] = useState<PhotoItem | null>(null);
  const [batchAlbumId, setBatchAlbumId] = useState<string>("");
  const [castModal, setCastModal] = useState<{
    open: boolean;
    photoIds: number[];
    label?: string;
    initialFilter?: CastFilterPreset | null;
  }>({
    open: false,
    photoIds: [],
  });
  const [castSession, setCastSession] = useState<TvCastSessionState | null>(null);

  useEffect(() => {
    let active = true;
    const syncCast = () => {
      photosApi
        .getTvSession()
        .then((sess) => {
          if (active) setCastSession(sess.active ? sess : null);
        })
        .catch(() => {});
    };
    syncCast();
    if (!castSession?.active) return () => { active = false; };
    const id = window.setInterval(syncCast, 3000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [castSession?.active]);

  useEffect(() => writePref("darkroom_sort_by", sortBy), [sortBy]);
  useEffect(() => writePref("darkroom_sort_dir", sortDir), [sortDir]);
  useEffect(() => writePref("darkroom_view_layout", viewLayout), [viewLayout]);
  useEffect(() => writePref("darkroom_density_cols", String(densityCols)), [densityCols]);
  useEffect(() => writePref("darkroom_aspect_mode", aspectMode), [aspectMode]);
  useEffect(() => writePref("darkroom_group_by", groupBy), [groupBy]);
  useEffect(() => writePref("darkroom_caption_mode", captionMode), [captionMode]);
  useEffect(() => writePref("darkroom_sidebar_open", sidebarOpen ? "1" : "0"), [sidebarOpen]);

  useEffect(() => {
    if (!viewPopoverOpen) return;
    const onDocDown = (e: MouseEvent) => {
      if (viewPopoverRef.current && !viewPopoverRef.current.contains(e.target as Node)) {
        setViewPopoverOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setViewPopoverOpen(false);
    };
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [viewPopoverOpen]);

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
      const [st, albs, flds, bkts, fct, ppl] = await Promise.all([
        photosApi.getStatus(),
        photosApi.listAlbums(),
        photosApi.getFolders(),
        photosApi.getTimelineBuckets({
          media_type: mediaFilter || undefined,
          favorites_only: favoritesOnly,
        }),
        photosApi.getFacets(),
        photosApi.listPeople(false).catch(() => null),
      ]);
      setStats(st);
      setAlbums(albs);
      setFolders(flds);
      setBuckets(bkts);
      setFacets(fct);
      if (ppl) {
        setNamedPeople((ppl.people || []).filter((p) => Boolean(p.name.trim()) && p.photo_count > 0));
      }
    } catch {
      // non-fatal
    }
  }, [mediaFilter, favoritesOnly]);

  const buildQueryBase = useCallback(
    () => ({
      q: searchQ.trim() || undefined,
      album_id: albumId,
      folder: folderFilter,
      media_type: mediaFilter || undefined,
      favorites_only: favoritesOnly,
      on_this_day: onThisDay,
      has_edits: hasEditsOnly || undefined,
      creations_only: creationsOnly || undefined,
      min_rating: minRating,
      flag: flagFilter || undefined,
      hide_rejects: hideRejects || undefined,
      camera_model: cameraFilter || undefined,
      location_label: locationFilter || undefined,
      person_id: personId,
      scene: sceneFilter || undefined,
      tag: tagFilter || undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      has_gps: noGpsOnly ? false : undefined,
      no_camera_exif: noCameraExif || undefined,
      trashed: viewingTrash,
      sort_by: sortBy,
      sort_dir: sortDir,
      random_seed: sortBy === "random" ? randomSeed : undefined,
    }),
    [
      searchQ,
      albumId,
      folderFilter,
      mediaFilter,
      favoritesOnly,
      onThisDay,
      hasEditsOnly,
      creationsOnly,
      minRating,
      flagFilter,
      hideRejects,
      cameraFilter,
      locationFilter,
      personId,
      sceneFilter,
      tagFilter,
      dateFrom,
      dateTo,
      noGpsOnly,
      noCameraExif,
      viewingTrash,
      sortBy,
      sortDir,
      randomSeed,
    ]
  );

  const fetchItems = useCallback(
    async (offsetVal = 0, append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      try {
        const res = await photosApi.listItems({
          ...buildQueryBase(),
          anchor_year_month: !append && jumpYearMonth ? jumpYearMonth : undefined,
          limit: 120,
          offset: offsetVal,
        });
        if (append) {
          setItems((prev) => {
            const seen = new Set(prev.map((x) => x.id));
            return [...prev, ...res.items.filter((x) => !seen.has(x.id))];
          });
        } else {
          setItems(res.items);
          setWindowOffset(res.offset);
          setVisibleYearMonth(jumpYearMonth || res.items[0]?.year_month || "");
        }
        setTotal(res.total);
        setHasMore(res.has_more);
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [buildQueryBase, jumpYearMonth]
  );

  const loadPrevItems = useCallback(async () => {
    if (loadingPrev || windowOffset <= 0) return;
    setLoadingPrev(true);
    try {
      const nextOffset = Math.max(0, windowOffset - 120);
      const fetchLimit = windowOffset - nextOffset;
      const res = await photosApi.listItems({
        ...buildQueryBase(),
        limit: fetchLimit,
        offset: nextOffset,
      });
      setItems((prev) => {
        const seen = new Set(prev.map((x) => x.id));
        const fresh = res.items.filter((x) => !seen.has(x.id));
        if (fresh.length === 0) return prev;
        setPrependDelta((d) => ({ seq: d.seq + 1, count: fresh.length }));
        return [...fresh, ...prev];
      });
      setWindowOffset(nextOffset);
      setTotal(res.total);
    } finally {
      setLoadingPrev(false);
    }
  }, [buildQueryBase, loadingPrev, windowOffset]);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  useEffect(() => {
    void fetchItems(0, false);
  }, [fetchItems]);

  const finishScanUi = useCallback(
    async (res: ScanProgressStatus) => {
      setScanning(false);
      setScanProgress(null);
      if (res.last_error) {
        setScanNotice(`Vault update warning: ${res.last_error}`);
      } else if (
        res.added > 0 ||
        res.updated > 0 ||
        res.moved > 0 ||
        res.removed > 0 ||
        res.orphan_thumbs_removed > 0
      ) {
        setScanNotice(
          `Vault updated: ${res.scanned.toLocaleString()} checked · +${res.added} added · ${res.moved} moved · ${res.updated} updated · ${res.removed} missing removed · ${res.total.toLocaleString()} active`
        );
      } else {
        setScanNotice(
          `Vault up to date: ${res.total.toLocaleString()} items verified on disk (0 missing).`
        );
      }
      setSelectedIds(new Set());
      lastSelectedIdxRef.current = null;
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
    },
    [loadMetadata, fetchItems, lightboxId, studioItem, aiLabItem]
  );

  // Check if a background scan or import is already running on mount
  useEffect(() => {
    photosApi
      .getScanStatus()
      .then((st) => {
        if (st.running) {
          setScanning(true);
          setScanProgress(st);
        }
      })
      .catch(() => {});
    photosApi
      .getImportStatus()
      .then((st) => {
        if (st.running) setImportProgress(st);
      })
      .catch(() => {});
  }, []);

  // Poll /import-status when background Takeout import is running across tabs
  useEffect(() => {
    if (!importProgress?.running) return;
    let active = true;
    const id = window.setInterval(() => {
      photosApi
        .getImportStatus()
        .then((st) => {
          if (!active) return;
          setImportProgress(st);
          if (!st.running) {
            window.clearInterval(id);
            if (!st.last_error) {
              setScanNotice(
                `Import complete: +${st.imported.toLocaleString()} added, ${st.duplicates.toLocaleString()} duplicates skipped.`
              );
              void Promise.all([loadMetadata(), fetchItems(0, false)]);
            }
          }
        })
        .catch(() => {});
    }, 800);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [importProgress?.running, loadMetadata, fetchItems]);

  // Poll /scan/status while background scan runs
  useEffect(() => {
    if (!scanning) return;
    let active = true;
    const id = window.setInterval(() => {
      photosApi
        .getScanStatus()
        .then((st) => {
          if (!active) return;
          setScanProgress(st);
          if (!st.running) {
            window.clearInterval(id);
            void finishScanUi(st);
          }
        })
        .catch(() => {});
    }, 600);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [scanning, finishScanUi]);

  const handleScan = async () => {
    setScanning(true);
    try {
      const res = await photosApi.scanLibrary(false, true);
      setScanProgress(res);
      if (!res.running) {
        await finishScanUi(res);
      }
    } catch (ex) {
      setScanning(false);
      setScanProgress(null);
      setScanNotice(ex instanceof Error ? ex.message : "Failed to start vault scan.");
    }
  };

  const resetFilters = () => {
    setSearchQ("");
    setJumpYearMonth("");
    setVisibleYearMonth("");
    setScrollResetToken((t) => t + 1);
    setAlbumId(null);
    setFolderFilter(null);
    setMediaFilter("photo");
    setFavoritesOnly(false);
    setOnThisDay(false);
    setHasEditsOnly(false);
    setCreationsOnly(false);
    setMinRating(0);
    setFlagFilter("");
    setHideRejects(false);
    setCameraFilter("");
    setLocationFilter("");
    setPersonId(null);
    setPersonName("");
    setSceneFilter("");
    setTagFilter("");
    setDateFrom("");
    setDateTo("");
    setNoGpsOnly(false);
    setNoCameraExif(false);
    setViewingTrash(false);
    setConfirmEmptyTrash(false);
  };

  const handleSelectItem = useCallback(
    (id: number, index: number, shiftKey: boolean) => {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (shiftKey && lastSelectedIdxRef.current !== null && items.length > 0) {
          const lo = Math.max(0, Math.min(lastSelectedIdxRef.current, index));
          const hi = Math.min(items.length - 1, Math.max(lastSelectedIdxRef.current, index));
          for (let i = lo; i <= hi; i++) {
            next.add(items[i].id);
          }
        } else if (next.has(id)) {
          next.delete(id);
        } else {
          next.add(id);
        }
        return next;
      });
      lastSelectedIdxRef.current = index;
    },
    [items]
  );

  const handleSelectBatch = useCallback((ids: number[], select: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) {
        if (select) next.add(id);
        else next.delete(id);
      }
      return next;
    });
  }, []);

  const handleItemUpdated = (updated: PhotoItem) => {
    setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
    setSpotlight((prev) =>
      prev
        ? {
            ...prev,
            previews: prev.previews.map((it) => (it.id === updated.id ? updated : it)),
          }
        : null
    );
    if (spotlightLightboxItem?.id === updated.id) setSpotlightLightboxItem(updated);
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
  const lightboxItem =
    lightboxIndex >= 0 ? items[lightboxIndex] : spotlightLightboxItem;

  const openPhotoInLightbox = useCallback(
    async (id: number) => {
      const found = items.find((i) => i.id === id);
      if (found) {
        setSpotlightLightboxItem(null);
        setLightboxId(found.id);
        return;
      }
      try {
        const fetched = await photosApi.getItem(id);
        setLightboxId(null);
        setSpotlightLightboxItem(fetched);
      } catch {
        setLightboxId(id);
      }
    },
    [items]
  );

  const isCustomMediaFilter = mediaFilter !== "" && mediaFilter !== "photo";

  const hasAnyFilter = Boolean(
    searchQ ||
      albumId != null ||
      folderFilter ||
      isCustomMediaFilter ||
      favoritesOnly ||
      onThisDay ||
      hasEditsOnly ||
      creationsOnly ||
      minRating > 0 ||
      flagFilter ||
      hideRejects ||
      cameraFilter ||
      locationFilter ||
      personId != null ||
      sceneFilter ||
      tagFilter ||
      dateFrom ||
      dateTo ||
      noGpsOnly ||
      noCameraExif ||
      viewingTrash
  );

  const secondaryFilterCount =
    (isCustomMediaFilter ? 1 : 0) +
    (minRating > 0 ? 1 : 0) +
    (flagFilter ? 1 : 0) +
    (hideRejects ? 1 : 0) +
    (cameraFilter ? 1 : 0) +
    (locationFilter ? 1 : 0) +
    (personId != null ? 1 : 0) +
    (sceneFilter ? 1 : 0) +
    (tagFilter ? 1 : 0) +
    (dateFrom || dateTo ? 1 : 0) +
    (noGpsOnly ? 1 : 0) +
    (noCameraExif ? 1 : 0) +
    (viewingTrash ? 1 : 0) +
    (folderFilter ? 1 : 0) +
    (albumId != null ? 1 : 0) +
    (hasEditsOnly ? 1 : 0) +
    (creationsOnly ? 1 : 0);

  const activeChips = useMemo(() => {
    const chips: { key: string; label: string; onClear: () => void }[] = [];
    if (isCustomMediaFilter) {
      chips.push({
        key: "media",
        label: mediaFilter === "raw" ? "RAW" : "Videos",
        onClear: () => setMediaFilter("photo"),
      });
    }
    if (minRating > 0) {
      chips.push({
        key: "rating",
        label: `${minRating}+★`,
        onClear: () => setMinRating(0),
      });
    }
    if (flagFilter) {
      chips.push({
        key: "flag",
        label: flagFilter === "pick" ? "Picks" : flagFilter === "reject" ? "Rejects" : "Unflagged",
        onClear: () => setFlagFilter(""),
      });
    }
    if (hideRejects) {
      chips.push({
        key: "hideRejects",
        label: "No Rejects",
        onClear: () => setHideRejects(false),
      });
    }
    if (personId != null) {
      chips.push({
        key: "person",
        label: `Person: ${personName || `#${personId}`}`,
        onClear: () => {
          setPersonId(null);
          setPersonName("");
        },
      });
    }
    if (sceneFilter) {
      chips.push({
        key: "scene",
        label: `Scene: ${sceneFilter}`,
        onClear: () => setSceneFilter(""),
      });
    }
    if (tagFilter) {
      chips.push({
        key: "tag",
        label: `#${tagFilter}`,
        onClear: () => setTagFilter(""),
      });
    }
    if (dateFrom || dateTo) {
      chips.push({
        key: "dates",
        label: `${dateFrom || "..."} → ${dateTo || "..."}`,
        onClear: () => {
          setDateFrom("");
          setDateTo("");
        },
      });
    }
    if (locationFilter) {
      chips.push({
        key: "location",
        label: locationFilter,
        onClear: () => setLocationFilter(""),
      });
    }
    if (cameraFilter) {
      chips.push({
        key: "camera",
        label: cameraFilter,
        onClear: () => setCameraFilter(""),
      });
    }
    if (folderFilter) {
      chips.push({
        key: "folder",
        label: folderFilter === "__root__" ? "Vault Root" : folderFilter,
        onClear: () => setFolderFilter(null),
      });
    }
    if (albumId != null) {
      const albName = albums.find((a) => a.id === albumId)?.name || `Album #${albumId}`;
      chips.push({
        key: "album",
        label: albName,
        onClear: () => setAlbumId(null),
      });
    }
    if (noGpsOnly) {
      chips.push({ key: "nogps", label: "No GPS", onClear: () => setNoGpsOnly(false) });
    }
    if (noCameraExif) {
      chips.push({ key: "noexif", label: "No EXIF", onClear: () => setNoCameraExif(false) });
    }
    if (viewingTrash) {
      chips.push({ key: "trash", label: "Trash", onClear: () => setViewingTrash(false) });
    }
    return chips;
  }, [
    mediaFilter,
    minRating,
    flagFilter,
    hideRejects,
    locationFilter,
    isCustomMediaFilter,
    personId,
    personName,
    sceneFilter,
    tagFilter,
    dateFrom,
    dateTo,
    cameraFilter,
    folderFilter,
    albumId,
    albums,
    noGpsOnly,
    noCameraExif,
    viewingTrash,
  ]);

  const tab = (activeTab || "photos_timeline") as PhotosTab;

  const pickRandomSpotlight = useCallback(
    async (excludeKey?: string) => {
      type Candidate = {
        kind: "person" | "place";
        key: string;
        title: string;
        subtitle: string;
        count: number;
        personId?: number;
        faceId?: number | null;
        locationLabel?: string;
      };
      const richPeople = namedPeople.filter((p) => p.photo_count >= 2);
      const pplPool = (richPeople.length > 0 ? richPeople : namedPeople).map<Candidate>((p) => ({
        kind: "person",
        key: `person:${p.id}`,
        title: p.name,
        subtitle: "People Spotlight",
        count: p.photo_count,
        personId: p.id,
        faceId: p.cover_face_id,
      }));
      const rawPlaces = (facets?.locations || []).filter((l) => l.value !== "__unknown__" && l.count > 0);
      const richPlaces = rawPlaces.filter((l) => l.count >= 2);
      const placePool = (richPlaces.length > 0 ? richPlaces : rawPlaces).map<Candidate>((l) => ({
        kind: "place",
        key: `place:${l.value}`,
        title: l.label.split(",")[0].trim() || l.label,
        subtitle: l.label.includes(",") ? l.label.split(",").slice(1).join(",").trim() : "Place Spotlight",
        count: l.count,
        locationLabel: l.value,
      }));

      let pool: Candidate[] = [];
      if (pplPool.length > 0 && placePool.length > 0) {
        const filteredPpl = pplPool.filter((c) => c.key !== excludeKey);
        const filteredPlaces = placePool.filter((c) => c.key !== excludeKey);
        if (Math.random() < 0.5 && filteredPpl.length > 0) pool = filteredPpl;
        else if (filteredPlaces.length > 0) pool = filteredPlaces;
        else pool = [...filteredPpl, ...filteredPlaces];
      } else {
        pool = [...pplPool, ...placePool].filter((c) => c.key !== excludeKey);
      }
      if (pool.length === 0) {
        pool = [...pplPool, ...placePool];
      }
      if (pool.length === 0) return;

      const pick = pool[Math.floor(Math.random() * pool.length)];
      setSpotlightShuffling(true);
      try {
        const res = await photosApi.listItems({
          media_type: "photo",
          person_id: pick.personId,
          location_label: pick.locationLabel,
          sort_by: "rating",
          sort_dir: "desc",
          limit: 5,
        });
        if (res.items.length > 0) {
          setSpotlight({
            ...pick,
            previews: res.items,
          });
          setSpotlightDismissed(false);
        }
      } catch {
        // non-fatal
      } finally {
        setSpotlightShuffling(false);
      }
    },
    [namedPeople, facets]
  );

  // Auto-pop a random Person or Place spotlight on initial Timeline load and when returning to Timeline
  useEffect(() => {
    const prevTab = prevTabRef.current;
    prevTabRef.current = tab;
    if (tab !== "photos_timeline") return;
    const hasExplicitTarget = Boolean(personId != null || locationFilter || albumId != null || sceneFilter || tagFilter || onThisDay);
    if (hasExplicitTarget) return;

    const returnedFromOtherTab = prevTab !== "photos_timeline";
    if (returnedFromOtherTab) {
      if (skipNextSpotlightRef.current) {
        skipNextSpotlightRef.current = false;
        return;
      }
      if (facets !== null || namedPeople.length > 0) {
        setSpotlightDismissed(false);
        void pickRandomSpotlight(spotlight?.key);
      }
      return;
    }

    if (!initialSpotlightFiredRef.current && (facets !== null || namedPeople.length > 0)) {
      const hasCandidates =
        namedPeople.length > 0 ||
        (facets?.locations || []).some((l) => l.value !== "__unknown__" && l.count > 0);
      if (hasCandidates) {
        initialSpotlightFiredRef.current = true;
        void pickRandomSpotlight();
      }
    }
  }, [tab, facets, namedPeople, personId, locationFilter, albumId, sceneFilter, tagFilter, onThisDay, pickRandomSpotlight, spotlight?.key]);

  const pctDone =
    scanProgress && scanProgress.total_candidates > 0
      ? Math.min(100, Math.round((scanProgress.processed / scanProgress.total_candidates) * 100))
      : 0;

  return (
    <div className="flex flex-col h-[calc(100vh-2rem)] min-h-[600px] px-4 py-3 gap-2.5 max-w-[1720px] mx-auto w-full">
      {/* Header Strip */}
      <header className="rounded-xl border border-slate-800 bg-[#0d1424] px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-rose-400 to-amber-400 text-slate-950 flex items-center justify-center shrink-0">
            <Camera className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-black tracking-wide uppercase text-slate-100">Darkroom</h1>
              <span
                title={stats?.active_root || "Vault root"}
                className="text-[11px] font-mono text-slate-400 truncate max-w-[240px]"
              >
                {stats?.active_root || "Vault"}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 tabular-nums">
              {hasAnyFilter && stats?.total_items != null && total !== stats.total_items
                ? `${total.toLocaleString()} of ${stats.total_items.toLocaleString()} items`
                : `${(stats?.total_items ?? total).toLocaleString()} items`}{" "}
              · {stats?.favorite_count ?? 0} favorites · {stats?.raw_count ?? 0} RAW ·{" "}
              {stats?.video_count ?? 0} videos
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
              className="w-56 pl-8 pr-7 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
            />
            {searchQ && (
              <button
                type="button"
                onClick={() => setSearchQ("")}
                title="Clear search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-100"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => {
              if (selectedIds.size > 0) {
                setCastModal({
                  open: true,
                  photoIds: Array.from(selectedIds),
                  label: `Selected (${selectedIds.size})`,
                });
              } else if (
                personId != null ||
                locationFilter ||
                sceneFilter ||
                tagFilter ||
                dateFrom ||
                dateTo
              ) {
                const labelParts = [
                  personName || (personId != null ? `Person #${personId}` : ""),
                  locationFilter,
                  sceneFilter,
                  tagFilter ? `#${tagFilter}` : "",
                ].filter(Boolean);
                setCastModal({
                  open: true,
                  photoIds: [],
                  label: labelParts.join(" · ") || "Filtered Mix",
                  initialFilter: {
                    person_id: personId,
                    person_name: personName || undefined,
                    location_label: locationFilter || undefined,
                    scene: sceneFilter || undefined,
                    tag: tagFilter || undefined,
                    date_from: dateFrom || undefined,
                    date_to: dateTo || undefined,
                    favorites_only: favoritesOnly,
                  },
                });
              } else {
                setCastModal({ open: true, photoIds: [] });
              }
            }}
            title="Cast to Apple TV, Google TV Streamer, or Fire TV"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-semibold transition ${
              castSession?.active
                ? "bg-cyan-500/15 border-cyan-500/45 text-cyan-200"
                : "border-slate-700 bg-slate-900 hover:border-cyan-500/45 text-slate-200"
            }`}
          >
            <Tv className="w-3.5 h-3.5 text-cyan-400" />
            <span>{castSession?.active ? "Casting" : "Cast TV"}</span>
          </button>

          <button
            type="button"
            onClick={() => void handleScan()}
            disabled={scanning}
            title="Multi-core rescan of source folders, move tracking, and missing-file / thumbnail purge"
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

      {/* Active TV Cast Control Mini-Bar */}
      {castSession?.active && (
        <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-100 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <Tv className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
            <span className="font-bold text-cyan-200">Casting to {castSession.device_name}</span>
            <span className="text-slate-300 tabular-nums">
              · {castSession.current_index + 1} / {castSession.total_items}
            </span>
            {castSession.current_item && (
              <span className="text-slate-300 truncate max-w-[260px]">
                · {castSession.current_item.location_label || castSession.current_item.filename}
              </span>
            )}
            {castSession.last_error && (
              <span className="text-rose-300 truncate max-w-[240px]">({castSession.last_error})</span>
            )}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {castSession.total_items > 1 && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    void photosApi.controlTvSession({ action: "prev" }).then((s) => setCastSession(s.active ? s : null))
                  }
                  title="Previous slide"
                  className="p-1 rounded bg-slate-900/80 border border-slate-700 hover:border-cyan-400 text-slate-200"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void photosApi
                      .controlTvSession({ action: castSession.playing ? "pause" : "resume" })
                      .then((s) => setCastSession(s.active ? s : null))
                  }
                  title={castSession.playing ? "Pause slideshow" : "Resume slideshow"}
                  className="p-1 rounded bg-slate-900/80 border border-slate-700 hover:border-cyan-400 text-slate-200"
                >
                  {castSession.playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void photosApi.controlTvSession({ action: "next" }).then((s) => setCastSession(s.active ? s : null))
                  }
                  title="Next slide"
                  className="p-1 rounded bg-slate-900/80 border border-slate-700 hover:border-cyan-400 text-slate-200"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </>
            )}
            {castSession.tv_url && (
              <a
                href={castSession.tv_url}
                target="_blank"
                rel="noopener noreferrer"
                className="px-2 py-1 rounded bg-slate-900/80 border border-slate-700 hover:border-cyan-400 text-[11px] font-semibold text-cyan-200"
              >
                TV Frame
              </a>
            )}
            <button
              type="button"
              onClick={() => void photosApi.controlTvSession({ action: "stop" }).then(() => setCastSession(null))}
              title="Stop casting"
              className="inline-flex items-center gap-1 px-2 py-1 rounded bg-rose-500/20 border border-rose-500/40 text-[11px] font-semibold text-rose-200 hover:bg-rose-500/30"
            >
              <Square className="w-2.5 h-2.5 fill-rose-300" /> Stop
            </button>
          </div>
        </div>
      )}

      {/* Live Multi-Core Scan Progress Bar */}
      {scanning && scanProgress && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200 space-y-1.5 shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold">
              {scanProgress.phase === "walking"
                ? `Walking vault folders (${scanProgress.scanned.toLocaleString()} discovered)...`
                : scanProgress.phase === "indexing"
                ? `Indexing multi-core: ${scanProgress.processed.toLocaleString()} / ${scanProgress.total_candidates.toLocaleString()} (${pctDone}%) · +${scanProgress.added} new · ${scanProgress.moved} moved`
                : "Pruning missing records & orphan thumbnails..."}
            </span>
            {scanProgress.eta_sec != null && scanProgress.eta_sec > 0 && (
              <span className="font-mono text-[11px] text-amber-300">ETA ~{Math.ceil(scanProgress.eta_sec)}s</span>
            )}
          </div>
          <div className="h-1.5 w-full rounded-full bg-slate-900 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-amber-400 to-rose-400 transition-all duration-300"
              style={{
                width:
                  scanProgress.phase === "walking"
                    ? "15%"
                    : scanProgress.phase === "pruning"
                    ? "95%"
                    : `${Math.max(8, pctDone)}%`,
              }}
            />
          </div>
        </div>
      )}

      {tab !== "photos_import" && importProgress?.running && (
        <div className="rounded-lg border border-emerald-500/45 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200 space-y-1.5 shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-ping" />
              {importProgress.phase === "scanning"
                ? `Scanning ${importProgress.source_label || "Takeout"}...`
                : `Importing Takeout: ${importProgress.processed.toLocaleString()} / ${importProgress.total_files.toLocaleString()} (+${importProgress.imported.toLocaleString()} new · ${importProgress.duplicates.toLocaleString()} dup)`}
            </span>
            {importProgress.eta_sec != null && importProgress.eta_sec > 0 && (
              <span className="font-mono text-[11px] text-emerald-300">
                ETA ~{Math.ceil(importProgress.eta_sec)}s
              </span>
            )}
          </div>
          <div className="h-1.5 w-full rounded-full bg-slate-900 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-emerald-400 to-cyan-400 transition-all duration-300"
              style={{
                width:
                  importProgress.total_files > 0
                    ? `${Math.max(
                        5,
                        Math.min(
                          100,
                          Math.round((importProgress.processed / importProgress.total_files) * 100)
                        )
                      )}%`
                    : "15%",
              }}
            />
          </div>
        </div>
      )}

      {!scanning && scanNotice && (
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
          {/* Dedicated Trash Banner */}
          {viewingTrash && (
            <div className="rounded-lg border border-rose-500/45 bg-rose-500/10 px-3 py-2 text-xs text-rose-100 flex flex-wrap items-center justify-between gap-2 shrink-0">
              <div className="flex items-center gap-2">
                <Trash2 className="w-4 h-4 text-rose-400" />
                <span className="font-bold">Viewing Trash Bin ({total} items in .credenza\.trash)</span>
              </div>
              <div className="flex items-center gap-2">
                {selectedIds.size > 0 && (
                  <>
                    <button
                      type="button"
                      onClick={() =>
                        void photosApi
                          .batchUpdate({ photo_ids: Array.from(selectedIds), action: "restore" })
                          .then(() => {
                            setSelectedIds(new Set());
                            void Promise.all([loadMetadata(), fetchItems(0, false)]);
                          })
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500 text-slate-950 font-bold"
                    >
                      <RotateCcw className="w-3 h-3" /> Restore ({selectedIds.size})
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void photosApi
                          .batchUpdate({ photo_ids: Array.from(selectedIds), action: "permanent_delete" })
                          .then(() => {
                            setSelectedIds(new Set());
                            void Promise.all([loadMetadata(), fetchItems(0, false)]);
                          })
                      }
                      className="px-2.5 py-1 rounded bg-rose-600 text-white font-bold"
                    >
                      Delete Forever ({selectedIds.size})
                    </button>
                  </>
                )}
                {total > 0 && !confirmEmptyTrash && (
                  <button
                    type="button"
                    onClick={() => setConfirmEmptyTrash(true)}
                    className="px-2.5 py-1 rounded border border-rose-400/50 bg-slate-950 text-rose-200 font-semibold"
                  >
                    Empty All Trash
                  </button>
                )}
                {confirmEmptyTrash && (
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        void photosApi.emptyTrash().then(() => {
                          setConfirmEmptyTrash(false);
                          setSelectedIds(new Set());
                          void Promise.all([loadMetadata(), fetchItems(0, false)]);
                        })
                      }
                      className="px-2.5 py-1 rounded bg-rose-600 text-white font-bold"
                    >
                      Confirm Empty ({total})
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmEmptyTrash(false)}
                      className="px-2 py-1 rounded bg-slate-800 text-slate-300"
                    >
                      Cancel
                    </button>
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => setViewingTrash(false)}
                  className="px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                >
                  Exit Trash
                </button>
              </div>
            </div>
          )}

          {/* Streamlined Toolbar: Filters + Active Chips | Sort + View Options + Layout */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs shrink-0">
            <div className="flex flex-wrap items-center gap-1.5 min-w-0">
              <button
                type="button"
                onClick={() => setSidebarOpen((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                  sidebarOpen
                    ? "bg-amber-500/15 border-amber-500/45 text-amber-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
                title="Toggle Media, Rating, Culling, Location & Camera Filters"
              >
                {sidebarOpen ? <PanelLeftClose className="w-3.5 h-3.5" /> : <PanelLeftOpen className="w-3.5 h-3.5" />}
                <span>Filters</span>
                {secondaryFilterCount > 0 && (
                  <span className="px-1.5 py-0.5 rounded-full bg-amber-500/25 text-amber-200 text-[10px] font-bold tabular-nums">
                    {secondaryFilterCount}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setMediaFilter((v) => (v === "photo" ? "" : "photo"))}
                title={
                  mediaFilter === "photo"
                    ? "Showing photos only — click to include videos & RAW"
                    : "Click to show photos only"
                }
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                  mediaFilter === "photo"
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <Camera className="w-3.5 h-3.5" />
                <span>{mediaFilter === "photo" ? "Photos Only" : "All Media"}</span>
              </button>

              <button
                type="button"
                onClick={() => setFavoritesOnly((v) => !v)}
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                  favoritesOnly
                    ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <Heart className={`w-3.5 h-3.5 ${favoritesOnly ? "fill-rose-400 text-rose-400" : ""}`} />
                <span>Favorites</span>
              </button>

              <button
                type="button"
                onClick={() => setOnThisDay((v) => !v)}
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                  onThisDay
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <Calendar className="w-3.5 h-3.5" />
                <span>
                  On This Day
                  {(stats?.on_this_day_count ?? 0) > 0 ? ` (${stats?.on_this_day_count})` : ""}
                </span>
              </button>

              {activeChips.map((chip) => (
                <button
                  key={chip.key}
                  type="button"
                  onClick={chip.onClear}
                  title={`Remove ${chip.label} filter`}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 border border-amber-500/35 text-amber-200 text-[11px] font-medium max-w-[160px]"
                >
                  <span className="truncate">{chip.label}</span>
                  <X className="w-3 h-3 shrink-0" />
                </button>
              ))}

              {hasAnyFilter && (
                <button
                  type="button"
                  onClick={resetFilters}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800/80 hover:bg-slate-800 text-slate-300 text-[11px]"
                >
                  Clear
                </button>
              )}
            </div>

            {/* Right-side Sort, View Popover & Layout Switcher */}
            <div className="flex flex-wrap items-center gap-1.5">
              {/* Sort By + Direction */}
              <div className="inline-flex items-center rounded-lg border border-slate-800 bg-[#0d1424] overflow-hidden">
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as PhotoSortBy)}
                  className="px-2.5 py-1.5 bg-transparent text-slate-200 focus:outline-none"
                  title="Sort Order"
                >
                  <option value="captured_at" className="bg-slate-900">Sort: Date Taken</option>
                  <option value="imported_at" className="bg-slate-900">Sort: Date Imported</option>
                  <option value="file_mtime" className="bg-slate-900">Sort: File Modified</option>
                  <option value="filename" className="bg-slate-900">Sort: Filename</option>
                  <option value="folder" className="bg-slate-900">Sort: Folder Path</option>
                  <option value="rating" className="bg-slate-900">Sort: Rating &amp; Fav</option>
                  <option value="sharpness" className="bg-slate-900">Sort: Sharpness</option>
                  <option value="file_size" className="bg-slate-900">Sort: File Size</option>
                  <option value="resolution" className="bg-slate-900">Sort: Resolution</option>
                  <option value="random" className="bg-slate-900">Sort: Shuffle</option>
                </select>
                {sortBy === "random" ? (
                  <button
                    type="button"
                    onClick={() => setRandomSeed((s) => (s * 48271) % 999983 || 17)}
                    className="px-2 py-1.5 border-l border-slate-800 text-amber-300 hover:bg-slate-800"
                    title="Reshuffle order"
                  >
                    <Shuffle className="w-3.5 h-3.5" />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setSortDir((d) => (d === "desc" ? "asc" : "desc"))}
                    className="px-2 py-1.5 border-l border-slate-800 text-slate-300 hover:bg-slate-800"
                    title={sortDir === "desc" ? "Descending (Newest/Highest First)" : "Ascending"}
                  >
                    {sortDir === "desc" ? <ArrowDown className="w-3.5 h-3.5" /> : <ArrowUp className="w-3.5 h-3.5" />}
                  </button>
                )}
              </div>

              {/* View Options Popover (Size, Group, Fit/Fill, Captions) */}
              {viewLayout === "grid" && (
                <div ref={viewPopoverRef} className="relative">
                  <button
                    type="button"
                    onClick={() => setViewPopoverOpen((v) => !v)}
                    aria-expanded={viewPopoverOpen}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                      viewPopoverOpen
                        ? "bg-amber-500/15 border-amber-500/45 text-amber-200"
                        : "bg-[#0d1424] border-slate-800 text-slate-300 hover:border-slate-700"
                    }`}
                    title="Grid size, grouping, crop ratio & captions"
                  >
                    <SlidersHorizontal className="w-3.5 h-3.5" />
                    <span>View</span>
                  </button>

                  {viewPopoverOpen && (
                    <div className="absolute right-0 mt-1.5 w-64 rounded-xl border border-slate-700 bg-[#0d1424] shadow-2xl p-3.5 space-y-3 z-40">
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="font-medium text-slate-300">Grid Density</span>
                          <span className="font-mono text-amber-300">{densityCols} cols</span>
                        </div>
                        <input
                          type="range"
                          min={2}
                          max={10}
                          value={densityCols}
                          onChange={(e) => setDensityCols(Number(e.target.value))}
                          className="w-full accent-amber-400 cursor-pointer"
                        />
                      </div>

                      <div className="space-y-1">
                        <span className="block text-[11px] font-medium text-slate-300">Group By</span>
                        <select
                          value={groupBy}
                          onChange={(e) => setGroupBy(e.target.value as PhotoGroupBy)}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:border-amber-400"
                        >
                          <option value="none">No Grouping</option>
                          <option value="month">Month</option>
                          <option value="day">Day</option>
                          <option value="folder">Folder</option>
                        </select>
                      </div>

                      <div className="space-y-1">
                        <span className="block text-[11px] font-medium text-slate-300">Thumbnail Aspect</span>
                        <div className="grid grid-cols-2 gap-1 bg-slate-950 p-0.5 rounded-lg border border-slate-800">
                          <button
                            type="button"
                            onClick={() => setAspectMode("cover")}
                            className={`inline-flex items-center justify-center gap-1 py-1 rounded-md text-[11px] font-semibold transition ${
                              aspectMode === "cover"
                                ? "bg-amber-500/20 text-amber-200"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            <Maximize2 className="w-3 h-3" /> Fill
                          </button>
                          <button
                            type="button"
                            onClick={() => setAspectMode("contain")}
                            className={`inline-flex items-center justify-center gap-1 py-1 rounded-md text-[11px] font-semibold transition ${
                              aspectMode === "contain"
                                ? "bg-amber-500/20 text-amber-200"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            <Minimize2 className="w-3 h-3" /> Fit
                          </button>
                        </div>
                      </div>

                      <div className="space-y-1">
                        <span className="block text-[11px] font-medium text-slate-300">Tile Captions</span>
                        <div className="grid grid-cols-2 gap-1 bg-slate-950 p-0.5 rounded-lg border border-slate-800">
                          <button
                            type="button"
                            onClick={() => setCaptionMode("hover")}
                            className={`py-1 rounded-md text-[11px] font-semibold transition ${
                              captionMode === "hover"
                                ? "bg-amber-500/20 text-amber-200"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            On Hover
                          </button>
                          <button
                            type="button"
                            onClick={() => setCaptionMode("always")}
                            className={`py-1 rounded-md text-[11px] font-semibold transition ${
                              captionMode === "always"
                                ? "bg-amber-500/20 text-amber-200"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            Always
                          </button>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* View Mode Switcher: Grid / Filmstrip Loupe / Metadata Table */}
              <div className="inline-flex items-center rounded-lg border border-slate-800 bg-[#0d1424] p-0.5">
                {[
                  { id: "grid" as PhotoViewLayout, label: "Grid", icon: <LayoutGrid className="w-3.5 h-3.5" /> },
                  { id: "loupe" as PhotoViewLayout, label: "Loupe", icon: <Film className="w-3.5 h-3.5" /> },
                  { id: "table" as PhotoViewLayout, label: "Table", icon: <Table2 className="w-3.5 h-3.5" /> },
                ].map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setViewLayout(m.id)}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md font-semibold transition ${
                      viewLayout === m.id
                        ? "bg-amber-500/25 text-amber-200"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {m.icon}
                    <span className="hidden xl:inline">{m.label}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Random Person / Place Spotlight */}
          {spotlight &&
            !spotlightDismissed &&
            !viewingTrash &&
            personId == null &&
            !locationFilter &&
            albumId == null && (
              <PhotoSpotlightBanner
                spotlight={spotlight}
                shuffling={spotlightShuffling}
                onOpenPhoto={(photo) => {
                  const found = items.find((i) => i.id === photo.id);
                  if (found) {
                    setSpotlightLightboxItem(null);
                    setLightboxId(found.id);
                  } else {
                    setLightboxId(null);
                    setSpotlightLightboxItem(photo);
                  }
                }}
                onApplyFilter={(sp) => {
                  resetFilters();
                  if (sp.kind === "person" && sp.personId != null) {
                    setPersonId(sp.personId);
                    setPersonName(sp.title);
                  } else if (sp.kind === "place" && sp.locationLabel) {
                    setLocationFilter(sp.locationLabel);
                  }
                }}
                onCast={(sp) => {
                  setCastModal({
                    open: true,
                    photoIds: [],
                    label: sp.title,
                    initialFilter: {
                      person_id: sp.personId ?? null,
                      person_name: sp.kind === "person" ? sp.title : undefined,
                      location_label: sp.locationLabel || undefined,
                    },
                  });
                }}
                onShuffle={() => void pickRandomSpotlight(spotlight.key)}
                onDismiss={() => setSpotlightDismissed(true)}
              />
            )}

          {/* Multi-Select Batch Action Bar */}
          {selectedIds.size > 0 && !viewingTrash && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs shrink-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 font-bold text-rose-200">
                  <CheckSquare className="w-3.5 h-3.5" />
                  {selectedIds.size} selected
                </span>
                <button
                  type="button"
                  onClick={() => handleSelectBatch(items.map((it) => it.id), true)}
                  className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200 hover:border-amber-400"
                >
                  Select All Loaded ({items.length})
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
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
                  onClick={() =>
                    setCastModal({
                      open: true,
                      photoIds: Array.from(selectedIds),
                      label: `Selected (${selectedIds.size})`,
                    })
                  }
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/25 border border-cyan-400/50 text-cyan-100 font-semibold"
                >
                  <Tv className="w-3 h-3" /> Cast
                </button>

                <button
                  type="button"
                  onClick={() => setRepairModalOpen(true)}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/25 border border-amber-400/50 text-amber-100 font-semibold"
                >
                  <CalendarClock className="w-3 h-3" /> Fix Dates / Location
                </button>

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
                  onClick={() => {
                    setSelectedIds(new Set());
                    lastSelectedIdxRef.current = null;
                  }}
                  className="text-slate-400 hover:text-white px-1"
                >
                  None
                </button>
              </div>
            </div>
          )}

          {/* Main Workspace Area: Collapsible Folder/Facet Sidebar + Active View Mode */}
          <div className="flex gap-3 flex-1 min-h-0">
            {sidebarOpen && (
              <PhotoFolderSidebar
                facets={facets}
                totalActive={stats?.total_items ?? total}
                mediaFilter={mediaFilter}
                minRating={minRating}
                activeFlag={flagFilter}
                hideRejects={hideRejects}
                cameraFilter={cameraFilter}
                locationFilter={locationFilter}
                personId={personId}
                sceneFilter={sceneFilter}
                noGpsOnly={noGpsOnly}
                noCameraExif={noCameraExif}
                viewingTrash={viewingTrash}
                hasAnyFilter={hasAnyFilter}
                onSelectMedia={setMediaFilter}
                onSelectMinRating={setMinRating}
                onSelectFlag={setFlagFilter}
                onToggleHideRejects={() => setHideRejects((v) => !v)}
                onSelectCamera={setCameraFilter}
                onSelectLocation={setLocationFilter}
                onSelectPerson={(id, name) => {
                  setPersonId(id);
                  setPersonName(name || "");
                }}
                onSelectScene={setSceneFilter}
                onToggleNoGps={() => setNoGpsOnly((v) => !v)}
                onToggleNoCameraExif={() => setNoCameraExif((v) => !v)}
                onToggleTrash={(open) => {
                  setViewingTrash(open);
                  setSelectedIds(new Set());
                }}
                onResetFilters={resetFilters}
              />
            )}

            {loading ? (
              <div className="flex-1 flex items-center justify-center text-sm text-slate-400 rounded-xl border border-slate-800/80 bg-[#080d18]">
                Loading Darkroom vault...
              </div>
            ) : viewLayout === "loupe" ? (
              <PhotoFilmstripLoupeView
                items={items}
                total={total}
                hasMore={hasMore}
                loadingMore={loadingMore}
                selectedIds={selectedIds}
                onSelectItem={handleSelectItem}
                onUpdated={handleItemUpdated}
                onTrashed={(id) => {
                  setItems((prev) => prev.filter((x) => x.id !== id));
                  void loadMetadata();
                }}
                onOpenLightbox={(id) => setLightboxId(id)}
                onOpenStudio={(it) => {
                  setStudioItem(it);
                  onNavigateHash("#/photos/studio");
                }}
                onOpenAiLab={(it) => {
                  setAiLabItem(it);
                  onNavigateHash("#/photos/ai-lab");
                }}
                onLoadMore={() => void fetchItems(windowOffset + items.length, true)}
              />
            ) : viewLayout === "table" ? (
              <PhotoMetadataTableView
                items={items}
                total={total}
                hasMore={hasMore}
                loadingMore={loadingMore}
                selectedIds={selectedIds}
                sortBy={sortBy}
                sortDir={sortDir}
                onSortHeader={(field) => {
                  if (sortBy === field) {
                    setSortDir((d) => (d === "desc" ? "asc" : "desc"));
                  } else {
                    setSortBy(field);
                    setSortDir("desc");
                  }
                }}
                onSelectItem={handleSelectItem}
                onOpenLightbox={(id) => setLightboxId(id)}
                onUpdated={handleItemUpdated}
                onLoadMore={() => void fetchItems(windowOffset + items.length, true)}
              />
            ) : (
              <VirtualizedPhotoGrid
                items={items}
                total={total}
                hasMore={hasMore}
                loadingMore={loadingMore}
                hasPrev={windowOffset > 0}
                loadingPrev={loadingPrev}
                selectedIds={selectedIds}
                timelineBuckets={buckets}
                activeYearMonth={visibleYearMonth}
                densityCols={densityCols}
                aspectMode={aspectMode}
                groupBy={groupBy}
                captionMode={captionMode}
                scrollResetToken={scrollResetToken}
                prependDelta={prependDelta}
                onSelectYearMonth={(ym) => {
                  if (!ym) {
                    setJumpYearMonth("");
                    setVisibleYearMonth("");
                    setScrollResetToken((t) => t + 1);
                    return;
                  }
                  if (sortBy !== "captured_at") setSortBy("captured_at");
                  setJumpYearMonth(ym);
                  setVisibleYearMonth(ym);
                  setScrollResetToken((t) => t + 1);
                }}
                onVisibleYearMonthChange={setVisibleYearMonth}
                onSelectItem={handleSelectItem}
                onSelectBatch={handleSelectBatch}
                onOpenLightbox={(id) => setLightboxId(id)}
                onToggleFavorite={(it) => void handleToggleFav(it)}
                onLoadMore={() => void fetchItems(windowOffset + items.length, true)}
                onLoadPrev={() => void loadPrevItems()}
              />
            )}
          </div>
        </>
      )}

      {tab === "photos_explore" && (
        <PhotoExploreView
          facets={facets}
          onOpenInTimeline={(f) => {
            skipNextSpotlightRef.current = true;
            resetFilters();
            if (f.person_id != null) {
              setPersonId(f.person_id);
              setPersonName(f.person_name || "");
            }
            if (f.location_label) setLocationFilter(f.location_label);
            if (f.scene) setSceneFilter(f.scene);
            if (f.tag) setTagFilter(f.tag);
            if (f.date_from) setDateFrom(f.date_from);
            if (f.date_to) setDateTo(f.date_to);
            if (f.q) setSearchQ(f.q);
            if (f.favorites_only) setFavoritesOnly(true);
            onNavigateHash("#/photos/timeline");
          }}
          onCastPreset={(preset, label) =>
            setCastModal({
              open: true,
              photoIds: [],
              label,
              initialFilter: preset,
            })
          }
          onMetadataChanged={() => void loadMetadata()}
        />
      )}

      {tab === "photos_albums" && (
        <PhotoAlbumsFoldersView
          stats={stats}
          albums={albums}
          folders={folders}
          onRefreshMeta={() => void loadMetadata()}
          onOpenFilterInTimeline={(f) => {
            skipNextSpotlightRef.current = true;
            resetFilters();
            if (f.album_id !== undefined) setAlbumId(f.album_id ?? null);
            if (f.folder !== undefined) setFolderFilter(f.folder ?? null);
            if (f.favorites_only) setFavoritesOnly(true);
            if (f.on_this_day) setOnThisDay(true);
            if (f.has_edits) setHasEditsOnly(true);
            if (f.creations_only) setCreationsOnly(true);
            if (f.media_type) setMediaFilter(f.media_type);
            if (f.trashed) setViewingTrash(true);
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
          onOpenLightbox={(id) => void openPhotoInLightbox(id)}
          refreshToken={cullRefreshToken}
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

      {/* Bulk Date & Location Repair Modal */}
      {repairModalOpen && selectedIds.size > 0 && (
        <PhotoDateRepairModal
          photoIds={Array.from(selectedIds)}
          onClose={() => setRepairModalOpen(false)}
          onRepaired={(msg) => {
            setScanNotice(msg);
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
          onClose={() => {
            setLightboxId(null);
            setSpotlightLightboxItem(null);
          }}
          onPrev={() => setLightboxId(items[lightboxIndex - 1].id)}
          onNext={() => setLightboxId(items[lightboxIndex + 1].id)}
          onUpdated={handleItemUpdated}
          onTrashed={(id) => {
            setItems((prev) => prev.filter((x) => x.id !== id));
            setLightboxId(null);
            setSpotlightLightboxItem(null);
            setCullRefreshToken((prev) => prev + 1);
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
          onCastPhoto={(it) => {
            setCastModal({
              open: true,
              photoIds: [it.id],
              label: it.location_label || it.filename,
            });
          }}
          onFilterByPerson={(pid, pname) => {
            resetFilters();
            setPersonId(pid);
            setPersonName(pname);
            onNavigateHash("#/photos/timeline");
          }}
        />
      )}

      {/* TV Cast Modal */}
      {castModal.open && (
        <PhotoCastModal
          albums={albums}
          initialPhotoIds={castModal.photoIds}
          initialSourceLabel={castModal.label}
          initialFilter={castModal.initialFilter}
          onCastStarted={(sess) => setCastSession(sess.active ? sess : null)}
          onClose={() => setCastModal({ open: false, photoIds: [] })}
        />
      )}
    </div>
  );
};
