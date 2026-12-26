import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  Compass,
  ExternalLink,
  FolderKanban,
  Gamepad2,
  Grid3X3,
  HardDrive,
  KeyRound,
  List,
  Loader2,
  Map as MapIcon,
  Play,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Tag,
  Trophy,
  Wrench,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import { SidequestGameArt } from "./SidequestGameArt";
import { SidequestExternalImportModal, SidequestWrappedModal } from "./SidequestExtrasModals";
import type {
  SidequestAiOrganizeResponse,
  SidequestEnrichJobStatus,
  SidequestLibraryGameItem,
  SidequestLibraryStatus,
  SidequestSteamGameItem,
  SidequestSteamSettings,
} from "../types";
import { SidequestSteamLibraryView } from "./SidequestSteamLibraryView";

interface Props {
  onOpenCompanionGame: (gameId: string, subTab?: string) => void;
  onOpenLibraryItem: (item: SidequestLibraryGameItem) => void;
  onAiBuildGame: (steamGame: SidequestSteamGameItem) => void;
  onGameAdded: () => void;
}

const STATUS_OPTIONS: { id: SidequestLibraryStatus; label: string }[] = [
  { id: "playing", label: "Playing" },
  { id: "next_up", label: "Next Up" },
  { id: "backlog", label: "Backlog" },
  { id: "endless", label: "Endless" },
  { id: "completed", label: "Completed" },
  { id: "shelved", label: "Shelved" },
];

const FILTER_PILLS = [
  { id: "all", label: "All" },
  { id: "playing", label: "Playing" },
  { id: "next_up", label: "Next Up" },
  { id: "installed", label: "Installed" },
  { id: "unplayed", label: "Unplayed (0h)" },
  { id: "almost_done", label: "Almost Done (70%+)" },
  { id: "backlog", label: "Backlog" },
  { id: "completed", label: "Completed" },
  { id: "atlas", label: "Has Atlas" },
  { id: "mapgenie", label: "Has MapGenie" },
  { id: "shelved", label: "Shelved" },
] as const;

type FilterPillId = (typeof FILTER_PILLS)[number]["id"];
type SortKey =
  | "last_played"
  | "playtime"
  | "ttb"
  | "critic"
  | "reviews"
  | "disk"
  | "achievements"
  | "title"
  | "status";
type LengthFilter = "all" | "short" | "medium" | "long" | "epic";

