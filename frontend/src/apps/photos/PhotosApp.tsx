import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Calendar,
  CalendarClock,
  Camera,
  CheckSquare,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FolderPlus,
  Heart,
  LayoutGrid,
  Layers,
  Maximize2,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  RefreshCw,
  ScanSearch,
  Search,
  Settings,
  Shuffle,
  Sliders,
  SlidersHorizontal,
  Sparkles,
  Square,
  Table2,
  Trash2,
  Tv,
  Upload,
  Wrench,
  X,
} from "lucide-react";
import { coreApi } from "../../core/api";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import type { AppShellProps, BackgroundJobRuntimeStatus } from "../../core/types";
import { photosApi, photoThumbUrl } from "./api";
import { PhotoAlbumsFoldersView } from "./components/PhotoAlbumsFoldersView";
import { PhotoCastModal } from "./components/PhotoCastModal";
import { PhotoCullDuplicatesView, type CleanupSubTab } from "./components/PhotoCullDuplicatesView";
import { PhotoDateRepairModal } from "./components/PhotoDateRepairModal";
import { PhotoEditModal, type EditModalMode } from "./components/PhotoEditModal";
import { PhotoExploreView } from "./components/PhotoExploreView";
import { PhotoFolderSidebar } from "./components/PhotoFolderSidebar";
import { PhotoImportModal } from "./components/PhotoImportModal";
import { PhotoLightboxModal } from "./components/PhotoLightboxModal";
import { PhotoMemoriesStrip } from "./components/PhotoMemoriesStrip";
import { PhotoMemorySlideshowModal } from "./components/PhotoMemorySlideshowModal";
import { PhotoMetadataTableView } from "./components/PhotoMetadataTableView";
import { PhotoSimilarDrawer } from "./components/PhotoSimilarDrawer";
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
  PhotoMemoryCard,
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

const SHORT_MONTHS: Record<string, string> = {
  "01": "Jan",
  "02": "Feb",
  "03": "Mar",
  "04": "Apr",
  "05": "May",
  "06": "Jun",
  "07": "Jul",
  "08": "Aug",
  "09": "Sep",
  "10": "Oct",
  "11": "Nov",
  "12": "Dec",
};

function formatYearMonthLabel(ym: string): string {
  const parts = (ym || "").split("-");
  if (parts.length !== 2) return ym;
  const mon = SHORT_MONTHS[parts[1]] || parts[1];
  return `${mon} ${parts[0]}`;
}

