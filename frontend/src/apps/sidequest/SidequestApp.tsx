import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Award,
  BookOpen,
  ChevronDown,
  Compass,
  Cpu,
  Database,
  Download,
  ExternalLink,
  Flame,
  Gamepad2,
  Hammer,
  HardDrive,
  Layers,
  ListChecks,
  Loader2,
  Map as MapIcon,
  Play,
  Plus,
  Search,
  Sparkles,
  Star,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { CuratedListsPanel } from "../../core/components/CuratedListsPanel";
import type { CuratedListItem } from "../../core/curatedListsApi";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { sidequestApi } from "./api";
import { KarveniaSvgMap } from "./components/KarveniaSvgMap";
import { SidequestCommandPalette } from "./components/SidequestCommandPalette";
import { SidequestCompendiumView } from "./components/SidequestCompendiumView";
import { SidequestCraftingView } from "./components/SidequestCraftingView";
import { SidequestGameArt } from "./components/SidequestGameArt";
import { SidequestGameIntelStrip } from "./components/SidequestGameIntelStrip";
import { SidequestGameVideosStrip } from "./components/SidequestGameVideosStrip";
import { SidequestHomeView } from "./components/SidequestHomeView";
import { SidequestLibraryView } from "./components/SidequestLibraryView";
import { SidequestMapView } from "./components/SidequestMapView";
import { SidequestQuestsView } from "./components/SidequestQuestsView";
import { SidequestSaveSyncModal } from "./components/SidequestSaveSyncModal";
import { SidequestTasteLabView } from "./components/SidequestTasteLabView";
import { SidequestTechTreeView } from "./components/SidequestTechTreeView";
import { SidequestVideoZoneView } from "./components/SidequestVideoZoneView";
import { SidequestWishlistView } from "./components/SidequestWishlistView";
import type {
  SidequestCompendiumResponse,
  SidequestLibraryGameItem,
  SidequestLibraryStatus,
  SidequestReconResponse,
  SidequestSearchHit,
  SidequestWorkspaceResponse,
} from "./types";

type GameSubTab = "overview" | "map" | "crafting" | "tech" | "compendium" | "quests";

function parseGameSubTab(rawHash: string): GameSubTab {
  const clean = (rawHash || "").split("?")[0].toLowerCase();
  if (clean === "#/sidequest/map") return "map";
  if (clean === "#/sidequest/crafting") return "crafting";
  if (clean === "#/sidequest/tech") return "tech";
  if (clean === "#/sidequest/compendium") return "compendium";
  if (clean === "#/sidequest/quests") return "quests";
  const qIdx = (rawHash || "").indexOf("?");
  if (qIdx >= 0) {
    const t = new URLSearchParams(rawHash.slice(qIdx + 1)).get("tab");
    if (
      t === "overview" ||
      t === "map" ||
      t === "crafting" ||
      t === "tech" ||
      t === "compendium" ||
      t === "quests"
    ) {
      return t;
    }
  }
  return "overview";
}

const LIB_STATUS_OPTIONS: { id: SidequestLibraryStatus; label: string }[] = [
  { id: "playing", label: "Playing" },
  { id: "next_up", label: "Next Up" },
  { id: "backlog", label: "Backlog" },
  { id: "endless", label: "Endless" },
  { id: "completed", label: "Completed" },
  { id: "shelved", label: "Shelved" },
];

