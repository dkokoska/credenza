import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Compass,
  Copy,
  Crosshair,
  Database,
  ExternalLink,
  Eye,
  EyeOff,
  Flag,
  Flame,
  Globe,
  HardDrive,
  Image as ImageIcon,
  Keyboard,
  Layers,
  ListChecks,
  MapPin,
  Maximize2,
  Minimize2,
  Minus,
  Monitor,
  Navigation,
  Plus,
  Radio,
  RotateCcw,
  Ruler,
  Search,
  ShoppingCart,
  Star,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import type {
  SidequestBaseCamp,
  SidequestCompendiumResponse,
  SidequestGameSummary,
  SidequestJournalItem,
  SidequestLivePositionResponse,
  SidequestPinItem,
  SidequestQuestItem,
  SidequestRecipeItem,
  SidequestResourceFinderResponse,
  SidequestShoppingItem,
} from "../types";
import { KarveniaSvgMap } from "./KarveniaSvgMap";
import { SidequestImportModal } from "./SidequestImportModal";
import { SidequestMapFinderDrawer } from "./map/SidequestMapFinderDrawer";
import { SidequestMapHudOverlays } from "./map/SidequestMapHudOverlays";
import { DraftCustomPinModal, MapSourceModal } from "./map/SidequestMapModals";
import { SidequestMapPinPopup } from "./map/SidequestMapPinPopup";
import {
  compassDirection,
  getLevelBands,
  optimizeGatherRoute,
  pinMatchesLevelBand,
} from "./mapRouteUtils";

interface Props {
  game: SidequestGameSummary;
  games?: SidequestGameSummary[];
  popoutMode?: boolean;
  embeddedDeck?: boolean;
  initialLiveTrack?: boolean;
  pins: SidequestPinItem[];
  quests?: SidequestQuestItem[];
  recipes?: SidequestRecipeItem[];
  shoppingList?: SidequestShoppingItem[];
  focusPinId?: string | null;
  focusPinNonce?: number;
  focusCategories?: string[] | null;
  openResourceFinder?: boolean;
  openImportModal?: boolean;
  compendium?: SidequestCompendiumResponse | null;
  habitatPalId?: string | null;
  onSelectHabitatPal?: (palId: string | null) => void;
  onSelectGame?: (gameId: string) => void;
  onOpenSaveSync?: () => void;
  onImportOpened?: () => void;
  onGameUpdated: (g: SidequestGameSummary) => void;
  onWorkspaceReload?: () => void;
  onPinUpdated: (p: SidequestPinItem) => void;
  onPinCreated: (p: SidequestPinItem) => void;
  onPinDeleted: (pinId: string) => void;
  onQuestUpdated?: (q: SidequestQuestItem) => void;
  onShoppingChanged?: () => void;
  onJournalAdded?: (entry: SidequestJournalItem) => void;
  onOpenRecipe?: (recipeId: string) => void;
  onOpenCommandPalette?: () => void;
}

const MIN_ZOOM = 0.75;
const MAX_ZOOM = 12.0;

const GROUP_DOT_COLORS: Record<string, string> = {
  "Settlements & POIs": "bg-amber-400 border-amber-200 text-slate-950",
  "Ore & Mining": "bg-cyan-400 border-cyan-100 text-slate-950",
  "Farming & Herbs": "bg-emerald-400 border-emerald-100 text-slate-950",
  "Bandit Camps": "bg-rose-500 border-rose-200 text-white",
  "Enemy Camps": "bg-rose-500 border-rose-200 text-white",
  "Traders & Villagers": "bg-indigo-400 border-indigo-100 text-slate-950",
  "Traders & NPCs": "bg-indigo-400 border-indigo-100 text-slate-950",
  Wildlife: "bg-orange-400 border-orange-100 text-slate-950",
  "Fast Travel & Landmarks": "bg-sky-400 border-sky-100 text-slate-950",
  "Bosses & Towers": "bg-rose-500 border-rose-200 text-white",
  "Dungeons & Exploration": "bg-violet-400 border-violet-100 text-slate-950",
  "Resources & Gathering": "bg-cyan-400 border-cyan-100 text-slate-950",
  "Settlements & NPCs": "bg-indigo-400 border-indigo-100 text-slate-950",
  "Quests & Events": "bg-amber-400 border-amber-100 text-slate-950",
};

const PIN_COLOR_SWATCHES: Record<string, { dot: string; chip: string; label: string }> = {
  amber: { dot: "bg-amber-400 border-amber-100 text-slate-950", chip: "bg-amber-400", label: "Amber" },
  emerald: { dot: "bg-emerald-400 border-emerald-100 text-slate-950", chip: "bg-emerald-400", label: "Emerald" },
  cyan: { dot: "bg-cyan-400 border-cyan-100 text-slate-950", chip: "bg-cyan-400", label: "Cyan" },
  rose: { dot: "bg-rose-500 border-rose-100 text-white", chip: "bg-rose-500", label: "Rose" },
  violet: { dot: "bg-violet-400 border-violet-100 text-slate-950", chip: "bg-violet-400", label: "Violet" },
};

const PIN_GLOW_HEX: Record<string, string> = {
  amber: "rgba(251,191,36,0.9)",
  emerald: "rgba(52,211,153,0.9)",
  cyan: "rgba(34,211,238,0.9)",
  rose: "rgba(251,113,133,0.9)",
  indigo: "rgba(129,140,248,0.9)",
  violet: "rgba(167,139,250,0.9)",
};

const EMBED_PRESETS = [
  { label: "MapGenie · Palworld", url: "https://mapgenie.io/palworld/maps/palpagos-islands?embed=light" },
  { label: "MapGenie · Enshrouded", url: "https://mapgenie.io/enshrouded/maps/embervale?embed=light" },
  { label: "MapGenie · Elden Ring", url: "https://mapgenie.io/elden-ring/maps/the-lands-between?embed=light" },
  { label: "MapGenie · Valheim", url: "https://mapgenie.io/valheim/maps/valheim?embed=light" },
  { label: "MapGenie · Cyberpunk 2077", url: "https://mapgenie.io/cyberpunk-2077/maps/night-city?embed=light" },
  { label: "MapGenie · Baldur's Gate 3", url: "https://mapgenie.io/baldurs-gate-3/maps/baldurs-gate?embed=light" },
];