export const PhotosApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [stats, setStats] = useState<PhotoLibraryStats | null>(null);
  const [albums, setAlbums] = useState<PhotoAlbum[]>([]);
  const [folders, setFolders] = useState<PhotoFolderNode[]>([]);
  const [buckets, setBuckets] = useState<TimelineBucket[]>([]);
  const [bucketsLoaded, setBucketsLoaded] = useState(false);
  const [facets, setFacets] = useState<PhotoFacetsResponse | null>(null);
  const prevTabRef = useRef<string>(activeTab || "photos_timeline");
  const initialRandomJumpDoneRef = useRef(false);
  const skipNextRandomJumpRef = useRef(false);
  const lastRandomYmRef = useRef("");
  const [memories, setMemories] = useState<PhotoMemoryCard[]>([]);
  const [memoriesHidden, setMemoriesHidden] = useState<boolean>(
    () => readPref<string>("darkroom_memories_hidden", "0") === "1"
  );
  const [activeMemory, setActiveMemory] = useState<PhotoMemoryCard | null>(null);
  const [adHocLightboxItem, setAdHocLightboxItem] = useState<PhotoItem | null>(null);
  const [syncJob, setSyncJob] = useState<BackgroundJobRuntimeStatus | null>(null);

  const [exploreNav, setExploreNav] = useState<{
    subTab: "people" | "places" | "subjects";
    placesMode: "map" | "cards";
  }>({ subTab: "people", placesMode: "map" });
  const [cleanupSubTab, setCleanupSubTab] = useState<CleanupSubTab>("bursts");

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

  // Sorting & Viewing Controls (persisted)
  const [sortBy, setSortBy] = useState<PhotoSortBy>(() =>
    readPref<PhotoSortBy>("darkroom_sort_by", "captured_at")
  );
  const [sortDir, setSortDir] = useState<PhotoSortDir>(() =>
    readPref<PhotoSortDir>("darkroom_sort_dir", "desc")
  );
  const [randomSeed, setRandomSeed] = useState<number>(() => Math.floor(Math.random() * 99991) + 1);
  const [viewLayout, setViewLayout] = useState<PhotoViewLayout>(() =>
    readPref<string>("darkroom_view_layout", "grid") === "table" ? "table" : "grid"
  );
  const [densityCols, setDensityCols] = useState<number>(() => {
    const n = Number(readPref("darkroom_density_cols", "5"));
    return Number.isFinite(n) && n >= 2 && n <= 10 ? n : 5;
  });
  const [aspectMode, setAspectMode] = useState<PhotoAspectMode>(() => {
    const v = readPref<string>("darkroom_aspect_mode_v2", "justified");
    return v === "cover" || v === "contain" || v === "justified" ? v : "justified";
  });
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
  const [toolsOpen, setToolsOpen] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);
  const [searchFocused, setSearchFocused] = useState(false);
  const searchRef = useRef<HTMLDivElement | null>(null);

  // Interactive Selection, Lightbox, Date Repair, Unified Edit & Import Modals
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const lastSelectedIdxRef = useRef<number | null>(null);
  const [lightboxId, setLightboxId] = useState<number | null>(null);
  const [cullRefreshToken, setCullRefreshToken] = useState(0);
  const [repairModalOpen, setRepairModalOpen] = useState(false);
  const [editModal, setEditModal] = useState<{
    open: boolean;
    mode: EditModalMode;
    item: PhotoItem | null;
  }>({ open: false, mode: "adjust", item: null });
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [similarAnchorItem, setSimilarAnchorItem] = useState<PhotoItem | null>(null);
  const [batchAlbumId, setBatchAlbumId] = useState<string>("");
  const [castModal, setCastModal] = useState<{
    open: boolean;
    photoIds: number[];
    label?: string;
    initialSource?: string;
    initialFilter?: CastFilterPreset | null;
  }>({
    open: false,
    photoIds: [],
  });
  const [castSession, setCastSession] = useState<TvCastSessionState | null>(null);
  const [semanticMode, setSemanticMode] = useState(false);
  const [semanticBusy, setSemanticBusy] = useState(false);
  const [semanticResults, setSemanticResults] = useState<Array<{ item: PhotoItem; match_pct: number; reasons: string[] }> | null>(null);
  const [semanticMeta, setSemanticMeta] = useState<{ visual_ready: boolean; indexed: number; total: number } | null>(null);

  const runSemanticSearch = async (rawQuery?: string) => {
    const q = (rawQuery ?? searchQ).trim();
    if (!q) {
      setSemanticResults(null);
      return;
    }
    setSemanticBusy(true);
    try {
      const res = await photosApi.semanticSearch(q, 48);
      setSemanticResults(res.results || []);
      setSemanticMeta({ visual_ready: res.visual_ready, indexed: res.indexed, total: res.total });
    } catch {
      setSemanticResults([]);
    } finally {
      setSemanticBusy(false);
    }
  };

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
  useEffect(() => writePref("darkroom_aspect_mode_v2", aspectMode), [aspectMode]);
  useEffect(() => writePref("darkroom_group_by", groupBy), [groupBy]);
  useEffect(() => writePref("darkroom_caption_mode", captionMode), [captionMode]);
  useEffect(() => writePref("darkroom_sidebar_open", sidebarOpen ? "1" : "0"), [sidebarOpen]);
  useEffect(() => writePref("darkroom_memories_hidden", memoriesHidden ? "1" : "0"), [memoriesHidden]);

  useEffect(() => {
    if (!viewPopoverOpen && !toolsOpen && !searchFocused) return;
    const onDocDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (viewPopoverOpen && viewPopoverRef.current && !viewPopoverRef.current.contains(target)) {
        setViewPopoverOpen(false);
      }
      if (toolsOpen && toolsRef.current && !toolsRef.current.contains(target)) {
        setToolsOpen(false);
      }
      if (searchFocused && searchRef.current && !searchRef.current.contains(target)) {
        setSearchFocused(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setViewPopoverOpen(false);
        setToolsOpen(false);
        setSearchFocused(false);
      }
    };
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [viewPopoverOpen, toolsOpen, searchFocused]);

  // Sync URL query params and legacy hash shortcuts (#/photos/map, #/photos/import, #/photos/studio, #/photos/ai-lab)
  useEffect(() => {
    let cancelled = false;
    const clean = (hash || "").split("?")[0].trim().toLowerCase().replace(/\/+$/, "");
    if (clean === "#/photos/map") {
      setExploreNav({ subTab: "places", placesMode: "map" });
    } else if (clean === "#/photos/import") {
      setImportModalOpen(true);
    } else if (clean === "#/photos/studio") {
      setEditModal((prev) => ({ open: true, mode: "adjust", item: prev.item }));
    } else if (clean === "#/photos/ai-lab") {
      setEditModal((prev) => ({ open: true, mode: "ai-lab", item: prev.item }));
    }

    const qIdx = (hash || "").indexOf("?");
    if (qIdx < 0) return;
    const sp = new URLSearchParams(hash.slice(qIdx + 1));
    if (sp.get("on_this_day") === "1") setOnThisDay(true);
    const openId = Number(sp.get("id") || 0);
    const ymParam = (sp.get("ym") || "").trim();
    if (openId > 0) {
      skipNextRandomJumpRef.current = true;
      setSearchQ("");
      setAlbumId(null);
      setPersonId(null);
      setPersonName("");
      setFolderFilter(null);
      setFavoritesOnly(false);
      setMediaFilter("");
      setHasEditsOnly(false);
      setCreationsOnly(false);
      setMinRating(0);
      setFlagFilter("");
      setLocationFilter("");
      setCameraFilter("");
      setSortBy("captured_at");
      if (sp.get("on_this_day") !== "1") setOnThisDay(false);
      if (/^\d{4}-\d{2}$/.test(ymParam)) {
        setJumpYearMonth(ymParam);
        setVisibleYearMonth(ymParam);
        setScrollResetToken((t) => t + 1);
      }
      setLightboxId(openId);
      photosApi
        .getItem(openId)
        .then((fetched) => {
          if (cancelled) return;
          setAdHocLightboxItem(fetched);
          const itemYm = (fetched.captured_at || "").slice(0, 7);
          if (/^\d{4}-\d{2}$/.test(itemYm) && itemYm !== ymParam) {
            setJumpYearMonth(itemYm);
            setVisibleYearMonth(itemYm);
            setScrollResetToken((t) => t + 1);
          }
        })
        .catch(() => {});
    } else if (/^\d{4}-\d{2}$/.test(ymParam)) {
      skipNextRandomJumpRef.current = true;
      setSortBy("captured_at");
      setJumpYearMonth(ymParam);
      setVisibleYearMonth(ymParam);
      setScrollResetToken((t) => t + 1);
    }
    const sub = sp.get("sub");
    if (clean === "#/photos/cull" && (sub === "bursts" || sub === "blurry" || sub === "docs" || sub === "trash")) {
      setCleanupSubTab(sub);
    }
    return () => {
      cancelled = true;
    };
  }, [hash]);

  const loadSyncStatus = useCallback(() => {
    coreApi
      .getSystemJobs()
      .then((res) => {
        const job = (res.jobs || []).find((j) => j.id === "photos_library_scan") ?? null;
        setSyncJob(job);
      })
      .catch(() => {});
  }, []);

  const loadMetadata = useCallback(async () => {
    try {
      const [st, albs, flds, bkts, fct, memRes] = await Promise.all([
        photosApi.getStatus(),
        photosApi.listAlbums(),
        photosApi.getFolders(),
        photosApi.getTimelineBuckets({
          media_type: mediaFilter || undefined,
          favorites_only: favoritesOnly,
        }),
        photosApi.getFacets(),
        photosApi.getMemories(6).catch(() => ({ memories: [] })),
      ]);
      setStats(st);
      setAlbums(albs);
      setFolders(flds);
      setBuckets(bkts);
      setFacets(fct);
      setMemories(memRes.memories || []);
      loadSyncStatus();
    } catch {
      // non-fatal
    } finally {
      setBucketsLoaded(true);
    }
  }, [mediaFilter, favoritesOnly, loadSyncStatus]);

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
      trashed: false,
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
      noCameraExif
  );

  const tab = (activeTab || "photos_timeline") as PhotosTab;

  const hasUrlTarget = useMemo(() => {
    const qIdx = (hash || "").indexOf("?");
    if (qIdx < 0) return false;
    const sp = new URLSearchParams(hash.slice(qIdx + 1));
    return Boolean(sp.get("id") || sp.get("ym") || sp.get("on_this_day") === "1");
  }, [hash]);

  const pickRandomTimelineMonth = useCallback(
    (excludeYm?: string) => {
      const nonEmpty = buckets.filter((b) => b.count > 0);
      if (nonEmpty.length === 0) return;
      const rich = nonEmpty.filter((b) => b.count >= 8);
      const basePool = rich.length >= 2 ? rich : nonEmpty;
      const filtered = excludeYm ? basePool.filter((b) => b.year_month !== excludeYm) : basePool;
      const pool = filtered.length > 0 ? filtered : basePool;
      const chosen = pool[Math.floor(Math.random() * pool.length)];
      if (!chosen) return;
      lastRandomYmRef.current = chosen.year_month;
      if (sortBy !== "captured_at") setSortBy("captured_at");
      setJumpYearMonth(chosen.year_month);
      setVisibleYearMonth(chosen.year_month);
      setScrollResetToken((t) => t + 1);
    },
    [buckets, sortBy]
  );

  useEffect(() => {
    const prevTab = prevTabRef.current;
    prevTabRef.current = tab;
    if (!bucketsLoaded) return;

    if (!initialRandomJumpDoneRef.current) {
      initialRandomJumpDoneRef.current = true;
      if (
        tab === "photos_timeline" &&
        !hasAnyFilter &&
        !hasUrlTarget &&
        sortBy === "captured_at" &&
        buckets.length > 1
      ) {
        pickRandomTimelineMonth();
      }
      return;
    }

    if (tab === "photos_timeline" && prevTab !== "photos_timeline") {
      if (skipNextRandomJumpRef.current) {
        skipNextRandomJumpRef.current = false;
        return;
      }
      if (!hasAnyFilter && sortBy === "captured_at" && buckets.length > 1) {
        pickRandomTimelineMonth(lastRandomYmRef.current);
      }
    }
  }, [
    bucketsLoaded,
    tab,
    buckets,
    hasAnyFilter,
    hasUrlTarget,
    sortBy,
    pickRandomTimelineMonth,
  ]);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  const waitingForInitialRandomJump =
    !bucketsLoaded ||
    (!initialRandomJumpDoneRef.current &&
      tab === "photos_timeline" &&
      !hasAnyFilter &&
      !hasUrlTarget &&
      sortBy === "captured_at" &&
      buckets.length > 1);

  useEffect(() => {
    if (waitingForInitialRandomJump) return;
    void fetchItems(0, false);
  }, [fetchItems, waitingForInitialRandomJump]);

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
      if (editModal.item) {
        photosApi
          .getItem(editModal.item.id)
          .catch(() => setEditModal((prev) => ({ ...prev, item: null })));
      }
    },
    [loadMetadata, fetchItems, lightboxId, editModal.item]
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
    setMemories((prev) =>
      prev.map((mem) => ({
        ...mem,
        items: mem.items.map((it) => (it.id === updated.id ? updated : it)),
      }))
    );
    if (adHocLightboxItem?.id === updated.id) setAdHocLightboxItem(updated);
    if (editModal.item?.id === updated.id) {
      setEditModal((prev) => ({ ...prev, item: updated }));
    }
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
    lightboxIndex >= 0 ? items[lightboxIndex] : adHocLightboxItem;

  const openPhotoInLightbox = useCallback(
    async (id: number) => {
      const found = items.find((i) => i.id === id);
      if (found) {
        setAdHocLightboxItem(null);
        setLightboxId(found.id);
        return;
      }
      try {
        const fetched = await photosApi.getItem(id);
        setLightboxId(null);
        setAdHocLightboxItem(fetched);
      } catch {
        setLightboxId(id);
      }
    },
    [items]
  );

  const openEditModalFor = (item: PhotoItem | null, mode: EditModalMode) => {
    const fallbackItem = item || items.find((i) => i.media_type !== "video") || null;
    setEditModal({ open: true, mode, item: fallbackItem });
  };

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
  ]);

  type SmartSuggestion = {
    key: string;
    kind: string;
    label: string;
    meta?: string;
    apply: () => void;
  };

  const smartSuggestions = useMemo<SmartSuggestion[]>(() => {
    const q = searchQ.trim().toLowerCase();
    const all: SmartSuggestion[] = [];

    for (const p of facets?.people || []) {
      all.push({
        key: `ppl-${p.value}`,
        kind: "Person",
        label: p.label,
        meta: `${p.count}`,
        apply: () => {
          setPersonId(Number(p.value));
          setPersonName(p.label);
        },
      });
    }
    for (const loc of facets?.locations || []) {
      if (loc.value === "__unknown__") continue;
      all.push({
        key: `loc-${loc.value}`,
        kind: "Place",
        label: loc.label,
        meta: `${loc.count}`,
        apply: () => setLocationFilter(loc.value),
      });
    }
    for (const sc of facets?.scenes || []) {
      all.push({
        key: `scn-${sc.value}`,
        kind: "Scene",
        label: sc.label,
        meta: `${sc.count}`,
        apply: () => setSceneFilter(sc.value),
      });
    }
    for (const cam of facets?.cameras || []) {
      all.push({
        key: `cam-${cam.value}`,
        kind: "Camera",
        label: cam.label,
        meta: `${cam.count}`,
        apply: () => setCameraFilter(cam.value),
      });
    }
    const years = Array.from(new Set(buckets.map((b) => b.year).filter(Boolean))).sort().reverse();
    for (const yr of years.slice(0, 8)) {
      all.push({
        key: `yr-${yr}`,
        kind: "Year",
        label: yr,
        apply: () => {
          setDateFrom(`${yr}-01-01`);
          setDateTo(`${yr}-12-31`);
        },
      });
    }
    all.push(
      { key: "bi-fav", kind: "Quick", label: "Favorites", apply: () => setFavoritesOnly(true) },
      { key: "bi-otd", kind: "Quick", label: "On This Day", apply: () => setOnThisDay(true) },
      { key: "bi-vid", kind: "Quick", label: "Videos", apply: () => setMediaFilter("video") },
      { key: "bi-raw", kind: "Quick", label: "Camera RAW", apply: () => setMediaFilter("raw") }
    );

    if (!q) {
      return all.slice(0, 8);
    }
    return all
      .filter((s) => s.label.toLowerCase().includes(q) || s.kind.toLowerCase().includes(q))
      .slice(0, 8);
  }, [searchQ, facets, buckets]);

  const pctDone =
    scanProgress && scanProgress.total_candidates > 0
      ? Math.min(100, Math.round((scanProgress.processed / scanProgress.total_candidates) * 100))
      : 0;

  const syncIntervalMin = syncJob ? Math.max(1, Math.round(syncJob.effective_interval_sec / 60)) : 10;
  const syncTitle = syncJob
    ? `${syncJob.name} (${syncJob.state_label})${
        syncJob.last_summary ? `\nLast: ${syncJob.last_summary}` : ""
      }${syncJob.last_run_at ? `\nAt: ${syncJob.last_run_at}` : ""}\nClick to scan now`
    : "Update Vault Now";

  return (
    <div className="flex flex-col h-[calc(100vh-2rem)] min-h-[600px] px-4 py-2.5 gap-2.5 max-w-[1720px] mx-auto w-full">
      {/* Slim Sticky Utility Header */}
      <header className="sticky top-0 z-20 rounded-xl border border-slate-800 bg-[#0d1424]/95 backdrop-blur-md px-3 py-2 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        {/* Left: Smart Search Bar with Autocomplete Chips */}
        <div ref={searchRef} className="relative flex-1 min-w-[220px] max-w-md text-xs">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={searchQ}
            onFocus={() => setSearchFocused(true)}
            onChange={(e) => {
              setSearchQ(e.target.value);
              setSearchFocused(true);
              if (tab !== "photos_timeline") onNavigateHash("#/photos/timeline");
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                setSearchFocused(false);
                if (semanticMode) void runSemanticSearch();
              }
            }}
            placeholder={semanticMode ? 'Visual AI: "sunset at beach", "birthday cake"...' : "Search people, places, cameras, scenes, OCR..."}
            className="w-full pl-8 pr-24 py-1.5 rounded-lg bg-slate-950/90 border border-slate-700/90 text-slate-100 focus:outline-none focus:border-amber-400"
          />
          <button
            type="button"
            onClick={() => {
              const next = !semanticMode;
              setSemanticMode(next);
              if (!next) setSemanticResults(null);
              else if (searchQ.trim()) void runSemanticSearch(searchQ);
            }}
            title="Toggle local SigLIP Visual AI search (0 VRAM CPU text search)"
            className={`absolute right-7 top-1/2 -translate-y-1/2 px-1.5 py-0.5 rounded text-[9.5px] font-bold uppercase border transition ${
              semanticMode
                ? "bg-violet-500/25 border-violet-400/50 text-violet-200"
                : "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200"
            }`}
          >
            {semanticMode ? "AI" : "Txt"}
          </button>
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

          {searchFocused && smartSuggestions.length > 0 && (
            <div className="absolute left-0 right-0 mt-1.5 rounded-xl border border-slate-700 bg-[#0d1424] shadow-2xl p-1.5 z-40 max-h-72 overflow-y-auto space-y-0.5">
              <div className="px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                {searchQ.trim() ? "Filter Suggestions" : "Quick Filters & Top People / Places"}
              </div>
              {smartSuggestions.map((sg) => (
                <button
                  key={sg.key}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    sg.apply();
                    setSearchQ("");
                    setSearchFocused(false);
                    if (tab !== "photos_timeline") {
                      skipNextRandomJumpRef.current = true;
                      onNavigateHash("#/photos/timeline");
                    }
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-left hover:bg-slate-800/80 transition"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[9.5px] font-bold uppercase text-amber-300 shrink-0">
                      {sg.kind}
                    </span>
                    <span className="text-slate-100 font-medium truncate">{sg.label}</span>
                  </div>
                  {sg.meta && (
                    <span className="text-[10px] text-slate-400 tabular-nums shrink-0">{sg.meta}</span>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Right: Compact Library Stats + Live Auto-Sync Pill + Cast TV + Tools Menu */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span
            title={`${stats?.active_root || "Vault"}\n${stats?.raw_count ?? 0} RAW · ${stats?.video_count ?? 0} videos`}
            className="hidden xl:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] text-slate-300 tabular-nums"
          >
            <strong className="text-slate-100">
              {hasAnyFilter && stats?.total_items != null && total !== stats.total_items
                ? `${total.toLocaleString()} / ${stats.total_items.toLocaleString()}`
                : `${(stats?.total_items ?? total).toLocaleString()}`}
            </strong>
            <span className="text-slate-500">·</span>
            <span>{stats?.favorite_count ?? 0} favs</span>
          </span>

          <button
            type="button"
            onClick={() => void handleScan()}
            disabled={scanning}
            title={syncTitle}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition disabled:opacity-70 ${
              scanning || syncJob?.running
                ? "bg-amber-500/15 border-amber-500/45 text-amber-200"
                : syncJob?.enabled
                ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200 hover:border-emerald-400/60"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:border-amber-500/45"
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                scanning || syncJob?.running
                  ? "bg-amber-400 animate-ping"
                  : syncJob?.enabled
                  ? "bg-emerald-400"
                  : "bg-slate-500"
              }`}
            />
            <span className="tabular-nums">
              {scanning || syncJob?.running
                ? "Syncing..."
                : syncJob?.enabled
                ? `Auto-Sync · ${syncIntervalMin}m`
                : "Sync Paused"}
            </span>
          </button>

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
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
              castSession?.active
                ? "bg-cyan-500/15 border-cyan-500/45 text-cyan-200"
                : "border-slate-700 bg-slate-900 hover:border-cyan-500/45 text-slate-200"
            }`}
          >
            <Tv className="w-3.5 h-3.5 text-cyan-400" />
            <span>{castSession?.active ? "Casting" : "Cast TV"}</span>
          </button>

          <div ref={toolsRef} className="relative">
            <button
              type="button"
              onClick={() => setToolsOpen((v) => !v)}
              aria-expanded={toolsOpen}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                toolsOpen
                  ? "bg-amber-500/20 border-amber-500/50 text-amber-200"
                  : "border-slate-700 bg-slate-900 hover:border-amber-500/45 text-slate-200"
              }`}
            >
              <Wrench className="w-3.5 h-3.5 text-amber-400" />
              <span>Tools</span>
              <ChevronDown className="w-3 h-3 opacity-75" />
            </button>

            {toolsOpen && (
              <div className="absolute right-0 mt-1.5 w-60 rounded-xl border border-slate-700 bg-[#0d1424] shadow-2xl p-1.5 z-40 space-y-0.5 text-xs">
                <button
                  type="button"
                  disabled={scanning}
                  onClick={() => {
                    setToolsOpen(false);
                    void handleScan();
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 text-amber-400 ${scanning ? "animate-spin" : ""}`} />
                  <span>{scanning ? "Updating Vault..." : "Update Vault Now"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setToolsOpen(false);
                    setImportModalOpen(true);
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80"
                >
                  <Upload className="w-3.5 h-3.5 text-rose-400" />
                  <span>Import &amp; Phone QR Drop</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setToolsOpen(false);
                    const onlySelected =
                      selectedIds.size === 1
                        ? items.find((i) => i.id === Array.from(selectedIds)[0]) || null
                        : null;
                    openEditModalFor(onlySelected, "ai-lab");
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80"
                >
                  <Sparkles className="w-3.5 h-3.5 text-fuchsia-400" />
                  <span>Vision &amp; OCR Tagger / AI Lab</span>
                </button>
                <div className="my-1 border-t border-slate-800" />
                <button
                  type="button"
                  onClick={() => {
                    setToolsOpen(false);
                    onNavigateHash("#/system");
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-300 hover:bg-slate-800/80"
                >
                  <Settings className="w-3.5 h-3.5 text-slate-400" />
                  <span>Sync &amp; Scheduler Settings</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Visual AI Semantic Search Results Strip */}
      {semanticMode && (semanticBusy || semanticResults !== null) && (
        <div className="rounded-xl border border-violet-500/35 bg-[#0d1424] p-3 space-y-2 shrink-0 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="w-3.5 h-3.5 text-violet-300" />
              <span className="font-bold text-slate-100">
                Visual AI Results {semanticResults ? `(${semanticResults.length})` : ""}
              </span>
              {semanticMeta && !semanticMeta.visual_ready && (
                <button
                  type="button"
                  onClick={() => void photosApi.startVisualIndex({ limit: 5000, background: true })}
                  className="px-2 py-0.5 rounded bg-violet-500/20 hover:bg-violet-500/30 border border-violet-400/40 text-violet-200 text-[10px] font-semibold"
                >
                  Index SigLIP ({semanticMeta.indexed}/{semanticMeta.total}) for full visual search
                </button>
              )}
            </div>
            <button
              type="button"
              onClick={() => setSemanticResults(null)}
              className="text-slate-400 hover:text-slate-100 text-[11px]"
            >
              Dismiss
            </button>
          </div>
          {semanticBusy ? (
            <div className="py-4 text-center text-slate-400">Searching with local SigLIP text encoder…</div>
          ) : semanticResults && semanticResults.length === 0 ? (
            <div className="py-3 text-slate-500">No matches found. Try broader words or index visual embeddings.</div>
          ) : (
            <div className="flex gap-2 overflow-x-auto pb-1">
              {(semanticResults || []).slice(0, 24).map((hit) => (
                <button
                  key={hit.item.id}
                  type="button"
                  onClick={() => setSelectedIds(new Set([hit.item.id]))}
                  className="group relative w-24 h-24 rounded-lg overflow-hidden border border-slate-700 hover:border-violet-400 shrink-0 bg-slate-900"
                  title={`${hit.item.filename} (${hit.reasons.join(", ")})`}
                >
                  <img
                    src={photoThumbUrl(hit.item.id, "sm", hit.item.thumb_version || 1)}
                    alt={hit.item.filename}
                    loading="lazy"
                    className="w-full h-full object-cover"
                  />
                  <span className="absolute bottom-1 right-1 px-1 py-0.5 rounded bg-black/80 text-[9px] font-mono text-violet-200">
                    {hit.match_pct}%
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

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

      {!importModalOpen && importProgress?.running && (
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

              {buckets.length > 1 && (
                <button
                  type="button"
                  onClick={() => pickRandomTimelineMonth(jumpYearMonth || visibleYearMonth)}
                  title="Jump to a random month in your photo history"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-800 bg-[#0d1424] text-slate-300 hover:text-amber-200 hover:border-amber-500/45 font-semibold transition"
                >
                  <Shuffle className="w-3.5 h-3.5 text-amber-400" />
                  <span>Surprise Date</span>
                </button>
              )}

              {jumpYearMonth && (
                <button
                  type="button"
                  onClick={() => {
                    setJumpYearMonth("");
                    setVisibleYearMonth("");
                    setScrollResetToken((t) => t + 1);
                  }}
                  title="Return to latest photos"
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 border border-amber-500/35 text-amber-200 text-[11px] font-medium"
                >
                  <span>{formatYearMonthLabel(jumpYearMonth)} · Latest</span>
                  <X className="w-3 h-3 shrink-0" />
                </button>
              )}

              {memoriesHidden && memories.length > 0 && (
                <button
                  type="button"
                  onClick={() => setMemoriesHidden(false)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-500/35 bg-amber-500/10 text-amber-200 font-semibold hover:bg-amber-500/20"
                  title="Show Curated Memories Strip"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Memories</span>
                </button>
              )}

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
                        <span className="block text-[11px] font-medium text-slate-300">Grid Layout</span>
                        <div className="grid grid-cols-3 gap-1 bg-slate-950 p-0.5 rounded-lg border border-slate-800">
                          <button
                            type="button"
                            onClick={() => setAspectMode("justified")}
                            className={`inline-flex items-center justify-center gap-1 py-1 rounded-md text-[11px] font-semibold transition ${
                              aspectMode === "justified"
                                ? "bg-amber-500/20 text-amber-200"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            <Layers className="w-3 h-3" /> Masonry
                          </button>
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

              {/* View Mode Switcher: Grid / Metadata Table */}
              <div className="inline-flex items-center rounded-lg border border-slate-800 bg-[#0d1424] p-0.5">
                {[
                  { id: "grid" as PhotoViewLayout, label: "Grid", icon: <LayoutGrid className="w-3.5 h-3.5" /> },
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

          {/* Curated Memories Strip */}
          {!memoriesHidden && !hasAnyFilter && memories.length > 0 && (
            <PhotoMemoriesStrip
              memories={memories}
              onPlayMemory={(mem) => setActiveMemory(mem)}
              onHideStrip={() => setMemoriesHidden(true)}
            />
          )}

          {/* Multi-Select Batch Action Bar */}
          {selectedIds.size > 0 && (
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

                {selectedIds.size === 1 && (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        const onlyId = Array.from(selectedIds)[0];
                        const found = items.find((it) => it.id === onlyId) || null;
                        if (found && found.media_type !== "video") {
                          openEditModalFor(found, "adjust");
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/25 border border-amber-400/50 text-amber-100 font-semibold"
                      title="Edit selected photo (Adjust & AI Lab)"
                    >
                      <Sliders className="w-3 h-3" /> Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const onlyId = Array.from(selectedIds)[0];
                        const found = items.find((it) => it.id === onlyId);
                        if (found) setSimilarAnchorItem(found);
                      }}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-500/25 border border-sky-400/50 text-sky-100 font-semibold"
                      title="Find visually & semantically similar photos"
                    >
                      <ScanSearch className="w-3 h-3" /> Find Similar
                    </button>
                  </>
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
                onOpenCleanupTrash={() => {
                  setCleanupSubTab("trash");
                  onNavigateHash("#/photos/cull");
                }}
                onResetFilters={resetFilters}
              />
            )}

            {loading ? (
              <div className="flex-1 flex items-center justify-center text-sm text-slate-400 rounded-xl border border-slate-800/80 bg-[#080d18]">
                Loading Darkroom vault...
              </div>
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
          initialSubTab={exploreNav.subTab}
          initialPlacesMode={exploreNav.placesMode}
          onOpenInTimeline={(f) => {
            skipNextRandomJumpRef.current = true;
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
          onOpenLightbox={(id) => void openPhotoInLightbox(id)}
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
            skipNextRandomJumpRef.current = true;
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
          onOpenCleanupTrash={() => {
            setCleanupSubTab("trash");
            onNavigateHash("#/photos/cull");
          }}
          onCastAlbum={(alb) =>
            setCastModal({
              open: true,
              photoIds: [],
              label: `Album: ${alb.name}`,
              initialSource: `album:${alb.id}`,
            })
          }
          onNavigateHash={onNavigateHash}
        />
      )}

      {tab === "photos_cull" && (
        <PhotoCullDuplicatesView
          initialSubTab={cleanupSubTab}
          onOpenLightbox={(id) => void openPhotoInLightbox(id)}
          refreshToken={cullRefreshToken}
          onChanged={() => {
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
            active_root: stats?.active_root ?? "your Darkroom vault",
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
            setAdHocLightboxItem(null);
            const curHash = hash || window.location.hash || "";
            if (curHash.startsWith("#/photos/timeline") && curHash.includes("id=")) {
              window.history.replaceState(null, "", "#/photos/timeline");
            }
          }}
          onPrev={() => setLightboxId(items[lightboxIndex - 1].id)}
          onNext={() => setLightboxId(items[lightboxIndex + 1].id)}
          onUpdated={handleItemUpdated}
          onTrashed={(id) => {
            const idx = items.findIndex((x) => x.id === id);
            const nextItem =
              idx >= 0 && idx + 1 < items.length
                ? items[idx + 1]
                : idx > 0
                ? items[idx - 1]
                : null;
            setItems((prev) => prev.filter((x) => x.id !== id));
            setLightboxId(nextItem ? nextItem.id : null);
            setAdHocLightboxItem(null);
            setCullRefreshToken((prev) => prev + 1);
            void loadMetadata();
          }}
          onOpenStudio={(it) => {
            setLightboxId(null);
            setAdHocLightboxItem(null);
            openEditModalFor(it, "adjust");
          }}
          onOpenAiLab={(it) => {
            setLightboxId(null);
            setAdHocLightboxItem(null);
            openEditModalFor(it, "ai-lab");
          }}
          onCastPhoto={(it) => {
            setCastModal({
              open: true,
              photoIds: [it.id],
              label: it.location_label || it.filename,
            });
          }}
          onFilterByPerson={(pid, pname) => {
            skipNextRandomJumpRef.current = true;
            resetFilters();
            setPersonId(pid);
            setPersonName(pname);
            onNavigateHash("#/photos/timeline");
          }}
          onFindSimilar={(it) => {
            setLightboxId(null);
            setAdHocLightboxItem(null);
            setSimilarAnchorItem(it);
          }}
          onFacesChanged={() => void loadMetadata()}
        />
      )}

      {/* Unified Contextual Adjust + AI Lab Modal */}
      <PhotoEditModal
        open={editModal.open}
        initialMode={editModal.mode}
        item={editModal.item || items.find((i) => i.media_type !== "video") || null}
        selectedIds={selectedIds}
        onClose={() => setEditModal((prev) => ({ ...prev, open: false }))}
        onUpdated={handleItemUpdated}
        onCreatedDerivative={handleItemCreated}
        onOpenLightbox={(id) => {
          setEditModal((prev) => ({ ...prev, open: false }));
          void openPhotoInLightbox(id);
        }}
      />

      {/* Import & Phone QR Drop Modal */}
      <PhotoImportModal
        open={importModalOpen}
        stats={stats}
        albums={albums}
        onClose={() => setImportModalOpen(false)}
        onImported={() => {
          void Promise.all([loadMetadata(), fetchItems(0, false)]);
        }}
      />

      {/* Full-Screen Ken Burns Memory Slideshow */}
      <PhotoMemorySlideshowModal
        memory={activeMemory}
        onClose={() => setActiveMemory(null)}
        onViewInGrid={(mem) => {
          setActiveMemory(null);
          skipNextRandomJumpRef.current = true;
          resetFilters();
          const f = mem.filter || {};
          if (f.person_id != null) {
            setPersonId(f.person_id);
            setPersonName(f.person_name || "");
          }
          if (f.location_label) setLocationFilter(f.location_label);
          if (f.scene) setSceneFilter(f.scene);
          if (f.tag) setTagFilter(f.tag);
          if (f.date_from) setDateFrom(f.date_from);
          if (f.date_to) setDateTo(f.date_to);
          if (f.favorites_only) setFavoritesOnly(true);
          if (f.on_this_day) setOnThisDay(true);
          onNavigateHash("#/photos/timeline");
        }}
        onCastMemory={(mem) => {
          setActiveMemory(null);
          setCastModal({
            open: true,
            photoIds: mem.items.map((it) => it.id),
            label: mem.title,
          });
        }}
        onInspectPhoto={(it) => {
          setActiveMemory(null);
          void openPhotoInLightbox(it.id);
        }}
      />

      {/* Find Similar Photos Slide-Over Drawer */}
      <PhotoSimilarDrawer
        anchor={similarAnchorItem}
        albums={albums}
        onClose={() => setSimilarAnchorItem(null)}
        onOpenLightbox={(it) => {
          setAdHocLightboxItem(it);
          setLightboxId(null);
        }}
        onPivotAnchor={(it) => setSimilarAnchorItem(it)}
        onMutated={() => {
          void Promise.all([loadMetadata(), fetchItems(0, false)]);
        }}
      />

      {/* TV Cast Modal */}
      {castModal.open && (
        <PhotoCastModal
          albums={albums}
          initialPhotoIds={castModal.photoIds}
          initialSourceLabel={castModal.label}
          initialSource={castModal.initialSource}
          initialFilter={castModal.initialFilter}
          onCastStarted={(sess) => setCastSession(sess.active ? sess : null)}
          onClose={() => setCastModal({ open: false, photoIds: [] })}
        />
      )}
    </div>
  );
};