export const SidequestLibraryView: React.FC<Props> = ({
  onOpenCompanionGame,
  onOpenLibraryItem,
  onAiBuildGame,
  onGameAdded,
}) => {
  const [games, setGames] = useState<SidequestLibraryGameItem[]>([]);
  const [collections, setCollections] = useState<string[]>([]);
  const [genres, setGenres] = useState<string[]>([]);
  const [franchises, setFranchises] = useState<string[]>([]);
  const [settings, setSettings] = useState<SidequestSteamSettings | null>(null);
  const [extImportOpen, setExtImportOpen] = useState(false);
  const [wrappedOpen, setWrappedOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Filters & view state
  const [filterPill, setFilterPill] = useState<FilterPillId>("all");
  const [activeCollection, setActiveCollection] = useState<string>("all");
  const [activeGenre, setActiveGenre] = useState<string>("all");
  const [activeFranchise, setActiveFranchise] = useState<string>("all");
  const [lengthFilter, setLengthFilter] = useState<LengthFilter>("all");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("last_played");
  const [viewMode, setViewMode] = useState<"table" | "grid">("grid");

  // Selection & bulk triage
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [bulkStatus, setBulkStatus] = useState<string>("");
  const [bulkShelf, setBulkShelf] = useState<string>("");
  const [bulkBusy, setBulkBusy] = useState(false);

  // Tools popover & modals
  const [toolsOpen, setToolsOpen] = useState(false);
  const [connectOpen, setConnectOpen] = useState(false);
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [steamIdInput, setSteamIdInput] = useState("");
  const [extraPathsInput, setExtraPathsInput] = useState("");
  const [syncBusy, setSyncBusy] = useState(false);
  const [enrichBusy, setEnrichBusy] = useState(false);
  const [achBusy, setAchBusy] = useState(false);
  const [igdbOpen, setIgdbOpen] = useState(false);
  const [igdbClientId, setIgdbClientId] = useState("");
  const [igdbClientSecret, setIgdbClientSecret] = useState("");
  const [igdbBusy, setIgdbBusy] = useState(false);
  const [jobStatus, setJobStatus] = useState<SidequestEnrichJobStatus | null>(null);
  const [mapgenieBusy, setMapgenieBusy] = useState(false);
  const [mapViewerItem, setMapViewerItem] = useState<SidequestLibraryGameItem | null>(null);

  const [scannerOpen, setScannerOpen] = useState(false);
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [manualTitle, setManualTitle] = useState("");
  const [manualPlatform, setManualPlatform] = useState("pc");
  const [manualStatus, setManualStatus] = useState<SidequestLibraryStatus>("backlog");
  const [manualShelf, setManualShelf] = useState("");

  // AI Backlog Organizer modal
  const [orgOpen, setOrgOpen] = useState(false);
  const [orgScope, setOrgScope] = useState<"unorganized" | "unplayed" | "all">("unorganized");
  const [orgLoading, setOrgLoading] = useState(false);
  const [orgPlan, setOrgPlan] = useState<SidequestAiOrganizeResponse | null>(null);
  const [orgApplying, setOrgApplying] = useState(false);

  const loadLibrary = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await sidequestApi.getLibrary(false);
      setGames(res.games);
      setCollections(res.collections);
      setGenres(res.genres);
      setFranchises(res.franchises || []);
      setSettings(res.settings);
      setSteamIdInput((prev) => prev || res.settings.steam_id || "");
      setExtraPathsInput((prev) => prev || res.settings.extra_steam_paths || "");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load game library");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLibrary();
    void sidequestApi
      .getEnrichJobStatus()
      .then((st) => setJobStatus(st))
      .catch(() => null);
  }, [loadLibrary]);

  useEffect(() => {
    if (!jobStatus?.running) return;
    const timer = window.setInterval(() => {
      void sidequestApi
        .getEnrichJobStatus()
        .then((next) => {
          setJobStatus(next);
          if (!next.running) {
            void loadLibrary();
            if (next.last_message) {
              setNotice(next.last_message);
            }
          }
        })
        .catch(() => null);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [jobStatus?.running, loadLibrary]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = games.filter((g) => {
      if (filterPill === "playing" && g.status !== "playing") return false;
      if (filterPill === "next_up" && g.status !== "next_up") return false;
      if (filterPill === "installed" && !g.installed) return false;
      if (filterPill === "unplayed" && g.playtime_forever_min > 0) return false;
      if (filterPill === "almost_done" && (g.achievements_pct == null || g.achievements_pct < 70)) return false;
      if (filterPill === "backlog" && g.status !== "backlog") return false;
      if (filterPill === "completed" && g.status !== "completed") return false;
      if (filterPill === "atlas" && !g.companion_game_id) return false;
      if (filterPill === "mapgenie" && !g.mapgenie_url) return false;
      if (filterPill === "shelved" && g.status !== "shelved") return false;
      if (activeCollection !== "all" && !g.collections.includes(activeCollection)) return false;
      if (activeGenre !== "all" && !g.genres.includes(activeGenre)) return false;
      if (activeFranchise !== "all" && g.franchise !== activeFranchise) return false;
      if (lengthFilter !== "all") {
        const ttb = g.ttb_normally_hr;
        if (ttb == null) return false;
        if (lengthFilter === "short" && ttb >= 10) return false;
        if (lengthFilter === "medium" && (ttb < 10 || ttb > 25)) return false;
        if (lengthFilter === "long" && (ttb <= 25 || ttb > 50)) return false;
        if (lengthFilter === "epic" && ttb <= 50) return false;
      }
      if (
        q &&
        !g.title.toLowerCase().includes(q) &&
        !g.franchise.toLowerCase().includes(q) &&
        !g.genres.some((x) => x.toLowerCase().includes(q)) &&
        !g.tags.some((x) => x.toLowerCase().includes(q)) &&
        !g.collections.some((x) => x.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });

    return [...list].sort((a, b) => {
      if (sortBy === "playtime") return b.playtime_forever_min - a.playtime_forever_min;
      if (sortBy === "title") return a.title.localeCompare(b.title);
      if (sortBy === "reviews") return (b.review_pct ?? -1) - (a.review_pct ?? -1);
      if (sortBy === "critic") return (b.critic_score ?? -1) - (a.critic_score ?? -1);
      if (sortBy === "disk") return (b.disk_size_bytes || 0) - (a.disk_size_bytes || 0);
      if (sortBy === "achievements") return (b.achievements_pct ?? -1) - (a.achievements_pct ?? -1);
      if (sortBy === "ttb") return (a.ttb_normally_hr ?? 9999) - (b.ttb_normally_hr ?? 9999);
      if (sortBy === "last_played") {
        const cmp = (b.last_played_at || "").localeCompare(a.last_played_at || "");
        if (cmp !== 0) return cmp;
        return b.playtime_forever_min - a.playtime_forever_min;
      }
      return a.status.localeCompare(b.status) || a.title.localeCompare(b.title);
    });
  }, [games, filterPill, activeCollection, activeGenre, activeFranchise, lengthFilter, search, sortBy]);

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const toggleSelectAllFiltered = () => {
    const visibleIds = filtered.map((g) => g.id);
    const allSelected = visibleIds.length > 0 && visibleIds.every((id) => selectedIds.includes(id));
    if (allSelected) {
      setSelectedIds((prev) => prev.filter((id) => !visibleIds.includes(id)));
    } else {
      setSelectedIds(Array.from(new Set([...selectedIds, ...visibleIds])));
    }
  };

  const handleBulkApply = async () => {
    if (selectedIds.length === 0) return;
    if (!bulkStatus && !bulkShelf.trim()) return;
    setBulkBusy(true);
    setErr(null);
    try {
      const res = await sidequestApi.bulkUpdateLibrary({
        item_ids: selectedIds,
        status: bulkStatus || undefined,
        add_collection: bulkShelf.trim(),
      });
      setNotice(`Updated ${res.updated_count} games.`);
      setBulkStatus("");
      setBulkShelf("");
      setSelectedIds([]);
      await loadLibrary();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Bulk update failed");
    } finally {
      setBulkBusy(false);
    }
  };

  const handleSteamSyncSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSyncBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await sidequestApi.syncSteamLibrary({
        steam_api_key: apiKeyInput.trim() || undefined,
        steam_id: steamIdInput.trim() || undefined,
        extra_steam_paths: extraPathsInput.trim(),
      });
      setApiKeyInput("");
      setGames(res.games);
      setCollections(res.collections);
      setGenres(res.genres);
      setFranchises(res.franchises || []);
      setSettings(res.settings);
      setConnectOpen(false);
      setNotice(
        `Steam Sync Complete: ${res.total_owned} games tracked (${res.added} added, ${res.installed_detected} installed).`
      );
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Steam sync failed");
    } finally {
      setSyncBusy(false);
    }
  };

  const handleLocalSync = async () => {
    setSyncBusy(true);
    setToolsOpen(false);
    setErr(null);
    setNotice(null);
    try {
      const res = await sidequestApi.syncLocalLibrary(extraPathsInput.trim() || undefined);
      setGames(res.games);
      setCollections(res.collections);
      setGenres(res.genres);
      setFranchises(res.franchises || []);
      setSettings(res.settings);
      setNotice(
        `Scanned local manifests: ${res.installed_detected} installed Steam games updated.`
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Local scan failed");
    } finally {
      setSyncBusy(false);
    }
  };

  const handleEnrich = async () => {
    setEnrichBusy(true);
    setToolsOpen(false);
    setErr(null);
    try {
      const res = await sidequestApi.enrichLibraryMetadata(40);
      setNotice(
        `Enriched ${res.enriched_count} games with Steam genres & reviews (${res.remaining_unenriched} remaining).`
      );
      await loadLibrary();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Metadata enrichment failed");
    } finally {
      setEnrichBusy(false);
    }
  };

  const handleRunOrganizer = async () => {
    setOrgLoading(true);
    setErr(null);
    try {
      const plan = await sidequestApi.suggestBacklogOrganization({ scope: orgScope, limit: 60 });
      setOrgPlan(plan);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "AI Organizer failed");
    } finally {
      setOrgLoading(false);
    }
  };

  const handleApplyOrganizerPlan = async () => {
    if (!orgPlan) return;
    setOrgApplying(true);
    setErr(null);
    try {
      for (const shelf of orgPlan.shelves) {
        if (shelf.game_ids.length > 0) {
          await sidequestApi.bulkUpdateLibrary({
            item_ids: shelf.game_ids,
            add_collection: shelf.name,
          });
        }
      }
      for (const st of orgPlan.status_suggestions) {
        await sidequestApi.updateLibraryGame(st.library_id, {
          status: st.suggested_status,
        });
      }
      setNotice(
        `Applied ${orgPlan.shelves.length} shelves and ${orgPlan.status_suggestions.length} status suggestions.`
      );
      setOrgOpen(false);
      await loadLibrary();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed applying organization plan");
    } finally {
      setOrgApplying(false);
    }
  };

  return (
    <div className="space-y-4 text-xs">
      {/* Header + Sync & Tools */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-300 flex items-center justify-center">
            <Gamepad2 className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-base font-bold text-slate-100">My Game Library</h1>
              <span className="px-2 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-[11px] font-semibold text-slate-300 tabular-nums">
                {games.length} owned · {games.filter((g) => g.installed).length} installed
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              {settings?.has_steam_api_key
                ? `Steam Web API linked${settings.last_library_sync_at ? ` · Last synced ${settings.last_library_sync_at.slice(0, 10)}` : ""}`
                : "Connect Steam Web API to import your full catalog, or scan local Steam folders."}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 relative">
          <button
            type="button"
            onClick={() => setConnectOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold"
          >
            <KeyRound className="w-3.5 h-3.5" />
            {settings?.has_steam_api_key ? "Sync Steam" : "Connect Steam"}
          </button>

          <button
            type="button"
            onClick={() => {
              setOrgOpen(true);
              setToolsOpen(false);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 font-semibold"
          >
            <Sparkles className="w-3.5 h-3.5" /> AI Organize
          </button>

          <div className="relative">
            <button
              type="button"
              onClick={() => setToolsOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
            >
              <Wrench className="w-3.5 h-3.5 text-slate-400" />
              <span>Tools</span>
              <ChevronDown className="w-3.5 h-3.5" />
            </button>
            {toolsOpen && (
              <div className="absolute right-0 mt-1.5 w-60 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 z-30 space-y-1">
                <button
                  type="button"
                  onClick={async () => {
                    setToolsOpen(false);
                    setErr(null);
                    try {
                      const st = await sidequestApi.startEnrichJob({
                        include_steam: true,
                        include_igdb: true,
                        include_achievements: true,
                      });
                      setJobStatus(st);
                    } catch (e) {
                      setErr(e instanceof Error ? e.message : "Could not start background enrichment");
                    }
                  }}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-emerald-300 font-semibold flex items-center gap-2"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Run Full Library Enrichment</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleLocalSync()}
                  disabled={syncBusy}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <HardDrive className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Scan Local Installed (.acf)</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleEnrich()}
                  disabled={enrichBusy}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <Tag className="w-3.5 h-3.5 text-amber-400" />
                  <span>Enrich Steam Store (40)</span>
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    setAchBusy(true);
                    setToolsOpen(false);
                    setErr(null);
                    try {
                      const res = await sidequestApi.syncAchievements(20);
                      setNotice(`Synced Steam achievements for ${res.synced_count}/${res.checked_count} played games.`);
                      await loadLibrary();
                    } catch (e) {
                      setErr(e instanceof Error ? e.message : "Achievement sync failed");
                    } finally {
                      setAchBusy(false);
                    }
                  }}
                  disabled={achBusy}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <Trophy className="w-3.5 h-3.5 text-amber-300" />
                  <span>{achBusy ? "Syncing Achievements..." : "Sync Achievements (20)"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIgdbOpen(true);
                    setToolsOpen(false);
                  }}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <Sparkles className="w-3.5 h-3.5 text-violet-400" />
                  <span>
                    {settings?.has_igdb_credentials
                      ? "IGDB Time-to-Beat & Critic (40)"
                      : "Connect IGDB (Twitch)"}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setToolsOpen(false);
                    setMapgenieBusy(true);
                    setErr(null);
                    void sidequestApi
                      .sweepMapgenie(false)
                      .then(async (res) => {
                        setNotice(
                          `MapGenie Sweep: matched ${res.matched_library}/${res.total_library} library games (${res.updated_library} newly tagged, ${res.updated_companions} companion map embeds filled).`
                        );
                        await loadLibrary();
                      })
                      .catch((e) =>
                        setErr(e instanceof Error ? e.message : "MapGenie sweep failed")
                      )
                      .finally(() => setMapgenieBusy(false));
                  }}
                  disabled={mapgenieBusy}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <MapIcon className="w-3.5 h-3.5 text-emerald-400" />
                  <span>{mapgenieBusy ? "Sweeping MapGenie..." : "MapGenie Library Sweep"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setScannerOpen((v) => !v);
                    setToolsOpen(false);
                  }}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <Compass className="w-3.5 h-3.5 text-cyan-400" />
                  <span>{scannerOpen ? "Hide UE5 / Folder Scanner" : "UE5 / Local Folder Scanner"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAddModalOpen(true);
                    setToolsOpen(false);
                  }}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <Plus className="w-3.5 h-3.5 text-violet-400" />
                  <span>Add Non-Steam / Manual Game</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setExtImportOpen(true);
                    setToolsOpen(false);
                  }}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <HardDrive className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Import GOG / Epic / Xbox</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setWrappedOpen(true);
                    setToolsOpen(false);
                  }}
                  className="w-full px-3 py-2 rounded-lg text-left hover:bg-slate-800/80 text-slate-200 flex items-center gap-2"
                >
                  <Trophy className="w-3.5 h-3.5 text-amber-400" />
                  <span>Gaming Wrapped &amp; Overlaps</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {err && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
          {err}
        </div>
      )}
      {notice && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-200">
          {notice}
        </div>
      )}

      {jobStatus?.running && (
        <div className="bg-[#0d1424] border border-emerald-500/40 rounded-xl p-3.5 space-y-2 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Loader2 className="w-4 h-4 text-emerald-400 animate-spin" />
              <span className="font-bold text-slate-100">Background Library Enrichment Running</span>
              <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-semibold text-emerald-200">
                {jobStatus.last_message || jobStatus.phase}
              </span>
            </div>
            <button
              type="button"
              onClick={async () => {
                const st = await sidequestApi.stopEnrichJob();
                setJobStatus(st);
              }}
              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-semibold text-rose-300"
            >
              Stop Job
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px] tabular-nums">
            <div className="bg-slate-900/70 rounded-lg p-2 space-y-1">
              <div className="flex justify-between text-slate-300">
                <span>Steam Store</span>
                <span>
                  {jobStatus.steam_done}/{jobStatus.steam_total}
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-amber-400 transition-all"
                  style={{
                    width: `${
                      jobStatus.steam_total > 0
                        ? Math.min(100, (jobStatus.steam_done / jobStatus.steam_total) * 100)
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>
            <div className="bg-slate-900/70 rounded-lg p-2 space-y-1">
              <div className="flex justify-between text-slate-300">
                <span>IGDB (TTB &amp; Critic)</span>
                <span>
                  {jobStatus.igdb_done}/{jobStatus.igdb_total}
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-violet-400 transition-all"
                  style={{
                    width: `${
                      jobStatus.igdb_total > 0
                        ? Math.min(100, (jobStatus.igdb_done / jobStatus.igdb_total) * 100)
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>
            <div className="bg-slate-900/70 rounded-lg p-2 space-y-1">
              <div className="flex justify-between text-slate-300">
                <span>Achievements</span>
                <span>
                  {jobStatus.ach_done}/{jobStatus.ach_total}
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-emerald-400 transition-all"
                  style={{
                    width: `${
                      jobStatus.ach_total > 0
                        ? Math.min(100, (jobStatus.ach_done / jobStatus.ach_total) * 100)
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Optional Embedded UE5 / Folder Scanner */}
      {scannerOpen && (
        <div className="border border-emerald-500/30 rounded-xl p-3 bg-slate-950/50 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-bold text-emerald-300 uppercase tracking-wider text-[11px]">
              Local Drive &amp; Unreal Engine (.pak) Scanner
            </span>
            <button
              type="button"
              onClick={() => setScannerOpen(false)}
              className="text-slate-400 hover:text-slate-200"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <SidequestSteamLibraryView
            onOpenGame={(gid) => onOpenCompanionGame(gid, "overview")}
            onGameAdded={onGameAdded}
            onAiBuildGame={onAiBuildGame}
          />
        </div>
      )}

      {/* Compact Filter & Triage Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1">
            {FILTER_PILLS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setFilterPill(p.id)}
                className={`px-2.5 py-1 rounded-lg font-medium transition ${
                  filterPill === p.id
                    ? "bg-amber-500 text-slate-950 font-bold"
                    : "bg-slate-900 border border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search title, genre, shelf..."
                className="w-48 pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
              />
            </div>

            {genres.length > 0 && (
              <select
                value={activeGenre}
                onChange={(e) => setActiveGenre(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="all">All Genres</option>
                {genres.map((g) => (
                  <option key={g} value={g}>
                    {g}
                  </option>
                ))}
              </select>
            )}

            {franchises.length > 0 && (
              <select
                value={activeFranchise}
                onChange={(e) => setActiveFranchise(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="all">All Franchises</option>
                {franchises.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            )}

            <select
              value={lengthFilter}
              onChange={(e) => setLengthFilter(e.target.value as LengthFilter)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="all">Any Length</option>
              <option value="short">Short (&lt;10h)</option>
              <option value="medium">Weekend (10–25h)</option>
              <option value="long">Long (25–50h)</option>
              <option value="epic">Epic (50h+)</option>
            </select>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortKey)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="last_played">Sort: Last Played</option>
              <option value="playtime">Sort: Playtime</option>
              <option value="ttb">Sort: Shortest Time to Beat</option>
              <option value="critic">Sort: Critic Score</option>
              <option value="reviews">Sort: Steam Reviews</option>
              <option value="achievements">Sort: Achievements %</option>
              <option value="disk">Sort: Disk Size (GB)</option>
              <option value="title">Sort: Title A–Z</option>
              <option value="status">Sort: Status</option>
            </select>

            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5">
              <button
                type="button"
                onClick={() => setViewMode("table")}
                title="Compact table view"
                className={`p-1.5 rounded ${
                  viewMode === "table" ? "bg-slate-800 text-amber-300" : "text-slate-500"
                }`}
              >
                <List className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setViewMode("grid")}
                title="Cover grid view"
                className={`p-1.5 rounded ${
                  viewMode === "grid" ? "bg-slate-800 text-amber-300" : "text-slate-500"
                }`}
              >
                <Grid3X3 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        {collections.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
              Shelves:
            </span>
            <button
              type="button"
              onClick={() => setActiveCollection("all")}
              className={`px-2 py-0.5 rounded border text-[11px] ${
                activeCollection === "all"
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-200 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-400"
              }`}
            >
              All Shelves
            </button>
            {collections.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => setActiveCollection(activeCollection === c ? "all" : c)}
                className={`px-2 py-0.5 rounded border text-[11px] ${
                  activeCollection === c
                    ? "bg-amber-500/15 border-amber-500/40 text-amber-200 font-semibold"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {c}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Inline Bulk Organize Bar */}
      {selectedIds.length > 0 && (
        <div className="bg-amber-500/10 border border-amber-500/40 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="font-semibold text-amber-200">
            {selectedIds.length} game{selectedIds.length === 1 ? "" : "s"} selected
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={bulkStatus}
              onChange={(e) => setBulkStatus(e.target.value)}
              className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="">Set status...</option>
              {STATUS_OPTIONS.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.label}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={bulkShelf}
              onChange={(e) => setBulkShelf(e.target.value)}
              placeholder="Add to shelf (e.g. Weekend)"
              className="w-44 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
            />
            <button
              type="button"
              onClick={() => void handleBulkApply()}
              disabled={bulkBusy || (!bulkStatus && !bulkShelf.trim())}
              className="px-3 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold disabled:opacity-50"
            >
              {bulkBusy ? "Applying..." : "Apply"}
            </button>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="px-2.5 py-1 rounded-lg bg-slate-800 text-slate-300"
            >
              Clear
            </button>
          </div>
        </div>
      )}

      {/* Library Table or Cover Grid */}
      {loading ? (
        <div className="py-10 text-center text-slate-500">Loading library...</div>
      ) : filtered.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center space-y-2">
          <div className="text-sm font-semibold text-slate-200">No games match this filter</div>
          <p className="text-slate-400">
            {games.length === 0
              ? "Click Connect Steam above to pull your full owned Steam catalog and playtimes."
              : "Try clearing your search or status filter."}
          </p>
        </div>
      ) : viewMode === "table" ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-2.5 px-3 w-8">
                  <input
                    type="checkbox"
                    checked={
                      filtered.length > 0 && filtered.every((g) => selectedIds.includes(g.id))
                    }
                    onChange={toggleSelectAllFiltered}
                    className="rounded border-slate-600 bg-slate-900 text-amber-500"
                  />
                </th>
                <th className="py-2.5 px-2">Game</th>
                <th className="py-2.5 px-2">Status</th>
                <th className="py-2.5 px-2 text-right">Hours</th>
                <th className="py-2.5 px-2">Genres / Shelves</th>
                <th className="py-2.5 px-2 text-right">Reviews</th>
                <th className="py-2.5 px-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filtered.map((g) => (
                <tr
                  key={g.id}
                  onClick={() => onOpenLibraryItem(g)}
                  className="hover:bg-slate-900/60 cursor-pointer transition"
                >
                  <td className="py-2 px-3" onClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(g.id)}
                      onChange={() => toggleSelect(g.id)}
                      className="rounded border-slate-600 bg-slate-900 text-amber-500"
                    />
                  </td>
                  <td className="py-2 px-2">
                    <div className="flex items-center gap-2.5 min-w-[220px]">
                      <SidequestGameArt
                        sources={[g.header_image_url, g.cover_image_url]}
                        alt={g.title}
                        className="w-20 h-9 rounded shrink-0"
                        iconClassName="w-4 h-4 text-slate-600"
                      />
                      <div className="min-w-0">
                        <div className="font-semibold text-slate-100 truncate">{g.title}</div>
                        <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                          {g.installed && (
                            <span className="text-emerald-300 font-semibold">
                              Installed{g.disk_size_gb > 0 ? ` (${g.disk_size_gb} GB)` : ""}
                            </span>
                          )}
                          {g.engine && g.engine !== "Other" && <span>{g.engine}</span>}
                          {g.ttb_normally_hr != null && (
                            <span className="text-cyan-300">~{g.ttb_normally_hr}h beat</span>
                          )}
                          {g.achievements_pct != null && (
                            <span className="text-amber-300">{g.achievements_pct}% ach</span>
                          )}
                          {g.companion_game_id && (
                            <span className="px-1.5 py-0 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 font-semibold">
                              Atlas
                            </span>
                          )}
                          {g.mapgenie_url && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setMapViewerItem(g);
                              }}
                              className="px-1.5 py-0 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 font-semibold inline-flex items-center gap-0.5"
                              title="Open interactive MapGenie map"
                            >
                              <MapIcon className="w-2.5 h-2.5" /> Map
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="py-2 px-2" onClick={(e) => e.stopPropagation()}>
                    <select
                      value={g.status}
                      onChange={async (e) => {
                        const updated = await sidequestApi.updateLibraryGame(g.id, {
                          status: e.target.value,
                        });
                        setGames((prev) => prev.map((x) => (x.id === g.id ? updated : x)));
                      }}
                      className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
                    >
                      {STATUS_OPTIONS.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="py-2 px-2 text-right tabular-nums text-slate-300">
                    {g.playtime_hours}h
                  </td>
                  <td className="py-2 px-2">
                    <div className="flex flex-wrap gap-1 max-w-xs">
                      {g.collections.map((c) => (
                        <span
                          key={c}
                          className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[10px] text-amber-200"
                        >
                          {c}
                        </span>
                      ))}
                      {g.genres.slice(0, 2).map((gn) => (
                        <span
                          key={gn}
                          className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300"
                        >
                          {gn}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="py-2 px-2 text-right tabular-nums text-slate-400">
                    {g.critic_score != null ? (
                      <span className="text-amber-300 font-semibold">C:{g.critic_score}</span>
                    ) : null}
                    {g.critic_score != null && g.review_pct != null ? " · " : ""}
                    {g.review_pct != null ? `${g.review_pct}%` : g.critic_score == null ? "—" : ""}
                  </td>
                  <td className="py-2 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                    <div className="inline-flex items-center gap-1.5">
                      {g.installed && g.steam_appid && (
                        <a
                          href={`steam://run/${g.steam_appid}`}
                          className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 text-[11px] font-semibold inline-flex items-center gap-1"
                        >
                          <Play className="w-3 h-3" /> Play
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => onOpenLibraryItem(g)}
                        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] font-semibold"
                      >
                        Open
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-3.5">
          {filtered.map((g) => (
            <div
              key={g.id}
              onClick={() => onOpenLibraryItem(g)}
              className="bg-[#0d1424] hover:border-amber-500/50 border border-slate-800 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
            >
              <div>
                <div className="aspect-[2/3] bg-slate-900 relative overflow-hidden">
                  <SidequestGameArt
                    sources={[g.cover_image_url, g.header_image_url]}
                    alt={g.title}
                    className="w-full h-full"
                    imgClassName="w-full h-full object-cover group-hover:scale-[1.03] transition duration-300"
                    iconClassName="w-8 h-8 text-slate-600"
                    fallbackLabel={g.title}
                  />
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-slate-950/95 via-slate-950/55 to-transparent" />
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleSelect(g.id);
                    }}
                    className={`absolute top-2 left-2 w-5 h-5 rounded border flex items-center justify-center backdrop-blur-sm ${
                      selectedIds.includes(g.id)
                        ? "bg-amber-500 border-amber-400 text-slate-950"
                        : "bg-slate-950/75 border-slate-600 text-transparent group-hover:border-slate-400"
                    }`}
                  >
                    <Check className="w-3 h-3" />
                  </button>
                  <div className="absolute top-2 right-2 flex items-center gap-1">
                    {g.companion_game_id && (
                      <span className="px-1.5 py-0.5 rounded bg-amber-500/90 text-slate-950 font-bold text-[9px] uppercase">
                        Atlas
                      </span>
                    )}
                    {g.mapgenie_url && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setMapViewerItem(g);
                        }}
                        title="Open interactive MapGenie map"
                        className="px-1.5 py-0.5 rounded bg-emerald-500/90 hover:bg-emerald-400 text-slate-950 font-bold text-[9px] uppercase inline-flex items-center gap-0.5"
                      >
                        <MapIcon className="w-2.5 h-2.5" /> Map
                      </button>
                    )}
                    {g.installed && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/90 text-slate-950 font-bold text-[9px] uppercase">
                        Inst
                      </span>
                    )}
                  </div>
                  {(g.critic_score != null || g.ttb_normally_hr != null || g.achievements_pct != null) && (
                    <div className="pointer-events-none absolute bottom-1.5 left-2 right-2 flex flex-wrap items-center gap-1 text-[10px] font-semibold tabular-nums">
                      {g.critic_score != null && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-amber-200 backdrop-blur-sm">
                          C:{g.critic_score}
                        </span>
                      )}
                      {g.ttb_normally_hr != null && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-200 backdrop-blur-sm">
                          ~{g.ttb_normally_hr}h
                        </span>
                      )}
                      {g.achievements_pct != null && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 backdrop-blur-sm">
                          {g.achievements_pct}%
                        </span>
                      )}
                    </div>
                  )}
                </div>
                <div className="p-2.5 space-y-1">
                  <div className="font-bold text-slate-100 truncate group-hover:text-amber-300 transition">
                    {g.title}
                  </div>
                  <div className="text-[11px] text-slate-400 flex items-center justify-between tabular-nums">
                    <span>{g.playtime_hours}h</span>
                    <span className="truncate max-w-[100px]">
                      {g.disk_size_gb > 0
                        ? `${g.disk_size_gb} GB`
                        : g.franchise || g.genres[0] || g.platform.toUpperCase()}
                    </span>
                  </div>
                </div>
              </div>
              <div
                className="px-2.5 pb-2.5 flex items-center justify-between gap-2"
                onClick={(e) => e.stopPropagation()}
              >
                <span className="text-[10px] text-amber-300 font-semibold">
                  {STATUS_OPTIONS.find((s) => s.id === g.status)?.label || g.status}
                </span>
                {g.installed && g.steam_appid && (
                  <a
                    href={`steam://run/${g.steam_appid}`}
                    className="px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 text-[10px] font-semibold inline-flex items-center gap-1"
                  >
                    <Play className="w-2.5 h-2.5" /> Play
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Connect / Sync Steam Modal */}
      {connectOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleSteamSyncSubmit}
            className="w-full max-w-lg bg-[#0d1424] border border-emerald-500/40 rounded-2xl p-5 space-y-3.5 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-100 flex items-center gap-2">
                <KeyRound className="w-4 h-4 text-emerald-400" />
                Connect &amp; Sync Steam Catalog
              </div>
              <button
                type="button"
                onClick={() => setConnectOpen(false)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Stored only in your local SQLite database. Make sure your Steam Profile &rarr; Privacy Settings &rarr;{" "}
              <strong className="text-slate-200">Game details</strong> is set to Public so Steam returns your full library &amp; playtime.
            </p>
            <div className="space-y-2.5">
              <div>
                <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                  Steam Web API Key {settings?.has_steam_api_key ? "(saved — leave blank to keep)" : ""}
                </label>
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder={settings?.has_steam_api_key ? "••••••••••••••••" : "Enter your Steam Web API key"}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                  SteamID64 or Profile URL / Vanity ID
                </label>
                <input
                  type="text"
                  value={steamIdInput}
                  onChange={(e) => setSteamIdInput(e.target.value)}
                  placeholder="76561198... or https://steamcommunity.com/id/yourname"
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                  Extra Local Steam Common Paths (Optional, ; separated)
                </label>
                <input
                  type="text"
                  value={extraPathsInput}
                  onChange={(e) => setExtraPathsInput(e.target.value)}
                  placeholder="F:\Games\SteamLibrary\steamapps\common"
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setConnectOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={syncBusy}
                className="px-4 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                {syncBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
                {syncBusy ? "Syncing..." : "Sync Full Library"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* AI Backlog Organizer Modal */}
      {orgOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-2xl bg-[#0d1424] border border-amber-500/40 rounded-2xl p-5 space-y-4 text-xs max-h-[88vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-100 flex items-center gap-2">
                <FolderKanban className="w-4 h-4 text-amber-400" />
                AI Backlog &amp; Shelf Organizer
              </div>
              <button
                type="button"
                onClick={() => setOrgOpen(false)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                value={orgScope}
                onChange={(e) => setOrgScope(e.target.value as "unorganized" | "unplayed" | "all")}
                className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="unorganized">Unorganized Backlog (up to 60)</option>
                <option value="unplayed">Unplayed Games (0h)</option>
                <option value="all">Full Active Library Sample</option>
              </select>
              <button
                type="button"
                onClick={() => void handleRunOrganizer()}
                disabled={orgLoading}
                className="px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                {orgLoading && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                {orgLoading ? "Analyzing Backlog..." : "Generate Shelf Plan"}
              </button>
            </div>

            {orgPlan && (
              <div className="space-y-3">
                <div className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 text-slate-200">
                  {orgPlan.summary}
                </div>

                {orgPlan.shelves.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-[11px] uppercase tracking-wider text-amber-300 font-bold">
                      Suggested Shelves ({orgPlan.shelves.length})
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      {orgPlan.shelves.map((sh) => (
                        <div
                          key={sh.name}
                          className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-1.5"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-bold text-slate-100">{sh.name}</span>
                            <span className="text-[10px] text-amber-300 font-semibold">
                              {sh.game_ids.length} games
                            </span>
                          </div>
                          {sh.description && (
                            <p className="text-[11px] text-slate-400">{sh.description}</p>
                          )}
                          <div className="text-[11px] text-slate-300 line-clamp-2">
                            {sh.titles.join(", ")}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {orgPlan.status_suggestions.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[11px] uppercase tracking-wider text-emerald-300 font-bold">
                      Suggested Priority / Triage Updates
                    </div>
                    <div className="space-y-1">
                      {orgPlan.status_suggestions.map((st) => (
                        <div
                          key={st.library_id}
                          className="px-3 py-1.5 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between gap-2"
                        >
                          <span className="font-semibold text-slate-200">{st.title}</span>
                          <span className="text-[11px] text-slate-400">{st.reason}</span>
                          <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-200 text-[10px] font-semibold shrink-0">
                            {st.suggested_status}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {(orgPlan.shelves.length > 0 || orgPlan.status_suggestions.length > 0) && (
                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => void handleApplyOrganizerPlan()}
                      disabled={orgApplying}
                      className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
                    >
                      {orgApplying ? "Applying..." : "Apply Suggested Shelves & Triage"}
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Manual Non-Steam / PC Game Modal */}
      {addModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await sidequestApi.addManualLibraryGame({
                title: manualTitle,
                platform: manualPlatform,
                status: manualStatus,
                collections: manualShelf.trim() ? [manualShelf.trim()] : [],
              });
              setManualTitle("");
              setManualShelf("");
              setAddModalOpen(false);
              await loadLibrary();
            }}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-100">Add Game to Library</div>
              <button type="button" onClick={() => setAddModalOpen(false)} className="text-slate-400">
                <X className="w-4 h-4" />
              </button>
            </div>
            <input
              required
              value={manualTitle}
              onChange={(e) => setManualTitle(e.target.value)}
              placeholder="Game title"
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={manualPlatform}
                onChange={(e) => setManualPlatform(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="pc">PC / Standalone</option>
                <option value="gog">GOG</option>
                <option value="epic">Epic</option>
                <option value="gamepass">Game Pass</option>
                <option value="console">Console</option>
              </select>
              <select
                value={manualStatus}
                onChange={(e) => setManualStatus(e.target.value as SidequestLibraryStatus)}
                className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                {STATUS_OPTIONS.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
            <input
              value={manualShelf}
              onChange={(e) => setManualShelf(e.target.value)}
              placeholder="Optional shelf (e.g. Co-op Night)"
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAddModalOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
              >
                Save Game
              </button>
            </div>
          </form>
        </div>
      )}

      {/* IGDB (Twitch OAuth2) Enrich Modal */}
      {igdbOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setIgdbBusy(true);
              setErr(null);
              try {
                const res = await sidequestApi.enrichIgdb({
                  limit: 40,
                  igdb_client_id: igdbClientId.trim() || undefined,
                  igdb_client_secret: igdbClientSecret.trim() || undefined,
                });
                setIgdbClientId("");
                setIgdbClientSecret("");
                setIgdbOpen(false);
                setNotice(
                  `IGDB enriched ${res.matched_count}/${res.checked_count} games (${res.remaining_unenriched} remaining).`
                );
                await loadLibrary();
              } catch (e2) {
                setErr(e2 instanceof Error ? e2.message : "IGDB enrich failed");
              } finally {
                setIgdbBusy(false);
              }
            }}
            className="w-full max-w-lg bg-[#0d1424] border border-violet-500/40 rounded-2xl p-5 space-y-3.5 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-100 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-violet-400" />
                IGDB Enrichment (Time-to-Beat, Critic Scores &amp; Franchises)
              </div>
              <button
                type="button"
                onClick={() => setIgdbOpen(false)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Create an application at <strong className="text-slate-200">dev.twitch.tv/console/apps</strong> using your Twitch account (OAuth Redirect URL: <code className="text-violet-300">http://localhost</code>), then paste your Client ID and Client Secret below. Stored only in your local SQLite database.
            </p>
            <div className="space-y-2.5">
              <div>
                <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                  Twitch Client ID {settings?.has_igdb_credentials ? "(saved — leave blank to keep)" : ""}
                </label>
                <input
                  type="text"
                  value={igdbClientId}
                  onChange={(e) => setIgdbClientId(e.target.value)}
                  placeholder={settings?.has_igdb_credentials ? "•••••••• (saved)" : "Twitch Client ID"}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                  Twitch Client Secret {settings?.has_igdb_credentials ? "(saved — leave blank to keep)" : ""}
                </label>
                <input
                  type="password"
                  value={igdbClientSecret}
                  onChange={(e) => setIgdbClientSecret(e.target.value)}
                  placeholder={settings?.has_igdb_credentials ? "••••••••••••••••" : "Twitch Client Secret"}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setIgdbOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={igdbBusy}
                className="px-4 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                {igdbBusy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                {igdbBusy ? "Enriching..." : "Sync Next 40 from IGDB"}
              </button>
            </div>
          </form>
        </div>
      )}

      {mapViewerItem && mapViewerItem.mapgenie_url && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
          onClick={() => setMapViewerItem(null)}
        >
          <div
            className="w-full max-w-6xl h-[86vh] bg-[#0d1424] border border-emerald-500/40 rounded-2xl flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2 min-w-0">
                <MapIcon className="w-4 h-4 text-emerald-400 shrink-0" />
                <span className="text-sm font-bold text-slate-100 truncate">
                  {mapViewerItem.title} — Interactive MapGenie
                </span>
              </div>
              <div className="flex items-center gap-2 shrink-0 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    const target = mapViewerItem;
                    setMapViewerItem(null);
                    onOpenLibraryItem(target);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium"
                >
                  Open Game
                </button>
                <a
                  href={mapViewerItem.mapgenie_url.replace(/\?embed=light|&embed=light/, "")}
                  target="_blank"
                  rel="noreferrer"
                  className="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold inline-flex items-center gap-1"
                >
                  <ExternalLink className="w-3 h-3" /> Open Tab
                </a>
                <button
                  type="button"
                  onClick={() => setMapViewerItem(null)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <iframe
              src={mapViewerItem.mapgenie_url}
              title={`${mapViewerItem.title} MapGenie`}
              className="w-full flex-1 bg-slate-950 border-0"
              allowFullScreen
            />
          </div>
        </div>
      )}
      <SidequestExternalImportModal
        open={extImportOpen}
        onClose={() => setExtImportOpen(false)}
        onImported={() => {
          void loadLibrary();
          onGameAdded();
        }}
      />
      <SidequestWrappedModal open={wrappedOpen} onClose={() => setWrappedOpen(false)} />
    </div>
  );
};