function formatRelativeAge(iso?: string, nowMs: number = Date.now()): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const secs = Math.max(0, Math.round((nowMs - ts) / 1000));
  if (secs < 8) return "just now";
  if (secs < 60) return `${secs}s ago`;
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ago`;
}

function pinGlyph(cat: string, group: string): string {
  const c = cat.toLowerCase();
  if (c.includes("fast travel")) return "FT";
  if (c.includes("watchtower")) return "W";
  if (c.includes("respawn")) return "R";
  if (c.includes("faction tower")) return "T";
  if (c.includes("alpha boss") || c.includes("sealed realm")) return "★";
  if (c.includes("bounty")) return "!";
  if (c.includes("dungeon")) return "D";
  if (c.includes("treasure")) return "$";
  if (c.includes("journal") || c.includes("note")) return "J";
  if (c.includes("arena")) return "A";
  if (c.includes("quest")) return "?";
  if (c.includes("coal")) return "C";
  if (c.includes("quartz")) return "Q";
  if (c.includes("sulfur")) return "S";
  if (c.includes("village")) return "V";
  if (c.includes("brigand") || c.includes("hq")) return "HQ";
  if (c.includes("bandit")) return "B";
  if (c.includes("shrine")) return "S";
  if (c.includes("copper")) return "Cu";
  if (c.includes("tin")) return "Sn";
  if (c.includes("iron") || c.includes("ore")) return "Fe";
  if (c.includes("granite")) return "Gr";
  if (c.includes("peat")) return "Pt";
  if (group.toLowerCase().includes("trader") || group.toLowerCase().includes("npc")) return "$";
  if (group.toLowerCase().includes("farm") || group.toLowerCase().includes("herb")) return "H";
  if (group.toLowerCase().includes("wild")) return "W";
  return "•";
}

function compassBetween(x1: number, y1: number, x2: number, y2: number): string {
  const dx = x2 - x1;
  const dy = y2 - y1;
  if (Math.hypot(dx, dy) < 1) return "HERE";
  const deg = ((Math.atan2(dx, -dy) * 180) / Math.PI + 360) % 360;
  const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  return dirs[Math.floor((deg + 22.5) / 45) % 8];
}

function embedSourceLabel(url: string): string {
  const u = url.toLowerCase();
  if (u.includes("pindrop.gg")) return "PinDrop.gg";
  if (u.includes("mapgenie.io")) return "MapGenie.io";
  return "Live Web Embed";
}

export const SidequestMapView: React.FC<Props> = ({
  game,
  games = [],
  popoutMode = false,
  embeddedDeck = false,
  initialLiveTrack = false,
  pins,
  quests = [],
  recipes = [],
  shoppingList = [],
  focusPinId,
  focusPinNonce = 0,
  focusCategories,
  openResourceFinder = false,
  openImportModal = false,
  compendium,
  habitatPalId = null,
  onSelectHabitatPal,
  onSelectGame,
  onOpenSaveSync,
  onImportOpened,
  onGameUpdated,
  onWorkspaceReload,
  onPinUpdated,
  onPinCreated,
  onPinDeleted,
  onQuestUpdated,
  onShoppingChanged,
  onJournalAdded,
  onOpenRecipe,
  onOpenCommandPalette,
}) => {
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [finderOpen, setFinderOpen] = useState(openResourceFinder);
  const [companionOpen, setCompanionOpen] = useState(
    () => Boolean(popoutMode && typeof window !== "undefined" && window.innerWidth >= 1360)
  );
  const [radarOpen, setRadarOpen] = useState(() => Boolean(popoutMode && initialLiveTrack));
  const [farmHudOpen, setFarmHudOpen] = useState(false);
  const [highlightNeededMats, setHighlightNeededMats] = useState(false);
  const [hotkeysOpen, setHotkeysOpen] = useState(false);
  const [mapExpanded, setMapExpanded] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(
    () => typeof document !== "undefined" && Boolean(document.fullscreenElement)
  );
  const fillViewport = Boolean(popoutMode || mapExpanded);
  const [liveTrackEnabled, setLiveTrackEnabled] = useState(() => Boolean(initialLiveTrack));
  const [liveFollow, setLiveFollow] = useState(true);
  const prevGameIdRef = useRef(game.id);
  const popoutWinRef = useRef<Window | null>(null);
  const [livePos, setLivePos] = useState<SidequestLivePositionResponse | null>(null);
  const [liveUseAsAnchor, setLiveUseAsAnchor] = useState(false);
  const [liveTrailEnabled, setLiveTrailEnabled] = useState(true);
  const [liveTrail, setLiveTrail] = useState<{ x: number; y: number; layer: string }[]>([]);
  const [liveSetupOpen, setLiveSetupOpen] = useState(false);
  const [liveCopiedSnippet, setLiveCopiedSnippet] = useState(false);
  const [liveNowMs, setLiveNowMs] = useState(() => Date.now());
  const prevLivePosRef = useRef<{ x: number; y: number; layer: string } | null>(null);
  const [hideFound, setHideFound] = useState(false);
  const [clusteringMode, setClusteringMode] = useState<"auto" | "off">("auto");
  const [regionFilter, setRegionFilter] = useState("All");
  const [pinSearch, setPinSearch] = useState("");
  const [selectedPinId, setSelectedPinId] = useState<string | null>(focusPinId ?? null);
  const [recentlyDroppedPinId, setRecentlyDroppedPinId] = useState<string | null>(null);
  const [hoveredPinId, setHoveredPinId] = useState<string | null>(null);
  const [labelMode, setLabelMode] = useState<"auto" | "on" | "off">("auto");

  useEffect(() => {
    if (!recentlyDroppedPinId) return;
    const timer = window.setTimeout(() => {
      setRecentlyDroppedPinId((cur) => (cur === recentlyDroppedPinId ? null : cur));
    }, 12_000);
    return () => window.clearTimeout(timer);
  }, [recentlyDroppedPinId]);

  useEffect(() => {
    if (!mapExpanded) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [mapExpanded]);

  // Feature 6: Sub-Map Layer Switcher
  const subMaps = useMemo(
    () => (game.sub_maps && game.sub_maps.length > 0 ? game.sub_maps : []),
    [game.sub_maps]
  );
  const [activeSubMapId, setActiveSubMapId] = useState<string>(() => subMaps[0]?.id ?? "main");
  useEffect(() => {
    setActiveSubMapId(subMaps[0]?.id ?? "main");
    setRegionFilter("All");
    setLevelBandId("All");
  }, [game.id]);
  const activeSubMap = useMemo(
    () => subMaps.find((s) => s.id === activeSubMapId) ?? null,
    [subMaps, activeSubMapId]
  );

  // Wild Pal Habitat Heatmap state
  const habitatPals = useMemo(
    () => (compendium?.pals ?? []).filter((p) => p.habitat_count > 0),
    [compendium]
  );
  const activeHabitatPal = useMemo(
    () => (habitatPalId ? habitatPals.find((p) => p.id === habitatPalId) ?? null : null),
    [habitatPalId, habitatPals]
  );
  const activeHabitatPoints = useMemo(() => {
    if (!activeHabitatPal || !compendium?.habitats) return [];
    const pts = compendium.habitats[activeHabitatPal.id] ?? [];
    return subMaps.length > 0 ? pts.filter((pt) => (pt.map_layer || "main") === activeSubMapId) : pts;
  }, [activeHabitatPal, compendium, subMaps.length, activeSubMapId]);

  useEffect(() => {
    if (!habitatPalId || !compendium?.habitats || subMaps.length === 0) return;
    const pts = compendium.habitats[habitatPalId] ?? [];
    if (pts.length > 0 && !pts.some((pt) => (pt.map_layer || "main") === activeSubMapId)) {
      const targetLayer = pts[0].map_layer || "main";
      if (subMaps.some((s) => s.id === targetLayer)) {
        setActiveSubMapId(targetLayer);
      }
    }
  }, [habitatPalId, compendium, subMaps, activeSubMapId]);

  // Scoped pins for current sub-map layer
  const layerPins = useMemo(
    () =>
      subMaps.length > 0
        ? pins.filter((p) => (p.map_layer || "main") === activeSubMapId)
        : pins,
    [pins, subMaps.length, activeSubMapId]
  );

  // Feature 5: Multi-Base Manager (defaults to game primary base, editable)
  const bases = useMemo<SidequestBaseCamp[]>(() => {
    if (game.bases && game.bases.length > 0) return game.bases;
    return [
      {
        id: "primary",
        label: game.base_label || "Main Base",
        x: game.base_x,
        y: game.base_y,
        map_layer: "main",
        is_primary: true,
        color: "amber",
        notes: "",
      },
    ];
  }, [game.bases, game.base_x, game.base_y, game.base_label]);

  const [activeBaseId, setActiveBaseId] = useState<string>(bases[0]?.id ?? "primary");
  const [baseManagerOpen, setBaseManagerOpen] = useState(false);
  const [newBaseDraftName, setNewBaseDraftName] = useState("");
  const [editingBaseLabelId, setEditingBaseLabelId] = useState<string | null>(null);
  const [editingBaseLabelVal, setEditingBaseLabelVal] = useState("");

  useEffect(() => {
    const onLayer = bases.filter((b) => (b.map_layer || "main") === activeSubMapId);
    if (!bases.some((b) => b.id === activeBaseId && (b.map_layer || "main") === activeSubMapId)) {
      const next = onLayer.find((b) => b.is_primary) ?? onLayer[0] ?? bases.find((b) => b.is_primary) ?? bases[0];
      if (next) setActiveBaseId(next.id);
    }
  }, [game.id, activeSubMapId, bases]);

  const activeBase = useMemo<SidequestBaseCamp>(() => {
    const selected = bases.find((b) => b.id === activeBaseId);
    if (selected && ((selected.map_layer || "main") === activeSubMapId || subMaps.length === 0)) {
      return selected;
    }
    const layerBase = bases.find((b) => (b.map_layer || "main") === activeSubMapId);
    if (layerBase) return layerBase;
    if (activeSubMap) {
      return {
        id: `${activeSubMap.id}-anchor`,
        label: `${activeSubMap.name} Entry`,
        x: activeSubMap.base_x,
        y: activeSubMap.base_y,
        map_layer: activeSubMap.id,
        is_primary: false,
        color: "sky",
      };
    }
    return bases[0];
  }, [bases, activeBaseId, activeSubMapId, activeSubMap, subMaps.length]);

  const layerBases = useMemo(
    () =>
      subMaps.length > 0
        ? bases.filter((b) => (b.map_layer || "main") === activeSubMapId)
        : bases,
    [bases, subMaps.length, activeSubMapId]
  );

  // Feature 3: Level-Band Filter
  const levelBands = useMemo(() => getLevelBands(layerPins), [layerPins]);
  const [levelBandId, setLevelBandId] = useState<string>("All");
  const [levelOutMode, setLevelOutMode] = useState<"dim" | "hide">("dim");
  const activeLevelBand = useMemo(
    () => levelBands.find((b) => b.id === levelBandId) ?? null,
    [levelBands, levelBandId]
  );

  // Feature 1: Multi-Waypoint Gather Route Planner
  const [routeStopIds, setRouteStopIds] = useState<string[]>([]);
  const [routeCheckedIds, setRouteCheckedIds] = useState<Set<string>>(() => new Set());
  const [routeReturnToBase, setRouteReturnToBase] = useState(true);
  const [routePanelOpen, setRoutePanelOpen] = useState(false);
  const [routeMarkFound, setRouteMarkFound] = useState(false);

  const routeStops = useMemo(
    () =>
      routeStopIds
        .map((id) => layerPins.find((p) => p.id === id))
        .filter((p): p is SidequestPinItem => Boolean(p)),
    [routeStopIds, layerPins]
  );
  const optimizedRoute = useMemo(
    () => optimizeGatherRoute({ x: activeBase.x, y: activeBase.y }, routeStops, routeReturnToBase),
    [activeBase.x, activeBase.y, routeStops, routeReturnToBase]
  );

  // Pan & Zoom state (map canvas 1000x1000 normalized)
  const [zoom, setZoom] = useState(1.1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  const liveFollowRef = useRef(liveFollow);
  liveFollowRef.current = liveFollow;
  const activeSubMapIdRef = useRef(activeSubMapId);
  activeSubMapIdRef.current = activeSubMapId;
  const subMapsRef = useRef(subMaps);
  subMapsRef.current = subMaps;

  const nearAnchor = useMemo(() => {
    const layerMatch = subMaps.length === 0 || (livePos?.map_layer || "main") === activeSubMapId;
    if (
      liveTrackEnabled &&
      liveUseAsAnchor &&
      livePos?.active &&
      typeof livePos.x === "number" &&
      typeof livePos.y === "number" &&
      layerMatch
    ) {
      return { x: livePos.x, y: livePos.y, label: "You", isPlayer: true };
    }
    return { x: activeBase.x, y: activeBase.y, label: activeBase.label, isPlayer: false };
  }, [liveTrackEnabled, liveUseAsAnchor, livePos, activeSubMapId, subMaps.length, activeBase.x, activeBase.y, activeBase.label]);
  const dragRef = useRef<{ active: boolean; startX: number; startY: number; origX: number; origY: number; moved: number }>({
    active: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
    moved: 0,
  });
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);

  // Interaction mode
  const [toolMode, setToolMode] = useState<
    "inspect" | "add_pin" | "set_base" | "add_base" | "measure" | "calibrate_p1" | "calibrate_p2"
  >("inspect");
  const [measurePts, setMeasurePts] = useState<{ x: number; y: number }[]>([]);

  // Import & 2-Point Calibration Modal
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [importModalTab, setImportModalTab] = useState<"import" | "calibrate" | "guide">("import");
  const [pickedCalibrationPoint, setPickedCalibrationPoint] = useState<{
    slot: 1 | 2;
    x: number;
    y: number;
  } | null>(null);

  // Category filter state
  const allCategories = useMemo(
    () => Array.from(new Set(layerPins.map((p) => p.category))).sort(),
    [layerPins]
  );
  const [activeCategories, setActiveCategories] = useState<Set<string>>(() => new Set(allCategories));
  const prevCatsRef = useRef<Set<string>>(new Set(allCategories));

  const layerRegions = useMemo(
    () => Array.from(new Set(layerPins.map((p) => p.region).filter(Boolean))).sort(),
    [layerPins]
  );

  const fitBounds = (xs: number[], ys: number[], minZ = 1.6, maxZ = 5.0) => {
    if (xs.length === 0 || ys.length === 0) return;
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    const span = Math.max(85, maxX - minX, maxY - minY);
    const nextZoom = Math.max(minZ, Math.min(maxZ, Number((740 / span).toFixed(2))));
    const stageSize = stageRef.current?.offsetWidth ?? 680;
    setZoom(nextZoom);
    setPan({
      x: Math.round(((500 - cx) / 1000) * stageSize * nextZoom),
      y: Math.round(((500 - cy) / 1000) * stageSize * nextZoom),
    });
  };

  const applyZoom = (nextZoomRaw: number, clientX?: number, clientY?: number) => {
    const nextZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, Number(nextZoomRaw.toFixed(2))));
    if (nextZoom === zoom) return;
    const ratio = nextZoom / zoom;
    let dx = 0;
    let dy = 0;
    if (clientX !== undefined && clientY !== undefined && canvasRef.current) {
      const rect = canvasRef.current.getBoundingClientRect();
      dx = clientX - (rect.left + rect.width / 2);
      dy = clientY - (rect.top + rect.height / 2);
    }
    setZoom(nextZoom);
    setPan((prev) => ({
      x: Math.round(dx - (dx - prev.x) * ratio),
      y: Math.round(dy - (dy - prev.y) * ratio),
    }));
  };

  const centerOnPin = (target: SidequestPinItem) => {
    const targetLayer = target.map_layer || "main";
    if (subMaps.length > 0 && targetLayer !== activeSubMapId) {
      setActiveSubMapId(targetLayer);
    }
    setSelectedPinId(target.id);
    setActiveCategories((prev) => new Set([...prev, target.category]));
    const nextZoom = Math.min(MAX_ZOOM, Math.max(zoom, 3.0));
    const stageSize = stageRef.current?.offsetWidth ?? 680;
    setZoom(Number(nextZoom.toFixed(2)));
    setPan({
      x: Math.round(((500 - target.x) / 1000) * stageSize * nextZoom),
      y: Math.round(((500 - target.y) / 1000) * stageSize * nextZoom),
    });
  };

  useEffect(() => {
    if (focusCategories && focusCategories.length > 0) {
      setActiveCategories(new Set(focusCategories));
      setFinderCats(focusCategories);
    } else {
      setActiveCategories(new Set(allCategories));
    }
    prevCatsRef.current = new Set(allCategories);
  }, [game.id, focusCategories]);

  // Automatically enable newly imported categories or layer switches without losing toggles
  useEffect(() => {
    const newCats = allCategories.filter((c) => !prevCatsRef.current.has(c));
    if (newCats.length > 0) {
      setActiveCategories((prev) => new Set([...prev, ...newCats]));
    }
    prevCatsRef.current = new Set(allCategories);
  }, [allCategories, activeSubMapId]);

  useEffect(() => {
    if (openImportModal) {
      setImportModalTab("import");
      setImportModalOpen(true);
      onImportOpened?.();
    }
  }, [openImportModal, onImportOpened]);

  useEffect(() => {
    if (openResourceFinder) setFinderOpen(true);
  }, [openResourceFinder, focusCategories]);

  useEffect(() => {
    if (focusPinId) {
      const target = pins.find((p) => p.id === focusPinId);
      if (target) {
        centerOnPin(target);
      }
    }
  }, [focusPinId, focusPinNonce, pins]);

  // Add Pin modal coords & color
  const pinGroupOptions = useMemo(() => {
    const groups = Array.from(new Set(pins.map((p) => p.group_name).filter(Boolean)));
    return groups.length > 0
      ? groups
      : ["Points of Interest", "Resources", "Enemies & Bosses", "NPCs & Traders", "Quests"];
  }, [pins]);
  const [draftPinCoords, setDraftPinCoords] = useState<{ x: number; y: number } | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [draftGroup, setDraftGroup] = useState(() => pinGroupOptions[0] ?? "Points of Interest");
  const [draftCat, setDraftCat] = useState("Point of Interest");
  const [draftRegion, setDraftRegion] = useState(game.regions[0] ?? "");
  const [draftDesc, setDraftDesc] = useState("");
  const [draftColor, setDraftColor] = useState<string>("amber");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [pinNotesDraft, setPinNotesDraft] = useState("");

  // Resource Finder state
  const gatherableCats = useMemo(() => {
    const res = layerPins
      .filter((p) => p.group_name === "Ore & Mining" || p.group_name === "Farming & Herbs" || p.group_name === "Resources & Gathering")
      .map((p) => p.category);
    const uniq = Array.from(new Set(res));
    return uniq.length > 0 ? uniq : allCategories.slice(0, 8);
  }, [layerPins, allCategories]);
  const [finderCats, setFinderCats] = useState<string[]>(() => gatherableCats.slice(0, 4));
  useEffect(() => {
    setFinderCats(gatherableCats.slice(0, 4));
    setDraftGroup(pinGroupOptions[0] ?? "Points of Interest");
    setDraftRegion(game.regions[0] ?? "");
    if (prevGameIdRef.current !== game.id) {
      prevGameIdRef.current = game.id;
      setLiveTrackEnabled(false);
      setLivePos(null);
      setLiveTrail([]);
      setLiveUseAsAnchor(false);
      setLiveSetupOpen(false);
      prevLivePosRef.current = null;
    }
  }, [game.id]);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const toggleFullscreen = async () => {
    if (typeof document === "undefined") return;
    const docAny = document as unknown as {
      webkitFullscreenElement?: Element | null;
      webkitExitFullscreen?: () => Promise<void> | void;
    };
    try {
      if (document.fullscreenElement || docAny.webkitFullscreenElement) {
        if (document.exitFullscreen) {
          await document.exitFullscreen();
        } else if (docAny.webkitExitFullscreen) {
          await docAny.webkitExitFullscreen();
        }
      } else {
        const el = document.documentElement as HTMLElement & {
          webkitRequestFullscreen?: () => Promise<void> | void;
        };
        if (el.requestFullscreen) {
          try {
            await el.requestFullscreen({ navigationUI: "hide" });
          } catch {
            await el.requestFullscreen();
          }
        } else if (el.webkitRequestFullscreen) {
          await el.webkitRequestFullscreen();
        }
      }
    } catch {
      // Browser may block fullscreen if not triggered directly
    }
  };

  const openPopoutWindow = () => {
    const params = new URLSearchParams({ popout: "1", game: game.id });
    if (liveTrackEnabled) params.set("live", "1");
    const url = `${window.location.origin}${window.location.pathname}#/sidequest/map?${params.toString()}`;
    const popupWidth = Math.min(2560, Math.max(1280, window.screen.availWidth - 40));
    const pop = window.open(
      url,
      "sidequest-companion-map",
      `popup=yes,width=${popupWidth},height=680,menubar=no,toolbar=no,location=no,status=no,resizable=yes`
    );
    if (pop) {
      popoutWinRef.current = pop;
      pop.focus();
    }
  };

  const closePopoutWindow = async () => {
    if (typeof document !== "undefined" && document.fullscreenElement) {
      await document.exitFullscreen().catch(() => {});
    }
    window.close();
  };
  const [finderRadius, setFinderRadius] = useState(250);
  const [finderData, setFinderData] = useState<SidequestResourceFinderResponse | null>(null);

  // Map Source Modal (Embed vs Upload/Image URL)
  const [showMapModal, setShowMapModal] = useState(false);
  const [mapModalTab, setMapModalTab] = useState<"embed" | "image">("embed");
  const [embedUrlInput, setEmbedUrlInput] = useState(game.map_embed_url || "");
  const [mapUrlInput, setMapUrlInput] = useState(game.map_image_url || "");
  const [uploadingMap, setUploadingMap] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);

  useEffect(() => {
    if (!liveTrackEnabled) {
      prevLivePosRef.current = null;
      return;
    }
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await sidequestApi.getLivePosition(game.id);
        if (cancelled) return;
        setLivePos(res);
        setLiveNowMs(Date.now());
        if (res.active && typeof res.x === "number" && typeof res.y === "number") {
          const targetLayer = res.map_layer || "main";
          const px = res.x;
          const py = res.y;
          setLiveTrail((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.layer === targetLayer && Math.hypot(px - last.x, py - last.y) < 2) {
              return prev;
            }
            return [...prev.slice(-29), { x: px, y: py, layer: targetLayer }];
          });
          const prevPos = prevLivePosRef.current;
          const movedOrFirst =
            !prevPos ||
            prevPos.layer !== targetLayer ||
            Math.hypot(px - prevPos.x, py - prevPos.y) >= 0.05;
          prevLivePosRef.current = { x: px, y: py, layer: targetLayer };

          if (movedOrFirst && liveFollowRef.current) {
            const curSubMaps = subMapsRef.current;
            if (
              curSubMaps.length > 0 &&
              targetLayer !== activeSubMapIdRef.current &&
              curSubMaps.some((s) => s.id === targetLayer)
            ) {
              setActiveSubMapId(targetLayer);
            }
            const stageSize = stageRef.current?.offsetWidth ?? 680;
            const targetZoom = Math.max(zoomRef.current, 2.0);
            setZoom(targetZoom);
            setPan({
              x: ((500 - px) / 1000) * stageSize * targetZoom,
              y: ((500 - py) / 1000) * stageSize * targetZoom,
            });
          }
        }
      } catch {
        // Ignore transient read errors while save file is writing
      }
    };
    void poll();
    const id = window.setInterval(() => void poll(), 5000);
    const ageId = window.setInterval(() => setLiveNowMs(Date.now()), 10_000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
      window.clearInterval(ageId);
    };
  }, [liveTrackEnabled, game.id]);

  const [quickNoteTitle, setQuickNoteTitle] = useState("");
  const [quickNoteBody, setQuickNoteBody] = useState("");
  const [quickNoteSaving, setQuickNoteSaving] = useState(false);

  const centerOnAnchor = () => {
    const stageSize = stageRef.current?.offsetWidth ?? 680;
    const nextZoom = Math.min(MAX_ZOOM, Math.max(zoom, 2.5));
    const tx = nearAnchor.x;
    const ty = nearAnchor.y;
    setZoom(Number(nextZoom.toFixed(2)));
    setPan({
      x: Math.round(((500 - tx) / 1000) * stageSize * nextZoom),
      y: Math.round(((500 - ty) / 1000) * stageSize * nextZoom),
    });
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (importModalOpen) return;
        if (draftPinCoords) {
          setDraftPinCoords(null);
        } else if (showMapModal) {
          setShowMapModal(false);
        } else if (liveSetupOpen) {
          setLiveSetupOpen(false);
        } else if (hotkeysOpen) {
          setHotkeysOpen(false);
        } else if (baseManagerOpen) {
          setBaseManagerOpen(false);
        } else if (selectedPinId) {
          setSelectedPinId(null);
        } else if (farmHudOpen) {
          setFarmHudOpen(false);
        } else if (finderOpen) {
          setFinderOpen(false);
        } else if (!popoutMode && companionOpen) {
          setCompanionOpen(false);
        } else if (mapExpanded) {
          setMapExpanded(false);
        }
        return;
      }

      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (importModalOpen || draftPinCoords || showMapModal) return;
      const targetEl = e.target as HTMLElement | null;
      const tag = targetEl?.tagName?.toUpperCase() || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || targetEl?.isContentEditable) {
        return;
      }

      if (e.key === "/") {
        if (onOpenCommandPalette) {
          e.preventDefault();
          onOpenCommandPalette();
        }
      } else if (e.key === "f" || e.key === "F") {
        e.preventDefault();
        setFinderOpen((v) => !v);
      } else if (e.key === "l" || e.key === "L") {
        e.preventDefault();
        setSidebarOpen((v) => !v);
      } else if (e.key === "c" || e.key === "C") {
        e.preventDefault();
        centerOnAnchor();
      } else if (e.key === "m" || e.key === "M") {
        e.preventDefault();
        setHighlightNeededMats((v) => !v);
      } else if (e.key === "r" || e.key === "R") {
        e.preventDefault();
        setRadarOpen((v) => !v);
      } else if (e.key === "?") {
        e.preventDefault();
        setHotkeysOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    selectedPinId,
    baseManagerOpen,
    companionOpen,
    mapExpanded,
    draftPinCoords,
    showMapModal,
    liveSetupOpen,
    importModalOpen,
    hotkeysOpen,
    farmHudOpen,
    finderOpen,
    popoutMode,
    nearAnchor.x,
    nearAnchor.y,
    zoom,
    onOpenCommandPalette,
  ]);

  useEffect(() => {
    setEmbedUrlInput(game.map_embed_url || "");
    setMapUrlInput(game.map_image_url || "");
  }, [game.id, game.map_embed_url, game.map_image_url]);

  useEffect(() => {
    if (finderCats.length === 0 && gatherableCats.length > 0) {
      setFinderCats(gatherableCats.slice(0, 3));
    }
  }, [game.id, activeSubMapId, gatherableCats.join(",")]);

  useEffect(() => {
    if (!finderOpen) return;
    const cats = finderCats.length > 0 ? finderCats : gatherableCats.slice(0, 3);
    if (cats.length === 0) return;
    sidequestApi
      .runResourceFinder(game.id, {
        base_x: nearAnchor.x,
        base_y: nearAnchor.y,
        categories: cats,
        radius: finderRadius,
        include_found: !hideFound,
        map_layer: subMaps.length > 0 ? activeSubMapId : "",
      })
      .then(setFinderData)
      .catch(() => {});
  }, [finderOpen, game.id, nearAnchor.x, nearAnchor.y, finderCats, finderRadius, hideFound, activeSubMapId, subMaps.length]);

  const groupedCategories = useMemo(() => {
    const groups = new Map<string, { category: string; count: number; foundCount: number }[]>();
    const counts = new Map<string, { group: string; count: number; foundCount: number }>();
    for (const p of layerPins) {
      const existing = counts.get(p.category) ?? { group: p.group_name, count: 0, foundCount: 0 };
      existing.count += 1;
      if (p.found) existing.foundCount += 1;
      counts.set(p.category, existing);
    }
    for (const [cat, info] of counts.entries()) {
      const arr = groups.get(info.group) ?? [];
      arr.push({ category: cat, count: info.count, foundCount: info.foundCount });
      groups.set(info.group, arr);
    }
    return Array.from(groups.entries());
  }, [layerPins]);

  const totalFoundCount = useMemo(() => layerPins.filter((p) => p.found).length, [layerPins]);
  const totalFoundPct = layerPins.length > 0 ? Math.round((totalFoundCount / layerPins.length) * 100) : 0;

  const visiblePins = useMemo(() => {
    const q = pinSearch.trim().toLowerCase();
    return layerPins.filter((p) => {
      if (!activeCategories.has(p.category)) return false;
      if (hideFound && p.found) return false;
      if (regionFilter !== "All" && p.region !== regionFilter) return false;
      if (activeLevelBand && levelOutMode === "hide" && pinMatchesLevelBand(p, activeLevelBand) === "outside") {
        return false;
      }
      if (q && !p.title.toLowerCase().includes(q) && !p.category.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [layerPins, activeCategories, hideFound, regionFilter, pinSearch, activeLevelBand, levelOutMode]);

  const selectedPin = useMemo(
    () => pins.find((p) => p.id === selectedPinId) ?? null,
    [pins, selectedPinId]
  );

  useEffect(() => {
    setPinNotesDraft(selectedPin?.notes ?? "");
  }, [selectedPin?.id]);

  const villages = useMemo(
    () => pins.filter((p) => p.category.toLowerCase().includes("village") || p.group_name === "Settlements & POIs").slice(0, 8),
    [pins]
  );

  const clientToMapCoords = (clientX: number, clientY: number): { x: number; y: number } | null => {
    const stage = stageRef.current;
    if (stage) {
      const rect = stage.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        const nx = ((clientX - rect.left) / rect.width) * 1000;
        const ny = ((clientY - rect.top) / rect.height) * 1000;
        return {
          x: Math.max(0, Math.min(1000, Math.round(nx * 10) / 10)),
          y: Math.max(0, Math.min(1000, Math.round(ny * 10) / 10)),
        };
      }
    }
    const el = canvasRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    const cx = rect.left + rect.width / 2 + pan.x;
    const cy = rect.top + rect.height / 2 + pan.y;
    const mapSize = Math.min(rect.width, rect.height) * zoom;
    const left = cx - mapSize / 2;
    const top = cy - mapSize / 2;
    const nx = ((clientX - left) / mapSize) * 1000;
    const ny = ((clientY - top) / mapSize) * 1000;
    return {
      x: Math.max(0, Math.min(1000, Math.round(nx * 10) / 10)),
      y: Math.max(0, Math.min(1000, Math.round(ny * 10) / 10)),
    };
  };

  // Spatial clustering + viewport culling for high-density FModel imports
  const shouldCluster =
    clusteringMode === "auto" &&
    zoom < 4.0 &&
    (visiblePins.length > 250 || (visiblePins.length > 120 && zoom < 1.6));

  const markerScale = zoom > 1 ? Number((1 / zoom).toFixed(4)) : 1;

  type ClusterOrPin =
    | { kind: "pin"; pin: SidequestPinItem }
    | {
        kind: "cluster";
        id: string;
        x: number;
        y: number;
        count: number;
        group: string;
        pins: SidequestPinItem[];
      };

  const renderedItems = useMemo<ClusterOrPin[]>(() => {
    // Viewport culling bounds when dense
    let culled = visiblePins;
    if (visiblePins.length > 250 && canvasRef.current && stageRef.current) {
      const cRect = canvasRef.current.getBoundingClientRect();
      const sRect = stageRef.current.getBoundingClientRect();
      if (sRect.width > 0 && sRect.height > 0) {
        const margin = 80;
        const minX = ((cRect.left - margin - sRect.left) / sRect.width) * 1000;
        const maxX = ((cRect.right + margin - sRect.left) / sRect.width) * 1000;
        const minY = ((cRect.top - margin - sRect.top) / sRect.height) * 1000;
        const maxY = ((cRect.bottom + margin - sRect.top) / sRect.height) * 1000;
        culled = visiblePins.filter(
          (p) => p.x >= minX && p.x <= maxX && p.y >= minY && p.y <= maxY
        );
      }
    }

    if (!shouldCluster) {
      return culled.map((pin) => ({ kind: "pin", pin }));
    }

    const cellSize = Math.max(10, Math.round(56 / zoom));
    const buckets = new Map<string, SidequestPinItem[]>();
    for (const p of culled) {
      const gx = Math.floor(p.x / cellSize);
      const gy = Math.floor(p.y / cellSize);
      const key = `${gx}:${gy}`;
      const list = buckets.get(key) ?? [];
      list.push(p);
      buckets.set(key, list);
    }

    const items: ClusterOrPin[] = [];
    for (const [key, list] of buckets.entries()) {
      if (list.length === 1 || (selectedPinId && list.some((p) => p.id === selectedPinId))) {
        for (const p of list) items.push({ kind: "pin", pin: p });
        continue;
      }
      const cx = list.reduce((acc, p) => acc + p.x, 0) / list.length;
      const cy = list.reduce((acc, p) => acc + p.y, 0) / list.length;
      const groupCounts = new Map<string, number>();
      for (const p of list) {
        groupCounts.set(p.group_name, (groupCounts.get(p.group_name) ?? 0) + 1);
      }
      const dominantGroup =
        Array.from(groupCounts.entries()).sort((a, b) => b[1] - a[1])[0]?.[0] ??
        "Settlements & POIs";
      items.push({
        kind: "cluster",
        id: `cl-${key}`,
        x: cx,
        y: cy,
        count: list.length,
        group: dominantGroup,
        pins: list,
      });
    }
    return items;
  }, [visiblePins, shouldCluster, zoom, pan.x, pan.y, selectedPinId]);

  const handleCanvasMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
      moved: 0,
    };
  };

  const handleCanvasMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    dragRef.current.moved = Math.hypot(dx, dy);
    setPan({ x: dragRef.current.origX + dx, y: dragRef.current.origY + dy });
  };

  const saveBases = async (nextBases: SidequestBaseCamp[], selectId?: string) => {
    const updated = await sidequestApi.updateGame(game.id, { bases: nextBases });
    onGameUpdated(updated);
    if (selectId) setActiveBaseId(selectId);
  };

  const moveActiveBaseTo = async (x: number, y: number, customLabel?: string) => {
    const hasMatch = bases.some((b) => b.id === activeBase.id);
    if (!hasMatch) {
      const createdId = `base-${Date.now().toString(36)}`;
      const added: SidequestBaseCamp = {
        id: createdId,
        label: customLabel || `Outpost (${Math.round(x)}, ${Math.round(y)})`,
        x,
        y,
        map_layer: activeSubMapId,
        is_primary: bases.length === 0,
        color: "cyan",
        notes: "",
      };
      await saveBases([...bases, added], createdId);
      return;
    }
    const nextBases = bases.map((b) =>
      b.id === activeBase.id
        ? {
            ...b,
            x,
            y,
            map_layer: activeSubMapId,
            label: customLabel ?? b.label,
          }
        : b
    );
    await saveBases(nextBases, activeBase.id);
  };

  const addSatelliteBaseAt = async (x: number, y: number, customLabel?: string) => {
    const id = `base-${Date.now().toString(36)}`;
    const nextBase: SidequestBaseCamp = {
      id,
      label: customLabel?.trim() || `Outpost ${bases.length + 1}`,
      x,
      y,
      map_layer: activeSubMapId,
      is_primary: bases.length === 0,
      color: "cyan",
      notes: "",
    };
    await saveBases([...bases, nextBase], id);
  };

  const buildRouteFromFinder = () => {
    const picked: SidequestPinItem[] = [];
    const seen = new Set<string>();
    for (const grp of finderData?.groups ?? []) {
      for (const n of grp.nearest) {
        if (picked.length >= 10) break;
        if (seen.has(n.pin_id)) continue;
        const pinObj = layerPins.find((p) => p.id === n.pin_id);
        if (pinObj) {
          seen.add(pinObj.id);
          picked.push(pinObj);
        }
      }
    }
    if (picked.length === 0) {
      const sorted = [...visiblePins]
        .filter((p) => !p.found)
        .sort(
          (a, b) =>
            Math.hypot(a.x - activeBase.x, a.y - activeBase.y) -
            Math.hypot(b.x - activeBase.x, b.y - activeBase.y)
        )
        .slice(0, 8);
      picked.push(...sorted);
    }
    if (picked.length === 0) return;
    const opt = optimizeGatherRoute({ x: activeBase.x, y: activeBase.y }, picked, routeReturnToBase);
    setRouteStopIds(opt.ordered.map((p) => p.id));
    setRouteCheckedIds(new Set());
    setRoutePanelOpen(true);
    fitBounds(
      [activeBase.x, ...opt.ordered.map((p) => p.x)],
      [activeBase.y, ...opt.ordered.map((p) => p.y)],
      1.3,
      4.5
    );
  };

  const togglePinInRoute = (pin: SidequestPinItem) => {
    setRouteStopIds((prev) => {
      if (prev.includes(pin.id)) {
        return prev.filter((id) => id !== pin.id);
      }
      const combined = [...routeStops, pin];
      return optimizeGatherRoute({ x: activeBase.x, y: activeBase.y }, combined, routeReturnToBase).ordered.map(
        (p) => p.id
      );
    });
    setRoutePanelOpen(true);
  };

  const jumpToRegion = (reg: string) => {
    setRegionFilter(reg);
    if (reg === "All") {
      setZoom(1.1);
      setPan({ x: 0, y: 0 });
      return;
    }
    const pts = layerPins.filter((p) => p.region === reg);
    if (pts.length > 0) {
      fitBounds(
        pts.map((p) => p.x),
        pts.map((p) => p.y),
        1.5,
        4.5
      );
    }
  };

  const handleCanvasMouseUp = async (e: React.MouseEvent<HTMLDivElement>) => {
    const wasClick = dragRef.current.active && dragRef.current.moved < 5;
    dragRef.current.active = false;
    if (!wasClick) return;
    const pt = clientToMapCoords(e.clientX, e.clientY);
    if (!pt) return;

    if (toolMode === "add_pin") {
      setDraftPinCoords(pt);
      setToolMode("inspect");
    } else if (toolMode === "set_base") {
      await moveActiveBaseTo(pt.x, pt.y);
      setToolMode("inspect");
    } else if (toolMode === "add_base") {
      await addSatelliteBaseAt(pt.x, pt.y, newBaseDraftName);
      setNewBaseDraftName("");
      setToolMode("inspect");
    } else if (toolMode === "calibrate_p1" || toolMode === "calibrate_p2") {
      const slot: 1 | 2 = toolMode === "calibrate_p1" ? 1 : 2;
      setPickedCalibrationPoint({ slot, x: pt.x, y: pt.y });
      setImportModalTab("calibrate");
      setImportModalOpen(true);
      setToolMode("inspect");
    } else if (toolMode === "measure") {
      setMeasurePts((prev) => (prev.length >= 2 ? [pt] : [...prev, pt]));
    }
  };

  // MapGenie-style right-click anywhere to drop a custom pin
  const handleCanvasContextMenu = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    const pt = clientToMapCoords(e.clientX, e.clientY);
    if (!pt) return;
    setDraftPinCoords(pt);
    setToolMode("inspect");
  };

  const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.18 : 0.85;
    applyZoom(zoom * factor, e.clientX, e.clientY);
  };

  const toggleGroup = (cats: string[]) => {
    const allOn = cats.every((c) => activeCategories.has(c));
    setActiveCategories((prev) => {
      const next = new Set(prev);
      for (const c of cats) {
        if (allOn) next.delete(c);
        else next.add(c);
      }
      return next;
    });
  };

  const handleCreateCustomPin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftPinCoords || !draftTitle.trim()) return;
    const created = await sidequestApi.createPin(game.id, {
      title: draftTitle.trim(),
      group_name: draftGroup,
      category: draftCat.trim() || "Point of Interest",
      region: draftRegion,
      x: draftPinCoords.x,
      y: draftPinCoords.y,
      description: draftDesc.trim(),
      color: draftColor,
      map_layer: activeSubMapId,
    });
    onPinCreated(created);
    setActiveCategories((prev) => new Set([...prev, created.category]));
    setSelectedPinId(created.id);
    setRecentlyDroppedPinId(created.id);
    setDraftPinCoords(null);
    setDraftTitle("");
    setDraftDesc("");
  };

  const handleUploadFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingMap(true);
    setMapError(null);
    try {
      const updated = await sidequestApi.uploadMapImage(game.id, file);
      onGameUpdated(updated);
      setShowMapModal(false);
    } catch (err) {
      setMapError(err instanceof Error ? err.message : "Failed to upload map image");
    } finally {
      setUploadingMap(false);
    }
  };

  const handleApplyMapUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    setUploadingMap(true);
    setMapError(null);
    try {
      const updated = await sidequestApi.updateGame(game.id, {
        map_image_url: mapUrlInput.trim(),
      });
      onGameUpdated(updated);
      setShowMapModal(false);
    } catch (err) {
      setMapError(err instanceof Error ? err.message : "Invalid map URL");
    } finally {
      setUploadingMap(false);
    }
  };

  const handleApplyEmbedUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    setUploadingMap(true);
    setMapError(null);
    try {
      const updated = await sidequestApi.updateGame(game.id, {
        map_embed_url: embedUrlInput.trim(),
      });
      onGameUpdated(updated);
      setShowMapModal(false);
    } catch (err) {
      setMapError(err instanceof Error ? err.message : "Invalid embed URL");
    } finally {
      setUploadingMap(false);
    }
  };

  const hasEmbedUrl = Boolean((game.map_embed_url || "").trim());

  const switchToAtlasMode = async () => {
    const fallbackMode = game.map_image_url
      ? "custom_image"
      : game.map_mode === "bellwright_svg"
      ? "bellwright_svg"
      : "grid";
    const updated = await sidequestApi.updateGame(game.id, { map_mode: fallbackMode });
    onGameUpdated(updated);
  };

  const switchToEmbedMode = async () => {
    if (game.map_embed_url) {
      const updated = await sidequestApi.updateGame(game.id, { map_mode: "embed_url" });
      onGameUpdated(updated);
    } else {
      setMapModalTab("embed");
      setShowMapModal(true);
    }
  };

  const handleQuickNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickNoteTitle.trim() || !quickNoteBody.trim()) return;
    setQuickNoteSaving(true);
    try {
      const created = await sidequestApi.addJournal(game.id, {
        title: quickNoteTitle.trim(),
        body: quickNoteBody.trim(),
        tags: ["embed-note"],
      });
      onJournalAdded?.(created);
      setQuickNoteTitle("");
      setQuickNoteBody("");
    } finally {
      setQuickNoteSaving(false);
    }
  };

  const measuredSummary = useMemo(() => {
    if (measurePts.length !== 2) return null;
    const [a, b] = measurePts;
    const dist = Math.round(Math.hypot(b.x - a.x, b.y - a.y));
    const dir = compassBetween(a.x, a.y, b.x, b.y);
    return { a, b, dist, dir };
  }, [measurePts]);

  const isEmbedMode = game.map_mode === "embed_url" && Boolean(game.map_embed_url);

  const openShopping = useMemo(
    () => shoppingList.filter((s) => !s.completed),
    [shoppingList]
  );
  const openQuests = useMemo(
    () => quests.filter((q) => q.status !== "completed").slice(0, 8),
    [quests]
  );

  // Highlighted farming pins matching unfinished Shopping List materials (recursively via recipes)
  const highlightedMatPinIds = useMemo(() => {
    const matchIds = new Set<string>();
    if (openShopping.length === 0) return matchIds;

    const terms = new Set<string>();
    const recipeByName = new Map(recipes.map((r) => [r.name.trim().toLowerCase(), r]));
    const visitedRecipes = new Set<string>();

    const collectTerms = (rawName: string) => {
      const low = rawName.trim().toLowerCase();
      if (!low || low.length < 3) return;
      terms.add(low);
      const rec = recipeByName.get(low);
      if (rec && !visitedRecipes.has(rec.id)) {
        visitedRecipes.add(rec.id);
        for (const ing of rec.ingredients) {
          collectTerms(ing.item_name);
        }
        for (const gs of rec.gather_sources || []) {
          const gLow = gs.trim().toLowerCase();
          if (gLow.length >= 3) terms.add(gLow);
        }
      }
    };

    for (const s of openShopping) {
      collectTerms(s.item_name);
    }

    const termArr = Array.from(terms);
    for (const p of layerPins) {
      const hay = `${p.title} ${p.category} ${p.description} ${p.notes}`.toLowerCase();
      if (termArr.some((t) => hay.includes(t) || (t.length >= 4 && t.endsWith("s") && hay.includes(t.slice(0, -1))))) {
        matchIds.add(p.id);
      }
    }
    return matchIds;
  }, [openShopping, recipes, layerPins]);

  const nearbyRadarItems = useMemo(() => {
    const candidates = visiblePins
      .filter((p) => !p.found)
      .map((p) => ({
        pin: p,
        distance: Math.hypot(p.x - nearAnchor.x, p.y - nearAnchor.y),
        direction: compassBetween(nearAnchor.x, nearAnchor.y, p.x, p.y),
        isHighlightedMat: highlightedMatPinIds.has(p.id),
      }))
      .sort((a, b) => a.distance - b.distance);
    return candidates.slice(0, 5);
  }, [visiblePins, nearAnchor.x, nearAnchor.y, highlightedMatPinIds]);

  const selectedPinRecipes = useMemo(() => {
    if (!selectedPin || recipes.length === 0) return [];
    const cat = selectedPin.category.trim().toLowerCase();
    const catStem = cat.replace(/\s+(ore|plants|herbs)$/i, "").replace(/(?:es|s)$/, "").trim();
    if (catStem.length < 3) return [];
    return recipes
      .filter((r) => {
        const matchIng = r.ingredients.some((ing) => {
          const iname = ing.item_name.toLowerCase();
          return iname.includes(cat) || iname.includes(catStem);
        });
        const matchNameOrStation =
          r.name.toLowerCase().includes(cat) || r.station.toLowerCase().includes(cat);
        return matchIng || matchNameOrStation;
      })
      .slice(0, 6);
  }, [selectedPin, recipes]);

  const companionPopout = (
    <aside
      onClick={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      className={
        popoutMode
          ? "w-full lg:w-80 shrink-0 h-full max-h-full bg-[#0d1424] border border-slate-800 rounded-xl shadow-xl flex flex-col overflow-hidden text-xs"
          : "absolute top-3 right-3 z-40 w-80 sm:w-88 max-h-[calc(100%-1.5rem)] bg-[#0d1424]/95 backdrop-blur-md border border-amber-500/45 rounded-xl shadow-2xl flex flex-col overflow-hidden text-xs"
      }
    >
      <div className="px-3.5 py-2.5 border-b border-slate-800 bg-slate-900/70 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-300">
          <ListChecks className="w-3.5 h-3.5" /> Companion Overlay
        </div>
        <button
          type="button"
          onClick={() => setCompanionOpen(false)}
          className="text-slate-400 hover:text-slate-100 p-0.5 rounded"
          title="Close Companion (Esc)"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
      <div className="p-3.5 space-y-4 overflow-y-auto">
        {/* Active Quests */}
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-300">
            <ListChecks className="w-3.5 h-3.5" /> Active Quests ({openQuests.length})
          </div>
          {openQuests.length === 0 ? (
            <div className="text-[11px] text-slate-500">All tracked quests completed.</div>
          ) : (
            <div className="space-y-1.5">
              {openQuests.map((q) => {
                const nextIdx = q.steps.findIndex((s) => !s.done);
                const nextStep = nextIdx >= 0 ? q.steps[nextIdx] : null;
                return (
                  <div key={q.id} className="bg-slate-900/70 border border-slate-800 rounded-lg p-2 space-y-1">
                    <div className="font-semibold text-slate-100">{q.title}</div>
                    {nextStep && onQuestUpdated && (
                      <button
                        type="button"
                        onClick={async () => {
                          const steps = q.steps.map((s, i) =>
                            i === nextIdx ? { ...s, done: true } : s
                          );
                          const updated = await sidequestApi.updateQuest(q.id, { steps });
                          onQuestUpdated(updated);
                        }}
                        className="w-full text-left flex items-center gap-1.5 text-[11px] text-slate-300 hover:text-emerald-300"
                      >
                        <span className="w-3.5 h-3.5 rounded border border-slate-600 shrink-0" />
                        <span className="truncate">{nextStep.text}</span>
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Shopping List */}
        <div className="space-y-2 border-t border-slate-800 pt-3">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-emerald-300">
            <ShoppingCart className="w-3.5 h-3.5" /> Shopping Queue ({openShopping.length})
          </div>
          {openShopping.length === 0 ? (
            <div className="text-[11px] text-slate-500">
              Pin items from Crafting Calculator to track materials here.
            </div>
          ) : (
            <div className="space-y-1">
              {openShopping.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={async () => {
                    await sidequestApi.updateShoppingItem(item.id, { completed: true });
                    onShoppingChanged?.();
                  }}
                  className="w-full flex items-center gap-2 px-2 py-1.5 rounded bg-slate-900/70 hover:bg-slate-800 border border-slate-800 text-left text-[11px] text-slate-200"
                >
                  <span className="w-3.5 h-3.5 rounded border border-slate-600 shrink-0" />
                  <span className="truncate">{item.item_name} x{item.quantity}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Quick Where I Left Off Note */}
        <form onSubmit={handleQuickNote} className="space-y-2 border-t border-slate-800 pt-3">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-cyan-300">
            <BookOpen className="w-3.5 h-3.5" /> Quick Journal Bookmark
          </div>
          <input
            value={quickNoteTitle}
            onChange={(e) => setQuickNoteTitle(e.target.value)}
            placeholder="Spot / Session title"
            className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-100"
          />
          <textarea
            rows={2}
            value={quickNoteBody}
            onChange={(e) => setQuickNoteBody(e.target.value)}
            placeholder="Coords, boss tips, or next session plan..."
            className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-100"
          />
          <button
            type="submit"
            disabled={quickNoteSaving || !quickNoteTitle.trim() || !quickNoteBody.trim()}
            className="w-full py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold disabled:opacity-50"
          >
            {quickNoteSaving ? "Saving..." : "Save Note"}
          </button>
        </form>
      </div>
    </aside>
  );

  return (
    <div
      className={
        popoutMode
          ? "flex-1 min-h-0 w-full bg-[#070b14] p-2 flex flex-col gap-2 overflow-hidden"
          : mapExpanded
          ? "fixed inset-0 z-50 bg-[#070b14] p-3 flex flex-col gap-3"
          : "space-y-3"
      }
    >
      {/* Top Dual-Mode Switcher & Map Controls */}
      <div
        className={`bg-[#0d1424] border border-slate-800 rounded-xl flex flex-wrap items-center justify-between gap-2 text-xs ${
          popoutMode ? "px-2.5 py-1.5 shrink-0" : "px-3.5 py-2.5"
        }`}
      >
        <div className="flex flex-wrap items-center gap-2">
          {popoutMode && games.length > 0 && onSelectGame && (
            <div className="inline-flex items-center gap-1.5">
              <Compass className="w-3.5 h-3.5 text-amber-400 shrink-0" />
              <select
                value={game.id}
                onChange={(e) => onSelectGame(e.target.value)}
                className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] font-bold text-slate-100 focus:outline-none focus:border-amber-500"
                title="Switch companion game"
              >
                {games.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.world_name})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => void switchToAtlasMode()}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                !isEmbedMode
                  ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Layers className="w-3.5 h-3.5" /> Sidequest Atlas
            </button>
            <button
              type="button"
              disabled={!hasEmbedUrl}
              onClick={() => void switchToEmbedMode()}
              title={
                hasEmbedUrl
                  ? "Switch to live embedded web map"
                  : "No live web embed configured — add a MapGenie URL via Map Art & Embed URL"
              }
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md font-semibold transition ${
                !hasEmbedUrl
                  ? "text-slate-600 opacity-50 cursor-not-allowed"
                  : isEmbedMode
                  ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Globe className="w-3.5 h-3.5" /> Live Web Embed
            </button>
          </div>

          {!isEmbedMode && !popoutMode && (
            <span className="text-[11px] text-slate-400 hidden sm:inline">
              Tip: Right-click anywhere on the map to drop a color-coded custom pin
            </span>
          )}

          {isEmbedMode && game.map_embed_url && (
            <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[10px] font-semibold text-cyan-300">
              {embedSourceLabel(game.map_embed_url)}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!popoutMode && (
            <>
              <button
                type="button"
                onClick={() => {
                  setImportModalTab("import");
                  setImportModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold"
              >
                <Database className="w-3.5 h-3.5" /> Import Data (FModel / JSON)
              </button>

              <button
                type="button"
                onClick={() => {
                  setMapModalTab(isEmbedMode ? "embed" : "image");
                  setShowMapModal(true);
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold"
              >
                <ImageIcon className="w-3.5 h-3.5" /> Map Art &amp; Embed URL
              </button>
            </>
          )}

          {popoutMode && Boolean(game.save_sync_provider) && onOpenSaveSync && (
            <button
              type="button"
              onClick={onOpenSaveSync}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-200 font-semibold"
              title="Sync local save progress"
            >
              <HardDrive className="w-3.5 h-3.5" /> Sync Save
            </button>
          )}

          <button
            type="button"
            onClick={() => setCompanionOpen((v) => !v)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
              companionOpen
                ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300"
            }`}
          >
            <ListChecks className="w-3.5 h-3.5" /> Companion
          </button>

          {isEmbedMode && game.map_embed_url && (
            <a
              href={game.map_embed_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
            >
              <ExternalLink className="w-3 h-3" /> Open in Tab
            </a>
          )}

          <div className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900 overflow-hidden">
            <button
              type="button"
              onClick={() => setLiveTrackEnabled((v) => !v)}
              title={
                game.live_position_provider
                  ? "Poll local autosave file every 5s or receive telemetry push"
                  : "Listen for live telemetry push or open setup"
              }
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 font-semibold transition ${
                liveTrackEnabled
                  ? "bg-sky-500/25 text-sky-200"
                  : "hover:bg-slate-800 text-slate-300"
              }`}
            >
              <Navigation className={`w-3.5 h-3.5 ${liveTrackEnabled ? "text-sky-400 animate-pulse" : ""}`} />
              {liveTrackEnabled ? "Live: ON" : "Live Player"}
            </button>
            {liveTrackEnabled && (
              <>
                <button
                  type="button"
                  onClick={() => setLiveFollow((v) => !v)}
                  className={`px-2 py-1 border-l border-slate-700 text-[10px] font-bold ${
                    liveFollow ? "bg-sky-500/15 text-sky-300" : "text-slate-400 hover:text-slate-200"
                  }`}
                  title="Auto-center camera when your character moves"
                >
                  {liveFollow ? "Follow" : "Free"}
                </button>
                <button
                  type="button"
                  onClick={() => setLiveUseAsAnchor((v) => !v)}
                  className={`px-2 py-1 border-l border-slate-700 text-[10px] font-bold ${
                    liveUseAsAnchor ? "bg-sky-500/20 text-sky-200" : "text-slate-400 hover:text-slate-200"
                  }`}
                  title="Measure POI distances and Resource Finder radius from your live player position"
                >
                  Near Me
                </button>
                <button
                  type="button"
                  onClick={() => setLiveTrailEnabled((v) => !v)}
                  className={`px-2 py-1 border-l border-slate-700 text-[10px] font-bold ${
                    liveTrailEnabled ? "bg-sky-500/15 text-sky-300" : "text-slate-400 hover:text-slate-200"
                  }`}
                  title="Show breadcrumb trail of recent tracked positions"
                >
                  Trail
                </button>
                <button
                  type="button"
                  onClick={() => setLiveSetupOpen((v) => !v)}
                  className={`px-2 py-1 border-l border-slate-700 text-[10px] font-bold ${
                    liveSetupOpen ? "bg-sky-500/25 text-sky-100" : "text-slate-400 hover:text-slate-200"
                  }`}
                  title="View live player source & local telemetry webhook setup"
                >
                  Setup
                </button>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setRadarOpen((v) => !v)}
            title="Toggle Live Nearby Proximity Radar (Hotkey: R)"
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
              radarOpen
                ? "bg-sky-500/20 border-sky-400/50 text-sky-200"
                : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300"
            }`}
          >
            <Radio className={`w-3.5 h-3.5 ${radarOpen ? "text-sky-300" : ""}`} /> Radar
          </button>

          {popoutMode ? (
            embeddedDeck ? null : (
              <>
                <button
                  type="button"
                  onClick={() => void toggleFullscreen()}
                  title={isFullscreen ? "Exit browser full screen" : "Fill entire 2560x720 monitor (borderless fullscreen)"}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold ${
                    isFullscreen
                      ? "bg-sky-500/20 border-sky-400/50 text-sky-200"
                      : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                  }`}
                >
                  {isFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
                  {isFullscreen ? "Exit Fullscreen" : "Fullscreen"}
                </button>

                <button
                  type="button"
                  onClick={() => void closePopoutWindow()}
                  title="Close pop-out companion window"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 font-semibold"
                >
                  <X className="w-3.5 h-3.5" /> Close
                </button>
              </>
            )
          ) : (
            <>
              <button
                type="button"
                onClick={openPopoutWindow}
                title="Pop out map into a separate window for a 2560x720 bottom monitor"
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold"
              >
                <Monitor className="w-3.5 h-3.5 text-sky-300" />
                Pop Out
              </button>

              <button
                type="button"
                onClick={() => setMapExpanded((v) => !v)}
                title={mapExpanded ? "Exit full-screen map (Esc)" : "Expand map & layers to fill screen"}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold ${
                  mapExpanded
                    ? "bg-sky-500/20 border-sky-400/50 text-sky-200"
                    : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                }`}
              >
                {mapExpanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
                {mapExpanded ? "Exit Full Screen" : "Expand Map"}
              </button>
            </>
          )}
        </div>
      </div>

      {/* LIVE WEB EMBED MODE (MapGenie) */}
      {isEmbedMode && game.map_embed_url ? (
        <div
          className={`relative flex flex-col lg:flex-row gap-3 ${
            fillViewport ? "flex-1 min-h-0" : "min-h-[680px]"
          }`}
        >
          <div
            className={`bg-[#0a0f17] border border-cyan-500/30 rounded-xl overflow-hidden flex flex-col ${
              fillViewport ? "flex-1 h-full min-h-0" : "flex-1 min-h-[680px]"
            }`}
          >
            <iframe
              src={game.map_embed_url}
              title={`${game.name} Interactive Map`}
              className={`w-full flex-1 border-0 bg-[#0a0f17] ${
                fillViewport ? "min-h-0" : "min-h-[640px]"
              }`}
              allowFullScreen
              loading="lazy"
              referrerPolicy="no-referrer"
            />
            <div className="px-3 py-1.5 bg-slate-950/90 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
              <span className="truncate max-w-xl">{game.map_embed_url}</span>
              <span>
                If a site blocks embedding, click <strong className="text-slate-200">Open in Tab</strong> or switch to{" "}
                <strong className="text-amber-300">Sidequest Atlas</strong>.
              </span>
            </div>
          </div>

          {companionOpen && companionPopout}
        </div>
      ) : (
        /* SIDEQUEST ATLAS MODE */
        <div
          className={`relative flex flex-col lg:flex-row gap-3 ${
            fillViewport ? "flex-1 min-h-0" : "min-h-[680px]"
          }`}
        >
          {/* Collapsible Left Sidebar with MapGenie Progress Bars */}
          {sidebarOpen ? (
            <aside
              className={`w-full ${popoutMode ? "lg:w-72" : "lg:w-80"} shrink-0 bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-col gap-3 overflow-y-auto ${
                fillViewport ? "h-full max-h-full" : "max-h-[760px]"
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-300">
                  <Layers className="w-4 h-4" /> Map Layers ({visiblePins.length}/{layerPins.length})
                </div>
                <button
                  type="button"
                  onClick={() => setSidebarOpen(false)}
                  className="p-1 rounded hover:bg-slate-800 text-slate-400"
                  title="Collapse sidebar"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
              </div>

              {/* Overall Progress Tracker Bar (MapGenie-style) */}
              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1.5">
                <div className="flex items-center justify-between text-[11px] tabular-nums">
                  <span className="text-slate-300 font-semibold">Discovery Progress</span>
                  <span className="text-emerald-300 font-bold">
                    {totalFoundCount}/{pins.length} ({totalFoundPct}%)
                  </span>
                </div>
                <div className="h-1.5 rounded-full bg-slate-950 overflow-hidden">
                  <div
                    className="h-full bg-emerald-400 transition-all"
                    style={{ width: `${totalFoundPct}%` }}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setActiveCategories(new Set(allCategories))}
                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold"
                >
                  All
                </button>
                <button
                  type="button"
                  onClick={() => setActiveCategories(new Set())}
                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 font-semibold"
                >
                  None
                </button>
                <button
                  type="button"
                  onClick={() => setHideFound((v) => !v)}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border font-semibold ${
                    hideFound
                      ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
                      : "bg-slate-900 border-slate-700 text-slate-400"
                  }`}
                >
                  {hideFound ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                  Hide found
                </button>
                <button
                  type="button"
                  onClick={() => setClusteringMode((m) => (m === "auto" ? "off" : "auto"))}
                  title="Auto-cluster dense nodes at wide zoom"
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border font-semibold ${
                    clusteringMode === "auto"
                      ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-400"
                  }`}
                >
                  Clusters: {clusteringMode === "auto" ? "Auto" : "Off"}
                </button>
              </div>

              <div className="space-y-2 text-xs">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    value={pinSearch}
                    onChange={(e) => setPinSearch(e.target.value)}
                    placeholder="Search pins or layers..."
                    className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-500"
                  />
                </div>
                {layerRegions.length > 0 && (
                  <select
                    value={regionFilter}
                    onChange={(e) => jumpToRegion(e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
                  >
                    <option value="All">All Regions ({layerRegions.length})</option>
                    {layerRegions.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                )}
                {levelBands.length > 0 && (
                  <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-2 space-y-1.5">
                    <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400 font-bold">
                      <span>Level Band Filter</span>
                      <button
                        type="button"
                        onClick={() => setLevelOutMode((m) => (m === "dim" ? "hide" : "dim"))}
                        className="text-amber-300 hover:underline normal-case font-semibold"
                        title="Toggle whether out-of-band pins are dimmed or hidden"
                      >
                        Out: {levelOutMode === "dim" ? "Dimmed" : "Hidden"}
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      <button
                        type="button"
                        onClick={() => setLevelBandId("All")}
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${
                          levelBandId === "All"
                            ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                            : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        All
                      </button>
                      {levelBands.map((band) => (
                        <button
                          key={band.id}
                          type="button"
                          onClick={() => setLevelBandId(band.id)}
                          className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${
                            levelBandId === band.id
                              ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                              : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {band.label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-3 pt-1">
                {groupedCategories.map(([group, catItems]) => {
                  const catNames = catItems.map((c) => c.category);
                  const anyOn = catNames.some((c) => activeCategories.has(c));
                  return (
                    <div key={group} className="space-y-1.5">
                      <div className="flex items-center justify-between text-[10px] uppercase tracking-wider font-bold text-slate-400">
                        <span>{group}</span>
                        <button
                          type="button"
                          onClick={() => toggleGroup(catNames)}
                          className="text-amber-300 hover:underline font-medium normal-case"
                        >
                          {anyOn ? "Hide all" : "Show all"}
                        </button>
                      </div>
                      <div className="grid grid-cols-2 gap-1.5">
                        {catItems.map((c) => {
                          const on = activeCategories.has(c.category);
                          const pct = c.count > 0 ? Math.round((c.foundCount / c.count) * 100) : 0;
                          return (
                            <button
                              key={c.category}
                              type="button"
                              onClick={() =>
                                setActiveCategories((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(c.category)) next.delete(c.category);
                                  else next.add(c.category);
                                  return next;
                                })
                              }
                              className={`px-2 py-1.5 rounded-lg border text-left text-[11px] space-y-1 transition ${
                                on
                                  ? "bg-amber-500/15 border-amber-500/40 text-amber-100"
                                  : "bg-slate-900/60 border-slate-800 text-slate-500"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-1">
                                <span className="truncate">{c.category}</span>
                                <span className="text-[10px] opacity-80 tabular-nums">
                                  {c.foundCount > 0 ? `${c.foundCount}/${c.count}` : c.count}
                                </span>
                              </div>
                              {c.foundCount > 0 && (
                                <div className="h-0.5 rounded-full bg-slate-900 overflow-hidden">
                                  <div className="h-full bg-emerald-400" style={{ width: `${pct}%` }} />
                                </div>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </aside>
          ) : (
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="self-start px-2.5 py-2 rounded-xl bg-[#0d1424] border border-slate-800 text-amber-300 hover:bg-slate-800 flex items-center gap-1 text-xs font-semibold"
            >
              <ChevronRight className="w-4 h-4" /> Layers
            </button>
          )}

          {/* Map Canvas Container */}
          <div className={`flex-1 min-w-0 flex flex-col lg:flex-row gap-3 ${fillViewport ? "h-full min-h-0" : ""}`}>
            <div
              ref={canvasRef}
              onMouseDown={handleCanvasMouseDown}
              onMouseMove={handleCanvasMouseMove}
              onMouseUp={handleCanvasMouseUp}
              onContextMenu={handleCanvasContextMenu}
              onMouseLeave={() => {
                dragRef.current.active = false;
              }}
              onWheel={handleWheel}
              className={`relative flex-1 ${
                fillViewport ? "h-full min-h-0" : "min-h-[620px]"
              } bg-[#0a0f17] border border-slate-800 rounded-xl overflow-hidden select-none ${
                toolMode !== "inspect" ? "cursor-crosshair" : "cursor-grab active:cursor-grabbing"
              }`}
            >
              {/* Top-left Mode Status Banner + Region Quick-Jump Strip */}
              <div className="absolute top-3 left-3 right-3 z-20 flex flex-col gap-1.5 pointer-events-none">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setBaseManagerOpen((v) => !v);
                      }}
                      className="pointer-events-auto inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/90 hover:bg-slate-900 border border-amber-500/35 text-[11px] font-semibold text-amber-200 backdrop-blur-xs"
                      title="Manage primary & satellite bases"
                    >
                      <Flag className="w-3 h-3 text-amber-400" />
                      {activeSubMap ? activeSubMap.name : game.world_name} · {activeBase.label} ({Math.round(activeBase.x)}, {Math.round(activeBase.y)})
                      {bases.length > 1 && (
                        <span className="ml-0.5 px-1 rounded bg-amber-500/20 text-[9px]">{bases.length}</span>
                      )}
                    </button>
                    {shouldCluster && (
                      <span className="px-2 py-1 rounded-lg bg-slate-950/85 border border-cyan-500/35 text-[10px] font-semibold text-cyan-200 tabular-nums">
                        {visiblePins.length.toLocaleString()} pins · {renderedItems.length} markers/clusters
                      </span>
                    )}
                    {toolMode !== "inspect" && (
                      <span className="px-2.5 py-1 rounded-lg bg-amber-500 text-slate-950 text-[11px] font-bold">
                        {toolMode === "add_pin"
                          ? "Click map to place custom pin"
                          : toolMode === "set_base"
                          ? `Click map to move '${activeBase.label}'`
                          : toolMode === "add_base"
                          ? "Click map to drop new satellite base"
                          : toolMode === "calibrate_p1"
                          ? "Click Landmark 1 on the map to capture its map coordinates"
                          : toolMode === "calibrate_p2"
                          ? "Click Landmark 2 on the map to capture its map coordinates"
                          : "Click 2 points on map to measure distance"}
                      </span>
                    )}
                    {measuredSummary && (
                      <span className="px-2.5 py-1 rounded-lg bg-cyan-500/90 text-slate-950 text-[11px] font-bold">
                        Distance: {measuredSummary.dist} units {measuredSummary.dir}
                      </span>
                    )}
                    {liveTrackEnabled && livePos?.active && typeof livePos.x === "number" && typeof livePos.y === "number" && (
                      <div className="pointer-events-auto inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-sky-500/20 border border-sky-400/50 text-sky-100 text-[11px] font-semibold backdrop-blur-xs tabular-nums">
                        <span>
                          Player: ({Math.round(livePos.x)}, {Math.round(livePos.y)})
                          {livePos.world_name ? ` · ${livePos.world_name}` : ""}
                          {livePos.modified_at ? ` · ${formatRelativeAge(livePos.modified_at, liveNowMs)}` : ""}
                        </span>
                        {liveTrail.length >= 2 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setLiveTrail([]);
                            }}
                            className="px-1.5 py-0.5 rounded bg-sky-950/80 hover:bg-sky-900 border border-sky-400/40 text-[10px] text-sky-200"
                            title="Clear recorded movement trail"
                          >
                            Clear Trail
                          </button>
                        )}
                      </div>
                    )}
                    {liveTrackEnabled && !livePos?.active && (
                      <div className="pointer-events-auto inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-950/90 border border-sky-500/40 text-sky-200 text-[11px] font-medium backdrop-blur-xs">
                        <span>Live Player: waiting for autosave or telemetry...</span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setLiveSetupOpen(true);
                          }}
                          className="text-sky-300 hover:underline font-bold"
                        >
                          Setup
                        </button>
                      </div>
                    )}
                    {habitatPals.length > 0 && onSelectHabitatPal && (
                      <div
                        onClick={(e) => e.stopPropagation()}
                        onMouseDown={(e) => e.stopPropagation()}
                        className="pointer-events-auto inline-flex items-center gap-1.5 px-2 py-1 rounded-lg bg-slate-950/90 border border-emerald-500/40 text-[11px] text-emerald-200"
                      >
                        <Flame className="w-3 h-3 text-emerald-400 shrink-0" />
                        <select
                          value={habitatPalId ?? ""}
                          onChange={(e) => onSelectHabitatPal(e.target.value || null)}
                          className="bg-transparent text-emerald-200 font-semibold focus:outline-none max-w-[165px]"
                          title="Overlay Wild Creature Habitat Heatmap"
                        >
                          <option value="" className="bg-slate-950 text-slate-300">
                            Habitat Heatmap...
                          </option>
                          {habitatPals.map((hp) => (
                            <option key={hp.id} value={hp.id} className="bg-slate-950 text-slate-100">
                              #{hp.zukan_label} {hp.name} ({hp.habitat_count})
                            </option>
                          ))}
                        </select>
                        {activeHabitatPal && (
                          <button
                            type="button"
                            onClick={() => onSelectHabitatPal(null)}
                            className="text-emerald-300 hover:text-white"
                            title="Clear Habitat Heatmap"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Feature 6: Sub-Map Layer Switcher */}
                  {subMaps.length > 1 && (
                    <div
                      onClick={(e) => e.stopPropagation()}
                      onMouseDown={(e) => e.stopPropagation()}
                      className="pointer-events-auto flex items-center gap-1 bg-slate-950/90 border border-slate-700 rounded-lg p-0.5 text-[11px]"
                    >
                      {subMaps.map((sm) => {
                        const cnt = pins.filter((p) => (p.map_layer || "main") === sm.id).length;
                        const active = sm.id === activeSubMapId;
                        return (
                          <button
                            key={sm.id}
                            type="button"
                            onClick={() => {
                              setActiveSubMapId(sm.id);
                              setRegionFilter("All");
                              setLevelBandId("All");
                              setSelectedPinId(null);
                              setZoom(1.1);
                              setPan({ x: 0, y: 0 });
                            }}
                            className={`px-2.5 py-1 rounded-md font-semibold transition ${
                              active ? "bg-sky-500/25 text-sky-200 border border-sky-400/40" : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            {sm.name} <span className="opacity-70 text-[10px]">({cnt})</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Feature 2: Region Quick-Jump Pills */}
                {layerRegions.length > 1 && (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    onMouseDown={(e) => e.stopPropagation()}
                    className="pointer-events-auto flex items-center gap-1 overflow-x-auto pb-0.5 no-scrollbar"
                  >
                    <button
                      type="button"
                      onClick={() => jumpToRegion("All")}
                      className={`shrink-0 px-2 py-0.5 rounded-full text-[10px] font-semibold border backdrop-blur-xs transition ${
                        regionFilter === "All"
                          ? "bg-amber-500/25 border-amber-400/50 text-amber-200"
                          : "bg-slate-950/75 border-slate-800 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      All World
                    </button>
                    {layerRegions.map((reg) => (
                      <button
                        key={reg}
                        type="button"
                        onClick={() => jumpToRegion(reg)}
                        className={`shrink-0 px-2 py-0.5 rounded-full text-[10px] font-semibold border backdrop-blur-xs transition ${
                          regionFilter === reg
                            ? "bg-amber-500/25 border-amber-400/50 text-amber-200"
                            : "bg-slate-950/75 border-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {reg}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Platform Live Player Setup Popover */}
              {liveSetupOpen && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  onMouseDown={(e) => e.stopPropagation()}
                  className="absolute top-14 right-3 z-35 w-[340px] max-w-[calc(100%-1.5rem)] bg-[#0d1424]/95 backdrop-blur-md border border-sky-500/45 rounded-xl p-3 shadow-2xl space-y-2.5 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-sky-300 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                      <Navigation className="w-3.5 h-3.5" /> Live Player Feed
                    </span>
                    <button
                      type="button"
                      onClick={() => setLiveSetupOpen(false)}
                      className="text-slate-400 hover:text-slate-200"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800 space-y-1 text-[11px]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-400">Source:</span>
                      <span className="font-semibold text-sky-200">
                        {livePos?.provider_label ||
                          (game.live_position_provider
                            ? `${game.live_position_provider} (.sav)`
                            : "Local Telemetry Push")}
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-400">Status:</span>
                      <span className="font-semibold text-slate-200 tabular-nums">
                        {livePos?.active && typeof livePos.x === "number" && typeof livePos.y === "number"
                          ? `Active (${livePos.mode || "live"}) · (${Math.round(livePos.x)}, ${Math.round(livePos.y)})`
                          : "Listening every 5s"}
                      </span>
                    </div>
                  </div>

                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[10px] text-slate-400">
                      <span>Push coords via local script / mod:</span>
                      <button
                        type="button"
                        onClick={() => {
                          const endpoint = `${window.location.origin}/api/sidequest/games/${encodeURIComponent(game.id)}/live-position`;
                          const snippet = `POST ${endpoint}\n{"x": 500, "y": 500, "heading": 90}`;
                          navigator.clipboard?.writeText(snippet);
                          setLiveCopiedSnippet(true);
                          window.setTimeout(() => setLiveCopiedSnippet(false), 1500);
                        }}
                        className="text-sky-300 hover:underline inline-flex items-center gap-1 font-semibold"
                      >
                        <Copy className="w-3 h-3" /> {liveCopiedSnippet ? "Copied!" : "Copy"}
                      </button>
                    </div>
                    <pre className="p-2 rounded-lg bg-slate-950 border border-slate-800 text-[10px] text-sky-200 font-mono overflow-x-auto leading-relaxed">
{`POST /api/sidequest/games/${game.id}/live-position
{"x": 500, "y": 500, "heading": 90}
// or {"world_x": ..., "world_y": ...}`}
                    </pre>
                  </div>

                  {livePos?.active && livePos.mode === "telemetry_push" && (
                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={async () => {
                          await sidequestApi.clearLivePosition(game.id);
                          prevLivePosRef.current = null;
                          const refreshed = await sidequestApi.getLivePosition(game.id);
                          setLivePos(refreshed);
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-[11px] font-semibold text-rose-200"
                      >
                        <Trash2 className="w-3 h-3" /> Clear Pushed Fix
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Feature 5: Multi-Base Popover Manager */}
              {baseManagerOpen && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  onMouseDown={(e) => e.stopPropagation()}
                  className="absolute top-14 left-3 z-35 w-80 bg-[#0d1424]/95 backdrop-blur-md border border-amber-500/45 rounded-xl p-3 shadow-2xl space-y-2.5 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-amber-300 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                      <Flag className="w-3.5 h-3.5" /> Base Locations ({bases.length})
                    </span>
                    <button type="button" onClick={() => setBaseManagerOpen(false)} className="text-slate-400 hover:text-slate-200">
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <div className="space-y-1.5 max-h-56 overflow-y-auto pr-0.5">
                    {bases.map((b) => {
                      const isActive = b.id === activeBase.id;
                      const sw = PIN_COLOR_SWATCHES[b.color] ?? PIN_COLOR_SWATCHES.amber;
                      return (
                        <div
                          key={b.id}
                          className={`p-2 rounded-lg border space-y-1.5 ${
                            isActive ? "bg-amber-500/12 border-amber-500/45" : "bg-slate-900/75 border-slate-800"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            {editingBaseLabelId === b.id ? (
                              <div className="flex items-center gap-1 flex-1">
                                <input
                                  autoFocus
                                  value={editingBaseLabelVal}
                                  onChange={(e) => setEditingBaseLabelVal(e.target.value)}
                                  className="flex-1 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-100 text-[11px]"
                                />
                                <button
                                  type="button"
                                  onClick={async () => {
                                    const next = bases.map((x) =>
                                      x.id === b.id ? { ...x, label: editingBaseLabelVal.trim() || x.label } : x
                                    );
                                    setEditingBaseLabelId(null);
                                    await saveBases(next);
                                  }}
                                  className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-semibold"
                                >
                                  Save
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => {
                                  if ((b.map_layer || "main") !== activeSubMapId) {
                                    setActiveSubMapId(b.map_layer || "main");
                                  }
                                  setActiveBaseId(b.id);
                                }}
                                className="flex items-center gap-1.5 text-left flex-1 min-w-0"
                              >
                                <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${sw.chip}`} />
                                <span className="font-semibold text-slate-100 truncate">{b.label}</span>
                                <span className="text-[10px] text-slate-500 tabular-nums shrink-0">
                                  ({Math.round(b.x)}, {Math.round(b.y)})
                                </span>
                              </button>
                            )}
                            <div className="flex items-center gap-1 shrink-0">
                              <button
                                type="button"
                                title={b.is_primary ? "Primary Base" : "Make Primary"}
                                onClick={async () => {
                                  const next = bases.map((x) => ({ ...x, is_primary: x.id === b.id }));
                                  await saveBases(next, b.id);
                                }}
                                className={`p-0.5 rounded ${b.is_primary ? "text-amber-300" : "text-slate-500 hover:text-amber-200"}`}
                              >
                                <Star className="w-3 h-3 fill-current" />
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingBaseLabelId(b.id);
                                  setEditingBaseLabelVal(b.label);
                                }}
                                className="text-[10px] text-slate-400 hover:text-slate-200 px-1"
                              >
                                Edit
                              </button>
                              {bases.length > 1 && (
                                <button
                                  type="button"
                                  title="Delete base"
                                  onClick={async () => {
                                    const remaining = bases.filter((x) => x.id !== b.id);
                                    if (remaining.length > 0 && !remaining.some((x) => x.is_primary)) {
                                      remaining[0] = { ...remaining[0], is_primary: true };
                                    }
                                    await saveBases(remaining, remaining[0]?.id);
                                  }}
                                  className="p-0.5 text-slate-500 hover:text-rose-400"
                                >
                                  <Trash2 className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                          </div>
                          <div className="flex items-center justify-between gap-2 text-[10px]">
                            <div className="flex items-center gap-1">
                              {Object.entries(PIN_COLOR_SWATCHES).map(([ck, csw]) => (
                                <button
                                  key={ck}
                                  type="button"
                                  onClick={async () => {
                                    const next = bases.map((x) => (x.id === b.id ? { ...x, color: ck } : x));
                                    await saveBases(next);
                                  }}
                                  className={`w-3 h-3 rounded-full ${csw.chip} ${
                                    b.color === ck ? "ring-1 ring-white" : "opacity-55 hover:opacity-100"
                                  }`}
                                />
                              ))}
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                setActiveBaseId(b.id);
                                setToolMode("set_base");
                                setBaseManagerOpen(false);
                              }}
                              className="text-amber-300 hover:underline"
                            >
                              Move on map
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  <div className="flex gap-1.5 pt-1 border-t border-slate-800">
                    <input
                      value={newBaseDraftName}
                      onChange={(e) => setNewBaseDraftName(e.target.value)}
                      placeholder="New outpost name..."
                      className="flex-1 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 text-[11px]"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        setToolMode("add_base");
                        setBaseManagerOpen(false);
                      }}
                      className="px-2.5 py-1 rounded bg-amber-500 text-slate-950 font-bold text-[11px]"
                    >
                      + Drop Base
                    </button>
                  </div>
                </div>
              )}

              {/* Scaled Square Map Stage */}
              <div
                ref={stageRef}
                className="absolute left-1/2 top-1/2"
                style={{
                  width: fillViewport ? undefined : "min(92vw, 680px)",
                  height: fillViewport ? "min(92vw, calc(100% - 12px), 900px)" : "min(92vw, 680px)",
                  aspectRatio: fillViewport ? "1 / 1" : undefined,
                  transform: `translate(-50%, -50%) translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                  transformOrigin: "center center",
                }}
              >
                <KarveniaSvgMap
                  mapMode={game.map_mode}
                  mapImageUrl={activeSubMap?.image_url || game.map_image_url}
                  worldName={activeSubMap?.name || game.world_name}
                  regions={layerRegions.length > 0 ? layerRegions : game.regions}
                />

                <svg
                  viewBox="0 0 1000 1000"
                  className="absolute inset-0 w-full h-full pointer-events-none"
                >
                  {finderOpen && (
                    <circle
                      cx={nearAnchor.x}
                      cy={nearAnchor.y}
                      r={finderRadius}
                      fill={nearAnchor.isPlayer ? "#38bdf8" : "#fbbf24"}
                      fillOpacity="0.06"
                      stroke={nearAnchor.isPlayer ? "#38bdf8" : "#fbbf24"}
                      strokeWidth={2.5 / Math.sqrt(Math.max(1, zoom))}
                      strokeDasharray="8 6"
                    />
                  )}
                  {liveTrackEnabled &&
                    liveTrailEnabled &&
                    liveTrail.filter((pt) => subMaps.length === 0 || pt.layer === activeSubMapId).length >= 2 && (
                      <polyline
                        points={liveTrail
                          .filter((pt) => subMaps.length === 0 || pt.layer === activeSubMapId)
                          .map((pt) => `${pt.x},${pt.y}`)
                          .join(" ")}
                        fill="none"
                        stroke="#38bdf8"
                        strokeOpacity="0.55"
                        strokeWidth={2.4 / Math.sqrt(Math.max(1, zoom))}
                        strokeDasharray="4 4"
                        strokeLinejoin="round"
                        strokeLinecap="round"
                      />
                    )}
                  {optimizedRoute.ordered.length > 0 && (
                    <>
                      <polyline
                        points={[
                          `${activeBase.x},${activeBase.y}`,
                          ...optimizedRoute.ordered.map((s) => `${s.x},${s.y}`),
                        ].join(" ")}
                        fill="none"
                        stroke="#34d399"
                        strokeOpacity="0.88"
                        strokeWidth={3 / Math.sqrt(Math.max(1, zoom))}
                        strokeLinejoin="round"
                        strokeLinecap="round"
                      />
                      {routeReturnToBase && (
                        <line
                          x1={optimizedRoute.ordered[optimizedRoute.ordered.length - 1].x}
                          y1={optimizedRoute.ordered[optimizedRoute.ordered.length - 1].y}
                          x2={activeBase.x}
                          y2={activeBase.y}
                          stroke="#34d399"
                          strokeOpacity="0.6"
                          strokeWidth={2.2 / Math.sqrt(Math.max(1, zoom))}
                          strokeDasharray="6 5"
                        />
                      )}
                    </>
                  )}
                  {measuredSummary && (
                    <line
                      x1={measuredSummary.a.x}
                      y1={measuredSummary.a.y}
                      x2={measuredSummary.b.x}
                      y2={measuredSummary.b.y}
                      stroke="#38bdf8"
                      strokeWidth={3 / Math.sqrt(Math.max(1, zoom))}
                      strokeDasharray="6 4"
                    />
                  )}
                  {activeHabitatPoints.length > 0 && (
                    <g>
                      <defs>
                        <radialGradient id="sqHabitatHeat" cx="50%" cy="50%" r="50%">
                          <stop offset="0%" stopColor="#10b981" stopOpacity="0.68" />
                          <stop offset="55%" stopColor="#34d399" stopOpacity="0.28" />
                          <stop offset="100%" stopColor="#10b981" stopOpacity="0" />
                        </radialGradient>
                      </defs>
                      {activeHabitatPoints.map((pt, idx) => {
                        const r = Math.min(34, 12 + Math.sqrt(pt.count) * 4.5);
                        return (
                          <g key={`hab-${idx}`}>
                            <circle
                              cx={pt.x}
                              cy={pt.y}
                              r={r}
                              fill="url(#sqHabitatHeat)"
                            />
                            <circle
                              cx={pt.x}
                              cy={pt.y}
                              r={Math.max(2.6, 4.2 / Math.sqrt(Math.max(1, zoom)))}
                              fill="#34d399"
                              fillOpacity={0.9}
                              stroke="#022c22"
                              strokeWidth={0.9 / Math.sqrt(Math.max(1, zoom))}
                            >
                              <title>
                                {`${activeHabitatPal?.name ?? "Creature"} · Lv ${pt.min_lv}–${pt.max_lv} (${pt.count} spawn${pt.count === 1 ? "" : "s"})`}
                              </title>
                            </circle>
                          </g>
                        );
                      })}
                    </g>
                  )}
                </svg>

                {/* Live Character Beacon */}
                {liveTrackEnabled &&
                  livePos?.active &&
                  typeof livePos.x === "number" &&
                  typeof livePos.y === "number" &&
                  (subMaps.length === 0 || (livePos.map_layer || "main") === activeSubMapId) && (
                    <div
                      style={{
                        left: `${(livePos.x / 1000) * 100}%`,
                        top: `${(livePos.y / 1000) * 100}%`,
                        transform: `translate(-50%, -50%) scale(${markerScale})`,
                      }}
                      className="absolute z-35 pointer-events-none"
                    >
                      <span className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-8 h-8 rounded-full bg-sky-400/60 animate-ping" />
                      <div
                        style={{ boxShadow: "0 0 14px 4px rgba(56,189,248,0.9)" }}
                        className="relative w-5 h-5 rounded-full bg-sky-400 border-2 border-white text-slate-950 flex items-center justify-center shadow-xl"
                      >
                        {typeof livePos.heading === "number" ? (
                          <svg
                            viewBox="0 0 16 16"
                            style={{ transform: `rotate(${Math.round(livePos.heading)}deg)` }}
                            className="w-3.5 h-3.5"
                          >
                            <polygon points="8,1.5 13.5,13.5 8,10.5 2.5,13.5" fill="currentColor" />
                          </svg>
                        ) : (
                          <Navigation className="w-3 h-3" />
                        )}
                      </div>
                      <div className="absolute left-1/2 -translate-x-1/2 top-5.5 px-1.5 py-0.5 rounded bg-sky-950/95 border border-sky-400/60 text-[9px] font-bold text-sky-200 whitespace-nowrap shadow">
                        You
                      </div>
                    </div>
                  )}

                {/* Base Markers (Primary + Satellites) */}
                {layerBases.map((b) => {
                  const isActiveBase = b.id === activeBase.id;
                  const bSw = PIN_COLOR_SWATCHES[b.color] ?? PIN_COLOR_SWATCHES.amber;
                  return (
                    <div
                      key={b.id}
                      style={{
                        left: `${(b.x / 1000) * 100}%`,
                        top: `${(b.y / 1000) * 100}%`,
                        transform: `translate(-50%, -50%) scale(${markerScale})`,
                      }}
                      className={`absolute ${isActiveBase ? "z-25" : "z-15"}`}
                    >
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setActiveBaseId(b.id);
                        }}
                        title={`${b.label}${b.is_primary ? " (Primary Base)" : " (Satellite Base)"} — click to set active`}
                        className={`w-5 h-5 rounded-full ${bSw.chip} border-2 border-slate-950 shadow-lg flex items-center justify-center text-slate-950 transition-transform hover:scale-120 ${
                          isActiveBase ? "ring-2 ring-white" : "opacity-80"
                        }`}
                      >
                        <Flag className="w-3 h-3" />
                      </button>
                      {(isActiveBase || labelMode === "on" || zoom >= 3.0) && (
                        <div className="pointer-events-none absolute left-1/2 -translate-x-1/2 top-5.5 px-1.5 py-0.5 rounded bg-slate-950/90 border border-amber-500/40 text-[9px] font-bold text-amber-200 whitespace-nowrap shadow">
                          {b.label}
                        </div>
                      )}
                    </div>
                  );
                })}

                {/* Numbered Route Stop Badges */}
                {optimizedRoute.legs.map((leg) => {
                  const done = routeCheckedIds.has(leg.pin.id);
                  return (
                    <div
                      key={`rbadge-${leg.pin.id}`}
                      style={{
                        left: `${(leg.pin.x / 1000) * 100}%`,
                        top: `${(leg.pin.y / 1000) * 100}%`,
                        transform: `translate(2px, -18px) scale(${markerScale})`,
                      }}
                      className="absolute z-25 pointer-events-none"
                    >
                      <span
                        className={`w-4 h-4 rounded-full text-[9px] font-black flex items-center justify-center border shadow ${
                          done
                            ? "bg-slate-700 border-slate-400 text-slate-300"
                            : "bg-emerald-400 border-slate-950 text-slate-950"
                        }`}
                      >
                        {leg.index}
                      </span>
                    </div>
                  );
                })}

                {/* Pins & Spatial Clusters */}
                {renderedItems.map((item) => {
                  if (item.kind === "cluster") {
                    const cls =
                      GROUP_DOT_COLORS[item.group] ?? "bg-amber-400 border-amber-100 text-slate-950";
                    return (
                      <div
                        key={item.id}
                        style={{
                          left: `${(item.x / 1000) * 100}%`,
                          top: `${(item.y / 1000) * 100}%`,
                          transform: `translate(-50%, -50%) scale(${markerScale})`,
                        }}
                        className="absolute z-15"
                      >
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            const nextZoom = Math.min(MAX_ZOOM, Math.max(zoom * 1.8, 2.5));
                            const stageSize = stageRef.current?.offsetWidth ?? 680;
                            setZoom(Number(nextZoom.toFixed(2)));
                            setPan({
                              x: ((500 - item.x) / 1000) * stageSize * nextZoom,
                              y: ((500 - item.y) / 1000) * stageSize * nextZoom,
                            });
                          }}
                          title={`${item.count} markers in cluster (click to zoom)`}
                          className={`min-w-[22px] h-[22px] px-1 rounded-full border text-[9px] font-extrabold flex items-center justify-center shadow-lg transition-transform hover:scale-115 ${cls}`}
                        >
                          {item.count}
                        </button>
                      </div>
                    );
                  }
                  const p = item.pin;
                  const swatch = p.color && PIN_COLOR_SWATCHES[p.color];
                  const cls = swatch
                    ? swatch.dot
                    : GROUP_DOT_COLORS[p.group_name] ?? "bg-slate-200 border-slate-900 text-slate-950";
                  const isSelected = selectedPinId === p.id;
                  const isJustDropped = recentlyDroppedPinId === p.id;
                  const isHighlightedMat = highlightNeededMats && highlightedMatPinIds.has(p.id);
                  const isDimmedByMat = highlightNeededMats && highlightedMatPinIds.size > 0 && !isHighlightedMat && !isSelected;
                  const isHovered = hoveredPinId === p.id;
                  const glowColor = isHighlightedMat
                    ? "rgba(52,211,153,0.95)"
                    : PIN_GLOW_HEX[p.color || ""] ?? "rgba(251,191,36,0.9)";
                  const pinShadow =
                    isJustDropped || isHighlightedMat
                      ? `0 0 14px 4px ${glowColor}, 0 0 28px 8px ${glowColor}`
                      : p.is_custom
                      ? `0 0 10px 2px ${glowColor}`
                      : undefined;
                  const lvlState = pinMatchesLevelBand(p, activeLevelBand);
                  const isDimmedByLevel = levelOutMode === "dim" && lvlState === "outside";
                  const showAutoLabel =
                    !isHovered &&
                    ((labelMode === "on" && renderedItems.length <= 50) ||
                      (labelMode === "auto" && zoom >= 4.0 && renderedItems.length <= 65));
                  return (
                    <div
                      key={p.id}
                      style={{
                        left: `${(p.x / 1000) * 100}%`,
                        top: `${(p.y / 1000) * 100}%`,
                        transform: `translate(-50%, -50%) scale(${markerScale})`,
                      }}
                      className={`absolute ${isHovered || isJustDropped || isHighlightedMat ? "z-30" : isSelected ? "z-20" : "z-10"}`}
                    >
                      {(isJustDropped || isHighlightedMat) && (
                        <>
                          <span
                            aria-hidden="true"
                            style={{ backgroundColor: glowColor }}
                            className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-8 h-8 rounded-full opacity-55 animate-ping"
                          />
                          <span
                            aria-hidden="true"
                            style={{ backgroundColor: glowColor }}
                            className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-6 h-6 rounded-full opacity-50 blur-[3px]"
                          />
                        </>
                      )}
                      {isHovered && (
                        <div className="pointer-events-none absolute left-1/2 -translate-x-1/2 bottom-5 px-2 py-0.5 rounded-md bg-slate-950/95 border border-slate-700 text-[10px] font-semibold text-slate-100 whitespace-nowrap shadow-xl flex items-center gap-1.5">
                          <span>{p.title}</span>
                          {p.difficulty && (
                            <span className="text-[9px] text-rose-300 font-bold">{p.difficulty}</span>
                          )}
                        </div>
                      )}
                      <button
                        type="button"
                        onMouseEnter={() => setHoveredPinId(p.id)}
                        onMouseLeave={() => setHoveredPinId((cur) => (cur === p.id ? null : cur))}
                        onClick={(e) => {
                          e.stopPropagation();
                          if (toolMode !== "inspect") return;
                          setSelectedPinId(p.id);
                        }}
                        title={`${p.title} (${p.category})`}
                        style={pinShadow ? { boxShadow: pinShadow } : undefined}
                        className={`relative ${
                          p.icon_url ? "w-5 h-5 overflow-hidden bg-slate-950" : "w-3.5 h-3.5 text-[7px] leading-none font-bold"
                        } rounded-full border flex items-center justify-center shadow transition-transform hover:scale-135 ${cls} ${
                          isDimmedByLevel
                            ? "opacity-15"
                            : isDimmedByMat
                            ? "opacity-30"
                            : p.found
                            ? "opacity-45"
                            : ""
                        } ${isSelected ? "ring-2 ring-white scale-135" : ""}`}
                      >
                        {p.icon_url ? (
                          <img src={p.icon_url} alt="" loading="lazy" className="w-full h-full object-cover" />
                        ) : (
                          pinGlyph(p.category, p.group_name)
                        )}
                      </button>
                      {showAutoLabel && !isDimmedByLevel && (
                        <div className="pointer-events-none absolute left-1/2 -translate-x-1/2 top-4 px-1.5 py-0.5 rounded bg-slate-950/85 text-[9px] font-medium text-slate-200 whitespace-nowrap shadow">
                          {p.title}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Selected Pin Popup Card (Extracted) */}
              {selectedPin && (
                <SidequestMapPinPopup
                  pin={selectedPin}
                  nearAnchor={nearAnchor}
                  activeBase={activeBase}
                  pinRecipes={selectedPinRecipes}
                  routeStopIds={routeStopIds}
                  colorSwatches={PIN_COLOR_SWATCHES}
                  copiedId={copiedId}
                  setCopiedId={setCopiedId}
                  pinNotesDraft={pinNotesDraft}
                  setPinNotesDraft={setPinNotesDraft}
                  compassBetween={compassBetween}
                  onPinUpdated={onPinUpdated}
                  onPinDeleted={onPinDeleted}
                  onToggleRoute={togglePinInRoute}
                  onMoveBase={moveActiveBaseTo}
                  onAddSatelliteBase={addSatelliteBaseAt}
                  onOpenRecipe={onOpenRecipe}
                  onClose={() => setSelectedPinId(null)}
                />
              )}

              {/* Live Proximity Radar, Farm/Quests HUD & Hotkeys Legend */}
              <SidequestMapHudOverlays
                nearAnchorLabel={nearAnchor.label}
                isLivePlayerAnchor={Boolean(nearAnchor.isPlayer)}
                radarOpen={radarOpen}
                onCloseRadar={() => setRadarOpen(false)}
                nearbyItems={nearbyRadarItems}
                onCenterPin={centerOnPin}
                onPinUpdated={onPinUpdated}
                farmHudOpen={farmHudOpen}
                setFarmHudOpen={setFarmHudOpen}
                highlightNeededMats={highlightNeededMats}
                setHighlightNeededMats={setHighlightNeededMats}
                highlightedMatCount={highlightedMatPinIds.size}
                openShopping={openShopping}
                openQuests={openQuests}
                onShoppingChanged={onShoppingChanged}
                onQuestUpdated={onQuestUpdated}
                hotkeysOpen={hotkeysOpen}
                onCloseHotkeys={() => setHotkeysOpen(false)}
              />

              {/* Feature 1: Floating Gather Route Planner Card */}
              {routePanelOpen && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  onMouseDown={(e) => e.stopPropagation()}
                  className="absolute bottom-16 right-4 z-30 w-80 bg-[#0d1424]/95 backdrop-blur-md border border-emerald-500/45 rounded-xl p-3 shadow-2xl space-y-2 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-emerald-300 text-[11px]">
                      <Navigation className="w-3.5 h-3.5" /> Gather Route ({optimizedRoute.legs.length} stops · {Math.round(optimizedRoute.totalDistance)}u)
                    </div>
                    <button type="button" onClick={() => setRoutePanelOpen(false)} className="text-slate-400 hover:text-slate-200">
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
                    <label className="inline-flex items-center gap-1 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={routeReturnToBase}
                        onChange={(e) => setRouteReturnToBase(e.target.checked)}
                        className="accent-emerald-400"
                      />
                      Loop to {activeBase.label}
                    </label>
                    <label className="inline-flex items-center gap-1 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={routeMarkFound}
                        onChange={(e) => setRouteMarkFound(e.target.checked)}
                        className="accent-emerald-400"
                      />
                      Mark Found
                    </label>
                  </div>
                  {optimizedRoute.legs.length === 0 ? (
                    <div className="text-[11px] text-slate-400 py-2">
                      Click <strong className="text-emerald-300">+ Route</strong> on any pin or{" "}
                      <strong className="text-emerald-300">Build Route</strong> in Finder to generate an optimal gathering loop.
                    </div>
                  ) : (
                    <div className="space-y-1 max-h-48 overflow-y-auto pr-0.5">
                      {optimizedRoute.legs.map((leg) => {
                        const checked = routeCheckedIds.has(leg.pin.id);
                        return (
                          <div
                            key={leg.pin.id}
                            className={`flex items-center justify-between gap-1.5 px-2 py-1 rounded-lg border text-[11px] ${
                              checked
                                ? "bg-emerald-500/10 border-emerald-500/30 text-slate-500 line-through"
                                : "bg-slate-900/75 border-slate-800 text-slate-200"
                            }`}
                          >
                            <button
                              type="button"
                              onClick={async () => {
                                setRouteCheckedIds((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(leg.pin.id)) next.delete(leg.pin.id);
                                  else next.add(leg.pin.id);
                                  return next;
                                });
                                if (routeMarkFound && !checked && !leg.pin.found) {
                                  const upd = await sidequestApi.updatePin(leg.pin.id, { found: true });
                                  onPinUpdated(upd);
                                }
                              }}
                              className="w-4 h-4 rounded-full bg-emerald-400 text-slate-950 font-black text-[9px] flex items-center justify-center shrink-0"
                            >
                              {leg.index}
                            </button>
                            <button
                              type="button"
                              onClick={() => centerOnPin(leg.pin)}
                              className="flex-1 text-left truncate hover:text-amber-300"
                            >
                              {leg.pin.title}
                            </button>
                            <span className="text-[10px] text-slate-400 tabular-nums shrink-0">
                              {Math.round(leg.distance)}u {leg.direction}
                            </span>
                            <button
                              type="button"
                              onClick={() => setRouteStopIds((prev) => prev.filter((id) => id !== leg.pin.id))}
                              className="text-slate-500 hover:text-rose-400"
                            >
                              <X className="w-3 h-3" />
                            </button>
                          </div>
                        );
                      })}
                      {routeReturnToBase && optimizedRoute.returnDistance > 0 && (
                        <div className="text-[10px] text-emerald-300/80 text-right tabular-nums pt-0.5">
                          Return to {activeBase.label}: +{Math.round(optimizedRoute.returnDistance)}u
                        </div>
                      )}
                    </div>
                  )}
                  <div className="flex items-center justify-between gap-2 pt-1 border-t border-slate-800">
                    <button
                      type="button"
                      onClick={buildRouteFromFinder}
                      className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold text-[10px]"
                    >
                      Auto-Build Nearest
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRouteStopIds([]);
                        setRouteCheckedIds(new Set());
                      }}
                      className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px]"
                    >
                      Clear
                    </button>
                  </div>
                </div>
              )}

              {/* Bottom-Right Floating Toolbar */}
              <div
                onClick={(e) => e.stopPropagation()}
                onMouseDown={(e) => e.stopPropagation()}
                className="absolute bottom-4 right-4 z-30 flex flex-wrap items-center gap-1 bg-slate-950/90 border border-slate-800 rounded-xl p-1.5 shadow-xl text-xs"
              >
                <button
                  type="button"
                  onClick={() => {
                    setZoom(1.1);
                    setPan({ x: 0, y: 0 });
                    setMeasurePts([]);
                    setToolMode("inspect");
                  }}
                  title="Reset view"
                  className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"
                >
                  <RotateCcw className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={centerOnAnchor}
                  title={`Center on ${nearAnchor.label} (Hotkey: C)`}
                  className="p-1.5 rounded-lg hover:bg-slate-800 text-sky-300"
                >
                  <Crosshair className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setToolMode((m) => (m === "add_pin" ? "inspect" : "add_pin"))}
                  title="Add custom pin (or right-click map)"
                  className={`p-1.5 rounded-lg ${toolMode === "add_pin" ? "bg-amber-500 text-slate-950" : "hover:bg-slate-800 text-slate-300"}`}
                >
                  <MapPin className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setToolMode((m) => (m === "set_base" ? "inspect" : "set_base"))}
                  title="Click map to place Base"
                  className={`p-1.5 rounded-lg ${toolMode === "set_base" ? "bg-amber-500 text-slate-950" : "hover:bg-slate-800 text-slate-300"}`}
                >
                  <Flag className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMeasurePts([]);
                    setToolMode((m) => (m === "measure" ? "inspect" : "measure"));
                  }}
                  title="Measure distance"
                  className={`p-1.5 rounded-lg ${toolMode === "measure" ? "bg-cyan-500 text-slate-950" : "hover:bg-slate-800 text-slate-300"}`}
                >
                  <Ruler className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setLabelMode((m) => (m === "auto" ? "on" : m === "on" ? "off" : "auto"))}
                  title="Pin labels: Auto (at 400%+), Always On, or Hover Only"
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg font-semibold ${
                    labelMode === "on"
                      ? "bg-sky-500/25 text-sky-200 border border-sky-500/50"
                      : labelMode === "off"
                      ? "text-slate-500 hover:bg-slate-800"
                      : "hover:bg-slate-800 text-slate-300"
                  }`}
                >
                  <Tag className="w-3.5 h-3.5" /> Labels: {labelMode}
                </button>
                <button
                  type="button"
                  onClick={() => setRoutePanelOpen((v) => !v)}
                  title="Gather Route Planner"
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg font-semibold ${
                    routePanelOpen || optimizedRoute.legs.length > 0
                      ? "bg-emerald-500/20 text-emerald-200 border border-emerald-500/45"
                      : "hover:bg-slate-800 text-slate-300"
                  }`}
                >
                  <Navigation className="w-3.5 h-3.5" /> Route{optimizedRoute.legs.length > 0 ? ` (${optimizedRoute.legs.length})` : ""}
                </button>
                <button
                  type="button"
                  onClick={() => setFinderOpen((v) => !v)}
                  title="Resource Finder"
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg font-semibold ${
                    finderOpen ? "bg-amber-500/25 text-amber-200 border border-amber-500/50" : "hover:bg-slate-800 text-slate-300"
                  }`}
                >
                  <Compass className="w-3.5 h-3.5" /> Finder
                </button>
                <div className="w-px h-5 bg-slate-800 mx-0.5" />
                <button
                  type="button"
                  onClick={() => applyZoom(zoom / 1.3)}
                  className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"
                >
                  <Minus className="w-4 h-4" />
                </button>
                <span className="px-1 text-[11px] tabular-nums text-slate-400">{Math.round(zoom * 100)}%</span>
                <button
                  type="button"
                  onClick={() => applyZoom(zoom * 1.3)}
                  className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"
                >
                  <Plus className="w-4 h-4" />
                </button>
                <div className="w-px h-5 bg-slate-800 mx-0.5" />
                <button
                  type="button"
                  onClick={() => setHotkeysOpen((v) => !v)}
                  title="Mid-game keyboard shortcuts (Hotkey: ?)"
                  className={`p-1.5 rounded-lg ${hotkeysOpen ? "bg-amber-500/20 text-amber-200" : "hover:bg-slate-800 text-slate-400"}`}
                >
                  <Keyboard className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Resource & Base Finder Drawer (Extracted) */}
            {finderOpen && (
              <SidequestMapFinderDrawer
                mapExpanded={mapExpanded}
                layerBases={layerBases}
                activeBase={activeBase}
                villages={villages}
                finderRadius={finderRadius}
                setFinderRadius={setFinderRadius}
                gatherableCats={gatherableCats}
                finderCats={finderCats}
                setFinderCats={setFinderCats}
                finderData={finderData}
                pins={pins}
                setActiveBaseId={setActiveBaseId}
                moveActiveBaseTo={moveActiveBaseTo}
                buildRouteFromFinder={buildRouteFromFinder}
                centerOnPin={centerOnPin}
                onEnableCategoryAndSelect={(cat, pinId) => {
                  setActiveCategories((prev) => new Set([...prev, cat]));
                  setSelectedPinId(pinId);
                }}
                onClose={() => setFinderOpen(false)}
              />
            )}

          </div>
          {companionOpen && companionPopout}
        </div>
      )}

      {/* Draft Custom Pin Modal (Extracted) */}
      {draftPinCoords && (
        <DraftCustomPinModal
          coords={draftPinCoords}
          pinGroupOptions={pinGroupOptions}
          colorSwatches={PIN_COLOR_SWATCHES}
          draftTitle={draftTitle}
          setDraftTitle={setDraftTitle}
          draftGroup={draftGroup}
          setDraftGroup={setDraftGroup}
          draftCat={draftCat}
          setDraftCat={setDraftCat}
          draftRegion={draftRegion}
          setDraftRegion={setDraftRegion}
          draftColor={draftColor}
          setDraftColor={setDraftColor}
          draftDesc={draftDesc}
          setDraftDesc={setDraftDesc}
          onCancel={() => setDraftPinCoords(null)}
          onSubmit={handleCreateCustomPin}
        />
      )}

      {/* Unified Map Art & Live Embed Modal (Extracted) */}
      {showMapModal && (
        <MapSourceModal
          game={game}
          embedPresets={EMBED_PRESETS}
          mapModalTab={mapModalTab}
          setMapModalTab={setMapModalTab}
          embedUrlInput={embedUrlInput}
          setEmbedUrlInput={setEmbedUrlInput}
          mapUrlInput={mapUrlInput}
          setMapUrlInput={setMapUrlInput}
          uploadingMap={uploadingMap}
          setUploadingMap={setUploadingMap}
          mapError={mapError}
          setMapError={setMapError}
          onApplyEmbedUrl={handleApplyEmbedUrl}
          onApplyMapUrl={handleApplyMapUrl}
          onUploadFile={handleUploadFile}
          onGameUpdated={onGameUpdated}
          onClose={() => setShowMapModal(false)}
        />
      )}

      <SidequestImportModal
        open={importModalOpen}
        game={game}
        initialTab={importModalTab}
        pickedCalibrationPoint={pickedCalibrationPoint}
        onRequestMapPick={(slot) => {
          setImportModalOpen(false);
          setToolMode(slot === 1 ? "calibrate_p1" : "calibrate_p2");
        }}
        onClose={() => setImportModalOpen(false)}
        onGameUpdated={onGameUpdated}
        onImportComplete={() => onWorkspaceReload?.()}
        onOpenMapUpload={() => {
          setMapModalTab("image");
          setShowMapModal(true);
        }}
      />
    </div>
  );
};