export const SidequestApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const { isPopout, isEmbeddedDeck, initialQueryGame, initialLiveTrack } = useMemo(() => {
    const raw = hash || (typeof window !== "undefined" ? window.location.hash : "") || "";
    const qIdx = raw.indexOf("?");
    if (qIdx < 0) {
      return { isPopout: false, isEmbeddedDeck: false, initialQueryGame: "", initialLiveTrack: false };
    }
    const params = new URLSearchParams(raw.slice(qIdx + 1));
    return {
      isPopout: params.get("popout") === "1",
      isEmbeddedDeck: params.get("embedded") === "1",
      initialQueryGame: params.get("game") || "",
      initialLiveTrack: params.get("live") === "1",
    };
  }, [hash]);

  const [workspace, setWorkspace] = useState<SidequestWorkspaceResponse | null>(null);
  const [activeGameId, setActiveGameId] = useState<string>("");
  const [selectedLibraryItem, setSelectedLibraryItem] = useState<SidequestLibraryGameItem | null>(
    null
  );
  const [promotingMode, setPromotingMode] = useState<"manual" | "ai" | null>(null);
  const [gameToolsOpen, setGameToolsOpen] = useState(false);
  const [reconData, setReconData] = useState<SidequestReconResponse | null>(null);
  const [reconBusy, setReconBusy] = useState(false);
  const [reconErr, setReconErr] = useState<string | null>(null);
  const [libMapModalUrl, setLibMapModalUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const gameSubTab = useMemo(() => parseGameSubTab(hash || ""), [hash]);
  const goToGameTab = (subTab: GameSubTab) => {
    setGameToolsOpen(false);
    onNavigateHash(`#/sidequest/game?tab=${subTab}`);
  };

  // Navigation deep-link targets inside Sidequest views
  const [focusPinId, setFocusPinId] = useState<string | null>(null);
  const [focusPinNonce, setFocusPinNonce] = useState(0);
  const [focusCategories, setFocusCategories] = useState<string[] | null>(null);
  const [openFinderOnMap, setOpenFinderOnMap] = useState(false);
  const [openImportOnMap, setOpenImportOnMap] = useState(false);
  const [focusRecipeId, setFocusRecipeId] = useState<string | null>(null);
  const [focusIngredientFilter, setFocusIngredientFilter] = useState<string | null>(null);
  const [focusTechId, setFocusTechId] = useState<string | null>(null);
  const [focusQuestId, setFocusQuestId] = useState<string | null>(null);
  const [habitatPalId, setHabitatPalId] = useState<string | null>(null);

  // Compendium & Save Sync
  const [compendium, setCompendium] = useState<SidequestCompendiumResponse | null>(null);
  const [compendiumLoading, setCompendiumLoading] = useState(false);
  const [saveSyncOpen, setSaveSyncOpen] = useState(false);

  // Modals
  const [cmdOpen, setCmdOpen] = useState(false);
  const [newGameOpen, setNewGameOpen] = useState(false);
  const [newMode, setNewMode] = useState<"ai" | "manual">("ai");
  const [newName, setNewName] = useState("");
  const [newWorld, setNewWorld] = useState("");
  const [newGenre, setNewGenre] = useState("Open-World Survival RPG");
  const [newFocus, setNewFocus] = useState("");
  const [newGuideUrl, setNewGuideUrl] = useState("");
  const [newLocalOnly, setNewLocalOnly] = useState(false);
  const [creatingGame, setCreatingGame] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);

  const activeGameIdRef = React.useRef<string>("");
  activeGameIdRef.current = activeGameId;
  const channelRef = React.useRef<BroadcastChannel | null>(null);

  useEffect(() => {
    setReconData(null);
    setReconErr(null);
    setLibMapModalUrl(null);
  }, [selectedLibraryItem?.id]);

  useEffect(() => {
    const onOpenAddGame = () => setNewGameOpen(true);
    window.addEventListener("sidequest:open-add-game", onOpenAddGame);
    return () => window.removeEventListener("sidequest:open-add-game", onOpenAddGame);
  }, []);

  const applyMetisMapCommand = (cmd: Record<string, unknown>) => {
    const targetGameId = typeof cmd.gameId === "string" ? cmd.gameId : "";
    const curGameId = activeGameIdRef.current;
    const act = typeof cmd.action === "string" ? cmd.action : "";

    const applyMapFocus = () => {
      if (act === "focus_pin" && typeof cmd.pinId === "string") {
        setFocusPinId(cmd.pinId);
        setFocusCategories(null);
        setOpenFinderOnMap(false);
      } else if (act === "focus_categories" && Array.isArray(cmd.categories)) {
        setFocusPinId(null);
        setFocusCategories(cmd.categories.map(String));
        setOpenFinderOnMap(Boolean(cmd.openFinder ?? true));
      }
    };

    if (act === "refresh_workspace" || act === "refresh") {
      void loadWorkspace(targetGameId || curGameId || undefined);
      return;
    }

    if (targetGameId && targetGameId !== curGameId) {
      void loadWorkspace(targetGameId).then(applyMapFocus);
      return;
    }
    applyMapFocus();
  };

  useEffect(() => {
    const onMetisCmd = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, unknown>>).detail;
      if (detail && typeof detail === "object") {
        applyMetisMapCommand(detail);
      }
    };
    window.addEventListener("sidequest:metis-command", onMetisCmd);
    return () => window.removeEventListener("sidequest:metis-command", onMetisCmd);
  }, []);

  const broadcastCompanion = React.useCallback((msg: Record<string, unknown>) => {
    try {
      channelRef.current?.postMessage(msg);
    } catch {
      // Ignore closed/unsupported channel errors
    }
  }, []);

  const loadCompendium = async (gameId: string) => {
    setCompendiumLoading(true);
    try {
      const comp = await sidequestApi.getCompendium(gameId);
      setCompendium(comp);
    } catch {
      setCompendium(null);
    } finally {
      setCompendiumLoading(false);
    }
  };

  const loadWorkspace = async (gameId?: string, broadcastSwitch = false) => {
    setLoading(true);
    setError(null);
    try {
      const ws = await sidequestApi.getWorkspace(gameId);
      const switchingGame = Boolean(activeGameIdRef.current && ws.game.id !== activeGameIdRef.current);
      setWorkspace(ws);
      setActiveGameId(ws.game.id);
      if (switchingGame) {
        setFocusPinId(null);
        setFocusCategories(null);
        setFocusRecipeId(null);
        setFocusIngredientFilter(null);
        setFocusTechId(null);
        setFocusQuestId(null);
        setHabitatPalId(null);
      }
      if (broadcastSwitch && !isPopout) {
        broadcastCompanion({ type: "switch_game", gameId: ws.game.id });
      }
      if (ws.game.has_compendium || ws.game.capabilities?.compendium !== false) {
        void loadCompendium(ws.game.id);
      } else {
        setCompendium(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Sidequest");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadWorkspace(initialQueryGame || undefined);
  }, []);

  useEffect(() => {
    if (!activeGameId) return;
    if (selectedLibraryItem && selectedLibraryItem.companion_game_id === activeGameId) {
      return;
    }
    let cancelled = false;
    void sidequestApi
      .getLibrary(false)
      .then((res) => {
        if (cancelled) return;
        const match = res.games.find((g) => g.companion_game_id === activeGameId);
        if (match) {
          setSelectedLibraryItem((prev) => (prev && !prev.companion_game_id ? prev : match));
        }
      })
      .catch(() => {
        // Library optional before first Steam sync
      });
    return () => {
      cancelled = true;
    };
  }, [activeGameId]);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel("sidequest-companion");
    channelRef.current = ch;
    ch.onmessage = (ev: MessageEvent) => {
      const msg = ev.data as Record<string, unknown> | null;
      if (!msg || typeof msg !== "object") return;
      const targetGameId = typeof msg.gameId === "string" ? msg.gameId : "";
      const curGameId = activeGameIdRef.current;

      if (msg.type === "refresh_workspace") {
        if (!targetGameId || targetGameId === curGameId) {
          void loadWorkspace(curGameId || undefined);
        }
        return;
      }

      if (msg.type === "sidequest_map") {
        applyMetisMapCommand(msg);
        return;
      }

      if (!isPopout && msg.source !== "metis") return;

      const ensureGame = () => {
        if (targetGameId && targetGameId !== activeGameIdRef.current) {
          void loadWorkspace(targetGameId);
        }
      };

      if (msg.type === "switch_game" && targetGameId && targetGameId !== curGameId) {
        void loadWorkspace(targetGameId);
      } else if (msg.type === "focus_pin" && typeof msg.pinId === "string") {
        ensureGame();
        setFocusPinId(msg.pinId);
        setFocusPinNonce((n) => n + 1);
        setOpenFinderOnMap(false);
      } else if (msg.type === "focus_categories" && Array.isArray(msg.categories)) {
        ensureGame();
        setFocusPinId(null);
        setFocusCategories(msg.categories.map(String));
        setOpenFinderOnMap(Boolean(msg.openFinder ?? true));
      } else if (msg.type === "habitat") {
        ensureGame();
        setFocusPinId(null);
        setHabitatPalId(typeof msg.palId === "string" ? msg.palId : null);
        setOpenFinderOnMap(false);
      }
    };
    return () => {
      if (channelRef.current === ch) {
        channelRef.current = null;
      }
      ch.close();
    };
  }, [isPopout]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const jumpToPin = (pinId: string) => {
    setFocusPinId(pinId);
    setFocusPinNonce((n) => n + 1);
    setOpenFinderOnMap(false);
    onNavigateHash("#/sidequest/game?tab=map");
    broadcastCompanion({ type: "focus_pin", gameId: activeGameIdRef.current, pinId });
  };

  const jumpToMapCategories = (categories: string[], openFinder = true) => {
    setFocusPinId(null);
    setFocusCategories(categories);
    setOpenFinderOnMap(openFinder);
    onNavigateHash("#/sidequest/game?tab=map");
    broadcastCompanion({
      type: "focus_categories",
      gameId: activeGameIdRef.current,
      categories,
      openFinder,
    });
  };

  const jumpToRecipe = (recipeId: string) => {
    setFocusIngredientFilter(null);
    setFocusRecipeId(recipeId);
    onNavigateHash("#/sidequest/game?tab=crafting");
  };

  const jumpToRecipeByName = (itemName: string, filterAsIngredient = false) => {
    const matched = workspace?.recipes.find(
      (r) => r.name.trim().toLowerCase() === itemName.trim().toLowerCase()
    );
    if (matched && !filterAsIngredient) {
      setFocusIngredientFilter(null);
      setFocusRecipeId(matched.id);
    } else {
      setFocusIngredientFilter(itemName);
    }
    onNavigateHash("#/sidequest/game?tab=crafting");
  };

  const jumpToHabitat = (palId: string) => {
    setFocusPinId(null);
    setHabitatPalId(palId);
    setOpenFinderOnMap(false);
    onNavigateHash("#/sidequest/game?tab=map");
    broadcastCompanion({ type: "habitat", gameId: activeGameIdRef.current, palId });
  };

  const jumpToTech = (techId: string) => {
    setFocusTechId(techId);
    onNavigateHash("#/sidequest/game?tab=tech");
  };

  const handleSelectHit = (hit: SidequestSearchHit) => {
    if (hit.kind === "pin") {
      jumpToPin(hit.id);
    } else if (hit.kind === "recipe") {
      jumpToRecipe(hit.id);
    } else if (hit.kind === "tech") {
      jumpToTech(hit.id);
    } else if (hit.kind === "quest" || hit.kind === "journal") {
      if (hit.kind === "quest") setFocusQuestId(hit.id);
      onNavigateHash("#/sidequest/game?tab=quests");
    }
  };

  const openCompanionGame = (gameId: string, subTab: string = "overview") => {
    setSelectedLibraryItem(null);
    void loadWorkspace(gameId, true);
    onNavigateHash(`#/sidequest/game?tab=${subTab}`);
  };

  const openLibraryItem = (item: SidequestLibraryGameItem) => {
    setSelectedLibraryItem(item);
    if (item.companion_game_id) {
      void loadWorkspace(item.companion_game_id, true);
    }
    onNavigateHash("#/sidequest/game?tab=overview");
  };

  const handleCreateGame = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreatingGame(true);
    setCreateErr(null);
    try {
      const ws =
        newMode === "ai"
          ? await sidequestApi.aiGenerateGame({
              game_name: newName.trim(),
              genre: newGenre.trim(),
              focus_notes: newFocus.trim(),
              guide_url: newGuideUrl.trim(),
              local_only: newLocalOnly,
            })
          : await sidequestApi.createGame({
              name: newName.trim(),
              world_name: newWorld.trim() || "Overworld",
              genre: newGenre.trim() || "Open-World Survival",
            });
      setWorkspace(ws);
      setActiveGameId(ws.game.id);
      setSelectedLibraryItem(null);
      setNewGameOpen(false);
      setNewName("");
      setNewWorld("");
      setNewFocus("");
      setNewGuideUrl("");
      onNavigateHash("#/sidequest/game?tab=overview");
    } catch (err) {
      setCreateErr(err instanceof Error ? err.message : "Failed to create game companion");
    } finally {
      setCreatingGame(false);
    }
  };

  const quickLookups = useMemo(() => {
    if (!workspace) return [];
    const seen = new Set<string>();
    const out: string[] = [];
    const push = (val: string) => {
      const clean = (val || "").trim();
      if (!clean || seen.has(clean.toLowerCase()) || out.length >= 6) return;
      seen.add(clean.toLowerCase());
      out.push(clean);
    };
    for (const p of workspace.pins) {
      if (p.category) push(p.category);
      if (out.length >= 2) break;
    }
    for (const reg of workspace.game.regions) {
      push(reg);
      if (out.length >= 4) break;
    }
    for (const rec of workspace.recipes) {
      push(rec.name);
      if (out.length >= 6) break;
    }
    return out;
  }, [workspace]);

  if (loading && !workspace) {
    return (
      <main className="flex-1 p-6 text-center text-sm text-slate-400">
        Loading Sidequest Game Atlas...
      </main>
    );
  }

  if (!workspace) {
    return (
      <main className="flex-1 p-6">
        <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/35 text-sm text-rose-300">
          {error || "Unable to initialize Sidequest."}
        </div>
      </main>
    );
  }

  const { game, games, pins, recipes, tech_nodes, quests, journal, shopping_list } = workspace;

  if (isPopout) {
    return (
      <div className="flex-1 min-h-0 w-full overflow-hidden flex flex-col bg-[#070b14] text-slate-100">
        <SidequestMapView
          game={game}
          games={games}
          popoutMode={true}
          embeddedDeck={isEmbeddedDeck}
          initialLiveTrack={initialLiveTrack}
          pins={pins}
          quests={quests}
          recipes={recipes}
          shoppingList={shopping_list}
          focusPinId={focusPinId}
          focusPinNonce={focusPinNonce}
          focusCategories={focusCategories}
          openResourceFinder={openFinderOnMap}
          openImportModal={openImportOnMap}
          compendium={compendium}
          habitatPalId={habitatPalId}
          onSelectHabitatPal={setHabitatPalId}
          onSelectGame={(gid) => void loadWorkspace(gid)}
          onOpenSaveSync={game.save_sync_provider ? () => setSaveSyncOpen(true) : undefined}
          onImportOpened={() => setOpenImportOnMap(false)}
          onGameUpdated={(g) => {
            setWorkspace((prev) => (prev ? { ...prev, game: g } : prev));
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onWorkspaceReload={() => {
            void loadWorkspace(game.id);
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onPinUpdated={(p) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    pins: prev.pins.map((old) => (old.id === p.id ? p : old)),
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onPinCreated={(p) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    pins: [...prev.pins, p],
                    game: { ...prev.game, pin_count: prev.game.pin_count + 1 },
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onPinDeleted={(pinId) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    pins: prev.pins.filter((old) => old.id !== pinId),
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onQuestUpdated={(q) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    quests: prev.quests.map((old) => (old.id === q.id ? q : old)),
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onShoppingChanged={() => {
            void loadWorkspace(game.id);
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onJournalAdded={(entry) => {
            setWorkspace((prev) =>
              prev ? { ...prev, journal: [entry, ...prev.journal] } : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
        />
        <SidequestSaveSyncModal
          open={saveSyncOpen}
          gameId={game.id}
          gameName={game.name}
          onClose={() => setSaveSyncOpen(false)}
          onSynced={() => {
            void loadWorkspace(game.id);
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
        />
      </div>
    );
  }

  const activeStageObj =
    game.stages.find((st) => st.step === game.active_stage) ?? game.stages[0];

  const isLibraryOnlyGame = Boolean(
    selectedLibraryItem && !selectedLibraryItem.companion_game_id
  );

  const caps = game.capabilities || {};
  const visibleGameSubTabs: { id: GameSubTab; label: string; icon: React.ReactNode }[] = [
    { id: "overview", label: "Overview", icon: <Compass className="w-3.5 h-3.5" /> },
    { id: "map", label: "World Map", icon: <MapIcon className="w-3.5 h-3.5" /> },
    ...(caps.crafting !== false
      ? [{ id: "crafting" as GameSubTab, label: "Crafting", icon: <Hammer className="w-3.5 h-3.5" /> }]
      : []),
    ...(caps.tech_tree !== false
      ? [{ id: "tech" as GameSubTab, label: "Tech Tree", icon: <Layers className="w-3.5 h-3.5" /> }]
      : []),
    ...(caps.compendium !== false
      ? [{ id: "compendium" as GameSubTab, label: "Compendium", icon: <Flame className="w-3.5 h-3.5" /> }]
      : []),
    ...(caps.quests !== false
      ? [{ id: "quests" as GameSubTab, label: "Quests & Journal", icon: <ListChecks className="w-3.5 h-3.5" /> }]
      : []),
  ];

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-5">
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* SIDEBAR ROUTE 1: GAME HUB HOME */}
      {activeTab === "sidequest_home" && (
        <SidequestHomeView
          onOpenCompanionGame={openCompanionGame}
          onOpenLibraryItem={openLibraryItem}
          onNavigateHash={onNavigateHash}
        />
      )}

      {/* SIDEBAR ROUTE 2: MY LIBRARY */}
      {activeTab === "sidequest_library" && (
        <SidequestLibraryView
          onOpenCompanionGame={openCompanionGame}
          onOpenLibraryItem={openLibraryItem}
          onAiBuildGame={(sg) => {
            setNewMode("ai");
            setNewName(sg.name);
            setNewGenre(sg.engine === "Unreal Engine" ? "Open-World / Unreal" : "PC Game");
            setNewFocus("");
            setNewGuideUrl("");
            setCreateErr(null);
            setNewGameOpen(true);
          }}
          onGameAdded={() => {
            void loadWorkspace(activeGameId || undefined);
          }}
        />
      )}

      {/* SIDEBAR ROUTE 3: WISHLIST & RADAR */}
      {activeTab === "sidequest_wishlist" && <SidequestWishlistView />}

      {/* SIDEBAR ROUTE: TASTE LAB (MECHANICS MATRIX) */}
      {activeTab === "sidequest_taste" && (
        <SidequestTasteLabView
          onOpenLibraryItem={openLibraryItem}
          onLibraryMutated={() => {
            void loadWorkspace(activeGameId || undefined, true);
          }}
        />
      )}

      {/* SIDEBAR ROUTE 4: VIDEO ZONE */}
      {activeTab === "sidequest_videos" && (
        <SidequestVideoZoneView
          onOpenCompanionGame={openCompanionGame}
          onNavigateHash={onNavigateHash}
        />
      )}

      {/* SIDEBAR ROUTE 4: CURATED LISTS */}
      {activeTab === "sidequest_lists" && (
        <CuratedListsPanel
          appId="sidequest"
          accent="amber"
          labels={{
            doneLabel: "Completed",
            activeLabel: "Playing / Atlas",
            availableLabel: "Owned / Wishlisted",
            itemUnit: "games",
            primaryActionLabel: "View Library",
          }}
          onPrimaryAction={() => onNavigateHash("#/sidequest/library")}
          onOpenMatched={(it: CuratedListItem) => {
            const meta = it.matched_meta || {};
            if (meta.companion_game_id) {
              openCompanionGame(String(meta.companion_game_id), "overview");
            } else {
              onNavigateHash("#/sidequest/library");
            }
          }}
        />
      )}

      {/* SIDEBAR ROUTE 5: GAME WORKSPACE (WITH TOP HEADER + TOP MODULE TABS) */}
      {activeTab === "sidequest_game" && isLibraryOnlyGame && selectedLibraryItem && (
        <div className="space-y-4 text-xs">
          {/* Hero Backdrop Header */}
          <div className="relative h-48 sm:h-56 bg-[#0d1424] border border-amber-500/25 rounded-xl overflow-hidden flex flex-col justify-end">
            <div className="absolute inset-0">
              <SidequestGameArt
                sources={[selectedLibraryItem.hero_image_url, selectedLibraryItem.header_image_url]}
                alt={selectedLibraryItem.title}
                className="w-full h-full"
                imgClassName="w-full h-full object-cover opacity-55"
                iconClassName="w-12 h-12 text-slate-700"
              />
            </div>
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#070b14] via-[#0d1424]/75 to-slate-950/35" />
            <div className="relative z-10 p-4 sm:p-5 flex flex-wrap items-end justify-between gap-3">
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setSelectedLibraryItem(null);
                    onNavigateHash("#/sidequest/library");
                  }}
                  className="p-2 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-slate-300 backdrop-blur-sm"
                  title="Back to Library"
                >
                  <ArrowLeft className="w-4 h-4" />
                </button>
                <div>
                  <h1 className="text-xl sm:text-2xl font-extrabold text-slate-100 drop-shadow">
                    {selectedLibraryItem.title}
                  </h1>
                  <div className="text-[11px] text-slate-300">
                    {selectedLibraryItem.platform.toUpperCase()} · {selectedLibraryItem.playtime_hours}h played ·{" "}
                    {selectedLibraryItem.installed ? "Installed locally" : "Cloud library"}
                    {selectedLibraryItem.review_pct != null
                      ? ` · ${selectedLibraryItem.review_pct}% positive reviews`
                      : ""}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={selectedLibraryItem.status}
                  onChange={async (e) => {
                    const updated = await sidequestApi.updateLibraryGame(selectedLibraryItem.id, {
                      status: e.target.value,
                    });
                    setSelectedLibraryItem(updated);
                  }}
                  className="px-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-700 text-slate-200 font-semibold backdrop-blur-sm"
                >
                  {LIB_STATUS_OPTIONS.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}
                    </option>
                  ))}
                </select>
                <div className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900/90 overflow-hidden backdrop-blur-sm">
                  <button
                    type="button"
                    onClick={async () => {
                      const next = selectedLibraryItem.taste_stance === "loved" ? "" : "loved";
                      const updated = await sidequestApi.updateLibraryGame(selectedLibraryItem.id, {
                        taste_stance: next,
                      });
                      setSelectedLibraryItem(updated);
                    }}
                    title="Loved it (boosts Taste Lab DNA)"
                    className={`px-2 py-1.5 flex items-center gap-1 transition ${
                      selectedLibraryItem.taste_stance === "loved"
                        ? "bg-emerald-500/25 text-emerald-300"
                        : "text-slate-400 hover:text-emerald-300"
                    }`}
                  >
                    <ThumbsUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      const next = selectedLibraryItem.taste_stance === "bounced" ? "" : "bounced";
                      const updated = await sidequestApi.updateLibraryGame(selectedLibraryItem.id, {
                        taste_stance: next,
                      });
                      setSelectedLibraryItem(updated);
                    }}
                    title="Bounced off it (penalizes in Taste Lab DNA)"
                    className={`px-2 py-1.5 border-l border-slate-700 flex items-center gap-1 transition ${
                      selectedLibraryItem.taste_stance === "bounced"
                        ? "bg-rose-500/25 text-rose-300"
                        : "text-slate-400 hover:text-rose-300"
                    }`}
                  >
                    <ThumbsDown className="w-3.5 h-3.5" />
                  </button>
                </div>
                <div className="inline-flex items-center gap-0.5 px-2 py-1.5 rounded-lg border border-slate-700 bg-slate-900/90 backdrop-blur-sm">
                  {[1, 2, 3, 4, 5].map((star) => (
                    <button
                      key={star}
                      type="button"
                      onClick={async () => {
                        const nextRating = selectedLibraryItem.user_rating === star ? 0 : star;
                        const updated = await sidequestApi.updateLibraryGame(selectedLibraryItem.id, {
                          user_rating: nextRating,
                        });
                        setSelectedLibraryItem(updated);
                      }}
                      title={`Rate ${star}/5`}
                      className="text-amber-400/90 hover:scale-110 transition"
                    >
                      <Star
                        className={`w-3 h-3 ${
                          (selectedLibraryItem.user_rating ?? 0) >= star
                            ? "fill-amber-400 text-amber-400"
                            : "text-slate-600"
                        }`}
                      />
                    </button>
                  ))}
                </div>
                {(selectedLibraryItem.mapgenie_url || reconData?.mapgenie?.embed_url) && (
                  <button
                    type="button"
                    onClick={() =>
                      setLibMapModalUrl(
                        selectedLibraryItem.mapgenie_url || reconData?.mapgenie?.embed_url || null
                      )
                    }
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold backdrop-blur-sm"
                  >
                    <MapIcon className="w-3.5 h-3.5" /> Live Map
                  </button>
                )}
                {selectedLibraryItem.installed && selectedLibraryItem.steam_appid && (
                  <a
                    href={`steam://run/${selectedLibraryItem.steam_appid}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold shadow"
                  >
                    <Play className="w-3.5 h-3.5" /> Play via Steam
                  </a>
                )}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-start gap-3">
                <SidequestGameArt
                  sources={[selectedLibraryItem.cover_image_url, selectedLibraryItem.header_image_url]}
                  alt={selectedLibraryItem.title}
                  className="w-28 aspect-[2/3] rounded-lg border border-slate-800 shrink-0"
                  iconClassName="w-8 h-8 text-slate-600"
                />
                <div className="min-w-0 flex-1 space-y-2">
                  {selectedLibraryItem.short_description && (
                    <p className="text-[11px] text-slate-300 leading-relaxed line-clamp-5">
                      {selectedLibraryItem.short_description}
                    </p>
                  )}
                  {selectedLibraryItem.genres.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {selectedLibraryItem.genres.map((gn) => (
                        <span
                          key={gn}
                          className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[10.5px]"
                        >
                          {gn}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              <div className="space-y-3">
                <div className="space-y-1">
                  <label className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                    Shelves / Collections (comma-separated)
                  </label>
                  <input
                    type="text"
                    key={`cols-${selectedLibraryItem.id}`}
                    defaultValue={selectedLibraryItem.collections.join(", ")}
                    onBlur={async (e) => {
                      const cols = e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean);
                      const updated = await sidequestApi.updateLibraryGame(selectedLibraryItem.id, {
                        collections: cols,
                      });
                      setSelectedLibraryItem(updated);
                    }}
                    placeholder="e.g. Weekend Plays, Story RPGs"
                    className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                    Where I Left Off / Personal Notes
                  </label>
                  <textarea
                    rows={3}
                    key={`notes-${selectedLibraryItem.id}`}
                    defaultValue={selectedLibraryItem.notes}
                    onBlur={async (e) => {
                      if (e.target.value !== selectedLibraryItem.notes) {
                        const updated = await sidequestApi.updateLibraryGame(
                          selectedLibraryItem.id,
                          { notes: e.target.value }
                        );
                        setSelectedLibraryItem(updated);
                      }
                    }}
                    placeholder="Save reminder, next boss, build goal..."
                    className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                </div>
              </div>
            </div>

            <div className="lg:col-span-7 bg-[#0d1424] border border-amber-500/30 rounded-xl p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2">
                <div className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-400">
                  <Sparkles className="w-3.5 h-3.5" /> Promote to Full Companion Atlas
                </div>
                <h2 className="text-base font-bold text-slate-100">
                  Unlock World Map, Crafting BOM, Tech Tree &amp; Quest Checklists
                </h2>
                <p className="text-slate-400 leading-relaxed">
                  Want an interactive map, quest journal, or crafting planner for{" "}
                  <strong className="text-slate-200">{selectedLibraryItem.title}</strong>? Promote it to a full Sidequest workspace — either pre-populated via AI or as a clean blank atlas ready for custom pins and game extracts.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  disabled={promotingMode !== null}
                  onClick={async () => {
                    setPromotingMode("ai");
                    setError(null);
                    try {
                      const res = await sidequestApi.promoteLibraryGame(selectedLibraryItem.id, {
                        mode: "ai",
                      });
                      setWorkspace(res.workspace);
                      setActiveGameId(res.game_id);
                      setSelectedLibraryItem(res.library_item);
                      onNavigateHash("#/sidequest/game?tab=overview");
                    } catch (e) {
                      setError(e instanceof Error ? e.message : "Failed to AI-build atlas");
                    } finally {
                      setPromotingMode(null);
                    }
                  }}
                  className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  {promotingMode === "ai" ? "Generating AI Atlas..." : "AI Auto-Build Companion Atlas"}
                </button>
                <button
                  type="button"
                  disabled={promotingMode !== null}
                  onClick={async () => {
                    setPromotingMode("manual");
                    setError(null);
                    try {
                      const res = await sidequestApi.promoteLibraryGame(selectedLibraryItem.id, {
                        mode: "manual",
                      });
                      setWorkspace(res.workspace);
                      setActiveGameId(res.game_id);
                      setSelectedLibraryItem(res.library_item);
                      onNavigateHash("#/sidequest/game?tab=overview");
                    } catch (e) {
                      setError(e instanceof Error ? e.message : "Failed to create workspace");
                    } finally {
                      setPromotingMode(null);
                    }
                  }}
                  className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold disabled:opacity-50"
                >
                  {promotingMode === "manual" ? "Creating..." : "Create Blank Atlas"}
                </button>
                <button
                  type="button"
                  disabled={reconBusy}
                  onClick={async () => {
                    setReconBusy(true);
                    setReconErr(null);
                    try {
                      const res = await sidequestApi.runRecon({
                        library_id: selectedLibraryItem.id,
                        game_name: selectedLibraryItem.title,
                        install_path: selectedLibraryItem.install_path || "",
                        deep_ue_peek: false,
                      });
                      setReconData(res);
                    } catch (e) {
                      setReconErr(e instanceof Error ? e.message : "Pre-import recon failed");
                    } finally {
                      setReconBusy(false);
                    }
                  }}
                  className="px-3.5 py-2 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
                >
                  {reconBusy ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Search className="w-3.5 h-3.5" />
                  )}
                  {reconBusy ? "Scanning Sources..." : reconData ? "Re-run Recon" : "Pre-Import Recon"}
                </button>
              </div>

              {reconErr && (
                <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300 text-[11px]">
                  {reconErr}
                </div>
              )}

              {reconData && (
                <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-3 space-y-2.5 text-[11px]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-full bg-cyan-500/20 border border-cyan-500/45 text-cyan-200 font-bold text-[10px] uppercase">
                        {reconData.verdict_badge}
                      </span>
                      <span className="text-slate-300">{reconData.verdict_summary}</span>
                    </div>
                    {reconData.disk_probe?.engine === "Unreal Engine" &&
                      reconData.disk_probe?.encrypted === false && (
                        <button
                          type="button"
                          disabled={reconBusy}
                          onClick={async () => {
                            setReconBusy(true);
                            try {
                              const res = await sidequestApi.runRecon({
                                library_id: selectedLibraryItem.id,
                                game_name: selectedLibraryItem.title,
                                install_path: selectedLibraryItem.install_path || "",
                                deep_ue_peek: true,
                              });
                              setReconData(res);
                            } finally {
                              setReconBusy(false);
                            }
                          }}
                          className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold"
                        >
                          Deep UE5 Peek
                        </button>
                      )}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <div className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800">
                      <div className="text-[9.5px] uppercase text-slate-500 font-bold">Local Files</div>
                      <div className="text-slate-200 font-medium truncate">
                        {reconData.disk_probe
                          ? `${reconData.disk_probe.engine}${
                              reconData.disk_probe.encrypted === true
                                ? " (AES Needed)"
                                : reconData.disk_probe.encrypted === false
                                ? " (Unencrypted)"
                                : ""
                            }`
                          : "Not installed locally"}
                      </div>
                    </div>
                    <div className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between gap-1">
                      <div className="min-w-0">
                        <div className="text-[9.5px] uppercase text-slate-500 font-bold">MapGenie</div>
                        <div className="text-slate-200 font-medium truncate">
                          {reconData.mapgenie.found ? "Live map ready" : "No catalog match"}
                        </div>
                      </div>
                      {reconData.mapgenie.found && (
                        <button
                          type="button"
                          onClick={() => setLibMapModalUrl(reconData.mapgenie.embed_url)}
                          className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-200 font-semibold shrink-0"
                        >
                          Open
                        </button>
                      )}
                    </div>
                    <div className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800">
                      <div className="text-[9.5px] uppercase text-slate-500 font-bold">Wiki API</div>
                      <div className="text-slate-200 font-medium truncate">
                        {reconData.wiki.found && reconData.wiki.best ? (
                          <a
                            href={reconData.wiki.best.url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-sky-300 hover:underline inline-flex items-center gap-1"
                          >
                            {reconData.wiki.best.host} ({reconData.wiki.best.article_count})
                            <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        ) : (
                          "None detected"
                        )}
                      </div>
                    </div>
                  </div>

                  {reconData.what_you_can_grab.length > 0 && (
                    <ul className="space-y-1 text-slate-300 pl-3 list-disc">
                      {reconData.what_you_can_grab.map((line, i) => (
                        <li key={i}>{line}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </div>

          {libMapModalUrl && (
            <div
              className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
              onClick={() => setLibMapModalUrl(null)}
            >
              <div
                className="w-full max-w-6xl h-[86vh] bg-[#0d1424] border border-emerald-500/40 rounded-2xl flex flex-col overflow-hidden shadow-2xl"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between gap-2 shrink-0">
                  <div className="flex items-center gap-2 min-w-0">
                    <MapIcon className="w-4 h-4 text-emerald-400 shrink-0" />
                    <span className="text-sm font-bold text-slate-100 truncate">
                      {selectedLibraryItem.title} — Interactive MapGenie
                    </span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <a
                      href={libMapModalUrl.replace(/\?embed=light|&embed=light/, "")}
                      target="_blank"
                      rel="noreferrer"
                      className="px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 font-semibold inline-flex items-center gap-1"
                    >
                      <ExternalLink className="w-3 h-3" /> Open Tab
                    </a>
                    <button
                      type="button"
                      onClick={() => setLibMapModalUrl(null)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                </div>
                <iframe
                  src={libMapModalUrl}
                  title={`${selectedLibraryItem.title} MapGenie`}
                  className="w-full flex-1 bg-slate-950 border-0"
                  allowFullScreen
                />
              </div>
            </div>
          )}

          {selectedLibraryItem.steam_appid && (
            <SidequestGameIntelStrip
              libraryItem={selectedLibraryItem}
              onItemUpdated={(updated) => setSelectedLibraryItem(updated)}
            />
          )}

          <SidequestGameVideosStrip
            title={selectedLibraryItem.title}
            steamAppid={selectedLibraryItem.steam_appid}
            libraryId={selectedLibraryItem.id}
          />
        </div>
      )}

      {activeTab === "sidequest_game" && !isLibraryOnlyGame && (
        <>
          {/* Game Page Header + Top Sub-Nav Tabs */}
          <header className="relative bg-[#0d1424] border border-amber-500/25 rounded-xl px-4 py-3 space-y-3 overflow-hidden">
            {(selectedLibraryItem?.hero_image_url ||
              selectedLibraryItem?.header_image_url ||
              game.hero_image_url ||
              game.header_image_url) && (
              <>
                <div className="pointer-events-none absolute inset-0">
                  <SidequestGameArt
                    sources={[
                      selectedLibraryItem?.hero_image_url,
                      selectedLibraryItem?.header_image_url,
                      game.hero_image_url,
                      game.header_image_url,
                    ]}
                    alt={game.name}
                    className="w-full h-full"
                    imgClassName="w-full h-full object-cover opacity-20"
                  />
                </div>
                <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#0d1424]/95 via-[#0d1424]/85 to-[#0d1424]/95" />
              </>
            )}
            <div className="relative z-10 flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-amber-400 to-yellow-600 text-slate-950 flex items-center justify-center shadow">
                  <Compass className="w-4 h-4" />
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/sidequest/library")}
                      className="text-xs font-bold uppercase tracking-wide text-amber-300 hover:text-amber-200"
                    >
                      Library
                    </button>
                    <span className="text-slate-600">/</span>
                    <select
                      value={game.id}
                      onChange={(e) => {
                        setSelectedLibraryItem(null);
                        void loadWorkspace(e.target.value, true);
                      }}
                      className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs font-bold text-slate-100 focus:outline-none focus:border-amber-500"
                    >
                      {[...games]
                        .sort((a, b) => a.name.localeCompare(b.name))
                        .map((g) => (
                          <option key={g.id} value={g.id}>
                            {g.name} ({g.world_name})
                          </option>
                        ))}
                    </select>
                    <button
                      type="button"
                      onClick={() => setNewGameOpen(true)}
                      title="Add or AI-generate a new Companion Atlas"
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-amber-300"
                    >
                      <Plus className="w-3 h-3" /> New Atlas
                    </button>
                  </div>
                  <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
                    {game.genre} · {game.found_count}/{game.pin_count} pins found ·{" "}
                    {game.tech_unlocked}/{game.tech_total} tech · {game.quest_done}/{game.quest_total} quests
                    {selectedLibraryItem ? ` · ${selectedLibraryItem.playtime_hours}h Steam` : ""}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs relative">
                {selectedLibraryItem?.installed && selectedLibraryItem.steam_appid && (
                  <a
                    href={`steam://run/${selectedLibraryItem.steam_appid}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
                  >
                    <Play className="w-3.5 h-3.5" /> Play
                  </a>
                )}

                <button
                  type="button"
                  onClick={() => setCmdOpen(true)}
                  className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-950 hover:bg-slate-900 border border-slate-700 text-slate-300"
                >
                  <Search className="w-3.5 h-3.5 text-amber-400" />
                  <span>Search...</span>
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-400">
                    Ctrl K
                  </kbd>
                </button>

                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setGameToolsOpen((v) => !v)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
                  >
                    <Wrench className="w-3.5 h-3.5 text-slate-400" />
                    <span>Tools</span>
                    <ChevronDown className="w-3.5 h-3.5" />
                  </button>
                  {gameToolsOpen && (
                    <div className="absolute right-0 mt-1.5 w-52 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 z-30 space-y-1">
                      <button
                        type="button"
                        onClick={() => {
                          setOpenImportOnMap(true);
                          setGameToolsOpen(false);
                          onNavigateHash("#/sidequest/game?tab=map");
                        }}
                        className="w-full px-3 py-1.5 rounded-lg text-left hover:bg-slate-800 text-emerald-200 flex items-center gap-2"
                      >
                        <Database className="w-3.5 h-3.5" /> Import Game Data
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          setGameToolsOpen(false);
                          try {
                            const pack = await sidequestApi.exportGamePack(game.id);
                            const blob = new Blob([JSON.stringify(pack, null, 2)], {
                              type: "application/json",
                            });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement("a");
                            a.href = url;
                            a.download = `${game.id}_sidequest_backup.json`;
                            document.body.appendChild(a);
                            a.click();
                            a.remove();
                            URL.revokeObjectURL(url);
                          } catch (err) {
                            setError(err instanceof Error ? err.message : "Failed to export backup");
                          }
                        }}
                        className="w-full px-3 py-1.5 rounded-lg text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                      >
                        <Download className="w-3.5 h-3.5 text-emerald-300" /> Backup JSON
                      </button>
                      {Boolean(game.save_sync_provider) && (
                        <button
                          type="button"
                          onClick={() => {
                            setSaveSyncOpen(true);
                            setGameToolsOpen(false);
                          }}
                          className="w-full px-3 py-1.5 rounded-lg text-left hover:bg-slate-800 text-sky-200 flex items-center gap-2"
                        >
                          <HardDrive className="w-3.5 h-3.5" />
                          <span>
                            {game.last_save_sync?.world_name
                              ? `Sync (${game.last_save_sync.world_name})`
                              : "Sync Local Save"}
                          </span>
                        </button>
                      )}
                      {games.length > 1 && (
                        <button
                          type="button"
                          onClick={async () => {
                            setGameToolsOpen(false);
                            const nextGame = games.find((g) => g.id !== game.id);
                            await sidequestApi.deleteGame(game.id);
                            await loadWorkspace(nextGame?.id);
                          }}
                          className="w-full px-3 py-1.5 rounded-lg text-left hover:bg-rose-500/15 text-rose-300 flex items-center gap-2"
                        >
                          <Trash2 className="w-3.5 h-3.5" /> Delete Atlas
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Top Sub-Nav Module Tabs (Moved out of global sidebar) */}
            <nav className="relative z-10 flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80 text-xs">
              {visibleGameSubTabs.map((t) => {
                const active = gameSubTab === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => goToGameTab(t.id)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                      active
                        ? "bg-amber-500 text-slate-950 shadow-sm"
                        : "bg-slate-900/70 hover:bg-slate-800 text-slate-300 border border-slate-800"
                    }`}
                  >
                    {t.icon}
                    <span>{t.label}</span>
                  </button>
                );
              })}
            </nav>
          </header>

          {/* GAME SUB-TAB 1: OVERVIEW */}
          {gameSubTab === "overview" && (
        <div className="space-y-5">
          {selectedLibraryItem && selectedLibraryItem.steam_appid && (
            <SidequestGameIntelStrip
              libraryItem={selectedLibraryItem}
              onItemUpdated={(updated) => setSelectedLibraryItem(updated)}
            />
          )}
          <SidequestGameVideosStrip
            title={selectedLibraryItem?.title || game.name}
            steamAppid={selectedLibraryItem?.steam_appid}
            libraryId={selectedLibraryItem?.id}
          />
          {/* Hero + Interactive Map Preview */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2">
                <div className="text-[11px] font-bold uppercase tracking-widest text-amber-400">
                  {game.world_name} Companion Atlas
                </div>
                <h1 className="text-2xl font-extrabold text-slate-100 tracking-tight">
                  {game.name} — Interactive Map &amp; Guides
                </h1>
                <p className="text-xs text-slate-400 leading-relaxed">
                  Explore resources, track discovered pins, plan optimal base camps with compass distance math, and compute multi-tier crafting bills of materials.
                </p>
              </div>

              <div className="grid grid-cols-2 gap-2.5 text-xs">
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                  <div className="text-[11px] text-slate-400">World Pins</div>
                  <div className="text-lg font-bold text-amber-300 tabular-nums">{game.pin_count}</div>
                  <div className="text-[10px] text-slate-500">{game.found_count} marked found</div>
                </div>
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                  <div className="text-[11px] text-slate-400">Craft Recipes</div>
                  <div className="text-lg font-bold text-emerald-300 tabular-nums">{game.recipe_count}</div>
                  <div className="text-[10px] text-slate-500">Multi-tier BOM ready</div>
                </div>
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                  <div className="text-[11px] text-slate-400">Tech Unlocks</div>
                  <div className="text-lg font-bold text-cyan-300 tabular-nums">
                    {game.tech_unlocked}/{game.tech_total}
                  </div>
                  <div className="text-[10px] text-slate-500">Age / tier progression</div>
                </div>
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                  <div className="text-[11px] text-slate-400">Quests Done</div>
                  <div className="text-lg font-bold text-indigo-300 tabular-nums">
                    {game.quest_done}/{game.quest_total}
                  </div>
                  <div className="text-[10px] text-slate-500">Story, side &amp; shrines</div>
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setOpenFinderOnMap(false);
                    setFocusCategories(null);
                    onNavigateHash("#/sidequest/game?tab=map");
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
                >
                  Open Interactive Map <ArrowRight className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpenFinderOnMap(true);
                    onNavigateHash("#/sidequest/game?tab=map");
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold"
                >
                  <Compass className="w-3.5 h-3.5 text-amber-300" /> Base Resource Finder
                </button>
              </div>
            </div>

            <button
              type="button"
              onClick={() => {
                setOpenFinderOnMap(false);
                setFocusCategories(null);
                onNavigateHash("#/sidequest/game?tab=map");
              }}
              className="lg:col-span-7 relative bg-[#0a0f17] border border-slate-800 hover:border-amber-500/50 rounded-xl overflow-hidden min-h-[290px] group text-left"
            >
              <div className="absolute inset-0">
                <KarveniaSvgMap
                  mapMode={
                    game.map_mode === "embed_url"
                      ? game.map_image_url
                        ? "custom_image"
                        : "grid"
                      : game.map_mode
                  }
                  mapImageUrl={game.map_image_url}
                  worldName={game.world_name}
                  regions={game.regions}
                />
              </div>
              <div className="relative z-10 h-full flex flex-col justify-between p-4 bg-gradient-to-t from-slate-950/90 via-transparent to-slate-950/50">
                <div className="inline-flex self-start items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-950/85 border border-amber-500/40 text-[11px] font-semibold text-amber-200">
                  <MapIcon className="w-3.5 h-3.5" /> {game.pin_count} Pins in {game.world_name}
                </div>
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-sm font-bold text-white">Explore {game.world_name}</div>
                    <div className="text-xs text-slate-300">
                      Base Camp at {game.base_label} · Click to launch interactive atlas
                    </div>
                  </div>
                  <span className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 text-xs font-bold group-hover:translate-x-0.5 transition">
                    Explore Map &rarr;
                  </span>
                </div>
              </div>
            </button>
          </div>

          {/* Interactive Progression Stage Selector ("Where are you in the game?") */}
          {game.stages.length > 0 && (
            <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
                Where Are You in the Game?
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                {game.stages.map((st) => {
                  const active = st.step === game.active_stage;
                  return (
                    <button
                      key={st.step}
                      type="button"
                      onClick={async () => {
                        const updated = await sidequestApi.updateGame(game.id, { active_stage: st.step });
                        setWorkspace((prev) => (prev ? { ...prev, game: updated } : prev));
                      }}
                      className={`p-3 rounded-xl border text-left transition ${
                        active
                          ? "bg-amber-500/15 border-amber-500/50 text-amber-100"
                          : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
                      }`}
                    >
                      <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400">
                        Stage {st.step}
                      </div>
                      <div className="text-xs font-bold mt-0.5">{st.title}</div>
                    </button>
                  );
                })}
              </div>

              {activeStageObj && (
                <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <p className="text-slate-300 max-w-3xl">{activeStageObj.summary}</p>
                  {activeStageObj.focus_categories.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setFocusCategories(activeStageObj.focus_categories);
                        setOpenFinderOnMap(false);
                        onNavigateHash("#/sidequest/game?tab=map");
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 border border-amber-500/45 text-amber-200 font-semibold shrink-0"
                    >
                      Show Stage {activeStageObj.step} Map Layers <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              )}
            </section>
          )}

          {/* Core Tools Grid + Latest Journal */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            {[
              {
                title: "Interactive World Map",
                desc: "Filterable layers, Mark Found, custom pins & base distance.",
                icon: <MapIcon className="w-4 h-4 text-amber-400" />,
                hash: "#/sidequest/game?tab=map",
              },
              {
                title: "Crafting Calculator",
                desc: "Multi-tier BOM, 'you have' stock subtractions & batch leftovers.",
                icon: <Hammer className="w-4 h-4 text-emerald-400" />,
                hash: "#/sidequest/game?tab=crafting",
              },
              {
                title: "Tech Tree Checklist",
                desc: "Filter unlocks by Age/Tier and resource requirements.",
                icon: <Layers className="w-4 h-4 text-cyan-400" />,
                hash: "#/sidequest/game?tab=tech",
              },
              {
                title: "Quests & Spoiler-Free AI",
                desc: "Checkable quest steps, Where I Left Off journal & hints.",
                icon: <ListChecks className="w-4 h-4 text-indigo-400" />,
                hash: "#/sidequest/game?tab=quests",
              },
            ].map((tool) => (
              <button
                key={tool.title}
                type="button"
                onClick={() => onNavigateHash(tool.hash)}
                className="bg-[#0d1424] hover:bg-slate-900/90 border border-slate-800 hover:border-amber-500/40 rounded-xl p-4 text-left space-y-1.5 transition"
              >
                <div className="flex items-center gap-2 text-xs font-bold text-slate-100">
                  {tool.icon}
                  {tool.title}
                </div>
                <p className="text-[11px] text-slate-400 leading-relaxed">{tool.desc}</p>
              </button>
            ))}
          </div>

          {journal[0] && (
            <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1 max-w-4xl">
                <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-amber-300">
                  <BookOpen className="w-3.5 h-3.5" /> Latest Where I Left Off Note
                </div>
                <div className="text-sm font-bold text-slate-100">{journal[0].title}</div>
                <p className="text-xs text-slate-300">{journal[0].body}</p>
              </div>
              <button
                type="button"
                onClick={() => onNavigateHash("#/sidequest/game?tab=quests")}
                className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200"
              >
                Open Journal &rarr;
              </button>
            </section>
          )}

          {/* Platform Capabilities / Module Flags */}
          <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div>
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                Enabled Modules for {game.name}
              </div>
              <div className="text-[11px] text-slate-500">
                Toggle optional modules per game (Map &amp; Encyclopedia remain active for every title).
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {[
                { key: "crafting", label: "Crafting BOM" },
                { key: "tech_tree", label: "Tech Tree" },
                { key: "quests", label: "Quests & Journal" },
                { key: "creatures", label: "Creature Dex" },
                { key: "breeding", label: "Breeding" },
                { key: "live_position", label: "Live GPS" },
              ].map((mod) => {
                const enabled = game.capabilities?.[mod.key] !== false;
                return (
                  <button
                    key={mod.key}
                    type="button"
                    onClick={async () => {
                      const updated = await sidequestApi.updateGame(game.id, {
                        capabilities: { [mod.key]: !enabled },
                      });
                      setWorkspace((prev) => (prev ? { ...prev, game: updated } : prev));
                    }}
                    className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
                      enabled
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                        : "bg-slate-900 border-slate-800 text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    {enabled ? "✓ " : ""}
                    {mod.label}
                  </button>
                );
              })}
            </div>
          </section>
        </div>
      )}

      {/* GAME SUB-TAB 2: WORLD MAP */}
      {gameSubTab === "map" && (
        <SidequestMapView
          game={game}
          pins={pins}
          quests={quests}
          recipes={recipes}
          shoppingList={shopping_list}
          focusPinId={focusPinId}
          focusPinNonce={focusPinNonce}
          focusCategories={focusCategories}
          openResourceFinder={openFinderOnMap}
          openImportModal={openImportOnMap}
          compendium={compendium}
          habitatPalId={habitatPalId}
          onSelectHabitatPal={setHabitatPalId}
          onImportOpened={() => setOpenImportOnMap(false)}
          onGameUpdated={(g) =>
            setWorkspace((prev) => (prev ? { ...prev, game: g } : prev))
          }
          onWorkspaceReload={() => void loadWorkspace(game.id)}
          onPinUpdated={(p) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    pins: prev.pins.map((old) => (old.id === p.id ? p : old)),
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onPinCreated={(p) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    pins: [...prev.pins, p],
                    game: { ...prev.game, pin_count: prev.game.pin_count + 1 },
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onPinDeleted={(pinId) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    pins: prev.pins.filter((old) => old.id !== pinId),
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onQuestUpdated={(q) => {
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    quests: prev.quests.map((old) => (old.id === q.id ? q : old)),
                  }
                : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onShoppingChanged={() => {
            void loadWorkspace(game.id);
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onJournalAdded={(entry) => {
            setWorkspace((prev) =>
              prev ? { ...prev, journal: [entry, ...prev.journal] } : prev
            );
            broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
          }}
          onOpenRecipe={jumpToRecipe}
          onOpenCommandPalette={() => setCmdOpen(true)}
        />
      )}

      {/* GAME SUB-TAB 3: CRAFTING */}
      {gameSubTab === "crafting" && (
        <SidequestCraftingView
          gameId={game.id}
          recipes={recipes}
          shoppingList={shopping_list}
          techNodes={tech_nodes}
          compendium={compendium}
          savedInventoryCount={game.saved_inventory_count ?? 0}
          initialRecipeId={focusRecipeId}
          initialIngredientFilter={focusIngredientFilter}
          onRecipesChanged={(created) =>
            setWorkspace((prev) =>
              prev ? { ...prev, recipes: [...prev.recipes, created] } : prev
            )
          }
          onShoppingChanged={() => void loadWorkspace(game.id)}
          onFindOnMap={jumpToMapCategories}
          onFocusPin={jumpToPin}
          onJumpToTech={jumpToTech}
          onJumpToHabitat={jumpToHabitat}
          onOpenSaveSync={game.save_sync_provider ? () => setSaveSyncOpen(true) : undefined}
        />
      )}

      {/* GAME SUB-TAB 4B: COMPENDIUM */}
      {gameSubTab === "compendium" && (
        <SidequestCompendiumView
          gameId={game.id}
          gameName={game.name}
          games={games}
          capabilities={game.capabilities}
          compendium={compendium}
          loading={compendiumLoading}
          recipes={recipes}
          onJumpToHabitat={jumpToHabitat}
          onJumpToRecipeByName={jumpToRecipeByName}
          onFocusPin={jumpToPin}
          onOpenSaveSync={game.save_sync_provider ? () => setSaveSyncOpen(true) : undefined}
          onSelectGame={(gid) => void loadWorkspace(gid)}
          onLabResearchToggled={(doneList) =>
            setCompendium((prev) => (prev ? { ...prev, lab_research_done: doneList } : prev))
          }
        />
      )}

      {/* GAME SUB-TAB 4: TECH TREE */}
      {gameSubTab === "tech" && (
        <SidequestTechTreeView
          gameId={game.id}
          techNodes={tech_nodes}
          recipes={recipes}
          focusTechId={focusTechId}
          onTechUpdated={(node) =>
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    tech_nodes: prev.tech_nodes.map((t) => (t.id === node.id ? node : t)),
                  }
                : prev
            )
          }
          onTechCreated={(node) =>
            setWorkspace((prev) =>
              prev ? { ...prev, tech_nodes: [...prev.tech_nodes, node] } : prev
            )
          }
          onJumpToRecipe={jumpToRecipe}
          onShoppingChanged={() => void loadWorkspace(game.id)}
        />
      )}

      {/* GAME SUB-TAB 5: QUESTS & JOURNAL */}
      {gameSubTab === "quests" && (
        <SidequestQuestsView
          gameId={game.id}
          gameName={game.name}
          worldName={game.world_name}
          regions={game.regions}
          quests={quests}
          journal={journal}
          pins={pins}
          recipes={recipes}
          initialQuestId={focusQuestId}
          onQuestUpdated={(q) =>
            setWorkspace((prev) =>
              prev
                ? {
                    ...prev,
                    quests: prev.quests.map((old) => (old.id === q.id ? q : old)),
                  }
                : prev
            )
          }
          onQuestCreated={(q) =>
            setWorkspace((prev) =>
              prev ? { ...prev, quests: [...prev.quests, q] } : prev
            )
          }
          onJournalAdded={(entry) =>
            setWorkspace((prev) =>
              prev ? { ...prev, journal: [entry, ...prev.journal] } : prev
            )
          }
          onJournalDeleted={(id) =>
            setWorkspace((prev) =>
              prev ? { ...prev, journal: prev.journal.filter((j) => j.id !== id) } : prev
            )
          }
          onJumpToPin={jumpToPin}
          onJumpToRecipe={jumpToRecipe}
        />
      )}
        </>
      )}

      {/* SIDEBAR ROUTE 6: GUIDE AGENT */}
      {activeTab === "sidequest_agent" && (
        <StandardAgentWorkspace
          appId="sidequest"
          context={{
            active_game_id: activeGameId,
            active_game_name: game.name,
            base_label: game.base_label,
          }}
          contextLabel={`Active Game: ${game.name} (${game.world_name})`}
          onNavigateHash={onNavigateHash}
          onDataMutated={() => void loadWorkspace(activeGameId)}
        />
      )}

      <SidequestCommandPalette
        open={cmdOpen}
        gameId={game.id}
        gameName={game.name}
        quickLookups={quickLookups}
        onClose={() => setCmdOpen(false)}
        onSelectHit={handleSelectHit}
      />

      <SidequestSaveSyncModal
        open={saveSyncOpen}
        gameId={game.id}
        gameName={game.name}
        onClose={() => setSaveSyncOpen(false)}
        onSynced={() => {
          void loadWorkspace(game.id);
          broadcastCompanion({ type: "refresh_workspace", gameId: game.id });
        }}
      />

      {/* Add / AI-Generate Game Modal */}
      {newGameOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/75 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateGame}
            className="w-full max-w-lg bg-[#0d1424] border border-amber-500/40 rounded-2xl p-5 space-y-3.5 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="text-sm font-bold text-slate-100">Add New Game Companion</div>
              <button type="button" onClick={() => setNewGameOpen(false)} className="text-slate-400">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setNewMode("ai")}
                  className={`px-3 py-1 rounded-md font-semibold flex items-center gap-1 ${
                    newMode === "ai" ? "bg-amber-500/20 text-amber-200" : "text-slate-400"
                  }`}
                >
                  <Sparkles className="w-3 h-3" /> AI Auto-Build Pack
                </button>
                <button
                  type="button"
                  onClick={() => setNewMode("manual")}
                  className={`px-3 py-1 rounded-md font-semibold ${
                    newMode === "manual" ? "bg-slate-800 text-slate-200" : "text-slate-400"
                  }`}
                >
                  Blank Custom Game
                </button>
              </div>
              <button
                type="button"
                onClick={() => {
                  setNewGameOpen(false);
                  onNavigateHash("#/sidequest/library");
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold text-[11px]"
              >
                <HardDrive className="w-3.5 h-3.5" /> Open Steam Library
              </button>
            </div>

            <div className="space-y-2">
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Game Title</label>
                <input
                  required
                  placeholder="e.g. Valheim, Enshrouded, Manor Lords, Elden Ring"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>

              {newMode === "manual" && (
                <div className="space-y-1">
                  <label className="text-[10px] text-slate-400">World / Map Name</label>
                  <input
                    placeholder="e.g. Tenth World"
                    value={newWorld}
                    onChange={(e) => setNewWorld(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                  />
                </div>
              )}

              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Genre</label>
                <input
                  value={newGenre}
                  onChange={(e) => setNewGenre(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>

              {newMode === "ai" && (
                <>
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">Focus Notes (Optional)</label>
                    <input
                      placeholder="e.g. Focus on early bronze/iron progression and boss biomes"
                      value={newFocus}
                      onChange={(e) => setNewFocus(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">Wiki / Guide URL (Firecrawl, optional)</label>
                    <input
                      type="url"
                      placeholder="https://... (wiki page, patch notes, or walkthrough)"
                      value={newGuideUrl}
                      onChange={(e) => setNewGuideUrl(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                    />
                  </div>
                  <label className="inline-flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={newLocalOnly}
                      onChange={(e) => setNewLocalOnly(e.target.checked)}
                      className="rounded border-slate-600 bg-slate-950 text-amber-400"
                    />
                    <Cpu className="w-3.5 h-3.5 text-emerald-400" />
                    Generate using Private Local LLM instead of Gemini Cloud
                  </label>
                </>
              )}
            </div>

            {createErr && <div className="text-rose-400 text-[11px]">{createErr}</div>}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setNewGameOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={creatingGame}
                className="px-4 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold disabled:opacity-50"
              >
                {creatingGame
                  ? newMode === "ai"
                    ? "Generating Atlas..."
                    : "Creating..."
                  : newMode === "ai"
                  ? "Generate Companion Pack"
                  : "Create Game"}
              </button>
            </div>
          </form>
        </div>
      )}
    </main>
  );
};
