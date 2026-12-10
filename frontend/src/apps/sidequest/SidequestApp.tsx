import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Compass,
  Cpu,
  Database,
  Download,
  Hammer,
  HardDrive,
  Layers,
  ListChecks,
  Map as MapIcon,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { sidequestApi } from "./api";
import { KarveniaSvgMap } from "./components/KarveniaSvgMap";
import { SidequestCommandPalette } from "./components/SidequestCommandPalette";
import { SidequestCompendiumView } from "./components/SidequestCompendiumView";
import { SidequestCraftingView } from "./components/SidequestCraftingView";
import { SidequestMapView } from "./components/SidequestMapView";
import { SidequestQuestsView } from "./components/SidequestQuestsView";
import { SidequestSaveSyncModal } from "./components/SidequestSaveSyncModal";
import { SidequestSteamLibraryView } from "./components/SidequestSteamLibraryView";
import { SidequestTechTreeView } from "./components/SidequestTechTreeView";
import type {
  SidequestCompendiumResponse,
  SidequestSearchHit,
  SidequestWorkspaceResponse,
} from "./types";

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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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
  const [newLocalOnly, setNewLocalOnly] = useState(false);
  const [creatingGame, setCreatingGame] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);

  const activeGameIdRef = React.useRef<string>("");
  activeGameIdRef.current = activeGameId;
  const channelRef = React.useRef<BroadcastChannel | null>(null);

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
    onNavigateHash("#/sidequest/map");
    broadcastCompanion({ type: "focus_pin", gameId: activeGameIdRef.current, pinId });
  };

  const jumpToMapCategories = (categories: string[], openFinder = true) => {
    setFocusPinId(null);
    setFocusCategories(categories);
    setOpenFinderOnMap(openFinder);
    onNavigateHash("#/sidequest/map");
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
    onNavigateHash("#/sidequest/crafting");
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
    onNavigateHash("#/sidequest/crafting");
  };

  const jumpToHabitat = (palId: string) => {
    setFocusPinId(null);
    setHabitatPalId(palId);
    setOpenFinderOnMap(false);
    onNavigateHash("#/sidequest/map");
    broadcastCompanion({ type: "habitat", gameId: activeGameIdRef.current, palId });
  };

  const jumpToTech = (techId: string) => {
    setFocusTechId(techId);
    onNavigateHash("#/sidequest/tech");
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
      onNavigateHash("#/sidequest/quests");
    }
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
              local_only: newLocalOnly,
            })
          : await sidequestApi.createGame({
              name: newName.trim(),
              world_name: newWorld.trim() || "Overworld",
              genre: newGenre.trim() || "Open-World Survival",
            });
      setWorkspace(ws);
      setActiveGameId(ws.game.id);
      setNewGameOpen(false);
      setNewName("");
      setNewWorld("");
      setNewFocus("");
      onNavigateHash("#/sidequest/hub");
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

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-5">
      {/* Persistent Top Game Bar */}
      <header className="bg-[#0d1424] border border-amber-500/25 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-amber-400 to-yellow-600 text-slate-950 flex items-center justify-center shadow">
            <Compass className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-sm font-extrabold tracking-wide uppercase text-amber-300">
                Sidequest
              </span>
              <span className="text-slate-600">/</span>
              <select
                value={game.id}
                onChange={(e) => void loadWorkspace(e.target.value, true)}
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
              {games.length > 1 && (
                <button
                  type="button"
                  onClick={async () => {
                    const nextGame = games.find((g) => g.id !== game.id);
                    await sidequestApi.deleteGame(game.id);
                    await loadWorkspace(nextGame?.id);
                  }}
                  title="Delete game"
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
              {game.genre} · {game.found_count}/{game.pin_count} pins found ·{" "}
              {game.tech_unlocked}/{game.tech_total} tech · {game.quest_done}/{game.quest_total} quests
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setCmdOpen(true)}
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-950 hover:bg-slate-900 border border-slate-700 text-slate-300"
          >
            <Search className="w-3.5 h-3.5 text-amber-400" />
            <span>Search items, pins, quests...</span>
            <kbd className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-400">
              Ctrl K
            </kbd>
          </button>

          <button
            type="button"
            onClick={() => {
              setOpenImportOnMap(true);
              onNavigateHash("#/sidequest/map");
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold"
          >
            <Database className="w-3.5 h-3.5" /> Import Game Data
          </button>

          <button
            type="button"
            onClick={async () => {
              try {
                const pack = await sidequestApi.exportGamePack(game.id);
                const blob = new Blob([JSON.stringify(pack, null, 2)], { type: "application/json" });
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
            title="Download full JSON backup of this game's pins, crafting, tech, quests & progress"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
          >
            <Download className="w-3.5 h-3.5 text-emerald-300" /> Backup JSON
          </button>

          {Boolean(game.save_sync_provider) && (
            <button
              type="button"
              onClick={() => setSaveSyncOpen(true)}
              title={
                game.last_save_sync?.world_name
                  ? `Last synced: ${game.last_save_sync.world_name}`
                  : `Import progress from local ${game.name} save files`
              }
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-200 font-semibold"
            >
              <HardDrive className="w-3.5 h-3.5" />
              {game.last_save_sync?.world_name ? `Sync (${game.last_save_sync.world_name})` : "Sync Save"}
            </button>
          )}
        </div>
      </header>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* TAB 1: HUB (PinDrop-Inspired) */}
      {activeTab === "sidequest_hub" && (
        <div className="space-y-5">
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
                    onNavigateHash("#/sidequest/map");
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
                >
                  Open Interactive Map <ArrowRight className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpenFinderOnMap(true);
                    onNavigateHash("#/sidequest/map");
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
                onNavigateHash("#/sidequest/map");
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
                        onNavigateHash("#/sidequest/map");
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
                hash: "#/sidequest/map",
              },
              {
                title: "Crafting Calculator",
                desc: "Multi-tier BOM, 'you have' stock subtractions & batch leftovers.",
                icon: <Hammer className="w-4 h-4 text-emerald-400" />,
                hash: "#/sidequest/crafting",
              },
              {
                title: "Tech Tree Checklist",
                desc: "Filter unlocks by Age/Tier and resource requirements.",
                icon: <Layers className="w-4 h-4 text-cyan-400" />,
                hash: "#/sidequest/tech",
              },
              {
                title: "Quests & Spoiler-Free AI",
                desc: "Checkable quest steps, Where I Left Off journal & hints.",
                icon: <ListChecks className="w-4 h-4 text-indigo-400" />,
                hash: "#/sidequest/quests",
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
                onClick={() => onNavigateHash("#/sidequest/quests")}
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

      {/* TAB 2: WORLD MAP */}
      {activeTab === "sidequest_map" && (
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

      {/* TAB 3: CRAFTING */}
      {activeTab === "sidequest_crafting" && (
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

      {/* TAB 4B: COMPENDIUM */}
      {activeTab === "sidequest_compendium" && (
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

      {/* TAB 4: TECH TREE */}
      {activeTab === "sidequest_tech" && (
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

      {/* TAB 5: QUESTS & JOURNAL */}
      {activeTab === "sidequest_quests" && (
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

      {/* TAB 6: STEAM LIBRARY */}
      {activeTab === "sidequest_steam" && (
        <SidequestSteamLibraryView
          onOpenGame={(gid) => {
            void loadWorkspace(gid, true);
            onNavigateHash("#/sidequest/hub");
          }}
          onGameAdded={() => {
            void loadWorkspace(activeGameId || undefined);
          }}
          onAiBuildGame={(sg) => {
            setNewMode("ai");
            setNewName(sg.name);
            setNewGenre(sg.engine === "Unreal Engine" ? "Open-World / Unreal" : "PC Game");
            setNewFocus("");
            setCreateErr(null);
            setNewGameOpen(true);
          }}
        />
      )}

      {/* TAB 7: GUIDE AGENT */}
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
                  onNavigateHash("#/sidequest/steam");
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold text-[11px]"
              >
                <HardDrive className="w-3.5 h-3.5" /> Scan Steam Library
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
